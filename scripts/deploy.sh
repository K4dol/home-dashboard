#!/usr/bin/env bash
# Builds the frontend locally, copies the project to the server and restarts the service.
# The .env on the server stays untouched. Private extensions in plugins/ and web/src/plugins/
# (not in git) are copied along.
set -euo pipefail
TARGET="${DEPLOY_TARGET:?set DEPLOY_TARGET, e.g. root@YOUR_SERVER:/opt/homedash/}"
cd "$(dirname "$0")/.."
(cd web && { [ -d node_modules ] || npm ci; } && npm run build)
rsync -az --delete --no-owner --no-group \
  --exclude .env --exclude .venv --exclude .git --exclude __pycache__ --exclude /data \
  --exclude .pytest_cache --exclude .ruff_cache --exclude CLAUDE.local.md --exclude /plugins/_tests \
  --exclude web/node_modules --exclude web/.svelte-kit \
  ./ "$TARGET"
HOST="${TARGET%%:*}"
DIR="${TARGET#*:}"
# Python lives outside /root so the service user can run it
ssh "$HOST" "cd '$DIR' && UV_PYTHON_INSTALL_DIR=/opt/uv/python uv sync --frozen --no-dev --python 3.12 \
  && install -m 0644 deploy/homedash.service /etc/systemd/system/homedash.service \
  && systemctl daemon-reload"
# First time: no .env yet – create it and stop
if ! ssh "$HOST" "test -f '$DIR/.env'"; then
  ssh "$HOST" "install -m 0640 -g homedash '$DIR/.env.example' '$DIR/.env'"
  echo "Copied. On the server, fill in HA_URL and HA_TOKEN in ${DIR}.env, then: systemctl enable --now homedash"
  exit 0
fi
ssh "$HOST" "bash '$DIR/deploy/install-go2rtc.sh'"
ssh "$HOST" "systemctl enable homedash >/dev/null 2>&1; systemctl restart homedash && sleep 2 && systemctl --no-pager status homedash | head -5"
