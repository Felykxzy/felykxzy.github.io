# -*- coding: utf-8 -*-
"""Zeksi Launcher: свой лаунчер Minecraft. Игры, вход (офлайн и Microsoft), каталог Modrinth и CurseForge,
сборка модов по описанию, запуск. Нужен только Python 3.8+ (tkinter входит в установку)."""
import os
import sys
import time
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mc_core as C
import zeksi_modpack as P


# ======================================================================= логика (без окна, её проверяют тесты)
def refresh_account(accounts, auth):
    acc = accounts.current()
    if not acc:
        raise C.LauncherError("Сначала добавь игрока: ник для офлайн или вход через Microsoft.")
    if acc["type"] == "microsoft" and (not acc.get("token") or acc.get("expires", 0) < time.time()):
        if not auth or not acc.get("refresh"):
            raise C.LauncherError("Вход Microsoft устарел. Войди заново.")
        new = auth.refresh(acc["refresh"])
        if new.get("uuid") != acc.get("uuid"):
            raise C.LauncherError("Microsoft вернул другой профиль. Войди заново.")
        if not new.get("refresh"):
            new["refresh"] = acc["refresh"]
        accounts.add(new)
        return new
    return acc


def play(L, I, accounts, auth, name, on_line=None, popen=None, opts=None):
    meta = next((i for i in I.list() if i["name"] == name), None)
    if not meta:
        raise C.LauncherError("Выбери сборку в списке.")
    acc = refresh_account(accounts, auth)
    gd = I.game_dir(name)
    o = opts or {}
    if meta["loader"] in C.LOADERS:
        import mc_extras as X
        issues = X.loader_preflight(I.mods_dir(name), I.mods(name), meta["loader"], minecraft=meta["mc"], loader_version=meta.get("loader_version"))
        hard = [i for i in issues if i["kind"] != "conflicts"]
        if hard:
            raise C.LauncherError("Исправь несовместимые моды перед запуском: " + "; ".join(
                "%s → %s (%s)" % (i["mod"], i["target"], i["required"]) for i in hard[:12]))
    inst = L.install(meta["mc"], None if meta["loader"] == "vanilla" else meta["loader"], gd, meta.get("java_path") or o.get("java_path") or None, loader_version=meta.get("loader_version"))
    if meta["loader"] == "fabric":
        import mc_extras as X
        manifests = X.fabric_manifests(I.mods_dir(name), I.mods(name))
        java_rules = [(j["id"], j["depends"]["java"]) for _, _, j in manifests
                      if isinstance(j.get("depends"), dict) and "java" in j["depends"]]
        if java_rules:
            inst["java"] = L.compatible_java(inst["version"], java_rules, inst["java"],
                                             allow_switch=not bool(meta.get("java_path") or o.get("java_path")))
    L.log("Запускаю игру как %s" % acc["name"])
    import shlex
    try:
        jvm = [x for a in (o.get("jvm_args"), meta.get("jvm_args")) for x in shlex.split(a or "", posix=(os.name != "nt"))]
    except ValueError:
        raise C.LauncherError("В параметрах Java не закрыта кавычка. Проверь поле «Параметры Java».")
    game = []
    if o.get("fullscreen"):
        game += ["--fullscreen"]
    elif o.get("win_w") and o.get("win_h"):
        game += ["--width", str(int(o["win_w"])), "--height", str(int(o["win_h"]))]
    if o.get("join"):
        import mc_extras as X
        game += X.join_args(meta["mc"], o["join"])
    return L.launch(inst, acc, gd, meta.get("mem", 4096), on_line, popen, extra_jvm=jvm, extra_game=game)


def record_meta(I, name, mods):
    """Запоминаем, какой файл какому моду принадлежит (для списка и обновлений)."""
    def put(d):
        for m in mods:
            d[m["filename"]] = {"title": m["title"], "src": m.get("src", ""), "pid": m.get("pid", ""), "version_id": m.get("version_id")}
    I.edit_meta(name, put)


def add_one_mod(I, net, name, source, item, log, version_id=None, replace_file=None):
    meta = next((i for i in I.list() if i["name"] == name), None)
    if not meta:
        raise C.LauncherError("Выбери сборку на вкладке «Игры».")
    if meta["loader"] == "vanilla":
        raise C.LauncherError("В чистой игре без загрузчика моды не работают. Создай сборку с Fabric.")
    b = P.Builder(net, meta["mc"], meta["loader"], log, base_opt=False)
    if source == "CurseForge":
        ok = b.add_cf(item, "ты выбрал", file_id=version_id)
    else:
        ok = b.add_mr(item["id"], item["title"], "ты выбрал", version_id=version_id)
    if not ok or not b.mods:
        if b.manual:
            raise C.LauncherError("Автор запретил скачивание программами. Ссылка: %s" % b.manual[0]["link"])
        raise C.LauncherError("Для Minecraft %s и %s у этого мода нет версии." % (meta["mc"], meta["loader"]))
    install_mod_transaction(I, name, b, meta, source, str(item["id"]), replace_file)
    return [m["title"] for m in b.mods]


