"""範例場景：「白沙屯媽祖・粉紅超跑的由來」（2026-10）。
換主題時複製成 scenes.py 改寫；SCENES 裡沒列到的幕會自動用 engine 的通用場景。
需要的圖：assets/mazu_main.png、assets/mazu_statue.png（缺圖時用剪影代替）。
"""
from engine import *  # noqa: F401,F403  共用元件：mountain、waves、InkText、make_seal、Scene…


class Title(Scene):
    fog = ((640, 170, 0.75),)

    def build(self):
        sp = 6
        we = self.wext(sp)
        self.plane(mountain(ridge(we, 640, 200, 420, 1, [(self.mid(sp) + 1500, 160, 160)]), 0.22,
                            mist=(560, 760), seed=1), sp)
        self.fogpass()
        self.drops = []
        for i, (x, y, r, d, t0) in enumerate([(200, 190, 130, 0.3, 0.1), (330, 930, 90, 0.3, 0.35),
                                               (1080, 130, 55, 0.38, 0.6)]):
            a, F = blob(r, 50 + i)
            self.drops.append((a * d, F, x - a.shape[1] / 2, y - a.shape[0] / 2, t0))
        self.t1 = InkText(text_h(script["title"], 170, bold=2), 5, 0.88)
        self.t2 = InkText(text_h(script["subtitle"], 80, bold=1), 6, 0.86)
        self.seal = make_seal("天上聖母", 128, 9)
        self.mazu = load_img("mazu_main.png", 1000)
        self.mF = radial_field(*self.mazu[1].shape, self.mazu[1].shape[1] / 2, self.mazu[1].shape[0] * 0.9, 61, 0.4)
        self.fx(self.draw)

    def draw(self, t, A, R):
        p = ease((t - 0.9) / 2.6)
        if p > 0:
            put_img(A, R, self.mazu, 1250, 50, reveal(self.mF, p, 0.15))
        for a, F, x, y, t0 in self.drops:
            p = ease((t - t0) / 1.6)
            if p > 0:
                put_ink(A, R, a * reveal(F, p, 0.15), x, y)
        h1, w1 = self.t1.shape
        x1, y1 = 600 - w1 / 2, 300
        a = self.t1.alpha((t - 0.5) / 1.8)
        if a is not None:
            put_ink(A, R, a, x1, y1)
        h2, w2 = self.t2.shape
        a = self.t2.alpha((t - 1.7) / 1.5)
        if a is not None:
            put_ink(A, R, a, 600 - w2 / 2, y1 + h1 + 10)
        k = smooth(t, 3.0, 3.15)
        if k > 0:
            put(R, self.seal, x1 + w1 + 10, y1 + 70, float(k))


class S1(Scene):  # 海濱小村
    fog = ((610, 80, 0.75), (430, 110, 0.45))

    def build(self):
        a, b, c = 5, 9, 14
        self.plane(mountain(ridge(self.wext(a), 520, 170, 380, 11, [(self.mid(a) + 400, 120, 150),
                                                                     (self.mid(a) + 1250, 90, 200)]),
                            0.22, mist=(470, 640), seed=11), a)
        wb = self.wext(b)
        self.plane(mountain(ridge(wb, 700, 110, 300, 12), 0.45, mist=(660, 780), seed=12), b)
        self.fogpass()
        self.plane(houses(wb, np.arange(200, wb - 100, 150) + np.random.default_rng(3).normal(0, 40, len(range(200, wb - 100, 150))),
                          775, 13), b)
        self.plane(waves(self.wext(c), 790, 1080, 14, 6, 0.5, 14), c)
        self.fx(self.draw_birds)

    def draw_birds(self, t, A, R):
        pen = Pen(W, 400, S=1)
        for i in range(4):
            x = 1500 - t * (22 + 4 * i) - i * 70
            y = 180 + i * 28 + 6 * math.sin(t * 1.3 + i)
            wv = 6 * math.sin(t * 7 + i * 1.7)
            pen.line([(x - 12, y - wv), (x, y), (x + 12, y - wv)], 170, 2)
        put_ink(A, R, gaussian_filter(np.asarray(pen.im, f32) / 255, 0.7), 0, 0)


