import hashlib, io, json, os, sys, tempfile, zipfile, urllib.parse
sys.path.insert(0, os.path.dirname(__file__))
import zeksi_modpack as M

# 1. разбор описания
g, n = M.parse_wish("магия, оптимизация, шейдеры, create, миникарта")
assert g == ["magic", "optimization"], g
assert "Iris Shaders" in n and "create" in n and "Xaero's Minimap" in n, n
assert M.parse_wish("")==([],[])

def mkjar(tag):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("fabric.mod.json", json.dumps({"id": tag}))
    return b.getvalue()
JAR = {"a": mkjar("sodium"), "b": mkjar("fabricapi"), "c": mkjar("magic"), "d": mkjar("cf")}
sha = lambda x: hashlib.sha1(x).hexdigest()

class Fake(M.Net):
    def __init__(self, key=""):
        super().__init__(key)
        self.urls = []
    def json(self, url, headers=None):
        self.urls.append(url)
        u = urllib.parse.urlparse(url); q = urllib.parse.parse_qs(u.query); p = u.path
        if p.endswith("/search") and "modrinth" in url:
            facets = json.loads(q["facets"][0]); flat = [x for f in facets for x in f]
            assert "categories:fabric" in flat and "versions:1.20.1" in flat
            query = q.get("query", [""])[0].lower()
            if "categories:magic" in flat: return {"hits": [{"project_id": "PM", "title": "Magic Thing"}]}
            if "sodium" in query: return {"hits": [{"project_id": "PS", "title": "Sodium"}]}
            return {"hits": []}
        if "/project/PS/version" in p: return [{"version_type": "release", "files": [{"primary": True, "filename": "sodium.jar", "url": "https://x/a", "hashes": {"sha1": sha(JAR["a"])}}], "dependencies": [{"dependency_type": "required", "project_id": "PF"}, {"dependency_type": "optional", "project_id": "PO"}]}]
        if "/project/PF/version" in p: return [{"version_type": "release", "files": [{"filename": "fabric-api.jar", "url": "https://x/b", "hashes": {"sha1": sha(JAR["b"])}}], "dependencies": []}]
        if "/project/PM/version" in p: return [{"version_type": "beta", "files": [{"filename": "magic.jar", "url": "https://x/c", "hashes": {"sha1": "WRONG"}}], "dependencies": []}]
        if p.endswith("/project/PF"): return {"title": "Fabric API"}
        if "meta.fabricmc" in url: return [{"version": "0.99", "stable": False}, {"version": "0.15.11", "stable": True}]
        if "/mods/search" in p:
            assert headers["x-api-key"] == "K"
            if "xaero" in q["searchFilter"][0].lower(): return {"data": [{"id": 7, "name": "Xaero's Minimap", "slug": "xaeros", "links": {"websiteUrl": "https://cf/xaero"}}]}
            return {"data": []}
        if p.endswith("/mods/7/files"): return {"data": [{"releaseType": 1, "fileName": "xaero.jar", "downloadUrl": "https://x/d", "hashes": [{"algo": 1, "value": sha(JAR["d"])}], "dependencies": []}]}
        raise AssertionError("неожиданный url " + url)
    def bytes(self, url): return JAR[url[-1]]

logs = []
b = M.Builder(Fake("K"), "1.20.1", "fabric", logs.append, per_genre=2)
b.build("магия, sodium, xaero's minimap, несуществующий мод")
titles = [m["title"] for m in b.mods]
assert titles == ["Sodium", "Fabric API", "Xaero's Minimap", "Magic Thing"], titles
assert b.missing, b.missing  # несуществующий мод + базовые Lithium и т.д.
assert "несуществующий мод" in b.missing
with tempfile.TemporaryDirectory() as d:
    path, ok, rep = b.write_pack(d, "Тест")
    z = zipfile.ZipFile(path)
    names = z.namelist()
    assert ".minecraft/mods/sodium.jar" in names and ".minecraft/mods/xaero.jar" in names
    assert ".minecraft/mods/magic.jar" not in names  # контрольная сумма не совпала
    pack = json.loads(z.read("mmc-pack.json"))
    cm = {c["uid"]: c for c in pack["components"]}
    assert cm["net.minecraft"]["version"] == "1.20.1" and cm["net.fabricmc.fabric-loader"]["version"] == "0.15.11", pack
    assert cm["net.fabricmc.intermediary"]["version"] == "1.20.1", pack
    assert b"name=\xd0\xa2\xd0\xb5\xd1\x81\xd1\x82" in z.read("instance.cfg")
    assert "Magic Thing" in rep and "Не скачалось" in rep and "не нашёл" in rep.lower()
    assert ok == 3
    z.close()
