"""Beats of the backing track, found by the machine (numpy only, no model): for the count-in dots when no checked beats
came with the song. A guess to listen to, never a checked beat: the project keeps it as source "auto" and every count-in
made from it is a listening item until a person approves that line.

1. Onset strength: log-compressed spectrum in 40 bands (30 Hz-8 kHz), positive change frame to frame, summed; the slow
   level taken off (1 s moving mean). 10 ms frames, each frame's time is its window's centre.
2. Tempo: autocorrelation of the onset strength between 40 and 200 BPM, each lag helped by its multiples (a beat is also
   heard every 2 and 4 beats), weighed by a prior around `prior_bpm` (bolero: slow, around 70 BPM by default) so that a
   half or double tempo loses when the music does not prefer it clearly.
3. Beats: dynamic programming (Ellis 2007): each beat as strong as possible and the gaps as close to the tempo as
   possible, the whole song at once. Then each beat moves to the strongest frame within 20 ms.
Quality numbers say how sure it is: how much the onsets repeat at the beat period (the autocorrelation there; noise and
loose sounds: under 0.1, a steady backing: over 0.5), how much stronger the onsets are on the beats than between them
(alone it proves nothing: the beats are put where the onsets are, even in noise), and how even the gaps are.
"""

from __future__ import annotations

import math
from itertools import pairwise
from pathlib import Path

import numpy as np

RATE = 16000
HOP = 160  # 10 ms
N_FFT = 1024
FRAME_MS = 1000 * HOP / RATE
# the onset strength of a sudden sound is largest when the sound is where the Hann window rises fastest, a quarter window
# before its centre: frame k is heard at k * 10 ms + this
LEAD_MS = 1000 * (N_FFT / 4) / RATE
METHOD = "phổ-dp-1"
REPEAT_MIN = 0.2  # measured: white, brown noise and loose bursts 0.02-0.06; the test song 0.79, a real backing 0.57  # changes when the method changes, so a stored guess says what made it