class S2(Scene):  # 湄洲神女
    fog = ((630, 50, 0.6),)

    def build(self):
        self.plane(mountain(ridge(self.wext(4), 610, 60, 200, 21, [(self.mid(4) + 1400, 50, 260)]),
                            0.16, mist=(580, 650), seed=21), 4)
        self.plane(waves(self.wext(16), 640, 1080, 18, 9, 0.55, 22), 16)
        self.fogpass()
        x = np.arange(W + 8, dtype=f32)
        r = 470 + 50 * fbm1d(W + 8, 200, 4, 23) + 0.08 * x
        r = r + np.maximum(x - 690, 0) ** 1.6
        self.cliff = mountain(r.astype(f32), 0.5, fall=200, shun=0.45, seed=24)
        yy = np.arange(H, dtype=f32)[:, None]
        occ = smooth(yy - r[None, :W].astype(f32), 0, 3)
        self.fx(lambda t, A, R: (A.__imul__(1 - occ), R.__imul__(1 - occ)))
        self.plane(self.cliff, 0)
        self.wom, self.hand = woman(240)
        self.wx = 430
        self.wy = r[self.wx + 60] - 240 + 6
        self.boat = np.ascontiguousarray(boat(110)[:, ::-1])
        self.g1, self.g2 = glow(60), glow(14)
        self.fx(self.draw)

    def draw(self, t, A, R):
        bw = self.boat
        put_ink(A, R, bw, 1260 + t * 4 - bw.shape[1] / 2, 680 + 4 * math.sin(t * 1.4) - bw.shape[0] * 0.8, 0.8)
        put_ink(A, R, self.wom, self.wx, self.wy)
        # 衣帶飄動
        pen = Pen(260, 240, S=1)
        pts = [(10 + 20 * k, 90 + 14 * math.sin(t * 2.2 - k * 0.8) + k * 3) for k in range(12)]
        pen.line(pts, 160, 3)
        put_ink(A, R, gaussian_filter(np.asarray(pen.im, f32) / 255, 1.0), self.wx + 105, self.wy)
        hx, hy = self.wx + self.hand[0], self.wy + self.hand[1] + 26
        fl = 0.85 + 0.15 * math.sin(t * 9) * math.sin(t * 3.7)
        put(R, self.g1, hx - 60, hy - 60, 0.35 * fl)
        put(R, self.g2, hx - 14, hy - 14, 0.95)


class S3(Scene):  # 黑水溝
    def build(self):
        sp = 8
        we = self.wext(sp)
        yy = np.arange(H, dtype=f32)[:, None]
        cloud = fbm2d(H, we, 260, 5, 31)
        sky = (0.5 * (1 - smooth(yy, 80, 560)) * (0.55 + 0.6 * cloud)).astype(f32)
        self.plane(np.clip(sky, 0, 1), sp)
        self.plane(waves(self.wext(22), 520, 780, 10, 14, 0.55, 32, storm=True), 22)
        bi = boat(320)
        st = load_img("mazu_statue.png", 74)
        clear, ink, red = bi.copy(), bi.copy(), np.zeros_like(bi)
        sh, sw = st[1].shape
        x0, y0 = int(0.24 * 320 - sw / 2), int(0.6 * bi.shape[0] - sh)
        sl = (slice(y0, y0 + sh), slice(max(0, x0), x0 + sw))
        ss = (slice(0, sh), slice(max(0, -x0), sw))
        clear[sl] = 1 - (1 - clear[sl]) * (1 - st[0][ss])
        ink[sl] = ink[sl] * (1 - st[0][ss]) + st[1][ss]
        red[sl] = st[2][ss]
        # 神像中心（翻轉後、相對船圖中心）
        self.st_c = (bi.shape[1] - (x0 + sw / 2) - bi.shape[1] / 2, y0 + sh / 2 - bi.shape[0] / 2)
        self.boat = [np.ascontiguousarray((c[:, ::-1] * 255).astype(np.uint8)) for c in (clear, ink, red)]  # 船頭朝右（行進方向）
        self.g = glow(40)
        self.gc = glow(6)
        self.fx(self.draw)
        self.plane(waves(self.wext(36), 760, 1100, 8, 40, 0.75, 33, storm=True), 36)

    def draw(self, t, A, R):
        ang = 5 * math.sin(t * 0.9 + 0.5)
        rot = [np.asarray(Image.fromarray(c).rotate(ang, Image.BICUBIC, expand=True), f32) / 255 for c in self.boat]
        b = rot[1]
        x = 960 - b.shape[1] / 2 + 20 * math.sin(t * 0.3)
        y = 720 - b.shape[0] * 0.75 + 16 * math.sin(t * 1.1)
        put_img(A, R, rot, x, y)
        # 香火紅點：疊在神像中間
        dx, dy = self.st_c
        ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        bx = x + b.shape[1] / 2 + dx * ca + dy * sa
        by = y + b.shape[0] / 2 - dx * sa + dy * ca
        fl = 0.8 + 0.2 * math.sin(t * 8)
        put(R, self.g, bx - 40, by - 40, 0.5 * fl)
        put(R, self.gc, bx - 6, by - 6, 0.9 * fl)


