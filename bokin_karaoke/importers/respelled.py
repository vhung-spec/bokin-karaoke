"""Suno's word times when Suno sang a respelled copy of the lyrics (Lời Đồng Âm: "Tr iều u" sung for "Chiều").

The respelled text is what Suno was given. A syllable there may be split ("Tr uy ện"), spelled another way that sounds
the same ("kon" for "con": k/c, tr/ch, s/x, d/gi/r/v, ph/f, ngh/ng, gh/g, y/i; tones are not compared), and followed by
letters that only lengthen it: its last letter again, without a tone ("mưa a", "thuyềnn", "nhỏ o"). Suno's words follow
that text and often hold the end of one syllable with the start of the next ("a suống").

1. Suno's letters are matched to the respelled letters in order (the same letters, or the longest common runs where Suno
   wrote something else); inside one Suno word its time is shared out by letter.
2. The respelled pieces are grouped onto the syllables of the approved lyrics: a group reads as its syllable once the
   equivalences are applied, followed only by its last letter repeated without a tone. A syllable that no group reads as
   is paired with the pieces sung in its place and reported ("khác chữ"); pieces left over are reported as extra.
3. A syllable gets the time from its first letter's start to its last letter's end (the lengthening letters included).
   A boundary between two syllables that falls inside one Suno word longer than SHARED_NOTE_MS is marked "mốc tạm" for
   listening, on the syllable that starts there.
4. When all that comes before that boundary in the Suno word is lengthening letters of the syllable before ("a suống" for
   "mưa a | xuống"), the boundary is the start of the Suno word: Suno starts such a word where the next syllable is sung
   (a real song, 28 of 28: a model heard it there, median 2% into the word; the share by letter put it 17-33% in), and
   the syllable before is held up to it (Suno's word for its other letters ends there, or the voice is still on it).
   Still "mốc tạm": listened to, and the machine may propose another time.

The approved lyrics are never changed: what is shown is the approved text, the respelled text only carries the times.
"""

from __future__ import annotations

import difflib
import hashlib
import re
import unicodedata as ud
from dataclasses import dataclass
from pathlib import Path

from ..core.text import nfc
from .timing import BOUNDARY_REASON, TEMP_REASON, Word, suno_rows

TONES = {"\u0300", "\u0301", "\u0303", "\u0309", "\u0323"}
VOWELS = set("aăâeêioôơuưy")
# onsets that sound the same (all accents, or the one Suno sings): mapped to one spelling before comparing
ONSETS = (("ngh", "ng"), ("gh", "g"), ("tr", "ch"), ("ph", "f"), ("gi", "z"), ("d", "z"), ("r", "z"), ("v", "z"),
          ("k", "c"), ("s", "x"))
_I_Y = re.compile(r"^(ng|nh|ch|th|kh|qu|[bcđfghklmnpqstxz])?y$")  # "ly"/"li", "quý"/"quí": the same syllable
SHARED_NOTE_MS = 150  # a boundary inside a longer Suno word is only a share by letter count: listen
MAX_GROUP = 8  # pieces one syllable may take (split onset, rime, lengthening letters)
MAX_EXTRA = 4  # pieces sung before a syllable with no syllable of their own
EXTRA, MISSING, SUBST = 1.0, 1.0, 1.2  # costs of grouping: an extra piece, a syllable not sung, one sung otherwise
BEAM = 64


class RespellError(ValueError):
    pass


def letters(s: str) -> list[str]:
    return [c for c in nfc(s).lower() if c.isalpha()]


def toneless(c: str) -> str:
    return ud.normalize("NFC", "".join(x for x in ud.normalize("NFD", c) if x not in TONES))


def has_tone(c: str) -> bool:
    return any(x in TONES for x in ud.normalize("NFD", c))


