# Wyze Camera Dashboard

A local web page showing live feeds from three Wyze Cam OG cameras, with continuous
recording to the hard drive on a Raspberry Pi 5 server. Viewable on the home network
and remotely over Tailscale. No Docker: everything runs natively under systemd.

Tested working on the Pi (Debian) with three Wyze Cam OGs.

## How it works

```
Wyze Cam OG x3
     | (Wyze cloud login, then WebRTC stream)
     v
wyze-bridge  -- manages go2rtc, which restreams each camera locally
     |
     +--> go2rtc (port 1984)   --> dashboard page (port 8090), live view in the browser
     +--> RTSP / HLS / WebRTC  --> VLC, Home Assistant, other apps (optional)
     +--> ffmpeg (copy mode)   --> /srv/wyze-recordings
```

The Wyze Cam OG has no RTSP firmware, so a bridge is required. This project uses
[IDisposable/docker-wyze-bridge](https://github.com/IDisposable/docker-wyze-bridge),
built natively. The bridge logs in to Wyze's cloud, then streams each camera to go2rtc.
Everything after that happens on your network.

## Which port do I use?

| Port | What it is | When to use it | Used by dashboard? |
|------|-----------|----------------|--------------------|
| **8090** | Dashboard page (static web page) | **Day to day.** Open `http://<pi>:8090` to watch all three cameras. | It is the dashboard |
| **5080** | Bridge web UI and REST API | Admin: see camera names and status, start or stop recording per camera, restart a stream. Sign in with `BRIDGE_USERNAME` and `BRIDGE_PASSWORD` from the env file. | Links only |
| **1984** | go2rtc web UI and API | Debugging streams. Browse `http://<pi>:1984` to see every stream and its status. `/api/streams` lists the stream names. | Yes, each tile is a go2rtc player |
| **8554** | RTSP | Opening a feed in another app (VLC, Home Assistant, Frigate): `rtsp://<pi>:8554/<camera_name>` | No |
| **8889** | WebRTC media | Used behind the scenes by WebRTC players. There is no page to open. | No |

HLS has no port of its own: use `http://<pi>:1984/api/stream.m3u8?src=<camera_name>`, or
`http://<pi>:5080/hls/<camera_name>.m3u8` (bridge login).

The dashboard has a **Links and ports** section below the cameras. Its links use the Pi's
Tailscale address, set as `TAILSCALE_IP` in `web/index.html`.

Camera names: `living_room_cam`, `kitchen_cam`, `bedroom_cam`.

### Quick guide

- **Just watching the cameras:** port **8090**, on the LAN or over Tailscale.
- **Changing a setting or checking whether the bridge is healthy:** port **5080**.
- **A tile is blank and you want to see why:** port **1984**.
- **Opening a camera in VLC or another app:** RTSP on port **8554**.
- **Everything else:** you shouldn't need it.

### Opening the page from outside the house

Use the Pi's Tailscale address instead of its LAN address, for example
`http://100.x.x.x:8090`. The camera tiles load from whatever address you opened the
page with, so they work either way. The tiles use go2rtc's MSE player over plain
HTTP, which does not depend on the WebRTC settings (`BRIDGE_IP`), so remote
viewing over Tailscale needs no extra setup.

### Security

These ports are plain HTTP or RTSP, and most have little or no authentication.
**Do not forward any of them on your router.** Keep them on the home network and
Tailscale only. The bridge UI on 5080 has a login (`BRIDGE_AUTH=true`); the dashboard
page on 8090 does not. Treat port 1984 as open to anyone who can reach it.

## Recordings

- **Where:** `/srv/wyze-recordings/<camera_name>/<year>/<month>/<day>/<HH-MM-SS>.mp4`
- **Format:** 5-minute MP4 segments (`RECORD_LENGTH=300s`), copied without re-encoding,
  so CPU use is low.
- **Quality:** the sd/hd setting (`QUALITY`, `QUALITY_<CAMERA_NAME>` and the bridge UI) does
  not apply to the Wyze Cam OG. According to the bridge's source, it only changes cameras
  that stream over TUTK, and the OG uses WebRTC.
- **Disk use:** run `du -sh /srv/wyze-recordings/*` to see what each camera is using.
- **Retention:** two layers. The bridge deletes recordings older than `RECORD_KEEP`
  (7 days). An hourly job (`wyze-prune.timer`) also deletes the oldest files whenever the
  folder passes `MAX_GB` (60 GB, set in `config/wyze-prune.service`).
- **Deleting by date:** the dashboard's **Delete recordings...** link opens a dialog: pick a
  date and time (Pi local time, `DASH_TZ` in `config/wyze-dashboard-web.service`) and
  optionally one camera, click **Preview** to see how many files and GB will go, then
  **Delete**. It matches on each file's modified time, not its name, and skips anything
  modified in the last 10 minutes (a segment may still be recording).
- **Getting files off the Pi:** copy them with WinSCP, or open them directly in VLC.
- **Turning recording off:** set `RECORD_ALL=false` in the env file and restart the
  bridge, or use a camera's record button in the bridge UI (port 5080).

## Install (on the Pi)

```
git clone https://github.com/turtletjr/wyze-camera-dashboard
cd wyze-camera-dashboard
sudo ./scripts/install.sh
sudo nano /etc/wyze-bridge/wyze-bridge.env   # credentials, BRIDGE_IP, passwords
sudo systemctl enable --now wyze-bridge
```

The install script builds the bridge from source, downloads go2rtc, installs ffmpeg,
creates a `wyze` service user, links `/config` to the bridge's state folder, and
installs the services below. Then open `http://<pi>:5080` to confirm the cameras were
found, and `http://<pi>:8090` for the dashboard.

### Wyze credentials

1. Create an API key at https://developer-api-console.wyze.com/#/apikey/view while signed
   in as the account that owns the cameras.
2. Put the **Key ID** in `WYZE_API_ID` and the **API Key** in `WYZE_API_KEY`.
3. Put your Wyze email and password in `WYZE_EMAIL` and `WYZE_PASSWORD`. Wrap the password
   in single quotes if it contains characters like `#`, `$` or quotes.
4. If the account has two-factor authentication, you also need `WYZE_TOTP_KEY`: the secret
   code the Wyze app shows when you set up an authenticator app. 2FA by text or email
   cannot be used with the bridge.
5. Change `BRIDGE_PASSWORD` from the default.

The env file lives at `/etc/wyze-bridge/wyze-bridge.env` (root-owned, mode 600) and is
never committed to git. Never paste its contents into a chat or issue.

## Services

| Unit | What it does |
|------|--------------|
| `wyze-bridge` | The bridge, go2rtc and the recorder. Config in `/etc/wyze-bridge/wyze-bridge.env`. |
| `wyze-dashboard-web` | Serves the dashboard page on port 8090 and the delete-recordings API (`scripts/dashboard-server.py`). |
| `wyze-prune.timer` | Hourly size cap on the recordings folder. |
| `wyze-vpn-bypass` | Optional. Lets the `wyze` user bypass a full-tunnel VPN (see Troubleshooting). |

## Everyday commands

```
sudo systemctl status wyze-bridge            # is it running?
journalctl -u wyze-bridge -f                 # live log (Ctrl+C to stop)
sudo systemctl restart wyze-bridge           # after editing the env file
curl -s localhost:1984/api/streams           # stream names go2rtc knows about
du -sh /srv/wyze-recordings            # space used by recordings
```

To change the camera list on the page, edit `CAMERAS` in `web/index.html`, then run
`sudo cp web/index.html /opt/wyze-dashboard/web/`. No restart is needed.

To update the bridge, re-run `sudo ./scripts/install.sh`. It rebuilds the bridge from the
latest source and never overwrites your env file.

## Troubleshooting

**`mkdir /config: permission denied` in the log.** The bridge hard-codes `/config` as its
state folder. The install script creates a symlink; to do it by hand:
`sudo ln -sfn /opt/wyze-bridge/local/config /config`.

**`Invalid User Name or Password` even though the credentials are right.** Wyze appears
to reject logins coming from VPN addresses. If the Pi sends its internet traffic through
a VPN (Windscribe, a Tailscale exit node), let only the `wyze` user bypass it:

```
sudo cp config/wyze-vpn-bypass.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now wyze-vpn-bypass
sudo -u wyze curl -4 -s https://ifconfig.me; echo   # should print your home IP
```

Check whether the Pi uses a VPN with `ip route get 1.1.1.1` (an interface like
`windscribe` or `wg0` means yes). This fixed the login on this Pi. A different message,
`Invalid credentials, please check username, password, keyid or apikey`, means a wrong
value in the env file.

**`Too many failed attempts. Please try again later.`** Wyze has temporarily locked
logins. Stop the bridge (`sudo systemctl stop wyze-bridge`), fix the cause, wait about an
hour, then start it once. Each restart while locked out can extend the lockout.

**Port 8080 already in use.** The dashboard page uses 8090 because qBittorrent uses 8080.
To change it, edit `ExecStart` in `config/wyze-dashboard-web.service`.

**A tile is blank.** Open `http://<pi>:1984` and check that the stream is listed and
playing. If the stream names don't match `CAMERAS` in `web/index.html`, fix the page. If
port 1984 isn't reachable from your device, check `ss -ltn | grep 1984`.

**Two-factor authentication.** 2FA had to be off while setting this up. It can be turned
back on with an authenticator app; then add its secret as `WYZE_TOTP_KEY`.

## Files

| Path | Purpose |
|------|---------|
| `scripts/install.sh` | Builds and installs everything on the Pi |
| `scripts/dashboard-server.py` | Serves the page and handles "delete recordings before..." |
| `scripts/prune-recordings.sh` | Deletes the oldest recordings above a size cap |
| `config/wyze-bridge.env.example` | Template for `/etc/wyze-bridge/wyze-bridge.env` |
| `config/*.service`, `config/wyze-prune.timer` | systemd units |
| `web/index.html` | The dashboard page |

## Known unknowns

- The bridge documents only Docker installs. The native build here follows its
  developer notes and works on this Pi, but a future bridge update could change that.
- The OG cameras connect over WebRTC through the bridge, so the `gwell-proxy` helper was
  not needed. The install script builds it only if it exists in the bridge source.
- Wyze's cloud and the bridge are unofficial third-party pieces. A Wyze-side change can
  break the login; check the bridge's GitHub issues first.
