#!/usr/bin/env python3
"""Key legend shown on the Cardputer panel while Kodi runs on HDMI.

Does not touch the keyboard: esc-quit2.py owns /dev/input/event4.
"""

import glob
import os
import signal
import sys
import time

from PIL import Image, ImageDraw, ImageFont


def default_fb():
    env = os.environ.get("KODI2_FB")
    if env:
        return env
    link = "/dev/fb_lcd"
    if os.path.islink(link) or os.path.exists(link):
        return os.path.realpath(link)
    for path in sorted(glob.glob("/sys/class/graphics/fb*/name")):
        try:
            with open(path, encoding="utf-8") as handle:
                name = handle.read().strip().lower()
        except OSError:
            continue
        if "panel" in name or "lcd" in name:
            return "/dev/" + os.path.basename(os.path.dirname(path))
    return "/dev/fb0"


FB = os.environ.get("KODI2_FB") or default_fb()
MODE = os.environ.get("KODI2_MODE", "1")
LABEL = os.environ.get("KODI2_LABEL", "TV / HDMI audio")
WIDTH, HEIGHT = 320, 170

FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def rgb565(data):
    out = bytearray()
    for r, g, b in data:
        value = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
        out.append(value & 0xFF)
        out.append(value >> 8)
    return bytes(out)


class Screen:
    def __init__(self):
        self.fd = os.open(FB, os.O_RDWR)
        self.original = os.read(self.fd, WIDTH * HEIGHT * 2)

    def draw_bytes(self, pixels):
        os.lseek(self.fd, 0, os.SEEK_SET)
        os.write(self.fd, pixels)

    def restore(self):
        os.lseek(self.fd, 0, os.SEEK_SET)
        os.write(self.fd, self.original)
        os.close(self.fd)


def render():
    img = Image.new("RGB", (WIDTH, HEIGHT), (8, 10, 14))
    d = ImageDraw.Draw(img)
    bold = font(FONT_BOLD, 13)
    row = font(FONT_BOLD, 12)
    small = font(FONT_REG, 9)
    info = font(FONT_REG, 10)

    d.rectangle((0, 0, WIDTH - 1, 19), fill=(18, 42, 78))
    d.text((8, 3), "KODI 2 - RUNNING", font=bold, fill=(235, 240, 250))
    d.rectangle((3, 25, WIDTH - 4, 56), fill=(28, 72, 132))
    d.text((9, 27), f"MODE {MODE}: {LABEL}", font=row, fill=(245, 248, 255))
    d.text((9, 43), "Video and Kodi GUI are on HDMI.", font=small, fill=(205, 218, 240))

    lines = [
        "F/Z/X/C = arrows",
        "OK = select    Canc = back",
        "fn+S / fn+D = volume",
        "",
        "HOLD ESC 3s TO EXIT",
    ]
    y = 66
    for text in lines:
        if text.startswith("HOLD"):
            d.rectangle((3, y - 2, WIDTH - 4, y + 14), fill=(110, 35, 35))
            d.text((8, y), text, font=info, fill=(255, 225, 220))
        elif text:
            d.text((10, y), text, font=info, fill=(195, 205, 225))
        y += 18 if text else 10

    d.line((0, 132, WIDTH, 132), fill=(60, 70, 90))
    d.text((6, 136), "Cardputer panel stays on this screen.", font=small, fill=(150, 165, 190))
    d.text((6, 149), "Hold ESC for 3 seconds to quit Kodi.", font=small, fill=(150, 165, 190))
    return img


def main():
    screen = Screen()
    running = True

    def stop(_signum, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    # Convert once; the loop only writes cached bytes.
    pixels = rgb565(render().getdata())
    try:
        while running:
            screen.draw_bytes(pixels)
            time.sleep(0.5)
    finally:
        screen.restore()
    return 0


if __name__ == "__main__":
    sys.exit(main())
