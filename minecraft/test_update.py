# -*- coding: utf-8 -*-
import io, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mc_core as C, mc_update as U

def rel(body, names):
    return json.dumps({"body": body, "assets": [{"name": n, "browser_download_url": "https://github.com/" + U.REPO + "/releases/download/launcher/" + n, "size": 4} for n in names]}).encode()
f = lambda r: (lambda u: r)
assert U.check(f(rel("build: abcdef1234", ["Torchlight-Setup.exe"])), "abcdef1999", "Setup.exe") is None, "та же сборка"
r = U.check(f(rel("Скачай. build: 1234567890abc", ["Torchlight-mac.zip", "Torchlight-Setup.exe"])), "abcdef1", "Setup.exe")
assert r["name"] == "Torchlight-Setup.exe" and r["auto"] and r["build"].startswith("1234567")
assert U.check(f(rel("build: 1234567", ["Torchlight-mac.zip"])), "abcdef1", "Setup.exe") is None, "нет файла для этой системы"
assert U.check(f(rel("без номера", ["Torchlight-Setup.exe"])), "abcdef1", "Setup.exe") is None
assert U.check(f(rel("build: 1234567", ["Torchlight-Setup.exe"])), "", "Setup.exe") is None, "из исходников не проверяем"
def boom(u): raise IOError("нет сети")
assert U.check(boom, "abcdef1", "Setup.exe") is None
class R(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): pass
import hashlib
DG = "sha256:" + hashlib.sha256(b"DATA").hexdigest()
p = U.download({"url": "https://x/a", "name": "a.exe", "size": 4, "digest": DG}, opener=lambda u: R(b"DATA"))
assert open(p, "rb").read() == b"DATA"
try: U.download({"url": "https://x/a", "name": "a.exe", "size": 9, "digest": DG}, opener=lambda u: R(b"DATA")); assert 0
except C.LauncherError as e: assert "не полностью" in str(e)
for bad in ({"url": "http://x/a", "digest": DG}, {"url": "https://x/a"}, {"url": "https://x/a", "digest": "sha256:zz"}):
    try: U.download(dict(bad, name="a.exe", size=4), opener=lambda u: R(b"DATA")); assert 0, bad
    except C.LauncherError: pass
def evil(u): return json.dumps({"body": "build: 1234567890abc", "assets": [{"name": "Torchlight-Setup.exe", "browser_download_url": "http://evil/x.exe", "size": 0}]}).encode()
assert U.check(evil, "abcdef1", "Setup.exe") is None, "чужой адрес"
calls = []; U.run_installer("x.exe", lambda c: calls.append(c)); assert calls[0][1:] == ["/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"]
print("обновления: проверка версии, скачивание и запуск установщика проверены")

# DEV channel: never choose a stable or older release.
devtag = "torchlight-dev-1234567890ab"
devasset = {"name": "Torchlight-Setup.exe", "browser_download_url": "https://github.com/" + U.REPO + "/releases/download/" + devtag + "/Torchlight-Setup.exe", "size": 4}
def dev_fetch(url):
    if "/compare/" in url:
        return json.dumps({"status": "ahead"}).encode()
    return json.dumps([{"tag_name": devtag, "prerelease": True, "target_commitish": "1234567890abcdef", "assets": [devasset]}]).encode()
assert U.check(dev_fetch, "abcdef1234567890", "Setup.exe", branch="torchlight-dev")["build"] == "1234567890ab"
assert U.check(dev_fetch, "1234567890abcdef", "Setup.exe", branch="torchlight-dev") is None
def older_fetch(url):
    return b'{"status":"behind"}' if "/compare/" in url else dev_fetch(url)
assert U.check(older_fetch, "abcdef1234567890", "Setup.exe", branch="torchlight-dev") is None

# GitHub asset digest must be verified when provided.
import hashlib
assert U.download({"url":"https://x/a","name":"a.exe","size":4,"digest":"sha256:"+hashlib.sha256(b"DATA").hexdigest()}, opener=lambda u: R(b"DATA"))
try:
    U.download({"url":"https://x/a","name":"a.exe","size":4,"digest":"sha256:"+"0"*64}, opener=lambda u: R(b"DATA"))
    assert False
except C.LauncherError as e:
    assert "Контрольная сумма" in str(e)
