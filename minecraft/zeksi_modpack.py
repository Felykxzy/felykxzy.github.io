#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Сборщик модов для Майнкрафта (Prism Launcher).

Ты пишешь, какую сборку хочешь («магия, оптимизация, create»), а программа:
  1. ищет моды на Modrinth, а если там нет, то на CurseForge (нужен бесплатный ключ);
  2. добавляет нужные для них моды-зависимости;
  3. скачивает всё и собирает один файл-сборку (.zip), который Prism Launcher импортирует.

Ничего устанавливать не надо: только Python 3.8+ (на Windows в нём уже есть окно tkinter).
Запуск: дважды щёлкни по файлу или `python zeksi_modpack.py`.
Без окна: python zeksi_modpack.py --mc 1.20.1 --loader fabric --wish "магия, оптимизация" --out .
"""
import hashlib
import http.client
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

UA = "zeksi-modpack-builder/1.0 (github.com/Felykxzy)"
MR = "https://api.modrinth.com/v2"
CF = "https://api.curseforge.com/v1"
CF_GAME = 432          # Minecraft
CF_CLASS_MODS = 6      # раздел «Моды»
CF_LOADER = {"forge": 1, "fabric": 4, "quilt": 5, "neoforge": 6}
LOADER_UID = {"fabric": "net.fabricmc.fabric-loader", "quilt": "org.quiltmc.quilt-loader", "forge": "net.minecraftforge", "neoforge": "net.neoforged"}
CONFIG = os.path.join(os.path.expanduser("~"), ".zeksi_modpack.json")

# слово из описания -> жанры Modrinth
GENRES = [
    ("optimization", ["оптимиз", "фпс", "fps", "лаг", "производитель", "optimiz", "perform", "быстр"]),
    ("magic", ["маг", "колдов", "заклин", "ведьм", "magic", "spell", "wizard"]),
    ("technology", ["техно", "механизм", "автоматиз", "завод", "tech", "automat", "machine", "factory"]),
    ("adventure", ["приключ", "данж", "босс", "подзем", "подзем", "adventure", "dungeon", "quest", "квест"]),
    ("worldgen", ["генерац", "биом", "структур", "деревн", "worldgen", "biome", "structure"]),
    ("mobs", ["моб", "существа", "животн", "монстр", "creature", "animal"]),
    ("decoration", ["декор", "красив", "мебел", "строител", "строй", "decor", "furniture", "build"]),
    ("equipment", ["оружи", "брон", "инструмент", "weapon", "armor", "tool"]),
    ("food", ["еда", "готов", "кулинар", "food", "cook", "farm", "ферм"]),
    ("storage", ["хранил", "сундук", "инвентар", "storage", "chest", "backpack", "рюкзак"]),
    ("transportation", ["транспорт", "поезд", "машин", "самолёт", "самолет", "vehicle", "transport", "train"]),
    ("utility", ["утилит", "удобств", "utility", "qol"]),
    ("game-mechanics", ["механик", "выжива", "survival", "mechanic", "hardcore", "хардкор"]),
]
# слово из описания -> конкретные моды
PRESETS = [
    (["шейдер", "shader", "график", "graphic", "реалист"], ["Iris Shaders", "Sodium"]),
    (["миникарт", "minimap", "карта"], ["Xaero's Minimap"]),
    (["рецепт", "jei", "recipe"], ["Just Enough Items"]),
]
BASE_OPT = {
    "fabric": ["Sodium", "Lithium", "FerriteCore", "Mod Menu"],
    "forge": ["Embeddium", "FerriteCore", "Canary"],
    "neoforge": ["Sodium", "FerriteCore"],
    "quilt": ["Sodium", "Lithium", "FerriteCore"],
}


def norm(s):
    return "".join(c for c in s.casefold() if c.isalnum())


def parse_wish(text):
    """Из текста вида «магия, оптимизация, create» получаем жанры и названия модов."""
    genres, names = [], []
    for part in re.split(r"[,;\n]+", text or ""):
        p = part.strip()
        if not p:
            continue
        if p.startswith("mod:"):
            name = p[4:].strip()
            if name and name not in names:
                names.append(name)
            continue
        low = p.lower()
        hit = False
        for g, keys in GENRES:
            if any(k in low for k in keys):
                if g not in genres:
                    genres.append(g)
                hit = True
        for keys, mods in PRESETS:
            if any(k in low for k in keys):
                for m in mods:
                    if m not in names:
                        names.append(m)
                hit = True
        if not hit and p not in names:
            names.append(p)
    return genres, names


class SecureRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme.lower() != "https":
            raise urllib.error.URLError("Небезопасное перенаправление")
        if urllib.parse.urlsplit(req.full_url).netloc.lower() != urllib.parse.urlsplit(newurl).netloc.lower():
            if any(k.lower() in ("authorization", "x-api-key", "cookie") for k, _ in req.header_items()):
                raise urllib.error.URLError("Перенаправление запроса с ключом на другой сервер")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Net:
    """Все обращения в интернет здесь (в тестах подменяется)."""

    def __init__(self, cf_key="", cancel=None):
        self.cf_key = cf_key.strip()
        self._cancel = cancel

    def check_cancel(self):
        if getattr(self, "_cancel", None) is not None:
            self._cancel()

    def _retry_delay(self, seconds):
        until = time.monotonic() + seconds
        while True:
            self.check_cancel()
            remaining = until - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(0.2, remaining))

    def _open(self, url, headers=None):
        if not str(url).lower().startswith("https://"):
            raise urllib.error.URLError("разрешены только https-адреса: %s" % str(url)[:80])
        h = {"User-Agent": UA}
        h.update(headers or {})
        for attempt in range(4):
            self.check_cancel()
            try:
                with urllib.request.build_opener(SecureRedirect).open(urllib.request.Request(url, headers=h), timeout=30) as resp:
                    chunks = []
                    deadline = time.monotonic() + 600
                    while True:
                        self.check_cancel()
                        if time.monotonic() > deadline:
                            raise urllib.error.URLError("Истекло время загрузки")
                        chunk = resp.read1(256 * 1024)
                        if not chunk:
                            break
                        chunks.append(chunk)
                    data = b"".join(chunks)
                    cl = resp.headers.get("Content-Length")
                self.check_cancel()
                if cl and cl.isdigit() and len(data) != int(cl):
                    raise urllib.error.URLError("скачалось %d из %d байт" % (len(data), int(cl)))
                return data
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 3:
                    self._retry_delay(2 + attempt * 2)
                    continue
                raise
            except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError):
                if attempt < 3:
                    self._retry_delay(1.5)
                    continue
                raise

    def json(self, url, headers=None):
        return json.loads(self._open(url, headers).decode("utf-8"))

    def cf(self, path, **params):
        if not self.cf_key:
            raise RuntimeError("нет ключа CurseForge")
        q = urllib.parse.urlencode(params)
        return self.json(CF + path + ("?" + q if q else ""), {"x-api-key": self.cf_key})

    def bytes(self, url):
        return self._open(url)

    def post_json(self, url, body, headers=None):
        if urllib.parse.urlsplit(url).scheme.lower() != "https":
            raise urllib.error.URLError("Разрешены только HTTPS-адреса")
        h = {"User-Agent": UA, "Content-Type": "application/json"}
        h.update(headers or {})
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=h, method="POST")
        try:
            with urllib.request.build_opener(SecureRedirect).open(req, timeout=120) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise RuntimeError({401: "Ключ OpenRouter не подошёл. Проверь, что скопировал его целиком.",
                                402: "На ключе OpenRouter нет денег. Пополни баланс или выбери модель с :free.",
                                429: "Слишком много запросов к ИИ. Подожди минуту."}.get(e.code, "ИИ не ответил (код %s)." % e.code))


# ---------- загрузчик и версия ----------
def loader_version(net, mc, loader):
    if loader == "fabric":
        for v in net.json("https://meta.fabricmc.net/v2/versions/loader"):
            if v.get("stable"):
                return v["version"]
    if loader == "quilt":
        for v in net.json("https://meta.quiltmc.org/v3/versions/loader"):
            if "beta" not in v["version"] and "pre" not in v["version"]:
                return v["version"]
    if loader == "forge":
        promos = net.json("https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json")["promos"]
        return promos.get(mc + "-recommended") or promos.get(mc + "-latest")
    if loader == "neoforge":
        parts = mc.split(".")
        pre = "%s.%s." % (parts[1], parts[2] if len(parts) > 2 else "0")
        vs = [v for v in net.json("https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/neoforge")["versions"]
              if v.startswith(pre) and "beta" not in v and "alpha" not in v]
        return vs[-1] if vs else None
    return None


def release_versions(net):
    try:
        vs = net.json(MR + "/tag/game_version")
        return [v["version"] for v in vs if v.get("version_type") == "release"][:25]
    except Exception:
        return ["1.21.1", "1.20.4", "1.20.1", "1.19.2"]


# ---------- проверка скачанного ----------
def check_bytes(data, m):
    """(True, "") если файл целый: размер, контрольные суммы и, для .jar, целый zip внутри."""
    if not data:
        return False, "пустой файл"
    if m.get("size") and len(data) != int(m["size"]):
        return False, "размер %d вместо %d" % (len(data), int(m["size"]))
    if m.get("sha512") and hashlib.sha512(data).hexdigest() != m["sha512"].lower():
        return False, "не совпала контрольная сумма (sha512)"
    if m.get("sha1") and hashlib.sha1(data).hexdigest() != m["sha1"].lower():
        return False, "не совпала контрольная сумма"
    if str(m.get("filename", "")).lower().endswith(".jar"):
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
            if z.testzip() is not None or not z.namelist():
                return False, "файл повреждён (jar не открывается)"
        except Exception:
            return False, "файл повреждён (jar не открывается)"
    return True, ""


# ---------- сборка ----------
class Builder:
    def __init__(self, net, mc, loader, log=print, per_genre=3, max_total=40, base_opt=True, target=0):
        self.net, self.mc, self.loader = net, mc, loader
        self.log, self.per_genre, self.base_opt = log, per_genre, base_opt
        self.target = target                    # желаемое число модов (0 = как получится)
        self.max_total = max(max_total, target + 40)
        self.bad = []                           # что не скачалось: [(название, причина)]
        self.retry_wait = 1.0
        self.mods = []        # то, что скачаем
        self.manual = []      # то, что надо скачать вручную
        self.missing = []     # не найдено нигде
        self.seen = set()     # нормализованные названия
        self.seen_ids = set()
        self.incompat = {}    # id мода -> название того, с кем он не дружит

    # --- Modrinth ---
    def cats(self):
        return ["quilt", "fabric"] if self.loader == "quilt" else [self.loader]

    def mr_search_full(self, query, categories=None, limit=12, offset=0, index=None, libs=False):
        # Когда человек ищет по названию, показываем всё, в том числе библиотеки (TerraBlender, Fabric API...) и моды без пометки «клиент».
        libs = libs or bool((query or "").strip())
        facets = [["project_type:mod"], ["versions:" + self.mc], ["categories:" + c for c in self.cats()]]
        if not libs:
            facets.append(["client_side!=unsupported"])
            facets.append(["categories!=library"])
        if categories:
            facets.append(["categories:" + c for c in categories])
        q = urllib.parse.urlencode({"query": query, "facets": json.dumps(facets), "limit": limit, "offset": offset,
                                    "index": index or ("relevance" if query else "downloads")})
        return self.net.json(MR + "/search?" + q)

    def mr_search(self, query, categories=None, limit=12, offset=0):
        return self.mr_search_full(query, categories, limit, offset).get("hits", [])

    def mr_versions(self, pid):
        q = urllib.parse.urlencode({"loaders": json.dumps(self.cats()), "game_versions": json.dumps([self.mc])})
        vs = self.net.json("%s/project/%s/version?%s" % (MR, pid, q))
        if not vs:
            return []
        return sorted(vs, key=lambda v: v.get("version_type") != "release")

    def mr_version(self, pid):
        vs = self.mr_versions(pid)
        return vs[0] if vs else None

    def add_mr(self, pid, title, why, depth=0, version_id=None):
        """Resolve required dependencies transactionally, including pinned versions."""
        if depth > 100:
            return False
        try:
            existing = next((m for m in self.mods if m.get("src") == "Modrinth" and m.get("pid") == pid), None) if pid else None
            candidates = [None] if version_id or existing else self.mr_versions(pid)[:8] if pid else []
            for candidate in candidates:
                snapshot = (list(self.mods), set(self.seen_ids), set(self.seen), dict(self.incompat))
                try:
                    if self._add_mr(pid, title, why, depth, version_id, candidate):
                        return True
                except Exception as e:
                    self.log("  ! %s: %s" % (title, e))
                self.mods[:], self.seen_ids, self.seen, self.incompat = snapshot
        except Exception as e:
            self.log("  ! %s: %s" % (title, e))
        return False

    def _add_mr(self, pid, title, why, depth, version_id, candidate=None):
        if depth > 100:
            raise RuntimeError("Слишком глубокая цепочка зависимостей")
        if version_id:
            v = self.net.json(MR + "/version/" + urllib.parse.quote(str(version_id), safe=""))
            if pid and v.get("project_id") != pid:
                return False
            pid = v.get("project_id")
            if self.mc not in v.get("game_versions", []) or not set(self.cats()).intersection(v.get("loaders", [])):
                return False
        else:
            if not pid:
                return False
            existing = next((m for m in self.mods if m.get("src") == "Modrinth" and m.get("pid") == pid), None)
            if existing:
                return True
            v = candidate
        if not v or not pid:
            return False
        pid = v.get("project_id") or pid
        existing = next((m for m in self.mods if m.get("src") == "Modrinth" and m.get("pid") == pid), None)
        if existing:
            return not version_id or existing.get("version_id") == version_id
        conflict = self.incompat.get(pid) or self.incompat.get("version:" + str(v.get("id")))
        if conflict:
            self.log("  - %s: конфликт с %s" % (title, conflict))
            return False
        files = [f for f in v.get("files", []) if str(f.get("filename", "")).lower().endswith(".jar")
                 and os.path.basename(f["filename"]) == f["filename"] and "\\\\" not in f["filename"]
                 and f.get("url", "").startswith("https://")]
        f = next((x for x in files if x.get("primary")), files[0] if files else None)
        if not f or any(m["filename"] == f["filename"] for m in self.mods):
            return False
        deps = v.get("dependencies") or []
        for d in deps:
            if d.get("dependency_type") == "incompatible":
                other = d.get("project_id")
                pinned = d.get("version_id")
                if any(m.get("src") == "Modrinth" and
                       ((pinned and m.get("version_id") == pinned) or (not pinned and other and m.get("pid") == other))
                       for m in self.mods):
                    return False
        self.seen_ids.add("mr:" + pid)
        self.seen.add(norm(title))
        hs = f.get("hashes") or {}
        self.mods.append({"title": title, "filename": f["filename"], "url": f["url"],
                          "sha1": hs.get("sha1"), "sha512": hs.get("sha512"), "size": f.get("size"),
                          "src": "Modrinth", "why": why, "pid": pid, "version_id": v.get("id")})
        for d in deps:
            if d.get("dependency_type") == "incompatible":
                if d.get("version_id"):
                    self.incompat["version:" + d["version_id"]] = title
                elif d.get("project_id"):
                    self.incompat[d["project_id"]] = title
        for d in deps:
            if d.get("dependency_type") != "required":
                continue
            other, pinned = d.get("project_id"), d.get("version_id")
            if not other and pinned:
                other = self.net.json(MR + "/version/" + urllib.parse.quote(str(pinned), safe="")).get("project_id")
            if not other:
                self.log("  ! Неизвестная обязательная зависимость: %s" % d)
                return False
            p = self.net.json(MR + "/project/" + urllib.parse.quote(str(other), safe=""))
            label = p.get("title", other)
            if not self.add_mr(other, label, "нужен для «%s»" % title, depth + 1, pinned):
                self.log("  ! %s: не удалось подобрать зависимость %s" % (title, label))
                return False
        self.log("  + %s (Modrinth)" % title)
        return True

    # --- CurseForge ---
    def cf_ok(self):
        return bool(self.net.cf_key)

    def cf_search(self, query, limit=8):
        r = self.net.cf("/mods/search", gameId=CF_GAME, classId=CF_CLASS_MODS, searchFilter=query, gameVersion=self.mc,
                        modLoaderType=CF_LOADER[self.loader], sortField=2, sortOrder="desc", pageSize=limit)
        return r.get("data", [])

    def add_cf(self, mod, why, depth=0, file_id=None):
        title = mod.get("name", "?")
        key = "cf:%s" % mod["id"]
        if key in self.seen_ids or norm(title) in self.seen:
            return True
        r = self.net.cf("/mods/%s/files" % mod["id"], gameVersion=self.mc, modLoaderType=CF_LOADER[self.loader], pageSize=50 if file_id else 10)
        files = r.get("data", [])
        if file_id:
            files = [f for f in files if str(f.get("id")) == str(file_id)]
        if not files:
            return False
        rel = [f for f in files if f.get("releaseType") == 1]
        f = (rel or files)[0]
        filename = str(f.get("fileName", ""))
        if not filename.lower().endswith(".jar") or "/" in filename or chr(92) in filename or os.path.basename(filename) != filename:
            return False
        self.seen_ids.add(key)
        self.seen.add(norm(title))
        link = (mod.get("links") or {}).get("websiteUrl") or "https://www.curseforge.com/minecraft/mc-mods/" + mod.get("slug", "")
        if not f.get("downloadUrl"):
            self.manual.append({"title": title, "link": link, "why": "автор запретил скачивание программами"})
            self.log("  ! %s (CurseForge): скачай вручную" % title)
            return True
        sha1 = next((h["value"] for h in f.get("hashes", []) if h.get("algo") == 1), None)
        self.mods.append({"title": title, "filename": f["fileName"], "url": f["downloadUrl"], "sha1": sha1, "size": f.get("fileLength"), "src": "CurseForge", "why": why, "pid": str(mod["id"]), "version_id": str(f.get("id", ""))})
        self.log("  + %s (CurseForge)" % title)
        if depth < 3:
            for d in f.get("dependencies") or []:
                if d.get("relationType") == 3:
                    try:
                        m = self.net.cf("/mods/%s" % d["modId"]).get("data")
                        if m:
                            self.add_cf(m, "нужен для «%s»" % title, depth + 1)
                    except Exception:
                        pass
        return True

    def resolve_mr_name(self, name, why):
        """Exact project slug/title first; libraries are valid named results."""
        wanted = norm(name)
        if not wanted:
            return False
        slug = re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-")
        if slug:
            try:
                p = self.net.json(MR + "/project/" + urllib.parse.quote(slug, safe=""))
                if p.get("project_type") == "mod" and wanted in (norm(p.get("title", "")), norm(p.get("slug", ""))):
                    if self.add_mr(p["id"], p["title"], why):
                        return True
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    self.log("  Modrinth: %s" % e)
            except Exception as e:
                self.log("  Modrinth: %s" % e)
        hits = self.mr_search_full(name, limit=50, libs=True).get("hits", [])
        for h in hits:
            if wanted in (norm(h.get("title", "")), norm(h.get("slug", "")), norm(h.get("project_id", ""))):
                if self.add_mr(h["project_id"], h["title"], why):
                    return True
        return False

    # --- по названию: сначала Modrinth, потом CurseForge ---
    def add_by_name(self, name, why):
        if len(self.mods) >= self.max_total:
            return
        try:
            if self.resolve_mr_name(name, why):
                return
        except Exception as e:
            self.log("  Modrinth не ответил на «%s»: %s" % (name, e))
        if self.cf_ok():
            try:
                for m in self.cf_search(name, 5):
                    if norm(name) in norm(m["name"]) or norm(m["name"]) in norm(name):
                        if self.add_cf(m, why):
                            return
            except Exception as e:
                self.log("  CurseForge не ответил на «%s»: %s" % (name, e))
        self.missing.append(name)
        self.log("  - «%s»: не нашёл для %s %s" % (name, self.loader, self.mc) + ("" if self.cf_ok() else " (CurseForge выключен: нет ключа)"))

    def add_genre(self, genre):
        self.log("Жанр «%s»:" % genre)
        got = 0
        try:
            for h in self.mr_search("", [genre], limit=self.per_genre * 3 + 3):
                if got >= self.per_genre or len(self.mods) >= self.max_total:
                    break
                n = len(self.mods)
                if self.add_mr(h["project_id"], h["title"], "жанр «%s»" % genre):
                    if len(self.mods) > n:
                        got += 1
        except Exception as e:
            self.log("  Modrinth не ответил: %s" % e)
        if not got:
            self.log("  ничего подходящего для %s %s" % (self.loader, self.mc))

    def catalog_page(self, query="", genre=None, limit=50, offset=0, index=None, libs=False):
        """Одна страница каталога: (список модов, сколько всего нашлось)."""
        r = self.mr_search_full(query.strip(), [genre] if genre else None, limit, offset, index, libs)
        items = [{"id": h["project_id"], "title": h["title"], "downloads": h.get("downloads", 0), "desc": h.get("description", ""), "icon": h.get("icon_url") or ""} for h in r.get("hits", [])]
        return items, r.get("total_hits", len(items))

    def catalog(self, query="", genre=None, limit=40):
        """Список модов для окна выбора вручную (первая страница)."""
        return self.catalog_page(query, genre, limit)[0]

    def build(self, wish, manual=None):
        genres, names = parse_wish(wish)
        for pid, title in (manual or []):
            if len(self.mods) < self.max_total + len(manual or []):
                self.log("Выбрано тобой: %s" % title)
                if not self.add_mr(pid, title, "выбрано вручную"):
                    self.missing.append(title)
                    self.log("  - «%s»: нет версии для %s %s" % (title, self.loader, self.mc))
        self.log("Версия %s, загрузчик %s" % (self.mc, self.loader))
        self.log("Жанры: %s" % (", ".join(genres) or "нет") + " | Моды по названию: %s" % (", ".join(names) or "нет"))
        if self.base_opt and "optimization" not in genres:
            names = BASE_OPT.get(self.loader, []) + [n for n in names if n not in BASE_OPT.get(self.loader, [])]
        for n in names:
            self.log("Ищу «%s»:" % n)
            self.add_by_name(n, "ты просил" if n not in BASE_OPT.get(self.loader, []) else "базовая оптимизация")
        for g in genres:
            self.add_genre(g)
        if self.target:
            self.top_up(genres)
        return self.mods

    def top_up(self, chosen):
        """Добирает самые популярные моды по жанрам, пока не наберётся нужное число."""
        if len(self.mods) >= self.target:
            return
        self.log("Добираю до %d модов самыми популярными…" % self.target)
        order = list(chosen) + [g for g in ["utility", "optimization", "adventure", "decoration", "technology", "magic", "mobs", "equipment",
                                            "food", "storage", "worldgen", "transportation", "game-mechanics"] if g not in chosen]
        idle = 0
        for page in range(6):
            before = len(self.mods)
            for g in order:
                if len(self.mods) >= self.target:
                    break
                try:
                    hits = self.mr_search("", [g], limit=20, offset=page * 20)
                except Exception as e:
                    self.log("  Modrinth не ответил: %s" % e)
                    continue
                for h in hits:
                    if len(self.mods) >= self.target:
                        break
                    try:
                        n = len(self.mods)
                        self.add_mr(h["project_id"], h["title"], "популярный, жанр «%s»" % g)
                    except Exception:
                        pass
            if len(self.mods) >= self.target:
                return
            idle = idle + 1 if len(self.mods) == before else 0
            if idle >= 2:
                break
        self.log("  ! Нашлось только %d модов: для этой версии больше подходящих нет." % len(self.mods))

    # --- скачивание с проверкой ---
    def _fetch(self, m):
        """Скачивает мод и проверяет. До 3 попыток. Возвращает (данные, "") или (None, причина)."""
        err = ""
        for attempt in range(3):
            getattr(self.net, "check_cancel", lambda: None)()
            try:
                data = self.net.bytes(m["url"])
                ok, err = check_bytes(data, m)
                if ok:
                    return data, ""
            except Exception as e:
                getattr(self.net, "check_cancel", lambda: None)()
                err = str(e)
            if attempt < 2:
                self.log("  повтор (%s)" % err)
                time.sleep(self.retry_wait * (attempt + 1))
        return None, err

    @staticmethod
    def _write_atomic(path, data):
        """Пишем во временный файл и только потом переименовываем: недокачанного файла под настоящим именем не бывает."""
        tmp = path + ".part"
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp, path)

    def _instance_files(self, name, comps_log=True):
        lv = loader_version(self.net, self.mc, self.loader)
        if not lv:
            self.log("  ! Не удалось узнать версию загрузчика %s. Prism предложит выбрать её сам." % self.loader)
        comps = [{"uid": "net.minecraft", "version": self.mc, "important": True}]
        if self.loader in ("fabric", "quilt"):
            comps.append({"uid": "net.fabricmc.intermediary", "version": self.mc, "dependencyOnly": True})
        if lv:
            comps.append({"uid": LOADER_UID[self.loader], "version": lv})
        cfg = "InstanceType=OneSix\nname=%s\niconKey=default\nOverrideMemory=true\nMaxMemAlloc=4096\nMinMemAlloc=1024\n" % name
        return cfg, json.dumps({"components": comps, "formatVersion": 1}, indent=2)

    def write_pack(self, out_dir, name):
        safe = re.sub(r'[\\/:*?"<>|]', "", name).strip() or "Моя сборка"
        cfg, pack = self._instance_files(safe)
        path = os.path.join(out_dir, safe + ".zip")
        ok, bad = 0, []
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("instance.cfg", cfg)
            z.writestr("mmc-pack.json", pack)
            z.writestr(".minecraft/mods/.keep", "")
            for i, m in enumerate(self.mods, 1):
                self.log("Скачиваю %d/%d: %s" % (i, len(self.mods), m["filename"]))
                data, err = self._fetch(m)
                if data is None:
                    bad.append((m["title"], err))
                    self.log("  ! ошибка: %s (%s)" % (m["title"], err))
                    continue
                z.writestr(".minecraft/mods/" + m["filename"], data)
                ok += 1
            self.bad = bad
            report = self.report(bad, ok)
            z.writestr("ОТЧЁТ.txt", report)
        with io.open(os.path.join(out_dir, safe + " — отчёт.txt"), "w", encoding="utf-8") as f:
            f.write(report)
        self._finish(ok, bad, path)
        return path, ok, report

    def install_to(self, folder):
        """Кладёт моды в папку mods экземпляра. Каждый файл проверяется; битые и недокачанные заменяются."""
        mods_dir, _, _ = detect_instance(folder)
        os.makedirs(mods_dir, exist_ok=True)
        for f in os.listdir(mods_dir):          # хвосты прошлых неудачных попыток
            if f.endswith(".part"):
                try:
                    os.remove(os.path.join(mods_dir, f))
                except OSError:
                    pass
        ok, bad = 0, []
        for i, m in enumerate(self.mods, 1):
            dest = os.path.join(mods_dir, m["filename"])
            if os.path.exists(dest):
                try:
                    with open(dest, "rb") as f:
                        good, why = check_bytes(f.read(), m)
                except OSError as e:
                    good, why = False, str(e)
                if good:
                    self.log("Уже есть и целый: %s" % m["filename"])
                    ok += 1
                    continue
                self.log("  ! %s был повреждён или недокачан (%s), качаю заново" % (m["filename"], why))
            self.log("Скачиваю %d/%d: %s" % (i, len(self.mods), m["filename"]))
            data, err = self._fetch(m)
            if data is None:
                bad.append((m["title"], err))
                self.log("  ! ошибка: %s (%s)" % (m["title"], err))
                continue
            try:
                self._write_atomic(dest, data)
                ok += 1
            except OSError as e:
                bad.append((m["title"], "не удалось записать файл: %s" % e))
                self.log("  ! ошибка записи: %s (%s)" % (m["title"], e))
        # итоговая проверка: перечитываем всё с диска
        self.log("Проверяю все файлы на диске…")
        for m in self.mods:
            if any(b[0] == m["title"] for b in bad):
                continue
            dest = os.path.join(mods_dir, m["filename"])
            try:
                with open(dest, "rb") as f:
                    good, why = check_bytes(f.read(), m)
            except OSError as e:
                good, why = False, str(e)
            if not good:
                ok -= 1
                bad.append((m["title"], "после проверки: " + why))
                self.log("  ! %s: %s" % (m["title"], why))
        self.bad = bad
        report = self.report(bad, ok)
        try:
            with io.open(os.path.join(os.path.dirname(mods_dir.rstrip("/\\")) or folder, "отчёт сборщика модов.txt"), "w", encoding="utf-8") as f:
                f.write(report)
        except OSError:
            pass
        self._finish(ok, bad, mods_dir)
        return mods_dir, ok, report

    def create_instance(self, instances_dir, name):
        """Создаёт в Prism новый экземпляр (версия игры, загрузчик, моды). Возвращает путь к нему."""
        safe = re.sub(r'[\\/:*?"<>|]', "", name).strip() or "Моя сборка"
        path, n = os.path.join(instances_dir, safe), 2
        while os.path.exists(path):
            path = os.path.join(instances_dir, "%s (%d)" % (safe, n))
            n += 1
        label = os.path.basename(path)
        cfg, pack = self._instance_files(label)
        os.makedirs(os.path.join(path, ".minecraft", "mods"))
        with io.open(os.path.join(path, "instance.cfg"), "w", encoding="utf-8", newline="\n") as f:
            f.write(cfg)
        with io.open(os.path.join(path, "mmc-pack.json"), "w", encoding="utf-8", newline="\n") as f:
            f.write(pack)
        self.log("Создал сборку «%s» в Prism: %s" % (label, path))
        self.install_to(path)
        return path

    def create_vanilla(self, name, mojang_dir=None):
        """Делает профиль в обычном лаунчере Minecraft (Fabric/Quilt): ставит загрузчик, кладёт моды в отдельную папку.
        Возвращает (папка игры, id профиля)."""
        if self.loader not in ("fabric", "quilt"):
            raise RuntimeError("Для обычного лаунчера сейчас поддерживаются Fabric и Quilt. Для %s выбери Prism." % self.loader)
        mdir = mojang_dir or find_mojang_dir()
        lv = loader_version(self.net, self.mc, self.loader)
        if not lv:
            raise RuntimeError("Не удалось узнать версию загрузчика %s для Minecraft %s." % (self.loader, self.mc))
        base = "https://meta.fabricmc.net/v2" if self.loader == "fabric" else "https://meta.quiltmc.org/v3"
        prof = self.net.json("%s/versions/loader/%s/%s/profile/json" % (base, urllib.parse.quote(self.mc), urllib.parse.quote(lv)))
        vid = prof.get("id")
        if not vid or not re.match(r"^[\w.+\-]+$", vid):
            raise RuntimeError("Загрузчик вернул странный ответ, попробуй позже.")
        vdir = os.path.join(mdir, "versions", vid)
        os.makedirs(vdir, exist_ok=True)
        with io.open(os.path.join(vdir, vid + ".json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(prof, f, indent=2)
        self.log("Поставил %s %s для Minecraft %s в обычный лаунчер" % (self.loader, lv, self.mc))
        safe = re.sub(r'[\\/:*?"<>|]', "", name).strip() or "Моя сборка"
        game = os.path.join(mdir, "zeksi-sborki", safe)
        n = 2
        while os.path.exists(game):
            game = os.path.join(mdir, "zeksi-sborki", "%s (%d)" % (safe, n))
            n += 1
        os.makedirs(os.path.join(game, "mods"))
        pid = "zeksi-" + re.sub(r"[^\w]+", "-", os.path.basename(game), flags=re.U).strip("-").lower()
        pf = os.path.join(mdir, "launcher_profiles.json")
        data = {"profiles": {}, "version": 3}
        if os.path.exists(pf):
            try:
                with io.open(pf, encoding="utf-8") as f:
                    data = json.load(f)
                if not os.path.exists(pf + ".zeksi-bak"):
                    with io.open(pf + ".zeksi-bak", "w", encoding="utf-8") as f:
                        json.dump(data, f)
            except Exception:
                raise RuntimeError("Не смог прочитать launcher_profiles.json (файл повреждён?). Я его не трогал.")
        now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        data.setdefault("profiles", {})[pid] = {"name": os.path.basename(game), "type": "custom", "created": now, "lastUsed": now,
                                                "icon": "Furnace", "lastVersionId": vid, "gameDir": game, "javaArgs": "-Xmx4G"}
        self._write_atomic(pf, json.dumps(data, indent=2).encode("utf-8"))
        self.log("Создал профиль «%s» в обычном лаунчере" % os.path.basename(game))
        self.install_to(game)
        return game, pid

    def _finish(self, ok, bad, where):
        total = len(self.mods)
        if bad:
            self.log("ВНИМАНИЕ: не скачалось %d из %d модов:" % (len(bad), total))
            for t, why in bad:
                self.log("  ! %s: %s" % (t, why))
            self.log("Остальные %d модов скачаны и проверены, они целые." % ok)
        else:
            self.log("Готово: все %d модов скачаны и проверены (%s)" % (ok, where))

    def report(self, bad, ok=None):
        L = ["Сборка: Minecraft %s, %s" % (self.mc, self.loader), ""]
        if ok is not None:
            L += ["Скачано и проверено: %d из %d" % (ok, len(self.mods)), ""]
        L.append("Моды в сборке:")
        for m in self.mods:
            L.append("  - %s [%s] — %s" % (m["title"], m["src"], m["why"]))
        if self.manual:
            L += ["", "Скачай вручную и положи в папку mods:"]
            L += ["  - %s: %s (%s)" % (x["title"], x["link"], x["why"]) for x in self.manual]
        if self.missing:
            L += ["", "Не нашёл (для этой версии и загрузчика):"] + ["  - " + x for x in self.missing]
        if bad:
            L += ["", "Не скачалось:"] + ["  - %s: %s" % b for b in bad]
        return "\n".join(L) + "\n"


def find_prism():
    """Ищет Prism Launcher (и родственные) на компьютере. Возвращает [(название, папка instances)]."""
    home = os.path.expanduser("~")
    env = os.environ
    roots = []
    if os.name == "nt":
        roots = [env.get("APPDATA", ""), env.get("LOCALAPPDATA", "")]
    elif sys.platform == "darwin":
        roots = [os.path.join(home, "Library", "Application Support")]
    else:
        roots = [os.path.join(home, ".local", "share"), os.path.join(home, ".var", "app", "org.prismlauncher.PrismLauncher", "data")]
    homes = []   # (название, папка данных, имя файла настроек)
    for r in roots:
        if r:
            for nm, cfgname in (("PrismLauncher", "prismlauncher.cfg"), ("PolyMC", "polymc.cfg"), ("MultiMC", "multimc.cfg")):
                homes.append((nm, os.path.join(r, nm), cfgname))
    # переносная версия: лежит где-то в папке, рядом с ней prismlauncher.cfg
    extra = [os.path.join(env.get("LOCALAPPDATA", ""), "Programs", "PrismLauncher"), os.path.join(env.get("ProgramFiles", ""), "Prism Launcher"),
             os.path.join(env.get("ProgramFiles", ""), "PrismLauncher"), "C:\\PrismLauncher", os.path.join(home, "scoop", "apps", "prismlauncher", "current")]
    for base in (os.path.join(home, "Desktop"), os.path.join(home, "Downloads"), os.path.join(home, "Documents")):
        try:
            for d in os.listdir(base):
                if "prism" in d.lower() or "polymc" in d.lower() or "multimc" in d.lower():
                    extra.append(os.path.join(base, d))
                    extra.append(os.path.join(base, d, d))
        except OSError:
            pass
    for e in extra:
        for cfgname in ("prismlauncher.cfg", "polymc.cfg", "multimc.cfg"):
            if os.path.exists(os.path.join(e, cfgname)):
                homes.append((os.path.basename(e) or "Prism", e, cfgname))
    found, seen = [], set()
    for nm, d, cfgname in homes:
        if not os.path.isdir(d):
            continue
        inst = "instances"
        try:
            with io.open(os.path.join(d, cfgname), encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if line.startswith("InstanceDir="):
                        inst = line.split("=", 1)[1].strip() or inst
        except OSError:
            pass
        p = inst if os.path.isabs(inst) else os.path.join(d, inst)
        key = os.path.normcase(os.path.abspath(p))
        if os.path.isdir(p) and key not in seen:
            seen.add(key)
            found.append((nm, p))
    return found


def find_mojang_dir():
    """Папка данных обычного лаунчера Minecraft."""
    if os.name == "nt":
        return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), ".minecraft")
    if sys.platform == "darwin":
        return os.path.join(os.path.expanduser("~"), "Library", "Application Support", "minecraft")
    return os.path.join(os.path.expanduser("~"), ".minecraft")


def _exe_candidates_prism(instances_dir):
    inst = os.path.abspath(instances_dir)
    env = os.environ
    c = []
    d = os.path.dirname(inst)                      # папка данных или переносная версия
    for nm in ("prismlauncher.exe", "PrismLauncher.exe", "polymc.exe", "MultiMC.exe", "prismlauncher", "PrismLauncher"):
        c.append(os.path.join(d, nm))
    if os.name == "nt":
        for r in (env.get("LOCALAPPDATA", ""), env.get("ProgramFiles", ""), env.get("ProgramFiles(x86)", "")):
            if r:
                for sub in ("Programs\\PrismLauncher", "Prism Launcher", "PrismLauncher"):
                    c.append(os.path.join(r, sub, "prismlauncher.exe"))
        c += ["C:\\PrismLauncher\\prismlauncher.exe"]
    elif sys.platform == "darwin":
        c += ["/Applications/Prism Launcher.app/Contents/MacOS/prismlauncher"]
    return c


def launch_prism(instances_dir, instance_path, run=None, exists=os.path.exists):
    """Запускает игру из Prism. Возвращает (получилось, что сказать человеку)."""
    run = run or (lambda cmd: subprocess.Popen(cmd, close_fds=True))
    iid = os.path.basename(os.path.abspath(instance_path))
    exe = next((p for p in _exe_candidates_prism(instances_dir) if exists(p)), None)
    cmds = []
    if exe:
        cmds.append([exe, "--launch", iid])
    cmds.append(["prismlauncher", "--launch", iid])
    cmds.append(["flatpak", "run", "org.prismlauncher.PrismLauncher", "--launch", iid])
    for cmd in cmds:
        try:
            run(cmd)
            return True, "Запускаю «%s» через Prism. Первый запуск может долго качать игру: это нормально." % iid
        except (OSError, ValueError):
            continue
    return False, "Не нашёл, как запустить Prism сам. Открой Prism: сборка «%s» уже в списке, нажми на неё и «Запуск»." % iid


def launch_mojang(run=None, exists=os.path.exists):
    """Открывает обычный лаунчер Minecraft. Нужный профиль в нём уже выбран (он последний использованный)."""
    run = run or (lambda cmd: subprocess.Popen(cmd, close_fds=True))
    cmds = []
    if os.name == "nt":
        env = os.environ
        for r in (env.get("ProgramFiles(x86)", ""), env.get("ProgramFiles", "")):
            if r:
                p = os.path.join(r, "Minecraft Launcher", "MinecraftLauncher.exe")
                if exists(p):
                    cmds.append([p])
        cmds.append(["explorer.exe", "shell:AppsFolder\\Microsoft.4297127D64EC6_8wekyb3d8bbwe!Minecraft"])
    elif sys.platform == "darwin":
        cmds.append(["open", "-a", "Minecraft"])
    else:
        cmds += [["minecraft-launcher"], ["flatpak", "run", "com.mojang.Minecraft"]]
    for cmd in cmds:
        try:
            run(cmd)
            return True, "Открываю лаунчер Minecraft. Профиль со сборкой уже выбран, нажми «Играть»."
        except (OSError, ValueError):
            continue
    return False, "Не нашёл лаунчер Minecraft. Открой его сам: профиль со сборкой уже создан и выбран."


AI_KEYS = [g for g, _ in GENRES]


def clean_key(v):
    v = re.sub(r"[\"'«»“”‘’`]", "", v or "")
    v = re.sub(r"^\s*bearer\s+", "", v, flags=re.I)
    return re.sub(r"\s", "", v)


# Set a verified public HTTPS endpoint after deploying the separate AI service.
SHARED_AI_URL = ""
SHARED_AI_MODE = "zexora-shared-ai"

def shared_ai_endpoint():
    url = os.environ.get("ZEXORA_AI_PROXY_URL", SHARED_AI_URL).strip()
    parsed = urllib.parse.urlsplit(url)
    return url if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment else ""


def ai_pick(net, key, model, text, mc, loader, want=12):
    """Просит ИИ (OpenRouter) подобрать моды. Возвращает (строка для поиска, пояснение)."""
    sysmsg = ("Ты помощник по сборкам модов Minecraft. Игрок описывает, какую сборку хочет. Подбери до %d реально существующих модов для Minecraft %s "
              "и загрузчика %s. Называй моды точно так, как они называются на Modrinth (например: Sodium, Create, Xaero's Minimap). "
              "Не придумывай несуществующих. Ответь ТОЛЬКО JSON без пояснений и без markdown: "
              '{"mods":["название"],"genres":[ключи из списка: %s],"note":"одно короткое предложение по-русски, что получилось"}.') % (want, mc, loader, ", ".join(AI_KEYS))
    if key == SHARED_AI_MODE:
        endpoint = shared_ai_endpoint()
        if not endpoint:
            raise RuntimeError("Общий ИИ-сервис пока не подключён.")
        r = net.post_json(endpoint, {"wish":text,"minecraft":mc,"loader":loader,"want":want})
    else:
        r = net.post_json("https://openrouter.ai/api/v1/chat/completions",
                          {"model": model, "temperature": 0.3, "max_tokens": 3000,
                           "messages": [{"role": "system", "content": sysmsg}, {"role": "user", "content": text}]},
                          {"Authorization": "Bearer " + key, "HTTP-Referer": "https://felykxzy.github.io/minecraft/", "X-Title": "Zexora modpack builder"})
    try:
        t = r["choices"][0]["message"]["content"]
        o = json.loads(re.search(r"\{.*\}", t, re.S).group(0))
    except Exception:
        raise RuntimeError("ИИ ответил не так, как нужно. Попробуй ещё раз или другую модель.")
    mods = [str(x).strip() for x in (o.get("mods") or []) if str(x).strip() and len(str(x)) < 60 and "," not in str(x)][:want]
    kws = [dict(GENRES)[g][0] for g in (o.get("genres") or []) if g in AI_KEYS]
    if not mods and not kws:
        raise RuntimeError("ИИ ничего не подобрал. Опиши подробнее.")
    return ", ".join(["mod:" + m for m in mods] + kws), str(o.get("note") or "")


def detect_instance(folder):
    """По выбранной папке находим папку mods и, если это экземпляр Prism, версию игры и загрузчик."""
    folder = os.path.abspath(folder)
    mc = loader = None
    for base in (folder, os.path.dirname(folder)):
        p = os.path.join(base, "mmc-pack.json")
        if os.path.exists(p):
            try:
                with io.open(p, encoding="utf-8") as f:
                    for c in json.load(f).get("components", []):
                        if c.get("uid") == "net.minecraft":
                            mc = c.get("version")
                        for ld, uid in LOADER_UID.items():
                            if c.get("uid") == uid:
                                loader = ld
            except Exception:
                pass
            break
    if os.path.basename(folder).lower() == "mods":
        mods = folder
    else:
        mods = None
        for sub in (".minecraft", "minecraft", ""):
            cand = os.path.join(folder, sub) if sub else folder
            if os.path.isdir(os.path.join(cand, "mods")):
                mods = os.path.join(cand, "mods")
                break
        if not mods:
            for sub in (".minecraft", "minecraft"):
                if os.path.isdir(os.path.join(folder, sub)):
                    mods = os.path.join(folder, sub, "mods")
                    break
        mods = mods or os.path.join(folder, "mods")
    return mods, mc, loader


def load_cfg(path=None):
    try:
        with io.open(path or CONFIG, encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cfg(d, path=None):
    import tempfile
    dest = os.path.abspath(path or CONFIG)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".settings-", dir=os.path.dirname(dest))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


# ---------- окно ----------
BG, CARD, FIELD, LINE = "#0d1220", "#1a2236", "#252f49", "#080b14"
INK, MUT, GREEN, GREEN_H, VIOLET = "#eef2ff", "#9fabcf", "#62d140", "#7cea58", "#3fe3d3"
SEL = "#2c5a2a"      # выбранная плитка
MONO = "Courier New"  # квадратный шрифт для заголовков
# значки жанров (только знаки из основного набора, чтобы Tk не падал)
SIZES = [("Свой выбор", 0), ("Средняя (~30 модов)", 30), ("Большая (~80)", 80), ("Огромная (~150)", 150), ("Максимум (~250)", 250)]
CHIP_ICON = {"Оптимизация": "⚡", "Шейдеры": "✨", "Магия": "✦", "Техно": "⚙", "Приключения": "⚔", "Мобы": "☻", "Декор": "✿", "Еда": "☕", "Оружие и броня": "⚒", "Хранилища": "▣", "Миникарта": "⌖", "Транспорт": "➤", "Выживание": "❤", "Удобства": "✚"}
CHIPS = [("Оптимизация", "оптимизация"), ("Шейдеры", "шейдеры"), ("Магия", "магия"), ("Техно", "техно"), ("Приключения", "приключения"),
         ("Мобы", "мобы"), ("Декор", "декор"), ("Еда", "еда"), ("Оружие и броня", "оружие"), ("Хранилища", "хранилища"),
         ("Миникарта", "миникарта"), ("Транспорт", "транспорт"), ("Выживание", "выживание"), ("Удобства", "утилиты")]


GENRE_LABELS = [("Любой жанр", None), ("Оптимизация", "optimization"), ("Магия", "magic"), ("Техно", "technology"), ("Приключения", "adventure"),
                ("Мобы", "mobs"), ("Декор", "decoration"), ("Еда", "food"), ("Оружие и броня", "equipment"), ("Хранилища", "storage"),
                ("Транспорт", "transportation"), ("Генерация мира", "worldgen"), ("Удобства", "utility"), ("Механики", "game-mechanics")]


def png_width(data):
    """Ширина PNG из заголовка (без внешних библиотек). 0, если это не PNG."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 24:
        return int.from_bytes(data[16:20], "big")
    return 0


