#!/usr/bin/env python3
"""ESC-hold, physical key forwarding, and panel standby daemon for Kodi."""

import fcntl
import glob
import json
import os
import select
import struct
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from cardputer_keys2 import (
        ARROW_MAP,
        MODIFIER_KEYS,
        KodiEventKeyboard,
        VirtualKeyboard,
    )
except Exception:
    ARROW_MAP = {}
    MODIFIER_KEYS = set()
    KodiEventKeyboard = None
    VirtualKeyboard = None

try:
    from display_power import panel_off, panel_on, wake_display
except Exception:
    def panel_off():
        return False

    def panel_on():
        return False

    def wake_display():
        return None

DATA_DIR = (
    os.environ.get("KODI_DIR") or os.environ.get("KODI_DATA")
    or os.environ.get("KODI_HOME")
    or os.path.join(os.path.expanduser("~"), "kodi")
)


def find_device():
    for var in (
        "KODI_ESC_DEVICE",
        "APPLAUNCH_LINUX_KEYBOARD_DEVICE",
        "LV_LINUX_KEYBOARD_DEVICE",
    ):
        env = os.environ.get(var)
        if env and os.path.exists(env):
            return env
    link = "/dev/input/cardputer-zero-internal"
    if os.path.islink(link) or os.path.exists(link):
        real = os.path.realpath(link)
        if os.path.exists(real):
            return real
    candidates = []
    for path in sorted(glob.glob("/sys/class/input/event*/device/name")):
        try:
            with open(path, encoding="utf-8") as handle:
                name = handle.read().strip().lower()
        except OSError:
            continue
        dev = "/dev/input/" + path.split("/")[4]
        if not os.path.exists(dev):
            continue
        candidates.append((dev, name))
    for dev, name in candidates:
        if any(tok in name for tok in ("tca8418", "cardputer", "gh0st app keyboard", "keypad")):
            if "cardputer kodi keys" not in name:
                return dev
    for dev, name in candidates:
        if "keyboard" in name and not any(
            bad in name for bad in ("hdmi", "headphone", "gpio_ir", "ir_recv", "cardputer kodi keys")
        ):
            return dev
    return "/dev/input/event4"


DEVICE = find_device()
HOLD = float(os.environ.get("KODI_ESC_HOLD", "2"))
URL = os.environ.get("KODI_ESC_URL", "http://127.0.0.1:8081/jsonrpc")
ES_PORT = int(os.environ.get("KODI_ES_PORT", "9777"))
MODE = os.environ.get("KODI_MODE", "1").strip()
PANEL_STANDBY = float(os.environ.get("KODI_PANEL_STANDBY", "60"))
LOG = os.path.join(DATA_DIR, "profile", ".kodi", "temp", "kodi.log")
GUI = os.environ.get("KODI_GUI", "no").lower() in ("1", "yes", "true", "y")
KEY_BACKEND = os.environ.get("KODI_KEY_BACKEND", "eventserver").lower()

EV_KEY = 1
KEY_ESC = 1
KEY_BACKSPACE = 14
KEY_DELETE = 111
KEY_VOLUMEDOWN = 114
KEY_VOLUMEUP = 115
REPEAT_KEYS = {
    33, 44, 45, 46,        # F/Z/X/C (arrows or letters)
    103, 105, 106, 108,    # Arrow keys
    KEY_BACKSPACE,
    KEY_DELETE,
    KEY_VOLUMEDOWN,
    KEY_VOLUMEUP,
}
EVENT = struct.Struct("llHHi")
EVENT_SIZE = EVENT.size
EVIOCGRAB = 0x40044590
DEBUG = os.environ.get("KODI_DEBUG", "") == "1"
WINDOW_KEYBOARD = 10103
QUIT_WAIT = 60
SHUTDOWN_GRACE = 20
TERM_WAIT = 20
_window_cache = (0.0, False)


def log(message):
    print(f"esc-quit2: {message}", flush=True)


