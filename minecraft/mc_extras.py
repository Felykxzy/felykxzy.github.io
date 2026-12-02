# -*- coding: utf-8 -*-
"""Дополнения лаунчера: список серверов (servers.dat), пинг сервера, шейдеры и ресурспаки,
скины, подбор памяти и разбор вылетов."""
import base64
import glob
import io
import json
import os
import re
import socket
import struct
import sys
import time
import urllib.parse
import urllib.request
import uuid

import mc_core as C
import zeksi_modpack as P

# ============================================================ NBT (нужен для servers.dat)
BYTE, SHORT, INT, LONG, FLOAT, DOUBLE, BARR, STR, LIST, COMP, IARR, LARR = range(1, 13)
_FMT = {BYTE: ">b", SHORT: ">h", INT: ">i", LONG: ">q", FLOAT: ">f", DOUBLE: ">d"}


def _rd(b, p, t):
    if t in _FMT:
        n = struct.calcsize(_FMT[t])
        return struct.unpack_from(_FMT[t], b, p)[0], p + n
    if t == STR:
        n = struct.unpack_from(">H", b, p)[0]
        return b[p + 2:p + 2 + n].decode("utf-8", "replace"), p + 2 + n
    if t == BARR:
        n = struct.unpack_from(">i", b, p)[0]
        return bytes(b[p + 4:p + 4 + n]), p + 4 + n
    if t in (IARR, LARR):
        n = struct.unpack_from(">i", b, p)[0]
        w = 4 if t == IARR else 8
        return list(struct.unpack_from(">%d%s" % (n, "i" if t == IARR else "q"), b, p + 4)), p + 4 + n * w
    if t == LIST:
        et = b[p]
        n = struct.unpack_from(">i", b, p + 1)[0]
        p += 5
        out = []
        for _ in range(n):
            v, p = _rd(b, p, et)
            out.append(v)
        return (et, out), p
    if t == COMP:
        d = {}
        while True:
            tt = b[p]
            p += 1
            if tt == 0:
                return d, p
            nm, p = _rd(b, p, STR)
            v, p = _rd(b, p, tt)
            d[nm] = (tt, v)
    raise ValueError("NBT: неизвестный тип %d" % t)


def _wr(t, v, out):
    if t in _FMT:
        out.append(struct.pack(_FMT[t], v))
    elif t == STR:
        e = v.encode("utf-8")
        out.append(struct.pack(">H", len(e)) + e)
    elif t == BARR:
        out.append(struct.pack(">i", len(v)) + v)
    elif t in (IARR, LARR):
        out.append(struct.pack(">i", len(v)) + struct.pack(">%d%s" % (len(v), "i" if t == IARR else "q"), *v))
    elif t == LIST:
        et, items = v
        out.append(bytes([et]) + struct.pack(">i", len(items)))
        for x in items:
            _wr(et, x, out)
    elif t == COMP:
        for nm, (tt, vv) in v.items():
            out.append(bytes([tt]))
            _wr(STR, nm, out)
            _wr(tt, vv, out)
        out.append(b"\x00")


def read_servers(path):
    """[{"name","ip","raw"}] из servers.dat. Пустой список, если файла нет."""
    if not os.path.isfile(path):
        return []
    b = open(path, "rb").read()
    try:
        if b[0] != COMP:
            raise ValueError
        p = 1
        _, p = _rd(b, p, STR)
        root, _ = _rd(b, p, COMP)
        et, items = root.get("servers", (LIST, (COMP, [])))[1]
    except Exception:
        raise C.LauncherError("Файл servers.dat не читается (повреждён).")
    return [{"name": s.get("name", (STR, ""))[1], "ip": s.get("ip", (STR, ""))[1], "raw": s} for s in items]


def write_servers(path, servers):
    comps = []
    for s in servers:
        raw = dict(s.get("raw") or {})
        raw["name"] = (STR, s["name"])
        raw["ip"] = (STR, s["ip"])
        comps.append(raw)
    out = [bytes([COMP]), struct.pack(">H", 0)]
    _wr(COMP, {"servers": (LIST, (COMP, comps))}, out)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(b"".join(out))
    os.replace(tmp, path)


def split_addr(addr):
    addr = (addr or "").strip()
    if not addr or " " in addr:
        raise C.LauncherError("Адрес сервера: например play.example.com или 1.2.3.4:25565.")
    if addr.count(":") == 1:
        h, p = addr.split(":")
        if p.isdigit() and 0 < int(p) < 65536:
            return h, int(p)
        raise C.LauncherError("Порт сервера должен быть числом от 1 до 65535.")
    return addr, 25565


def _vi(n):
    o = b""
    while True:
        b = n & 0x7F
        n >>= 7
        o += bytes([b | (0x80 if n else 0)])
        if not n:
            return o


def _read_vi(s):
    n = 0
    for i in range(5):
        c = s.recv(1)
        if not c:
            raise IOError("сервер закрыл соединение")
        n |= (c[0] & 0x7F) << (7 * i)
        if not c[0] & 0x80:
            return n
    raise IOError("плохой ответ сервера")


def _motd(d):
    if isinstance(d, str):
        return d
    if isinstance(d, dict):
        return d.get("text", "") + "".join(_motd(x) for x in d.get("extra", []))
    if isinstance(d, list):
        return "".join(_motd(x) for x in d)
    return ""


