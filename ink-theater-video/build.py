#!/usr/bin/env python3
"""水墨劇場課文動畫：一份腳本（lessons/<id>.json）→ 一支 MP4。

用法（在任何地方執行都可以）：
  python3 tools/ink-theater-video/build.py voice  <id>     # Edge 台灣女聲逐句旁白（有快取）
  python3 tools/ink-theater-video/build.py html   <id>     # 排時間軸、合成旁白＋配樂、產生 hf/index.html
  python3 tools/ink-theater-video/build.py stills <id> [秒數…]   # 截圖檢查（不給秒數＝每句 90% 處）
  python3 tools/ink-theater-video/build.py render <id> [--draft]  # 輸出 MP4 到腳本的 out 位置
  python3 tools/ink-theater-video/build.py all    <id>
工作資料夾：$INK_WORK（預設 /tmp/ink-theater-work），不進 git。
需要：pip install edge-tts fonttools numpy；npm i gsap hyperframes（放在工作資料夾）；ffmpeg。
"""
import asyncio, hashlib, json, os, re, shutil, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
WORK = os.environ.get('INK_WORK', '/tmp/ink-theater-work')
VOICE = 'zh-TW-HsiaoChenNeural'
SR = 44100
PUNCT = set('，。、；：？！「」『』（）《》〈〉…—　,.;:?!() ·．\n')
FONT_TTC = '/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc'
OPENMONTAGE = 'https://github.com/calesthio/OpenMontage'
COLORS = {'bg': '#F3ECDD', 'fg': '#2B2622', 'accent': '#B23A2E'}
CREDIT = '旁白：微軟 Edge 語音（曉臻）｜配樂：程式合成｜小人動作：CMU 動作捕捉資料庫，經 OpenMontage 轉檔（AGPLv3）｜翠讀國文'


def sh(cmd, **kw):
    return subprocess.run(cmd, shell=isinstance(cmd, str), check=True, **kw)


def load(lid):
    with open(os.path.join(HERE, 'lessons', lid + '.json'), encoding='utf-8') as f:
        L = json.load(f)
    L['_id'] = lid
    return L


def wdir(lid, *p):
    d = os.path.join(WORK, lid, *p)
    os.makedirs(d if not os.path.splitext(d)[1] else os.path.dirname(d), exist_ok=True)
    return d


def strip(s):
    return [c for c in s if c not in PUNCT]


def all_lines(L):
    for si, seg in enumerate(L['segs']):
        for li, ln in enumerate(seg.get('lines', [])):
            yield si, li, seg, ln


def tts_text(ln):
    return ln.get('tts') or ln['cap']


def vkey(ln):
    rate = ln.get('rate', '+0%')
    return hashlib.md5((tts_text(ln) + '|' + VOICE + '|' + rate).encode()).hexdigest()[:12], rate


# ───────────────────────── 旁白 ─────────────────────────
def cmd_voice(lid):
    L = load(lid)
    vd = os.path.join(WORK, 'voicecache')
    os.makedirs(vd, exist_ok=True)
    bad = []
    for si, li, seg, ln in all_lines(L):
        a, b = strip(ln['cap']), strip(tts_text(ln))
        if len(a) != len(b):
            bad.append(f'段{si}句{li}：字幕 {len(a)} 字、語音 {len(b)} 字：{ln["cap"]} / {tts_text(ln)}')
    if bad:
        print('同音字替換要一字換一字：\n' + '\n'.join(bad))
        sys.exit(1)
    if os.path.exists('/root/.ccr/ca-bundle.crt'):
        import certifi
        certifi.where = lambda: '/root/.ccr/ca-bundle.crt'
    import edge_tts

    async def one(text, rate, mp3, js):
        for attempt in range(4):
            try:
                c = edge_tts.Communicate(text, VOICE, rate=rate, boundary='WordBoundary')
                wb, buf = [], bytearray()
                async for ch in c.stream():
                    if ch['type'] == 'audio':
                        buf += ch['data']
                    elif ch['type'] == 'WordBoundary':
                        wb.append([ch['text'], ch['offset'] / 1e7, ch['duration'] / 1e7])
                open(mp3, 'wb').write(buf)
                json.dump(wb, open(js, 'w'), ensure_ascii=False)
                return
            except Exception as e:  # 網路偶發錯誤重試
                print('  重試', attempt + 1, e)
                await asyncio.sleep(2 + attempt * 3)
        raise SystemExit('Edge 旁白失敗：' + text)

    async def main():
        jobs = []
        for si, li, seg, ln in all_lines(L):
            k, rate = vkey(ln)
            mp3, js = os.path.join(vd, k + '.mp3'), os.path.join(vd, k + '.json')
            if not (os.path.exists(mp3) and os.path.exists(js)):
                jobs.append((tts_text(ln), rate, mp3, js))
        print(f'{lid}：需要產生 {len(jobs)} 句旁白')
        sem = asyncio.Semaphore(4)

        async def run(j):
            async with sem:
                await one(*j)
        await asyncio.gather(*[run(j) for j in jobs])
    asyncio.run(main())


