# Changelog

## 1.7.0 - 2026-12-02

- Removed the redundant line at the bottom of the Cardputer panel legend.
- Added three photos to the README gallery.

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
