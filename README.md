# Wyze Camera Dashboard

Local web page showing live feeds from three Wyze Cam OG cameras, with optional
recording to the hard drive on a Raspberry Pi 5 server. Viewable on the LAN and
remotely over Tailscale. No Docker: everything runs natively under systemd.

## Status

First draft written, **not yet tested on the Pi**. Untested pieces are listed under "Known unknowns".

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

## Recording budget (decided: continuous)

Continuous recording, 7 days, 3 cameras. Rough space needs:

| Quality | About |
|---------|-------|
| `sd` (360p) | 40 GB per week |
| `hd` (camera best) | 200 GB per week |

Defaults: `QUALITY=sd`, `RECORD_KEEP=7d`, plus an hourly size cap of `MAX_GB=60`
(`config/wyze-prune.service`) that deletes the oldest files first. Adjust both to
the free space on `/mnt/media`.

## Install (on the Pi)

```
git clone https://github.com/turtletjr/wyze-camera-dashboard
cd wyze-camera-dashboard
sudo ./scripts/install.sh
sudo nano /etc/wyze-bridge/wyze-bridge.env   # credentials, BRIDGE_IP
sudo systemctl enable --now wyze-bridge
```

Then open `http://<pi>:5080` for the bridge UI to get the camera names, put them in
`CAMERAS` in `/opt/wyze-dashboard/web/index.html`, and open `http://<pi>:8090`.

## Apple Home (HomeKit)

Optional. Shows each camera as its own tile in the Apple Home app. **Not yet tested on the Pi
or paired with an iPhone.** Get the cameras streaming in the bridge first, then run this with
the names from the bridge UI:

```
sudo ./scripts/setup-homekit.sh living_room_cam kitchen_cam bedroom_cam
```

It prints an 8-digit HomeKit code. On an iPhone on the same network, add each camera in the
Home app: **+ > Add Accessory > More options**, pick the camera, **Add Anyway** (it is not an
Apple-certified accessory), then enter the code.

How it works: go2rtc has a HomeKit server built in, but the bridge rewrites its go2rtc config
on every start, which would erase the pairings. So `wyze-homekit` runs a second go2rtc with its
own config in `/opt/wyze-homekit`, reading the streams from the bridge on localhost.

- Live view and snapshots only. go2rtc does not offer HomeKit Secure Video, so there are no
  motion alerts and no iCloud recording. Recording to `/mnt/media` is unaffected.
- Viewing away from home needs an Apple TV or HomePod as a home hub.
- The iPhone and the Pi must be on the same network, with UDP 5353 (mDNS), TCP 1985 and
  UDP 8444 open on the Pi. Do not forward them on the router.
- HomeKit needs H.264 video. Audio is converted to Opus if the camera sends something else.
- `/opt/wyze-homekit/go2rtc.yaml` holds the code and the pairings. If it is deleted, remove the
  cameras from the Home app and add them again.

## If the Pi routes traffic through a VPN

Wyze may reject logins that come from VPN addresses (`Invalid User Name or Password`
even with correct credentials). If the Pi uses a full-tunnel VPN (Windscribe, Tailscale
exit node), let only the `wyze` user bypass it:

```
sudo cp config/wyze-vpn-bypass.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now wyze-vpn-bypass
sudo -u wyze curl -4 -s https://ifconfig.me; echo   # should print your home IP
```

## Known unknowns

- The bridge documents Docker only. The native build is based on its DEVELOPER.md
  (Go 1.26.2+, `go2rtc` binary in the working directory).
- The OG may need the `gwell-proxy` helper. The bridge docs do not say how to build it
  natively; `install.sh` builds it only if `cmd/gwell-proxy` exists in the source.
- The dashboard embeds go2rtc's player (`:1984/stream.html?src=NAME&mode=mse`) and assumes
  go2rtc stream names equal the bridge's camera names. Verify on the Pi.
- Ports 1984, 5080 and 8090 are plain HTTP. Keep them on the LAN and Tailscale only.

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
