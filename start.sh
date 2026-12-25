#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
if [ -x ./musedash-studio ]; then exec ./musedash-studio "$@"; fi
if [ -x src-tauri/target/release/musedash-studio ]; then
    exec src-tauri/target/release/musedash-studio "$@"
fi
if [ -x node_modules/.bin/tauri ]; then exec npm run desktop; fi
printf '%s\n' '请先执行 npm ci 和 npm run native:build，详见 docs/NATIVE.md。' >&2
exit 1
