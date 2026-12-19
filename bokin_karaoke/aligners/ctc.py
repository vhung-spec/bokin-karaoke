"""CTC forced alignment in numpy (no torchaudio.functional.forced_align, which TorchAudio 2.9 removed).

Given the frame log-probabilities of a CTC model (T x V) and the approved text, find the single best path that spells the
text, then group characters back into syllables (token IDs). Only the path search is here; the model itself runs in the
worker. A CTC model marks a short peak for each character, not the whole sung vowel: ends come from the voice's energy
(refine.py), never from the last peak.
"""

from __future__ import annotations

import unicodedata

import numpy as np

DELIM = "|"


def normalise(text: str) -> str:
    return unicodedata.normalize("NFC", text).lower()


def targets(syllables: list[str], vocab: dict[str, int], delim: str | None = DELIM) -> tuple[list[int], list[tuple[int, int]],
                                                                                              list[str]]:
    """Target ids for the syllables (with the word delimiter between them when the vocabulary has one), the [a, b) range
    of each syllable in the target list (empty when none of its letters are known), and the letters left out."""
    ids: list[int] = []
    ranges: list[tuple[int, int]] = []
    unknown: list[str] = []
    use_delim = delim if delim and delim in vocab else None
    for syl in syllables:
        mine = []
        for ch in normalise(syl):
            if ch in vocab:
                mine.append(vocab[ch])
            elif unicodedata.normalize("NFD", ch)[0] in vocab and unicodedata.category(ch).startswith("L"):
                mine.append(vocab[unicodedata.normalize("NFD", ch)[0]])  # a letter the model has only without its mark
                unknown.append(ch)
            elif unicodedata.category(ch).startswith("L"):
                unknown.append(ch)
        if mine and ids and use_delim:
            ids.append(vocab[use_delim])
        a = len(ids)
        ids += mine
        ranges.append((a, len(ids)))
    return ids, ranges, unknown


def force_align(logp: np.ndarray, ids: list[int], blank: int) -> list[tuple[int, int]] | None:
    """Best CTC path for ids over logp [T, V]: for each target, the frames [first, last+1) it holds. None when the text
    cannot fit (more letters, counting the blank needed between two equal letters, than frames)."""
    T, n = logp.shape[0], len(ids)
    if n == 0:
        return []
    need = n + sum(1 for i in range(1, n) if ids[i] == ids[i - 1])
    if need > T:
        return None
    S = 2 * n + 1
    z = np.full(S, blank, dtype=np.int64)
    z[1::2] = ids
    skip = np.zeros(S, dtype=bool)  # s-2 -> s allowed: a letter that differs from the letter two places back
    skip[3::2] = np.asarray(ids[1:]) != np.asarray(ids[:-1])
    NEG = -1e30
    alpha = np.full(S, NEG)
    alpha[0] = logp[0, blank]
    alpha[1] = logp[0, z[1]]
    back = np.zeros((T, S), dtype=np.int8)  # 0 stay, 1 from s-1, 2 from s-2
    for t in range(1, T):
        stay = alpha
        one = np.concatenate(([NEG], alpha[:-1]))
        two = np.where(skip, np.concatenate(([NEG, NEG], alpha[:-2])), NEG)
        best = np.maximum(stay, np.maximum(one, two))
        back[t] = np.where(best == stay, 0, np.where(best == one, 1, 2))
        alpha = best + logp[t, z]
        alpha[best <= NEG / 2] = NEG
    s = S - 1 if alpha[S - 1] >= alpha[S - 2] else S - 2
    if alpha[s] <= NEG / 2:
        return None
    path = np.empty(T, dtype=np.int64)
    for t in range(T - 1, -1, -1):
        path[t] = s
        s -= int(back[t, s])
    spans: list[list[int]] = [[-1, -1] for _ in range(n)]
    for t, s in enumerate(path):
        if s % 2 == 1:
            k = s // 2
            if spans[k][0] < 0:
                spans[k][0] = t
            spans[k][1] = t + 1
    return [(a, b) for a, b in spans]


def syllable_spans(spans: list[tuple[int, int]], ranges: list[tuple[int, int]], logp: np.ndarray,
                   ids: list[int]) -> list[dict | None]:
    """Group letter spans into syllables: first frame of the first letter, last frame of the last letter, and the mean
    probability of its letters on their frames (a confidence, not an accuracy)."""
    out: list[dict | None] = []
    for a, b in ranges:
        if a == b:
            out.append(None)
            continue
        f0, f1 = spans[a][0], spans[b - 1][1]
        probs = [float(np.exp(logp[spans[i][0]:spans[i][1], ids[i]].max())) for i in range(a, b)]
        out.append({"first_frame": f0, "last_frame": f1, "confidence": round(sum(probs) / len(probs), 3)})
    return out
