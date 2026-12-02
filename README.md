# Kodi for M5Stack Cardputer Zero

Kodi for the Cardputer Zero. Watch on a TV or monitor through HDMI, or use the
built-in screen when no HDMI cable is available.

The app is called **Kodi** and keeps its own settings in `~/kodi`. Your normal
Kodi setup in `~/.kodi` is not touched.

This application is a **setup and launch script**: it prepares Kodi with
settings suited to the Cardputer. It does not include Kodi add-ons by itself.

## Gallery

<p align="center">
  <a href="docs/kodi-1.jpg"><img src="docs/kodi-1.jpg" alt="Kodi on the Cardputer Zero, photo 1" width="31%"></a>
  <a href="docs/kodi-2.jpg"><img src="docs/kodi-2.jpg" alt="Kodi on the Cardputer Zero, photo 2" width="31%"></a>
  <a href="docs/kodi-3.jpg"><img src="docs/kodi-3.jpg" alt="Kodi on the Cardputer Zero, photo 3" width="31%"></a>
</p>

## What you can do

- **TV / HDMI (recommended)** — picture and sound on the TV; the TV remote works.
- **Monitor / HDMI** — picture on the monitor, sound from the Cardputer speakers.
- **Built-in screen** — works, but it is small, so it is only a fallback.

HDMI modes are disabled when no HDMI cable is detected. You pick the mode each
time you open the app. Nothing starts automatically.

## Controls

- `F` / `Z` / `X` / `C`: move through the menu
- `OK`: select
- `Canc`: go back
- `fn+S` / `fn+D`: volume down / up
- Hold `ESC` for 3 seconds to close Kodi
- `i`: open the Info screen

## Add-ons

This app does not install add-ons. You can install any add-on you want from
inside Kodi.

If you find an add-on that needs to be optimized because 512 MB of RAM can make
it crash, you are welcome to ask for it to be added, or to create the fix
yourself and share it.

The most useful fix is usually to remove images from an add-on's catalog
banners and thumbnails. Those remote images are what slow down or crash this
small board. This has to be done per add-on: there is no single safe switch
that works for every add-on.

## Download and install (no store yet)

The app is **not in an app store yet**. Download it with git:

```sh
git clone https://github.com/MaciejCosta/KodiZero.git
cd KodiZero
./install.sh
```

If you prefer a ZIP file, download it from the GitHub page.

`install.sh` adds **Kodi** to your application menu and prepares the app. On
gh0st, run it once with `sudo` if you also want the icon in the launcher:

```sh
sudo ./install.sh
```

Then open **Kodi** from the app menu. You can also start it directly:

```sh
./kodi.sh
```

## Updates

```sh
cd KodiZero
git pull
./install.sh
```

## Where your data is

Settings, add-ons and cache stay in `~/kodi`. Nothing is written to `~/.kodi`.

## Notes

- HDMI modes need an HDMI cable connected before you choose them.
- With HDMI, the screen turns off after one minute of inactivity. Any key wakes it.
- The built-in screen stays on when you use it by itself. It is small, so that mode is only a fallback.

## License

MIT. See [LICENSE](LICENSE).