def onset_strength(x: np.ndarray, rate: int = RATE) -> np.ndarray:
    """Onset strength per 10 ms frame (frame k is centred at k * 10 ms; see LEAD_MS)."""
    x = np.asarray(x, np.float32)
    pad = np.concatenate([np.zeros(N_FFT // 2, np.float32), x, np.zeros(N_FFT // 2, np.float32)])
    n = 1 + (len(pad) - N_FFT) // HOP
    if n < 3:
        return np.zeros(max(n, 0), np.float32)
    freqs = np.fft.rfftfreq(N_FFT, 1 / rate)
    edges = np.geomspace(30, min(8000, rate / 2 - 1), 41)
    band = np.digitize(freqs, edges) - 1
    keep = (band >= 0) & (band < 40)
    to_band = np.zeros((int(keep.sum()), 40), np.float32)
    to_band[np.arange(to_band.shape[0]), band[keep]] = 1
    win = np.hanning(N_FFT).astype(np.float32)
    out = np.zeros(n, np.float32)
    prev = None
    step = 4096  # frames per block: the whole spectrum of a long song is never held at once
    for a in range(0, n, step):
        b = min(n, a + step)
        idx = np.arange(a, b)[:, None] * HOP + np.arange(N_FFT)[None, :]
        mag = np.abs(np.fft.rfft(pad[idx] * win, axis=1))[:, keep]
        logb = np.log1p(100 * (mag @ to_band))
        if prev is not None:
            logb_full = np.vstack([prev, logb])
            d = np.diff(logb_full, axis=0)
        else:
            d = np.vstack([np.zeros((1, 40), np.float32), np.diff(logb, axis=0)])
        out[a:b] = np.maximum(d, 0).sum(axis=1)
        prev = logb[-1:]
    slow = np.convolve(out, np.ones(100) / 100, mode="same")
    env = np.maximum(out - slow, 0)
    sd = float(env.std())
    return env / sd if sd > 0 else env


def _acf(env: np.ndarray, most: int) -> np.ndarray:
    n = len(env)
    e = env - env.mean()
    spec = np.fft.rfft(e, 2 * n)
    acf = np.fft.irfft(spec * np.conj(spec))[: most + 1]
    return acf / (acf[0] if acf[0] > 0 else 1)


def repeat(env: np.ndarray, bpm: float) -> float:
    """How much the onsets repeat one beat later: the autocorrelation at the beat period (best of the frames around it)."""
    k = round(60000 / bpm / FRAME_MS)
    if len(env) < 2 * k + 2:
        return 0.0
    acf = _acf(env, k + 1)
    return float(max(acf[k - 1: k + 2]))


def tempo(env: np.ndarray, prior_bpm: float = 70.0, spread_octaves: float = 0.9) -> tuple[float, float]:
    """(BPM, clarity): the beat period that best explains the onsets. Clarity: the chosen score over the median score."""
    n = len(env)
    lo, hi = round(60000 / 200 / FRAME_MS), round(60000 / 40 / FRAME_MS)
    if n < 4 * hi:
        hi = max(lo + 1, n // 4)
    acf = _acf(env, 4 * hi)
    lags = np.arange(lo, hi + 1)
    comb = np.array([sum(w * acf[k * lag] for k, w in ((1, 1.0), (2, 0.5), (4, 0.25)) if k * lag < len(acf))
                     for lag in lags])
    bpm = 60000 / (lags * FRAME_MS)
    prior = np.exp(-0.5 * (np.log2(bpm / prior_bpm) / spread_octaves) ** 2)
    score = np.maximum(comb, 0) * prior
    k = int(np.argmax(score))
    # the lag between frames: a parabola through the peak
    lag = float(lags[k])
    if 0 < k < len(score) - 1:
        a, b, c = score[k - 1], score[k], score[k + 1]
        den = a - 2 * b + c
        if den < 0:
            lag += 0.5 * (a - c) / den
    med = float(np.median(score[score > 0])) if np.any(score > 0) else 0.0
    return 60000 / (lag * FRAME_MS), (float(score[k]) / med if med > 0 else 0.0)


def track(env: np.ndarray, bpm: float, tightness: float = 400.0) -> list[int]:
    """Beat frames for one steady tempo (dynamic programming over the whole song)."""
    n = len(env)
    period = 60000 / bpm / FRAME_MS
    if n < 2 * period:
        return []
    score = env.astype(np.float64).copy()
    back = np.full(n, -1)
    lo, hi = round(period / 2), round(2 * period)
    gaps = np.arange(lo, hi + 1)
    cost = -tightness * np.log(gaps / period) ** 2
    for t in range(lo, n):
        cand = t - gaps
        ok = cand >= 0
        if not ok.any():
            continue
        vals = score[cand[ok]] + cost[ok]
        j = int(np.argmax(vals))
        if vals[j] > 0:
            score[t] = env[t] + vals[j]
            back[t] = cand[ok][j]
    # the last beat: the best score in the last period, among frames where the onset is above average
    tail = np.arange(max(0, n - round(period)), n)
    end = int(tail[np.argmax(score[tail])])
    beats = [end]
    while back[beats[-1]] >= 0:
        beats.append(int(back[beats[-1]]))
    beats.reverse()
    # before the first chained beat: keep stepping back by the period while there is music
    return beats


def _snap(env: np.ndarray, beats: list[int], reach: int = 2) -> list[int]:
    out = []
    for b in beats:
        a, c = max(0, b - reach), min(len(env), b + reach + 1)
        out.append(a + int(np.argmax(env[a:c])))
    return out


def analyse(x: np.ndarray, rate: int = RATE, prior_bpm: float = 70.0) -> dict:
    """Beats of a mono signal: {"beats_ms", "bpm", "clarity", "repeat", "on_beat", "even", "method", ...}"""
    if rate != RATE:
        raise ValueError(f"cần {RATE} Hz")
    env = onset_strength(x, rate)
    bpm, clarity = tempo(env, prior_bpm)
    frames = _snap(env, track(env, bpm))
    # trim beats at the ends where there is no music (the chain runs on through silence)
    level = np.convolve(np.abs(x), np.ones(rate // 10) / (rate // 10), mode="same")[:: rate // 100]
    floor = 0.02 * float(np.percentile(level, 95)) if len(level) else 0.0
    loud = [f for f in frames if f < len(level) and level[f] > floor]
    beats_ms = [round(f * FRAME_MS + LEAD_MS) for f in loud]
    on = float(np.mean(env[loud])) if loud else 0.0
    mids = [(a + b) // 2 for a, b in pairwise(loud)]
    off = float(np.mean(env[mids])) if mids else 0.0
    # evenness between neighbouring beats only (a quiet stretch with its beats left out is not an uneven gap)
    period = 60000 / bpm
    gaps = np.array([b - a for a, b in pairwise(beats_ms) if b - a < 1.5 * period])
    even = float(np.std(gaps) / np.median(gaps)) if len(gaps) > 2 else math.inf
    return {"beats_ms": beats_ms, "bpm": round(float(bpm), 2), "clarity": round(float(clarity), 2),
            "repeat": round(repeat(env, bpm), 3), "on_beat": round(on / off, 2) if off > 0 else None,
            "even": round(even, 3), "method": METHOD,
            "prior_bpm": prior_bpm, "left_out": len(frames) - len(loud)}


def analyse_file(path: Path, prior_bpm: float = 70.0) -> dict:
    from .probe import decode
    return analyse(decode(Path(path), rate=RATE), RATE, prior_bpm)


def verdict(r: dict) -> tuple[bool, str]:
    """Whether the guess looks usable at all (it still needs an ear): onsets that repeat at the beat, clearly stronger on
    the beats, even gaps."""
    if len(r.get("beats_ms") or []) < 8:
        return False, "quá ít phách"
    if (r.get("repeat") or 0) < REPEAT_MIN:
        return False, f"nhịp không rõ (lặp lại sau một phách {r.get('repeat')}, cần ≥ {REPEAT_MIN:g})"
    if (r.get("on_beat") or 0) < 1.5:
        return False, f"nhịp không rõ (mạnh trên phách gấp {r.get('on_beat')} lần giữa phách, cần ≥ 1,5)"
    if r.get("even", math.inf) > 0.08:
        return False, f"phách không đều (lệch {100 * r['even']:.0f}% khoảng phách, cần ≤ 8%)"
    return True, f"{r['bpm']:g} BPM, lặp lại sau một phách {r['repeat']}, mạnh trên phách gấp {r['on_beat']} lần giữa phách"
