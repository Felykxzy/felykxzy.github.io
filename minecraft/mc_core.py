# -*- coding: utf-8 -*-
"""Ядро лаунчера Zeksi: скачивает игру, библиотеки, ресурсы и Java, ставит Fabric/Quilt и запускает Minecraft.
Всё обращение в интернет идёт через одну функцию fetch(url) -> bytes, её можно подменить в тестах."""
import concurrent.futures
import hashlib
import http.client
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile

UA = "Torchlight/1.0 (github.com/Felykxzy/felykxzy.github.io)"
MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
JAVA_ALL = "https://piston-meta.mojang.com/v1/products/java-runtime/2ec0cc96c44e5a76b9c8b7c39df7210883d12871/all.json"
ASSET_URL = "https://resources.download.minecraft.net/"
LIB_URL = "https://libraries.minecraft.net/"
FORGE_PROMO = "https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json"
FORGE_MAVEN = "https://maven.minecraftforge.net/net/minecraftforge/forge"
NEO_MAVEN = "https://maven.neoforged.net/releases/net/neoforged/neoforge"
LOADERS = ("fabric", "quilt", "forge", "neoforge")
FABRIC_META = "https://meta.fabricmc.net/v2"
QUILT_META = "https://meta.quiltmc.org/v3"
def java_major(path):
    """Inspect the executable that will actually launch Minecraft."""
    try:
        if os.path.basename(path).lower() == "javaw.exe":
            console = os.path.join(os.path.dirname(path), "java.exe")
            if os.path.isfile(console):
                path = console
        kwargs = {"capture_output": True, "text": True, "errors": "replace", "timeout": 10}
        if sys.platform.startswith("win"):
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run([path, "-version"], **kwargs)
        if proc.returncode:
            return None
        m = re.search(r'(?:openjdk|java)\s+version\s+"(?:1\.)?(\d+)', proc.stderr + "\n" + proc.stdout)
        return int(m.group(1)) if m else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


LAUNCHER_NAME = "Zexora"
LAUNCHER_VERSION = "2.0.3"
NO_WINDOW = 0x08000000


class LauncherError(Exception):
    """Ошибка, которую можно показать человеку как есть."""


class DownloadCancelled(LauncherError):
    pass


# ---------------------------------------------------------------- система
def os_name():
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "osx"
    return "linux"


def os_arch():
    m = platform.machine().lower()
    if m in ("arm64", "aarch64"):
        return "arm64"
    if m in ("x86_64", "amd64"):
        return "x86_64"
    return "x86"


def is_prerelease():
    try:
        import build_info
        return getattr(build_info, "BUILD_BRANCH", "") == "torchlight-dev"
    except ImportError:
        return False


def preview_root():
    home = os.path.expanduser("~")
    if os_name() == "windows":
        return os.path.join(os.environ.get("APPDATA", home), "Zexora-Preview")
    if os_name() == "osx":
        return os.path.join(home, "Library", "Application Support", "Zexora-Preview")
    return os.path.join(home, ".zexora-preview")


def default_root():
    if os.environ.get("ZEKSI_ROOT"):
        return os.environ["ZEKSI_ROOT"]
    home = os.path.expanduser("~")
    if is_prerelease():
        return preview_root()
    if os_name() == "windows":
        base = os.environ.get("APPDATA", home)
        new, old = os.path.join(base, "Torchlight"), os.path.join(base, "ZeksiLauncher")
    elif os_name() == "osx":
        base = os.path.join(home, "Library", "Application Support")
        new, old = os.path.join(base, "Torchlight"), os.path.join(base, "ZeksiLauncher")
    else:
        new, old = os.path.join(home, ".torchlight"), os.path.join(home, ".zeksi-launcher")
    return move_old_root(old, new)


def preview_instance_names(root=None):
    src = os.path.join(root or preview_root(), "instances")
    if not os.path.isdir(src):
        return []
    return sorted(n for n in os.listdir(src) if not n.startswith((".dup-", ".trash-", ".zexora-stage-")) and
                  not os.path.islink(os.path.join(src, n)) and
                  os.path.isfile(os.path.join(src, n, "instance.json")))


def copy_preview_instances(destination, source=None):
    """Copy closed Preview instances; never replace or remove existing data."""
    source = source or preview_root()
    srcdir = os.path.realpath(os.path.join(source, "instances"))
    dst = os.path.realpath(destination)
    if srcdir == dst:
        raise LauncherError("Нельзя импортировать сборки в ту же папку.")
    try:
        if os.path.commonpath([srcdir, dst]) in (srcdir, dst):
            raise LauncherError("Папки сборок пересекаются.")
    except ValueError:
        pass  # separate drives
    os.makedirs(dst, exist_ok=True)
    result = []
    def linked(p):
        return os.path.islink(p) or getattr(os.path, "isjunction", lambda _: False)(p)
    for n in preview_instance_names(source):
        origin = os.path.join(srcdir, n)
        marker = hashlib.sha256(os.path.normcase(origin).encode("utf-8")).hexdigest()
        if any(m.get("preview_import") == marker for m in Instances(dst).list()):
            continue
        if linked(origin):
            raise LauncherError("Сборка содержит ссылку: " + n)
        for folder, dirs, files in os.walk(origin, followlinks=False):
            if any(linked(os.path.join(folder, x)) for x in dirs + files):
                raise LauncherError("Сборка содержит ссылку: " + n)
        with tempfile.TemporaryDirectory(prefix=".preview-import-", dir=dst) as stage:
            staged = os.path.join(stage, "instance")
            shutil.copytree(origin, staged, ignore=shutil.ignore_patterns(".mod-stage-*", ".restore-*", "session.lock"))
            ip = os.path.join(staged, "instance.json")
            with open(ip, encoding="utf-8") as f:
                meta = json.load(f)
            if not isinstance(meta, dict) or not meta.get("mc") or meta.get("loader") not in LOADERS + ("vanilla",):
                raise LauncherError("Некорректная сборка Preview: " + n)
            meta["preview_import"] = marker
            _write_json_atomic(ip, meta)
            base = safe_name(n)
            with _INST_LOCK:
                name, i = base, 2
                while os.path.lexists(os.path.join(dst, name)):
                    name = "%s (Preview %d)" % (base, i)
                    i += 1
                os.rename(staged, os.path.join(dst, name))
            result.append(name)
    return result


def move_old_root(old, new):
    """Старая папка данных переезжает в новую одним переименованием. Если не вышло, живём в старой: ничего не теряется."""
    if os.path.isdir(new) or not os.path.isdir(old):
        return new
    try:
        os.rename(old, new)
        return new
    except OSError:
        return old


def safe_join(base, rel):
    """Склеивает путь и гарантирует, что результат остался внутри base (защита от ../ в данных из сети)."""
    rel = str(rel).replace(chr(92), "/")
    parts = [x for x in rel.split("/") if x not in ("", ".")]
    if not parts or ".." in parts or ":" in parts[0] or rel.startswith("/"):
        raise LauncherError("Небезопасный путь в данных загрузки: %s" % rel[:80])
    out = os.path.join(base, *parts)
    b = os.path.realpath(base)
    if os.path.commonpath([b, os.path.realpath(out)]) != b:
        raise LauncherError("Небезопасный путь в данных загрузки: %s" % rel[:80])
    return out


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise urllib.error.URLError("перенаправление на небезопасный адрес")
        if urllib.parse.urlsplit(req.full_url).netloc.lower() != urllib.parse.urlsplit(newurl).netloc.lower():
            if any(k.lower() in ("authorization", "x-api-key", "cookie") for k, _ in req.header_items()):
                raise urllib.error.URLError("перенаправление запроса с учётными данными на другой сервер")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def check_url(url):
    if not str(url).lower().startswith("https://"):
        raise urllib.error.URLError("разрешены только https-адреса: %s" % str(url)[:80])


