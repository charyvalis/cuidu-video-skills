"""逐句生成旁白（Gemini TTS）。金鑰從環境變數 GEMINI_API_KEY 讀取，絕不寫進檔案。

  python tts.py                 生成所有還沒有的句子
  python tts.py s3_1 s6_4       只重做指定句子
  python tts.py --list          列出這把金鑰能用的 TTS 模型
  python tts.py --edge          免金鑰：微軟 Edge 免費台灣腔聲音（需 pip install edge-tts；要能連外網）
  python tts.py --voxcpm        免金鑰：老師自己的克隆聲音（VoxCPM2，在已安裝 voxcpm 的 Mac 上執行）
  python tts.py --placeholder   沒有金鑰時用 espeak-ng 產生「佔位配音」，只用來排時間軸、試畫面
                                （check 會擋下，交付前一定要換成正式 TTS）

每句用了哪個模型記在 tts/models.json，交付時據此回報（免費額度用完會換模型，音色可能不同）。
script.json 可設定："voice"（預設 Charon）、"tts_models"（模型優先順序）、"style"（語氣說明）、
"edge_voice"（預設 zh-TW-YunJheNeural 男聲；女聲 zh-TW-HsiaoChenNeural）、"edge_rate"（預設 -8%）、
"voxcpm_ref"（克隆聲音參考檔，預設 ~/speaker.wav）。
"""
import json, os, subprocess, sys, time, wave
import numpy as np

PROJ = next(d for d in (os.environ.get("INK_PROJECT"), os.getcwd(), os.path.dirname(os.path.abspath(__file__)))
            if d and os.path.exists(os.path.join(d, "script.json")))
OUT = os.path.join(PROJ, "tts")
SR = 24000
script = json.load(open(os.path.join(PROJ, "script.json"), encoding="utf-8"))
MODELS = script.get("tts_models") or ["gemini-3.8-flash-tts", "gemini-3.1-flash-tts-preview",
                                       "gemini-2.5-flash-preview-tts"]
VOICE = script.get("voice", "Charon")
PUNCT = "，。、；：「」『』——？！…　 "
os.makedirs(OUT, exist_ok=True)
MODEL_LOG = os.path.join(OUT, "models.json")
used = json.load(open(MODEL_LOG, encoding="utf-8")) if os.path.exists(MODEL_LOG) else {}


def n_chars(text):
    return len([c for c in text if c not in PUNCT])


def gemini_client():
    from google import genai
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("請用環境變數傳入金鑰：GEMINI_API_KEY='…' python tts.py（或先用 --placeholder 試做）")
    return genai.Client(api_key=os.environ["GEMINI_API_KEY"])


def synth_gemini(client, text, exhausted):
    from google.genai import types
    prompt = f"請用以下語氣朗讀：[{script['style']}]\n只念出這段文字，不要念出語氣說明：\n{text}"
    n = n_chars(text)
    for model in MODELS:
        if model in exhausted:
            continue
        for attempt in range(3):
            try:
                r = client.models.generate_content(
                    model=model, contents=prompt,
                    config=types.GenerateContentConfig(
                        response_modalities=["AUDIO"],
                        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE)))))
                a = np.frombuffer(r.candidates[0].content.parts[0].inline_data.data, dtype=np.int16)
                dur = len(a) / SR
                if not (0.12 * n < dur < 0.55 * n + 1.5):  # 念了語氣說明或亂念時長度會異常
                    print(f"  長度異常 {dur:.1f}s/{n}字，重試", flush=True)
                    continue
                return a, model
            except Exception as e:
                msg = str(e)
                print(f"  {model} 失敗：{msg[:160]}", flush=True)
                if "429" in msg or "RESOURCE_EXHAUSTED" in msg or "quota" in msg.lower():
                    exhausted.add(model)  # 今日額度用完：直接換下一個模型，不再空等
                    break
                if "404" in msg or "not found" in msg.lower():
                    exhausted.add(model)
                    break
                time.sleep(4 + attempt * 4)
    raise RuntimeError("TTS 全部失敗：" + text)


