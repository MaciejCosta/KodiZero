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
        self.assertIn("not in an app store yet", text)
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

    def test_hdmi_blanking_but_internal_panel_stays_on(self):
        text = (ROOT / "kodi.sh").read_text()
        self.assertIn('hdmi = mode in ("1", "2")', text)
        self.assertIn(
            '"screensaver.mode": "screensaver.xbmc.builtin.black" if hdmi else ""',
            text,
        )
        self.assertIn('"screensaver.time": "1" if hdmi else "10"', text)
        self.assertIn(
            '"videoscreen.blankdisplays": "true" if hdmi else "false"', text
        )

    def test_first_key_wakes_display(self):
        text = (ROOT / "esc-quit2.py").read_text()
        self.assertIn("from display_power import wake_display", text)
        self.assertIn("wake_display()", text)
        power = (ROOT / "display_power.py").read_text()
        self.assertIn("def wake_display()", power)
        self.assertIn("/sys/class/graphics/fb*/blank", power)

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


if __name__ == "__main__":
    unittest.main()
