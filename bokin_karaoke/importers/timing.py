"""Times from elsewhere onto the approved lyrics: Suno's word times, LRC, another project's JSON, beats.

Every import is a plan first (what each token would get, what does not match), then applied once: the source's own times
are kept on the token (`src`), the clock map is written with the batch, locked tokens are never touched, the approved text
is never changed. Units are never guessed silently: a key that does not say seconds or milliseconds is reported.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..core.clock import ClockMap
from ..core.model import all_tokens, bump, now_iso
from ..core.seqalign import align, stats
from ..core.text import nfc, tokenize


class ImportError_(ValueError):
    pass


@dataclass
class Word:
    text: str
    start_ms: int | None
    end_ms: int | None
    line_start: bool = False
    group: int | None = None  # several syllables that came as one word
    group_size: int = 1
    reasons: list[str] = field(default_factory=list)


@dataclass
class Plan:
    kind: str
    file: str | None
    sha256: str | None
    unit: str
    clock: dict
    words: list[Word]
    proposals: dict  # token id -> {"start_ms", "end_ms", "src": {...}, "reasons": [...], "match": kind}
    extras: list[dict]  # words of the source with no token: {"text", "start_ms", "after_token"}
    stats: dict
    notes: list[str]
    trust: str  # "take" (this performance) | "hint" (another performance: not trusted)

    def summary(self) -> dict:
        timed = sum(1 for v in self.proposals.values() if v["start_ms"] is not None and v["end_ms"] is not None)
        return {"kind": self.kind, "file": self.file, "unit": self.unit, "clock": self.clock, "trust": self.trust,
                "tokens_with_times": timed, "tokens": len(self.proposals), "stats": self.stats,
                "extras": self.extras[:50], "notes": self.notes}


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


_TAG = re.compile(r"\[[^\]]*\]")


def _seconds_or_ms(entry: dict, duration_ms: int | None) -> tuple[float | None, float | None, str]:
    for a, b, unit in (("start_s", "end_s", "s"), ("startS", "endS", "s"), ("start_ms", "end_ms", "ms"),
                       ("startMs", "endMs", "ms")):
        if a in entry or b in entry:
            k = 1000.0 if unit == "s" else 1.0
            sa, sb = entry.get(a), entry.get(b)
            return (None if sa is None else float(sa) * k, None if sb is None else float(sb) * k, unit)
    if "start" in entry or "end" in entry:
        sa, sb = entry.get("start"), entry.get("end")
        return (sa, sb, "?")
    return None, None, "?"


def suno_rows(path: Path, duration_ms: int | None = None) -> tuple[list[dict], str, list[str]]:
    """Suno's word list as read (`{"words": [{"word", "start_s", "end_s"}...]}` or a list): each row's raw text and its
    times in ms, the unit found (never guessed silently: a guess is a note)."""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    rows = data.get("words") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        rows = data.get("aligned_words") or data.get("alignedWords") or []
    notes, units = [], set()
    raw_vals = []
    for e in rows:
        a, b, unit = _seconds_or_ms(e, duration_ms)
        units.add(unit)
        raw_vals.append((a, b))
    unit = "ms" if units == {"ms"} else "s" if units == {"s"} else "?"
    if unit == "?":
        vals = [x for ab in raw_vals for x in ab if x is not None]
        if duration_ms and vals and max(vals) > duration_ms / 1000 * 2:
            unit, k = "ms (đoán từ độ lớn)", 1.0
        else:
            unit, k = "s (đoán từ độ lớn)", 1000.0
        notes.append(f"tệp không ghi đơn vị thời gian: {unit}; kiểm lại một chỗ bằng tai")
        raw_vals = [(None if a is None else a * k, None if b is None else b * k) for a, b in raw_vals]
    out = [{"text": str(e.get("word") or e.get("text") or ""), "start_ms": None if a is None else int(round(a)),
            "end_ms": None if b is None else int(round(b)), "success": e.get("success") is not False}
           for e, (a, b) in zip(rows, raw_vals)]
    return out, unit, notes


def read_suno_words(path: Path, duration_ms: int | None = None) -> tuple[list[Word], str, list[str]]:
    """Suno's word times as words. A word may carry a section tag and a newline ("[Chorus]\\nEm"); the tag is dropped from
    the words, the newline marks a line start. A word holding several syllables keeps its span on the group: the first
    syllable gets the start, the last the end, the middle ones nothing."""
    rows, unit, notes = suno_rows(path, duration_ms)
    words = []
    gid = 0
    prev_newline = True  # the first word starts a line
    for e in rows:
        raw = _TAG.sub(" ", e["text"])
        letters = [i for i, c in enumerate(raw) if c.isalnum()]
        if not letters:
            prev_newline = prev_newline or "\n" in raw
            continue
        line_start = prev_newline or "\n" in raw[: letters[0]]
        prev_newline = "\n" in raw[letters[-1]:]
        text = nfc(raw)
        sylls = tokenize(text)
        if not sylls:
            continue
        ai, bi = e["start_ms"], e["end_ms"]
        reasons = []
        if not e["success"]:
            reasons.append("Suno báo căn chữ này không thành công")
        if len(sylls) == 1:
            words.append(Word(sylls[0], ai, bi, line_start, reasons=reasons))
        else:
            gid += 1
            for k, s in enumerate(sylls):
                words.append(Word(s, ai if k == 0 else None, bi if k == len(sylls) - 1 else None, line_start and k == 0,
                                  gid, len(sylls), reasons + [f"Suno gộp {len(sylls)} tiếng thành một: đặt lại đầu/đuôi"]))
    return words, unit, notes


_LRC_TIME = re.compile(r"\[(\d+):(\d+(?:[.:]\d+)?)\]")
_LRC_WORD = re.compile(r"<(\d+):(\d+(?:[.:]\d+)?)>")


def _lrc_ms(m: str, s: str) -> int:
    return int(round((int(m) * 60 + float(s.replace(":", "."))) * 1000))


def read_lrc(path: Path) -> tuple[list[Word], str, list[str]]:
    """LRC by line ([mm:ss.xx]) or enhanced by word (<mm:ss.xx>). LRC has no end of a syllable: ends stay empty."""
    words, notes = [], []
    offset = 0
    for raw in Path(path).read_text(encoding="utf-8-sig").splitlines():
        mo = re.match(r"\[offset:\s*([+-]?\d+)\]", raw.strip(), re.I)
        if mo:
            offset = int(mo.group(1))
            notes.append(f"LRC có offset {offset} ms (đã tính: lời sớm hơn khi offset dương)")
            continue
        times = _LRC_TIME.findall(raw)
        if not times:
            continue
        text = _LRC_TIME.sub("", raw)
        if _LRC_WORD.search(text):
            parts = re.split(r"(<\d+:\d+(?:[.:]\d+)?>)", text)
            at, first = None, True
            for part in parts:
                mw = _LRC_WORD.fullmatch(part.strip()) if part.strip() else None
                if mw:
                    at = _lrc_ms(*mw.groups()) - offset
                    continue
                for k, s in enumerate(tokenize(part)):
                    words.append(Word(s, at if k == 0 else None, None, first, reasons=["LRC không có đuôi tiếng"]))
                    first = False
                    at = None
        else:
            for tm in times[:1]:
                start = _lrc_ms(*tm) - offset
                for k, s in enumerate(tokenize(text)):
                    words.append(Word(s, start if k == 0 else None, None, k == 0,
                                      reasons=["LRC theo câu: chỉ có đầu câu"]))
            if len(times) > 1:
                notes.append("dòng LRC có nhiều mốc (câu lặp): chỉ dùng mốc đầu; kiểm lượt lặp")
    return words, "ms", notes


def read_project_timing(path: Path) -> tuple[list[Word], str, list[str]]:
    """Times of another karaoke project (schema 1 or 2): its tokens in order, as a hint."""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if data.get("timebase") not in (None, "backing_ms"):
        raise ImportError_(f"gốc thời gian {data.get('timebase')!r} không phải backing_ms")
    words = []
    for line in data.get("lines", []):
        for k, t in enumerate(line.get("tokens", [])):
            words.append(Word(nfc(t["text"]), t.get("start_ms"), t.get("end_ms"), k == 0))
    return words, "ms", [f"từ dự án {data.get('project_id')!r}, bản {data.get('revision')}"]


def detect_kind(path: Path) -> str:
    p = Path(path)
    if p.suffix.lower() == ".lrc":
        return "lrc"
    if p.suffix.lower() == ".json":
        try:
            data = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return "unknown"
        if isinstance(data, dict) and "lines" in data and "timebase" in data:
            return "project"
        if isinstance(data, dict) and ("words" in data or "aligned_words" in data or "alignedWords" in data):
            return "suno-words"
        if isinstance(data, list) and data and isinstance(data[0], dict) and ("word" in data[0]):
            return "suno-words"
    return "unknown"


def read_any(path: Path, duration_ms: int | None = None) -> tuple[str, list[Word], str, list[str]]:
    kind = detect_kind(path)
    if kind == "suno-words":
        return (kind, *read_suno_words(path, duration_ms))
    if kind == "lrc":
        return (kind, *read_lrc(path))
    if kind == "project":
        return (kind, *read_project_timing(path))
    raise ImportError_(f"không nhận ra dạng mốc lời của {Path(path).name}")


OVERLAP_NOTE_MS = 80
TEMP_REASON = "mốc tạm"
BOUNDARY_REASON = f"{TEMP_REASON}: ranh giới với tiếng trước"  # the end of the token before is as unsure as this start


def fill_gaps(p: dict, proposals: dict[str, dict], min_ms: int = 80) -> int:
    """Inside a line, a run of syllables missing a start or an end (a merged word, a word the source left out) between
    two known times gets that span shared evenly, marked as temporary. Nothing is guessed at a line's edges."""
    filled = 0
    for line in p["lines"]:
        ids = [t["id"] for t in line["tokens"]]
        props = [proposals.get(i) for i in ids]
        i = 0
        while i < len(ids):
            pr = props[i]
            if pr is not None and pr["start_ms"] is not None and pr["end_ms"] is not None:
                i += 1
                continue
            j = i  # the run [i, j]: tokens lacking a time
            while j + 1 < len(ids) and not (props[j + 1] is not None and props[j + 1]["start_ms"] is not None
                                            and props[j + 1]["end_ms"] is not None):
                j += 1
            first, last = props[i], props[j]
            if first is not None and first["start_ms"] is not None:
                low = first["start_ms"]
            elif i > 0 and props[i - 1] is not None:
                low = props[i - 1]["end_ms"]
            else:
                low = None
            if last is not None and last["end_ms"] is not None:
                high = last["end_ms"]
            elif j + 1 < len(ids) and props[j + 1] is not None:
                high = props[j + 1]["start_ms"]
            else:
                high = None
            k = j - i + 1
            if low is not None and high is not None and high - low >= min_ms * k and all(x is not None for x in props[i:j + 1]):
                step = (high - low) / k
                for n, x in enumerate(props[i:j + 1]):
                    a, b = int(round(low + n * step)), int(round(low + (n + 1) * step))
                    if x["start_ms"] is None or x["end_ms"] is None:
                        x["start_ms"] = x["start_ms"] if x["start_ms"] is not None else a
                        x["end_ms"] = x["end_ms"] if x["end_ms"] is not None else b
                        if x["end_ms"] <= x["start_ms"]:
                            x["start_ms"], x["end_ms"] = a, b
                        x["reasons"].append(f"{TEMP_REASON}: chia đều {k} tiếng trong {high - low} ms, nghe kiểm")
                        filled += 1
            i = j + 1
    return filled


