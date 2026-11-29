"""水墨歷史短片 — 指令入口（ink_history_video skill v2）。在專案資料夾（有 script.json）執行：

  python build.py check            自動檢查：缺字、直書符號、字幕長度、缺圖、旁白爆音、混用模型、成品規格
  python build.py audio            旁白處理、排時間軸、合成配樂與混音（含 loudnorm）
  python build.py stills [幕id…]   每幕輸出檢查用截圖（自動避開轉場）
  python build.py cover [秒]       輸出封面 PNG（預設片頭印章蓋上後那一格）
  python build.py draft            初版 MP4：單次快速壓縮
  python build.py video            確定版 MP4：兩階段壓縮，控制在 max_mb 內（超過自動重壓）
  python build.py encode           只重做確定版壓縮（畫面已渲染過）

場景：專案裡有 scenes.py 就用它的 SCENES；沒寫的幕自動用通用場景（script.json 的 "preset"）。
"""
import sys

if __name__ == "__main__":
    import engine as E
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if cmd == "check":
        sys.exit(1 if E.do_check() else 0)
    elif cmd == "audio":
        E.do_audio()
    elif cmd == "stills":
        E.do_stills(args or None)
    elif cmd == "cover":
        E.do_cover(args[0] if args else None)
    elif cmd == "draft":
        E.do_video(draft=True)
    elif cmd == "video":
        E.do_video()
    elif cmd == "encode":
        E.encode_final(E.load_tl()["total"])
    else:
        print(__doc__)
