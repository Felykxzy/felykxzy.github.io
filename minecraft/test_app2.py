# -*- coding: utf-8 -*-
"""Проверка новых возможностей движка приложения: вылеты, время игры, остановка, серверы, шейдеры, импорт и экспорт."""
import hashlib, io, json, os, sys, tempfile, time, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mc_core as C, zeksi_app as Z, zeksi_modpack as P

PK = b"PK\x03\x04sh"
class FakeNet(P.Net):
    def json(self, url, headers=None):
        if "/search" in url: return {"hits": [{"project_id": "S1", "title": "Тень", "downloads": 1, "description": "d", "icon_url": ""}], "total_hits": 1}
        if "/project/S1/version" in url: return [{"files": [{"primary": True, "filename": "t.zip", "url": "http://m/t", "hashes": {"sha1": hashlib.sha1(PK).hexdigest()}, "size": len(PK)}]}]
        return {}
    def bytes(self, url): return PK

def wait_idle(app):
    for _ in range(200):
        if not app.events(0)["busy"]: return
        time.sleep(0.03)
    raise AssertionError("задача зависла")

class Proc:
    def __init__(self, code=None): self.code, self.term = code, False
    def poll(self): return None if self.code is None and not self.term else (self.code if self.code is not None else 0)
    def wait(self): return self.code
    def terminate(self): self.term = True
    def kill(self): self.term = True

with tempfile.TemporaryDirectory() as td:
    app = Z.App(root=td, net_factory=lambda: FakeNet(""), launcher_fetch=lambda u: (_ for _ in ()).throw(IOError("нет сети")))
    n = app.I.create("Тест", "1.21.1", "fabric")
    # вылет: причина понятна, время игры учтено
    app.gamelog[n] = ["java.lang.OutOfMemoryError: Java heap space"]
    app._watch(n, Proc(1), time.time() - 30)
    d = app.instance(n)
    assert d["crash"]["causes"][0]["code"] == "oom" and 25 <= d["played"] <= 40, d["crash"]
    app.gamelog[n] = []
    app._watch(n, Proc(0), time.time() - 10); assert app.instance(n)["played"] >= 35
    # остановка не считается вылетом
    p = Proc(); app.games[n] = p
    app.crash.pop(n, None)
    app.stop(n); assert p.term and n in app.stopped
    app._watch(n, Proc(143), time.time() - 20); assert app.crash.get(n) is None
    try: app.stop("нет"); assert 0
    except C.LauncherError: pass
    # серверы
    assert app.servers(n) == []
    app.server_add(n, "Мой", "play.a.org:25565"); app.server_add(n, "", "b.org")
    assert [s["ip"] for s in app.instance(n)["servers"]] == ["play.a.org:25565", "b.org"]
    try: app.server_add(n, "x", "b.org"); assert 0
    except C.LauncherError as e: assert "уже есть" in str(e)
    try: app.server_add(n, "x", "bad addr"); assert 0
    except C.LauncherError: pass
    app.server_remove(n, "b.org"); assert len(app.servers(n)) == 1
    # шейдеры
    assert app.pack_search({"instance": n, "kind": "shader"})["items"][0]["title"] == "Тень"
    app.pack_add(n, "shader", "S1", "Тень"); wait_idle(app)
    assert [x["file"] for x in app.instance(n)["shaders"]] == ["t.zip"]
    app.pack_remove(n, "shader", "t.zip"); assert app.instance(n)["shaders"] == []
    # память по числу модов
    open(os.path.join(app.I.mods_dir(n), "a.jar"), "wb").write(b"x")
    m = app.smart_mem(n)["mem"]; assert m >= 2048 and app.meta(n)["mem"] == m
    # экспорт и импорт
    out = os.path.join(td, "x.mrpack")
    app.L.loader_profile = lambda mc, ld: ("fabric-loader-0.16.10-" + mc, {})
    app.export_pack(n, out); wait_idle(app)
    with zipfile.ZipFile(out) as zz: assert zz.testzip() is None
    app.import_pack(out); wait_idle(app)
    assert len(app.I.list()) == 2 and any(i["name"].startswith("Тест (") or i["name"] == "Тест" for i in app.I.list())
    try: app.import_pack(os.path.join(td, "нет.zip")); assert 0
    except C.LauncherError: pass
    assert app.state()["instances"][0]["played"] >= 0
print("приложение: вылеты, остановка, серверы, шейдеры, импорт и экспорт проверены")
