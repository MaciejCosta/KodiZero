#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="$STAGE$APP_INSTALL_DIR"

install -d "$DEST" "$DEST/config" "$DEST/src"

for file in \
    kodi.sh \
    kodi-run \
    kodi-panel-run \
    start-kodi.sh \
    mode-menu.py \
    mode-select.py \
    esc-quit2.py \
    cardputer_keys2.py \
    kodi-panel-status.py \
    audio_route.py \
    display_power.py \
    patch_s4me_search.py; do
    install -D -m 0755 "$ROOT/$file" "$DEST/$file"
done

for file in config/advancedsettings.xml src/kodi-no-egl-fence.c src/kodi-drm-filter.c; do
    install -D -m 0644 "$ROOT/$file" "$DEST/$file"
done

for shim in kodi-no-egl-fence.so kodi-drm-filter.so; do
    if [ -f "$ROOT/build/lib/$shim" ]; then
        install -D -m 0755 "$ROOT/build/lib/$shim" "$DEST/lib/$shim"
    fi
done

for file in LICENSE README.md kodi.svg; do
    install -D -m 0644 "$ROOT/$file" "$DEST/$file"
done

tmp="$(mktemp)"
cat >"$tmp" <<'EOF'
#!/bin/sh
exec /usr/share/APPLaunch/apps/kodi-zero/kodi.sh "$@"
EOF
install -D -m 0755 "$tmp" "$STAGE$INSTALL_PREFIX/bin/kodi-zero"
rm -f "$tmp"
