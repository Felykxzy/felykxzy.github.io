# -*- coding: utf-8 -*-
"""Проверка движка приложения: безопасность, сборки, игроки, моды, копии миров."""
import io, json, os, sys, tempfile, time, urllib.request, urllib.error, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mc_core as C, zeksi_app as Z, zeksi_modpack as P

BIN = io.BytesIO()
with zipfile.ZipFile(BIN, "w") as z: z.writestr("fabric.mod.json", json.dumps({"schemaVersion":1,"id":"sodium","version":"1"}))
MODB = BIN.getvalue()
import hashlib
SHA = hashlib.sha1(MODB).hexdigest()
class FakeNet(P.Net):
    def json(self, url, headers=None):
        F = lambda n: [{"primary": True, "filename": n + ".jar", "url": "https://m/" + n, "hashes": {"sha1": SHA}, "size": len(MODB)}]
        if "/search" in url: return {"hits": [{"project_id": "P1", "title": "Sodium", "downloads": 5, "description": "fast", "icon_url": ""}], "total_hits": 1}
        if "/project/P1/version" in url: return [{"version_type": "release", "files": F("sodium-NEW" if getattr(self, "new", False) else "sodium"), "dependencies": []}]
        return {}
    def bytes(self, url): return MODB
net = FakeNet("")

with tempfile.TemporaryDirectory() as td:
    def offline(url): raise IOError("нет сети в тесте")
    app = Z.App(root=td, net_factory=lambda: net, launcher_fetch=offline)
    srv, url, token = Z.serve(app, open_window=False)
    base = url.split("?")[0]
    def call(path, data=None, tok=token, host=None):
        h = {"X-Token": tok} if tok else {}
        if host: h["Host"] = host
        if data is not None: h["Content-Type"] = "application/json"
        import urllib.parse as UP
        req = urllib.request.Request(base.rstrip("/") + UP.quote(path, safe="/?&=:"), data=json.dumps(data).encode() if data is not None else None, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=10) as r: return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")
    def wait_idle():
        for _ in range(200):
            if not call("/api/events?since=0")[1]["busy"]: return
            time.sleep(0.05)
        raise AssertionError("задача зависла")
    # безопасность
    assert call("/api/state", tok="bad")[0] == 403 and call("/api/state", tok=None)[0] == 403
    assert call("/api/state", host="evil.com")[0] == 403
    try: urllib.request.urlopen(base, timeout=5); assert 0
    except urllib.error.HTTPError as e: assert e.code == 403          # страница без токена не открывается
    assert ("var TOKEN=\"" + token + "\"").encode() in urllib.request.urlopen(url, timeout=5).read()
    try: urllib.request.urlopen(base + "../x", timeout=5)
    except Exception: pass
    # сборки
    st, d = call("/api/create", {"name": "Тест", "mc": "1.21.1", "loader": "fabric", "wish": "sodium", "size": 0, "base": False}); assert st == 200, d
    wait_idle()
    s = call("/api/state")[1]; assert [i["name"] for i in s["instances"]] == ["Тест"] and s["instances"][0]["mods"] == 1, s
    inst = call("/api/instance?name=Тест")[1]
    assert inst["mods"][0]["title"] == "Sodium" and inst["mods"][0]["src"] == "Modrinth", inst
    assert call("/api/create", {"name": "x", "mc": "", "loader": "fabric"})[0] == 400
    assert call("/api/create", {"name": "x", "mc": "1.21.1", "loader": "fabric", "ai": True})[0] == 400
    # поиск и добавление
    r = call("/api/search?instance=Тест&q=sodium&source=Modrinth")[1]; assert r["items"][0]["title"] == "Sodium"
    assert call("/api/search?instance=Тест&q=x&source=CurseForge")[0] == 400
    call("/api/mod/add", {"instance": "Тест", "source": "Modrinth", "id": "P1", "title": "Sodium2"}); wait_idle()
    # обновления
    net.new = True
    call("/api/updates/check", {"name": "Тест"}); wait_idle()
    upd = call("/api/instance?name=Тест")[1]["updates"]; assert upd and upd[0]["new"] == "sodium-NEW.jar", upd
    call("/api/updates/apply", {"name": "Тест"}); wait_idle()
    files = [m["file"] for m in call("/api/instance?name=Тест")[1]["mods"]]; assert "sodium-NEW.jar" in files and "sodium.jar" not in files, files
    call("/api/mod/remove", {"name": "Тест", "file": "sodium-NEW.jar"}); assert call("/api/instance?name=Тест")[1]["mods"] == []
    assert call("/api/mod/remove", {"name": "Тест", "file": "../x"})[0] == 400
    # копия миров
    assert call("/api/backup", {"name": "Тест"})[0] == 400
    os.makedirs(os.path.join(app.I.game_dir("Тест"), "saves", "Мир1")); open(os.path.join(app.I.game_dir("Тест"), "saves", "Мир1", "level.dat"), "w").write("x")
    call("/api/backup", {"name": "Тест"}); wait_idle()
    bk = call("/api/instance?name=Тест")[1]["backups"]; assert len(bk) == 1 and zipfile.ZipFile(os.path.join(app.I.path("Тест"), "backups", bk[0])).namelist() == ["Мир1/level.dat"]
    # игроки
    call("/api/account", {"action": "offline", "name": "Zeksi"}); assert call("/api/account", {"action": "offline", "name": "ab"})[0] == 400
    assert call("/api/state")[1]["accounts"][0]["name"] == "Zeksi"
    assert call("/api/account", {"action": "ms"})[0] == 400                 # без Client ID честно говорит
    # настройки: ключи наружу не отдаются
    call("/api/settings", {"cf_key": "SECRET", "mem": 6144}); s = call("/api/state")[1]["settings"]
    assert s["has_cf"] and s["mem"] == 6144 and "SECRET" not in json.dumps(call("/api/state")[1])
    call("/api/mem", {"name": "Тест", "mem": 8192}); assert call("/api/instance?name=Тест")[1]["meta"]["mem"] == 8192
    # игра без игрока
    assert call("/api/play", {"name": "Тест"})[0] == 200; wait_idle()
    assert any("игрока" in l["text"] or "Не скачалось" in l["text"] or "Не нашёл" in l["text"] or l["kind"] == "err" for l in call("/api/events?since=0")[1]["lines"])
    # удаление
    assert call("/api/delete", {"name": "Тест"})[0] == 200 and call("/api/state")[1]["instances"] == []
    srv.shutdown()
print("приложение: движок проверен")
