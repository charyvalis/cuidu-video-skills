"""把一資料夾的照片排成編號縮圖總覽（讓 Claude 看照片挑選、排順序、寫字幕），
並標出可能模糊、太暗、和前一張幾乎重複的照片。

用法：
  python3 contact_sheet.py 照片資料夾 輸出資料夾 [--per-sheet 30]
輸出：
  sheet_01.jpg, sheet_02.jpg ...  縮圖總覽（每張標編號與檔名）
  photos.json                     每張照片的資訊（編號、檔名、拍攝時間、直橫、模糊分數、重複）
"""
import argparse
import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from common import find_font, list_photos, open_photo, taken_time


def blur_score(gray):
    """拉普拉斯變異數：越低越模糊。"""
    g = gray.astype(np.float32)
    lap = g[1:-1, 2:] + g[1:-1, :-2] + g[2:, 1:-1] + g[:-2, 1:-1] - 4 * g[1:-1, 1:-1]
    return float(lap.var())


def dhash(im, size=8):
    g = np.asarray(im.convert("L").resize((size + 1, size), Image.BILINEAR), dtype=np.int16)
    return (g[:, 1:] > g[:, :-1]).flatten()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("photos")
    ap.add_argument("out")
    ap.add_argument("--per-sheet", type=int, default=30)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    files = sorted(list_photos(a.photos), key=lambda p: (taken_time(p), os.path.basename(p)))
    if not files:
        raise SystemExit("資料夾裡沒有照片")
    font = ImageFont.truetype(find_font(), 22)
    info, thumbs, prev_hash = [], [], None
    for i, path in enumerate(files, 1):
        im = open_photo(path)
        small = im.copy()
        small.thumbnail((640, 640))
        gray = np.asarray(small.convert("L"))
        h = dhash(small)
        dup = bool(prev_hash is not None and int((h != prev_hash).sum()) <= 6)
        prev_hash = h
        rec = {
            "no": i,
            "file": os.path.basename(path),
            "taken": taken_time(path).strftime("%Y-%m-%d %H:%M"),
            "orientation": "直" if im.height > im.width * 1.05 else ("橫" if im.width > im.height * 1.05 else "方"),
            "size": [im.width, im.height],
            "blur": round(blur_score(gray), 1),
            "brightness": round(float(gray.mean()), 1),
            "dup_of_prev": dup,
        }
        flags = []
        if rec["blur"] < 60:
            flags.append("模糊?")
        if rec["brightness"] < 45:
            flags.append("太暗?")
        if dup:
            flags.append("重複?")
        rec["flags"] = flags
        info.append(rec)
        t = im.copy()
        t.thumbnail((300, 300))
        thumbs.append((rec, t))

    cols, cell_w, cell_h = 6, 320, 360
    for s in range(0, len(thumbs), a.per_sheet):
        chunk = thumbs[s : s + a.per_sheet]
        rows = (len(chunk) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (245, 242, 235))
        d = ImageDraw.Draw(sheet)
        for k, (rec, t) in enumerate(chunk):
            x, y = (k % cols) * cell_w, (k // cols) * cell_h
            sheet.paste(t, (x + (cell_w - t.width) // 2, y + 10 + (300 - t.height) // 2))
            label = f"#{rec['no']} {rec['file'][:16]}"
            d.text((x + 10, y + 312), label, font=font, fill=(40, 40, 40))
            if rec["flags"]:
                d.text((x + 10, y + 336), " ".join(rec["flags"]), font=font, fill=(200, 40, 40))
        sheet.save(os.path.join(a.out, f"sheet_{s // a.per_sheet + 1:02d}.jpg"), quality=85)

    with open(os.path.join(a.out, "photos.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    flagged = [r for r in info if r["flags"]]
    print(f"共 {len(info)} 張，縮圖總覽 {(len(thumbs) - 1) // a.per_sheet + 1} 張 → {a.out}")
    for r in flagged:
        print(f"  #{r['no']} {r['file']}：{'、'.join(r['flags'])}")


if __name__ == "__main__":
    main()
