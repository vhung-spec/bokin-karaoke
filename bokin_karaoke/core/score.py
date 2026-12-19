"""Timing error of a prediction against a gold standard of the same performance, by stable token ID (never by row).
From the starter kit's score_timing.py, unchanged in what it measures. Zero error against the same file tests the scorer,
not an aligner.
"""

from __future__ import annotations

import math
import statistics
import unicodedata


def rows(p):
    items = {}
    for line in p["lines"]:
        for t in line["tokens"]:
            key = t["id"]
            if not key or key in items:
                raise ValueError(f"ID trùng hoặc rỗng {key}")
            items[key] = t
    return items


def valid(t, duration):
    a, b = t.get("start_ms"), t.get("end_ms")
    return type(a) is int and type(b) is int and 0 <= a < b <= duration


def stat(values):
    if not values:
        return None
    v = sorted(map(abs, values))
    return {"n": len(v), "p50_abs_ms": statistics.median(v), "p90_abs_ms": v[math.ceil(len(v) * .9) - 1],
            "worst_abs_ms": v[-1], "median_signed_ms": statistics.median(values)}


def score(gold, pred):
    if gold["timebase"] != "backing_ms" or any(gold[k] != pred[k] for k in ("timebase", "project_id", "duration_ms")):
        raise ValueError("Cần cùng dự án, thời lượng và gốc thời gian")
    duration = gold["duration_ms"]
    if type(duration) is not int or duration < 1:
        raise ValueError("Sai thời lượng")
    g, p = rows(gold), rows(pred)
    if not g or not all(valid(t, duration) for t in g.values()):
        raise ValueError("Thiếu mốc chuẩn")
    missing, changed, invalid, overlaps = [], [], [], []
    start, end, held, ious = [], [], [], []
    prior = 0
    for k, t in g.items():
        if t["start_ms"] < prior:
            raise ValueError("Bản chuẩn cần là đơn ca, đúng thứ tự")
        prior = t["end_ms"]
    prior = 0
    for k, t in g.items():
        if k not in p:
            missing.append(k)
            continue
        u = p[k]
        if unicodedata.normalize("NFC", t["text"]) != unicodedata.normalize("NFC", u["text"]):
            changed.append(k)
            continue
        if not valid(u, duration):
            invalid.append(k)
            continue
        a, b, c, d = t["start_ms"], t["end_ms"], u["start_ms"], u["end_ms"]
        if c < prior:
            overlaps.append(k)
        prior = max(prior, d)
        start.append(c - a)
        end.append(d - b)
        if b - a >= 1500:
            held.append(d - b)
        ious.append(max(0, min(b, d) - max(a, c)) / (max(b, d) - min(a, c)))
    order = [k for k in p if k in g] == [k for k in g if k in p]
    return {"gold_n": len(g), "matched_n": len(start), "coverage": len(start) / len(g),
            "onset": stat(start), "offset": stat(end), "held_offset": stat(held),
            "mean_iou_all_gold": round(sum(ious) / len(g), 5),
            "onset_within_150ms_all_gold": sum(abs(v) <= 150 for v in start) / len(g),
            "missing_ids": missing, "extra_ids": sorted(set(p) - set(g)), "text_mismatch_ids": changed,
            "invalid_ids": invalid, "overlap_ids": overlaps, "same_relative_order": order}
