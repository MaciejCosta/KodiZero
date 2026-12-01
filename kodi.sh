#!/usr/bin/env bash
# Kodi entry point. Works on gh0st and standard X11/Wayland desktops.
# No system files are written; the profile is prepared on first launch.
set -uo pipefail

APP_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
DATA_DIR="${KODI_DIR:-${KODI_DATA:-$HOME/kodi}}"
LOG="$DATA_DIR/profile/.kodi/temp/start-kodi.log"
MODE_CONF="$DATA_DIR/mode.conf"
HDMI_SINK="alsa_output.platform-3f902000.hdmi.hdmi-stereo"
ANALOG_SINK="alsa_output.platform-sound.stereo-fallback"
STATUS_PID=""
ESC_PID=""

mkdir -p "$(dirname "$LOG")"

log() {
    printf '[%s] %s\n' "$(date '+%H:%M:%S')" "$*" | tee -a "$LOG"
}

stop_daemons() {
    for pid in "$ESC_PID" "$STATUS_PID"; do
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
    ESC_PID=""
    STATUS_PID=""
}
trap stop_daemons EXIT INT TERM

# The panel can boot dimmed or blanked. Make it bright before anything is drawn.
if [ -f "$APP_DIR/display_power.py" ]; then
    python3 "$APP_DIR/display_power.py" >>"$LOG" 2>&1 || true
fi

# A graphical session means X11/Wayland owns the display and the input device.
GUI_SESSION=no
if [ -n "${WAYLAND_DISPLAY:-}" ]; then
    if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ]; then
        GUI_SESSION=yes
    fi
elif [ -n "${DISPLAY:-}" ]; then
    if command -v xdpyinfo >/dev/null 2>&1; then
        xdpyinfo >/dev/null 2>&1 && GUI_SESSION=yes
    else
        GUI_SESSION=yes
    fi
fi
export KODI_GUI="$GUI_SESSION"
export KODI_DIR="$DATA_DIR"
unset KODI_DATA

if command -v flock >/dev/null 2>&1; then
    exec 9>"$DATA_DIR/profile/.kodi/temp/start-kodi.lock"
    flock -n 9 || { log "Another Kodi launch is running."; exit 0; }
fi

if command -v pgrep >/dev/null 2>&1 && pgrep -x kodi.bin >/dev/null 2>&1; then
    log "Kodi is already running."
    exit 0
fi

# ----------------------------------------------------------- first launch
mkdir -p "$DATA_DIR/lib" "$DATA_DIR/profile/.kodi/userdata" "$DATA_DIR/profile/.kodi/temp"
if [ ! -d "$DATA_DIR/profile/.kodi/addons" ] && [ -d "$HOME/.kodi/userdata" ]; then
    cp -a "$HOME/.kodi/." "$DATA_DIR/profile/.kodi/" 2>/dev/null || true
    log "Profile copied from $HOME/.kodi (source unchanged)."
fi
if [ -f "$APP_DIR/config/advancedsettings.xml" ] && \
   [ ! -f "$DATA_DIR/profile/.kodi/userdata/advancedsettings.xml" ]; then
    cp "$APP_DIR/config/advancedsettings.xml" \
        "$DATA_DIR/profile/.kodi/userdata/advancedsettings.xml"
fi
if [ "${KODI_NO_EGL_SHIM:-0}" != 1 ] && \
   [ ! -f "$DATA_DIR/lib/kodi-no-egl-fence.so" ] && \
   [ -f "$APP_DIR/src/kodi-no-egl-fence.c" ] && command -v gcc >/dev/null 2>&1; then
    gcc -O2 -fPIC -shared -o "$DATA_DIR/lib/kodi-no-egl-fence.so" \
        "$APP_DIR/src/kodi-no-egl-fence.c" -ldl 2>>"$LOG" || true
fi
if [ -x "$APP_DIR/patch_s4me_search.py" ]; then
    python3 "$APP_DIR/patch_s4me_search.py" >>"$LOG" 2>&1 || true
fi

# Clear stale key grabs from an earlier session.
pkill -f "$APP_DIR/esc-quit2.py" 2>/dev/null || true
pkill -f "$APP_DIR/mode-menu.py" 2>/dev/null || true
pkill -f "$APP_DIR/kodi-panel-status.py" 2>/dev/null || true
sleep 0.3

# ------------------------------------------------------------------- mode
HDMI_STATUS=""
for dev in /sys/class/drm/card*-HDMI-A-1/status; do
    [ -r "$dev" ] && HDMI_STATUS="$dev" && break
done
HDMI_CONNECTED=no
[ -n "$HDMI_STATUS" ] && [ "$(cat "$HDMI_STATUS" 2>/dev/null)" = connected ] && HDMI_CONNECTED=yes

menu_rc=0
if [ -x "$APP_DIR/mode-menu.py" ]; then
    KODI_HDMI="$HDMI_CONNECTED" python3 "$APP_DIR/mode-menu.py" >>"$LOG" 2>&1
    menu_rc=$?
elif [ -x "$APP_DIR/mode-select.py" ]; then
    KODI_MENU=cli KODI_HDMI="$HDMI_CONNECTED" python3 "$APP_DIR/mode-select.py" >>"$LOG" 2>&1
    menu_rc=$?
fi
if [ "$menu_rc" -eq 2 ]; then
    log "Selection cancelled; Kodi not started."
    exit 0
fi

MODE=$(tr -dc '0-9' <"$MODE_CONF" 2>/dev/null)
[ -n "$MODE" ] || MODE=1
case "$MODE" in 1|2|3) ;; *) MODE=1 ;; esac
log "Mode selected: $MODE"

