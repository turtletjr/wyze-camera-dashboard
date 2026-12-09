#!/usr/bin/env bash
# Delete the oldest recordings until the folder is under MAX_GB.
# The bridge's RECORD_KEEP handles age; this is the safety net for disk space.
set -euo pipefail

REC_DIR="${REC_DIR:-/mnt/media/wyze-recordings}"
MAX_GB="${MAX_GB:-60}"
max_bytes=$(( MAX_GB * 1024 * 1024 * 1024 ))

[ -d "$REC_DIR" ] || { echo "No such directory: $REC_DIR" >&2; exit 0; }

used=$(du -sb "$REC_DIR" | cut -f1)
[ "$used" -le "$max_bytes" ] && exit 0

# Oldest first, NUL-delimited. Never touches anything outside REC_DIR.
while IFS= read -r -d '' entry; do
  file="${entry#* }"
  size=$(stat -c %s "$file" 2>/dev/null || echo 0)
  rm -f -- "$file"
  used=$(( used - size ))
  [ "$used" -le "$max_bytes" ] && break
done < <(find "$REC_DIR" -type f -name '*.mp4' -printf '%T@ %p\0' | sort -z -n)

# Remove empty day/month folders left behind
find "$REC_DIR" -mindepth 1 -type d -empty -delete
