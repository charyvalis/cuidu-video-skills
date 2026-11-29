"""五聲音階配樂產生器：為 3D 闖關遊戲自動作曲，輸出可無縫循環的 mp3。

用法：python ../cuidu-video-skills/guwen3d/compose.py <輸出資料夾> [--only title,yard] [--seed 7]
需要：numpy、ffmpeg（在 PATH 內）

每首曲子由 TRACKS 設定：速度、調式、樂器、小節數。旋律用固定亂數種子產生，
同樣的種子每次產生同一首曲子，可以重現。這是程式自己作曲，沒有授權問題。
新的一課要換情緒，就在 TRACKS 加一組設定（或改 seed）。
"""
import argparse, subprocess, sys, tempfile, wave
from pathlib import Path
import numpy as np

SR = 44100
# 五聲音階：宮商角徵羽（大調五聲）與 羽調（小調五聲），以半音數表示
MODES = {'gong': [0, 2, 4, 7, 9], 'yu': [0, 3, 5, 7, 10]}

TRACKS = {
    # 名稱: 速度、主音(MIDI)、調式、小節數、樂器、音量
    'title':  dict(bpm=72,  root=62, mode='gong', bars=16, lead='pluck', bed='pad',   perc=None,    density=.45, seed=11),
    'yard':   dict(bpm=96,  root=62, mode='gong', bars=16, lead='pluck', bed='pad',   perc='wood',  density=.6,  seed=23),
    'night':  dict(bpm=60,  root=57, mode='gong', bars=16, lead='flute', bed='drone', perc='cricket', density=.35, seed=5),
    'toad':   dict(bpm=110, root=50, mode='yu',   bars=16, lead='pluck', bed='drone', perc='drum',  density=.55, seed=41),
    'ending': dict(bpm=80,  root=62, mode='gong', bars=16, lead='pluck', bed='pad',   perc='bell',  density=.5,  seed=8),
}
# 和聲進行（以音階級數表示的低音），每兩小節換一次
PROG = {'gong': [0, 3, 4, 0, 3, 1, 4, 0], 'yu': [0, 3, 0, 4, 3, 0, 4, 0]}


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def env(n, a=.01, r=.3, sustain=True):
    t = np.arange(n) / SR
    e = np.minimum(1, t / max(a, 1e-4))
    if sustain:
        tail = np.clip((n / SR - t) / r, 0, 1)
        return e * tail
    return e * np.exp(-t / r)


def pluck(f, dur, rng):
    """Karplus-Strong 撥弦（類似古箏）。"""
    n = int(dur * SR)
    p = max(2, int(SR / f))
    buf = rng.uniform(-1, 1, p)
    out = np.empty(n)
    for i in range(n):
        out[i] = buf[i % p]
        buf[i % p] = .4985 * (buf[i % p] + buf[(i + 1) % p])
    return out * env(n, .002, .05) * .6


def flute(f, dur, rng):
    n = int(dur * SR)
    t = np.arange(n) / SR
    vib = 1 + .006 * np.sin(2 * np.pi * 5.2 * t) * np.clip(t / .4, 0, 1)
    ph = 2 * np.cumsum(np.pi * f * vib / SR)
    s = np.sin(ph) + .25 * np.sin(2 * ph) + .08 * np.sin(3 * ph)
    s += .04 * rng.standard_normal(n) * env(n, .05, .1)
    return s * env(n, .08, min(.25, dur / 2)) * .35


def pad(f, dur, rng):
    n = int(dur * SR)
    t = np.arange(n) / SR
    s = sum(np.sin(2 * np.pi * f * d * t + rng.uniform(0, 6)) for d in (1, 1.003, .997, 2.001)) / 4
    return s * env(n, min(.8, dur / 3), min(.8, dur / 3)) * .22


def drone(f, dur, rng):
    n = int(dur * SR)
    t = np.arange(n) / SR
    s = np.sin(2 * np.pi * f * t) + .5 * np.sin(2 * np.pi * f * 1.5 * t) + .3 * np.sin(2 * np.pi * f * 2 * t)
    s *= .8 + .2 * np.sin(2 * np.pi * .15 * t)
    return s * env(n, 1.0, 1.0) * .14


def wood(dur, rng):
    n = int(.08 * SR)
    t = np.arange(n) / SR
    return np.sin(2 * np.pi * 880 * t) * np.exp(-t / .015) * .25


def drum(dur, rng):
    n = int(.4 * SR)
    t = np.arange(n) / SR
    f = 55 + 70 * np.exp(-t / .04)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / .18) * .7


def bell(f, rng):
    n = int(2.5 * SR)
    t = np.arange(n) / SR
    s = sum(a * np.sin(2 * np.pi * f * r * t) * np.exp(-t / d) for r, a, d in ((1, 1, 1.2), (2.76, .5, .5), (5.4, .25, .25)))
    return s * .12