class S4(Scene):  # 拱天宮
    fog = ((715, 60, 0.5),)

    def build(self):
        self.plane(waves(self.wext(8), 560, 690, 6, 3, 0.3, 41), 8)
        self.plane(mountain(ridge(self.wext(6), 720, 50, 500, 42), 0.3, fall=120, shun=0.15, seed=42, mist=(760, 900)), 6)
        we = self.wext(7)
        m = self.mid(7)
        xs = [m + v for v in (-80, 60, 210, 330, 1560, 1690, 1830, 1990)]
        self.plane(trees(we, xs, 760, 43), 7)
        self.fogpass()
        self.tink, self.tred = temple(460)
        self.F = radial_field(*self.tink.shape, self.tink.shape[1] / 2, self.tink.shape[0], 44)
        self.plane(mountain(ridge(self.wext(11), 930, 70, 600, 45), 0.32, fall=150, shun=0.15, seed=45), 11)
        self.layers.insert(-1, ("fx", self.draw))

    def draw(self, t, A, R):
        p = ease((t - 0.8) / 2.8)
        if p <= 0:
            return
        rv = reveal(self.F, p, 0.12)
        h, w = self.tink.shape
        x, y = W / 2 - w / 2, 750 - h
        put_ink(A, R, self.tink * rv, x, y)
        put(R, self.tred * rv, x, y)


def make_path(pts, n=600):
    f = catmull_keys([(i / (len(pts) - 1), x, y) for i, (x, y) in enumerate(pts)])
    P = np.array([f(u) for u in np.linspace(0, 1, n)])
    seg = np.hypot(*np.diff(P, axis=0).T)
    s = np.concatenate([[0], np.cumsum(seg)]); s /= s[-1]
    return lambda u: np.array([np.interp(u, s, P[:, 0]), np.interp(u, s, P[:, 1])])


class Crowd:
    def __init__(self, seed):
        self.sizes = list(range(7, 52, 3))
        self.spr = {(s, v): person(s, seed + s * 7 + v) for s in self.sizes for v in range(3)}

    def draw(self, A, R, x, y, size, v, k=1.0):
        s = min(self.sizes, key=lambda q: abs(q - size))
        a = self.spr[(s, v % 3)]
        put_ink(A, R, a, x - a.shape[1] / 2, y - a.shape[0], k)