def plan(p: dict, words: list[Word], *, kind: str, clock: ClockMap | None = None, file: Path | None = None,
         unit: str = "ms", notes: list[str] | None = None, trust: str = "take", same_ids: bool = False) -> Plan:
    """What each token of p would get from these words (by ordered alignment of the texts, or by ID for same_ids)."""
    clock = clock or ClockMap.identity()
    toks = [t for _, t in all_tokens(p)]
    proposals: dict[str, dict] = {}
    extras: list[dict] = []
    notes = list(notes or [])
    pairs = align([t["text"] for t in toks], [w.text for w in words])
    st = stats(pairs)
    last_tok = None
    for pr in pairs:
        if pr.ours is None:
            w = words[pr.theirs]
            ms = clock.map_point(w.start_ms) if w.start_ms is not None else None
            extras.append({"text": w.text, "start_ms": ms, "after_token": last_tok})
            continue
        t = toks[pr.ours]
        last_tok = t["id"]
        if pr.theirs is None:
            proposals[t["id"]] = {"start_ms": None, "end_ms": None, "src": None, "match": "missing",
                                  "reasons": ["nguồn không có tiếng này (thiếu tiếng): bấm tay"]}
            continue
        w = words[pr.theirs]
        reasons = list(w.reasons)
        if pr.kind == "diacritic":
            reasons.append(f"nguồn ghi '{w.text}', lời duyệt '{t['text']}' (khác dấu): nghe kiểm, không đổi lời")
        elif pr.kind == "other":
            reasons.append(f"nguồn ghi '{w.text}', lời duyệt '{t['text']}' (khác chữ): nghe kiểm")
        a = b = None
        if w.start_ms is not None and w.end_ms is not None:
            a, b, why = clock.map_span(w.start_ms, w.end_ms)
            reasons += why
        else:
            if w.start_ms is not None:
                a, _, why = clock.map_span(w.start_ms, w.start_ms + 1)
                reasons += why
            if w.end_ms is not None:
                _, b, why = clock.map_span(max(w.end_ms - 1, 0), w.end_ms)
                reasons += why
        if trust == "hint":
            reasons.append("mốc từ lần hát khác: gợi ý, chưa tin cậy")
        proposals[t["id"]] = {"start_ms": a, "end_ms": b, "src": {"start_ms": w.start_ms, "end_ms": w.end_ms, "text": w.text},
                              "match": pr.kind, "reasons": reasons}
    # adjacent extras between tokens: tell where ("ơi" sung after a token)
    for e in extras:
        if e["after_token"] and e["after_token"] in proposals:
            proposals[e["after_token"]]["reasons"].append(f"nguồn có thêm '{e['text']}' sau tiếng này: hiện hay bỏ?")
    # keep the order: an end past the next start is cut back and marked (the start is never moved)
    order = [t["id"] for t in toks]
    prev = None
    for tid in order:
        pr = proposals.get(tid)
        if pr is None or pr["start_ms"] is None:
            continue
        if prev is not None and prev["end_ms"] is not None and prev["end_ms"] > pr["start_ms"]:
            if prev["end_ms"] - pr["start_ms"] > OVERLAP_NOTE_MS:  # a few ms over is the source's rounding
                prev["reasons"].append(f"chồng mốc: đuôi cắt từ {prev['end_ms']} về {pr['start_ms']} ms")
            prev["end_ms"] = pr["start_ms"]
        if prev is not None and prev["start_ms"] is not None and pr["start_ms"] < prev["start_ms"]:
            pr["reasons"].append("đảo thứ tự so với tiếng trước: kiểm lượt lặp")
        if pr["end_ms"] is not None and pr["end_ms"] <= pr["start_ms"]:
            pr["reasons"].append("đuôi không sau đầu: bỏ đuôi")
            pr["end_ms"] = None
        prev = pr
    filled = fill_gaps(p, proposals)
    if filled:
        notes.append(f"{filled} tiếng có mốc tạm chia đều giữa hai tiếng có mốc (tiếng gộp, tiếng thiếu): nghe kiểm")
    if st["missing"]:
        notes.append(f"{st['missing']} tiếng của lời duyệt không có trong nguồn")
    if st["extra"]:
        notes.append(f"nguồn có {st['extra']} tiếng không có trong lời duyệt (hát thêm, tiếng đệm?)")
    sha = _sha(file) if file else None
    return Plan(kind, str(file) if file else None, sha, unit, clock.as_dict(), words, proposals, extras, st, notes, trust)


