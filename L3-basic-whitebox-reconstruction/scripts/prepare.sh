#!/bin/sh
set -eu
entry=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)/prepare.py
if command -v python3 >/dev/null && python3 -c 'import sys;sys.exit(sys.version_info < (3,9))' 2>/dev/null; then
    exec python3 "$entry" "$@"
fi
cache=${WHITEBOX_CACHE:-"$HOME/.cache/basic-whitebox"}
uv=$(command -v uv || true)
if [ -z "$uv" ]; then
    uv="$cache/bootstrap/uv"
    if [ ! -x "$uv" ]; then
        mkdir -p "$cache/bootstrap"
        installer=$(mktemp "$cache/bootstrap/uv-install.XXXXXXXX")
        trap 'rm -f "$installer"' EXIT
        curl -fLsS --retry 2 --max-time 180 https://astral.sh/uv/install.sh -o "$installer"
        UV_UNMANAGED_INSTALL="$cache/bootstrap" sh "$installer"
        rm -f "$installer"
    fi
fi
exec "$uv" run --no-project --python 3.12 "$entry" "$@"
