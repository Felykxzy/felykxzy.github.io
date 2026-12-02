# -*- coding: utf-8 -*-
"""Проверки по итогам аудита: безопасность путей, адресов, входа, сборок и резервных копий."""
import hashlib, io, json, os, stat, sys, tempfile, threading, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mc_core as C, mc_packs as K, mc_extras as X

td = tempfile.mkdtemp()
# --- пути из данных сети не выходят за папку
base = os.path.join(td, "lib"); os.makedirs(base)
for bad in ("../../x.jar", "/etc/passwd", "a/../../b", "", "C:/x"):
    try: C.safe_join(base, bad); assert 0, bad
    except C.LauncherError: pass
assert C.safe_join(base, "org/a/b.jar").startswith(base)
for bad in ("../../x:y:1", "a:b:..", "a/b:c:1", "a:b"):
    try: C.maven_path(bad); assert 0, bad
    except C.LauncherError: pass
assert C.maven_path("org.x:y:1.0").endswith("y-1.0.jar")
# --- только https
for u in ("file:///etc/passwd", "http://x/y"):
    try: C.http_get(u); assert 0
    except Exception as e: assert "https" in str(e), e
# --- имена сборок
assert C.safe_name("CON") != "CON" and "\n" not in C.safe_name("a\nb") and len(C.safe_name("x" * 400)) <= 100 and C.safe_name("../..") == "Моя сборка"
# --- ярлык: перевод строки в имени не создаёт вторую строку Exec
os.environ["ZEKSI_DESKTOP"] = os.path.join(td, "desk")
if C.os_name() == "linux":
    p = X.make_shortcut("Game\nExec=/bin/touch /tmp/pwn\nX", ["/usr/bin/tl"])
    lines = open(p, encoding="utf-8").read().splitlines()
    assert sum(1 for l in lines if l.startswith("Exec=")) == 1 and sum(1 for l in lines if l.startswith("Name=")) == 1, lines
# --- аккаунты: права 600, битый файл не теряется, много потоков
root = os.path.join(td, "acc")
A = C.Accounts(root)
def put(i):
    for k in range(20): A.add({"type": "offline", "name": "p%d" % i, "uuid": "u", "token": "t"})
ts = [threading.Thread(target=put, args=(i,)) for i in range(4)]
[t.start() for t in ts]; [t.join() for t in ts]
assert len(C.Accounts(root).list) == 4
if os.name != "nt": assert stat.S_IMODE(os.stat(A.path).st_mode) == 0o600
open(A.path, "w").write('{"accounts": [')
B = C.Accounts(root); assert B.list == []
assert any(".corrupt-" in f for f in os.listdir(root)), os.listdir(root)
# --- вход: «нет refresh_token» не стирает старый; сеть не равна «вход устарел»
def mk(token_resp):
    def post(url, data=None, js=None, headers=None):
        if "oauth2" in url: return token_resp
        if "xboxlive.com/user" in url: return 200, {"Token": "x", "DisplayClaims": {"xui": [{"uhs": "h"}]}}
        if "xsts" in url: return 200, {"Token": "s"}
        return 200, {"access_token": "mc", "expires_in": 100}
    get = lambda url, headers=None: (200, {"id": "0" * 32, "name": "Steve"})
    return C.MicrosoftAuth("cid", post, get)
acc = mk((200, {"access_token": "ms"})).refresh("OLD")        # Microsoft не прислала новый refresh_token
assert acc["refresh"] == "OLD", acc
for st, d, word in ((400, {"error": "invalid_grant"}, "устарел"), (503, {}, "недоступен"), (0, {}, "недоступен")):
    try: mk((st, d)).refresh("OLD"); assert 0
    except C.LauncherError as e: assert word in str(e), (st, e)
# --- сборки: параллельные записи, копия и удаление
I = C.Instances(os.path.join(td, "inst"))
n = I.create("A", "1.20.1", "fabric")
def upd(i):
    for k in range(60): I.update(n, **{"k%d" % i: k})
