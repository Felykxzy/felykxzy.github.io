# -*- coding: utf-8 -*-
"""Проверка: перенос папки данных, копия сборки, статистика, ярлык, тихая проверка обновлений."""
import hashlib, json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mc_core as C, mc_extras as X, zeksi_app as Z, zeksi_modpack as P

class FakeNet(P.Net):
    def json(self, url, headers=None): return {}
    def bytes(self, url): return b""

def wait_idle(app):
    for _ in range(200):
        if not app.events(0)["busy"]: return
        time.sleep(0.03)
    raise AssertionError("задача зависла")

with tempfile.TemporaryDirectory() as td:
    # перенос папки данных: старая переезжает целиком, если новой ещё нет
    old, new = os.path.join(td, "ZeksiLauncher"), os.path.join(td, "Torchlight")
    os.makedirs(os.path.join(old, "instances", "A")); open(os.path.join(old, "instances", "A", "x.txt"), "w").write("1")
    assert C.move_old_root(old, new) == new and not os.path.exists(old) and os.path.isfile(os.path.join(new, "instances", "A", "x.txt"))
    assert C.move_old_root(old, new) == new                       # старой уже нет
    os.makedirs(old); assert C.move_old_root(old, new) == new and os.path.isdir(old)   # новая есть: старую не трогаем
    # копия сборки
    app = Z.App(root=os.path.join(td, "r"), net_factory=lambda: FakeNet(""), launcher_fetch=lambda u: (_ for _ in ()).throw(IOError("нет сети")))
    n = app.I.create("Магия", "1.21.1", "fabric")
    open(os.path.join(app.I.mods_dir(n), "a.jar"), "wb").write(b"x")
    os.makedirs(os.path.join(app.I.path(n), "backups")); open(os.path.join(app.I.path(n), "backups", "b.zip"), "wb").write(b"z")
    app.I.update(n, played=500, last_played=99)
    app.duplicate(n); wait_idle(app)
    names = sorted(i["name"] for i in app.I.list()); assert names == ["Магия", "Магия копия"], names
    cp = app.meta("Магия копия")
    assert cp["played"] == 0 and cp["last_played"] == 0 and cp["mc"] == "1.21.1" and app.I.mods("Магия копия") == ["a.jar"]
    assert not os.path.exists(os.path.join(app.I.path("Магия копия"), "backups"))
    app.duplicate(n, "Магия копия"); wait_idle(app); assert "Магия копия (2)" in [i["name"] for i in app.I.list()]
    assert app.meta(n)["played"] == 500
    try: app.duplicate("нет"); assert 0
    except C.LauncherError: pass
    # статистика
    r = app.root; now = int(time.mktime((2026, 11, 20, 15, 0, 0, 0, 0, -1)))
    X.record_session(r, n, now - 3600, 1800); X.record_session(r, n, now - 86400 * 2, 600); X.record_session(r, "Другая", now - 86400 * 40, 7200); X.record_session(r, n, now, 0)
    s = X.stats(r, [{"name": n, "played": 2400}, {"name": "Пустая", "played": 0}, {"name": "Б", "played": 800}], now=now)
    assert s["sessions"] == 3 and s["longest"] == 7200 and s["total"] == 3200 and s["week"] == 2400, s
    assert [x["name"] for x in s["by_instance"]] == [n, "Б"] and s["by_instance"][0]["pct"] == 75
    assert len(s["days"]) == 14 and s["days"][-1]["secs"] == 1800 and sum(x["secs"] for x in s["days"]) == 2400
    assert X.stats(os.path.join(td, "пусто"), [], now=now)["total"] == 0
    assert app.stats()["total"] >= 500
    # ярлык (Linux/macOS: файл на «рабочем столе»)
    os.environ["ZEKSI_DESKTOP"] = os.path.join(td, "Desktop")
    path = app.shortcut(n)["path"]; txt = open(path, encoding="utf-8").read()
    assert os.path.isfile(path) and "--play" in txt and "Магия" in txt and "zeksi_qt.py" in txt, txt
    p2 = X.make_shortcut('Моя "крутая" $сборка', ["/opt/T orchlight/Torchlight"]); t2 = open(p2, encoding="utf-8").read()
    assert "\\$сборка" in t2 or ".command" in p2 or ".bat" in p2, t2
    # тихая проверка обновлений ничего не пишет, если всё свежее; не мешает занятому лаунчеру
    app.busy = "что-то"; assert app.check_updates(n, quiet=True)["skipped"]; app.busy = ""
    before = len(app.events(0)["lines"]); app.check_updates(n, quiet=True); wait_idle(app)
    assert len(app.events(0)["lines"]) == before, app.events(0)["lines"][before:]
    app.check_updates(n); wait_idle(app); assert "свежие" in app.events(0)["lines"][-1]["text"]
print("копия сборки, статистика, ярлык, перенос папки и тихая проверка модов проверены")
