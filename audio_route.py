#!/usr/bin/env python3
"""Audio routing and HDMI sink watcher for Kodi on Cardputer Zero.

Ensures:
  - Mode 1 (TV / HDMI audio): activates the vc4-hdmi PipeWire card profile if
    needed, routes default sink and Kodi streams to HDMI, and mutes the
    Cardputer internal speaker. Watches while Kodi runs so HDMI audio that
    appears only after Kodi's DRM modeset is picked up automatically.
  - Modes 2 & 3 (Monitor / Standalone): routes audio to the Cardputer speaker,
    mutes any HDMI sink, and prevents WirePlumber HDMI auto-switch from
    stealing audio when Kodi enables HDMI-A-1.
  - Restore on exit: unmutes the Cardputer speaker so the shell is not left
    silent after closing Kodi.
"""

import ctypes
import glob
import json
import os
import re
import select
import signal
import subprocess
import sys
import time
import urllib.request

HDMI_CARD_DEFAULT = "alsa_card.platform-3f902000.hdmi"
HDMI_SINK_DEFAULT = "alsa_output.platform-3f902000.hdmi.hdmi-stereo"
ANALOG_SINK_DEFAULT = "alsa_output.platform-sound.stereo-fallback"
JSONRPC_URL = os.environ.get("KODI_ESC_URL", "http://127.0.0.1:8081/jsonrpc")


def log(message):
    print(f"audio-route: {message}", file=sys.stderr, flush=True)


def ensure_runtime_dir():
    if not os.environ.get("XDG_RUNTIME_DIR"):
        os.environ["XDG_RUNTIME_DIR"] = f"/run/user/{os.getuid()}"


