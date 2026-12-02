# -*- coding: utf-8 -*-
"""Zexora — настоящее окно Windows на Qt (PySide6), как у Prism.
Внутри тот же движок (zeksi_app.App), что и раньше: сборки, моды, игра, аккаунты."""
import json
import os
import re
import sys
import threading
import time
import traceback
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import mc_core as C  # noqa: E402
import zeksi_modpack as P  # noqa: E402
import zeksi_app as ENG  # noqa: E402
import mc_update as UPD  # noqa: E402
from zeksi_i18n import T, set_lang, detect_lang, LANGS  # noqa: E402

from PySide6.QtCore import Qt, QTimer, QObject, Signal, QSize, QRectF, QPointF, QLocale  # noqa: E402
from PySide6.QtGui import (QPainter, QColor, QLinearGradient, QRadialGradient, QBrush, QPixmap, QIcon, QPainterPath, QFont, QFontDatabase, QRawFont, QKeySequence,  # noqa: E402
                           QShortcut, QDesktopServices, QPolygonF)
from PySide6.QtCore import QUrl, QFileSystemWatcher  # noqa: E402
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,  # noqa: E402
                               QGridLayout, QScrollArea, QLineEdit, QComboBox, QSpinBox, QCheckBox, QPlainTextEdit, QTabWidget,
                               QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QListWidget, QListWidgetItem,
                               QStackedWidget, QDialog, QFormLayout, QProgressBar, QMessageBox, QFileDialog, QSizePolicy,
                               QDialogButtonBox, QInputDialog)
from PySide6.QtGui import QImage  # noqa: E402

OFFLINE = bool(os.environ.get("ZEKSI_OFFLINE"))

# ============================================================== тема
PAL = {
    "dark": dict(bg="#0b0e13", side="#0e1218", surf="#121821", raised="#18202b", line="#222c39", ink="#e9eff6", muted="#8996a8",
                 accent="#ffb020", accent2="#ffc95a", accent_ink="#2b1a00", danger="#ff6b6b", ok="#5fd38d"),
    "light": dict(bg="#f4f1ec", side="#ece8e1", surf="#ffffff", raised="#f3efe8", line="#ddd6ca", ink="#1c2430", muted="#6b7482",
                  accent="#d97f00", accent2="#e89a2a", accent_ink="#ffffff", danger="#c0392b", ok="#1f8f4e"),
}

QSS = """
* { font-family: "@ui_font"; font-size: 13px; }
QWidget { color: @ink; }
QMainWindow, QDialog, #root { background: @bg; }
#side { background: @side; border-right: 1px solid @line; }
#bottom { background: @side; border-top: 1px solid @line; }
QStackedWidget, QScrollArea, #page, #inner { background: transparent; border: none; }
QLabel { background: transparent; }
QLabel[role="h1"] { font-size: 26px; font-weight: 800; }
QLabel[role="h2"] { font-size: 16px; font-weight: 700; }
QLabel[role="h3"] { font-size: 14px; font-weight: 700; }
QLabel[role="muted"] { color: @muted; }
QLabel[role="accent"] { color: @accent; font-weight: 700; }
QPushButton { background: @raised; border: 1px solid @line; border-radius: 9px; padding: 8px 15px; color: @ink; }
QPushButton:hover { border-color: @accent; }
QPushButton:disabled { color: @muted; border-color: @line; }
QPushButton[kind="primary"] { background: @accent; color: @accent_ink; border: none; font-weight: 700; }
QPushButton[kind="primary"]:hover { background: @accent2; }
QPushButton[kind="primary"]:disabled { background: @raised; color: @muted; }
QPushButton[kind="danger"]:hover { border-color: @danger; color: @danger; }
QPushButton[kind="nav"], QPushButton[kind="quick"] { text-align: left; background: transparent; border: none; padding: 9px 12px; color: @muted; border-radius: 9px; }
QPushButton[kind="nav"]:hover, QPushButton[kind="quick"]:hover { background: @raised; color: @ink; }
QPushButton[kind="nav"][active="true"], QPushButton[kind="quick"][active="true"] { background: @raised; color: @accent; font-weight: 700; }
QPushButton[kind="pill"] { background: transparent; border: none; border-radius: 19px; padding: 8px 18px; color: @muted; font-weight: 600; }
QPushButton[kind="pill"]:hover { background: @raised; color: @ink; }
QPushButton[kind="pill"][active="true"] { background: @raised; color: @accent; }
#topbar { background: @side; border-bottom: 1px solid @line; }
QPushButton[kind="flat"] { background: transparent; border: none; color: @muted; padding: 6px 10px; }
QPushButton[kind="flat"]:hover { color: @accent; }
QPushButton[kind="small"] { padding: 5px 11px; border-radius: 8px; }
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit { background: @surf; border: 1px solid @line; border-radius: 9px; padding: 7px 10px; selection-background-color: @accent; selection-color: @accent_ink; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus { border-color: @accent; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView { background: @surf; border: 1px solid @line; selection-background-color: @raised; selection-color: @accent; outline: none; }
QSpinBox::up-button, QSpinBox::down-button { width: 0; border: none; }
QListWidget, QTableWidget { background: @surf; border: 1px solid @line; border-radius: 12px; outline: none; gridline-color: @line; }
QListWidget::item { padding: 8px 10px; border-radius: 8px; }
QListWidget::item:selected, QTableWidget::item:selected { background: @raised; color: @accent; }
QHeaderView::section { background: @surf; color: @muted; border: none; border-bottom: 1px solid @line; padding: 8px 10px; font-weight: 600; }
QTabWidget::pane { border: none; top: 8px; }
QTabBar { background: transparent; }
QTabBar::tab { background: transparent; color: @muted; padding: 9px 11px; margin-right: 2px; border-bottom: 2px solid transparent; font-weight: 600; }
QTabBar::tab:selected { color: @accent; border-bottom: 2px solid @accent; }
QTabBar::tab:hover { color: @ink; }
QScrollBar:vertical { background: transparent; width: 11px; margin: 2px; }
QScrollBar::handle:vertical { background: @line; border-radius: 4px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background: @muted; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { height: 0; background: none; }
QScrollBar:horizontal { height: 0; }
QProgressBar { background: @raised; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; text-align: center; }
QProgressBar::chunk { background: @accent; border-radius: 3px; }
QCheckBox { spacing: 9px; }
QCheckBox::indicator { width: 18px; height: 18px; border-radius: 5px; border: 1px solid @line; background: @surf; }
QCheckBox::indicator:checked { background: @accent; border-color: @accent; }
QSlider::groove:horizontal { height: 6px; background: @raised; border-radius: 3px; }
#card { background: @surf; border: 1px solid @line; border-radius: 14px; }
#card:hover { border-color: @accent; }
#row { background: @surf; border: 1px solid @line; border-radius: 12px; }
#row:hover { border-color: @accent; }
#panel { background: @surf; border: 1px solid @line; border-radius: 14px; }
#toast { background: @raised; border: 1px solid @line; border-radius: 11px; }
#toast[kind="err"] { border-color: @danger; }
#toast[kind="ok"] { border-color: @ok; }
#hero { background: transparent; }
QToolTip { background: @raised; color: @ink; border: 1px solid @line; padding: 5px 8px; }
QMenu { background: @surf; border: 1px solid @line; }
QMessageBox { background: @bg; }
"""


UI_FONT = "Sans Serif"
MONO_FONT = "Monospace"
FONT_SAMPLE = "Zexora 0123456789 ABC xyz АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ абвгдеёжзийклмнопрстуфхцчшщъыьэюя ЄІЇҐ єіїґ"


def make_qss(name):
    p = PAL[name]
    s = QSS.replace("@ui_font", UI_FONT)
    for k in sorted(p, key=len, reverse=True):
        s = s.replace("@" + k, p[k])
    return s


def resolve_theme(setting, app):
    if setting in ("dark", "light"):
        return setting
    try:
        return "dark" if app.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"
    except Exception:
        return "dark"


def repolish(w):
    w.style().unpolish(w)
    w.style().polish(w)


# ============================================================== помощники
class Bus(QObject):
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(self._run)

    def _run(self, f):
        try:
            f()
        except Exception:
            traceback.print_exc()


BUS = None


def run_async(fn, ok=None, err=None):
    """Работа в отдельном потоке, ответ возвращается в окно."""
    def work():
        try:
            r = fn()
        except Exception as e:  # noqa
            if err:
                BUS.call.emit(lambda e=e: err(e))
            return
        if ok:
            BUS.call.emit(lambda r=r: ok(r))
    threading.Thread(target=work, daemon=True).start()


def lab(text="", role="", wrap=False):
    l = QLabel(text)
    if role:
        l.setProperty("role", role)
    l.setWordWrap(wrap)
    return l


def btn(text, kind="", slot=None, tip=""):
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    if slot:
        b.clicked.connect(lambda *_: slot())
    return b


class ElideLabel(QLabel):
    def __init__(self, text="", role=""):
        super().__init__("")
        if role:
            self.setProperty("role", role)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.full = ""
        self.set_full(text)

    def set_full(self, t):
        self.full = t
        self.setToolTip(t)
        self._fit()

    def _fit(self):
        w = max(self.width(), 20)
        self.setText(self.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideRight, w))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()


def fmt_num(n):
    n = int(n or 0)
    if n >= 1000000:
        return ("%.1f" % (n / 1e6)).replace(".0", "") + T("unit_m")
    if n >= 1000:
        return ("%.0f" % (n / 1e3) if n >= 10000 else ("%.1f" % (n / 1e3)).replace(".0", "")) + T("unit_k")
    return str(n)


