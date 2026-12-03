#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

uv run python scripts/gen_runtime_identity.py --check

WEBUI_PKG="src/tlon_server/webui_dist"

if [ ! -d apps/webui/node_modules ]; then
    echo "❌ apps/webui/node_modules 不存在，先 cd apps/webui && npm install" >&2
    exit 1
fi

cleanup() { rm -rf "$WEBUI_PKG"; }
trap cleanup EXIT

npm --prefix apps/webui run build --silent
rm -rf "$WEBUI_PKG"
cp -R apps/webui/dist "$WEBUI_PKG"

rm -rf dist
uv build

wheel=$(ls dist/*.whl)
bash scripts/verify_package.sh "$wheel"

echo "📦 产物就绪："
ls -lh dist/
