# -*- coding: utf-8 -*-
import io, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mc_core as C, mc_update as U

def rel(body, names):
    return json.dumps({"body": body, "assets": [{"name": n, "browser_download_url": "http://x/" + n, "size": 4} for n in names]}).encode()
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
p = U.download({"url": "u", "name": "a.exe", "size": 4}, opener=lambda u: R(b"DATA"))
assert open(p, "rb").read() == b"DATA"
try: U.download({"url": "u", "name": "a.exe", "size": 9}, opener=lambda u: R(b"DATA")); assert 0
except C.LauncherError as e: assert "не полностью" in str(e)
calls = []; U.run_installer("x.exe", lambda c: calls.append(c)); assert calls[0][1:] == ["/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"]
print("обновления: проверка версии, скачивание и запуск установщика проверены")