ts = [threading.Thread(target=upd, args=(i,)) for i in range(4)]
[t.start() for t in ts]; [t.join() for t in ts]
d = I.list()[0]; assert all(d["k%d" % i] == 59 for i in range(4)), d
d2 = I.duplicate(n); assert d2 != n and len(I.list()) == 2
# сорвавшееся копирование не оставляет «полусборку»
import shutil
orig = shutil.copytree
def boom(*a, **k): orig(*a, **k); raise OSError("диск полон")
shutil.copytree = boom
try: I.duplicate(n); assert 0
except OSError: pass
finally: shutil.copytree = orig
assert len(I.list()) == 2 and not [f for f in os.listdir(I.dir) if f.startswith(".dup-")], os.listdir(I.dir)
I.delete(d2); assert [i["name"] for i in I.list()] == [n]
assert not [f for f in os.listdir(I.dir) if f.startswith(".trash-")]
# mods-meta: безопасная запись, битый файл откладывается
I.edit_meta(n, lambda m: m.update({"a.jar": {"title": "A"}}))
open(os.path.join(I.path(n), "mods-meta.json"), "w").write("{oops")
I.edit_meta(n, lambda m: m.update({"b.jar": {}}))
assert os.path.isfile(os.path.join(I.path(n), "mods-meta.json.bad"))
# --- архив-бомба
bomb = os.path.join(td, "b.zip")
with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("overrides/big.bin", b"\0" * (50 * 1024 * 1024))
K.MAX_UNPACKED = 10 * 1024 * 1024
with zipfile.ZipFile(bomb) as z:
    try: K.extract_dir(z, "overrides/", os.path.join(td, "out")); assert 0
    except C.LauncherError: pass
print("аудит: пути, адреса, вход, сборки, копии и архивы проверены")

# Preview migration: retain both worlds and settings; never overwrite stable files.
with tempfile.TemporaryDirectory() as root:
    preview = os.path.join(root, "preview")
    src = C.Instances(os.path.join(preview, "instances"))
    dst = C.Instances(os.path.join(root, "stable", "instances"))
    os.makedirs(src.dir)
    os.makedirs(dst.dir)
    name = src.create("Demo", "1.21.1", "fabric")
    same = dst.create("Demo", "1.20.1", "vanilla")
    src.update(name, played=42)
    for inst, n, content in ((src,name,b"preview"), (dst,same,b"stable")):
        world = os.path.join(inst.game_dir(n),"saves","World")
        os.makedirs(world)
        with open(os.path.join(world,"level.dat"),"wb") as f:
            f.write(content)
    copied = C.copy_preview_instances(dst.dir, preview)
    assert copied == ["Demo (Preview 2)"], copied
    for inst,n,content in ((src,name,b"preview"),(dst,same,b"stable"),(dst,copied[0],b"preview")):
        with open(os.path.join(inst.game_dir(n),"saves","World","level.dat"),"rb") as f:
            assert f.read()==content
    assert next(m for m in dst.list() if m["name"]==copied[0])["played"]==42
    assert C.copy_preview_instances(dst.dir,preview)==[]
print("Preview migration preserves both original and existing stable worlds")

import zeksi_modpack as P
for handler in (C._HttpsOnly(), P.SecureRedirect()):
    req = __import__("urllib.request", fromlist=["Request"]).Request("https://example.org", headers={"Authorization":"test"})
    for url in ("http://example.org/file","https://other.example.org/file"):
        try:
            handler.redirect_request(req,None,302,"Found",{},url)
            assert False
        except __import__("urllib.error",fromlist=["URLError"]).URLError:
            pass
print("HTTPS downgrade and cross-origin credential redirects rejected")

