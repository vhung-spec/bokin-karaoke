"""Do two recordings share one clock? Cross-correlation in windows at the start, middle and end.

- `wave`: the waveforms themselves; for two files that contain the same music (the full mix and the backing in a stretch
  without voice, a backing and its re-encoded copy, an exported MP4 and its WAV).
- `onset`: the onset envelope (spectral flux, 5 ms steps) in the voice's band; for two files that share a voice but not the
  band (a vocal stem against a mix, Suno's original against the BOKIN master). A lone voice is never correlated against a
  backing that has no voice in it: there is nothing in common to find.

Equal length proves nothing. Each window gives its own lag and score; disagreement between windows (more than the tolerance)
or a weak peak is reported with the place, so the editor can listen there.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from .probe import decode, probe

RATE = 8000
HOP = 40  # samples at 8 kHz: 5 ms


@dataclass
class WindowLag:
    at_ms: int
    dur_ms: int
    lag_ms: float | None  # other = reference shifted later by lag_ms (t_other = t_ref + lag)
    score: float  # normalised peak, 0..1
    note: str = ""


def _xcorr_lag(a: np.ndarray, b: np.ndarray, max_lag: int) -> tuple[int, float]:
    """Lag d (samples) maximising sum a[t] * b[t + d], |d| <= max_lag, and the normalised peak"""
    a = a - a.mean()
    b = b - b.mean()
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na < 1e-9 or nb < 1e-9:
        return 0, 0.0
    n = len(a) + len(b)
    size = 1 << (n - 1).bit_length()
    fa, fb = np.fft.rfft(a, size), np.fft.rfft(b, size)
    c = np.fft.irfft(np.conj(fa) * fb, size)
    lags = np.concatenate([np.arange(0, max_lag + 1), np.arange(-max_lag, 0)])
    vals = np.concatenate([c[: max_lag + 1], c[size - max_lag:]])
    i = int(np.argmax(vals))
    d = int(lags[i])
    if d >= 0:  # the score over the stretch that matched, not over all of b
        seg_b, seg_a = b[d:d + len(a)], a[: max(0, min(len(a), len(b) - d))]
    else:
        seg_b, seg_a = b[: len(a) + d], a[-d:]
    k = min(len(seg_a), len(seg_b))
    seg_a, seg_b = seg_a[:k], seg_b[:k]
    den = np.linalg.norm(seg_a) * np.linalg.norm(seg_b)
    return d, float(np.dot(seg_a, seg_b) / den) if den > 1e-9 else 0.0


def onset_envelope(x: np.ndarray, rate: int = RATE, lo: float = 250.0, hi: float = 3500.0) -> np.ndarray:
    win = 256
    if len(x) < win:
        return np.zeros(1)
    frames = np.lib.stride_tricks.sliding_window_view(x, win)[::HOP]
    spec = np.abs(np.fft.rfft(frames * np.hanning(win), axis=1))
    f = np.fft.rfftfreq(win, 1 / rate)
    band = spec[:, (f >= lo) & (f <= hi)]
    logs = np.log1p(band * 100)
    flux = np.maximum(np.diff(logs, axis=0, prepend=logs[:1]), 0).sum(axis=1)
    return flux - np.convolve(flux, np.ones(41) / 41, mode="same")  # take away the slow level


def windows_for(duration_ms: int, dur_ms: int = 20000, count: int = 3) -> list[tuple[int, int]]:
    dur_ms = min(dur_ms, duration_ms)
    if count <= 1 or duration_ms <= dur_ms:
        return [(0, dur_ms)]
    step = (duration_ms - dur_ms) / (count - 1)
    return [(int(round(i * step)), dur_ms) for i in range(count)]


def active_windows(ref: Path, other: Path, *, dur_ms: int = 8000, count: int = 6, ref_stream: str = "0:a:0",
                   other_stream: str = "0:a:0") -> list[tuple[int, int]]:
    """Windows where both files have sound (a voice file is silent in the intro and interludes: comparing silence says
    nothing), spread evenly over the song. Short windows: a take sung a little differently line by line shows as lags
    that disagree, where a long window would average them into one plausible number."""
    rate = 2000
    a = decode(ref, rate=rate, stream=ref_stream)
    b = decode(other, rate=rate, stream=other_stream)
    n = min(len(a), len(b)) // rate
    if n * 1000 <= dur_ms:
        return [(0, min(dur_ms, n * 1000))]

    def level(x):
        r = np.sqrt(np.mean(x[: n * rate].reshape(n, rate) ** 2, axis=1) + 1e-12)
        return 20 * np.log10(r / (r.max() + 1e-12))
    active = (level(a) > -35) & (level(b) > -35)
    w = max(1, dur_ms // 1000)
    if len(active) < w:
        return windows_for(n * 1000, dur_ms, count)
    share = np.convolve(active.astype(float), np.ones(w) / w, mode="valid")  # share of active seconds per start
    good = np.nonzero(share >= 0.6)[0]
    if len(good) == 0:
        return windows_for(n * 1000, dur_ms, count)
    idx = np.linspace(0, len(good) - 1, count).round().astype(int)
    picks = sorted({int(good[i]) for i in idx})
    return [(int(p) * 1000, dur_ms) for p in picks]


def compare(ref: Path, other: Path, *, method: str = "wave", windows: list[tuple[int, int]] | None = None,
            max_lag_ms: int = 3000, ref_stream: str = "0:a:0", other_stream: str = "0:a:0") -> list[WindowLag]:
    """Per window: how much later `other` is than `ref` (ms). The other file's window is read wider by max_lag on each side."""
    if windows is None:
        windows = active_windows(ref, other, ref_stream=ref_stream, other_stream=other_stream)
    out = []
    for at, dur in windows:
        a = decode(ref, rate=RATE, start_ms=at, dur_ms=dur, stream=ref_stream)
        pre = min(at, max_lag_ms)
        b = decode(other, rate=RATE, start_ms=at - pre, dur_ms=dur + pre + max_lag_ms, stream=other_stream)
        if len(a) < RATE or len(b) < RATE:
            out.append(WindowLag(at, dur, None, 0.0, "quá ngắn"))
            continue
        if method == "onset":
            ea, eb = onset_envelope(a), onset_envelope(b)
            lag, score = _xcorr_lag(ea, eb, max_lag=int((pre + max_lag_ms) / 1000 * RATE / HOP) + 1)
            lag_ms = lag * HOP / RATE * 1000 - pre
        else:
            lag, score = _xcorr_lag(a, b, max_lag=int((pre + max_lag_ms) / 1000 * RATE) + 1)
            lag_ms = lag / RATE * 1000 - pre
        if abs(lag_ms) > max_lag_ms:
            out.append(WindowLag(at, dur, None, score, "lệch vượt khoảng tìm"))
        else:
            out.append(WindowLag(at, dur, round(lag_ms, 1), round(score, 4)))
    return out


