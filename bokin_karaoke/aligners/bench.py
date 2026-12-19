"""K4 benchmark: each way of timing (M0 tapping, M1 imported marks, M1+ voice ends, M2 Whisper, M3 CTC) against a gold
standard a person made by ear and locked. Machine numbers only: whether a song can be sung along is for a listener.

Gold (`chot-chuan`): the tokens a person has listened to and locked (K, or Shift+K for a line), in the whole song or in
the probe segments; the rest of the scope is counted apart as unclear/unconfirmed. A model's output is never gold: a token
is only gold once a person locked it. The gold file is read-only and carries its own hash.

Thresholds (the plan's first values, to be changed after listening): coverage >= 98 %, onset |error| median <= 80 ms and
p90 <= 180 ms, end |error| p90 <= 250 ms, no structural error (order, jumps to another place, changed words).
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import statistics
import time
import unicodedata
from pathlib import Path

from ..core.store import ProjectStore

HELD_MS = 1500
JUMP_MS = 3000
IDLE_S = 120
LIMITS = {"coverage": 0.98, "onset_p50": 80, "onset_p90": 180, "end_p90": 250}

COLUMNS = ["bai", "doan", "cach", "tieng_chuan", "tieng_khong_ro", "bao_phu_pct", "dau_p50_ms", "dau_p90_ms",
           "dau_lech_co_dau_p50_ms", "dau_trong_150ms_pct", "duoi_p90_ms", "ngan_n", "ngan_duoi_p50_ms",
           "ngan_duoi_p90_ms", "sai_cau_truc", "tieng_phai_sua_tren_100", "may_giay", "ram_dinh_mb", "swap_mb",
           "phut_thao_tac", "ket_qua_may_do", "ghi_chu"]
ERR_COLUMNS = ["bai", "cach", "loai_loi", "so_tieng", "vi_du"]


class BenchError(Exception):
    pass


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def _tokens(p: dict) -> list[dict]:
    return [t for line in p["lines"] for t in line["tokens"]]


# --- probe segments ------------------------------------------------------------------------------------------------

def probe_segments(p: dict, *, length_ms: int = 20000) -> list[dict]:
    """Four 15-25 s stretches worth labelling (plan): the first entry, a breath or held line, the entry again after the
    longest instrumental gap, and the end. Times come from the project's current marks."""
    toks = [t for t in _tokens(p) if t.get("start_ms") is not None and t.get("end_ms") is not None]
    if len(toks) < 4:
        raise BenchError("dự án chưa đủ mốc để chọn đoạn thăm dò")
    dur = p["duration_ms"]
    segs: list[dict] = []

    def add(kind: str, centre_from: int, why: str):
        a = max(0, min(centre_from, dur - length_ms))
        b = min(dur, a + length_ms)
        for s in segs:
            if a < s["to_ms"] and s["from_ms"] < b:
                return False
        ids = [t["id"] for t in toks if a <= t["start_ms"] and t["end_ms"] <= b]
        if not ids:
            return False
        segs.append({"kind": kind, "from_ms": a, "to_ms": b, "ids": ids, "why": why})
        return True

    add("vào đầu", toks[0]["start_ms"] - 3000, f"tiếng đầu {toks[0]['id']}")
    gaps = sorted(((toks[i + 1]["start_ms"] - toks[i]["end_ms"], i + 1) for i in range(len(toks) - 1)), reverse=True)
    for g, i in gaps:
        if g >= 4000 and add("vào lại sau nhạc dạo", toks[i]["start_ms"] - 4000, f"nghỉ {g / 1000:.1f} s trước {toks[i]['id']}"):
            break
    for t in sorted(toks, key=lambda t: t["start_ms"] - t["end_ms"]):
        if add("ngân hoặc lấy hơi", t["start_ms"] - length_ms // 2, f"tiếng dài nhất {t['id']} {(t['end_ms'] - t['start_ms']) / 1000:.1f} s"):
            break
    add("đoạn cuối", toks[-1]["end_ms"] + 2000 - length_ms, f"tiếng cuối {toks[-1]['id']}")
    return sorted(segs, key=lambda s: s["from_ms"])


# --- gold ------------------------------------------------------------------------------------------------------------

def edit_minutes(folder: Path, upto_rev: int | None = None) -> dict:
    """A person's editing time from the save log: gaps between saves, each counted at most IDLE_S"""
    f = Path(folder) / "history" / "log.jsonl"
    if not f.is_file():
        return {"minutes": None, "saves": 0}
    rows = []
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if upto_rev is None or r.get("rev", 0) <= upto_rev:
            rows.append(r)
    ts = sorted(r["at"] for r in rows)
    active = sum(min(b - a, IDLE_S) for a, b in zip(ts, ts[1:]))
    return {"minutes": round(active / 60, 1), "saves": max(0, len(rows) - 1)}


def _digest(tokens: list[dict]) -> str:
    return hashlib.sha256(json.dumps(tokens, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def freeze_gold(folder: Path, by: str, *, checked_by: str = "", probe: bool = False, note: str = "") -> dict:
    """The locked tokens (in the probe segments when probe) as a read-only gold file in <folder>/chuan/"""
    if not by.strip():
        raise BenchError("ghi tên người đã nghe và đặt mốc chuẩn")
    folder = Path(folder)
    st = ProjectStore(folder)
    p = st.load()
    segs = None
    if probe:
        f = folder / "tham-do.json"
        if not f.is_file():
            raise BenchError("chưa chọn đoạn thăm dò: chạy lệnh tham-do trước")
        segs = json.loads(f.read_text(encoding="utf-8"))["segments"]
        scope = [i for s in segs for i in s["ids"]]
    else:
        scope = [t["id"] for t in _tokens(p)]
    idx = {t["id"]: t for t in _tokens(p)}
    gold, unclear = [], []
    for tid in scope:
        t = idx.get(tid)
        if t is None:
            unclear.append(tid)
        elif t.get("locked") and t.get("start_ms") is not None and t.get("end_ms") is not None:
            gold.append({"id": tid, "text": _nfc(t["text"]), "start_ms": t["start_ms"], "end_ms": t["end_ms"]})
        else:
            unclear.append(tid)
    if not gold:
        raise BenchError("chưa có tiếng nào đã nghe và khóa trong phạm vi chuẩn (K khóa tiếng, Shift+K khóa cả dòng)")
    gold.sort(key=lambda t: t["start_ms"])
    rec = {"kind": "bokin-karaoke-gold", "project_id": p["project_id"], "title": p.get("title"),
           "duration_ms": p["duration_ms"], "timebase": p.get("timebase", "backing_ms"), "revision": p["revision"],
           "timing_revision": p.get("timing_revision"),
           "backing_sha256": (p.get("assets", {}).get("backing") or {}).get("sha256"),
           "by": by.strip(), "checked_by": checked_by.strip(), "note": note, "at": time.strftime("%Y-%m-%d %H:%M:%S"),
           "scope": "tham-do" if probe else "ca-bai", "segments": segs, "tokens": gold, "unclear_ids": unclear,
           "edit": edit_minutes(folder, p["revision"]), "sha256": _digest(gold)}
    out = folder / "chuan"
    out.mkdir(exist_ok=True)
    f = out / f"chuan_r{p['revision']}_{time.strftime('%Y%m%d-%H%M%S')}.json"
    if f.exists():
        raise BenchError(f"đã có {f.name}")
    f.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.chmod(f, 0o444)
    return {**rec, "file": str(f)}


def load_gold(path: Path) -> dict:
    path = Path(path)
    if path.is_dir():
        files = sorted((path / "chuan").glob("chuan_*.json")) if (path / "chuan").is_dir() else []
        if not files:
            raise BenchError(f"{path} chưa có bản chuẩn (lệnh chot-chuan)")
        path = files[-1]
    g = json.loads(path.read_text(encoding="utf-8-sig"))
    if g.get("kind") != "bokin-karaoke-gold" and "lines" in g:  # a project whose locked tokens are the answer
        toks = sorted(({"id": t["id"], "text": _nfc(t["text"]), "start_ms": t["start_ms"], "end_ms": t["end_ms"]}
                       for t in _tokens(g) if t.get("locked") and t.get("start_ms") is not None
                       and t.get("end_ms") is not None), key=lambda t: t["start_ms"])
        g = {"kind": "bokin-karaoke-gold", "project_id": g["project_id"], "title": g.get("title"),
             "duration_ms": g["duration_ms"], "by": f"tiếng đã khóa trong {path.name}", "scope": "ca-bai",
             "segments": None, "tokens": toks, "unclear_ids": [t["id"] for t in _tokens(g) if not t.get("locked")],
             "edit": None, "sha256": _digest(toks)}
    if g.get("kind") != "bokin-karaoke-gold":
        raise BenchError(f"{path.name} không phải bản chuẩn")
    if _digest(g["tokens"]) != g.get("sha256"):
        raise BenchError(f"{path.name} đã bị sửa sau khi chốt: không dùng")
    g["file"] = str(path)
    return g


# --- measuring -------------------------------------------------------------------------------------------------------

def _p(values: list[float], q: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    return v[max(0, math.ceil(len(v) * q) - 1)]


def measure(gold: dict, pred: dict[str, dict], ids: list[str] | None = None) -> dict:
    """pred: {id: {text, start_ms, end_ms}}. Every gold token stays in the denominator (missing ones too)."""
    g = [t for t in gold["tokens"] if ids is None or t["id"] in ids]
    dur = gold["duration_ms"]
    classes: dict[str, list[str]] = {}

    def mark(kind: str, tid: str):
        classes.setdefault(kind, []).append(tid)

    on, off, held, ok_ids = [], [], [], []
    last = -1
    for t in g:
        u = pred.get(t["id"])
        if u is None or u.get("start_ms") is None or u.get("end_ms") is None:
            mark("thiếu mốc", t["id"])
            continue
        if _nfc(u.get("text", t["text"])) != t["text"]:
            mark("đổi chữ", t["id"])
            continue
        a, b = int(u["start_ms"]), int(u["end_ms"])
        if not (0 <= a < b <= dur):
            mark("mốc sai", t["id"])
            continue
        if a < last:
            mark("đảo thứ tự", t["id"])
        last = max(last, a)
        d0, d1 = a - t["start_ms"], b - t["end_ms"]
        on.append(d0)
        off.append(d1)
        if t["end_ms"] - t["start_ms"] >= HELD_MS:
            held.append(d1)
            if abs(d1) > 250:
                mark("đuôi ngân sớm >250 ms" if d1 < 0 else "đuôi ngân muộn >250 ms", t["id"])
        elif abs(d1) > 250:
            mark("đuôi lệch >250 ms", t["id"])
        if abs(d0) > JUMP_MS:
            mark("nhảy chỗ >3 s", t["id"])
        elif abs(d0) > 500:
            mark("đầu lệch >500 ms", t["id"])
        elif abs(d0) > 150:
            mark("đầu lệch 150-500 ms", t["id"])
        ok_ids.append(t["id"])
    n = len(g)
    absn = [abs(x) for x in on]
    structural = sum(len(classes.get(k, [])) for k in ("đảo thứ tự", "nhảy chỗ >3 s", "đổi chữ"))
    to_fix = {i for k, v in classes.items() for i in v}
    m = {"gold_n": n, "matched": len(on), "coverage": len(on) / n if n else None,
         "onset_p50": statistics.median(absn) if absn else None, "onset_p90": _p(absn, .9),
         "onset_signed_p50": statistics.median(on) if on else None,
         "onset_within_150": sum(x <= 150 for x in absn) / n if n else None,
         "end_p90": _p([abs(x) for x in off], .9), "held_n": len(held),
         "held_end_p50": statistics.median([abs(x) for x in held]) if held else None,
         "held_end_p90": _p([abs(x) for x in held], .9), "structural": structural,
         "to_fix_per_100": round(100 * len(to_fix) / n, 1) if n else None, "classes": classes}
    fails = []
    if m["coverage"] is None or m["coverage"] < LIMITS["coverage"]:
        fails.append("bao phủ")
    if m["onset_p50"] is None or m["onset_p50"] > LIMITS["onset_p50"]:
        fails.append("đầu p50")
    if m["onset_p90"] is None or m["onset_p90"] > LIMITS["onset_p90"]:
        fails.append("đầu p90")
    if m["end_p90"] is None or m["end_p90"] > LIMITS["end_p90"]:
        fails.append("đuôi p90")
    if structural:
        fails.append("sai cấu trúc")
    m["verdict"] = "đạt ngưỡng máy đo" if not fails else "chưa đạt: " + ", ".join(fails)
    return m


def from_project(p: dict) -> dict[str, dict]:
    return {t["id"]: {"text": _nfc(t["text"]), "start_ms": t.get("start_ms"), "end_ms": t.get("end_ms")} for t in _tokens(p)}


def with_proposals(base: dict, proposal: dict) -> dict[str, dict]:
    """A method's result: the base marks with the proposal's tokens replaced"""
    out = from_project(base)
    for tid, pr in (proposal.get("proposals") or {}).items():
        if tid in out:
            out[tid] = {"text": out[tid]["text"], "start_ms": pr["start_ms"], "end_ms": pr["end_ms"]}
    return out


def only_proposals(base: dict, proposal: dict) -> dict[str, dict]:
    """What the machine itself gave: a token it did not propose (dropped, or never found) has no time"""
    out = from_project(base)
    got = proposal.get("proposals") or {}
    return {tid: ({"text": t["text"], "start_ms": got[tid]["start_ms"], "end_ms": got[tid]["end_ms"]} if tid in got
                  else {"text": t["text"], "start_ms": None, "end_ms": None}) for tid, t in out.items()}


def _fmt(v, pct=False):
    if v is None:
        return "chưa đo"
    if pct:
        return f"{100 * v:.1f}"
    return f"{v:.0f}" if isinstance(v, float) else str(v)


def rows_for(song: str, gold: dict, method: str, pred: dict[str, dict], meta: dict | None = None) -> tuple[list[dict], list[dict]]:
    meta = meta or {}
    rows, errs = [], []
    parts = [("cả phạm vi chuẩn", None)]
    for s in gold.get("segments") or []:
        parts.append((f"{s['kind']} {s['from_ms'] / 1000:.0f}-{s['to_ms'] / 1000:.0f} s", s["ids"]))
    for name, ids in parts:
        m = measure(gold, pred, ids)
        rows.append({
            "bai": song, "doan": name, "cach": method, "tieng_chuan": m["gold_n"],
            "tieng_khong_ro": len(gold.get("unclear_ids") or []) if ids is None else "",
            "bao_phu_pct": _fmt(m["coverage"], True), "dau_p50_ms": _fmt(m["onset_p50"]),
            "dau_p90_ms": _fmt(m["onset_p90"]), "dau_lech_co_dau_p50_ms": _fmt(m["onset_signed_p50"]),
            "dau_trong_150ms_pct": _fmt(m["onset_within_150"], True), "duoi_p90_ms": _fmt(m["end_p90"]),
            "ngan_n": m["held_n"], "ngan_duoi_p50_ms": _fmt(m["held_end_p50"]), "ngan_duoi_p90_ms": _fmt(m["held_end_p90"]),
            "sai_cau_truc": m["structural"], "tieng_phai_sua_tren_100": _fmt(m["to_fix_per_100"]),
            "may_giay": _fmt(meta.get("seconds")) if ids is None else "",
            "ram_dinh_mb": _fmt(meta.get("ram_mb")) if ids is None else "",
            "swap_mb": _fmt(meta.get("swap_mb")) if ids is None else "",
            "phut_thao_tac": _fmt(meta.get("minutes")) if ids is None else "",
            "ket_qua_may_do": m["verdict"], "ghi_chu": meta.get("note", "") if ids is None else ""})
        if ids is None:
            for kind, tids in sorted(m["classes"].items()):
                errs.append({"bai": song, "cach": method, "loai_loi": kind, "so_tieng": len(tids),
                             "vi_du": " ".join(tids[:6])})
    return rows, errs


def append_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    """Add rows (a header first when the file is new); never rewrites earlier rows"""
    path = Path(path)
    new = not path.is_file() or path.stat().st_size == 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        if new:
            w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in columns})


# --- a whole benchmark ------------------------------------------------------------------------------------------------

def run(folder: Path, *, gold: Path | None = None, methods: list[str] = ("M1",), extra: dict[str, Path] | None = None,
        out_dir: Path | None = None, song: str | None = None, models_root: Path | None = None, threads: int = 2,
        limit_mb: int | None = None, python: str | None = None, log=None) -> dict:
    """Every method from the project's imported marks against the gold; rows added to benchmark.csv and
    benchmark-loi.csv. A method that fails (no model, no memory) gets a row saying so, the others go on."""
    from . import run as arun
    folder = Path(folder)
    g = load_gold(gold or folder)
    st = ProjectStore(folder)
    cur = st.load()
    if g["project_id"] != cur["project_id"] or g["duration_ms"] != cur["duration_ms"]:
        raise BenchError("bản chuẩn của dự án khác (mã dự án hoặc thời lượng khác)")
    imp = st.imported()
    if imp is None:
        raise BenchError("dự án không còn bản nhập ban đầu (history/import.json.gz)")
    song = song or cur.get("title") or folder.name
    out_dir = Path(out_dir or folder / "do-can")
    rows, errs, done = [], [], []
    for m in methods:
        if log:
            log(f"đo {m}")
        meta: dict = {}
        try:
            if m == "M1":
                pred = from_project(imp)
                meta = {"minutes": (g.get("edit") or {}).get("minutes"),
                        "note": "mốc nhập; phút thao tác: người sửa từ mốc nhập tới bản chuẩn (nhật ký lưu)"}
            else:
                kw = {"limit_mb": limit_mb} if limit_mb else {}
                prop = arun.propose(folder, m, mode="all", base=imp, models_root=models_root, threads=threads,
                                    python=python, **kw)
                meta = {"seconds": prop.get("wall_seconds") or prop.get("seconds"),
                        "ram_mb": prop.get("peak_rss_mb_seen") or prop.get("peak_rss_mb"), "swap_mb": prop.get("swap_mb_seen"),
                        "note": f"đề xuất {prop.get('proposed')} tiếng, thiếu {len(prop.get('missing') or {})}"}
                if prop.get("error"):
                    raise BenchError(prop["error"])
                pred = with_proposals(imp, prop)
                if m != "duoi":  # a model is measured on what it gave itself, then as used (its gaps keep M1)
                    alone = dict(meta, note=meta["note"] + "; chỉ tiếng máy đề xuất, tiếng còn lại tính là thiếu")
                    r, e = rows_for(song, g, m, only_proposals(imp, prop), alone)
                    rows += r
                    errs += e
                    done.append({"method": m, "verdict": r[0]["ket_qua_may_do"], "row": r[0]})
                    meta = {"note": "đề xuất của máy trên mốc nhập: tiếng máy không đề xuất giữ mốc M1"}
                    m = m + "+M1"
                else:
                    meta["note"] = "M1 + đuôi theo năng lượng giọng; " + meta["note"]
        except (BenchError, arun.AlignError, OSError, ValueError) as e:
            rows.append({"bai": song, "doan": "cả phạm vi chuẩn", "cach": m, "ket_qua_may_do": "không chạy được",
                         "ghi_chu": str(e)[:300], **{k: v for k, v in (("may_giay", _fmt(meta.get("seconds"))),
                                                                      ("ram_dinh_mb", _fmt(meta.get("ram_mb")))) if meta}})
            done.append({"method": m, "error": str(e)})
            continue
        r, e = rows_for(song, g, m, pred, meta)
        rows += r
        errs += e
        done.append({"method": m, "verdict": r[0]["ket_qua_may_do"], "row": r[0]})
    for name, path in (extra or {}).items():
        path = Path(path)
        if path.is_dir():
            pred = from_project(ProjectStore(path).load())
        else:
            d = json.loads(path.read_text(encoding="utf-8"))
            pred = with_proposals(imp, d) if "proposals" in d else from_project(d)
        r, e = rows_for(song, g, name, pred, {"note": f"từ {path.name}"})
        rows += r
        errs += e
        done.append({"method": name, "verdict": r[0]["ket_qua_may_do"], "row": r[0]})
    append_csv(out_dir / "benchmark.csv", rows, COLUMNS)
    append_csv(out_dir / "benchmark-loi.csv", errs, ERR_COLUMNS)
    return {"gold": g["file"], "gold_tokens": len(g["tokens"]), "unclear": len(g.get("unclear_ids") or []),
            "csv": str(out_dir / "benchmark.csv"), "errors_csv": str(out_dir / "benchmark-loi.csv"), "methods": done}