def install_mod_transaction(I, name, builder, instance, source, pid, replace_file=None, required_dep=None):
    """Stage the candidate files; reject newly introduced Fabric errors; keep rollback copies."""
    import json
    import shutil
    import tempfile
    import mc_extras as X
    md = I.mods_dir(name)
    os.makedirs(md, exist_ok=True)
    mp = os.path.join(I.path(name), "mods-meta.json")
    try:
        with open(mp, encoding="utf-8") as f:
            oldmeta = json.load(f)
    except (OSError, ValueError):
        oldmeta = {}
    def valid_file(fn):
        return isinstance(fn, str) and fn == os.path.basename(fn) and "/" not in fn and chr(92) not in fn
    if replace_file:
        if not valid_file(replace_file) or not os.path.isfile(os.path.join(md, replace_file)):
            raise C.LauncherError("Исходный мод не найден.")
        mm = oldmeta.get(replace_file.removesuffix(".disabled"), {})
        if mm.get("src") != source or str(mm.get("pid")) != pid:
            raise C.LauncherError("Источник выбранного мода не совпадает.")
    old_enabled = I.mods(name)
    baseline = X.loader_preflight(md, old_enabled, instance["loader"], minecraft=instance["mc"], loader_version=instance.get("loader_version"))
    def signatures(issues):
        return {(i["kind"], i["mod"], i["target"], i["required"]) for i in issues if i["kind"] != "conflicts"}
    from mc_packs import safe_path
    # Validate every provider filename BEFORE handing it to the downloader.
    candidate_names = [m["filename"] for m in builder.mods]
    if not candidate_names or len({n.casefold() for n in candidate_names}) != len(candidate_names):
        raise C.LauncherError("Нет файлов мода или повторяются их имена.")
    for fn in candidate_names:
        if not valid_file(fn) or not fn.lower().endswith(".jar"):
            raise C.LauncherError("Некорректное имя файла мода.")
        safe_path(md, fn)
    with tempfile.TemporaryDirectory(prefix=".mod-stage-", dir=I.path(name)) as stage:
        target = os.path.join(stage, "mods")
        os.makedirs(target)
        builder.install_to(stage)
        if builder.bad or builder.manual:
            raise C.LauncherError("Не удалось скачать все обязательные файлы: " +
                                  "; ".join("%s (%s)" % x for x in builder.bad) +
                                  "; ".join(m["title"] for m in builder.manual))
        # Replace known files from the same provider/project, never guess from filename alone.
        newfiles = {m["filename"]: m for m in builder.mods}
        remove = set()
        for fn in os.listdir(md):
            if not fn.lower().endswith((".jar", ".jar.disabled")):
                continue
            mm = oldmeta.get(fn.removesuffix(".disabled"), {})
            for m in builder.mods:
                if mm.get("src") == m.get("src") and mm.get("pid") and str(mm["pid"]) == str(m.get("pid")):
                    remove.add(fn)
            if fn in newfiles:
                if fn not in remove:
                    with open(os.path.join(md, fn), "rb") as f:
                        ok, _ = P.check_bytes(f.read(), newfiles[fn])
                    if not ok:
                        raise C.LauncherError("Файл с таким именем уже существует: " + fn)
                remove.add(fn)
        if replace_file:
            remove.add(replace_file)
        # Locks protect against both direct replacement and indirect dependency updates.
        locked = set(instance.get("locked_mods") or [])
        for fn in sorted(remove):
            base = fn.removesuffix(".disabled")
            if base not in locked:
                continue
            if fn in old_enabled and fn in newfiles and C.sha1_file(os.path.join(md, fn)) == C.sha1_file(os.path.join(target, fn)) and fn != replace_file:
                del newfiles[fn]
                remove.discard(fn)
                continue
            raise C.LauncherError("Мод заблокирован: " + base + ". Сначала сними блокировку обновлений.")
        if required_dep:
            # Repair is additive: never replace, enable, or downgrade an existing mod.
            for fn in sorted(remove):
                if fn not in newfiles or fn not in old_enabled:
                    raise C.LauncherError("Исправление требует замены установленного мода: " + fn)
                with open(os.path.join(md, fn), "rb") as f:
                    ok, _ = P.check_bytes(f.read(), newfiles[fn])
                if not ok:
                    raise C.LauncherError("Исправление требует другой версии: " + fn)
                del newfiles[fn]
            remove.clear()
        # Keep disabled replacements disabled; dependencies remain enabled.
        disabled = bool(replace_file and replace_file.endswith(".disabled"))
        names = {fn: fn + ".disabled" if disabled and m.get("src") == source and str(m.get("pid")) == pid else fn
                 for fn, m in newfiles.items()}
        proposed = os.path.join(stage, "proposed")
        os.makedirs(proposed)
        for fn in old_enabled:
            if fn not in remove:
                try:
                    os.link(os.path.join(md, fn), os.path.join(proposed, fn))
                except OSError:
                    shutil.copy2(os.path.join(md, fn), os.path.join(proposed, fn))
        for fn, dest in names.items():
            if not valid_file(fn) or not os.path.isfile(os.path.join(target, fn)):
                raise C.LauncherError("Некорректный файл мода.")
            if dest.endswith(".jar"):
                shutil.copy2(os.path.join(target, fn), os.path.join(proposed, dest))
        if required_dep:
            supplied = set()
            existing_ids = set()
            for fn in old_enabled:
                info = X.read_mod(os.path.join(md, fn))
                if info and info["id"]:
                    existing_ids.add(info["id"])
            for fn in newfiles:
                info = X.read_mod(os.path.join(target, fn))
                if info:
                    if info["id"] and info["id"] in existing_ids:
                        raise C.LauncherError("Исправление создаёт дубликат мода: " + info["id"])
                    if info["id"]:
                        existing_ids.add(info["id"])
                    supplied.update([info["id"]] + info["provides"])
            if required_dep not in supplied:
                raise C.LauncherError("Скачанный мод не содержит зависимость: " + required_dep)
            graph = X.mod_graph(proposed, sorted(os.listdir(proposed)))
            if any(required_dep in g["missing"] for g in graph.values()):
                raise C.LauncherError("Зависимость всё ещё отсутствует: " + required_dep)
        if instance["loader"] in C.LOADERS:
            after = X.loader_preflight(proposed, os.listdir(proposed), instance["loader"], minecraft=instance["mc"], loader_version=instance.get("loader_version"))
            introduced = signatures(after) - signatures(baseline)
            if introduced:
                raise C.LauncherError("Установка создаёт новые конфликты: " +
                                      "; ".join("%s → %s (%s)" % (m, t, r) for _, m, t, r in sorted(introduced)))
        getattr(builder.net, "check_cancel", lambda: None)()
        backup_root = os.path.join(I.path(name), "mod-backups")
        os.makedirs(backup_root, exist_ok=True)
        backup = tempfile.mkdtemp(prefix="mods-", dir=backup_root)
        moved, installed = [], []
        try:
            if remove:
                with open(os.path.join(backup, "mods-meta.json"), "w", encoding="utf-8") as f:
                    json.dump(oldmeta, f, ensure_ascii=False, indent=2)
            for fn in sorted(remove):
                os.replace(os.path.join(md, fn), os.path.join(backup, fn))
                moved.append(fn)
            for fn, dest in names.items():
                if os.path.exists(os.path.join(md, dest)):
                    raise C.LauncherError("Файл уже существует: " + dest)
                os.replace(os.path.join(target, fn), os.path.join(md, dest))
                installed.append(dest)
            updated = {fn: v for fn, v in oldmeta.items() if fn not in {x.removesuffix(".disabled") for x in remove}}
            for fn, m in newfiles.items():
                updated[fn] = {k: m.get(k) for k in ("title", "src", "pid", "version_id")}
            tempmeta = os.path.join(stage, "mods-meta.json")
            with open(tempmeta, "w", encoding="utf-8") as f:
                json.dump(updated, f, ensure_ascii=False, indent=2)
            if moved:
                with open(os.path.join(backup, "transaction.json"), "w", encoding="utf-8") as f:
                    json.dump({"before": oldmeta, "after": updated,
                               "removed": {fn: C.sha1_file(os.path.join(backup, fn)) for fn in moved},
                               "installed": {fn: C.sha1_file(os.path.join(md, fn)) for fn in installed}},
                              f, ensure_ascii=False, indent=2)
            os.replace(tempmeta, mp)
        except Exception:
            journal = os.path.join(backup, "transaction.json")
            if os.path.isfile(journal):
                os.remove(journal)
            for fn in installed:
                os.remove(os.path.join(md, fn))
            for fn in moved:
                os.replace(os.path.join(backup, fn), os.path.join(md, fn))
            raise
        if not moved:
            os.rmdir(backup)


