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
    routes = {"/search": hits, "/project/abc123/version": [ver("pack.zip", b"zzz"), ver("pack.mrpack", pack)]}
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
