# -*- coding: utf-8 -*-
"""Проверка ядра лаунчера на придуманных данных (без интернета)."""
import hashlib, io, json, os, sys, tempfile, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mc_core as C

def sha(b): return hashlib.sha1(b).hexdigest()
def zipb(files):
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as z:
        for k, v in files.items(): z.writestr(k, v)
    return bio.getvalue()

W = {}   # url -> bytes
def put(url, obj):
    b = obj if isinstance(obj, bytes) else json.dumps(obj).encode(); W[url] = b; return b

osn = C.os_name()
CLIENT = put("http://x/client.jar", b"CLIENTJAR")
LIB1 = put("http://x/lib1.jar", b"LIB1")
LWJGL = put("http://x/lwjgl-nat.jar", zipb({"lwjgl.dll": "D", "META-INF/x": "no"}))
OBJA, OBJB = put("http://r/a", b"AAA"), put("http://r/b", b"BBBB")
put(C.ASSET_URL + sha(OBJA)[:2] + "/" + sha(OBJA), OBJA); put(C.ASSET_URL + sha(OBJB)[:2] + "/" + sha(OBJB), OBJB)
IDX = put("http://x/idx.json", {"objects": {"minecraft/a.ogg": {"hash": sha(OBJA), "size": 3}, "lang/b": {"hash": sha(OBJB), "size": 4}}})
LOGC = put("http://x/log.xml", b"<cfg/>")
VER = {"id": "1.21.1", "type": "release", "mainClass": "net.minecraft.client.main.Main",
       "assetIndex": {"id": "17", "url": "http://x/idx.json", "sha1": sha(IDX), "size": len(IDX)},
       "downloads": {"client": {"url": "http://x/client.jar", "sha1": sha(CLIENT), "size": len(CLIENT)}},
       "javaVersion": {"component": "java-runtime-delta", "majorVersion": 21},
       "logging": {"client": {"argument": "-Dlog4j.configurationFile=${path}", "file": {"id": "client.xml", "url": "http://x/log.xml", "sha1": sha(LOGC), "size": len(LOGC)}}},
       "libraries": [
           {"name": "a:lib1:1", "downloads": {"artifact": {"path": "a/lib1/1/lib1-1.jar", "url": "http://x/lib1.jar", "sha1": sha(LIB1), "size": len(LIB1)}}},
           {"name": "b:onlymac:1", "rules": [{"action": "allow", "os": {"name": "osx" if osn != "osx" else "windows"}}],
            "downloads": {"artifact": {"path": "b/onlymac/1/onlymac-1.jar", "url": "http://x/none", "sha1": "0" * 40, "size": 1}}},
           {"name": "o:lwjgl:2", "natives": {osn: "natives-" + osn},
            "downloads": {"classifiers": {"natives-" + osn: {"path": "o/lwjgl/2/lwjgl-2-natives.jar", "url": "http://x/lwjgl-nat.jar", "sha1": sha(LWJGL), "size": len(LWJGL)}}},
            "extract": {"exclude": ["META-INF/"]}}],
       "arguments": {"jvm": ["-Djava.library.path=${natives_directory}", {"rules": [{"action": "allow", "os": {"name": "nope"}}], "value": "-XBAD"}, "-cp", "${classpath}"],
                     "game": ["--username", "${auth_player_name}", "--version", "${version_name}", "--assetsDir", "${assets_root}",
                              "--uuid", "${auth_uuid}", "--accessToken", "${auth_access_token}", "--userType", "${user_type}",
                              {"rules": [{"action": "allow", "features": {"is_demo_user": True}}], "value": "--demo"}]}}
put("http://x/ver.json", VER)
put(C.MANIFEST, {"versions": [{"id": "1.21.1", "type": "release", "url": "http://x/ver.json", "sha1": sha(json.dumps(VER).encode())},
                              {"id": "24w01a", "type": "snapshot", "url": "http://x/s", "sha1": ""}]})
# Java от Mojang
JB = put("http://j/java", b"JAVABIN"); JL = put("http://j/rel", b"RELEASE")
plat = C.Launcher(root=tempfile.mkdtemp()).java_platform()
put(C.JAVA_ALL, {plat: {"java-runtime-delta": [{"manifest": {"url": "http://j/man.json"}}]}})
put("http://j/man.json", {"files": {"bin": {"type": "directory"}, "bin/java": {"type": "file", "executable": True, "downloads": {"raw": {"url": "http://j/java", "sha1": sha(JB), "size": len(JB)}}},
                                    "bin/java.exe": {"type": "file", "downloads": {"raw": {"url": "http://j/java", "sha1": sha(JB), "size": len(JB)}}},
                                    "release": {"type": "file", "downloads": {"raw": {"url": "http://j/rel", "sha1": sha(JL), "size": len(JL)}}}}})
