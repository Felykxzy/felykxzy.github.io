# -*- coding: utf-8 -*-
"""Проверка и установка новой версии лаунчера (через релиз на GitHub)."""
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

import mc_core as C

REPO = "Felykxzy/felykxzy.github.io"
API = "https://api.github.com/repos/%s/releases/tags/launcher" % REPO
PAGE = "https://github.com/%s/releases/tag/launcher" % REPO


def current_build():
    try:
        import build_info
        return str(build_info.BUILD_ID)
    except Exception:
        return ""


def asset_suffix():
    if sys.platform.startswith("win"):
        return "Setup.exe"
    if sys.platform == "darwin":
        return "mac.zip"
    return "linux.tar.gz"


def check(fetch=None, build=None, suffix=None):
    """Новая версия есть -> {"build","url","name","size","auto"}; иначе None. Без сети тоже None."""
    # Experimental builds must not auto-downgrade to the stable release.
    if build is None:
        try:
            import build_info
            if getattr(build_info, "BUILD_BRANCH", "") == "torchlight-dev":
                return None
        except ImportError:
            pass
    build = current_build() if build is None else build
    if not build:
        return None              # запуск из исходников: сравнивать не с чем
    fetch = fetch or (lambda u: urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Torchlight", "Accept": "application/vnd.github+json"}), timeout=15).read())
    try:
        rel = json.loads(fetch(API).decode("utf-8"))
    except Exception:
        return None
    m = re.search(r"build:\s*([0-9a-f]{7,40})", rel.get("body") or "")
    if not m or m.group(1)[:7] == build[:7]:
        return None
    suf = suffix or asset_suffix()
    a = next((x for x in rel.get("assets", []) if x.get("name", "").endswith(suf)), None)
    if not a:
        return None
    return {"build": m.group(1), "url": a["browser_download_url"], "name": a["name"], "size": a.get("size", 0), "auto": suf == "Setup.exe"}


def download(info, progress=None, opener=None):
    """Скачивает установщик во временную папку, проверяет размер. Возвращает путь."""
    opener = opener or (lambda u: urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Torchlight"}), timeout=60))
    dest = os.path.join(tempfile.mkdtemp(prefix="torchlight-up-"), info["name"])
    got = 0
    try:
        with opener(info["url"]) as r, open(dest, "wb") as f:
            while True:
                b = r.read(262144)
                if not b:
                    break
                f.write(b)
                got += len(b)
                if progress:
                    progress(got, info.get("size", 0))
    except Exception as e:  # noqa
        raise C.LauncherError("Обновление не скачалось: %s" % e)
    if info.get("size") and got != info["size"]:
        raise C.LauncherError("Обновление скачалось не полностью (%d из %d байт). Попробуй ещё раз." % (got, info["size"]))
    return dest


def run_installer(path, popen=None):
    """Тихая установка поверх и перезапуск лаунчера (только Windows)."""
    (popen or subprocess.Popen)([path, "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"])
