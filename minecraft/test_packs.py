# -*- coding: utf-8 -*-
"""Проверка импорта и экспорта сборок на придуманных файлах."""
import hashlib, io, json, os, sys, tempfile, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mc_core as C
import mc_packs as K

def zipb(files):
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as z:
        for k, v in files.items(): z.writestr(k, v)
    return bio.getvalue()

MOD = zipb({"fabric.mod.json": "{}"})
MODB = zipb({"x": "y"})
W = {"https://cdn.modrinth.com/data/AANobbMI/versions/v1/sodium-0.5.jar": MOD, "http://cf/m.jar": MODB}

class Net:
    cf_key = "k"
    def bytes(self, u):
        if u not in W: raise IOError("нет " + u)
        return W[u]
    def cf(self, path):
        if path.endswith("/files/11"):
            return {"data": {"downloadUrl": "http://cf/m.jar", "fileName": "cfmod-1.0.jar", "fileLength": len(MODB), "hashes": [{"algo": 1, "value": hashlib.sha1(MODB).hexdigest()}]}}
        if path.endswith("/files/12"):
            return {"data": {"downloadUrl": None, "fileName": "closed.jar"}}
        raise IOError("нет " + path)

log = lambda s: None
with tempfile.TemporaryDirectory() as td:
    I = C.Instances(os.path.join(td, "i"))
    # --- Modrinth
    idx = {"formatVersion": 1, "game": "minecraft", "name": "Мр Пак", "dependencies": {"minecraft": "1.21.1", "fabric-loader": "0.16.10"},
           "files": [{"path": "mods/sodium-0.5.jar", "hashes": {"sha1": hashlib.sha1(MOD).hexdigest(), "sha512": hashlib.sha512(MOD).hexdigest()},
                      "downloads": ["https://cdn.modrinth.com/data/AANobbMI/versions/v1/sodium-0.5.jar"], "fileSize": len(MOD)},
                     {"path": "mods/serveronly.jar", "env": {"client": "unsupported"}, "hashes": {}, "downloads": ["http://nope"]}]}
    mr = os.path.join(td, "a.mrpack")
    open(mr, "wb").write(zipb({"modrinth.index.json": json.dumps(idx), "overrides/config/x.toml": "a=1", "client-overrides/options.txt": "fov:90"}))
    n = K.import_pack(mr, I, Net(), log)
    gd = I.game_dir(n)
    meta = next(i for i in I.list() if i["name"] == n)
    assert n == "Мр Пак" and meta["mc"] == "1.21.1" and meta["loader"] == "fabric", meta
    assert meta["loader_version"] == "0.16.10"
    assert open(os.path.join(gd, "mods", "sodium-0.5.jar"), "rb").read() == MOD and not os.path.exists(os.path.join(gd, "mods", "serveronly.jar"))
    assert open(os.path.join(gd, "config", "x.toml")).read() == "a=1" and os.path.isfile(os.path.join(gd, "options.txt"))
    mm = json.load(open(os.path.join(I.path(n), "mods-meta.json"), encoding="utf-8"))
    assert mm["sodium-0.5.jar"]["pid"] == "AANobbMI" and mm["sodium-0.5.jar"]["src"] == "Modrinth", mm
    # --- плохая сумма
    idx["files"][0]["hashes"] = {"sha1": "0" * 40}
    open(mr, "wb").write(zipb({"modrinth.index.json": json.dumps(idx)}))
    try: K.import_pack(mr, I, Net(), log); assert 0
    except C.LauncherError as e: assert "не скачалось" in str(e) and "sodium" in str(e), e
    # --- CurseForge
    cf = os.path.join(td, "c.zip")
    open(cf, "wb").write(zipb({"manifest.json": json.dumps({"minecraft": {"version": "1.20.1", "modLoaders": [{"id": "forge-47.1.0", "primary": True}]}, "name": "КФ Пак",
                                "files": [{"projectID": 5, "fileID": 11, "required": True}, {"projectID": 6, "fileID": 12, "required": True}], "overrides": "overrides"}),
                               "overrides/config/c.cfg": "z"}))
    try: K.import_pack(cf, I, Net(), log); assert 0
    except C.LauncherError as e: assert "closed.jar" in str(e), e       # закрытый мод называем по имени
    nm = [i for i in I.list() if i["name"].startswith("КФ")][0]
    assert nm["loader"] == "forge" and nm["mc"] == "1.20.1" and nm["loader_version"] == "47.1.0"
    assert os.path.isfile(os.path.join(I.game_dir(nm["name"]), "mods", "cfmod-1.0.jar")) and os.path.isfile(os.path.join(I.game_dir(nm["name"]), "config", "c.cfg"))
    class NoKey(Net): cf_key = ""
    try: K.import_pack(cf, I, NoKey(), log); assert 0
    except C.LauncherError as e: assert "ключ CurseForge" in str(e)
    # --- Prism
    pr = os.path.join(td, "p.zip")
    open(pr, "wb").write(zipb({"Моя/instance.cfg": "name=Из Призма\nJavaPath=x\n", "Моя/mmc-pack.json": json.dumps({"components": [{"uid": "net.minecraft", "version": "1.20.4"}, {"uid": "net.neoforged", "version": "20.4.1"}]}),
                               "Моя/.minecraft/mods/cool-mod-2.1.jar": MOD, "Моя/.minecraft/saves/W/level.dat": "d"}))
    n3 = K.import_pack(pr, I, Net(), log)
    m3 = next(i for i in I.list() if i["name"] == n3)
    assert n3 == "Из Призма" and m3["loader"] == "neoforge" and m3["mc"] == "1.20.4" and m3["loader_version"] == "20.4.1"
    assert os.path.isfile(os.path.join(I.game_dir(n3), "mods", "cool-mod-2.1.jar")) and os.path.isfile(os.path.join(I.game_dir(n3), "saves", "W", "level.dat"))
    # --- вредный архив
    ev = os.path.join(td, "e.mrpack")
    open(ev, "wb").write(zipb({"modrinth.index.json": json.dumps({"name": "evil", "dependencies": {"minecraft": "1.21"}, "files": []}), "overrides/../../evil.txt": "x"}))
    try: K.import_pack(ev, I, Net(), log); assert 0
    except C.LauncherError as e: assert "опасный путь" in str(e)
    assert not os.path.exists(os.path.join(td, "evil.txt")) and not os.path.exists(os.path.join(td, "i", "evil.txt"))
    bad = os.path.join(td, "b.txt"); open(bad, "w").write("hi")
    try: K.import_pack(bad, I, Net(), log); assert 0
    except C.LauncherError as e: assert "архив" in str(e)
    # --- экспорт и обратно
    class L:
        def loader_profile(self, mc, ld): raise AssertionError("Pinned version must not query latest")
        def loader_version(self, mc, ld): return "52.0.0"
    out = K.export_pack(I, L(), n, os.path.join(td, "out.mrpack"), log)
    with zipfile.ZipFile(out) as z:
        ix = json.loads(z.read("modrinth.index.json")); names = z.namelist()
    assert ix["dependencies"] == {"minecraft": "1.21.1", "fabric-loader": "0.16.10"}, ix
    assert "overrides/mods/sodium-0.5.jar" in names and "overrides/config/x.toml" in names and not any("saves" in x for x in names)
    n4 = K.import_pack(out, I, Net(), log)
    assert n4.startswith("Мр Пак") and os.path.isfile(os.path.join(I.game_dir(n4), "mods", "sodium-0.5.jar"))