def shrink_factor(width, target=48):
    return max(1, int(round(width / float(target)))) if width else 1


def fmt_num(n):
    return ("%.1fM" % (n / 1e6) if n >= 1e6 else "%dk" % (n // 1000) if n >= 1000 else str(n)).replace(".0M", "M")


def gui():
    import threading
    import queue
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    cfg = load_cfg()
    root = tk.Tk()
    root.title("Сборщик модов")
    root.configure(bg=BG)
    root.geometry("800x860")
    root.minsize(740, 680)
    F = "Segoe UI"
    q = queue.Queue()

    st = ttk.Style()
    try:
        st.theme_use("clam")
    except Exception:
        pass
    st.configure("TCombobox", fieldbackground=FIELD, background=FIELD, foreground=INK, arrowcolor=GREEN, bordercolor=LINE, lightcolor=FIELD, darkcolor=FIELD, padding=6)
    st.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", INK)])
    st.configure("TSpinbox", fieldbackground=FIELD, background=FIELD, foreground=INK, arrowcolor=GREEN, bordercolor=LINE, padding=6)
    st.configure("Green.Horizontal.TProgressbar", thickness=18, troughcolor="#10162a", background=GREEN, bordercolor=LINE, lightcolor="#8cf05a", darkcolor="#3a9a25")
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", INK)
    root.option_add("*TCombobox*Listbox.selectBackground", VIOLET)
    root.option_add("*TCombobox*Listbox.selectForeground", "#05302c")

    def card(parent, title, hint=""):
        outer = tk.Frame(parent, bg=CARD, highlightthickness=3, highlightbackground=LINE)
        outer.pack(fill="x", padx=18, pady=7)
        tk.Frame(outer, bg=GREEN, height=3).pack(fill="x")
        tk.Label(outer, text=title, bg=CARD, fg=INK, font=(MONO, 12, "bold")).pack(anchor="w", padx=14, pady=(10, 0))
        if hint:
            tk.Label(outer, text=hint, bg=CARD, fg=MUT, font=(F, 9), justify="left", wraplength=700).pack(anchor="w", padx=14)
        inner = tk.Frame(outer, bg=CARD)
        inner.pack(fill="x", padx=14, pady=(6, 12))
        return inner

    def entry(parent, var=None, width=30, show=None):
        return tk.Entry(parent, textvariable=var, width=width, show=show, bg=FIELD, fg=INK, insertbackground=GREEN, relief="flat",
                        font=(F, 11), highlightthickness=2, highlightbackground=LINE, highlightcolor=GREEN)

    class Btn(tk.Label):
        def __init__(self, parent, text, cmd, primary=False):
            self.bg = GREEN if primary else FIELD
            self.hv = GREEN_H if primary else LINE
            self.fg = "#07210f" if primary else INK
            tk.Label.__init__(self, parent, text=text, bg=self.bg, fg=self.fg, font=(F, 11, "bold"), padx=16, pady=10, cursor="hand2",
                              relief="raised", bd=3, highlightthickness=2, highlightbackground=LINE)
            self.cmd, self.on = cmd, True
            self.bind("<Enter>", lambda e: self.on and self.config(bg=self.hv))
            self.bind("<Leave>", lambda e: self.config(bg=self.bg if self.on else LINE, relief="raised"))
            self.bind("<ButtonPress-1>", lambda e: self.on and self.config(relief="sunken"))

            def release(e):
                self.config(relief="raised")
                if self.on:
                    self.cmd()
            self.bind("<ButtonRelease-1>", release)

        def enable(self, v):
            self.on = v
            self.config(bg=self.bg if v else LINE, fg=self.fg if v else MUT, cursor="hand2" if v else "arrow")

    # заголовок
    # шапка: небо, солнце, облака, трава и земля, как в игре
    hero = tk.Canvas(root, height=124, bg=BG, highlightthickness=0)
    hero.pack(fill="x")

    def draw_hero(e=None):
        w = max(hero.winfo_width(), 780)
        hero.delete("all")
        for i, c in enumerate(["#17335f", "#1d417a", "#244f8f", "#2c5c9e", "#3f78b8", "#5f9bd6"]):
            hero.create_rectangle(0, i * 15, w, i * 15 + 15, fill=c, outline="")
        hero.create_rectangle(w - 70, 18, w - 36, 52, fill="#ffe27a", outline="#fff3b0", width=3)
        for x, y in ((w // 3, 26), (w // 2 + 60, 12), (w - 220, 44)):
            hero.create_rectangle(x, y, x + 44, y + 14, fill="#ffffff", outline="")
            hero.create_rectangle(x + 10, y - 10, x + 30, y, fill="#ffffff", outline="")
        hero.create_rectangle(0, 92, w, 104, fill=GREEN, outline="")
        hero.create_rectangle(0, 104, w, 124, fill="#7b4f2e", outline="")
        for x in range(0, w, 32):
            hero.create_rectangle(x, 104, x + 16, 124, fill="#6a4226", outline="")
        # куб-логотип
        hero.create_polygon([(48, 22), (76, 36), (48, 50), (20, 36)], fill="#7be05a", outline="#08140a", width=2)
        hero.create_polygon([(20, 36), (48, 50), (48, 80), (20, 66)], fill="#8a5a34", outline="#08140a", width=2)
        hero.create_polygon([(76, 36), (48, 50), (48, 80), (76, 66)], fill="#6b4426", outline="#08140a", width=2)
        hero.create_text(97, 38, text="СБОРЩИК МОДОВ", anchor="w", font=(MONO, 24, "bold"), fill="#0b2a1a")
        hero.create_text(94, 35, text="СБОРЩИК МОДОВ", anchor="w", font=(MONO, 24, "bold"), fill="#ffffff")
        hero.create_text(96, 70, text="Выбери, что хочешь. Программа найдёт моды, скачает их и положит куда нужно.", anchor="w", font=(F, 10), fill="#dbe8ff")
    hero.bind("<Configure>", draw_hero)
    draw_hero()

    # нижняя панель (кнопки, полоса, журнал) всегда видна, карточки сверху прокручиваются
    bottom = tk.Frame(root, bg=BG)
    bottom.pack(side="bottom", fill="x")
    holder = tk.Frame(root, bg=BG)
    holder.pack(fill="both", expand=True)
    cv0 = tk.Canvas(holder, bg=BG, highlightthickness=0)
    sb0 = tk.Scrollbar(holder, command=cv0.yview)
    cv0.configure(yscrollcommand=sb0.set)
    sb0.pack(side="right", fill="y")
    cv0.pack(side="left", fill="both", expand=True)
    page = tk.Frame(cv0, bg=BG)
    win0 = cv0.create_window((0, 0), window=page, anchor="nw")
    page.bind("<Configure>", lambda e: cv0.configure(scrollregion=cv0.bbox("all")))
    cv0.bind("<Configure>", lambda e: cv0.itemconfigure(win0, width=e.width))
    root.bind("<MouseWheel>", lambda e: cv0.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units"))
    root.bind("<Button-4>", lambda e: cv0.yview_scroll(-1, "units"))
    root.bind("<Button-5>", lambda e: cv0.yview_scroll(1, "units"))

    # ИИ: описать сборку словами
    cA = card(page, "✦ Опиши сборку словами (ИИ)", "Напиши, что хочешь, и ИИ подберёт моды. Нужен твой ключ OpenRouter (создаётся бесплатно на openrouter.ai/keys). Не хочешь ИИ: оставь поле пустым и выбирай жанры ниже.")
    ai_text = tk.Text(cA, height=3, wrap="word", bg=FIELD, fg=INK, insertbackground=GREEN, relief="flat", font=(F, 11), highlightthickness=2,
                      highlightbackground=LINE, highlightcolor=GREEN, padx=8, pady=6)
    ai_text.pack(fill="x")
    ai_text.insert("1.0", cfg.get("ai_text", ""))
    rA = tk.Frame(cA, bg=CARD)
    rA.pack(fill="x", pady=(8, 0))
    ai_key = entry(rA, width=34, show="•")
    if cfg.get("ai_save"):
        ai_key.insert(0, cfg.get("ai_key", ""))
    ai_key.pack(side="left", fill="x", expand=True, ipady=5)
    ai_model = ttk.Combobox(rA, width=34, values=["openai/gpt-4o-mini", "anthropic/claude-3.5-haiku", "google/gemini-2.0-flash-001", "meta-llama/llama-3.3-70b-instruct:free"])
    ai_model.set(cfg.get("ai_model", "openai/gpt-4o-mini"))
    ai_model.pack(side="left", padx=(8, 0))
    ai_save = tk.BooleanVar(value=cfg.get("ai_save", False))
    tk.Checkbutton(cA, text="Запомнить ключ на этом компьютере", variable=ai_save, bg=CARD, fg=INK, selectcolor=FIELD,
                   activebackground=CARD, activeforeground=INK, font=(F, 10)).pack(anchor="w", pady=(6, 0))

    # 1. что хочешь
    c1 = card(page, "1. Что должно быть в сборке", "Нажми на нужные жанры. Если нужен конкретный мод, впиши его название через запятую.")
    picked = set(cfg.get("chips", []))
    chip_w = {}
    grid = tk.Frame(c1, bg=CARD)
    grid.pack(fill="x")

    def paint(key):
        w = chip_w[key]
        on = key in picked
        w.config(bg=SEL if on else FIELD, fg="#ffffff" if on else INK, highlightbackground=GREEN if on else LINE)

    def toggle(key):
        picked.symmetric_difference_update({key})
        paint(key)
    for i, (label, key) in enumerate(CHIPS):
        w = tk.Label(grid, text=(CHIP_ICON.get(label, "") + " " + label).strip(), font=(F, 10, "bold"), padx=12, pady=6, cursor="hand2", bg=FIELD, fg=INK,
                     relief="raised", bd=2, highlightthickness=2, highlightbackground=LINE)
        w.grid(row=i // 5, column=i % 5, padx=3, pady=3, sticky="w")
        w.bind("<Button-1>", lambda e, k=key: toggle(k))
        chip_w[key] = w
        paint(key)
    extra = entry(c1, width=60)
    extra.insert(0, cfg.get("extra", "create"))
    extra.pack(fill="x", pady=(8, 0), ipady=5)
    manual = {}   # id -> название: моды, выбранные в окне каталога
    mrow = tk.Frame(c1, bg=CARD)
    mrow.pack(fill="x", pady=(10, 0))
    man_lbl = tk.Label(mrow, text="Вручную выбрано: 0", bg=CARD, fg=MUT, font=(F, 10))

    def refresh_manual():
        man_lbl.config(text="Вручную выбрано: %d" % len(manual) + ((" (" + ", ".join(list(manual.values())[:4]) + ("…" if len(manual) > 4 else "") + ")") if manual else ""))

    def clear_manual():
        manual.clear()
        refresh_manual()

    def open_catalog():
        import base64
        top = tk.Toplevel(root)
        top.title("Каталог модов")
        top.configure(bg=BG)
        top.geometry("820x700")
        tk.Label(top, text="Каталог модов", bg=BG, fg=GREEN, font=(F, 18, "bold")).pack(anchor="w", padx=16, pady=(14, 0))
        tk.Label(top, text="Моды для Minecraft %s и %s. Нажимай на карточки, чтобы выбрать (повторное нажатие снимает выбор), потом «Добавить»." % (mc.get(), ld.get()),
                 bg=BG, fg=MUT, font=(F, 10), wraplength=780, justify="left").pack(anchor="w", padx=16)
        srow = tk.Frame(top, bg=BG)
        srow.pack(fill="x", padx=16, pady=8)
        qv = tk.StringVar()
        qe = entry(srow, qv, 30)
        qe.pack(side="left", fill="x", expand=True, ipady=5)
        gv = ttk.Combobox(srow, width=16, values=[x[0] for x in GENRE_LABELS], state="readonly")
        gv.set(GENRE_LABELS[0][0])
        gv.pack(side="left", padx=8)
        srow2 = tk.Frame(top, bg=BG)
        srow2.pack(fill="x", padx=16)
        SORTS = [("Сначала подходящие", None), ("Самые скачиваемые", "downloads"), ("Самые любимые", "follows"), ("Недавно обновлённые", "updated"), ("Самые новые", "newest")]
        sv = ttk.Combobox(srow2, width=22, values=[x[0] for x in SORTS], state="readonly")
        sv.set(SORTS[0][0])
        sv.pack(side="left")
        libs_v = tk.BooleanVar(value=False)
        tk.Checkbutton(srow2, text="Показать и библиотеки", variable=libs_v, bg=BG, fg=INK, selectcolor=FIELD, activebackground=BG, activeforeground=INK,
                       font=(F, 10)).pack(side="left", padx=12)
        info = tk.Label(top, text="", bg=BG, fg=MUT, font=(F, 10))
        lf = tk.Frame(top, bg=CARD, highlightthickness=1, highlightbackground=LINE)
        cv = tk.Canvas(lf, bg=BG, highlightthickness=0)
        sb = tk.Scrollbar(lf, command=cv.yview)
        cv.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(cv, bg=BG)
        win = cv.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: cv.config(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfigure(win, width=e.width))
        top.bind("<MouseWheel>", lambda e: cv.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units"))
        SEL = "#352c63"
        state = {"token": 0, "rows": {}, "sel": set(), "imgs": [], "names": {}, "shown": 0, "total": 0, "loading": False}
        icq = queue.Queue()

        def paint(pid):
            row = state["rows"].get(pid)
            if not row:
                return
            col = SEL if pid in state["sel"] else CARD
            row["frame"].config(bg=col)
            for w in row["bg"]:
                w.config(bg=col)
            row["badge"].config(text="✓ в сборке" if pid in manual else ("выбрано" if pid in state["sel"] else ""))

        def toggle(pid):
            state["sel"].symmetric_difference_update({pid})
            row = state["rows"].get(pid)
            if row:
                state["names"][pid] = row["bg"][1].cget("text")
            paint(pid)
            add_btn.config(text="Добавить выбранные в сборку" + (" (%d)" % len(state["sel"]) if state["sel"] else ""))

        def build_rows(hits, append=False):
            if not append:
                for w in inner.winfo_children():
                    w.destroy()
                state["rows"] = {}
            for h in hits:
                if h["id"] in state["rows"]:
                    continue
                fr = tk.Frame(inner, bg=CARD, highlightthickness=1, highlightbackground=LINE, cursor="hand2")
                fr.pack(fill="x", padx=6, pady=3)
                tile = "#%02x%02x%02x" % (60 + (hash(h["id"]) % 90), 50 + (hash(h["id"][::-1]) % 80), 120 + (hash(h["title"]) % 100))
                ic = tk.Label(fr, text=(h["title"][:1] or "?").upper(), bg=tile, fg="#ffffff", font=(F, 16, "bold"), width=3, height=1)
                ic.pack(side="left", padx=10, pady=8)
                tx = tk.Frame(fr, bg=CARD)
                tx.pack(side="left", fill="x", expand=True, pady=6)
                t1 = tk.Label(tx, text=h["title"], bg=CARD, fg=INK, font=(F, 12, "bold"), anchor="w")
                t1.pack(fill="x")
                t2 = tk.Label(tx, text=h["desc"][:120], bg=CARD, fg=MUT, font=(F, 9), anchor="w", justify="left", wraplength=560)
                t2.pack(fill="x")
                t3 = tk.Label(tx, text="%s скачиваний" % fmt_num(h["downloads"]), bg=CARD, fg=VIOLET, font=(F, 9, "bold"), anchor="w")
                t3.pack(fill="x")
                badge = tk.Label(fr, text="", bg=CARD, fg=GREEN, font=(F, 10, "bold"))
                badge.pack(side="right", padx=12)
                state["rows"][h["id"]] = {"frame": fr, "icon": ic, "bg": [tx, t1, t2, t3, badge], "tile": tile}
                for w in (fr, ic, tx, t1, t2, t3, badge):
                    w.bind("<Button-1>", lambda e, p=h["id"]: toggle(p))
                paint(h["id"])
            if not append:
                cv.yview_moveto(0)

        def load_icons(hits, token):
            for h in hits:
                if state["token"] != token:
                    return
                if h["icon"] and h["icon"].lower().split("?")[0].endswith(".png"):
                    try:
                        icq.put((token, h["id"], Net().bytes(h["icon"])))
                    except Exception:
                        pass

        def poll():
            try:
                while True:
                    token, pid, data = icq.get_nowait()
                    row = state["rows"].get(pid)
                    if token != state["token"] or not row:
                        continue
                    try:
                        img = tk.PhotoImage(data=base64.b64encode(data))
                        k = shrink_factor(png_width(data))
                        if k > 1:
                            img = img.subsample(k, k)
                        state["imgs"].append(img)
                        row["icon"].config(image=img, text="", width=img.width(), height=img.height(), bg=CARD)
                    except Exception:
                        pass
            except queue.Empty:
                pass
            try:
                if top.winfo_exists():
                    top.after(150, poll)
            except Exception:
                pass

        def more_state():
            if state["shown"] < state["total"]:
                more_btn.pack(anchor="w", padx=16, pady=(0, 6), before=brow2)
                more_btn.config(text="Показать ещё (%d)" % min(50, state["total"] - state["shown"]))
            else:
                more_btn.pack_forget()

        def search(append=False):
            if state["loading"]:
                return
            state["loading"] = True
            info.config(text="Ищу…" if not append else "Загружаю ещё…")
            state["token"] += 1
            token = state["token"]
            box = {"res": None}
            genre = dict(GENRE_LABELS).get(gv.get())
            qtxt, m_, l_ = qv.get(), mc.get().strip(), ld.get()
            index, libs, off = dict(SORTS).get(sv.get()), libs_v.get(), (state["shown"] if append else 0)

            def job():
                try:
                    box["res"] = Builder(Net(), m_, l_, lambda s: None).catalog_page(qtxt, genre, 50, off, index, libs)
                except Exception as e:
                    box["res"] = str(e)
            threading.Thread(target=job, daemon=True).start()

            def check():
                if state["token"] != token:
                    state["loading"] = False
                    return
                if box["res"] is None:
                    top.after(150, check)
                    return
                state["loading"] = False
                if isinstance(box["res"], str):
                    info.config(text="Не получилось загрузить: %s" % box["res"])
                    return
                hits, total = box["res"]
                state["shown"] = (state["shown"] if append else 0) + len(hits)
                state["total"] = total
                info.config(text=("Показано %d из %d" % (state["shown"], total)) if hits or append else "Ничего не найдено. Смени версию игры, загрузчик или слова.")
                build_rows(hits, append)
                more_state()
                threading.Thread(target=load_icons, args=(hits, token), daemon=True).start()
            top.after(150, check)

        def add():
            for pid in list(state["sel"]):
                manual[pid] = state["names"].get(pid) or (state["rows"][pid]["bg"][1].cget("text") if pid in state["rows"] else pid)
            state["sel"].clear()
            refresh_manual()
            for pid in state["rows"]:
                paint(pid)
            add_btn.config(text="Добавить выбранные в сборку")
        Btn(srow, "Искать", lambda: search(False)).pack(side="left")
        more_btn = Btn(top, "Показать ещё", lambda: search(True))
        info.pack(anchor="w", padx=16)
        lf.pack(fill="both", expand=True, padx=16, pady=8)
        brow2 = tk.Frame(top, bg=BG)
        brow2.pack(fill="x", padx=16, pady=(0, 14))
        add_btn = Btn(brow2, "Добавить выбранные в сборку", add, primary=True)
        add_btn.pack(side="left")
        Btn(brow2, "Закрыть", top.destroy).pack(side="left", padx=10)
        qe.bind("<Return>", lambda e: search())
        poll()
        search()

    Btn(mrow, "Выбрать моды вручную…", open_catalog).pack(side="left")
    man_lbl.pack(side="left", padx=12)
    Btn(mrow, "Сбросить", clear_manual).pack(side="right")

    # 2. игра
    c2 = card(page, "2. Какая игра", "Версия и загрузчик должны совпадать со сборкой в лаунчере. Для Prism они подставятся сами.")
    r2 = tk.Frame(c2, bg=CARD)
    r2.pack(fill="x")
    tk.Label(r2, text="Minecraft", bg=CARD, fg=MUT, font=(F, 10)).pack(side="left")
    mc = ttk.Combobox(r2, width=8, values=["1.21.1", "1.20.4", "1.20.1", "1.19.2"])
    mc.set(cfg.get("mc", "1.20.1"))
    mc.pack(side="left", padx=(6, 16))
    tk.Label(r2, text="Загрузчик", bg=CARD, fg=MUT, font=(F, 10)).pack(side="left")
    ld = ttk.Combobox(r2, width=9, values=["fabric", "quilt", "forge", "neoforge"], state="readonly")
    ld.set(cfg.get("loader", "fabric"))
    ld.pack(side="left", padx=(6, 16))
    tk.Label(r2, text="Модов на жанр", bg=CARD, fg=MUT, font=(F, 10)).pack(side="left")
    pg = ttk.Spinbox(r2, from_=1, to=10, width=4)
    pg.set(cfg.get("per_genre", 3))
    pg.pack(side="left", padx=6)
    tk.Label(r2, text="Размер сборки", bg=CARD, fg=MUT, font=(F, 10)).pack(side="left", padx=(10, 0))
    sz = ttk.Combobox(r2, width=20, values=[x[0] for x in SIZES], state="readonly")
    sz.set(cfg.get("size", SIZES[0][0]) if cfg.get("size") in [x[0] for x in SIZES] else SIZES[0][0])
    sz.pack(side="left", padx=6)
    base = tk.BooleanVar(value=cfg.get("base", True))
    tk.Checkbutton(c2, text="Добавить базовую оптимизацию (Sodium, Lithium и похожие)", variable=base, bg=CARD, fg=INK, selectcolor=FIELD,
                   activebackground=CARD, activeforeground=INK, font=(F, 10)).pack(anchor="w", pady=(8, 0))

    # 3. куда
    c3 = card(page, "3. Куда добавить", "Программа сама найдёт Prism Launcher и создаст в нём новую сборку с нужной версией игры и модами.")
    prisms = find_prism()
    saved_pd = cfg.get("prism_dir", "")
    prism_dir = tk.StringVar(value=saved_pd if saved_pd and os.path.isdir(saved_pd) else (prisms[0][1] if prisms else ""))
    rn = tk.Frame(c3, bg=CARD)
    rn.pack(fill="x")
    tk.Label(rn, text="Название сборки", bg=CARD, fg=MUT, font=(F, 10)).pack(side="left")
    name_var = tk.StringVar(value=cfg.get("name", "Моя сборка"))
    entry(rn, name_var, 30).pack(side="left", padx=8, ipady=4)
    pr_lbl = tk.Label(c3, text="", bg=CARD, fg=GREEN, font=(F, 10), justify="left", wraplength=700, anchor="w")
    pr_lbl.pack(fill="x", pady=(8, 0))

    def show_prism():
        d = prism_dir.get()
        if d and os.path.isdir(d):
            pr_lbl.config(text="✔ Prism найден. Новая сборка появится здесь:\n" + d, fg=GREEN)
        else:
            pr_lbl.config(text="Prism Launcher не найден автоматически. Нажми «Другая папка» и выбери папку instances, или собери файл .zip.", fg="#ffcf6b")
    show_prism()

    def pick_prism():
        d = filedialog.askdirectory(title="Выбери папку instances (внутри папки Prism Launcher)")
        if d:
            prism_dir.set(d)
            show_prism()
    Btn(c3, "Другая папка…", pick_prism).pack(anchor="w", pady=(6, 0))
    tk.Label(c3, text="Или положить моды в уже существующую сборку (по желанию):", bg=CARD, fg=MUT, font=(F, 9)).pack(anchor="w", pady=(12, 2))
    r3 = tk.Frame(c3, bg=CARD)
    r3.pack(fill="x")
    inst = tk.StringVar(value=cfg.get("inst", ""))
    entry(r3, inst, 50).pack(side="left", fill="x", expand=True, ipady=5)

    def pick_inst():
        d = filedialog.askdirectory()
        if not d:
            return
        inst.set(d)
        _, m_, l_ = detect_instance(d)
        if m_:
            mc.set(m_)
        if l_:
            ld.set(l_)
    Btn(r3, "Выбрать", pick_inst).pack(side="left", padx=(8, 0))
    tk.Label(c3, text="Ключ CurseForge (по желанию, чтобы искать и там, где нет на Modrinth)", bg=CARD, fg=MUT, font=(F, 9)).pack(anchor="w", pady=(10, 2))
    key = entry(c3, width=50, show="•")
    key.insert(0, cfg.get("cf_key", ""))
    key.pack(fill="x", ipady=5)
    out = cfg.get("out") or (os.path.join(os.path.expanduser("~"), "Desktop") if os.path.isdir(os.path.join(os.path.expanduser("~"), "Desktop")) else os.getcwd())

    # кнопки
    brow = tk.Frame(bottom, bg=BG)
    brow.pack(fill="x", padx=18, pady=(8, 2))
    btn = Btn(brow, "СОБРАТЬ И ДОБАВИТЬ В PRISM", lambda: go("prism"), primary=True)
    btn.pack(side="left")
    btn2 = Btn(brow, "Собрать файл .zip", lambda: go("zip"))
    btn2.pack(side="left", padx=8)
    btn3 = Btn(brow, "В существующую сборку", lambda: go("folder"))
    btn3.pack(side="left")
    brow_b = tk.Frame(bottom, bg=BG)
    brow_b.pack(fill="x", padx=18, pady=(2, 2))
    btn4 = Btn(brow_b, "Собрать для обычного лаунчера", lambda: go("vanilla"))
    btn4.pack(side="left")
    last_launch = []
    open_btn = Btn(brow_b, "▶ ОТКРЫТЬ ИГРУ", lambda: open_game(), primary=True)
    open_btn.pack(side="left", padx=8)
    open_btn.enable(False)

    def open_game():
        if not last_launch:
            return
        kind, inst_dir, path = last_launch[0]
        ok_, msg = launch_prism(inst_dir, path) if kind == "prism" else launch_mojang()
        messagebox.showinfo("Сборщик", msg) if ok_ else messagebox.showwarning("Сборщик", msg)

    bar = ttk.Progressbar(bottom, mode="indeterminate", style="Green.Horizontal.TProgressbar")
    bar.pack(fill="x", padx=18, pady=(8, 0))

    # журнал
    logf = tk.Frame(bottom, bg=CARD, highlightthickness=3, highlightbackground=LINE)
    logf.pack(fill="x", padx=18, pady=8)
    log = tk.Text(logf, height=8, state="disabled", wrap="word", bg="#060912", fg=INK, relief="flat", font=("Consolas", 10), padx=10, pady=8)
    log.pack(fill="both", expand=True)
    log.tag_configure("ok", foreground=GREEN)
    log.tag_configure("warn", foreground="#ffcf6b")
    log.tag_configure("head", foreground=VIOLET)

    def put(s):
        q.put(s)

    def pump():
        try:
            while True:
                s = q.get_nowait()
                if s is None:
                    btn.enable(True)
                    btn2.enable(True)
                    btn3.enable(True)
                    btn4.enable(True)
                    bar.stop()
                    continue
                if isinstance(s, tuple):
                    if s[0] == "launch":
                        last_launch[:] = [s[1]]
                        open_btn.enable(True)
                    elif s[0] == "inst":
                        inst.set(s[1])
                    elif s[0] == "info":
                        messagebox.showinfo("Сборщик", s[1])
                    elif s[0] == "warn":
                        messagebox.showwarning("Сборщик", s[1])
                    continue
                tag = "ok" if s.startswith("  +") or s.startswith("Готово") or s.startswith("Создал") else "warn" if s.startswith("  !") or s.startswith("  -") or s.startswith("Ошибка") or s.startswith("ВНИМАНИЕ") else "head" if s.startswith("Жанр") or s.startswith("Ищу") else ""
                log.config(state="normal")
                log.insert("end", s + "\n", tag)
                log.see("end")
                log.config(state="disabled")
        except queue.Empty:
            pass
        root.after(120, pump)

    def work(args):
        try:
            b = Builder(Net(args["cf_key"]), args["mc"], args["loader"], put, args["per_genre"], base_opt=args["base"], target=args["target"])
            wish = args["wish"]
            if args["ai_text"]:
                put("ИИ подбирает моды…")
                found, note = ai_pick(Net(), args["ai_key"], args["ai_model"], args["ai_text"], args["mc"], args["loader"], min(60, max(12, args["target"] or 12)))
                put("ИИ подобрал: " + found)
                if note:
                    put(note)
                wish = ", ".join(x for x in (wish, found) if x)
            b.build(wish, args["manual"])
            if not b.mods:
                put("Ничего не нашлось. Попробуй другую версию Minecraft или другие слова.")
                put(("warn", "Ничего не нашлось для Minecraft %s и %s. Попробуй другую версию игры или другие слова." % (args["mc"], args["loader"])))
            elif args["mode"] == "prism":
                path = b.create_instance(args["prism"], args["name"])
                put("")
                put(("inst", path))
                put(("launch", ("prism", args["prism"], path)))
                if b.bad:
                    put(("warn", "Не все моды скачались (%d из %d). Список в журнале. Сборка создана в Prism, целые моды в ней уже лежат.\n\nЧтобы докачать недостающее, нажми «В существующую сборку»: путь уже подставлен." % (len(b.bad), len(b.mods))))
                else:
                    put(("info", "Готово! Сборка «%s» создана в Prism, все %d модов скачаны и проверены.\n\nОткрой Prism: она в списке. Если не видно, закрой и открой Prism заново." % (os.path.basename(path), len(b.mods))))
            elif args["mode"] == "vanilla":
                game, pid = b.create_vanilla(args["name"])
                put("")
                put(("launch", ("mojang", "", game)))
                if b.bad:
                    put(("warn", "Не все моды скачались (%d из %d). Список в журнале. Целые моды уже лежат в сборке." % (len(b.bad), len(b.mods))))
                else:
                    put(("info", "Готово! Сборка «%s» создана в обычном лаунчере Minecraft, все %d модов скачаны и проверены.\n\nНажми «ОТКРЫТЬ ИГРУ»: лаунчер откроется с этой сборкой." % (os.path.basename(game), len(b.mods))))
            elif args["mode"] == "folder":
                b.install_to(args["inst"])
                put("")
                if b.bad:
                    put(("warn", "Не все моды скачались (%d из %d). Список в журнале. Нажми кнопку ещё раз: целые файлы пропустятся, докачается только недостающее." % (len(b.bad), len(b.mods))))
                else:
                    put(("info", "Готово! Все %d модов скачаны и проверены.\nУ сборки в лаунчере должны стоять Minecraft %s и %s." % (len(b.mods), args["mc"], args["loader"])))
            else:
                path, ok, rep = b.write_pack(args["out"], args["name"])
                put("")
                put("В PRISM: Добавить экземпляр → Импорт → выбери файл «%s»." % os.path.basename(path))
                if b.bad:
                    put(("warn", "Не все моды скачались (%d из %d). Список в журнале и в файле отчёта рядом с .zip." % (len(b.bad), len(b.mods))))
        except Exception as e:
            put("Ошибка: %s" % e)
            put(("warn", "Ошибка: %s" % e))
        put(None)

    def go(mode):
        words = ", ".join([k for _, k in CHIPS if k in picked] + [x.strip() for x in extra.get().split(",") if x.strip()])
        target = dict(SIZES).get(sz.get(), 0)
        a = {"mode": mode, "inst": inst.get().strip(), "wish": words, "mc": mc.get().strip(), "loader": ld.get(),
             "per_genre": int(pg.get() or 3), "base": base.get(), "cf_key": key.get().strip(), "out": out,
             "manual": list(manual.items()), "target": target, "name": name_var.get().strip() or "Моя сборка", "prism": prism_dir.get().strip(),
             "ai_text": ai_text.get("1.0", "end").strip(), "ai_key": clean_key(ai_key.get()), "ai_model": ai_model.get().strip() or "openai/gpt-4o-mini"}
        if not a["mc"]:
            messagebox.showinfo("Сборщик", "Выбери версию Minecraft.")
            return
        if a["ai_text"] and not a["ai_key"]:
            messagebox.showinfo("Сборщик", "Чтобы ИИ подобрал моды, вставь ключ OpenRouter. Или очисти поле с описанием и выбери жанры.")
            return
        if not a["wish"] and not a["manual"] and not a["ai_text"]:
            messagebox.showinfo("Сборщик", "Выбери жанры, впиши названия модов или опиши сборку словами.")
            return
        if mode == "folder" and not a["inst"]:
            messagebox.showinfo("Сборщик", "Сначала выбери папку существующей сборки в лаунчере.")
            return
        if mode == "prism" and not (a["prism"] and os.path.isdir(a["prism"])):
            messagebox.showinfo("Сборщик", "Prism Launcher не найден. Нажми «Другая папка» и выбери папку instances, либо нажми «Собрать файл .zip».")
            return
        save_cfg({"chips": sorted(picked), "extra": extra.get(), "mc": a["mc"], "loader": a["loader"], "per_genre": a["per_genre"],
                  "base": a["base"], "cf_key": a["cf_key"], "inst": a["inst"], "out": out, "size": sz.get(), "name": a["name"], "prism_dir": a["prism"],
                  "ai_text": a["ai_text"], "ai_model": a["ai_model"], "ai_save": ai_save.get(), "ai_key": a["ai_key"] if ai_save.get() else ""})
        btn.enable(False)
        btn2.enable(False)
        btn3.enable(False)
        btn4.enable(False)
        bar.start(12)
        log.config(state="normal")
        log.delete("1.0", "end")
        log.config(state="disabled")
        threading.Thread(target=work, args=(a,), daemon=True).start()

    pump()
    root.mainloop()


def main(argv):
    if "--wish" in argv:
        def arg(n, d=""):
            return argv[argv.index(n) + 1] if n in argv else d
        cfg = load_cfg()
        b = Builder(Net(arg("--key", cfg.get("cf_key", ""))), arg("--mc", "1.20.1"), arg("--loader", "fabric"), print, int(arg("--per", "3")), target=int(arg("--size", "0")))
        b.build(arg("--wish"))
        if b.mods and "--vanilla" in argv:
            game, _ = b.create_vanilla(arg("--name", "Моя сборка"))
            if "--launch" in argv:
                print(launch_mojang()[1])
        elif b.mods and "--prism" in argv:
            found = find_prism()
            if not found:
                print("Prism Launcher не найден.")
                return 1
            path = b.create_instance(found[0][1], arg("--name", "Моя сборка"))
            if "--launch" in argv:
                print(launch_prism(found[0][1], path)[1])
        elif b.mods:
            b.write_pack(arg("--out", "."), arg("--name", "Моя сборка"))
        else:
            print("Ничего не нашлось.")
        return 0
    try:
        gui()
    except ImportError:
        print("Нет окна tkinter. Используй: python zeksi_modpack.py --mc 1.20.1 --loader fabric --wish \"магия, оптимизация\" --out .")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