def mod_restore_points(I, name):
    root = os.path.join(I.path(name), "mod-backups")
    if not os.path.isdir(root):
        return []
    return sorted((n for n in os.listdir(root) if n.startswith("mods-") and
                   os.path.isfile(os.path.join(root, n, "transaction.json"))),
                  key=lambda n: os.path.getmtime(os.path.join(root, n, "transaction.json")), reverse=True)


def restore_mod_transaction(I, name, point):
    """Undo a recorded replacement only if the current files still match it."""
    import json, tempfile, shutil
    from mc_packs import safe_path
    if point not in mod_restore_points(I, name):
        raise C.LauncherError("Точка восстановления не найдена.")
    root = os.path.join(I.path(name), "mod-backups")
    backup = safe_path(root, point)
    md = I.mods_dir(name)
    mp = os.path.join(I.path(name), "mods-meta.json")
    journal = os.path.join(backup, "transaction.json")
    with open(journal, encoding="utf-8") as f:
        t = json.load(f)
    with open(mp, encoding="utf-8") as f:
        if json.load(f) != t["after"]:
            raise C.LauncherError("После обновления список модов изменился. Сначала откати более поздние изменения.")
    def verify(base, files):
        for fn, digest in files.items():
            if os.path.basename(fn) != fn or chr(92) in fn or not fn.lower().endswith((".jar", ".jar.disabled")):
                raise C.LauncherError("Некорректное имя в точке восстановления.")
            p = safe_path(base, fn)
            if not os.path.isfile(p) or C.sha1_file(p) != digest:
                raise C.LauncherError("Файл изменён или отсутствует: " + fn)
    verify(md, t["installed"])
    verify(backup, t["removed"])
    for fn in t["removed"]:
        if os.path.exists(safe_path(md, fn)) and fn not in t["installed"]:
            raise C.LauncherError("Существующий файл нельзя заменить: " + fn)
    # Preserve the newer files for manual recovery, never delete them outright.
    undo = tempfile.mkdtemp(prefix="before-undo-", dir=root)
    moved, restored = [], []
    try:
        for fn in t["installed"]:
            os.replace(safe_path(md, fn), safe_path(undo, fn))
            moved.append(fn)
        for fn in t["removed"]:
            shutil.copy2(safe_path(backup, fn), safe_path(md, fn))
            restored.append(fn)
        with open(os.path.join(undo, "mods-meta.json"), "w", encoding="utf-8") as f:
            json.dump(t["after"], f, ensure_ascii=False, indent=2)
        fd, tmp = tempfile.mkstemp(prefix=".restore-meta-", dir=I.path(name))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(t["before"], f, ensure_ascii=False, indent=2)
            os.replace(tmp, mp)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    except Exception:
        for fn in restored:
            os.remove(safe_path(md, fn))
        for fn in moved:
            os.replace(safe_path(undo, fn), safe_path(md, fn))
        raise
    # The changed metadata/hashes also prevent reapplying this point if rename fails.
    os.replace(journal, os.path.join(backup, "restored.json"))
    return undo


