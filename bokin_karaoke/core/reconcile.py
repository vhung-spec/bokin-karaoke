"""Reconciliation tables of one project at one revision: the checker's notes and every mark at each stage (lệnh
`doi-soat`). The CSV columns are the exchange format of the review's audit tool (`audit.py ghi-chu`, `audit.py moc`);
extra columns after them are allowed. Nothing here changes the project; the tables go to a folder the person picks
(they name the song's syllables by ID only, but the folder holds data of a real song: keep it out of git).

Marks (moc.csv): one row per (token, edge). Stages, all in ms on the backing's clock:
  m1_raw_ms   the imported time before the import's clock offset (empty when the clock was not a plain offset)
  m1_ms       the imported time (history/import.json.gz, method M1)
  m3_raw_ms   the model's time before the common lag is taken off (from the proposal's trace)
  m3_adj_ms   after the lag
  m3_offer_ms what was offered after the limits (order, end-only, shared ends)
  hybrid_ms   the offer where there is one, else M1: what the machine hands the person before any edit
A proposal file written before traces were kept gives the offers only: the model's own times are left empty and the
summary says "không khôi phục được". Negative times are left empty and counted, never clipped to 0.
Strata, one per mark: merged (start after a boundary inside one Suno word, and the end of the syllable before it),
entry (first start of a line), held (last end of a line), ordinary, missing (no M1 time). Role: anchor for the starts
the lag was measured on, eval for the rest. Quality: clear with a frozen gold time, unlabelled without.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import statistics
from pathlib import Path

from ..importers.timing import BOUNDARY_REASON
from . import model
from .store import ProjectStore

MARK_FIELDS = ("song_id", "asset_sha256", "split", "phrase_id", "token_id", "edge", "stratum", "role", "quality",
               "a_ms", "b_ms", "gold_ms", "m1_raw_ms", "m1_ms", "m3_raw_ms", "m3_adj_ms", "m3_offer_ms", "hybrid_ms")
MARK_EXTRA = ("final_ms", "revision", "anchor_rows", "note")
NOTE_FIELDS = ("song_id", "note_id", "phrase_id", "category", "action", "state")
NOTE_EXTRA = ("level", "code", "where", "start_ms", "revision", "timing_revision", "listening", "message")
SPLITS = ("pilot", "holdout")
_TOKEN = re.compile(r"^(L\d+)T\d+$")
_LINE = re.compile(r"^L\d+$")

# what a note asks of the person, by its kind (first match wins); a note of no known kind is "unknown", never "info"
KINDS = (
    ("review", "máy đề xuất", "chỉ đuôi", "machine-end", "listen"),
    ("review", "máy đề xuất", None, "machine", "listen"),
    ("review", "máy và mốc trước lệch", None, "machine-disagrees", "listen"),
    ("review", "đuôi giữ mốc cũ", None, "end-kept", "listen"),
    ("review", "đuôi là đầu tiếng sau", None, "end-is-next-start", "listen"),
    ("review", "đuôi cắt tại tiếng sau", None, "end-cut", "listen"),
    ("review", "mốc tạm", None, "tentative", "listen"),
    ("review", "khác chữ", None, "sung-otherwise", "listen"),
    ("review", "Suno báo căn chữ này không thành công", None, "suno-failed", "listen"),
    ("review", "", None, "review", "listen"),
    ("long", "", None, "long", "listen"),
    ("short", "", None, "short", "listen"),
    ("layout", "dòng dài", None, "shrunk-line", "view"),
    ("layout", "chấm báo vào theo phách máy", None, "countin-guessed", "listen"),
    ("layout", "chấm báo vào", None, "no-countin", "technical"),
    ("layout", "", None, "layout", "view"),
    ("sync", "", None, "sync", "technical"),
    ("measure", "", None, "measure", "technical"),
    ("title", "", None, "title", "read"),
    ("role", "", None, "role", "read"),
)


def note_kind(code: str, message: str) -> tuple[str, str]:
    """(category, action) of one note"""
    for c, has, also, kind, action in KINDS:
        if c == code and has in message and (also is None or also in message):
            return f"{code}/{kind}" if kind != code else code, action
    return code, "unknown"


def phrase_of(where: str) -> str:
    m = _TOKEN.match(where or "")
    if m:
        return m.group(1)
    return where if _LINE.match(where or "") else ""


def notes(p: dict, folder: Path, song_id: str, template: str | None = None) -> list[dict]:
    """The notes the checker gives for this revision (as `kiem`), one row each; info notes are left out as `kiem`
    leaves them out."""
    import tempfile

    from ..render.package import qc_report
    from .layout import load_template, template_dirs
    from .validate import listening_status
    tpl = load_template(template or p.get("template") or "moon-v1", template_dirs(folder))
    with tempfile.TemporaryDirectory() as td:
        qc = qc_report(p, tpl, Path(td), official=False)
    heard = listening_status(p)
    rows = []
    for i in (x for x in qc["issues"] if x["level"] != "info"):
        category, action = note_kind(i["code"], i["message"])
        rows.append({"song_id": song_id, "note_id": f"N{len(rows) + 1:04d}", "phrase_id": phrase_of(i["where"]),
                     "category": category, "action": action, "state": "open", "level": i["level"], "code": i["code"],
                     "where": i["where"], "start_ms": "" if i.get("start_ms") is None else i["start_ms"],
                     "revision": p["revision"], "timing_revision": p.get("timing_revision"),
                     "listening": heard.get("state", ""), "message": i["message"]})
    return rows


def _ms(v) -> tuple[str, bool]:
    """A time for the table: whole ms, empty when unknown; (value, was negative)"""
    if v is None:
        return "", False
    v = round(v)
    return ("", True) if v < 0 else (str(v), False)


def marks(p: dict, imported: dict, proposal: dict | None, song_id: str, split: str,
          gold: dict | None = None) -> tuple[list[dict], dict]:
    """Every mark of revision p, with M1 from the imported project and the machine's stages from one proposal file."""
    clock = (imported.get("imports") or [{}])[0].get("clock") or {}
    offset = clock.get("offset_ms") if clock.get("kind") == "offset" else None
    m1 = {t["id"]: t for _, t in model.all_tokens(imported)}
    trace = (proposal or {}).get("trace") or {}
    offers = (proposal or {}).get("proposals") or {}
    lag = (proposal or {}).get("lag") or {}
    anchor_rows: dict[str, list[float]] = {}
    for tid, _key, d in lag.get("anchors") or []:
        anchor_rows.setdefault(tid, []).append(d)
    base = {}
    if proposal is not None and anchor_rows:  # the anchors' model times: the base revision's start plus the difference
        base = {t["id"]: t for _, t in model.all_tokens(proposal.get("_base") or imported)}
    backing = ((p.get("assets") or {}).get("backing") or {}).get("sha256") or ""
    order = [(line, t) for line in p["lines"] for t in line["tokens"]]
    merged = {t["id"] for _, t in model.all_tokens(imported)
              if any(r.startswith(BOUNDARY_REASON) for r in t.get("review_reasons", []))}
    before_merged = {order[k - 1][1]["id"] for k, (_, t) in enumerate(order) if k and t["id"] in merged}
    rows, negative = [], 0
    for k, (line, t) in enumerate(order):
        first, last = t is line["tokens"][0], t is line["tokens"][-1]
        tr, off, imp = trace.get(t["id"]) or {}, offers.get(t["id"]), m1.get(t["id"]) or {}
        for e, edge in ((0, "start"), (1, "end")):
            key = "start_ms" if e == 0 else "end_ms"
            m1v = imp.get(key)
            if m1v is None:
                stratum = "missing"
            elif (edge == "start" and t["id"] in merged) or (edge == "end" and t["id"] in before_merged):
                stratum = "merged"
            elif edge == "start" and first:
                stratum = "entry"
            elif edge == "end" and last:
                stratum = "held"
            else:
                stratum = "ordinary"
            anchor = edge == "start" and t["id"] in anchor_rows
            raw = (tr.get("raw") or [None, None])[e]
            adj = (tr.get("adj") or [None, None])[e]
            note = []
            if anchor and raw is None and base.get(t["id"], {}).get("start_ms") is not None:
                raw = base[t["id"]]["start_ms"] + statistics.median(anchor_rows[t["id"]])
                adj = raw - lag["ms"] if lag.get("applied") else raw
                if len(anchor_rows[t["id"]]) > 1:
                    note.append(f"{len(anchor_rows[t['id']])} cửa sổ: lấy trung vị")
            offer = (off or {}).get(key)
            hybrid = offer if off else m1v
            g = (gold or {}).get(t["id"], {}).get(key)
            row = {"song_id": song_id, "asset_sha256": backing, "split": split, "phrase_id": line["id"],
                   "token_id": t["id"], "edge": edge, "stratum": stratum, "role": "anchor" if anchor else "eval",
                   "quality": "clear" if g is not None else "unlabelled", "a_ms": "", "b_ms": ""}
            vals = {"gold_ms": g, "m1_raw_ms": None if m1v is None or offset is None else m1v - offset, "m1_ms": m1v,
                    "m3_raw_ms": raw, "m3_adj_ms": adj, "m3_offer_ms": offer, "hybrid_ms": hybrid,
                    "final_ms": t.get(key)}
            for name, v in vals.items():
                row[name], neg = _ms(v)
                if neg:
                    negative += 1
                    note.append(f"{name} âm ({round(v)} ms): để trống")
            row.update(revision=p["revision"], anchor_rows=len(anchor_rows.get(t["id"], [])) if anchor else "",
                       note="; ".join(note))
            rows.append(row)
    info = {"negative_left_empty": negative, "offset_ms": offset,
            "m3": ("không có tệp đề xuất" if proposal is None else
                   "có vết từng bước" if trace else
                   "không khôi phục được (tệp đề xuất cũ không ghi vết): chỉ có mốc máy đưa ra"),
            "lag": {k: lag.get(k) for k in ("ms", "n", "rows", "unique", "applied") if k in lag}}
    return rows, info


