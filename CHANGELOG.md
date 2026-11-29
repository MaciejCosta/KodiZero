# Changelog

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
