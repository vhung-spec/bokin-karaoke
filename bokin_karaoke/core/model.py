"""The karaoke project: one JSON file is the only source of the lyric times (never a second copy in a database).

Contract (schema 2; schema 1 is the starter kit's demo.json and is migrated on load, never written back as 1):

- Times are integer milliseconds from the first sample of the backing track that is exported (`timebase: backing_ms`).
  A token's span is [start_ms, end_ms): start included, end excluded. A draft may hold null for a time not known yet; an
  official export refuses any null.
- IDs belong to the sung performance: a token keeps its ID when its text is corrected or it moves to another line. Every
  repetition of a chorus has IDs of its own.
- Three kinds of line time are kept apart: `show_ms` (the singer can read it), the tokens' `start_ms..end_ms` (the sweep,
  following the voice) and `hide_ms` (the row is cleared). null show/hide/slot mean "computed by the layout" (layout.py).
- Imported times keep the source's own times (`src`) and the clock map applied once at import (`imports[]`); opening a
  project again never applies a shift again.
"""

from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import time
from pathlib import Path

from .text import ParsedLyrics, nfc, parse_lyrics

SCHEMA = 2
SOURCES = ("manual", "import", "ai", "suno", "lrc", "tap")
ROLES = ("backing", "vocal_guide", "mix", "lyrics", "timing", "beats", "background", "logo")
ROLE_NAMES = {
    "backing": "Nhạc đệm xuất", "vocal_guide": "Giọng để căn", "mix": "Bản có giọng", "lyrics": "Lời chuẩn",
    "timing": "Mốc lời", "beats": "Phách", "background": "Ảnh hoặc video nền", "logo": "Logo",
}

DEFAULT_SETTINGS = {
    "lead_ms": 1800,  # read-ahead aimed at before a line's first token (plan: 1.2-2.5 s)
    "min_lead_ms": 1200,
    "max_lead_ms": 2500,
    "tail_ms": 400,  # a line stays after its last token (plan: 0.25-0.6 s if there is room)
    "min_tail_ms": 250,
    "row_gap_ms": 80,  # between one line leaving a row and the next appearing there
    "interlude_ms": 2000,  # both rows empty this long: "NHẠC DẠO" label
    "countin": True,
    "countin_gap_ms": 4000,  # no singing this long before an entry: a count-in there (needs checked beats)
    "countin_guard_ms": 150,  # a count-in tick at least this long before the entry
    "split_gap_ms": 350,  # a breath at least this long is a place to split an over-long line
}


