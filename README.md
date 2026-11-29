# Kodi for M5Stack Cardputer Zero

An isolated Kodi setup that works on **gh0st** and on a standard Linux desktop
(X11 or Wayland). It detects the session at runtime and picks the right mode
selector, so no configuration is needed. The launcher is named simply **Kodi**;
its data still lives in `~/kodi2`, leaving `~/.kodi` untouched.

> No writes to `/etc`, no shell restart, no `spi0.0` unbind/rebind. On gh0st,
> `install.sh` can add the launcher icon to `/usr/share/gh0st/applications`.

## Features

- **Three modes**, chosen from an English menu:
  | Mode | Video | Audio | Notes |
  |---|---|---|---|
  | `1` TV | HDMI | HDMI | Recommended, TV remote via HDMI-CEC |
  | `2` Monitor | HDMI | Cardputer speakers | HDMI video, local audio |
  | `3` Standalone | SPI panel | Cardputer speakers | Marked *not recommended* |
- **No countdown**: Kodi starts only after an explicit choice.
- **Session detection**:
  - desktop (X11/Wayland): Tk window, then `zenity`/`yad`, then text fallback;
  - framebuffer (gh0st): menu drawn directly on the Cardputer panel;
  - no display (SSH): text menu.
- Physical keys: `F/Z/X/C` arrows, `OK` select, `Canc` back, `fn+S`/`fn+D` volume.
- Hold `ESC` for 3 seconds to quit Kodi via JSON-RPC.
- Isolated profile: `~/.kodi` is never modified.
- Isolated s4me patches: no remote thumbnails in global search, MixDrop domain fallback.
- EGL fence shim built on first launch when `gcc` is available.

## Install from an app store

The project is self-contained. The store can use the included `kodi.desktop`
and `kodi.svg`; the launcher prepares the profile on first run.

If you install manually:

```sh
./install.sh
```

That writes `kodi.desktop` into `$XDG_DATA_HOME/applications` (default
`~/.local/share/applications`) and makes the scripts executable. On gh0st it
also installs the same entry into `/usr/share/gh0st/applications` when run as
root or with passwordless `sudo`, so the icon appears in the app grid. To
install elsewhere, run the launcher directly:

```sh
./kodi2.sh
```

Data goes to `$KODI2_DATA` (default `~/kodi2`). Set it before launching if you
want the profile in another location.

## HDMI isolation

On a framebuffer session, HDMI modes hide the internal DRM card with a private
mount namespace so Kodi picks HDMI. The launcher tries, in order:

1. an unprivileged user+mount namespace (no sudo),
2. an existing passwordless `sudo` rule, if present,
3. Kodi's `videoscreen.monitor` setting alone.

Desktop compositors own DRM, so isolation is skipped there and Kodi runs as a
normal application. Putting the window on HDMI then depends on the desktop's
display configuration.

## Usage

Launch **Kodi** from the application menu, or run `~/kodi2/kodi2.sh`.

Menu keys:

- `1`/`2`/`3`: choose a mode directly
- `F`/`X`: move up/down
- `OK`/`Enter`: confirm
- `i`: info page
- `ESC`/`Canc`: cancel

In framebuffer HDMI modes the Cardputer panel shows a small key legend with
`HOLD ESC 3s TO EXIT`. On a desktop, the panel is left to the compositor.

## Layout

```text
kodi2.sh             entry point (store Exec)
start-kodi2.sh       compatibility wrapper
install.sh           desktop registration (user + gh0st when possible)
kodi2-run            HDMI runner with optional isolation
kodi2-panel-run      standalone runner
mode-menu.py         GUI / framebuffer / text selector
mode-select.py       text selector wrapper
esc-quit2.py         ESC-hold and key daemon
cardputer_keys2.py   virtual keyboard
kodi2-panel-status.py  HDMI-mode panel legend
patch_s4me_search.py   idempotent addon patches
kodi.desktop(.in)    desktop entry for stores / manual install
kodi.svg             icon
src/                 EGL fence workaround source
config/              advancedsettings template
tests/               release smoke tests
```

## Development

```sh
python3 -m unittest discover -s tests -v
bash -n kodi2.sh start-kodi2.sh install.sh setup-kodi2.sh kodi2-run kodi2-panel-run
python3 -m py_compile *.py
```

The patch script is idempotent and quiet by default:

```sh
KODI2_DATA=~/kodi2 python3 patch_s4me_search.py
```

## Publish to GitHub

The local repository is already initialized with the first commits. To publish:

```sh
cd ~/Downloads/kodi2-cardputer
git remote add origin <REPO_URL>
git push -u origin main
```

## Known limitations

- CMA is fixed at 128 MB: catalogue textures are intentionally kept small.
- Standalone mode uses the 320x170 panel, so the Kodi GUI is very cramped.
- On X11/Wayland, Kodi runs as a window: HDMI placement depends on the desktop.
- ESC-hold needs read access to the keyboard event device; on desktops the
  compositor normally provides it.

## License

MIT. See [LICENSE](LICENSE).