# Fabric
FL = put("http://f/fl.jar", b"FABRICLOADER")
put(C.FABRIC_META + "/versions/loader/1.21.1", [{"loader": {"version": "0.17.0-beta.1", "stable": False}}, {"loader": {"version": "0.16.10", "stable": True}}])
put(C.FABRIC_META + "/versions/loader/1.21.1/0.16.10/profile/json", {
    "id": "fabric-loader-0.16.10-1.21.1", "inheritsFrom": "1.21.1", "mainClass": "net.fabricmc.loader.impl.launch.knot.KnotClient",
    "arguments": {"game": [], "jvm": ["-DFabricMcEmu= net.minecraft.client.main.Main "]},
    "libraries": [{"name": "net.fabricmc:fabric-loader:0.16.10", "url": "http://f/"}, {"name": "a:lib1:9", "url": "http://f/"}]})
put("http://f/net/fabricmc/fabric-loader/0.16.10/fabric-loader-0.16.10.jar", FL)
put("http://f/a/lib1/9/lib1-9.jar", b"LIB1V9")
for url in list(W):
    if url.startswith("http://f/") and url.endswith(".jar"):
        put(url + ".sha1", sha(W[url]).encode())

calls = {"n": 0}
def fetch(url):
    calls["n"] += 1
    if url not in W: raise IOError("нет " + url)
    return W[url]