# без ключа CurseForge: мод только на CF уходит в «не нашёл»
b2 = M.Builder(Fake(""), "1.20.1", "fabric", lambda s: None, base_opt=False)
b2.build("xaero's minimap")
assert b2.missing == ["Xaero's Minimap"]
print("modpack: все проверки прошли")

# установка прямо в папку экземпляра + определение версии из mmc-pack.json
with tempfile.TemporaryDirectory() as d:
    inst = os.path.join(d, "Моя")
    os.makedirs(os.path.join(inst, ".minecraft", "mods"))
    json.dump({"components": [{"uid": "net.minecraft", "version": "1.20.1"}, {"uid": "net.neoforged", "version": "47"}], "formatVersion": 1}, open(os.path.join(inst, "mmc-pack.json"), "w"))
    mods, mc, ld = M.detect_instance(inst)
    assert mods == os.path.join(inst, ".minecraft", "mods") and mc == "1.20.1" and ld == "neoforge", (mods, mc, ld)
    assert M.detect_instance(os.path.join(inst, ".minecraft", "mods"))[0] == os.path.join(inst, ".minecraft", "mods")
    open(os.path.join(mods, "fabric-api.jar"), "wb").write(b"old")
    b3 = M.Builder(Fake("K"), "1.20.1", "fabric", lambda s: None, base_opt=False)
    b3.build("sodium")
    md, ok, rep = b3.install_to(inst)
    assert sorted(os.listdir(mods)) == ["fabric-api.jar", "sodium.jar"] and ok == 2
    assert open(os.path.join(mods, "fabric-api.jar"), "rb").read() == JAR["b"]  # битый/недокачанный файл заменён целым
    assert not b3.bad
print("modpack: установка в папку проверена")

# каталог и ручной выбор
b4 = M.Builder(Fake("K"), "1.20.1", "fabric", lambda s: None, base_opt=False)
cat = b4.catalog("", "magic")
assert cat and cat[0]["id"] == "PM" and cat[0]["title"] == "Magic Thing"
b4.build("", [("PS", "Sodium")])
assert [m["title"] for m in b4.mods] == ["Sodium", "Fabric API"], b4.mods
assert b4.mods[0]["why"] == "выбрано вручную"
print("modpack: каталог и ручной выбор проверены")

# размер иконок
import struct
png = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 512, 512) + b"\x08\x06\x00\x00\x00"
assert M.png_width(png) == 512 and M.shrink_factor(512) == 11 and M.shrink_factor(48) == 1 and M.png_width(b"RIFFxxxxWEBP") == 0
assert M.shrink_factor(0) == 1
cat = M.Builder(Fake("K"), "1.20.1", "fabric", lambda s: None).catalog("", "magic")
assert "icon" in cat[0]
print("modpack: иконки проверены")

