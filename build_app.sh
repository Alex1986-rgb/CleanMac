#!/bin/bash
# Сборка CleanMac.app для локального запуска «как приложение»:
# PyInstaller упаковывает исходники и Tcl/Tk внутрь бандла, поэтому в Dock
# и Launchpad приложение называется CleanMac и имеет свою иконку.
# Релизный DMG по-прежнему собирает build_dmg.sh.
#
#   bash build_app.sh                 — собрать и поставить в ~/Applications
#   bash build_app.sh /путь/X.app    — собрать в указанный путь
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NAME="CleanMac"
APP="${1:-$HOME/Applications/$NAME.app}"
VER="$(tr -d '\n' < "$SRC/VERSION")"
VENV="$SRC/.scratchpad/venv-build"
PY="$(uv python find 3.13 2>/dev/null || true)"
[ -n "$PY" ] || PY="$(command -v python3)"

case "$APP" in
  *.app) ;;
  *) echo "❌ Путь приложения должен заканчиваться на .app: $APP" >&2; exit 1;;
esac

cd "$SRC"
[ -x "$VENV/bin/python" ] || uv venv "$VENV" --python "$PY" >/dev/null
uv pip install --python "$VENV/bin/python" -q pyinstaller

"$VENV/bin/pyinstaller" --noconfirm --windowed --name "$NAME" \
  --icon "$SRC/CleanMac.icns" --osx-bundle-identifier ru.krylan.cleanmac \
  --add-data "$SRC/autopilot:autopilot" \
  --distpath "$SRC/.scratchpad/dist" --workpath "$SRC/.scratchpad/build" \
  --specpath "$SRC/.scratchpad" "$SRC/CleanMac.py" >/dev/null

BUILT="$SRC/.scratchpad/dist/$NAME.app"
PB=/usr/libexec/PlistBuddy
$PB -c "Set :CFBundleDisplayName KRYLAN CleanMac" "$BUILT/Contents/Info.plist" 2>/dev/null \
  || $PB -c "Add :CFBundleDisplayName string KRYLAN CleanMac" "$BUILT/Contents/Info.plist"
$PB -c "Set :CFBundleShortVersionString $VER" "$BUILT/Contents/Info.plist" 2>/dev/null \
  || $PB -c "Add :CFBundleShortVersionString string $VER" "$BUILT/Contents/Info.plist"
$PB -c "Set :CFBundleVersion $VER" "$BUILT/Contents/Info.plist" 2>/dev/null \
  || $PB -c "Add :CFBundleVersion string $VER" "$BUILT/Contents/Info.plist"

codesign --force --deep --sign - "$BUILT" >/dev/null 2>&1 || true
rm -rf "$APP"
cp -R "$BUILT" "$APP"
codesign --force --deep --sign - "$APP" >/dev/null 2>&1 || true

# ---------- меню-бар ----------
# Отдельный LSUIElement-бандл (rumps): в строке меню видно ОЗУ/swap/диск,
# пауза автопилота и «Оптимизировать сейчас» без открытия окна.
MENU_APP="$HOME/Applications/CleanMacMenu.app"
if uv pip install --python "$VENV/bin/python" -q rumps 2>/dev/null; then
  "$VENV/bin/pyinstaller" --noconfirm --windowed --name CleanMacMenu \
    --icon "$SRC/CleanMac.icns" --osx-bundle-identifier ru.krylan.cleanmac.menubar \
    --distpath "$SRC/.scratchpad/dist" --workpath "$SRC/.scratchpad/build" \
    --specpath "$SRC/.scratchpad" "$SRC/menubar.py" >/dev/null
  MENU_BUILT="$SRC/.scratchpad/dist/CleanMacMenu.app"
  PL="$MENU_BUILT/Contents/Info.plist"
  $PB -c "Add :LSUIElement bool true" "$PL" 2>/dev/null \
    || $PB -c "Set :LSUIElement true" "$PL"
  $PB -c "Set :CFBundleDisplayName KRYLAN Menu" "$PL" 2>/dev/null \
    || $PB -c "Add :CFBundleDisplayName string KRYLAN Menu" "$PL"
  $PB -c "Set :CFBundleShortVersionString $VER" "$PL" 2>/dev/null \
    || $PB -c "Add :CFBundleShortVersionString string $VER" "$PL"
  $PB -c "Set :CFBundleVersion $VER" "$PL" 2>/dev/null \
    || $PB -c "Add :CFBundleVersion string $VER" "$PL"
  codesign --force --deep --sign - "$MENU_BUILT" >/dev/null 2>&1 || true
  rm -rf "$MENU_APP"
  cp -R "$MENU_BUILT" "$MENU_APP"
  codesign --force --deep --sign - "$MENU_APP" >/dev/null 2>&1 || true
  echo "✅ $MENU_APP (меню-бар)"
else
  echo "⚠️  rumps не установился — меню-бар не собран (нужна сеть)"
fi

echo "✅ $APP (версия $VER)"
echo "   Открыть: open \"$APP\""
