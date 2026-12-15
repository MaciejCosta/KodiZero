#!/usr/bin/env python3
"""Kodi mode selector: GUI, framebuffer or text backend.

There is no timeout: Kodi starts only after an explicit user choice.
"""

import fcntl
import glob
import os
import select
import shutil
import struct
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from display_power import panel_off, wake_display
except Exception:
    def panel_off():
        return False

    def wake_display():
        return None

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = ImageDraw = ImageFont = None

WIDTH, HEIGHT = 320, 170
EVENT = struct.Struct("llHHi")
EV_KEY = 1
EVIOCGRAB = 0x40044590

KEY_ESC, KEY_1, KEY_2, KEY_3 = 1, 2, 3, 4
KEY_BACKSPACE = 14
KEY_I, KEY_OK, KEY_CANC = 23, 28, 111
KEY_F, KEY_X = 33, 45
PANEL_STANDBY = float(os.environ.get("KODI_PANEL_STANDBY", "60"))

FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

ROWS = (
    (1, "TV / HDMI audio", "(recommended: TV + CEC remote)"),
    (2, "Monitor + Cardputer audio", "(HDMI video, internal speakers)"),
    (3, "Standalone (not recommended)", "(internal 320x170 panel)"),
)
INFO = (
    "1 TV / HDMI audio (recommended)",
    "   Video and sound from the TV; TV remote via CEC.",
    "2 Monitor + Cardputer audio",
    "   HDMI video, Cardputer speaker, keyboard OK.",
    "3 Standalone (not recommended)",
    "   320x170 internal panel, Cardputer audio.",
    "F/X move, OK select, Canc back, ESC cancel.",
    "fn+S/D volume, ESC hold 2s exits Kodi.",
    "",
    "ADD-ONS",
    "  Need a fix? Ask or share one.",
    "  Installed an add-on? Restart Kodi once.",
)
INFO_FB = (
    "TV: HDMI video + sound, TV remote",
    "Monitor: HDMI video + speakers",
    "Standalone: small panel, no HDMI",
    "F/Z/X/C arrows  OK select",
    "Canc back  ESC 2s quit",
    "",
    "ADD-ONS",
    " Need a fix? Ask or share one.",
    " Installed one? Restart Kodi once.",
)


def data_dir():
    return (
        os.environ.get("KODI_DIR")
        or os.environ.get("KODI_DATA")
        or os.path.join(os.path.expanduser("~"), "kodi")
    )


def config_path():
    return os.path.join(data_dir(), "mode.conf")


def auto_hdmi():
    for path in glob.glob("/sys/class/drm/card*-HDMI-A-1/status"):
        try:
            with open(path, encoding="utf-8") as handle:
                if handle.read().strip() == "connected":
                    return True
        except OSError:
            pass
    return False


def hdmi_override():
    value = os.environ.get("KODI_HDMI", "").lower()
    if value in ("1", "yes", "true", "y"):
        return True
    if value in ("0", "no", "false", "n"):
        return False
    return None


def hdmi_available():
    forced = hdmi_override()
    if forced is not None:
        return forced
    return auto_hdmi()


HDMI_FORCED = hdmi_override() is not None
HDMI = hdmi_available()


def available_modes():
    return (3,) if not HDMI else (1, 2, 3)


def normalize_mode(mode):
    return mode if mode in available_modes() else 3


def read_default():
    try:
        with open(config_path(), encoding="utf-8") as handle:
            value = int(handle.read().strip())
        if value in (1, 2, 3):
            return normalize_mode(value)
    except (OSError, ValueError):
        pass
    return 3 if not HDMI else 1


def save(mode):
    path = config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(f"{mode}\n")


def default_fb():
    for var in ("KODI_FB", "APPLAUNCH_LINUX_FBDEV_DEVICE", "LV_LINUX_FBDEV_DEVICE"):
        env = os.environ.get(var)
        if env and os.path.exists(env):
            return os.path.realpath(env)
    link = "/dev/fb_lcd"
    if os.path.islink(link) or os.path.exists(link):
        return os.path.realpath(link)
    for path in sorted(glob.glob("/sys/class/graphics/fb*/name")):
        try:
            with open(path, encoding="utf-8") as handle:
                name = handle.read().strip().lower()
        except OSError:
            continue
        if any(tok in name for tok in ("panel", "lcd", "st7789", "mipi", "dbi")):
            return "/dev/" + os.path.basename(os.path.dirname(path))
    return "/dev/fb0"


FB = default_fb()


def input_device():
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
    if os.path.exists("/dev/input/event4"):
        return "/dev/input/event4"
    return ""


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


