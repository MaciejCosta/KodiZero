# Kodi for M5Stack Cardputer Zero

Kodi for the Cardputer Zero. Watch on a TV or monitor through HDMI, or use the
built-in screen when no HDMI cable is available.

The app is called **Kodi** and keeps its own settings in `~/kodi2`. Your normal
Kodi setup in `~/.kodi` is not touched.

## What you can do

- **TV / HDMI (recommended)** — picture and sound on the TV; the TV remote works.
- **Monitor / HDMI** — picture on the monitor, sound from the Cardputer speakers.
- **Built-in screen** — works, but it is small, so it is only a fallback.

You pick the mode each time you open the app. Nothing starts automatically.

## Controls

- `F` / `Z` / `X` / `C`: move through the menu
- `OK`: select
- `Canc`: go back
- `fn+S` / `fn+D`: volume down / up
- Hold `ESC` for 3 seconds to close Kodi

## Download and install (no store yet)

The app is **not in an app store yet**. Download it with git:

```sh
git clone https://github.com/MaciejCosta/KodiZero.git
cd KodiZero
./install.sh
```

The repository is private, so GitHub will ask for your username and an access
token instead of a password. Ask the owner for access if you do not have it.

`install.sh` adds **Kodi** to your application menu and prepares the app. On
gh0st, run it once with `sudo` if you also want the icon in the launcher:

```sh
sudo ./install.sh
```

Then open **Kodi** from the app menu. You can also start it directly:

```sh
./kodi2.sh
```

## Updates

```sh
cd KodiZero
git pull
./install.sh
```

## Where your data is

Settings, add-ons and cache stay in `~/kodi2`. Nothing is written to `~/.kodi`.

## Notes

- HDMI modes need an HDMI cable connected before you choose them.
- The built-in screen is small, so that mode is only a fallback.
- The repository is private until the app is published.

## License

MIT. See [LICENSE](LICENSE).