def _csv(rows: list[dict], fields: tuple[str, ...]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(fields), lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in fields})
    return buf.getvalue()


def write(folder: Path, out: Path, *, revision: int | None = None, proposal: Path | None = None,
          song_id: str | None = None, split: str = "pilot", gold: Path | None = None,
          template: str | None = None) -> dict:
    """ghi-chu.csv, moc.csv and doi-soat.json in a new folder (never over an older one)."""
    if split not in SPLITS:
        raise ValueError(f"tập phải là {' hoặc '.join(SPLITS)}")
    folder, out = Path(folder), Path(out)
    st = ProjectStore(folder)
    cur = st.load()
    p = cur if revision in (None, cur["revision"]) else st._read_snapshot(revision)
    if p is None:
        raise ValueError(f"không có bản {revision} trong lịch sử của dự án")
    imported = st.imported()
    if imported is None:
        raise ValueError("dự án không có mốc nhập (history/import.json.gz)")
    prop = None
    if proposal is not None:
        prop = json.loads(Path(proposal).read_text(encoding="utf-8"))
        if prop.get("revision") not in (None, imported.get("revision")):
            prop["_base"] = st._read_snapshot(prop["revision"])
    backing = ((p.get("assets") or {}).get("backing") or {}).get("sha256") or ""
    if not re.fullmatch("[0-9a-f]{64}", backing):
        raise ValueError("chưa có mã băm của nhạc đệm")
    song_id = song_id or f"bai-{backing[:12]}"  # not the title or a path: the backing's own hash
    gold_t = None
    if gold is not None:
        g = json.loads(Path(gold).read_text(encoding="utf-8"))
        gold_t = {t["id"]: t for line in g.get("lines", []) for t in line.get("tokens", [])}
    note_rows = notes(p, folder, song_id, template)
    mark_rows, info = marks(p, imported, prop, song_id, split, gold_t)
    if out.exists():
        raise FileExistsError(f"đã có {out}: không ghi đè")
    tmp = out.with_name(f".tmp-{out.name}")
    tmp.mkdir(parents=True)
    texts = {"ghi-chu.csv": _csv(note_rows, NOTE_FIELDS + NOTE_EXTRA), "moc.csv": _csv(mark_rows, MARK_FIELDS + MARK_EXTRA)}
    for name, text in texts.items():
        (tmp / name).write_bytes(("\ufeff" + text).encode("utf-8"))  # "\n" as made, on Windows too (the hashes)
    by = {}
    for r in note_rows:
        by.setdefault(r["category"], 0)
        by[r["category"]] += 1
    strata = {}
    for r in mark_rows:
        strata[f"{r['edge']}/{r['stratum']}"] = strata.get(f"{r['edge']}/{r['stratum']}", 0) + 1
    summary = {"song_id": song_id, "revision": p["revision"], "timing_revision": p.get("timing_revision"),
               "split": split, "proposal": Path(proposal).name if proposal else None, **info,
               "notes": {"n": len(note_rows), "by_category": dict(sorted(by.items())),
                         "by_action": {a: sum(r["action"] == a for r in note_rows)
                                       for a in sorted({r["action"] for r in note_rows})}},
               "marks": {"n": len(mark_rows), "by_edge_stratum": dict(sorted(strata.items())),
                         "anchors": sum(r["role"] == "anchor" for r in mark_rows)},
               "sha256": {n: hashlib.sha256(("\ufeff" + t).encode("utf-8")).hexdigest() for n, t in texts.items()}}
    (tmp / "doi-soat.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.rename(out)
    summary["folder"] = str(out)
    return summary
