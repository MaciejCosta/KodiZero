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
AUDIO_PID=""
MODE=""

export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"

mkdir -p "$(dirname "$LOG")"

# Keep start-kodi.log bounded on SD storage (~150 KB max).
if [ -f "$LOG" ] && [ "$(wc -c <"$LOG" 2>/dev/null || echo 0)" -gt 153600 ]; then
    tail -n 200 "$LOG" >"$LOG.tmp" 2>/dev/null && mv -f "$LOG.tmp" "$LOG" || rm -f "$LOG.tmp"
fi

log() {
    printf '[%s] %s\n' "$(date '+%H:%M:%S')" "$*" | tee -a "$LOG"
}

stop_daemons() {
    for pid in "$ESC_PID" "$STATUS_PID" "$AUDIO_PID"; do
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
    ESC_PID=""
    STATUS_PID=""
    AUDIO_PID=""
    if [ -n "$MODE" ] && [ "${AUDIO_BACKEND:-}" != "ALSA" ] && [ -x "$APP_DIR/audio_route.py" ]; then
        python3 "$APP_DIR/audio_route.py" restore "$MODE" >>"$LOG" 2>&1 || true
    fi
    if [ -f "$APP_DIR/display_power.py" ]; then
        python3 "$APP_DIR/display_power.py" >>"$LOG" 2>&1 || true
    fi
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
compile_shim() {
    local name="$1"
    local src="$APP_DIR/src/$name.c"
    local bundled="$APP_DIR/lib/$name.so"
    local dest="$DATA_DIR/lib/$name.so"
    if [ -f "$bundled" ] || [ -f "$dest" ] || [ ! -f "$src" ]; then
        return 0
    fi
    if command -v gcc >/dev/null 2>&1; then
        gcc -O2 -fPIC -shared -o "$dest" "$src" -ldl 2>>"$LOG" || true
    fi
}
if [ "${KODI_NO_EGL_SHIM:-0}" != 1 ]; then
    compile_shim kodi-no-egl-fence
fi
if [ "${KODI_NO_DRM_SHIM:-0}" != 1 ]; then
    compile_shim kodi-drm-filter
fi
if [ -x "$APP_DIR/patch_s4me_search.py" ]; then
    python3 "$APP_DIR/patch_s4me_search.py" >>"$LOG" 2>&1 || true
fi

# Clear stale key grabs from an earlier session.
pkill -f "$APP_DIR/esc-quit2.py" 2>/dev/null || true
pkill -f "$APP_DIR/mode-menu.py" 2>/dev/null || true
pkill -f "$APP_DIR/kodi-panel-status.py" 2>/dev/null || true
pkill -f "$APP_DIR/audio_route.py" 2>/dev/null || true
sleep 0.3

# ------------------------------------------------------------------- mode
menu_rc=0
if [ -x "$APP_DIR/mode-menu.py" ]; then
    python3 "$APP_DIR/mode-menu.py" >>"$LOG" 2>&1
    menu_rc=$?
elif [ -x "$APP_DIR/mode-select.py" ]; then
    KODI_MENU=cli python3 "$APP_DIR/mode-select.py" >>"$LOG" 2>&1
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

AUDIO_BACKEND="PIPEWIRE"
unset KODI_AUDIO_BACKEND
if [ -S "$XDG_RUNTIME_DIR/pipewire-0" ]; then
    AUDIO_BACKEND="PIPEWIRE"
elif [ -S "$XDG_RUNTIME_DIR/pulse/native" ] || [ -n "${PULSE_SERVER:-}" ]; then
    AUDIO_BACKEND="PULSE"
    export KODI_AUDIO_BACKEND="pulseaudio"
else
    AUDIO_BACKEND="ALSA"
    export KODI_AUDIO_BACKEND="alsa"
fi

# Prepare PipeWire/Pulse audio routing before writing guisettings.xml so the
# HDMI card profile is active and the actual sink name is known.
CHOSEN_SINK=""
if [ "$AUDIO_BACKEND" != "ALSA" ] && [ -x "$APP_DIR/audio_route.py" ]; then
    CHOSEN_SINK=$(python3 "$APP_DIR/audio_route.py" setup "$MODE" "$AUDIO_BACKEND" 2>>"$LOG" || true)
fi

if [ "$MODE" = 1 ]; then
    [ -n "$CHOSEN_SINK" ] && HDMI_SINK="$CHOSEN_SINK"
else
    [ -n "$CHOSEN_SINK" ] && ANALOG_SINK="$CHOSEN_SINK"
fi

if [ "$AUDIO_BACKEND" = "ALSA" ]; then
    HDMI_DEV="ALSA:hdmi:CARD=vc4hdmi,DEV=0"
    ANALOG_DEV="ALSA:default"
elif [ "$AUDIO_BACKEND" = "PULSE" ]; then
    HDMI_DEV="PULSE:$HDMI_SINK"
    ANALOG_DEV="PULSE:$ANALOG_SINK"
else
    HDMI_DEV="PIPEWIRE:$HDMI_SINK|Built-in Audio Digital Stereo (HDMI)"
    ANALOG_DEV="PIPEWIRE:$ANALOG_SINK|Built-in Audio Stereo"
fi
case "$MODE" in
    1) MONITOR="HDMI-A-1"; AUDIO="$HDMI_DEV"; LABEL="TV / HDMI audio" ;;
    2) MONITOR="HDMI-A-1"; AUDIO="$ANALOG_DEV"; LABEL="Monitor + Cardputer audio" ;;
    3) MONITOR="SPI-1"; AUDIO="$ANALOG_DEV"; LABEL="Standalone (panel)" ;;