def decode(mp3):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', mp3, '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'], check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def char_times(ln, wb, t0):
    """字幕每個字的亮起時間（秒，絕對時間）。標點 t=None。"""
    cap, tts = ln['cap'], tts_text(ln)
    tchars = strip(tts)
    times = [None] * len(tchars)
    pos = 0
    for text, off, dur in wb:
        tok = strip(text)
        if not tok:
            continue
        # 在 tts 字串中往後找這個詞
        j = None
        for k in range(pos, len(tchars) - len(tok) + 1):
            if tchars[k:k + len(tok)] == tok:
                j = k
                break
        if j is None:
            continue
        for q in range(len(tok)):
            times[j + q] = t0 + off + dur * q / len(tok)
        pos = j + len(tok)
    # 補空缺：線性內插
    known = [i for i, t in enumerate(times) if t is not None]
    if not known:
        times = [t0 + 0.2 + 0.22 * i for i in range(len(tchars))]
    else:
        for i in range(len(times)):
            if times[i] is None:
                prev = max([k for k in known if k < i], default=None)
                nxt = min([k for k in known if k > i], default=None)
                if prev is not None and nxt is not None:
                    times[i] = times[prev] + (times[nxt] - times[prev]) * (i - prev) / (nxt - prev)
                elif prev is not None:
                    times[i] = times[prev] + 0.2 * (i - prev)
                else:
                    times[i] = max(t0, times[nxt] - 0.2 * (nxt - i))
    keys = ln.get('key', [])
    keymask = [False] * len(cap)
    for kw in keys:
        for m in re.finditer(re.escape(kw), cap):
            for q in range(m.start(), m.end()):
                keymask[q] = True
    out, k = [], 0
    for i, c in enumerate(cap):
        if c in PUNCT:
            out.append({'c': c, 't': None})
        else:
            o = {'c': c, 't': round(times[k], 3)}
            if keymask[i]:
                o['key'] = 1
            out.append(o)
            k += 1
    return out


# ───────────────────────── 配樂 ─────────────────────────
def pluck(freq, dur, rng, bright=0.5):
    """Karplus-Strong 撥弦（古箏風）。"""
    n = int(SR * dur)
    p = max(2, int(SR / freq))
    b = list((rng.random(p) * 2 - 1) * 0.8)
    out = np.zeros(n)
    decay = 0.998 - 0.003 * min(1, freq / 900)
    idx = 0
    for i in range(n):
        v = b[idx]
        out[i] = v
        nxt = idx + 1 if idx + 1 < p else 0
        b[idx] = decay * 0.5 * (v + b[nxt])
        idx = nxt
    return out * np.exp(-np.linspace(0, dur * 1.6, n))


def music(total, seed=1):
    rng = np.random.default_rng(seed)
    n = int(SR * total) + SR
    out = np.zeros(n)
    base = 146.83  # D3
    scale = [0, 2, 4, 7, 9]
    notes = [base * 2 ** ((o * 12 + s) / 12) for o in (0, 1, 2) for s in scale]
    cache = {}

    def note(f, d=3.2):
        k = (round(f, 2), d)
        if k not in cache:
            cache[k] = pluck(f, d, np.random.default_rng(int(f * 10)))
        return cache[k]
    t = 1.0
    cur = 7
    while t < total - 2:
        cur = int(np.clip(cur + rng.integers(-2, 3), 3, len(notes) - 2))
        s = note(notes[cur])
        i = int(t * SR)
        out[i:i + len(s)] += s[:len(out) - i] * (0.5 + 0.3 * rng.random())
        if rng.random() < 0.25:
            s2 = note(notes[max(0, cur - 3)])
            j = i + int(0.18 * SR)
            out[j:j + len(s2)] += s2[:len(out) - j] * 0.35
        t += rng.choice([0.9, 1.2, 1.5, 1.8, 2.4])
    # 低音
    for tt in np.arange(0.5, total - 3, 7.5):
        s = note(base / 2, 6.0)
        i = int(tt * SR)
        out[i:i + len(s)] += s[:len(out) - i] * 0.6
    # 簡單回音
    for d, g in ((0.23, 0.35), (0.41, 0.25), (0.67, 0.15)):
        k = int(d * SR)
        out[k:] += out[:-k] * g
    out = out[:int(SR * total)]
    fade = int(1.5 * SR)
    out[:fade] *= np.linspace(0, 1, fade)
    out[-fade:] *= np.linspace(1, 0, fade)
    return out / (np.max(np.abs(out)) + 1e-9)