def http_get(url, headers=None, cancel=None):
    check_url(url)
    h = {"User-Agent": UA}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    with urllib.request.build_opener(_HttpsOnly).open(req, timeout=60) as resp:
        chunks = []
        deadline = time.monotonic() + 300
        while True:
            if cancel is not None:
                cancel()
            if time.monotonic() > deadline:
                raise urllib.error.URLError("Истекло время загрузки")
            chunk = resp.read1(256 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
        data = b"".join(chunks)
        cl = resp.headers.get("Content-Length")
        if cl and cl.isdigit() and len(data) != int(cl):
            raise urllib.error.URLError("скачалось %d из %d байт" % (len(data), int(cl)))
        return data


# ---------------------------------------------------------------- правила и имена
def rules_ok(rules, features=None, osn=None, arch=None):
    """Правила Mojang: если правил нет, можно; иначе последнее подходящее правило решает."""
    if not rules:
        return True
    osn = osn or os_name()
    arch = arch or os_arch()
    features = features or {}
    allowed = False
    for r in rules:
        ok = True
        o = r.get("os")
        if o:
            if o.get("name") and o["name"] != osn:
                ok = False
            if ok and o.get("arch") and not re.match(o["arch"], "x86" if arch == "x86" else arch):
                ok = False
        f = r.get("features")
        if ok and f:
            for k, v in f.items():
                if bool(features.get(k)) != bool(v):
                    ok = False
        if ok:
            allowed = r.get("action") == "allow"
    return allowed


def maven_path(name):
    """group:artifact:version[:classifier][@ext] -> путь внутри библиотеки"""
    ext = "jar"
    if "@" in name:
        name, ext = name.split("@", 1)
    p = name.split(":")
    if len(p) < 3:
        raise LauncherError("Странное имя библиотеки: " + name)
    for x in p + [ext]:
        if not x or x in (".", "..") or "/" in x or chr(92) in x:
            raise LauncherError("Странное имя библиотеки: " + name)
    g, a, v = p[0], p[1], p[2]
    if ".." in g.split("."):
        raise LauncherError("Странное имя библиотеки: " + name)
    cl = "-" + p[3] if len(p) > 3 else ""
    return "%s/%s/%s/%s-%s%s.%s" % (g.replace(".", "/"), a, v, a, v, cl, ext)


def lib_key(name):
    p = name.split(":")
    return ":".join([p[0], p[1]] + p[3:4])


def sha1_file(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize(v):
    """Старый формат minecraftArguments превращаем в новый arguments."""
    v = dict(v)
    if "arguments" not in v:
        v["arguments"] = {"jvm": ["-Djava.library.path=${natives_directory}", "-cp", "${classpath}"],
                          "game": (v.get("minecraftArguments") or "").split()}
    v.setdefault("libraries", [])
    return v


def merge_version(parent, child):
    """Fabric/Quilt-профиль + ванильная версия = одна версия."""
    parent, child = normalize(parent), normalize(child)
    m = dict(parent)
    for k, val in child.items():
        if k not in ("libraries", "arguments", "inheritsFrom", "minecraftArguments"):
            m[k] = val
    libs, seen = [], set()
    for lib in child["libraries"] + parent["libraries"]:
        k = lib_key(lib["name"])
        if k in seen:
            continue
        seen.add(k)
        libs.append(lib)
    m["libraries"] = libs
    m["arguments"] = {"jvm": parent["arguments"].get("jvm", []) + child["arguments"].get("jvm", []),
                      "game": parent["arguments"].get("game", []) + child["arguments"].get("game", [])}
    m.pop("minecraftArguments", None)
    return m


# ---------------------------------------------------------------- аккаунты
def offline_uuid(name):
    d = bytearray(hashlib.md5(("OfflinePlayer:" + name).encode("utf-8")).digest())
    d[6] = (d[6] & 0x0F) | 0x30
    d[8] = (d[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(d)))


def offline_account(name):
    name = (name or "").strip()
    if not re.match(r"^[A-Za-z0-9_]{3,16}$", name):
        raise LauncherError("Ник: от 3 до 16 символов, только английские буквы, цифры и _.")
    return {"type": "offline", "name": name, "uuid": offline_uuid(name), "token": "0"}


class MicrosoftAuth:
    """Вход через аккаунт Microsoft (код на экране). Нужен Client ID приложения Azure,
    которому Mojang разрешила доступ к API Minecraft."""
    TENANT = "https://login.microsoftonline.com/consumers/oauth2/v2.0"

    def __init__(self, client_id, post=None, get=None):
        self.client_id = (client_id or "").strip()
        self.post = post or self._post
        self.get = get or self._get

    @staticmethod
    def _post(url, data=None, js=None, headers=None):
        h = {"User-Agent": UA, "Accept": "application/json"}
        if js is not None:
            body = json.dumps(js).encode("utf-8")
            h["Content-Type"] = "application/json"
        else:
            body = urllib.parse.urlencode(data or {}).encode("utf-8")
            h["Content-Type"] = "application/x-www-form-urlencoded"
        h.update(headers or {})
        try:
            with urllib.request.build_opener(_HttpsOnly).open(urllib.request.Request(url, data=body, headers=h), timeout=60) as r:
                return r.status, json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read().decode("utf-8") or "{}")
            except Exception:
                return e.code, {}
        except (urllib.error.URLError, OSError, ValueError):
            return 0, {}

    @staticmethod
    def _get(url, headers=None):
        h = {"User-Agent": UA}
        h.update(headers or {})
        try:
            with urllib.request.build_opener(_HttpsOnly).open(urllib.request.Request(url, headers=h), timeout=60) as r:
                return r.status, json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            return e.code, {}
        except (urllib.error.URLError, OSError, ValueError):
            return 0, {}

    def start(self):
        if not self.client_id:
            raise LauncherError("Не указан Client ID. Его можно создать бесплатно, инструкция в README. Пока можно играть офлайн.")
        st, d = self.post(self.TENANT + "/devicecode", data={"client_id": self.client_id, "scope": "XboxLive.signin offline_access"})
        if st != 200 or "device_code" not in d:
            raise LauncherError("Microsoft не дал код входа (%s). Проверь Client ID." % (d.get("error_description") or d.get("error") or st))
        return d  # user_code, verification_uri, device_code, interval, expires_in

    def wait(self, dev, sleep=time.sleep, now=time.time):
        end = now() + int(dev.get("expires_in", 900))
        interval = int(dev.get("interval", 5))
        while now() < end:
            sleep(interval)
            st, d = self.post(self.TENANT + "/token", data={
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "client_id": self.client_id, "device_code": dev["device_code"]})
            if st == 200 and "access_token" in d:
                return self.finish(d)
            err = d.get("error")
            if err == "authorization_pending":
                continue
            if err == "slow_down":
                interval += 5
                continue
            raise LauncherError("Вход не удался: %s" % (d.get("error_description") or err or st))
        raise LauncherError("Время на вход вышло. Нажми «Войти» ещё раз.")

    def refresh(self, refresh_token):
        st, d = self.post(self.TENANT + "/token", data={"grant_type": "refresh_token", "client_id": self.client_id,
                                                          "refresh_token": refresh_token, "scope": "XboxLive.signin offline_access"})
        if st != 200 or "access_token" not in d:
            if st == 400 and d.get("error") in ("invalid_grant", "interaction_required", "invalid_request"):
                raise LauncherError("Вход устарел, нажми «Войти через Microsoft» заново.")
            raise LauncherError("Сервер входа Microsoft сейчас недоступен (%s). Попробуй позже, аккаунт не удалён." % (st or "нет сети"))
        if not d.get("refresh_token"):
            d["refresh_token"] = refresh_token
        return self.finish(d)

    def finish(self, tok):
        st, x = self.post("https://user.auth.xboxlive.com/user/authenticate", js={
            "Properties": {"AuthMethod": "RPS", "SiteName": "user.auth.xboxlive.com", "RpsTicket": "d=" + tok["access_token"]},
            "RelyingParty": "http://auth.xboxlive.com", "TokenType": "JWT"})
        if st != 200 or "Token" not in x:
            raise LauncherError("Xbox не принял вход (%s)." % st)
        uhs = x["DisplayClaims"]["xui"][0]["uhs"]
        st, s = self.post("https://xsts.auth.xboxlive.com/xsts/authorize", js={
            "Properties": {"SandboxId": "RETAIL", "UserTokens": [x["Token"]]},
            "RelyingParty": "rp://api.minecraftservices.com/", "TokenType": "JWT"})
        if st != 200 or "Token" not in s:
            code = s.get("XErr")
            if code == 2148916233:
                raise LauncherError("У этого аккаунта Microsoft нет профиля Xbox. Создай его на xbox.com.")
            if code == 2148916238:
                raise LauncherError("Детский аккаунт: родитель должен добавить его в семью Microsoft.")
            raise LauncherError("Xbox не выдал доступ (%s)." % (code or st))
        st, m = self.post("https://api.minecraftservices.com/authentication/login_with_xbox",
                          js={"identityToken": "XBL3.0 x=%s;%s" % (uhs, s["Token"])})
        if st != 200 or "access_token" not in m:
            raise LauncherError("Minecraft не принял вход (%s). Для этого Client ID Mojang должна разрешить доступ к API." % st)
        st, p = self.get("https://api.minecraftservices.com/minecraft/profile", {"Authorization": "Bearer " + m["access_token"]})
        if st == 404:
            raise LauncherError("На этом аккаунте нет купленного Minecraft Java.")
        if st != 200 or "id" not in p:
            raise LauncherError("Не получил профиль игрока (%s)." % st)
        raw = p["id"]
        uid = str(uuid.UUID(raw)) if "-" not in raw else raw
        return {"type": "microsoft", "name": p["name"], "uuid": uid, "token": m["access_token"],
                "refresh": tok.get("refresh_token", ""), "expires": int(time.time()) + int(m.get("expires_in", 86000)) - 300}


def system_vault():
    """Use known OS credential stores, not third-party plaintext backends."""
    try:
        import keyring
        backend = keyring.get_keyring()
        if backend.__class__.__module__.startswith(("keyring.backends.Windows", "keyring.backends.macOS", "keyring.backends.SecretService", "keyring.backends.kwallet", "keyring.backends.libsecret")):
            return backend
    except Exception:
        pass
    return None


class Accounts:
    _lock = threading.RLock()

    def __init__(self, root, vault=None):
        self.path = os.path.join(root, "accounts.json")
        self.service = "Zexora:" + hashlib.sha256(os.path.normcase(os.path.realpath(root)).encode("utf-8")).hexdigest()
        self.vault = system_vault() if vault is None else vault
        self.session_only = False
        self.data = {"selected": 0, "accounts": []}
        try:
            with io.open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or not isinstance(data.get("accounts"), list):
                raise ValueError("bad accounts file")
            self.data = data
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            # Битый файл не затираем: откладываем в сторону, чтобы данные можно было спасти.
            try:
                os.replace(self.path, self.path + ".corrupt-%d" % int(time.time()))
            except OSError:
                pass
        legacy = False
        for acc in self.list:
            if acc.get("type") != "microsoft":
                continue
            if acc.get("token") or acc.get("refresh"):
                legacy = True
                continue
            try:
                stored = self.vault.get_password(self.service, acc["uuid"]) if self.vault else None
                private = json.loads(stored) if stored else {}
                acc.update({k: private[k] for k in ("token", "refresh", "expires") if k in private})
            except Exception:
                pass
        if legacy:
            self.save()

    def save(self):
        with Accounts._lock:
            self._save()

    def _save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        try:
            os.chmod(os.path.dirname(self.path), 0o700)
        except OSError:
            pass
        disk = {"selected": self.data.get("selected", 0), "accounts": []}
        self.session_only = False
        for acc in self.list:
            copy = dict(acc)
            if acc.get("type") == "microsoft":
                private = {k: copy.pop(k) for k in ("token", "refresh", "expires") if k in copy}
                if private.get("token") or private.get("refresh"):
                    try:
                        if not self.vault:
                            raise RuntimeError("No OS credential store")
                        self.vault.set_password(self.service, acc["uuid"], json.dumps(private))
                    except Exception:
                        self.session_only = True
            disk["accounts"].append(copy)
        fd, tmp = tempfile.mkstemp(prefix=".accounts-", dir=os.path.dirname(self.path))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(disk, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    @property
    def list(self):
        return self.data["accounts"]

    def add(self, acc):
        for i, a in enumerate(self.list):
            if a["type"] == acc["type"] and (a.get("uuid") == acc.get("uuid") if acc["type"] == "microsoft" else a["name"].lower() == acc["name"].lower()):
                self.list[i] = acc
                self.data["selected"] = i
                self.save()
                return
        self.list.append(acc)
        self.data["selected"] = len(self.list) - 1
        self.save()

    def current(self):
        i = self.data.get("selected", 0)
        return self.list[i] if 0 <= i < len(self.list) else None

    def select(self, i):
        if 0 <= i < len(self.list):
            self.data["selected"] = i
            self.save()

    def remove(self, i):
        if 0 <= i < len(self.list):
            acc = self.list[i]
            if self.vault and acc.get("type") == "microsoft":
                try:
                    self.vault.delete_password(self.service, acc["uuid"])
                except Exception:
                    pass
            del self.list[i]
            self.data["selected"] = 0
            self.save()


# ---------------------------------------------------------------- лаунчер
class Launcher:
    def __init__(self, root=None, fetch=None, log=print, progress=None, workers=12, retry_wait=1.0):
        self.root = root or default_root()
        self._stream_downloads = fetch is None
        self._download_locks = [threading.Lock() for _ in range(64)]
        self.fetch = fetch or (lambda url: http_get(url, cancel=self.check_cancel))
        self.log = log
        self.progress = progress or (lambda done, total, label: None)
        self.workers = workers
        self.retry_wait = retry_wait
        self.cancel_event = None
        self.lib_dir = os.path.join(self.root, "libraries")
        self.assets_dir = os.path.join(self.root, "assets")
        self.versions_dir = os.path.join(self.root, "versions")
        self.runtime_dir = os.path.join(self.root, "runtime")
        self.inst_dir = os.path.join(self.root, "instances")
        for d in (self.lib_dir, self.assets_dir, self.versions_dir, self.runtime_dir, self.inst_dir):
            os.makedirs(d, exist_ok=True)

    def check_cancel(self):
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise DownloadCancelled("Загрузка отменена. Готовые файлы сохранены.")

    # ---- скачивание
    def get(self, url):
        last = None
        for i in range(3):
            self.check_cancel()
            try:
                data = self.fetch(url)
                self.check_cancel()
                return data
            except DownloadCancelled:
                raise
            except Exception as e:
                last = e
                if i < 2:
                    if self.cancel_event is not None:
                        self.cancel_event.wait(self.retry_wait * (i + 1))
                    else:
                        time.sleep(self.retry_wait * (i + 1))
        self.check_cancel()
        raise LauncherError("Не скачалось: %s (%s)" % (url, last))

    def get_json(self, url):
        try:
            return json.loads(self.get(url).decode("utf-8"))
        except ValueError:
            raise LauncherError("Сервер вернул не то, что ждали: " + url)

    @staticmethod
    def _ok(path, sha1, size):
        try:
            if not os.path.isfile(path):
                return False
            if size is not None and os.path.getsize(path) != int(size):
                return False
            if sha1:
                return sha1_file(path).lower() == sha1.lower()
            if size is not None:
                return True
            return os.path.getsize(path) > 0
        except (OSError, ValueError, TypeError):
            return False

    def maven_sha1(self, url):
        """Fetch the publisher's checksum via the same HTTPS repository."""
        raw = self.get(url + ".sha1").decode("ascii", "strict").strip()
        match = re.fullmatch(r"([0-9a-fA-F]{40})(?:[ \t]+[^\r\n]+)?", raw)
        if not match:
            raise LauncherError("Некорректная контрольная сумма Maven: " + url)
        return match.group(1).lower()

    def _download_verified_stream(self, url, path, sha1, size):
        """Resume only content with a known digest; never publish an incomplete file."""
        check_url(url)
        expected = int(size) if size is not None else None
        if expected is not None and expected < 0:
            raise LauncherError("Некорректный размер загрузки")
        max_unknown = 2 * 1024 ** 3
        digest = str(sha1).lower()
        if not re.fullmatch(r"[0-9a-f]{40}", digest):
            raise LauncherError("Некорректная контрольная сумма")
        key = hashlib.sha256(json.dumps([url, os.path.abspath(path), digest, expected]).encode()).hexdigest()
        cache = os.path.join(self.root, "download-cache")
        os.makedirs(cache, exist_ok=True)
        part = safe_join(cache, key + ".part")
        path_key = hashlib.sha256(os.path.normcase(os.path.realpath(path)).encode()).hexdigest()
        lock = self._download_locks[int(path_key[:8], 16) % len(self._download_locks)]
        with lock:
            if self._ok(path, digest, size):
                return False
            last = None
            for attempt in range(3):
                self.check_cancel()
                try:
                    if os.path.islink(part):
                        raise LauncherError("Небезопасный временный файл загрузки")
                    offset = os.path.getsize(part) if os.path.isfile(part) else 0
                    if self._ok(part, digest, size) and (expected is None or offset == expected):
                        self.check_cancel()
                        os.replace(part, path)
                        return True
                    if (expected is not None and offset >= expected) or (expected is None and offset > max_unknown):
                        if os.path.exists(part):
                            os.remove(part)
                        offset = 0
                    headers = {"User-Agent": UA, "Accept-Encoding": "identity"}
                    if offset:
                        headers["Range"] = "bytes=%d-" % offset
                    req = urllib.request.Request(url, headers=headers)
                    try:
                        response = urllib.request.build_opener(_HttpsOnly).open(req, timeout=30)
                    except urllib.error.HTTPError as e:
                        if e.code == 416 and offset:
                            os.remove(part)
                        raise
                    with response as resp:
                        status = resp.getcode()
                        length = resp.headers.get("Content-Length")
                        length = int(length) if length and length.isdigit() else None
                        if status == 206:
                            m = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", resp.headers.get("Content-Range", ""))
                            if not offset or not m:
                                if offset:
                                    os.remove(part)
                                raise LauncherError("Некорректный ответ Range")
                            start, end, total = map(int, m.groups())
                            if start != offset or end < start or end != total - 1 or (expected is not None and total != expected) or (length is not None and length != end - start + 1):
                                os.remove(part)
                                raise LauncherError("Некорректный диапазон загрузки")
                            target = total
                        elif status == 200:
                            offset = 0
                            target = expected if expected is not None else length
                            if expected is not None and length is not None and length != expected:
                                raise LauncherError("Размер ответа не совпадает")
                        else:
                            raise LauncherError("Неожиданный HTTP-статус: %s" % status)
                        if expected is None and target is not None and target > max_unknown:
                            raise LauncherError("Файл без заявленного размера слишком большой")
                        deadline = time.monotonic() + 600
                        with open(part, "ab" if offset else "wb") as f:
                            written = offset
                            while True:
                                self.check_cancel()
                                if time.monotonic() > deadline:
                                    raise urllib.error.URLError("Истекло время загрузки")
                                chunk = resp.read1(256 * 1024)
                                if not chunk:
                                    break
                                written += len(chunk)
                                if (target is not None and written > target) or (expected is None and written > max_unknown):
                                    raise LauncherError("Ответ превышает допустимый размер")
                                f.write(chunk)
                            f.flush()
                            os.fsync(f.fileno())
                        if target is not None and written != target:
                            raise urllib.error.URLError("Неполная загрузка")
                    self.check_cancel()
                    if not self._ok(part, digest, size) or (expected is not None and os.path.getsize(part) != expected):
                        os.remove(part)
                        raise LauncherError("Контрольная сумма не совпала")
                    os.replace(part, path)
                    return True
                except DownloadCancelled:
                    raise
                except (OSError, ValueError, LauncherError, http.client.HTTPException) as e:
                    last = e
                    if attempt < 2:
                        if self.cancel_event is not None:
                            self.cancel_event.wait(self.retry_wait * (attempt + 1))
                        else:
                            time.sleep(self.retry_wait * (attempt + 1))
            raise LauncherError("Не скачалось: %s (%s)" % (url, last))

    def download(self, url, path, sha1=None, size=None):
        """Скачивает файл с проверкой. Целый файл не трогает. True если скачивали."""
        self.check_cancel()
        if self._ok(path, sha1, size):
            return False
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if self._stream_downloads and sha1:
            return self._download_verified_stream(url, path, sha1, size)
        err = ""
        for attempt in range(3):
            data = self.get(url)
            if sha1 and hashlib.sha1(data).hexdigest().lower() != sha1.lower():
                err = "не сошлась контрольная сумма"
            elif size is not None and len(data) != int(size):
                err = "размер %d вместо %s" % (len(data), size)
            elif not data:
                err = "пустой файл"
            else:
                import tempfile
                fd, tmp = tempfile.mkstemp(prefix=".download-", suffix=".part", dir=os.path.dirname(path))
                try:
                    with os.fdopen(fd, "wb") as f:
                        f.write(data)
                    self.check_cancel()
                    os.replace(tmp, path)
                finally:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                return True
            if self.cancel_event is not None:
                self.cancel_event.wait(self.retry_wait * (attempt + 1))
                self.check_cancel()
            else:
                time.sleep(self.retry_wait * (attempt + 1))
        raise LauncherError("Файл повреждается при скачивании (%s): %s" % (err, url))

    def download_many(self, tasks, label):
        """tasks: список (url, path, sha1, size)."""
        total, done, lock = len(tasks), [0], threading.Lock()
        errors = []

        def one(t):
            try:
                self.download(*t)
            except Exception as e:
                errors.append(str(e))
            with lock:
                done[0] += 1
                if done[0] % 20 == 0 or done[0] == total:
                    self.progress(done[0], total, label)

        self.progress(0, total, label)
        with concurrent.futures.ThreadPoolExecutor(self.workers) as ex:
            list(ex.map(one, tasks))
        self.check_cancel()
        if errors:
            raise LauncherError("%s: не скачалось %d файлов. Первая ошибка: %s" % (label, len(errors), errors[0]))

    # ---- версии
    def manifest(self):
        return self.get_json(MANIFEST)

    def release_versions(self, snapshots=False):
        m = self.manifest()
        return [v["id"] for v in m["versions"] if v["type"] == "release" or (snapshots and v["type"] == "snapshot")]

    def vanilla_json(self, mc):
        if not isinstance(mc, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,127}", mc):
            raise LauncherError("Некорректная версия Minecraft.")
        p = os.path.join(self.versions_dir, mc, mc + ".json")
        if os.path.isfile(p):
            try:
                with io.open(p, encoding="utf-8") as f:
                    return json.load(f)
            except ValueError:
                pass
        ent = next((v for v in self.manifest()["versions"] if v["id"] == mc), None)
        if not ent:
            raise LauncherError("Такой версии Minecraft нет: " + mc)
        data = self.get(ent["url"])
        if ent.get("sha1") and hashlib.sha1(data).hexdigest() != ent["sha1"]:
            raise LauncherError("Описание версии %s повреждено при скачивании, попробуй ещё раз." % mc)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        return json.loads(data.decode("utf-8"))

    def loader_profile(self, mc, loader, loader_version=None):
        """(id профиля, json) для Fabric или Quilt."""
        if loader_version and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,127}", loader_version):
            raise LauncherError("Некорректная версия загрузчика.")
        if loader in ("forge", "neoforge"):
            return self.install_forge(mc, loader, loader_version)
        if loader == "fabric":
            base = FABRIC_META
        elif loader == "quilt":
            base = QUILT_META
        else:
            raise LauncherError("Неизвестный загрузчик: %s. Есть Fabric, Quilt, Forge и NeoForge." % loader)
        if loader_version:
            prof = self.get_json("%s/versions/loader/%s/%s/profile/json" % (
                base, urllib.parse.quote(mc, safe=""), urllib.parse.quote(loader_version, safe="")))
            if not prof.get("id"):
                raise LauncherError("Не удалось загрузить заданную версию загрузчика: " + loader_version)
            return prof["id"], prof
        lst = self.get_json("%s/versions/loader/%s" % (base, urllib.parse.quote(mc)))
        if not lst:
            raise LauncherError("Для Minecraft %s нет %s. Выбери другую версию игры или загрузчик." % (mc, loader))
        pick = None
        for it in lst:
            ver = (it.get("loader") or {}).get("version", "")
            if ver and "beta" not in ver and "pre" not in ver and (it.get("loader") or {}).get("stable", True):
                pick = ver
                break
        pick = pick or lst[0]["loader"]["version"]
        prof = self.get_json("%s/versions/loader/%s/%s/profile/json" % (base, urllib.parse.quote(mc), urllib.parse.quote(pick)))
        return prof["id"], prof

    # ---- Forge и NeoForge: официальный установщик делает всю работу, мы его запускаем
    @staticmethod
    def _vkey(v):
        return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.\-]", v))

    def loader_versions(self, mc, loader):
        """List compatible loader versions without installing anything."""
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,127}", mc):
            raise LauncherError("Некорректная версия Minecraft.")
        if loader == "vanilla":
            return []
        if loader in ("fabric", "quilt"):
            base = FABRIC_META if loader == "fabric" else QUILT_META
            rows = self.get_json("%s/versions/loader/%s" % (base, urllib.parse.quote(mc, safe="")))
            out = []
            for row in rows:
                v = row.get("loader") or {}
                ver = v.get("version", "")
                if ver and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,127}", ver):
                    stable = v.get("stable", not any(x in ver.lower() for x in ("beta", "alpha", "pre", "rc")))
                    out.append({"version": ver, "type": "release" if stable else "beta"})
            return out
        if loader not in ("forge", "neoforge"):
            raise LauncherError("Неизвестный загрузчик.")
        import xml.etree.ElementTree as ET
        base = FORGE_MAVEN if loader == "forge" else NEO_MAVEN
        rows = ET.fromstring(self.get(base + "/maven-metadata.xml")).findall(".//version")
        if loader == "forge":
            prefix = mc + "-"
        else:
            parts = mc.split(".")
            if len(parts) < 2 or parts[0] != "1" or not all(x.isdigit() for x in parts):
                return []
            prefix = "%s.%s." % (parts[1], parts[2] if len(parts) > 2 else "0")
        out = []
        for row in reversed(rows):
            ver = (row.text or "").strip()
            if not ver.startswith(prefix):
                continue
            if loader == "forge":
                ver = ver[len(prefix):]
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,127}", ver):
                continue
            kind = "alpha" if "alpha" in ver.lower() else "beta" if any(x in ver.lower() for x in ("beta", "pre", "rc")) else "release"
            out.append({"version": ver, "type": kind})
        return out

    def loader_version(self, mc, loader):
        if loader == "forge":
            promos = self.get_json(FORGE_PROMO).get("promos", {})
            v = promos.get(mc + "-recommended") or promos.get(mc + "-latest")
            if not v:
                raise LauncherError("Для Minecraft %s нет Forge. Выбери другую версию игры или загрузчик." % mc)
            return v
        parts = mc.split(".")
        pre = "%s.%s." % (parts[1], parts[2] if len(parts) > 2 else "0")
        xml = self.get(NEO_MAVEN + "/maven-metadata.xml").decode("utf-8", "replace")
        vs = [v for v in re.findall(r"<version>([^<]+)</version>", xml) if v.startswith(pre) and "alpha" not in v]
        stable = [v for v in vs if "beta" not in v]
        vs = stable or vs
        if not vs:
            raise LauncherError("Для Minecraft %s нет NeoForge. Выбери другую версию игры или загрузчик." % mc)
        return max(vs, key=self._vkey)

    def install_forge(self, mc, loader, loader_version=None):
        cache_p = os.path.join(self.root, "loaders.json")
        try:
            with io.open(cache_p, encoding="utf-8") as f:
                cache = json.load(f)
        except (IOError, ValueError):
            cache = {}
        key = "%s|%s" % (mc, loader) + ("|" + loader_version if loader_version else "")
        pid = cache.get(key)
        vj = lambda i: os.path.join(self.versions_dir, i, i + ".json")  # noqa
        if pid and os.path.isfile(vj(pid)):
            with io.open(vj(pid), encoding="utf-8") as f:
                return pid, json.load(f)
        ver = loader_version or self.loader_version(mc, loader)
        if loader == "forge":
            url = "%s/%s-%s/forge-%s-%s-installer.jar" % (FORGE_MAVEN, mc, ver, mc, ver)
        else:
            url = "%s/%s/neoforge-%s-installer.jar" % (NEO_MAVEN, ver, ver)
        self.log("Скачиваю установщик %s %s" % ("Forge" if loader == "forge" else "NeoForge", ver))
        inst_jar = os.path.join(self.root, "installers", os.path.basename(url))
        digest = self.maven_sha1(url)
        self.download(url, inst_jar, digest)
        van, _ = self.resolve(mc, None)       # ванильная версия нужна установщику
        cl = van["downloads"]["client"]
        self.download(cl["url"], os.path.join(self.versions_dir, mc, mc + ".jar"), cl.get("sha1"), cl.get("size"))
        vp = os.path.join(self.versions_dir, mc, mc + ".json")
        if not os.path.isfile(vp):
            with io.open(vp, "w", encoding="utf-8") as f:
                json.dump(self.vanilla_json(mc), f)
        prof = os.path.join(self.root, "launcher_profiles.json")
        if not os.path.isfile(prof):
            with io.open(prof, "w", encoding="utf-8") as f:
                json.dump({"profiles": {}, "selectedProfile": "", "version": 3}, f)
        before = set(os.listdir(self.versions_dir))
        java = self.ensure_java(van)
        self.log("Устанавливаю %s (это может занять несколько минут)" % ("Forge" if loader == "forge" else "NeoForge"))
        if sha1_file(inst_jar).lower() != digest:
            raise LauncherError("Контрольная сумма установщика изменилась.")
        r = self.run_installer([java, "-jar", inst_jar, "--installClient", self.root], self.root)
        found = None
        for d in sorted(set(os.listdir(self.versions_dir)) - before):
            try:
                with io.open(vj(d), encoding="utf-8") as f:
                    j = json.load(f)
            except (IOError, ValueError):
                continue
            if j.get("inheritsFrom") == mc or j.get("id") == d:
                found = (d, j)
        if not found and loader_version:
            expected = ("%s-forge-%s" % (mc, ver)) if loader == "forge" else ("neoforge-" + ver)
            try:
                with io.open(vj(expected), encoding="utf-8") as f:
                    profile = json.load(f)
                if profile.get("id") == expected and profile.get("inheritsFrom") == mc:
                    found = (expected, profile)
            except (IOError, ValueError):
                pass
        if not found:
            raise LauncherError("Установщик %s не создал версию. Последние строки: %s" % (loader, " | ".join((r or "").strip().splitlines()[-3:])))
        cache[key] = found[0]
        with io.open(cache_p, "w", encoding="utf-8") as f:
            json.dump(cache, f)
        return found

    def run_installer(self, cmd, cwd):
        kw = {"cwd": cwd, "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT}
        if os_name() == "windows":
            kw["creationflags"] = NO_WINDOW
        self.check_cancel()
        p = subprocess.Popen(cmd, **kw)
        deadline = time.monotonic() + 1800
        try:
            while True:
                self.check_cancel()
                if time.monotonic() >= deadline:
                    raise LauncherError("Установщик не закончил за 30 минут.")
                try:
                    output, _ = p.communicate(timeout=0.5)
                    break
                except subprocess.TimeoutExpired:
                    continue
        except BaseException:
            if p.poll() is None:
                p.kill()
            try:
                p.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                if p.stdout:
                    p.stdout.close()
                p.wait(timeout=5)
            raise
        out = output.decode("utf-8", "replace") if output else ""
        if p.returncode != 0:
            raise LauncherError("Установщик вернул ошибку: " + " | ".join(out.strip().splitlines()[-3:]))
        return out

    def resolve(self, mc, loader=None, loader_version=None):
        """Полное описание версии (с загрузчиком, если нужен). Файлы не качает."""
        van = self.vanilla_json(mc)
        if not loader or loader == "vanilla":
            return normalize(van), mc
        pid, prof = self.loader_profile(mc, loader, loader_version)
        p = os.path.join(self.versions_dir, pid, pid + ".json")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with io.open(p, "w", encoding="utf-8") as f:
            json.dump(prof, f)
        merged = merge_version(van, prof)
        merged["id"] = pid
        merged["_mc"] = mc
        return merged, pid

    # ---- установка
    def lib_files(self, ver):
        """[(url, путь, sha1, size, native?)] для библиотек этой системы."""
        out = []
        for lib in ver.get("libraries", []):
            if not rules_ok(lib.get("rules")):
                continue
            dl = lib.get("downloads")
            nat = (lib.get("natives") or {}).get(os_name())
            if nat:
                nat = nat.replace("${arch}", "64" if os_arch() != "x86" else "32")
                c = ((dl or {}).get("classifiers") or {}).get(nat)
                if c:
                    out.append((c["url"], safe_join(self.lib_dir, c["path"]), c.get("sha1"), c.get("size"), lib))
                elif not dl:
                    rel = maven_path(lib["name"] + ":" + nat)
                    out.append((lib.get("url", LIB_URL) + rel, safe_join(self.lib_dir, rel), None, None, lib))
            art = (dl or {}).get("artifact")
            if art and not art.get("url"):          # файл создал установщик Forge, качать нечего
                out.append(("", safe_join(self.lib_dir, art["path"]), None, None, None))
                continue
            if art:
                out.append((art["url"], safe_join(self.lib_dir, art["path"]), art.get("sha1"), art.get("size"), None))
            elif not dl and not nat:
                rel = maven_path(lib["name"])
                out.append(((lib.get("url") or LIB_URL).rstrip("/") + "/" + rel, safe_join(self.lib_dir, rel),
                            lib.get("sha1"), lib.get("size"), None))
        return out

    def install_assets(self, ver, game_dir=None):
        ai = ver.get("assetIndex")
        if not ai:
            return self.assets_dir
        idx_path = os.path.join(self.assets_dir, "indexes", ai["id"] + ".json")
        self.download(ai["url"], idx_path, ai.get("sha1"), ai.get("size"))
        with io.open(idx_path, encoding="utf-8") as f:
            meta = json.load(f)
        objs = meta.get("objects", {})
        tasks, seen = [], set()
        for name, o in objs.items():
            h = o["hash"]
            if h in seen:
                continue
            seen.add(h)
            tasks.append((ASSET_URL + h[:2] + "/" + h, os.path.join(self.assets_dir, "objects", h[:2], h), h, o.get("size")))
        self.log("Ресурсы игры: %d файлов (звуки, языки), готовые не качаются заново" % len(tasks))
        self.download_many(tasks, "Ресурсы")
        root = self.assets_dir
        if meta.get("virtual") or meta.get("map_to_resources"):
            dest = os.path.join(self.assets_dir, "virtual", "legacy") if meta.get("virtual") else os.path.join(game_dir or self.root, "resources")
            for name, o in objs.items():
                src = os.path.join(self.assets_dir, "objects", o["hash"][:2], o["hash"])
                dst = safe_join(dest, name)
                if not os.path.isfile(dst):
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copyfile(src, dst)
            if meta.get("virtual"):
                root = dest
        return root

    def java_platform(self):
        n, a = os_name(), os_arch()
        if n == "windows":
            return {"x86_64": "windows-x64", "arm64": "windows-arm64", "x86": "windows-x86"}[a]
        if n == "osx":
            return "mac-os-arm64" if a == "arm64" else "mac-os"
        return "linux-i386" if a == "x86" else "linux"

    def java_candidates(self):
        """Discover installed Java executables in standard locations and launcher runtimes."""
        import glob
        exe = "java.exe" if os_name() == "windows" else "java"
        candidates = [shutil.which("java")]
        if os.environ.get("JAVA_HOME"):
            candidates.append(os.path.join(os.environ["JAVA_HOME"], "bin", exe))
        patterns = [os.path.join(self.runtime_dir, "*", "*", "*", "bin", exe),
                    os.path.join(self.runtime_dir, "*", "*", "*", "jre.bundle", "Contents", "Home", "bin", exe)]
        if os_name() == "windows":
            for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
                if base:
                    for vendor in ("Java", "Eclipse Adoptium", "Microsoft", "Amazon Corretto", "Zulu", "Programs/Eclipse Adoptium"):
                        patterns.append(os.path.join(base, vendor, "*", "bin", exe))
        else:
            patterns.extend(("/usr/lib/jvm/*/bin/java", "/Library/Java/JavaVirtualMachines/*/Contents/Home/bin/java",
                             os.path.expanduser("~/.sdkman/candidates/java/*/bin/java")))
        for pattern in patterns:
            candidates.extend(glob.glob(pattern))
        seen = set()
        for path in candidates:
            if path and os.path.isfile(path):
                key = os.path.normcase(os.path.realpath(path))
                if key not in seen:
                    seen.add(key)
                    yield path

    def java_inventory(self):
        """Discover and test installed JVMs without launching Minecraft."""
        out = []
        managed_root = os.path.normcase(os.path.realpath(self.runtime_dir))
        for path in self.java_candidates():
            real = os.path.normcase(os.path.realpath(path))
            try:
                managed = os.path.commonpath([managed_root, real]) == managed_root
            except ValueError:
                managed = False
            out.append({"path": path, "major": java_major(path), "managed": managed})
        return sorted(out, key=lambda j: (j["major"] is None, -(j["major"] or 0), j["path"]))

    def java_catalog(self):
        catalog = self.get_json(JAVA_ALL).get(self.java_platform()) or {}
        out = []
        for component, entries in catalog.items():
            if not re.fullmatch(r"[A-Za-z0-9_-]+", component) or not entries:
                continue
            version = str((entries[0].get("version") or {}).get("name", ""))
            m = re.match(r"(?:1\.)?(\d+)", version)
            if m:
                out.append({"component": component, "version": version, "major": int(m.group(1))})
        return sorted(out, key=lambda j: (-j["major"], j["component"]))

    def install_java_component(self, component):
        entry = next((j for j in self.java_catalog() if j["component"] == component), None)
        if not entry:
            raise LauncherError("Java недоступна для этой платформы.")
        path = self.ensure_java({"javaVersion": {"component": component, "majorVersion": entry["major"]}})
        if java_major(path) != entry["major"]:
            raise LauncherError("Установленная Java не прошла проверку версии.")
        return path

    def compatible_java(self, ver, rules, selected, allow_switch=True):
        """Choose a Java satisfying declared Fabric predicates and Minecraft minimum.
        Prefer the game's default, then discovered compatible local installations.
        """
        import mc_extras as X
        minimum = (ver.get("javaVersion") or {}).get("majorVersion")
        def compatible(path):
            major = java_major(path)
            return major is not None and (not minimum or major >= minimum) and all(
                X.fabric_version_matches(str(major), rule) is True for _, rule in rules)
        if compatible(selected):
            return selected
        if allow_switch:
            for path in self.java_candidates():
                if path != selected and compatible(path):
                    self.log("Подобрана Java %s: %s" % (java_major(path), path))
                    return path
        if allow_switch:
            # Only use runtimes actually advertised by Mojang for this platform.
            try:
                catalog = self.get_json(JAVA_ALL).get(self.java_platform()) or {}
                for component, entries in catalog.items():
                    if not re.fullmatch(r"[A-Za-z0-9_-]+", component) or not entries:
                        continue
                    version = str((entries[0].get("version") or {}).get("name", ""))
                    match = re.match(r"(?:1\.)?(\d+)", version)
                    if not match:
                        continue
                    major = int(match.group(1))
                    if (minimum and major < minimum) or not all(X.fabric_version_matches(str(major), rule) is True for _, rule in rules):
                        continue
                    try:
                        candidate = self.ensure_java({"javaVersion": {"component": component, "majorVersion": major}})
                    except DownloadCancelled:
                        raise
                    except LauncherError as e:
                        self.log("Не удалось установить %s: %s" % (component, e))
                        continue
                    if compatible(candidate):
                        self.log("Подобрана Java из каталога Mojang: %s" % major)
                        return candidate
            except DownloadCancelled:
                raise
            except Exception as e:
                self.log("Не удалось подобрать дополнительную Java из каталога Mojang: %s" % e)
        requirements = "; ".join("%s: %s" % (mid, rule) for mid, rule in rules)
        raise LauncherError("Нет подтверждённо совместимой Java. Minecraft: %s; моды: %s. Выбери подходящую Java или версии модов." %
                            (minimum or "?", requirements or "—"))

    def ensure_java(self, ver):
        """Путь к java: берём Java от Mojang (нужной версии), если не вышло, системную."""
        jv = ver.get("javaVersion") or {"component": "jre-legacy", "majorVersion": 8}
        comp = jv["component"]
        try:
            allj = self.get_json(JAVA_ALL)
            lst = (allj.get(self.java_platform()) or {}).get(comp) or []
            if lst:
                man = self.get_json(lst[0]["manifest"]["url"])
                base = os.path.join(self.runtime_dir, comp, self.java_platform(), comp)
                tasks = []
                for rel, f in man["files"].items():
                    if f["type"] == "directory":
                        os.makedirs(safe_join(base, rel), exist_ok=True)
                    elif f["type"] == "file":
                        raw = f["downloads"]["raw"]
                        tasks.append((raw["url"], safe_join(base, rel), raw.get("sha1"), raw.get("size")))
                self.log("Java %s: %d файлов" % (jv.get("majorVersion", ""), len(tasks)))
                self.download_many(tasks, "Java")
                for rel, f in man["files"].items():
                    if f["type"] == "file" and f.get("executable") and os_name() != "windows":
                        os.chmod(safe_join(base, rel), 0o755)
                for cand in ("bin/java.exe", "bin/java", "jre.bundle/Contents/Home/bin/java"):
                    p = safe_join(base, cand)
                    if os.path.isfile(p):
                        return p
        except DownloadCancelled:
            raise
        except Exception as e:
            self.log("Java от Mojang не скачалась (%s), пробую ту, что в системе" % e)
        required = int(jv.get("majorVersion") or 8)
        # An exact major is safest for older Minecraft and loader releases.
        for candidate in self.java_candidates():
            if java_major(candidate) == required:
                self.log("Найдена локальная Java %d: %s" % (required, candidate))
                return candidate
        raise LauncherError("Не нашёл Java %d и не смог скачать. Установи нужную версию Java или проверь интернет." % required)

    def install(self, mc, loader=None, game_dir=None, java_path=None, loader_version=None):
        """Скачивает всё нужное для запуска. Возвращает описание установки."""
        self.log("Версия Minecraft %s%s" % (mc, (", " + loader) if loader and loader != "vanilla" else ""))
        ver, vid = self.resolve(mc, loader, loader_version)
        cl = ver.get("downloads", {}).get("client")
        if not cl:
            raise LauncherError("У версии нет клиента для скачивания.")
        jar = os.path.join(self.versions_dir, mc, mc + ".jar")
        self.log("Игра (jar-файл)")
        self.download(cl["url"], jar, cl.get("sha1"), cl.get("size"))
        if loader in ("forge", "neoforge"):
            own = os.path.join(self.versions_dir, vid, vid + ".jar")
            if not os.path.isfile(own):
                shutil.copyfile(jar, own)
            jar = own
        files = self.lib_files(ver)
        if loader in ("fabric", "quilt"):
            # Missing inline hashes must be supplied by the library repository.
            files = [(u, p, digest or (self.maven_sha1(u) if u else None), size, lib)
                     for u, p, digest, size, lib in files]
        self.log("Библиотеки: %d" % len(files))
        self.download_many([(u, p, s, z) for u, p, s, z, _ in files if u], "Библиотеки")
        natives = [(p, (lib.get("extract") or {}).get("exclude", [])) for _, p, _, _, lib in files if lib is not None]
        fingerprint = hashlib.sha256(json.dumps([(sha1_file(p), ex) for p, ex in natives], sort_keys=True).encode()).hexdigest()[:24]
        ndir = os.path.join(self.versions_dir, vid, "natives-" + fingerprint)
        # New archive contents get a different directory; do not replace DLLs used by another game.
        if not os.path.isdir(ndir):
            with tempfile.TemporaryDirectory(prefix=".natives-", dir=os.path.dirname(ndir)) as stage:
                target = os.path.join(stage, "files")
                os.makedirs(target)
                for p, exclude in natives:
                    self._extract_natives(p, target, exclude)
                os.rename(target, ndir)
        else:
            for p, exclude in natives:
                self._extract_natives(p, ndir, exclude)
        logcfg = None
        lc = (ver.get("logging") or {}).get("client")
        if lc and lc.get("file"):
            f = lc["file"]
            lp = os.path.join(self.assets_dir, "log_configs", f["id"])
            try:
                self.download(f["url"], lp, f.get("sha1"), f.get("size"))
                logcfg = lc["argument"].replace("${path}", lp)
            except LauncherError:
                logcfg = None
        assets_root = self.install_assets(ver, game_dir)
        if java_path:
            if not os.path.isfile(java_path):
                raise LauncherError("Java не найдена по пути из настроек: " + java_path)
            major = java_major(java_path)
            minimum = int((ver.get("javaVersion") or {}).get("majorVersion") or 8)
            if major is None or major < minimum:
                raise LauncherError("Выбранная Java несовместима: требуется Java %d или новее." % minimum)
            java = java_path
        else:
            java = self.ensure_java(ver)
        self.log("Всё скачано и проверено")
        return {"version": ver, "id": vid, "mc": mc, "jar": jar, "libs": [p for u, p, s, z, lib in files if lib is None],
                "natives": ndir, "assets_root": assets_root, "java": java, "logcfg": logcfg}

    @staticmethod
    def _extract_natives(jar, ndir, exclude):
        os.makedirs(ndir, exist_ok=True)
        try:
            with zipfile.ZipFile(jar) as z:
                for n in z.namelist():
                    if n.endswith("/") or any(n.startswith(x) for x in exclude):
                        continue
                    dst = os.path.join(ndir, os.path.basename(n))
                    info = z.getinfo(n)
                    if not os.path.basename(n):
                        continue
                    data = z.read(info)
                    if os.path.isfile(dst) and sha1_file(dst) == hashlib.sha1(data).hexdigest():
                        continue
                    fd, tmp = tempfile.mkstemp(prefix=".native-", dir=ndir)
                    try:
                        with os.fdopen(fd, "wb") as d:
                            d.write(data)
                        os.replace(tmp, dst)
                    finally:
                        if os.path.exists(tmp):
                            os.remove(tmp)
        except zipfile.BadZipFile:
            raise LauncherError("Библиотека повреждена: " + jar)

    # ---- запуск
    def command(self, inst, account, game_dir, mem_mb=4096, extra_jvm=None, user_type=None, extra_game=None):
        ver = inst["version"]
        sep = ";" if os_name() == "windows" else ":"
        cp = []
        for p in inst["libs"]:
            if p not in cp:
                cp.append(p)
        cp.append(inst["jar"])
        ut = user_type or ("msa" if account["type"] == "microsoft" else "legacy")
        vars_ = {
            "auth_player_name": account["name"], "version_name": inst["id"], "game_directory": game_dir,
            "assets_root": inst["assets_root"], "assets_index_name": (ver.get("assetIndex") or {}).get("id", ""),
            "auth_uuid": account["uuid"],
            "auth_access_token": account["token"], "clientid": "", "auth_xuid": "", "user_type": ut,
            "version_type": ver.get("type", "release"), "natives_directory": inst["natives"],
            "launcher_name": LAUNCHER_NAME, "launcher_version": LAUNCHER_VERSION, "classpath": sep.join(cp),
            "classpath_separator": sep, "library_directory": self.lib_dir, "user_properties": "{}",
            "game_assets": inst["assets_root"], "auth_session": "token:%s:%s" % (account["token"], account["uuid"]),
        }

        def sub(s):
            s = re.sub(r"\$\{(\w+)\}", lambda m: str(vars_.get(m.group(1), "")), s)
            return s

        def expand(items):
            out = []
            for it in items:
                if isinstance(it, str):
                    out.append(sub(it))
                elif rules_ok(it.get("rules"), {}):
                    v = it.get("value")
                    out += [sub(x) for x in (v if isinstance(v, list) else [v])]
            return out

        jvm = expand(ver["arguments"].get("jvm", []))
        game = expand(ver["arguments"].get("game", []))
        if "-cp" not in jvm and "-classpath" not in jvm:
            jvm += ["-cp", vars_["classpath"]]
        if not any(a.startswith("-Djava.library.path") for a in jvm):
            jvm.append("-Djava.library.path=" + inst["natives"])
        head = ["-Xmx%dM" % mem_mb, "-Xms256M"] + (extra_jvm or [])
        if inst.get("logcfg"):
            head.append(inst["logcfg"])
        game = [g for g in game if g != ""]
        return [inst["java"]] + head + jvm + [ver["mainClass"]] + game + list(extra_game or [])

    def launch(self, inst, account, game_dir, mem_mb=4096, on_line=None, popen=None, extra_jvm=None, extra_game=None):
        os.makedirs(game_dir, exist_ok=True)
        cmd = self.command(inst, account, game_dir, mem_mb, extra_jvm=extra_jvm, extra_game=extra_game)
        kw = {"cwd": game_dir, "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT, "close_fds": True}
        if os_name() == "windows":
            kw["creationflags"] = NO_WINDOW
        self.check_cancel()
        proc = (popen or subprocess.Popen)(cmd, **kw)
        if account.get("type") == "microsoft":
            try:
                proc._zexora_secrets = tuple(x for x in (account.get("token"), account.get("refresh")) if x)
            except AttributeError:
                pass
        if on_line is not None and proc.stdout is not None:
            def pump():
                for line in iter(proc.stdout.readline, b""):
                    try:
                        text = line.decode("utf-8", "replace").rstrip()
                        for secret in (account.get("token"), account.get("refresh")):
                            if account.get("type") == "microsoft" and secret:
                                text = text.replace(secret, "[REDACTED]")
                        on_line(text)
                    except Exception:
                        pass
            threading.Thread(target=pump, daemon=True).start()
        return proc


def redact_game_reports(game_dir, secrets, since):
    """Best-effort scrub of game-generated logs after process exit."""
    import glob
    values = tuple(str(x).encode("utf-8") for x in secrets if x)
    if not values:
        return
    patterns = ("hs_err_pid*.log", "replay_pid*.log", "logs/latest.log", "logs/debug.log", "crash-reports/*.txt")
    for pattern in patterns:
        for path in glob.glob(os.path.join(game_dir, pattern)):
            try:
                if os.path.islink(path) or not os.path.isfile(path) or os.path.getmtime(path) < since - 2:
                    continue
                root = os.path.realpath(game_dir)
                if os.path.commonpath([root,os.path.realpath(path)]) != root:
                    continue
                if os.path.getsize(path) > 64 * 1024 * 1024:
                    continue
                with open(path, "rb") as f:
                    raw = f.read()
                clean = raw
                for secret in values:
                    clean = clean.replace(secret, b"[REDACTED]")
                if clean == raw:
                    continue
                fd, tmp = tempfile.mkstemp(prefix=".redacted-", dir=os.path.dirname(path))
                try:
                    with os.fdopen(fd, "wb") as f:
                        f.write(clean)
                    os.replace(tmp, path)
                finally:
                    if os.path.exists(tmp):
                        os.remove(tmp)
            except OSError:
                continue


# ---------------------------------------------------------------- сборки (экземпляры)
def safe_name(n):
    n = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', "", (n or "").strip()).strip(". ")[:100].strip(". ")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?", n):
        n = "_" + n
    return n or "Моя сборка"


_INST_LOCK = threading.RLock()


def _write_json_atomic(p, d):
    fd, tmp = tempfile.mkstemp(prefix=".instance-", suffix=".tmp", dir=os.path.dirname(p))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


class Instances:
    def __init__(self, inst_dir):
        self.dir = inst_dir
        self.sweep()

    def sweep(self):
        """Убирает хвосты оборванных копирований и удалений (.dup-*, .trash-*)."""
        try:
            for n in os.listdir(self.dir):
                full = os.path.join(self.dir, n)
                if n.startswith((".dup-", ".trash-")):
                    shutil.rmtree(full, ignore_errors=True)
                elif n.startswith(".zexora-stage-") and time.time() - os.path.getmtime(full) > 6 * 3600:
                    shutil.rmtree(full, ignore_errors=True)       # остаток прерванного импорта
        except OSError:
            pass

    def path(self, name):
        return os.path.join(self.dir, name)

    def game_dir(self, name):
        return os.path.join(self.path(name), "minecraft")

    def mods_dir(self, name):
        return os.path.join(self.game_dir(name), "mods")

    def list(self):
        out = []
        for n in sorted(os.listdir(self.dir)) if os.path.isdir(self.dir) else []:
            if n.startswith("."):
                continue
            p = os.path.join(self.dir, n, "instance.json")
            if os.path.isfile(p):
                try:
                    with io.open(p, encoding="utf-8") as f:
                        d = json.load(f)
                    d["name"] = n
                    out.append(d)
                except ValueError:
                    pass
        return out

    def create(self, name, mc, loader="fabric", mem=4096, loader_version=None):
        if not isinstance(mc, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,127}", mc):
            raise LauncherError("Некорректная версия Minecraft.")
        if loader and loader not in LOADERS + ("vanilla",):
            raise LauncherError("Неизвестный загрузчик.")
        if loader_version and (not isinstance(loader_version, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,127}", loader_version)):
            raise LauncherError("Некорректная версия загрузчика.")
        name = safe_name(name)
        base, n = name, 2
        while os.path.exists(self.path(name)):
            name = "%s (%d)" % (base, n)
            n += 1
        meta = {"mc": mc, "loader": loader or "vanilla", "mem": mem, "created": int(time.time())}
        if loader_version and loader != "vanilla":
            meta["loader_version"] = loader_version
        with _INST_LOCK:
            while os.path.exists(self.path(name)):
                name = "%s (%d)" % (base, n)
                n += 1
            os.makedirs(self.mods_dir(name))
            _write_json_atomic(os.path.join(self.path(name), "instance.json"), meta)
        return name

    def duplicate(self, name, new_name=None):
        """Копия сборки: моды, настройки и миры. Время игры и резервные копии не переносятся."""
        src = self.path(name)
        if not os.path.isfile(os.path.join(src, "instance.json")):
            raise LauncherError("Такой сборки нет.")
        base = safe_name(new_name or ("%s копия" % name))
        dst_name, n = base, 2
        while os.path.exists(self.path(dst_name)):
            dst_name = "%s (%d)" % (base, n)
            n += 1
        stage = tempfile.mkdtemp(prefix=".dup-", dir=self.dir)
        try:
            tmp = os.path.join(stage, "inst")
            shutil.copytree(src, tmp, ignore=shutil.ignore_patterns("backups", "mod-backups", "mods-backup-*", ".mod-stage-*"))
            ip = os.path.join(tmp, "instance.json")
            with io.open(ip, encoding="utf-8") as f:
                d = json.load(f)
            d.update(created=int(time.time()), played=0, last_played=0)
            _write_json_atomic(ip, d)
            with _INST_LOCK:
                while os.path.exists(self.path(dst_name)):
                    dst_name = "%s (%d)" % (base, n)
                    n += 1
                os.rename(tmp, self.path(dst_name))
        finally:
            shutil.rmtree(stage, ignore_errors=True)
        return dst_name

    def update(self, name, **kw):
        p = os.path.join(self.path(name), "instance.json")
        with _INST_LOCK:
            with io.open(p, encoding="utf-8") as f:
                d = json.load(f)
            d.update(kw)
            _write_json_atomic(p, d)

    def edit_meta(self, name, fn):
        """Читает mods-meta.json, даёт функции fn(dict) его изменить и сохраняет целиком и безопасно."""
        p = os.path.join(self.path(name), "mods-meta.json")
        with _INST_LOCK:
            try:
                with io.open(p, encoding="utf-8") as f:
                    d = json.load(f)
                if not isinstance(d, dict):
                    raise ValueError
            except FileNotFoundError:
                d = {}
            except (ValueError, OSError):
                try:
                    os.replace(p, p + ".bad")      # не затираем испорченный файл
                except OSError:
                    pass
                d = {}
            fn(d)
            fd, tmp = tempfile.mkstemp(prefix=".meta-", suffix=".tmp", dir=os.path.dirname(p))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(d, f, ensure_ascii=False, indent=1)
                os.replace(tmp, p)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)

    def mods(self, name):
        d = self.mods_dir(name)
        return sorted(f for f in os.listdir(d) if f.lower().endswith(".jar")) if os.path.isdir(d) else []

    def remove_mod(self, name, filename):
        if os.path.basename(filename) != filename:
            raise LauncherError("Странное имя файла.")
        p = os.path.join(self.mods_dir(name), filename)
        if os.path.isfile(p):
            os.remove(p)

    def delete(self, name):
        p = os.path.abspath(self.path(name))
        if os.path.dirname(p) != os.path.abspath(self.dir) or not os.path.isfile(os.path.join(p, "instance.json")):
            raise LauncherError("Это не сборка лаунчера, не удаляю.")
        # Сначала переименовываем: если файл занят (Windows), сборка не остаётся наполовину удалённой и «невидимой».
        trash = os.path.join(self.dir, ".trash-%s-%d" % (os.path.basename(p), int(time.time() * 1000)))
        with _INST_LOCK:
            os.rename(p, trash)
        shutil.rmtree(trash, ignore_errors=True)
