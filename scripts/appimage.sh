#!/usr/bin/env bash
# Run after PyInstaller --onedir. Requires appimagetool on PATH or APPIMAGETOOL.
set -eu
cd "$(dirname "$0")/.."
test -x dist/MuseDashCustom/MuseDashCustom
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
app="$stage/MuseDashCustom.AppDir"
mkdir -p "$app/usr/bin"
cp -a dist/MuseDashCustom/. "$app/usr/bin/"
ln -s usr/bin/MuseDashCustom "$app/AppRun"
cat > "$app/musedashcustom.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=MuseDashCustom
Exec=MuseDashCustom
Icon=musedashcustom
Categories=AudioVideo;Audio;
Terminal=false
EOF
cat > "$app/musedashcustom.svg" <<'EOF'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128">
<rect width="128" height="128" fill="#161627" rx="28"/>
<circle cx="64" cy="64" r="49" stroke="#b9a7ff" stroke-width="7" fill="none"/>
<path stroke="#68e9cc" stroke-linecap="round" stroke-width="8" d="M32 60v8m16-23v38m16-54v70m16-54v38m16-23v8"/>
</svg>
EOF
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "${APPIMAGETOOL:-appimagetool}" "$app" "$PWD/dist/MuseDashCustom-x86_64.AppImage"