def canon(word: str) -> str:
    """One spelling for the ways a syllable may be respelled and still be sung the same (no tones)."""
    w = "".join(toneless(c) for c in letters(word))
    for a, b in ONSETS:
        if w.startswith(a):
            rest = w[len(a):]
            if a == "gi" and not (rest and rest[0] in VOWELS):
                w = "zi" + rest  # "gì", "gìn": the i is the vowel
            else:
                w = b + rest
            break
    if w.startswith("y"):
        w = "i" + w[1:]
    m = _I_Y.match(w)
    if m:
        w = (m.group(1) or "") + "i"
    return w


@dataclass
class Piece:
    text: str
    letters: list[str]
    line_start: bool


_TAG = re.compile(r"\[[^\]]*\]")


def read_pieces(text: str) -> list[Piece]:
    """The respelled lyrics as Suno got them: pieces with letters, in order (section tags in brackets left out)."""
    out = []
    for row in nfc(text).splitlines():
        first = True
        for raw in _TAG.sub(" ", row).split():
            ls = letters(raw)
            if ls:
                out.append(Piece(raw, ls, first))
                first = False
    return out


def looks_respelled(tokens: list[str]) -> tuple[bool, list[str]]:
    """Lyrics that are the respelled copy rather than the words to show: many pieces with no vowel ("Tr", "g", "hh")."""
    bare = [t for t in tokens if letters(t) and not any(toneless(c) in VOWELS for c in letters(t))]
    return (len(bare) >= 3 and len(bare) >= 0.05 * max(1, len(tokens))), list(dict.fromkeys(bare))[:6]


def _cores(raw: list[str]) -> list[int]:
    """How many letters at the end may be lengthening letters (0 first): the last letter repeated without a tone."""
    if not raw:
        return [0]
    last = raw[-1]
    if has_tone(last):
        return [0]
    run = 0
    while run < len(raw) and raw[len(raw) - 1 - run] == last:
        run += 1
    ns = list(range(run))  # keep at least one of the run as the syllable's own letter
    if run < len(raw) and toneless(raw[len(raw) - 1 - run]) == last:
        ns.append(run)  # "ở ơ": the toned letter is the syllable's, the plain one lengthens it
    return ns


class _Spans:
    """canon readings of runs of pieces, cached"""

    def __init__(self, pieces: list[Piece]):
        self.pieces = pieces
        self.cache: dict[tuple[int, int], list[str]] = {}

    def readings(self, j: int, e: int) -> list[str]:
        key = (j, e)
        if key not in self.cache:
            raw = [c for p in self.pieces[j:e] for c in p.letters]
            self.cache[key] = [canon("".join(raw[: len(raw) - n])) for n in _cores(raw)]
        return self.cache[key]


def _relaxer(new: dict, how: dict):
    def relax(e: int, c: float, b: tuple[int, int, int, str]) -> None:
        if e not in new or c < new[e] - 1e-9:  # a tie keeps the first way found
            new[e], how[e] = c, b
    return relax


def group(tokens: list[str], pieces: list[Piece]) -> list[tuple[str, int | None, int, int]]:
    """The pieces onto the tokens, in order: a list of (kind, token index, first piece, end piece) with kind "match"
    (the pieces read as the token), "subst" (sung otherwise), "missing" (no piece), "extra" (pieces of no token)."""
    targets = [canon(t) for t in tokens]
    spans = _Spans(pieces)
    M = len(pieces)
    frontier: dict[int, float] = {0: 0.0}
    back: list[dict[int, tuple[int, int, int, str]]] = []
    for i, t in enumerate(targets):
        new: dict[int, float] = {}
        how: dict[int, tuple[int, int, int, str]] = {}
        relax = _relaxer(new, how)
        for j in sorted(frontier, reverse=True):  # on a tie the earlier syllable keeps the lengthening pieces
            c0 = frontier[j]
            for skip in range(MAX_EXTRA + 1):
                js = j + skip
                if js >= M:
                    break
                if t:
                    for e in range(min(M, js + MAX_GROUP), js, -1):
                        if t in spans.readings(js, e):
                            relax(e, c0 + skip * EXTRA, (j, js, e, "match"))
            for k in range(1, 5):
                if j + k <= M:
                    relax(j + k, c0 + SUBST + 0.5 * (k - 1), (j, j, j + k, "subst"))
            relax(j, c0 + MISSING, (j, j, j, "missing"))
        best = sorted(new.items(), key=lambda kv: (kv[1], -kv[0]))[:BEAM]
        frontier = dict(best)
        back.append({e: how[e] for e, _ in best})
    end = min(frontier, key=lambda j: (frontier[j] + (M - j) * EXTRA, -j))
    out: list[tuple[str, int | None, int, int]] = []
    if end < M:
        out.append(("extra", None, end, M))
    j = end
    for i in range(len(targets) - 1, -1, -1):
        prev, js, e, kind = back[i][j]
        out.append((kind, i, js, e))
        if js > prev:
            out.append(("extra", None, prev, js))
        j = prev
    if j > 0:
        out.append(("extra", None, 0, j))
    out.reverse()
    return out


