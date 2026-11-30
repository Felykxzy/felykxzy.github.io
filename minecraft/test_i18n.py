# -*- coding: utf-8 -*-
"""Проверка переводов: каждый T("ключ") из окна есть на всех языках, наборы ключей одинаковые."""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zeksi_i18n as I
import zeksi_modpack as P

src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "zeksi_qt.py"), encoding="utf-8").read()
used = {k for k in re.findall(r'\bT\("([^"]+)"', src) if not k.endswith("_") and "%" not in k}
used |= {"g_" + k for _, k in P.GENRE_LABELS if k} | {"size_%d" % v for _, v in P.SIZES} | {"theme_dark", "theme_light", "theme_system", "crash_oom", "crash_java_version", "crash_graphics", "crash_duplicate"}
for lang, d in I.TR.items():
    miss = sorted(used - set(d))
    assert not miss, "нет перевода (%s): %s" % (lang, miss)
    for k, v in d.items():
        assert v.strip(), (lang, k)
base = I.TR["ru"]
for lang, d in I.TR.items():
    assert set(d) == set(base), (lang, set(d) ^ set(base))
    for k, v in d.items():   # одинаковые подстановки %s/%d
        assert sorted(re.findall(r"%[sd]", v)) == sorted(re.findall(r"%[sd]", base[k])), (lang, k)
assert I.detect_lang("uk_UA") == "uk" and I.detect_lang("ru_RU") == "ru" and I.detect_lang("de_DE") == "en"
I.set_lang("en"); assert I.T("min_ago", 5) == "5 min ago"
print("переводы: %d ключей, ru/uk/en совпадают" % len(base))