print("импорт и экспорт сборок: Modrinth, CurseForge, Prism, защита от вредных архивов проверены")

# Cross-platform archive path safety, duplicate download destinations, mandatory URLs.
with tempfile.TemporaryDirectory() as td:
    for rel in ("../escape.jar", "/absolute.jar", "C:/escape.jar", "mods/CON.jar", "mods/x.jar:stream", "mods/../x.jar", "mods/a.jar."):
        try:
            K.safe_path(td, rel)
            assert False, rel
        except C.LauncherError:
            pass
    assert os.path.normcase(K.safe_path(td, "mods/good.jar")) == os.path.normcase(os.path.realpath(os.path.join(td, "mods", "good.jar")))
    p = os.path.join(td, "x.jar")
    try:
        K._fetch_many(Net(), [(p, lambda: MOD), (p, lambda: MODB)], log)
        assert False
    except C.LauncherError:
        assert not os.path.exists(p)
    import zeksi_app as Z
    app = Z.App(root=os.path.join(td, "launcher"))
    path = os.path.join(td, "broken.mrpack")
    with open(path, "wb") as f:
        f.write(zipb({"modrinth.index.json": json.dumps({"name":"broken", "dependencies":{"minecraft":"1.21.1"}, "files":[{"path":"mods/x.jar", "downloads":[]}]})}))
    try:
        app._staged_import(path, Net())
        assert False
    except C.LauncherError:
        assert not app.I.list()
        assert not os.listdir(app.I.dir)
    # A malicious filename from a provider must not escape the staged instance.
    class BadName(Net):
        def cf(self, path):
            return {"data":{"downloadUrl":"http://cf/m.jar","fileName":"../../escape.jar"}}
    with open(path, "wb") as f:
        f.write(zipb({"manifest.json":json.dumps({"name":"unsafe","minecraft":{"version":"1.21.1"},"files":[{"projectID":1,"fileID":2}]})}))
    try:
        app._staged_import(path,BadName())
        assert False
    except C.LauncherError:
        assert not os.listdir(app.I.dir)
print("Archive safety and failed staging cleanup verified")