# ───────────────────────── 時間軸＋HTML ─────────────────────────
def cmd_html(lid):
    L = load(lid)
    vd = os.path.join(WORK, 'voicecache')
    hf = wdir(lid, 'hf')
    t = 0.0
    narr_parts = []
    segs = []
    LEAD = {'title': 2.6, 'text': 1.2, 'story': 1.3, 'words': 1.2, 'end': 1.6}
    TAIL = {'title': 0.9, 'text': 1.0, 'story': 1.0, 'words': 1.2, 'end': 5.0}
    for si, seg in enumerate(L['segs']):
        s = dict(seg)
        s['t0'] = round(t, 3)
        t += seg.get('lead', LEAD[seg['type']])
        lines = []
        for li, ln in enumerate(seg.get('lines', [])):
            k, _ = vkey(ln)
            audio = decode(os.path.join(vd, k + '.mp3'))
            wb = json.load(open(os.path.join(vd, k + '.json')))
            dur = len(audio) / SR
            o = dict(ln)
            o['t0'] = round(t, 3)
            o['t1'] = round(t + dur, 3)
            o['chars'] = char_times(ln, wb, t)
            narr_parts.append((t, audio))
            t += dur + ln.get('pause', 0.6 if seg['type'] == 'text' else 0.4)
            lines.append(o)
        t += seg.get('tail', TAIL[seg['type']]) - (lines[-1].get('pause', 0.45) if lines else 0) * 0.5
        for i, o in enumerate(lines):
            o['t1end'] = round((lines[i + 1]['t0'] if i + 1 < len(lines) else t) - 0.05, 3)
        s['lines'] = lines
        s['t1'] = round(t, 3)
        segs.append(s)
    total = round(t + 0.3, 2)
    data = {'colors': COLORS, 'segs': segs, 'total': total, 'credit': L.get('credit', CREDIT)}
    with open(os.path.join(hf, 'data.js'), 'w', encoding='utf-8') as f:
        f.write('window.DATA=' + json.dumps(data, ensure_ascii=False) + ';')
    tpl = open(os.path.join(HERE, 'engine', 'template.html'), encoding='utf-8').read()
    open(os.path.join(hf, 'index.html'), 'w', encoding='utf-8').write(tpl.replace('__DUR__', str(total)))
    shutil.copy(os.path.join(HERE, 'engine', 'stage.js'), hf)
    # 共用檔
    om = os.path.join(WORK, 'OpenMontage')
    if not os.path.exists(om):
        sh(['git', 'clone', '--depth', '1', OPENMONTAGE, om])
    shutil.copy(os.path.join(om, 'ink-theater', 'mocap', 'clips.js'), hf)
    gsap = os.path.join(WORK, 'node_modules', 'gsap', 'dist', 'gsap.min.js')
    if not os.path.exists(gsap):
        sh('npm i --silent gsap hyperframes', cwd=WORK)
    shutil.copy(gsap, hf)
    # 字型：只留用到的字
    chars = set(json.dumps(data, ensure_ascii=False)) | set(open(os.path.join(HERE, 'engine', 'stage.js'), encoding='utf-8').read())
    chars |= set('ㄅㄆㄇㄈㄉㄊㄋㄌㄍㄎㄏㄐㄑㄒㄓㄔㄕㄖㄗㄘㄙㄧㄨㄩㄚㄛㄜㄝㄞㄟㄠㄡㄢㄣㄤㄥㄦˊˇˋ˙0123456789翠讀國文')
    os.makedirs(os.path.join(hf, 'assets'), exist_ok=True)
    txt = os.path.join(WORK, lid, 'chars.txt')
    open(txt, 'w', encoding='utf-8').write(''.join(sorted(chars)))
    sh(['pyftsubset', FONT_TTC, '--font-number=3', f'--text-file={txt}', f'--output-file={os.path.join(hf, "assets", "gw.ttf")}', '--layout-features=*', '--no-hinting'])
    # 旁白＋配樂
    n = int(SR * total) + SR
    narr = np.zeros(n)
    for st, a in narr_parts:
        i = int(st * SR)
        narr[i:i + len(a)] += a
    narr = narr[:int(SR * total)]
    mus = music(total, seed=L.get('music_seed', 3))
    # 旁白出現時音樂壓低
    env = movavg(np.abs(narr), int(0.25 * SR))
    env = np.clip(env / (np.percentile(env[env > 0.002], 60) if np.any(env > 0.002) else 1), 0, 1)
    env = movavg(env, int(0.4 * SR))
    duck = 1 - 0.55 * env
    nr = np.sqrt(np.mean(narr[np.abs(narr) > 0.01] ** 2)) if np.any(np.abs(narr) > 0.01) else 0.1
    mus = mus * duck * nr * 0.30
    mix = narr + mus
    mix = np.tanh(mix * 1.1) / 1.1
    raw = os.path.join(WORK, lid, 'mix_raw.wav')
    wav_write(raw, mix)
    out = os.path.join(WORK, lid, 'mix.wav')
    sh(['ffmpeg', '-y', '-v', 'error', '-i', raw, '-af', 'loudnorm=I=-16:TP=-1.5:LRA=11', '-ar', '44100', out])
    print(f'{lid}：影片長 {total} 秒，{len(segs)} 段，{sum(len(s["lines"]) for s in segs)} 句')
    return data