class ProjectError(ValueError):
    pass


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def slug(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFD", nfc(s)).replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return s or "bai"


def new_project(title: str, *, project_id: str | None = None, key_label: str = "", duration_ms: int | None = None,
                template: str = "moon-v1") -> dict:
    return {
        "schema_version": SCHEMA,
        "project_id": project_id or f"{slug(title)}-{time.strftime('%Y%m%d%H%M%S')}",
        "revision": 0,
        "timing_revision": 0,
        "title": nfc(title),
        "key_label": nfc(key_label),
        "genre_label": "BOLERO",
        "duration_ms": duration_ms,
        "timebase": "backing_ms",
        "template": template,
        "song": {"song_id": None, "arrangement_id": None, "release_id": None, "recording_id": None, "key_id": None},
        "assets": {},
        "sync": {},
        "lyrics_raw": "",
        "sections": [],
        "lines": [],
        "countins": [],
        "countins_auto": True,
        "beats_ms": [],
        "imports": [],
        "settings": dict(DEFAULT_SETTINGS),
        "approved_by": None,
        "listening": None,  # a listener's verdict on a timing revision (validate.listening_status)
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }


def migrate(p: dict) -> dict:
    """Any known schema to the current one, as a new dict (the input is not changed)"""
    p = copy.deepcopy(p)
    v = p.get("schema_version")
    if v == SCHEMA:
        for k, d in new_project("x").items():
            if k not in p:
                p[k] = copy.deepcopy(d)
        for k, d in DEFAULT_SETTINGS.items():
            p["settings"].setdefault(k, d)
        return p
    if v != 1:
        raise ProjectError(f"không đọc được phiên bản dữ liệu {v!r}")
    out = new_project(p.get("title", ""), project_id=p.get("project_id"), key_label=p.get("key_label", ""),
                      duration_ms=p.get("duration_ms"), template=p.get("template", "moon-v1"))
    out["revision"] = p.get("revision", 0)
    out["timebase"] = p.get("timebase", "backing_ms")
    assets = p.get("assets", {})
    roles = {"backing": "backing", "background": "background", "vocal": "vocal_guide", "mix": "mix"}
    for k, path in assets.items():
        if k in roles and isinstance(path, str):
            out["assets"][roles[k]] = {"path": path}
    out["lines"] = p.get("lines", [])
    out["countins"] = p.get("countins", [])
    out["countins_auto"] = False  # hand-placed in the starter kit
    out["migrated_from"] = 1
    return out


def load(path: Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    return migrate(data)


def dumps(p: dict) -> str:
    return json.dumps(p, ensure_ascii=False, indent=1) + "\n"


def save_atomic(path: Path, p: dict, keep_backup: bool = True) -> None:
    """Write to a temporary file in the same folder, flush it to disk, keep the previous file as .bak, then replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = dumps(p).encode("utf-8")
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        if keep_backup and path.exists():
            bak = path.with_suffix(path.suffix + ".bak")
            try:
                os.replace(path, bak)
            except OSError:
                pass
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# --- finding things -----------------------------------------------------------------------------------------------------

def all_tokens(p: dict):
    for line in p["lines"]:
        for t in line["tokens"]:
            yield line, t


def token_index(p: dict) -> dict[str, tuple[dict, dict]]:
    return {t["id"]: (line, t) for line, t in all_tokens(p)}


def line_index(p: dict) -> dict[str, dict]:
    return {line["id"]: line for line in p["lines"]}


def used_ids(p: dict) -> set[str]:
    ids = {line["id"] for line in p["lines"]}
    ids |= {t["id"] for _, t in all_tokens(p)}
    ids |= {c["id"] for c in p.get("countins", [])}
    return ids


def unique_id(p: dict, base: str, taken: set[str] | None = None) -> str:
    taken = used_ids(p) if taken is None else taken
    if base not in taken:
        taken.add(base)
        return base
    n = 2
    while f"{base}_{n}" in taken:
        n += 1
    taken.add(f"{base}_{n}")
    return f"{base}_{n}"


def new_token(tid: str, text: str, reasons: list[str] | None = None) -> dict:
    return {"id": tid, "text": nfc(text), "start_ms": None, "end_ms": None, "source": "manual", "locked": False,
            "spoken_form": None, "confidence": None, "review_reasons": list(reasons or [])}


def lines_from_lyrics(parsed: ParsedLyrics, taken: set[str] | None = None, start: int = 1) -> tuple[list[dict], list[dict]]:
    """Parsed lyrics to project lines (no times yet) and sections. IDs L01, L01T01..."""
    taken = set() if taken is None else taken
    lines, sections = [], []
    section_ids: dict[int, str] = {}
    for k, s in enumerate(parsed.sections, 1):
        sid = f"S{k:02d}"
        sections.append({"id": sid, "label": s["label"]})
        section_ids[s["first_line"]] = sid
    width = 2 if len(parsed.lines) + start < 100 else 3
    current_section = None
    repeat_at = {r["at_line"]: r for r in parsed.repeats}
    for i, pl in enumerate(parsed.lines):
        if i in section_ids:
            current_section = section_ids[i]
        if i in repeat_at:
            r = repeat_at[i]
            sid = f"S{len(sections) + 1:02d}"
            sections.append({"id": sid, "label": r["label"], "repeat_of_lines": r["of_lines"]})
            current_section = sid
        lid = f"L{start + i:0{width}d}"
        while lid in taken:
            lid += "x"
        taken.add(lid)
        toks = []
        for k, (txt, why) in enumerate(zip(pl.tokens, pl.reasons), 1):
            tid = f"{lid}T{k:02d}"
            while tid in taken:
                tid += "x"
            taken.add(tid)
            toks.append(new_token(tid, txt, why))
        lines.append({"id": lid, "slot": None, "role": pl.role, "section_id": current_section, "show_ms": None,
                      "hide_ms": None, "text": pl.text, "review_reasons": list(pl.line_reasons), "tokens": toks})
    for r in parsed.repeats:
        first = r["at_line"]
        for j, src in enumerate(r["of_lines"]):
            lines[first + j]["repeat_of"] = lines[src]["id"]
    return lines, sections


def set_lyrics(p: dict, raw: str) -> list[str]:
    """Replace a project's lines by new lyrics (only for a project with no times yet). Returns parser notes."""
    if any(t.get("start_ms") is not None or t.get("end_ms") is not None for _, t in all_tokens(p)):
        raise ProjectError("dự án đã có mốc: sửa lời từng dòng trong màn biên tập thay vì nhập lại cả bài")
    parsed = parse_lyrics(raw)
    p["lyrics_raw"] = raw
    p["lines"], p["sections"] = lines_from_lyrics(parsed)
    p["countins"] = []
    return parsed.notes


def bump(p: dict, timing: bool) -> None:
    p["revision"] = int(p.get("revision", 0)) + 1
    if timing:
        p["timing_revision"] = int(p.get("timing_revision", 0)) + 1
    p["updated_at"] = now_iso()


def line_text(line: dict) -> str:
    return " ".join(t["text"] for t in line["tokens"])