def letter_times(pieces: list[Piece], rows: list[dict]) -> tuple[list[tuple | None], list[int | None], dict]:
    """For each letter of the pieces: (start, end) in ms and the Suno row it came from (None where Suno has no such
    letter). Inside one row the time is shared out by letter."""
    ours = [c for p in pieces for c in p.letters]
    theirs, t_time, t_row = [], [], []
    for r, row in enumerate(rows):
        ls = letters(_TAG.sub(" ", row["text"]))
        a, b = row["start_ms"], row["end_ms"]
        for k, c in enumerate(ls):
            theirs.append(c)
            t_row.append(r)
            if a is None or b is None:
                t_time.append(None)
            else:
                t_time.append((a + (b - a) * k / len(ls), a + (b - a) * (k + 1) / len(ls)))
    times: list[tuple | None] = [None] * len(ours)
    row_of: list[int | None] = [None] * len(ours)
    if ours == theirs:
        times, row_of = list(t_time), list(t_row)
        same = len(ours)
    else:
        sm = difflib.SequenceMatcher(None, ours, theirs, autojunk=False)
        same = 0
        for bl in sm.get_matching_blocks():
            for k in range(bl.size):
                times[bl.a + k] = t_time[bl.b + k]
                row_of[bl.a + k] = t_row[bl.b + k]
            same += bl.size
    return times, row_of, {"ours": len(ours), "theirs": len(theirs), "same": same}


