"""Checks of a project's data before a preview or an export. Each finding has a level, a code, a place and a reason.

error: blocks an official export (a draft can still be saved and previewed where its lines are complete).
warning: the editor should look (shown with its reason, never only as a colour).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .ass import cs
from .layout import Layout, derive, load_template
from .model import SCHEMA, SOURCES
from .text import TextError, safe_text

SHORT_MS = 80  # a token shorter than this is suspicious
LONG_MS = 4000  # a token longer than this may be swept across a breath or a fill
OFFICIAL_BLOCKING_REVIEW = ("chồng mốc", "cần kiểm cắt ghép")


@dataclass
class Issue:
    level: str  # error | warning | info
    code: str
    where: str
    message: str
    start_ms: int | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def check(p: dict, *, official: bool = False, template: dict | None = None, layout: Layout | None = None) -> list[Issue]:
    out: list[Issue] = []

    def add(level, code, where, msg, at=None):
        out.append(Issue(level, code, where, msg, at))

    if p.get("schema_version") != SCHEMA:
        add("error", "schema", "project", f"phiên bản dữ liệu {p.get('schema_version')!r}, cần {SCHEMA}")
    if p.get("timebase") != "backing_ms":
        add("error", "timebase", "project", "gốc thời gian phải là backing_ms (từ mẫu đầu tiên của nhạc đệm xuất)")
    n = p.get("duration_ms")
    if type(n) is not int or not 0 < n < 36_000_000:
        add("error", "duration", "project", "chưa có thời lượng bài hợp lệ (lấy từ nhạc đệm)")
        n = None
    for field, label in (("title", "tên bài"), ("key_label", "tông")):
        v = p.get(field)
        if v:
            try:
                safe_text(v, field)
            except TextError as e:
                add("error", "text", field, str(e))
        elif field == "title":
            add("warning" if not official else "error", "title", field, "chưa có tên bài")
    ids: set[str] = set()

    def uid(x, kind):
        if not isinstance(x, str) or not x:
            add("error", "id", kind, "thiếu ID")
            return
        if x in ids:
            add("error", "id", x, f"ID trùng {x}")
        ids.add(x)

    prev_end, prev_id = None, None
    untimed = 0
    for line in p.get("lines", []):
        uid(line.get("id"), "line")
        lid = line.get("id", "?")
        if not line.get("tokens"):
            add("error", "empty-line", lid, "dòng không có tiếng nào")
            continue
        if line.get("role", "solo") != "solo":
            add("warning", "role", lid, f"vai '{line.get('role')}': bản này mới bố trí đơn ca")
        if line.get("slot") not in (None, 0, 1):
            add("error", "slot", lid, "hàng phải là 0 (trên) hoặc 1 (dưới)")
        for r in line.get("review_reasons", []):
            # a repeated section is information, not a fault (the section is named once in the lyrics)
            add("info" if r.startswith("lặp lại đoạn") else "warning", "review", lid, r)
        for t in line["tokens"]:
            uid(t.get("id"), "token")
            tid = t.get("id", "?")
            try:
                safe_text(t.get("text"), tid)
            except TextError as e:
                add("error", "text", tid, str(e), t.get("start_ms"))
            if t.get("source") not in SOURCES:
                add("error", "source", tid, f"nguồn mốc không rõ {t.get('source')!r}")
            if type(t.get("locked")) is not bool:
                add("error", "locked", tid, "thiếu trạng thái khóa")
            a, b = t.get("start_ms"), t.get("end_ms")
            if a is None or b is None:
                untimed += 1
                if official:
                    add("error", "untimed", tid, f"'{t.get('text')}' chưa có {'đầu' if a is None else 'đuôi'} tiếng", a)
                continue
            if type(a) is not int or type(b) is not int:
                add("error", "not-int", tid, "mốc phải là số nguyên mili giây", a)
                continue
            if not (0 <= a < b) or (n is not None and b > n):
                add("error", "range", tid, f"mốc {a}–{b} ms ngoài bài hoặc đầu không trước đuôi", a)
                continue
            if cs(b) <= cs(a):
                add("error", "rounding", tid, f"đầu và đuôi tròn về cùng một phần trăm giây ({a}–{b} ms)", a)
            if prev_end is not None and a < prev_end:
                add("error", "overlap", tid, f"chồng lên tiếng trước ({prev_id} kết thúc {prev_end} ms)", a)
            if b - a < SHORT_MS:
                add("warning", "short", tid, f"tiếng ngắn bất thường ({b - a} ms)", a)
            if b - a > LONG_MS:
                add("warning", "long", tid, f"tiếng dài {b - a} ms: kiểm có tô qua chỗ lấy hơi hay nhạc dạo không", a)
            for r in t.get("review_reasons", []) or []:
                blocking = official and any(r.startswith(x) for x in OFFICIAL_BLOCKING_REVIEW) and not t.get("locked")
                add("error" if blocking else "warning", "review", tid, f"'{t.get('text')}': {r}", a)
            prev_end, prev_id = b, tid
    if untimed and not official:
        add("info", "untimed", "project", f"còn {untimed} tiếng chưa có mốc (bản nháp)")
    for c in p.get("countins", []):
        uid(c.get("id"), "countin")
        ticks = c.get("ticks_ms") or []
        if len(ticks) != 3 or any(type(x) is not int for x in ticks):
            add("error", "countin", c.get("id", "?"), "chấm báo vào cần đúng 3 mốc phách (ms)")
        elif any(cs(x) >= cs(y) for x, y in zip(ticks, ticks[1:] + [c.get("entry_ms", 0)])):
            add("error", "countin", c.get("id", "?"), "chấm báo vào sai thứ tự hoặc không trước tiếng đầu", ticks[0])
    if n is not None and p.get("lines"):
        try:
            tpl = template or load_template(p.get("template") or "moon-v1")
            lay = layout or derive(p, tpl)
        except Exception as e:  # noqa: BLE001
            add("error", "layout", "project", f"không bố trí được: {e}")
        else:
            for lp in lay.lines.values():
                for e in lp.errors:
                    add("error", "layout", lp.id, e, lp.show_ms)
            for w in lay.warnings:
                add("warning", "layout", w["where"] or "project", w["message"], w["start_ms"])
            for line in p["lines"]:
                lp = lay.lines.get(line["id"])
                if lp and lp.timed and lp.show_ms is not None and lp.hide_ms is not None:
                    first, last = line["tokens"][0]["start_ms"], line["tokens"][-1]["end_ms"]
                    if not (0 <= lp.show_ms <= first and last <= lp.hide_ms <= n):
                        add("error", "show-hide", line["id"],
                            f"cần hiện ({lp.show_ms}) ≤ tiếng đầu ({first}), tiếng cuối ({last}) ≤ dọn ({lp.hide_ms}) ≤ {n}",
                            lp.show_ms)
    a = p.get("assets", {})
    for role, rec in (p.get("sync") or {}).items():
        c = rec.get("check") or {}
        cur = (a.get(role) or {}).get("sha256"), (a.get(rec.get("against")) or {}).get("sha256")
        if cur != (c.get("other_sha256"), c.get("ref_sha256")):
            add("warning", "sync", role, "tệp đã đổi sau lần kiểm đồng bộ: kiểm lại")
        elif not c.get("ok"):
            first = (c.get("check_at_ms") or [None])[0]
            add("warning", "sync", role, f"so với {rec.get('against')}: {c.get('message')}", first)
    if official:
        if not a.get("backing"):
            add("error", "asset", "backing", "chưa chọn nhạc đệm xuất")
    return out


def errors(issues: list[Issue]) -> list[Issue]:
    return [i for i in issues if i.level == "error"]


def riskiest(issues: list[Issue], k: int = 3, window_ms: int = 15000) -> list[dict]:
    """The k stretches with the most serious findings (errors count 5, warnings 1), for the first screen; the full list is
    kept elsewhere."""
    timed = [i for i in issues if i.start_ms is not None and i.level in ("error", "warning")]
    timed.sort(key=lambda i: i.start_ms)
    groups: list[dict] = []
    for i in timed:
        w = 5 if i.level == "error" else 1
        if groups and i.start_ms - groups[-1]["start_ms"] <= window_ms:
            g = groups[-1]
        else:
            g = {"start_ms": i.start_ms, "end_ms": i.start_ms, "score": 0, "reasons": []}
            groups.append(g)
        g["score"] += w
        g["end_ms"] = max(g["end_ms"], i.start_ms)
        if len(g["reasons"]) < 4:
            g["reasons"].append(f"{i.where}: {i.message}")
    groups.sort(key=lambda g: (-g["score"], g["start_ms"]))
    return groups[:k]


def listening_status(p: dict) -> dict:
    """Whether a person has listened and approved this timing. Kept apart from the machine checks: an export can be
    technically clean and still be waiting for an ear. An approval holds for the timing revision and backing it was given
    for; a later change to the times, the words or the backing makes it stale."""
    rec = p.get("listening")
    backing = (p.get("assets", {}).get("backing") or {}).get("sha256")
    if not rec:
        return {"state": "waiting", "text": "chờ người nghe duyệt"}
    who = f"{rec.get('by')} ({rec.get('at')}, bản {rec.get('revision')})"
    if rec.get("timing_revision") != p.get("timing_revision") or rec.get("backing_sha256") != backing:
        return {"state": "stale", "by": rec.get("by"),
                "text": f"{who} đã nghe, nhưng mốc, lời hoặc nhạc đệm đã đổi sau đó: cần nghe lại"}
    note = f": {rec['note']}" if rec.get("note") else ""
    if rec.get("ok"):
        return {"state": "approved", "by": rec.get("by"), "text": f"{who} đã nghe duyệt{note}"}
    return {"state": "rejected", "by": rec.get("by"), "text": f"{who} nghe: chưa đạt{note}"}


def status(p: dict, issues: list[Issue]) -> dict:
    """Two separate answers: what the machine checked, and what is waiting for a listener."""
    errs = sum(1 for i in issues if i.level == "error")
    warns = sum(1 for i in issues if i.level == "warning")
    tech = ("đạt kiểm máy" if not errs else f"{errs} lỗi chặn") + (f", {warns} mục cần nghe" if warns else "")
    return {"technical": {"ok": not errs, "errors": errs, "warnings": warns, "text": tech},
            "listening": listening_status(p)}
