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

# Managed-pack upgrades: three-way comparison against a known pristine install.
# Never infer which files in an older untracked instance belong to a provider.
def pack_snapshot(root):
    result, folded = {}, set()
    root = os.path.abspath(root)
    if os.path.islink(root):
        raise C.LauncherError("Символическая ссылка в сборке.")
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            p = os.path.join(directory, name)
            st = os.lstat(p)
            import stat
            if os.path.islink(p) or getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
                raise C.LauncherError("Ссылки в сборке не поддерживаются при обновлении.")
        for name in files:
            p = os.path.join(directory, name)
            if not os.path.isfile(p):
                raise C.LauncherError("Необычный файл в сборке.")
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            safe_path(root, rel)
            if rel.casefold() in folded:
                raise C.LauncherError("Повторяющиеся пути в сборке.")
            folded.add(rel.casefold())
            if len(result) >= MAX_FILES:
                raise C.LauncherError("Слишком много файлов для безопасного обновления.")
            result[rel] = C.sha1_file(p)
    return result


def pack_upgrade_plan(baseline, current, incoming, locked=()):
    """Return changes only when the provider and the local user do not overlap."""
    if not isinstance(baseline, dict) or not all(isinstance(k, str) and isinstance(v, str) and re.fullmatch(r"[0-9a-f]{40}", v) for k, v in baseline.items()):
        raise C.LauncherError("Нет надёжного исходного манифеста сборки.")
    changes, collisions = {}, []
    locked = {str(n).casefold() for n in locked}
    for rel in sorted(set(baseline) | set(incoming)):
        old, now, new = baseline.get(rel), current.get(rel), incoming.get(rel)
        if old == new or now == new:
            continue
        parts = rel.casefold().split("/")
        protected = parts[0] in ("saves", "screenshots", "backups", "logs", "crash-reports") or parts[0] in ("options.txt", "servers.dat", "servers.dat_old")
        if protected:
            if now is None and old is None:
                # Never add provider worlds or player settings into a live instance.
                continue
            continue
        if parts[0] == "mods" and parts[-1] in locked:
            collisions.append(rel)
        elif now != old:
            collisions.append(rel)
        else:
            changes[rel] = new
    if collisions:
        raise C.LauncherError("Обновление пересекается с локальными изменениями или заблокированными модами: " + ", ".join(collisions[:8]) + ". Установи новую версию отдельной сборкой.")
    # On case-sensitive hosts also reject potential collisions on Windows/macOS.
    final = set(current)
    for rel, digest in changes.items():
        if digest is None:
            final.discard(rel)
        else:
            final.add(rel)
    if len({p.casefold() for p in final}) != len(final):
        raise C.LauncherError("Обновление создаёт конфликт имён файлов.")
    return changes


def prepare_pack_upgrade(I, name, staged, new_name, metadata, cancel=lambda: None):
    """Build a complete replacement away from the active instance; old data stays intact."""
    import shutil
    old_meta = next((m for m in I.list() if m["name"] == name), None)
    new_meta = next((m for m in staged.list() if m["name"] == new_name), None)
    if not old_meta or not new_meta:
        raise C.LauncherError("Сборка не найдена.")
    old_root, new_root = I.game_dir(name), staged.game_dir(new_name)
    baseline = old_meta.get("pack_manifest")
    current, incoming = pack_snapshot(old_root), pack_snapshot(new_root)
    changes = pack_upgrade_plan(baseline, current, incoming, old_meta.get("locked_mods") or [])
    cancel()
    candidate = os.path.join(staged.dir, ".replacement")
    # Refuse links anywhere in the instance, including metadata and backup folders.
    pack_snapshot(I.path(name))
    shutil.copytree(I.path(name), candidate)
    gd = os.path.join(candidate, "minecraft")
    for rel, digest in changes.items():
        cancel()
        dest = safe_path(gd, rel)
        if digest is None:
            os.remove(dest)
        else:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(safe_path(new_root, rel), dest)
    # Check definite loader errors before publication; do not remove any local mods.
    import mc_extras as X
    md = os.path.join(gd, "mods")
    mods = [f for f in os.listdir(md) if f.lower().endswith(".jar") and os.path.isfile(os.path.join(md, f))] if os.path.isdir(md) else []
    issues = X.loader_preflight(md, mods, new_meta["loader"], minecraft=new_meta["mc"], loader_version=new_meta.get("loader_version"))
    hard = [i for i in issues if i["kind"] != "conflicts"]
    if hard:
        raise C.LauncherError("Новая сборка имеет конфликты: " + "; ".join("%s → %s" % (i["mod"], i["target"]) for i in hard[:8]))
    def read_meta(root):
        try:
            with open(os.path.join(root, "mods-meta.json"), encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}
    mm = read_meta(candidate)
    nm = read_meta(staged.path(new_name))
    for rel in changes:
        if rel.startswith("mods/") and "/" not in rel[5:]:
            filename = rel[5:]
            mm.pop(filename, None)
            if filename in nm:
                mm[filename] = nm[filename]
    C._write_json_atomic(os.path.join(candidate, "mods-meta.json"), mm)
    old_meta.pop("name", None)
    old_meta.update(mc=new_meta["mc"], loader=new_meta["loader"], loader_version=new_meta.get("loader_version"),
                    pack_manifest=incoming, **metadata)
    C._write_json_atomic(os.path.join(candidate, "instance.json"), old_meta)
    cancel()
    return candidate

