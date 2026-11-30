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