def ping(addr, timeout=4.0, connect=None):
    """Состояние сервера: {"online","max","motd","version","ms"}. Ошибка -> LauncherError."""
    host, port = split_addr(addr)
    try:
        t0 = time.time()
        s = (connect or socket.create_connection)((host, port), timeout)
        s.settimeout(timeout)
        hb = host.encode("utf-8")
        data = b"\x00" + _vi(765) + _vi(len(hb)) + hb + struct.pack(">H", port) + _vi(1)
        s.sendall(_vi(len(data)) + data + b"\x01\x00")
        _read_vi(s)
        _read_vi(s)
        n = _read_vi(s)
        buf = b""
        while len(buf) < n:
            c = s.recv(n - len(buf))
            if not c:
                break
            buf += c
        ms = int((time.time() - t0) * 1000)
        s.close()
        j = json.loads(buf.decode("utf-8", "replace"))
    except Exception as e:  # noqa
        raise C.LauncherError("Сервер не отвечает (%s)." % (str(e) or e.__class__.__name__))
    pl = j.get("players", {})
    return {"online": pl.get("online", 0), "max": pl.get("max", 0), "ms": ms,
            "motd": re.sub(r"§.", "", _motd(j.get("description", ""))).strip()[:120], "version": (j.get("version") or {}).get("name", "")}


def join_args(mc, addr):
    """Параметры игры, чтобы сразу зайти на сервер."""
    host, port = split_addr(addr)
    parts = [int(x) if x.isdigit() else 0 for x in mc.split(".")[:3]]
    parts += [0] * (3 - len(parts))
    if parts[1] > 20 or (parts[1] == 20 and parts[2] >= 5) or parts[1] >= 21:
        return ["--quickPlayMultiplayer", "%s:%d" % (host, port)]
    return ["--server", host, "--port", str(port)]


# ============================================================ шейдеры и ресурспаки (Modrinth)
PACK_KINDS = {"shader": ("shader", "shaderpacks"), "resourcepack": ("resourcepack", "resourcepacks")}


def search_packs(net, kind, mc, text="", offset=0):
    ptype, _ = PACK_KINDS[kind]
    facets = json.dumps([["project_type:" + ptype], ["versions:" + mc]])
    q = urllib.parse.urlencode({"query": text, "facets": facets, "limit": 30, "offset": offset, "index": "relevance" if text else "downloads"})
    r = net.json(P.MR + "/search?" + q)
    return {"items": [{"id": h["project_id"], "title": h["title"], "desc": h.get("description", ""), "downloads": h.get("downloads", 0),
                       "icon": h.get("icon_url") or ""} for h in r.get("hits", [])], "total": r.get("total_hits", 0)}


def install_pack(net, kind, mc, project_id, title, game_dir):
    _, folder = PACK_KINDS[kind]
    vs = net.json(P.MR + "/project/%s/version?%s" % (project_id, urllib.parse.urlencode({"game_versions": json.dumps([mc])})))
    if not vs:
        raise C.LauncherError("Для Minecraft %s у «%s» нет подходящей версии." % (mc, title))
    files = vs[0].get("files") or []
    f = next((x for x in files if x.get("primary")), files[0] if files else None)
    if not f:
        raise C.LauncherError("У «%s» нет файла для скачивания." % title)
    data = net.bytes(f["url"])
    h = f.get("hashes", {})
    ok, why = P.check_bytes(data, {"filename": "x.zip", "sha1": h.get("sha1"), "sha512": h.get("sha512"), "size": f.get("size")})
    if not ok:
        raise C.LauncherError("«%s» скачался с ошибкой: %s" % (title, why))
    fn = C.safe_name(f["filename"])
    dest = os.path.join(game_dir, folder, fn)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest + ".part", "wb") as o:
        o.write(data)
    os.replace(dest + ".part", dest)
    return fn


def list_packs(game_dir, kind):
    d = os.path.join(game_dir, PACK_KINDS[kind][1])
    if not os.path.isdir(d):
        return []
    return [{"file": f, "size": os.path.getsize(os.path.join(d, f))} for f in sorted(os.listdir(d)) if not f.endswith(".part")]


def remove_pack(game_dir, kind, fn):
    p = os.path.join(game_dir, PACK_KINDS[kind][1], os.path.basename(fn))
    if os.path.isfile(p):
        os.remove(p)


# ============================================================ скины
API_MC = "https://api.minecraftservices.com"


def _req(url, token=None, data=None, headers=None, method=None):
    h = {"User-Agent": C.UA}
    if token:
        h["Authorization"] = "Bearer " + token
    h.update(headers or {})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h, method=method), timeout=30) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise C.LauncherError({401: "Вход устарел: войди в аккаунт Microsoft заново.", 429: "Mojang просит подождать. Попробуй через минуту.",
                               400: "Mojang не принял скин: нужен PNG 64×64 или 64×32."}.get(e.code, "Mojang ответил ошибкой %s." % e.code))
    except Exception as e:  # noqa
        raise C.LauncherError("Нет связи с Mojang: %s" % e)


