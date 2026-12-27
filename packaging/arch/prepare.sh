#!/usr/bin/env bash
# Generate the AUR recipe from a verified Linux release. Never publish from here.
set -euo pipefail
archive=$(realpath -e -- "${1:?Linux tar.gz required}")
destination=${2:?new output directory required}
root=$(cd -P -- "$(dirname -- "$0")" && pwd)
[[ ${archive##*/} =~ ^MuseDashCustom-([0-9]+\.[0-9]+\.[0-9]+)-linux-x64\.tar\.gz$ ]] || { echo "请选择正式版 Linux x64 文件" >&2; exit 1; }
version=${BASH_REMATCH[1]}
digest=$(sha256sum < "$archive")
mkdir -- "$destination"
cd "$destination"
sed -e "s/@VERSION@/$version/g" -e "s/@SHA256@/${digest%% *}/g" "$root/PKGBUILD.in" > PKGBUILD
cp -- "$root/../../LICENSE" LICENSE
makepkg --printsrcinfo > .SRCINFO
