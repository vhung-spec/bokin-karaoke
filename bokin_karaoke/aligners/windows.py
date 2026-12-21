"""Where a model may look: windows of one or a few lines (10-25 s) inside bounds that are already known, with a little
sound on each side for context. Only the tokens of the window's own lines are kept from its result, and the window's start
is added exactly once. A line with no known bound is not guessed: it is reported (mark its start and end first).
"""

from __future__ import annotations

from ..core.model import token_index
from ..importers.timing import BOUNDARY_REASON, TEMP_REASON

CONTEXT_MS = 1500
MAX_MS = 25000
MIN_MS = 10000


def line_bounds(p: dict) -> list[tuple[dict, int | None, int | None, str]]:
    """Each line with the span its timed tokens cover, or, for a line without times, the gap between the known lines
    around it (kind 'own' or 'gap'); None when not even that is known."""
    lines = p["lines"]
    own = []
    for line in lines:
        s = [t["start_ms"] for t in line["tokens"] if t.get("start_ms") is not None]
        e = [t["end_ms"] for t in line["tokens"] if t.get("end_ms") is not None]
        own.append((min(s), max(e + s)) if s else None)
    out = []
    for i, line in enumerate(lines):
        if own[i]:
            out.append((line, own[i][0], own[i][1], "own"))
            continue
        before = next((own[j][1] for j in range(i - 1, -1, -1) if own[j]), 0)
        after = next((own[j][0] for j in range(i + 1, len(lines)) if own[j]), p["duration_ms"])
        ok = 0 <= before < after and after - before <= MAX_MS
        out.append((line, before if ok else None, after if ok else None, "gap"))
    return out


def plan(p: dict, ids: set[str] | None = None, *, context_ms: int = CONTEXT_MS, max_ms: int = MAX_MS) -> tuple[list[dict], dict]:
    """Windows for the lines holding the wanted tokens (all when ids is None), and the tokens that cannot be placed
    {id: reason}."""
    bounds = line_bounds(p)
    dur = p["duration_ms"]
    missing: dict[str, str] = {}
    groups: list[list[tuple[dict, int, int, int]]] = []
    for li, (line, a, b, kind) in enumerate(bounds):
        want = [t for t in line["tokens"] if ids is None or t["id"] in ids]
        if not want:
            continue
        if a is None or b is None or b <= a:
            for t in want:
                missing[t["id"]] = "chưa biết câu nằm ở đâu: đánh dấu đầu và cuối câu trên giọng trước"
            continue
        if b - a > max_ms - 2 * context_ms:
            for t in want:
                missing[t["id"]] = f"câu dài {(b - a) / 1000:.1f} s, quá cửa sổ {max_ms // 1000} s: chia câu hoặc bấm tay"
            continue
        g = groups[-1] if groups else None
        if g and li == g[-1][3] + 1 and a >= g[-1][2] - 1 and b - g[0][1] <= max_ms - 2 * context_ms:
            g.append((line, a, b, li))
        else:
            groups.append([(line, a, b, li)])
    windows = []
    for k, g in enumerate(groups, 1):
        main_from, main_to = g[0][1], g[-1][2]
        a = max(0, main_from - context_ms)
        b = min(dur, main_to + context_ms)
        main_lines = {x[0]["id"] for x in g}
        toks = []
        for line in p["lines"]:  # the window's own lines, and neighbours' timed tokens that fall in the context
            for t in line["tokens"]:
                mine = line["id"] in main_lines
                near = (not mine and t.get("start_ms") is not None and a <= t["start_ms"] < b
                        and (t.get("end_ms") or t["start_ms"]) <= b)
                if mine or near:
                    toks.append({"id": t["id"], "text": t.get("spoken_form") or t["text"], "main": mine and (ids is None or t["id"] in ids),
                                 "start_ms": t.get("start_ms"), "end_ms": t.get("end_ms"), "locked": bool(t.get("locked"))})
        windows.append({"key": f"W{k:03d}", "audio_from_ms": a, "audio_to_ms": b, "main_from_ms": main_from,
                        "main_to_ms": main_to, "lines": [x[0]["id"] for x in g], "tokens": toks})
    return windows, missing


