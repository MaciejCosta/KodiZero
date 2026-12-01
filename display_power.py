#!/usr/bin/env python3
"""Keep the Cardputer panel bright and wake it when a key is pressed.

Writes only to sysfs files that are already writable by the user. An existing
passwordless sudo rule is used only if the kernel denies direct access; the
script never prompts for a password and never changes system configuration.
"""

import glob
import os
import shlex
import shutil
import subprocess

FB_BLANK_GLOB = "/sys/class/graphics/fb*/blank"

_sudo_checked = False
_sudo_ok = False


def _read(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def _write(path, value):
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(str(value))
        return True
    except OSError:
        return False


def _sudo_available():
    global _sudo_checked, _sudo_ok
    if not _sudo_checked:
        _sudo_checked = True
        _sudo_ok = (
            shutil.which("sudo") is not None
            and subprocess.call(
                ["sudo", "-n", "true"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ) == 0
        )
    return _sudo_ok


def panel_on():
    """Set every writable backlight to its full brightness."""
    changed = False
    for root in glob.glob("/sys/class/backlight/*"):
        maximum = _read(os.path.join(root, "max_brightness"))
        path = os.path.join(root, "brightness")
        if maximum.isdigit() and _write(path, maximum):
            changed = True
    return changed


def unblank():
    """Unblank writable framebuffers, using sudo only if already allowed."""
    paths = glob.glob(FB_BLANK_GLOB)
    for path in paths:
        if _write(path, 0):
            return True
    if paths and _sudo_available():
        command = " && ".join(
            f"echo 0 > {shlex.quote(path)}" for path in paths
        )
        subprocess.call(
            ["sudo", "-n", "sh", "-c", command],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    return False


def wake_display():
    panel_on()
    unblank()


def main():
    wake_display()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