LOW_SCORE = 0.15  # a quiet voice against its loud mix: low correlation, but every window lands on the same lag
TIGHT_MS = 10.0


def summarize(rows: list[WindowLag], *, tolerance_ms: float = 80.0, min_score: float = 0.3) -> dict:
    good = [r for r in rows if r.lag_ms is not None and r.score >= min_score]
    out = {"windows": [asdict(r) for r in rows], "tolerance_ms": tolerance_ms, "min_score": min_score}
    lagged = [r.lag_ms for r in rows if r.lag_ms is not None]
    if len(good) < len(rows) and len(lagged) == len(rows) >= 4 and min(r.score for r in rows) >= LOW_SCORE \
            and max(lagged) - min(lagged) <= TIGHT_MS:
        good = list(rows)
        out["low_score_agreed"] = True
    if not good:
        out.update(ok=False, offset_ms=None, spread_ms=None,
                   message="không tìm được đoạn chung đủ rõ: hai tệp có thể khác lần hát hoặc khác bản phối")
        return out
    lags = np.array([r.lag_ms for r in good])
    med = float(np.median(lags))
    spread = float(lags.max() - lags.min())
    weak = [r for r in rows if r not in good]
    ok = spread <= tolerance_ms and not weak
    msg = (f"lệch {med:+.0f} ms, các đoạn khác nhau {spread:.0f} ms" +
           (" (tương quan thấp vì giọng nhỏ so với nhạc, nhưng mọi đoạn cùng lệch)" if out.get("low_score_agreed") else "")
           if ok else
           f"các đoạn không đồng nhất (khác nhau {spread:.0f} ms" + (f", {len(weak)} đoạn không rõ" if weak else "") +
           "): có thể khác lần hát, có cắt ghép hoặc đổi tốc độ; nghe kiểm ở các mốc được nêu")
    out.update(ok=ok, offset_ms=round(med), spread_ms=round(spread, 1), message=msg,
               check_at_ms=[r.at_ms for r in rows if r not in good or abs((r.lag_ms or 0) - med) > tolerance_ms / 2])
    return out
