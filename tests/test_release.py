import pathlib
import py_compile
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = (
    "kodi.sh",
    "start-kodi.sh",
    "install.sh",
    "setup-kodi.sh",
    "kodi-run",
    "kodi-panel-run",
    "mode-menu.py",
    "mode-select.py",
    "esc-quit2.py",
    "cardputer_keys2.py",
    "kodi-panel-status.py",
    "audio_route.py",
    "display_power.py",
    "patch_s4me_search.py",
)


class ReleaseChecks(unittest.TestCase):
    def test_python_syntax(self):
        for path in ROOT.glob("*.py"):
            with self.subTest(path=path.name):
                py_compile.compile(str(path), doraise=True)

    def test_shell_syntax(self):
        for name in SCRIPTS:
            if name.endswith(".sh") or name in ("kodi-run", "kodi-panel-run"):
                with self.subTest(path=name):
                    subprocess.run(["bash", "-n", str(ROOT / name)], check=True)

    def test_no_local_user_paths(self):
        paths = [ROOT / name for name in SCRIPTS]
        paths += [ROOT / "README.md", ROOT / "CHANGELOG.md"]
        for path in paths:
            with self.subTest(path=path.name):
                self.assertNotIn("/home/" + "maci", path.read_text(errors="replace"))

    def test_no_stale_bin_references(self):
        for name in ("README.md", "kodi.sh", "install.sh"):
            with self.subTest(path=name):
                text = (ROOT / name).read_text()
                self.assertNotIn("./bin/", text)
                self.assertNotIn("bin/*.", text)

    def test_installer_only_uses_gh0st_system_dir(self):
        text = (ROOT / "install.sh").read_text()
        self.assertNotIn("/etc/", text)
        for line in text.splitlines():
            if "/usr/" in line and not line.lstrip().startswith("#"):
                with self.subTest(line=line):
                    self.assertIn("/usr/share/gh0st/applications", line)

    def test_installer_owner_handles_user_switch(self):
        text = (ROOT / "install.sh").read_text()
        self.assertIn('[ "$(id -u)" -eq 0 ] && [ -n "${SUDO_USER:-}" ]', text)

    def test_desktop_entry_name_is_kodi(self):
        for name in ("kodi.desktop", "kodi.desktop.in"):
            with self.subTest(path=name):
                entry = (ROOT / name).read_text()
                self.assertIn("[Desktop Entry]", entry)
                self.assertIn("Name=Kodi\n", entry)
        template = (ROOT / "kodi.desktop.in").read_text()
        self.assertIn("Exec=@APPDIR@/kodi.sh", template)
        self.assertTrue((ROOT / "kodi.svg").exists())
        self.assertFalse((ROOT / "kodi2.desktop").exists())

    def test_readme_is_simple(self):
        text = (ROOT / "README.md").read_text()
        self.assertIn("git clone", text)
        self.assertIn("Cardputer Zero Store", text)
        self.assertIn("2 seconds", text)
        self.assertNotIn("English", text)
        self.assertNotIn("Stream4me", text)
        self.assertNotIn("s4me", text)
        self.assertIn("512 MB", text)
        for term in ("CMA", "DRM", "EGL", "JSON-RPC", "X11", "Wayland"):
            with self.subTest(term=term):
                self.assertNotIn(term, text)

    def test_visible_menu_title_is_kodi(self):
        text = (ROOT / "mode-menu.py").read_text()
        self.assertIn("KODI - SELECT MODE", text)
        self.assertNotIn("KODI 2 - SELECT MODE", text)

    def test_panel_legend_has_no_redundant_line(self):
        text = (ROOT / "kodi-panel-status.py").read_text()
        self.assertNotIn("Cardputer panel stays on this screen.", text)

    def test_readme_gallery_images_exist(self):
        text = (ROOT / "README.md").read_text()
        for name in ("docs/kodi-1.jpg", "docs/kodi-2.jpg", "docs/kodi-3.jpg"):
            with self.subTest(image=name):
                self.assertIn(name, text)
                self.assertTrue((ROOT / name).is_file())

    def test_info_screen_has_no_addon_list(self):
        text = (ROOT / "mode-menu.py").read_text()
        self.assertNotIn("Stream4me", text)
        self.assertNotIn("OPTIMIZED ADD-ONS", text)
        self.assertIn("Need a fix? Ask or share one.", text)
        self.assertIn("Restart Kodi once", text)

    def test_panel_standby_only_in_hdmi_and_menu_never_mode3(self):
        kodi_sh = (ROOT / "kodi.sh").read_text()
        self.assertIn('"services.esenabled": "true"', kodi_sh)
        self.assertIn('"screensaver.mode": ""', kodi_sh)
        self.assertIn('KODI_MODE="$MODE"', kodi_sh)

        esc = (ROOT / "esc-quit2.py").read_text()
        self.assertIn('MODE in ("1", "2")', esc)
        self.assertIn('MODE == "3"', esc)
        self.assertIn("panel_off()", esc)
        self.assertIn('KODI_ESC_HOLD", "2"', esc)

        menu = (ROOT / "mode-menu.py").read_text()
        self.assertIn("PANEL_STANDBY", menu)
        self.assertIn("panel_off()", menu)

        power = (ROOT / "display_power.py").read_text()
        self.assertIn("def panel_off()", power)
        self.assertIn("def is_panel_on()", power)

    def test_first_key_wakes_display(self):
        text = (ROOT / "esc-quit2.py").read_text()
        self.assertIn("from display_power import panel_off, panel_on, wake_display", text)
        self.assertIn("wake_display()", text)
        power = (ROOT / "display_power.py").read_text()
        self.assertIn("def wake_display()", power)
        self.assertIn("/sys/class/graphics/fb*/blank", power)

    def test_eventserver_keyboard_maps_arrows_volume_and_typing(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "cardputer_keys2", ROOT / "cardputer_keys2.py"
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        # Verify Kodi EventPacket.h button flag bit values (avoid stuck repeat)
        self.assertEqual(mod.BTN_QUEUE, 0x10)
        self.assertEqual(mod.BTN_NO_REPEAT, 0x20)

        kb = mod.KodiEventKeyboard(port=19777)
        try:
            # Arrows (F/Z/X/C mapped -> 103/105/108/106)
            self.assertEqual(kb._kb_name(103), "up")
            self.assertEqual(kb._kb_name(105), "left")
            self.assertEqual(kb._kb_name(108), "down")
            self.assertEqual(kb._kb_name(106), "right")
            # Typing mode keeps F/Z/X/C as letters
            self.assertEqual(kb._kb_name(33), "f")
            self.assertEqual(kb._kb_name(44), "z")
            self.assertEqual(kb._kb_name(45), "x")
            self.assertEqual(kb._kb_name(46), "c")
            # Volume, symbols & Back/OK
            self.assertEqual(kb._kb_name(26), "exclaim")
            self.assertEqual(kb._kb_name(114), "volume_down")
            self.assertEqual(kb._kb_name(115), "volume_up")
            self.assertEqual(kb._kb_name(28), "return")
            self.assertEqual(kb._kb_name(111), "backspace")
            self.assertEqual(kb._kb_name(14), "backspace")
        finally:
            kb.close()

    def test_no_hdmi_disables_first_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                ["python3", str(ROOT / "mode-menu.py")],
                input="1\nq\n",
                env={
                    "KODI_MENU": "cli",
                    "KODI_DATA": tmp,
                    "KODI_HDMI": "no",
                    "PATH": "/usr/bin:/bin",
                },
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertIn("HDMI NOT CONNECTED - modes 1/2 disabled", result.stdout)
            self.assertIn("mode 1 disabled", result.stdout)
            conf = pathlib.Path(tmp, "mode.conf")
            self.assertTrue(not conf.exists() or conf.read_text().strip() != "1")

    def test_patch_runs_after_kodi_exits(self):
        text = (ROOT / "kodi.sh").read_text()
        self.assertGreater(
            text.count('python3 "$APP_DIR/patch_s4me_search.py"'), 1
        )

    def test_patch_covers_service_and_threads(self):
        text = (ROOT / "patch_s4me_search.py").read_text()
        self.assertIn("SERVICE_EXT", text)
        self.assertIn("thread_number", text)

    def test_menu_has_all_backends(self):
        text = (ROOT / "mode-menu.py").read_text()
        for name in ("gui_menu", "framebuffer_menu", "text_menu", "dialog_menu"):
            with self.subTest(backend=name):
                self.assertIn(f"def {name}", text)

    def test_patch_script_is_generic(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {
                "KODI_DIR": tmp,
                "KODI_PATCH_VERBOSE": "1",
                "PATH": "/usr/bin:/bin",
            }
            result = subprocess.run(
                ["python3", str(ROOT / "patch_s4me_search.py")],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0)
            self.assertIn("SKIP missing:", result.stdout)


    def test_drm_filter_shim_present_and_staged(self):
        shim_src = ROOT / "src" / "kodi-drm-filter.c"
        self.assertTrue(shim_src.is_file())
        src_text = shim_src.read_text()
        self.assertIn("drmGetDevices2", src_text)
        self.assertIn("KODI_HIDE_DRM", src_text)
        runner = (ROOT / "kodi-run").read_text()
        self.assertIn("kodi-drm-filter.so", runner)
        self.assertIn("KODI_HIDE_DRM", runner)
        stage = (ROOT / "packaging" / "stage.sh").read_text()
        self.assertIn("src/kodi-drm-filter.c", stage)
        self.assertIn("kodi-drm-filter.so", stage)


    def test_audio_route_helper_staged_and_parses_cards(self):
        import importlib.util

        helper = ROOT / "audio_route.py"
        self.assertTrue(helper.is_file())
        stage = (ROOT / "packaging" / "stage.sh").read_text()
        self.assertIn("audio_route.py", stage)
        kodi_sh = (ROOT / "kodi.sh").read_text()
        self.assertIn("audio_route.py", kodi_sh)
        self.assertIn("KODI_AUDIO_BACKEND", kodi_sh)

        spec = importlib.util.spec_from_file_location("audio_route", helper)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        sample_cards = (
            "Card #52\n"
            "\tName: alsa_card.platform-3f902000.hdmi\n"
            "\tProfiles:\n"
            "\t\toff: Off (sinks: 0, sources: 0, priority: 0, available: yes)\n"
            "\t\toutput:hdmi-stereo: Digital Stereo (HDMI) Output (sinks: 1, sources: 0, priority: 5900, available: yes)\n"
            "\tActive Profile: off\n"
        )
        cards = mod.parse_cards(sample_cards)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["name"], "alsa_card.platform-3f902000.hdmi")
        self.assertEqual(cards[0]["active_profile"], "off")
        self.assertIn(("output:hdmi-stereo", "yes"), cards[0]["profiles"])

        sinks = [
            ("61", "alsa_output.platform-sound.stereo-fallback"),
            ("62", "alsa_output.platform-3f902000.hdmi.hdmi-stereo"),
        ]
        self.assertEqual(
            mod.find_hdmi_sink(sinks),
            "alsa_output.platform-3f902000.hdmi.hdmi-stereo",
        )
        self.assertEqual(
            mod.find_analog_sink(sinks),
            "alsa_output.platform-sound.stereo-fallback",
        )


    def test_stock_os_and_fresh_install_robustness(self):
        import json

        kodi_sh = (ROOT / "kodi.sh").read_text()
        self.assertIn('<settings version="2">', kodi_sh)
        self.assertIn("os.replace(tmp_path, path)", kodi_sh)
        self.assertIn('AUDIO_BACKEND="ALSA"', kodi_sh)
        self.assertIn("APPLAUNCH_LINUX_FBDEV_DEVICE", kodi_sh)
        self.assertIn("153600", kodi_sh)

        for name in ("mode-menu.py", "esc-quit2.py"):
            txt = (ROOT / name).read_text()
            self.assertIn("APPLAUNCH_LINUX_KEYBOARD_DEVICE", txt)
            self.assertIn("tca8418", txt)

        esc = (ROOT / "esc-quit2.py").read_text()
        self.assertIn("typing_mode() if code in ARROW_MAP else False", esc)

        audio = (ROOT / "audio_route.py").read_text()
        self.assertIn('"pactl", "subscribe"', audio)
        self.assertIn("def get_sink_volume_pct", audio)
        self.assertNotIn('set-sink-volume", analog_sink, "100%"', audio)

        menu = (ROOT / "mode-menu.py").read_text()
        self.assertIn("if not HDMI_FORCED", menu)

        # Ensure packaging version matches app-builder.json and includes inputstream-adaptive
        builder = json.loads((ROOT / "app-builder.json").read_text())
        meta = (ROOT / "packaging" / "meta.env").read_text()
        self.assertIn(f"PKG_VERSION={builder['version']}", meta)
        self.assertIn("kodi-inputstream-adaptive", meta)


if __name__ == "__main__":
    unittest.main()
