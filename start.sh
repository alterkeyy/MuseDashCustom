#!/usr/bin/env sh
set -eu
# Keep the caller's working directory for relative input filenames.
root=$(CDPATH= cd -P -- "$(dirname -- "$0")" && pwd)
if [ -x "$root/musedash-studio" ]; then exec "$root/musedash-studio" "$@"; fi
if [ -x "$root/src-tauri/target/release/musedash-studio" ]; then
    exec "$root/src-tauri/target/release/musedash-studio" "$@"
fi
cd "$root"
if [ -x node_modules/.bin/tauri ]; then exec npm run desktop; fi
printf '%s\n' '请先执行 npm ci 和 npm run native:build，详见 docs/NATIVE.md。' >&2
exit 1
