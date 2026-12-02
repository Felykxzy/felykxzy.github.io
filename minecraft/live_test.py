# -*- coding: utf-8 -*-
"""Живая проверка: настоящая игра с настоящими серверами Mojang, Fabric, Forge, NeoForge и Modrinth.
Запускается только в GitHub Actions (там есть интернет и виртуальный экран). Отчёт: live-report/report.md"""
import os, re, sys, tempfile, time, traceback, json, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mc_core as C, mc_update as UPD, zeksi_app as Z

OUT = os.environ.get("LIVE_OUT", "live-report")
os.makedirs(OUT, exist_ok=True)
ROOT = tempfile.mkdtemp(prefix="tl-live-")
app = Z.App(root=ROOT)
app.A.add(C.offline_account("Tester"))
rows = []


def note(s):
    print(s, flush=True)


def wait_idle(limit=1500):
    t = time.time()
    while time.time() - t < limit:
        if not app.events(0)["busy"]:
            return
        time.sleep(1)
    raise RuntimeError("задача не закончилась за %d с: %s" % (limit, app.events(0)["busy"]))


def last_lines(n=25):
    return " | ".join(l["text"] for l in app.events(0)["lines"][-n:])


def game_text(name):
    out = "\n".join(app.gamelog.get(name, []))
    lp = os.path.join(app.I.game_dir(name), "logs", "latest.log")
    if os.path.isfile(lp):
        out += "\n" + open(lp, encoding="utf-8", errors="replace").read()
    return out