def place(windows: list[dict], results: dict[str, list[dict]], tolerance_ms: int = CONTEXT_MS) -> tuple[dict, dict]:
    """Window results ({key: [{id, start_s, end_s, confidence}]}, seconds from the window's start) to proposals on the
    backing clock for the main tokens only. A time outside the window's main part (by more than the context) or out of
    order is dropped with its reason, never averaged or spread evenly."""
    props: dict[str, dict] = {}
    missing: dict[str, str] = {}
    for w in windows:
        got = {r["id"]: r for r in results.get(w["key"], [])}
        last, prev = -1, None
        for t in w["tokens"]:
            if not t["main"]:
                continue
            r = got.get(t["id"])
            if r is None or r.get("start_s") is None:
                missing[t["id"]] = (r or {}).get("reason") or "mô hình không đặt được tiếng này"
                continue
            s = w["audio_from_ms"] + int(round(r["start_s"] * 1000))
            e = w["audio_from_ms"] + int(round(r["end_s"] * 1000)) if r.get("end_s") is not None else None
            if not (w["main_from_ms"] - tolerance_ms <= s <= w["main_to_ms"] + tolerance_ms):
                missing[t["id"]] = f"mô hình đặt ở {s} ms, ngoài câu: bỏ"
                continue
            if s < last:
                missing[t["id"]] = "mô hình đảo thứ tự: bỏ"
                continue
            last = s
            if prev is not None and prev["end_ms"] is not None and prev["end_ms"] > s:
                prev["end_ms"] = s  # overlapping the next syllable: the end gives way (the raw result is kept)
                prev.setdefault("notes", []).append("đuôi cắt tại tiếng sau (mô hình cho chồng)")
            prev = props[t["id"]] = {"start_ms": s, "end_ms": e, "confidence": r.get("confidence"), "text": t["text"]}
    return props, missing


def wanted(p: dict, mode: str, issue_ids: set[str] | None = None) -> set[str] | None:
    """Which tokens to send: 'all', 'missing' (no time, or a tentative one), 'warned' (missing plus those any check
    points at). A start marked unsure at its boundary with the token before brings that token too (its end is the same
    boundary; see end_only). Locked tokens are never sent."""
    own, before = _wanted(p, mode, issue_ids)
    return own | before


def end_only(p: dict, mode: str, issue_ids: set[str] | None = None) -> set[str]:
    """Tokens sent only because the token after starts at an unsure boundary: their start is not in doubt and stays
    where it is; only their end may move."""
    own, before = _wanted(p, mode, issue_ids)
    return before - own


def _wanted(p: dict, mode: str, issue_ids: set[str] | None) -> tuple[set[str], set[str]]:
    if mode == "all":
        return {t["id"] for _, t in token_index(p).values() if not t.get("locked")}, set()
    out, before = set(), set()
    order = [t for line in p["lines"] for t in line["tokens"]]
    for k, t in enumerate(order):
        if t.get("locked"):
            continue
        reasons = t.get("review_reasons", [])
        if t.get("start_ms") is None or t.get("end_ms") is None or any(r.startswith(TEMP_REASON) for r in reasons):
            out.add(t["id"])
        if k and not order[k - 1].get("locked") and any(r.startswith(BOUNDARY_REASON) for r in reasons):
            before.add(order[k - 1]["id"])
    if mode == "warned":
        idx = token_index(p)
        lines = {line["id"]: line for line in p["lines"]}
        for i in issue_ids or ():
            if i in idx and not idx[i][1].get("locked"):
                out.add(i)
            elif i in lines:
                out |= {t["id"] for t in lines[i]["tokens"] if not t.get("locked")}
    return out, before