def run_pactl(*args):
    ensure_runtime_dir()
    try:
        proc = subprocess.run(
            ["pactl", *args],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def probe_hdmi_drm():
    """Read sysfs HDMI connector status/EDID so vc4-hdmi updates ELD/jack."""
    for pattern in (
        "/sys/class/drm/card*-HDMI-A-1/status",
        "/sys/class/drm/card*-HDMI-A-1/edid",
    ):
        for path in glob.glob(pattern):
            try:
                with open(path, "rb") as handle:
                    handle.read(512)
            except OSError:
                pass

    # A lightweight DRM connector probe encourages vc4-hdmi to refresh ELD.
    try:
        libdrm = ctypes.CDLL("libdrm.so.2")

        class DrmModeRes(ctypes.Structure):
            _fields_ = [
                ("count_fbs", ctypes.c_int),
                ("fbs", ctypes.c_void_p),
                ("count_crtcs", ctypes.c_int),
                ("crtcs", ctypes.c_void_p),
                ("count_connectors", ctypes.c_int),
                ("connectors", ctypes.POINTER(ctypes.c_uint32)),
            ]

        libdrm.drmModeGetResources.argtypes = [ctypes.c_int]
        libdrm.drmModeGetResources.restype = ctypes.POINTER(DrmModeRes)
        libdrm.drmModeFreeResources.argtypes = [ctypes.POINTER(DrmModeRes)]
        libdrm.drmModeGetConnector.argtypes = [ctypes.c_int, ctypes.c_uint32]
        libdrm.drmModeGetConnector.restype = ctypes.c_void_p
        libdrm.drmModeFreeConnector.argtypes = [ctypes.c_void_p]

        for status_path in glob.glob("/sys/class/drm/card*-HDMI-A-1/status"):
            base = os.path.basename(os.path.dirname(status_path))
            card = "/dev/dri/" + base.split("-", 1)[0]
            if not os.path.exists(card):
                continue
            fd = os.open(card, os.O_RDWR | os.O_CLOEXEC)
            try:
                res = libdrm.drmModeGetResources(fd)
                if res:
                    try:
                        count = res.contents.count_connectors
                        for idx in range(count):
                            cid = res.contents.connectors[idx]
                            conn = libdrm.drmModeGetConnector(fd, cid)
                            if conn:
                                libdrm.drmModeFreeConnector(conn)
                    finally:
                        libdrm.drmModeFreeResources(res)
            finally:
                os.close(fd)
    except Exception:
        pass


def parse_cards(text):
    """Parse `pactl list cards` into a list of dicts."""
    cards = []
    current = None
    in_profiles = False
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("Card #"):
            if current:
                cards.append(current)
            current = {"name": "", "active_profile": "", "profiles": []}
            in_profiles = False
            continue
        if current is None:
            continue
        stripped = line.strip()
        if stripped.startswith("Name:"):
            current["name"] = stripped.split(":", 1)[1].strip()
            in_profiles = False
        elif stripped.startswith("Active Profile:"):
            current["active_profile"] = stripped.split(":", 1)[1].strip()
            in_profiles = False
        elif stripped == "Profiles:":
            in_profiles = True
        elif stripped.startswith(("Ports:", "Properties:")):
            in_profiles = False
        elif in_profiles and ":" in stripped:
            # Example:
            # output:hdmi-stereo: Digital Stereo (HDMI) Output (sinks: 1, ..., available: yes)
            match = re.match(r"^([^\s]+(?::[^\s]+)*?):\s+(.*)$", stripped)
            if match:
                prof_name = match.group(1)
                desc = match.group(2)
                avail_match = re.search(r"available:\s*(\w+)", desc)
                available = avail_match.group(1).lower() if avail_match else "unknown"
                current["profiles"].append((prof_name, available))
    if current:
        cards.append(current)
    return cards


def list_sinks():
    """Return list of (index, name) from `pactl list sinks short`."""
    rc, out, _ = run_pactl("list", "sinks", "short")
    if rc != 0:
        return []
    sinks = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            sinks.append((parts[0].strip(), parts[1].strip()))
    return sinks


def find_hdmi_sink(sinks):
    for _, name in sinks:
        if name == HDMI_SINK_DEFAULT:
            return name
    for _, name in sinks:
        if "3f902000.hdmi" in name or ".hdmi" in name.lower():
            return name
    return ""


def find_analog_sink(sinks):
    for _, name in sinks:
        if name == ANALOG_SINK_DEFAULT:
            return name
    for _, name in sinks:
        if "platform-sound" in name or "stereo-fallback" in name:
            return name
    return ANALOG_SINK_DEFAULT


def get_default_sink():
    rc, out, _ = run_pactl("get-default-sink")
    return out.strip() if rc == 0 else ""


def get_sink_muted(sink):
    rc, out, _ = run_pactl("get-sink-mute", sink)
    if rc != 0:
        return None
    return "yes" in out.lower()


def get_sink_volume_pct(sink):
    rc, out, _ = run_pactl("get-sink-volume", sink)
    if rc != 0:
        return None
    match = re.search(r"(\d+)%", out)
    return int(match.group(1)) if match else None


def activate_hdmi_profile():
    """Ensure the vc4-hdmi card has an active HDMI output profile if available."""
    rc, out, err = run_pactl("list", "cards")
    if rc != 0:
        log(f"pactl list cards failed: {err}")
        return False

    cards = parse_cards(out)
    hdmi_card = None
    for card in cards:
        if card["name"] == HDMI_CARD_DEFAULT:
            hdmi_card = card
            break
    if hdmi_card is None:
        for card in cards:
            if "hdmi" in card["name"].lower():
                hdmi_card = card
                break
    if hdmi_card is None:
        return False

    active = hdmi_card["active_profile"]
    if active.startswith("output:hdmi"):
        return True

    # Pick the best available HDMI output profile (prefer output:hdmi-stereo).
    candidates = []
    for prof_name, available in hdmi_card["profiles"]:
        if prof_name.startswith("output:hdmi") and available != "no":
            candidates.append(prof_name)
    if "output:hdmi-stereo" in candidates:
        target = "output:hdmi-stereo"
    elif candidates:
        target = candidates[0]
    else:
        return False

    rc, _, err = run_pactl("set-card-profile", hdmi_card["name"], target)
    if rc == 0:
        log(f"activated HDMI card profile: {hdmi_card['name']} -> {target}")
        return True
    log(f"failed to activate HDMI card profile {target}: {err}")
    return False


def move_all_streams(target_sink, target_index=None):
    """Move active Pulse/PipeWire playback streams to target_sink."""
    rc, out, _ = run_pactl("list", "short", "sink-inputs")
    if rc != 0:
        return 0
    moved = 0
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        input_id = parts[0].strip()
        sink_id = parts[1].strip()
        if target_index and sink_id == target_index:
            continue
        rc_m, _, _ = run_pactl("move-sink-input", input_id, target_sink)
        if rc_m == 0:
            moved += 1
    return moved


def kodi_set_audio_device(device_str):
    """Ask running Kodi via JSON-RPC to switch audiooutput.audiodevice."""
    try:
        get_body = json.dumps({
            "jsonrpc": "2.0",
            "method": "Settings.GetSettingValue",
            "params": {"setting": "audiooutput.audiodevice"},
            "id": 1,
        }).encode()
        req = urllib.request.Request(
            JSONRPC_URL, data=get_body, headers={"Content-Type": "application/json"}
        )
        resp = json.loads(urllib.request.urlopen(req, timeout=1.5).read())
        current = (resp.get("result") or {}).get("value", "")
        if current == device_str:
            return True

        for setting in ("audiooutput.audiodevice", "audiooutput.passthroughdevice"):
            set_body = json.dumps({
                "jsonrpc": "2.0",
                "method": "Settings.SetSettingValue",
                "params": {"setting": setting, "value": device_str},
                "id": 2,
            }).encode()
            req2 = urllib.request.Request(
                JSONRPC_URL, data=set_body, headers={"Content-Type": "application/json"}
            )
            urllib.request.urlopen(req2, timeout=1.5).read()
        log(f"updated Kodi JSON-RPC audio device -> {device_str}")
        return True
    except Exception:
        return False


def format_kodi_device(backend, sink_name, is_hdmi):
    if backend == "PULSE":
        return f"PULSE:{sink_name}"
    if is_hdmi:
        return f"PIPEWIRE:{sink_name}|Built-in Audio Digital Stereo (HDMI)"
    return f"PIPEWIRE:{sink_name}|Built-in Audio Stereo"


def apply_mode_once(mode, backend="PIPEWIRE", update_kodi=False, quiet=False):
    sinks = list_sinks()
    analog_sink = find_analog_sink(sinks)
    hdmi_sink = find_hdmi_sink(sinks)

    if mode == "1":
        if not hdmi_sink:
            if activate_hdmi_profile():
                time.sleep(0.3)
                sinks = list_sinks()
                hdmi_sink = find_hdmi_sink(sinks)

        # Mode 1: Cardputer speaker MUST stay muted; route everything to HDMI.
        if get_sink_muted(analog_sink) is not True:
            run_pactl("set-sink-mute", analog_sink, "1")

        if hdmi_sink:
            hdmi_idx = next((idx for idx, n in sinks if n == hdmi_sink), None)
            changed = False
            if get_default_sink() != hdmi_sink:
                run_pactl("set-default-sink", hdmi_sink)
                changed = True
            if get_sink_muted(hdmi_sink) is not False:
                run_pactl("set-sink-mute", hdmi_sink, "0")
                changed = True
            if changed:
                run_pactl("set-sink-volume", hdmi_sink, "100%")
            moved = move_all_streams(hdmi_sink, hdmi_idx)
            if (changed or moved) and not quiet:
                log(f"Mode 1 routed to HDMI sink {hdmi_sink} (moved {moved} streams)")
            if update_kodi:
                kodi_set_audio_device(format_kodi_device(backend, hdmi_sink, True))
            return hdmi_sink

        if not quiet:
            log("Mode 1: HDMI sink not ready yet (card muted on speaker, waiting for HDMI)")
        return ""

    # Modes 2 & 3: Cardputer speaker active, HDMI sink muted.
    # Preserve the user's Cardputer speaker volume (AW8737A amp is loud);
    # only nudge up from 0% so sound is audible.
    analog_idx = next((idx for idx, n in sinks if n == analog_sink), None)
    changed = False
    if get_default_sink() != analog_sink:
        run_pactl("set-default-sink", analog_sink)
        changed = True
    if get_sink_muted(analog_sink) is not False:
        run_pactl("set-sink-mute", analog_sink, "0")
        changed = True
    vol = get_sink_volume_pct(analog_sink)
    if vol == 0:
        run_pactl("set-sink-volume", analog_sink, "50%")
        changed = True
    if hdmi_sink and get_sink_muted(hdmi_sink) is not True:
        run_pactl("set-sink-mute", hdmi_sink, "1")
        changed = True
    moved = move_all_streams(analog_sink, analog_idx)
    if (changed or moved) and not quiet:
        log(f"Mode {mode} routed to Cardputer sink {analog_sink} (moved {moved} streams)")
    if update_kodi and changed:
        kodi_set_audio_device(format_kodi_device(backend, analog_sink, False))
    return analog_sink


def cmd_setup(mode, backend):
    if mode == "1":
        probe_hdmi_drm()
        activate_hdmi_profile()
        # Wait briefly for PipeWire/WirePlumber to publish the HDMI sink.
        deadline = time.monotonic() + 1.5
        hdmi_sink = ""
        while time.monotonic() < deadline:
            hdmi_sink = find_hdmi_sink(list_sinks())
            if hdmi_sink:
                break
            time.sleep(0.2)
        chosen = apply_mode_once("1", backend=backend, update_kodi=False, quiet=False)
        print(chosen or HDMI_SINK_DEFAULT)
    else:
        chosen = apply_mode_once(mode, backend=backend, update_kodi=False, quiet=False)
        print(chosen or ANALOG_SINK_DEFAULT)
    return 0


def cmd_watch(mode, backend):
    running = True

    def stop(_signum, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    started = time.monotonic()
    kodi_synced = False
    last_sink = ""

    def sync_once():
        nonlocal kodi_synced, last_sink
        sink = apply_mode_once(
            mode,
            backend=backend,
            update_kodi=(not kodi_synced or sink_changed(last_sink, mode)),
            quiet=True,
        )
        if sink and sink != last_sink:
            log(f"watcher active sink for mode {mode}: {sink}")
            last_sink = sink
            kodi_synced = False
        if sink and not kodi_synced:
            if kodi_set_audio_device(format_kodi_device(backend, sink, mode == "1")):
                kodi_synced = True
        return bool(sink and kodi_synced)

    # Phase 1: short startup window while Kodi completes DRM modeset & JSON-RPC.
    while running and (time.monotonic() - started) < 20.0:
        if sync_once():
            break
        step = 0.0
        while running and step < 0.75:
            time.sleep(0.25)
            step += 0.25

    if not running:
        return 0

    # Phase 2: event-driven monitoring via `pactl subscribe` (zero idle polling).
    ensure_runtime_dir()
    sub = None
    try:
        sub = subprocess.Popen(
            ["pactl", "subscribe"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        pending_sync = False
        last_event = 0.0
        while running and sub.poll() is None:
            try:
                ready, _, _ = select.select([sub.stdout], [], [], 0.5)
            except (InterruptedError, ValueError):
                continue
            if ready:
                line = sub.stdout.readline()
                if not line:
                    break
                low = line.lower()
                if any(tok in low for tok in ("card", "sink", "server")):
                    pending_sync = True
                    last_event = time.monotonic()
            if pending_sync and (time.monotonic() - last_event) >= 0.25:
                sync_once()
                pending_sync = False
    except OSError:
        pass
    finally:
        if sub is not None and sub.poll() is None:
            sub.terminate()
            try:
                sub.wait(timeout=2)
            except subprocess.SubprocessError:
                sub.kill()

    # Fallback light poll if `pactl subscribe` exited unexpectedly.
    while running:
        sync_once()
        step = 0.0
        while running and step < 5.0:
            time.sleep(0.5)
            step += 0.5
    return 0


def sink_changed(last_sink, mode):
    if mode != "1" or not last_sink:
        return False
    return get_default_sink() != last_sink


def cmd_restore(mode):
    sinks = list_sinks()
    analog_sink = find_analog_sink(sinks)
    hdmi_sink = find_hdmi_sink(sinks)
    # Always unmute the Cardputer speaker on exit so gh0st isn't left silent.
    run_pactl("set-sink-mute", analog_sink, "0")
    if mode == "1" and not hdmi_sink:
        run_pactl("set-default-sink", analog_sink)
    return 0


def main():
    ensure_runtime_dir()
    if len(sys.argv) < 2:
        return 1
    action = sys.argv[1]
    mode = sys.argv[2] if len(sys.argv) >= 3 else "1"
    backend = sys.argv[3] if len(sys.argv) >= 4 else "PIPEWIRE"
    if action == "setup":
        return cmd_setup(mode, backend)
    if action == "watch":
        return cmd_watch(mode, backend)
    if action == "restore":
        return cmd_restore(mode)
    return 1


if __name__ == "__main__":
    sys.exit(main())
