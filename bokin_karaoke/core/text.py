"""Vietnamese lyric text: what is shown, what is matched, how a line is cut into sung syllables (tiếng).

Rules (BOKIN plan, step 4):
- The editor's text is kept as typed (`lyrics_raw`). What is shown is its Unicode NFC form. What is matched (against Suno's
  words or a model's) is a separate form: lower case, no punctuation. The form without diacritics (`bare`) only helps find
  candidates; nothing is ever replaced by it: "má", "mà", "mã", "mạ" stay four different words.
- A line is cut at spaces: one Vietnamese syllable per token ("quê hương" is two). Punctuation belongs to the nearest token and
  never gets a sweep of its own.
- A section label on a line of its own ("[Điệp khúc]", "ĐK:") is kept apart from the sung words. Text in brackets inside a
  line is never dropped: it is kept and flagged, because it may be a backing vocal or an instruction.
- Characters that would become ASS commands or control characters are refused with their place, never removed quietly.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field


class TextError(ValueError):
    """Text that cannot be shown safely; `where` says which line or token and at which character."""

    def __init__(self, message: str, where: str = ""):
        super().__init__(f"{where}: {message}" if where else message)
        self.where = where


ASS_UNSAFE = set("{}\\")


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def unsafe_chars(s: str) -> list[tuple[int, str, str]]:
    """(index, char, why) for every character that cannot go into an ASS event as text"""
    out = []
    for i, ch in enumerate(s):
        cat = unicodedata.category(ch)
        if ch in ASS_UNSAFE:
            out.append((i, ch, "ký tự lệnh ASS"))
        elif cat in ("Cc", "Cf", "Co", "Cs", "Cn"):
            out.append((i, ch, f"ký tự điều khiển/không in được U+{ord(ch):04X}"))
        elif cat in ("Zl", "Zp"):
            out.append((i, ch, f"xuống dòng U+{ord(ch):04X}"))
    return out


def safe_text(s, where: str = "") -> str:
    """NFC text that can be put in an ASS event as is; TextError naming the place otherwise"""
    if not isinstance(s, str) or not s.strip():
        raise TextError("văn bản rỗng", where)
    s = nfc(s)
    bad = unsafe_chars(s)
    if bad:
        i, ch, why = bad[0]
        raise TextError(f"{why} {ch!r} ở ký tự {i + 1} của {s!r}", where)
    return s


def is_wordy(piece: str) -> bool:
    return any(unicodedata.category(c)[0] in "LN" for c in piece)


def match_form(s: str) -> str:
    """Lower case NFC without punctuation: what is compared between two sources of the same words"""
    s = nfc(s).lower()
    return "".join(c for c in s if unicodedata.category(c)[0] in "LN")


def bare(s: str) -> str:
    """No diacritics, đ as d: for finding candidates only"""
    s = unicodedata.normalize("NFD", match_form(s))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d")


_ONSET = r"(?:ngh|ng|nh|ch|tr|th|ph|kh|gh|gi|qu|[bcdghklmnprstvx])?"
_SYLLABLE = re.compile(rf"^{_ONSET}[aeiouy]{{1,3}}(?:ng|nh|ch|[cmnpt])?$")


def looks_vietnamese(token: str) -> bool:
    """A syllable shaped like Vietnamese (onset, vowels, ending). A hint only: a foreign word or an abbreviation is flagged
    for the editor to give its reading, it is never changed."""
    b = bare(token)
    if not b or not b.isalpha():
        return False
    return bool(_SYLLABLE.match(b))


def tokenize(line: str) -> list[str]:
    """A lyric line to its tokens: split at whitespace, punctuation-only pieces joined to the token before (or after, at the
    start of the line). The text of each token is the NFC of what was typed."""
    pieces = nfc(line).split()
    out: list[str] = []
    pending = ""
    for p in pieces:
        if is_wordy(p):
            out.append(pending + p)
            pending = ""
        elif out:
            out[-1] += p
        else:
            pending += p
    if pending:
        if out:
            out[-1] += pending
        else:
            return []
    return out


def review_reasons(token: str, in_brackets: bool = False) -> list[str]:
    """Why a token should be looked at by the editor before it is trusted (never changes the token)"""
    reasons = []
    core = "".join(c for c in token if unicodedata.category(c)[0] in "LN")
    if any(c.isdigit() for c in core):
        reasons.append("số: cần ghi cách đọc")
    elif core and not looks_vietnamese(core):
        if core.isupper() and len(core) > 1:
            reasons.append("chữ viết tắt: cần ghi cách đọc")
        else:
            reasons.append("không giống một tiếng Việt: tên riêng/từ ngoại ngữ? cần ghi cách đọc")
    if in_brackets:
        reasons.append("trong ngoặc: lời bè hay chỉ dẫn? quyết định hiện hay bỏ")
    return reasons


SECTION_WORDS = (
    "điệp khúc", "phiên khúc", "đk", "dk", "pk", "verse", "chorus", "pre-chorus", "pre chorus", "bridge", "intro", "outro",
    "interlude", "hook", "dạo", "nhạc dạo", "gian tấu", "kết", "đoạn kết", "coda", "lặp lại", "repeat", "instrumental",
)
_LABEL_LINE = re.compile(r"^\s*\[([^\[\]]+)\]\s*$")
_LABEL_PREFIX = re.compile(r"^\s*((?:điệp khúc|phiên khúc|đk|dk|pk)\s*\d*)\s*:\s*(.*)$", re.IGNORECASE)
_REPEAT = re.compile(r"^\s*(?:lặp lại|lap lai|repeat)\s*:\s*(.+?)\s*$", re.IGNORECASE)


ROLES = {"solo": "đơn ca", "male": "nam", "female": "nữ", "both": "cùng hát", "harmony": "hát bè"}  # who sings a line
_ROLE_FILL = {"giọng", "ca", "sĩ", "hát", "vocal", "vocals", "voice", "singer", "lead"}
_ROLE_WORDS = {"nam": "male", "male": "male", "nữ": "female", "female": "female"}
_ROLE_BOTH = {"song ca", "cùng hát", "hát chung", "hợp ca", "cả hai", "duet", "both", "together", "nam nữ", "nữ nam", "nam và nữ",
              "nữ và nam", "male and female", "female and male"}
_ROLE_BACK = {"bè", "hát bè", "harmony", "backing vocal", "backing vocals"}
_ROLE_PREFIX = re.compile(r"^\s*(?:[\[(]\s*(?P<a>[^\[\]():]{2,30})\s*[\])]\s*:?|(?P<b>[^\[\]():]{2,30}?)\s*:)\s*(?P<rest>.*)$")


def role_of(label: str) -> str | None:
    """Who a mark in the lyrics names: "Nam", "Giọng nữ", "Điệp khúc - Nam", "Nam + Nữ", "Duet"... or None"""
    found = set()
    for part in re.split(r"[:,/|&+–—]|\s-\s", nfc(label).lower()):
        words = part.split()
        text = " ".join(words)
        core = [w for w in words if w not in _ROLE_FILL]
        if text in _ROLE_BOTH or " ".join(core) in _ROLE_BOTH:
            return "both"
        if text in _ROLE_BACK:
            found.add("harmony")
        elif len(core) == 1 and core[0] in _ROLE_WORDS:
            found.add(_ROLE_WORDS[core[0]])
    if {"male", "female"} <= found:
        return "both"
    return next((r for r in ("male", "female", "harmony") if r in found), None)


@dataclass
class ParsedLine:
    text: str  # the line as typed (NFC)
    tokens: list[str]
    reasons: list[list[str]]  # per token
    section: str | None = None
    line_reasons: list[str] = field(default_factory=list)
    role: str = "solo"  # who sings it, from a mark in the lyrics


@dataclass
class ParsedLyrics:
    lines: list[ParsedLine]
    sections: list[dict]  # {"label", "first_line"} in order
    repeats: list[dict]  # {"label", "at_line", "of_lines"}: a section sung again (expanded with new IDs)
    notes: list[str]


def parse_lyrics(raw: str) -> ParsedLyrics:
    """Lyrics as typed (UTF-8, any normalisation) to lines of tokens, in the order they are sung.

    - `[Label]` on its own line starts a section; `ĐK: words` starts one and keeps the words.
    - `[Lặp lại: Label]` (or `[Repeat: Label]`) sings that section's lines again: each repetition gets lines and tokens of
      its own (new IDs, own times), and says which lines it repeats.
    - Who sings: `[Nam]`, `[Điệp khúc - Nữ]`, `[Song ca]` hold until the next label; `Nam: words` (or `(Nữ) words`) until
      the next mark or label. The mark is not a sung word.
    - Blank lines are paragraph breaks only.
    """
    text = nfc(raw.replace("\r\n", "\n").replace("\r", "\n")).lstrip("\ufeff")
    lines: list[ParsedLine] = []
    sections: list[dict] = []
    repeats: list[dict] = []
    notes: list[str] = []
    current: str | None = None
    role = "solo"
    by_label: dict[str, list[int]] = {}
    for n, row in enumerate(text.split("\n"), 1):
        if not row.strip():
            continue
        m = _LABEL_LINE.match(row)
        if m:
            label = m.group(1).strip()
            r = _REPEAT.match(label)
            if r:
                target = r.group(1).strip()
                key = target.lower()
                if key not in by_label:
                    notes.append(f"dòng {n}: không thấy đoạn '{target}' để lặp lại; bỏ qua chỉ dẫn")
                    continue
                src = by_label[key]
                repeats.append({"label": target, "at_line": len(lines), "of_lines": list(src)})
                for i in src:
                    o = lines[i]
                    lines.append(ParsedLine(o.text, list(o.tokens), [list(x) for x in o.reasons], target,
                                            o.line_reasons + [f"lặp lại đoạn '{target}'"], o.role))
                current, role = None, "solo"
                continue
            current, role = label, role_of(label) or "solo"
            sections.append({"label": label, "first_line": len(lines)})
            by_label.setdefault(label.lower(), [])
            continue
        m = _LABEL_PREFIX.match(row)
        if m and m.group(1).strip().lower().rstrip("0123456789 ") in ("điệp khúc", "phiên khúc", "đk", "dk", "pk"):
            current, role = m.group(1).strip(), "solo"
            sections.append({"label": current, "first_line": len(lines)})
            by_label.setdefault(current.lower(), [])
            row = m.group(2)
            if not row.strip():
                continue
        m = _ROLE_PREFIX.match(row)
        who = role_of(m.group("a") or m.group("b")) if m else None
        if who:
            role, row = who, m.group("rest")
            if not row.strip():
                continue
        toks = tokenize(row)
        if not toks:
            notes.append(f"dòng {n}: chỉ có dấu câu, bỏ qua")
            continue
        reasons, depth = [], 0
        for t in toks:
            inside = depth > 0 or t.startswith("(")
            depth += t.count("(") - t.count(")")
            depth = max(depth, 0)
            reasons.append(review_reasons(t, inside))
        line_reasons = []
        stripped = row.strip()
        if stripped.startswith("(") and stripped.endswith(")"):
            line_reasons.append("cả dòng trong ngoặc: lời bè hay chỉ dẫn?")
        lines.append(ParsedLine(nfc(row.strip()), toks, reasons, current, line_reasons, role))
        if current is not None:
            by_label.setdefault(current.lower(), []).append(len(lines) - 1)
    sung = {r: sum(1 for line in lines if line.role == r) for r in ROLES}
    if sung["solo"] < len(lines):
        notes.append("vai đọc từ lời: " + ", ".join(f"{n} dòng {ROLES[r]}" for r, n in sung.items() if n))
    return ParsedLyrics(lines, sections, repeats, notes)