class S5(Scene):  # 徒步南下
    fog = ((560, 90, 0.7), (330, 80, 0.35))

    def build(self):
        self.sun = disc(78)
        self.fx(self.draw_sun)
        self.plane(mountain(ridge(self.wext(3), 470, 200, 400, 51, [(self.mid(3) + 600, 140, 180)]),
                            0.24, mist=(430, 610), seed=51), 3)
        self.plane(mountain(ridge(W + 8, 660, 170, 330, 52), 0.5, mist=(620, 800), seed=52), 0)
        self.fogpass()
        self.path = make_path([(250, 1120), (720, 930), (1330, 880), (1180, 720), (850, 640), (1080, 560)])
        pen = Pen(W, H)
        for u in np.linspace(0, 1, 500):
            x, y = self.path(u)
            wd = 150 * (1 - u) ** 1.3 + 10
            pen.ell(x, y, wd, wd * 0.18, 255 * 0.12)
        for side in (-1, 1):
            pts = []
            for u in np.linspace(0, 1, 200):
                x, y = self.path(u)
                wd = 150 * (1 - u) ** 1.3 + 10
                pts.append((x + side * wd * 0.9, y))
            pen.line(pts, 255 * 0.35, 1.6)
        self.plane(inkify(pen.arr(1.5), 53, 0.3), 0)
        self.crowd = Crowd(500)
        pw = 130
        self.pal_ink, self.pal_red = palanquin(pw)
        self.pal_cache = {}
        rng = np.random.default_rng(54)
        self.followers = [(0.012 * (i + 1) + rng.random() * 0.01, rng.normal() * 0.45, i) for i in range(80)]
        self.fx(self.draw)

    def draw_sun(self, t, A, R):
        y = 300 - 70 * t / self.dur
        put(R, self.sun, 1480 - self.sun.shape[1] / 2, y - self.sun.shape[0] / 2, 0.88)

    def scale(self, u):
        return (1 - u) ** 1.25

    def pal(self, size, A, R, x, y, bob):
        size = max(16, int(size / 4) * 4)
        if size not in self.pal_cache:
            self.pal_cache[size] = palanquin(size)
        ink, red = self.pal_cache[size]
        put_ink(A, R, ink, x - size / 2, y - ink.shape[0] + bob)
        put(R, red, x - size / 2, y - ink.shape[0] + bob)
        incense(R, x, y - ink.shape[0] + bob, size, ink.shape[0], self.t)

    def draw(self, t, A, R):
        self.t = t
        uh = 0.2 + 0.55 * t / self.dur
        items = [(uh, None)] + [(uh - du, (lat, i)) for du, lat, i in self.followers]
        for u, f in sorted(items, key=lambda z: -z[0]):
            if not (0.0 < u < 0.97):
                continue
            x, y = self.path(u)
            sc = self.scale(u)
            wd = 150 * (1 - u) ** 1.3 + 10
            if f is None:
                self.pal(130 * sc + 14, A, R, x, y, 2 * math.sin(t * 8))
            else:
                lat, i = f
                self.crowd.draw(A, R, x + lat * wd, y + 3 * math.sin(t * 6 + i), 52 * sc + 6, i)


class S6(Scene):  # 無路之路（神轎指引）
    fog = ((540, 120, 0.85), (860, 70, 0.35))

    def build(self):
        self.plane(mountain(ridge(self.wext(4), 520, 150, 360, 61), 0.22, mist=(470, 630), seed=61), 4)
        self.fogpass()
        self.plane(waves(self.wext(12), 640, 770, 7, 4, 0.42, 62), 12)
        self.key = catmull_keys([(0, -120, 980), (0.16, 640, 950), (0.28, 1150, 905), (0.38, 1060, 870),
                                 (0.5, 720, 840), (0.6, 760, 790), (0.74, 960, 715), (0.86, 1160, 650),
                                 (1.0, 1320, 610)])
        self.crowd = Crowd(600)
        self.pal_cache = {}
        rng = np.random.default_rng(63)
        self.followers = [(0.6 + 0.32 * i + rng.random() * 0.2, rng.normal() * 40, rng.normal() * 12, i)
                          for i in range(36)]
        self.ring = {}
        self.fx(self.draw)

    def scale(self, y):
        return float(np.interp(y, [600, 980], [0.42, 1.0]))

    def in_river(self, y):
        return 640 < y < 775

    def ripple(self, A, R, x, y, sc, ph):
        rx = int(30 * sc * (0.5 + ph)) + 4
        key = rx
        if key not in self.ring:
            pen = Pen(rx * 2 + 8, rx + 8)
            pen.ell(rx + 4, rx / 2 + 4, rx, rx * 0.3, 200)
            pen.ell(rx + 4, rx / 2 + 4, rx - 2.5, rx * 0.3 - 2, 0)
            self.ring[key] = pen.arr(0.6)
        a = self.ring[key]
        put_ink(A, R, a, x - a.shape[1] / 2, y - a.shape[0] / 2, 0.6 * (1 - ph))

    def draw(self, t, A, R):
        T = self.dur
        items = []
        for d, dx, dy, i in self.followers:
            u = (t - d) / T
            if u < 0:
                continue
            x, y = self.key(u)
            sc = self.scale(y)
            items.append((y + dy * sc, x + dx * sc, sc, i))
        x, y = self.key(t / T)
        items.append((y, x, self.scale(y), None))
        for y, x, sc, i in sorted(items, key=lambda z: z[0]):
            if self.in_river(y):
                ph = ((t * 1.2 + (i or 0) * 0.37) % 1.0)
                self.ripple(A, R, x, y, sc, ph)
            if i is None:
                size = max(16, int((170 * sc) / 4) * 4)
                if size not in self.pal_cache:
                    self.pal_cache[size] = palanquin(size)
                ink, red = self.pal_cache[size]
                bob = 3 * math.sin(t * 10)
                put_ink(A, R, ink, x - size / 2, y - ink.shape[0] + bob)
                put(R, red, x - size / 2, y - ink.shape[0] + bob)
                incense(R, x, y - ink.shape[0] + bob, size, ink.shape[0], t)
            else:
                self.crowd.draw(A, R, x, y + 3 * math.sin(t * 7 + i), 58 * sc, i,
                                0.75 if self.in_river(y) else 1.0)


