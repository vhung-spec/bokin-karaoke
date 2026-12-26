"""Project → ASS karaoke subtitles (libass), one event per shown line, a `\\kf` sweep per token.

Rounding: ASS counts centiseconds. Every absolute time is rounded once, q(ms) = (ms + 5) // 10, and a duration is the
difference of two rounded times; durations are never rounded one by one and added (that drifts by the end of a song). Two
boundaries that round to the same centisecond are an error, not a silent zero-length sweep.

A line `{\\k180}\\h{\\kf49}Trăng{\\k5}\\h{\\kf49}vừa...{\\k0}\\h` waits 1.8 s, sweeps "Trăng" 490 ms, rests 50 ms, sweeps "vừa"...
A rest is a `\\k` (no fill) on the hard space before the next token: the colour stops moving while the singer breathes.
Secondary colour is the waiting text, Primary the sung text. In a duet a line sung by one voice (or both) carries its own two
colours (the template's "duet"), and so do the dots that count it in; a line with no role is written as it always was.
"""

from __future__ import annotations

from pathlib import Path

from .layout import Layout, ass_colour, derive, load_template, role_colours
from .text import TextError, safe_text


class CompileError(ValueError):
    def __init__(self, message: str, where: str = "", start_ms: int | None = None):
        super().__init__(f"{where}: {message}" if where else message)
        self.where, self.start_ms = where, start_ms


def cs(ms: int) -> int:
    """Round an absolute time once (to centiseconds)"""
    return (ms + 5) // 10