def new_instance(I, net, name, mc, loader, wish, size, base, log, ai_key="", ai_model="", per=3):
    """Создаёт сборку. Если есть описание, подбирает и скачивает моды. Возвращает имя сборки и отчёт."""
    real = I.create(name, mc, loader)
    report = ""
    wish = (wish or "").strip()
    if wish and loader != "vanilla":
        if ai_key:
            log("ИИ подбирает моды…")
            wish, note = P.ai_pick(net, P.clean_key(ai_key), ai_model or "openai/gpt-4o-mini", wish, mc, loader, 12 if not size else min(30, size // 4 + 8))
            log("ИИ: %s" % (note or wish))
        b = P.Builder(net, mc, loader, log, per, target=0 if ai_key else size, base_opt=base)
        # AI names are a curated list, not permission to fill the pack with unrelated mods.
        if ai_key:
            _, names = P.parse_wish(wish)
            for mod_name in names:
                b.add_by_name(mod_name, "предложено ИИ")
        else:
            b.build(wish)
        if b.mods:
            _, _, report = b.install_to(I.game_dir(real))
            bad = {t for t, _ in b.bad}
            record_meta(I, real, [m for m in b.mods if m["title"] not in bad])
        else:
            log("Моды не нашлись. Сборка создана пустой, их можно добавить на вкладке «Моды».")
    if loader in C.LOADERS:
        import mc_extras as X
        issues = X.loader_preflight(I.mods_dir(real), I.mods(real), loader, minecraft=mc)
        hard = [i for i in issues if i["kind"] != "conflicts"]
        if hard:
            warning = "Сборка скачана, но требует исправлений: " + "; ".join(
                "%s: %s %s" % (i["mod"], i["target"], i["required"]) for i in hard[:20])
            log(warning)
            report = (report or "") + "\n" + warning
    return real, report


# ======================================================================= окно
BG, CARD, FIELD, LINE = P.BG, P.CARD, P.FIELD, P.LINE
INK, MUT, GREEN, GREEN_H, DIA = P.INK, P.MUT, P.GREEN, P.GREEN_H, P.VIOLET
MONO, F = P.MONO, "Segoe UI"


def gui():
    import queue
    import threading
    import tkinter as tk
    from tkinter import messagebox, ttk

    cfg = P.load_cfg()
    root_dir = cfg.get("launcher_root") or C.default_root()
    q = queue.Queue()
    win = tk.Tk()
    win.title("Zeksi Launcher")
    win.configure(bg=BG)
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    ww, wh = min(960, sw - 40), min(720, sh - 90)       # чтобы окно влезало и на маленький экран
    win.geometry("%dx%d+%d+%d" % (ww, wh, max(0, (sw - ww) // 2), max(0, (sh - wh) // 2 - 20)))
    win.minsize(min(860, ww), min(600, wh))

    st = ttk.Style()
    try:
        st.theme_use("clam")
    except Exception:
        pass
    st.configure("TCombobox", fieldbackground=FIELD, background=FIELD, foreground=INK, arrowcolor=GREEN, bordercolor=LINE, lightcolor=FIELD, darkcolor=FIELD, padding=6)
    st.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", INK)])
    st.configure("Green.Horizontal.TProgressbar", thickness=16, troughcolor="#10162a", background=GREEN, bordercolor=LINE, lightcolor="#8cf05a", darkcolor="#3a9a25")
    win.option_add("*TCombobox*Listbox.background", FIELD)
    win.option_add("*TCombobox*Listbox.foreground", INK)

    def put(x):
        q.put(x)

    L = C.Launcher(root=root_dir, log=lambda s: put(("log", s)), progress=lambda d, t, lb: put(("prog", d, t, lb)))
    I = C.Instances(L.inst_dir)
    A = C.Accounts(root_dir)

    def net():
        return P.Net(cfg.get("cf_key", ""))

    def auth():
        return C.MicrosoftAuth(cfg.get("ms_client_id", ""))

    # ---- мелкие виджеты
    class Btn(tk.Label):
        def __init__(self, parent, text, cmd, primary=False):
            self.bg = GREEN if primary else FIELD
            self.hv = GREEN_H if primary else LINE
            self.fg = "#07210f" if primary else INK
            tk.Label.__init__(self, parent, text=text, bg=self.bg, fg=self.fg, font=(F, 11, "bold"), padx=14, pady=8, cursor="hand2",
                              relief="raised", bd=3, highlightthickness=2, highlightbackground=LINE)
            self.cmd, self.on = cmd, True
            self.bind("<Enter>", lambda e: self.on and self.config(bg=self.hv))
            self.bind("<Leave>", lambda e: self.config(bg=self.bg if self.on else LINE, relief="raised"))
            self.bind("<ButtonPress-1>", lambda e: self.on and self.config(relief="sunken"))

            def rel(e):
                self.config(relief="raised")
                if self.on:
                    self.cmd()
            self.bind("<ButtonRelease-1>", rel)

        def enable(self, v):
            self.on = v
            self.config(bg=self.bg if v else LINE, fg=self.fg if v else MUT)

    def panel(parent, title):
        o = tk.Frame(parent, bg=CARD, highlightthickness=3, highlightbackground=LINE)
        tk.Frame(o, bg=GREEN, height=3).pack(fill="x")
        tk.Label(o, text=title, bg=CARD, fg=INK, font=(MONO, 11, "bold")).pack(anchor="w", padx=12, pady=(8, 2))
        inner = tk.Frame(o, bg=CARD)
        inner.pack(fill="both", expand=True, padx=12, pady=(2, 10))
        return o, inner

    def entry(parent, var=None, width=24, show=None):
        return tk.Entry(parent, textvariable=var, width=width, show=show, bg=FIELD, fg=INK, insertbackground=GREEN, relief="flat",
                        font=(F, 11), highlightthickness=2, highlightbackground=LINE, highlightcolor=GREEN)

    def listbox(parent, height=8):
        fr = tk.Frame(parent, bg=CARD)
        lb = tk.Listbox(fr, height=height, bg="#10162a", fg=INK, selectbackground="#2c5a2a", selectforeground="#fff", activestyle="none",
                        relief="flat", font=(F, 11), highlightthickness=2, highlightbackground=LINE, exportselection=False)
        sb = tk.Scrollbar(fr, command=lb.yview)
        lb.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        lb.pack(side="left", fill="both", expand=True)
        return fr, lb

    def label(parent, text, muted=True, **kw):
        return tk.Label(parent, text=text, bg=CARD, fg=MUT if muted else INK, font=(F, 10), justify="left", **kw)

    # ---- шапка
    hero = tk.Canvas(win, height=74, bg=BG, highlightthickness=0)
    hero.pack(fill="x")

    def draw(e=None):
        w = max(hero.winfo_width(), 900)
        hero.delete("all")
        for i, c in enumerate(["#17335f", "#1d417a", "#244f8f", "#2c5c9e"]):
            hero.create_rectangle(0, i * 12, w, i * 12 + 12, fill=c, outline="")
        hero.create_rectangle(0, 48, w, 56, fill=GREEN, outline="")
        hero.create_rectangle(0, 56, w, 74, fill="#7b4f2e", outline="")
        for x in range(0, w, 32):
            hero.create_rectangle(x, 56, x + 16, 74, fill="#6a4226", outline="")
        hero.create_rectangle(24, 14, 58, 48, fill=GREEN, outline=LINE, width=3)
        hero.create_text(76, 31, text="ZEKSI LAUNCHER", anchor="w", fill="#fff", font=(MONO, 18, "bold"))
        hero.create_rectangle(w - 60, 12, w - 30, 42, fill="#ffe27a", outline="#fff3b0", width=3)
    hero.bind("<Configure>", draw)
    draw()

    body = tk.Frame(win, bg=BG)
    body.pack(fill="both", expand=True, padx=14, pady=8)
    body.columnconfigure(1, weight=1)
    body.rowconfigure(0, weight=1)

    # ---- левая колонка: игрок
    left = tk.Frame(body, bg=BG, width=250)
    left.grid(row=0, column=0, sticky="ns", padx=(0, 10))
    po, pin = panel(left, "ИГРОК")
    po.pack(fill="x")
    acc_var = tk.StringVar()
    acc_box = ttk.Combobox(pin, textvariable=acc_var, state="readonly", width=24)
    acc_box.pack(fill="x", pady=(0, 6))
    nick = tk.StringVar()
    entry(pin, nick, 20).pack(fill="x", pady=(0, 4))
    label(pin, "Ник для игры без входа (офлайн)").pack(anchor="w")

    def refresh_accounts():
        names = ["%s (%s)" % (a["name"], "Microsoft" if a["type"] == "microsoft" else "офлайн") for a in A.list]
        acc_box["values"] = names
        i = A.data.get("selected", 0)
        if names:
            acc_box.current(min(i, len(names) - 1))
        else:
            acc_var.set("")

    def on_acc(e=None):
        A.select(acc_box.current())
    acc_box.bind("<<ComboboxSelected>>", on_acc)

    def add_offline():
        try:
            A.add(C.offline_account(nick.get()))
            refresh_accounts()
        except C.LauncherError as e:
            messagebox.showwarning("Игрок", str(e))

    def ms_login():
        if not cfg.get("ms_client_id"):
            messagebox.showinfo("Вход через Microsoft", "Нужен Client ID приложения. Впиши его на вкладке «Настройки» (как его получить, написано в README). Пока можно играть офлайн.")
            return

        def job():
            a = auth()
            dev = a.start()
            put(("msg", "Вход через Microsoft", "Открою сайт. Введи там код:\n\n%s\n\nПосле входа вернись сюда и подожди." % dev["user_code"]))
            try:
                webbrowser.open(dev.get("verification_uri") or "https://www.microsoft.com/link")
            except Exception:
                pass
            return a.wait(dev)

        def done(acc):
            A.add(acc)
            refresh_accounts()
            put(("log", "Вошёл как %s" % acc["name"]))
        bg(job, done)

    btns = tk.Frame(pin, bg=CARD)
    btns.pack(fill="x", pady=(8, 0))
    Btn(btns, "Добавить офлайн", add_offline).pack(fill="x", pady=2)
    Btn(btns, "Войти через Microsoft", ms_login).pack(fill="x", pady=2)

    def del_acc():
        if A.list:
            A.remove(acc_box.current())
            refresh_accounts()
    Btn(btns, "Убрать игрока", del_acc).pack(fill="x", pady=2)

    # ---- правая часть: вкладки
    right = tk.Frame(body, bg=BG)
    right.grid(row=0, column=1, sticky="nsew")
    right.rowconfigure(1, weight=1)
    right.columnconfigure(0, weight=1)
    tabbar = tk.Frame(right, bg=BG)
    tabbar.grid(row=0, column=0, sticky="w", pady=(0, 6))
    pages, tabbtn = {}, {}

    def show(n):
        for k, f in pages.items():
            f.grid_remove()
            tabbtn[k].config(bg=FIELD, fg=INK)
        pages[n].grid(row=1, column=0, sticky="nsew")
        tabbtn[n].config(bg=GREEN, fg="#07210f")

    for n in ("Игры", "Моды", "Новая сборка", "Настройки"):
        pages[n] = tk.Frame(right, bg=BG)
        b = tk.Label(tabbar, text=n, bg=FIELD, fg=INK, font=(F, 11, "bold"), padx=14, pady=6, cursor="hand2", relief="raised", bd=3)
        b.pack(side="left", padx=(0, 6))
        b.bind("<ButtonRelease-1>", lambda e, n=n: show(n))
        tabbtn[n] = b

    # ======== вкладка «Игры»
    g = pages["Игры"]
    g.rowconfigure(0, weight=1)
    g.columnconfigure(0, weight=1)
    go_o, go_i = panel(g, "МОИ СБОРКИ")
    go_o.grid(row=0, column=0, sticky="nsew")
    fr, inst_lb = listbox(go_i, 10)
    fr.pack(fill="both", expand=True)
    info = label(go_i, "")
    info.pack(anchor="w", pady=(6, 0))
    state = {"proc": None, "names": []}

    def refresh_instances(select=None):
        items = I.list()
        state["names"] = [i["name"] for i in items]
        inst_lb.delete(0, "end")
        for i in items:
            inst_lb.insert("end", "%s    [%s, %s]    модов: %d" % (i["name"], i["mc"], i["loader"], len(I.mods(i["name"]))))
        if select in state["names"]:
            inst_lb.selection_set(state["names"].index(select))
        elif state["names"]:
            inst_lb.selection_set(0)
        refresh_mods()

    def cur():
        s = inst_lb.curselection()
        return state["names"][s[0]] if s and s[0] < len(state["names"]) else None

    play_btn = Btn(go_i, "▶ ИГРАТЬ", lambda: do_play(), primary=True)
    play_btn.pack(side="left", pady=(8, 0))

    def do_play():
        n = cur()
        if not n:
            messagebox.showinfo("Игра", "Сначала создай сборку на вкладке «Новая сборка».")
            return
        if state["proc"] and state["proc"].poll() is None:
            messagebox.showinfo("Игра", "Игра уже запущена.")
            return
        play_btn.enable(False)

        def job():
            return play(L, I, A, auth(), n, lambda s: put(("game", s)))

        def done(proc):
            state["proc"] = proc
            put(("log", "Игра запущена. Окно появится через несколько секунд."))
        bg(job, done, after=lambda: play_btn.enable(True))

    def open_folder():
        n = cur()
        if n:
            d = I.game_dir(n)
            try:
                if os.name == "nt":
                    os.startfile(d)
                else:
                    import subprocess
                    subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", d])
            except Exception as e:
                messagebox.showinfo("Папка", d)
    Btn(go_i, "Открыть папку", open_folder).pack(side="left", padx=8, pady=(8, 0))

    def del_inst():
        n = cur()
        if n and messagebox.askyesno("Удалить", "Удалить сборку «%s» вместе с её модами и мирами?" % n):
            try:
                I.delete(n)
            except Exception as e:
                messagebox.showwarning("Удалить", str(e))
            refresh_instances()
    Btn(go_i, "Удалить", del_inst).pack(side="left", pady=(8, 0))

    # ======== вкладка «Моды»
    m = pages["Моды"]
    m.columnconfigure(0, weight=1)
    m.rowconfigure(0, weight=3)
    m.rowconfigure(1, weight=2)
    so, si = panel(m, "КАТАЛОГ: MODRINTH И CURSEFORGE")
    so.grid(row=0, column=0, sticky="nsew")
    top = tk.Frame(si, bg=CARD)
    top.pack(fill="x")
    sq = tk.StringVar()
    qe = entry(top, sq, 24)
    qe.pack(side="left", fill="x", expand=True)
    src = ttk.Combobox(top, values=["Modrinth", "CurseForge"], state="readonly", width=11)
    src.set("Modrinth")
    src.pack(side="left", padx=6)
    mfr, res_lb = listbox(si, 7)
    mfr.pack(fill="both", expand=True, pady=6)
    found = []
    pg = {"offset": 0, "total": 0, "q": "", "src": "Modrinth"}

    def search(more=False):
        n = cur()
        if not n:
            messagebox.showinfo("Каталог", "Сначала выбери сборку на вкладке «Игры»: каталог ищет моды под её версию.")
            return
        meta = next(i for i in I.list() if i["name"] == n)
        if meta["loader"] == "vanilla":
            messagebox.showinfo("Каталог", "В чистой игре без загрузчика моды не работают.")
            return
        if not more:
            pg.update(offset=0, q=sq.get(), src=src.get())
            found.clear()
            res_lb.delete(0, "end")

        def job():
            b = P.Builder(net(), meta["mc"], meta["loader"], lambda s: None, base_opt=False)
            if pg["src"] == "CurseForge":
                if not b.cf_ok():
                    raise C.LauncherError("Для CurseForge нужен ключ. Впиши его на вкладке «Настройки».")
                return [{"title": x.get("name", "?"), "downloads": x.get("downloadCount", 0), "cf": x} for x in b.cf_search(pg["q"], 30)], 0
            items, total = b.catalog_page(pg["q"], None, 40, pg["offset"], "downloads" if not pg["q"] else None)
            return items, total

        def done(r):
            items, total = r
            pg["offset"] += len(items)
            pg["total"] = total
            for it in items:
                found.append(it)
                res_lb.insert("end", "%s    (скачиваний: %s)" % (it["title"], P.fmt_num(it.get("downloads", 0))))
            put(("log", "Найдено показано: %d%s" % (len(found), (" из %d" % total) if total else "")))
        bg(job, done)

    Btn(top, "Искать", search).pack(side="left")
    qe.bind("<Return>", lambda e: search())
    low = tk.Frame(si, bg=CARD)
    low.pack(fill="x")

    def add_selected():
        n, s = cur(), res_lb.curselection()
        if not n or not s:
            messagebox.showinfo("Каталог", "Выбери мод в списке.")
            return
        it = found[s[0]]
        bg(lambda: add_one_mod(I, net(), n, pg["src"], it["cf"] if "cf" in it else it, lambda t: put(("log", t))),
           lambda titles: (put(("log", "Добавлено: %s" % ", ".join(titles))), refresh_instances(n)))
    Btn(low, "Добавить в сборку", add_selected, primary=True).pack(side="left")
    Btn(low, "Показать ещё", lambda: search(True)).pack(side="left", padx=8)

    io_, ii = panel(m, "МОДЫ В СБОРКЕ")
    io_.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
    ifr, mods_lb = listbox(ii, 5)
    ifr.pack(fill="both", expand=True)

    def refresh_mods():
        mods_lb.delete(0, "end")
        n = cur()
        for f in (I.mods(n) if n else []):
            mods_lb.insert("end", f)

    def remove_mod():
        n, s = cur(), mods_lb.curselection()
        if n and s:
            I.remove_mod(n, mods_lb.get(s[0]))
            refresh_instances(n)
    Btn(ii, "Убрать выбранный мод", remove_mod).pack(anchor="w", pady=(6, 0))
    inst_lb.bind("<<ListboxSelect>>", lambda e: refresh_mods())

    # ======== вкладка «Новая сборка»
    nw = pages["Новая сборка"]
    no, ni = panel(nw, "НОВАЯ СБОРКА")
    no.pack(fill="both", expand=True)
    row = tk.Frame(ni, bg=CARD)
    row.pack(fill="x")
    name_v = tk.StringVar(value="Моя сборка")
    label(row, "Название").grid(row=0, column=0, sticky="w")
    entry(row, name_v, 22).grid(row=1, column=0, sticky="w", padx=(0, 10))
    label(row, "Версия игры").grid(row=0, column=1, sticky="w")
    mc_box = ttk.Combobox(row, values=["1.21.1", "1.20.1"], width=10)
    mc_box.set(cfg.get("mc", "1.21.1"))
    mc_box.grid(row=1, column=1, padx=(0, 10))
    label(row, "Загрузчик").grid(row=0, column=2, sticky="w")
    ld_box = ttk.Combobox(row, values=["fabric", "quilt", "vanilla"], state="readonly", width=9)
    ld_box.set(cfg.get("loader", "fabric"))
    ld_box.grid(row=1, column=2, padx=(0, 10))
    label(row, "Размер").grid(row=0, column=3, sticky="w")
    sz_box = ttk.Combobox(row, values=[x[0] for x in P.SIZES], state="readonly", width=20)
    sz_box.set(P.SIZES[0][0])
    sz_box.grid(row=1, column=3)
    label(ni, "Опиши словами, что хочешь (магия, шейдеры, оптимизация...) или впиши названия модов через запятую. Можно оставить пустым.").pack(anchor="w", pady=(10, 2))
    wish = tk.Text(ni, height=4, bg=FIELD, fg=INK, insertbackground=GREEN, relief="flat", font=(F, 11), highlightthickness=2, highlightbackground=LINE, wrap="word")
    wish.pack(fill="x")
    wish.insert("1.0", cfg.get("wish", ""))
    use_ai = tk.BooleanVar(value=bool(cfg.get("use_ai")))
    tk.Checkbutton(ni, text="Подобрать с ИИ (нужен ключ OpenRouter на вкладке «Настройки»)", variable=use_ai, bg=CARD, fg=INK, selectcolor="#10162a",
                   activebackground=CARD, activeforeground=INK, font=(F, 10)).pack(anchor="w", pady=(6, 0))
    base_v = tk.BooleanVar(value=cfg.get("base", True))
    tk.Checkbutton(ni, text="Добавить базовую оптимизацию (Sodium, Lithium и похожие)", variable=base_v, bg=CARD, fg=INK, selectcolor="#10162a",
                   activebackground=CARD, activeforeground=INK, font=(F, 10)).pack(anchor="w")

    def load_versions():
        def done(v):
            mc_box["values"] = v[:120]
        bg(lambda: L.release_versions(), done, quiet=True)

    def create():
        loader, mcv = ld_box.get(), mc_box.get().strip()
        if not mcv:
            messagebox.showinfo("Сборка", "Выбери версию игры.")
            return
        size = dict(P.SIZES)[sz_box.get()]
        w = wish.get("1.0", "end").strip()
        key = cfg.get("ai_key", "") if use_ai.get() else ""
        if use_ai.get() and not key:
            messagebox.showinfo("ИИ", "Впиши ключ OpenRouter на вкладке «Настройки».")
            return
        cfg.update(mc=mcv, loader=loader, wish=w, use_ai=use_ai.get(), base=base_v.get())
        P.save_cfg(cfg)
        create_btn.enable(False)

        def job():
            return new_instance(I, net(), name_v.get(), mcv, loader, w, size, base_v.get(), lambda s: put(("log", s)), key, cfg.get("ai_model", ""))

        def done(r):
            n, report = r
            put(("log", "Сборка «%s» готова. Нажми ▶ ИГРАТЬ: игра скачается при первом запуске." % n))
            refresh_instances(n)
            show("Игры")
        bg(job, done, after=lambda: create_btn.enable(True))
    create_btn = Btn(ni, "Создать сборку", create, primary=True)
    create_btn.pack(anchor="w", pady=(12, 0))

    # ======== вкладка «Настройки»
    so2, si2 = panel(pages["Настройки"], "НАСТРОЙКИ")
    so2.pack(fill="both", expand=True)
    vars_ = {}
    fields = [("ms_client_id", "Client ID для входа через Microsoft (не обязателен)", False),
              ("cf_key", "Ключ CurseForge (не обязателен, без него ищем в Modrinth)", True),
              ("ai_key", "Ключ OpenRouter для ИИ (не обязателен)", True),
              ("ai_model", "Модель ИИ", False)]
    for k, t, secret in fields:
        label(si2, t).pack(anchor="w", pady=(6, 0))
        v = tk.StringVar(value=cfg.get(k, "openai/gpt-4o-mini" if k == "ai_model" else ""))
        vars_[k] = v
        entry(si2, v, 56, "•" if secret else None).pack(anchor="w")
    label(si2, "Памяти для игры, МБ").pack(anchor="w", pady=(10, 0))
    mem_v = tk.StringVar(value=str(cfg.get("mem", 4096)))
    entry(si2, mem_v, 10).pack(anchor="w")

    def save_settings():
        for k, v in vars_.items():
            cfg[k] = P.clean_key(v.get()) if k in ("cf_key", "ai_key") else v.get().strip()
        try:
            cfg["mem"] = max(1024, int(mem_v.get()))
        except ValueError:
            cfg["mem"] = 4096
        P.save_cfg(cfg)
        for it in I.list():
            I.update(it["name"], mem=cfg["mem"])
        put(("log", "Настройки сохранены"))
    Btn(si2, "Сохранить", save_settings, primary=True).pack(anchor="w", pady=(12, 0))
    label(si2, "Папка лаунчера: %s" % root_dir).pack(anchor="w", pady=(12, 0))

    # ---- низ: прогресс и журнал
    foot = tk.Frame(win, bg=BG)
    foot.pack(fill="x", padx=14, pady=(0, 10))
    bar = ttk.Progressbar(foot, style="Green.Horizontal.TProgressbar", mode="determinate", maximum=100)
    bar.pack(fill="x")
    plabel = tk.Label(foot, text="", bg=BG, fg=MUT, font=(F, 9), anchor="w")
    plabel.pack(fill="x")
    logw = tk.Text(foot, height=7, bg="#050810", fg="#c9f7d0", relief="flat", font=("Consolas" if os.name == "nt" else "Courier", 9), wrap="word",
                   highlightthickness=2, highlightbackground=LINE)
    logw.pack(fill="x")
    logw.config(state="disabled")

    def addlog(s):
        logw.config(state="normal")
        logw.insert("end", s + "\n")
        if int(logw.index("end-1c").split(".")[0]) > 600:
            logw.delete("1.0", "100.0")
        logw.see("end")
        logw.config(state="disabled")

    # ---- фоновые задачи
    def bg(job, done=None, after=None, quiet=False):
        def run():
            try:
                r = job()
                put(("ok", done, r, after))
            except C.LauncherError as e:
                put(("err", str(e), after))
            except Exception as e:
                put(("err", "Что-то пошло не так: %s" % e, after))
        threading.Thread(target=run, daemon=True).start()

    def pump():
        try:
            while True:
                x = q.get_nowait()
                k = x[0]
                if k == "log":
                    addlog(x[1])
                elif k == "game":
                    addlog("[игра] " + x[1])
                elif k == "prog":
                    bar["value"] = (x[1] * 100.0 / x[2]) if x[2] else 0
                    plabel.config(text="%s: %d из %d" % (x[3], x[1], x[2]))
                elif k == "msg":
                    messagebox.showinfo(x[1], x[2])
                elif k == "ok":
                    if x[3]:
                        x[3]()
                    if x[1]:
                        x[1](x[2])
                elif k == "err":
                    if x[2]:
                        x[2]()
                    addlog("ОШИБКА: " + x[1])
                    messagebox.showwarning("Лаунчер", x[1])
        except queue.Empty:
            pass
        win.after(120, pump)

    refresh_accounts()
    refresh_instances()
    show("Игры")
    if "--tab" in sys.argv and sys.argv.index("--tab") + 1 < len(sys.argv) and sys.argv[sys.argv.index("--tab") + 1] in pages:
        show(sys.argv[sys.argv.index("--tab") + 1])
    load_versions()
    pump()
    addlog("Готово. Создай сборку на вкладке «Новая сборка», добавь игрока слева и нажми ▶ ИГРАТЬ.")
    win.mainloop()


if __name__ == "__main__":
    if "--selftest" in sys.argv:      # проверка сборки exe: всё ли на месте
        import tkinter  # noqa: F401
        sys.exit(0)
    gui()
