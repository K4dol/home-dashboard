#!/usr/bin/env bash
# Run once as root on a fresh Debian 13 server or LXC: installs uv, creates the service user
# and the folder. uv fetches Python 3.12 itself on the first deploy.
set -euo pipefail
apt-get update
apt-get install -y --no-install-recommends ca-certificates curl rsync
if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
fi
id homedash >/dev/null 2>&1 || useradd --system --home-dir /var/lib/homedash --shell /usr/sbin/nologin homedash
install -d -m 0755 /opt/homedash
echo "Done. Now, from your computer: DEPLOY_TARGET=root@YOUR_SERVER:/opt/homedash/ scripts/deploy.sh"