def skin_of(account, req=None):
    """(png-байты, вариант 'classic'/'slim' или '') текущего скина. Для офлайн-ника ищем одноимённого игрока."""
    req = req or _req
    if account["type"] == "microsoft":
        prof = json.loads(req(API_MC + "/minecraft/profile", account["token"]).decode("utf-8"))
        sk = next((s for s in prof.get("skins", []) if s.get("state") == "ACTIVE"), None)
        if not sk:
            return None, ""
        return req(sk["url"]), (sk.get("variant") or "classic").lower()
    try:
        pid = json.loads(req("https://api.mojang.com/users/profiles/minecraft/" + urllib.parse.quote(account["name"])).decode("utf-8"))["id"]
        pr = json.loads(req("https://sessionserver.mojang.com/session/minecraft/profile/" + pid).decode("utf-8"))
        tex = json.loads(base64.b64decode(pr["properties"][0]["value"]).decode("utf-8"))["textures"].get("SKIN")
    except Exception:
        return None, ""
    if not tex:
        return None, ""
    return req(tex["url"]), (tex.get("metadata", {}).get("model") or "classic")


def upload_skin(account, png, variant="classic", req=None):
    if account["type"] != "microsoft":
        raise C.LauncherError("Скин можно менять только в аккаунте Microsoft. Офлайн-ник берёт скин игрока с таким же именем.")
    if not png.startswith(b"\x89PNG"):
        raise C.LauncherError("Нужен файл PNG.")
    b = "----torchlight" + uuid.uuid4().hex
    body = (("--%s\r\nContent-Disposition: form-data; name=\"variant\"\r\n\r\n%s\r\n--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"skin.png\"\r\n"
             "Content-Type: image/png\r\n\r\n" % (b, "slim" if variant == "slim" else "classic", b)).encode() + png + ("\r\n--%s--\r\n" % b).encode())
    (req or _req)(API_MC + "/minecraft/profile/skins", account["token"], body, {"Content-Type": "multipart/form-data; boundary=" + b}, "POST")


