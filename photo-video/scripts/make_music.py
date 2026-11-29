"""合成無版權背景音樂（鋼琴琶音 + 柔和鋪底 + 低音），沒有自備音樂時使用。

用法：python3 make_music.py 輸出.wav 秒數 [--mood warm|bright|calm|nostalgic]
"""
import argparse
import wave

import numpy as np

SR = 44100

MOODS = {
    # bpm, 根音(MIDI), 和弦進行(相對根音的級數三和弦), 琶音型
    "warm": dict(bpm=76, root=60, prog=[(0, "M"), (7, "M"), (9, "m"), (5, "M")], pattern=[0, 1, 2, 3, 2, 1, 2, 1]),
    "bright": dict(bpm=104, root=67, prog=[(0, "M"), (5, "M"), (9, "m"), (7, "M")], pattern=[0, 2, 1, 3, 0, 2, 1, 2]),
    "calm": dict(bpm=62, root=65, prog=[(0, "M7"), (5, "M7"), (2, "m7"), (7, "M")], pattern=[0, 1, 2, 3, 2, 1, 0, 1]),
    "nostalgic": dict(bpm=70, root=57, prog=[(0, "m"), (8, "M"), (3, "M"), (10, "M")], pattern=[0, 1, 2, 1, 3, 1, 2, 1]),
}
CHORD = {"M": [0, 4, 7, 12], "m": [0, 3, 7, 12], "M7": [0, 4, 7, 11], "m7": [0, 3, 7, 10]}


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def piano(f, dur, vel=0.5):
    t = np.arange(int(SR * dur)) / SR
    env = np.exp(-t * 3.2) * (1 - np.exp(-t * 300))
    tone = sum(a * np.sin(2 * np.pi * f * k * t) for k, a in ((1, 1), (2, 0.45), (3, 0.18), (4, 0.08)))
    return vel * env * tone


def pad(freqs, dur):
    t = np.arange(int(SR * dur)) / SR
    a = np.minimum(1, t / 1.2) * np.minimum(1, (dur - t) / 1.2).clip(0)
    s = sum(np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * f * 1.003 * t) for f in freqs)
    return 0.05 * a * s


def reverb(x):
    out = x.copy()
    for d, g in ((0.031, 0.35), (0.047, 0.3), (0.071, 0.25), (0.113, 0.2), (0.173, 0.15)):
        n = int(SR * d)
        out[n:] += g * x[:-n]
    return out


def render(seconds, mood="warm"):
    p = MOODS[mood]
    beat = 60 / p["bpm"]
    bar = beat * 4
    total = int(SR * (seconds + 3))
    mix = np.zeros(total)
    rng = np.random.default_rng(7)

    def add(sig, start):
        i = int(start * SR)
        if i >= total:
            return
        j = min(total, i + len(sig))
        mix[i:j] += sig[: j - i]

    t, n = 0.0, 0
    while t < seconds + 1:
        deg, kind = p["prog"][n % len(p["prog"])]
        notes = [p["root"] + deg + iv for iv in CHORD[kind]]
        add(pad([hz(m - 12) for m in notes[:3]], bar + 0.6), t)
        add(piano(hz(p["root"] + deg - 24), bar, 0.35), t)
        for k, idx in enumerate(p["pattern"]):
            m = notes[idx] + (12 if (n // 4) % 2 and k in (3, 7) else 0)
            add(piano(hz(m), beat * 1.8, 0.22 + 0.06 * rng.random()), t + k * beat / 2)
        t += bar
        n += 1

    mix = reverb(mix)[: int(SR * seconds)]
    fade = int(SR * 3)
    mix[-fade:] *= np.linspace(1, 0, fade)
    mix[: int(SR * 1.5)] *= np.linspace(0, 1, int(SR * 1.5))
    mix /= np.abs(mix).max() + 1e-9
    return (mix * 0.7 * 32767).astype(np.int16)


def save(path, seconds, mood="warm"):
    data = render(seconds, mood)
    stereo = np.repeat(data[:, None], 2, axis=1)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(stereo.tobytes())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("seconds", type=float)
    ap.add_argument("--mood", default="warm", choices=list(MOODS))
    a = ap.parse_args()
    save(a.out, a.seconds, a.mood)
    print("音樂已輸出：", a.out)
