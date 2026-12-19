"""Ends from the voice's energy (no model): where a held note really stops.

Imported word times (and CTC peaks) often end a long note early: the sweep finishes while the singer still holds the
vowel. On the guide voice, which is on the backing's clock, this looks from the current end for the place where the voice
falls well under its own level for the syllable and stays there, and proposes that as the end. It never moves a start,
never passes the next syllable, and only proposes: a person listens (a reverb tail can make an end late). Pure numpy, so
the worker can use it after CTC.
"""

from __future__ import annotations

import numpy as np

HOP_MS = 10


def envelope_db(x: np.ndarray, rate: int, hop_ms: int = HOP_MS) -> np.ndarray:
    """Level in dB every hop_ms (RMS over two hops)"""
    hop = max(1, int(rate * hop_ms / 1000))
    n = len(x) // hop
    if n == 0:
        return np.full(1, -120.0)
    frames = x[: n * hop].astype(np.float64).reshape(n, hop)
    p = (frames ** 2).mean(axis=1)
    p = (p + np.concatenate((p[1:], p[-1:]))) / 2
    return 10 * np.log10(p + 1e-12)


def floor_db(env: np.ndarray) -> float:
    return float(np.percentile(env, 10)) if len(env) else -120.0


def find_end(env: np.ndarray, start_ms: int, end_ms: int, limit_ms: int, *, floor: float, drop_db: float = 25.0,
             quiet_ms: int = 120, hop_ms: int = HOP_MS) -> int | None:
    """The end of the sound that begins at start_ms: the first place from (a little after the start) on where the level
    stays drop_db under the syllable's own level (or near the floor) for quiet_ms, searched up to limit_ms. None when the
    voice is not clearly there or does not stop before the limit."""
    i0 = start_ms // hop_ms
    i1 = max(i0 + 1, end_ms // hop_ms)
    lim = min(len(env), limit_ms // hop_ms)
    if i0 >= len(env) or lim <= i0 + 2:
        return None
    own = float(np.percentile(env[i0:min(i1, lim)], 90)) if i1 > i0 else float(env[i0])
    if own < floor + 12:  # no clear voice on this syllable
        return None
    thr = max(own - drop_db, floor + 6)
    q = max(1, quiet_ms // hop_ms)
    look_from = i0 + max(2, (min(i1, lim) - i0) // 4)  # not in the attack
    below = env < thr
    run = 0
    for i in range(look_from, lim):
        run = run + 1 if below[i] else 0
        if run >= q:
            return (i - q + 1) * hop_ms
    if run >= min(q, 4):  # quiet up to the next syllable, a shorter gap than quiet_ms
        return (lim - run) * hop_ms
    return None


def end_proposals(env: np.ndarray, tokens: list[dict], duration_ms: int, *, min_change_ms: int = 100, gap_ms: int = 40,
                  hop_ms: int = HOP_MS) -> dict[str, dict]:
    """tokens: in sung order, each {id, text, start_ms, end_ms} (times may be None). For each timed one, an end from the
    voice when it differs by at least min_change_ms: {id: {start_ms, end_ms, reasons}}."""
    floor = floor_db(env)
    out: dict[str, dict] = {}
    for i, t in enumerate(tokens):
        a, b = t.get("start_ms"), t.get("end_ms")
        if a is None or b is None:
            continue
        nxt = next((x["start_ms"] for x in tokens[i + 1:] if x.get("start_ms") is not None), None)
        limit = min(duration_ms, (nxt - gap_ms) if nxt is not None else b + 4000, b + 4000)
        e = find_end(env, a, b, max(limit, b), floor=floor, hop_ms=hop_ms)
        if e is None or e <= a + 60:
            continue
        e = min(e, limit)
        if abs(e - b) >= min_change_ms:
            out[t["id"]] = {"start_ms": a, "end_ms": int(e),
                            "reasons": [f"đuôi theo năng lượng giọng ({'+' if e > b else ''}{int(e - b)} ms): nghe kiểm"]}
    return out