def read(path: Path, sung_lyrics: str, tokens: list[str], duration_ms: int | None = None,
         sung_name: str = "") -> tuple[list[Word], str, list[str]]:
    """Suno's word times for the respelled lyrics, as words of the approved tokens (texts equal where the pieces read as
    the token), ready for timing.plan."""
    pieces = read_pieces(sung_lyrics)
    if not pieces:
        raise RespellError("lời đổi chữ trống")
    rows, unit, notes = suno_rows(path, duration_ms)
    times, row_of, lt = letter_times(pieces, rows)
    if lt["same"] < 0.5 * lt["ours"]:
        raise RespellError(f"mốc Suno không theo lời đổi chữ này ({lt['same']}/{lt['ours']} chữ cái khớp): kiểm đúng tệp")
    ours = [c for p in pieces for c in p.letters]
    first_letter = []
    n = 0
    for p in pieces:
        first_letter.append(n)
        n += len(p.letters)
    first_letter.append(n)
    groups = group(tokens, pieces)
    words: list[Word] = []
    span_of: list[tuple[int, int]] = []  # each word's first and last letter
    counted = {"match": 0, "subst": 0, "missing": 0, "extra": 0}
    shared = 0
    for kind, ti, a, b in groups:
        counted[kind] += b - a if kind == "extra" else 1
        if kind == "missing":
            continue
        la, lb = first_letter[a], first_letter[b] - 1
        span_of.append((la, lb))
        timed = [x for x in range(la, lb + 1) if times[x] is not None]
        reasons: list[str] = []
        start = round(times[timed[0]][0]) if timed else None
        end = round(times[timed[-1]][1]) if timed else None
        if timed and len(timed) < lb - la + 1:
            reasons.append(f"{TEMP_REASON}: Suno thiếu {lb - la + 1 - len(timed)} chữ cái của tiếng này: nghe kiểm")
        if any(row_of[x] is not None and not rows[row_of[x]]["success"] for x in range(la, lb + 1)):
            reasons.append("Suno báo căn chữ này không thành công")
        text = tokens[ti] if kind == "match" else " ".join(p.text for p in pieces[a:b])
        words.append(Word(text, start, end, pieces[a].line_start, reasons=reasons))
    # a boundary inside one long Suno word is only a share by letter count: marked once, on the word that starts there;
    # after lengthening letters only, it is the word's start (4. above)
    held = 0
    for k, (w, (la, _)) in enumerate(zip(words, span_of)):
        r = row_of[la]
        if la == 0 or r is None or row_of[la - 1] != r:
            continue
        a, b = rows[r]["start_ms"], rows[r]["end_ms"]
        if a is None or b is None or b - a <= SHARED_NOTE_MS:
            continue
        before = words[k - 1] if k else None
        if (before is not None and span_of[k - 1][1] == la - 1 and (before.start_ms is None or before.start_ms < a)
                and _held_into(ours, row_of, span_of[k - 1], r)):
            w.start_ms = before.end_ms = round(a)
            w.reasons.append(f"{BOUNDARY_REASON} ở đầu một chữ Suno dài {b - a} ms, sau chữ kéo dài của tiếng trước:"
                             " nghe kiểm")
            held += 1
        else:
            w.reasons.append(f"{BOUNDARY_REASON} nằm giữa một chữ Suno dài {b - a} ms (chia theo số chữ cái): nghe kiểm")
            shared += 1
    name = f" ({sung_name})" if sung_name else ""
    notes.append(f"lời Suno đã đổi chữ{name}: {len(pieces)} mảnh ghép về {counted['match'] + counted['subst']} tiếng")
    if lt["same"] < lt["ours"] or lt["same"] < lt["theirs"]:
        notes.append(f"{lt['ours'] - lt['same']} chữ cái của lời đổi chữ không có trong mốc Suno, {lt['theirs'] - lt['same']}"
                     " chữ cái của Suno không có trong lời đổi chữ: kiểm đúng tệp, nghe kiểm các tiếng đó")
    if counted["subst"]:
        notes.append(f"{counted['subst']} tiếng của lời duyệt không đọc ra từ lời đổi chữ (khác chữ): nghe kiểm")
    if counted["extra"]:
        notes.append(f"{counted['extra']} mảnh của lời đổi chữ không thuộc tiếng nào của lời duyệt")
    if shared:
        notes.append(f"{shared} ranh giới giữa hai tiếng nằm giữa một chữ Suno dài hơn {SHARED_NOTE_MS} ms (chia theo số"
                     " chữ cái): mốc tạm, nghe kiểm")
    if held:
        notes.append(f"{held} ranh giới sau chữ kéo dài đặt ở đầu chữ Suno chứa nó (tiếng trước ngân tới đó): mốc tạm,"
                     " nghe kiểm")
    return words, unit, notes


def _held_into(ours: list[str], row_of: list[int | None], span: tuple[int, int], r: int) -> bool:
    """The letters of the syllable before (span: first and last letter) that are in Suno word r are only its
    lengthening letters, and its own letters end in an earlier word."""
    pa, pb = span
    inside = 0
    while pb - inside >= pa and row_of[pb - inside] == r:
        inside += 1
    if not inside or pb - inside < pa or row_of[pb - inside] is None or any(row_of[x] == r for x in range(pa, pb - inside)):
        return False
    return inside in _cores(ours[pa:pb + 1])


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
