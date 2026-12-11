#!/usr/bin/env python3
"""Dashboard web server: serves web/ and a small API to delete old recordings.

Replaces `python3 -m http.server`. Standard library only, no Docker.

API (JSON):
  POST /api/recordings/preview  {"before": "2026-12-09T15:00", "camera": "kitchen_cam"|null}
  POST /api/recordings/delete   same body plus {"confirm": true}

Rules that keep it safe:
  * "before" is wall-clock time in DASH_TZ (default: the Pi's zone, America/New_York).
  * Files are matched on modification time, NOT on filename. The bridge names files in
    UTC, which would be 5 hours off local time.
  * Only regular *.mp4 files (no symlinks) under REC_DIR/<camera>/ are touched.
  * Files modified in the last SAFE_AGE_MIN minutes are skipped (a segment may still be
    recording).
  * Requests must come from a page served by this same server (Origin/Host check), so
    another website cannot trigger a delete from a browser on your network.
"""
import json
import os
import sys
import threading
from datetime import datetime, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

REC_DIR = Path(os.environ.get("REC_DIR", "/srv/wyze-recordings")).resolve()
WEB_DIR = Path(os.environ.get("WEB_DIR", Path(__file__).resolve().parent.parent / "web")).resolve()
TZ = ZoneInfo(os.environ.get("DASH_TZ", "America/New_York"))
SAFE_AGE_MIN = int(os.environ.get("SAFE_AGE_MIN", "10"))
PORT = int(os.environ.get("PORT", "8090"))
BIND = os.environ.get("BIND", "0.0.0.0")

delete_lock = threading.Lock()


class BadRequest(Exception):
    pass


def parse_request(body):
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        raise BadRequest("Body is not valid JSON.")
    before = data.get("before")
    if not isinstance(before, str) or not before:
        raise BadRequest("Pick a date and time first.")
    try:
        naive = datetime.fromisoformat(before)
    except ValueError:
        raise BadRequest("Could not read that date and time.")
    cutoff = naive.replace(tzinfo=TZ) if naive.tzinfo is None else naive.astimezone(TZ)
    camera = data.get("camera") or None
    if camera is not None and (not isinstance(camera, str) or "/" in camera or camera in (".", "..")):
        raise BadRequest("Bad camera name.")
    return cutoff, camera, data.get("confirm") is True


def candidates(cutoff, camera):
    """Yield (camera, path, size, mtime) for files older than cutoff that are safe to remove."""
    now = datetime.now(TZ).timestamp()
    newest_ok = now - SAFE_AGE_MIN * 60
    limit = min(cutoff.timestamp(), newest_ok)
    if not REC_DIR.is_dir():
        return
    cams = [camera] if camera else sorted(p.name for p in REC_DIR.iterdir() if p.is_dir())
    for cam in cams:
        cam_dir = REC_DIR / cam
        if not cam_dir.is_dir() or cam_dir.is_symlink():
            continue
        for root, dirs, files in os.walk(cam_dir, followlinks=False):
            for name in files:
                if not name.endswith(".mp4"):
                    continue
                path = Path(root) / name
                try:
                    st = path.lstat()
                except OSError:
                    continue
                if not path.is_file() or path.is_symlink():
                    continue
                if st.st_mtime < limit:
                    yield cam, path, st.st_size, st.st_mtime


def summarize(items, cutoff):
    per_cam = {}
    total_files = total_bytes = 0
    oldest = newest = None
    for cam, _path, size, mtime in items:
        c = per_cam.setdefault(cam, {"files": 0, "bytes": 0})
        c["files"] += 1
        c["bytes"] += size
        total_files += 1
        total_bytes += size
        oldest = mtime if oldest is None else min(oldest, mtime)
        newest = mtime if newest is None else max(newest, mtime)
    fmt = lambda t: None if t is None else datetime.fromtimestamp(t, TZ).strftime("%Y-%m-%d %H:%M:%S %Z")
    return {
        "files": total_files,
        "bytes": total_bytes,
        "per_camera": per_cam,
        "oldest": fmt(oldest),
        "newest": fmt(newest),
        "cutoff": cutoff.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "timezone": str(TZ),
        "safe_age_min": SAFE_AGE_MIN,
    }


def remove_empty_dirs(camera):
    # Prune empty year/month/day folders but keep REC_DIR and the camera folders themselves.
    cams = [camera] if camera else [p.name for p in REC_DIR.iterdir() if p.is_dir()]
    for cam in cams:
        cam_dir = REC_DIR / cam
        for root, _dirs, _files in os.walk(cam_dir, topdown=False):
            if Path(root) == cam_dir:
                continue
            try:
                os.rmdir(root)  # only succeeds if empty
            except OSError:
                pass


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def send_json(self, code, obj):
        payload = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def same_origin(self):
        origin = self.headers.get("Origin")
        host = self.headers.get("Host")
        if not origin or not host:
            return False
        return urlparse(origin).netloc == host

    def do_POST(self):
        path = urlparse(self.path).path
        if path not in ("/api/recordings/preview", "/api/recordings/delete"):
            return self.send_json(404, {"error": "Not found."})
        if not self.same_origin():
            return self.send_json(403, {"error": "Cross-origin request refused."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 4096:
                raise BadRequest("Request too large.")
            cutoff, camera, confirm = parse_request(self.rfile.read(length))
            if path.endswith("/preview"):
                return self.send_json(200, summarize(list(candidates(cutoff, camera)), cutoff))
            if not confirm:
                raise BadRequest("Deletion must be confirmed.")
            with delete_lock:
                items = list(candidates(cutoff, camera))
                deleted = freed = failed = 0
                for _cam, p, size, _m in items:
                    try:
                        p.unlink()
                        deleted += 1
                        freed += size
                    except OSError:
                        failed += 1
                remove_empty_dirs(camera)
            self.log_message("deleted %d files (%d bytes) before %s camera=%s failed=%d",
                             deleted, freed, cutoff.isoformat(), camera or "all", failed)
            return self.send_json(200, {"deleted": deleted, "bytes": freed, "failed": failed})
        except BadRequest as e:
            return self.send_json(400, {"error": str(e)})
        except Exception as e:  # keep the server alive, report to the page
            self.log_error("delete error: %r", e)
            return self.send_json(500, {"error": "Server error, see the dashboard log."})

    def do_GET(self):
        if urlparse(self.path).path.startswith("/api/"):
            return self.send_json(405, {"error": "Use POST."})
        return super().do_GET()


if __name__ == "__main__":
    if not WEB_DIR.is_dir():
        sys.exit(f"Web directory not found: {WEB_DIR}")
    print(f"Serving {WEB_DIR} on {BIND}:{PORT}; recordings in {REC_DIR}; tz {TZ}", flush=True)
    ThreadingHTTPServer((BIND, PORT), Handler).serve_forever()
