@echo off
cd /d "%~dp0"
if exist "musedash-studio.exe" (
  start "" "musedash-studio.exe"
  exit /b
)
if exist "src-tauri\target\release\musedash-studio.exe" (
  start "" "src-tauri\target\release\musedash-studio.exe"
  exit /b
)
if exist "node_modules\.bin\tauri.cmd" (
  call npm run desktop
) else (
  echo Run npm ci and npm run native:build first. See docs/NATIVE.md.
  pause
  exit /b 1
)