# Secret scrubbing must preserve other crash information and older files.
with tempfile.TemporaryDirectory() as td:
    p=os.path.join(td,"hs_err_pid123.log")
    with open(p,"w",encoding="utf-8") as f:f.write("fatal --accessToken sample-secret-token")
    C.redact_game_reports(td,("sample-secret-token",),__import__("time").time()-1)
    with open(p,encoding="utf-8") as f:assert f.read()=="fatal --accessToken [REDACTED]"
print("Game crash report credential scrubbing verified")

# Local instance organization and safe datapack import.
with tempfile.TemporaryDirectory() as td:
    import zeksi_app as Z
    app=Z.App(root=td)
    n=app.I.create("Organization","1.21.1","fabric")
    app.set_instance_details(n,"Survival","notes")
    assert app.meta(n)["notes"]=="notes" and app.state()["instances"][0]["group"]=="Survival"
    world=os.path.join(app.I.game_dir(n),"saves","World")
    os.makedirs(world)
    with open(os.path.join(world,"level.dat"),"wb") as f:f.write(b"level")
    assert app.world_names(n)==["World"]
    pack=os.path.join(td,"test.zip")
    with zipfile.ZipFile(pack,"w") as z:z.writestr("pack.mcmeta",'{"pack":{"description":"test","pack_format":48}}')
    app.import_datapack(n,"World",pack)
    assert app.world_datapacks(n,"World")==["test.zip"]
    try:app.import_datapack(n,"World",pack);assert False
    except C.LauncherError:pass
print("Instance details and datapack import verified")

# The three additional public catalogs reject incomplete install manifests.
with tempfile.TemporaryDirectory() as td:
    import zeksi_app as Z
    class CatalogNet:
        def json(self,url,headers=None):
            if "api.atlauncher.com" in url:
                return {"error":False,"data":[{"safeName":"Example","name":"Example","description":"test"}]}
            if "api.feed-the-beast.com" in url:
                return {"packs":[100]} if url.endswith("/all") else {"name":"FTB example","synopsis":"test"}
            if "api.technicpack.net" in url:
                return {"modpacks":{"example":{"display_name":"Technic example"}}}
            raise AssertionError(url)
    app=Z.App(root=td,net_factory=CatalogNet)
    for source,query in (("ATLauncher","example"),("FTB",""),("Technic","example")):
        result=app.modpack_search({"source":source,"q":query})
        assert len(result["items"])==1 and result["items"][0]["external"].startswith("https://")
        try:
            K.external_client_pack(app.I,CatalogNet(),source,"100","example",lambda _:None)
            assert False, "Incomplete manifest must not install"
        except C.LauncherError:
            pass
        except (AttributeError, TypeError):
            # Malformed provider response must not publish anything.
            pass
        assert not app.I.list()
print("External catalog browse and malformed manifest handling verified")

# Resumable download must validate the final digest before publishing.
from unittest.mock import patch
with tempfile.TemporaryDirectory() as td:
    content = b"abcdef"
    url = "https://example.invalid/file.jar"
    dest = os.path.join(td, "libraries", "file.jar")
    launcher = C.Launcher(root=td, retry_wait=0)
    seen = []
    class Response(io.BytesIO):
        def __init__(self, data, status, headers):
            super().__init__(data)
            self.status, self.headers = status, headers
        def getcode(self):
            return self.status
    class Opener:
        def open(self, request, timeout):
            seen.append(request.get_header("Range"))
            if len(seen) == 1:
                return Response(b"abc", 200, {"Content-Length": "6"})
            return Response(b"def", 206, {"Content-Length": "3", "Content-Range": "bytes 3-5/6"})
    with patch.object(C.urllib.request, "build_opener", return_value=Opener()):
        assert launcher.download(url, dest, hashlib.sha1(content).hexdigest(), len(content))
    assert seen == [None, "bytes=3-"], seen
    with open(dest, "rb") as f:
        assert f.read() == content
    os.remove(dest)
    class BadOpener:
        def open(self, request, timeout):
            return Response(b"xxxxxx", 200, {"Content-Length": "6"})
    with patch.object(C.urllib.request, "build_opener", return_value=BadOpener()):
        try:
            launcher.download(url, dest, hashlib.sha1(content).hexdigest(), len(content))
            assert False, "bad digest must fail"
        except C.LauncherError:
            assert not os.path.exists(dest)