HDMI_DEV="PIPEWIRE:$HDMI_SINK|Built-in Audio Digital Stereo (HDMI)"
ANALOG_DEV="PIPEWIRE:$ANALOG_SINK|Built-in Audio Stereo"
case "$MODE" in
    1) MONITOR="HDMI-A-1"; AUDIO="$HDMI_DEV"; LABEL="TV / HDMI audio" ;;
    2) MONITOR="HDMI-A-1"; AUDIO="$ANALOG_DEV"; LABEL="Monitor + Cardputer audio" ;;
    3) MONITOR="SPI-1"; AUDIO="$ANALOG_DEV"; LABEL="Standalone (panel)" ;;
esac

# --------------------------------------------------------------- profile
# HDMI: blank the external screen after one idle minute and wake it on input.
# Internal panel: keep it on, and use a valid Kodi screensaver time.
python3 - "$DATA_DIR/profile/.kodi/userdata/guisettings.xml" "$MONITOR" "$AUDIO" "$MODE" <<'PY'
import re
import sys

path, monitor, audio, mode = sys.argv[1:]
hdmi = mode in ("1", "2")
try:
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
except OSError:
    raise SystemExit(f"missing Kodi profile: {path}")

values = {
    "videoscreen.monitor": monitor,
    "videoscreen.noofbuffers": "2",
    "videoscreen.limitguisize": "3",
    "videoscreen.blankdisplays": "true" if hdmi else "false",
    "videoplayer.adjustrefreshrate": "0",
    "videoplayer.useprimedecoder": "true",
    "videoplayer.hqscalers": "0",
    "screensaver.mode": "screensaver.xbmc.builtin.black" if hdmi else "",
    "screensaver.time": "1" if hdmi else "10",
    "screensaver.disableforaudio": "false" if hdmi else "true",
    "screensaver.usedimonpause": "false",
    "filecache.buffermode": "1",
    "filecache.memorysize": "16",
    "filecache.readfactor": "300",
    "audiooutput.audiodevice": audio,
    "audiooutput.passthroughdevice": audio,
    "services.webserver": "true",
    "services.webserverport": "8081",
    "services.webserverauthentication": "false",
}
for key, value in values.items():
    pattern = re.compile(
        r'<setting id="' + re.escape(key) + r'"[^>]*(?:/>|>.*?</setting>)', re.S
    )
    replacement = f'<setting id="{key}">{value}</setting>'
    seen = [False]

    def apply(match):
        if seen[0]:
            return ""
        seen[0] = True
        return replacement

    text, count = pattern.subn(apply, text)
    if count == 0:
        text = text.replace("</settings>", f"    {replacement}\n</settings>")
with open(path, "w", encoding="utf-8") as handle:
    handle.write(text)
PY

# ---------------------------------------------------------------- audio
if command -v pactl >/dev/null 2>&1; then
    if [ "$MODE" = 1 ]; then
        pactl set-default-sink "$HDMI_SINK" >/dev/null 2>&1 || true
        pactl set-sink-mute "$HDMI_SINK" 0 >/dev/null 2>&1 || true
        pactl set-sink-volume "$HDMI_SINK" 100% >/dev/null 2>&1 || true
        pactl set-sink-mute "$ANALOG_SINK" 1 >/dev/null 2>&1 || true
    else
        pactl set-default-sink "$ANALOG_SINK" >/dev/null 2>&1 || true
        pactl set-sink-mute "$ANALOG_SINK" 0 >/dev/null 2>&1 || true
        pactl set-sink-volume "$ANALOG_SINK" 100% >/dev/null 2>&1 || true
        pactl set-sink-mute "$HDMI_SINK" 1 >/dev/null 2>&1 || true
    fi
fi

# A desktop compositor owns DRM and input; keep DISPLAY for Kodi and skip
# the private mount namespace. On gh0st, force the DRM/GBM path instead.
if [ "$GUI_SESSION" = yes ]; then
    export KODI_NO_ISOLATION=1
else
    unset DISPLAY WAYLAND_DISPLAY
fi

# The panel legend only makes sense when no compositor writes to the framebuffer.
if [ "$GUI_SESSION" != yes ] && [ "$MODE" != 3 ] && \
   [ -x "$APP_DIR/kodi-panel-status.py" ] && [ -e /dev/fb0 ]; then
    KODI_MODE="$MODE" KODI_LABEL="$LABEL" python3 "$APP_DIR/kodi-panel-status.py" >>"$LOG" 2>&1 &
    STATUS_PID=$!
fi

if [ -x "$APP_DIR/esc-quit2.py" ]; then
    python3 "$APP_DIR/esc-quit2.py" >>"$LOG" 2>&1 &
    ESC_PID=$!
else
    log "WARNING: key/ESC daemon not found."
fi

log "Starting Kodi on $MONITOR ($LABEL)..."
if [ "$MODE" = 3 ]; then
    "$APP_DIR/kodi-panel-run" 2>&1 | tee -a "$LOG"
    rc=${PIPESTATUS[0]}
else
    "$APP_DIR/kodi-run" 2>&1 | tee -a "$LOG"
    rc=${PIPESTATUS[0]}
fi

# An add-on installed while Kodi was running is patched here, ready for the
# next launch. No watcher or polling process is needed.
if [ -x "$APP_DIR/patch_s4me_search.py" ]; then
    python3 "$APP_DIR/patch_s4me_search.py" >>"$LOG" 2>&1 || true
fi

if [ "$rc" -ne 0 ]; then
    log "Kodi exited with code $rc."
else
    log "Kodi closed cleanly."
fi
exit "$rc"
