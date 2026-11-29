#!/usr/bin/env python3
"""Idempotent s4me patches for the isolated Kodi 2 profile."""

import json
import os
import re
import shutil

KODI2_DATA = (
    os.environ.get("KODI2_DATA")
    or os.environ.get("KODI2_DIR")
    or os.path.join(os.path.expanduser("~"), "kodi2")
)
ADDON = os.path.join(KODI2_DATA, "profile/.kodi/addons/plugin.video.s4me")
VERBOSE = os.environ.get("KODI2_PATCH_VERBOSE", "") == "1"


def info(*args):
    if VERBOSE:
        print(*args)
SKIN = os.path.join(ADDON, "resources/skins/Default/720p")

XML_FILES = ("GlobalSearch.xml", "SearchWindow.xml")
PY_FILE = os.path.join(ADDON, "specials/globalsearch.py")
MIXDROP_PY = os.path.join(ADDON, "servers/mixdrop.py")
MIXDROP_JSON = os.path.join(ADDON, "servers/mixdrop.json")

PATTERNS = (
    re.compile(r"\$INFO\[[^\]]*Property\(thumb(?:nail)?\)[^\]]*\]", re.I),
    re.compile(r"\$INFO\[[^\]]*Property\(channelthumb\)[^\]]*\]", re.I),
    re.compile(r"\$INFO\[[^\]]*Property\(fanart\)[^\]]*\]", re.I),
)


def read(path):
    with open(path, encoding="utf-8", errors="surrogateescape") as handle:
        return handle.read()


def write(path, text):
    with open(path, "w", encoding="utf-8", errors="surrogateescape") as handle:
        handle.write(text)


def backup_once(path):
    backup = path + ".orig-kodi2"
    if not os.path.isfile(backup):
        shutil.copy2(path, backup)


# Replace remote thumbnails with local images: VC4 cannot handle them.
for name in XML_FILES:
    path = os.path.join(SKIN, name)
    if not os.path.isfile(path):
        info("SKIP missing:", path)
        continue
    backup_once(path)
    text = read(path)
    patched = text
    for pattern in PATTERNS:
        patched = pattern.sub("Infoplus/movie.png", patched)
    if patched != text:
        write(path, patched)
        print("PATCH XML:", name)
    else:
        info("XML already patched:", name)

if os.path.isfile(PY_FILE):
    backup_once(PY_FILE)
    text = read(PY_FILE)
    replacements = (
        ("'thumb': result.get('thumbnail', noThumb), 'fanart': result.get('fanart', '')",
         "'thumb': noThumb, 'fanart': ''"),
        ("'thumb': thumb, 'plot': plot, 'search': 'persons'",
         "'thumb': 'Infoplus/no_photo.png', 'plot': plot, 'search': 'persons'"),
        ("'thumb': thumb, 'fanart': item.fanart,",
         "'thumb': 'Infoplus/movie.png', 'fanart': '',"),
        ("'thumb': channelParams['thumbnail'],",
         "'thumb': 'Infoplus/movie.png',"),
    )
    patched = text
    for old, new in replacements:
        patched = patched.replace(old, new)
    if patched != text:
        write(PY_FILE, patched)
        print("PATCH PY: globalsearch.py")
    else:
        info("PY already patched")
else:
    info("SKIP missing:", PY_FILE)


# MixDrop moved from mixdrop.ag to mxdrop.click. Try current domains before
# reporting a dead link.
MIXDROP_SOURCE = '''# -*- coding: utf-8 -*-
# MIXDROP_FALLBACK_KODI2_V3
# MixDrop connector with domain fallback.

from core import httptools, scrapertools
from lib import jsunpack
from platformcode import logger, config

DOMAINS = ("m1xdrop.net", "mxdrop.click", "mixdrop.ag", "mixdrop.co", "mixdrop.is")


def _dead(data):
    return ("WE ARE SORRY" in data or "<title>404 Not Found</title>" in data)


def _usable(data):
    return (
        not _dead(data)
        and "MDCore" in data
        and (".mp4" in data or "eval(" in data)
    )


def test_video_exists(page_url):
    logger.debug("(page_url='%s')" % page_url)
    global data
    data = httptools.downloadpage(page_url).data
    if _usable(data):
        return True, ""

    video_id = scrapertools.find_single_match(
        page_url, r"/(?:e|f|emb)/([a-zA-Z0-9]+)"
    )
    if video_id:
        tried = {page_url}
        for domain in DOMAINS:
            url = "https://%s/e/%s" % (domain, video_id)
            if url in tried:
                continue
            tried.add(url)
            candidate = httptools.downloadpage(url).data
            if _usable(candidate):
                data = candidate
                return True, ""

    return False, "MixDrop: link expired or video removed"


def get_video_url(page_url, premium=False, user="", password="", video_password=""):
    logger.debug("url=" + page_url)
    video_urls = []
    ext = '.mp4'

    global data

    packed = scrapertools.find_single_match(data, r'(eval.*?)</script>')
    unpacked = jsunpack.unpack(packed)

    list_vars = scrapertools.find_multiple_matches(unpacked, r'MDCore\\.\\w+\\s*=\\s*"([^"]+)"')
    for var in list_vars:
        if '.mp4' in var:
            media_url = var
            break
    else:
        media_url = ''
    if not media_url.startswith('http'):
        media_url = 'http:%s' % media_url
    video_urls.append(["%s [Mixdrop]" % ext, media_url])

    return video_urls


def get_filename(page_url):
    title = httptools.downloadpage(page_url.replace('/e/', '/f/')).data.split('<title>')[1].split('</title>')[0]
    prefix = 'MixDrop - Watch '
    if title.startswith(prefix):
        return title[len(prefix):]
    return ""
'''

if os.path.isfile(MIXDROP_PY):
    backup_once(MIXDROP_PY)
    text = read(MIXDROP_PY)
    if "MIXDROP_FALLBACK_KODI2_V3" not in text:
        write(MIXDROP_PY, MIXDROP_SOURCE)
        print("PATCH PY: mixdrop.py (domain fallback)")
    else:
        info("PY already patched: mixdrop.py")
else:
    info("SKIP missing:", MIXDROP_PY)

if os.path.isfile(MIXDROP_JSON):
    backup_once(MIXDROP_JSON)
    with open(MIXDROP_JSON, encoding="utf-8", errors="surrogateescape") as handle:
        data = json.load(handle)
    patterns = data.setdefault("find_videos", {}).setdefault("patterns", [])
    changed = False
    for entry in patterns:
        url = entry.get("url", "")
        if "mixdrop.ag" in url or "m1xdrop.net" in url:
            entry["url"] = "https://mxdrop.click/e/\\1"
            changed = True
    if not any("mxdrop.click" in entry.get("url", "") for entry in patterns):
        patterns.append({
            "pattern": "mxdrop\\.click/(?:f|e|emb)/([a-z0-9]+)",
            "url": "https://mxdrop.click/e/\\1",
        })
        changed = True
    if changed:
        with open(MIXDROP_JSON, "w", encoding="utf-8", errors="surrogateescape") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        print("PATCH JSON: mixdrop.json (mxdrop.click)")
    else:
        info("JSON already patched: mixdrop.json")
else:
    info("SKIP missing:", MIXDROP_JSON)
