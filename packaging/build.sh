#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPYCACHEPREFIX="${PYTHONPYCACHEPREFIX:-/tmp/kodi-zero-build}"

cd "$ROOT"
python3 -m py_compile \
    audio_route.py \
    mode-menu.py \
    mode-select.py \
    esc-quit2.py \
    cardputer_keys2.py \
    kodi-panel-status.py \
    display_power.py \
    patch_s4me_search.py
bash -n kodi.sh
bash -n kodi-run
bash -n kodi-panel-run
bash -n start-kodi.sh

# Precompile the ARM64 LD_PRELOAD shims so end users do not need gcc installed.
TARGET_CC=""
if [ -n "${CC:-}" ] && command -v "$CC" >/dev/null 2>&1; then
    case "$("$CC" -dumpmachine 2>/dev/null || true)" in
        aarch64*|arm64*) TARGET_CC="$CC" ;;
    esac
fi
if [ -z "$TARGET_CC" ] && command -v aarch64-linux-gnu-gcc >/dev/null 2>&1; then
    TARGET_CC="aarch64-linux-gnu-gcc"
elif [ -z "$TARGET_CC" ] && [ "$(uname -m)" = "aarch64" ] && command -v gcc >/dev/null 2>&1; then
    TARGET_CC="gcc"
fi

if [ -n "$TARGET_CC" ]; then
    mkdir -p "$ROOT/build/lib"
    for shim in kodi-no-egl-fence kodi-drm-filter; do
        "$TARGET_CC" -O2 -Wall -Wextra -fPIC -shared \
            -o "$ROOT/build/lib/$shim.so" "$ROOT/src/$shim.c" -ldl
    done
fi