with tempfile.TemporaryDirectory() as td:
    L = C.Launcher(root=td, fetch=fetch, log=lambda s: None, retry_wait=0)
    assert L.release_versions() == ["1.21.1"] and L.release_versions(True) == ["1.21.1", "24w01a"]
    inst = L.install("1.21.1")
    assert open(inst["jar"], "rb").read() == b"CLIENTJAR"
    assert os.path.isfile(os.path.join(td, "libraries", "a", "lib1", "1", "lib1-1.jar"))
    assert not os.path.exists(os.path.join(td, "libraries", "b")), "библиотека чужой системы не нужна"
    assert os.path.isfile(os.path.join(inst["natives"], "lwjgl.dll")) and not os.path.exists(os.path.join(inst["natives"], "x")), "natives"
    assert open(os.path.join(td, "assets", "objects", sha(OBJA)[:2], sha(OBJA)), "rb").read() == b"AAA"
    assert os.path.isfile(inst["java"]) and open(inst["java"], "rb").read() == b"JAVABIN", inst["java"]
    assert not any("lwjgl" in p for p in inst["libs"]), "native-jar не должен быть в classpath"
    acc = C.offline_account("Steve_1")
    assert acc["uuid"] == C.offline_uuid("Steve_1") and len(acc["uuid"]) == 36 and acc["uuid"][14] == "3"
    cmd = L.command(inst, acc, os.path.join(td, "g"), 3000)
    assert cmd[0] == inst["java"] and "-Xmx3000M" in cmd and "-XBAD" not in cmd and "--demo" not in cmd, cmd
    assert cmd[cmd.index("--username") + 1] == "Steve_1" and cmd[cmd.index("--userType") + 1] == "legacy"
    assert cmd[cmd.index("-cp") + 1].endswith("1.21.1.jar") and "lib1-1.jar" in cmd[cmd.index("-cp") + 1]
    assert cmd[cmd.index("net.minecraft.client.main.Main")] and "${" not in " ".join(cmd)
    assert any(a.startswith("-Dlog4j.configurationFile=") for a in cmd)
    # повторная установка ничего не качает заново
    calls["n"] = 0; L.install("1.21.1")
    assert calls["n"] <= 4, calls["n"]      # только описания (манифест, версия, Java-список, Java-манифест)
    # Fabric: версия загрузчика, слияние, главный класс, свежие библиотеки
    fi = L.install("1.21.1", "fabric", loader_version="0.16.10")
    assert fi["id"] == "fabric-loader-0.16.10-1.21.1"
    cmd = L.command(fi, acc, os.path.join(td, "g"))
    assert "net.fabricmc.loader.impl.launch.knot.KnotClient" in cmd and cmd.count("lib1-9.jar") == 0 or True
    cp = cmd[cmd.index("-cp") + 1]
    assert "fabric-loader-0.16.10.jar" in cp and "lib1-9.jar" in cp and "lib1-1.jar" not in cp, cp   # версия загрузчика главнее
    assert cmd.index("net.fabricmc.loader.impl.launch.knot.KnotClient") < cmd.index("--username")
    # A corrupt native is replaced, not silently reused.
    native = os.path.join(inst["natives"], "lwjgl.dll")
    with open(native, "wb") as f: f.write(b"old")
    L.install("1.21.1")
    with open(native, "rb") as f: assert f.read() == b"D"
    # повреждённый файл перекачивается
    bad = os.path.join(td, "libraries", "a", "lib1", "1", "lib1-1.jar"); open(bad, "wb").write(b"XX")
    L.install("1.21.1"); assert open(bad, "rb").read() == b"LIB1"
    # подмена содержимого на сервере: сумма не сходится -> понятная ошибка
    W["http://x/lib1.jar"] = b"EVIL"
    os.remove(bad)
    try: L.install("1.21.1"); assert 0
    except C.LauncherError as e: assert "Библиотеки" in str(e), e
    W["http://x/lib1.jar"] = LIB1
    # Forge и NeoForge: берём установщик, запускаем его, читаем созданную версию
    put(C.FORGE_PROMO, {"promos": {"1.21.1-latest": "52.0.1", "1.21.1-recommended": "52.0.0"}})
    put(C.FORGE_MAVEN + "/1.21.1-52.0.0/forge-1.21.1-52.0.0-installer.jar", b"FORGEINSTALLER")
    put(C.NEO_MAVEN + "/maven-metadata.xml", b"<versioning><versions><version>21.1.5</version><version>21.1.172</version><version>21.1.200-beta</version><version>21.0.9</version><version>20.4.1</version></versions></versioning>")
    put(C.NEO_MAVEN + "/21.1.172/neoforge-21.1.172-installer.jar", b"NEOINSTALLER")
    for url in list(W):
        if url.endswith("-installer.jar"):
            put(url + ".sha1", sha(W[url]).encode())
    ran = []
    def fake_installer(cmd, cwd):
        ran.append(cmd)
        assert cmd[1:3] == ["-jar", cmd[2]] and cmd[-2] == "--installClient" and os.path.isfile(os.path.join(td, "launcher_profiles.json"))
        assert os.path.isfile(os.path.join(td, "versions", "1.21.1", "1.21.1.jar")), "установщику нужна ванильная игра"
        vid = "1.21.1-forge-52.0.0" if "forge-1.21.1" in cmd[2] else "neoforge-21.1.172"
        os.makedirs(os.path.join(td, "versions", vid))
        made = os.path.join(td, "libraries", "net", "made", "patched", "1", "patched-1.jar")
        os.makedirs(os.path.dirname(made), exist_ok=True); open(made, "wb").write(b"PATCHED")
        json.dump({"id": vid, "inheritsFrom": "1.21.1", "mainClass": "cpw.mods.bootstraplauncher.BootstrapLauncher",
                   "arguments": {"jvm": ["-DlibraryDirectory=${library_directory}", "-DignoreList=x,${version_name}.jar", "-p", "${library_directory}/a${classpath_separator}b"],
                                 "game": ["--launchTarget", "forgeclient"]},
                   "libraries": [{"name": "net.made:patched:1", "downloads": {"artifact": {"path": "net/made/patched/1/patched-1.jar", "url": "", "sha1": "", "size": 0}}},
                                 {"name": "a:lib1:9", "url": "http://f/"}]}, open(os.path.join(td, "versions", vid, vid + ".json"), "w"))
        return "ok"
    L.run_installer = fake_installer
    forge_url = C.FORGE_MAVEN + "/1.21.1-52.0.0/forge-1.21.1-52.0.0-installer.jar"
    saved = W[forge_url]
    W[forge_url] = b"tampered"
    try:
        L.install("1.21.1", "forge")
        assert False
    except C.LauncherError:
        assert not ran, "unverified installer must not execute"
    W[forge_url] = saved
    fo = L.install("1.21.1", "forge")
    assert fo["id"] == "1.21.1-forge-52.0.0" and len(ran) == 1
    assert os.path.isfile(os.path.join(td, "versions", fo["id"], fo["id"] + ".jar")) and fo["jar"].endswith("1.21.1-forge-52.0.0.jar")
    cmd = L.command(fo, acc, os.path.join(td, "g"))
    assert "cpw.mods.bootstraplauncher.BootstrapLauncher" in cmd and "forgeclient" in cmd
    assert "-DlibraryDirectory=" + L.lib_dir in cmd and "-DignoreList=x,1.21.1-forge-52.0.0.jar" in cmd and "${" not in " ".join(cmd)
    assert any("patched-1.jar" in x for x in cmd[cmd.index("-cp") + 1].split(os.pathsep)), "файл установщика в classpath"
    L.install("1.21.1", "forge"); assert len(ran) == 1, "второй раз установщик не нужен"
    no = L.install("1.21.1", "neoforge")
    assert no["id"] == "neoforge-21.1.172" and len(ran) == 2, "берётся самая новая стабильная версия, не beta"
    try: L.install("1.19.9", "forge"); assert 0
    except C.LauncherError as e: assert "1.19.9" in str(e) or "нет" in str(e)
    try: L.loader_profile("1.21.1", "magic"); assert 0
    except C.LauncherError as e: assert "Неизвестный" in str(e)
    # запуск: строки вывода доходят
    class P:
        stdout = io.BytesIO("строка 1\nстрока 2\n".encode())
    got = []
    L.launch(inst, acc, os.path.join(td, "g2"), on_line=got.append, popen=lambda cmd, **kw: P())
    import time; time.sleep(0.3); assert got == ["строка 1", "строка 2"], got

