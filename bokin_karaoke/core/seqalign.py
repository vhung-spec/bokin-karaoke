"""Approved lyrics against another source's word sequence (Suno's sung words, an LRC, a model's output), in order.

Never "the first line that looks the same": an ordered global alignment (Needleman-Wunsch), so a repeated chorus is matched
to its own occurrence. The approved text is never changed: a different spelling or diacritic in the source becomes a review
reason on the token ("má" sung where Suno wrote "mà"), an extra word in the source ("ơi") is reported for the editor to show
or drop, a missing one leaves the token without time.
"""

from __future__ import annotations

from dataclasses import dataclass

from .text import bare, match_form

GAP = 1.0
SUB_DIACRITIC = 0.6  # same letters, other diacritics
SUB_OTHER = 1.9  # (more than a gap on each side would cost: GAP*2 = 2.0)


@dataclass
class Pair:
    ours: int | None  # index into our tokens
    theirs: int | None  # index into their words
    kind: str  # same | diacritic | other | missing (ours only) | extra (theirs only)


def _cost(a: str, b: str) -> tuple[float, str]:
    if a == b:
        return 0.0, "same"
    if bare(a) == bare(b):
        return SUB_DIACRITIC, "diacritic"
    return SUB_OTHER, "other"


def align(ours: list[str], theirs: list[str]) -> list[Pair]:
    """Ordered alignment of two token lists (texts as typed; compared by match_form)."""
    A = [match_form(x) for x in ours]
    B = [match_form(x) for x in theirs]
    n, m = len(A), len(B)
    INF = float("inf")
    # band-free DP; n, m are a song's syllables (a few hundred), fine in pure Python
    D = [[INF] * (m + 1) for _ in range(n + 1)]
    P = [[0] * (m + 1) for _ in range(n + 1)]  # 1 diag, 2 up (ours missing), 3 left (theirs extra)
    D[0][0] = 0.0
    for i in range(1, n + 1):
        D[i][0], P[i][0] = i * GAP, 2
    for j in range(1, m + 1):
        D[0][j], P[0][j] = j * GAP, 3
    for i in range(1, n + 1):
        Di, Dp, Pi, a = D[i], D[i - 1], P[i], A[i - 1]
        for j in range(1, m + 1):
            c, _ = _cost(a, B[j - 1])
            best, how = Dp[j - 1] + c, 1
            up = Dp[j] + GAP
            if up < best:
                best, how = up, 2
            left = Di[j - 1] + GAP
            if left < best:
                best, how = left, 3
            Di[j], Pi[j] = best, how
    out: list[Pair] = []
    i, j = n, m
    while i > 0 or j > 0:
        how = P[i][j]
        if how == 1:
            _, kind = _cost(A[i - 1], B[j - 1])
            out.append(Pair(i - 1, j - 1, kind))
            i, j = i - 1, j - 1
        elif how == 2:
            out.append(Pair(i - 1, None, "missing"))
            i -= 1
        else:
            out.append(Pair(None, j - 1, "extra"))
            j -= 1
    out.reverse()
    return out


def stats(pairs: list[Pair]) -> dict:
    s = {"same": 0, "diacritic": 0, "other": 0, "missing": 0, "extra": 0}
    for p in pairs:
        s[p.kind] += 1
    return s
