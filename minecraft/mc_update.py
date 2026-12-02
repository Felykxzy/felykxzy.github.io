# -*- coding: utf-8 -*-
"""Проверка и установка новой версии лаунчера (через релиз на GitHub)."""
import json
import hashlib
import shutil
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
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


def check(fetch=None, build=None, suffix=None, branch=None):
    """Check only the current release channel. Dev releases never use stable."""
    if branch is None and build is None:
        try:
            import build_info
            branch = getattr(build_info, "BUILD_BRANCH", "")
        except ImportError:
            pass
    build = current_build() if build is None else build
    if not build:
        return None
    fetch = fetch or (lambda u: urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Zexora", "Accept": "application/vnd.github+json"}), timeout=15).read())
    suf = suffix or asset_suffix()
    dev = branch == "torchlight-dev"
    try:
        if dev:
            releases = json.loads(fetch("https://api.github.com/repos/%s/releases?per_page=100" % REPO).decode("utf-8"))
            candidates = []
            for item in releases:
                tag = item.get("tag_name", "")
                if item.get("draft") or not item.get("prerelease") or not re.fullmatch(r"torchlight-dev-[0-9a-f]{12}", tag):
                    continue
                if item.get("target_commitish") != "torchlight-dev" and not str(item.get("target_commitish", "")).startswith(tag[-12:]):
                    continue
                if any(x.get("name", "").endswith(suf) for x in item.get("assets", [])):
                    candidates.append(item)
            if not candidates:
                return None
            # Compare Git commit ancestry, not release publication order (CI can finish out of order).
            rel = None
            for candidate in sorted(candidates, key=lambda x: x.get("published_at") or "", reverse=True):
                target = candidate["tag_name"][-12:]
                if build.startswith(target):
                    continue
                comparison = json.loads(fetch("https://api.github.com/repos/%s/compare/%s...%s" % (REPO, build, target)).decode("utf-8"))
                if comparison.get("status") == "ahead":
                    rel = candidate
                    break
            if rel is None:
                return None
            target = rel["tag_name"][-12:]
        else:
            rel = json.loads(fetch(API).decode("utf-8"))
            m = re.search(r"build:\s*([0-9a-f]{7,40})", rel.get("body") or "")
            if not m or m.group(1)[:7] == build[:7]:
                return None
            target = m.group(1)
        a = next((x for x in rel.get("assets", []) if x.get("name", "").endswith(suf)), None)
        if not a:
            return None
        url = a["browser_download_url"]
        if not url.startswith("https://github.com/" + REPO + "/releases/download/"):
            return None
        if dev and not url.startswith("https://github.com/" + REPO + "/releases/download/" + rel["tag_name"] + "/"):
            return None
        return {"build": target, "url": url, "page": rel.get("html_url") or ("https://github.com/" + REPO + "/releases/tag/" + rel["tag_name"] if dev else PAGE), "name": a["name"], "size": a.get("size", 0), "digest": a.get("digest"), "auto": suf == "Setup.exe"}
    except Exception:
        return None


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise urllib.error.URLError("перенаправление на небезопасный адрес")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _https_open(u):
    op = urllib.request.build_opener(_HttpsOnly)
    return op.open(urllib.request.Request(u, headers={"User-Agent": "Torchlight"}), timeout=60)


def download(info, progress=None, opener=None):
    """Скачивает установщик во временную папку, проверяет размер. Возвращает путь."""
    opener = opener or _https_open
    if not str(info.get("url", "")).startswith("https://"):
        raise C.LauncherError("Обновление отклонено: адрес не https.")
    if not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", str(info.get("digest") or "")):
        raise C.LauncherError("Обновление отклонено: у файла нет контрольной суммы, ставить его небезопасно.")
    name = info["name"]
    if not name or os.path.basename(name) != name or "/" in name or chr(92) in name:
        raise C.LauncherError("Некорректное имя обновления.")
    folder = tempfile.mkdtemp(prefix="torchlight-up-")
    dest = os.path.join(folder, name)
    got = 0
    digest = hashlib.sha256()
    try:
        with opener(info["url"]) as r, open(dest, "wb") as f:
            while True:
                b = r.read(262144)
                if not b:
                    break
                f.write(b)
                got += len(b)
                digest.update(b)
                if progress:
                    progress(got, info.get("size", 0))
    except Exception as e:  # noqa
        shutil.rmtree(folder, ignore_errors=True)
        raise C.LauncherError("Обновление не скачалось: %s" % e)
    if info.get("size") and got != info["size"]:
        shutil.rmtree(folder, ignore_errors=True)
        raise C.LauncherError("Обновление скачалось не полностью (%d из %d байт). Попробуй ещё раз." % (got, info["size"]))
    expected = info.get("digest")
    if expected.lower() != "sha256:" + digest.hexdigest():
        shutil.rmtree(folder, ignore_errors=True)
        raise C.LauncherError("Контрольная сумма обновления не совпадает.")
    return dest


def run_installer(path, popen=None):
    """Тихая установка поверх и перезапуск лаунчера (только Windows)."""
    (popen or subprocess.Popen)([path, "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"])
