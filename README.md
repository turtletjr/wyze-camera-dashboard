# Wyze Camera Dashboard

Local web page showing live feeds from three Wyze Cam OG cameras, with optional
recording to the hard drive on a Raspberry Pi 5 server. Viewable on the LAN and
remotely over Tailscale. No Docker: everything runs natively under systemd.

## Status

Planning. Nothing is installed yet.

## Plan

```
Wyze Cam OG x3 -> Wyze bridge (go2rtc inside) -> web page (WebRTC/HLS live view)
                                              -> ffmpeg (copy mode) -> /mnt/media
```

- The OG has no RTSP firmware, so a bridge is required.
  [IDisposable/docker-wyze-bridge](https://github.com/IDisposable/docker-wyze-bridge)
  lists the OG (`GW_GC1`) as confirmed. It documents Docker only, so the first
  task is to build it natively on the Pi (`go build ./cmd/wyze-bridge`) and
  confirm all three cameras stream.
- Needs a Wyze Developer API ID and key (Wyze Developer Console), plus the
  Wyze account login (and TOTP key if 2FA is on). Secrets go in
  `config/wyze-bridge.env` on the Pi, which is git-ignored.
- Recording uses the bridge's built-in ffmpeg copy-mode segmenting
  (`RECORD_PATH`, `RECORD_LENGTH`, `RECORD_KEEP`).
- Recordings live under `/mnt/media`.

## Open decision: recording budget

Continuous recording will not fit in 1 GB for a week (roughly 48 MB per camera
per day). Options:

1. Continuous recording with a larger budget (about 40 GB low-res, about 200 GB full quality).
2. Keep the 1 GB cap with motion-triggered clips only, plus a size-based cleanup job.
3. Hybrid: event clips plus periodic snapshots.

## Layout

| Path | Purpose |
|------|---------|
| `config/` | Bridge config template, systemd units |
| `web/` | Static dashboard page |
| `scripts/` | Install and cleanup scripts |
| `docs/` | Notes and findings |

## Remote access

The page binds to the Pi's LAN and Tailscale addresses. Do not forward bridge
ports on the router.