# ============================================================ память и вылеты
def total_ram_mb():
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("m", ctypes.c_ulong), ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong), ("tpf", ctypes.c_ulonglong),
                            ("apf", ctypes.c_ulonglong), ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ae", ctypes.c_ulonglong)]
            m = MS()
            m.l = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return int(m.tp // 1048576)
        if sys.platform == "darwin":
            import subprocess
            return int(int(subprocess.check_output(["sysctl", "-n", "hw.memsize"])) // 1048576)
        with open("/proc/meminfo") as f:
            return int(re.search(r"MemTotal:\s+(\d+)", f.read()).group(1)) // 1024
    except Exception:
        return 8192


def suggest_mem(mods, ram_mb=None, shaders=False):
    """Сколько памяти дать сборке: чем больше модов, тем больше, но не больше 60% памяти компьютера."""
    ram = ram_mb or total_ram_mb()
    v = (2560 if mods < 10 else 3072) + mods * 36 + (1024 if shaders else 0)
    if mods > 150:
        v = max(v, 8192)
    v = min(v, int(ram * 0.6), 16384)
    return max(2048, int(v // 512 * 512))


def analyze_crash(text, code=None):
    """Список причин вылета: [{"code": ..., ...}]. Тексты показывает окно (на выбранном языке)."""
    t = text or ""
    out = []
    if re.search(r"OutOfMemoryError|java\.lang\.OutOfMemory|GC overhead limit", t):
        out.append({"code": "oom"})
    m = re.search(r"UnsupportedClassVersionError.*?(?:class file version|major version) (\d+)", t) or re.search(r"requires Java (\d+)", t)
    if m or "Unsupported class file major version" in t:
        out.append({"code": "java_version", "v": m.group(1) if m else ""})
    for m in re.finditer(r"Mod '([^']+)'[^\n]*?requires[^\n]*?mod '?([\w\- ]+?)'?[\s,.]", t):
        out.append({"code": "mod_requires", "mod": m.group(1), "dep": m.group(2).strip()})
        break
    m = re.search(r"Mixin apply failed[^\n]*?from mod ([\w\-]+)", t) or re.search(r"Mixin transformation of [^\n]* failed[^\n]*?mod[ :]+([\w\-]+)", t)
    if m:
        out.append({"code": "mixin", "mod": m.group(1)})
    m = re.search(r"(?:NoClassDefFoundError|ClassNotFoundException): ([\w./$]+)", t)
    if m:
        out.append({"code": "missing_class", "cls": m.group(1)})
    if re.search(r"GLFW error|OpenGL|Pixel format not accelerated|WGL", t):
        out.append({"code": "graphics"})
    if re.search(r"Duplicate mod|Found duplicate mods|duplicate mod", t, re.I):
        out.append({"code": "duplicate"})
    if not out:
        out.append({"code": "unknown", "exit": code})
    return out


def newest_crash_text(game_dir, since):
    fs = [f for f in glob.glob(os.path.join(game_dir, "crash-reports", "*.txt")) if os.path.getmtime(f) >= since - 2]
    if not fs:
        return ""
    try:
        with io.open(max(fs, key=os.path.getmtime), encoding="utf-8", errors="replace") as f:
            return f.read(60000)
    except IOError:
        return ""


# ============================================================ статистика игры
def _stats_path(root):
    return os.path.join(root, "stats.json")


def record_session(root, name, start, secs):
    """Запоминаем один заход в игру: какая сборка, когда начали, сколько секунд."""
    if secs <= 0:
        return
    try:
        with io.open(_stats_path(root), encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        d = {}
    s = d.get("sessions") if isinstance(d.get("sessions"), list) else []
    s.append({"n": name, "t": int(start), "s": int(secs)})
    d["sessions"] = s[-3000:]
    tmp = _stats_path(root) + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, _stats_path(root))


def load_sessions(root):
    try:
        with io.open(_stats_path(root), encoding="utf-8") as f:
            s = json.load(f).get("sessions", [])
        return [x for x in s if isinstance(x, dict) and isinstance(x.get("s"), int)]
    except Exception:
        return []


def stats(root, instances, now=None, days=14):
    """Сводка для страницы «Статистика». instances: список сборок с полем played (секунды за всё время)."""
    now = int(now or time.time())
    ses = load_sessions(root)
    by = [{"name": i["name"], "secs": int(i.get("played", 0))} for i in instances if int(i.get("played", 0)) > 0]
    by.sort(key=lambda x: -x["secs"])
    total = sum(x["secs"] for x in by)
    for x in by:
        x["pct"] = round(100.0 * x["secs"] / total) if total else 0
    day_of = lambda t: time.strftime("%Y-%m-%d", time.localtime(t))  # noqa: E731
    per = {}
    for x in ses:
        per[day_of(x["t"])] = per.get(day_of(x["t"]), 0) + x["s"]
    grid = []
    for k in range(days - 1, -1, -1):
        d = day_of(now - k * 86400)
        grid.append({"day": d, "secs": per.get(d, 0)})
    week = sum(x["secs"] for x in grid[-7:])
    return {"total": total, "sessions": len(ses), "longest": max([x["s"] for x in ses] or [0]),
            "avg": int(sum(x["s"] for x in ses) / len(ses)) if ses else 0, "week": week,
            "by_instance": by, "days": grid}


# ============================================================ ярлык на рабочем столе
def desktop_dir():
    if os.environ.get("ZEKSI_DESKTOP"):
        return os.environ["ZEKSI_DESKTOP"]
    home = os.path.expanduser("~")
    if C.os_name() != "windows" and C.os_name() != "osx":
        try:
            import subprocess
            r = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=5)
            if r.returncode == 0 and r.stdout.strip() and os.path.isdir(r.stdout.strip()):
                return r.stdout.strip()
        except Exception:
            pass
    return os.path.join(home, "Desktop")


def make_shortcut(name, cmd):
    """Ярлык, который сразу запускает сборку. cmd: команда запуска лаунчера без параметров, например [exe].
    Возвращает путь к файлу (на Windows файл делает системный скрипт)."""
    import subprocess
    full = list(cmd) + ["--play", name]
    fname = C.safe_name(name)
    system = C.os_name()
    if system == "windows" and not os.environ.get("ZEKSI_DESKTOP"):
        ps = ("$d=[Environment]::GetFolderPath('Desktop');$p=Join-Path $d ($env:TL_NAME+'.lnk');"
              "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($p);$s.TargetPath=$env:TL_EXE;"
              "$s.Arguments=$env:TL_ARGS;$s.IconLocation=$env:TL_EXE+',0';$s.WorkingDirectory=Split-Path $env:TL_EXE;$s.Save()")
        env = dict(os.environ, TL_NAME=fname, TL_EXE=full[0], TL_ARGS=subprocess.list2cmdline(full[1:]))
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env, capture_output=True, timeout=30,
                           creationflags=0x08000000)
        if r.returncode != 0:
            raise C.LauncherError("Не удалось создать ярлык.")
        return fname + ".lnk"
    d = desktop_dir()
    os.makedirs(d, exist_ok=True)
    import shlex
    line = " ".join(shlex.quote(x) for x in full)
    if system == "osx":
        path = os.path.join(d, fname + ".command")
        body = "#!/bin/bash\nexec %s\n" % line
    elif system == "windows":      # тест: проверяем только содержимое
        path = os.path.join(d, fname + ".bat")
        body = '@echo off\r\nstart "" %s\r\n' % __import__("subprocess").list2cmdline(full)
    else:
        path = os.path.join(d, fname + ".desktop")
        esc = lambda x: '"%s"' % re.sub(r"[\x00-\x1f\x7f]", " ", x).replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`").replace("%", "%%")  # noqa: E731
        body = ("[Desktop Entry]\nType=Application\nName=%s\nComment=Torchlight\nExec=%s\nTerminal=false\nCategories=Game;\n"
                % (fname, " ".join(esc(x) for x in full)))
    with io.open(path, "w", encoding="utf-8", newline="") as f:
        f.write(body)
    try:
        os.chmod(path, 0o755)
    except OSError:
        pass
    return path


# ============================================================ чтение модов: кто кому нужен
SYSTEM_IDS = {"minecraft", "java", "fabricloader", "fabric", "quilt_loader", "quilt_base", "forge", "neoforge", "fml", "javafml", "lowcodefml",
              "mclanguage", "fabric-loader", "quilt-loader"}
_MOD_CACHE = {}


def _toml_blocks(text):
    """Грубый разбор mods.toml: список (заголовок, {ключ: значение}). Нам нужны только modId и признак «обязателен»."""
    blocks, cur = [], None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if line.startswith("[["):
            cur = (line.strip("[] ").strip(), {})
            blocks.append(cur)
        elif line.startswith("["):
            cur = None
        elif cur is not None and "=" in line:
            k, v = line.split("=", 1)
            cur[1][k.strip()] = v.strip().strip('"').strip("'")
    return blocks


def read_fabric_json(z, member="fabric.mod.json"):
    """Accept raw control characters inside strings seen in real Fabric mods.
    Invalid structure, UTF-8 and required fields are still rejected.
    """
    meta = z.getinfo(member) if isinstance(member, str) else member
    if meta.file_size > 1024 * 1024:
        raise ValueError("Метаданные превышают допустимый размер")
    raw = z.read(meta).decode("utf-8-sig")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        if not exc.msg.startswith("Invalid control character"):
            raise
        data = json.loads(raw, strict=False)
    if not isinstance(data, dict):
        raise ValueError("Некорректный объект fabric.mod.json")
    return data


def read_mod_archive(z, depth=0, budget=None):
    """Read loader metadata, including declared bundled JARs (Fabric/Quilt)."""
    import io
    import zipfile
    if budget is None:
        budget = [128 * 1024 * 1024, 256]
    info = None
    names = set(z.namelist())
    if "fabric.mod.json" in names:
        j = read_fabric_json(z)
        deps = [k for k in (j.get("depends") or {}) if k not in SYSTEM_IDS]
        prov = [x if isinstance(x, str) else x.get("id", "") for x in (j.get("provides") or [])]
        info = {"id": j.get("id", ""), "name": j.get("name") or j.get("id", ""), "deps": deps, "provides": [x for x in prov if x]}
    elif "quilt.mod.json" in names:
        q = json.loads(z.read("quilt.mod.json").decode("utf-8-sig")).get("quilt_loader", {})
        deps = []
        for d in q.get("depends") or []:
            if isinstance(d, str):
                deps.append(d)
            elif isinstance(d, dict) and not d.get("optional") and not d.get("unless"):
                deps.append(d.get("id", ""))
        prov = [x if isinstance(x, str) else x.get("id", "") for x in (q.get("provides") or [])]
        info = {"id": q.get("id", ""), "name": (q.get("metadata") or {}).get("name") or q.get("id", ""),
                "deps": [d for d in deps if d and d not in SYSTEM_IDS], "provides": [x for x in prov if x]}
    else:
        for fn in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
            if fn in names:
                bl = _toml_blocks(z.read(fn).decode("utf-8-sig", "replace"))
                mods = [b[1] for b in bl if b[0] == "mods" and b[1].get("modId")]
                deps = []
                for h, kv in bl:
                    if h.startswith("dependencies") and kv.get("modId"):
                        req = kv.get("mandatory", "").lower() == "true" or kv.get("type", "").lower() == "required"
                        if req and kv["modId"] not in SYSTEM_IDS and kv.get("side", "BOTH").upper() != "SERVER":
                            deps.append(kv["modId"])
                if mods:
                    info = {"id": mods[0]["modId"], "name": mods[0].get("displayName") or mods[0]["modId"], "deps": deps,
                            "provides": [m["modId"] for m in mods[1:]]}
                break

    if depth >= 8:
        return info
    nested = []
    for manifest in ("fabric.mod.json", "quilt.mod.json"):
        if manifest not in names:
            continue
        data = read_fabric_json(z) if manifest == "fabric.mod.json" else json.loads(z.read(manifest).decode("utf-8-sig"))
        entries = data.get("jars", []) if manifest == "fabric.mod.json" else data.get("quilt_loader", {}).get("jars", [])
        for entry in entries:
            path = entry if isinstance(entry, str) else entry.get("file", "") if isinstance(entry, dict) else ""
            if path and path in names and path not in nested:
                nested.append(path)
    if "META-INF/jarjar/metadata.json" in names:
        data = json.loads(z.read("META-INF/jarjar/metadata.json"))
        for entry in data.get("jars", []):
            path = entry.get("path", "")
            if path in names and path not in nested:
                nested.append(path)
    for path in nested:
        try:
            size = z.getinfo(path).file_size
            if size > budget[0] or budget[1] <= 0:
                continue
            budget[0] -= size
            budget[1] -= 1
            with zipfile.ZipFile(io.BytesIO(z.read(path))) as child:
                sub = read_mod_archive(child, depth + 1, budget)
            if not sub:
                continue
            if info is None:
                info = sub
            else:
                info["provides"] = list(dict.fromkeys(info["provides"] + [sub["id"]] + sub["provides"]))
                info["deps"] = list(dict.fromkeys(info["deps"] + sub["deps"]))
        except (ValueError, OSError, KeyError, zipfile.BadZipFile):
            continue
    return info


def read_mod(path):
    """Read and cache metadata for a mod and its bundled dependencies."""
    import zipfile
    try:
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size)
        if key not in _MOD_CACHE:
            with zipfile.ZipFile(path) as z:
                info = read_mod_archive(z)
                if info and (not isinstance(info.get("id"), str) or
                             not all(isinstance(v, str) for v in info.get("provides", [])) or
                             not all(isinstance(v, str) for v in info.get("deps", [])) or
                             not isinstance(info.get("name"), str)):
                    info = None
                # A bounded cache avoids accumulating every old version of every mod.
                if len(_MOD_CACHE) >= 4096:
                    _MOD_CACHE.clear()
                _MOD_CACHE[key] = info
        return _MOD_CACHE[key]
    except Exception:
        return None


def mod_graph(mods_dir, files):
    """Для включённых модов: чего не хватает и кому этот мод нужен. files: имена .jar в папке mods."""
    infos = {fn: read_mod(os.path.join(mods_dir, fn)) for fn in files}
    have = set()
    for i in infos.values():
        if i:
            have.add(i["id"])
            have.update(i["provides"])
    has_fabric_api = "fabric-api" in have or "quilted_fabric_api" in have

    def satisfied(d):
        return d in have or (d.startswith("fabric-") and has_fabric_api) or (d == "fabric-api" and "quilted_fabric_api" in have)
    out = {}
    for fn, i in infos.items():
        out[fn] = {"id": (i or {}).get("id", ""), "missing": [d for d in (i or {}).get("deps", []) if not satisfied(d)], "needed_by": []}
    owner = {}
    for fn, i in infos.items():
        if i:
            owner[i["id"]] = fn
            for p in i["provides"]:
                owner.setdefault(p, fn)
    for fn, i in infos.items():
        for d in (i or {}).get("deps", []):
            o = owner.get(d)
            if o and o != fn:
                out[o]["needed_by"].append((infos[fn] or {}).get("name") or fn)
    return out


def fabric_version_matches(version, predicate):
    """Conservative subset of Fabric predicates; None means not understood."""
    import re
    if isinstance(predicate, list):
        results = [fabric_version_matches(version, p) for p in predicate]
        return True if True in results else None if None in results else False
    if not isinstance(predicate, str):
        return None
    def parts(v):
        v = v.split("+", 1)[0]
        if not re.fullmatch(r"\d+(?:\.\d+)*", v):
            return None
        return tuple(int(x) for x in v.split("."))
    results = []
    for token in predicate.split():
        if token == "*":
            results.append(True)
            continue
        m = re.fullmatch(r"(>=|<=|>|<|=)?(.+)", token)
        op, target = m.group(1) or "=", m.group(2)
        if op == "=" and version == target:
            results.append(True)
            continue
        if op == "=" and re.fullmatch(r"\d+(?:\.\d+)*\.(?:x|X|\*)", target):
            v = parts(version)
            prefix = parts(target.rsplit(".", 1)[0])
            results.append(None if v is None else v[:len(prefix)] == prefix)
            continue
        a, b = parts(version), parts(target)
        if a is None or b is None:
            results.append(None)
            continue
        n = max(len(a), len(b))
        a, b = a + (0,) * (n-len(a)), b + (0,) * (n-len(b))
        results.append({"=": a == b, ">": a > b, "<": a < b, ">=": a >= b, "<=": a <= b}[op])
    return False if False in results else None if not results or None in results else True


def fabric_manifests(mods_dir, files, errors=None):
    """Read client-visible Fabric metadata, including bounded declared nested JARs."""
    import zipfile
    result = []
    budget = [128 * 1024 * 1024, 512]
    def invalid(owner, reason):
        if errors is not None:
            errors.append({"kind": "invalid", "mod": owner, "target": "fabric.mod.json",
                           "required": reason, "file": owner})

    def visit(z, owner, depth):
        if depth > 8:
            return
        try:
            metadata = z.getinfo("fabric.mod.json")
        except KeyError:
            return  # Some bundled libraries intentionally have no Fabric metadata.
        try:
            if metadata.file_size > 1024 * 1024:
                invalid(owner, "Метаданные превышают допустимый размер")
                return
            j = read_fabric_json(z, metadata)
            if not isinstance(j, dict) or not isinstance(j.get("id"), str) or not j["id"]:
                raise ValueError("Некорректный ID мода")
            if not isinstance(j.get("version"), str) or not j["version"]:
                raise ValueError("Некорректная версия мода")
            if j.get("environment") == "server":
                return
            for key in ("provides", "jars"):
                if key in j and not isinstance(j[key], list):
                    raise ValueError("Некорректное поле " + key)
            if not all(isinstance(v, str) for v in j.get("provides", [])):
                raise ValueError("Некорректные ID в provides")
            for key in ("depends", "breaks", "conflicts"):
                if key in j and not isinstance(j[key], dict):
                    raise ValueError("Некорректное поле " + key)
            result.append((owner, depth, j))
            for entry in j.get("jars", []):
                path = entry.get("file") if isinstance(entry, dict) else entry
                if not isinstance(path, str):
                    invalid(owner, "Некорректный путь вложенного JAR")
                    continue
                try:
                    size = z.getinfo(path).file_size
                    if size > budget[0] or budget[1] <= 0:
                        continue
                    budget[0] -= size
                    budget[1] -= 1
                    with zipfile.ZipFile(io.BytesIO(z.read(path))) as child:
                        visit(child, owner, depth + 1)
                except (KeyError, OSError, ValueError, RuntimeError, zipfile.BadZipFile):
                    invalid(owner, "Не читается вложенный JAR: " + path)
        except (KeyError, OSError, ValueError, TypeError, RuntimeError, zipfile.BadZipFile) as e:
            invalid(owner, str(e))
    for fn in files:
        try:
            with zipfile.ZipFile(os.path.join(mods_dir, fn)) as z:
                visit(z, fn, 0)
        except (OSError, zipfile.BadZipFile):
            invalid(fn, "JAR не открывается")
    return result


def fabric_preflight(mods_dir, files, java_version=None, minecraft=None, loader_version=None):
    """Report definite metadata conflicts; unknown predicates are not guessed."""
    issues = []
    manifests = fabric_manifests(mods_dir, files, errors=issues)
    by_id = {}
    for fn, depth, j in manifests:
        aliases = [x for x in (j.get("provides") or []) if isinstance(x, str)]
        for mid in [j["id"]] + aliases:
            by_id.setdefault(mid, []).append((fn, depth, j))
    for mid, entries in by_id.items():
        roots = [(fn, j) for fn, depth, j in entries if depth == 0 and j["id"] == mid]
        if len(roots) > 1:
            issues.append({"kind": "duplicate", "mod": mid, "target": mid, "required": "one installed version",
                           "actual": ", ".join(str(j.get("version", "?")) for _, j in roots), "file": roots[0][0]})
    for fn, depth, j in manifests:
        for kind in ("depends", "breaks", "conflicts"):
            rules = j.get(kind) or {}
            if not isinstance(rules, dict):
                continue
            for dep, pred in rules.items():
                candidates = by_id.get(dep, [])
                if dep in ("java", "minecraft", "fabricloader", "fabric-loader"):
                    version = java_version if dep == "java" else minecraft if dep == "minecraft" else loader_version
                    if version is None:
                        continue
                    candidates = [("", 0, {"version": str(version)})]
                elif dep in SYSTEM_IDS:
                    continue
                if not candidates:
                    if kind == "depends":
                        issues.append({"kind": "missing", "mod": j["id"], "target": dep, "required": str(pred), "file": fn})
                    continue
                versions = [(other, str(md.get("version", ""))) for other, _, md in candidates if md is not j]
                if not versions:
                    continue
                matches = [(other, version, fabric_version_matches(version, pred)) for other, version in versions]
                # Fabric may select one of multiple bundled versions; report only definite failures.
                if kind == "depends":
                    bad = all(match is False for _, _, match in matches)
                else:
                    bad = all(match is True for _, _, match in matches)
                if bad:
                    other, version, _ = matches[0]
                    issues.append({"kind": "version" if kind == "depends" else kind, "mod": j["id"], "target": dep,
                                   "required": str(pred), "actual": version, "file": fn, "other_file": other})
    return issues

def maven_version_matches(version, rule):
    """Only compare unambiguous numeric Maven ranges; unknown syntax is not an error."""
    if not isinstance(rule, str) or not isinstance(version, str):
        return None
    rule = rule.strip()
    if rule in ("", "*"):
        return True
    if re.fullmatch(r"\[[0-9.]+\]", rule):
        return fabric_version_matches(version, "=" + rule[1:-1])
    m = re.fullmatch(r"([\[(])\s*(\d+(?:\.\d+)*)?\s*,\s*(\d+(?:\.\d+)*)?\s*([\])])", rule)
    if not m:
        return None
    left, lo, hi, right = m.groups()
    checks = []
    if lo:
        checks.append(fabric_version_matches(version, (">=" if left == "[" else ">") + lo))
    if hi:
        checks.append(fabric_version_matches(version, ("<=" if right == "]" else "<") + hi))
    return False if False in checks else None if None in checks else True


def loader_preflight(mods_dir, files, loader, minecraft=None, loader_version=None):
    """Conservative local diagnostics for all supported loaders.

    For non-Fabric loaders, only compare explicit root metadata. Nested jars,
    conditional Quilt rules and nonnumeric Maven versions can be resolved by
    the actual loader and are not treated as certain failures.
    """
    if loader == "fabric":
        return fabric_preflight(mods_dir, files, minecraft=minecraft, loader_version=loader_version)
    if loader not in ("quilt", "forge", "neoforge"):
        return []
    import zipfile
    issues, mods, rules = [], {}, []
    complete = True
    def add(mid, version, fn):
        if isinstance(mid, str) and mid:
            mods.setdefault(mid, []).append((fn, version if isinstance(version, str) else None))
    def issue(kind, mid, dep, rule, fn, actual=""):
        issues.append({"kind": kind, "mod": mid, "target": dep, "required": str(rule),
                       "actual": str(actual or ""), "file": fn})
    for fn in files:
        try:
            with zipfile.ZipFile(os.path.join(mods_dir, fn)) as z:
                names = set(z.namelist())
                if loader == "quilt" and "quilt.mod.json" in names:
                    q = read_fabric_json(z, "quilt.mod.json").get("quilt_loader", {})
                    mid = q.get("id")
                    add(mid, q.get("version"), fn)
                    if not mid or q.get("jars") or q.get("provides"):
                        complete = False
                    for field, kind in (("depends", "depends"), ("breaks", "breaks")):
                        for d in q.get(field) or []:
                            if isinstance(d, str):
                                rules.append((mid, d, "*", kind, fn, fabric_version_matches))
                            elif isinstance(d, dict) and isinstance(d.get("id"), str) and not d.get("optional") and not d.get("unless"):
                                rules.append((mid, d["id"], d.get("versions", "*"), kind, fn, fabric_version_matches))
                    continue
                if loader == "quilt" and "fabric.mod.json" in names:
                    j = read_fabric_json(z)
                    if j.get("environment") == "server":
                        continue
                    mid = j.get("id")
                    add(mid, j.get("version"), fn)
                    if not mid or j.get("jars") or j.get("provides"):
                        complete = False
                    for field in ("depends", "breaks", "conflicts"):
                        for dep, pred in (j.get(field) or {}).items():
                            rules.append((mid, dep, pred, field, fn, fabric_version_matches))
                    continue
                candidates = ("META-INF/neoforge.mods.toml", "META-INF/mods.toml") if loader == "neoforge" else ("META-INF/mods.toml",)
                member = next((n for n in candidates if n in names), None)
                if loader == "quilt" or not member:
                    complete = False
                    continue
                if z.getinfo(member).file_size > 1024 * 1024:
                    complete = False
                    continue
                try:
                    import tomllib
                    data = tomllib.loads(z.read(member).decode("utf-8-sig"))
                except (ImportError, ValueError, UnicodeError):
                    complete = False
                    continue
                if "META-INF/jarjar/metadata.json" in names:
                    complete = False
                for mod in data.get("mods", []):
                    add(mod.get("modId"), mod.get("version"), fn)
                for mid, deps in data.get("dependencies", {}).items():
                    for d in deps:
                        dep = d.get("modId")
                        if not isinstance(dep, str) or d.get("side", "BOTH").upper() == "SERVER":
                            continue
                        typ = d.get("type", "")
                        if d.get("mandatory") is True or typ == "required":
                            kind = "depends"
                        elif typ == "incompatible":
                            kind = "breaks"
                        elif typ == "discouraged":
                            kind = "conflicts"
                        else:
                            continue
                        rules.append((mid, dep, d.get("versionRange", ""), kind, fn, maven_version_matches))
        except (OSError, zipfile.BadZipFile):
            issue("invalid", fn, "JAR", "JAR не открывается", fn)
            complete = False
        except (ValueError, TypeError, AttributeError, KeyError, RuntimeError):
            # Unknown metadata is left to the real loader.
            complete = False
    for mid, entries in mods.items():
        owners = set(fn for fn, _ in entries)
        if len(owners) > 1:
            issue("duplicate", mid, mid, "one installed version", entries[0][0], ", ".join(sorted(owners)))
    system = {"minecraft": minecraft, loader: loader_version,
              "quilt_loader": loader_version, "quilt-loader": loader_version}
    for mid, dep, pred, kind, fn, matcher in rules:
        if dep in system:
            candidates = [(None, str(system[dep]))] if system[dep] else []
            if not candidates:
                continue
        elif dep in SYSTEM_IDS:
            continue
        else:
            candidates = mods.get(dep, [])
        if not candidates:
            if complete and kind == "depends":
                issue("missing", mid, dep, pred, fn)
            continue
        # A bundled alternative can satisfy a root mismatch. Do not infer it.
        if not complete and dep not in system:
            continue
        matches = [matcher(v, pred) if v else None for _, v in candidates]
        if kind == "depends" and all(x is False for x in matches):
            issue("version", mid, dep, pred, fn, candidates[0][1])
        elif kind != "depends" and all(x is True for x in matches):
            issue(kind, mid, dep, pred, fn, candidates[0][1])
    return issues

def conflict_disable_plans(mods_dir, files, loader, minecraft=None, loader_version=None, locked=(), limit=4):
    """Offer bounded, explicitly confirmed alternatives; never change files here."""
    from itertools import combinations
    files = sorted(set(files))
    locked = {str(f).casefold() for f in locked}
    def inspect(enabled):
        return [i for i in loader_preflight(mods_dir, enabled, loader, minecraft=minecraft,
                                            loader_version=loader_version) if i["kind"] != "conflicts"]
    issues = inspect(files)
    if not issues:
        return []
    candidates = set()
    ids = {}
    for fn in files:
        info = read_mod(os.path.join(mods_dir, fn))
        if info:
            for mid in [info["id"]] + info["provides"]:
                ids.setdefault(mid, set()).add(fn)
    for issue in issues:
        # Prefer adding genuinely missing dependencies through the existing repair path.
        if issue["kind"] not in ("duplicate", "version", "breaks", "invalid"):
            continue
        for key in ("file", "other_file"):
            fn = issue.get(key)
            if fn in files:
                candidates.add(fn)
        if issue["kind"] in ("duplicate", "breaks", "version"):
            candidates.update(ids.get(issue["target"], ()))
    candidates = sorted(f for f in candidates if f.casefold() not in locked and not os.path.lexists(os.path.join(mods_dir, f + ".disabled")))
    # Never explore an exponential number of large-pack combinations.
    if not candidates or len(candidates) > 10:
        return []
    plans = []
    checked = 0
    for n in range(1, min(3, len(candidates)) + 1):
        for group in combinations(candidates, n):
            checked += 1
            if checked > 48:
                return plans
            disabled = set(group)
            if not inspect([f for f in files if f not in disabled]):
                plans.append(list(group))
                if len(plans) >= limit:
                    return plans
        if plans:
            break
    return plans