class S7(Scene):  # 刈火（夜）
    def build(self):
        yy, xx = np.mgrid[0:H, 0:W].astype(f32)
        vig = ((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2
        night = 0.5 + 0.18 * vig + 0.08 * (fbm2d(H, W, 300, 4, 71) - 0.5)
        self.plane(np.clip(night, 0, 0.85).astype(f32), 0)
        tw = 2400
        ti, _ = temple(tw, 0.95)
        yo = int(-0.42 * ti.shape[0] + 260)
        rp = np.zeros((H, W + 8), f32)
        x0 = (W - tw) // 2
        crop = ti[max(0, -yo):int(0.43 * ti.shape[0]), max(0, -x0):max(0, -x0) + W]
        rp[max(0, yo):max(0, yo) + crop.shape[0], :crop.shape[1]] = crop
        pen = Pen(W + 8, H)
        for cx in (230, 1690):
            pen.rect(cx - 28, 200, cx + 28, H, 235)
        rp = 1 - (1 - rp) * (1 - inkify(pen.arr(1.0), 72, 0.2))
        self.plane(rp, 0)
        self.bur = burner(360)
        self.lightg = glow(520)
        self.g = glow(160)
        self.fire_n = fbm2d(1400, 300, 40, 4, 73)
        rng = np.random.default_rng(74)
        self.sparks = [(rng.random() * 6, rng.normal() * 40, 40 + rng.random() * 70, rng.random() * 6.28) for _ in range(45)]
        self.dot = glow(5)
        self.carrier = person(130, 75, hat=True)
        self.pot = glow(26)
        self.fx(self.draw)

    def draw(self, t, A, R):
        cx, cy = 960, 690
        fl = 0.85 + 0.1 * math.sin(t * 11) + 0.05 * math.sin(t * 23)
        g = self.lightg
        ya, xa = int(cy - g.shape[0] / 2), int(cx - g.shape[1] / 2)
        y0, y1, x0, x1 = max(0, ya), min(H, ya + g.shape[0]), max(0, xa), min(W, xa + g.shape[1])
        A[y0:y1, x0:x1] *= 1 - 0.6 * fl * g[y0 - ya:y1 - ya, x0 - xa:x1 - xa]
        b = self.bur
        put_ink(A, R, b, cx - b.shape[1] / 2, 940 - b.shape[0])
        # 火焰
        fw, fh = 300, 380
        off = int((t * 260) % 1000)
        n = self.fire_n[off:off + fh, :fw]
        yy, xx = np.mgrid[0:fh, 0:fw].astype(f32)
        v = yy / fh
        wdt = 0.08 + 0.28 * (v ** 0.7)
        sway = 0.06 * math.sin(t * 3) * (1 - v)
        d = np.abs((xx / fw - 0.5 - sway)) / wdt
        flame = smooth(1.0 - d - 0.9 * (n - 0.5) - (1 - v) * 0.55, 0, 0.3) * smooth(v, 0.0, 0.5)
        put(R, flame.astype(f32), cx - fw / 2, 940 - b.shape[0] + 30 - fh, 0.92)
        put(R, self.g, cx - 160, cy - 160 - 60, 0.32 * fl)
        for t0, dx, sp, ph in self.sparks:
            age = (t + t0) % 3.0
            x = cx + dx + 25 * math.sin(age * 2 + ph)
            y = 600 - age * sp * 1.6
            put(R, self.dot, x - 5, y - 5, max(0, 0.9 * (1 - age / 3.0)))
        # 專人護送火爐
        u = (t - self.dur * 0.5) / (self.dur * 0.5)
        if u > 0:
            k = smooth(u, 0, 0.12)
            px = 1110 + 520 * u
            py = 1010 - 40 * u
            c = self.carrier
            put_ink(A, R, c, px - c.shape[1] / 2, py - c.shape[0] + 3 * math.sin(t * 7), k)
            put(R, self.pot, px + 18 - 26, py - 92 - 26, 0.8 * k * fl)


class S8(Scene):  # 回鑾
    fog = ((610, 45, 0.5),)

    def build(self):
        self.sun = disc(95)
        self.fx(self.draw_sun)
        self.plane(waves(self.wext(6), 520, 660, 6, 3, 0.32, 81), 6)
        self.fogpass()
        pen = Pen(W, H)
        for side in (-1, 1):
            pen.line([(960 + side * 40, 650), (960 + side * 560, H + 20)], 255 * 0.3, 1.6)
        self.plane(inkify(pen.arr(1.2), 82, 0.3), 0)
        xs = [150, 300, 430, 560, 1300, 1430, 1580, 1720]
        self.plane(houses(W + 8, xs, 660, 83), 0)
        self.tink, self.tred = temple(260)
        self.crowd = Crowd(800)
        rng = np.random.default_rng(84)
        self.spect = []
        for side in (-1, 1):
            for k in range(40):
                v = (k + rng.random() * 0.6) / 40
                y = 660 + (H + 20 - 660) * v ** 1.25
                x = 960 + side * (40 + 520 * (y - 650) / (H - 630) + 30 + rng.random() * 60)
                self.spect.append((y, x, k + (side > 0) * 100))
        self.pal_cache = {}
        self.fx(self.draw)

    def draw_sun(self, t, A, R):
        y = 520 - 110 * ease(t / self.dur)
        put(R, self.sun, 1500 - self.sun.shape[1] / 2, y - self.sun.shape[0] / 2, 0.85)

    def draw(self, t, A, R):
        h, w = self.tink.shape
        put_ink(A, R, self.tink, 960 - w / 2, 662 - h)
        put(R, self.tred, 960 - w / 2, 662 - h)
        u = t / self.dur
        py = 1060 - 360 * ease(u * 0.95)
        items = [(y, x, i) for y, x, i in self.spect] + [(py, 960, None)]
        for y, x, i in sorted(items, key=lambda z: z[0]):
            sc = float(np.interp(y, [650, H], [0.28, 1.0]))
            if i is None:
                size = max(16, int((160 * sc) / 4) * 4)
                if size not in self.pal_cache:
                    self.pal_cache[size] = palanquin(size)
                ink, red = self.pal_cache[size]
                put_ink(A, R, ink, x - size / 2, y - ink.shape[0] + 2 * math.sin(t * 9))
                put(R, red, x - size / 2, y - ink.shape[0] + 2 * math.sin(t * 9))
                incense(R, x, y - ink.shape[0] + 2 * math.sin(t * 9), size, ink.shape[0], t)
            else:
                self.crowd.draw(A, R, x, y + 2 * math.sin(t * 3 + i), 60 * sc, i)


class S9(Scene):  # 片尾
    fog = ((640, 110, 0.7), (420, 80, 0.35))

    def build(self):
        self.plane(mountain(ridge(self.wext(3), 580, 230, 420, 91, [(self.mid(3) + 1100, 170, 170),
                                                                     (self.mid(3) + 1500, 120, 140)]),
                            0.2, mist=(520, 720), seed=91), 3)
        self.fogpass()
        self.build_plum()
        e = self.info.get("end_at", self.dur - END_HOLD)
        self.end_at = e
        self.c1 = InkText(text_v("天上聖母　林默娘", 92, bold=2), 92, 0.88)
        self.c2 = InkText(text_v("生於北宋建隆元年　西元九六○年", 44), 93, 0.85)
        self.c3 = InkText(text_v("卒於北宋雍熙四年　西元九八七年", 44), 94, 0.85)
        self.seal = make_seal("天上聖母", 120, 95)
        self.mazu = load_img("mazu_main.png", 780)
        self.mF = radial_field(*self.mazu[1].shape, self.mazu[1].shape[1] / 2, self.mazu[1].shape[0] * 0.9, 98, 0.4)
        self.fx(self.draw)

    def build_plum(self):
        rng = np.random.default_rng(96)
        Wp, Hp = 1000, 900
        ink = Pen(Wp, Hp)
        order = Image.new("L", (Wp * 2, Hp * 2), 255)
        od = ImageDraw.Draw(order)
        self.blooms = []

        def branch(x, y, ang, length, width, depth, t0):
            steps = int(length / 14) + 1
            t = t0
            for s in range(steps):
                ang += rng.normal() * 0.18
                nx, ny = x + 14 * math.cos(ang), y + 14 * math.sin(ang)
                wv = width * (1 - 0.6 * s / steps)
                ink.line([(x, y), (nx, ny)], 255 * (0.65 + 0.3 * rng.random()), wv)
                t += 14 / 1400
                od.line([(x * 2, y * 2), (nx * 2, ny * 2)], fill=int(min(254, t * 255)), width=int(wv * 2 + 10))
                if depth > 0 and rng.random() < 0.09 and s > 2:
                    branch(nx, ny, ang + rng.choice([-1, 1]) * (0.5 + rng.random() * 0.5),
                           length * 0.5, wv * 0.6, depth - 1, t)
                if depth < 2 and rng.random() < 0.12:
                    self.blooms.append((nx + rng.normal() * 6, ny + rng.normal() * 6, 9 + rng.random() * 8, t + 0.08))
                x, y = nx, ny
            self.blooms.append((x, y, 12 + rng.random() * 6, t + 0.05))

        branch(-20, 820, -0.55, 760, 24, 3, 0.0)
        branch(-20, 700, -0.2, 420, 14, 2, 0.12)
        a = ink.arr(0.8)
        self.plum = inkify(a, 97, 0.35, 0.3)
        o = np.asarray(order.resize((Wp, Hp), Image.NEAREST), f32) / 255
        self.order = grey_erosion(o, size=(5, 5))
        self.bspr = {}
        self.px, self.py = 0, H - Hp - 40

    def draw(self, t, A, R):
        q = ease((t - 1.0) / 3.0)
        if q > 0:
            put_img(A, R, self.mazu, 770, 90, reveal(self.mF, q, 0.15) * 0.92)
        p = (t - 0.6) / 5.0
        if p > 0:
            rv = np.clip((p - self.order) / 0.03 + 1, 0, 1) * (self.order < 0.999)
            put_ink(A, R, self.plum * rv, self.px, self.py)
        for x, y, r, tb in self.blooms:
            q = smooth(p - tb, 0, 0.12)
            if q <= 0:
                continue
            rr = max(3, int(r * q))
            if rr not in self.bspr:
                self.bspr[rr] = blossom(rr)
            red, dots = self.bspr[rr]
            put(R, red, self.px + x - red.shape[1] / 2, self.py + y - red.shape[0] / 2, 0.85)
            put_ink(A, R, dots, self.px + x - red.shape[1] / 2, self.py + y - red.shape[0] / 2, 0.8 * q)
        e = self.end_at
        x = 1600
        for txt, dx, dy, t0 in ((self.c1, 0, 140, 0.0), (self.c2, -135, 230, 1.0), (self.c3, -215, 230, 1.6)):
            a = txt.alpha((t - e - t0) / 1.6)
            if a is not None:
                put_ink(A, R, a, x + dx, dy)
        k = smooth(t - e, 3.2, 3.35)
        if k > 0:
            put(R, self.seal, 1245, 880, float(k))
        # 最後淡出成宣紙
        fo = smooth(t, self.dur - 1.6, self.dur - 0.1)
        if fo > 0:
            A *= 1 - fo; R *= 1 - fo


SCENES = {"title": Title, "s1": S1, "s2": S2, "s3": S3, "s4": S4, "s5": S5, "s6": S6, "s7": S7, "s8": S8, "s9": S9}