def apply(p: dict, pl: Plan, *, only_ids: set[str] | None = None, source: str | None = None) -> dict:
    """The plan onto p, once: unlocked tokens only, times and the source's own times, reasons added; a batch record."""
    batch_id = f"imp{len(p.get('imports', [])) + 1:03d}-{time.strftime('%H%M%S')}"
    src_name = source or {"suno-words": "suno", "lrc": "lrc", "project": "import"}.get(pl.kind, "import")
    changed, skipped_locked = 0, 0
    for _, t in all_tokens(p):
        prop = pl.proposals.get(t["id"])
        if prop is None or (only_ids is not None and t["id"] not in only_ids):
            continue
        if t.get("locked"):
            skipped_locked += 1
            continue
        t["start_ms"], t["end_ms"] = prop["start_ms"], prop["end_ms"]
        t["source"] = src_name
        t["src"] = {**(prop["src"] or {}), "batch": batch_id}
        t["review_reasons"] = [r for r in t.get("review_reasons", []) if not r.startswith(("nguồn", "Suno", "LRC", "chồng mốc",
                                                                                           "mốc từ lần", "cần kiểm cắt", TEMP_REASON,
                                                                                           "đảo thứ tự", "đuôi không"))]
        t["review_reasons"] += prop["reasons"]
        changed += 1
    rec = {"id": batch_id, "kind": pl.kind, "file": Path(pl.file).name if pl.file else None, "sha256": pl.sha256,
           "unit": pl.unit, "clock": pl.clock, "trust": pl.trust, "applied_at": now_iso(), "changed": changed,
           "skipped_locked": skipped_locked, "stats": pl.stats, "extras": pl.extras[:200], "notes": pl.notes}
    p.setdefault("imports", []).append(rec)
    bump(p, timing=True)
    return rec


def read_beats(path: Path) -> tuple[list[int], str]:
    """Beats in ms from a BOKIN timeline.json ("beats": [s]) or Suno's analysis ("beats": [{"time_s"}])"""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    beats = data.get("beats") if isinstance(data, dict) else data
    out = []
    for b in beats or []:
        if isinstance(b, dict):
            v = b.get("time_s", b.get("time"))
            if v is None and "time_ms" in b:
                out.append(int(b["time_ms"]))
                continue
            out.append(int(round(float(v) * 1000)))
        else:
            out.append(int(round(float(b) * 1000)))
    kind = "suno-analysis" if isinstance(beats, list) and beats and isinstance(beats[0], dict) else "timeline"
    return sorted(out), kind
