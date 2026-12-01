#!/usr/bin/env python3
"""ESC-hold and physical key daemon for Kodi (JSON-RPC port 8081)."""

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
    from cardputer_keys2 import ARROW_MAP, MODIFIER_KEYS, VirtualKeyboard
except Exception:
    ARROW_MAP = {}
    MODIFIER_KEYS = set()
    VirtualKeyboard = None

try:
    from display_power import wake_display
except Exception:
    def wake_display():
        return None

DATA_DIR = (
    os.environ.get("KODI_DIR") or os.environ.get("KODI_DATA")
    or os.environ.get("KODI_HOME")
    or os.path.join(os.path.expanduser("~"), "kodi")
)


def find_device():
    env = os.environ.get("KODI_ESC_DEVICE")
    if env:
        return env
    if os.path.exists("/dev/input/event4"):
        return "/dev/input/event4"
    for path in sorted(glob.glob("/sys/class/input/event*/device/name")):
        try:
            with open(path, encoding="utf-8") as handle:
                name = handle.read().strip().lower()
        except OSError:
            continue
        if "cardputer" in name or "keyboard" in name:
            return "/dev/input/" + path.split("/")[4]
    return "/dev/input/event4"


DEVICE = find_device()
HOLD = float(os.environ.get("KODI_ESC_HOLD", "3"))
URL = os.environ.get("KODI_ESC_URL", "http://127.0.0.1:8081/jsonrpc")
LOG = os.path.join(DATA_DIR, "profile", ".kodi", "temp", "kodi.log")
GUI = os.environ.get("KODI_GUI", "no").lower() in ("1", "yes", "true", "y")

EV_KEY = 1
KEY_ESC = 1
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
    if now - _window_cache[0] < 0.5:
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
        data = json.loads(urllib.request.urlopen(request, timeout=1).read())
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


def main():
    try:
        fd = os.open(DEVICE, os.O_RDONLY | os.O_NONBLOCK)
    except OSError as exc:
        log(f"cannot open {DEVICE}: {exc}")
        return 1

    keyboard = None
    if not GUI and VirtualKeyboard is not None:
        try:
            keyboard = VirtualKeyboard()
            log("full keyboard active; F/Z/X/C = arrows (letters while typing)")
        except Exception as exc:
            log(f"key remap unavailable: {exc}")
    elif GUI:
        # The compositor owns the keyboard; only ESC-hold is handled here.
        log("desktop session: ESC-hold only; no key grab or remap")

    log(f"listening on {DEVICE}, hold {HOLD:g}s")
    pressed_at = None
    grabbed = False
    last_grab = 0.0

    try:
        while True:
            now = time.monotonic()
            if not GUI and now - last_grab > 2:
                grabbed = try_grab(fd, grabbed)
                last_grab = now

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
                    if value == 1:
                        wake_display()
                    if code == KEY_ESC:
                        if value == 1:
                            pressed_at = now
                        elif value == 0:
                            pressed_at = None
                    elif keyboard is not None and value == 1:
                        if code in MODIFIER_KEYS:
                            keyboard.down(code)
                            if DEBUG:
                                print(f"mod down src={code}", flush=True)
                            continue
                        typing = typing_mode()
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
        if keyboard is not None:
            keyboard.close()
        if not GUI:
            release_grab(fd)
        os.close(fd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
