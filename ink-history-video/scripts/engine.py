"""水墨歷史短片引擎（ink_history_video skill v2）。

這個檔案是「不用改的引擎」：繪圖元件、場景基底、題字字幕、轉場、旁白處理、配樂、輸出。
換主題時只改 script.json 與場景檔（預設 scenes.py，見 scenes_example.py），用法見 build.py。
"""
import glob, json, math, os, re, shutil, subprocess, sys, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter, grey_erosion
from scipy.signal import fftconvolve, resample_poly

HERE = os.path.dirname(os.path.abspath(__file__))


def _find_project():
    """專案資料夾：環境變數 INK_PROJECT ＞ 目前資料夾（有 script.json）＞ 程式所在資料夾。"""
    for d in (os.environ.get("INK_PROJECT"), os.getcwd(), HERE):
        if d and os.path.exists(os.path.join(d, "script.json")):
            return os.path.abspath(d)
    sys.exit("找不到 script.json：請在專案資料夾執行，或設定 INK_PROJECT")


PROJ = _find_project()
WORK = os.path.join(PROJ, "work")
script = json.load(open(os.path.join(PROJ, "script.json"), encoding="utf-8"))
_od = script.get("output_dir", "output")
OUTDIR = _od if os.path.isabs(_od) else os.path.join(PROJ, *_od.split("/"))
OUTFILE = os.path.join(OUTDIR, script.get("output_name", f"{script['title']}・{script['subtitle']}") + ".mp4")
W, H, FPS = 1920, 1080, 24
SR = 44100
TARGET_MB = float(script.get("max_mb", 20)) * 0.96  # 留 4% 給容器開銷
f32 = np.float32

# 字型：依序找標楷體 → 全字庫正楷體 → 霞鶩文楷 → 文鼎 UKai。可在 script.json 用 "font" 指定。
_FONT_CANDIDATES = [
    ("C:/Windows/Fonts/kaiu.ttf", 0),
    ("/Library/Fonts/Kaiti.ttc", 0),
    ("/System/Library/Fonts/Supplemental/Kaiti.ttc", 0),
    ("~/Library/Fonts/TW-Kai-98_1.ttf", 0),
    ("C:/Windows/Fonts/TW-Kai-98_1.ttf", 0),
    ("/usr/share/fonts/truetype/arphic/ukai.ttc", 2),  # 2 = AR PL UKai TW
]


def _find_font():
    if script.get("font"):
        f = script["font"]
        return (f, 0) if isinstance(f, str) else tuple(f)
    for path, idx in _FONT_CANDIDATES:
        path = os.path.expanduser(path)
        if os.path.exists(path):
            return path, idx
    for pat in ("**/*[Kk]ai*.tt[fc]", "**/*WenKai*.tt[fc]"):
        for root in ("/usr/share/fonts", os.path.expanduser("~/.fonts"), "C:/Windows/Fonts"):
            hits = glob.glob(os.path.join(root, pat), recursive=True)
            if hits:
                return hits[0], 0
    sys.exit("找不到楷體字型：請安裝標楷體／全字庫正楷體，或在 script.json 設定 \"font\"")


FONT, FONT_INDEX = _find_font()

PAPER = np.array([236, 227, 206], f32) / 255
INK = np.array([30, 27, 28], f32) / 255
RED = np.array([186, 40, 28], f32) / 255

TITLE_DUR = 6.0
LEAD, GAP, TAIL = 1.1, 0.55, 0.9
END_HOLD = 7.5
TR = 1.6  # 墨暈溶接長度
ENDING_ID = script["scenes"][-1]["id"]  # 最後一幕＝片尾（停留 END_HOLD 秒）