def ago(t):
    if not t:
        return T("never_played")
    d = int(time.time() - t)
    if d < 90:
        return T("just_now")
    if d < 3600:
        return T("min_ago", d // 60)
    if d < 86400:
        return T("h_ago", d // 3600)
    k = d // 86400
    return T("yesterday") if k == 1 else T("d_ago", k)


def dur(sec):
    m = int(sec) // 60
    if m < 1:
        return T("dur_lt_min")
    h, mm = divmod(m, 60)
    return T("dur_h_m", h, mm) if h else T("dur_m", mm)


def crash_lines(c):
    out = []
    for x in (c or {}).get("causes", []):
        k = x.get("code")
        if k == "mod_requires":
            out.append(T("crash_mod_requires", x.get("mod", ""), x.get("dep", "")))
        elif k == "mixin":
            out.append(T("crash_mixin", x.get("mod", "")))
        elif k == "missing_class":
            out.append(T("crash_missing_class", x.get("cls", "")))
        elif k in ("oom", "java_version", "graphics", "duplicate"):
            out.append(T("crash_" + k))
        else:
            out.append(T("crash_unknown", x.get("exit")))
    return out


def skin_front(img, slim):
    """Вид скина спереди (как в Prism): голова, тело, руки, ноги и второй слой."""
    S = 10
    pm = QPixmap(16 * S, 32 * S)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    tall = img.height() >= 64

    def blit(sx, sy, w, h, dx, dy):
        p.drawImage(QRectF(dx * S, dy * S, w * S, h * S), img, QRectF(sx, sy, w, h))
    aw = 3 if slim else 4
    blit(8, 8, 8, 8, 4, 0)
    blit(20, 20, 8, 12, 4, 8)
    blit(44, 20, aw, 12, 4 - aw, 8)
    blit(36, 52, aw, 12, 12, 8) if tall else blit(44, 20, aw, 12, 12, 8)
    blit(4, 20, 4, 12, 4, 20)
    blit(20, 52, 4, 12, 8, 20) if tall else blit(4, 20, 4, 12, 8, 20)
    if tall:
        blit(40, 8, 8, 8, 4, 0)
        blit(20, 36, 8, 12, 4, 8)
        blit(44, 36, aw, 12, 4 - aw, 8)
        blit(52, 52, aw, 12, 12, 8)
        blit(4, 36, 4, 12, 4, 20)
        blit(4, 52, 4, 12, 8, 20)
    p.end()
    return pm


def loader_name(l):
    return {"vanilla": T("loader_vanilla"), "quilt": "Quilt", "fabric": "Fabric", "forge": "Forge", "neoforge": "NeoForge"}.get(l, l)


def mb(n):
    return ("%.1f " % (n / 1048576.0) + T("unit_mb")) if n > 1048576 else ("%d " % max(1, n // 1024) + T("unit_kb"))


# ============================================================== обложки (как на сайте, по названию)
M32 = 0xFFFFFFFF


def fnv(s):
    h = 2166136261
    b = (s or "").encode("utf-16-le")
    for i in range(0, len(b), 2):
        h ^= b[i] | (b[i + 1] << 8)
        h = (h * 16777619) & M32
    return h


class Rng:
    def __init__(self, seed):
        self.a = seed & M32

    def __call__(self):
        self.a = (self.a + 0x6D2B79F5) & M32
        a = self.a
        t = ((a ^ (a >> 15)) * (1 | a)) & M32
        t = ((t + (((t ^ (t >> 7)) * (61 | t)) & M32)) & M32) ^ t
        return ((t ^ (t >> 14)) & M32) / 4294967296.0


def hsl(h, s, l, a=1.0):
    c = QColor.fromHslF((h % 360) / 360.0, s, l)
    c.setAlphaF(a)
    return c


def paint_cover(p, w, h, name):
    """Мягкая обложка: небо, солнце и холмы. У каждого названия своя."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    s = max(w / 240.0, h / 120.0)
    p.translate((w - 240 * s) / 2.0, (h - 120 * s) / 2.0)
    p.scale(s, s)
    p.setPen(Qt.PenStyle.NoPen)
    r = Rng(fnv(name or "x"))
    hue = int(r() * 360)
    g = QLinearGradient(0, 0, 0, 120)
    g.setColorAt(0, hsl(hue, .58, .16))
    g.setColorAt(1, hsl(hue + 38, .66, .40))
    p.fillRect(QRectF(-4, -4, 248, 128), QBrush(g))
    cx = 30 + int(r() * 170) + 11
    cy = 14 + int(r() * 26) + 11
    glow = QRadialGradient(cx, cy, 52)
    glow.setColorAt(0, QColor(255, 240, 200, 130))
    glow.setColorAt(1, QColor(255, 240, 200, 0))
    p.fillRect(QRectF(cx - 52, cy - 52, 104, 104), QBrush(glow))
    p.setBrush(QColor(255, 246, 214, 240))
    p.drawEllipse(QPointF(cx, cy), 11, 11)
    for _ in range(14):
        x = r() * 240
        y = r() * 44
        a = .25 + r() * .5
        p.setBrush(QColor(255, 255, 255, int(a * 255)))
        p.drawEllipse(QPointF(x, y), 1.0, 1.0)
    layers = [(hsl(hue + 12, .40, .26), 62, .9), (hsl(hue + 22, .44, .19), 78, .95), (hsl(hue + 8, .38, .11), 96, 1.0)]
    for col, base, op in layers:
        y = base + int(r() * 10)
        pts = []
        for x in range(0, 264, 12):
            y += (int(r() * 3) - 1) * 6
            y = max(base - 14, min(base + 14, y))
            pts.append((float(x), float(y)))
        path = QPainterPath()
        path.moveTo(pts[0][0] - 12, pts[0][1])
        for i in range(1, len(pts)):
            mx, my = (pts[i - 1][0] + pts[i][0]) / 2.0, (pts[i - 1][1] + pts[i][1]) / 2.0
            path.quadTo(QPointF(pts[i - 1][0], pts[i - 1][1]), QPointF(mx, my))
        path.lineTo(pts[-1][0], pts[-1][1])
        path.lineTo(pts[-1][0], 130)
        path.lineTo(pts[0][0] - 12, 130)
        path.closeSubpath()
        col.setAlphaF(op)
        p.setBrush(col)
        p.drawPath(path)
    p.restore()


class Cover(QWidget):
    def __init__(self, name, h=104, radius=14, round_all=False, icon_path=""):
        super().__init__()
        self.name = name
        self.icon_path = icon_path
        self.custom_icon = QPixmap(icon_path) if icon_path else QPixmap()
        self.radius = radius
        self.round_all = round_all
        self.setFixedHeight(h)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, e):
        p = QPainter(self)
        path = QPainterPath()
        rr = self.radius
        path.addRoundedRect(QRectF(0, 0, self.width(), self.height() + (0 if self.round_all else rr)), rr, rr)
        p.setClipPath(path)
        paint_cover(p, self.width(), self.height(), self.name)
        if not self.custom_icon.isNull():
            sz = min(self.width(), self.height()) - 16
            pm = self.custom_icon.scaled(sz, sz, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap((self.width()-pm.width())//2, (self.height()-pm.height())//2, pm)


def cube_pixmap(size):
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    pad = size * 0.06
    p.setBrush(QColor(14, 18, 24))
    p.drawRoundedRect(QRectF(pad, pad, size - 2 * pad, size - 2 * pad), size * .22, size * .22)
    cx, top, bot, w, h = size / 2.0, size * .2, size * .8, size * .3, size * .15
    p.setBrush(QColor(224, 134, 10))
    p.drawPolygon(QPolygonF([QPointF(cx - w, top + h), QPointF(cx, top + 2 * h), QPointF(cx, bot), QPointF(cx - w, bot - h)]))
    p.setBrush(QColor(255, 176, 32))
    p.drawPolygon(QPolygonF([QPointF(cx + w, top + h), QPointF(cx, top + 2 * h), QPointF(cx, bot), QPointF(cx + w, bot - h)]))
    p.setBrush(QColor(255, 210, 122))
    p.drawPolygon(QPolygonF([QPointF(cx, top), QPointF(cx + w, top + h), QPointF(cx, top + 2 * h), QPointF(cx - w, top + h)]))
    p.end()
    return pm


def app_icon():
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(cube_pixmap(s))
    return ic


# ============================================================== сетка карточек
class CardGrid(QWidget):
    def __init__(self, cw=252, gap=16):
        super().__init__()
        self.cw, self.gap, self.items, self.cols = cw, gap, [], 0
        self.g = QGridLayout(self)
        self.g.setContentsMargins(0, 0, 0, 0)
        self.g.setSpacing(gap)

    def set_items(self, items):
        while self.g.count():
            self.g.takeAt(0)
        for w in self.items:
            w.setParent(None)
            w.deleteLater()
        self.items = items
        self.cols = 0
        self.reflow()

    def reflow(self):
        cols = max(1, (self.width() + self.gap) // (self.cw + self.gap))
        if cols == self.cols and self.g.count() == len(self.items):
            return
        self.cols = cols
        while self.g.count():
            self.g.takeAt(0)
        for c in range(self.g.columnCount() + 1):
            self.g.setColumnStretch(c, 0)
        for i, w in enumerate(self.items):
            self.g.addWidget(w, i // cols, i % cols, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            w.show()
        self.g.setColumnStretch(cols, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.reflow()


class Card(QFrame):
    clicked = Signal()
    play = Signal()

    def __init__(self, m, running):
        super().__init__()
        self.setObjectName("card")
        self.setFixedSize(252, 206)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(Cover(m["name"], 104, 13, icon_path=m.get("icon_path","")))
        body = QWidget()
        b = QVBoxLayout(body)
        b.setContentsMargins(14, 10, 14, 12)
        b.setSpacing(3)
        b.addWidget(ElideLabel(m["name"], "h3"))
        mods = T("mods_n", m.get("mods", 0)) if m["loader"] != "vanilla" else T("no_mods")
        b.addWidget(ElideLabel("%s · %s · %s" % (loader_name(m["loader"]), m["mc"], mods), "muted"))
        row = QHBoxLayout()
        row.addWidget(lab(T("running") if running else ago(m.get("last", 0)), "muted"))
        row.addStretch(1)
        pb = btn("▶  " + T("play"), "primary small", None)
        pb.setProperty("kind", "primary")
        pb.setEnabled(not running)
        pb.clicked.connect(lambda *_: self.play.emit())
        row.addWidget(pb)
        b.addLayout(row)
        v.addWidget(body)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


class Hero(QFrame):
    def __init__(self, m, running, on_open, on_play):
        super().__init__()
        self.setObjectName("hero")
        self.name = m["name"]
        self.setFixedHeight(180)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.on_open = on_open
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 22, 28, 22)
        k = lab(T("continue_playing"), "")
        k.setStyleSheet("color:#ffc95a;font-weight:700;")
        t = lab(m["name"], "")
        t.setStyleSheet("color:#fff;font-size:28px;font-weight:800;")
        s = lab("%s · %s · %s" % (loader_name(m["loader"]), m["mc"], ago(m.get("last", 0))), "")
        s.setStyleSheet("color:#d8dee8;")
        v.addWidget(k)
        v.addWidget(t)
        v.addWidget(s)
        v.addStretch(1)
        row = QHBoxLayout()
        pb = btn("▶  " + (T("running") if running else T("play")), "primary", on_play)
        pb.setEnabled(not running)
        pb.setMinimumWidth(150)
        row.addWidget(pb)
        row.addStretch(1)
        v.addLayout(row)

    def paintEvent(self, e):
        p = QPainter(self)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, self.width(), self.height()), 18, 18)
        p.setClipPath(path)
        paint_cover(p, self.width(), self.height(), self.name)
        g = QLinearGradient(0, 0, self.width(), 0)
        g.setColorAt(0, QColor(8, 10, 14, 225))
        g.setColorAt(.65, QColor(8, 10, 14, 90))
        g.setColorAt(1, QColor(8, 10, 14, 10))
        p.fillRect(self.rect(), QBrush(g))

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.on_open()


# ============================================================== всплывашки
class Toasts:
    def __init__(self, host):
        self.host, self.items = host, []

    def show(self, text, kind=""):
        f = QFrame(self.host)
        f.setObjectName("toast")
        f.setProperty("kind", kind)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(15, 11, 15, 11)
        l = QLabel(text)
        l.setWordWrap(True)
        lay.addWidget(l)
        f.setFixedWidth(360)
        f.show()
        f.setFixedHeight(max(lay.heightForWidth(360), 44))
        f.raise_()
        self.items.append(f)
        self.place()
        QTimer.singleShot(9000 if kind == "err" else 5000, lambda: self.remove(f))

    def remove(self, f):
        if f in self.items:
            self.items.remove(f)
        f.deleteLater()
        self.place()

    def place(self):
        y = self.host.height() - 58
        for f in reversed(self.items):
            f.move(self.host.width() - f.width() - 22, y - f.height())
            y -= f.height() + 8


# ============================================================== каталог модов
class ResultRow(QFrame):
    def __init__(self, it, installed, on_add, icon_cache, add_text=None):
        super().__init__()
        self.setObjectName("row")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(12)
        self.ico = QLabel()
        self.ico.setFixedSize(46, 46)
        self.ico.setStyleSheet("background:#222c39;border-radius:10px;")
        self.ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h.addWidget(self.ico)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(ElideLabel(it.get("title", "?"), "h3"))
        d = ElideLabel((it.get("desc") or "").replace("\n", " "), "muted")
        col.addWidget(d)
        h.addLayout(col, 1)
        h.addWidget(lab("↓ " + fmt_num(it.get("downloads", 0)), "muted"))
        if installed:
            b = btn("✓ " + T("installed"), "", None)
            b.setEnabled(False)
        else:
            b = btn("+ " + (add_text or T("add")), "primary", lambda: on_add(it, b))
        b.setMinimumWidth(110)
        h.addWidget(b)
        url = it.get("icon") or ""
        if url and not OFFLINE:
            if url in icon_cache:
                self._set(icon_cache[url])
            else:
                def load():
                    req = urllib.request.Request(url, headers={"User-Agent": "Zexora"})
                    return urllib.request.urlopen(req, timeout=8).read()

                def ok(data):
                    pm = QPixmap()
                    if pm.loadFromData(data):
                        pm = pm.scaled(46, 46, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                        icon_cache[url] = pm
                        try:
                            self._set(pm)
                        except RuntimeError:
                            pass
                run_async(load, ok)

    def _set(self, pm):
        self.ico.setPixmap(pm)
        self.ico.setStyleSheet("")


class CatalogTab(QWidget):
    def __init__(self, win, kind="mod"):
        super().__init__()
        self.win, self.name, self.offset, self.total, self.token, self.loaded = win, "", 0, 0, 0, False
        self.kind = kind
        self.added = set()
        self.icons = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(10)
        top = QHBoxLayout()
        self.src = QComboBox()
        self.src.addItems(["Modrinth", "CurseForge"])
        self.genre = QComboBox()
        self.genre.addItem(T("g_any"), "")
        for _, key in P.GENRE_LABELS:
            if key:
                self.genre.addItem(T("g_" + key), key)
        self.q = QLineEdit()
        self.q.setPlaceholderText(T("search_mods") if kind == "mod" else T("search_packs"))
        self.q.setClearButtonEnabled(True)
        top.addWidget(self.q, 1)
        if kind == "mod":
            top.addWidget(self.genre)
            top.addWidget(self.src)
        v.addLayout(top)
        self.hint = lab("", "muted")
        v.addWidget(self.hint)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setSpacing(6)
        self.list.setStyleSheet("QListWidget{border:none;background:transparent;} QListWidget::item{padding:0;}")
        v.addWidget(self.list, 1)
        self.more = btn(T("show_more"), "", self.load_more)
        self.more.hide()
        v.addWidget(self.more)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(450)
        self.timer.timeout.connect(self.reset)
        self.q.textChanged.connect(lambda *_: self.timer.start())
        self.genre.currentIndexChanged.connect(lambda *_: self.reset())
        self.src.currentIndexChanged.connect(lambda *_: self.reset())

    def set_instance(self, name):
        if name != self.name:
            self.name = name
            self.loaded = False
            self.list.clear()

    def showEvent(self, e):
        super().showEvent(e)
        if not self.loaded and self.name and not OFFLINE:
            self.reset()

    def reset(self):
        self.offset = 0
        self.list.clear()
        self.fetch()

    def load_more(self):
        self.offset += 30
        self.fetch()

    def fetch(self):
        if not self.name:
            return
        self.loaded = True
        self.token += 1
        tok = self.token
        q = {"instance": self.name, "q": self.q.text(), "source": self.src.currentText(), "genre": self.genre.currentData() or "",
             "offset": self.offset, "kind": self.kind}
        self.hint.setText(T("searching"))
        self.more.hide()

        def ok(r):
            if tok != self.token:
                return
            have = {m["title"].lower() for m in self.win.app.instance(self.name)["mods"]} if self.kind == "mod" else set(self.added)
            for it in r["items"]:
                row = ResultRow(it, it.get("title", "").lower() in have, self.add, self.icons)
                li = QListWidgetItem()
                li.setSizeHint(QSize(100, 70))
                self.list.addItem(li)
                self.list.setItemWidget(li, row)
            self.total = r["total"]
            self.hint.setText(T("found_n", self.total) if r["items"] or self.offset else T("nothing_found"))
            self.more.setVisible(self.list.count() < self.total and bool(r["items"]))

        def err(e):
            if tok == self.token:
                self.hint.setText(str(e))
        run_async(lambda: self.win.app.search(q) if self.kind == "mod" else self.win.app.pack_search(q), ok, err)

    def add(self, it, b):
        try:
            if self.kind == "mod":
                name, source, pid = self.name, self.src.currentText(), it["id"]
                b.setEnabled(False)
                b.setText(T("searching"))
                def failed(e):
                    try:
                        b.setEnabled(True)
                        b.setText(T("add"))
                    except RuntimeError:
                        pass
                    self.win.toast(str(e), "err")
                def choose(versions):
                    try:
                        b.setEnabled(True)
                        b.setText(T("add"))
                    except RuntimeError:
                        return
                    if self.name != name or self.src.currentText() != source:
                        return
                    if not versions:
                        self.win.toast(T("nothing_found"), "err")
                        return
                    labels = ["%s · %s [%s]" % (v["name"], v["type"], v["id"]) for v in versions]
                    label, accepted = QInputDialog.getItem(self, it.get("title", ""), "Version", labels, 0, False)
                    if not accepted:
                        return
                    try:
                        self.win.app.add_mod({"instance": name, "source": source, "id": pid, "title": it.get("title", ""),
                                              "version_id": versions[labels.index(label)]["id"]})
                        b.setEnabled(False)
                        b.setText(T("adding"))
                    except Exception as e:
                        failed(e)
                run_async(lambda: self.win.app.mod_versions(name, source, pid), choose, failed)
                return
            else:
                self.win.app.pack_add(self.name, self.kind, it["id"], it.get("title", ""))
                self.added.add(it.get("title", "").lower())
            b.setEnabled(False)
            b.setText(T("adding"))
        except Exception as e:  # noqa
            self.win.toast(str(e), "err")


class PacksTab(QWidget):
    """Шейдеры или ресурспаки: каталог Modrinth и список установленного."""

    def __init__(self, win, kind):
        super().__init__()
        self.win, self.kind, self.name = win, kind, ""
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)
        self.catalog = CatalogTab(win, kind)
        h.addWidget(self.catalog, 3)
        side = QVBoxLayout()
        side.setContentsMargins(0, 4, 0, 0)
        self.cap = lab("", "h3")
        side.addWidget(self.cap)
        self.files = QListWidget()
        side.addWidget(self.files, 1)
        side.addWidget(btn(T("remove_selected"), "danger", self.remove))
        side.addWidget(btn(T("open_folder_pack"), "", lambda: win.guard(lambda: win.app.open_folder(self.name, self.kind))))
        box = QWidget()
        box.setFixedWidth(260)
        box.setLayout(side)
        h.addWidget(box)

    def set_instance(self, name):
        self.name = name
        self.catalog.set_instance(name)

    def set_data(self, files):
        self.cap.setText(T("installed_n", len(files)))
        self.files.clear()
        for f in files:
            self.files.addItem(f["file"])

    def remove(self):
        it = self.files.currentItem()
        if not it:
            self.win.toast(T("pick_mod"), "")
            return
        self.win.guard(lambda: self.win.app.pack_remove(self.name, self.kind, it.text()))


class ServersTab(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.name, self.servers = win, "", []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 0)
        r = QHBoxLayout()
        r.addWidget(btn(T("srv_add"), "primary", self.add))
        r.addWidget(btn(T("srv_refresh"), "", self.ping_all))
        r.addStretch(1)
        r.addWidget(btn(T("srv_remove"), "danger", self.remove))
        self.join_b = btn("▶  " + T("srv_join"), "primary", self.join)
        r.addWidget(self.join_b)
        v.addLayout(r)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([T("srv_name"), T("srv_addr"), T("srv_status"), T("srv_ping")])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        hh = self.table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        v.addWidget(self.table, 1)
        self.hint = lab(T("srv_hint"), "muted", True)
        v.addWidget(self.hint)

    def set_instance(self, name):
        self.name = name

    def set_data(self, servers):
        old = [s["ip"] for s in self.servers]
        self.servers = servers
        if old == [s["ip"] for s in servers] and self.table.rowCount() == len(servers):
            return
        self.table.setRowCount(len(servers))
        for i, s in enumerate(servers):
            self.table.setItem(i, 0, QTableWidgetItem(s["name"]))
            self.table.setItem(i, 1, QTableWidgetItem(s["ip"]))
            self.table.setItem(i, 2, QTableWidgetItem("…" if not OFFLINE else "—"))
            self.table.setItem(i, 3, QTableWidgetItem(""))
        if not OFFLINE:
            self.ping_all()

    def ping_all(self):
        for i, s in enumerate(self.servers):
            ip = s["ip"]

            def ok(r, i=i, ip=ip):
                if i < self.table.rowCount() and self.table.item(i, 1) and self.table.item(i, 1).text() == ip:
                    self.table.item(i, 2).setText(T("srv_online", r["online"], r["max"]))
                    self.table.item(i, 3).setText("%d ms" % r["ms"])
                    self.table.item(i, 0).setToolTip(r.get("motd", ""))

            def err(e, i=i, ip=ip):
                if i < self.table.rowCount() and self.table.item(i, 1) and self.table.item(i, 1).text() == ip:
                    self.table.item(i, 2).setText(T("srv_offline"))
                    self.table.item(i, 3).setText("")
            run_async(lambda ip=ip: self.win.app.server_ping(ip), ok, err)

    def cur(self):
        r = self.table.currentRow()
        return self.servers[r] if 0 <= r < len(self.servers) else None

    def add(self):
        n, ok = QInputDialog.getText(self, T("srv_add"), T("srv_name_q"))
        if not ok:
            return
        a, ok = QInputDialog.getText(self, T("srv_add"), T("srv_addr_q"))
        if ok and a.strip():
            self.win.guard(lambda: self.win.app.server_add(self.name, n.strip(), a.strip()))

    def remove(self):
        s = self.cur()
        if not s:
            self.win.toast(T("srv_pick"), "")
            return
        self.win.guard(lambda: self.win.app.server_remove(self.name, s["ip"]))

    def join(self):
        s = self.cur()
        if not s:
            self.win.toast(T("srv_pick"), "")
            return
        self.win.play(self.name, s["ip"])


# ============================================================== страница сборки
class InstancePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.name, self.upd = win, "", None
        self.auto_checked = set()
        v = QVBoxLayout(self)
        v.setContentsMargins(32, 24, 32, 12)
        v.setSpacing(14)
        v.addWidget(btn("‹ " + T("back"), "flat", win.go_library), 0, Qt.AlignmentFlag.AlignLeft)
        head = QHBoxLayout()
        head.setSpacing(16)
        self.cover_holder = QVBoxLayout()
        self.cover_w = None
        head.addLayout(self.cover_holder)
        tcol = QVBoxLayout()
        tcol.setSpacing(4)
        self.title = ElideLabel("", "h1")
        self.title.setMinimumHeight(36)
        self.sub = lab("", "muted")
        tcol.addWidget(self.title)
        tcol.addWidget(self.sub)
        tcol.addSpacing(4)
        acts = QHBoxLayout()
        self.play_b = btn("▶  " + T("play"), "primary", self.play)
        self.play_b.setMinimumWidth(150)
        acts.addWidget(self.play_b)
        self.stop_b = btn("■  " + T("stop"), "danger", self.stop)
        self.stop_b.hide()
        acts.addWidget(self.stop_b)
        acts.addWidget(btn(T("folder"), "", self.folder))
        acts.addWidget(btn(T("export"), "", self.export, T("export_tip")))
        acts.addWidget(btn(T("duplicate"), "", self.duplicate, T("duplicate_tip")))
        acts.addWidget(btn(T("shortcut"), "", self.shortcut, T("shortcut_tip")))
        acts.addWidget(btn(T("delete"), "danger", self.delete))
        acts.addStretch(1)
        tcol.addLayout(acts)
        head.addLayout(tcol, 1)
        v.addLayout(head)
        self.crash_box = QFrame()
        self.crash_box.setObjectName("panel")
        self.crash_box.setStyleSheet("#panel{border-color:%s;}" % PAL["dark"]["danger"])
        cb = QVBoxLayout(self.crash_box)
        cb.setContentsMargins(16, 12, 16, 12)
        cb.setSpacing(4)
        self.crash_title = lab(T("crash_title"), "h3")
        self.crash_text = lab("", "", True)
        cb.addWidget(self.crash_title)
        cb.addWidget(self.crash_text)
        cr = QHBoxLayout()
        cr.addWidget(btn(T("crash_log"), "small", lambda: self.tabs.setCurrentIndex(6)))
        cr.addWidget(btn(T("crash_more_mem"), "small", self.more_mem))
        cr.addStretch(1)
        cb.addLayout(cr)
        self.crash_box.hide()
        v.addWidget(self.crash_box)
        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(False)
        v.addWidget(self.tabs, 1)
        # моды
        t1 = QWidget()
        l1 = QVBoxLayout(t1)
        l1.setContentsMargins(0, 4, 0, 0)
        r1 = QHBoxLayout()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(T("filter_mods"))
        self.filter.textChanged.connect(self.apply_filter)
        r1.addWidget(self.filter, 1)
        r1.addWidget(btn(T("add_mods"), "primary", lambda: self.tabs.setCurrentIndex(1)))
        r1.addWidget(btn(T("check_updates"), "", self.check_upd))
        self.upd_b = btn(T("apply_updates"), "", self.apply_upd)
        r1.addWidget(self.upd_b)
        l1.addLayout(r1)
        tools = QHBoxLayout()
        self.mod_state_filter = QComboBox()
        for label, key in (("mod_filter_all","all"),("mod_filter_enabled","enabled"),("mod_filter_disabled","disabled"),("mod_filter_locked","locked"),("mod_filter_updates","updates")):
            self.mod_state_filter.addItem(T(label), key)
        self.mod_state_filter.currentIndexChanged.connect(self.apply_filter)
        tools.addWidget(self.mod_state_filter)
        tools.addWidget(btn(T("lock_mods"), "", lambda: self.lock_selected(True)))
        tools.addWidget(btn(T("unlock_mods"), "", lambda: self.lock_selected(False)))
        tools.addStretch(1)
        tools.addWidget(lab(T("update_channel"), "muted"))
        self.update_channel = QComboBox()
        for label, key in (("channel_default","all"),("channel_release","release"),("channel_beta","beta"),("channel_alpha","alpha")):
            self.update_channel.addItem(T(label), key)
        self.update_channel.activated.connect(self.change_update_channel)
        tools.addWidget(self.update_channel)
        l1.addLayout(tools)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([T("col_mod"), T("col_source"), T("col_size")])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.table.setShowGrid(False)
        self._fill = False
        self.table.itemChanged.connect(self.on_check)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        l1.addWidget(self.table, 1)
        r2 = QHBoxLayout()
        self.mods_hint = lab("", "muted")
        r2.addWidget(self.mods_hint, 1)
        self.dep_b = btn("", "", self.install_missing)
        self.dep_b.hide()
        self.inc_b = btn("", "", self.off_incompat)
        self.inc_b.hide()
        r2.addWidget(self.dep_b)
        r2.addWidget(self.inc_b)
        r2.addWidget(btn(T("change_mod_version"), "", self.change_mod_version))
        r2.addWidget(btn(T("undo_mod_update"), "", self.undo_mod_update))
        r2.addWidget(btn(T("remove_selected"), "danger", self.remove_sel))
        l1.addLayout(r2)
        self.tabs.addTab(t1, T("tab_mods"))
        # каталог
        self.catalog = CatalogTab(win)
        self.tabs.addTab(self.catalog, T("tab_catalog"))
        self.shaders = PacksTab(win, "shader")
        self.tabs.addTab(self.shaders, T("tab_shaders"))
        self.rpacks = PacksTab(win, "resourcepack")
        self.tabs.addTab(self.rpacks, T("tab_resourcepacks"))
        self.servers_tab = ServersTab(win)
        self.tabs.addTab(self.servers_tab, T("tab_servers"))
        # миры
        t3 = QWidget()
        l3 = QVBoxLayout(t3)
        l3.setContentsMargins(0, 4, 0, 0)
        r3 = QHBoxLayout()
        r3.addWidget(btn(T("backup_now"), "primary", self.backup))
        r3.addWidget(btn(T("restore_worlds"), "", self.restore_worlds))
        r3.addWidget(btn(T("open_backups"), "", lambda: self.win.guard(lambda: self.win.app.open_folder(self.name, "backups"))))
        r3.addStretch(1)
        l3.addLayout(r3)
        l3.addWidget(lab(T("worlds_list"), "h3"))
        self.world_list = QListWidget()
        l3.addWidget(self.world_list, 1)
        wrow = QHBoxLayout()
        wrow.addWidget(btn(T("world_datapacks"), "", self.show_datapacks))
        wrow.addWidget(btn(T("open_worlds"), "", lambda: self.win.guard(lambda:self.win.app.open_folder(self.name,"worlds"))))
        wrow.addStretch(1)
        l3.addLayout(wrow)
        l3.addWidget(lab(T("backups_title"), "h3"))
        self.backups = QListWidget()
        l3.addWidget(self.backups, 1)
        self.tabs.addTab(t3, T("tab_worlds"))
        # журнал
        t4 = QWidget()
        l4 = QVBoxLayout(t4)
        l4.setContentsMargins(0, 4, 0, 0)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(800)
        self.log.setStyleSheet('QPlainTextEdit{font-family:"%s";font-size:12px;}' % MONO_FONT)
        l4.addWidget(self.log)
        self.tabs.addTab(t4, T("tab_log"))
        # настройки сборки
        t5 = QWidget()
        l5 = QVBoxLayout(t5)
        l5.setContentsMargins(0, 8, 0, 0)
        form = QFormLayout()
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(12)
        self.mem = QSpinBox()
        self.mem.setRange(1024, 32768)
        self.mem.setSingleStep(512)
        self.mem.setSuffix(" " + T("unit_mb"))
        self.mem.setMinimumWidth(180)
        self.jvm = QLineEdit()
        self.jvm.setPlaceholderText("-XX:+UseG1GC")
        mrow = QHBoxLayout()
        mrow.addWidget(self.mem)
        self.mem_b = btn(T("mem_auto"), "small", self.auto_mem)
        mrow.addWidget(self.mem_b)
        mrow.addStretch(1)
        form.addRow(T("memory"), mrow)
        form.addRow(T("jvm_args"), self.jvm)
        self.instance_java = QLineEdit()
        self.instance_java.setPlaceholderText(T("java_auto"))
        java_row = QHBoxLayout()
        java_row.addWidget(self.instance_java, 1)
        def browse_java():
            path, _ = QFileDialog.getOpenFileName(self, "Java", "", "Java (java java.exe javaw.exe);;All files (*)")
            if path:
                self.instance_java.setText(path)
        java_row.addWidget(btn(T("open"), "", browse_java))
        form.addRow("Java", java_row)
        l5.addLayout(form)
        self.mem_hint = lab("", "muted", True)
        l5.addWidget(self.mem_hint)
        l5.addWidget(lab(T("inst_settings_hint"), "muted", True))
        l5.addWidget(btn(T("save"), "primary", self.save_settings), 0, Qt.AlignmentFlag.AlignLeft)
        l5.addStretch(1)
        self.tabs.addTab(t5, T("tab_settings"))
        t6 = QWidget()
        l6 = QVBoxLayout(t6)
        l6.setContentsMargins(0, 8, 0, 0)
        l6.addWidget(lab(T("components"), "h3"))
        self.component_summary = lab("", "muted", True)
        l6.addWidget(self.component_summary)
        form6 = QFormLayout()
        vr = QHBoxLayout()
        self.ver_mc = QComboBox()
        self.ver_mc.setEditable(True)
        self.ver_mc.setMinimumWidth(130)
        self.ver_ld = QComboBox()
        for k in ("fabric", "quilt", "forge", "neoforge", "vanilla"):
            self.ver_ld.addItem(loader_name(k), k)
        form6.addRow("Minecraft", self.ver_mc)
        form6.addRow(T("component_loader"), self.ver_ld)
        self.loader_pin = QLineEdit()
        self.loader_pin.setPlaceholderText(T("loader_version_auto"))
        self.loader_pin.setMaximumWidth(175)
        vr.addWidget(self.loader_pin, 1)
        vr.addWidget(btn(T("choose_loader_version"), "", self.choose_loader_version))
        form6.addRow(T("component_version"), vr)
        l6.addLayout(form6)
        l6.addWidget(lab(T("ver_note"), "muted", True))
        l6.addWidget(btn(T("ver_change"), "primary", self.change_ver), 0, Qt.AlignmentFlag.AlignLeft)
        self.pack_update_b = btn(T("pack_update_copy"), "", self.update_pack_copy)
        self.pack_update_b.hide()
        l6.addWidget(self.pack_update_b, 0, Qt.AlignmentFlag.AlignLeft)
        self.pack_inplace_b = btn(T("pack_update_inplace"), "", self.update_pack_inplace)
        self.pack_inplace_b.hide()
        l6.addWidget(self.pack_inplace_b, 0, Qt.AlignmentFlag.AlignLeft)
        l6.addStretch(1)
        self.tabs.addTab(t6, T("components"))
        extra = QWidget()
        el = QVBoxLayout(extra)
        el.setContentsMargins(0,8,0,0)
        form = QFormLayout()
        self.group_name = QLineEdit()
        self.group_name.setMaxLength(80)
        form.addRow(T("instance_group"),self.group_name)
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText(T("instance_notes"))
        form.addRow(T("instance_notes"),self.notes)
        el.addLayout(form)
        er = QHBoxLayout()
        er.addWidget(btn(T("save"),"primary",self.save_details))
        er.addWidget(btn(T("custom_icon"),"",self.choose_icon))
        er.addWidget(btn(T("reset_icon"),"",self.reset_icon))
        er.addWidget(btn(T("prune_backups"),"",self.prune_backups))
        er.addStretch(1)
        el.addLayout(er)
        self.tabs.addTab(extra,T("instance_details"))
        screen = QWidget()
        sl = QVBoxLayout(screen)
        sr = QHBoxLayout()
        sr.addWidget(btn(T("refresh_screenshots"),"",self.refresh_screenshots))
        sr.addWidget(btn(T("open_screenshots"),"",lambda:self.win.guard(lambda:self.win.app.open_folder(self.name,"screenshots"))))
        sr.addStretch(1)
        sl.addLayout(sr)
        self.screenshot_list = QListWidget()
        self.screenshot_list.itemDoubleClicked.connect(self.open_screenshot)
        sl.addWidget(self.screenshot_list,1)
        self.tabs.addTab(screen,T("screenshots"))

    # ---- данные
    def load(self, name, tab=0):
        self.name = name
        if not hasattr(self, "mod_watcher"):
            self.mod_watcher = QFileSystemWatcher(self)
            self.mod_watch_timer = QTimer(self)
            self.mod_watch_timer.setSingleShot(True)
            self.mod_watch_timer.setInterval(400)
            self.mod_watch_timer.timeout.connect(self.refresh)
            self.mod_watcher.directoryChanged.connect(lambda _: self.mod_watch_timer.start())
        for watched in self.mod_watcher.directories():
            self.mod_watcher.removePath(watched)
        directory = self.win.app.I.mods_dir(name)
        if os.path.isdir(directory):
            self.mod_watcher.addPath(directory)
        self.catalog.set_instance(name)
        self.shaders.set_instance(name)
        self.rpacks.set_instance(name)
        self.servers_tab.set_instance(name)
        self.tabs.setCurrentIndex(tab)
        self.refresh(first=True)
        # раз за запуск тихо смотрим, не вышли ли новые версии модов
        if not OFFLINE and self.win.app.cfg.get("update_check", True) and name not in self.auto_checked:
            self.auto_checked.add(name)
            try:
                self.win.app.check_updates(name, quiet=True)
            except Exception:
                pass

    def refresh(self, first=False):
        if not self.name:
            return
        try:
            d = self.win.app.instance(self.name)
        except Exception:
            self.win.go_library()
            return
        m = d["meta"]
        self.title.set_full(m["name"])
        self.sub.setText("%s · Minecraft %s%s" % (loader_name(m["loader"]) + (" " + m["loader_version"] if m.get("loader_version") else ""), m["mc"], (" · " + T("played", dur(d["played"]))) if d.get("played") else ""))
        self.stop_b.setVisible(d["running"])
        cl = crash_lines(d.get("crash")) if d.get("crash") and not d["running"] else []
        self.crash_box.setVisible(bool(cl))
        if cl:
            self.crash_text.setText("\n".join("• " + x for x in cl))
        self.shaders.set_data(d.get("shaders", []))
        self.rpacks.set_data(d.get("resourcepacks", []))
        self.servers_tab.set_data(d.get("servers", []))
        self.mem_hint.setText(T("mem_hint", d.get("mem_hint", 4096)))
        icon_path = self.win.app.instance_icon(self.name)
        if self.cover_w is None or self.cover_w.name != m["name"] or self.cover_w.icon_path != icon_path:
            if self.cover_w is not None:
                self.cover_w.setParent(None)
                self.cover_w.deleteLater()
            self.cover_w = Cover(m["name"], 84, 14, True, icon_path=icon_path)
            self.cover_w.setFixedWidth(150)
            self.cover_holder.addWidget(self.cover_w)
        self.play_b.setEnabled(not d["running"])
        self.play_b.setText("▶  " + (T("running") if d["running"] else T("play")))
        self.component_summary.setText("Minecraft %s · %s %s" % (m["mc"], loader_name(m["loader"]), m.get("loader_version") or T("loader_version_auto")))
        self.pack_update_b.setVisible(bool((m.get("pack_origin") or {}).get("version")))
        self.pack_inplace_b.setVisible(bool((m.get("pack_origin") or {}).get("version")) and isinstance(m.get("pack_manifest"), dict))
        self.update_channel.setCurrentIndex(max(0,self.update_channel.findData(m.get("update_channel","all"))))
        self.upd = d.get("updates")
        self.upd_b.setVisible(bool(self.upd))
        if self.upd:
            self.upd_b.setText(T("apply_updates_n", len(self.upd)))
        self.fill_mods(d["mods"])
        inc = d.get("incompat") or []
        self.inc_b.setVisible(bool(inc))
        self.inc_b.setText(T("disable_incompat_n", len(inc)))
        world = self.world_list.currentItem().text() if self.world_list.currentItem() else ""
        names = self.win.app.world_names(self.name)
        if [self.world_list.item(i).text() for i in range(self.world_list.count())] != names:
            self.world_list.clear()
            self.world_list.addItems(names)
            if world in names:
                self.world_list.setCurrentRow(names.index(world))
        if first:
            self.group_name.setText(m.get("group",""))
            self.notes.setPlainText(m.get("notes",""))
            self.refresh_screenshots()
        self.backups.clear()
        for b in d["backups"]:
            self.backups.addItem(b)
        if not d["backups"]:
            self.backups.addItem(T("no_backups"))
        lg = "\n".join(d["log"])
        if lg != self.log.toPlainText():
            self.log.setPlainText(lg)
            self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())
        if first or not self.mem.hasFocus():
            if first:
                self.mem.setValue(int(m.get("mem", 4096)))
                self.jvm.setText(m.get("jvm_args", ""))
                self.instance_java.setText(m.get("java_path", ""))
                self.fill_versions(m)

    def fill_versions(self, m):
        def put(vs):
            cur = m["mc"]
            self.ver_mc.clear()
            self.ver_mc.addItems(list(vs) if cur in vs else [cur] + list(vs))
            self.ver_mc.setCurrentText(cur)
        put(self.win.app.versions or [])
        self.ver_ld.setCurrentIndex(max(0, self.ver_ld.findData(m["loader"])))
        self.loader_pin.setText(m.get("loader_version") or "")
        if self.win.app.versions is None and not OFFLINE:
            run_async(self.win.app.release_versions, lambda vs: put(vs) if self.name == m["name"] else None, lambda e: None)

    def choose_loader_version(self):
        name = self.name
        mc, loader = self.ver_mc.currentText().strip(), self.ver_ld.currentData()
        if loader == "vanilla":
            self.loader_pin.clear()
            return
        def ready(items):
            if self.name != name or self.ver_mc.currentText().strip() != mc or self.ver_ld.currentData() != loader:
                return
            if not items:
                self.win.toast(T("no_loader_versions"), "err")
                return
            labels = [T("loader_version_auto")] + ["%s · %s" % (v["version"], v["type"]) for v in items]
            selected, ok = QInputDialog.getItem(self, T("choose_loader_version"), T("component_version"), labels, 0, False)
            if ok:
                i = labels.index(selected)
                self.loader_pin.setText(items[i-1]["version"] if i else "")
        run_async(lambda: self.win.app.L.loader_versions(mc, loader), ready, lambda e: self.win.toast(str(e), "err"))

    def select_pack_update(self, in_place):
        name = self.name
        def ready(info):
            if self.name != name:
                return
            versions = info["versions"]
            if not versions:
                self.win.toast(T("pack_no_new_version"), "")
                return
            labels = ["%s · %s · %s [%s]" % (v["name"], v["type"], v["mc"] or "—", v["id"]) for v in versions]
            label, accepted = QInputDialog.getItem(self, T("pack_select_version"), T("pack_current_version", info["current"]), labels, 0, False)
            if not accepted:
                return
            v = versions[labels.index(label)]
            changes = info["local_changes"]
            note = T("pack_local_changes", changes) if changes is not None else T("pack_no_baseline")
            question = T("pack_update_inplace_ask" if in_place else "pack_update_copy_ask")
            if self.win.ask(question + "\n\n" + T("pack_current_version", info["current"]) + " → " + v["name"] + "\n" + note,
                            T("pack_update_inplace" if in_place else "pack_update_copy")):
                self.win.guard(lambda: self.win.app.update_modpack_copy(name, in_place=in_place, version_id=v["id"]))
        run_async(lambda: self.win.app.modpack_update_preview(name), ready, lambda e: self.win.toast(str(e), "err"))

    def update_pack_inplace(self):
        self.select_pack_update(True)

    def update_pack_copy(self):
        self.select_pack_update(False)

    def change_ver(self):
        mc, ld = self.ver_mc.currentText().strip(), self.ver_ld.currentData()
        m = self.win.app.meta(self.name)

        def key(v):
            return tuple(int(x) for x in re.findall(r"\d+", v))
        if key(mc) and key(mc) < key(m["mc"]) and not self.win.ask(T("ver_down"), T("ver_change")):
            return
        if not self.win.ask(T("ver_ask", mc, loader_name(ld)), T("ver_change")):
            return
        if self.win.guard(lambda: self.win.app.change_version(self.name, mc, ld, self.loader_pin.text())) is not None:
            self.win.toast(T("ver_done"), "")

    def fill_mods(self, mods):
        self.mods = mods
        self._fill = True
        self.table.setRowCount(len(mods))
        grey = QBrush(QColor(128, 134, 146))
        for i, md in enumerate(mods):
            on = md.get("enabled", True)
            text = md["title"] + ("  🔒" if md.get("locked") else "") + ("" if on else "  (%s)" % T("mod_off")) + ("  ⚠" if md.get("missing") else "")
            it = QTableWidgetItem(text)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            tips = []
            if md.get("missing"):
                tips.append(T("mod_needs", ", ".join(md["missing"])))
            if md.get("needed_by"):
                tips.append(T("mod_needed_by", ", ".join(md["needed_by"])))
            if tips:
                it.setToolTip("\n".join(tips))
            cells = [it, QTableWidgetItem(md["src"] or "—"), QTableWidgetItem(mb(md["size"]))]
            for c, cell in enumerate(cells):
                if not on:
                    cell.setForeground(grey)
                self.table.setItem(i, c, cell)
        self._fill = False
        miss = sorted({d for md in mods for d in md.get("missing", [])})
        self.dep_b.setVisible(bool(miss))
        self.dep_b.setText(T("install_missing_n", len(miss)))
        self.mods_hint.setText(T("mods_total", sum(1 for md in mods if md.get("enabled", True))) if mods else T("no_mods_yet"))
        self.apply_filter()

    def on_check(self, item):
        if self._fill or item.column() != 0 or item.row() >= len(self.mods):
            return
        md = self.mods[item.row()]
        want = item.checkState() == Qt.CheckState.Checked
        if want == md.get("enabled", True):
            return
        undo = False
        if not want and md.get("needed_by") and not self.win.ask(T("ask_off_needed", ", ".join(md["needed_by"])), T("mod_turn_off")):
            undo = True
        elif self.win.guard(lambda: self.win.app.toggle_mod(self.name, md["file"], want)) is None:
            undo = True
        if undo:
            self._fill = True
            item.setCheckState(Qt.CheckState.Checked if md.get("enabled", True) else Qt.CheckState.Unchecked)
            self._fill = False

    def install_missing(self):
        from urllib.parse import urlencode
        d = QDialog(self)
        d.setWindowTitle(T("missing_window"))
        d.resize(850, 500)
        layout = QVBoxLayout(d)
        layout.addWidget(lab(T("missing_window"), "h2"))
        layout.addWidget(lab(T("missing_help"), "muted", True))
        table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels([T("missing_id"), T("missing_status"), "Modrinth", "CurseForge"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(table, 1)
        known = set(self.win.app.missing_deps(self.name))
        auto = btn(T("missing_auto"), "primary", lambda: self.win.guard(lambda: self.win.app.install_missing(self.name)))
        def refresh():
            missing = set(self.win.app.missing_deps(self.name))
            known.update(missing)
            table.setRowCount(len(known))
            for i, dep in enumerate(sorted(known)):
                table.setItem(i, 0, QTableWidgetItem(dep))
                table.setItem(i, 1, QTableWidgetItem(T("missing_wait") if dep in missing else T("missing_done")))
                mr = "https://modrinth.com/mods?" + urlencode({"q": dep})
                cf = "https://www.curseforge.com/minecraft/search?" + urlencode({"class": "mc-mods", "search": dep})
                for col, url in ((2, mr), (3, cf)):
                    table.setCellWidget(i, col, btn(T("missing_search"), "small", lambda u=url: QDesktopServices.openUrl(QUrl(u))))
            auto.setEnabled(bool(missing) and not self.win.app.busy and not self.win.app.running(self.name))
        def import_files():
            files, _ = QFileDialog.getOpenFileNames(d, T("missing_import"), os.path.expanduser("~/Downloads"), "Minecraft mods (*.jar)")
            for path in files:
                self.win.guard(lambda p=path: self.win.app.import_missing_jar(self.name, p))
            refresh()
            self.refresh()
        row = QHBoxLayout()
        row.addWidget(auto)
        row.addWidget(btn(T("missing_import"), "", import_files))
        row.addWidget(btn(T("missing_folder"), "", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.win.app.I.mods_dir(self.name)))))
        layout.addLayout(row)
        timer = QTimer(d)
        timer.setInterval(1500)
        timer.timeout.connect(refresh)
        refresh()
        timer.start()
        d.exec()
        timer.stop()
        self.refresh()

    def off_incompat(self):
        self.win.guard(lambda: self.win.app.disable_incompatible(self.name))

    def apply_filter(self):
        q = self.filter.text().strip().lower()
        mode = self.mod_state_filter.currentData()
        updates = {u["file"] for u in (getattr(self,"upd",None) or [])}
        for i, md in enumerate(getattr(self, "mods", [])):
            match = mode == "all" or (mode == "enabled" and md.get("enabled")) or (mode == "disabled" and not md.get("enabled")) or (mode == "locked" and md.get("locked")) or (mode == "updates" and md["file"] in updates)
            self.table.setRowHidden(i, not match or (bool(q) and q not in (md["title"]+" "+md["file"]+" "+md["src"]).lower()))

    def lock_selected(self, locked):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if not rows:
            self.win.toast(T("pick_mod"), "err")
            return
        if self.win.guard(lambda: self.win.app.set_mod_locks(self.name, [self.mods[r]["file"] for r in rows], locked)) is not None:
            self.refresh()

    def change_update_channel(self, *_):
        if self.win.guard(lambda: self.win.app.set_update_channel(self.name, self.update_channel.currentData())) is not None:
            self.refresh()
            self.check_upd()
        else:
            self.refresh()

    # ---- действия
    def play(self):
        self.win.play(self.name)

    def folder(self):
        self.win.guard(lambda: self.win.app.open_folder(self.name))

    def duplicate(self):
        if self.win.guard(lambda: self.win.app.duplicate(self.name)) is not None:
            self.win.toast(T("copying"), "")

    def shortcut(self):
        if self.win.guard(lambda: self.win.app.shortcut(self.name)) is not None:
            self.win.toast(T("shortcut_ok"), "ok")

    def delete(self):
        if self.win.ask(T("delete_q", self.name), T("delete")):
            if self.win.guard(lambda: self.win.app.delete(self.name)) is not None:
                self.win.toast(T("deleted"), "ok")
                self.win.go_library()

    def stop(self):
        self.win.guard(lambda: self.win.app.stop(self.name))

    def export(self):
        p, _ = QFileDialog.getSaveFileName(self, T("export"), os.path.join(os.path.expanduser("~"), self.name + ".mrpack"), "Modrinth (*.mrpack)")
        if p:
            if not p.lower().endswith(".mrpack"):
                p += ".mrpack"
            self.win.guard(lambda: self.win.app.export_pack(self.name, p))

    def auto_mem(self):
        r = self.win.guard(lambda: self.win.app.smart_mem(self.name))
        if r:
            self.mem.setValue(int(r["mem"]))
            self.win.toast(T("mem_set", r["mem"]), "ok")

    def more_mem(self):
        self.tabs.setCurrentIndex(7)
        self.mem.setValue(min(32768, self.mem.value() + 2048))

    def check_upd(self):
        self.win.guard(lambda: self.win.app.check_updates(self.name))

    def apply_upd(self):
        self.win.guard(lambda: self.win.app.apply_updates(self.name))

    def change_mod_version(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if len(rows) != 1:
            self.win.toast(T("pick_mod"), "err")
            return
        mod = self.mods[rows[0]]
        name = self.name
        if mod.get("locked"):
            self.win.toast(T("mod_locked_hint"), "err")
            return
        if not mod.get("pid") or mod.get("src") not in ("Modrinth", "CurseForge"):
            self.win.toast(T("unknown_mod_source"), "err")
            return
        def choose(versions):
            if self.name != name or not versions:
                return
            labels = ["%s · %s [%s]" % (v["name"], v["type"], v["id"]) for v in versions]
            current = next((i for i,v in enumerate(versions) if str(v["id"]) == str(mod.get("version_id"))), 0)
            selected, ok = QInputDialog.getItem(self, mod["title"], T("change_mod_version"), labels, current, False)
            if ok:
                self.win.guard(lambda: self.win.app.add_mod({"instance": name, "source": mod["src"], "id": mod["pid"],
                    "title": mod["title"], "version_id": versions[labels.index(selected)]["id"], "replace_file": mod["file"]}))
        run_async(lambda: self.win.app.mod_versions(name, mod["src"], str(mod["pid"])), choose,
                  lambda e: self.win.toast(str(e), "err"))

    def undo_mod_update(self):
        points = self.win.guard(lambda: self.win.app.mod_restore_points(self.name))
        if not points:
            self.win.toast(T("no_restore_points"), "err")
            return
        point, ok = QInputDialog.getItem(self, T("undo_mod_update"), T("pick_restore_point"), points, 0, False)
        if ok and self.win.ask(T("undo_mod_confirm"), T("undo_mod_update")):
            self.win.guard(lambda: self.win.app.restore_mods(self.name, point))

    def remove_sel(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if not rows:
            self.win.toast(T("pick_mod"), "")
            return
        need = sorted({n for r in rows for n in self.mods[r].get("needed_by", [])})
        if need and not self.win.ask(T("ask_rm_needed", ", ".join(need)), T("delete")):
            return
        for r in rows:
            self.win.guard(lambda r=r: self.win.app.remove_mod(self.name, self.mods[r]["file"]))
        self.win.toast(T("removed_n", len(rows)), "ok")

    def save_details(self):
        if self.win.guard(lambda:self.win.app.set_instance_details(self.name,self.group_name.text(),self.notes.toPlainText())) is not None:
            self.win.toast(T("saved"),"ok")

    def choose_icon(self):
        path,_ = QFileDialog.getOpenFileName(self,T("custom_icon"),"","Images (*.png *.jpg *.jpeg *.webp)")
        if path and self.win.guard(lambda:self.win.app.set_instance_icon(self.name,path)) is not None:
            self.cover_w.icon_path = ""
            self.refresh()

    def reset_icon(self):
        if self.win.guard(lambda:self.win.app.set_instance_icon(self.name)) is not None:
            self.refresh()

    def prune_backups(self):
        if self.win.ask(T("prune_confirm"),T("prune_backups")):
            self.win.guard(lambda:self.win.app.prune_mod_backups(self.name,10))

    def refresh_screenshots(self):
        self.screenshot_list.clear()
        self.screenshot_list.addItems(self.win.app.screenshots(self.name))

    def open_screenshot(self,item):
        path = self.win.guard(lambda:self.win.app.screenshot_path(self.name,item.text()))
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def show_datapacks(self):
        item = self.world_list.currentItem()
        if item is None:
            self.win.toast(T("pick_world"),"err")
            return
        world = item.text()
        d = QDialog(self)
        d.setWindowTitle(T("world_datapacks") + " — " + world)
        d.resize(550,380)
        v = QVBoxLayout(d)
        entries = QListWidget()
        v.addWidget(entries,1)
        def update():
            entries.clear()
            rows = self.win.guard(lambda:self.win.app.world_datapacks(self.name,world))
            if rows:
                entries.addItems(rows)
        def install():
            path,_ = QFileDialog.getOpenFileName(d,T("add_datapack"),"","ZIP (*.zip)")
            if path:
                self.win.guard(lambda:self.win.app.import_datapack(self.name,world,path))
                update()
        v.addWidget(btn(T("add_datapack"),"primary",install))
        update()
        d.exec()

    def backup(self):
        self.win.guard(lambda: self.win.app.backup(self.name))

    def restore_worlds(self):
        item = self.backups.currentItem()
        if not item or not item.text().lower().endswith(".zip"):
            self.win.toast(T("pick_backup"), "err")
            return
        if self.win.ask(T("restore_confirm"), T("restore_worlds")):
            self.win.guard(lambda: self.win.app.restore_worlds(self.name, item.text()))

    def save_settings(self):
        if self.win.guard(lambda: self.win.app.rename_mem({"name": self.name, "mem": self.mem.value(), "jvm_args": self.jvm.text(), "java_path": self.instance_java.text()})) is not None:
            self.win.toast(T("saved"), "ok")


# ============================================================== создание сборки
class CreatePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        h = QHBoxLayout(self)
        h.setContentsMargins(32, 28, 32, 20)
        h.setSpacing(28)
        left = QVBoxLayout()
        left.setSpacing(12)
        left.addWidget(lab(T("new_title"), "h1"))
        left.addWidget(lab(T("new_sub"), "muted", True))
        form = QFormLayout()
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(12)
        self.name = QLineEdit(T("default_name"))
        self.name.textChanged.connect(self.preview_update)
        self.mc = QComboBox()
        self.mc.setEditable(False)
        self.loader = QComboBox()
        for k in ("fabric", "quilt", "forge", "neoforge", "vanilla"):
            self.loader.addItem(loader_name(k), k)
        self.size = QComboBox()
        for _, val in P.SIZES:
            self.size.addItem(T("size_%d" % val), val)
        self.wish = QPlainTextEdit()
        self.wish.setPlaceholderText(T("wish_ph"))
        self.wish.setFixedHeight(84)
        self.base = QCheckBox(T("base_mods"))
        self.base.setChecked(True)
        self.ai = QCheckBox(T("ai_pick"))
        form.addRow(T("f_name"), self.name)
        form.addRow(T("f_version"), self.mc)
        form.addRow(T("f_loader"), self.loader)
        form.addRow(T("f_size"), self.size)
        form.addRow(T("f_wish"), self.wish)
        form.addRow("", self.base)
        form.addRow("", self.ai)
        left.addLayout(form)
        left.addWidget(btn(T("create_btn"), "primary", self.create), 0, Qt.AlignmentFlag.AlignLeft)
        left.addStretch(1)
        h.addLayout(left, 3)
        right = QVBoxLayout()
        right.addWidget(lab(T("cover_preview"), "muted"))
        self.prev_holder = QVBoxLayout()
        right.addLayout(self.prev_holder)
        self.prev = None
        right.addStretch(1)
        h.addLayout(right, 2)
        self.preview_update()
        self.versions_loaded = False

    def preview_update(self):
        n = self.name.text() or "x"
        if self.prev is not None:
            self.prev.setParent(None)
            self.prev.deleteLater()
        self.prev = Cover(n, 230, 18, True)
        self.prev_holder.addWidget(self.prev)

    def showEvent(self, e):
        super().showEvent(e)
        if not self.versions_loaded:
            self.versions_loaded = True
            cfg = self.win.app.cfg

            def ok(vs):
                self.mc.clear()
                self.mc.addItems(vs)
                want = cfg.get("mc", "1.21.1")
                i = self.mc.findText(want)
                self.mc.setCurrentIndex(i if i >= 0 else 0)

            def err(e):
                self.versions_loaded = False
                self.mc.clear()
                self.mc.addItem(cfg.get("mc", "1.21.1"))
                self.win.toast(T("versions_fail"), "err")
            if self.win.app.versions is not None:
                ok(self.win.app.versions)
            else:
                run_async(self.win.app.release_versions, ok, err)

    def create(self):
        d = {"name": self.name.text().strip(), "mc": self.mc.currentText(), "loader": self.loader.currentData(),
             "size": self.size.currentData(), "wish": self.wish.toPlainText(), "ai": self.ai.isChecked(), "base": self.base.isChecked()}
        if self.win.guard(lambda: self.win.app.create(d)) is not None:
            self.win.go_library()


# ============================================================== главная
class LibraryPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.insts = win, []
        v = QVBoxLayout(self)
        v.setContentsMargins(32, 24, 32, 0)
        v.setSpacing(14)
        top = QHBoxLayout()
        top.addWidget(lab(T("library"), "h1"))
        top.addStretch(1)
        self.q = QLineEdit()
        self.q.setPlaceholderText(T("search_inst"))
        self.q.setClearButtonEnabled(True)
        self.q.setFixedWidth(260)
        self.q.textChanged.connect(self.render)
        top.addWidget(self.q)
        self.group_filter = QComboBox()
        self.group_filter.addItem(T("groups_all"), "")
        self.group_filter.currentIndexChanged.connect(self.render)
        top.addWidget(self.group_filter)
        top.addWidget(btn(T("import"), "", win.import_dialog, T("import_tip")))
        top.addWidget(btn(T("import_instance_folder"), "", win.import_folder_dialog))
        top.addWidget(btn("+  " + T("new_inst"), "primary", win.go_create))
        v.addLayout(top)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        self.inner = QWidget()
        self.inner.setObjectName("inner")
        self.il = QVBoxLayout(self.inner)
        self.il.setContentsMargins(0, 0, 14, 20)
        self.il.setSpacing(18)
        self.hero_holder = QVBoxLayout()
        self.il.addLayout(self.hero_holder)
        self.cap = lab(T("all_inst"), "h2")
        self.il.addWidget(self.cap)
        self.grid = CardGrid()
        self.il.addWidget(self.grid)
        self.empty = QFrame()
        self.empty.setObjectName("panel")
        el = QVBoxLayout(self.empty)
        el.setContentsMargins(30, 30, 30, 30)
        el.setSpacing(8)
        el.addWidget(lab(T("empty_title"), "h2"))
        el.addWidget(lab(T("empty_text"), "muted", True))
        el.addWidget(btn("+  " + T("new_inst"), "primary", win.go_create), 0, Qt.AlignmentFlag.AlignLeft)
        self.il.addWidget(self.empty)
        self.il.addStretch(1)
        sc.setWidget(self.inner)
        v.addWidget(sc, 1)

    def set_data(self, insts):
        self.insts = insts
        group = self.group_filter.currentData()
        self.group_filter.blockSignals(True)
        self.group_filter.clear()
        self.group_filter.addItem(T("groups_all"), "")
        for value in sorted({m.get("group","") for m in insts if m.get("group")}):
            self.group_filter.addItem(value,value)
        self.group_filter.setCurrentIndex(max(0,self.group_filter.findData(group)))
        self.group_filter.blockSignals(False)
        self.render()

    def render(self):
        q = self.q.text().strip().lower()
        while self.hero_holder.count():
            it = self.hero_holder.takeAt(0)
            wd = it.widget()
            if wd:
                wd.setParent(None)
                wd.deleteLater()
        group = self.group_filter.currentData()
        items = [m for m in self.insts if not group or m.get("group")==group]
        self.empty.setVisible(not self.insts)
        self.cap.setVisible(bool(items))
        if items:
            last = max(items, key=lambda m: m.get("last", 0))
            if last.get("last", 0) and not q:
                self.hero_holder.addWidget(Hero(last, last["running"], lambda n=last["name"]: self.win.open_instance(n),
                                                lambda n=last["name"]: self.win.play(n)))
        shown = [m for m in sorted(items, key=lambda m: (-m.get("last", 0), m["name"].lower())) if not q or q in m["name"].lower()]
        cards = []
        for m in shown:
            c = Card(m, m["running"])
            c.clicked.connect(lambda n=m["name"]: self.win.open_instance(n))
            c.play.connect(lambda n=m["name"]: self.win.play(n))
            cards.append(c)
        self.grid.set_items(cards)


class SkinDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle(T("skin"))
        self.setMinimumSize(420, 520)
        v = QVBoxLayout(self)
        self.who = lab("", "h2")
        v.addWidget(self.who)
        self.pic = QLabel(T("loading"))
        self.pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pic.setMinimumHeight(340)
        v.addWidget(self.pic, 1)
        self.note = lab("", "muted", True)
        v.addWidget(self.note)
        row = QHBoxLayout()
        self.var = QComboBox()
        self.var.addItem(T("skin_classic"), "classic")
        self.var.addItem(T("skin_slim"), "slim")
        row.addWidget(self.var)
        self.apply_b = btn(T("skin_pick"), "primary", self.pick)
        row.addWidget(self.apply_b, 1)
        v.addLayout(row)
        self.acc = None
        if OFFLINE:
            self.pic.setText("—")
            return
        run_async(win.app.skin, self.loaded, lambda e: self.note.setText(str(e)))

    def loaded(self, r):
        self.acc = r
        self.who.setText(r["name"])
        ms = r["type"] == "microsoft"
        self.apply_b.setEnabled(ms)
        self.var.setEnabled(ms)
        self.note.setText("" if ms else T("skin_offline_note"))
        img = QImage.fromData(r["png"]) if r.get("png") else QImage()
        if img.isNull():
            self.pic.setText(T("skin_none"))
            return
        self.var.setCurrentIndex(1 if r.get("variant") == "slim" else 0)
        self.pic.setPixmap(skin_front(img, r.get("variant") == "slim").scaled(self.pic.width(), 340, Qt.AspectRatioMode.KeepAspectRatio,
                                                                           Qt.TransformationMode.FastTransformation))

    def pick(self):
        p, _ = QFileDialog.getOpenFileName(self, T("skin_pick"), "", "PNG (*.png)")
        if not p:
            return
        v = self.var.currentData()
        if self.win.guard(lambda: self.win.app.skin_set(p, v)) is not None:
            self.win.toast(T("skin_done"), "ok")
            run_async(self.win.app.skin, self.loaded, lambda e: self.note.setText(str(e)))


# ============================================================== настройки (как в Prism)
class SettingsDialog(QDialog):
    def __init__(self, win, page=0):
        super().__init__(win)
        self.win = win
        self.setWindowTitle(T("settings"))
        self.setMinimumSize(820, 560)
        self.resize(880, 600)
        s = win.app.state()["settings"]
        self.s = s
        root = QVBoxLayout(self)
        body = QHBoxLayout()
        self.cats = QListWidget()
        self.cats.setFixedWidth(200)
        self.stack = QStackedWidget()
        body.addWidget(self.cats)
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)
        bb = QDialogButtonBox()
        ok = bb.addButton(T("save"), QDialogButtonBox.ButtonRole.AcceptRole)
        ok.setProperty("kind", "primary")
        cancel = bb.addButton(T("cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        for b in (ok, cancel):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        bb.accepted.connect(self.apply)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)
        self.add_page(T("s_general"), self.p_general())
        self.add_page(T("s_java"), self.p_java())
        self.add_page(T("s_minecraft"), self.p_minecraft())
        self.add_page(T("s_downloads"), self.p_downloads())
        self.add_page(T("s_accounts"), self.p_accounts())
        self.add_page(T("s_services"), self.p_services())
        self.add_page(T("s_about"), self.p_about())
        self.cats.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.cats.setCurrentRow(page)

    def add_page(self, title, w):
        self.cats.addItem(title)
        holder = QWidget()
        l = QVBoxLayout(holder)
        l.setContentsMargins(22, 6, 6, 6)
        l.addWidget(lab(title, "h1"))
        l.addSpacing(6)
        l.addWidget(w)
        l.addStretch(1)
        self.stack.addWidget(holder)

    def form(self):
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 0, 0, 0)
        f.setHorizontalSpacing(18)
        f.setVerticalSpacing(14)
        f.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        return w, f

    def p_general(self):
        w, f = self.form()
        self.lang = QComboBox()
        self.lang.addItem(T("auto"), "")
        for code, name in LANGS:
            self.lang.addItem(name, code)
        self.lang.setCurrentIndex(max(0, self.lang.findData(self.s.get("lang", ""))))
        self.theme = QComboBox()
        for k in ("dark", "light", "system"):
            self.theme.addItem(T("theme_" + k), k)
        self.theme.setCurrentIndex(max(0, self.theme.findData(self.s.get("theme", "dark"))))
        self.layout_c = QComboBox()
        for k in ("showcase", "classic"):
            self.layout_c.addItem(T("layout_" + k), k)
        self.layout_c.setCurrentIndex(max(0, self.layout_c.findData(self.s.get("layout", "showcase"))))
        self.hide_play = QCheckBox(T("hide_on_play"))
        self.hide_play.setChecked(bool(self.s.get("hide_on_play")))
        self.upd_check = QCheckBox(T("update_check"))
        self.upd_check.setChecked(bool(self.s.get("update_check", True)))
        self.discord_presence = QCheckBox(T("discord_presence"))
        self.discord_presence.setChecked(bool(self.s.get("discord_presence", False)))
        self.animated_background = QCheckBox(T("animated_background"))
        self.animated_background.setChecked(bool(self.s.get("animated_background", True)))
        self.show_console = QCheckBox(T("show_console"))
        self.show_console.setChecked(bool(self.s.get("show_console", True)))
        row = QHBoxLayout()
        pth = ElideLabel(self.win.app.root, "muted")
        row.addWidget(pth, 1)
        row.addWidget(btn(T("open"), "small", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.win.app.root))))
        f.addRow(T("language"), self.lang)
        f.addRow(T("theme"), self.theme)
        f.addRow(T("layout"), self.layout_c)
        f.addRow(T("data_folder"), row)
        f.addRow("", self.hide_play)
        f.addRow("", self.show_console)
        f.addRow("", self.upd_check)
        f.addRow("", self.discord_presence)
        f.addRow("", self.animated_background)
        return w

    def p_java(self):
        w, f = self.form()
        self.java_auto = QCheckBox(T("java_auto"))
        jp = self.s.get("java_path", "")
        self.java_auto.setChecked(not jp)
        self.java_path = QLineEdit(jp)
        self.java_path.setPlaceholderText("C:\\Program Files\\Java\\jdk-21\\bin\\javaw.exe")
        br = btn(T("browse"), "small", self.pick_java)
        row = QHBoxLayout()
        row.addWidget(self.java_path, 1)
        row.addWidget(br)
        self.java_row = (self.java_path, br)
        self.java_auto.toggled.connect(self.java_toggle)
        self.java_toggle()
        self.mem = QSpinBox()
        self.mem.setRange(1024, 32768)
        self.mem.setSingleStep(512)
        self.mem.setSuffix(" " + T("unit_mb"))
        self.mem.setValue(int(self.s.get("mem", 4096)))
        self.jvm = QLineEdit(self.s.get("jvm_args", ""))
        self.jvm.setPlaceholderText("-XX:+UseG1GC -Dfile.encoding=UTF-8")
        f.addRow("", self.java_auto)
        f.addRow(T("java_path"), row)
        jrow = QHBoxLayout()
        jrow.addWidget(btn(T("java_detect"), "", self.detect_java))
        jrow.addWidget(btn(T("java_test"), "", self.test_java))
        jrow.addWidget(btn(T("java_install"), "", self.install_java))
        f.addRow("", jrow)
        f.addRow(T("memory_default"), self.mem)
        f.addRow(T("jvm_args"), self.jvm)
        f.addRow("", lab(T("java_hint"), "muted", True))
        return w

    def java_toggle(self):
        on = not self.java_auto.isChecked()
        for x in self.java_row:
            x.setEnabled(on)

    def pick_java(self):
        p, _ = QFileDialog.getOpenFileName(self, T("java_path"), "", "Java (java.exe javaw.exe java);;*")
        if p:
            self.java_path.setText(p)

    def detect_java(self):
        def ready(items):
            valid = [j for j in items if j["major"] is not None]
            if not valid:
                self.win.toast(T("java_none"), "err")
                return
            labels = ["Java %d · %s" % (j["major"], j["path"]) for j in valid]
            selected, ok = QInputDialog.getItem(self, T("java_detect"), T("java_path"), labels, 0, False)
            if ok:
                self.java_auto.setChecked(False)
                self.java_path.setText(valid[labels.index(selected)]["path"])
        run_async(self.win.app.L.java_inventory, ready, lambda e: self.win.toast(str(e), "err"))

    def test_java(self):
        path = self.java_path.text().strip()
        if not path:
            self.win.toast(T("java_none"), "err")
            return
        def ready(major):
            self.win.toast(T("java_test_ok", major) if major else T("java_test_bad"), "ok" if major else "err")
        run_async(lambda: C.java_major(path), ready, lambda e: self.win.toast(str(e), "err"))

    def install_java(self):
        def ready(items):
            if not items:
                self.win.toast(T("java_none"), "err")
                return
            labels = ["Java %s · %s" % (j["version"], j["component"]) for j in items]
            selected, ok = QInputDialog.getItem(self, T("java_install"), T("java_path"), labels, 0, False)
            if ok:
                self.win.guard(lambda: self.win.app.java_install(items[labels.index(selected)]["component"]))
        run_async(self.win.app.L.java_catalog, ready, lambda e: self.win.toast(str(e), "err"))

    def p_minecraft(self):
        w, f = self.form()
        self.ww = QSpinBox()
        self.ww.setRange(320, 7680)
        self.ww.setValue(int(self.s.get("win_w", 854)))
        self.wh = QSpinBox()
        self.wh.setRange(240, 4320)
        self.wh.setValue(int(self.s.get("win_h", 480)))
        row = QHBoxLayout()
        row.addWidget(self.ww)
        row.addWidget(lab("×"))
        row.addWidget(self.wh)
        row.addStretch(1)
        self.full = QCheckBox(T("fullscreen"))
        self.full.setChecked(bool(self.s.get("fullscreen")))
        f.addRow(T("win_size"), row)
        f.addRow("", self.full)
        return w

    def p_downloads(self):
        w, f = self.form()
        self.workers = QSpinBox()
        self.workers.setRange(1, 32)
        self.workers.setValue(int(self.s.get("workers", 12)))
        f.addRow(T("parallel"), self.workers)
        f.addRow("", lab(T("parallel_hint"), "muted", True))
        return w

    def p_accounts(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.acc_list = QListWidget()
        self.acc_list.itemDoubleClicked.connect(lambda *_: self.acc_select())
        v.addWidget(self.acc_list, 1)
        r = QHBoxLayout()
        r.addWidget(btn(T("acc_offline"), "", self.acc_offline))
        r.addWidget(btn(T("acc_ms"), "primary", self.acc_ms))
        r.addWidget(btn(T("acc_use"), "", self.acc_select))
        r.addWidget(btn(T("acc_remove"), "danger", self.acc_remove))
        r.addWidget(btn(T("skin"), "", lambda: SkinDialog(self.win).exec()))
        v.addLayout(r)
        v.addWidget(lab(T("acc_hint"), "muted", True))
        self.fill_accounts()
        return w

    def fill_accounts(self):
        self.acc_list.clear()
        for a in self.win.app.state()["accounts"]:
            kind = "Microsoft" if a["type"] == "microsoft" else T("acc_kind_offline")
            it = QListWidgetItem(("✓  " if a["selected"] else "     ") + "%s   ·   %s" % (a["name"], kind))
            it.setData(Qt.ItemDataRole.UserRole, a["i"])
            self.acc_list.addItem(it)

    def acc_idx(self):
        it = self.acc_list.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def acc_offline(self):
        n, ok = QInputDialog.getText(self, T("acc_offline"), T("acc_name_q"))
        if ok and n.strip():
            self.win.guard(lambda: self.win.app.account({"action": "offline", "name": n.strip()}))
            self.fill_accounts()

    def acc_select(self):
        i = self.acc_idx()
        if i is not None:
            self.win.guard(lambda: self.win.app.account({"action": "select", "i": i}))
            self.fill_accounts()

    def acc_remove(self):
        i = self.acc_idx()
        if i is not None:
            self.win.guard(lambda: self.win.app.account({"action": "remove", "i": i}))
            self.fill_accounts()

    def acc_ms(self):
        def ok(r):
            QMessageBox.information(self, "Microsoft", T("ms_code", r.get("code", ""), r.get("uri", "")))
        run_async(lambda: self.win.app.account({"action": "ms"}), ok, lambda e: self.win.toast(str(e), "err"))

    def p_services(self):
        w, f = self.form()
        self.cf = QLineEdit()
        self.cf.setEchoMode(QLineEdit.EchoMode.Password)
        self.cf.setPlaceholderText(T("key_saved") if self.s.get("has_cf") else T("key_none"))
        self.ai = QLineEdit()
        self.ai.setEchoMode(QLineEdit.EchoMode.Password)
        self.ai.setPlaceholderText(T("key_saved") if self.s.get("has_ai") else T("key_none"))
        self.ai_model = QLineEdit(self.s.get("ai_model", ""))
        self.ms_id = QLineEdit(self.s.get("ms_client_id", ""))
        self.ms_id.setPlaceholderText("xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx")
        f.addRow("CurseForge API", self.cf)
        f.addRow("OpenRouter", self.ai)
        f.addRow(T("ai_model"), self.ai_model)
        f.addRow("Microsoft Client ID", self.ms_id)
        f.addRow("", lab(T("services_hint"), "muted", True))
        return w

    def p_about(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        try:
            import build_info
            branch = getattr(build_info, "BUILD_BRANCH", "unknown")
            build_date = getattr(build_info, "BUILD_DATE", "unknown")
            build_id = str(build_info.BUILD_ID)
        except ImportError:
            branch, build_date, build_id = "local", "unknown", ""
        version = C.LAUNCHER_VERSION
        v.addWidget(lab("Zexora  " + version, "h2"))
        details = "Branch: %s\nBuild: %s\nBuilt (UTC): %s" % (branch, build_id[:12] or "local", build_date)
        info = lab(details, "muted", True)
        info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(info)
        v.addWidget(lab(T("about_text"), "muted", True))
        if not C.is_prerelease() and C.preview_instance_names():
            v.addWidget(btn(T("import_preview"), "", self.import_preview), 0, Qt.AlignmentFlag.AlignLeft)
            v.addWidget(lab(T("import_preview_hint"), "muted", True))
        v.addWidget(btn("github.com/Felykxzy/felykxzy.github.io", "flat",
                        lambda: QDesktopServices.openUrl(QUrl("https://github.com/Felykxzy/felykxzy.github.io"))), 0, Qt.AlignmentFlag.AlignLeft)
        return w

    def import_preview(self):
        if self.win.ask(T("import_preview_confirm"), T("import_preview")):
            self.win.guard(self.win.app.import_preview)

    def apply(self):
        d = {"lang": self.lang.currentData(), "theme": self.theme.currentData(), "layout": self.layout_c.currentData(), "hide_on_play": self.hide_play.isChecked(),
             "show_console": self.show_console.isChecked(), "discord_presence": self.discord_presence.isChecked(), "animated_background": self.animated_background.isChecked(), "update_check": self.upd_check.isChecked(), "java_path": "" if self.java_auto.isChecked() else self.java_path.text().strip(),
             "mem": self.mem.value(), "jvm_args": self.jvm.text().strip(), "win_w": self.ww.value(), "win_h": self.wh.value(),
             "fullscreen": self.full.isChecked(), "workers": self.workers.value(), "ai_model": self.ai_model.text().strip(),
             "ms_client_id": self.ms_id.text().strip()}
        if self.cf.text().strip():
            d["cf_key"] = self.cf.text().strip()
        if self.ai.text().strip():
            d["ai_key"] = self.ai.text().strip()
        old = (self.s.get("lang", ""), self.s.get("theme", "dark"), self.s.get("layout", "showcase"))
        if self.win.guard(lambda: self.win.app.settings(d)) is not None:
            self.accept()
            if (d["lang"], d["theme"], d["layout"]) != old:
                self.win.rebuild()


# ============================================================== быстрый поиск (Ctrl+K)
class Palette(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setFixedSize(520, 380)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 14, 14, 14)
        self.q = QLineEdit()
        self.q.setPlaceholderText(T("palette_ph"))
        self.list = QListWidget()
        v.addWidget(self.q)
        v.addWidget(self.list, 1)
        self.cmds = [(T("library"), win.go_library), (T("new_inst"), win.go_create), (T("settings"), win.open_settings),
                     (T("tab_catalog"), win.go_catalog)]
        for m in win.st["instances"]:
            self.cmds.append(("▶  " + m["name"], lambda n=m["name"]: win.open_instance(n)))
        self.q.textChanged.connect(self.fill)
        self.q.returnPressed.connect(self.go)
        self.list.itemActivated.connect(lambda *_: self.go())
        self.fill()

    def fill(self):
        t = self.q.text().strip().lower()
        self.list.clear()
        self.shown = [c for c in self.cmds if t in c[0].lower()]
        for c in self.shown:
            self.list.addItem(c[0])
        if self.shown:
            self.list.setCurrentRow(0)

    def go(self):
        r = self.list.currentRow()
        if 0 <= r < len(self.shown):
            f = self.shown[r][1]
            self.accept()
            f()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Down:
            self.list.setCurrentRow(min(self.list.currentRow() + 1, self.list.count() - 1))
        elif e.key() == Qt.Key.Key_Up:
            self.list.setCurrentRow(max(self.list.currentRow() - 1, 0))
        else:
            super().keyPressEvent(e)


# ============================================================== окно
# ============================================================== статистика
class DayBars(QWidget):
    """Столбики: сколько играли каждый из последних дней."""
    def __init__(self):
        super().__init__()
        self.days, self.pal = [], PAL["dark"]
        self.setMinimumHeight(190)
        self.setMouseTracking(True)

    def set_data(self, days, pal):
        self.days, self.pal = days, pal
        self.update()

    def _geom(self):
        n = max(1, len(self.days))
        w, h = self.width() - 8, self.height() - 26
        slot = w / n
        return n, slot, h

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.pal
        n, slot, h = self._geom()
        top = max([d["secs"] for d in self.days] + [1])
        p.setPen(QColor(pal["line"]))
        p.drawLine(4, int(h), self.width() - 4, int(h))
        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)
        for i, d in enumerate(self.days):
            bh = 0 if not d["secs"] else max(5.0, (h - 8) * d["secs"] / top)
            x = 4 + i * slot + slot * 0.18
            r = QRectF(x, h - bh, slot * 0.64, bh)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal["accent"] if d["secs"] else pal["raised"]))
            if d["secs"]:
                p.drawRoundedRect(r, 4, 4)
            else:
                p.drawRoundedRect(QRectF(x, h - 4, slot * 0.64, 4), 2, 2)
            if i % 2 == (n - 1) % 2:
                p.setPen(QColor(pal["muted"]))
                p.drawText(QRectF(4 + i * slot - 6, h + 4, slot + 12, 18), Qt.AlignmentFlag.AlignCenter, d["day"][8:10] + "." + d["day"][5:7])
        p.end()

    def mouseMoveEvent(self, e):
        n, slot, h = self._geom()
        i = int((e.position().x() - 4) // slot) if slot else -1
        if 0 <= i < len(self.days):
            d = self.days[i]
            self.setToolTip(T("st_day_tip", d["day"][8:10] + "." + d["day"][5:7], dur(d["secs"]) if d["secs"] else "0"))


class StatsPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        v = QVBoxLayout(self)
        v.setContentsMargins(32, 24, 32, 0)
        v.setSpacing(14)
        v.addWidget(lab(T("stats"), "h1"))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        inner.setObjectName("inner")
        self.il = QVBoxLayout(inner)
        self.il.setContentsMargins(0, 0, 14, 20)
        self.il.setSpacing(16)
        self.tiles = QHBoxLayout()
        self.tiles.setSpacing(12)
        self.il.addLayout(self.tiles)
        self.days_box = self.panel(T("st_days"))
        self.bars = DayBars()
        self.days_box.layout().addWidget(self.bars)
        self.il.addWidget(self.days_box)
        self.by_box = self.panel(T("st_by"))
        self.by_l = QVBoxLayout()
        self.by_l.setSpacing(10)
        self.by_box.layout().addLayout(self.by_l)
        self.il.addWidget(self.by_box)
        self.empty = lab(T("st_empty"), "muted", True)
        self.il.addWidget(self.empty)
        self.il.addStretch(1)
        sc.setWidget(inner)
        v.addWidget(sc, 1)

    def panel(self, title):
        f = QFrame()
        f.setObjectName("panel")
        l = QVBoxLayout(f)
        l.setContentsMargins(18, 14, 18, 16)
        l.setSpacing(10)
        l.addWidget(lab(title, "h3"))
        return f

    def clear(self, layout):
        while layout.count():
            it = layout.takeAt(0)
            wd = it.widget()
            if wd:
                wd.setParent(None)
                wd.deleteLater()
            elif it.layout():
                self.clear(it.layout())

    def refresh(self):
        try:
            d = self.win.app.stats()
        except Exception:
            d = {"total": 0, "sessions": 0, "longest": 0, "week": 0, "by_instance": [], "days": []}
        pal = PAL[resolve_theme(self.win.app.cfg.get("theme", "dark"), QApplication.instance())]
        has = d["total"] > 0 or d["sessions"] > 0
        self.empty.setVisible(not has)
        self.days_box.setVisible(has)
        self.by_box.setVisible(bool(d["by_instance"]))
        self.clear(self.tiles)
        for key, val in (("st_total", d["total"]), ("st_week", d["week"]), ("st_longest", d["longest"])):
            f = QFrame()
            f.setObjectName("panel")
            fl = QVBoxLayout(f)
            fl.setContentsMargins(18, 14, 18, 14)
            fl.setSpacing(2)
            big = lab(dur(val) if val else "—", "h1")
            fl.addWidget(big)
            fl.addWidget(lab(T(key), "muted"))
            self.tiles.addWidget(f, 1)
        f = QFrame()
        f.setObjectName("panel")
        fl = QVBoxLayout(f)
        fl.setContentsMargins(18, 14, 18, 14)
        fl.setSpacing(2)
        fl.addWidget(lab(str(d["sessions"]), "h1"))
        fl.addWidget(lab(T("st_sessions"), "muted"))
        self.tiles.addWidget(f, 1)
        self.bars.set_data(d["days"], pal)
        self.clear(self.by_l)
        for x in d["by_instance"][:12]:
            row = QHBoxLayout()
            row.setSpacing(12)
            nm = QLabel(self.fontMetrics().elidedText(x["name"], Qt.TextElideMode.ElideRight, 210))
            nm.setToolTip(x["name"])
            nm.setFixedWidth(220)
            row.addWidget(nm)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(max(1, x["pct"]))
            bar.setTextVisible(False)
            bar.setFixedHeight(10)
            row.addWidget(bar, 1)
            tm = lab("%s · %d%%" % (dur(x["secs"]), x["pct"]), "muted")
            tm.setFixedWidth(150)
            tm.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(tm)
            self.by_l.addLayout(row)


# ============================================================== «Витрина»
SHOW_QSS = """
QLabel { color: #f6f1ff; background: transparent; }
QLabel[role="muted"] { color: #e3daf5; }
QLabel[role="kicker"] { color: #ffb27a; font-weight: 700; font-size: 14px; }
QLabel[role="showtitle"] { color: #ffffff; font-size: 46px; font-weight: 800; }
QLabel[role="strip"] { color: #efe8ff; font-weight: 700; font-size: 14px; }
QLabel[role="h2"] { color: #ffffff; }
QPushButton#bigplay { background: #ff7a3c; color: #1a0d05; border: none; border-radius: 27px; padding: 0 34px; min-height: 54px; font-size: 17px; font-weight: 800; }
QPushButton#bigplay:hover { background: #ff9560; }
QPushButton#bigplay:disabled { background: #6b5a78; color: #d9cff0; }
QPushButton#bigstop { background: #ff6b6b; color: #2a0a0a; border: none; border-radius: 27px; padding: 0 34px; min-height: 54px; font-size: 17px; font-weight: 800; }
QPushButton#ghost { background: rgba(14,9,32,150); color: #ffffff; border: none; border-radius: 22px; padding: 0 22px; min-height: 44px; font-weight: 700; }
QPushButton#ghost:hover { background: rgba(14,9,32,210); }
#showcard { background: rgba(14,9,32,185); border: 2px solid transparent; border-radius: 18px; }
#showcard:hover { border-color: rgba(255,255,255,120); }
#showcard[sel="true"] { border-color: #ff7a3c; }
#newcard { background: transparent; border: 2px dashed rgba(255,255,255,150); border-radius: 18px; }
#newcard:hover { background: rgba(14,9,32,120); }
QScrollArea, #strip { background: transparent; border: none; }
QScrollBar:horizontal { height: 8px; background: transparent; margin: 0; }
QScrollBar::handle:horizontal { background: rgba(255,255,255,90); border-radius: 4px; min-width: 40px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
"""


class Scene(QWidget):
    """Фон «Витрины»: обложка выбранной сборки на всё окно и тёмная подложка под текстом."""
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.name = "Zexora"
        self.phase = 0
        self.animation = QTimer(self)
        self.animation.setInterval(80)
        self.animation.timeout.connect(self.animate)
        if not OFFLINE:
            self.animation.start()

    def animate(self):
        if self.isVisible() and not self.win.isMinimized() and self.win.app.cfg.get("animated_background", True):
            self.phase += 1
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        paint_cover(p, self.width(), self.height(), self.name)
        g = QLinearGradient(0, 0, 0, self.height())
        g.setColorAt(0, QColor(14, 9, 32, 120))
        g.setColorAt(.28, QColor(14, 9, 32, 0))
        g.setColorAt(.40, QColor(14, 9, 32, 0))
        g.setColorAt(.80, QColor(14, 9, 32, 232))
        g.setColorAt(1, QColor(14, 9, 32, 245))
        p.fillRect(self.rect(), QBrush(g))
        g2 = QLinearGradient(0, 0, self.width(), 0)
        g2.setColorAt(0, QColor(14, 9, 32, 190))
        g2.setColorAt(.55, QColor(14, 9, 32, 70))
        g2.setColorAt(1, QColor(14, 9, 32, 0))
        p.fillRect(self.rect(), QBrush(g2))
        if self.win.app.cfg.get("animated_background", True):
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(24):
                x = (i * 137 + self.phase * (1 + i % 3)) % max(1, self.width())
                y = (i * 83 - self.phase * (1 + i % 2)) % max(1, self.height())
                size = 2 + i % 5
                p.setBrush(QColor(158, 139, 255, 24 + 6 * (i % 5)))
                p.drawRect(int(x), int(y), size, size)
        p.end()


class ShowCard(QFrame):
    picked = Signal()
    opened = Signal()

    def __init__(self, m, selected):
        super().__init__()
        self.setObjectName("showcard")
        self.setProperty("sel", "true" if selected else "false")
        self.setFixedSize(232, 180)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(2, 2, 2, 2)
        v.setSpacing(0)
        v.addWidget(Cover(m["name"], 108, 15, icon_path=m.get("icon_path","")))
        body = QWidget()
        b = QVBoxLayout(body)
        b.setContentsMargins(14, 10, 14, 10)
        b.setSpacing(2)
        nm = ElideLabel(("● " if m.get("running") else "") + m["name"], "h3")
        b.addWidget(nm)
        mods = T("mods_n", m.get("mods", 0)) if m["loader"] != "vanilla" else T("no_mods")
        b.addWidget(ElideLabel("%s · %s" % (m["mc"], mods), "muted"))
        v.addWidget(body)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.picked.emit()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.opened.emit()


class NewCard(QFrame):
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("newcard")
        self.setFixedSize(232, 180)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        v = QVBoxLayout(self)
        l = lab("＋", "h1")
        l.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t = lab(T("new_inst"), "strip")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addStretch(1)
        v.addWidget(l)
        v.addWidget(t)
        v.addStretch(1)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


class ShowcasePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.insts, self.sel = win, [], ""
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scene = Scene(win)
        self.scene.setStyleSheet(SHOW_QSS)
        outer.addWidget(self.scene)
        sl = QVBoxLayout(self.scene)
        sl.setContentsMargins(48, 0, 48, 30)
        sl.setSpacing(0)
        sl.addStretch(1)
        self.kicker = lab("", "kicker")
        self.title = ElideLabel("", "showtitle")
        self.title.setMinimumHeight(60)
        self.meta = lab("", "muted")
        self.when = lab("", "muted")
        sl.addWidget(self.kicker)
        sl.addSpacing(6)
        sl.addWidget(self.title)
        sl.addSpacing(4)
        sl.addWidget(self.meta)
        sl.addSpacing(16)
        row = QHBoxLayout()
        row.setSpacing(14)
        self.play_b = QPushButton()
        self.play_b.setObjectName("bigplay")
        self.play_b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_b.clicked.connect(self.play)
        self.open_b = QPushButton(T("show_open"))
        self.open_b.setObjectName("ghost")
        self.open_b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_b.clicked.connect(self.open_sel)
        row.addWidget(self.play_b)
        row.addWidget(self.open_b)
        row.addWidget(self.when, 1)
        sl.addLayout(row)
        sl.addSpacing(26)
        sl.addWidget(lab(T("show_my"), "strip"))
        sl.addSpacing(10)
        self.strip_sc = QScrollArea()
        self.strip_sc.setWidgetResizable(True)
        self.strip_sc.setFrameShape(QFrame.Shape.NoFrame)
        self.strip_sc.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.strip_sc.setFixedHeight(204)
        self.strip_sc.viewport().setAutoFillBackground(False)
        self.strip = QWidget()
        self.strip.setObjectName("strip")
        self.strip_l = QHBoxLayout(self.strip)
        self.strip_l.setContentsMargins(0, 2, 0, 14)
        self.strip_l.setSpacing(18)
        self.strip_sc.setWidget(self.strip)
        sl.addWidget(self.strip_sc)

    def pick_default(self):
        names = [m["name"] for m in self.insts]
        if self.sel in names:
            return
        last = max(self.insts, key=lambda m: m.get("last", 0), default=None)
        self.sel = (last or {}).get("name", "") if last and last.get("last", 0) else (names[0] if names else "")

    def set_data(self, insts):
        self.insts = insts
        self.pick_default()
        self.render()

    def current(self):
        return next((m for m in self.insts if m["name"] == self.sel), None)

    def render(self):
        m = self.current()
        self.scene.name = m["name"] if m else "Zexora"
        self.scene.update()
        if m:
            latest = max(self.insts, key=lambda x: x.get("last", 0))
            self.kicker.setText(T("show_continue") if latest["name"] == m["name"] and m.get("last", 0) else T("show_selected"))
            self.title.set_full(m["name"])
            mods = T("mods_n", m.get("mods", 0)) if m["loader"] != "vanilla" else T("no_mods")
            self.meta.setText("%s · %s · %s" % (loader_name(m["loader"]), m["mc"], mods))
            pl = int(m.get("played", 0))
            self.when.setText((T("played", dur(pl)) + " · " + ago(m.get("last", 0))) if pl else T("never_played"))
            running = bool(m.get("running"))
            self.play_b.setObjectName("bigstop" if running else "bigplay")
            self.play_b.setText(("■  " + T("stop")) if running else ("▶  " + T("play")))
            self.play_b.style().unpolish(self.play_b)
            self.play_b.style().polish(self.play_b)
        else:
            self.kicker.setText("")
            self.title.set_full(T("empty_title"))
            self.meta.setText(T("empty_text"))
            self.when.setText("")
            self.play_b.setObjectName("bigplay")
            self.play_b.setText("＋  " + T("new_inst"))
        self.open_b.setVisible(bool(m))
        while self.strip_l.count():
            it = self.strip_l.takeAt(0)
            wd = it.widget()
            if wd:
                wd.setParent(None)
                wd.deleteLater()
        for x in self.insts:
            c = ShowCard(x, x["name"] == self.sel)
            c.picked.connect(lambda n=x["name"]: self.pick(n))
            c.opened.connect(lambda n=x["name"]: self.win.open_instance(n))
            self.strip_l.addWidget(c)
        nc = NewCard()
        nc.clicked.connect(self.win.go_create)
        self.strip_l.addWidget(nc)
        self.strip_l.addStretch(1)

    def pick(self, name):
        self.sel = name
        self.render()

    def play(self):
        m = self.current()
        if not m:
            self.win.go_create()
        elif m.get("running"):
            self.win.guard(lambda: self.win.app.stop(m["name"]))
        else:
            self.win.play(m["name"])

    def open_sel(self):
        if self.sel:
            self.win.open_instance(self.sel)


# ============================================================== каталог сборок
class PackBrowserPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.offset, self.total, self.token, self.loaded = win, 0, 0, 0, False
        self.icons = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(32, 24, 32, 12)
        v.setSpacing(10)
        v.addWidget(lab(T("packs_title"), "h1"))
        v.addWidget(lab(T("packs_sub"), "muted", True))
        top = QHBoxLayout()
        self.q = QLineEdit()
        self.q.setPlaceholderText(T("search_modpacks"))
        self.q.setClearButtonEnabled(True)
        self.src = QComboBox()
        self.src.addItems(["Modrinth", "CurseForge", "FTB", "ATLauncher", "Technic"])
        top.addWidget(self.q, 1)
        top.addWidget(self.src)
        v.addLayout(top)
        self.hint = lab("", "muted")
        v.addWidget(self.hint)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setSpacing(6)
        self.list.setStyleSheet("QListWidget{border:none;background:transparent;} QListWidget::item{padding:0;}")
        v.addWidget(self.list, 1)
        self.more = btn(T("show_more"), "", self.load_more)
        self.more.hide()
        v.addWidget(self.more)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(450)
        self.timer.timeout.connect(self.reset)
        self.q.textChanged.connect(lambda *_: self.timer.start())
        self.src.currentIndexChanged.connect(lambda *_: self.reset())

    def showEvent(self, e):
        super().showEvent(e)
        if not self.loaded and not OFFLINE:
            self.reset()

    def reset(self):
        self.offset = 0
        self.list.clear()
        self.fetch()

    def load_more(self):
        self.offset += 30
        self.fetch()

    def fetch(self):
        self.loaded = True
        self.token += 1
        tok = self.token
        q = {"q": self.q.text(), "source": self.src.currentText(), "offset": self.offset}
        self.hint.setText(T("searching"))
        self.more.hide()

        def ok(r):
            if tok != self.token:
                return
            for it in r["items"]:
                row = ResultRow(it, False, self.add, self.icons, T("install"))
                li = QListWidgetItem()
                li.setSizeHint(QSize(100, 70))
                self.list.addItem(li)
                self.list.setItemWidget(li, row)
            self.total = r["total"]
            message = T("found_n", self.total) if r["items"] or self.offset else T("nothing_found")
            if q["source"] in ("FTB","ATLauncher","Technic"):
                message += " · " + T("external_preview")
            self.hint.setText(message)
            self.more.setVisible(self.list.count() < self.total and bool(r["items"]))

        def err(e):
            if tok == self.token:
                self.hint.setText(str(e))
        run_async(lambda: self.win.app.modpack_search(q), ok, err)

    def add(self, it, b):
        source, pid, token = self.src.currentText(), it["id"], self.token
        if it.get("external") and not self.win.ask(T("external_install_ask"), T("install")):
            QDesktopServices.openUrl(QUrl(it["external"]))
            return
        b.setEnabled(False)
        b.setText(T("searching"))
        def reset_button():
            try:
                b.setEnabled(True)
                b.setText(T("install"))
                return True
            except RuntimeError:
                return False
        def failed(e):
            reset_button()
            self.win.toast(str(e), "err")
        def choose(versions):
            if not reset_button() or self.token != token or self.src.currentText() != source:
                return
            if not versions:
                self.win.toast(T("nothing_found"), "err")
                return
            labels = ["%s · %s · %s [%s]" % (v["name"], v["type"], v["mc"] or "—", v["id"]) for v in versions]
            label, ok = QInputDialog.getItem(self, it.get("title", ""), T("pack_select_version"), labels, 0, False)
            if not ok:
                return
            try:
                self.win.app.modpack_install({"source": source, "id": pid, "title": it.get("title", ""),
                                              "version_id": versions[labels.index(label)]["id"]})
                b.setEnabled(False)
                b.setText(T("adding"))
                self.win.toast(T("installing_pack"), "")
            except Exception as e:
                failed(e)
        run_async(lambda: self.win.app.modpack_versions(source, pid), choose, failed)


class MainWindow(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.st = {"instances": [], "accounts": [], "settings": {}}
        self.seq, self.rev, self.running, self.cur = 0, -1, set(), ""
        self.hidden_for_game = False
        self.setWindowTitle("Zexora")
        self.setAcceptDrops(True)
        self.setWindowIcon(app_icon())
        self.resize(1240, 800)
        self.setMinimumSize(920, 620)
        self.toasts = Toasts(self)
        self.upd_info = None
        self.build()
        if not OFFLINE and app.cfg.get("update_check", True):
            QTimer.singleShot(3000, self.check_update)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_palette)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.open_settings)
        self.timer = QTimer(self)
        self.timer.setInterval(600)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        if not OFFLINE:
            import mc_discord
            self.discord = mc_discord.Presence(app)
            self.discord.start()
            QApplication.instance().aboutToQuit.connect(self.discord.stop)
        self.poll()

    # ---- постройка окна (повторяется при смене языка/темы)
    def build(self):
        root = QWidget()
        root.setObjectName("root")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        main = QHBoxLayout()
        main.setSpacing(0)
        outer.addLayout(main, 1)
        # боковая панель
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(238)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(14, 16, 14, 12)
        sv.setSpacing(4)
        logo = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(cube_pixmap(34))
        logo.addWidget(ic)
        nm = lab("Zexora", "h2")
        logo.addWidget(nm)
        logo.addStretch(1)
        sv.addLayout(logo)
        sv.addSpacing(14)
        self.nav = {}
        for key, text, fn in (("library", "▦   " + T("library"), self.go_library), ("catalog", "⌕   " + T("tab_catalog"), self.go_catalog), ("packs", "⬇   " + T("nav_packs"), self.go_packs),
                              ("create", "＋   " + T("new_inst"), self.go_create), ("stats", "▤   " + T("stats"), self.go_stats)):
            b = btn(text, "nav", fn)
            self.nav[key] = b
            sv.addWidget(b)
        sv.addSpacing(10)
        sv.addWidget(lab("  " + T("my_inst"), "muted"))
        self.quick_l = QVBoxLayout()
        self.quick_l.setSpacing(2)
        sv.addLayout(self.quick_l)
        sv.addStretch(1)
        self.upd_b = btn("⬆   " + T("update_available"), "nav", self.do_update)
        self.upd_b.setStyleSheet("QPushButton{color:%s;font-weight:700;}" % PAL["dark"]["accent"])
        self.upd_b.setVisible(bool(getattr(self, "upd_info", None)))
        sv.addWidget(self.upd_b)
        self.acc_b = btn("", "nav", lambda: self.open_settings(4))
        sv.addWidget(self.acc_b)
        sv.addWidget(btn("⚙   " + T("settings"), "nav", self.open_settings))
        main.addWidget(side)
        self.showcase = self.app.cfg.get("layout", "showcase") == "showcase"
        side.setVisible(not self.showcase)
        # страницы
        right = QVBoxLayout()
        right.setSpacing(0)
        right.addWidget(self.build_topbar())
        self.pages = QStackedWidget()
        self.p_lib = ShowcasePage(self) if self.showcase else LibraryPage(self)
        self.p_inst = InstancePage(self)
        self.p_create = CreatePage(self)
        self.p_stats = StatsPage(self)
        self.p_packs = PackBrowserPage(self)
        for p in (self.p_lib, self.p_inst, self.p_create, self.p_stats, self.p_packs):
            self.pages.addWidget(p)
        right.addWidget(self.pages, 1)
        # консоль
        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(500)
        self.console.setFixedHeight(170)
        self.console.setStyleSheet('QPlainTextEdit{font-family:"%s";font-size:12px;border-radius:0;border-left:none;border-right:none;}' % MONO_FONT)
        self.console.hide()
        right.addWidget(self.console)
        main.addLayout(right, 1)
        # нижняя полоса
        bottom = QFrame()
        bottom.setObjectName("bottom")
        bottom.setFixedHeight(38)
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(16, 0, 10, 0)
        self.status = ElideLabel(T("ready"), "muted")
        bl.addWidget(self.status, 1)
        self.bar = QProgressBar()
        self.bar.setFixedWidth(220)
        self.bar.setTextVisible(False)
        self.bar.hide()
        bl.addWidget(self.bar)
        self.tasks_b = btn(T("tasks_n", 0), "flat", self.open_tasks)
        bl.addWidget(self.tasks_b)
        self.con_b = btn(T("console"), "flat", self.toggle_console)
        bl.addWidget(self.con_b)
        outer.addWidget(bottom)
        self.setCentralWidget(root)
        self.view = "library"
        self.pages.setCurrentIndex(0)
        self.set_nav("library")
        self.apply_state()

    def rebuild(self):
        s = self.app.cfg
        set_lang(s.get("lang") or detect_lang(QLocale.system().name()))
        QApplication.instance().setStyleSheet(make_qss(resolve_theme(s.get("theme", "dark"), QApplication.instance())))
        self.build()

    def build_topbar(self):
        """Верхняя полоса для вида «Витрина» (в классическом виде её нет, там боковая панель)."""
        top = QFrame()
        top.setObjectName("topbar")
        top.setFixedHeight(60)
        h = QHBoxLayout(top)
        h.setContentsMargins(24, 0, 16, 0)
        h.setSpacing(4)
        ic = QLabel()
        ic.setPixmap(cube_pixmap(30))
        h.addWidget(ic)
        h.addWidget(lab("Zexora", "h2"))
        h.addSpacing(18)
        self.nav2 = {}
        for key, text, fn in (("library", T("library"), self.go_library), ("catalog", T("tab_catalog"), self.go_catalog), ("packs", T("nav_packs"), self.go_packs),
                              ("stats", T("stats"), self.go_stats), ("create", T("new_inst"), self.go_create)):
            b = btn(text, "pill", fn)
            self.nav2[key] = b
            h.addWidget(b)
        h.addStretch(1)
        self.upd_b2 = btn("⬆  " + T("update_available"), "pill", self.do_update)
        self.upd_b2.setStyleSheet("QPushButton{color:%s;font-weight:700;}" % PAL["dark"]["accent"])
        self.upd_b2.setVisible(bool(getattr(self, "upd_info", None)))
        self.acc_b2 = btn("", "pill", lambda: self.open_settings(4))
        h.addWidget(self.upd_b2)
        h.addWidget(self.acc_b2)
        h.addWidget(btn("⚙  " + T("settings"), "pill", self.open_settings))
        top.setVisible(self.showcase)
        return top

    # ---- переходы
    def set_nav(self, key):
        for k, b in list(self.nav.items()) + list(getattr(self, "nav2", {}).items()):
            b.setProperty("active", "true" if k == key else "false")
            repolish(b)

    def go_library(self):
        self.view = "library"
        self.pages.setCurrentIndex(0)
        self.set_nav("library")
        self.update_quick()

    def go_packs(self):
        self.view = "packs"
        self.pages.setCurrentIndex(4)
        self.set_nav("packs")
        self.update_quick()

    def go_stats(self):
        self.view = "stats"
        self.p_stats.refresh()
        self.pages.setCurrentIndex(3)
        self.set_nav("stats")
        self.update_quick()

    def go_create(self):
        self.view = "create"
        self.pages.setCurrentIndex(2)
        self.set_nav("create")
        self.update_quick()

    def open_instance(self, name, tab=0):
        self.cur = name
        self.view = "instance"
        self.p_inst.load(name, tab)
        self.pages.setCurrentIndex(1)
        self.set_nav("")
        self.update_quick()

    def go_catalog(self):
        name = self.cur or (self.st["instances"][0]["name"] if self.st["instances"] else "")
        if not name:
            self.toast(T("make_first"), "")
            self.go_create()
            return
        self.open_instance(name, 1)
        self.set_nav("catalog")

    # ---- данные
    def apply_state(self):
        try:
            self.st = self.app.state()
        except Exception:
            traceback.print_exc()
            return
        if self.cur and not any(m["name"] == self.cur for m in self.st["instances"]):
            self.cur = ""
            if self.view == "instance":
                self.go_library()
        self.p_lib.set_data(self.st["instances"])
        if self.view == "instance":
            self.p_inst.refresh()
        self.update_quick()
        acc = next((a for a in self.st["accounts"] if a["selected"]), None)
        self.acc_b.setText("☻   " + (acc["name"] if acc else T("no_account")))
        self.acc_b2.setText("☻  " + (acc["name"] if acc else T("no_account")))

    def update_quick(self):
        while self.quick_l.count():
            it = self.quick_l.takeAt(0)
            wd = it.widget()
            if wd:
                wd.setParent(None)
                wd.deleteLater()
        for m in self.st["instances"][:12]:
            b = btn(("● " if m["running"] else "    ") + m["name"], "quick", lambda n=m["name"]: self.open_instance(n))
            b.setProperty("active", "true" if self.view == "instance" and m["name"] == self.cur else "false")
            self.quick_l.addWidget(b)

    def poll(self):
        try:
            e = self.app.events(self.seq)
        except Exception:
            return
        self.seq = e["seq"]
        for l in e["lines"]:
            self.console.appendPlainText("[%s] %s" % (l["t"], l["text"]))
            self.status.set_full(l["text"])
            if l["kind"] in ("ok", "err"):
                self.toast(l["text"], l["kind"])
        tasks = e.get("tasks", [])
        active = sum(t["status"] in ("queued", "running") for t in tasks)
        self.tasks_b.setText(T("tasks_n", active))
        pr = e["prog"]
        if e["busy"]:
            self.bar.show()
            if pr["total"]:
                self.bar.setRange(0, pr["total"])
                self.bar.setValue(pr["done"])
            else:
                self.bar.setRange(0, 0)
            if not e["lines"]:
                self.status.set_full(e["busy"] + (" — " + pr["label"] if pr["label"] and pr["label"] != e["busy"] else ""))
        else:
            self.bar.hide()
        run = set(e["running"])
        self._prev_run = set(self.running)
        if run != self.running:
            started = run - self.running
            self.running = run
            if started and self.app.cfg.get("show_console", True):
                self.console.show()
            if started and self.app.cfg.get("hide_on_play"):
                self.hidden_for_game = True
                self.showMinimized()
            for n in (started_prev := getattr(self, "_prev_run", set())) - run:
                c = self.app.crash.get(n)
                if c and c.get("causes"):
                    self.toast(T("crash_toast", n, crash_lines(c)[0]), "err")
            if not run and self.hidden_for_game:
                self.hidden_for_game = False
                self.showNormal()
                self.activateWindow()
        if e["rev"] != self.rev or run != getattr(self, "_run_seen", None):
            self.rev = e["rev"]
            self._run_seen = set(run)
            self.apply_state()
        elif self.view == "instance" and run:
            self.p_inst.refresh()

    # ---- действия
    def toast(self, text, kind=""):
        self.toasts.show(text, kind)

    def guard(self, fn):
        """Вызов движка: понятная ошибка вместо падения. Возвращает результат (или {} если пусто)."""
        try:
            r = fn()
            return {} if r is None else r
        except C.LauncherError as e:
            self.toast(str(e), "err")
        except Exception as e:  # noqa
            self.toast(T("oops", e), "err")
        return None

    def ask(self, text, yes):
        b = QMessageBox(self)
        b.setIcon(QMessageBox.Icon.Question)
        b.setText(text)
        y = b.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
        b.addButton(T("cancel"), QMessageBox.ButtonRole.RejectRole)
        b.exec()
        return b.clickedButton() is y

    def play(self, name, join=None):
        if not self.st["accounts"]:
            self.toast(T("need_account"), "err")
            self.open_settings(4)
            return
        issues = self.guard(lambda: self.app.preflight(name))
        if issues is None:
            return
        if issues:
            dialog = QDialog(self)
            dialog.setWindowTitle("Minecraft — " + T("missing_window"))
            dialog.resize(850, 480)
            layout = QVBoxLayout(dialog)
            table = QTableWidget(len(issues), 4)
            table.setHorizontalHeaderLabels(["Mod", "Dependency / conflict", "Required / rule", "Installed"])
            table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            for row, issue in enumerate(issues):
                for col, value in enumerate((issue["mod"], issue["kind"] + ": " + issue["target"], issue["required"], issue.get("actual", "—"))):
                    table.setItem(row, col, QTableWidgetItem(value))
            layout.addWidget(table)
            buttons = QHBoxLayout()
            def manage():
                dialog.reject()
                self.open_instance(name)
            def resolve_conflicts():
                def ready(plans):
                    if not plans:
                        self.toast(T("conflict_no_plan"), "err")
                        return
                    labels = [" + ".join(plan) for plan in plans]
                    selected, ok = QInputDialog.getItem(self, T("conflict_plans"), T("conflict_plans"), labels, 0, False)
                    if not ok:
                        return
                    if self.ask(T("conflict_confirm") + "\n" + selected, T("conflict_plans")):
                        if self.guard(lambda: self.app.apply_conflict_plan(name, plans[labels.index(selected)])) is not None:
                            self.open_instance(name)
                dialog.reject()
                run_async(lambda: self.app.conflict_plans(name), ready, lambda e: self.toast(str(e), "err"))
            buttons.addWidget(btn(T("conflict_plans"), "", resolve_conflicts))
            buttons.addWidget(btn(T("missing_window"), "primary", manage))
            buttons.addWidget(btn(T("cancel"), "", dialog.reject))
            if all(i["kind"] == "conflicts" for i in issues):
                buttons.addWidget(btn("Launch anyway", "", dialog.accept))
            layout.addLayout(buttons)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
        if self.guard(lambda: self.app.play(name, join)) is not None:
            self.toast(T("preparing", name), "")

    def import_folder_dialog(self):
        p = QFileDialog.getExistingDirectory(self, T("import_instance_folder"))
        if p and self.ask(T("import_instance_folder_ask"), T("import")):
            if self.guard(lambda: self.app.import_instance_folder(p)) is not None:
                self.toast(T("importing"), "")

    def import_dialog(self):
        p, _ = QFileDialog.getOpenFileName(self, T("import"), "", T("import_filter") + " (*.mrpack *.zip)")
        if p:
            self.import_file(p)

    def import_file(self, p):
        if self.guard(lambda: self.app.import_pack(p)) is not None:
            self.toast(T("importing"), "")

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and any(u.toLocalFile().lower().endswith((".mrpack", ".zip")) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            if u.toLocalFile().lower().endswith((".mrpack", ".zip")):
                self.import_file(u.toLocalFile())
                break

    def check_update(self):
        def ok(info):
            if info:
                self.upd_info = info
                self.upd_b.show()
                self.upd_b2.show()
                self.toast(T("update_toast"), "")
        run_async(UPD.check, ok)

    def do_update(self):
        if self.app.busy or self.running:
            self.toast("Заверши задачи и закрой Minecraft перед обновлением.", "err")
            return
        info = self.upd_info
        if not info:
            return
        if not info.get("auto"):
            QDesktopServices.openUrl(QUrl(info.get("page") or UPD.PAGE))
            return
        if not self.ask(T("update_ask"), T("update_install")):
            return
        self.toast(T("update_downloading"), "")
        self.upd_b.setEnabled(False)
        self.upd_b2.setEnabled(False)

        def work():
            path = UPD.download(info)
            return path

        def ok(path):
            if self.app.busy or self.running:
                self.upd_b.setEnabled(True)
                self.upd_b2.setEnabled(True)
                self.toast("Обновление скачано, но есть активные задачи. Повтори после завершения.", "err")
                return
            try:
                UPD.run_installer(path)
            except Exception as e:
                err(e)
                return
            hard_exit(0)

        def err(e):
            self.upd_b.setEnabled(True)
            self.upd_b2.setEnabled(True)
            self.toast(str(e), "err")
        run_async(work, ok, err)

    def open_tasks(self):
        d = QDialog(self)
        d.setWindowTitle("Zexora — Tasks")
        d.resize(760, 450)
        v = QVBoxLayout(d)
        table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels(["Task", "Status", "Progress", "Cancel"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        v.addWidget(table)
        def refresh():
            tasks = self.app.events(0).get("tasks", [])
            table.setRowCount(len(tasks))
            for row, t in enumerate(tasks):
                table.setItem(row, 0, QTableWidgetItem(t["label"]))
                status = QTableWidgetItem(t["status"])
                status.setToolTip(t.get("error", ""))
                table.setItem(row, 1, status)
                p = t["progress"]
                bar = QProgressBar()
                if t["status"] == "done":
                    bar.setRange(0, 100)
                    bar.setValue(100)
                elif p["total"]:
                    bar.setRange(0, p["total"])
                    bar.setValue(p["done"])
                elif t["status"] == "running":
                    bar.setRange(0, 0)
                else:
                    bar.setRange(0, 100)
                    bar.setValue(0)
                table.setCellWidget(row, 2, bar)
                cancel = btn(T("cancel"), "", lambda tid=t["id"]: self.guard(lambda: self.app.cancel_queued(tid)))
                cancel.setEnabled(t["status"] == "queued" or (t["status"] == "running" and t.get("cancellable")))
                table.setCellWidget(row, 3, cancel)
        timer = QTimer(d)
        timer.setInterval(700)
        timer.timeout.connect(refresh)
        refresh()
        timer.start()
        d.exec()
        timer.stop()

    def closeEvent(self, e):
        if self.app.busy:
            self.toast("Есть незавершённые задачи. Дождись завершения или отмени задачи в очереди.", "err")
            e.ignore()
            return
        super().closeEvent(e)

    def toggle_console(self):
        self.console.setVisible(not self.console.isVisible())

    def open_settings(self, page=0):
        if not isinstance(page, int):
            page = 0
        SettingsDialog(self, page).exec()

    def open_palette(self):
        Palette(self).exec()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.toasts.place()


# ============================================================== запуск
def demo_state(app):
    """Для снимков и самопроверки: несколько сборок и игрок."""
    for n, mc, ld in (("Выживание с магией", "1.21.1", "fabric"), ("Лёгкая для слабого ПК", "1.20.1", "fabric"), ("Чистая игра", "1.21.1", "vanilla"),
                      ("Техно-мир", "1.20.4", "quilt")):
        if not any(i["name"] == n for i in app.I.list()):
            app.I.create(n, mc, ld)
    if not app.A.list:
        app.A.add(C.offline_account("Zeksi"))
    app.I.update("Выживание с магией", last_played=int(time.time()) - 3600)
    if not os.path.isfile(os.path.join(app.root, "stats.json")):
        now = int(time.time())
        for k, (n, secs) in enumerate((("Выживание с магией", 5400), ("Лёгкая для слабого ПК", 2700), ("Выживание с магией", 7800), ("Техно-мир", 3600),
                                       ("Выживание с магией", 9000), ("Чистая игра", 1500), ("Выживание с магией", 4200), ("Техно-мир", 6300))):
            ENG.X.record_session(app.root, n, now - (k * 86400 * 1) - 7200, secs)
        for n, secs in (("Выживание с магией", 26400), ("Лёгкая для слабого ПК", 2700), ("Техно-мир", 9900), ("Чистая игра", 1500)):
            app.I.update(n, played=secs)
    md = app.I.mods_dir("Выживание с магией")
    if not os.listdir(md):
        import zipfile as _z
        for fn, mid, deps in (("sodium-0.6.jar", "sodium", []), ("lithium-0.14.jar", "lithium", []), ("modmenu-11.jar", "modmenu", ["fabric-api"]),
                              ("create-fabric.jar", "create", ["porting_lib"]), ("iris-1.8.jar.disabled", "iris", ["sodium"])):
            with _z.ZipFile(os.path.join(md, fn), "w") as z:
                z.writestr("fabric.mod.json", json.dumps({"schemaVersion": 1, "id": mid, "name": mid, "depends": {d: "*" for d in deps}}))
        json.dump({"sodium-0.6.jar": {"title": "Sodium", "src": "Modrinth", "pid": "sodium"}, "lithium-0.14.jar": {"title": "Lithium", "src": "Modrinth", "pid": "lithium"},
                   "modmenu-11.jar": {"title": "Mod Menu", "src": "Modrinth", "pid": "modmenu"}, "create-fabric.jar": {"title": "Create", "src": "Modrinth", "pid": "create"},
                   "iris-1.8.jar": {"title": "Iris Shaders", "src": "Modrinth", "pid": "iris"}}, open(os.path.join(app.I.path("Выживание с магией"), "mods-meta.json"), "w"))
    app.versions = ["1.21.4", "1.21.3", "1.21.1", "1.20.6", "1.20.4", "1.20.1", "1.19.4"]


def make_app(root=None):
    return ENG.App(root=root)


def font_has_text(font):
    raw = QRawFont.fromFont(font)
    return raw.isValid() and all(raw.glyphIndexesForString(FONT_SAMPLE))


def select_fonts(qa):
    """Use installed fonts, including explicit Windows registrations for headless Qt."""
    global UI_FONT, MONO_FONT
    if sys.platform == "win32" and qa.platformName() == "offscreen":
        folder = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        for fn in ("segoeui.ttf", "segoeuib.ttf", "segoeuisl.ttf", "arial.ttf",
                   "arialbd.ttf", "consola.ttf", "consolab.ttf"):
            path = os.path.join(folder, fn)
            if os.path.isfile(path):
                QFontDatabase.addApplicationFont(path)
    families = set(QFontDatabase.families())
    def usable(family):
        if family not in families:
            return False
        normal = QFont(family, 10)
        bold = QFont(normal)
        bold.setWeight(QFont.Weight.Bold)
        return font_has_text(normal) and font_has_text(bold)
    preferred = ("Segoe UI", "Noto Sans", "DejaVu Sans", "Arial", "Helvetica", "Liberation Sans")
    UI_FONT = next((name for name in preferred if usable(name)), "")
    if not UI_FONT:
        UI_FONT = next((name for name in sorted(families) if usable(name)), "")
    if not UI_FONT:
        UI_FONT = qa.font().family() or "Sans Serif"
    MONO_FONT = next((name for name in ("Consolas", "DejaVu Sans Mono", "Noto Sans Mono", "Menlo", "Liberation Mono") if usable(name)), UI_FONT)
    qa.setFont(QFont(UI_FONT, 10))
    return UI_FONT


def verify_ui_fonts():
    """Check the actual styled widget font, not just the requested family name."""
    for role in ("h1", "h2", "muted"):
        probe = QLabel(FONT_SAMPLE)
        probe.setProperty("role", role)
        probe.ensurePolished()
        if not font_has_text(probe.font()):
            raise RuntimeError("Font coverage failed: %s / %s" % (role, probe.font().family()))
    probe = QPlainTextEdit(FONT_SAMPLE)
    probe.setStyleSheet('QPlainTextEdit{font-family:"%s";font-size:12px;}' % MONO_FONT)
    probe.ensurePolished()
    if not font_has_text(probe.font()):
        raise RuntimeError("Console font coverage failed: " + MONO_FONT)
    say("Font check: OK; UI=%s; mono=%s; Latin/Russian/Ukrainian" % (UI_FONT, MONO_FONT))


def start_qt(argv):
    global BUS
    if sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        folder = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        if os.path.isdir(folder):
            os.environ.setdefault("QT_QPA_FONTDIR", folder)
    qa = QApplication.instance() or QApplication(argv)
    select_fonts(qa)
    qa.setApplicationName("Zexora")
    qa.setWindowIcon(app_icon())
    BUS = Bus()
    return qa


def build_window(qa, app):
    cfg = app.cfg
    set_lang(cfg.get("lang") or detect_lang(QLocale.system().name()))
    qa.setStyleSheet(make_qss(resolve_theme(cfg.get("theme", "dark"), qa)))
    return MainWindow(app)


def say(*a):
    try:
        print(*a)
    except Exception:
        pass


def pump(qa, n=6):
    for _ in range(n):
        qa.processEvents()
        time.sleep(0.03)


def shots(outdir, lang="ru", theme="dark"):
    """Снимки настоящего окна (без экрана): все страницы, только тестовые данные."""
    global OFFLINE
    OFFLINE = True
    os.environ["ZEKSI_OFFLINE"] = "1"
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.makedirs(outdir, exist_ok=True)
    qa = start_qt(sys.argv)
    app = make_app(os.environ.get("ZEKSI_ROOT"))
    demo_state(app)
    app.cfg.update(lang=lang, theme=theme)
    w = build_window(qa, app)
    verify_ui_fonts()
    w.resize(1240, 800)
    w.show()
    pump(qa, 10)
    names = []

    def snap(name):
        pump(qa, 6)
        pm = w.grab()
        assert not pm.isNull(), name
        assert pm.save(os.path.join(outdir, name + ".png")), name
        names.append(name)
    snap("1-library")
    w.open_instance("Выживание с магией")
    snap("2-mods")
    w.p_inst.tabs.setCurrentIndex(1)
    pump(qa, 40)
    snap("3-catalog")
    w.p_inst.tabs.setCurrentIndex(7)
    snap("4-instance-settings")
    w.p_inst.tabs.setCurrentIndex(4)
    snap("4b-servers")
    w.p_inst.tabs.setCurrentIndex(2)
    pump(qa, 30)
    snap("4c-shaders")
    w.go_stats()
    snap("4d-stats")
    w.go_packs()
    snap("4e-packs")
    w.go_create()
    snap("5-create")
    for i, nm in enumerate(("6-set-general", "7-set-java", "8-set-minecraft", "9-set-downloads", "10-set-accounts", "11-set-services")):
        d = SettingsDialog(w, i)
        d.show()
        pump(qa, 4)
        pm = d.grab()
        assert not pm.isNull() and pm.save(os.path.join(outdir, nm + ".png")), nm
        d.close()
        names.append(nm)
    w.go_library()
    w.open_instance("Выживание с магией")
    snap("2b-mods-showcase-layout")
    w.go_library()
    app.cfg["layout"] = "classic"
    w.rebuild()
    snap("13-classic-library")
    app.cfg["layout"] = "showcase"
    w.rebuild()
    w.toast(T("saved"), "ok")
    pm = w.grab()
    assert not pm.isNull() and pm.save(os.path.join(outdir, "12-toast.png"))
    say("снимки:", ", ".join(names))
    return 0


def selftest():
    os.environ["ZEKSI_OFFLINE"] = "1"
    global OFFLINE
    OFFLINE = True
    import tempfile
    root = os.path.join(tempfile.gettempdir(), "zeksi-qt-selftest")
    qa = start_qt(sys.argv)
    app = make_app(root)
    demo_state(app)
    for lang in ("ru", "uk", "en"):
        for theme in ("dark", "light"):
            app.cfg.update(lang=lang, theme=theme)
            w = build_window(qa, app)
            verify_ui_fonts()
            w.show()
            pump(qa, 4)
            w.open_instance("Выживание с магией")
            for t in range(8):
                w.p_inst.tabs.setCurrentIndex(t)
                pump(qa, 2)
            w.go_create()
            pump(qa, 2)
            w.go_stats()
            pump(qa, 2)
            w.go_packs()
            pump(qa, 2)
            w.go_library()
            w.p_lib.pick("Техно-мир")
            pump(qa, 2)
            assert not w.grab().isNull()
            app.cfg["layout"] = "classic"
            w.rebuild()
            w.open_instance("Выживание с магией")
            w.go_stats()
            w.go_library()
            pump(qa, 2)
            app.cfg["layout"] = "showcase"
            w.rebuild()
            for i in range(7):
                d = SettingsDialog(w, i)
                d.show()
                pump(qa, 2)
                assert not d.grab().isNull()
                d.close()
            pal = Palette(w)
            pal.show()
            pump(qa, 2)
            pal.close()
            w.toast("test", "ok")
            pump(qa, 3)
            assert not w.grab().isNull()
            w.close()
    say("окно Qt: все страницы и настройки открываются (ru, uk, en; тёмная и светлая)")
    return 0


def hard_exit(code):
    """Выход без разборки Qt (на Windows она иногда падает уже после закрытия окна)."""
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            import faulthandler
            faulthandler.disable()
        except Exception:
            pass
        try:
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.GetCurrentProcess.restype = wintypes.HANDLE
            k.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
            k.TerminateProcess(k.GetCurrentProcess(), int(code))
        except Exception:
            pass
    os._exit(int(code))


def main():
    if "--selftest" in sys.argv:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        logp = os.environ.get("ZEKSI_SELFTEST_LOG")
        try:
            import faulthandler
            fh = open((logp or "faults") + ".fault", "w")
            faulthandler.enable(fh)
        except Exception:
            pass
        try:
            code = selftest()
            msg = "ok"
        except BaseException:  # noqa
            code, msg = 1, traceback.format_exc()
        if logp:
            with open(logp, "w", encoding="utf-8") as f:
                f.write(msg + "\n")
        else:
            say(msg)
        hard_exit(code)
    if "--shots" in sys.argv:
        i = sys.argv.index("--shots")
        out = sys.argv[i + 1] if len(sys.argv) > i + 1 else "shots"
        lang = sys.argv[i + 2] if len(sys.argv) > i + 2 else "ru"
        theme = sys.argv[i + 3] if len(sys.argv) > i + 3 else "dark"
        hard_exit(shots(out, lang, theme))
    qa = start_qt(sys.argv)
    app = make_app()
    w = build_window(qa, app)
    w.show()
    if "--play" in sys.argv:        # ярлык на рабочем столе: сразу запускаем сборку
        i = sys.argv.index("--play")
        if len(sys.argv) > i + 1:
            QTimer.singleShot(900, lambda n=sys.argv[i + 1]: w.play(n) if any(m["name"] == n for m in w.st["instances"]) else w.toast(T("no_such_inst", n), "err"))
    hard_exit(qa.exec())


if __name__ == "__main__":
    main()