def movavg(x, w):
    c = np.cumsum(np.concatenate([[0.0], x]))
    h = w // 2
    i0 = np.clip(np.arange(len(x)) - h, 0, len(x))
    i1 = np.clip(np.arange(len(x)) + h + 1, 0, len(x))
    return (c[i1] - c[i0]) / (i1 - i0)


def wav_write(path, x):
    import wave
    x = np.clip(x, -1, 1)
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype(np.int16).tobytes())


def hfbin():
    return os.path.join(WORK, 'node_modules', '.bin', 'hyperframes')


def cmd_stills(lid, times=None):
    hf = wdir(lid, 'hf')
    data = json.loads(open(os.path.join(hf, 'data.js'), encoding='utf-8').read()[len('window.DATA='):-1])
    if not times:
        times = []
        for s in data['segs']:
            for ln in s['lines']:
                times.append(round(ln['t0'] + 0.9 * (ln['t1'] - ln['t0']), 2))
    out = wdir(lid, 'review')
    for f in os.listdir(out):
        os.remove(os.path.join(out, f))
    sh([hfbin(), 'snapshot', hf, '--at', ','.join(str(x) for x in times), '--no-end', '-o', out], cwd=WORK)
    print('截圖：', out)


def cmd_render(lid, draft=False):
    L = load(lid)
    hf = wdir(lid, 'hf')
    silent = os.path.join(WORK, lid, 'silent.mp4')
    # draft 品質（單次快速壓縮）畫面已足夠清楚、檔案小（約 4 分鐘 17 MB），正式版也用它
    sh([hfbin(), 'render', '--quiet', '--quality', 'draft', '-o', silent, hf], cwd=WORK)
    out = os.path.join(REPO, L['out'])
    os.makedirs(os.path.dirname(out), exist_ok=True)
    sh(['ffmpeg', '-y', '-v', 'error', '-i', silent, '-i', os.path.join(WORK, lid, 'mix.wav'), '-map', '0:v', '-map', '1:a',
        '-c:v', 'copy', '-c:a', 'aac', '-b:a', '128k', '-shortest', '-movflags', '+faststart', out])
    print('輸出：', out, round(os.path.getsize(out) / 1e6, 1), 'MB')


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    cmd, lid = sys.argv[1], sys.argv[2]
    os.makedirs(WORK, exist_ok=True)
    if cmd == 'voice':
        cmd_voice(lid)
    elif cmd == 'html':
        cmd_html(lid)
    elif cmd == 'stills':
        cmd_stills(lid, [float(x) for x in sys.argv[3:]] or None)
    elif cmd == 'render':
        cmd_render(lid, draft='--draft' in sys.argv)
    elif cmd == 'all':
        cmd_voice(lid)
        cmd_html(lid)
        cmd_render(lid, draft='--draft' in sys.argv)
    else:
        print(__doc__)
