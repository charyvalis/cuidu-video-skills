"""照片 → 3～5 分鐘影片（片頭、章節卡、緩慢推拉鏡頭、交叉淡化、字幕、片尾、配樂）。

三個步驟：
  1) 規劃：自動依拍攝時間排序、按日期分章，產生分鏡檔（之後由 Claude 補字幕、調順序）
     python3 make_video.py plan 照片資料夾 storyboard.json --minutes 4 --title "校外教學" [--aspect 16:9|9:16]
  2) 檢查：每個場景抽一格排成總覽圖，先看構圖、字幕位置
     python3 make_video.py stills storyboard.json stills.jpg
  3) 輸出：先出小尺寸預覽，確認後出正式版
     python3 make_video.py render storyboard.json 預覽.mp4 --preview
     python3 make_video.py render storyboard.json 成品.mp4
"""
import argparse
import json
import math
import os
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import find_font, list_photos, open_photo, taken_time  # noqa: E402

DEFAULT_STYLE = {
    "photo_seconds": 6.0,  # 每張照片秒數（plan 會自動算）
    "transition": 1.0,  # 交叉淡化秒數
    "kenburns": 0.10,  # 推拉幅度（0 = 不動）
    "caption_size": 1.0,  # 字幕大小倍數
    "caption_position": "bottom",  # bottom | top
    "caption_box": True,  # 字幕底下的半透明漸層
    "title_seconds": 5.0,
    "chapter_seconds": 3.5,
    "quote_seconds": 4.5,
    "end_seconds": 5.0,
    "paper_color": [246, 241, 230],  # 章節卡底色（沒有照片時）
    "text_color": [255, 255, 255],
    "font": None,
    "fps": 25,
}


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


# ---------------------------------------------------------------- 文字
def wrap(text, font, max_w, draw):
    """自動換行，並讓各行長度平均（避免最後一行只剩一兩個字）。"""
    lines = _wrap(text, font, max_w, draw)
    if len(lines) > 1 and "\n" not in str(text):
        even = draw.textlength(str(text), font=font) / len(lines) + font.size * 1.2
        alt = _wrap(text, font, min(max_w, even), draw)
        if len(alt) == len(lines):
            return alt
    return lines


def _wrap(text, font, max_w, draw):
    lines = []
    for para in str(text).split("\n"):
        cur = ""
        for ch in para:
            if draw.textlength(cur + ch, font=font) > max_w and cur:
                # 避免標點落在行首
                if ch in "，。、！？；：」』）,.!?" and len(cur) > 1:
                    lines.append(cur[:-1])
                    cur = cur[-1] + ch
                else:
                    lines.append(cur)
                    cur = ch
            else:
                cur += ch
        lines.append(cur)
    return lines


