"""Where and when each line is shown: two staggered rows, read-ahead, clearing, count-ins, interlude labels, width.

Nothing here moves a sung time. When a row is busy the read-ahead is shortened (and warned about) or the editor is asked to
split the line; the sweep is never started early so the eye can keep up.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .model import DEFAULT_SETTINGS
from .text import nfc

PACKAGE = Path(__file__).resolve().parent.parent
TEMPLATES = PACKAGE / "templates"
FONTS = PACKAGE.parent / "fonts"


class LayoutError(ValueError):
    pass


def template_path(name: str, extra_dirs: list[Path] | None = None) -> Path:
    for d in [*(extra_dirs or []), TEMPLATES]:
        f = Path(d) / f"{name}.json"
        if f.is_file():
            return f
    raise LayoutError(f"không có mẫu hiển thị '{name}'")


def template_dirs(project_dir: Path) -> list[Path]:
    """Where a project's templates are looked for, nearest first: its own mau/, then mau/ of the two folders above
    (a channel's templates kept once for all its songs), then the app's own."""
    d = Path(project_dir)
    return [d / "mau", d.parent / "mau", d.parent.parent / "mau"]


CHANNEL_TEXT = ("brand", "interlude")  # parts whose "text" a channel's template may set (plain words only)
DUET = ("male", "female", "both")  # the roles a template can give colours of their own ("duet")
CHANNEL_KEYS = {"id", "name", "note", "base", "brand", "interlude", "colors", "logo", "title", "label", "rows"}


def ass_colour(rgb: str, alpha: str = "00") -> str:
    """#RRGGBB to an ASS colour &HAABBGGRR"""
    m = re.fullmatch(r"#?([0-9A-Fa-f]{6})", str(rgb or ""))
    if not m:
        raise LayoutError(f"màu {rgb!r}: ghi dạng #RRGGBB")
    h = m[1].upper()
    return f"&H{alpha}{h[4:6]}{h[2:4]}{h[0:2]}"


def _recolour(style: str, primary: str | None, secondary: str | None, outline: str | None) -> str:
    head, _, body = style.partition(":")
    f = body.strip().split(",")
    for i, c in ((3, primary), (4, secondary), (5, outline)):
        if c:
            f[i] = ass_colour(c, f[i][2:4] if f[i].upper().startswith("&H") and len(f[i]) == 10 else "00")
    return f"{head}: " + ",".join(f)


def pale(rgb: str, share: float = 0.78) -> str:
    """The same colour mixed with white: a role's waiting text, told apart from the other's before it is sung"""
    ass_colour(rgb)
    h = rgb.lstrip("#")
    return "#" + "".join(f"{round(int(h[i:i + 2], 16) * (1 - share) + 255 * share):02X}" for i in (0, 2, 4))


def role_colours(template: dict, role: str | None) -> dict | None:
    """{"sung", "unsung"} (#RRGGBB) for a line sung by this role, or None: the template's ordinary colours. A line of
    harmony takes the colours of "both"."""
    c = (template.get("duet") or {}).get("both" if role == "harmony" else role)
    return {"sung": c["sung"], "unsung": c.get("unsung") or pale(c["sung"])} if c else None


def ordinary_colours(template: dict) -> dict:
    """{"sung", "unsung"} (#RRGGBB) of the song's own style"""
    f = next(st for st in template["styles"] if st.split(":", 1)[1].strip().startswith(template["song"]["style"] + ","))
    f = f.split(":", 1)[1].strip().split(",")
    return {k: "#" + f[i][8:10] + f[i][6:8] + f[i][4:6] for k, i in (("sung", 3), ("unsung", 4))}


def check_channel(t: dict) -> None:
    """A channel's template changes a base template; it may not carry ASS commands in its words"""
    extra = set(t) - CHANNEL_KEYS
    if extra:
        raise LayoutError(f"mẫu kênh có mục không cho phép: {', '.join(sorted(extra))}")
    for k in CHANNEL_TEXT:
        v = (t.get(k) or {}).get("text") if isinstance(t.get(k), dict) else None
        if v is not None and (not isinstance(v, str) or any(c in v for c in "{}\\\n\r") or len(v) > 60):
            raise LayoutError(f"chữ '{k}' của mẫu kênh: chỉ chữ thường, không ngoặc nhọn hay gạch chéo, tối đa 60 ký tự")
    for k in ("name", "note"):
        if k in t and (not isinstance(t[k], str) or len(t[k]) > 200):
            raise LayoutError(f"{k} của mẫu kênh không hợp lệ")
    if "id" in t and not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,40}", str(t["id"])):
        raise LayoutError("id mẫu kênh: chữ thường không dấu, số, gạch ngang")
    for k, v in (t.get("colors") or {}).items():
        if k not in ("sung", "unsung", "outline", "cue", *DUET):
            raise LayoutError(f"màu không rõ {k!r}: sung, unsung, outline, cue, {', '.join(DUET)}")
        ass_colour(v)


