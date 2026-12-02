# -*- coding: utf-8 -*-
"""Импорт и экспорт сборок: Modrinth (.mrpack), CurseForge (.zip), Prism/MultiMC (.zip)."""
import io
import json
import os
import re
import time
import zipfile
import shutil
import threading
import tempfile
from concurrent.futures import ThreadPoolExecutor

import mc_core as C
import zeksi_modpack as P
import zeksi_launcher as ZL

EXPORT_DIRS = ("mods", "config", "defaultconfigs", "resourcepacks", "shaderpacks", "kubejs", "scripts")
EXPORT_FILES = ("options.txt", "servers.dat", "optionsshaders.txt")
DEP_KEY = {"fabric": "fabric-loader", "quilt": "quilt-loader", "forge": "forge", "neoforge": "neoforge"}


def safe_path(base, rel):
    # Apply Windows restrictions on every platform so imported packs remain portable.
    if not isinstance(rel, str):
        raise C.LauncherError("В файле сборки опасный путь.")
    rel = rel.replace(chr(92), "/")
    parts = rel.split("/")
    reserved = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
    if any(not part or part in (".", "..") or part.endswith((".", " ")) or
           any(ord(ch) < 32 or ch in ':*?"<>|' for ch in part) or
           part.split(".", 1)[0].upper() in reserved for part in parts):
        raise C.LauncherError("В файле сборки опасный путь: %s. Такую сборку открывать не буду." % rel)
    base = os.path.realpath(base)
    dest = os.path.realpath(os.path.join(base, *parts))
    try:
        if os.path.commonpath([base, dest]) == base and dest != base:
            return dest
    except ValueError:
        pass
    raise C.LauncherError("В файле сборки опасный путь: %s" % rel)


MAX_UNPACKED = 6 * 1024 ** 3
MAX_FILES = 30000


def extract_dir(z, prefix, dest, skip_ext=()):
    n = 0
    infos = z.infolist()
    if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_UNPACKED:
        raise C.LauncherError("Архив слишком большой после распаковки (похож на «бомбу»). Не распаковываю.")
    left = MAX_UNPACKED
    for info in infos:
        name = info.filename
        if not name.startswith(prefix) or name.endswith("/"):
            continue
        rel = name[len(prefix):]
        if not rel or rel.lower().endswith(tuple(skip_ext)):
            continue
        out = safe_path(dest, rel)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with z.open(info) as s, open(out, "wb") as d:
            while True:
                chunk = s.read(1024 * 1024)
                if not chunk:
                    break
                left -= len(chunk)
                if left < 0:
                    raise C.LauncherError("Архив слишком большой после распаковки. Не распаковываю.")
                d.write(chunk)
        n += 1
    return n


def detect(z):
    names = z.namelist()
    if "modrinth.index.json" in names:
        return "mrpack"
    if "manifest.json" in names:
        try:
            if "minecraft" in json.loads(z.read("manifest.json").decode("utf-8-sig")):
                return "curseforge"
        except ValueError:
            pass
    if any(n.endswith("mmc-pack.json") or n.endswith("instance.cfg") for n in names):
        return "prism"
    return ""


def _record(I, name, mods):
    ZL.record_meta(I, name, mods)


def _fetch_many(net, jobs, log, workers=8):
    """jobs: [(path, loader_fn)] -> ничего не возвращает, пишет файлы. Ошибки собираются."""
    errs = []
    done = [0]
    lock = threading.Lock()
    destinations = [os.path.normcase(os.path.abspath(p)).casefold() for p, _ in jobs]
    if len(destinations) != len(set(destinations)):
        raise C.LauncherError("В сборке повторяются пути файлов.")

    def one(j):
        path, fn = j
        try:
            data = fn()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".pack-", suffix=".part", dir=os.path.dirname(path))
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                os.replace(tmp, path)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
        except Exception as e:  # noqa
            errs.append("%s: %s" % (os.path.basename(path), e))
        with lock:
            done[0] += 1
            if done[0] % 10 == 0 or done[0] == len(jobs):
                log("Скачано файлов: %d из %d" % (done[0], len(jobs)))
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, jobs))
    return errs