esac
export KODI_MONITOR="$MONITOR"
log "Audio backend: $AUDIO_BACKEND, target: $AUDIO"

# --------------------------------------------------------------- profile
# HDMI modes (1 & 2): keep the TV/monitor active; the Cardputer internal panel
# enters standby after 1 minute via esc-quit2.py.
# Mode 3 (internal panel): keep the Cardputer panel awake with no standby.
python3 - "$DATA_DIR/profile/.kodi/userdata/guisettings.xml" "$MONITOR" "$AUDIO" "$MODE" <<'PY'
import os
import re
import sys

path, monitor, audio, mode = sys.argv[1:]
try:
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
except OSError:
    text = ""
if "</settings>" not in text:
    text = '<settings version="2">\n</settings>\n'

values = {
    "videoscreen.monitor": monitor,
    "videoscreen.noofbuffers": "2",
    "videoscreen.limitguisize": "3",
    "videoscreen.blankdisplays": "false",
    "videoplayer.adjustrefreshrate": "0",
    "videoplayer.useprimedecoder": "true",
    "videoplayer.hqscalers": "0",
    "screensaver.mode": "",
    "screensaver.time": "10",
    "screensaver.disableforaudio": "true",
    "screensaver.usedimonpause": "false",
    "filecache.buffermode": "1",
    "filecache.memorysize": "16",
    "filecache.readfactor": "300",
    "audiooutput.audiodevice": audio,
    "audiooutput.passthroughdevice": audio,
    "services.webserver": "true",
    "services.webserverport": "8081",
    "services.webserverauthentication": "false",
    "services.esenabled": "true",
    "services.esport": "9777",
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
os.makedirs(os.path.dirname(path), exist_ok=True)
tmp_path = path + ".tmp"
with open(tmp_path, "w", encoding="utf-8") as handle:
    handle.write(text)
os.replace(tmp_path, path)
PY

# ---------------------------------------------------------------- audio
if [ "$AUDIO_BACKEND" != "ALSA" ] && [ ! -x "$APP_DIR/audio_route.py" ] && command -v pactl >/dev/null 2>&1; then
    if [ "$MODE" = 1 ]; then
        pactl set-default-sink "$HDMI_SINK" >/dev/null 2>&1 || true
        pactl set-sink-mute "$HDMI_SINK" 0 >/dev/null 2>&1 || true
        pactl set-sink-volume "$HDMI_SINK" 100% >/dev/null 2>&1 || true
        pactl set-sink-mute "$ANALOG_SINK" 1 >/dev/null 2>&1 || true
    else
        pactl set-default-sink "$ANALOG_SINK" >/dev/null 2>&1 || true
        pactl set-sink-mute "$ANALOG_SINK" 0 >/dev/null 2>&1 || true
        pactl set-sink-mute "$HDMI_SINK" 1 >/dev/null 2>&1 || true
    fi
fi

# Keep audio locked to TV (mode 1) or Cardputer (mode 2) even if vc4-hdmi only
# creates its PipeWire sink after Kodi performs the HDMI DRM modeset.
if [ "$AUDIO_BACKEND" != "ALSA" ] && [ "$MODE" != 3 ] && [ -x "$APP_DIR/audio_route.py" ]; then
    python3 "$APP_DIR/audio_route.py" watch "$MODE" "$AUDIO_BACKEND" >>"$LOG" 2>&1 &
    AUDIO_PID=$!
fi

# A desktop compositor owns DRM and input; keep DISPLAY for Kodi and skip
# the private mount namespace. On gh0st, force the DRM/GBM path instead.
unset KODI_HDMI_NS KODI_USERNS KODI_HIDE_DRM
if [ "$GUI_SESSION" = yes ]; then
    export KODI_NO_ISOLATION=1
else
    unset DISPLAY WAYLAND_DISPLAY
fi

# The panel legend only makes sense when no compositor writes to the framebuffer.
HAS_FB=no
for fb_cand in \
    "${KODI_FB:-}" \
    "${APPLAUNCH_LINUX_FBDEV_DEVICE:-}" \
    "${LV_LINUX_FBDEV_DEVICE:-}" \
    /dev/fb_lcd /dev/fb0 /dev/fb1; do
    if [ -n "$fb_cand" ] && [ -e "$fb_cand" ]; then
        HAS_FB=yes
        break
    fi
done
if [ "$GUI_SESSION" != yes ] && [ "$MODE" != 3 ] && \
   [ -x "$APP_DIR/kodi-panel-status.py" ] && [ "$HAS_FB" = yes ]; then
    KODI_MODE="$MODE" KODI_LABEL="$LABEL" python3 "$APP_DIR/kodi-panel-status.py" >>"$LOG" 2>&1 &
    STATUS_PID=$!
fi

if [ -x "$APP_DIR/esc-quit2.py" ]; then
    KODI_MODE="$MODE" KODI_PANEL_STANDBY="${KODI_PANEL_STANDBY:-60}" \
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
