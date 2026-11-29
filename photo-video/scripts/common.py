"""照片影片技能的共用工具：讀照片（含 EXIF 轉正、HEIC）、找中文字型、拍攝時間。"""
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime

from PIL import Image, ImageOps

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff"}

# 依序嘗試的繁中字型（Mac → Windows → Linux）
FONT_CANDIDATES = [
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "C:/Windows/Fonts/msjh.ttc",
    "C:/Windows/Fonts/msjhbd.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
]


def find_font(preferred=None):
    if preferred and os.path.exists(preferred):
        return preferred
    for f in FONT_CANDIDATES:
        if os.path.exists(f):
            return f
    try:
        out = subprocess.run(["fc-list", ":lang=zh-tw", "file"], capture_output=True, text=True).stdout
        for line in out.splitlines():
            path = line.split(":")[0].strip()
            if path:
                return path
    except FileNotFoundError:
        pass
    sys.exit("找不到中文字型。請在 storyboard 的 style.font 指定字型檔路徑。")


def list_photos(folder):
    files = []
    for name in os.listdir(folder):
        if name.startswith("."):
            continue
        if os.path.splitext(name)[1].lower() in PHOTO_EXT:
            files.append(os.path.join(folder, name))
    return files


def _open_heic(path):
    try:
        import pillow_heif  # type: ignore

        pillow_heif.register_heif_opener()
        return Image.open(path)
    except ImportError:
        pass
    if shutil.which("sips"):  # Mac 內建
        tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False).name
        subprocess.run(["sips", "-s", "format", "jpeg", path, "--out", tmp], capture_output=True, check=True)
        return Image.open(tmp)
    sys.exit(f"無法讀取 HEIC：{path}\n請先執行：pip install pillow-heif")


def open_photo(path):
    """開啟照片並依 EXIF 轉正，回傳 RGB。"""
    ext = os.path.splitext(path)[1].lower()
    im = _open_heic(path) if ext in (".heic", ".heif") else Image.open(path)
    im = ImageOps.exif_transpose(im)
    if im.mode != "RGB":
        bg = Image.new("RGB", im.size, (0, 0, 0))
        im = im.convert("RGBA")
        bg.paste(im, mask=im.split()[-1])
        im = bg
    return im


def taken_time(path):
    """拍攝時間（EXIF），沒有就用檔案修改時間。"""
    try:
        ext = os.path.splitext(path)[1].lower()
        im = _open_heic(path) if ext in (".heic", ".heif") else Image.open(path)
        exif = im.getexif()
        val = exif.get_ifd(0x8769).get(36867) or exif.get(306)
        if val:
            return datetime.strptime(str(val).strip()[:19], "%Y:%m:%d %H:%M:%S")
    except Exception:
        pass
    return datetime.fromtimestamp(os.path.getmtime(path))