def draw_text_block(layer, text, font, center_x, top_y, max_w, fill, line_gap=1.35, shadow=True, anchor_bottom=False):
    d = ImageDraw.Draw(layer)
    lines = wrap(text, font, max_w, d)
    lh = font.size * line_gap
    total = lh * len(lines)
    y = top_y - total if anchor_bottom else top_y
    for ln in lines:
        w = d.textlength(ln, font=font)
        x = center_x - w / 2
        if shadow:
            sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
            ImageDraw.Draw(sh).text((x, y + font.size * 0.06), ln, font=font, fill=(0, 0, 0, 170))
            sh = sh.filter(ImageFilter.GaussianBlur(max(2, font.size // 12)))
            layer.alpha_composite(sh)
        d.text((x, y), ln, font=font, fill=tuple(fill) + (255,))
        y += lh
    return total


# ---------------------------------------------------------------- 底圖
def cover(im, w, h):
    s = max(w / im.width, h / im.height)
    r = im.resize((max(w, round(im.width * s)), max(h, round(im.height * s))), Image.LANCZOS)
    x, y = (r.width - w) // 2, (r.height - h) // 2
    return r.crop((x, y, x + w, y + h))


def contain_on_blur(im, w, h):
    """照片完整放進畫面，空白處用同一張照片的模糊放大版填滿。"""
    ratio_img, ratio_out = im.width / im.height, w / h
    if abs(math.log(ratio_img / ratio_out)) < 0.15:
        return cover(im, w, h)
    bg = cover(im, w // 4, h // 4).filter(ImageFilter.GaussianBlur(10)).resize((w, h), Image.BILINEAR)
    bg = Image.blend(bg, Image.new("RGB", (w, h), (0, 0, 0)), 0.35)
    s = min(w / im.width, h / im.height) * 0.96
    fg = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ox, oy = (w - fg.width) // 2, (h - fg.height) // 2
    ImageDraw.Draw(sh).rectangle((ox, oy + 8, ox + fg.width, oy + fg.height + 8), fill=(0, 0, 0, 140))
    sh = sh.filter(ImageFilter.GaussianBlur(18))
    bg = bg.convert("RGBA")
    bg.alpha_composite(sh)
    bg = bg.convert("RGB")
    bg.paste(fg, (ox, oy))
    return bg


def blur_regions(im, boxes):
    """把指定區域打馬賽克（學號、名牌等個資）。boxes：[[x0, y0, x1, y1], ...]，0～1 的比例座標。"""
    for b in boxes:
        x0, y0, x1, y1 = (round(b[0] * im.width), round(b[1] * im.height), round(b[2] * im.width), round(b[3] * im.height))
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        region = im.crop((x0, y0, x1, y1))
        small = region.resize((max(1, (x1 - x0) // 14), max(1, (y1 - y0) // 14)), Image.BILINEAR)
        region = small.resize(region.size, Image.NEAREST).filter(ImageFilter.GaussianBlur(3))
        im.paste(region, (x0, y0))
    return im


# ---------------------------------------------------------------- 場景
class Scene:
    def __init__(self, spec, ctx, index):
        self.spec, self.ctx, self.index = spec, ctx, index
        st = ctx["style"]
        kind = spec["type"]
        default = {"photo": st["photo_seconds"], "title": st["title_seconds"], "chapter": st["chapter_seconds"], "quote": st["quote_seconds"], "end": st["end_seconds"]}[kind]
        self.dur = float(spec.get("seconds", default))
        self.kind = kind
        self.transition = spec.get("transition", "fade")  # 進場轉場

    # 子類別實作
    def frame(self, t):
        raise NotImplementedError


class PhotoScene(Scene):
    MOTIONS = ["in", "right", "out", "left", "in", "up", "out", "down"]

    def __init__(self, spec, ctx, index):
        super().__init__(spec, ctx, index)
        W, H, st = ctx["W"], ctx["H"], ctx["style"]
        self.W, self.H = W, H
        self.Z = 1 + float(spec.get("kenburns", st["kenburns"]))
        cw, ch = round(W * self.Z), round(H * self.Z)
        path = os.path.join(ctx["base"], spec["file"])
        self.canvas = contain_on_blur(blur_regions(open_photo(path), spec.get("blur", [])), cw, ch)
        self.motion = spec.get("motion") or self.MOTIONS[index % len(self.MOTIONS)]
        self.focus = spec.get("focus", [0.5, 0.5])
        self.caption = make_caption_layer(spec.get("caption", ""), ctx)

    def crop_box(self, t):
        p = smooth(t / self.dur) if self.dur > 0 else 0
        cw, ch = self.canvas.size
        Z, m = self.Z, self.motion
        if m == "none" or Z <= 1.0001:
            z, fx, fy = 1.0, 0.5, 0.5
        elif m in ("in", "out"):
            z = 1 + (Z - 1) * (p if m == "in" else 1 - p)
            fx, fy = self.focus
        else:
            z = Z ** 0.7
            fx, fy = 0.5, 0.5
            if m == "right":
                fx = 0.15 + 0.7 * p
            elif m == "left":
                fx = 0.85 - 0.7 * p
            elif m == "down":
                fy = 0.15 + 0.7 * p
            elif m == "up":
                fy = 0.85 - 0.7 * p
        w, h = cw / z, ch / z
        x = (cw - w) * fx
        y = (ch - h) * fy
        return (x, y, x + w, y + h)

    def frame(self, t):
        img = self.canvas.resize((self.W, self.H), Image.BILINEAR, box=self.crop_box(t))
        arr = np.asarray(img, dtype=np.uint8).copy()
        if self.caption is not None:
            T = self.ctx["style"]["transition"]
            a = smooth((t - T * 0.6) / 0.6) * smooth((self.dur - T * 0.6 - t) / 0.5)
            apply_layer(arr, self.caption, a)
        return arr


class CardScene(Scene):
    """片頭、章節卡、片尾：模糊照片或紙色底 + 大字。"""

    def __init__(self, spec, ctx, index, bg_photo=None):
        super().__init__(spec, ctx, index)
        W, H, st = ctx["W"], ctx["H"], ctx["style"]
        self.W, self.H = W, H
        if bg_photo:
            bg = cover(open_photo(os.path.join(ctx["base"], bg_photo)), W // 3, H // 3)
            bg = bg.filter(ImageFilter.GaussianBlur(6)).resize((round(W * 1.06), round(H * 1.06)), Image.BILINEAR)
            bg = Image.blend(bg, Image.new("RGB", bg.size, (0, 0, 0)), 0.45)
            fg_color = st["text_color"]
        else:
            bg = Image.new("RGB", (round(W * 1.06), round(H * 1.06)), tuple(st["paper_color"]))
            fg_color = [60, 50, 40]
        self.bg = bg
        unit = min(W, H)
        font_path = ctx["font"]
        big = {"title": 0.13, "chapter": 0.095, "quote": 0.085, "end": 0.085}[self.kind]
        self.text_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        main = spec.get("text", "")
        sub = spec.get("sub", "")
        f1 = ImageFont.truetype(font_path, round(unit * big))
        f2 = ImageFont.truetype(font_path, round(unit * 0.048))
        maxw = W * 0.82
        d = ImageDraw.Draw(self.text_layer)
        h1 = len(wrap(main, f1, maxw, d)) * f1.size * 1.35
        h2 = (len(wrap(sub, f2, maxw, d)) * f2.size * 1.4 + unit * 0.04) if sub else 0
        y = (H - h1 - h2) / 2
        draw_text_block(self.text_layer, main, f1, W / 2, y, maxw, fg_color, shadow=bool(bg_photo))
        if sub:
            line_y = y + h1 + unit * 0.012
            d.line((W / 2 - unit * 0.06, line_y, W / 2 + unit * 0.06, line_y), fill=tuple(fg_color) + (200,), width=max(2, unit // 400))
            draw_text_block(self.text_layer, sub, f2, W / 2, y + h1 + unit * 0.04, maxw, fg_color, line_gap=1.4, shadow=bool(bg_photo))
        self.layer = layer_arrays(self.text_layer)

    def frame(self, t):
        p = smooth(t / self.dur)
        bw, bh = self.bg.size
        z = 1.06 - 0.06 * p
        w, h = bw / z, bh / z
        x, y = (bw - w) / 2, (bh - h) / 2
        img = self.bg.resize((self.W, self.H), Image.BILINEAR, box=(x, y, x + w, y + h))
        arr = np.asarray(img, dtype=np.uint8).copy()
        a = smooth((t - 0.2) / 0.8)
        if self.kind != "end":
            a *= smooth((self.dur - t) / 0.6)
        apply_layer(arr, self.layer, a)
        return arr


# ---------------------------------------------------------------- 圖層合成
def layer_arrays(rgba_img):
    arr = np.asarray(rgba_img, dtype=np.float32)
    alpha = arr[..., 3:4] / 255.0
    ys = np.where(alpha[..., 0].max(axis=1) > 0)[0]
    if len(ys) == 0:
        return None
    y0, y1 = int(ys[0]), int(ys[-1]) + 1
    return (y0, y1, arr[y0:y1, :, :3] * alpha[y0:y1], alpha[y0:y1])


def apply_layer(arr, layer, a):
    if layer is None or a <= 0.001:
        return
    y0, y1, prem, alpha = layer
    region = arr[y0:y1].astype(np.float32)
    region = region * (1 - alpha * a) + prem * a
    arr[y0:y1] = region.clip(0, 255).astype(np.uint8)


def make_caption_layer(text, ctx):
    if not text:
        return None
    W, H, st = ctx["W"], ctx["H"], ctx["style"]
    vertical = H > W
    unit = min(W, H)
    font = ImageFont.truetype(ctx["font"], round(unit * (0.066 if vertical else 0.060) * st["caption_size"]))
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    maxw = W * (0.86 if vertical else 0.80)
    d = ImageDraw.Draw(layer)
    n = len(wrap(text, font, maxw, d))
    block = n * font.size * 1.35
    top = st["caption_position"] == "top"
    if vertical:  # Reels/限動：避開上方帳號列與下方按鈕
        y = H * (0.14 if top else 0.70)
    else:
        y = H * 0.07 if top else H * 0.92 - block
    if st["caption_box"]:
        grad = Image.new("L", (1, 256))
        for i in range(256):
            grad.putpixel((0, i), int(170 * (i / 255) ** 1.6))
        band_h = int(block + unit * 0.22)
        g = grad.resize((W, band_h))
        band = Image.new("RGBA", (W, band_h), (0, 0, 0, 255))
        if top:
            g = g.transpose(Image.FLIP_TOP_BOTTOM)
            by = max(0, int(y - unit * 0.06))
        else:
            by = int(min(H - band_h, y + block + unit * 0.08 - band_h))
            if not vertical:
                by = H - band_h
        band.putalpha(g)
        layer.alpha_composite(band, (0, by))
    draw_text_block(layer, text, font, W / 2, y, maxw, st["text_color"])
    return layer_arrays(layer)


# ---------------------------------------------------------------- 時間軸
def build(story, base, preview=False):
    style = dict(DEFAULT_STYLE)
    style.update(story.get("style", {}))
    aspect = story.get("aspect", "16:9")
    if aspect == "9:16":
        W, H = (540, 960) if preview else (1080, 1920)
    elif aspect == "1:1":
        W, H = (720, 720) if preview else (1080, 1080)
    else:
        W, H = (960, 540) if preview else (1920, 1080)
    if preview:
        style["fps"] = min(style["fps"], 15)
    ctx = {"W": W, "H": H, "style": style, "base": base, "font": find_font(style.get("font"))}
    specs = story["scenes"]
    photos = [s["file"] for s in specs if s["type"] == "photo"]
    scenes = []
    for i, s in enumerate(specs):
        if s["type"] == "photo":
            scenes.append(PhotoScene(s, ctx, i))
        else:
            bg = s.get("background")
            if bg is None and s["type"] != "end":
                nxt = next((x["file"] for x in specs[i + 1 :] if x["type"] == "photo"), None)
                bg = nxt
            if bg is None and s["type"] == "end" and photos:
                bg = photos[-1]
            if bg == "paper":
                bg = None
            scenes.append(CardScene(s, ctx, i, bg))
    T = style["transition"]
    starts, t = [], 0.0
    for sc in scenes:
        starts.append(t)
        t += sc.dur - T
    total = t + T
    return ctx, scenes, starts, total


def frame_at(scenes, starts, T, t):
    """t 秒時的畫面：最多兩個場景交疊，後一個淡入。"""
    active = [(i, t - s) for i, s in enumerate(starts) if s <= t < s + scenes[i].dur]
    if not active:
        i = len(scenes) - 1
        return scenes[i].frame(scenes[i].dur - 1e-3)
    if len(active) == 1:
        i, lt = active[0]
        return scenes[i].frame(lt)
    (i, lt1), (j, lt2) = active[-2], active[-1]
    a = smooth(lt2 / T)
    return transition(scenes[j].transition, scenes[i].frame(lt1), scenes[j].frame(lt2), a)


TRANSITIONS = ["fade", "white", "black", "push_left", "push_up", "wipe", "zoom"]


def _zoom(arr, z):
    h, w = arr.shape[:2]
    cw, ch = w / z, h / z
    x, y = (w - cw) / 2, (h - ch) / 2
    return np.asarray(Image.fromarray(arr).resize((w, h), Image.BILINEAR, box=(x, y, x + cw, y + ch)))


def transition(kind, A, B, a):
    """溫和的轉場：fade 交叉淡化｜white／black 經過白／黑｜push_left／push_up 推移｜wipe 柔邊擦拭｜zoom 放大淡入。"""
    h, w = A.shape[:2]
    if kind in ("white", "black"):
        c = 255.0 if kind == "white" else 0.0
        if a < 0.5:
            k = a * 2
            return (A.astype(np.float32) * (1 - k) + c * k).astype(np.uint8)
        k = (a - 0.5) * 2
        return (c * (1 - k) + B.astype(np.float32) * k).astype(np.uint8)
    if kind == "push_left":
        off = int(round(w * a))
        out = np.empty_like(A)
        out[:, : w - off] = A[:, off:]
        out[:, w - off :] = B[:, :off]
        return out
    if kind == "push_up":
        off = int(round(h * a))
        out = np.empty_like(A)
        out[: h - off] = A[off:]
        out[h - off :] = B[:off]
        return out
    if kind == "wipe":
        e = 0.18
        x = np.linspace(0, 1, w, dtype=np.float32)[None, :, None]
        m = np.clip((a * (1 + e) - x) / e, 0, 1)
        return (A.astype(np.float32) * (1 - m) + B.astype(np.float32) * m).astype(np.uint8)
    if kind == "zoom":
        A = _zoom(A, 1 + 0.08 * a)
        B = _zoom(B, 1.12 - 0.12 * a)
    return (A.astype(np.float32) * (1 - a) + B.astype(np.float32) * a).astype(np.uint8)


# ---------------------------------------------------------------- 指令
def cmd_plan(a):
    files = sorted(list_photos(a.photos), key=lambda p: (taken_time(p), os.path.basename(p)))
    if not files:
        sys.exit("資料夾裡沒有照片")
    style = dict(DEFAULT_STYLE)
    T = style["transition"]
    days = []
    for f in files:
        d = taken_time(f).date()
        if not days or days[-1][0] != d:
            days.append((d, []))
        days[-1][1].append(f)
    use_chapters = len(days) > 1 and not a.no_chapters
    n_cards = 2 + (len(days) if use_chapters else 0)
    fixed = style["title_seconds"] + style["end_seconds"] + (len(days) * style["chapter_seconds"] if use_chapters else 0)
    target = a.minutes * 60
    n_scenes = len(files) + n_cards
    per = (target - fixed + T * (n_scenes - 1)) / len(files)
    per_c = round(min(9.0, max(3.0, per)), 1)
    scenes = [{"type": "title", "text": a.title or "（片名）", "sub": a.sub or ""}]
    for d, group in days:
        if use_chapters:
            scenes.append({"type": "chapter", "text": f"{d.month}月{d.day}日", "sub": ""})
        for f in group:
            scenes.append({"type": "photo", "file": os.path.relpath(f, a.base or os.path.dirname(os.path.abspath(a.out))), "caption": ""})
    scenes.append({"type": "end", "text": "謝謝觀看", "sub": ""})
    story = {
        "title": a.title or "",
        "aspect": a.aspect,
        "music": None,
        "music_mood": "warm",
        "music_volume": 0.85,
        "style": {"photo_seconds": per_c, "transition": T},
        "scenes": scenes,
    }
    with open(a.out, "w", encoding="utf-8") as fp:
        json.dump(story, fp, ensure_ascii=False, indent=1)
    total = fixed + per_c * len(files) - T * (n_scenes - 1)
    print(f"{len(files)} 張照片、{len(days)} 天 → 每張 {per_c} 秒，預估 {total / 60:.1f} 分鐘 → {a.out}")
    if per > 9:
        need = math.ceil((target - fixed + T * (n_scenes - 1)) / 9)
        print(f"⚠ 照片偏少：要到 {a.minutes} 分鐘建議至少 {need} 張，或改短片長。")
    if per < 3:
        keep = int((target - fixed) / (3 - T))
        print(f"⚠ 照片偏多：建議挑出約 {keep} 張最好的（刪模糊、重複），否則每張太快。")


def load_story(path):
    with open(path, encoding="utf-8") as fp:
        story = json.load(fp)
    base = os.path.dirname(os.path.abspath(path))
    return story, base


def cmd_stills(a):
    story, base = load_story(a.storyboard)
    ctx, scenes, starts, total = build(story, base, preview=True)
    thumbs = []
    for sc in scenes:
        t = sc.dur * (0.55 if sc.kind == "photo" else 0.7)
        thumbs.append(Image.fromarray(sc.frame(t)))
    W, H = ctx["W"], ctx["H"]
    s = 320 / max(W, H)
    tw, th = round(W * s), round(H * s)
    cols = 5 if W > H else 8
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tw + 10) + 10, rows * (th + 34) + 10), (30, 30, 30))
    font = ImageFont.truetype(ctx["font"], 18)
    d = ImageDraw.Draw(sheet)
    for k, im in enumerate(thumbs):
        x, y = 10 + (k % cols) * (tw + 10), 10 + (k // cols) * (th + 34)
        sheet.paste(im.resize((tw, th)), (x, y))
        d.text((x, y + th + 4), f"{k + 1}. {starts[k]:.0f}s {scenes[k].kind}", font=font, fill=(220, 220, 220))
    sheet.save(a.out, quality=85)
    print(f"{len(scenes)} 個場景，總長 {total / 60:.1f} 分鐘（{total:.0f} 秒）→ {a.out}")


def cmd_render(a):
    story, base = load_story(a.storyboard)
    ctx, scenes, starts, total = build(story, base, preview=a.preview)
    W, H, fps, T = ctx["W"], ctx["H"], ctx["style"]["fps"], ctx["style"]["transition"]
    tmpdir = tempfile.mkdtemp()
    music = story.get("music")
    if isinstance(music, list):
        music = music[0] if music else None
    if music:
        music = music if os.path.isabs(music) else os.path.join(base, music)
        audio_in = ["-stream_loop", "-1", "-i", music]
    else:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import make_music

        music = os.path.join(tmpdir, "music.wav")
        make_music.save(music, total + 0.5, story.get("music_mood", "warm"))
        audio_in = ["-i", music]
    vol = float(story.get("music_volume", 0.85))
    af = f"volume={vol},afade=t=in:d=1.5,afade=t=out:st={max(0, total - 3.5):.2f}:d=3.5"
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
        *audio_in,
        "-map", "0:v", "-map", "1:a", "-af", af, "-t", f"{total:.2f}",
        "-c:v", "libx264", "-preset", "veryfast" if a.preview else "medium", "-crf", "26" if a.preview else "19",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", a.out,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = int(total * fps)
    for f in range(n):
        proc.stdin.write(frame_at(scenes, starts, T, f / fps).tobytes())
        if f % (fps * 15) == 0:
            print(f"  {f / fps:5.0f}s / {total:.0f}s", flush=True)
    proc.stdin.close()
    if proc.wait() != 0:
        sys.exit("ffmpeg 輸出失敗")
    print(f"完成：{a.out}（{W}x{H}，{total / 60:.1f} 分鐘）")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("photos")
    p.add_argument("out")
    p.add_argument("--minutes", type=float, default=4)
    p.add_argument("--title", default="")
    p.add_argument("--sub", default="")
    p.add_argument("--aspect", default="16:9", choices=["16:9", "9:16", "1:1"])
    p.add_argument("--no-chapters", action="store_true")
    p.add_argument("--base", help="照片路徑要相對於哪個資料夾（預設 = 分鏡檔所在資料夾）")
    s = sub.add_parser("stills")
    s.add_argument("storyboard")
    s.add_argument("out")
    r = sub.add_parser("render")
    r.add_argument("storyboard")
    r.add_argument("out")
    r.add_argument("--preview", action="store_true")
    a = ap.parse_args()
    {"plan": cmd_plan, "stills": cmd_stills, "render": cmd_render}[a.cmd](a)


if __name__ == "__main__":
    main()