def load_template(name: str, extra_dirs: list[Path] | None = None) -> dict:
    t = json.loads(template_path(name, extra_dirs).read_text(encoding="utf-8"))
    if "base" in t:  # a channel's template: a base template and what it changes
        check_channel(t)
        if t["base"] == name:
            raise LayoutError(f"mẫu '{name}' dựa trên chính nó")
        base = load_template(t["base"], extra_dirs)
        for k, v in t.items():
            if k in ("base",):
                continue
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                base[k] = {**base[k], **v}
            else:
                base[k] = v
        base["based_on"] = t["base"]
        t = base
    c = t.get("colors")
    if c:
        song = t["song"]["style"]
        t["styles"] = [_recolour(st, c.get("sung"), c.get("unsung"), c.get("outline"))
                       if st.split(":", 1)[1].strip().startswith(song + ",") else st for st in t["styles"]]
        if c.get("cue") or c.get("sung"):
            t["countin"] = {**t["countin"], "on": "&H" + ass_colour(c.get("cue") or c.get("sung"))[4:] + "&"}
        own = {k: {"sung": c[k], "unsung": pale(c[k])} for k in DUET if c.get(k)}
        if own:
            t["duet"] = {**(t.get("duet") or {}), **own}
    return t


def list_templates(extra_dirs: list[Path] | None = None) -> list[dict]:
    seen, out = set(), []
    for d in [*(extra_dirs or []), TEMPLATES]:
        for f in sorted(Path(d).glob("*.json")):
            if f.stem in seen:
                continue
            seen.add(f.stem)
            t = json.loads(f.read_text(encoding="utf-8"))
            out.append({"id": f.stem, "name": t.get("name", f.stem), "note": t.get("note", ""), "base": t.get("base")})
    return out


# --- measuring text ---------------------------------------------------------------------------------------------------

