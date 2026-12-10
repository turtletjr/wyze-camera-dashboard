#!/usr/bin/env bash
# Native (no Docker) install of the Wyze bridge + dashboard on a Raspberry Pi (arm64, Debian).
# Run from the root of this repo as root:  sudo ./scripts/install.sh
# Safe to re-run: it rebuilds the bridge and refreshes files, but never overwrites your env file.
set -euo pipefail

GO_VERSION="${GO_VERSION:-1.26.2}"        # the bridge's DEVELOPER.md asks for Go 1.26.2 or later
GO2RTC_VERSION="${GO2RTC_VERSION:-1.9.14}" # version the bridge docs use
BRIDGE_REPO="https://github.com/IDisposable/docker-wyze-bridge"
SRC=/opt/wyze-bridge-src
BRIDGE_DIR=/opt/wyze-bridge
DASH_DIR=/opt/wyze-dashboard
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

[ "$(id -u)" -eq 0 ] || { echo "Run as root (sudo)." >&2; exit 1; }
[ "$(uname -m)" = "aarch64" ] || echo "Warning: expected aarch64, got $(uname -m)" >&2

echo "== Packages"
apt-get update -qq
apt-get install -y --no-install-recommends ffmpeg git curl ca-certificates python3

echo "== Go $GO_VERSION"
if ! /usr/local/go/bin/go version 2>/dev/null | grep -q "go$GO_VERSION"; then
  tmp="$(mktemp -d)"
  curl -fsSL "https://go.dev/dl/go${GO_VERSION}.linux-arm64.tar.gz" -o "$tmp/go.tgz"
  rm -rf /usr/local/go
  tar -C /usr/local -xzf "$tmp/go.tgz"
  rm -rf "$tmp"
fi
export PATH="/usr/local/go/bin:$PATH"

echo "== Service user and directories"
id wyze >/dev/null 2>&1 || useradd --system --home "$BRIDGE_DIR" --shell /usr/sbin/nologin wyze
mkdir -p "$BRIDGE_DIR/local/config" "$BRIDGE_DIR/local/img" "$DASH_DIR" /etc/wyze-bridge /mnt/media/wyze-recordings

# The bridge hard-codes /config as its state dir (its Docker default) and has no documented override.
ln -sfn "$BRIDGE_DIR/local/config" /config

echo "== Build bridge"
if [ -d "$SRC/.git" ]; then git -C "$SRC" pull --ff-only; else git clone --depth 1 "$BRIDGE_REPO" "$SRC"; fi
(cd "$SRC" && go build -o "$BRIDGE_DIR/wyze-bridge" ./cmd/wyze-bridge)
# The OG cameras may need the gwell-proxy helper. Its build location is not documented, so build it only if present.
if [ -d "$SRC/cmd/gwell-proxy" ]; then
  (cd "$SRC" && go build -o "$BRIDGE_DIR/gwell-proxy" ./cmd/gwell-proxy)
else
  echo "Note: no cmd/gwell-proxy in the bridge source. If the OGs fail to connect, check the repo for how gwell-proxy is built." >&2
fi

echo "== go2rtc $GO2RTC_VERSION"
curl -fsSL "https://github.com/AlexxIT/go2rtc/releases/download/v${GO2RTC_VERSION}/go2rtc_linux_arm64" -o "$BRIDGE_DIR/go2rtc.new"
chmod +x "$BRIDGE_DIR/go2rtc.new"
# Swap it in: writing over the file fails while wyze-bridge or wyze-homekit is running it.
mv "$BRIDGE_DIR/go2rtc.new" "$BRIDGE_DIR/go2rtc"

echo "== Dashboard files and units"
rm -rf "$DASH_DIR/web" "$DASH_DIR/scripts"
cp -r "$REPO_ROOT/web" "$REPO_ROOT/scripts" "$DASH_DIR/"
chmod +x "$DASH_DIR/scripts/prune-recordings.sh"
cp "$REPO_ROOT"/config/wyze-*.service "$REPO_ROOT"/config/wyze-prune.timer /etc/systemd/system/

if [ ! -f /etc/wyze-bridge/wyze-bridge.env ]; then
  cp "$REPO_ROOT/config/wyze-bridge.env.example" /etc/wyze-bridge/wyze-bridge.env
  echo "Created /etc/wyze-bridge/wyze-bridge.env. Edit it with your Wyze credentials before starting."
fi
chmod 600 /etc/wyze-bridge/wyze-bridge.env
chown -R wyze:wyze "$BRIDGE_DIR" "$DASH_DIR" /mnt/media/wyze-recordings

systemctl daemon-reload
systemctl enable wyze-dashboard-web.service wyze-prune.timer >/dev/null
systemctl restart wyze-dashboard-web.service
systemctl start wyze-prune.timer

cat <<'EOF'

Done. Next:
  1. sudo nano /etc/wyze-bridge/wyze-bridge.env     (credentials, BRIDGE_IP)
  2. sudo systemctl enable --now wyze-bridge
  3. journalctl -u wyze-bridge -f                   (watch for all three cameras connecting)
  4. Open http://<pi>:5080 to see the camera names, then edit CAMERAS in /opt/wyze-dashboard/web/index.html
  5. Open http://<pi>:8090 for the dashboard
EOF
