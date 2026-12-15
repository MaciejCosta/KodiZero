#!/usr/bin/env python3
"""Control the Cardputer panel backlight (wake / standby).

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
BACKLIGHT_GLOB = "/sys/class/backlight/*"

_sudo_checked = False
_sudo_ok = False
_saved_brightness = {}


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


def is_panel_on():
    """Return True if any backlight reports a non-zero brightness (or none exist)."""
    roots = glob.glob(BACKLIGHT_GLOB)
    if not roots:
        return True
    for root in roots:
        val = _read(os.path.join(root, "brightness"))
        if val.isdigit() and int(val) > 0:
            return True
    return False


def panel_off():
    """Turn off the Cardputer panel backlight (standby), remembering brightness."""
    changed = False
    for root in glob.glob(BACKLIGHT_GLOB):
        path = os.path.join(root, "brightness")
        current = _read(path)
        if current.isdigit() and int(current) > 0:
            _saved_brightness[root] = current
        if _write(path, 0):
            changed = True
    return changed


def panel_on():
    """Restore every writable backlight to its saved or maximum brightness."""
    changed = False
    for root in glob.glob(BACKLIGHT_GLOB):
        maximum = _read(os.path.join(root, "max_brightness"))
        target = _saved_brightness.get(root) or maximum
        path = os.path.join(root, "brightness")
        if target and target.isdigit() and int(target) > 0 and _write(path, target):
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
