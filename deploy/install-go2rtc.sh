#!/usr/bin/env bash
# On the server as root: install go2rtc (fixed version, checksum) and ffmpeg, set up the service.
# Runs on every deploy; does nothing when everything is in place.
set -euo pipefail
VERSION=1.9.14
SHA256=32d616af226bd731678ffde328b94cfb94e30339bfefc469cfb76323144615a6
DIR="$(cd "$(dirname "$0")" && pwd)"

command -v ffmpeg >/dev/null || { apt-get update && apt-get install -y --no-install-recommends ffmpeg; }

if ! /usr/local/bin/go2rtc -version 2>/dev/null | grep -q "version $VERSION "; then
  tmp="$(mktemp)"
  curl -fsSL -o "$tmp" "https://github.com/AlexxIT/go2rtc/releases/download/v$VERSION/go2rtc_linux_amd64"
  echo "$SHA256  $tmp" | sha256sum -c --quiet
  install -m 0755 "$tmp" /usr/local/bin/go2rtc
  rm -f "$tmp"
fi

install -m 0644 "$DIR/go2rtc.service" /etc/systemd/system/go2rtc.service
systemctl daemon-reload
# Without camera access in .env or without deploy/go2rtc.yaml, go2rtc is not started
if grep -q '^CAMERA_HOST=.' "$DIR/../.env" 2>/dev/null && [ -f "$DIR/go2rtc.yaml" ]; then
  systemctl enable go2rtc >/dev/null 2>&1
  systemctl restart go2rtc
else
  echo "go2rtc: not started (needs CAMERA_HOST/CAMERA_USER/CAMERA_PASSWORD in .env and deploy/go2rtc.yaml)."
fi