def synth_placeholder(text):
    """espeak-ng 佔位配音：音色很機械，但長度接近真人，足夠排時間軸與檢查畫面。"""
    tmp = os.path.join(OUT, "_tmp.wav")
    subprocess.run(["espeak-ng", "-v", "cmn", "-s", "190", "-p", "35", "-w", tmp, text], check=True)
    with wave.open(tmp) as w:
        sr, a = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
    os.remove(tmp)
    from scipy.signal import resample_poly
    from math import gcd
    g = gcd(SR, sr)
    a = resample_poly(a, SR // g, sr // g)
    # 拉到接近一般說書人語速（約 0.24 秒／字）
    target = max(len(a) / SR, 0.24 * n_chars(text))
    if target > len(a) / SR * 1.02:
        a = np.interp(np.linspace(0, len(a) - 1, int(target * SR)), np.arange(len(a)), a)
    a = a / max(1.0, float(np.abs(a).max())) * 0.6 * 32767  # espeak 輸出偏滿格，壓到 -4.4 dBFS
    return a.astype(np.int16), "placeholder-espeak"


def _to_int16(a, sr):
    """任意取樣率的 float 音訊 → 24 kHz int16。"""
    from scipy.signal import resample_poly
    from math import gcd
    a = np.asarray(a, np.float32)
    if sr != SR:
        g = gcd(SR, int(sr))
        a = resample_poly(a, SR // g, int(sr) // g)
    a = a / max(1.0, float(np.abs(a).max()) / 0.95)
    return (a * 32767).astype(np.int16)


def synth_edge(text):
    """微軟 Edge 線上 TTS：免金鑰、台灣腔，聲音固定不能指定語氣。"""
    import asyncio, edge_tts
    voice = script.get("edge_voice", "zh-TW-YunJheNeural")
    tmp = os.path.join(OUT, "_tmp.mp3")
    for attempt in range(3):
        try:
            asyncio.run(edge_tts.Communicate(text, voice, rate=script.get("edge_rate", "-8%")).save(tmp))
            break
        except Exception as e:
            print(f"  edge 失敗：{str(e)[:120]}", flush=True)
            time.sleep(3 + attempt * 3)
    else:
        raise RuntimeError("Edge TTS 失敗（是否能連外網？）：" + text)
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", tmp, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    os.remove(tmp)
    return np.frombuffer(raw, np.int16).copy(), "edge-" + voice


_vox = None


def synth_voxcpm(text):
    """VoxCPM2 克隆聲音：用 voxcpm_ref 參考檔模仿老師的聲音。第一次會下載模型（約 5GB）。"""
    global _vox
    from voxcpm import VoxCPM
    if _vox is None:
        _vox = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False)
    ref = os.path.expanduser(script.get("voxcpm_ref", "~/speaker.wav"))
    if not os.path.exists(ref):
        sys.exit(f"找不到聲音參考檔 {ref}：請在 script.json 設定 \"voxcpm_ref\"")
    wav = _vox.generate(text=text, reference_wav_path=ref)
    return _to_int16(wav, _vox.tts_model.sample_rate), "voxcpm2-clone"


def main():
    args = sys.argv[1:]
    if "--list" in args:
        for m in gemini_client().models.list():
            if "tts" in m.name:
                print(m.name.replace("models/", ""))
        return
    placeholder = "--placeholder" in args
    engine = "placeholder" if placeholder else "edge" if "--edge" in args else "voxcpm" if "--voxcpm" in args else "gemini"
    only = [a for a in args if not a.startswith("--")]
    client = gemini_client() if engine == "gemini" else None
    exhausted = set()
    for sc in script["scenes"]:
        for i, line in enumerate(sc["lines"]):
            key = f"{sc['id']}_{i}"
            path = os.path.join(OUT, key + ".wav")
            if os.path.exists(path) and key not in only and not (placeholder is False and "placeholder" in used.get(key, "")):
                continue
            if only and key not in only:
                continue
            print(key, line, flush=True)
            a, model = {"placeholder": lambda: synth_placeholder(line), "edge": lambda: synth_edge(line),
                        "voxcpm": lambda: synth_voxcpm(line),
                        "gemini": lambda: synth_gemini(client, line, exhausted)}[engine]()
            with wave.open(path, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(a.tobytes())
            used[key] = model
            json.dump(used, open(MODEL_LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            print(f"  {len(a)/SR:.1f}s ({model})", flush=True)
    by = {}
    for k, m in used.items():
        by.setdefault(m, []).append(k)
    print("\n各模型負責的句子：")
    for m, ks in by.items():
        print(f"  {m}: {', '.join(ks)}")


if __name__ == "__main__":
    main()
