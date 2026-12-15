#!/usr/bin/env python3
"""Keyboard forwarding backends for Kodi on Cardputer Zero.

Primary backend (KodiEventKeyboard): sends key events directly to Kodi's local
EventServer (UDP 127.0.0.1:9777). This works inside gh0st's bwrap sandbox
(--tmpfs /dev/input) and requires no /dev/uinput permissions.

Fallback backend (VirtualKeyboard): uinput virtual keyboard for non-sandboxed
environments when explicitly requested.

F/Z/X/C become arrows outside text entry and stay letters while typing.
"""

import fcntl
import os
import socket
import struct
import time

EV_KEY = 1
EV_SYN = 0
UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
UI_DEV_SETUP = 0x405C5503
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502
BUS_USB = 0x03

ARROW_MAP = {
    33: 103,  # F -> Up
    44: 105,  # Z -> Left
    45: 108,  # X -> Down
    46: 106,  # C -> Right
}
SOURCE_MAP = ARROW_MAP

MODIFIER_KEYS = {29, 42, 54, 56}
SHIFT_KEYS = {42, 54}

EVENT = struct.Struct("llHHi")

# Linux evdev keycode -> Kodi EventServer "KB" button name (XBMCKEYTABLE).
EVDEV_TO_KB = {
    1: "escape",
    2: "one",
    3: "two",
    4: "three",
    5: "four",
    6: "five",
    7: "six",
    8: "seven",
    9: "eight",
    10: "nine",
    11: "zero",
    12: "minus",
    13: "equals",
    14: "backspace",
    15: "tab",
    16: "q",
    17: "w",
    18: "e",
    19: "r",
    20: "t",
    21: "y",
    22: "u",
    23: "i",
    24: "o",
    25: "p",
    # Cardputer Sym keycodes (tca8418_keypad_m5stack_keymap.map)
    26: "exclaim",
    27: "at",
    28: "return",
    30: "a",
    31: "s",
    32: "d",
    33: "f",
    34: "g",
    35: "h",
    36: "j",
    37: "k",
    38: "l",
    39: "hash",
    40: "dollar",
    41: "percent",
    43: "caret",
    44: "z",
    45: "x",
    46: "c",
    47: "v",
    48: "b",
    49: "n",
    50: "m",
    51: "ampersand",
    52: "asterisk",
    53: "leftparen",
    55: "tilde",
    57: "space",
    69: "grave",
    70: "underscore",
    71: "minus",
    72: "plus",
    73: "equals",
    74: "leftbracket",
    75: "rightbracket",
    76: "leftbrace",
    77: "rightbrace",
    79: "semicolon",
    80: "colon",
    81: "quote",
    82: "doublequote",
    83: "less",
    85: "greater",
    86: "backslash",
    89: "pipe",
    90: "comma",
    91: "period",
    92: "slash",
    93: "question",
    94: "rightparen",
    102: "home",
    103: "up",
    104: "pageup",
    105: "left",
    106: "right",
    107: "end",
    108: "down",
    109: "pagedown",
    111: "backspace",  # Canc -> Back in menus, Backspace while typing
    113: "volume_mute",
    114: "volume_down",
    115: "volume_up",
    163: "next_track",
    164: "play_pause",
    165: "prev_track",
}

SHIFTED_KB = {
    2: "exclaim",
    3: "at",
    4: "hash",
    5: "dollar",
    6: "percent",
    7: "caret",
    8: "ampersand",
    9: "asterisk",
    10: "leftparen",
    11: "rightparen",
    12: "underscore",
    13: "plus",
}

PT_HELO = 0x01
PT_BYE = 0x02
PT_BUTTON = 0x03
PT_PING = 0x0A
# Kodi EventPacket.h button flags:
BTN_USE_NAME = 0x01
BTN_DOWN = 0x02
BTN_UP = 0x04
BTN_USE_AMOUNT = 0x08
BTN_QUEUE = 0x10
BTN_NO_REPEAT = 0x20


