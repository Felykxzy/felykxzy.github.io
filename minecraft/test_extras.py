# -*- coding: utf-8 -*-
"""Проверка дополнений: серверы, пинг, шейдеры, скины, память, разбор вылетов."""
import base64, hashlib, json, os, socket, struct, sys, tempfile, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mc_core as C
import mc_extras as X

with tempfile.TemporaryDirectory() as td:
    # servers.dat: запись, чтение, лишние поля сохраняются
    p = os.path.join(td, "mc", "servers.dat")
    assert X.read_servers(p) == []
    X.write_servers(p, [{"name": "Мой сервер", "ip": "play.test.org"}, {"name": "B", "ip": "1.2.3.4:25570", "raw": {"hidden": (1, 1), "icon": (8, "AAA")}}])
    r = X.read_servers(p)
    assert [(s["name"], s["ip"]) for s in r] == [("Мой сервер", "play.test.org"), ("B", "1.2.3.4:25570")]
    assert r[1]["raw"]["hidden"] == (1, 1) and r[1]["raw"]["icon"] == (8, "AAA")
    X.write_servers(p, r[1:]); assert len(X.read_servers(p)) == 1
    open(p, "wb").write(b"\x0a\x00\x00garbage")
    try: X.read_servers(p); assert 0
    except C.LauncherError: pass
    # адреса
    assert X.split_addr("a.b") == ("a.b", 25565) and X.split_addr("a.b:1234") == ("a.b", 1234)
    for bad in ("", "a b", "a:99999"):
        try: X.split_addr(bad); assert 0
        except C.LauncherError: pass
    assert X.join_args("1.21.1", "a.b:25") == ["--quickPlayMultiplayer", "a.b:25"]
    assert X.join_args("1.20.1", "a.b") == ["--server", "a.b", "--port", "25565"] and X.join_args("1.20.6", "a")[0] == "--quickPlayMultiplayer"
    # пинг настоящим сокетом на локальном «сервере»
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1); port = srv.getsockname()[1]
    def serve():
        c, _ = srv.accept(); c.recv(200)
        j = json.dumps({"version": {"name": "1.21.1"}, "players": {"online": 3, "max": 20}, "description": {"text": "§aПривет", "extra": [{"text": " мир"}]}}).encode()
        pk = b"\x00" + X._vi(len(j)) + j
        c.sendall(X._vi(len(pk)) + pk); c.close()
    threading.Thread(target=serve, daemon=True).start()
    st = X.ping("127.0.0.1:%d" % port)
    assert st["online"] == 3 and st["max"] == 20 and st["motd"] == "Привет мир" and st["version"] == "1.21.1", st
    try: X.ping("127.0.0.1:1", 1); assert 0
    except C.LauncherError as e: assert "не отвечает" in str(e)
    # шейдеры
    MOD = b"PK\x03\x04shader"
    class Net:
        def json(self, url):
            if "/search" in url:
                assert "project_type:shader" in url or "project_type%3Ashader" in url
                return {"hits": [{"project_id": "P1", "title": "Тень", "description": "d", "downloads": 5, "icon_url": None}], "total_hits": 1}
            if "/project/P1/version" in url:
                return [{"files": [{"url": "http://x/s.zip", "filename": "тень 1.0.zip", "primary": True, "hashes": {"sha1": hashlib.sha1(MOD).hexdigest()}, "size": len(MOD)}]}]
            if "/project/P2/version" in url: return []
        def bytes(self, u): return MOD
    r = X.search_packs(Net(), "shader", "1.21.1")
    assert r["total"] == 1 and r["items"][0]["title"] == "Тень"
    gd = os.path.join(td, "g")
    fn = X.install_pack(Net(), "shader", "1.21.1", "P1", "Тень", gd)
    assert os.path.isfile(os.path.join(gd, "shaderpacks", fn)) and [x["file"] for x in X.list_packs(gd, "shader")] == [fn]
    try: X.install_pack(Net(), "shader", "1.21.1", "P2", "Нет", gd); assert 0
    except C.LauncherError as e: assert "нет подходящей" in str(e)
    X.remove_pack(gd, "shader", fn); assert X.list_packs(gd, "shader") == []
# скины
tex = base64.b64encode(json.dumps({"textures": {"SKIN": {"url": "http://s/skin.png", "metadata": {"model": "slim"}}}}).encode()).decode()
def req(url, token=None, data=None, headers=None, method=None):
    if "api.minecraftservices.com/minecraft/profile/skins" in url:
        assert method == "POST" and token == "T" and b'name="variant"' in data and b"slim" in data and headers["Content-Type"].startswith("multipart/form-data"); return b"{}"
    if url.endswith("/minecraft/profile"): return json.dumps({"skins": [{"state": "INACTIVE", "url": "http://s/old.png"}, {"state": "ACTIVE", "url": "http://s/me.png", "variant": "SLIM"}]}).encode()
    if "users/profiles/minecraft/" in url: return json.dumps({"id": "abc"}).encode()
    if "sessionserver" in url: return json.dumps({"properties": [{"value": tex}]}).encode()
    return b"\x89PNGdata"
assert X.skin_of({"type": "microsoft", "token": "T", "name": "x"}, req) == (b"\x89PNGdata", "slim")
assert X.skin_of({"type": "offline", "token": "0", "name": "Notch"}, req) == (b"\x89PNGdata", "slim")
X.upload_skin({"type": "microsoft", "token": "T"}, b"\x89PNGxx", "slim", req)
for acc, png in (({"type": "offline"}, b"\x89PNG"), ({"type": "microsoft", "token": "T"}, b"GIF")):
    try: X.upload_skin(acc, png, "classic", req); assert 0
    except C.LauncherError: pass
# память
assert X.suggest_mem(0, 16384) == 2560 and X.suggest_mem(60, 16384) == 5120 and X.suggest_mem(200, 32768) == 10240
assert X.suggest_mem(60, 6000) == 3584 and X.suggest_mem(5, 2000) == 2048 and X.suggest_mem(300, 64000) == 13824 and X.suggest_mem(600, 64000) == 16384
assert X.total_ram_mb() >= 512
# вылеты
c = lambda t: [x["code"] for x in X.analyze_crash(t)]
assert c("java.lang.OutOfMemoryError: Java heap space") == ["oom"]
assert c("UnsupportedClassVersionError: x has been compiled by a more recent version (class file version 65.0)") == ["java_version"]
assert X.analyze_crash("UnsupportedClassVersionError ... class file version 65")[0]["v"] == "65"
r = X.analyze_crash("Mod 'Sodium' (sodium) 0.5 requires version 0.6 or later of mod 'fabric-api', which is missing!\n")
assert r[0]["code"] == "mod_requires" and r[0]["mod"] == "Sodium" and r[0]["dep"] == "fabric-api", r
assert X.analyze_crash("Mixin apply failed foo.mixins.json:Bar from mod coolmod -> x")[0] == {"code": "mixin", "mod": "coolmod"}
assert c("java.lang.NoClassDefFoundError: net/x/Y") == ["missing_class"] and c("GLFW error 65542") == ["graphics"] and c("всё странно") == ["unknown"]
print("дополнения: серверы, пинг, шейдеры, скины, память и разбор вылетов проверены")