class FontMeasure:
    """Advance widths of one font file, scaled as libass scales an ASS font size: the size is the font's Windows cell
    height (usWinAscent + usWinDescent), as VSFilter does."""

    def __init__(self, path: Path):
        from fontTools.ttLib import TTFont
        f = TTFont(str(path), lazy=True)
        self.upem = f["head"].unitsPerEm
        os2 = f["OS/2"]
        self.cell = os2.usWinAscent + os2.usWinDescent
        self.ascent, self.descent = os2.usWinAscent, os2.usWinDescent
        self.cmap = f.getBestCmap()
        self.hmtx = f["hmtx"].metrics
        self.missing_advance = self.hmtx.get(".notdef", (self.upem // 2, 0))[0]

    def has(self, ch: str) -> bool:
        return ord(ch) in self.cmap

    def missing(self, text: str) -> list[str]:
        return sorted({c for c in text if not c.isspace() and c != "\u00a0" and not self.has(c)})

    def width(self, text: str, size: float, spacing: float = 0.0) -> float:
        em = size * self.upem / self.cell
        units = 0
        text = nfc(text)  # what is drawn is always NFC (the lyrics are stored so); decomposed marks measure differently
        for ch in text:
            g = self.cmap.get(ord(ch))
            units += self.hmtx[g][0] if g in self.hmtx else self.missing_advance
        return units * em / self.upem + spacing * len(text)

    def height(self, size: float) -> float:
        return size  # the cell (ascent + descent) is the size


@lru_cache(maxsize=8)
def measure_for(path: str) -> FontMeasure:
    return FontMeasure(Path(path))


def font_file(template: dict, fonts_dir: Path | None = None) -> Path:
    return Path(fonts_dir or FONTS) / template["song"]["font"]


def shown_text(tokens: list[dict]) -> str:
    """What one row shows: a hard space before every token and one at the end (as the ASS event)"""
    return "\u00a0" + "\u00a0".join(t["text"] for t in tokens) + "\u00a0"


@dataclass
class LinePlace:
    id: str
    slot: int
    show_ms: int | None
    hide_ms: int | None
    x: int
    y: int
    align: str
    width: float
    size: float
    scale: float
    auto: dict = field(default_factory=dict)  # which of slot/show/hide were computed
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    timed: bool = True

    @property
    def left(self) -> float:
        return {"left": self.x, "right": self.x - self.width}.get(self.align, self.x - self.width / 2)

    @property
    def right(self) -> float:
        return self.left + self.width

    def as_dict(self) -> dict:
        return {"id": self.id, "slot": self.slot, "show_ms": self.show_ms, "hide_ms": self.hide_ms, "x": self.x, "y": self.y,
                "align": self.align, "width": round(self.width, 1), "size": round(self.size, 1), "scale": round(self.scale, 3),
                "left": round(self.left, 1), "auto": self.auto, "warnings": self.warnings, "errors": self.errors,
                "timed": self.timed}


@dataclass
class Layout:
    lines: dict[str, LinePlace]
    countins: list[dict]
    interludes: list[tuple[int, int]]
    warnings: list[dict]  # {"where", "start_ms", "message"}

    def as_dict(self) -> dict:
        return {"lines": {k: v.as_dict() for k, v in self.lines.items()}, "countins": self.countins,
                "interludes": [list(x) for x in self.interludes], "warnings": self.warnings}


def _times(line: dict) -> tuple[int | None, int | None]:
    starts = [t["start_ms"] for t in line["tokens"] if t.get("start_ms") is not None]
    ends = [t["end_ms"] for t in line["tokens"] if t.get("end_ms") is not None]
    return (min(starts) if starts else None, max(ends) if ends else None)


def _fully_timed(line: dict) -> bool:
    return bool(line["tokens"]) and all(t.get("start_ms") is not None and t.get("end_ms") is not None for t in line["tokens"])


NOTICE_SCALE = 0.9  # a line made smaller than this is worth a look (a split may read better)


def derive(p: dict, template: dict, fonts_dir: Path | None = None) -> Layout:
    s = {**DEFAULT_SETTINGS, **p.get("settings", {})}
    duration = p.get("duration_ms") or 0
    W, H = template["play_res"]
    safe = template["safe"]
    left_edge, right_edge = W * safe["left"], W * (1 - safe["right"])
    fm = measure_for(str(font_file(template, fonts_dir)))
    song = template["song"]
    warnings: list[dict] = []
    places: dict[str, LinePlace] = {}

    # rows: given, or alternate; both rows empty for an interlude: start again on the top row
    lines = p["lines"]
    prev_end, slot_next = None, 0
    for line in lines:
        first, last = _times(line)
        auto = {}
        slot = line.get("slot")
        if slot is None:
            if first is not None and prev_end is not None and first - prev_end >= s["countin_gap_ms"]:
                slot_next = 0
            slot = slot_next
            auto["slot"] = True
        slot_next = 1 - slot
        if last is not None:
            prev_end = last
        row = template["rows"][slot]
        width = fm.width(shown_text(line["tokens"]), song["size"], song.get("spacing", 0)) + 2 * song.get("outline", 0)
        scale = 1.0
        avail = right_edge - left_edge
        lp = LinePlace(line["id"], slot, line.get("show_ms"), line.get("hide_ms"), row["x"], row["y"], row["align"], width,
                       song["size"], scale, auto, timed=_fully_timed(line))
        if width > avail:
            scale = max(template.get("min_scale", 0.8), avail / width)
            lp.scale, lp.size, lp.width = scale, song["size"] * scale, width * scale
            if lp.width > avail + 0.5:
                lp.errors.append(f"dòng quá dài ({width:.0f}px, vùng an toàn {avail:.0f}px, đã thu tới {scale:.0%}): "
                                 "cần chia câu ở chỗ lấy hơi")
            elif scale < NOTICE_SCALE:
                lp.warnings.append(f"dòng dài: chữ thu còn {int(scale * 100)}% để nằm trong vùng an toàn")
        # keep inside the safe area, keeping the stagger where there is room
        if row["align"] == "center":
            lo, hi = left_edge + lp.width / 2, right_edge - lp.width / 2
            lp.x = int(round(min(max(row["x"], lo), hi))) if lo <= hi else int(W / 2)
        elif row["align"] == "left":  # a long line moves left from its anchor rather than past the right edge
            lp.x = int(max(left_edge, min(row["x"], right_edge - lp.width)))
        else:
            lp.x = int(min(right_edge, math.ceil(max(row["x"], left_edge + lp.width))))
        missing = fm.missing("".join(t["text"] for t in line["tokens"]))
        if missing:
            lp.errors.append("phông thiếu chữ: " + " ".join(f"{c!r} (U+{ord(c):04X})" for c in missing))
        places[line["id"]] = lp

    # read-ahead and clearing, per row, without moving any sung time
    by_slot: dict[int, list[dict]] = {0: [], 1: []}
    for line in lines:
        by_slot[places[line["id"]].slot].append(line)
    for slot, group in by_slot.items():
        # hide first (so a later show can be checked against it), then show
        for line in group:
            lp = places[line["id"]]
            first, last = _times(line)
            if lp.hide_ms is None and last is not None:
                lp.hide_ms = min(last + s["tail_ms"], duration) if duration else last + s["tail_ms"]
                lp.auto["hide"] = True
            if lp.show_ms is None and first is not None:
                lp.show_ms = max(first - s["lead_ms"], 0)
                lp.auto["show"] = True
        for a, b in zip(group, group[1:]):
            pa, pb = places[a["id"]], places[b["id"]]
            fa, la = _times(a)
            fb, lb = _times(b)
            if None in (pa.hide_ms, pb.show_ms, la, fb):
                continue
            gap = s["row_gap_ms"]
            if pb.show_ms < pa.hide_ms + gap:
                if pa.auto.get("hide"):
                    pa.hide_ms = min(pa.hide_ms, max(la + s["min_tail_ms"], pb.show_ms - gap))
                if pb.show_ms < pa.hide_ms + gap and pb.auto.get("show"):
                    pb.show_ms = min(pa.hide_ms + gap, fb)
                if pb.show_ms < pa.hide_ms:
                    msg = (f"hàng {slot + 1} bận: dòng {b['id']} hiện ({pb.show_ms} ms) khi dòng {a['id']} chưa dọn "
                           f"({pa.hide_ms} ms)")
                    pb.errors.append(msg)
        for line in group:
            lp = places[line["id"]]
            first, last = _times(line)
            if first is not None and lp.show_ms is not None:
                lead = first - lp.show_ms
                if lead < s["min_lead_ms"]:
                    lp.warnings.append(f"đọc trước chỉ {lead} ms (< {s['min_lead_ms']}): hàng bận, cân nhắc chia câu")
                elif lead > s["max_lead_ms"] + 2000 and not lp.auto.get("show"):
                    lp.warnings.append(f"đọc trước {lead} ms: dòng hiện rất sớm")
            if last is not None and lp.hide_ms is not None and lp.hide_ms - last < s["min_tail_ms"] and lp.hide_ms < duration:
                lp.warnings.append(f"giữ đuôi câu chỉ {lp.hide_ms - last} ms")

    # interludes: both rows empty long enough, after a line has been shown
    shown = sorted(((pl.show_ms, pl.hide_ms) for pl in places.values() if pl.show_ms is not None and pl.hide_ms is not None
                    and pl.timed), key=lambda x: x[0])
    interludes = []
    upto = None
    for show, hide in shown:
        if upto is not None and show - upto >= s["interlude_ms"]:
            interludes.append((upto, show))
        upto = hide if upto is None else max(upto, hide)

    countins = derive_countins(p, places, s, warnings)
    for lp in places.values():
        for w in lp.warnings:
            warnings.append({"where": lp.id, "start_ms": lp.show_ms, "message": w})
    return Layout(places, countins, interludes, warnings)


def derive_countins(p: dict, places: dict[str, LinePlace], s: dict, warnings: list[dict]) -> list[dict]:
    """Count-ins: the stored ones (hand-placed or edited), and when `countins_auto`, three dots on the last three checked
    beats before each entry after a long rest (and the first). No beats: none, and a warning (never a tempo guessed)."""
    stored = [dict(c) for c in p.get("countins", [])]
    by_entry = {}
    for line in p["lines"]:
        first, _ = _times(line)
        if first is not None and _fully_timed(line):
            by_entry[first] = line
    out = []
    for c in stored:
        if c.get("enabled") is False:
            continue
        line = by_entry.get(c.get("entry_ms"))
        if c.get("line_id"):
            line = next((x for x in p["lines"] if x["id"] == c["line_id"]), line)
        if line is None:
            warnings.append({"where": c.get("id"), "start_ms": c.get("entry_ms"),
                             "message": "chấm báo vào không trùng tiếng đầu của dòng nào: bỏ qua"})
            continue
        first, _ = _times(line)
        out.append({"id": c["id"], "line_id": line["id"], "slot": places[line["id"]].slot,
                    "ticks_ms": list(c["ticks_ms"]), "entry_ms": first, "auto": False})
    if not p.get("countins_auto") or not s.get("countin", True):
        return out
    have = {c["line_id"] for c in out} | {c.get("line_id") for c in stored if c.get("line_id")}
    beats = sorted(int(b) for b in p.get("beats_ms") or [])
    src = p.get("beats_source")
    guessed = isinstance(src, dict) and src.get("kind") == "auto"  # found by the machine (media.beats): listen
    prev_end = None
    for line in p["lines"]:
        first, last = _times(line)
        if first is None:
            continue
        entry = (prev_end is None) or (first - prev_end >= s["countin_gap_ms"])
        if entry and line["id"] not in have and _fully_timed(line):
            before = [b for b in beats if b <= first - s["countin_guard_ms"] and (prev_end is None or b >= prev_end)]
            ticks = before[-3:]
            ok = len(ticks) == 3 and all(250 <= b - a <= 2000 for a, b in zip(ticks, ticks[1:] + [first]))
            if ok:
                out.append({"id": f"c-{line['id']}", "line_id": line["id"], "slot": places[line["id"]].slot,
                            "ticks_ms": ticks, "entry_ms": first, "auto": True})
                if guessed:
                    warnings.append({"where": line["id"], "start_ms": ticks[0],
                                     "message": f"chấm báo vào theo phách máy dò ({src.get('bpm')} BPM): nghe kiểm"})
            else:
                why = "chưa có phách đã kiểm" if not beats else "không đủ 3 phách hợp lệ trước tiếng đầu"
                warnings.append({"where": line["id"], "start_ms": first,
                                 "message": f"chưa có chấm báo vào ({why}): đặt tay hoặc tắt"})
        if last is not None:
            prev_end = last if prev_end is None else max(prev_end, last)
    out.sort(key=lambda c: c["entry_ms"])
    return out


def split_suggestion(line: dict, s: dict | None = None) -> int | None:
    """Where to split an over-long line: before the token after the longest breath (at least split_gap_ms), else at the
    middle by width (a comma first). Returns the index of the first token of the second part."""
    s = {**DEFAULT_SETTINGS, **(s or {})}
    toks = line["tokens"]
    if len(toks) < 2:
        return None
    best, gap_best = None, -1
    for i in range(1, len(toks)):
        a, b = toks[i - 1].get("end_ms"), toks[i].get("start_ms")
        if a is not None and b is not None and b - a >= s["split_gap_ms"] and b - a > gap_best:
            best, gap_best = i, b - a
    if best is not None:
        return best
    for i in range(1, len(toks)):
        if toks[i - 1]["text"].rstrip().endswith((",", ";", ":", "…", "...")) and abs(i - len(toks) / 2) <= len(toks) / 4:
            return i
    return len(toks) // 2