# ---- надёжность скачивания ----
class Flaky(Fake):
    """Первый раз отдаёт обрезанный файл, второй раз целый."""
    def __init__(self, *a):
        super().__init__(*a); self.calls = {}
    def bytes(self, url):
        n = self.calls[url] = self.calls.get(url, 0) + 1
        data = JAR[url[-1]]
        return data[: len(data) // 2] if n == 1 else data
with tempfile.TemporaryDirectory() as d:
    mods = os.path.join(d, "inst", ".minecraft", "mods"); os.makedirs(mods)
    open(os.path.join(mods, "sodium.jar"), "wb").write(JAR["a"][:10])     # недокачанный файл от прошлого раза
    open(os.path.join(mods, "xyz.jar.part"), "wb").write(b"junk")
    b5 = M.Builder(Flaky("K"), "1.20.1", "fabric", lambda s: None, base_opt=False); b5.retry_wait = 0
    b5.build("sodium")
    md, ok, rep = b5.install_to(os.path.join(d, "inst"))
    assert ok == 2 and not b5.bad, (ok, b5.bad)
    assert open(os.path.join(mods, "sodium.jar"), "rb").read() == JAR["a"]
    assert not [f for f in os.listdir(mods) if f.endswith(".part")]
    assert "Скачано и проверено: 2 из 2" in rep
# если файл совсем не скачивается, это честно сообщается
class Dead(Fake):
    def bytes(self, url):
        if url.endswith("b"): raise IOError("обрыв связи")
        return JAR[url[-1]]
with tempfile.TemporaryDirectory() as d:
    logs2 = []
    b6 = M.Builder(Dead("K"), "1.20.1", "fabric", logs2.append, base_opt=False); b6.retry_wait = 0
    b6.build("sodium")
    md, ok, rep = b6.install_to(os.path.join(d, "x"))
    assert ok == 1 and len(b6.bad) == 1 and b6.bad[0][0] == "Fabric API", b6.bad
    assert any(l.startswith("ВНИМАНИЕ") for l in logs2) and not any(l.startswith("Готово") for l in logs2)
    assert "Не скачалось" in rep
print("modpack: надёжное скачивание проверено")

# ---- создание сборки в Prism ----
with tempfile.TemporaryDirectory() as d:
    inst_dir = os.path.join(d, "instances"); os.makedirs(inst_dir)
    b7 = M.Builder(Fake("K"), "1.20.1", "fabric", lambda s: None, base_opt=False); b7.build("sodium")
    p1 = b7.create_instance(inst_dir, "Моя сборка")
    p2 = b7.create_instance(inst_dir, "Моя сборка")
    assert os.path.basename(p1) == "Моя сборка" and os.path.basename(p2) == "Моя сборка (2)"
    assert os.path.exists(os.path.join(p1, "instance.cfg")) and "name=Моя сборка" in open(os.path.join(p1, "instance.cfg"), encoding="utf-8").read()
    pk = json.load(open(os.path.join(p1, "mmc-pack.json"), encoding="utf-8"))
    assert [c["uid"] for c in pk["components"]] == ["net.minecraft", "net.fabricmc.intermediary", "net.fabricmc.fabric-loader"] and pk["components"][0]["version"] == "1.20.1"
    assert sorted(os.listdir(os.path.join(p1, ".minecraft", "mods"))) == ["fabric-api.jar", "sodium.jar"]
# поиск Prism
with tempfile.TemporaryDirectory() as h:
    env = dict(os.environ)
    try:
        os.environ["HOME"] = h; os.environ["USERPROFILE"] = h; os.environ["APPDATA"] = os.path.join(h, "AppData", "Roaming"); os.environ["LOCALAPPDATA"] = os.path.join(h, "AppData", "Local")
        root_dir = os.path.join(h, "AppData", "Roaming") if os.name == "nt" else (os.path.join(h, "Library", "Application Support") if sys.platform == "darwin" else os.path.join(h, ".local", "share"))
        assert M.find_prism() == []
        pl = os.path.join(root_dir, "PrismLauncher"); os.makedirs(os.path.join(pl, "instances"))
        found = M.find_prism()
        assert found == [("PrismLauncher", os.path.join(pl, "instances"))], found
        open(os.path.join(pl, "prismlauncher.cfg"), "w").write("[General]\nInstanceDir=" + os.path.join(h, "мои сборки") + "\n")
        os.makedirs(os.path.join(h, "мои сборки"))
        assert M.find_prism()[0][1] == os.path.join(h, "мои сборки"), M.find_prism()
    finally:
        os.environ.clear(); os.environ.update(env)
print("modpack: Prism и создание сборки проверены")

# ---- размер сборки и ИИ ----
class Big(Fake):
    def json(self, url, headers=None):
        u = urllib.parse.urlparse(url); q = urllib.parse.parse_qs(u.query)
        if u.path.endswith("/search") and "modrinth" in url and not q.get("query", [""])[0]:
            off = int(q.get("offset", ["0"])[0])
            return {"hits": [{"project_id": "P%d_%d" % (off, i), "title": "Mod %d %d" % (off, i)} for i in range(20)]}
        if "/project/P" in u.path and u.path.endswith("/version"):
            pid = u.path.split("/")[-2]
            return [{"version_type": "release", "files": [{"primary": True, "filename": pid + ".jar", "url": "https://x/a", "hashes": {"sha1": sha(JAR["a"])}}], "dependencies": []}]
        return super().json(url, headers)
b8 = M.Builder(Big("K"), "1.20.1", "fabric", lambda s: None, base_opt=False, target=50)
b8.build("")
assert len(b8.mods) == 50, len(b8.mods)
class AI(Fake):
    def post_json(self, url, body, headers=None):
        assert "openrouter.ai" in url and headers["Authorization"] == "Bearer sk-or-x" and body["model"] == "m1"
        return {"choices": [{"message": {"content": "```json\n{\"mods\":[\"Sodium\",\"Bad, name\"],\"genres\":[\"magic\",\"bogus\"],\"note\":\"ок\"}\n```"}}]}
found, note = M.ai_pick(AI(), "sk-or-x", "m1", "хочу магию", "1.20.1", "fabric")
assert found == "mod:Sodium, маг" and note == "ок", (found, note)
assert M.clean_key('  "Bearer sk-or-abc"\n') == "sk-or-abc"
print("modpack: размер сборки и ИИ проверены")

# ---- полный каталог по страницам ----
class Cat(Fake):
    def json(self, url, headers=None):
        u = urllib.parse.urlparse(url); q = urllib.parse.parse_qs(u.query)
        if u.path.endswith("/search") and "modrinth" in url:
            flat = [x for f in json.loads(q["facets"][0]) for x in f]
            off, lim = int(q["offset"][0]), int(q["limit"][0])
            self.last = (flat, q["index"][0], off, lim)
            n = max(0, min(lim, 120 - off))
            return {"total_hits": 120, "hits": [{"project_id": "P%d" % (off + i), "title": "Mod %d" % (off + i), "downloads": 5} for i in range(n)]}
        return super().json(url, headers)
c = Cat("K")
bc = M.Builder(c, "1.20.1", "fabric", lambda s: None)
items, total = bc.catalog_page("", None, 50, 0)
assert len(items) == 50 and total == 120 and "categories!=library" in c.last[0] and c.last[1] == "downloads"
items, total = bc.catalog_page("", None, 50, 100, "updated", True)
assert len(items) == 20 and "categories!=library" not in c.last[0] and c.last[1:] == ("updated", 100, 50)
print("modpack: каталог по страницам проверен")

# несовместимые моды и потерянные зависимости
class Inc(M.Net):
    def json(self, url, headers=None):
        p = urllib.parse.urlparse(url).path
        F = lambda n: [{"primary": True, "filename": n + ".jar", "url": "https://x/" + n, "hashes": {}}]
        if "/project/A/version" in p: return [{"version_type": "release", "files": F("a"), "dependencies": [{"dependency_type": "incompatible", "project_id": "B"}]}]
        if "/project/B/version" in p: return [{"version_type": "release", "files": F("b"), "dependencies": []}]
        if "/project/C/version" in p: return [{"version_type": "release", "files": F("c"), "dependencies": [{"dependency_type": "required", "project_id": "D"}]}]
        if "/project/D/version" in p: return []
        if p.endswith("/project/D"): return {"title": "Dep"}
        return {}
bi = M.Builder(Inc(""), "1.20.1", "fabric", lambda s: None, base_opt=False)
assert bi.add_mr("A", "Aa", "t") and not bi.add_mr("B", "Bb", "t")
assert [m["title"] for m in bi.mods] == ["Aa"], bi.mods          # B не дружит с A
assert bi.add_mr("C", "Cc", "t") is False
assert [m["title"] for m in bi.mods] == ["Aa"], bi.mods          # C убран: нет D
bq = M.Builder(Inc(""), "1.20.1", "quilt", lambda s: None, base_opt=False)
assert bq.cats() == ["quilt", "fabric"] and "quilt" in M.LOADER_UID
print("modpack: несовместимость, зависимости и Quilt проверены")

# запуск игры и обычный лаунчер
with tempfile.TemporaryDirectory() as td:
    class V(M.Net):
        def json(self, url, headers=None):
            if "meta.fabricmc.net/v2/versions/loader/1.20.1/0.15.11/profile/json" in url:
                return {"id": "fabric-loader-0.15.11-1.20.1", "inheritsFrom": "1.20.1", "libraries": []}
            if "meta.fabricmc.net" in url: return [{"version": "0.15.11", "stable": True}]
            return {}
    mj = os.path.join(td, "mc"); os.makedirs(mj)
    with open(os.path.join(mj, "launcher_profiles.json"), "w") as f: json.dump({"profiles": {"old": {"name": "old"}}, "version": 3}, f)
    bv = M.Builder(V(""), "1.20.1", "fabric", lambda s: None, base_opt=False)
    bv.mods = []
    game, pid = bv.create_vanilla("Моя сборка", mojang_dir=mj)
    assert os.path.isdir(os.path.join(game, "mods")), game
    assert os.path.exists(os.path.join(mj, "versions", "fabric-loader-0.15.11-1.20.1", "fabric-loader-0.15.11-1.20.1.json"))
    pf = json.load(open(os.path.join(mj, "launcher_profiles.json")))
    assert "old" in pf["profiles"] and pf["profiles"][pid]["lastVersionId"] == "fabric-loader-0.15.11-1.20.1" and pf["profiles"][pid]["gameDir"] == game, pf
    assert os.path.exists(os.path.join(mj, "launcher_profiles.json.zeksi-bak"))
    try:
        M.Builder(V(""), "1.20.1", "forge", lambda s: None).create_vanilla("x", mojang_dir=mj); assert 0
    except RuntimeError as e: assert "Prism" in str(e)
    # Prism
    inst = os.path.join(td, "Prism", "instances"); os.makedirs(inst)
    exe = os.path.join(td, "Prism", "prismlauncher.exe"); open(exe, "w").close()
    calls = []
    ok_, msg = M.launch_prism(inst, os.path.join(inst, "Моя сборка"), run=calls.append)
    assert ok_ and calls == [[exe, "--launch", "Моя сборка"]], calls
    def boom(cmd): raise FileNotFoundError
    ok_, msg = M.launch_prism(inst, os.path.join(inst, "Моя сборка"), run=boom, exists=lambda p: False)
    assert not ok_ and "Prism" in msg
    ok_, _ = M.launch_mojang(run=lambda c: None); assert ok_
    ok_, _ = M.launch_mojang(run=boom, exists=lambda p: False); assert not ok_
print("modpack: запуск игры и обычный лаунчер проверены")

# Regression: AI names must not be consumed as genres.
assert M.parse_wish("mod:Magic Thing, mod:Storage Drawers, маг") == (["magic"], ["Magic Thing", "Storage Drawers"])

class Pinned(M.Net):
    def json(self, url, headers=None):
        p = urllib.parse.urlparse(url).path
        def ver(pid, vid, deps=(), mc="1.20.1"):
            return {"id": vid, "project_id": pid, "game_versions": [mc], "loaders": ["fabric"],
                    "version_type": "release", "files": [{"filename": pid + ".jar", "url": "https://x/a"}],
                    "dependencies": list(deps)}
        if p.endswith("/project/root/version"):
            return [ver("root", "r1", [{"dependency_type": "required", "version_id": "d1"}])]
        if p.endswith("/version/d1"):
            return ver("dep", "d1")
        if p.endswith("/project/dep"):
            return {"title": "Dependency"}
        if p.endswith("/project/broken/version"):
            return [ver("broken", "b1", [{"dependency_type": "required", "version_id": "bad"}])]
        if p.endswith("/version/bad"):
            return ver("dep", "bad", mc="1.21.1")
        return {}

bp = M.Builder(Pinned(), "1.20.1", "fabric", lambda s: None, base_opt=False)
assert bp.add_mr("root", "Root", "test")
assert [(m["pid"], m["version_id"]) for m in bp.mods] == [("root", "r1"), ("dep", "d1")]
assert not bp.add_mr("broken", "Broken", "test")
assert [m["pid"] for m in bp.mods] == ["root", "dep"]
print("modpack: pinned dependency and rollback verified")

# An incompatible newest version may be skipped in favor of a compatible older one.
class AlternativeNet:
    def json(self, url, headers=None):
        if "/project/alternative/version" in url:
            return [
                {"id":"new", "project_id":"alternative", "version_type":"release", "files":[{"filename":"new.jar","url":"https://x/new"}],
                 "dependencies":[{"dependency_type":"required","project_id":"nonexistent"}]},
                {"id":"old", "project_id":"alternative", "version_type":"release", "files":[{"filename":"old.jar","url":"https://x/old"}],"dependencies":[]}]
        if "/project/nonexistent/version" in url:
            return []
        if "/project/nonexistent" in url:
            return {"title":"Missing"}
        return []
# Use minimal independent fake instead of network.
class AlternativeFixture:
    json = AlternativeNet.json
alt = P.Builder(AlternativeFixture(), "1.21.1", "fabric", lambda _:None)
assert alt.add_mr("alternative", "Alternative", "test")
assert [m["version_id"] for m in alt.mods] == ["old"]
print("Modrinth candidate fallback verified")