class KodiEventKeyboard:
    """Forward Cardputer keys to Kodi via its built-in localhost EventServer."""

    def __init__(self, host="127.0.0.1", port=9777, name="CardputerZero"):
        self.addr = (host, int(port))
        self.name = name.encode("utf-8")
        self.uid = (os.getpid() ^ 0x4350304B) & 0xFFFFFFFF
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.held = set()
        self.last_helo = 0.0
        self.last_activity = 0.0

    def _send_packet(self, ptype, payload):
        hdr = struct.pack(
            "!4sBBHIIHI10s",
            b"XBMC",
            2,
            0,
            ptype,
            1,
            1,
            len(payload),
            self.uid,
            b"\x00" * 10,
        )
        try:
            self.sock.sendto(hdr + payload, self.addr)
        except OSError:
            pass

    def _ensure_helo(self):
        now = time.monotonic()
        # Kodi EventServer drops idle clients after 60s; refresh periodically.
        if now - self.last_activity > 25.0 or self.last_helo == 0.0:
            payload = self.name + b"\x00" + struct.pack("!BHII", 0, 0, 0, 0)
            self._send_packet(PT_HELO, payload)
            self.last_helo = now
            time.sleep(0.05)
        self.last_activity = now

    def ping(self):
        now = time.monotonic()
        if self.last_helo > 0.0 and now - self.last_activity > 25.0:
            self._send_packet(PT_PING, b"")
            self.last_activity = now

    def _kb_name(self, code):
        if self.held & SHIFT_KEYS and code in SHIFTED_KB:
            return SHIFTED_KB[code]
        return EVDEV_TO_KB.get(code)

    def down(self, code):
        self.held.add(code)

    def up(self, code):
        self.held.discard(code)

    def press(self, code, hold=0.0):
        name = self._kb_name(code)
        if not name:
            return
        self._ensure_helo()
        raw = b"KB\x00" + name.encode("ascii") + b"\x00"
        # Single non-repeating queued press + explicit empty release packet
        # (matches Kodi's EventClient.cpp / xbmcclient.py protocol).
        p_down = struct.pack(
            "!HHH", 0, BTN_USE_NAME | BTN_DOWN | BTN_QUEUE | BTN_NO_REPEAT, 0
        ) + raw
        p_up = struct.pack("!HHH", 0, BTN_UP, 0) + b"\x00\x00"
        self._send_packet(PT_BUTTON, p_down)
        if hold > 0:
            time.sleep(hold)
        self._send_packet(PT_BUTTON, p_up)

    def close(self):
        if self.last_helo > 0.0:
            self._send_packet(PT_BYE, b"")
        try:
            self.sock.close()
        except OSError:
            pass
        self.held.clear()


class VirtualKeyboard:
    def __init__(self):
        self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        self.held = set()
        try:
            fcntl.ioctl(self.fd, UI_SET_EVBIT, EV_KEY)
            for code in range(1, 256):
                fcntl.ioctl(self.fd, UI_SET_KEYBIT, code)
            setup = struct.pack(
                "HHHH80sI",
                BUS_USB, 0x1A86, 0x5344, 2,
                b"Cardputer Kodi keys", 0,
            )
            fcntl.ioctl(self.fd, UI_DEV_SETUP, setup)
            fcntl.ioctl(self.fd, UI_DEV_CREATE)
        except Exception:
            os.close(self.fd)
            self.fd = None
            raise

    def _emit(self, code, value):
        if self.fd is None:
            return
        os.write(self.fd, EVENT.pack(0, 0, EV_KEY, code, value))
        os.write(self.fd, EVENT.pack(0, 0, EV_SYN, 0, 0))

    def down(self, code):
        if self.fd is None or code in self.held:
            return
        self._emit(code, 1)
        self.held.add(code)

    def up(self, code):
        if self.fd is None or code not in self.held:
            return
        self._emit(code, 0)
        self.held.discard(code)

    def press(self, code, hold=0.06):
        # Kodi can miss zero-duration press events.
        if self.fd is None:
            return
        self._emit(code, 1)
        time.sleep(hold)
        self._emit(code, 0)
        time.sleep(0.02)

    def close(self):
        if self.fd is not None:
            for code in list(self.held):
                self.up(code)
            try:
                fcntl.ioctl(self.fd, UI_DEV_DESTROY)
            except OSError:
                pass
            os.close(self.fd)
            self.fd = None
