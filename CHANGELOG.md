# Changelog

## 1.8.0 - 2026-12-15

- Added userspace `kodi-drm-filter.so` (`LD_PRELOAD`) so HDMI modes work inside sandboxed Store launches where user namespaces and `sudo` are unavailable.
- Precompiled ARM64 shims (`kodi-no-egl-fence.so`, `kodi-drm-filter.so`) in the `.deb` package so fresh installs do not require `gcc`.
- Added `audio_route.py` (with event-driven `pactl subscribe` watcher) to activate the HDMI audio profile, route Mode 1 strictly to TV audio, keep Modes 2/3 on the Cardputer speaker while preserving the user's speaker volume, support PulseAudio no-mic sandboxes and ALSA fallback, and restore speaker mute on exit.
- Switched physical keyboard forwarding to Kodi's localhost EventServer so `F/Z/X/C` arrows, full typing in search boxes, `OK`, `Canc`, and `fn+S`/`fn+D` volume work inside sandboxed launches without `/dev/uinput`.
- Added 1-minute Cardputer panel backlight standby in HDMI modes (1 & 2) and the mode menu (with live HDMI cable hotplug detection), while keeping the TV/monitor active and keeping Mode 3 awake.
- Shortened `ESC` hold to quit from 2.5s to 2s.
- Added `kodi-inputstream-adaptive` to package dependencies and improved stock Cardputer Zero OS (`APPLaunch`) compatibility: `APPLAUNCH_LINUX_*` device env vars, `tca8418c` keypad auto-detection, fresh-install `guisettings.xml` bootstrap with atomic writes, and `start-kodi.log` size cap.

## 1.7.0 - 2026-12-02

- Removed the redundant line at the bottom of the Cardputer panel legend.
- Added three photos to the README gallery.
- Added CardputerZero Store metadata and ARM64 packaging.
- Switched the app and Store icon to the official Kodi artwork.

## 1.6.0 - 2026-12-01

- Removed Stream4me and the optimized add-on list from the README and Info screen.
- HDMI modes now blank the external screen after one minute of inactivity.
- The Cardputer panel stays on and is set to full brightness at startup.
- The first key press wakes a blanked screen; no password prompt is used.

## 1.5.0 - 2026-12-01

- Renamed app/data directory references from `kodi2` to `kodi` (`~/kodi`, `kodi.sh`, etc.).
- Repository is now public.

## 1.4.0 - 2026-11-30

- Added an Info screen listing optimized add-ons and the restart reminder.
- HDMI modes are now visibly disabled when no cable is detected.
- Add-on fixes are also applied when Kodi closes, ready for the next launch.
- Added s4me service disable and low thread count to the optional patch script.
- Clarified in the README that this is a setup/launch script for Kodi and a short add-on list.

## 1.3.0 - 2026-11-30

- Simplified the README for end users and removed internal technical details.
- Documented git-only installation because the app is not in a store yet.

## 1.2.0 - 2026-11-29

- Renamed the visible app and mode selector to **Kodi**; only the data directory stays `kodi`.
- Renamed the desktop entry and icon to `kodi.desktop` / `kodi.svg`.
- `install.sh` now also registers the launcher in gh0st's app grid when possible.

## 1.1.0 - 2026-11-29

- Added automatic session detection: GUI, framebuffer and text menu backends.
- Made the app self-contained: no writes to `/etc` or `/usr`.
- Replaced the system installer with optional user-level `install.sh`.
- Added a store-ready desktop entry and icon.
- Moved first-run setup into the launcher.
- HDMI isolation now tries user namespaces before sudo, and is skipped on desktops.
- Quieted idempotent patch logs.

## 1.0.0 - 2026-11-29

- Added English mode selector with info page and no startup countdown.
- Kept the menu available without HDMI; modes 1/2 ask for a cable.
- Added HDMI key/status screen on the Cardputer panel.
- Added full physical keyboard forwarding and ESC-hold clean exit.
- Added isolated s4me search patches and MixDrop domain fallback.
- Disabled desktop notifications and panel dimming during startup.
- Added installer, templates, syntax tests and MIT license.
