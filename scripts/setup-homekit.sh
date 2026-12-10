#!/usr/bin/env bash
# Add cameras to Apple HomeKit. Run from this repo as root, after install.sh, with the camera
# names shown in the bridge web UI:
#   sudo ./scripts/setup-homekit.sh living_room_cam kitchen_cam bedroom_cam
# Safe to re-run: cameras already set up keep their pairings, new names are added.
set -euo pipefail

HK_DIR=/opt/wyze-homekit
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

[ "$(id -u)" -eq 0 ] || { echo "Run as root (sudo)." >&2; exit 1; }
[ "$#" -gt 0 ] || { echo "Usage: $0 CAMERA_NAME [CAMERA_NAME...]" >&2; exit 1; }
[ -x /opt/wyze-bridge/go2rtc ] || { echo "go2rtc not found. Run scripts/install.sh first." >&2; exit 1; }

mkdir -p "$HK_DIR"
cp "$REPO_ROOT/config/wyze-homekit.service" /etc/systemd/system/
systemctl daemon-reload

# go2rtc writes new pairings into its config, so stop it before editing that file.
systemctl stop wyze-homekit.service
python3 "$REPO_ROOT/scripts/homekit-config.py" "$HK_DIR/go2rtc.yaml" "$@" || {
  # Bad input: leave an existing setup running as it was.
  [ ! -f "$HK_DIR/go2rtc.yaml" ] || systemctl start wyze-homekit.service
  exit 1
}
chown -R wyze:wyze "$HK_DIR"
systemctl enable wyze-homekit.service
systemctl start wyze-homekit.service

cat <<'EOF'

On an iPhone on the same network, for each camera:
  Home app > + > Add Accessory > More options > pick the camera > Add Anyway > enter the code
Logs: journalctl -u wyze-homekit -f
EOF