# ------------------------------------------------------------------ text
def text_menu(selected):
    """Fallback for SSH sessions and systems without a GUI."""
    state = {"selected": normalize_mode(selected), "info": False}
    while True:
        print("\nKODI - SELECT MODE")
        if not HDMI:
            print("HDMI NOT CONNECTED - modes 1/2 disabled")
        if state["info"]:
            for line in INFO:
                print(line)
        else:
            for number, title, subtitle in ROWS:
                disabled = not HDMI and number != 3
                mark = ">" if number == state["selected"] else " "
                suffix = "  [HDMI NOT CONNECTED]" if disabled else ""
                print(f" {mark} {number}  {title}{suffix}\n      {subtitle}")
        print("1/2/3 direct, F/X move, Enter select, i info, q cancel")
        try:
            answer = input("Choice: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return 2, state["selected"]
        if answer in ("q", "esc", "cancel"):
            return 2, state["selected"]
        if answer == "i":
            state["info"] = not state["info"]
        elif answer in ("f", "up"):
            if HDMI:
                state["selected"] = (state["selected"] - 2) % 3 + 1
        elif answer in ("x", "down"):
            if HDMI:
                state["selected"] = state["selected"] % 3 + 1
        elif answer in ("", "enter", "ok"):
            return 0, state["selected"]
        elif answer in ("1", "2", "3"):
            mode = int(answer)
            if mode not in available_modes():
                print(f"HDMI NOT CONNECTED - mode {mode} disabled")
                continue
            return 0, mode


# -------------------------------------------------------------- external
def dialog_menu(selected):
    """Use a standard dialog when Python GUI bindings are unavailable."""
    selected = normalize_mode(selected)
    rows = tuple(row for row in ROWS if row[0] in available_modes())
    text = "Kodi - select mode"
    if not HDMI:
        text += "\nHDMI not connected: modes 1/2 disabled"
    for tool in ("zenity", "yad"):
        if not shutil.which(tool):
            continue
        cmd = [
            tool, "--list", "--radiolist",
            "--title=Kodi - Select mode", f"--text={text}",
            "--column=Select", "--column=Mode", "--width=440", "--height=300",
        ]
        for number, title, subtitle in rows:
            cmd += [
                "TRUE" if number == selected else "FALSE",
                f"{number} - {title} - {subtitle}",
            ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        except OSError:
            continue
        if proc.returncode != 0:
            return 2, selected
        out = proc.stdout.strip()
        if not out[:1].isdigit():
            return 2, selected
        mode = int(out[0])
        if mode not in available_modes():
            return 2, selected
        return 0, mode

    if shutil.which("kdialog"):
        cmd = ["kdialog", "--title", "Kodi - Select mode", "--radiolist", text]
        for number, title, subtitle in rows:
            cmd += [f"{number} - {title}", subtitle,
                    "on" if number == selected else "off"]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        except OSError:
            proc = None
        if proc is not None and proc.returncode == 0:
            out = proc.stdout.strip()
            if out[:1].isdigit():
                mode = int(out[0])
                if mode in available_modes():
                    return 0, mode
    if not sys.stdin.isatty() and os.path.exists(FB) and Image is not None and input_device():
        return framebuffer_menu(selected)
    return text_menu(selected)


# ------------------------------------------------------------------- gui
def gui_menu(selected):
    """Tk window for X11/Wayland desktops; falls back to a dialog."""
    try:
        import tkinter as tk
    except ImportError:
        return dialog_menu(selected)

    try:
        root = tk.Tk()
    except Exception:
        return dialog_menu(selected)

    selected = normalize_mode(selected)
    result = {"rc": 2, "mode": selected}
    state = {"selected": selected, "info": False, "warning": None}

    root.title("Kodi - Select mode")
    root.resizable(False, False)
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass

    title = tk.Label(
        root, text="KODI - SELECT MODE", font=("DejaVu Sans", 14, "bold"),
        bg="#122a4e", fg="#ebf0fa", pady=6,
    )
    title.pack(fill="x")
    warning = tk.Label(
        root, text="", font=("DejaVu Sans", 9), bg="#6e2323", fg="#ffe1dc",
    )
    body = tk.Frame(root, padx=8, pady=6)
    body.pack(fill="both", expand=True)
    rows = []
    for index in range(3):
        label = tk.Label(body, anchor="w", padx=8, pady=4,
                         font=("DejaVu Sans", 11))
        label.bind("<Button-1>", lambda _event, m=index + 1: choose(m))
        rows.append(label)
    info_label = tk.Label(body, justify="left", anchor="w",
                          font=("DejaVu Sans Mono", 9))
    footer = tk.Label(
        root,
        text=("1/2/3 direct, F/X move, OK select, i Info, ESC cancel\n"
              "F/Z/X/C arrows, fn+S/D volume, Canc back, ESC hold 2s quit"),
        justify="left", font=("DejaVu Sans", 8), pady=6,
    )
    footer.pack(fill="x")

    def render():
        if state["warning"]:
            warning.configure(text=state["warning"])
            warning.pack(fill="x")
        else:
            warning.pack_forget()
        if state["info"]:
            for label in rows:
                label.pack_forget()
            info_label.configure(text="\n".join(INFO))
            info_label.pack(fill="both", expand=True)
        else:
            info_label.pack_forget()
            for label in rows:
                label.pack_forget()
            for index, label in enumerate(rows):
                number, name, subtitle = ROWS[index]
                disabled = number not in available_modes()
                active = number == state["selected"] and not disabled
                shown = f"{number}   {name}\n    {subtitle}"
                if disabled:
                    shown += "\n    HDMI NOT CONNECTED"
                label.configure(
                    text=shown,
                    bg="#1c4884" if active else "#141820",
                    fg="#f5f8ff" if active else "#7d8799",
                )
                label.pack(fill="x", pady=2)

    def finish(rc, mode=None):
        result["rc"] = rc
        if mode:
            result["mode"] = mode
        root.quit()

    def choose(mode):
        if not HDMI and mode != 3:
            state["warning"] = f"CONNECT HDMI FOR MODE {mode}"
            render()
            return
        finish(0, mode)

    def on_key(event):
        key = event.keysym.lower()
        if state["warning"]:
            state["warning"] = None
            render()
            return
        if key in ("escape", "delete"):
            if state["info"] and key == "delete":
                state["info"] = False
                render()
            else:
                finish(2)
        elif key in ("1", "2", "3"):
            choose(int(key))
        elif key == "i":
            state["info"] = not state["info"]
            render()
        elif key in ("f", "up"):
            if HDMI:
                state["selected"] = (state["selected"] - 2) % 3 + 1
            render()
        elif key in ("x", "down"):
            if HDMI:
                state["selected"] = state["selected"] % 3 + 1
            render()
        elif key in ("return", "kp_enter"):
            choose(state["selected"])

    root.bind("<Key>", on_key)
    render()
    root.mainloop()
    root.destroy()
    return result["rc"], result["mode"]


# ------------------------------------------------------------ framebuffer
class Screen:
    def __init__(self):
        self.fd = os.open(FB, os.O_RDWR)
        self.original = os.read(self.fd, WIDTH * HEIGHT * 2)

    def draw(self, image):
        os.lseek(self.fd, 0, os.SEEK_SET)
        os.write(self.fd, rgb565(image.getdata()))

    def restore(self):
        os.lseek(self.fd, 0, os.SEEK_SET)
        os.write(self.fd, self.original)
        os.close(self.fd)


def render_fb(screen, selected, info, warning):
    img = Image.new("RGB", (WIDTH, HEIGHT), (8, 10, 14))
    draw = ImageDraw.Draw(img)
    f_title = font(FONT_BOLD, 13)
    f_row = font(FONT_BOLD, 12)
    f_small = font(FONT_REG, 9)
    draw.rectangle((0, 0, WIDTH - 1, 19), fill=(18, 42, 78))
    draw.text((8, 3), "KODI - SELECT MODE", font=f_title, fill=(235, 240, 250))
    if warning:
        draw.rectangle((3, 21, WIDTH - 4, 30), fill=(110, 35, 35))
        draw.text((6, 22), warning, font=f_small, fill=(255, 225, 220))
    if info:
        y = 32 if warning else 23
        for line in INFO_FB:
            draw.text((7, y), line, font=f_small, fill=(200, 210, 230))
            y += 9
    else:
        y = 33
        for number, title, subtitle in ROWS:
            disabled = number not in available_modes()
            active = number == selected and not disabled
            if disabled:
                subtitle = "HDMI NOT CONNECTED"
            draw.rectangle((3, y, WIDTH - 4, y + 28),
                           fill=(28, 72, 132) if active else (20, 24, 32))
            color = (245, 248, 255) if active else (120, 130, 148)
            draw.text((9, y + 1), f"{number}  {title}", font=f_row, fill=color)
            draw.text((25, y + 16), subtitle, font=f_small,
                      fill=(210, 218, 235) if active else (105, 112, 128))
            y += 31
    draw.line((0, 132, WIDTH, 132), fill=(60, 70, 90))
    draw.text((5, 136), "F/X move  OK select  i Info  ESC cancel",
              font=f_small, fill=(200, 210, 230))
    draw.text((5, 147), "Keys: F/Z/X/C arrows, OK select,",
              font=f_small, fill=(170, 180, 200))
    draw.text((5, 158), "fn+S/D volume, Canc back, ESC 2s quit",
              font=f_small, fill=(170, 180, 200))
    screen.draw(img)


def framebuffer_menu(selected):
    device = input_device()
    if not device or Image is None:
        return text_menu(selected)
    try:
        screen = Screen()
        fd = os.open(device, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return text_menu(selected)

    global HDMI
    state = {"selected": normalize_mode(selected), "info": False,
             "warning": None}
    grabbed = False
    asleep = False
    last_activity = time.monotonic()
    last_hdmi_check = last_activity
    render_fb(screen, state["selected"], False, None)
    try:
        try:
            fcntl.ioctl(fd, EVIOCGRAB, struct.pack("i", 1))
            grabbed = True
        except OSError:
            pass
        while True:
            now = time.monotonic()
            if not HDMI_FORCED and now - last_hdmi_check >= 1.0:
                last_hdmi_check = now
                hdmi_now = auto_hdmi()
                if hdmi_now != HDMI:
                    HDMI = hdmi_now
                    state["selected"] = read_default() if HDMI else 3
                    state["warning"] = None
                    if not asleep:
                        render_fb(screen, state["selected"], state["info"], None)
            if PANEL_STANDBY > 0 and not asleep and now - last_activity >= PANEL_STANDBY:
                if panel_off():
                    asleep = True
            try:
                ready, _, _ = select.select([fd], [], [], 0.5)
            except InterruptedError:
                continue
            if not ready:
                continue
            try:
                data = os.read(fd, EVENT.size * 32)
            except BlockingIOError:
                continue
            for offset in range(0, len(data) - EVENT.size + 1, EVENT.size):
                _, _, etype, code, value = EVENT.unpack_from(data, offset)
                if etype != EV_KEY or value != 1:
                    continue
                last_activity = time.monotonic()
                if asleep:
                    wake_display()
                    asleep = False
                    render_fb(screen, state["selected"], state["info"], state["warning"])
                    continue
                if state["warning"]:
                    state["warning"] = None
                    render_fb(screen, state["selected"], state["info"], None)
                    continue
                if code == KEY_ESC:
                    return 2, state["selected"]
                if code in (KEY_CANC, KEY_BACKSPACE):
                    if state["info"]:
                        state["info"] = False
                    else:
                        return 2, state["selected"]
                elif code in (KEY_1, KEY_2, KEY_3):
                    mode = code - KEY_1 + 1
                    if not HDMI and mode != 3:
                        state["warning"] = f"CONNECT HDMI FOR MODE {mode}"
                    else:
                        return 0, mode
                elif code == KEY_I:
                    state["info"] = not state["info"]
                elif code == KEY_F:
                    if HDMI:
                        state["selected"] = (state["selected"] - 2) % 3 + 1
                elif code == KEY_X:
                    if HDMI:
                        state["selected"] = state["selected"] % 3 + 1
                elif code == KEY_OK:
                    mode = state["selected"]
                    if not HDMI and mode != 3:
                        state["warning"] = f"CONNECT HDMI FOR MODE {mode}"
                    else:
                        return 0, mode
                else:
                    continue
                render_fb(screen, state["selected"], state["info"], None)
    finally:
        if asleep:
            wake_display()
        if grabbed:
            try:
                fcntl.ioctl(fd, EVIOCGRAB, struct.pack("i", 0))
            except OSError:
                pass
        os.close(fd)
        screen.restore()


# ------------------------------------------------------------------- main
def main():
    backend = os.environ.get("KODI_MENU", "").lower()
    if backend not in ("gui", "fb", "cli"):
        if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
            backend = "gui"
        elif os.path.exists(FB):
            backend = "fb"
        else:
            backend = "cli"

    selected = normalize_mode(read_default())
    try:
        if backend == "gui":
            rc, mode = gui_menu(selected)
        elif backend == "fb":
            rc, mode = framebuffer_menu(selected)
        else:
            rc, mode = text_menu(selected)
    except Exception as exc:
        if os.environ.get("KODI_DEBUG") == "1":
            print(f"menu fallback: {exc}", file=sys.stderr)
        rc, mode = text_menu(selected)

    if rc == 0 and mode in (1, 2, 3):
        save(mode)
    return rc


if __name__ == "__main__":
    sys.exit(main())
