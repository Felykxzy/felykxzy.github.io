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

# The three additional public catalogs are read-only.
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
        try:app.modpack_install({"source":source,"id":"100"});assert False
        except C.LauncherError:pass
print("External catalog read-only policy verified")
