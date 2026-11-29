#!/usr/bin/env bash
# Optional: register Kodi 2 in the current user's application menu.
# No privilege escalation and no writes outside $HOME; stores can skip this.
set -euo pipefail

APP_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$DEST"

escaped=$(printf '%s' "$APP_DIR" | sed 's/[&|\\]/\\&/g')
sed "s|@APPDIR@|$escaped|g" "$APP_DIR/kodi2.desktop.in" > "$DEST/kodi2.desktop"
chmod 0755 "$APP_DIR/kodi2.sh" "$APP_DIR/kodi2-run" \
    "$APP_DIR/kodi2-panel-run" "$APP_DIR/start-kodi2.sh" \
    "$APP_DIR/mode-menu.py" "$APP_DIR/mode-select.py" \
    "$APP_DIR/esc-quit2.py" "$APP_DIR/cardputer_keys2.py" \
    "$APP_DIR/kodi2-panel-status.py" "$APP_DIR/patch_s4me_search.py"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DEST" 2>/dev/null || true
fi

echo "Kodi 2 registered in $DEST/kodi2.desktop"
echo "It is ready to launch; the profile is prepared on first run."