def clock(ms: int) -> str:
    minutes, n = divmod(cs(ms), 6000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{n // 100:02}.{n % 100:02}"


def tags(line: dict, show_ms: int) -> str:
    """The karaoke tags of one line shown from show_ms (absolute rounding, rests on hard spaces)"""
    last = cs(show_ms)
    out = []
    prev_end = None
    for tok in line["tokens"]:
        a, b = tok.get("start_ms"), tok.get("end_ms")
        if a is None or b is None:
            raise CompileError("tiếng chưa có mốc", tok["id"], a)
        if prev_end is not None and a < prev_end:
            raise CompileError("tiếng bắt đầu trước khi tiếng trước kết thúc", tok["id"], a)
        start, end = cs(a), cs(b)
        if end <= start:
            raise CompileError(f"đầu và đuôi tròn về cùng một phần trăm giây ({a}–{b} ms)", tok["id"], a)
        if start < last:
            raise CompileError(f"tiếng bắt đầu ({a} ms) trước lúc dòng hiện ({show_ms} ms)", tok["id"], a)
        out.append(r"{\k%d}\h{\kf%d}%s" % (start - last, end - start, safe_text(tok["text"], tok["id"])))
        last, prev_end = end, b
    return "".join(out) + r"{\k0}\h"


HEADER = """[Script Info]
Title: {title}
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{styles}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

ALIGN_TAG = {"center": "", "left": r"\an4", "right": r"\an6"}


def circle(diameter: float) -> str:
    """An ASS vector drawing of a filled circle (in half pixels, \\p2), centred by \\an5"""
    r = round(diameter)  # radius in half pixels = diameter in pixels
    k = round(r * 0.5523)
    path = (f"m {r} 0 b {r} {k} {k} {r} 0 {r} b {-k} {r} {-r} {k} {-r} 0 "
            f"b {-r} {-k} {-k} {-r} 0 {-r} b {k} {-r} {r} {-k} {r} 0")
    return r"{\p2}" + path + r"{\p0}"


def compile_ass(p: dict, template: dict | str | None = None, *, layout: Layout | None = None, fonts_dir: Path | None = None,
                skip_untimed: bool = False, extra_events: list[str] | None = None, script_title: str = "BOKIN karaoke",
                measure_mode: bool = False) -> str:
    """The whole ASS file. skip_untimed: lines without every time are left out (a draft's preview) instead of refused.
    measure_mode: every line alone on its own 100 ms (line k at k*100 ms), no fades, no titles: for measuring the drawn text."""
    if template is None or isinstance(template, str):
        template = load_template(template or p.get("template") or "moon-v1")
    if layout is None:
        layout = derive(p, template, fonts_dir)
    W, H = template["play_res"]
    rows = [HEADER.format(title=script_title, w=W, h=H, styles="\n".join(template["styles"]))]
    n = p["duration_ms"]
    if not isinstance(n, int) or n <= 0:
        raise CompileError("chưa có thời lượng bài (duration_ms)")

    def event(start, end, style, x, y, text, extra="", layer=0):
        if cs(end) <= cs(start):
            return
        rows.append(f"Dialogue: {layer},{clock(start)},{clock(end)},{style},,0,0,0,,"
                    + r"{\pos(%d,%d)%s}" % (x, y, extra) + text + "\n")

    if measure_mode:
        for k, line in enumerate(p["lines"]):
            lp = layout.lines[line["id"]]
            if not lp.timed:
                continue
            body = r"{\k0}\h{\kf1}" + r"{\k0}\h{\kf1}".join(safe_text(t["text"], t["id"]) for t in line["tokens"]) + r"{\k0}\h"
            extra = r"\q2" + ALIGN_TAG[lp.align] + (r"\fscx%d\fscy%d" % (round(lp.scale * 100), round(lp.scale * 100))
                                                     if lp.scale < 1 else "")
            event(k * 100, k * 100 + 100, template["song"]["style"], lp.x, lp.y, body, extra, 1)
        return "".join(rows)

    b = template.get("brand")
    if b:
        event(0, n, b["style"], b["x"], b["y"], b["text"], b.get("extra", ""))
    t = template.get("title")
    if t and p.get("title"):
        event(0, min(t["until_ms"], n), t["style"], t["x"], t["y"], safe_text(p["title"], "title"), t.get("extra", ""))
    lab = template.get("label")
    if lab:
        genre = p.get("genre_label") or ""
        key = p.get("key_label") or ""
        parts = [safe_text(x, "label") for x in (genre, key.upper()) if x and x.strip()]
        if parts:
            event(0, min(lab["until_ms"], n), lab["style"], lab["x"], lab["y"], lab.get("sep", "  ").join(parts),
                  lab.get("extra", ""))
    il = template.get("interlude")
    if il:
        for a, z in layout.interludes:
            event(a, z - il.get("before_ms", 0), il["style"], il["x"], il["y"], il["text"], il.get("extra", ""))
    ci = template.get("countin")
    lines_by_id = {line["id"]: line for line in p["lines"]}
    if ci:
        for c in layout.countins:
            lp = layout.lines[c["line_id"]]
            if skip_untimed and not lp.timed:
                continue
            ticks = c["ticks_ms"]
            rc = role_colours(template, lines_by_id[c["line_id"]].get("role"))
            on = f"&H{ass_colour(rc['sung'])[4:]}&" if rc else ci["on"]
            y = lp.y + ci["dy"][lp.slot]
            if ci.get("anchor") == "start":
                x, extra = int(lp.left + 12), r"\an4"
            else:
                x, extra = lp.x, ""
            for i, (at, until) in enumerate(zip(ticks, ticks[1:] + [c["entry_ms"]])):
                if ci.get("glyph"):
                    # the starter's form: a character, drawn only if some font on the machine has it
                    dots = ci.get("sep", "  ").join(r"{\c%s}%s" % (on if j >= i else ci["off"], ci["glyph"])
                                                    for j in range(3))
                    event(at, until, ci["style"], x, y, dots, extra)
                    continue
                # vector circles: no font needed, the same on every machine
                d, pitch = ci.get("dot_px", 31), ci.get("pitch_px", 60)
                first = x + (d / 2 if ci.get("anchor") == "start" else -pitch)
                for j in range(3):
                    event(at, until, ci["style"], round(first + j * pitch), y, circle(d),
                          r"\an5\c%s" % (on if j >= i else ci["off"]))
    fade = template.get("fade", {"in_max_ms": 120, "out_max_ms": 150})
    for line in p["lines"]:
        lp = layout.lines[line["id"]]
        if not lp.timed:
            if skip_untimed:
                continue
            missing = next(t for t in line["tokens"] if t.get("start_ms") is None or t.get("end_ms") is None)
            raise CompileError("dòng còn tiếng chưa có mốc", missing["id"])
        if lp.errors and not skip_untimed:
            raise CompileError("; ".join(lp.errors), line["id"], lp.show_ms)
        show, hide = lp.show_ms, lp.hide_ms
        first, last = line["tokens"][0]["start_ms"], line["tokens"][-1]["end_ms"]
        if not (0 <= show <= first and last <= hide <= n):
            raise CompileError(f"cần 0 ≤ hiện ({show}) ≤ tiếng đầu ({first}) và tiếng cuối ({last}) ≤ dọn ({hide}) ≤ {n}",
                               line["id"], show)
        lead = min(fade["in_max_ms"], first - show)
        tail = min(fade["out_max_ms"], hide - last)
        extra = r"\q2" + ALIGN_TAG[lp.align] + r"\fad(%d,%d)" % (lead, tail)
        if lp.scale < 1:
            extra += r"\fscx%d\fscy%d" % (round(lp.scale * 100), round(lp.scale * 100))
        rc = role_colours(template, line.get("role"))
        if rc:
            extra += rf"\1c&H{ass_colour(rc['sung'])[4:]}&\2c&H{ass_colour(rc['unsung'])[4:]}&"
        try:
            body = tags(lines_by_id[line["id"]], show)
        except TextError as e:
            raise CompileError(str(e), line["id"], show) from None
        event(show, hide, template["song"]["style"], lp.x, lp.y, body, extra, 1)
    for e in extra_events or []:
        rows.append(e if e.endswith("\n") else e + "\n")
    return "".join(rows)


def preview_label_event(text: str, start_ms: int, end_ms: int) -> str:
    """A small label naming what is being previewed (not in the final file)"""
    t = safe_text(text, "preview")
    return (f"Dialogue: 9,{clock(start_ms)},{clock(end_ms)},Label,,0,0,0,,"
            + r"{\pos(1840,40)\an9\fs28\bord2\1c&H00FFFFFF&}" + t + "\n")
