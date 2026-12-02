# -*- coding: utf-8 -*-
"""Zeksi Launcher: движок приложения. Запускает локальный сервер (только для этого компьютера) и открывает окно
с красивым интерфейсом из папки launcher-ui. Окно: Edge/Chrome в режиме приложения, если их нет, обычный браузер."""
import mc_extras as X
import mc_packs as K
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = getattr(sys, "_MEIPASS", HERE)
sys.path.insert(0, HERE)
import mc_core as C
import zeksi_launcher as ZL
import zeksi_modpack as P

if sys.stdout is None:                      # exe без консоли
    sys.stdout = sys.stderr = open(os.devnull, "w")


class App:
    def __init__(self, root=None, net_factory=None, launcher_fetch=None, popen=None):
        self.root = root or C.default_root()
        os.makedirs(self.root, exist_ok=True)
        self.cfg_path = os.path.join(self.root, "settings.json")
        if not root and not C.is_prerelease() and not os.path.isfile(self.cfg_path):
            self.cfg = P.load_cfg()
            if self.cfg:
                P.save_cfg(self.cfg, self.cfg_path)
        else:
            self.cfg = P.load_cfg(self.cfg_path)
        self.lock = threading.RLock()
        self.seq = 0
        self.rev = 0
        self.lines = []
        self.prog = {"done": 0, "total": 0, "label": ""}
        self.busy = ""
        self._job_seq = 0
        self._pending = []
        self._active = {}
        self._history = []
        self._job_local = threading.local()
        self.games = {}          # имя сборки -> процесс
        self.crash = {}          # имя сборки -> разбор последнего вылета
        self.stopped = set()
        self.gamelog = {}
        self.cf_cache = {}
        self.updates = {}
        self.incompat = {}
        self.versions = None
        self.popen = popen
        self.net_factory = net_factory or self._job_net
        self.L = C.Launcher(root=self.root, fetch=launcher_fetch, log=self.log, progress=self.progress)
        self.I = C.Instances(self.L.inst_dir)
        self.A = C.Accounts(self.root)
        self.last_ping = 0.0
        self.had_ping = False
        self.ms_wait = None

    def _job_net(self):
        task_id = getattr(self._job_local, "id", None)
        with self.lock:
            task = self._active.get(task_id)
            event = task["cancel_event"] if task and task["cancellable"] else None
        def check():
            if event is not None and event.is_set():
                raise C.DownloadCancelled("Загрузка отменена.")
        return P.Net(self.cfg.get("cf_key", ""), cancel=check)

    # ---- события для окна
    def _redact_task_text(self, text):
        text = str(text)
        cfg = self.cfg
        secrets = [cfg.get("ai_key"), cfg.get("cf_key")]
        for account in getattr(getattr(self, "A", None), "list", []):
            if account.get("type") == "microsoft":
                secrets.extend((account.get("token"), account.get("refresh")))
        for secret in secrets:
            if secret and len(str(secret)) >= 8:
                text = text.replace(str(secret), "[REDACTED]")
        return text

    def log(self, text, kind="info"):
        text = self._redact_task_text(text)
        with self.lock:
            self.seq += 1
            self.lines.append({"id": self.seq, "t": time.strftime("%H:%M:%S"), "text": str(text), "kind": kind})
            del self.lines[:-400]

    def progress(self, done, total, label):
        with self.lock:
            self.prog = {"done": done, "total": total, "label": label}
            item = self._active.get(getattr(self._job_local, "id", None))
            if item:
                item["progress"] = dict(self.prog)

    def touch(self):
        with self.lock:
            self.rev += 1

    def events(self, since):
        with self.lock:
            return {"lines": [l for l in self.lines if l["id"] > since], "seq": self.seq, "rev": self.rev, "prog": self.prog,
                    "busy": self.busy, "running": [n for n, p in list(self.games.items()) if p.poll() is None],
                    "tasks": [self._task_view(t) for t in list(self._active.values()) + self._pending + self._history]}

    # ---- задачи
    @staticmethod
    def _task_view(t):
        return {k: t[k] for k in ("id", "label", "status", "progress", "error", "cancellable")}

    def job(self, label, fn, ok_text=None, independent=False, cancellable=False):
        """Independent staging imports can overlap; shared-engine jobs are exclusive."""
        with self.lock:
            self._job_seq += 1
            task = {"id": self._job_seq, "label": label, "fn": fn, "ok": ok_text,
                    "independent": independent, "status": "queued",
                    "cancellable": cancellable, "cancel_event": threading.Event(),
                    "progress": {"done": 0, "total": 0, "label": label}, "error": ""}
            self._pending.append(task)
            self._dispatch_jobs()
            return {"ok": True, "task_id": task["id"]}

    def _dispatch_jobs(self):
        # Called under self.lock. Respect FIFO, including an exclusive job at the front.
        while self._pending:
            task = self._pending[0]
            if self._active and (not task["independent"] or
                                 any(not t["independent"] for t in self._active.values()) or
                                 len(self._active) >= 3):
                break
            self._pending.pop(0)
            task["status"] = "running"
            self._active[task["id"]] = task
            threading.Thread(target=self._run_job, args=(task,), daemon=True).start()
        if self._active:
            first = next(iter(self._active.values()))
            self.busy = first["label"]
            self.prog = dict(first["progress"])
        elif self._pending:
            self.busy = self._pending[0]["label"]
        else:
            self.busy = ""
            self.prog = {"done": 0, "total": 0, "label": ""}

    def _run_job(self, task):
        self._job_local.id = task["id"]
        if not task["independent"] and task["cancellable"]:
            self.L.cancel_event = task["cancel_event"]
        try:
            result = task["fn"]()
            if task["ok"]:
                msg = task["ok"](result) if callable(task["ok"]) else task["ok"]
                if msg:
                    self.log(msg, "ok")
            task["status"] = "done"
        except C.DownloadCancelled as e:
            task["status"], task["error"] = "cancelled", self._redact_task_text(e)
            self.log(str(e))
        except Exception as e:
            if task["cancel_event"].is_set():
                task["status"], task["error"] = "cancelled", "Загрузка отменена."
                self.log(task["error"])
            else:
                task["status"], task["error"] = "failed", self._redact_task_text(e)
                self.log(task["error"], "err")
        finally:
            if not task["independent"]:
                self.L.cancel_event = None
            with self.lock:
                self._active.pop(task["id"], None)
                self._history.insert(0, self._task_view(task))
                del self._history[25:]
                self.rev += 1
                self._dispatch_jobs()

    def cancel_queued(self, task_id):
        with self.lock:
            for task in self._pending:
                if task["id"] == task_id:
                    self._pending.remove(task)
                    task["status"] = "cancelled"
                    self._history.insert(0, self._task_view(task))
                    del self._history[25:]
                    self._dispatch_jobs()
                    return {"ok": True}
            active = self._active.get(task_id)
            if active and active["cancellable"]:
                active["cancel_event"].set()
                active["status"] = "cancelling"
                return {"ok": True}
        raise C.LauncherError("Задача уже запущена или завершена.")

    def _ensure_mutable(self, name):
        if self.running(name):
            raise C.LauncherError("Сначала закрой игру.")
        with self.lock:
            own = getattr(self._job_local, "id", None)
            if any(not t["independent"] and t["id"] != own for t in self._active.values()):
                raise C.LauncherError("Другая задача меняет файлы. Дождись её завершения.")

    def _staged_import(self, path, net, metadata=None, replace_name=None):
        """Install away from the visible instance directory; publish complete packs only."""
        import tempfile
        os.makedirs(self.I.dir, exist_ok=True)
        task_id = getattr(self._job_local, "id", None)
        def progress_log(msg):
            self.log(msg)
            m = __import__("re").search(r"Скачано файлов: (\d+) из (\d+)", str(msg))
            if m:
                with self.lock:
                    task = self._active.get(task_id)
                    if task:
                        task["progress"] = {"done": int(m.group(1)), "total": int(m.group(2)), "label": "Файлы сборки"}
                        if task_id == next(iter(self._active), None):
                            self.prog = dict(task["progress"])
        with tempfile.TemporaryDirectory(prefix=".zexora-stage-", dir=self.I.dir) as temp:
            staged = C.Instances(temp)
            name = path(staged, net, progress_log) if callable(path) else K.import_pack(path, staged, net, progress_log)
            if metadata:
                staged.update(name, pack_manifest=K.pack_snapshot(staged.game_dir(name)), **metadata)
            if replace_name:
                self._ensure_mutable(replace_name)
                candidate = K.prepare_pack_upgrade(self.I, replace_name, staged, name, metadata,
                                                   getattr(net, "check_cancel", lambda: None))
            with self.lock:
                task = self._active.get(task_id)
                if task and task["cancel_event"].is_set():
                    raise C.DownloadCancelled("Импорт отменён.")
                if task:
                    task["cancellable"] = False
                if replace_name:
                    self._ensure_mutable(replace_name)
                    original = self.I.path(replace_name)
                    base = replace_name + " (backup)"
                    backup, n = base, 2
                    while os.path.exists(self.I.path(backup)):
                        backup = "%s (%d)" % (base, n)
                        n += 1
                    os.rename(original, self.I.path(backup))
                    try:
                        os.rename(candidate, original)
                    except OSError:
                        os.rename(self.I.path(backup), original)
                        raise
                    self.updates.pop(replace_name, None)
                    self.incompat.pop(replace_name, None)
                    self.log("Предыдущая сборка сохранена отдельно: " + backup)
                    return replace_name
                base, dest, n = name, name, 2
                while os.path.exists(self.I.path(dest)):
                    dest = "%s (%d)" % (base, n)
                    n += 1
                os.rename(staged.path(name), self.I.path(dest))
            return dest

    # ---- состояние
    def meta(self, name):
        m = next((i for i in self.I.list() if i["name"] == name), None)
        if not m:
            raise C.LauncherError("Такой сборки нет.")
        return m

    def state(self):
        insts = []
        for i in self.I.list():
            insts.append({"name": i["name"], "mc": i["mc"], "loader": i["loader"], "mem": i.get("mem", 4096), "jvm_args": i.get("jvm_args", ""), "mods": len(self.I.mods(i["name"])),
                          "group": i.get("group", ""), "icon_path": self.instance_icon(i["name"]),
                          "last": i.get("last_played", 0), "played": int(i.get("played", 0)), "created": i.get("created", 0), "running": self.running(i["name"])})
        s = self.A.data.get("selected", 0)
        accs = [{"i": n, "name": a["name"], "type": a["type"], "selected": n == s} for n, a in enumerate(self.A.list)]
        c = self.cfg
        return {"instances": insts, "accounts": accs, "settings": {"mem": c.get("mem", 4096), "has_cf": bool(c.get("cf_key")), "has_ai": bool(c.get("ai_key")),
                "ai_model": c.get("ai_model", "openai/gpt-4o-mini"), "ms_client_id": c.get("ms_client_id", ""),
                "lang": c.get("lang", ""), "theme": c.get("theme", "dark"), "layout": c.get("layout", "showcase"), "java_path": c.get("java_path", ""), "jvm_args": c.get("jvm_args", ""),
                "win_w": c.get("win_w", 854), "win_h": c.get("win_h", 480), "fullscreen": bool(c.get("fullscreen")),
                "workers": c.get("workers", 12), "hide_on_play": bool(c.get("hide_on_play")), "show_console": bool(c.get("show_console", True)), "update_check": bool(c.get("update_check", True)), "discord_presence": bool(c.get("discord_presence", False)), "animated_background": bool(c.get("animated_background", True))},
                "root": self.root, "sizes": [{"label": a, "value": b} for a, b in P.SIZES],
                "genres": [{"label": a, "key": b} for a, b in P.GENRE_LABELS if b]}

    def running(self, name):
        p = self.games.get(name)
        return bool(p and p.poll() is None)

    def release_versions(self):
        if self.versions is None:
            self.versions = self.L.release_versions()
        return self.versions

    def instance(self, name):
        m = self.meta(name)
        try:
            with open(os.path.join(self.I.path(name), "mods-meta.json"), encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            meta = {}
        mods = []
        md = self.I.mods_dir(name)
        graph = X.mod_graph(md, self.I.mods(name))
        allf = sorted(f for f in os.listdir(md) if f.lower().endswith((".jar", ".jar.disabled"))) if os.path.isdir(md) else []
        for fn in allf:
            off = fn.lower().endswith(".disabled")
            base = fn[:-9] if off else fn
            mm = meta.get(base, {})
            g = graph.get(fn, {})
            try:
                size = os.path.getsize(os.path.join(md, fn))
            except FileNotFoundError:
                # File watcher may observe an in-progress rename/replacement.
                continue
            mods.append({"file": fn, "title": mm.get("title") or base[:-4], "src": mm.get("src", ""), "pid": mm.get("pid", ""), "version_id": mm.get("version_id"), "size": size,
                         "enabled": not off, "locked": base in (m.get("locked_mods") or []), "missing": g.get("missing", []), "needed_by": sorted(set(g.get("needed_by", [])))})
        bdir = os.path.join(self.I.path(name), "backups")
        # Legacy mod-backup directories may still exist here; never show them as worlds.
        backups = sorted((f for f in os.listdir(bdir) if f.lower().endswith(".zip")
                          and os.path.isfile(os.path.join(bdir, f))), reverse=True) if os.path.isdir(bdir) else []
        return {"meta": m, "mods": mods, "backups": backups, "updates": self.updates.get(name), "incompat": self.incompat.get(name, []),
                "log": self.gamelog.get(name, [])[-300:], "running": self.running(name),
                "played": int(m.get("played", 0)), "crash": self.crash.get(name), "servers": self._safe_servers(name),
                "shaders": X.list_packs(self.I.game_dir(name), "shader"), "resourcepacks": X.list_packs(self.I.game_dir(name), "resourcepack"),
                "mem_hint": X.suggest_mem(len(mods), shaders=bool(X.list_packs(self.I.game_dir(name), "shader")))}

    # ---- действия
    def create(self, a):
        name, mcv, loader = a.get("name", ""), (a.get("mc") or "").strip(), a.get("loader", "fabric")
        if not mcv:
            raise C.LauncherError("Выбери версию игры.")
        if loader not in ("fabric", "quilt", "forge", "neoforge", "vanilla"):
            raise C.LauncherError("Загрузчик: fabric, quilt, forge, neoforge или без загрузчика.")
        key = (self.cfg.get("ai_key", "") or (P.SHARED_AI_MODE if P.shared_ai_endpoint() else "")) if a.get("ai") else ""
        if a.get("ai") and not key:
            raise C.LauncherError("Общий ИИ-сервис пока недоступен. Можно указать собственный ключ OpenRouter в настройках.")
        size = int(a.get("size") or 0)

        def fn():
            n, rep = ZL.new_instance(self.I, self.net_factory(), name, mcv, loader, a.get("wish", ""), size, bool(a.get("base", True)),
                                     self.log, key, self.cfg.get("ai_model", ""))
            self.cfg.update(mc=mcv, loader=loader)
            P.save_cfg(self.cfg, self.cfg_path)
            self.I.update(n, mem=X.suggest_mem(len(self.I.mods(n))))
            issues = self.preflight(n)
            if any(i["kind"] == "missing" for i in issues):
                # Сборка от ИИ часто «недокачана»: доставляем недостающие библиотеки сами.
                try:
                    self.install_missing(n, inline=True)
                except Exception as e:
                    self.log("Не получилось доустановить недостающее: %s" % e, "err")
                issues = self.preflight(n)
            hard = [i for i in issues if i["kind"] != "conflicts"]
            if hard:
                raise C.LauncherError("Сборка «%s» сохранена, но обнаружено проблем: %d. Исправь их перед запуском." % (n, len(hard)))
            return n
        return self.job("Создаю сборку", fn, lambda n: "Сборка «%s» создана. Проверка в реальной игре ещё не выполнена." % n if n else None)

    def preflight(self, name):
        m = self.meta(name)
        return X.loader_preflight(self.I.mods_dir(name), self.I.mods(name), m["loader"], minecraft=m["mc"], loader_version=m.get("loader_version"))

    def conflict_plans(self, name):
        m = self.meta(name)
        return X.conflict_disable_plans(self.I.mods_dir(name), self.I.mods(name), m["loader"],
                                        m["mc"], m.get("loader_version"), m.get("locked_mods") or [])

    def apply_conflict_plan(self, name, files):
        """Revalidate user-selected plan; disable by rename with rollback."""
        self._ensure_mutable(name)
        if not isinstance(files, list) or not files:
            raise C.LauncherError("Не выбрано решение.")
        with self.lock:
            plans = self.conflict_plans(name)
            if sorted(files) not in plans:
                raise C.LauncherError("Состав модов изменился. Проверь конфликты снова.")
            md = self.I.mods_dir(name)
            moved = []
            try:
                for fn in sorted(files):
                    src, dst = K.safe_path(md, fn), K.safe_path(md, fn + ".disabled")
                    if not os.path.isfile(src) or os.path.lexists(dst):
                        raise C.LauncherError("Файлы модов изменились.")
                    os.rename(src, dst)
                    moved.append((src, dst))
                if any(i["kind"] != "conflicts" for i in self.preflight(name)):
                    raise C.LauncherError("Остались конфликты.")
            except Exception:
                for src, dst in reversed(moved):
                    os.rename(dst, src)
                raise
            self.touch()
        return {"ok": True, "n": len(moved)}

    def play(self, name, join=None):
        if self.running(name):
            raise C.LauncherError("Эта сборка уже запущена.")
        self.meta(name)
        self.gamelog[name] = []

        def on_line(s):
            g = self.gamelog.setdefault(name, [])
            g.append(s)
            del g[:-600]

        def fn():
            if self.running(name):
                raise C.LauncherError("Эта сборка уже запущена.")
            self.meta(name)
            auth = C.MicrosoftAuth(self.cfg.get("ms_client_id", ""))
            self.L.workers = int(self.cfg.get("workers", 12) or 12)
            opts = dict(self.cfg)
            if join:
                opts["join"] = join
            t0 = time.time()
            proc = ZL.play(self.L, self.I, self.A, auth, name, on_line, self.popen, opts=opts)
            with self.lock:
                self.games[name] = proc
            self.crash.pop(name, None)
            self.I.update(name, last_played=int(t0))
            threading.Thread(target=self._watch, args=(name, proc, t0), daemon=True).start()
            return name
        return self.job("Готовлю игру", fn, lambda n: "Игра «%s» запускается. Окно появится через несколько секунд." % n, cancellable=True)

    def _watch(self, name, proc, t0):
        """Ждём конец игры: считаем время и разбираем вылет."""
        try:
            code = proc.wait() if hasattr(proc, "wait") else proc.poll()
        except Exception:
            return
        secs = int(time.time() - t0)
        try:
            m = self.meta(name)
            self.I.update(name, played=int(m.get("played", 0)) + secs)
        except Exception:
            pass
        try:
            X.record_session(self.root, name, t0, secs)
        except Exception:
            pass
        C.redact_game_reports(self.I.game_dir(name), getattr(proc, "_zexora_secrets", ()), t0)
        if hasattr(proc, "_zexora_secrets"):
            proc._zexora_secrets = ()
        if code not in (0, None) and name not in self.stopped:
            text = "\n".join(self.gamelog.get(name, [])[-200:]) + "\n" + X.newest_crash_text(self.I.game_dir(name), t0)
            self.crash[name] = {"exit": code, "causes": X.analyze_crash(text, code), "at": int(time.time())}
            self.log("Игра «%s» закрылась с ошибкой (код %s)" % (name, code), "err")
        self.stopped.discard(name)
        self.touch()

    def stop(self, name):
        p = self.games.get(name)
        if not (p and p.poll() is None):
            raise C.LauncherError("Эта сборка не запущена.")
        self.stopped.add(name)
        p.terminate()

        def killer():
            time.sleep(6)
            if p.poll() is None:
                p.kill()
        threading.Thread(target=killer, daemon=True).start()
        self.log("Игра «%s» останавливается" % name)

    def search(self, q):
        name = q.get("instance", "")
        m = self.meta(name)
        if m["loader"] == "vanilla":
            raise C.LauncherError("В игре без загрузчика моды не работают. Создай сборку с Fabric или Quilt.")
        b = P.Builder(self.net_factory(), m["mc"], m["loader"], lambda s: None, base_opt=False)
        off = int(q.get("offset", 0))
        text = q.get("q", "").strip()
        if q.get("source") == "CurseForge":
            if not b.cf_ok():
                raise C.LauncherError("Для CurseForge нужен ключ. Впиши его в настройках (как получить, написано в README).")
            items = []
            for x in b.cf_search(text, 30):
                self.cf_cache[str(x["id"])] = x
                items.append({"id": str(x["id"]), "title": x.get("name", "?"), "downloads": x.get("downloadCount", 0), "desc": x.get("summary", ""),
                              "icon": (x.get("logo") or {}).get("thumbnailUrl", "")})
            return {"items": items, "total": len(items)}
        its, total = b.catalog_page(text, q.get("genre") or None, 30, off, None if text else "downloads")
        return {"items": its, "total": total}

    def mod_versions(self, name, source, pid):
        m = self.meta(name)
        if not pid or not all(c.isalnum() or c in "-_" for c in pid):
            raise C.LauncherError("Некорректный ID мода.")
        net = self.net_factory()
        if source == "CurseForge":
            rows = net.cf("/mods/%s/files" % pid, gameVersion=m["mc"], modLoaderType=P.CF_LOADER[m["loader"]], pageSize=50).get("data", [])
            return [{"id": str(v["id"]), "name": v.get("displayName") or v.get("fileName", "?"),
                     "type": {1:"release", 2:"beta", 3:"alpha"}.get(v.get("releaseType"), "?")}
                    for v in rows if v.get("downloadUrl")]
        b = P.Builder(net, m["mc"], m["loader"], lambda _: None, base_opt=False)
        q = urllib.parse.urlencode({"loaders": json.dumps(b.cats()), "game_versions": json.dumps([m["mc"]])})
        rows = net.json(P.MR + "/project/" + pid + "/version?" + q)
        return [{"id": v["id"], "name": v.get("version_number") or v.get("name", "?"), "type": v.get("version_type", "?")}
                for v in rows if m["mc"] in v.get("game_versions", []) and set(b.cats()).intersection(v.get("loaders", []))
                and any(f.get("filename", "").lower().endswith(".jar") for f in v.get("files", []))]

    def add_mod(self, a):
        name, src, mid = a.get("instance", ""), a.get("source", "Modrinth"), str(a.get("id", ""))
        item = self.cf_cache.get(mid) if src == "CurseForge" else {"id": mid, "title": a.get("title", mid)}
        def fn():
            self._ensure_mutable(name)
            selected = item
            if selected is None and src == "CurseForge" and mid.isdigit():
                selected = self.net_factory().cf("/mods/" + mid).get("data")
            if selected is None:
                raise C.LauncherError("Обнови поиск и попробуй снова.")
            return ZL.add_one_mod(self.I, self.net_factory(), name, src, selected, self.log,
                                  version_id=a.get("version_id"), replace_file=a.get("replace_file"))
        self.meta(name)
        return self.job("Добавляю мод", fn, lambda t: "Добавлено: %s" % ", ".join(t), cancellable=True)

    def remove_mod(self, name, fn):
        self._ensure_mutable(name)
        self.meta(name)
        key = fn[:-9] if fn.lower().endswith(".disabled") else fn
        if key in (self.meta(name).get("locked_mods") or []):
            raise C.LauncherError("Сначала сними блокировку мода.")
        self.I.remove_mod(name, fn)
        try:
            self.I.edit_meta(name, lambda d: d.pop(key, None))
        except OSError:
            pass
        self.touch()

    def set_mod_locks(self, name, files, locked):
        self._ensure_mutable(name)
        m = self.meta(name)
        have = {x["file"] for x in self.instance(name)["mods"]}
        if any(f not in have for f in files):
            raise C.LauncherError("Выбранный мод больше не существует.")
        values = set(m.get("locked_mods") or [])
        for f in files:
            base = f.removesuffix(".disabled")
            if locked:
                values.add(base)
            else:
                values.discard(base)
        self.I.update(name, locked_mods=sorted(values))
        self.updates.pop(name, None)
        self.touch()
        return {"ok": True}

    def set_update_channel(self, name, channel):
        self._ensure_mutable(name)
        self.meta(name)
        if channel not in ("release", "beta", "alpha", "all"):
            raise C.LauncherError("Неизвестный канал обновлений.")
        self.I.update(name, update_channel=channel)
        self.updates.pop(name, None)
        self.touch()
        return {"ok": True}

    def check_updates(self, name, quiet=False):
        m = self.meta(name)
        if quiet and (self.busy or self.running(name)):
            return {"ok": True, "skipped": True}
        try:
            with open(os.path.join(self.I.path(name), "mods-meta.json"), encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            meta = {}

        def fn():
            net = self.net_factory()
            b = P.Builder(net, m["mc"], m["loader"], lambda s: None, base_opt=False)
            out, bad = [], []
            have = set(self.I.mods(name))
            locked = set(m.get("locked_mods") or [])
            channel = m.get("update_channel", "all")
            allowed = {"release": {"release"}, "beta": {"release","beta"}, "alpha": {"release","beta","alpha"}}.get(channel)
            for fn_, mm in meta.items():
                src, pid = mm.get("src"), mm.get("pid")
                if fn_ not in have or src not in ("Modrinth", "CurseForge") or not pid or fn_ in locked:
                    continue
                try:
                    if src == "Modrinth":
                        rows = b.mr_versions(pid)
                        versions = []
                        for v in rows:
                            files = [f for f in v.get("files", []) if f.get("filename", "").lower().endswith(".jar")]
                            f = next((x for x in files if x.get("primary")), files[0] if files else None)
                            if f:
                                versions.append((v.get("id"), f["filename"], v.get("version_type"), v.get("date_published", "")))
                    else:
                        if not getattr(net, "cf_key", "") or m["loader"] not in P.CF_LOADER:
                            continue
                        rows = net.cf("/mods/%s/files" % pid, gameVersion=m["mc"], modLoaderType=P.CF_LOADER[m["loader"]], pageSize=50).get("data", [])
                        versions = [(str(v["id"]), v["fileName"], {1:"release",2:"beta",3:"alpha"}.get(v.get("releaseType")), v.get("fileDate",""))
                                    for v in rows if v.get("downloadUrl") and v.get("fileName","").lower().endswith(".jar")]
                        if channel == "all":
                            versions.sort(key=lambda v:v[2] != "release")
                except Exception as e:
                    if not quiet:
                        self.log("Не проверен %s: %s" % (fn_, e), "err")
                    continue
                if not versions:
                    bad.append(fn_)
                    continue
                eligible = [v for v in versions if allowed is None or v[2] in allowed]
                if not eligible:
                    continue
                if channel != "all":
                    eligible.sort(key=lambda v:v[3], reverse=True)
                candidate = eligible[0]
                old = next((v for v in versions if (mm.get("version_id") and str(v[0]) == str(mm["version_id"])) or v[1] == fn_), None)
                if old and (old[0] is not None and str(old[0]) == str(candidate[0]) or old[3] and candidate[3] and old[3] > candidate[3]):
                    continue
                if candidate[1] != fn_ or (mm.get("version_id") and candidate[0] and str(candidate[0]) != str(mm["version_id"])):
                    out.append({"file": fn_, "title": mm.get("title", fn_), "pid": pid, "source": src, "new": candidate[1], "version_id": candidate[0]})
            self.updates[name] = out
            self.incompat[name] = bad
            return out
        def said(o):
            if o:
                return "Можно обновить модов: %d" % len(o)
            return None if quiet else "Все моды свежие."
        return self.job("Ищу обновления модов", fn, said)

    def apply_updates(self, name):
        m = self.meta(name)
        todo = list(self.updates.get(name) or [])
        if not todo:
            raise C.LauncherError("Сначала нажми «Проверить обновления».")

        def fn():
            done, failed = 0, []
            for idx, u in enumerate(todo):
                try:
                    self.L.check_cancel()
                    self._ensure_mutable(name)
                    current = self.meta(name)
                    if u["file"].removesuffix(".disabled") in (current.get("locked_mods") or []):
                        continue
                    if (current["mc"], current["loader"]) != (m["mc"], m["loader"]):
                        raise C.LauncherError("Версия сборки изменилась. Проверь обновления заново.")
                    net = self.net_factory()
                    src = u.get("source", "Modrinth")
                    item = net.cf("/mods/" + str(u["pid"])).get("data") if src == "CurseForge" else {"id":u["pid"],"title":u["title"]}
                    if not item:
                        raise C.LauncherError("Мод не найден в каталоге.")
                    ZL.add_one_mod(self.I, net, name, src, item, self.log, version_id=u.get("version_id"), replace_file=u["file"])
                    done += 1
                except C.DownloadCancelled:
                    self.updates[name] = failed + todo[idx:]
                    raise
                except Exception as e:
                    self.log(str(e), "err")
                    failed.append(u)
                finally:
                    self.progress(idx + 1, len(todo), "Обновление модов")
            self.updates[name] = failed
            return done
        return self.job("Обновляю моды", fn, lambda n: "Обновлено модов: %d" % n, cancellable=True)

    def prune_mod_backups(self, name, keep=10):
        self.meta(name)
        self._ensure_mutable(name)
        if not isinstance(keep, int) or not 1 <= keep <= 100:
            raise C.LauncherError("Некорректный лимит копий.")
        def fn():
            self._ensure_mutable(name)
            root = os.path.join(self.I.path(name), "mod-backups")
            # Only delete old complete restore points; keep manual/undo archives.
            points = ZL.mod_restore_points(self.I, name)
            removed = 0
            for point in points[keep:]:
                raw = os.path.join(root,point)
                if os.path.islink(raw) or getattr(os.path,"isjunction",lambda _:False)(raw):
                    continue
                path = K.safe_path(root, point)
                if os.path.isdir(path):
                    shutil.rmtree(path)
                    removed += 1
            return removed
        return self.job("Очистка копий модов", fn, lambda n: "Удалено старых точек восстановления: %d" % n)

    def mod_restore_points(self, name):
        self.meta(name)
        return ZL.mod_restore_points(self.I, name)

    def restore_mods(self, name, point):
        self.meta(name)
        self._ensure_mutable(name)
        def fn():
            self._ensure_mutable(name)
            path = ZL.restore_mod_transaction(self.I, name, point)
            self.updates.pop(name, None)
            self.incompat.pop(name, None)
            return path
        return self.job("Откатываю обновление модов", fn, lambda p: "Моды восстановлены. Новые файлы сохранены: " + p)

    # ---- выключатель модов, зависимости, смена версии
    def toggle_mod(self, name, fn, enabled):
        self._ensure_mutable(name)
        self.meta(name)
        if self.running(name):
            raise C.LauncherError("Сначала закрой игру.")
        if os.path.basename(fn) != fn:
            raise C.LauncherError("Странное имя файла.")
        d = self.I.mods_dir(name)
        if enabled and fn.lower().endswith(".jar.disabled"):
            dst = fn[:-9]
        elif not enabled and fn.lower().endswith(".jar"):
            dst = fn + ".disabled"
        else:
            return {"ok": True}
        if not os.path.isfile(os.path.join(d, fn)):
            raise C.LauncherError("Такого мода нет.")
        if os.path.exists(os.path.join(d, dst)):
            raise C.LauncherError("Рядом уже лежит файл с таким именем.")
        os.replace(os.path.join(d, fn), os.path.join(d, dst))
        self.touch()
        return {"ok": True, "file": dst}

    def missing_deps(self, name):
        self.meta(name)
        g = X.mod_graph(self.I.mods_dir(name), self.I.mods(name))
        out = []
        for v in g.values():
            for d in v["missing"]:
                if d not in out:
                    out.append(d)
        return out

    def import_missing_jar(self, name, path):
        """Import a user-selected JAR only if it supplies a missing loader ID."""
        self.meta(name)
        if self.busy or self.running(name):
            raise C.LauncherError("Сначала дождись окончания операции и закрой игру.")
        if not path.lower().endswith(".jar") or not os.path.isfile(path):
            raise C.LauncherError("Выбери файл .jar.")
        info = X.read_mod(path)
        missing = set(self.missing_deps(name))
        supplied = set([info["id"]] + info["provides"]) if info else set()
        if not supplied.intersection(missing):
            raise C.LauncherError("Этот файл не содержит ни одной недостающей зависимости.")
        existing = set()
        for fn in self.I.mods(name):
            old = X.read_mod(os.path.join(self.I.mods_dir(name), fn))
            if old:
                existing.update([old["id"]] + old["provides"])
        if info["id"] in existing:
            raise C.LauncherError("Мод с таким ID уже установлен.")
        dest = os.path.join(self.I.mods_dir(name), os.path.basename(path))
        if os.path.exists(dest):
            raise C.LauncherError("Файл с таким именем уже существует.")
        created = False
        try:
            with zipfile.ZipFile(path) as jar:
                if jar.testzip() is not None:
                    raise C.LauncherError("JAR повреждён.")
            with open(path, "rb") as src, open(dest, "xb") as out:
                created = True
                shutil.copyfileobj(src, out)
        except Exception:
            if created and os.path.isfile(dest):
                os.remove(dest)
            raise
        self.touch()
        return {"ok": True, "resolved": sorted(supplied.intersection(missing))}

    def install_missing(self, name, inline=False):
        m = self.meta(name)
        todo = self.missing_deps(name)
        if not todo:
            if inline:
                return 0
            raise C.LauncherError("Всё нужное уже стоит.")

        if self.running(name):
            raise C.LauncherError("Сначала закрой игру.")

        def fn():
            self._ensure_mutable(name)
            m = self.meta(name)
            found = 0
            aliases = {"mixinextras": ["MixinExtras"], "xaerolib": ["XaeroLib", "Xaero's Library"],
                       "lambdynlights_api": ["LambDynamicLights"], "yumi_mc_core": ["Yumi Minecraft Libraries"],
                       "c2me-base": ["C2ME"], "graphlib": ["Graph Lib", "GraphLib"],
                       "commonnetworking": ["Common Network", "Common Networking"],
                       "multiloaderdataextensions": ["Multiloader Data Extensions"],
                       "spruceui": ["SpruceUI"], "iteminteractions": ["Item Interactions"]}
            import io
            import hashlib
            net = self.net_factory()
            why = "нужен другому моду"
            aliases.update({"tapestry": ["Tapestry"], "nativelibrary": ["Native Library", "NativeLibrary"],
                            "lambdynlights_api": ["LambDynamicLights", "LambDynamicLights API"],
                            "c2me-base": ["C2ME", "Concurrent Chunk Management Engine"],
                            "yumi_mc_core": ["Yumi Minecraft Libraries", "Yumi"]})
            # The parent version's Modrinth metadata is more reliable than guessing
            # project slugs from loader IDs, particularly for bundled libraries.
            parent_cache = {}

            def parent_candidates(dep):
                graph = X.mod_graph(self.I.mods_dir(name), self.I.mods(name))
                for fn_, info in graph.items():
                    if dep not in info["missing"]:
                        continue
                    if fn_ not in parent_cache:
                        try:
                            h = hashlib.sha1()
                            with open(os.path.join(self.I.mods_dir(name), fn_), "rb") as stream:
                                for chunk in iter(lambda: stream.read(262144), b""):
                                    h.update(chunk)
                            parent_cache[fn_] = net.json(P.MR + "/version_file/" + h.hexdigest() + "?algorithm=sha1")
                        except C.DownloadCancelled:
                            raise
                        except Exception:
                            parent_cache[fn_] = {}
                    parent = parent_cache[fn_]
                    if not isinstance(parent, dict):
                        continue
                    for d in parent.get("dependencies") or []:
                        if d.get("dependency_type") != "required":
                            continue
                        pid, vid = d.get("project_id"), d.get("version_id")
                        if not pid and not vid:
                            continue
                        b = P.Builder(net, m["mc"], m["loader"], self.log, base_opt=False)
                        try:
                            if not pid:
                                pid = net.json(P.MR + "/version/" + urllib.parse.quote(vid, safe="")).get("project_id")
                            project = net.json(P.MR + "/project/" + urllib.parse.quote(pid, safe=""))
                            if b.add_mr(pid, project.get("title", pid), why, version_id=vid):
                                yield b
                        except C.DownloadCancelled:
                            raise
                        except Exception as e:
                            self.log("  Modrinth metadata: %s" % e)

            def candidates(dep):
                yield from parent_candidates(dep)
                queries = list(dict.fromkeys([dep] + aliases.get(dep, []) + [dep.replace("_", "-"), dep.replace("_", " ").replace("-", " ")]))
                seen = set()
                for query in queries:
                    b = P.Builder(net, m["mc"], m["loader"], self.log, base_opt=False)
                    try:
                        if b.add_mr(query, query, why):
                            yield b
                    except C.DownloadCancelled:
                        raise
                    except Exception as e:
                        self.log("  Modrinth: %s" % e)
                    try:
                        for h in b.mr_search_full(query, limit=50, libs=True).get("hits", []):
                            pid = h["project_id"]
                            if pid in seen:
                                continue
                            seen.add(pid)
                            candidate = P.Builder(net, m["mc"], m["loader"], self.log, base_opt=False)
                            if candidate.add_mr(pid, h["title"], why):
                                yield candidate
                    except C.DownloadCancelled:
                        raise
                    except Exception as e:
                        self.log("  Modrinth: %s" % e)
                if not net.cf_key:
                    self.log("  CurseForge: нужен API-ключ в настройках")
                    return
                seen = set()
                for query in queries:
                    b = P.Builder(net, m["mc"], m["loader"], self.log, base_opt=False)
                    try:
                        for hit in b.cf_search(query, 50):
                            pid = hit["id"]
                            if pid in seen:
                                continue
                            seen.add(pid)
                            candidate = P.Builder(net, m["mc"], m["loader"], self.log, base_opt=False)
                            if candidate.add_cf(hit, why):
                                yield candidate
                    except C.DownloadCancelled:
                        raise
                    except Exception as e:
                        self.log("  CurseForge: %s" % e)

            attempted = set()
            pending = list(todo)
            for dep in pending:
                self.L.check_cancel()
                if dep in attempted:
                    continue
                attempted.add(dep)
                if dep not in self.missing_deps(name):
                    continue
                self.log("Ищу зависимость %s (Modrinth / CurseForge)" % dep)
                for b in candidates(dep):
                    try:
                        # Download and check once in a temporary directory. Commit only if the
                        # required ID is supplied and no new hard Fabric issues are introduced.
                        self._ensure_mutable(name)
                        ZL.install_mod_transaction(self.I, name, b, m, "", "", required_dep=dep)
                        if dep not in self.missing_deps(name):
                            found += 1
                            pending.extend(d for d in self.missing_deps(name) if d not in attempted and d not in pending)
                            break
                    except C.DownloadCancelled:
                        raise
                    except Exception as e:
                        self.log("  ! %s: %s" % (dep, e))
            lost = self.missing_deps(name)
            if lost:
                self.log("Не удалось подтвердить или установить зависимости: %s. Проверь версию игры и загрузчик." % ", ".join(lost), "err")
            return found
        if inline:
            return fn()
        return self.job("Ставлю недостающие моды", fn, lambda n: ("Добавлено недостающих модов: %d" % n) if n else None, cancellable=True)

    def disable_incompatible(self, name):
        self._ensure_mutable(name)
        self.meta(name)
        n = 0
        for fn in list(self.incompat.get(name, [])):
            if os.path.isfile(os.path.join(self.I.mods_dir(name), fn)):
                self.toggle_mod(name, fn, False)
                n += 1
        self.incompat[name] = []
        self.log("Выключено неподходящих модов: %d" % n, "ok")
        return {"ok": True, "n": n}

    def change_version(self, name, mc, loader, loader_version=None):
        self._ensure_mutable(name)
        m = self.meta(name)
        if self.running(name):
            raise C.LauncherError("Сначала закрой игру.")
        mc, loader = str(mc or "").strip(), str(loader or "").strip()
        if loader not in ("fabric", "quilt", "forge", "neoforge", "vanilla"):
            raise C.LauncherError("Неизвестный загрузчик.")
        if not mc or not all(ch.isalnum() or ch in ".-_" for ch in mc):
            raise C.LauncherError("Версия игры написана странно.")
        import re
        loader_version = str(loader_version or "").strip() or None
        if loader == "vanilla":
            loader_version = None
        if loader_version and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,127}", loader_version):
            raise C.LauncherError("Некорректная версия загрузчика.")
        if (mc, loader, loader_version) == (m["mc"], m["loader"], m.get("loader_version")):
            raise C.LauncherError("Версия и загрузчик те же, менять нечего.")
        md = self.I.mods_dir(name)
        if os.path.isdir(md) and self.I.mods(name):
            keep = os.path.join(self.I.path(name), "mods-backup-%s-%s" % (m["mc"], m["loader"]))
            n = 2
            while os.path.exists(keep):
                keep = os.path.join(self.I.path(name), "mods-backup-%s-%s-%d" % (m["mc"], m["loader"], n))
                n += 1
            shutil.copytree(md, keep)
        self.I.update(name, mc=mc, loader=loader, loader_version=loader_version)
        self.updates.pop(name, None)
        self.incompat.pop(name, None)
        self.log("Сборка «%s»: теперь %s, %s. Старые моды сохранены в папке mods-backup-…" % (name, mc, loader), "ok")
        self.touch()
        if loader != "vanilla" and self.I.mods(name):
            self.check_updates(name)
        return {"ok": True}

    # ---- каталог сборок
    def external_modpack_search(self, source, text, off):
        """Browse public third-party catalogs; never run an unverified installer."""
        import re
        net = self.net_factory()
        text = str(text)[:100].strip()
        off = max(0, int(off))
        out = []
        if source == "ATLauncher":
            cached = getattr(self,"_atl_catalog",None)
            if not cached or time.monotonic()-cached[0] > 300:
                r = net.json("https://api.atlauncher.com/v1/packs/full/public", {"User-Agent":"Zexora Launcher (https://felykxzy.github.io)"})
                if r.get("error") or not isinstance(r.get("data"),list):
                    raise C.LauncherError("ATLauncher: каталог недоступен.")
                cached=(time.monotonic(),r["data"])
                self._atl_catalog=cached
            for p in cached[1]:
                slug=str(p.get("safeName",""))
                if not re.fullmatch(r"[A-Za-z0-9_-]+",slug):
                    continue
                title=str(p.get("name",slug))
                desc=str(p.get("description",""))
                if text.casefold() not in (title+" "+slug).casefold():
                    continue
                out.append({"id":slug,"title":title,"desc":desc,"downloads":0,"icon":"","external":"https://atlauncher.com/pack/"+slug})
            return {"items":out[off:off+30],"total":len(out)}
        if source == "FTB":
            base="https://api.feed-the-beast.com/v1/modpacks/public/modpack"
            endpoint=base+"/search/100?"+urllib.parse.urlencode({"term":text}) if text else base+"/all"
            cached=getattr(self,"_ftb_catalog",None)
            if not cached or cached[0]!=endpoint or time.monotonic()-cached[1]>180:
                r=net.json(endpoint)
                ids=[str(x) for x in r.get("packs",[]) if str(x).isdigit()]
                cached=(endpoint,time.monotonic(),ids)
                self._ftb_catalog=cached
            ids=cached[2]
            # Limit detail calls on each page to avoid excessive API traffic.
            for pid in ids[off:off+30]:
                p=net.json(base+"/"+pid)
                if not isinstance(p,dict) or not p.get("name"):
                    continue
                out.append({"id":pid,"title":str(p["name"]),"desc":str(p.get("synopsis","")),"downloads":0,"icon":"",
                            "external":"https://www.feed-the-beast.com/modpacks/"+pid})
            return {"items":out,"total":len(ids)}
        if source == "Technic":
            if not text:
                return {"items":[],"total":0}
            r=net.json("https://api.technicpack.net/search/modpacks/"+urllib.parse.quote(text,safe="")+"?build=822")
            rows=r.get("modpacks",{})
            for slug,p in (rows.items() if isinstance(rows,dict) else []):
                if not isinstance(p,dict) or not re.fullmatch(r"[A-Za-z0-9_-]+",str(slug)):
                    continue
                out.append({"id":str(slug),"title":str(p.get("display_name") or p.get("displayName") or slug),"desc":"",
                            "downloads":0,"icon":"","external":"https://www.technicpack.net/modpacks"})
            return {"items":out[off:off+30],"total":len(out)}
        raise C.LauncherError("Неизвестный каталог.")

    def modpack_search(self, q):
        text, off = q.get("q", "").strip(), int(q.get("offset", 0))
        if q.get("source") in ("ATLauncher","FTB","Technic"):
            return self.external_modpack_search(q["source"],text,off)
        if q.get("source") == "CurseForge":
            net = self.net_factory()
            if not net.cf_key:
                raise C.LauncherError("Для CurseForge нужен ключ. Впиши его в настройках (раздел «Сервисы»).")
            r = net.cf("/mods/search", gameId=P.CF_GAME, classId=4471, searchFilter=text, sortField=2, sortOrder="desc", pageSize=30, index=off)
            items = [{"id": str(x["id"]), "title": x.get("name", "?"), "downloads": x.get("downloadCount", 0), "desc": x.get("summary", ""),
                      "icon": (x.get("logo") or {}).get("thumbnailUrl", "")} for x in r.get("data", [])]
            total = (r.get("pagination") or {}).get("totalCount", len(items))
            return {"items": items, "total": total}
        facets = json.dumps([["project_type:modpack"]])
        qs = urllib.parse.urlencode({"query": text, "facets": facets, "limit": 30, "offset": off, "index": "relevance" if text else "downloads"})
        r = self.net_factory().json(P.MR + "/search?" + qs)
        return {"items": [{"id": h["project_id"], "title": h["title"], "desc": h.get("description", ""), "downloads": h.get("downloads", 0),
                           "icon": h.get("icon_url") or ""} for h in r.get("hits", [])], "total": r.get("total_hits", 0)}

    def modpack_versions(self, source, pid):
        pid = str(pid)
        if not pid or not pid.isascii() or not all(ch.isalnum() or ch in "-_" for ch in pid):
            raise C.LauncherError("Некорректный ID сборки.")
        net = self.net_factory()
        if source in ("FTB", "ATLauncher", "Technic"):
            return K.external_pack_versions(net, source, pid)
        if source == "CurseForge":
            rows = net.cf("/mods/%s/files" % pid, pageSize=50).get("data", [])
            result = [{"id": str(v["id"]), "name": v.get("displayName") or v.get("fileName") or str(v["id"]),
                       "type": {1:"release", 2:"beta", 3:"alpha"}.get(v.get("releaseType"), "unknown"),
                       "mc": ", ".join(str(x) for x in v.get("gameVersions", [])[:8]), "date": v.get("fileDate") or ""}
                      for v in rows if v.get("id") and v.get("downloadUrl")]
        elif source == "Modrinth":
            rows = net.json("%s/project/%s/version" % (P.MR, pid))
            result = [{"id": str(v["id"]), "name": v.get("version_number") or v.get("name") or str(v["id"]),
                       "type": v.get("version_type") or "unknown", "mc": ", ".join(v.get("game_versions") or []),
                       "date": v.get("date_published") or ""}
                      for v in rows if v.get("id") and any(str(x.get("filename", "")).lower().endswith(".mrpack") and x.get("url") for x in v.get("files") or [])]
        else:
            raise C.LauncherError("Неизвестный каталог.")
        return sorted(result, key=lambda v: (v["type"] == "release", v["date"]), reverse=True)[:200]

    def modpack_update_preview(self, name):
        m = self.meta(name)
        origin = m.get("pack_origin") or {}
        if origin.get("source") not in ("Modrinth", "CurseForge") or not origin.get("version"):
            raise C.LauncherError("Источник сборки не сохранён.")
        versions = self.modpack_versions(origin["source"], origin["id"])
        # Do not offer an accidental downgrade when updating a managed instance.
        versions = [v for v in versions if v["id"] != origin["version"] and
                    (not origin.get("date") or (v["date"] and v["date"] > origin["date"]))]
        baseline = m.get("pack_manifest")
        changed = None
        if isinstance(baseline, dict):
            current = K.pack_snapshot(self.I.game_dir(name))
            changed = sum(current.get(k) != digest for k, digest in baseline.items())
        return {"current": str(origin["version"]), "versions": versions, "local_changes": changed}

    def modpack_install(self, a):
        src, pid, title = a.get("source", "Modrinth"), str(a.get("id", "")), a.get("title", "") or "сборка"
        if src not in ("Modrinth","CurseForge","FTB","ATLauncher","Technic"):
            raise C.LauncherError("Неизвестный каталог.")
        if not pid or not pid.isascii() or not all(ch.isalnum() or ch in "-_" for ch in pid):
            raise C.LauncherError("Не понял, какую сборку ставить.")
        selected = a.get("version_id")
        if selected is not None and (not isinstance(selected, str) or not selected or len(selected) > 128 or any(ch in selected for ch in "/\\") or any(ord(ch) < 32 for ch in selected)):
            raise C.LauncherError("Некорректный ID версии.")
        if src in ("FTB","ATLauncher","Technic"):
            def external():
                net = self.net_factory()
                return self._staged_import(lambda I, n, log: K.external_client_pack(I, n, src, pid, title, log, selected), net)
            return self.job("Скачиваю: " + title, external, lambda n: "Сборка «%s» добавлена." % n, independent=True, cancellable=True)

        previous = a.get("previous_version")
        previous_date = a.get("previous_date")
        replace_name = a.get("replace_name")
        if replace_name:
            old = self.meta(replace_name)
            origin = old.get("pack_origin") or {}
            if origin.get("source") != src or origin.get("id") != pid or origin.get("version") != previous or not isinstance(old.get("pack_manifest"), dict):
                raise C.LauncherError("Нет исходного манифеста или источник изменился.")
            self._ensure_mutable(replace_name)
        def fn():
            if replace_name:
                self._ensure_mutable(replace_name)
                if (self.meta(replace_name).get("pack_origin") or {}).get("version") != previous:
                    raise C.LauncherError("Версия сборки уже изменилась.")
            net = self.net_factory()
            if src == "CurseForge":
                if selected:
                    if not selected.isdigit():
                        raise C.LauncherError("Некорректный ID файла CurseForge.")
                    row = net.cf("/mods/%s/files/%s" % (pid, selected)).get("data")
                    if not isinstance(row, dict) or str(row.get("id")) != selected or str(row.get("modId", pid)) != pid:
                        raise C.LauncherError("Выбранный файл не принадлежит сборке.")
                    f = row if row.get("downloadUrl") else None
                else:
                    r = net.cf("/mods/%s/files" % pid, pageSize=10)
                    f = next((x for x in r.get("data", []) if x.get("downloadUrl")), None)
                if not f:
                    raise C.LauncherError("Автор «%s» запретил скачивание программами. Скачай .zip на сайте CurseForge и перетащи его в окно." % title)
                version, date = str(f.get("id") or ""), str(f.get("fileDate") or "")
                url, ext = f["downloadUrl"], ".zip"
                hashes = {h.get("algo"): h.get("value") for h in f.get("hashes", []) if isinstance(h, dict)}
                chk = {"filename": "x.zip", "size": f.get("fileLength"), "sha1": hashes.get(1)}
            else:
                vs = net.json("%s/project/%s/version" % (P.MR, pid))
                rel = ([v for v in vs if str(v.get("id")) == selected] if selected else
                       [v for v in vs if v.get("version_type") == "release"] + [v for v in vs if v.get("version_type") != "release"])
                f = None
                for v in rel:
                    f = next((x for x in (v.get("files") or []) if x.get("filename", "").lower().endswith(".mrpack")), None)
                    if f:
                        break
                if not f:
                    raise C.LauncherError("У «%s» нет файла сборки (.mrpack)." % title)
                version, date = str(v.get("id") or ""), str(v.get("date_published") or "")
                url, ext = f["url"], ".mrpack"
                h = f.get("hashes", {})
                chk = {"filename": "x.zip", "sha1": h.get("sha1"), "sha512": h.get("sha512"), "size": f.get("size")}
            if selected and version != selected:
                raise C.LauncherError("Выбранная версия изменилась.")
            if previous and (previous == version or (previous_date and (not date or date < previous_date))):
                if selected:
                    raise C.LauncherError("Выбранная версия не новее текущей.")
                return None
            if previous and not version:
                raise C.LauncherError("Каталог не сообщил версию сборки.")
            data = net.bytes(url)
            ok, why = P.check_bytes(data, chk)
            if not ok:
                raise C.LauncherError("«%s» скачалась с ошибкой: %s" % (title, why))
            import tempfile
            fd, tmp = tempfile.mkstemp(suffix=ext)
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
                metadata = {"pack_origin": {"source": src, "id": pid, "title": title, "version": version, "date": date}} if version else None
                return self._staged_import(tmp, net, metadata, replace_name)
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        return self.job("Скачиваю: " + title, fn, lambda n: "Сборка «%s» добавлена. Нажми «Играть»: игра скачается при первом запуске." % n if n else "Новой версии сборки нет.", independent=not bool(replace_name), cancellable=True)

    def update_modpack_copy(self, name, in_place=False, version_id=None):
        """Install the newer provider version as a separate instance. Never mutate worlds."""
        origin = self.meta(name).get("pack_origin") or {}
        if not origin.get("version") or origin.get("source") not in ("Modrinth", "CurseForge"):
            raise C.LauncherError("Источник сборки не сохранён. Установи её из каталога вручную.")
        return self.modpack_install({"source": origin["source"], "id": origin["id"], "title": origin.get("title", name),
                                     "previous_version": origin["version"], "previous_date": origin.get("date"),
                                     "replace_name": name if in_place else None, "version_id": version_id})

    def duplicate(self, name, new_name=None):
        if self.running(name):
            raise C.LauncherError("Сначала закрой игру.")
        self.meta(name)

        def fn():
            return self.I.duplicate(name, new_name)
        return self.job("Копирую сборку", fn, lambda n: "Готово: сборка «%s»." % n)

    def launch_cmd(self):
        if getattr(sys, "frozen", False):
            return [sys.executable]
        return [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "zeksi_qt.py")]

    def shortcut(self, name):
        self.meta(name)
        path = X.make_shortcut(name, self.launch_cmd())
        self.log("Ярлык «%s» лежит на рабочем столе." % name, "ok")
        return {"path": path}

    def stats(self):
        return X.stats(self.root, self.I.list())

    def backup(self, name):
        self.meta(name)
        saves = os.path.join(self.I.game_dir(name), "saves")
        if not os.path.isdir(saves) or not os.listdir(saves):
            raise C.LauncherError("В этой сборке ещё нет миров.")
        bdir = os.path.join(self.I.path(name), "backups")
        os.makedirs(bdir, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d_%H-%M-%S")

        def fn():
            self._ensure_mutable(name)
            path, k = os.path.join(bdir, "миры-%s.zip" % stamp), 2
            while os.path.exists(path):      # две копии в одну секунду не затирают друг друга
                path = os.path.join(bdir, "миры-%s-%d.zip" % (stamp, k))
                k += 1
            part = path + ".part"
            try:
                with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
                    for r, _, fs in os.walk(saves):
                        for f in fs:
                            full = os.path.join(r, f)
                            z.write(full, os.path.relpath(full, saves))
                os.replace(part, path)
            finally:
                if os.path.exists(part):
                    os.remove(part)
            return os.path.basename(path)
        return self.job("Копия миров", fn, lambda n: "Копия миров сохранена: %s" % n)

    def restore_worlds(self, name, filename):
        """Restore an archive into staging, preserve the existing saves directory."""
        self.meta(name)
        self._ensure_mutable(name)
        if not isinstance(filename, str) or not filename.lower().endswith(".zip") or os.path.basename(filename) != filename or chr(92) in filename:
            raise C.LauncherError("Некорректное имя резервной копии.")
        bdir = os.path.join(self.I.path(name), "backups")
        archive = K.safe_path(bdir, filename)
        if not os.path.isfile(archive):
            raise C.LauncherError("Резервная копия не найдена.")
        def fn():
            import tempfile
            import stat
            self._ensure_mutable(name)
            gd = self.I.game_dir(name)
            saves = os.path.join(gd, "saves")
            with tempfile.TemporaryDirectory(prefix=".restore-", dir=gd) as stage:
                target = os.path.join(stage, "saves")
                os.makedirs(target)
                with zipfile.ZipFile(archive) as z:
                    seen = set()
                    for info in z.infolist():
                        if info.is_dir():
                            continue
                        if stat.S_ISLNK(info.external_attr >> 16):
                            raise C.LauncherError("Архив содержит символическую ссылку.")
                        out = K.safe_path(target, info.filename)
                        key = os.path.normcase(out)
                        if key in seen:
                            raise C.LauncherError("Повторяющийся файл в архиве.")
                        seen.add(key)
                        os.makedirs(os.path.dirname(out), exist_ok=True)
                        with z.open(info) as src, open(out, "xb") as dest:
                            shutil.copyfileobj(src, dest, length=1024*1024)
                    if not seen:
                        raise C.LauncherError("Резервная копия пуста.")
                rollback = None
                if os.path.exists(saves):
                    rollback = tempfile.mkdtemp(prefix="before-restore-", dir=bdir)
                    os.replace(saves, os.path.join(rollback, "saves"))
                try:
                    os.replace(target, saves)
                except Exception:
                    if rollback:
                        os.replace(os.path.join(rollback, "saves"), saves)
                        os.rmdir(rollback)
                    raise
                if rollback:
                    self.log("Предыдущие миры сохранены: " + rollback)
            return filename
        return self.job("Восстанавливаю миры", fn, lambda n: "Миры восстановлены: " + n)

    def java_install(self, component):
        return self.job("Устанавливаю Java", lambda: self.L.install_java_component(component),
                        lambda p: "Java проверена: " + p, cancellable=True)

    def import_preview(self):
        if C.is_prerelease():
            raise C.LauncherError("Импорт Preview доступен только в стабильной версии.")
        if self.busy or any(p.poll() is None for p in list(self.games.values())):
            raise C.LauncherError("Закрой Minecraft и дождись окончания задач.")
        def fn():
            if any(p.poll() is None for p in list(self.games.values())):
                raise C.LauncherError("Закрой Minecraft.")
            return C.copy_preview_instances(self.I.dir)
        return self.job("Импорт сборок Preview", fn, lambda names: "Импортировано сборок Preview: %d" % len(names))

    # ---- импорт и экспорт
    def import_instance_folder(self, path):
        if not os.path.isdir(path):
            raise C.LauncherError("Папка не найдена.")
        return self.job("Импорт папки: " + os.path.basename(path),
                        lambda: self._staged_import(lambda I, net, log: K.import_prism_folder(path, I, net, log), self.net_factory()),
                        lambda n: "Сборка «%s» добавлена." % n, independent=True, cancellable=True)

    def import_pack(self, path):
        if not os.path.isfile(path):
            raise C.LauncherError("Файл не найден: %s" % path)
        return self.job("Импорт: " + os.path.basename(path), lambda: self._staged_import(path, self.net_factory()),
                        lambda n: "Сборка «%s» добавлена. Нажми «Играть»: игра скачается при первом запуске." % n, independent=True, cancellable=True)

    def export_pack(self, name, path, worlds=False):
        self.meta(name)
        return self.job("Упаковываю сборку", lambda: K.export_pack(self.I, self.L, name, path, self.log, bool(worlds)),
                        lambda p: "Готово: %s" % p)

    def smart_mem(self, name):
        self._ensure_mutable(name)
        n = len(self.I.mods(name))
        v = X.suggest_mem(n, shaders=bool(X.list_packs(self.I.game_dir(name), "shader")))
        self.I.update(name, mem=v)
        self.touch()
        return {"mem": v}

    # ---- серверы
    def _safe_servers(self, name):
        try:
            return self.servers(name)
        except C.LauncherError:
            return []

    def servers(self, name, ping=False):
        self.meta(name)
        return [{"name": s["name"], "ip": s["ip"]} for s in X.read_servers(os.path.join(self.I.game_dir(name), "servers.dat"))]

    def server_add(self, name, sname, ip):
        self._ensure_mutable(name)
        self.meta(name)
        X.split_addr(ip)
        p = os.path.join(self.I.game_dir(name), "servers.dat")
        lst = X.read_servers(p)
        if any(s["ip"] == ip.strip() for s in lst):
            raise C.LauncherError("Такой сервер уже есть в списке.")
        lst.append({"name": (sname or ip).strip(), "ip": ip.strip()})
        X.write_servers(p, lst)
        self.touch()

    def server_remove(self, name, ip):
        self._ensure_mutable(name)
        self.meta(name)
        p = os.path.join(self.I.game_dir(name), "servers.dat")
        X.write_servers(p, [s for s in X.read_servers(p) if s["ip"] != ip])
        self.touch()

    def server_ping(self, ip):
        return X.ping(ip)

    # ---- шейдеры и ресурспаки
    def pack_search(self, q):
        m = self.meta(q["instance"])
        return X.search_packs(self.net_factory(), q["kind"], m["mc"], q.get("q", "").strip(), int(q.get("offset", 0)))

    def pack_add(self, name, kind, pid, title):
        m = self.meta(name)
        return self.job("Скачиваю", lambda: X.install_pack(self.net_factory(), kind, m["mc"], pid, title, self.I.game_dir(name)),
                        lambda fn: "Добавлено: %s" % fn)

    def pack_remove(self, name, kind, fn):
        self._ensure_mutable(name)
        self.meta(name)
        X.remove_pack(self.I.game_dir(name), kind, fn)
        self.touch()

    # ---- скин
    def skin(self):
        auth = C.MicrosoftAuth(self.cfg.get("ms_client_id", ""))
        acc = ZL.refresh_account(self.A, auth)
        png, var = X.skin_of(acc)
        return {"png": png, "variant": var, "type": acc["type"], "name": acc["name"]}

    def skin_set(self, path, variant="classic"):
        auth = C.MicrosoftAuth(self.cfg.get("ms_client_id", ""))
        acc = ZL.refresh_account(self.A, auth)
        try:
            with open(path, "rb") as f:
                data = f.read()
        except IOError:
            raise C.LauncherError("Не получилось открыть файл со скином.")
        X.upload_skin(acc, data, variant)

    def instance_icon(self, name):
        path = os.path.join(self.I.path(name), "icon.png")
        return path if os.path.isfile(path) and not os.path.islink(path) else ""

    def set_instance_details(self, name, group, notes):
        self.meta(name)
        self._ensure_mutable(name)
        group = "".join(c for c in str(group).strip() if c.isprintable())[:80]
        notes = str(notes)[:20000]
        self.I.update(name, group=group, notes=notes)
        self.touch()
        return {"ok": True}

    def set_instance_icon(self, name, path=None):
        self.meta(name)
        self._ensure_mutable(name)
        dest = os.path.join(self.I.path(name), "icon.png")
        if not path:
            if os.path.lexists(dest):
                os.unlink(dest)
        else:
            from PIL import Image
            import tempfile
            if os.path.getsize(path) > 16 * 1024 * 1024:
                raise C.LauncherError("Изображение слишком большое.")
            with Image.open(path) as im:
                if im.width * im.height > 16000000:
                    raise C.LauncherError("Изображение слишком большое.")
                im.thumbnail((512,512))
                fd, tmp = tempfile.mkstemp(prefix=".icon-", dir=self.I.path(name))
                os.close(fd)
                try:
                    im.convert("RGBA").save(tmp, format="PNG")
                    os.replace(tmp, dest)
                finally:
                    if os.path.exists(tmp):
                        os.remove(tmp)
        self.touch()
        return {"ok": True}

    def world_names(self, name):
        self.meta(name)
        root = os.path.join(self.I.game_dir(name), "saves")
        if not os.path.isdir(root):
            return []
        return sorted(n for n in os.listdir(root) if os.path.isdir(os.path.join(root,n)) and
                      not os.path.islink(os.path.join(root,n)) and os.path.isfile(os.path.join(root,n,"level.dat")))

    def world_datapacks(self, name, world):
        if world not in self.world_names(name):
            raise C.LauncherError("Мир не найден.")
        root = K.safe_path(self.I.game_dir(name), "saves/" + world + "/datapacks")
        if not os.path.isdir(root):
            return []
        return sorted(n for n in os.listdir(root) if not os.path.islink(os.path.join(root,n)) and
                      (os.path.isdir(os.path.join(root,n)) or n.lower().endswith(".zip")))

    def import_datapack(self, name, world, path):
        self._ensure_mutable(name)
        if world not in self.world_names(name):
            raise C.LauncherError("Мир не найден.")
        if not path.lower().endswith(".zip") or not zipfile.is_zipfile(path):
            raise C.LauncherError("Выбери ZIP датапак.")
        with zipfile.ZipFile(path) as z:
            if "pack.mcmeta" not in z.namelist():
                raise C.LauncherError("В ZIP нет pack.mcmeta в корне.")
        root = K.safe_path(self.I.game_dir(name), "saves/" + world + "/datapacks")
        os.makedirs(root, exist_ok=True)
        dest = K.safe_path(root, os.path.basename(path))
        if os.path.lexists(dest):
            raise C.LauncherError("Датапак с таким именем уже есть.")
        import tempfile
        fd, tmp = tempfile.mkstemp(prefix=".datapack-", dir=root)
        try:
            with os.fdopen(fd,"wb") as dst, open(path,"rb") as src:
                shutil.copyfileobj(src,dst)
            os.rename(tmp,dest)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        self.touch()
        return {"ok": True}

    def screenshots(self, name):
        self.meta(name)
        root = os.path.join(self.I.game_dir(name), "screenshots")
        if not os.path.isdir(root):
            return []
        files = [n for n in os.listdir(root) if n.lower().endswith((".png",".jpg",".jpeg")) and
                 os.path.isfile(os.path.join(root,n)) and not os.path.islink(os.path.join(root,n))]
        return sorted(files, reverse=True)

    def screenshot_path(self, name, filename):
        if filename not in self.screenshots(name):
            raise C.LauncherError("Скриншот не найден.")
        return K.safe_path(self.I.game_dir(name), "screenshots/" + filename)

    def open_folder(self, name, sub=""):
        self.meta(name)
        d = {"backups": os.path.join(self.I.path(name), "backups"), "shader": os.path.join(self.I.game_dir(name), "shaderpacks"),
             "resourcepack": os.path.join(self.I.game_dir(name), "resourcepacks"), "screenshots": os.path.join(self.I.game_dir(name), "screenshots"), "worlds": os.path.join(self.I.game_dir(name), "saves")}.get(sub) or self.I.game_dir(name)
        os.makedirs(d, exist_ok=True)
        try:
            if os.name == "nt":
                os.startfile(d)  # noqa
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", d])
        except Exception:
            raise C.LauncherError("Папка: %s" % d)

    def rename_mem(self, a):
        name = a["name"]
        self._ensure_mutable(name)
        self.meta(name)
        mem = max(1024, min(32768, int(a.get("mem", 4096))))
        updates = {"mem": mem}
        if "jvm_args" in a:
            updates["jvm_args"] = str(a["jvm_args"]).strip()
        if "java_path" in a:
            path = str(a["java_path"]).strip()
            if path and not os.path.isfile(path):
                raise C.LauncherError("Java не найдена: " + path)
            updates["java_path"] = path
        self.I.update(name, **updates)
        self.touch()

    def delete(self, name):
        self._ensure_mutable(name)
        if self.running(name):
            raise C.LauncherError("Сначала закрой игру.")
        self.I.delete(name)
        self.touch()

    def account(self, a):
        k = a.get("action")
        if k == "offline":
            self.A.add(C.offline_account(a.get("name", "")))
        elif k == "select":
            self.A.select(int(a["i"]))
        elif k == "remove":
            self.A.remove(int(a["i"]))
        elif k == "ms":
            au = C.MicrosoftAuth(self.cfg.get("ms_client_id", ""))
            dev = au.start()

            def wait():
                try:
                    acc = au.wait(dev)
                    self.A.add(acc)
                    self.log("Вошёл как %s" % acc["name"], "ok")
                    if self.A.session_only:
                        self.log("Системное хранилище недоступно: вход Microsoft сохранён только до закрытия лаунчера.")
                except C.LauncherError as e:
                    self.log(str(e), "err")
                self.touch()
            threading.Thread(target=wait, daemon=True).start()
            try:
                webbrowser.open(dev.get("verification_uri") or "https://www.microsoft.com/link")
            except Exception:
                pass
            return {"code": dev["user_code"], "uri": dev.get("verification_uri", "")}
        self.touch()
        return {}

    def settings(self, a):
        for k in ("cf_key", "ai_key"):
            if a.get(k):
                self.cfg[k] = P.clean_key(a[k])
            if a.get("clear_" + k):
                self.cfg.pop(k, None)
        for k in ("ai_model", "ms_client_id"):
            if k in a:
                self.cfg[k] = str(a[k]).strip()
        if a.get("mem"):
            self.cfg["mem"] = max(1024, min(32768, int(a["mem"])))
        for k in ("lang", "theme", "java_path", "jvm_args"):
            if k in a:
                self.cfg[k] = str(a[k]).strip()
        if a.get("layout") in ("showcase", "classic"):
            self.cfg["layout"] = a["layout"]
        for k, lo, hi in (("win_w", 320, 7680), ("win_h", 240, 4320), ("workers", 1, 32)):
            if a.get(k):
                self.cfg[k] = max(lo, min(hi, int(a[k])))
        for k in ("fullscreen", "hide_on_play", "show_console", "update_check", "discord_presence", "animated_background"):
            if k in a:
                self.cfg[k] = bool(a[k])
        P.save_cfg(self.cfg, self.cfg_path)
        self.touch()


# ======================================================================= сервер
def make_handler(app, token, port):
    ui_dir = os.path.join(BASE, "launcher-ui")
    hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}

    class H(BaseHTTPRequestHandler):
        server_version = "Zeksi"

        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _ok(self):
            return self.headers.get("Host", "") in hosts

        def do_GET(self):
            if not self._ok():
                return self._send(403, {"error": "host"})
            u = urllib.parse.urlparse(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            if not u.path.startswith("/api/"):
                if q.get("t") != token and u.path == "/":
                    return self._send(403, b"Open the launcher from its own window.", "text/plain; charset=utf-8")
                rel = "index.html" if u.path == "/" else u.path.lstrip("/")
                p = os.path.normpath(os.path.join(ui_dir, rel))
                if not p.startswith(os.path.normpath(ui_dir)) or not os.path.isfile(p):
                    return self._send(404, b"not found", "text/plain")
                data = open(p, "rb").read()
                if rel == "index.html":
                    data = data.replace(b"__TOKEN__", token.encode())
                ct = {"html": "text/html; charset=utf-8", "css": "text/css", "js": "text/javascript", "svg": "image/svg+xml", "png": "image/png"}.get(p.rsplit(".", 1)[-1], "application/octet-stream")
                return self._send(200, data, ct)
            if self.headers.get("X-Token") != token:
                return self._send(403, {"error": "token"})
            try:
                self._send(200, route_get(app, u.path, q))
            except C.LauncherError as e:
                self._send(400, {"error": str(e)})
            except Exception as e:  # noqa
                self._send(500, {"error": "Ошибка: %s" % e})

        def do_POST(self):
            if not self._ok() or self.headers.get("X-Token") != token:
                return self._send(403, {"error": "token"})
            try:
                n = int(self.headers.get("Content-Length", 0))
                a = json.loads(self.rfile.read(n).decode("utf-8") or "{}") if n else {}
                self._send(200, route_post(app, self.path, a))
            except C.LauncherError as e:
                self._send(400, {"error": str(e)})
            except Exception as e:  # noqa
                self._send(500, {"error": "Ошибка: %s" % e})
    return H


def route_get(app, path, q):
    if path == "/api/state":
        return app.state()
    if path == "/api/events":
        return app.events(int(q.get("since", 0)))
    if path == "/api/versions":
        return {"versions": app.release_versions()}
    if path == "/api/instance":
        return app.instance(q.get("name", ""))
    if path == "/api/modpack/search":
        return app.modpack_search(q)
    if path == "/api/stats":
        return app.stats()
    if path == "/api/search":
        return app.search(q)
    if path == "/api/ping":
        app.last_ping = time.time()
        app.had_ping = True
        return {"ok": True}
    raise C.LauncherError("Нет такого запроса.")


def route_post(app, path, a):
    r = {
        "/api/create": lambda: app.create(a),
        "/api/play": lambda: app.play(a.get("name", "")),
        "/api/mod/add": lambda: app.add_mod(a),
        "/api/mod/remove": lambda: app.remove_mod(a["name"], a["file"]) or {"ok": True},
        "/api/updates/check": lambda: app.check_updates(a["name"]),
        "/api/updates/apply": lambda: app.apply_updates(a["name"]),
        "/api/backup": lambda: app.backup(a["name"]),
        "/api/duplicate": lambda: app.duplicate(a["name"], a.get("new_name")),
        "/api/shortcut": lambda: app.shortcut(a["name"]),
        "/api/mod/toggle": lambda: app.toggle_mod(a["name"], a["file"], bool(a.get("enabled"))),
        "/api/mod/missing": lambda: app.install_missing(a["name"]),
        "/api/version": lambda: app.change_version(a["name"], a.get("mc"), a.get("loader")),
        "/api/modpack/install": lambda: app.modpack_install(a),
        "/api/folder": lambda: app.open_folder(a["name"], a.get("sub", "")) or {"ok": True},
        "/api/mem": lambda: app.rename_mem(a) or {"ok": True},
        "/api/delete": lambda: app.delete(a["name"]) or {"ok": True},
        "/api/account": lambda: app.account(a),
        "/api/settings": lambda: app.settings(a) or {"ok": True},
    }.get(path)
    if not r:
        raise C.LauncherError("Нет такого действия.")
    return r()


def find_browser():
    c = []
    if os.name == "nt":
        for r in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "")):
            if r:
                c += [os.path.join(r, "Microsoft", "Edge", "Application", "msedge.exe"), os.path.join(r, "Google", "Chrome", "Application", "chrome.exe")]
    elif sys.platform == "darwin":
        c += ["/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    else:
        c += [shutil.which(x) or "" for x in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser")]
    return next((p for p in c if p and os.path.isfile(p)), None)


def run_native(app, url):
    """Своё окно приложения (WebView2 внутри .exe). Возвращает True, если окно было и его закрыли."""
    try:
        import webview
    except Exception:
        return False
    try:
        webview.create_window("Zeksi Launcher", url, width=1320, height=840, min_size=(980, 640), background_color="#0b0e13", text_select=True)
        webview.start(storage_path=os.path.join(app.root, "webview"), private_mode=False)
        return True
    except Exception as e:  # нет WebView2 и т.п.: запасной путь ниже
        app.log("Своё окно не открылось (%s), использую окно браузера" % e)
        return False


def run_browser_window(app, url):
    br = find_browser()
    opened = False
    if br:
        try:
            subprocess.Popen([br, "--app=" + url, "--window-size=1320,840", "--user-data-dir=" + os.path.join(app.root, "window"),
                              "--no-first-run", "--disable-features=Translate,TranslateUI"])
            opened = True
        except OSError:
            pass
    if not opened:
        webbrowser.open(url)
    app.last_ping = time.time()
    while True:             # закрыли окно: пинги прекратились, выходим
        time.sleep(2)
        if app.had_ping and time.time() - app.last_ping > 25:
            break
        if not app.had_ping and time.time() - app.last_ping > 90:
            break


def serve(app, open_window=True, port=0, native=True):
    token = secrets.token_urlsafe(24)
    srv = ThreadingHTTPServer(("127.0.0.1", port), lambda *a, **k: None)
    port = srv.server_address[1]
    srv.RequestHandlerClass = make_handler(app, token, port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/?t=%s" % (port, token)
    if open_window:
        if not (native and run_native(app, url)):
            run_browser_window(app, url)
        srv.shutdown()
    return srv, url, token


def main():
    if "--selftest" in sys.argv:
        a = App(root=os.path.join(os.environ.get("TEMP", "/tmp"), "zeksi-selftest"))
        assert os.path.isfile(os.path.join(BASE, "launcher-ui", "index.html")), "нет launcher-ui"
        if getattr(sys, "frozen", False):
            import webview  # noqa: F401  (в exe окно должно быть своё)
        srv, url, token = serve(a, open_window=False)
        import urllib.request
        req = urllib.request.Request(url.split("?")[0] + "api/state", headers={"X-Token": token})
        assert json.loads(urllib.request.urlopen(req, timeout=10).read())["instances"] is not None
        srv.shutdown()
        sys.exit(0)
    serve(App())


if __name__ == "__main__":
    main()
