#!/usr/bin/env python3
"""Virtual keyboard for Kodi 2.

The Cardputer sends the right Linux key codes; esc-quit2.py grabs event4
and forwards every key here so Kodi also gets a full keyboard.

F/Z/X/C become arrows outside text entry and stay letters while typing.
Modifiers are sent as real down/up events.
"""

import fcntl
import os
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

EVENT = struct.Struct("llHHi")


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
                b"Cardputer Kodi2 keys", 0,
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