def external_client_pack(I, net, source, pid, title, log, version_id=None):
    """Install only supported, checksum-verified public client pack formats."""
    import hashlib
    import urllib.parse
    cancel = getattr(net, "check_cancel", lambda: None)
    def digest_file(url, checksum, algorithm, size=None):
        cancel()
        C.check_url(url)
        if not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-fA-F]{%d}" % (40 if algorithm == "sha1" else 32), checksum) or set(checksum) == {"0"}:
            raise C.LauncherError("Провайдер не предоставил контрольную сумму файла.")
        data = net.bytes(url)
        if not data or (size is not None and len(data) != int(size)) or hashlib.new(algorithm, data).hexdigest().lower() != checksum.lower():
            raise C.LauncherError("Контрольная сумма файла не совпала.")
        return data

    def get_manifest(url):
        cancel()
        C.check_url(url)
        value = net.json(url)
        if not isinstance(value, dict):
            raise C.LauncherError("Некорректный манифест каталога.")
        return value

    if source == "FTB":
        if not pid.isascii() or not pid.isdigit():
            raise C.LauncherError("Некорректный ID FTB.")
        base = "https://api.feed-the-beast.com/v1/modpacks/public/modpack/" + pid
        pack = get_manifest(base)
        versions = [v for v in pack.get("versions", []) if str(v.get("id", "")).isdigit() and not v.get("private")]
        if version_id:
            v = next((v for v in versions if str(v["id"]) == version_id), None)
        else:
            stable = [v for v in versions if str(v.get("type", "")).lower() == "release"]
            v = max(stable, key=lambda row: (int(row.get("updated") or 0), int(row["id"]))) if stable else None
        if not v:
            raise C.LauncherError("FTB: выбранная публичная версия недоступна.")
        manifest = get_manifest(base + "/" + str(v["id"]))
        targets = manifest.get("targets", [])
        mc = next((t.get("version") for t in targets if t.get("type") == "game" and t.get("name") == "minecraft"), None)
        loaders = [(t.get("name"), t.get("version")) for t in targets if t.get("type") == "modloader"]
        if len(loaders) > 1 or (loaders and loaders[0][0] not in C.LOADERS):
            raise C.LauncherError("FTB: нестандартный загрузчик.")
        loader, pin = loaders[0] if loaders else ("vanilla", None)
        rows = manifest.get("files")
        if not mc or not isinstance(rows, list) or not rows or len(rows) > MAX_FILES:
            raise C.LauncherError("FTB: неполный манифест.")
        name = I.create(str(pack.get("name") or title), mc, loader, loader_version=pin)
        gd = I.game_dir(name)
        jobs, metas = [], []
        for row in rows:
            if row.get("serveronly") or row.get("optional"):
                continue
            parent = str(row.get("path") or "").replace(chr(92), "/")
            if parent.startswith("./"):
                parent = parent[2:]
            if parent == ".":
                parent = ""
            fn = row.get("name")
            if not isinstance(fn, str) or "/" in fn or chr(92) in fn:
                raise C.LauncherError("FTB: неверное имя файла.")
            rel = (parent.rstrip("/") + "/" if parent else "") + fn
            dest = safe_path(gd, rel)
            url, sha, size = row.get("url"), row.get("sha1"), row.get("size")
            if not isinstance(url, str) or not url.startswith("https://"):
                raise C.LauncherError("FTB: файл недоступен через разрешённую ссылку: " + fn)
            jobs.append((dest, lambda u=url, h=sha, z=size: digest_file(u, h, "sha1", z)))
            if rel.startswith("mods/") and fn.lower().endswith(".jar"):
                metas.append({"filename": fn, "title": _title(fn), "src": ""})
        if not jobs:
            raise C.LauncherError("FTB: отсутствуют клиентские файлы.")
        errs = _fetch_many(net, jobs, log)
        if errs:
            raise C.LauncherError("FTB: " + "; ".join(errs[:4]))
        _record(I, name, metas)
        return name

    if source == "ATLauncher":
        if not re.fullmatch(r"[A-Za-z0-9_-]+", pid):
            raise C.LauncherError("Некорректный ID ATLauncher.")
        pack = get_manifest("https://api.atlauncher.com/v1/pack/" + pid).get("data", {})
        versions = pack.get("versions", [])
        if version_id:
            version = next((str(v.get("version")) for v in versions if str(v.get("version")) == version_id), "")
        else:
            version = next((str(v.get("version")) for v in versions if v.get("recommended") and v.get("version")), "")
        if not version or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,127}", version):
            raise C.LauncherError("ATLauncher: выбранная версия недоступна.")
        cdn = "https://download.nodecdn.net/containers/atl/"
        base = cdn + "packs/" + urllib.parse.quote(pid, safe="") + "/versions/" + urllib.parse.quote(version, safe="") + "/"
        manifest = get_manifest(base + "Configs.json")
        if manifest.get("libraries") or (manifest.get("mainClass") or {}).get("mainClass") or (manifest.get("extraArguments") or {}).get("arguments"):
            raise C.LauncherError("ATLauncher: сборка использует нестандартные компоненты.")
        mc = manifest.get("minecraft")
        ld = manifest.get("loader") or {}
        loader = str(ld.get("type") or "vanilla").lower()
        if loader not in C.LOADERS + ("vanilla",) or ld.get("choose"):
            raise C.LauncherError("ATLauncher: загрузчик не поддерживается.")
        pin = (ld.get("metadata") or {}).get("loader" if loader in ("fabric", "quilt") else "version")
        if loader != "vanilla" and not pin:
            raise C.LauncherError("ATLauncher: требуется точная версия загрузчика.")
        name = I.create(str(pack.get("name") or title), mc, loader, loader_version=pin)
        gd = I.game_dir(name)
        if not manifest.get("noConfigs"):
            cfg = manifest.get("configs") or {}
            data = digest_file(base + "Configs.zip", cfg.get("sha1"), "sha1", cfg.get("filesize"))
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                extract_dir(z, "", gd)
        jobs, metas = [], []
        for row in manifest.get("mods", []):
            if row.get("optional") and not row.get("recommended"):
                continue
            if row.get("client") is False:
                continue
            kind = row.get("type")
            directory = {"mods": "mods", "resourcepack": "resourcepacks", "shaderpack": "shaderpacks"}.get(kind)
            if not directory or row.get("library") or row.get("extractTo") or row.get("decompType"):
                raise C.LauncherError("ATLauncher: нестандартный тип файла: " + str(kind))
            fn = row.get("file")
            if not isinstance(fn, str) or "/" in fn or chr(92) in fn:
                raise C.LauncherError("ATLauncher: неверное имя файла.")
            u = row.get("url")
            mode = row.get("download")
            if mode == "server" and isinstance(u, str) and not u.startswith(("https:", "http:", "//")):
                u = cdn + u.lstrip("/")
            elif mode != "direct":
                raise C.LauncherError("ATLauncher: файл требует ручной загрузки.")
            if not isinstance(u, str) or not u.startswith("https://"):
                raise C.LauncherError("ATLauncher: небезопасная ссылка.")
            h = row.get("md5")
            dest = safe_path(gd, directory + "/" + fn)
            if os.path.exists(dest):
                raise C.LauncherError("ATLauncher: файлы сборки пересекаются.")
            jobs.append((dest, lambda url=u, checksum=h: digest_file(url, checksum, "md5")))
            if kind == "mods":
                metas.append({"filename": fn, "title": row.get("name") or _title(fn), "src": ""})
        errs = _fetch_many(net, jobs, log)
        if errs:
            raise C.LauncherError("ATLauncher: " + "; ".join(errs[:4]))
        _record(I, name, metas)
        return name

    if source == "Technic":
        if not re.fullmatch(r"[A-Za-z0-9_-]+", pid):
            raise C.LauncherError("Некорректный ID Technic.")
        pack = get_manifest("https://api.technicpack.net/modpack/" + pid + "?build=multimc")
        solder = pack.get("solder")
        if not isinstance(solder, str) or not solder.startswith("https://"):
            raise C.LauncherError("Technic: поддерживаются только Solder-сборки с проверяемыми архивами. Остальные импортируй вручную.")
        base = solder.rstrip("/") + "/modpack/" + pid
        info = get_manifest(base)
        version = version_id or str(info.get("recommended") or "")
        if not version or version not in info.get("builds", []):
            raise C.LauncherError("Technic: нет рекомендованной версии.")
        manifest = get_manifest(base + "/" + urllib.parse.quote(version, safe=""))
        mc = manifest.get("minecraft")
        rows = manifest.get("mods")
        if not mc or not isinstance(rows, list) or not rows or len(rows) > MAX_FILES:
            raise C.LauncherError("Technic: неполный манифест.")
        # Process archives in staging, never execute legacy/custom pack code.
        name = I.create(str(pack.get("displayName") or title), mc, "vanilla")
        gd = I.game_dir(name)
        seen = set()
        total_size = 0
        for row in rows:
            data = digest_file(row.get("url"), row.get("md5"), "md5")
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for member in z.infolist():
                    if member.is_dir():
                        continue
                    total_size += member.file_size
                    if total_size > MAX_UNPACKED or len(seen) >= MAX_FILES:
                        raise C.LauncherError("Technic: сборка слишком большая.")
                    key = member.filename.replace(chr(92), "/").casefold()
                    if key in seen:
                        raise C.LauncherError("Technic: конфликт файлов в архивах.")
                    seen.add(key)
                extract_dir(z, "", gd)
        profile = os.path.join(gd, "bin", "version.json")
        if not os.path.isfile(profile):
            raise C.LauncherError("Technic: нет поддерживаемого профиля загрузчика. Импортируй сборку через Prism.")
        if os.path.exists(os.path.join(gd, "bin", "modpack.jar")):
            raise C.LauncherError("Technic: старые изменённые игровые JAR не поддерживаются.")
        with open(profile, encoding="utf-8") as f:
            if os.path.getsize(profile) > 1024 * 1024:
                raise C.LauncherError("Technic: слишком большой профиль.")
            ver = json.load(f)
        if ver.get("inheritsFrom") != mc:
            raise C.LauncherError("Technic: версия профиля не совпадает.")
        loaders = set()
        prefixes = {"net.minecraftforge:forge:": "forge", "net.fabricmc:fabric-loader:": "fabric",
                    "org.quiltmc:quilt-loader:": "quilt", "net.neoforged:neoforge:": "neoforge"}
        for lib in ver.get("libraries", []):
            coordinate = str(lib.get("name", ""))
            for prefix, loader in prefixes.items():
                if coordinate.startswith(prefix):
                    pin = coordinate[len(prefix):]
                    if loader == "forge" and pin.startswith(mc + "-"):
                        pin = pin[len(mc) + 1:]
                    loaders.add((loader, pin))
        if len(loaders) != 1:
            raise C.LauncherError("Technic: нестандартный профиль загрузчика.")
        loader, pin = next(iter(loaders))
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,127}", pin):
            raise C.LauncherError("Technic: неверная версия загрузчика.")
        I.update(name, loader=loader, loader_version=pin)
        return name

    raise C.LauncherError("Неизвестный каталог.")