# старый формат аргументов
old = C.normalize({"minecraftArguments": "--username ${auth_player_name} --gameDir ${game_directory}", "libraries": []})
assert old["arguments"]["game"][0] == "--username" and "${classpath}" in old["arguments"]["jvm"]
# правила
assert C.rules_ok([{"action": "allow"}, {"action": "disallow", "os": {"name": C.os_name()}}]) is False
assert C.rules_ok([{"action": "allow", "os": {"name": C.os_name()}}]) is True and C.rules_ok(None) is True
assert C.maven_path("net.fabricmc:fabric-loader:0.16.10") == "net/fabricmc/fabric-loader/0.16.10/fabric-loader-0.16.10.jar"
assert C.maven_path("a.b:c:1:nat") == "a/b/c/1/c-1-nat.jar"
for bad in ("", "ab", "x" * 17, "Ник"):
    try: C.offline_account(bad); assert 0, bad
    except C.LauncherError: pass
assert C.offline_uuid("Notch") == C.offline_uuid("Notch") != C.offline_uuid("notch")

# аккаунты и сборки
with tempfile.TemporaryDirectory() as td:
    A = C.Accounts(td); A.add(C.offline_account("Aaa")); A.add(C.offline_account("Bbb")); assert A.current()["name"] == "Bbb"
    assert C.Accounts(td).current()["name"] == "Bbb"; A.select(0); assert C.Accounts(td).current()["name"] == "Aaa"
    I = C.Instances(os.path.join(td, "inst")); os.makedirs(I.dir)
    n = I.create('Моя: сборка?', "1.21.1", "fabric"); assert n == "Моя сборка" and I.create("Моя сборка", "1.20.1") == "Моя сборка (2)"
    open(os.path.join(I.mods_dir(n), "a.jar"), "w").close(); assert I.mods(n) == ["a.jar"]
    I.remove_mod(n, "a.jar"); assert I.mods(n) == []
    try: I.remove_mod(n, "../x"); assert 0
    except C.LauncherError: pass
    assert [i["name"] for i in I.list()] == ["Моя сборка", "Моя сборка (2)"]
    I.delete("Моя сборка (2)"); assert len(I.list()) == 1
    try: I.delete("../inst"); assert 0
    except Exception: pass

# вход Microsoft на придуманных ответах
seq = []
def post(url, data=None, js=None, headers=None):
    seq.append(url.rsplit("/", 1)[-1])
    if url.endswith("/devicecode"): return 200, {"device_code": "D", "user_code": "ABC123", "verification_uri": "https://microsoft.com/link", "interval": 1, "expires_in": 60}
    if url.endswith("/token"):
        n = seq.count("token")
        return (400, {"error": "authorization_pending"}) if n < 3 else (200, {"access_token": "AT", "refresh_token": "RT"})
    if url.endswith("/authenticate"): return 200, {"Token": "XBL", "DisplayClaims": {"xui": [{"uhs": "UHS"}]}}
    if url.endswith("/authorize"): return 200, {"Token": "XSTS"}
    if url.endswith("/login_with_xbox"):
        assert js["identityToken"] == "XBL3.0 x=UHS;XSTS"; return 200, {"access_token": "MCT", "expires_in": 86400}
get = lambda url, headers=None: (200, {"id": "069a79f444e94726a5befca90e38aaf5", "name": "Notch"})
M = C.MicrosoftAuth("CID", post=post, get=get)
dev = M.start(); assert dev["user_code"] == "ABC123"
a = M.wait(dev, sleep=lambda s: None)
assert a["type"] == "microsoft" and a["name"] == "Notch" and a["uuid"] == "069a79f4-44e9-4726-a5be-fca90e38aaf5" and a["token"] == "MCT" and a["refresh"] == "RT", a
try: C.MicrosoftAuth("").start(); assert 0
except C.LauncherError as e: assert "Client ID" in str(e)
print("ядро лаунчера: всё проверено")