print("Verified range resume and corrupt download rejection")

# Non-Fabric diagnostics: definite missing, duplicate and version mismatch.
with tempfile.TemporaryDirectory() as td:
    def jar(fn, member, data):
        with zipfile.ZipFile(os.path.join(td, fn), "w") as z:
            z.writestr(member, data)
    for loader, member in (("forge", "META-INF/mods.toml"), ("neoforge", "META-INF/neoforge.mods.toml")):
        jar("a.jar", member, '[[mods]]\nmodId="a"\nversion="1.0"\n[[dependencies.a]]\nmodId="b"\nmandatory=true\nversionRange="[2.0,3.0)"\nside="BOTH"\n')
        jar("b.jar", member, '[[mods]]\nmodId="b"\nversion="1.0"\n')
        import importlib.util
        if importlib.util.find_spec("tomllib"):
            assert any(x["kind"] == "missing" for x in X.loader_preflight(td, ["a.jar"], loader))
            assert any(x["kind"] == "version" for x in X.loader_preflight(td, ["a.jar", "b.jar"], loader))
            jar("b2.jar", member, '[[mods]]\nmodId="b"\nversion="2.0"\n')
            assert any(x["kind"] == "duplicate" for x in X.loader_preflight(td, ["b.jar", "b2.jar"], loader))
            assert not X.loader_preflight(td, ["a.jar", "b2.jar"], loader)
    jar("q.jar", "quilt.mod.json", json.dumps({"quilt_loader":{"id":"q","version":"1.0","depends":[{"id":"dep","versions":">=2.0"}]}}))
    jar("dep.jar", "quilt.mod.json", json.dumps({"quilt_loader":{"id":"dep","version":"1.0"}}))
    assert any(x["kind"] == "missing" for x in X.loader_preflight(td, ["q.jar"], "quilt"))
    assert any(x["kind"] == "version" for x in X.loader_preflight(td, ["q.jar","dep.jar"], "quilt"))
    assert X.maven_version_matches("2.0", "[2.0,3.0)") is True
    assert X.maven_version_matches("3.0", "[2.0,3.0)") is False
    assert X.maven_version_matches("2.0-beta", "[2.0,3.0)") is None
print("Multi-loader metadata diagnostics verified")

# Three-way update preserves local files and refuses overlapping edits.
h1,h2,h3=("a"*40,"b"*40,"c"*40)
assert K.pack_upgrade_plan({"mods/a.jar":h1}, {"mods/a.jar":h1,"saves/world/level.dat":h2}, {"mods/a.jar":h2})=={"mods/a.jar":h2}
assert K.pack_upgrade_plan({"options.txt":h1},{"options.txt":h2},{"options.txt":h3})=={}
for current,locks in (({"mods/a.jar":h3},[]),({"mods/a.jar":h1},["a.jar"])):
    try:
        K.pack_upgrade_plan({"mods/a.jar":h1},current,{"mods/a.jar":h2},locks)
        assert False,"Unsafe upgrade must fail"
    except C.LauncherError:
        pass

# Explicit minimal disable choices for a duplicate mod ID.
with tempfile.TemporaryDirectory() as root:
    app=Z.App(root=root)
    n=app.I.create("Conflict test","1.21.1","fabric")
    md=app.I.mods_dir(n)
    for fn in ("a.jar","b.jar"):
        with zipfile.ZipFile(os.path.join(md,fn),"w") as z:
            z.writestr("fabric.mod.json",json.dumps({"schemaVersion":1,"id":"duplicate_test","version":"1"}))
    plans=app.conflict_plans(n)
    assert plans==[["a.jar"],["b.jar"]],plans
    app.apply_conflict_plan(n,["a.jar"])
    assert app.I.mods(n)==["b.jar"]
    assert os.path.isfile(os.path.join(md,"a.jar.disabled"))