def typing_mode():
    global _window_cache
    now = time.monotonic()
    if now - _window_cache[0] < 0.35:
        return _window_cache[1]
    result = False
    try:
        body = json.dumps({
            "jsonrpc": "2.0",
            "method": "GUI.GetProperties",
            "params": {"properties": ["currentwindow"]},
            "id": 1,
        }).encode()
        request = urllib.request.Request(
            URL, data=body, headers={"Content-Type": "application/json"}
        )
        data = json.loads(urllib.request.urlopen(request, timeout=0.5).read())
        window = data.get("result", {}).get("currentwindow", {})
        result = window.get("id") == WINDOW_KEYBOARD
    except Exception:
        pass
    _window_cache = (now, result)
    return result


def map_key(code, typing=False):
    if code in ARROW_MAP and not typing:
        return ARROW_MAP[code]
    return code


def kodi_running():
    return subprocess.call(
        ["pgrep", "-x", "kodi.bin"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) == 0


def quit_kodi():
    body = json.dumps(
        {"jsonrpc": "2.0", "method": "Application.Quit", "id": 1}
    ).encode()
    request = urllib.request.Request(
        URL, data=body, headers={"Content-Type": "application/json"}
    )
    try:
        urllib.request.urlopen(request, timeout=3).read()
        return True
    except Exception as exc:
        log(f"JSON-RPC unavailable ({exc}); sending SIGTERM")
        return False


def log_offset():
    try:
        return os.path.getsize(LOG)
    except OSError:
        return 0


def shutdown_done(offset):
    try:
        with open(LOG, "rb") as handle:
            handle.seek(offset)
            return b"Application stopped" in handle.read()
    except OSError:
        return False


def try_grab(fd, grabbed):
    if grabbed:
        return True
    try:
        fcntl.ioctl(fd, EVIOCGRAB, struct.pack("i", 1))
        log("keyboard grab acquired")
        return True
    except OSError:
        return False


def release_grab(fd):
    try:
        fcntl.ioctl(fd, EVIOCGRAB, struct.pack("i", 0))
    except OSError:
        pass


def wait_for_exit(offset, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not kodi_running():
            log("Kodi closed.")
            return True
        if shutdown_done(offset):
            # PipeWire may take a moment to release the audio loop.
            grace = time.monotonic() + SHUTDOWN_GRACE
            while time.monotonic() < grace:
                if not kodi_running():
                    log("Kodi closed.")
                    return True
                time.sleep(0.2)
            return False
        time.sleep(0.2)
    return False


def wait_process(timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not kodi_running():
            log("Kodi closed.")
            return True
        time.sleep(0.2)
    return False


def make_keyboard():
    if GUI:
        log("desktop session: ESC-hold only; no key grab or remap")
        return None
    if KEY_BACKEND == "uinput" and VirtualKeyboard is not None:
        try:
            kb = VirtualKeyboard()
            log("full keyboard active (uinput); F/Z/X/C = arrows (letters while typing)")
            return kb
        except Exception as exc:
            log(f"uinput unavailable ({exc}); falling back to EventServer")
    if KodiEventKeyboard is not None:
        try:
            kb = KodiEventKeyboard(port=ES_PORT)
            log(f"full keyboard active (EventServer :{ES_PORT}); F/Z/X/C = arrows (letters while typing)")
            return kb
        except Exception as exc:
            log(f"EventServer keyboard unavailable: {exc}")
    if VirtualKeyboard is not None:
        try:
            kb = VirtualKeyboard()
            log("full keyboard active (uinput); F/Z/X/C = arrows (letters while typing)")
            return kb
        except Exception as exc:
            log(f"key remap unavailable: {exc}")
    return None


def main():
    try:
        fd = os.open(DEVICE, os.O_RDONLY | os.O_NONBLOCK)
    except OSError as exc:
        log(f"cannot open {DEVICE}: {exc}")
        return 1

    keyboard = make_keyboard()
    hdmi_standby = (not GUI) and (MODE in ("1", "2")) and (PANEL_STANDBY > 0)
    keep_panel_awake = (not GUI) and (MODE == "3")

    if hdmi_standby:
        log(f"listening on {DEVICE}, hold {HOLD:g}s, panel standby {PANEL_STANDBY:g}s")
    elif keep_panel_awake:
        log(f"listening on {DEVICE}, hold {HOLD:g}s, panel standby disabled (mode 3)")
    else:
        log(f"listening on {DEVICE}, hold {HOLD:g}s")

    pressed_at = None
    grabbed = False
    last_grab = 0.0
    last_activity = time.monotonic()
    last_keepalive = time.monotonic()
    panel_asleep = False

    try:
        while True:
            now = time.monotonic()
            if not GUI and now - last_grab > 2:
                grabbed = try_grab(fd, grabbed)
                last_grab = now

            if hdmi_standby and not panel_asleep and now - last_activity >= PANEL_STANDBY:
                if panel_off():
                    panel_asleep = True
                    log("Cardputer panel entered standby.")
            elif keep_panel_awake and now - last_keepalive >= 20.0:
                panel_on()
                last_keepalive = now

            if hasattr(keyboard, "ping"):
                keyboard.ping()

            try:
                ready, _, _ = select.select([fd], [], [], 0.2)
            except InterruptedError:
                continue

            if ready:
                try:
                    data = os.read(fd, EVENT_SIZE * 64)
                except BlockingIOError:
                    data = b""
                for offset in range(0, len(data) - EVENT_SIZE + 1, EVENT_SIZE):
                    _, _, etype, code, value = EVENT.unpack_from(data, offset)
                    if etype != EV_KEY:
                        continue
                    if value in (1, 2):
                        last_activity = now
                        if panel_asleep:
                            wake_display()
                            panel_asleep = False
                            log("Cardputer panel woke on key press.")
                        elif keep_panel_awake:
                            panel_on()
                    if code == KEY_ESC:
                        if value == 1:
                            pressed_at = now
                        elif value == 0:
                            if pressed_at is not None and now - pressed_at < 0.5:
                                if keyboard is not None:
                                    keyboard.press(KEY_ESC)
                            pressed_at = None
                    elif keyboard is not None and value in (1, 2):
                        if code in MODIFIER_KEYS:
                            if value == 1:
                                keyboard.down(code)
                                if DEBUG:
                                    print(f"mod down src={code}", flush=True)
                            continue
                        if value == 2 and code not in REPEAT_KEYS:
                            continue
                        typing = typing_mode() if code in ARROW_MAP else False
                        out = map_key(code, typing)
                        if DEBUG:
                            print(f"key src={code} -> {out} typing={typing}", flush=True)
                        keyboard.press(out)
                    elif keyboard is not None and value == 0 and code in MODIFIER_KEYS:
                        keyboard.up(code)
                        if DEBUG:
                            print(f"mod up src={code}", flush=True)

            if pressed_at is not None and now - pressed_at >= HOLD:
                log("ESC held: quitting Kodi.")
                wake_display()
                panel_asleep = False
                marker_offset = log_offset()
                if not quit_kodi():
                    subprocess.call(["pkill", "-TERM", "-x", "kodi.bin"])
                    if wait_process(TERM_WAIT):
                        return 0
                if wait_for_exit(marker_offset, QUIT_WAIT):
                    return 0
                log("Kodi did not exit: sending SIGTERM")
                subprocess.call(["pkill", "-TERM", "-x", "kodi.bin"])
                if wait_process(TERM_WAIT):
                    return 0
                log("Kodi still running after SIGTERM")
                return 0
    finally:
        if panel_asleep or hdmi_standby:
            wake_display()
        if keyboard is not None:
            keyboard.close()
        if not GUI:
            release_grab(fd)
        os.close(fd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
