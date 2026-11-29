#!/usr/bin/env python3
"""Text-only mode selector (compatibility wrapper)."""

import os
import subprocess
import sys

MENU = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mode-menu.py")
env = dict(os.environ)
env["KODI2_MENU"] = "cli"
sys.exit(subprocess.call([sys.executable, MENU], env=env))