# Public FTB client fixture: verify bytes, exclude server files and reject corrupted data.
with tempfile.TemporaryDirectory() as root:
    data=b"example"
    class FTBNet:
        def json(self,url):
            if url.endswith("/100"):
                return {"name":"FTB test","versions":[{"id":2,"type":"release","updated":1}]}
            return {"targets":[{"type":"game","name":"minecraft","version":"1.21.1"},{"type":"modloader","name":"fabric","version":"0.16.0"}],
                    "files":[{"path":"./config","name":"test.txt","url":"https://example.invalid/file","sha1":hashlib.sha1(data).hexdigest(),"size":len(data)},
                             {"path":".","name":"server-only.txt","serveronly":True}]}
        def bytes(self,url):
            return data
    I=C.Instances(root)
    n=K.external_client_pack(I,FTBNet(),"FTB","100","FTB test",lambda _:None)
    assert I.list()[0]["loader"]=="fabric"
    assert open(os.path.join(I.game_dir(n),"config","test.txt"),"rb").read()==data
    assert not os.path.exists(os.path.join(I.game_dir(n),"server-only.txt"))
print("Pack upgrade, conflict plans, and FTB fixture verified")

# 2.0.3: both length and digest must match, even for existing cached files.
with tempfile.TemporaryDirectory() as td:
    dest = os.path.join(td, "cached.bin")
    data = b"verified"
    with open(dest, "wb") as out:
        out.write(data)
    h = hashlib.sha1(data).hexdigest()
    assert C.Launcher._ok(dest, h, len(data))
    assert not C.Launcher._ok(dest, h, len(data) + 1)
    assert not C.Launcher._ok(dest, None, 0)
    assert not C.Launcher._ok(dest, h, "bad")

# The task history must not disclose configured credentials.
with tempfile.TemporaryDirectory() as td:
    import time
    import zeksi_app as Z
    app = Z.App(root=td)
    app.cfg["cf_key"] = "test-secret-not-for-logs"
    def fail():
        raise RuntimeError("request failed: test-secret-not-for-logs")
    task = app.job("Redaction fixture", fail)
    until = time.monotonic() + 10
    while app.events(0)["busy"] and time.monotonic() < until:
        time.sleep(0.01)
    result = next(t for t in app.events(0)["tasks"] if t["id"] == task["task_id"])
    assert result["status"] == "failed"
    assert "[REDACTED]" in result["error"] and "test-secret-not-for-logs" not in result["error"]

# Cancel an update batch before its first transaction; all pending updates survive.
with tempfile.TemporaryDirectory() as td:
    import zeksi_launcher as ZL
    app = Z.App(root=td)
    name = app.I.create("Cancellation fixture", "1.21.1", "fabric")
    entries = [{"file": "a.jar", "pid": "a", "title": "A"}, {"file": "b.jar", "pid": "b", "title": "B"}]
    app.updates[name] = list(entries)
    entered, release = threading.Event(), threading.Event()
    def blocked(*args, **kwargs):
        entered.set()
        if not release.wait(10):
            raise RuntimeError("test timed out")
        app.L.check_cancel()
    with patch.object(ZL, "add_one_mod", side_effect=blocked):
        task = app.apply_updates(name)
        try:
            assert entered.wait(10)
            app.cancel_queued(task["task_id"])
        finally:
            release.set()
        until = time.monotonic() + 10
        while app.events(0)["busy"] and time.monotonic() < until:
            time.sleep(0.01)
    result = next(t for t in app.events(0)["tasks"] if t["id"] == task["task_id"])
    assert result["status"] == "cancelled", result
    assert app.updates[name] == entries
print("2.0.3 cached length, task redaction and batch cancellation verified")