def cricket(dur, rng):
    n = int(.25 * SR)
    t = np.arange(n) / SR
    gate = (np.sin(2 * np.pi * 30 * t) > 0).astype(float)
    return np.sin(2 * np.pi * 4300 * t) * gate * np.exp(-t / .08) * .035


def add(buf, sig, at):
    i = int(at * SR) % len(buf)
    end = i + len(sig)
    if end <= len(buf):
        buf[i:end] += sig
    else:  # 超出結尾的部分繞回開頭，循環時就不會有接縫
        k = len(buf) - i
        buf[i:] += sig[:k]
        buf[:end - len(buf)] += sig[k:]


def reverb(x):
    """簡單殘響：數組回授梳狀濾波（循環式，尾巴繞回開頭）。"""
    out = x.copy()
    for d, g in ((3557, .45), (4617, .4), (5491, .36), (6422, .32)):
        for k in range(1, 6):
            out += np.roll(x, d * k) * (g ** k) * .35
    return out


def compose(name, c):
    rng = np.random.default_rng(c['seed'])
    beat = 60 / c['bpm']
    bars = c['bars']
    total = bars * 4 * beat
    buf = np.zeros(int(total * SR))
    scale = MODES[c['mode']]

    def note(deg, octv=0):
        o, d = divmod(deg, 5)
        return c['root'] + 12 * (o + octv) + scale[d]

    # 低音／和聲墊底：每兩小節一個和弦
    prog = PROG[c['mode']]
    for b in range(0, bars, 2):
        deg = prog[(b // 2) % len(prog)]
        dur = 2 * 4 * beat
        fn = pad if c['bed'] == 'pad' else drone
        for dd in ((0, -1), (2, -1)) if c['bed'] == 'pad' else ((0, -2),):
            add(buf, fn(hz(note(deg + dd[0], dd[1])), dur + .6, rng), b * 4 * beat)

    # 旋律：A A' B A'' 四句，每句四小節，用音階級數隨機漫步
    def phrase(seed_shift, start_deg):
        r = np.random.default_rng(c['seed'] * 100 + seed_shift)
        out, deg, t = [], start_deg, 0.0
        while t < 16 - 1e-6:
            step = r.choice([.5, 1, 1, 1.5, 2]) if c['lead'] == 'pluck' else r.choice([1, 2, 2, 3])
            step = min(step, 16 - t)
            if r.random() < c['density'] or t == 0:
                out.append((t, deg, step))
            deg = int(np.clip(deg + r.choice([-2, -1, -1, 0, 1, 1, 2]), 3, 11))
            t += step
        out[-1] = (out[-1][0], 5, out[-1][2])  # 句尾回到主音附近
        return out

    A, B = phrase(1, 5), phrase(2, 8)
    A2 = [(t, d + (1 if i % 4 == 3 else 0), s) for i, (t, d, s) in enumerate(A)]
    for k, ph in enumerate((A, A2, B, A)):
        for t, deg, step in ph:
            at = (k * 16 + t) * beat
            f = hz(note(deg))
            if c['lead'] == 'pluck':
                add(buf, pluck(f, max(1.2, step * beat * 1.5), rng), at)
            else:
                add(buf, flute(f, step * beat * .95, rng), at)

    # 打擊與點綴
    nb = bars * 4
    for i in range(nb):
        at = i * beat
        if c['perc'] == 'wood' and i % 2 == 0:
            add(buf, wood(beat, rng) * (1 if i % 4 == 0 else .6), at)
        elif c['perc'] == 'drum' and (i % 4 in (0, 3) or (i % 8 == 6)):
            add(buf, drum(beat, rng) * (1 if i % 4 == 0 else .7), at)
        elif c['perc'] == 'cricket' and rng.random() < .35:
            add(buf, cricket(beat, rng), at + rng.uniform(0, beat))
        elif c['perc'] == 'bell' and i % 16 == 0:
            add(buf, bell(hz(note(10)), rng), at)

    buf = reverb(buf)
    buf /= np.max(np.abs(buf)) + 1e-9
    return (buf * .8 * 32767).astype(np.int16)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('--only')
    ap.add_argument('--bitrate', default='56k')
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    names = a.only.split(',') if a.only else list(TRACKS)
    for n in names:
        pcm = compose(n, TRACKS[n])
        with tempfile.TemporaryDirectory() as td:
            w = Path(td) / 'a.wav'
            with wave.open(str(w), 'wb') as f:
                f.setnchannels(1); f.setsampwidth(2); f.setframerate(SR); f.writeframes(pcm.tobytes())
            subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', str(w), '-ac', '1', '-b:a', a.bitrate,
                            '-metadata', f'title={n}', '-metadata', 'comment=guwen3d compose.py', str(out / f'{n}.mp3')], check=True)
        print(f'{n}.mp3  {len(pcm) / SR:.1f} 秒  {(out / f"{n}.mp3").stat().st_size // 1024} KB')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
