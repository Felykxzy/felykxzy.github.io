# -*- coding: utf-8 -*-
"""Рисует иконку лаунчера (золотой кубик) в zeksi.ico. Запускается при сборке установщика."""
import sys
from PIL import Image, ImageDraw


def cube(size):
    s = size * 4
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pad = int(s * 0.07)
    d.rounded_rectangle([pad, pad, s - pad, s - pad], radius=int(s * 0.22), fill=(14, 18, 24, 255))
    cx, top, bot = s / 2, s * 0.2, s * 0.8
    w, h = s * 0.3, s * 0.15
    up = [(cx, top), (cx + w, top + h), (cx, top + 2 * h), (cx - w, top + h)]
    left = [(cx - w, top + h), (cx, top + 2 * h), (cx, bot), (cx - w, bot - h)]
    right = [(cx + w, top + h), (cx, top + 2 * h), (cx, bot), (cx + w, bot - h)]
    d.polygon(left, fill=(224, 134, 10, 255))
    d.polygon(right, fill=(255, 176, 32, 255))
    d.polygon(up, fill=(255, 210, 122, 255))
    r = s * 0.035
    d.ellipse([cx - r, top + 2 * h - r, cx + r, top + 2 * h + r], fill=(43, 26, 0, 255))
    return im.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "zeksi.ico"
    base = cube(256)
    base.save(out, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("иконка:", out)
