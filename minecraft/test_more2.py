# -*- coding: utf-8 -*-
"""Проверка: выключатель модов, зависимости, смена версии, каталог сборок."""
import hashlib, io, json, os, sys, tempfile, time, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mc_core as C, mc_extras as X, zeksi_app as Z, zeksi_modpack as P


def jar(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    return b.getvalue()


def fabric(mid, deps=(), name=None):
    return jar({"fabric.mod.json": json.dumps({"schemaVersion": 1, "id": mid, "name": name or mid.upper(), "version": "1",
                                               "depends": dict({d: "*" for d in deps}, minecraft="*", fabricloader="*")})})


def ver(fn, data, vt="release"):
    return {"version_type": vt, "dependencies": [], "files": [{"primary": True, "filename": fn, "url": "https://x/" + fn, "size": len(data),
                                                                "hashes": {"sha1": hashlib.sha1(data).hexdigest(), "sha512": hashlib.sha512(data).hexdigest()}}]}


class Net(P.Net):
    def __init__(self, routes, blobs):
        super().__init__("")
        self.routes, self.blobs = routes, blobs

    def json(self, url, headers=None):
        for k, v in self.routes.items():
            if k in url:
                return v(url) if callable(v) else v
        return []

    def bytes(self, url):
        return self.blobs[url]


def wait_idle(app):
    for _ in range(300):
        if not app.events(0)["busy"]:
            return
        time.sleep(0.03)
    raise AssertionError("задача зависла")


# ---- чтение модов из jar
with tempfile.TemporaryDirectory() as td:
    p = os.path.join(td, "f.jar"); open(p, "wb").write(fabric("lib", ["other", "fabric-api"], "Библиотека"))
    i = X.read_mod(p); assert i["id"] == "lib" and i["deps"] == ["other", "fabric-api"] and i["name"] == "Библиотека", i
    q = os.path.join(td, "q.jar"); open(q, "wb").write(jar({"quilt.mod.json": json.dumps({"quilt_loader": {"id": "qm", "depends": ["a", {"id": "b", "optional": True}, {"id": "c"}, {"id": "minecraft"}],
                                                                                         "provides": [{"id": "qp"}], "metadata": {"name": "Q"}}})}))
    i = X.read_mod(q); assert i["id"] == "qm" and i["deps"] == ["a", "c"] and i["provides"] == ["qp"], i
    toml = '''modLoader="javafml"\n[[mods]]\nmodId="fm"\ndisplayName="Фордж"\n[[dependencies.fm]]\nmodId="forge"\nmandatory=true\n[[dependencies.fm]]\nmodId="needed"\nmandatory=true\n[[dependencies.fm]]\nmodId="soft"\nmandatory=false\n'''
    f = os.path.join(td, "fm.jar"); open(f, "wb").write(jar({"META-INF/mods.toml": toml}))
    i = X.read_mod(f); assert i["id"] == "fm" and i["deps"] == ["needed"] and i["name"] == "Фордж", i
    n = os.path.join(td, "nf.jar"); open(n, "wb").write(jar({"META-INF/neoforge.mods.toml": '[[mods]]\nmodId="nm"\n[[dependencies.nm]]\nmodId="req"\ntype="required"\n[[dependencies.nm]]\nmodId="opt"\ntype="optional"\n'}))
    assert X.read_mod(n)["deps"] == ["req"]
    bad = os.path.join(td, "bad.jar"); open(bad, "wb").write(b"not a zip"); assert X.read_mod(bad) is None
    assert X.read_mod(os.path.join(td, "нет.jar")) is None

with tempfile.TemporaryDirectory() as td:
    A, Bm, Cm = fabric("a", ["b"], "Мод А"), fabric("b"), fabric("c", ["a", "fabric-api"], "Мод С")
    FAPI = fabric("fabric-api")
    routes = {"/project/pb/version": [ver("b.jar", Bm)], "/project/b/version": [ver("b.jar", Bm)], "/project/pa/version": lambda u: [] if "1.20.1" in u else [ver("a2.jar", A)]}
    blobs = {"https://x/b.jar": Bm, "https://x/a2.jar": A}
    app = Z.App(root=td, net_factory=lambda: Net(routes, blobs), launcher_fetch=lambda u: (_ for _ in ()).throw(IOError("нет сети")))
    n = app.I.create("T", "1.21.1", "fabric"); md = app.I.mods_dir(n)
    for fn, d in (("a.jar", A), ("c.jar", Cm)):
        open(os.path.join(md, fn), "wb").write(d)
    json.dump({"a.jar": {"title": "Мод А", "src": "Modrinth", "pid": "pa"}}, open(os.path.join(app.I.path(n), "mods-meta.json"), "w"))

    # зависимости: у А нет B, у С нет fabric-api; С нужен А
    mods = {m["file"]: m for m in app.instance(n)["mods"]}
    assert mods["a.jar"]["missing"] == ["b"] and mods["a.jar"]["needed_by"] == ["Мод С"], mods["a.jar"]
    assert mods["c.jar"]["missing"] == ["fabric-api"] and mods["c.jar"]["enabled"] is True
    assert sorted(app.missing_deps(n)) == ["b", "fabric-api"]

    # выключатель
    app.toggle_mod(n, "c.jar", False)
    assert os.path.isfile(os.path.join(md, "c.jar.disabled")) and not os.path.exists(os.path.join(md, "c.jar"))
    m2 = {m["file"]: m for m in app.instance(n)["mods"]}
    assert m2["c.jar.disabled"]["enabled"] is False and app.I.mods(n) == ["a.jar"]
    assert m2["a.jar"]["needed_by"] == [], "выключенный мод никого не требует"
    assert app.state()["instances"][0]["mods"] == 1
    app.toggle_mod(n, "c.jar.disabled", True); assert os.path.isfile(os.path.join(md, "c.jar"))
    app.toggle_mod(n, "c.jar", True)                                # уже включён: ничего не делает
    for bad in ("../x.jar", "нет.jar"):
        try: app.toggle_mod(n, bad, False); assert 0
        except C.LauncherError: pass
    open(os.path.join(md, "c.jar.disabled"), "wb").write(b"x")
    try: app.toggle_mod(n, "c.jar", False); assert 0, "не затирать чужой файл"
    except C.LauncherError: pass
    os.remove(os.path.join(md, "c.jar.disabled"))

    # недостающие ставятся с Modrinth (fabric-api в этом тесте не найдётся)
    app.install_missing(n); wait_idle(app)
    assert os.path.isfile(os.path.join(md, "b.jar")), os.listdir(md)
    assert app.missing_deps(n) == ["fabric-api"], app.missing_deps(n)
    try: app.install_missing("нет"); assert 0
    except C.LauncherError: pass
    app.I.update(n, played=0)
    app.remove_mod(n, "b.jar")

    # смена версии
    try: app.change_version(n, "1.21.1", "fabric"); assert 0
    except C.LauncherError: pass
    for bad in (("1.20.1", "ломатель"), ("", "fabric"), ("1.2/../x", "fabric")):
        try: app.change_version(n, *bad); assert 0, bad
        except C.LauncherError: pass
    app.change_version(n, "1.20.1", "fabric"); wait_idle(app)
    meta = app.meta(n); assert meta["mc"] == "1.20.1" and meta["loader"] == "fabric"
    assert [d for d in os.listdir(app.I.path(n)) if d.startswith("mods-backup-1.21.1-fabric")], os.listdir(app.I.path(n))
    assert app.instance(n)["incompat"] == ["a.jar"], app.instance(n)["incompat"]
    r = app.disable_incompatible(n); assert r["n"] == 1 and os.path.isfile(os.path.join(md, "a.jar.disabled"))
    assert app.instance(n)["incompat"] == []
    app.change_version(n, "1.20.1", "quilt"); wait_idle(app)
    assert app.meta(n)["loader"] == "quilt" and [d for d in os.listdir(app.I.path(n)) if d.startswith("mods-backup-1.20.1-fabric")]
    app.change_version(n, "1.20.1", "vanilla"); assert app.meta(n)["loader"] == "vanilla"
    app.remove_mod(n, "a.jar.disabled")
    assert "a.jar" not in json.load(open(os.path.join(app.I.path(n), "mods-meta.json")))

# ---- каталог сборок
with tempfile.TemporaryDirectory() as td:
    idx = {"formatVersion": 1, "game": "minecraft", "name": "Большая сборка", "versionId": "1", "files": [], "dependencies": {"minecraft": "1.21.1", "fabric-loader": "0.16.0"}}
    pack = jar({"modrinth.index.json": json.dumps(idx)})
    hits = {"hits": [{"project_id": "abc123", "title": "Большая сборка", "description": "Много всего", "downloads": 5000, "icon_url": ""}], "total_hits": 1}
    routes = {"/search": hits, "/project/abc123/version": [ver("pack.zip", b"zzz"), dict(ver("pack.mrpack", pack), id="v1", date_published="2026-01-01T00:00:00Z")]}
    app = Z.App(root=td, net_factory=lambda: Net(routes, {"https://x/pack.mrpack": pack}), launcher_fetch=lambda u: (_ for _ in ()).throw(IOError("нет сети")))
    r = app.modpack_search({"q": "большая", "source": "Modrinth"})
    assert r["total"] == 1 and r["items"][0]["id"] == "abc123" and r["items"][0]["downloads"] == 5000, r
    try: app.modpack_search({"q": "x", "source": "CurseForge"}); assert 0
    except C.LauncherError as e: assert "ключ" in str(e)
    for bad in ({"id": "", "source": "Modrinth"}, {"id": "../../x", "source": "Modrinth"}):
        try: app.modpack_install(bad); assert 0
        except C.LauncherError: pass
    app.modpack_install({"source": "Modrinth", "id": "abc123", "title": "Большая сборка"}); wait_idle(app)
    names = [i["name"] for i in app.I.list()]; assert names == ["Большая сборка"], (names, app.events(0)["lines"][-3:])
    m = app.meta("Большая сборка"); assert m["mc"] == "1.21.1" and m["loader"] == "fabric"
    assert m["pack_origin"]["version"] == "v1"
    original = os.path.join(app.I.game_dir("Большая сборка"), "saves", "world", "marker.txt")
    os.makedirs(os.path.dirname(original), exist_ok=True)
    with open(original, "w", encoding="utf-8") as f:
        f.write("keep me")
    app.update_modpack_copy("Большая сборка"); wait_idle(app)
    assert len(app.I.list()) == 1
    idx["versionId"] = "2"
    pack = jar({"modrinth.index.json": json.dumps(idx)})
    routes["/project/abc123/version"] = [dict(ver("pack.mrpack", pack), id="v2", date_published="2026-02-01T00:00:00Z")]
    app.update_modpack_copy("Большая сборка"); wait_idle(app)
    assert len(app.I.list()) == 2, app.events(0)["lines"][-3:]
    assert app.meta("Большая сборка")["pack_origin"]["version"] == "v1"
    assert app.meta("Большая сборка (2)")["pack_origin"]["version"] == "v2"
    with open(original, encoding="utf-8") as f:
        assert f.read() == "keep me"
    # CurseForge: без ссылки на скачивание понятная ошибка, с ссылкой сборка ставится
    class CFNet(Net):
        cf_key = "k"
        def cf(self, path, **kw):
            if path.endswith("/files"): return {"data": [{"id": 1, "downloadUrl": self.url, "fileLength": len(self.blobs.get(self.url, b""))}]}
            return {"data": [{"id": 77, "name": "Сборка CF", "downloadCount": 9, "summary": "s", "logo": {"thumbnailUrl": ""}}], "pagination": {"totalCount": 1}}
    cfn = CFNet({}, {}); cfn.url = None; cfn.cf_key = "k"
    app2 = Z.App(root=os.path.join(td, "cf"), net_factory=lambda: cfn, launcher_fetch=lambda u: (_ for _ in ()).throw(IOError("нет сети")))
    assert app2.modpack_search({"q": "x", "source": "CurseForge"})["items"][0]["title"] == "Сборка CF"
    app2.modpack_install({"source": "CurseForge", "id": "77", "title": "Сборка CF"}); wait_idle(app2)
    assert "запретил" in app2.events(0)["lines"][-1]["text"], app2.events(0)["lines"][-2:]
print("выключатель модов, зависимости, смена версии и каталог сборок проверены")

# Missing loader ID differs from the Modrinth slug; resolve via installed parent hash.
with tempfile.TemporaryDirectory() as td:
    parent = fabric("parent", ["internal_lib"])
    library = fabric("internal_lib")
    digest = hashlib.sha1(parent).hexdigest()
    routes = {"/version_file/" + digest: {"dependencies": [{"dependency_type": "required", "project_id": "different-slug"}]},
              "/project/different-slug/version": [ver("library.jar", library)],
              "/project/different-slug": {"title": "A Different Library"}}
    net = Net(routes, {"https://x/library.jar": library})
    app = Z.App(root=td, net_factory=lambda: net)
    n = app.I.create("Hash dependency", "1.21.1", "fabric")
    with open(os.path.join(app.I.mods_dir(n), "parent.jar"), "wb") as f:
        f.write(parent)
    assert app.missing_deps(n) == ["internal_lib"]
    app.install_missing(n)
    wait_idle(app)
    assert not app.missing_deps(n), app.missing_deps(n)
    assert "library.jar" in app.I.mods(n)
print("missing dependency: Modrinth parent hash lookup verified")

# Regression: the two real Fabric errors reported by a user.
with tempfile.TemporaryDirectory() as td:
    def write_mod(fn, metadata, extra=None):
        data = {"fabric.mod.json": json.dumps(metadata)}
        data.update(extra or {})
        with open(os.path.join(td, fn), "wb") as f:
            f.write(jar(data))
    write_mod("sodium.jar", {"id": "sodium", "version": "0.8.13+mc1.21.1", "breaks": {"betterend": "<=21.0.11"}})
    write_mod("betterend.jar", {"id": "betterend", "version": "21.0.11"})
    nested = jar({"fabric.mod.json": json.dumps({"id": "c2me-opts-natives-math", "version": "0.4.0-alpha.0.30+1.21.1", "depends": {"java": ">=25"}})})
    write_mod("c2me.jar", {"id": "c2me", "version": "0.4.0", "jars": [{"file": "META-INF/jars/native.jar"}]}, {"META-INF/jars/native.jar": nested})
    write_mod("justhammers.jar", {"id": "justhammers", "version": "26.3.0.1", "depends": {"nanitelibrary": ">=26.3.0.6"}})
    files = sorted(os.listdir(td))
    issues = X.fabric_preflight(td, files, java_version=21, minecraft="1.21.1")
    actual = {(i["kind"], i["mod"], i["target"]) for i in issues}
    assert ("breaks", "sodium", "betterend") in actual, issues
    assert ("version", "c2me-opts-natives-math", "java") in actual, issues
    assert ("missing", "justhammers", "nanitelibrary") in actual, issues
    assert not any(i["target"] == "java" for i in X.fabric_preflight(td, files, java_version=25))
    write_mod("nanite.jar", {"id": "nanitelibrary", "version": "26.3.0.5"})
    assert any(i["kind"] == "version" and i["target"] == "nanitelibrary" for i in X.fabric_preflight(td, sorted(os.listdir(td))))
    write_mod("nanite.jar", {"id": "nanitelibrary", "version": "26.3.0.6"})
    assert not any(i["target"] == "nanitelibrary" for i in X.fabric_preflight(td, sorted(os.listdir(td))))
print("Fabric preflight: Sodium/Better End, nested C2ME Java 25, missing and wrong Nanite Library verified")

from unittest.mock import patch
from types import SimpleNamespace
for output, expected in [('openjdk version "25.0.1"', 25), ('java version "1.8.0_451"', 8), ('openjdk version "21.0.9"', 21), ("unknown", None)]:
    with patch("mc_core.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="", stderr=output)):
        assert C.java_major("java") == expected
print("Java major version parser verified")

# Independent downloads overlap, exclusive jobs wait, queued work can be cancelled.
import threading
with tempfile.TemporaryDirectory() as td:
    app = Z.App(root=td)
    ready1, ready2, release = threading.Event(), threading.Event(), threading.Event()
    order = []
    def hold(ready):
        ready.set()
        assert release.wait(10)
    app.job("pack 1", lambda: hold(ready1), independent=True)
    app.job("pack 2", lambda: hold(ready2), independent=True)
    assert ready1.wait(3) and ready2.wait(3)
    exclusive = app.job("exclusive", lambda: order.append("exclusive"))
    queued = app.job("cancel me", lambda: order.append("cancelled"), independent=True)
    assert not order
    app.cancel_queued(queued["task_id"])
    release.set()
    wait_idle(app)
    assert order == ["exclusive"], order
    tasks = app.events(0)["tasks"]
    assert any(t["id"] == exclusive["task_id"] and t["status"] == "done" for t in tasks)
    assert any(t["id"] == queued["task_id"] and t["status"] == "cancelled" for t in tasks)
print("Task queue: parallel independent jobs, exclusive barrier, queued cancellation")

# Selection must respect both Java constraints and explicit user override.
with tempfile.TemporaryDirectory() as td:
    L = C.Launcher(root=td)
    with patch("mc_core.java_major", side_effect=lambda p: {"j21":21,"j25":25}.get(p)), patch.object(L, "java_candidates", return_value=iter(["j25"])):
        assert L.compatible_java({"javaVersion":{"majorVersion":21}}, [("c2me",">=25")], "j21") == "j25"
        try:
            L.compatible_java({"javaVersion":{"majorVersion":21}}, [("c2me",">=25")], "j21", allow_switch=False)
            assert False
        except C.LauncherError:
            pass

# Replacement is transactional: reject conflicts without losing the installed version.
import zeksi_launcher as ZL
with tempfile.TemporaryDirectory() as td:
    I = C.Instances(td)
    n = I.create("Replacement", "1.21.1", "fabric")
    md = I.mods_dir(n)
    def mod_bytes(version, breaks=None):
        return jar({"fabric.mod.json":json.dumps({"id":"example","version":version,"breaks":breaks or {}})})
    old = mod_bytes("1")
    with open(os.path.join(md,"old.jar"), "wb") as f:
        f.write(old)
    with open(os.path.join(md,"other.jar"), "wb") as f:
        f.write(fabric("other"))
    ZL.record_meta(I,n,[{"filename":"old.jar","title":"Example","src":"Modrinth","pid":"example-project","version_id":"one"}])
    def builder(data):
        b = P.Builder(Net({}, {"https://x/new.jar":data}),"1.21.1","fabric",lambda _:None,base_opt=False)
        b.mods = [{"filename":"new.jar","title":"Example","src":"Modrinth","pid":"example-project","version_id":"two",
                   "url":"https://x/new.jar","sha1":hashlib.sha1(data).hexdigest(),"size":len(data),"why":"test"}]
        return b
    try:
        ZL.install_mod_transaction(I,n,builder(mod_bytes("2",{"other":"*"})),I.list()[0],"Modrinth","example-project","old.jar")
        assert False
    except C.LauncherError:
        pass
    assert open(os.path.join(md,"old.jar"),"rb").read() == old
    assert not os.path.exists(os.path.join(md,"new.jar"))
    ZL.install_mod_transaction(I,n,builder(mod_bytes("2")),I.list()[0],"Modrinth","example-project","old.jar")
    assert I.mods(n) == ["new.jar","other.jar"]
    backup_root = os.path.join(I.path(n), "mod-backups")
    copies = [d for d in os.listdir(backup_root) if os.path.isfile(os.path.join(backup_root, d, "old.jar"))]
    assert copies
    with open(os.path.join(backup_root, copies[0], "old.jar"), "rb") as f:
        assert f.read() == old
    with open(os.path.join(backup_root, copies[0], "mods-meta.json"), encoding="utf-8") as f:
        assert json.load(f)["old.jar"]["version_id"] == "one"
    assert not os.path.isdir(os.path.join(I.path(n), "backups"))
print("Java selection and transactional mod replacement verified")

# Invalid third-party metadata must not crash the list or preflight.
with tempfile.TemporaryDirectory() as td:
    bad_meta = [{"id": ["x"], "version": "1"}, {"id": "x", "version": "1", "jars": 4},
                {"id": "x", "version": "1", "provides": 4}, {"id": "x", "version": "1", "depends": 4}]
    for i, metadata in enumerate(bad_meta):
        fn = "bad%d.jar" % i
        with open(os.path.join(td, fn), "wb") as f:
            f.write(jar({"fabric.mod.json": json.dumps(metadata)}))
    with open(os.path.join(td, "broken.jar"), "wb") as f:
        f.write(b"invalid zip")
    files = sorted(os.listdir(td))
    assert len(X.mod_graph(td, files)) == 5
    issues = X.fabric_preflight(td, files)
    assert {i["file"] for i in issues if i["kind"] == "invalid"} == set(files), issues
    with open(os.path.join(td, "loader.jar"), "wb") as f:
        f.write(jar({"fabric.mod.json": json.dumps({"id":"loader_test", "version":"1", "depends":{"fabricloader":">=0.17.0"}})}))
    assert any(i["target"] == "fabricloader" and i["kind"] == "version" for i in X.fabric_preflight(td,["loader.jar"],loader_version="0.16.10"))
    assert not X.fabric_preflight(td,["loader.jar"],loader_version="0.17.0")
print("Malformed metadata and pinned Fabric Loader checks verified")

# Stress the engine using 150 synthetic JARs, each with a real metadata dependency.
with tempfile.TemporaryDirectory() as td:
    import mc_packs as K
    files, blobs = [], {}
    for i in range(150):
        data = fabric("mod%03d" % i, ["mod%03d" % (i-1)] if i else [])
        fn = "mod%03d.jar" % i
        url = "https://x/" + fn
        blobs[url] = data
        files.append({"path":"mods/"+fn,"downloads":[url],"hashes":{"sha1":hashlib.sha1(data).hexdigest()},"fileSize":len(data)})
    pack = os.path.join(td,"stress.mrpack")
    with zipfile.ZipFile(pack,"w") as z:
        z.writestr("modrinth.index.json",json.dumps({"name":"Stress","dependencies":{"minecraft":"1.21.1","fabric-loader":"0.16.10"},"files":files}))
    app = Z.App(root=os.path.join(td,"root"), net_factory=lambda:Net({},blobs))
    for _ in range(3):
        app.import_pack(pack)
    wait_idle(app)
    assert len(app.I.list()) == 3
    for m in app.I.list():
        assert m["loader_version"] == "0.16.10"
        assert len(app.I.mods(m["name"])) == 150
        assert not app.preflight(m["name"])
        assert not app.missing_deps(m["name"])
    assert all(t["status"] == "done" for t in app.events(0)["tasks"])
    assert not any(n.startswith(".zexora-stage-") for n in os.listdir(app.I.dir))
print("Stress: 3 concurrent imports of 150 synthetic mods each, 450 files, zero missing dependencies")

# A dependency repair must not silently install an incompatible library.
with tempfile.TemporaryDirectory() as td:
    parent = fabric("parent", ["needed"])
    bad = jar({"fabric.mod.json": json.dumps({"id":"needed","version":"2","breaks":{"parent":"*"}})})
    good = fabric("needed")
    routes = {"/project/needed/version": [ver("bad.jar",bad)],
              "/search": {"hits":[{"project_id":"good-project","title":"Good Library"}]},
              "/project/good-project/version": [ver("good.jar",good)]}
    net = Net(routes, {"https://x/bad.jar":bad,"https://x/good.jar":good})
    app = Z.App(root=td, net_factory=lambda:net)
    n = app.I.create("Safe repair","1.21.1","fabric")
    md = app.I.mods_dir(n)
    with open(os.path.join(md,"parent.jar"),"wb") as f:
        f.write(parent)
    app.install_missing(n)
    wait_idle(app)
    assert app.I.mods(n)==["good.jar","parent.jar"], (app.I.mods(n),app.events(0)["lines"])
    assert not app.preflight(n)
print("Repair rejects incompatible dependency and tries a safe candidate")

# System Java fallback must match the required major, not merely be on PATH.
with tempfile.TemporaryDirectory() as td:
    L = C.Launcher(root=td, fetch=lambda u: (_ for _ in ()).throw(IOError("offline")),retry_wait=0,log=lambda _:None)
    with patch.object(L,"java_candidates",return_value=iter(["j8","j21"])), patch("mc_core.java_major",side_effect=lambda p:{"j8":8,"j21":21}[p]):
        assert L.ensure_java({"javaVersion":{"component":"java-runtime-delta","majorVersion":21}})=="j21"
    with patch.object(L,"java_candidates",return_value=iter(["j8"])), patch("mc_core.java_major",return_value=8):
        try:
            L.ensure_java({"javaVersion":{"component":"java-runtime-delta","majorVersion":21}})
            assert False
        except C.LauncherError as e:
            assert "Java 21" in str(e)
print("Java fallback selects the required major")

# Preview settings must not modify another installation or legacy configuration.
with tempfile.TemporaryDirectory() as td:
    a = Z.App(root=os.path.join(td, "stable"))
    b = Z.App(root=os.path.join(td, "preview"))
    a.settings({"mem":6144, "theme":"light"})
    b.settings({"mem":8192, "theme":"dark"})
    assert Z.App(root=a.root).cfg["mem"] == 6144
    assert Z.App(root=b.root).cfg["mem"] == 8192
    assert a.cfg_path != b.cfg_path
    assert os.path.isfile(a.cfg_path) and os.path.isfile(b.cfg_path)
    with patch.object(C,"is_prerelease",return_value=True), patch.dict(os.environ,{"ZEKSI_ROOT":""}):
        assert "preview" in C.default_root().lower()
print("Settings and preview application data isolated")

# Real-world Fabric descriptions may contain literal newlines in JSON strings.
with tempfile.TemporaryDirectory() as td:
    raw = '{"id":"lib","version":"1","description":"first' + chr(10) + 'second"}'
    with open(os.path.join(td,"lib.jar"),"wb") as f:
        f.write(jar({"fabric.mod.json":raw}))
    assert X.read_mod(os.path.join(td,"lib.jar"))["id"] == "lib"
    assert X.fabric_preflight(td,["lib.jar"]) == []
    with open(os.path.join(td,"broken.jar"),"wb") as f:
        f.write(jar({"fabric.mod.json":'{"id":"broken","version":'}))
    assert any(i["kind"]=="invalid" for i in X.fabric_preflight(td,["broken.jar"]))
print("Fabric literal newline compatibility, invalid structure still rejected")

with tempfile.TemporaryDirectory() as td:
    L = C.Launcher(root=td)
    with patch.object(L,"java_candidates",return_value=iter(["j8","j21","bad"])), patch("mc_core.java_major",side_effect=lambda p:{"j8":8,"j21":21}.get(p)):
        assert [v["major"] for v in L.java_inventory()]==[21,8,None]
    with patch.object(L,"get_json",return_value={L.java_platform():{"runtime-a":[{"version":{"name":"21.0.5"}}]}}):
        assert L.java_catalog()==[{"component":"runtime-a","version":"21.0.5","major":21}]
print("Java discovery and catalog verified")

# Restore worlds without losing newer saves, reject traversal before moving anything.
with tempfile.TemporaryDirectory() as td:
    app = Z.App(root=td)
    n = app.I.create("Restore","1.21.1","fabric")
    saves = os.path.join(app.I.game_dir(n),"saves")
    os.makedirs(os.path.join(saves,"World"))
    level = os.path.join(saves,"World","level.dat")
    with open(level,"wb") as f:
        f.write(b"old")
    app.backup(n)
    wait_idle(app)
    backup = app.instance(n)["backups"][0]
    with open(level,"wb") as f:
        f.write(b"new")
    app.restore_worlds(n,backup)
    wait_idle(app)
    with open(level,"rb") as f:
        assert f.read()==b"old"
    bdir = os.path.join(app.I.path(n),"backups")
    old = next(d for d in os.listdir(bdir) if d.startswith("before-restore-"))
    with open(os.path.join(bdir,old,"saves","World","level.dat"),"rb") as f:
        assert f.read()==b"new"
    with zipfile.ZipFile(os.path.join(bdir,"evil.zip"),"w") as z:
        z.writestr("../escape.txt","bad")
    app.restore_worlds(n,"evil.zip")
    wait_idle(app)
    assert app.events(0)["tasks"][0]["status"]=="failed"
    with open(level,"rb") as f:
        assert f.read()==b"old"
print("Transactional world restore verified")

# Tokens never enter the JSON file; OS vault persistence is mock-tested.
class MemoryVault:
    def __init__(self):
        self.values = {}
    def set_password(self,s,k,v): self.values[s,k]=v
    def get_password(self,s,k): return self.values.get((s,k))
    def delete_password(self,s,k): self.values.pop((s,k),None)

with tempfile.TemporaryDirectory() as td:
    vault=MemoryVault()
    acc={"type":"microsoft","name":"Test","uuid":"test-id","token":"secret-token","refresh":"secret-refresh","expires":123}
    A=C.Accounts(td,vault=vault)
    A.add(acc)
    with open(A.path,encoding="utf-8") as f:
        assert "secret-" not in f.read()
    assert C.Accounts(td,vault=vault).current()["refresh"]=="secret-refresh"
    A.remove(0)
    assert not vault.values
    with patch("mc_core.system_vault",return_value=None):
        A=C.Accounts(td)
        A.add(acc)
        assert A.session_only and A.current()["token"]=="secret-token"
        assert not C.Accounts(td).current().get("token")
print("Credential vault and session-only fallback verified")

with tempfile.TemporaryDirectory() as td:
    app=Z.App(root=td)
    started=threading.Event()
    def load_until_cancelled():
        started.set()
        assert app.L.cancel_event.wait(3)
        app.L.check_cancel()
    tid=app.job("download",load_until_cancelled,cancellable=True)["task_id"]
    assert started.wait(3)
    app.cancel_queued(tid)
    wait_idle(app)
    assert app.events(0)["tasks"][0]["status"]=="cancelled"
    assert app.L.cancel_event is None
print("Cooperative cancellation verified")

with tempfile.TemporaryDirectory() as td:
    app=Z.App(root=td)
    started=threading.Event()
    def independent_download():
        net=app.net_factory()
        started.set()
        while True:
            net.check_cancel()
            time.sleep(0.01)
    tid=app.job("pack",independent_download,independent=True,cancellable=True)["task_id"]
    assert started.wait(3)
    app.cancel_queued(tid)
    wait_idle(app)
    assert app.events(0)["tasks"][0]["status"]=="cancelled"
    assert app.L.cancel_event is None
print("Independent cancellation verified")

# Undo a replacement only while its recorded metadata and files match.
with tempfile.TemporaryDirectory() as td:
    import zeksi_launcher as ZL
    app=Z.App(root=td)
    n=app.I.create("Undo","1.21.1","fabric")
    md=app.I.mods_dir(n)
    old=fabric("demo")
    new=jar({"fabric.mod.json":json.dumps({"id":"demo","version":"2"})})
    with open(os.path.join(md,"old.jar"),"wb") as f: f.write(old)
    with open(os.path.join(app.I.path(n),"mods-meta.json"),"w",encoding="utf-8") as f:
        json.dump({"old.jar":{"src":"Modrinth","pid":"demo","title":"Demo"}},f)
    b=P.Builder(Net({"/project/demo/version":[ver("new.jar",new)]},{"https://x/new.jar":new}),"1.21.1","fabric",base_opt=False)
    assert b.add_mr("demo","Demo","update")
    ZL.install_mod_transaction(app.I,n,b,app.meta(n),"Modrinth","demo","old.jar")
    point=ZL.mod_restore_points(app.I,n)[0]
    assert app.I.mods(n)==["new.jar"]
    ZL.restore_mod_transaction(app.I,n,point)
    assert app.I.mods(n)==["old.jar"]
    assert not ZL.mod_restore_points(app.I,n)
print("Mod replacement rollback verified")

# Component catalog uses metadata only, filtered by the requested game version.
with tempfile.TemporaryDirectory() as td:
    L=C.Launcher(root=td,fetch=lambda u: b'<metadata><versioning><versions><version>1.20.1-47.1.0</version><version>1.21.1-52.0.1</version></versions></versioning></metadata>')
    assert L.loader_versions("1.20.1","forge")==[{"version":"47.1.0","type":"release"}]
    L.get_json=lambda u:[{"loader":{"version":"0.16.10","stable":True}},{"loader":{"version":"0.17.0-beta.1","stable":False}}]
    assert [v["type"] for v in L.loader_versions("1.21.1","fabric")]==["release","beta"]
    assert L.loader_versions("1.21.1","vanilla")==[]

# Locks are persisted and respected by update discovery and direct deletion.
with tempfile.TemporaryDirectory() as td:
    old=fabric("test")
    newer=jar({"fabric.mod.json":json.dumps({"id":"test","version":"2"})})
    stable=dict(ver("stable.jar",newer),id="stable",date_published="2026-01-01")
    beta=dict(ver("beta.jar",newer,"beta"),id="beta",date_published="2026-02-01")
    net=Net({"/project/test/version":[beta,stable]}, {})
    app=Z.App(root=td,net_factory=lambda:net)
    n=app.I.create("Locks","1.21.1","fabric")
    with open(os.path.join(app.I.mods_dir(n),"old.jar"),"wb") as f:f.write(old)
    app.I.edit_meta(n,lambda d:d.update({"old.jar":{"src":"Modrinth","pid":"test","title":"Test"}}))
    app.set_mod_locks(n,["old.jar"],True)
    assert app.instance(n)["mods"][0]["locked"]
    app.check_updates(n);wait_idle(app)
    assert app.updates[n]==[]
    try:
        app.remove_mod(n,"old.jar")
        assert False
    except C.LauncherError: pass
    app.set_mod_locks(n,["old.jar"],False)
    app.set_update_channel(n,"release")
    app.check_updates(n);wait_idle(app)
    assert app.updates[n][0]["version_id"]=="stable"
    app.set_update_channel(n,"beta")
    app.check_updates(n);wait_idle(app)
    assert app.updates[n][0]["version_id"]=="beta"
print("Component catalogs, mod locking and update channel selection verified")

# A dependency resolver must not silently replace a locked installed JAR.
with tempfile.TemporaryDirectory() as td:
    import zeksi_launcher as ZL
    app=Z.App(root=td)
    n=app.I.create("Pinned dependency","1.21.1","fabric")
    old=fabric("lib")
    newer=jar({"fabric.mod.json":json.dumps({"id":"lib","version":"2"})})
    md=app.I.mods_dir(n)
    with open(os.path.join(md,"old.jar"),"wb") as f:f.write(old)
    app.I.edit_meta(n,lambda d:d.update({"old.jar":{"src":"Modrinth","pid":"lib","title":"Lib"}}))
    app.set_mod_locks(n,["old.jar"],True)
    net=Net({"/project/lib/version":[ver("new.jar",newer)]},{"https://x/new.jar":newer})
    b=P.Builder(net,"1.21.1","fabric",base_opt=False)
    assert b.add_mr("lib","Lib","dependency")
    try:
        ZL.install_mod_transaction(app.I,n,b,app.meta(n),"Modrinth","lib")
        assert False
    except C.LauncherError as e:
        assert "заблокирован" in str(e), str(e)
    assert app.I.mods(n)==["old.jar"]
    with open(os.path.join(md,"old.jar"),"rb") as f:assert f.read()==old

# CurseForge update discovery and actual transactional replacement (mock API).
with tempfile.TemporaryDirectory() as td:
    data=jar({"fabric.mod.json":json.dumps({"id":"cf_test","version":"2"})})
    old=fabric("cf_test")
    class CFNet(Net):
        def __init__(self):
            super().__init__({},{"https://x/cf-new.jar":data})
            self.cf_key="mock"
        def cf(self,path,**params):
            if path=="/mods/123/files":
                return {"data":[{"id":456,"fileName":"cf-new.jar","displayName":"2","releaseType":1,"fileDate":"2026-01-02","downloadUrl":"https://x/cf-new.jar","fileLength":len(data),"hashes":[{"algo":1,"value":hashlib.sha1(data).hexdigest()}]}]}
            if path=="/mods/123":
                return {"data":{"id":123,"name":"CF test","slug":"cf-test"}}
            raise AssertionError(path)
    net=CFNet()
    app=Z.App(root=td,net_factory=lambda:net)
    n=app.I.create("CF update","1.21.1","fabric")
    md=app.I.mods_dir(n)
    with open(os.path.join(md,"cf-old.jar"),"wb") as f:f.write(old)
    app.I.edit_meta(n,lambda d:d.update({"cf-old.jar":{"src":"CurseForge","pid":"123","title":"CF test","version_id":"455"}}))
    app.check_updates(n);wait_idle(app)
    assert app.updates[n][0]["source"]=="CurseForge" and app.updates[n][0]["version_id"]=="456"
    app.apply_updates(n);wait_idle(app)
    assert app.I.mods(n)==["cf-new.jar"], app.events(0)
    assert app.mod_restore_points(n)
    assert not app.updates[n]
print("Locked dependency protection and CurseForge update verified")

# 2.1.0: exact pack version selection, no silent substitution, and local folder import.
with tempfile.TemporaryDirectory() as td:
    import mc_packs as K
    idx = {"formatVersion": 1, "game":"minecraft", "name":"Version fixture", "files": [],
           "dependencies":{"minecraft":"1.21.1","fabric-loader":"0.16.0"}}
    old = jar({"modrinth.index.json":json.dumps(dict(idx, versionId="old"))})
    new = jar({"modrinth.index.json":json.dumps(dict(idx, versionId="new"))})
    routes = {"/project/fixture/version":[dict(ver("new.mrpack",new),id="new",date_published="2026-02-01T00:00:00Z"),
                                          dict(ver("old.mrpack",old),id="old",date_published="2026-01-01T00:00:00Z")]}
    app=Z.App(root=os.path.join(td,"launcher"),net_factory=lambda:Net(routes,{"https://x/old.mrpack":old,"https://x/new.mrpack":new}))
    assert [v["id"] for v in app.modpack_versions("Modrinth","fixture")]==["new","old"]
    app.modpack_install({"source":"Modrinth","id":"fixture","version_id":"old"})
    wait_idle(app)
    n=app.I.list()[0]["name"]
    assert app.meta(n)["pack_origin"]["version"]=="old"
    assert [v["id"] for v in app.modpack_update_preview(n)["versions"]]==["new"]
    app.modpack_install({"source":"Modrinth","id":"fixture","version_id":"missing"})
    wait_idle(app)
    assert len(app.I.list())==1
    source=os.path.join(td,"Prism fixture")
    gd=os.path.join(source,".minecraft")
    os.makedirs(os.path.join(gd,"mods"))
    os.makedirs(os.path.join(gd,"saves","World"))
    with open(os.path.join(source,"mmc-pack.json"),"w",encoding="utf-8") as fh:
        json.dump({"components":[{"uid":"net.minecraft","version":"1.21.1"},{"uid":"net.fabricmc.fabric-loader","version":"0.16.0"}]},fh)
    with open(os.path.join(gd,"mods","fixture.jar"),"wb") as fh:fh.write(fabric("fixture"))
    with open(os.path.join(gd,"saves","World","marker.txt"),"w") as fh:fh.write("world")
    with open(os.path.join(gd,"account-secret.txt"),"w") as fh:fh.write("must not copy")
    app.import_instance_folder(source)
    wait_idle(app)
    imported=app.I.game_dir("Prism fixture")
    assert os.path.isfile(os.path.join(imported,"mods","fixture.jar"))
    assert os.path.isfile(os.path.join(imported,"saves","World","marker.txt"))
    assert not os.path.exists(os.path.join(imported,"account-secret.txt"))
    assert os.path.isfile(os.path.join(gd,"mods","fixture.jar"))
print("Exact pack version selection, update preview and Prism folder import verified")