def import_pack(path, I, net, log):
    """Создаёт сборку из файла. Возвращает имя новой сборки."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, IOError):
        raise C.LauncherError("Этот файл не похож на сборку (не открывается как архив).")
    with z:
        kind = detect(z)
        if not kind:
            raise C.LauncherError("Не узнаю формат. Подойдут .mrpack (Modrinth), .zip из CurseForge и .zip из Prism или MultiMC.")
        log("Формат: " + {"mrpack": "Modrinth (.mrpack)", "curseforge": "CurseForge", "prism": "Prism / MultiMC"}[kind])
        return {"mrpack": _imp_mr, "curseforge": _imp_cf, "prism": _imp_prism}[kind](z, I, net, log, path)


def _title(fn):
    return re.sub(r"[-_ ]?[\d.]+.*$", "", os.path.splitext(fn)[0]) or os.path.splitext(fn)[0]


def _imp_mr(z, I, net, log, path):
    idx = json.loads(z.read("modrinth.index.json").decode("utf-8-sig"))
    dep = idx.get("dependencies", {})
    mc = dep.get("minecraft")
    if not mc:
        raise C.LauncherError("В сборке не указана версия Minecraft.")
    loader = next((k for k, v in DEP_KEY.items() if v in dep), "vanilla")
    pin = dep.get(DEP_KEY.get(loader, ""))
    name = I.create(idx.get("name") or os.path.splitext(os.path.basename(path))[0], mc, loader, loader_version=pin if pin and pin != "*" else None)
    gd = I.game_dir(name)
    log("Создана сборка «%s» (%s, %s)" % (name, mc, loader))
    jobs, metas = [], []
    for f in idx.get("files", []):
        if (f.get("env") or {}).get("client") == "unsupported":
            continue
        dest = safe_path(gd, f["path"])
        urls = f.get("downloads") or []
        if not urls:
            if (f.get("env") or {}).get("client") == "optional":
                continue
            raise C.LauncherError("В сборке нет ссылки на обязательный файл: " + f["path"])
        h = f.get("hashes") or {}
        chk = {"filename": os.path.basename(dest), "sha1": h.get("sha1"), "sha512": h.get("sha512"), "size": f.get("fileSize")}

        def fn(urls=urls, chk=chk):
            last = None
            for u in urls:
                try:
                    data = net.bytes(u)
                    ok, why = P.check_bytes(data, chk)
                    if ok:
                        return data
                    last = why
                except Exception as e:  # noqa
                    last = e
            raise C.LauncherError(str(last))
        jobs.append((dest, fn))
        m = re.search(r"cdn\.modrinth\.com/data/([A-Za-z0-9]+)/", urls[0])
        if dest.replace("\\", "/").split("/")[-2:-1] == ["mods"] and m:
            metas.append({"filename": os.path.basename(dest), "title": _title(os.path.basename(dest)), "src": "Modrinth", "pid": m.group(1)})
    errs = _fetch_many(net, jobs, log)
    for pre in ("overrides/", "client-overrides/"):
        extract_dir(z, pre, gd)
    if metas:
        _record(I, name, metas)
    if errs:
        raise C.LauncherError("Сборка «%s» не создана: не скачались файлы (%s). Проверь интернет и попробуй ещё раз." % (name, "; ".join(errs[:4])))
    return name


def _imp_cf(z, I, net, log, path):
    mf = json.loads(z.read("manifest.json").decode("utf-8-sig"))
    mcd = mf["minecraft"]
    mc = mcd.get("version")
    loader, pin = "vanilla", None
    for ml in sorted(mcd.get("modLoaders", []), key=lambda item: not item.get("primary")):
        lid = ml.get("id", "")
        for k in ("neoforge", "forge", "fabric", "quilt"):
            if lid.startswith(k + "-"):
                loader, pin = k, lid[len(k) + 1:]
                break
        if loader != "vanilla":
            break
    name = I.create(mf.get("name") or os.path.splitext(os.path.basename(path))[0], mc, loader, loader_version=pin)
    gd = I.game_dir(name)
    log("Создана сборка «%s» (%s, %s)" % (name, mc, loader))
    files = [f for f in mf.get("files", []) if f.get("required", True)]
    if files and not getattr(net, "cf_key", ""):
        raise C.LauncherError("Для сборок CurseForge нужен ключ CurseForge: впиши его в настройках (раздел «Сервисы»). Сборка «%s» создана без модов." % name)
    jobs, metas, manual = [], [], []
    for f in files:
        pid, fid = f["projectID"], f["fileID"]
        try:
            d = net.cf("/mods/%s/files/%s" % (pid, fid))["data"]
        except Exception as e:  # noqa
            manual.append("%s/%s (%s)" % (pid, fid, e))
            continue
        url = d.get("downloadUrl")
        fn_ = d.get("fileName") or "%s-%s.jar" % (pid, fid)
        if not url:
            manual.append(fn_)
            continue
        h = {x.get("algo"): x.get("value") for x in d.get("hashes", [])}
        chk = {"filename": fn_, "sha1": h.get(1), "size": d.get("fileLength")}

        def fn(url=url, chk=chk):
            data = net.bytes(url)
            ok, why = P.check_bytes(data, chk)
            if not ok:
                raise C.LauncherError(why)
            return data
        if fn_ != os.path.basename(fn_) or "/" in fn_ or chr(92) in fn_:
            raise C.LauncherError("В CurseForge получено опасное имя файла.")
        jobs.append((safe_path(os.path.join(gd, "mods"), fn_), fn))
        metas.append({"filename": fn_, "title": _title(fn_), "src": "CurseForge", "pid": str(pid), "version_id": str(fid)})
    errs = _fetch_many(net, jobs, log)
    extract_dir(z, (mf.get("overrides") or "overrides").rstrip("/") + "/", gd)
    bad = {e.split(":")[0] for e in errs}
    _record(I, name, [m for m in metas if m["filename"] not in bad])
    probs = errs + ["вручную: " + x for x in manual]
    if probs:
        raise C.LauncherError("Сборка «%s» создана, но не всё скачалось: %s" % (name, "; ".join(probs[:4])))
    return name


def _imp_prism(z, I, net, log, path):
    names = z.namelist()
    mk = next((n for n in names if n.endswith("mmc-pack.json")), None)
    cfgp = next((n for n in names if n.endswith("instance.cfg")), None)
    root = (mk or cfgp)
    root = root[:root.rfind("/") + 1] if "/" in root else ""
    mc, loader, pin = None, "vanilla", None
    if mk:
        pack = json.loads(z.read(mk).decode("utf-8-sig"))
        rev = {v: k for k, v in P.LOADER_UID.items()}
        for c in pack.get("components", []):
            if c.get("uid") == "net.minecraft":
                mc = c.get("version")
            elif c.get("uid") in rev:
                loader = rev[c["uid"]]
                pin = c.get("version")
    nm = ""
    if cfgp:
        m = re.search(r"^name=(.*)$", z.read(cfgp).decode("utf-8-sig", "replace"), re.M)
        nm = m.group(1).strip() if m else ""
    if not mc:
        raise C.LauncherError("В экземпляре Prism не найдена версия Minecraft.")
    name = I.create(nm or os.path.splitext(os.path.basename(path))[0], mc, loader, loader_version=pin)
    gd = I.game_dir(name)
    n = 0
    for sub in (".minecraft/", "minecraft/"):
        if any(x.startswith(root + sub) for x in names):
            n = extract_dir(z, root + sub, gd)
            break
    log("Создана сборка «%s» (%s, %s), файлов: %d" % (name, mc, loader, n))
    mods = os.path.join(gd, "mods")
    if os.path.isdir(mods):
        _record(I, name, [{"filename": f, "title": _title(f), "src": ""} for f in sorted(os.listdir(mods)) if f.lower().endswith(".jar")])
    return name


def export_pack(I, L, name, out_path, log, with_worlds=False):
    """Одним файлом .mrpack: подойдёт Modrinth App, Prism и этому лаунчеру у друга."""
    meta = next((i for i in I.list() if i["name"] == name), None)
    if not meta:
        raise C.LauncherError("Нет такой сборки.")
    dep = {"minecraft": meta["mc"]}
    loader = meta["loader"]
    if loader != "vanilla" and meta.get("loader_version"):
        dep[DEP_KEY[loader]] = meta["loader_version"]
    elif loader != "vanilla":
        try:
            if loader in ("forge", "neoforge"):
                dep[DEP_KEY[loader]] = L.loader_version(meta["mc"], loader)
            else:
                pid, _ = L.loader_profile(meta["mc"], loader)
                dep[DEP_KEY[loader]] = pid.replace(loader + "-loader-", "", 1).rsplit("-" + meta["mc"], 1)[0]
        except Exception as e:  # noqa
            log("Не узнал версию загрузчика (%s), укажу без неё" % e)
            dep[DEP_KEY[loader]] = "*"
    idx = {"formatVersion": 1, "game": "minecraft", "versionId": time.strftime("%Y.%m.%d"), "name": name, "files": [], "dependencies": dep}
    gd = I.game_dir(name)
    n = 0
    dirs = list(EXPORT_DIRS) + (["saves"] if with_worlds else [])
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("modrinth.index.json", json.dumps(idx, ensure_ascii=False, indent=1))
        for d in dirs:
            base = os.path.join(gd, d)
            for dp, _, fs in os.walk(base):
                for f in fs:
                    full = os.path.join(dp, f)
                    z.write(full, "overrides/" + os.path.relpath(full, gd).replace(os.sep, "/"))
                    n += 1
        for f in EXPORT_FILES:
            if os.path.isfile(os.path.join(gd, f)):
                z.write(os.path.join(gd, f), "overrides/" + f)
                n += 1
    log("Сборка упакована: %d файлов" % n)
    return out_path