def external_pack_versions(net, source, pid):
    """List public versions without downloading files; exact ID is checked again at install."""
    def row(vid, label, kind, mc=""):
        return {"id": str(vid), "name": str(label or vid), "type": str(kind or "unknown"), "mc": str(mc or ""), "date": ""}
    if source == "FTB":
        if not pid.isdigit():
            raise C.LauncherError("Некорректный ID FTB.")
        pack = net.json("https://api.feed-the-beast.com/v1/modpacks/public/modpack/" + pid)
        versions = [v for v in pack.get("versions", []) if not v.get("private") and str(v.get("id", "")).isdigit()]
        versions.sort(key=lambda v: (str(v.get("type", "")).lower() == "release", int(v.get("updated") or 0)), reverse=True)
        return [row(v["id"], v.get("name"), v.get("type")) for v in versions][:200]
    if source == "ATLauncher":
        pack = net.json("https://api.atlauncher.com/v1/pack/" + pid).get("data", {})
        versions = [v for v in pack.get("versions", []) if isinstance(v.get("version"), str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,127}", v["version"])]
        versions.sort(key=lambda v: bool(v.get("recommended")), reverse=True)
        return [row(v["version"], v["version"], "recommended" if v.get("recommended") else "other", v.get("minecraft")) for v in versions][:200]
    if source == "Technic":
        pack = net.json("https://api.technicpack.net/modpack/" + pid + "?build=multimc")
        solder = pack.get("solder")
        if not isinstance(solder, str) or not solder.startswith("https://"):
            raise C.LauncherError("Technic: поддерживаются только проверяемые Solder-сборки.")
        C.check_url(solder)
        info = net.json(solder.rstrip("/") + "/modpack/" + pid)
        builds = [v for v in info.get("builds", []) if isinstance(v, str) and 0 < len(v) <= 128 and not any(c in v for c in "/\\")]
        recommended = info.get("recommended")
        builds.sort(key=lambda v: v == recommended, reverse=True)
        return [row(v, v, "recommended" if v == recommended else "other", pack.get("minecraft")) for v in builds][:200]
    raise C.LauncherError("Неизвестный каталог.")


def import_prism_folder(path, I, net, log):
    """Import a local Prism/MultiMC instance; copy game data, never account files or launch hooks."""
    root = os.path.abspath(path)
    if os.path.islink(root) or not os.path.isdir(root):
        raise C.LauncherError("Выбери обычную папку экземпляра.")
    manifest = os.path.join(root, "mmc-pack.json")
    if not os.path.isfile(manifest) or os.path.islink(manifest) or os.path.getsize(manifest) > 1024 * 1024:
        raise C.LauncherError("Не найден корректный mmc-pack.json.")
    with open(manifest, encoding="utf-8-sig") as fh:
        data = json.load(fh)
    mc, loader, pin = None, "vanilla", None
    reverse = {v: k for k, v in P.LOADER_UID.items()}
    seen = set()
    for component in data.get("components", []):
        uid, version = component.get("uid"), component.get("version")
        if uid in seen:
            raise C.LauncherError("Повторяющийся компонент экземпляра.")
        seen.add(uid)
        if uid == "net.minecraft":
            mc = version
        elif uid in reverse:
            if loader != "vanilla":
                raise C.LauncherError("Несколько загрузчиков в экземпляре.")
            loader, pin = reverse[uid], version
        elif uid not in ("org.lwjgl", "org.lwjgl3", "net.fabricmc.intermediary", "org.quiltmc.hashed"):
            raise C.LauncherError("Неподдерживаемый компонент: " + str(uid))
    if not mc or (loader != "vanilla" and not pin):
        raise C.LauncherError("Не указана версия игры или загрузчика.")
    source = next((os.path.join(root, part) for part in (".minecraft", "minecraft") if os.path.isdir(os.path.join(root, part))), None)
    if not source:
        raise C.LauncherError("Не найдена игровая папка экземпляра.")
    name = I.create(os.path.basename(root), mc, loader, loader_version=pin)
    target = I.game_dir(name)
    cancel = getattr(net, "check_cancel", lambda: None)
    # Import only game data, omit caches, logs and launcher-specific credentials.
    allowed_dirs = set(EXPORT_DIRS) | {"saves", "screenshots", "defaultconfigs", "datapacks"}
    allowed_files = set(EXPORT_FILES)
    total, count, folded = 0, 0, set()
    import stat
    def ordinary(p):
        st = os.lstat(p)
        if os.path.islink(p) or getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            raise C.LauncherError("Ссылки в импортируемой папке не поддерживаются.")
        return st
    ordinary(root)
    ordinary(source)
    for directory, dirs, files in os.walk(source, followlinks=False):
        if directory == source:
            dirs[:] = [d for d in dirs if d in allowed_dirs]
            files = [fn for fn in files if fn in allowed_files]
        for fn in dirs + files:
            ordinary(os.path.join(directory, fn))
        for fn in files:
            cancel()
            src = os.path.join(directory, fn)
            st = ordinary(src)
            if not stat.S_ISREG(st.st_mode):
                raise C.LauncherError("Необычный файл в экземпляре.")
            rel = os.path.relpath(src, source).replace(os.sep, "/")
            if rel.casefold() in folded:
                raise C.LauncherError("Повторяющийся путь в экземпляре.")
            folded.add(rel.casefold())
            total += st.st_size
            count += 1
            if total > MAX_UNPACKED or count > MAX_FILES:
                raise C.LauncherError("Импортируемая папка слишком большая.")
            dst = safe_path(target, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(src, "rb") as inp, open(dst, "xb") as out:
                while True:
                    cancel()
                    chunk = inp.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
    _record(I, name, [{"filename": fn, "title": _title(fn), "src": ""} for fn in I.mods(name)])
    log("Импортировано файлов: %d. Исходный экземпляр не изменён." % count)
    return name