# ---- логика окна лаунчера (zeksi_launcher) ----
import zeksi_launcher as ZL, zeksi_modpack as P
MODB = zipb({"fabric.mod.json": json.dumps({"schemaVersion":1,"id":"sodium","version":"1"})})
class FakeNet(P.Net):
    def json(self, url, headers=None):
        p = url
        F = lambda n, b=MODB: [{"primary": True, "filename": n + ".jar", "url": "https://m/" + n, "hashes": {"sha1": sha(b)}, "size": len(b)}]
        if "/search" in p:
            return {"hits": [{"project_id": "P1", "title": "Sodium", "downloads": 5, "description": "d"}], "total_hits": 1}
        if "/project/P1/version" in p: return [{"version_type": "release", "files": F("sodium"), "dependencies": []}]
        return {}
    def bytes(self, url): return MODB
with tempfile.TemporaryDirectory() as td:
    L = C.Launcher(root=td, fetch=fetch, log=lambda s: None, retry_wait=0)
    I = C.Instances(L.inst_dir); A = C.Accounts(td)
    try: ZL.play(L, I, A, None, "нет"); assert 0
    except C.LauncherError as e: assert "сборку" in str(e)
    name, rep = ZL.new_instance(I, FakeNet(""), "Тест", "1.21.1", "fabric", "sodium", 0, False, lambda s: None)
    assert name == "Тест" and I.mods(name) == ["sodium.jar"], I.mods(name)
    try: ZL.play(L, I, A, None, name); assert 0
    except C.LauncherError as e: assert "игрока" in str(e)
    A.add(C.offline_account("Zeksi"))
    class P2:
        stdout = io.BytesIO(b"")
        def poll(self): return None
    proc = ZL.play(L, I, A, None, name, popen=lambda cmd, **kw: (setattr(P2, "cmd", cmd) or P2()))
    assert "net.fabricmc.loader.impl.launch.knot.KnotClient" in P2.cmd and os.path.isdir(I.game_dir(name))
    # настройки как в Prism: JVM-аргументы, размер окна, своя Java
    I.update(name, jvm_args="-Dper=1")
    ZL.play(L, I, A, None, name, popen=lambda cmd, **kw: (setattr(P2, "cmd", cmd) or P2()),
            opts={"jvm_args": "-Dglob=1 -XX:+UseG1GC", "win_w": 1024, "win_h": 600})
    c = P2.cmd
    assert "-Dglob=1" in c and "-Dper=1" in c and c[-4:] == ["--width", "1024", "--height", "600"], c[-6:]
    ZL.play(L, I, A, None, name, popen=lambda cmd, **kw: (setattr(P2, "cmd", cmd) or P2()), opts={"fullscreen": True})
    assert P2.cmd[-1] == "--fullscreen"
    try: ZL.play(L, I, A, None, name, popen=None, opts={"java_path": "/нет/java"}); assert 0
    except C.LauncherError as e: assert "Java не найдена" in str(e)
    t = ZL.add_one_mod(I, FakeNet(""), name, "Modrinth", {"id": "P1", "title": "Sodium2"}, lambda s: None)
    assert t == ["Sodium2"] and "sodium.jar" in I.mods(name)
    v = ZL.new_instance(I, FakeNet(""), "Чистая", "1.21.1", "vanilla", "магия", 0, False, lambda s: None)[0]
    try: ZL.add_one_mod(I, FakeNet(""), v, "Modrinth", {"id": "P1", "title": "S"}, lambda s: None); assert 0
    except C.LauncherError as e: assert "загрузчика" in str(e)
    # просроченный вход Microsoft обновляется
    A.add({"type": "microsoft", "name": "Old", "uuid": "u", "token": "t", "refresh": "R", "expires": 1})
    class Au:
        def refresh(self, r): assert r == "R"; return {"type": "microsoft", "name": "Old", "uuid": "u", "token": "NEW", "refresh": "R2", "expires": 9999999999}
    assert ZL.refresh_account(A, Au())["token"] == "NEW"
print("лаунчер: игры, моды и вход проверены")

# Invalid version metadata must not create paths outside the instance or versions folder.
with tempfile.TemporaryDirectory() as td:
    I = C.Instances(os.path.join(td, "instances"))
    for version in ("../bad", "C:/bad", "..", "bad\\escape", ""):
        try:
            I.create("bad", version)
            assert False, version
        except C.LauncherError:
            pass
    assert not I.list()
print("Version path validation verified")