def launch(name, markers, render="Backend library|LWJGL version|Created: \\d+x\\d+", limit=480):
    """Запускаем, ждём строку из markers (обязательно) и строку про картинку (по желанию), потом останавливаем."""
    for old in (os.path.join(app.I.game_dir(name), "logs", "latest.log"),):
        try:
            os.remove(old)                  # иначе прочтём журнал прошлого запуска
        except OSError:
            pass
    app.play(name)
    wait_idle()
    t0 = time.time()
    seen_m = seen_r = False
    while time.time() - t0 < limit:
        txt = game_text(name)
        seen_m = bool(re.search(markers, txt))
        seen_r = bool(re.search(render, txt))
        if seen_m and seen_r:
            # Capture a real virtual display frame, without claiming the main menu loaded.
            time.sleep(3)
            break
        if not app.running(name):
            break
        time.sleep(2)
    txt = game_text(name)
    seen_m = bool(re.search(markers, txt))
    seen_r = bool(re.search(render, txt))
    alive = app.running(name)
    if alive:
        try:
            shot = os.path.join(OUT, "game-%s.png" % re.sub(r"\W", "_", name))
            subprocess.run(["scrot", "-o", shot], check=True, timeout=15,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            note("Screenshot unavailable: " + name)
        app.stop(name)
        for _ in range(30):
            if not app.running(name):
                break
            time.sleep(1)
    open(os.path.join(OUT, "game-%s.log" % re.sub(r"\W", "_", name)), "w", encoding="utf-8").write(txt[-12000:])
    tail = " | ".join(txt.strip().splitlines()[-6:])
    if not seen_m:
        crash = app.crash.get(name)
        raise RuntimeError("не дошла до загрузки игры. Хвост журнала: %s. Разбор: %s" % (tail, crash))
    if not seen_r or not alive:
        raise RuntimeError("Не подтверждена инициализация графики или игра завершилась: " + tail)
    return "Подтверждены маркеры загрузки и графики; процесс был активен до остановки (не проверка главного меню)"


def step(title, fn):
    t = time.time()
    note("=== %s" % title)
    try:
        res = fn()
        rows.append((title, "ok", str(res or ""), int(time.time() - t)))
    except Exception as e:  # noqa
        traceback.print_exc()
        rows.append((title, "FAIL", "%s: %s | журнал лаунчера: %s" % (type(e).__name__, e, last_lines(12)), int(time.time() - t)))
    note("    -> %s %s" % (rows[-1][1], rows[-1][2][:300]))


def create(name, mc, loader):
    app.create({"name": name, "mc": mc, "loader": loader, "base": False, "size": 0})
    wait_idle()
    assert any(i["name"] == name for i in app.I.list()), "сборка не создалась: " + last_lines(6)
    return name


# 1. Ваниль
def t_vanilla():
    create("Чистая", "1.21.1", "vanilla")
    return launch("Чистая", r"Setting user: Tester|Backend library|Loading for game Minecraft")


# 2. Fabric + Fabric API с Modrinth
def t_fabric():
    create("Фабрик", "1.21.1", "fabric")
    app.add_mod({"instance": "Фабрик", "source": "Modrinth", "id": "fabric-api", "title": "Fabric API"})
    wait_idle()
    mods = app.I.mods("Фабрик")
    assert any("fabric-api" in m.lower() for m in mods), "fabric-api не скачался: %s | %s" % (mods, last_lines(8))
    r = launch("Фабрик", r"Loading Minecraft 1\.21\.1 with Fabric Loader")
    return "моды: %s. %s" % (", ".join(mods), r)


# 3. Выключатель + зависимости на живом моде
def t_toggle():
    fn = [m for m in app.I.mods("Фабрик") if "fabric-api" in m.lower()][0]
    app.toggle_mod("Фабрик", fn, False)
    assert os.path.isfile(os.path.join(app.I.mods_dir("Фабрик"), fn + ".disabled"))
    assert not any("fabric-api" in m.lower() for m in app.I.mods("Фабрик"))
    app.toggle_mod("Фабрик", fn + ".disabled", True)
    info = {m["file"]: m for m in app.instance("Фабрик")["mods"]}
    return "файл %s выключается и включается, зависимостей не хватает: %s" % (fn, info[fn]["missing"])


# 4. Смена версии Fabric 1.21.1 -> 1.20.1 с обновлением модов и запуском
def t_change_version():
    app.change_version("Фабрик", "1.20.1", "fabric")
    wait_idle()
    upd = app.updates.get("Фабрик") or []
    if upd:
        app.apply_updates("Фабрик")
        wait_idle()
    mods = app.I.mods("Фабрик")
    r = launch("Фабрик", r"Loading Minecraft 1\.20\.1 with Fabric Loader")
    return "обновлений для новой версии: %d, моды: %s. %s" % (len(upd), ", ".join(mods), r)


# 4b. Quilt
def t_quilt():
    create("Квилт", "1.21.1", "quilt")
    return launch("Квилт", r"Quilt Loader|Loading Minecraft.*Quilt")


# 5. Forge
def t_forge():
    create("Фордж", "1.20.1", "forge")
    return launch("Фордж", r"Setting user: Tester|Forge mod loading|ModLauncher|fml\.")


# 6. NeoForge
def t_neoforge():
    create("Нео", "1.21.1", "neoforge")
    return launch("Нео", r"Setting user: Tester|NeoForge|ModLauncher|fml\.")


# 7. Экспорт и импорт .mrpack
def t_pack():
    p = os.path.join(OUT, "t.mrpack")
    app.export_pack("Фабрик", p)
    wait_idle()
    assert os.path.getsize(p) > 100, "пустой файл"
    before = {i["name"] for i in app.I.list()}
    app.import_pack(p)
    wait_idle()
    new = {i["name"] for i in app.I.list()} - before
    assert new, "после импорта новой сборки нет: " + last_lines(6)
    m = app.meta(list(new)[0])
    return "экспорт %d КБ, импорт создал «%s» (%s, %s)" % (os.path.getsize(p) // 1024, list(new)[0], m["mc"], m["loader"])


# 8. Каталог готовых сборок: поиск и установка маленькой сборки
catalog_instance = None


def t_catalog():
    global catalog_instance
    r = app.modpack_search({"q": "", "source": "Modrinth"})
    assert r["total"] > 100 and r["items"], "каталог пустой: %s" % r["total"]
    r2 = app.modpack_search({"q": "optimized", "source": "Modrinth"})
    assert r2["items"], "поиск ничего не нашёл"
    pick = next((x for x in r2["items"] if "fabulously" in x["title"].lower()), r2["items"][0])
    before = {i["name"] for i in app.I.list()}
    app.modpack_install({"source": "Modrinth", "id": pick["id"], "title": pick["title"]})
    wait_idle(1700)
    new = {i["name"] for i in app.I.list()} - before
    assert new, "сборка «%s» не установилась: %s" % (pick["title"], last_lines(10))
    n = list(new)[0]
    catalog_instance = n
    return "каталог: %d сборок; «%s» установилась как «%s», модов: %d" % (r["total"], pick["title"], n, len(app.I.mods(n)))


# 8б. Запуск сборки, скачанной из каталога (много модов, новая версия игры)
def t_catalog_launch():
    n = catalog_instance
    assert n, "сборки из каталога нет"
    m = app.meta(n)
    r = launch(n, r"Loading Minecraft \S+ with Fabric Loader|Setting user: Tester", limit=900)
    return "«%s» (%s, %s, модов: %d): %s" % (n, m["mc"], m["loader"], len(app.I.mods(n)), r)


# 9. Копия, ярлык, статистика
def t_misc():
    os.environ["ZEKSI_DESKTOP"] = os.path.join(ROOT, "Desktop")
    app.duplicate("Чистая")
    wait_idle()
    names = [i["name"] for i in app.I.list()]
    assert "Чистая копия" in names, names
    p = app.shortcut("Чистая")["path"]
    st = app.stats()
    return "копия есть, ярлык %s, заходов в статистике: %d, играно %d с" % (os.path.basename(p), st["sessions"], st["total"])


# 10. Проверка обновления лаунчера по настоящему релизу
def t_update():
    import urllib.request, json
    hd = {"User-Agent": "Torchlight"}
    if os.environ.get("GITHUB_TOKEN"):
        hd["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    rel = json.loads(urllib.request.urlopen(urllib.request.Request(UPD.API, headers=hd), timeout=30).read().decode())
    m = re.search(r"build:\s*([0-9a-f]{7,40})", rel.get("body") or "")
    assert m, "в релизе нет строки build: ..."
    names = [a["name"] for a in rel.get("assets", [])]
    need = ["Torchlight-Setup.exe", "Torchlight-mac.zip", "Torchlight-linux.tar.gz"]
    miss = [n for n in need if n not in names]
    assert not miss, "в релизе нет файлов: %s" % miss
    old = UPD.check(fetch=lambda u: json.dumps(rel).encode("utf-8"), build="0" * 40)
    return "релиз build %s, файлы на месте; проверка с «старой» сборкой увидела обновление: %s" % (m.group(1)[:7], bool(old))


for title, fn in (("Ваниль 1.21.1: настоящий запуск", t_vanilla), ("Fabric 1.21.1 + Fabric API с Modrinth", t_fabric),
                  ("Выключатель мода и зависимости", t_toggle), ("Смена версии Fabric 1.21.1 → 1.20.1 и запуск", t_change_version),
                  ("Quilt 1.21.1: настоящий запуск", t_quilt), ("Forge 1.20.1 через установщик", t_forge), ("NeoForge 1.21.1 через установщик", t_neoforge),
                  ("Экспорт и импорт .mrpack", t_pack), ("Каталог готовых сборок", t_catalog), ("Запуск сборки из каталога", t_catalog_launch),
                  ("Копия, ярлык, статистика", t_misc), ("Релиз и проверка обновления лаунчера", t_update)):
    step(title, fn)

with open(os.path.join(OUT, "report.md"), "w", encoding="utf-8") as f:
    f.write("# Zexora AutoTest — живая проверка\n\nКоммит: `%s`\n\n" % os.environ.get("GITHUB_SHA", "local"))
    f.write("Запуск до маркеров графики; не подтверждает вход Microsoft, главное меню или игровой мир.\n\n")
    f.write("| Что | Итог | Минут | Подробности |\n|---|---|---|---|\n")
    for t, s, d, sec in rows:
        f.write("| %s | %s | %.1f | %s |\n" % (t, s, sec / 60.0, d.replace("|", "/").replace("\n", " ")[:900]))
with open(os.path.join(OUT, "report.json"), "w", encoding="utf-8") as f:
    json.dump({"commit": os.environ.get("GITHUB_SHA", "local"), "version": C.LAUNCHER_VERSION,
               "scenarios": [{"name": t, "status": s, "seconds": sec, "details": d[:900]} for t, s, d, sec in rows],
               "screenshots": sorted(n for n in os.listdir(OUT) if n.endswith(".png")),
               "scope": "Graphics initialization, not main menu or gameplay"}, f, ensure_ascii=False, indent=2)
note(open(os.path.join(OUT, "report.md"), encoding="utf-8").read())
sys.exit(1 if any(status != "ok" for _, status, _, _ in rows) else 0)
