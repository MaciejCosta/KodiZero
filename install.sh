#!/usr/bin/env bash
# Register Kodi in the current user's menu and, when present, in gh0st.
# No /etc writes; the only system path used is the gh0st applications folder.
set -euo pipefail

APP_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
if [ "$(id -u)" -eq 0 ] && [ -n "${SUDO_USER:-}" ]; then
    OWNER="$SUDO_USER"
else
    OWNER=$(id -un)
fi
GROUP=$(id -gn "$OWNER" 2>/dev/null || id -gn)
USER_HOME=$(getent passwd "$OWNER" | cut -d: -f6)
[ -n "$USER_HOME" ] || USER_HOME="$HOME"
DEST="${XDG_DATA_HOME:-$USER_HOME/.local/share}/applications"

mkdir -p "$DEST"
TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT

escaped=$(printf '%s' "$APP_DIR" | sed 's/[&|\\]/\\&/g')
sed "s|@APPDIR@|$escaped|g" "$APP_DIR/kodi.desktop.in" > "$TMP"

if [ "$(id -u)" -eq 0 ]; then
    install -d -o "$OWNER" -g "$GROUP" "$DEST"
    install -o "$OWNER" -g "$GROUP" -m 0644 "$TMP" "$DEST/kodi.desktop"
    rm -f "$DEST/kodi2.desktop"
else
    install -m 0644 "$TMP" "$DEST/kodi.desktop"
    rm -f "$DEST/kodi2.desktop"
fi

GH0ST_DIR=/usr/share/gh0st/applications
if [ -d "$GH0ST_DIR" ]; then
    if [ "$(id -u)" -eq 0 ] || sudo -n true 2>/dev/null; then
        if [ "$(id -u)" -eq 0 ]; then
            install -m 0644 "$TMP" "$GH0ST_DIR/kodi.desktop"
            rm -f "$GH0ST_DIR/kodi2.desktop"
        else
            sudo install -m 0644 "$TMP" "$GH0ST_DIR/kodi.desktop"
            sudo rm -f "$GH0ST_DIR/kodi2.desktop"
        fi
        echo "Kodi registered in the gh0st launcher."
    else
        echo "Tip: run 'sudo $APP_DIR/install.sh' to add the gh0st icon." >&2
    fi
fi

chmod 0755 "$APP_DIR/kodi.sh" "$APP_DIR/kodi-run" \
    "$APP_DIR/kodi-panel-run" "$APP_DIR/start-kodi.sh" \
    "$APP_DIR/mode-menu.py" "$APP_DIR/mode-select.py" \
    "$APP_DIR/esc-quit2.py" "$APP_DIR/cardputer_keys2.py" \
    "$APP_DIR/kodi-panel-status.py" "$APP_DIR/audio_route.py" \
    "$APP_DIR/display_power.py" "$APP_DIR/patch_s4me_search.py"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DEST" 2>/dev/null || true
fi

echo "Kodi registered in $DEST/kodi.desktop"
echo "It is ready to launch; the profile is prepared on first run."
