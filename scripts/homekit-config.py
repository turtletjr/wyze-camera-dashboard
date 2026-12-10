#!/usr/bin/env python3
"""Create or extend the go2rtc config that serves the cameras to Apple HomeKit.

Usage: homekit-config.py CONFIG_PATH CAMERA_NAME [CAMERA_NAME...]

Called by setup-homekit.sh. Cameras already in the config are left alone, because go2rtc
stores their pairings in this same file. Prints the HomeKit setup code.
"""
import os
import re
import secrets
import sys

TEMPLATE = """\
# Managed by scripts/setup-homekit.sh. Holds the HomeKit code, keys and pairings: keep it private.
app:
  modules: [api, rtsp, exec, ffmpeg, srtp, homekit]
api:
  listen: ":1985"  # the bridge's go2rtc has 1984
  allow_paths: [/pair-setup, /pair-verify]  # HomeKit only, no web UI or config API
rtsp:
  listen: "127.0.0.1:8564"  # used internally for audio conversion
srtp:
  listen: ":8444"  # the bridge's go2rtc has 8443
streams:
homekit:
"""

# The second source only runs when the camera's own audio is not Opus, which HomeKit requires.
STREAM = """\
  {cam}:
    - rtsp://127.0.0.1:8554/{cam}
    - ffmpeg:{cam}#audio=opus
"""

# go2rtc derives the key from the camera name unless device_private is set, so always set it.
HOMEKIT = """\
  {cam}:
    name: "{label}"
    pin: "{pin}"
    device_private: "{key}"
"""

# Codes the HomeKit spec forbids.
BAD_PINS = {str(d) * 8 for d in range(10)} | {"12345678", "87654321"}


def new_pin():
    while True:
        pin = f"{secrets.randbelow(10**8):08d}"
        if pin not in BAD_PINS:
            return pin


def add_under(text, section, block):
    """Insert block right below the section header, leaving existing entries untouched."""
    text, count = re.subn(rf"^{section}:.*\n", lambda m: m.group(0) + block, text, count=1, flags=re.M)
    if not count:
        sys.exit(f"No '{section}:' section in the config")
    return text


def main():
    path, cams = sys.argv[1], sys.argv[2:]
    if not cams:
        sys.exit("No camera names given")
    for cam in cams:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", cam):
            sys.exit(f"Invalid camera name: {cam}")

    text = TEMPLATE
    if os.path.exists(path):
        with open(path) as f:
            text = f.read()

    # One code for all cameras.
    match = re.search(r'^    pin: "(\d{8})"', text, flags=re.M)
    pin = match.group(1) if match else new_pin()

    for cam in cams:
        if re.search(rf"^  {cam}:", text, flags=re.M):
            print(f"{cam}: already set up, left alone")
            continue
        label = " ".join(w.capitalize() for w in re.split("[_-]+", cam) if w) or cam
        text = add_under(text, "streams", STREAM.format(cam=cam))
        text = add_under(text, "homekit", HOMEKIT.format(cam=cam, label=label, pin=pin, key=secrets.token_hex(32)))
        print(f'{cam}: added as "{label}"')

    # Private from the start, and replaced in one step so a crash cannot lose the pairings.
    tmp = path + ".new"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(text)
    os.replace(tmp, path)
    print(f"\nHomeKit code: {pin[:4]}-{pin[4:]}")


if __name__ == "__main__":
    main()