# ═════════════════════════ 基本工具 ═════════════════════════
def smooth(x, a, b):
    t = np.clip((np.asarray(x, f32) - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def noise2d(h, w, cy, cx, seed):
    rng = np.random.default_rng(seed)
    gh, gw = h // cy + 4, w // cx + 4
    g = rng.random((gh, gw), dtype=f32)
    im = Image.fromarray(g).resize((gw * cx, gh * cy), Image.BICUBIC)
    return np.asarray(im, f32)[cy:cy + h, cx:cx + w]


def fbm2d(h, w, cell, octaves, seed):
    s = np.zeros((h, w), f32); amp = 1.0; tot = 0
    for i in range(octaves):
        c = max(2, cell >> i)
        s += amp * noise2d(h, w, c, c, seed + 17 * i); tot += amp; amp *= 0.5
    s -= s.min(); s /= max(1e-6, s.max())
    return s


def fbm1d(n, cell, octaves, seed):
    s = np.zeros(n, f32); amp = 1.0
    for i in range(octaves):
        c = max(2, cell >> i)
        s += amp * noise2d(1, n, 1, c, seed + 31 * i)[0]; amp *= 0.5
    s -= s.min(); s /= max(1e-6, s.max())
    return s


class Pen:
    """2 倍超取樣的灰階畫筆，座標用輸出像素。"""
    def __init__(self, w, h, S=2):
        self.w, self.h, self.S = int(w), int(h), S
        self.im = Image.new("L", (self.w * S, self.h * S), 0)
        self.d = ImageDraw.Draw(self.im)

    def _p(self, pts):
        return [(x * self.S, y * self.S) for x, y in pts]

    def poly(self, pts, v):
        self.d.polygon(self._p(pts), fill=int(v))

    def line(self, pts, v, width):
        self.d.line(self._p(pts), fill=int(v), width=max(1, int(round(width * self.S))), joint="curve")

    def ell(self, cx, cy, rx, ry, v):
        S = self.S
        self.d.ellipse([(cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S], fill=int(v))

    def rect(self, x0, y0, x1, y1, v):
        S = self.S
        self.d.rectangle([x0 * S, y0 * S, x1 * S, y1 * S], fill=int(v))

    def arr(self, blur=0.7):
        a = np.asarray(self.im.resize((self.w, self.h), Image.LANCZOS), f32) / 255
        return gaussian_filter(a, blur) if blur else a


def inkify(a, seed, grain=0.18, pool=0.35):
    h, w = a.shape
    n = noise2d(h, w, 3, 3, seed)
    a = a * (1 - grain + 2 * grain * n)
    if pool:
        a = a + pool * np.clip(a - gaussian_filter(a, 2.5), 0, None)  # 墨在邊緣積聚
    return np.clip(a, 0, 1).astype(f32)


def put(L, a, x, y, k=1.0):
    """把 alpha 以「疊墨」方式放到 L 上（左上角 x,y）。回傳實際區域供遮擋用。"""
    h, w = a.shape
    x0, y0 = int(round(x)), int(round(y))
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if xa >= xb or ya >= yb or k <= 0:
        return None
    sub = a[ya - y0:yb - y0, xa - x0:xb - x0] * k
    reg = L[ya:yb, xa:xb]
    reg += sub * (1 - reg)
    return (ya, yb, xa, xb, sub)


def put_ink(A, R, a, x, y, k=1.0):
    r = put(A, a, x, y, k)
    if r:  # 墨蓋住朱紅
        ya, yb, xa, xb, sub = r
        R[ya:yb, xa:xb] *= 1 - sub


def radial_field(h, w, cx, cy, seed, nz=0.3):
    yy, xx = np.mgrid[0:h, 0:w].astype(f32)
    d = np.hypot((xx - cx) / max(w, 1), (yy - cy) / max(h, 1))
    d /= max(1e-6, d.max())
    n = fbm2d(h, w, max(4, min(h, w) // 4), 3, seed)
    F = (1 - nz) * d + nz * n
    F -= F.min(); F /= max(1e-6, F.max())
    return F.astype(f32)


def reveal(F, p, soft=0.1):
    return np.clip((p * (1 + soft) - F) / soft, 0, 1)


def ease(p):
    p = min(1.0, max(0.0, p))
    return 1 - (1 - p) ** 3


def catmull_keys(keys):
    """keys: [(u, x, y)...] → 函式 f(u) 回傳 (x, y)。"""
    us = np.array([k[0] for k in keys], float)
    P = np.array([k[1:] for k in keys], float)
    P = np.vstack([P[0] * 2 - P[1], P, P[-1] * 2 - P[-2]])

    def f(u):
        u = min(us[-1], max(us[0], u))
        i = min(len(us) - 2, int(np.searchsorted(us, u, side="right") - 1))
        s = (u - us[i]) / (us[i + 1] - us[i])
        p0, p1, p2, p3 = P[i], P[i + 1], P[i + 2], P[i + 3]
        return 0.5 * (2 * p1 + (-p0 + p2) * s + (2 * p0 - 5 * p1 + 4 * p2 - p3) * s * s
                      + (-p0 + 3 * p1 - 3 * p2 + p3) * s ** 3)
    return f


# ═════════════════════════ 文字與印章 ═════════════════════════
_fonts = {}


def font(size):
    if size not in _fonts:
        _fonts[size] = ImageFont.truetype(FONT, size, index=FONT_INDEX)
    return _fonts[size]


def text_h(text, size, bold=0):
    f = font(size)
    l, t, r, b = f.getbbox(text)
    pad = int(size * 0.3) + bold
    im = Image.new("L", (r - l + 2 * pad, int(size * 1.25) + 2 * pad), 0)
    ImageDraw.Draw(im).text((pad - l, pad), text, font=f, fill=255, stroke_width=bold, stroke_fill=255)
    return np.asarray(im, f32) / 255


def text_v(text, size, spacing=1.08, bold=0):
    f = font(size)
    pad = int(size * 0.3) + bold
    step = int(size * spacing)
    im = Image.new("L", (size + 2 * pad, step * len(text) + 2 * pad), 0)
    d = ImageDraw.Draw(im)
    for i, ch in enumerate(text):
        if ch == "　":
            continue
        # 標楷體為等寬全形字，固定起點才會上下對齊成一直線
        d.text((pad, pad + i * step), ch, font=f, fill=255,
               stroke_width=bold, stroke_fill=255)
    return np.asarray(im, f32) / 255


class InkText:
    """墨水暈開式出場的文字。"""
    def __init__(self, a, seed, dark=0.92):
        self.T = inkify(a, seed, grain=0.12, pool=0.25) * dark
        s = max(4, a.shape[0] // 14, a.shape[1] // 60)
        self.B = gaussian_filter(a, min(s, 14)) * 1.6
        self.halo = gaussian_filter(a, 2.2) * 0.14
        self.clear = np.clip(gaussian_filter(a, 14) * 4, 0, 1).astype(f32)  # 暗底時襯出宣紙色
        self.shape = a.shape

    def alpha(self, p):
        if p <= 0:
            return None
        if p >= 1:
            return np.clip(self.T + self.halo, 0, 1)
        sharp = smooth(p, 0.25, 0.95)
        bleed = smooth(p, 0.0, 0.35) * (1 - smooth(p, 0.45, 1.0))
        return np.clip(self.T * sharp + self.halo * sharp + np.clip(self.B, 0, 0.75) * bleed, 0, 1)


def make_seal(text, size, seed):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size].astype(f32)
    m = size * 0.04
    n = noise2d(size, size, 4, 4, seed)
    edge = np.minimum.reduce([xx - m, yy - m, size - m - xx, size - m - yy]) + (n - 0.5) * size * 0.05
    sq = smooth(edge, 0, 1.5)
    im = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(im)
    inner = size * 0.1
    if len(text) == 4:  # 右欄上下、左欄上下
        fs = int(size * 0.4)
        cells = [(1, 0), (1, 1), (0, 0), (0, 1)]
    else:
        fs = int(size * 0.4)
        cells = [(0.5, 0), (0.5, 1)]
    f = font(fs)
    span = size - 2 * inner
    for ch, (cx, cy) in zip(text, cells):
        l, t, r, b = f.getbbox(ch)
        x = inner + cx * span / 2 + (span / 2 - (r - l)) / 2 - l
        y = inner + cy * span / 2 + (span / 2 - (b - t)) / 2 - t
        d.text((x, y), ch, font=f, fill=255)
    txt = gaussian_filter(np.asarray(im, f32) / 255, 0.6)
    a = sq * (1 - txt)
    speck = noise2d(size, size, 2, 2, seed + 1)
    a *= 0.82 + 0.18 * n
    a *= np.where(speck > 0.86, 0.35, 1.0)
    return np.clip(a, 0, 1).astype(f32) * 0.92


# ═════════════════════════ 圖形素材 ═════════════════════════
def mountain(ridge, dark, fall=160, shun=0.55, seed=0, mist=None, blur=1.2):
    wext = len(ridge)
    y = np.arange(H, dtype=f32)[:, None]
    d = y - ridge[None, :].astype(f32)
    dp = np.maximum(d, 0)
    body = smooth(d, 0, 2.5)
    a = dark * (0.22 + 0.78 * np.exp(-dp / fall))
    st = noise2d(H, wext, 26, 5, seed)
    st2 = noise2d(H, wext, 8, 3, seed + 1)
    tex = (1 - shun) + shun * (0.35 + 1.3 * smooth(st, 0.3, 0.8) * (0.6 + 0.8 * st2))
    a = a * tex + dark * 0.4 * np.exp(-dp / 4)
    a *= body
    if mist:
        a *= 1 - smooth(y, mist[0], mist[1])
    return np.clip(gaussian_filter(a, blur), 0, 1).astype(f32)


def ridge(wext, base, amp, cell, seed, peaks=()):
    r = base - amp * fbm1d(wext, cell, 5, seed) ** 1.3
    x = np.arange(wext, dtype=f32)
    for xc, hh, wd in peaks:
        r -= hh * np.exp(-((x - xc) / wd) ** 2)
    return r


def waves(wext, y0, y1, rows, amp, dark, seed, storm=False):
    rng = np.random.default_rng(seed)
    pen = Pen(wext, H)
    for j in range(rows):
        u = j / max(1, rows - 1)
        y = y0 + (y1 - y0) * u ** 1.5
        sc = 0.3 + 0.7 * u
        x = -rng.random() * 200
        while x < wext:
            L = (70 + rng.random() * 130) * sc * (2.0 if storm else 1.0)
            A = amp * sc * (0.6 + 0.8 * rng.random())
            yj = y + rng.normal() * 4 * sc
            pts = [(x + L * k / 14, yj - A * math.sin(math.pi * k / 14) ** 2) for k in range(15)]
            if storm:
                hook = [(x + L * (0.5 + 0.18 * math.cos(a)), yj - A + A * 0.35 * (1 - math.sin(a)))
                        for a in np.linspace(0.5, 3.6, 8)]
                pen.poly(pts + [(x + L * 0.85, yj + A * 0.5), (x + L * 0.15, yj + A * 0.5)], 255 * dark * 0.12)
                pen.line(hook, 255 * dark * 0.8, 2.2 * sc)
            pen.line(pts, 255 * dark * (0.45 + 0.55 * u), (1.2 + 2.2 * sc) * (1.5 if storm else 1))
            x += L * (1.0 + rng.random() * 0.9)
    a = pen.arr(0.8)
    yy = np.arange(H, dtype=f32)[:, None]
    base = smooth(yy, y0 - 10, y1) * dark * (0.35 if storm else 0.16)
    base = base * (0.7 + 0.6 * noise2d(H, wext, 40, 120, seed + 5))
    return np.clip(1 - (1 - a) * (1 - base), 0, 1).astype(f32)


def houses(wext, xs, base_y, seed, dark=0.75):
    rng = np.random.default_rng(seed)
    pen = Pen(wext, H)
    for x in xs:
        s = 34 + rng.random() * 36
        y = base_y + rng.normal() * 6
        w = s * (1.3 + rng.random() * 0.7)
        pen.rect(x, y - s * 0.55, x + w, y, 255 * dark * 0.35)
        pen.rect(x + w * 0.42, y - s * 0.32, x + w * 0.58, y, 255 * dark * 0.8)
        ov = s * 0.25
        pen.poly([(x - ov, y - s * 0.5), (x - ov * 1.4, y - s * 0.68), (x + w * 0.2, y - s * 0.95),
                  (x + w * 0.8, y - s * 0.95), (x + w + ov * 1.4, y - s * 0.68), (x + w + ov, y - s * 0.5)],
                 255 * dark)
    return inkify(pen.arr(0.9), seed, 0.2)


def trees(wext, xs, base_y, seed, dark=0.75):
    """木麻黃：細長樹幹＋下垂細葉。"""
    rng = np.random.default_rng(seed)
    pen = Pen(wext, H)
    for x in xs:
        hgt = 170 + rng.random() * 120
        y = base_y + rng.normal() * 10
        lean = rng.normal() * 10
        top = (x + lean, y - hgt)
        pen.line([(x, y), (x + lean * 0.5, y - hgt * 0.5), top], 255 * dark, 4)
        for k in range(70):
            u = rng.random() ** 0.8
            cx = x + lean * (1 - u * 0.5) + rng.normal() * hgt * 0.12 * (0.4 + u)
            cy = y - hgt * (0.35 + 0.65 * (1 - u * 0.75))
            L = 12 + rng.random() * 26
            pen.line([(cx, cy), (cx + rng.normal() * 3, cy + L)], 255 * dark * (0.4 + 0.5 * rng.random()), 1.3)
    return inkify(pen.arr(0.6), seed, 0.25)


def temple(w, dark=0.85):
    h = int(w * 0.62)
    pen, red = Pen(w, h), Pen(w, h)
    ye, yt = 0.42 * h, 0.17 * h
    eave = [(0.02 * w + 0.96 * w * u, ye - smooth(abs(u - 0.5), 0.3, 0.5) ** 1.5 * 0.14 * h)
            for u in np.linspace(0, 1, 40)]
    top = [(0.14 * w + 0.72 * w * u, yt - smooth(abs(u - 0.5), 0.36, 0.5) ** 1.5 * 0.16 * h)
           for u in np.linspace(0, 1, 40)]
    pen.rect(0.08 * w, 0.88 * h, 0.92 * w, 0.95 * h, 255 * dark * 0.55)
    pen.rect(0.16 * w, ye, 0.84 * w, 0.88 * h, 255 * dark * 0.22)
    for cx in (0.2, 0.38, 0.62, 0.8):
        pen.line([(cx * w, ye), (cx * w, 0.88 * h)], 255 * dark * 0.9, 0.013 * w)
    pen.rect(0.44 * w, 0.56 * h, 0.56 * w, 0.88 * h, 255 * dark * 0.8)
    pen.poly(eave + top[::-1], 255 * dark * 0.7)
    for u in np.linspace(0.1, 0.9, 16):
        x = 0.14 * w + 0.72 * w * u
        pen.line([(x, yt + 0.02 * h), (0.02 * w + 0.96 * w * u, ye - 0.01 * h)], 255 * dark * 0.92, 0.004 * w)
    pen.line(top, 255 * dark, 0.02 * w)
    pen.line(eave, 255 * dark, 0.008 * w)
    pen.ell(0.5 * w, yt - 0.06 * h, 0.03 * w, 0.03 * w, 255 * dark)
    for cx in (0.3, 0.7):  # 紅燈籠
        red.ell(cx * w, 0.5 * h, 0.022 * w, 0.03 * w, 255 * 0.9)
    return inkify(pen.arr(0.8), 7, 0.15), red.arr(0.8)


def person(hgt, seed, hat=None):
    rng = np.random.default_rng(seed)
    hat = rng.random() < 0.4 if hat is None else hat
    w = int(hgt * 0.75) + 6
    pen = Pen(w, hgt + 4)
    cx = w / 2
    r = hgt * 0.1
    pen.poly([(cx - hgt * 0.13, hgt * 0.24), (cx + hgt * 0.13, hgt * 0.24),
              (cx + hgt * 0.19, hgt * 0.78), (cx - hgt * 0.19, hgt * 0.78)], 190)
    for s in (-1, 1):
        pen.line([(cx + s * hgt * 0.07, hgt * 0.76), (cx + s * hgt * 0.1, hgt)], 220, hgt * 0.06)
    pen.ell(cx, r + 2, r, r * 1.05, 235)
    if hat:
        pen.poly([(cx - hgt * 0.24, r * 1.6), (cx, -r * 0.2), (cx + hgt * 0.24, r * 1.6)], 210)
    return pen.arr(0.5 if hgt > 20 else 0.35)


def palanquin(w):
    h = int(w * 1.1)
    pen, red = Pen(w, h), Pen(w, h)
    pen.poly([(0.12 * w, 0.24 * h), (0.06 * w, 0.17 * h), (0.3 * w, 0.08 * h), (0.7 * w, 0.08 * h),
              (0.94 * w, 0.17 * h), (0.88 * w, 0.24 * h)], 225)
    pen.ell(0.5 * w, 0.05 * h, 0.04 * w, 0.04 * w, 235)
    red.rect(0.22 * w, 0.24 * h, 0.78 * w, 0.6 * h, 255 * 0.55)
    red.poly([(0.22 * w, 0.6 * h), (0.78 * w, 0.6 * h), (0.74 * w, 0.66 * h), (0.26 * w, 0.66 * h)], 255 * 0.4)
    pen.line([(0.22 * w, 0.24 * h), (0.22 * w, 0.62 * h)], 150, 0.015 * w)
    pen.line([(0.78 * w, 0.24 * h), (0.78 * w, 0.62 * h)], 150, 0.015 * w)
    pen.line([(0.0, 0.56 * h), (w, 0.56 * h)], 230, 0.03 * w)
    ph = 0.44 * h
    for bx in (0.07, 0.3, 0.7, 0.93):
        p = person(int(ph), int(bx * 100), hat=True)
        pw = p.shape[1]
        x0, y0 = int(bx * w - pw / 2), int(h - ph - 4)
        sub = Image.fromarray((p * 255).astype(np.uint8))
        pen.im.paste(255, (x0 * 2, y0 * 2), sub.resize((pw * 2, p.shape[0] * 2)))
    return pen.arr(0.6), red.arr(0.7)


_glows = {}


def incense(R, x, top, size, h, t, seed=0):
    """神轎前端閃爍的紅點，象徵香火。"""
    r = max(5, int(size * 0.13))
    if r not in _glows:
        _glows[r] = (glow(r * 3), glow(r))
    g, c = _glows[r]
    fl = 0.65 + 0.2 * math.sin(t * 9.0 + seed) + 0.15 * math.sin(t * 23.0 + seed * 2)
    cx, cy = x, top + h * 0.38  # 神轎中間
    put(R, g, cx - g.shape[1] / 2, cy - g.shape[0] / 2, 0.45 * fl)
    put(R, c, cx - c.shape[1] / 2, cy - c.shape[0] / 2, 0.95 * fl)


def boat(w):
    h = int(w * 0.95)
    pen = Pen(w, h)
    pen.poly([(0.52 * w, 0.08 * h), (0.82 * w, 0.14 * h), (0.88 * w, 0.56 * h), (0.52 * w, 0.56 * h)], 85)
    pen.poly([(0.18 * w, 0.24 * h), (0.44 * w, 0.28 * h), (0.47 * w, 0.56 * h), (0.16 * w, 0.56 * h)], 70)
    for u in np.linspace(0.15, 0.5, 6):
        y = u * h
        pen.line([(0.52 * w, y), (0.82 * w + (y - 0.14 * h) / (0.42 * h) * 0.06 * w, y + 0.02 * h)], 215, 0.006 * w)
    pen.line([(0.52 * w, 0.62 * h), (0.52 * w, 0.04 * h)], 235, 0.013 * w)
    pen.line([(0.46 * w, 0.62 * h), (0.46 * w, 0.22 * h)], 235, 0.01 * w)
    pen.poly([(0.0, 0.56 * h), (0.12 * w, 0.62 * h), (0.9 * w, 0.62 * h), (w, 0.54 * h),
              (0.86 * w, 0.8 * h), (0.16 * w, 0.8 * h)], 235)
    return inkify(pen.arr(0.8), 11, 0.08, 0.25)


def woman(hgt):
    w = int(hgt * 0.75)
    pen = Pen(w, hgt)
    cx = 0.4 * w
    pen.poly([(cx - 0.12 * hgt, 0.15 * hgt), (cx - 0.2 * hgt, 0.55 * hgt), (cx - 0.15 * hgt, 0.62 * hgt),
              (cx - 0.06 * hgt, 0.2 * hgt)], 150)
    pen.poly([(cx - 0.07 * hgt, 0.13 * hgt), (cx + 0.07 * hgt, 0.13 * hgt), (cx + 0.13 * hgt, 0.6 * hgt),
              (cx + 0.22 * hgt, 0.97 * hgt), (cx - 0.18 * hgt, 0.99 * hgt), (cx - 0.11 * hgt, 0.6 * hgt)], 115)
    pen.line([(cx - 0.07 * hgt, 0.13 * hgt), (cx - 0.11 * hgt, 0.6 * hgt), (cx - 0.18 * hgt, 0.99 * hgt)], 225, 0.009 * hgt)
    pen.line([(cx + 0.07 * hgt, 0.13 * hgt), (cx + 0.13 * hgt, 0.6 * hgt), (cx + 0.22 * hgt, 0.97 * hgt)], 225, 0.009 * hgt)
    hand = (cx + 0.24 * hgt, 0.06 * hgt)
    pen.line([(cx + 0.06 * hgt, 0.16 * hgt), (cx + 0.16 * hgt, 0.12 * hgt), hand], 170, 0.03 * hgt)
    pen.ell(cx, 0.075 * hgt, 0.045 * hgt, 0.05 * hgt, 235)
    pen.ell(cx - 0.025 * hgt, 0.03 * hgt, 0.03 * hgt, 0.028 * hgt, 240)
    return inkify(pen.arr(0.8), 3, 0.15), hand


def burner(w):
    h = int(w * 0.85)
    pen = Pen(w, h)
    for s in (-1, 1):
        pen.rect(0.5 * w + s * 0.36 * w - 0.04 * w, 0.02 * h, 0.5 * w + s * 0.36 * w + 0.04 * w, 0.22 * h, 220)
        pen.line([(0.5 * w + s * 0.25 * w, 0.6 * h), (0.5 * w + s * 0.32 * w, 0.98 * h)], 230, 0.05 * w)
    pen.line([(0.5 * w, 0.6 * h), (0.5 * w, 0.98 * h)], 200, 0.05 * w)
    pts = [(0.5 * w + 0.42 * w * math.cos(a), 0.2 * h + 0.55 * h * math.sin(a)) for a in np.linspace(0, math.pi, 30)]
    pen.poly(pts, 215)
    pen.ell(0.5 * w, 0.2 * h, 0.44 * w, 0.06 * h, 120)
    pen.line([(0.1 * w, 0.36 * h), (0.9 * w, 0.36 * h)], 120, 0.01 * w)
    return inkify(pen.arr(0.8), 21, 0.07, 0.25)


def blob(r, seed):
    s = int(r * 2.6)
    yy, xx = np.mgrid[0:s, 0:s].astype(f32)
    d = np.hypot(xx - s / 2, yy - s / 2) / r
    n = fbm2d(s, s, max(4, s // 5), 4, seed)
    a = smooth(1.1 - d - 0.5 * (n - 0.5), 0, 0.35)
    a = gaussian_filter(a, 3) * (0.6 + 0.4 * (1 - d.clip(0, 1)) ** 0.5) * (0.85 + 0.15 * n)
    a += 0.5 * np.clip(a - gaussian_filter(a, 6), 0, None)
    return np.clip(a, 0, 1).astype(f32), radial_field(s, s, s / 2, s / 2, seed, 0.45)


def glow(r):
    s = int(r * 2)
    yy, xx = np.mgrid[0:s, 0:s].astype(f32)
    d = np.hypot(xx - s / 2, yy - s / 2) / r
    return np.exp(-(d * 2.2) ** 2).astype(f32)


def disc(r, soft=2.0):
    s = int(r * 2 + 8)
    yy, xx = np.mgrid[0:s, 0:s].astype(f32)
    d = np.hypot(xx - s / 2, yy - s / 2)
    a = smooth(r - d, -soft, soft) * (0.85 + 0.15 * noise2d(s, s, 5, 5, 4))
    return a.astype(f32)


def blossom(r):
    s = int(r * 3) + 4
    pen = Pen(s, s)
    c = s / 2
    for k in range(5):
        a = k * 2 * math.pi / 5 - math.pi / 2
        pen.ell(c + r * 0.55 * math.cos(a), c + r * 0.55 * math.sin(a), r * 0.5, r * 0.5, 230)
    red = pen.arr(0.6)
    ink = Pen(s, s)
    for k in range(6):
        a = k * 2 * math.pi / 6
        ink.ell(c + r * 0.3 * math.cos(a), c + r * 0.3 * math.sin(a), r * 0.08, r * 0.08, 220)
    return red, ink.arr(0.4)


_missing_assets = set()


def load_img(name, height):
    """把生成的水墨圖拆成：遮蓋(clear)、墨(ink)、朱紅(red)。"""
    path = os.path.join(PROJ, "assets", name)
    if not os.path.exists(path):
        # 缺圖時用程式畫的人形剪影代替，避免整支片當掉；check 指令會列出缺哪些圖
        _missing_assets.add(name)
        ink, _ = woman(height)
        ink = (ink * 0.55).astype(f32)  # 淡墨剪影，一看就知道是佔位
        return np.clip(ink * 2.2, 0, 1).astype(f32), ink, np.zeros_like(ink)
    im = Image.open(path).convert("RGBA")
    w = int(im.width * height / im.height)
    a = np.asarray(im.resize((w, height), Image.LANCZOS), f32) / 255
    rgb, al = a[..., :3], a[..., 3]
    clear = smooth(al, 0.55, 0.97)
    lum = rgb @ np.array([0.3, 0.59, 0.11], f32)
    red = clear * np.clip((rgb[..., 0] - (rgb[..., 1] + rgb[..., 2]) / 2 - 0.12) / 0.3, 0, 1)
    ink = clear * np.clip(1 - lum / 0.93, 0, 1) ** 0.95 * (1 - red)
    return clear.astype(f32), ink.astype(f32), red.astype(f32)


def put_img(A, R, img, x, y, k=1.0):
    clear, ink, red = img
    if np.isscalar(k) and k <= 0:
        return
    h, w = ink.shape
    x0, y0 = int(round(x)), int(round(y))
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if xa >= xb or ya >= yb:
        return
    sl = (slice(ya - y0, yb - y0), slice(xa - x0, xb - x0))
    kk = k if np.isscalar(k) else k[sl]
    c, i, r = clear[sl] * kk, ink[sl] * kk, red[sl] * kk
    rA, rR = A[ya:yb, xa:xb], R[ya:yb, xa:xb]
    rA *= 1 - c
    rA += i
    rR *= 1 - c
    rR += r


# ═════════════════════════ 場景 ═════════════════════════
class Scene:
    fog = ()        # (中心y, 半寬, 濃度)
    fog_speed = 16

    def __init__(self, dur, seed, info=None):
        self.dur, self.seed, self.info = dur, seed, info or {}
        self.layers = []
        self.build()
        if self.fog:
            fw = int(W + self.fog_speed * (dur + 6)) + 8
            n = fbm2d(H, fw, 300, 4, seed + 99)
            yy = np.arange(H, dtype=f32)[:, None]
            band = np.zeros((H, 1), f32)
            for cy, hw, amt in self.fog:
                band = np.maximum(band, amt * np.exp(-((yy - cy) / hw) ** 2))
            self.fogtex = (smooth(n, 0.25, 0.8) * band).astype(f32)

    def wext(self, speed):
        return int(W + abs(speed) * (self.dur + 6)) + 8

    def mid(self, speed):
        return abs(speed) * (self.dur / 2 + 3)

    def plane(self, a, speed, k=1.0):
        self.layers.append(("plane", a, speed, k))

    def fx(self, fn):
        self.layers.append(("fx", fn))

    def fogpass(self):
        self.layers.append(("fog",))

    def slice(self, a, speed, t):
        if speed == 0:
            return a[:, :W]
        off = (t + 3) * abs(speed)
        if speed < 0:
            off = a.shape[1] - W - 2 - off
        off = min(max(off, 0), a.shape[1] - W - 2)
        i = int(off); fr = off - i
        return a[:, i:i + W] * (1 - fr) + a[:, i + 1:i + 1 + W] * fr

    def render(self, t):
        A = np.zeros((H, W), f32); R = np.zeros((H, W), f32)
        fog_done = False
        for L in self.layers:
            if L[0] == "plane":
                s = self.slice(L[1], L[2], t) * L[3]
                A += s * (1 - A); R *= 1 - s
            elif L[0] == "fx":
                L[1](t, A, R)
            elif L[0] == "fog":
                self.apply_fog(t, A, R); fog_done = True
        if self.fog and not fog_done:
            self.apply_fog(t, A, R)
        return A, R

    def apply_fog(self, t, A, R):
        if not self.fog:
            return
        f = self.slice(self.fogtex, self.fog_speed, t)
        A *= 1 - f; R *= 1 - f


# ═════════════════════════ 通用場景（不寫程式也能出初版） ═════════════════════════
class PresetTitle(Scene):
    """片頭：遠山＋霧＋墨點，片名／副標墨暈出場，片名旁蓋印（script.json 的 seal_text）。"""
    fog = ((640, 170, 0.75),)

    def build(self):
        sp = 6
        we = self.wext(sp)
        self.plane(mountain(ridge(we, 640, 200, 420, 1, [(self.mid(sp) + 1500, 160, 160)]), 0.22,
                            mist=(560, 760), seed=1), sp)
        self.fogpass()
        self.drops = []
        for i, (x, y, r, d, t0) in enumerate([(200, 190, 130, 0.3, 0.1), (330, 930, 90, 0.3, 0.35),
                                               (1700, 900, 110, 0.32, 0.6)]):
            a, F = blob(r, 50 + i)
            self.drops.append((a * d, F, x - a.shape[1] / 2, y - a.shape[0] / 2, t0))
        self.t1 = InkText(text_h(script["title"], 170, bold=2), 5, 0.88)
        self.t2 = InkText(text_h(script.get("subtitle", ""), 80, bold=1), 6, 0.86) if script.get("subtitle") else None
        self.seal = make_seal(script.get("seal_text", "水墨")[:4], 128, 9)
        self.cx = W / 2
        self.fx(self.draw)

    def draw(self, t, A, R):
        for a, F, x, y, t0 in self.drops:
            p = ease((t - t0) / 1.6)
            if p > 0:
                put_ink(A, R, a * reveal(F, p, 0.15), x, y)
        h1, w1 = self.t1.shape
        x1, y1 = self.cx - w1 / 2, 330
        a = self.t1.alpha((t - 0.5) / 1.8)
        if a is not None:
            put_ink(A, R, a, x1, y1)
        if self.t2:
            h2, w2 = self.t2.shape
            a = self.t2.alpha((t - 1.7) / 1.5)
            if a is not None:
                put_ink(A, R, a, self.cx - w2 / 2, y1 + h1 + 10)
        k = smooth(t, 3.0, 3.15)
        if k > 0:
            put(R, self.seal, x1 + w1 + 10, y1 + 70, float(k))


class PresetLandscape(Scene):
    """通用山水：preset = 山水／江河／海／村落／夜。可加 "sun": true 畫朱紅太陽（夜則為月）。"""

    def build(self):
        kind = self.info.get("preset", "山水")
        sc = next((s for s in script["scenes"] if s["id"] == self.info.get("id")), {})
        sd = self.seed
        a, b, c = 5, 9, 15
        far = 0.3 if kind == "夜" else 0.2
        self.fog = ((600, 90, 0.7), (420, 120, 0.4))
        if kind == "夜":
            self.dark_sky = (0.55 * (1 - smooth(np.arange(H, dtype=f32)[:, None], 0, 900))).astype(f32)
            self.fx(lambda t, A, R: A.__iadd__(self.dark_sky * (1 - A)))
        if sc.get("sun") or kind == "夜":
            self.sun = disc(70 if kind != "夜" else 55)
            self.sun_red = kind != "夜"
            self.fx(self.draw_sun)
        self.plane(mountain(ridge(self.wext(a), 520, 190, 380, sd, [(self.mid(a) + 500, 140, 170)]),
                            far, mist=(470, 650), seed=sd), a)
        wb = self.wext(b)
        self.plane(mountain(ridge(wb, 720, 120, 300, sd + 1), 0.42, mist=(680, 800), seed=sd + 1), b)
        self.fogpass()
        rng = np.random.default_rng(sd)
        if kind == "村落":
            xs = np.arange(200, wb - 100, 160) + rng.normal(0, 40, len(range(200, wb - 100, 160)))
            self.plane(trees(wb, xs[::3] + 60, 800, sd + 2, 0.6), b)
            self.plane(houses(wb, xs, 800, sd + 3), b)
        if kind in ("江河", "海"):
            storm = sc.get("storm", False)
            self.plane(waves(self.wext(c), 800, 1080, 14 if kind == "海" else 9, 7 if kind == "海" else 4,
                             0.5, sd + 4, storm=storm), c)
            if sc.get("boat", kind == "江河"):
                self.boat = boat(150)  # 背景往左捲，船看起來往右走 → 船頭朝右（boat() 預設朝右）
                self.fx(self.draw_boat)
        self.fx(self.draw_birds)

    def draw_sun(self, t, A, R):
        h, w = self.sun.shape
        x, y = 1450 - w / 2, 230 - h / 2 - t * 2
        if self.sun_red:
            put(R, self.sun, x, y, 0.75)
        else:  # 月：在暗天上挖出宣紙色
            reg = A[int(y):int(y) + h, int(x):int(x) + w]
            reg *= 1 - 0.9 * self.sun[:reg.shape[0], :reg.shape[1]]

    def draw_boat(self, t, A, R):
        b = self.boat
        x = 700 + t * 6
        y = 860 + 5 * math.sin(t * 1.3) - b.shape[0] * 0.8
        h, w = b.shape
        put_ink(A, R, b, x, y, 0.85)

    def draw_birds(self, t, A, R):
        if self.info.get("preset") == "夜":
            return
        pen = Pen(W, 400, S=1)
        for i in range(3):
            x = 1500 - t * (22 + 4 * i) - i * 70
            y = 170 + i * 26 + 6 * math.sin(t * 1.3 + i)
            wv = 6 * math.sin(t * 7 + i * 1.7)
            pen.line([(x - 12, y - wv), (x, y), (x + 12, y - wv)], 170, 2)
        put_ink(A, R, gaussian_filter(np.asarray(pen.im, f32) / 255, 0.7), 0, 0)


class PresetEnding(Scene):
    """片尾：遠山淡出，script.json 的 "ending_lines"（直書，由右而左）逐欄墨暈出場，最後蓋印。"""
    fog = ((660, 120, 0.6),)

    def build(self):
        self.plane(mountain(ridge(self.wext(3), 700, 140, 400, 91), 0.16, mist=(640, 820), seed=91), 3)
        self.fogpass()
        lines = script.get("ending_lines") or [script["title"]]
        self.cols = [InkText(text_v(l, 76, bold=1), 400 + i, 0.9) for i, l in enumerate(lines)]
        self.e = self.info.get("end_at", self.dur - END_HOLD)
        self.seal = make_seal(script.get("seal_text", "水墨")[:4], 120, 95)
        self.fx(self.draw)

    def draw(self, t, A, R):
        n = len(self.cols)
        step = 130
        x0 = W / 2 + (n - 1) * step / 2
        left = x0
        for i, it in enumerate(self.cols):
            h, w = it.shape
            x = x0 - i * step - w / 2
            left = min(left, x)
            a = it.alpha((t - 0.6 - i * 1.1) / 1.6)
            if a is not None:
                put_ink(A, R, a, x, 180)
        k = smooth(t, 0.6 + n * 1.1 + 0.8, 0.6 + n * 1.1 + 0.95)
        if k > 0:  # 印章放在最左一欄的左下留白，不壓字
            put(R, self.seal, left - 140, 760, float(k))


def load_scenes():
    """場景表：先找專案的場景檔（script.json 的 "scenes_module"，預設 scenes），沒有的幕用通用場景。"""
    table = {}
    mod = script.get("scenes_module", "scenes")
    if os.path.exists(os.path.join(PROJ, mod + ".py")):
        if PROJ not in sys.path:
            sys.path.insert(0, PROJ)
        import importlib
        table.update(importlib.import_module(mod).SCENES)
    if "title" not in table:
        table["title"] = PresetTitle
    for sc in script["scenes"]:
        if sc["id"] not in table:
            table[sc["id"]] = PresetEnding if (sc["id"] == ENDING_ID and not sc.get("preset")) else PresetLandscape
    return table


SCENES = None


# ═════════════════════════ 疊加：題字、印章、字幕 ═════════════════════════
class Overlay:
    def __init__(self, tl):
        self.tl = tl
        self.tags = {}
        self.seal = make_seal(script.get("seal_text", "水墨")[:4], 66, 300)
        for i, sc in enumerate(script["scenes"]):
            if sc.get("tag"):
                self.tags[sc["id"]] = (InkText(text_v(sc["tag"], 62, bold=1), 200 + i), sc.get("seal", False))
        self.subs = []
        for s in tl["subs"]:
            self.subs.append((s["start"], s["end"], s["text"]))
        self.sub_cache = {}

    def tag(self, sid, tl_local, A, R):
        if sid not in self.tags:
            return
        it, seal = self.tags[sid]
        h, w = it.shape
        x, y = int(W - 60 - w), 50
        a = it.alpha((tl_local - 0.5) / 1.5)
        if a is not None:
            k = float(smooth(tl_local, 0.5, 1.5)) * 0.7
            reg = A[y:y + h, x:x + w]
            reg *= 1 - k * it.clear[:reg.shape[0], :reg.shape[1]]
            put_ink(A, R, a, x, y)
        if seal:
            k = smooth(tl_local, 2.4, 2.55)
            if k > 0:
                put(R, self.seal, x + w / 2 - 33, y + h - 6, float(k))

    def sub_img(self, text):
        if text not in self.sub_cache:
            a = text_h(text, 50, bold=1)
            h, w = a.shape
            bw, bh = w + 90, 86
            yy, xx = np.mgrid[0:bh, 0:bw].astype(f32)
            band = smooth(np.minimum(xx, bw - xx), 0, 40) * smooth(np.minimum(yy, bh - yy), 0, 12)
            band *= 0.92 + 0.08 * noise2d(bh, bw, 6, 20, len(text))
            txt = np.zeros((bh, bw), f32)
            oy = (bh - h) // 2 + 4
            txt[max(0, oy):oy + h, 45:45 + w] = a[:bh - max(0, oy)]
            txt = np.clip(inkify(txt, 7, 0.1, 0.2) * 0.95 + gaussian_filter(txt, 1.5) * 0.12, 0, 1)
            self.sub_cache[text] = (band.astype(f32), txt)
        return self.sub_cache[text]

    def subtitle(self, T, A, R):
        for s0, s1, text in self.subs:
            if s0 - 0.15 <= T <= s1 + 0.15:
                k = float(min(smooth(T, s0 - 0.15, s0), 1 - smooth(T, s1, s1 + 0.15)))
                band, txt = self.sub_img(text)
                bh, bw = band.shape
                x, y = int((W - bw) / 2), H - 52 - bh
                reg = (slice(y, y + bh), slice(x, x + bw))
                A[reg] *= 1 - 0.72 * k * band
                R[reg] *= 1 - 0.72 * k * band
                put(A, txt, x, y, k)


# ═════════════════════════ 影格 ═════════════════════════
_paper = None
_tfield = None


def paper():
    global _paper
    if _paper is None:
        lum = 1 + 0.035 * (fbm2d(H, W, 128, 5, 1) - 0.5) + 0.025 * (noise2d(H, W, 2, 24, 2) - 0.5) \
              + 0.012 * (noise2d(H, W, 1, 1, 3) - 0.5)
        yy, xx = np.mgrid[0:H, 0:W].astype(f32)
        r = ((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2
        lum *= 1 - 0.06 * r
        _paper = (PAPER[None, None, :] * lum[..., None]).astype(f32)
    return _paper


def tfield():
    global _tfield
    if _tfield is None:
        _tfield = radial_field(H, W, W / 2, H / 2, 777, 0.55)
    return _tfield


class Renderer:
    def __init__(self, tl):
        self.tl = tl
        self.segs = tl["segments"]
        self.cache = {}
        self.ov = Overlay(tl)

    def scene(self, i):
        if i not in self.cache:
            sg = self.segs[i]
            # 只保留最近用到的場景，省記憶體
            for k in list(self.cache):
                if abs(k - i) > 1:
                    del self.cache[k]
            global SCENES
            if SCENES is None:
                SCENES = load_scenes()
            info = {**next((s for s in script["scenes"] if s["id"] == sg["id"]), {}), **sg}
            self.cache[i] = SCENES[sg["id"]](sg["dur"], 1000 + i * 37, info)
        return self.cache[i]

    def layer(self, i, T):
        sg = self.segs[i]
        lt = T - sg["start"]
        A, R = self.scene(i).render(lt)
        self.ov.tag(sg["id"], lt, A, R)
        return A, R

    def frame(self, T):
        segs = self.segs
        i = 0
        while i + 1 < len(segs) and T >= segs[i + 1]["start"]:
            i += 1
        A, R = None, None
        for j, other in ((i, i + 1), (i - 1, i)):
            if 0 <= j and other < len(segs):
                B = segs[other]["start"]
                if abs(T - B) < TR / 2:
                    p = (T - (B - TR / 2)) / TR
                    A0, R0 = self.layer(j, T)
                    A1, R1 = self.layer(other, T)
                    F = tfield()
                    m = np.clip((p * 1.3 - F) / 0.15, 0, 1)
                    e = np.exp(-((F - p * 1.3 + 0.07) / 0.05) ** 2) * 0.4 * math.sin(math.pi * p)
                    A = A0 * (1 - m) + A1 * m
                    R = R0 * (1 - m) + R1 * m
                    A = 1 - (1 - A) * (1 - e)
                    break
        if A is None:
            A, R = self.layer(i, T)
        self.ov.subtitle(T, A, R)
        P = paper()
        img = P * (1 - A[..., None]) + INK * A[..., None]
        img = img * (1 - R[..., None]) + RED * R[..., None]
        return (np.clip(img, 0, 1) * 255).astype(np.uint8)


# ═════════════════════════ 聲音 ═════════════════════════
def read_wav(path):
    with wave.open(path) as w:
        sr = w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(f32) / 32768
    return a, sr


def declick(a, sr):
    """把前後都安靜的孤立突波（TTS 開頭爆音）清掉。"""
    a = a.copy()
    fr = int(sr * 0.01)
    n = len(a) // fr
    pk = np.abs(a[:n * fr]).reshape(n, fr).max(axis=1)
    for i in range(n):
        prev = pk[i - 1] if i > 0 else 0
        nxt = pk[i + 1:i + 4].max() if i + 1 < n else 0
        if pk[i] > 0.15 and prev < 0.02 and nxt < 0.02:
            a[i * fr:(i + 1) * fr] = 0
    # 被安靜段隔開、又短又滿格的片段（TTS 結尾雜訊爆音）整段刪除
    loud = pk > 0.02
    i = 0
    while i < n:
        if loud[i]:
            j = i
            while j < n and loud[j]:
                j += 1
            gap_before = i == 0 or not loud[max(0, i - 10):i].any()
            gap_after = j >= n or not loud[j:j + 10].any()
            if gap_before and gap_after and (j - i) <= 40 and pk[i:j].max() > 0.9:
                a[i * fr:j * fr] = 0
            i = j
        else:
            i += 1
    a -= a.mean()
    return a


def fade_edges(x, sr, ms=6):
    m = min(len(x) // 2, int(sr * ms / 1000))
    if m > 1:
        r = np.linspace(0, 1, m, dtype=f32)
        x = x.copy()
        x[:m] *= r
        x[-m:] *= r[::-1]
    return x


def compress_pauses(a, sr, max_pause=0.32, keep_edge=0.06):
    a = declick(a, sr)
    fr = int(sr * 0.01)
    n = len(a) // fr
    rms = np.sqrt(np.mean(a[:n * fr].reshape(n, fr) ** 2, axis=1) + 1e-12)
    thr = rms.max() * 10 ** (-36 / 20)
    voiced = rms > thr
    idx = np.where(voiced)[0]
    if len(idx) == 0:
        return a
    s, e = max(0, idx[0] - int(keep_edge * 100)), min(n, idx[-1] + int(keep_edge * 100) + 1)
    out, i, maxf = [], s, int(max_pause * 100)
    while i < e:
        if not voiced[i]:
            j = i
            while j < e and not voiced[j]:
                j += 1
            L = j - i
            if L > maxf:
                h = maxf // 2
                out.append(fade_edges(a[i * fr:(i + h) * fr], sr)); out.append(fade_edges(a[(j - h) * fr:j * fr], sr))
            else:
                out.append(a[i * fr:j * fr])
            i = j
        else:
            j = i
            while j < e and voiced[j]:
                j += 1
            out.append(a[i * fr:j * fr]); i = j
    return fade_edges(np.concatenate(out), sr, 15)


def pauses(a, sr, min_len=0.1):
    fr = int(sr * 0.01)
    n = len(a) // fr
    rms = np.sqrt(np.mean(a[:n * fr].reshape(n, fr) ** 2, axis=1) + 1e-12)
    voiced = rms > rms.max() * 10 ** (-34 / 20)
    res, i = [], 0
    while i < n:
        if not voiced[i]:
            j = i
            while j < n and not voiced[j]:
                j += 1
            if (j - i) >= min_len * 100 and i > 0 and j < n:
                res.append((i + j) / 2 / 100)
            i = j
        else:
            i += 1
    return res


PUNCT = "，。、；：？！"


def clean_len(s):
    return len([c for c in s if c not in PUNCT + "「」——　 "])


def split_sub(text):
    parts = [p for p in re.split(r"(?<=[，。、；：？！])|(?<=——)", text) if p]
    chunks, cur = [], ""
    for p in parts:
        if cur and clean_len(cur + p) > 16:
            chunks.append(cur); cur = p
        else:
            cur += p
    if cur:
        chunks.append(cur)
    return chunks


def disp(s):
    s = s.strip()
    s = re.sub(r"[，。、；：——]+$", "", s)
    s = s.replace("——", "　").replace("，", "　").replace("、", "　").replace("；", "　")
    return s


MOODS = {  # 配樂情緒預設；script.json 每幕可寫 "mood": "平穩" 或直接給 dict 覆寫
    "片頭": dict(dens=0.35, lo=3, hi=9, sad=False, drum=0, drone=0.9),
    "平穩": dict(dens=0.85, lo=4, hi=11, sad=False, drum=0, drone=0.8),
    "哀傷": dict(dens=0.4, lo=2, hi=8, sad=True, drum=0, drone=0.9),
    "沉重": dict(dens=0.45, lo=1, hi=7, sad=True, drum=0, drone=1.2),
    "行進": dict(dens=1.05, lo=4, hi=12, sad=False, drum=0.35, drone=0.9),
    "高潮": dict(dens=1.25, lo=4, hi=12, sad=False, drum=1.0, drone=1.0),
    "莊嚴": dict(dens=0.95, lo=3, hi=11, sad=False, drum=1.2, drone=1.2),
    "歡欣": dict(dens=0.85, lo=5, hi=12, sad=False, drum=0, drone=0.8),
    "片尾": dict(dens=0.4, lo=3, hi=10, sad=True, drum=0, drone=0.7),
}
MOODS["哀傷稀疏"] = MOODS["哀傷"]; MOODS["高潮加低鼓"] = MOODS["高潮"]


def mood_of(sid):
    if sid == "title":
        return MOODS["片頭"]
    sc = next(s for s in script["scenes"] if s["id"] == sid)
    m = sc.get("mood") or ("片尾" if sid == ENDING_ID else "平穩")
    return dict(MOODS[m]) if isinstance(m, str) else {**MOODS["平穩"], **m}


def pluck(f, dur, amp, rng, sad=False):
    n = int(dur * SR)
    t = np.arange(n, dtype=f32) / SR
    freq = np.full(n, f, f32)
    if rng.random() < 0.3:  # 吟揉
        freq *= 1 + 0.007 * np.sin(2 * np.pi * 5.2 * t) * smooth(t, 0.25, 0.7)
    if rng.random() < 0.18:  # 滑音
        freq *= 2 ** ((-1.0 if sad else 1.0) * 2 / 12 * smooth(t, 0.35, 0.7))
    ph = 2 * np.pi * np.cumsum(freq) / SR
    y = np.zeros(n, f32)
    for k in range(1, 9):
        y += (1 / k ** 1.25) * np.exp(-t * (1.4 + 1.3 * k) * (0.7 if sad else 1.0)) * np.sin(k * ph + rng.random())
    y += 0.25 * np.exp(-t * 60) * np.sin(ph * 6.3)
    y *= np.minimum(1, t / 0.003)
    return y * amp


def drum(amp):
    n = int(1.0 * SR)
    t = np.arange(n, dtype=f32) / SR
    f = 42 + 38 * np.exp(-t * 18)
    ph = 2 * np.pi * np.cumsum(f) / SR
    y = np.sin(ph) * np.exp(-t * 4.5) + 0.3 * np.sin(2 * np.pi * 170 * t) * np.exp(-t * 45)
    return y * amp


def make_music(tl, total):
    rng = np.random.default_rng(2026)
    N = int(total * SR) + SR * 2
    L, Rc = np.zeros(N, f32), np.zeros(N, f32)
    base = 146.83  # D3
    scale = [0, 2, 4, 7, 9]
    notes = [base * 2 ** ((12 * (i // 5) + scale[i % 5] - 12) / 12) for i in range(20)]

    def add(sig, t0, pan):
        i = int(t0 * SR)
        if i >= N:
            return
        s = sig[:N - i]
        L[i:i + len(s)] += s * math.cos(pan * math.pi / 2)
        Rc[i:i + len(s)] += s * math.sin(pan * math.pi / 2)

    segs = tl["segments"]
    for si, sg in enumerate(segs):
        m = mood_of(sg["id"])
        t0, t1 = sg["start"], sg["start"] + sg["dur"]
        if sg["id"] == ENDING_ID:
            t1 = total - 3
        idx = (m["lo"] + m["hi"]) // 2
        t = t0 + 0.2
        step = 0.5
        while t < t1:
            beat = round((t - t0) / step)
            p = m["dens"] * (0.75 if beat % 2 == 0 else 0.35)
            if rng.random() < p:
                idx = int(np.clip(idx + rng.choice([-2, -1, -1, 1, 1, 2, 0]), m["lo"], m["hi"]))
                if m["sad"] and rng.random() < 0.3:
                    idx = int(np.clip(idx - 1, m["lo"], m["hi"]))
                amp = 0.16 * (0.7 + 0.5 * rng.random())
                add(pluck(notes[idx], 3.5, amp, rng, m["sad"]), t + rng.normal() * 0.012, 0.3 + 0.4 * rng.random())
                if beat % 8 == 0 and rng.random() < 0.5:
                    add(pluck(notes[max(0, idx - 5)], 3.5, amp * 0.6, rng, m["sad"]), t + 0.02, 0.5)
            t += step
        if m["drum"]:
            t = t0 + 0.5
            pat = [1, 0, 0, 0.6, 1, 0, 0.5, 0]
            k = 0
            while t < t1 - 0.5:
                v = pat[k % 8]
                ramp = smooth(t, t0, t0 + 3) * (smooth(t, t0 + sg["dur"] * 0.55, t1) if m["drum"] < 0.5 else 1)
                if v:
                    add(drum(0.5 * m["drum"] * v * ramp), t, 0.5)
                t += 0.5; k += 1
    # 低沉長音
    t = np.arange(N, dtype=f32) / SR
    lvl = np.zeros(N, f32)
    for sg in segs:
        m = mood_of(sg["id"])
        a, b = int(sg["start"] * SR), int((sg["start"] + sg["dur"]) * SR)
        lvl[a:b] = m["drone"]
    lvl = gaussian_filter(lvl[::441], 300)  # 平滑轉換
    lvl = np.interp(np.arange(N), np.arange(len(lvl)) * 441, lvl).astype(f32)
    d1 = 73.42
    drone = (np.sin(2 * np.pi * d1 * t) + 0.35 * np.sin(2 * np.pi * 2 * d1 * t) + 0.5 * np.sin(2 * np.pi * 1.5 * d1 * t + 1)
             + 0.15 * np.sin(2 * np.pi * 3 * d1 * t)) * (0.75 + 0.25 * np.sin(2 * np.pi * 0.07 * t))
    drone *= 0.045 * lvl * smooth(t, 0, 3)
    L += drone; Rc += drone * 0.97
    # 殘響
    ir_t = np.arange(int(2.4 * SR), dtype=f32) / SR
    rng2 = np.random.default_rng(5)
    for ch in (L, Rc):
        ir = gaussian_filter(rng2.normal(size=len(ir_t)).astype(f32), 2) * np.exp(-ir_t * 2.6)
        ir /= np.sqrt(np.sum(ir ** 2))
        wet = fftconvolve(ch, ir)[:N].astype(f32)
        ch += 0.35 * wet
    fade = smooth(t, 0, 1.5) * (1 - smooth(t, total - 3.5, total))
    return L * fade, Rc * fade


def do_audio():
    os.makedirs(WORK, exist_ok=True)
    segs = [{"id": "title", "start": 0.0, "dur": TITLE_DUR}]
    lines, subs = [], []
    T = TITLE_DUR
    voice_parts = []
    for sc in script["scenes"]:
        start = T
        cur = T + LEAD
        for i, text in enumerate(sc["lines"]):
            a, sr = read_wav(os.path.join(PROJ, "tts", f"{sc['id']}_{i}.wav"))
            a = compress_pauses(a, sr)
            rms = np.sqrt(np.mean(a ** 2))
            a = a * float(np.clip(0.09 / max(rms, 1e-4), 0.6, 2.0))
            a = np.tanh(a * 1.2) / 1.2  # 柔性限幅，避免削波刺耳
            a44 = resample_poly(a, 147, 80).astype(f32)
            dur = len(a44) / SR
            voice_parts.append((cur, a44))
            lines.append({"scene": sc["id"], "start": cur, "dur": dur, "text": text})
            chunks = split_sub(text)
            ps = pauses(a44, SR)
            tot = sum(clean_len(c) for c in chunks)
            bounds, acc = [0.0], 0
            for c in chunks[:-1]:
                acc += clean_len(c)
                target = dur * acc / tot
                cand = [p for p in ps if p > bounds[-1] + 0.4]
                best = min(cand, key=lambda p: abs(p - target)) if cand else None
                bounds.append(best if best is not None and abs(best - target) < 0.9 else target)
            bounds.append(dur)
            for k, c in enumerate(chunks):
                subs.append({"start": cur + bounds[k], "end": cur + bounds[k + 1] + (0.25 if k == len(chunks) - 1 else 0),
                             "text": disp(c)})
            cur += dur + GAP
        end = cur - GAP + TAIL
        info = {"id": sc["id"], "start": start, "dur": end - start}
        if sc["id"] == ENDING_ID:
            info["end_at"] = end - start - 0.3
            info["dur"] = end - start + END_HOLD
        segs.append(info)
        T = start + info["dur"]
    total = T
    for i in range(len(subs) - 1):  # 字幕不重疊
        subs[i]["end"] = min(subs[i]["end"], subs[i + 1]["start"] - 0.05)
    N = int(total * SR) + SR * 2
    voice = np.zeros(N, f32)
    for t0, a in voice_parts:
        i = int(t0 * SR); voice[i:i + len(a)] += a
    voice *= 0.89 / np.abs(voice).max()
    # 旁白出現時壓低配樂
    hop = SR // 100
    nh = N // hop
    env = np.sqrt(np.mean(voice[:nh * hop].reshape(nh, hop) ** 2, axis=1))
    act = gaussian_filter((env > 0.02).astype(f32), 15)
    act = np.clip(act * 1.6, 0, 1)
    duck = 1 - 0.62 * np.interp(np.arange(N), np.arange(nh) * hop + hop / 2, act).astype(f32)
    L, Rm = make_music({"segments": segs}, total)
    mus_peak = max(np.abs(L).max(), np.abs(Rm).max())
    L, Rm = L / mus_peak * 0.42 * duck, Rm / mus_peak * 0.42 * duck
    mix = np.stack([voice + L, voice + Rm], 1)
    mix *= 0.95 / np.abs(mix).max()
    n = int(total * SR)
    with wave.open(os.path.join(WORK, "mix.wav"), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((mix[:n] * 32767).astype(np.int16).tobytes())
    tl = {"segments": segs, "lines": lines, "subs": subs, "total": total}
    json.dump(tl, open(os.path.join(WORK, "timeline.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"總長 {total:.1f}s，旁白 {len(lines)} 句，字幕 {len(subs)} 段")
    for s in segs:
        print(f"  {s['id']:6s} {s['start']:7.2f}  {s['dur']:6.2f}s")


# ═════════════════════════ 輸出 ═════════════════════════
def load_tl():
    path = os.path.join(WORK, "timeline.json")
    if not os.path.exists(path):
        sys.exit("還沒有 work/timeline.json：請先執行 python build.py audio")
    return json.load(open(path, encoding="utf-8"))


def safe_still_times(tl, sg, fracs=(0.35, 0.8)):
    """截圖時間：避開墨暈轉場（場景交界前後各 TR/2 秒）。"""
    out = []
    for fr in fracs:
        T = sg["start"] + sg["dur"] * fr
        if sg["id"] == ENDING_ID and fr == fracs[-1]:
            T = sg["start"] + sg["dur"] - 2.5
        lo, hi = sg["start"] + TR / 2 + 0.3, sg["start"] + sg["dur"] - TR / 2 - 0.3
        out.append((fr, min(max(T, lo), max(lo, hi))))
    return out


def do_stills(which=None):
    tl = load_tl()
    rd = Renderer(tl)
    d = os.path.join(WORK, "stills")
    os.makedirs(d, exist_ok=True)
    for i, sg in enumerate(tl["segments"]):
        if which and sg["id"] not in which:
            continue
        for fr, T in safe_still_times(tl, sg):
            Image.fromarray(rd.frame(T)).save(os.path.join(d, f"{i:02d}_{sg['id']}_{int(fr*100)}.jpg"), quality=88)
            print("still", sg["id"], f"{T:.1f}s", flush=True)
    if not which and len(tl["segments"]) > 2:  # 一張轉場中間格，檢查墨暈溶接
        B = tl["segments"][min(3, len(tl["segments"]) - 1)]["start"]
        Image.fromarray(rd.frame(B)).save(os.path.join(d, "trans.jpg"), quality=88)
    if _missing_assets:
        print("⚠ 缺少圖檔（已用剪影代替）：", ", ".join(sorted(_missing_assets)))


def do_cover(T=None):
    """封面：預設取片頭印章蓋上後、轉場前的一格，輸出全解析度 PNG。"""
    tl = load_tl()
    T = float(T) if T is not None else min(4.2, tl["segments"][0]["dur"] - TR / 2 - 0.2)
    path = os.path.join(OUTDIR, "cover.png")
    os.makedirs(OUTDIR, exist_ok=True)
    Image.fromarray(Renderer(tl).frame(T)).save(path)
    print("封面", path, f"({T:.1f}s)")


def render_block(args):
    k, f0, f1 = args
    tl = load_tl()
    rd = Renderer(tl)
    path = os.path.join(WORK, f"part{k:02d}.mp4")
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "fast",
                          "-crf", "12", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    for f in range(f0, f1):
        p.stdin.write(rd.frame(f / FPS).tobytes())
        if (f - f0) % 240 == 0:
            print(f"  part{k:02d} {f - f0}/{f1 - f0}", flush=True)
    p.stdin.close(); p.wait()
    return path


def clean_parts():
    for f in glob.glob(os.path.join(WORK, "part*.mp4")):
        os.remove(f)


def do_video(draft=False):
    from multiprocessing import Pool
    tl = load_tl()
    clean_parts()  # 中途被打斷過也不會串到舊片段（lessons 17）
    nf = int(tl["total"] * FPS)
    nb = max(2, os.cpu_count() or 4)
    edges = np.linspace(0, nf, nb + 1).astype(int)
    jobs = [(k, edges[k], edges[k + 1]) for k in range(nb)]
    with Pool(nb) as pool:
        parts = pool.map(render_block, jobs)
    lst = os.path.join(WORK, "parts.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for p in parts:
            f.write(f"file '{p.replace(os.sep, '/')}'\n")
    inter = os.path.join(WORK, "video_hq.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", inter], check=True)
    clean_parts()
    if draft:
        encode_draft()
    else:
        encode_final(tl["total"])


def mix_norm():
    """mix.wav 先做兩階段 loudnorm（-16 LUFS／-1.5 dBTP），初版與確定版共用同一條音軌。"""
    src, dst = os.path.join(WORK, "mix.wav"), os.path.join(WORK, "mix_norm.wav")
    if os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
        return dst
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", src, "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    af = (f"loudnorm=I=-16:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
          f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-af", af, "-ar", str(SR), dst], check=True)
    return dst


def encode_draft():
    """初版：單次快速壓縮，不做兩階段位元率控制。"""
    os.makedirs(OUTDIR, exist_ok=True)
    inter = os.path.join(WORK, "video_hq.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", inter, "-i", mix_norm(), "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                    "-shortest", "-movflags", "+faststart", OUTFILE], check=True)
    print(f"初版輸出 {OUTFILE}  {os.path.getsize(OUTFILE)/1024/1024:.2f} MB")


def encode_final(total, target_mb=None):
    """確定版：依片長算位元率做兩階段壓縮；超過上限就自動降位元率重壓一次。"""
    os.makedirs(OUTDIR, exist_ok=True)
    target_mb = target_mb or TARGET_MB
    inter = os.path.join(WORK, "video_hq.mp4")
    mix = mix_norm()
    abr = 128
    vbr = int(min(4000, target_mb * 8 * 1024 / total - abr - 20))
    for attempt in range(2):
        common = ["-c:v", "libx264", "-preset", "slow", "-b:v", f"{vbr}k", "-maxrate", f"{int(vbr*1.6)}k",
                  "-bufsize", f"{vbr*3}k", "-pix_fmt", "yuv420p", "-tune", "animation"]
        passlog = os.path.join(WORK, "x264pass")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", inter] + common +
                       ["-pass", "1", "-passlogfile", passlog, "-an", "-f", "mp4", os.devnull], check=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", inter, "-i", mix] + common +
                       ["-pass", "2", "-passlogfile", passlog, "-c:a", "aac", "-b:a", f"{abr}k", "-shortest",
                        "-movflags", "+faststart", OUTFILE], check=True)
        mb = os.path.getsize(OUTFILE) / 1024 / 1024
        if mb <= target_mb / 0.96:
            break
        vbr = int(vbr * target_mb / mb * 0.97)
        print(f"  {mb:.2f} MB 超過上限，降到 {vbr} kbps 重壓")
    for f in glob.glob(passlog + "*"):
        os.remove(f)
    print(f"輸出 {OUTFILE}  {mb:.2f} MB（影像 {vbr} kbps）")


# ═════════════════════════ 自動檢查（lessons.md 的規則能自動化的部分） ═════════════════════════
V_BAD = "「」『』（）()《》〈〉—…-〇"


def do_check():
    """把 lessons.md 能自動化的規則跑一遍。回傳問題數。"""
    probs, notes = [], []
    # 7. 缺字：用字型 cmap 檢查所有會畫出來的字
    texts = [script["title"], script.get("subtitle", ""), script.get("seal_text", ""), *script.get("ending_lines", [])]
    texts += [sc.get("tag", "") for sc in script["scenes"]]
    for sc in script["scenes"]:
        texts += [disp(c) for l in sc["lines"] for c in split_sub(l)]
    try:
        from fontTools.ttLib import TTFont
        cmap = TTFont(FONT, fontNumber=FONT_INDEX).getBestCmap()
        miss = sorted({ch for t in texts for ch in t if ch.strip() and ord(ch) not in cmap and ch != "　"})
        if miss:
            probs.append(f"字型 {os.path.basename(FONT)} 缺字：{''.join(miss)}（〇 請改 ○）")
    except ImportError:
        notes.append("未安裝 fontTools，略過缺字檢查（pip install fonttools）")
    # 7. 直書避免括號、破折號
    for t in [sc.get("tag", "") for sc in script["scenes"]] + script.get("ending_lines", []):
        bad = [c for c in t if c in V_BAD]
        if bad:
            probs.append(f"直書「{t}」含不適合直排的符號：{''.join(bad)}")
    # 字幕長度
    for sc in script["scenes"]:
        for l in sc["lines"]:
            for c in split_sub(l):
                if clean_len(c) > 18:
                    probs.append(f"{sc['id']} 字幕太長（{clean_len(c)} 字，請加逗號斷句）：{c}")
    # 9. 印章不壓字：片頭印章位置 vs. 畫面邊界
    w1 = text_h(script["title"], 170, bold=2).shape[1]
    if W / 2 + w1 / 2 + 10 + 128 > W - 20:
        probs.append("片名太長，片頭印章會超出畫面；請縮短片名或改場景")
    # 缺圖
    mod = os.path.join(PROJ, script.get("scenes_module", "scenes") + ".py")
    if os.path.exists(mod):
        for name in sorted(set(re.findall(r'load_img\(\s*"([^"]+)"', open(mod, encoding="utf-8").read()))):
            if not os.path.exists(os.path.join(PROJ, "assets", name)):
                probs.append(f"缺少圖檔 assets/{name}（渲染時會用剪影代替）")
    # 1. 聲音：每句處理後的峰值、缺檔、混用模型
    tdir = os.path.join(PROJ, "tts")
    models = {}
    if os.path.exists(os.path.join(tdir, "models.json")):
        models = json.load(open(os.path.join(tdir, "models.json"), encoding="utf-8"))
    for sc in script["scenes"]:
        for i, _ in enumerate(sc["lines"]):
            k = f"{sc['id']}_{i}"
            path = os.path.join(tdir, k + ".wav")
            if not os.path.exists(path):
                probs.append(f"缺少旁白 tts/{k}.wav"); continue
            a, sr = read_wav(path)
            raw_pk = float(np.abs(a).max())
            pk = float(np.abs(compress_pauses(a, sr)).max())
            if pk > 0.95:
                probs.append(f"{k} 處理後仍有 {pk:.2f} 的峰值，可能是爆音，請重做這句或試聽")
            elif raw_pk > 0.95:
                notes.append(f"{k} 原始檔有 {raw_pk:.2f} 突波，已被 declick 清掉")
    used = sorted(set(models.values()))
    if len(used) > 1:
        by = {m: [k for k, v in models.items() if v == m] for m in used}
        notes.append("旁白混用多個模型（音色可能不一致）：" + "；".join(f"{m}：{', '.join(v)}" for m, v in by.items()))
    elif used:
        notes.append(f"旁白全部使用 {used[0]}")
    if any("placeholder" in m for m in used):
        probs.append("旁白含『佔位配音』（espeak），只能檢查時間軸，交付前必須改用正式 TTS")
    # 成品
    if os.path.exists(OUTFILE):
        mb = os.path.getsize(OUTFILE) / 1024 / 1024
        info = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                               "stream=width,height,r_frame_rate:format=duration", "-of", "json", OUTFILE],
                              capture_output=True, text=True).stdout
        j = json.loads(info or "{}")
        st = (j.get("streams") or [{}])[0]
        notes.append(f"成品 {st.get('width')}x{st.get('height')} {st.get('r_frame_rate')}fps，"
                     f"{float(j.get('format', {}).get('duration', 0)):.1f}s，{mb:.2f} MB")
        if mb > float(script.get("max_mb", 20)):
            probs.append(f"成品 {mb:.2f} MB 超過上限 {script.get('max_mb', 20)} MB（初版不控大小，確定版會控）")
    print(f"字型：{FONT} (index {FONT_INDEX})")
    for n in notes:
        print("  ·", n)
    for p in probs:
        print("  ✗", p)
    print("✓ 全部通過" if not probs else f"共 {len(probs)} 個問題")
    print("提醒：AI 聽不到聲音，爆音、語氣、字幕對時仍需人工試聽。")
    return len(probs)
