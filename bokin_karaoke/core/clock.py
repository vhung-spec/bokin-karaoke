"""Clock maps: a source's times (a take, Suno's word times, another export) to the backing's times. Applied once, at import.

- A fixed offset: t_backing = t_source + offset_ms (a 2 s intro added at the start: 12 400 → 14 400).
- Anchors: pairs (source, backing) locked by the editor, in the same order on both sides. Between two anchors the map is
  linear; times are never interpolated across a cut.
- Segments: stretches of the source placed somewhere in the backing (an inserted 4 s of guitar at 60 s: [0, 60 000) stays,
  [60 000, end) moves +4 000). A token that crosses a segment's edge is marked for checking, not split or guessed.

Only lyric times are mapped. The audio is never stretched.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


class ClockError(ValueError):
    pass


@dataclass
class Segment:
    src_from: int
    src_to: int
    dst_from: int
    dst_to: int

    def scale(self) -> float:
        return (self.dst_to - self.dst_from) / (self.src_to - self.src_from)

    def map(self, t: float) -> int:
        return int(round(self.dst_from + (t - self.src_from) * self.scale()))


class ClockMap:
    def __init__(self, segments: list[Segment], kind: str, params: dict):
        if not segments:
            raise ClockError("ánh xạ rỗng")
        for s in segments:
            if s.src_to <= s.src_from or s.dst_to <= s.dst_from:
                raise ClockError(f"đoạn ánh xạ sai {asdict(s)}")
        for a, b in zip(segments, segments[1:]):
            if b.src_from < a.src_to or b.dst_from < a.dst_to:
                raise ClockError("các đoạn ánh xạ chồng nhau hoặc đảo thứ tự")
        self.segments, self.kind, self.params = segments, kind, params

    @classmethod
    def offset(cls, offset_ms: int, span: tuple[int, int] = (-10**9, 10**9)) -> "ClockMap":
        a, z = span
        return cls([Segment(a, z, a + offset_ms, z + offset_ms)], "offset", {"offset_ms": offset_ms})

    @classmethod
    def identity(cls) -> "ClockMap":
        return cls.offset(0)

    @classmethod
    def anchors(cls, pairs: list[tuple[int, int]], *, extend: bool = True) -> "ClockMap":
        """Linear between consecutive anchors. One anchor: a fixed offset. With extend, the first and last pieces carry on
        before the first and after the last anchor with the offset there (no scaling outside the anchors)."""
        pairs = sorted(pairs)
        if not pairs:
            raise ClockError("chưa có điểm neo")
        for (s0, d0), (s1, d1) in zip(pairs, pairs[1:]):
            if s1 <= s0 or d1 <= d0:
                raise ClockError("điểm neo đảo thứ tự hoặc trùng nhau")
        if len(pairs) == 1:
            return cls.offset(pairs[0][1] - pairs[0][0])
        segs = []
        if extend:
            s0, d0 = pairs[0]
            segs.append(Segment(s0 - 10**8, s0, d0 - 10**8, d0))
        for (s0, d0), (s1, d1) in zip(pairs, pairs[1:]):
            segs.append(Segment(s0, s1, d0, d1))
        if extend:
            s1, d1 = pairs[-1]
            segs.append(Segment(s1, s1 + 10**8, d1, d1 + 10**8))
        return cls(segs, "anchors", {"pairs": [list(p) for p in pairs]})

    @classmethod
    def splices(cls, pieces: list[tuple[int, int, int]]) -> "ClockMap":
        """pieces: (src_from, src_to, dst_from) each placed as is (no scaling)"""
        segs = [Segment(a, z, d, d + (z - a)) for a, z, d in pieces]
        return cls(segs, "splices", {"pieces": [list(p) for p in pieces]})

    @classmethod
    def edits(cls, changes: list[tuple[int, int]], offset_ms: int = 0) -> "ClockMap":
        """The backing re-cut: changes (at_src_ms, length_ms) in source time, a positive length inserted there (an
        interlude made longer), a negative one removed from there on. Times after each change move once, by the sum."""
        far = 10**9
        pieces = []
        a, shift = -far, offset_ms
        for at, length in sorted(changes):
            if length >= 0:
                pieces.append((a, at, a + shift))
                a, shift = at, shift + length
            else:
                pieces.append((a, at, a + shift))
                a, shift = at - length, shift + length
        pieces.append((a, far, a + shift))
        m = cls.splices([p for p in pieces if p[1] > p[0]])
        m.kind, m.params = "edits", {"changes": [list(c) for c in sorted(changes)], "offset_ms": offset_ms}
        return m

    @classmethod
    def from_dict(cls, d: dict | None) -> "ClockMap":
        if not d or d.get("kind") in (None, "identity"):
            return cls.identity()
        if d["kind"] == "offset":
            return cls.offset(int(d["offset_ms"]))
        if d["kind"] == "anchors":
            return cls.anchors([tuple(x) for x in d["pairs"]])
        if d["kind"] == "edits":
            return cls.edits([tuple(x) for x in d["changes"]], int(d.get("offset_ms", 0)))
        if d["kind"] == "splices":
            return cls.splices([tuple(x) for x in d["pieces"]])
        raise ClockError(f"không rõ kiểu ánh xạ {d.get('kind')!r}")

    def as_dict(self) -> dict:
        return {"kind": self.kind, **self.params}

    def segment_of(self, t: float) -> int | None:
        for i, s in enumerate(self.segments):
            if s.src_from <= t < s.src_to:
                return i
        return None

    def map_point(self, t: float) -> int | None:
        i = self.segment_of(t)
        return None if i is None else self.segments[i].map(t)

    def map_span(self, a: float, b: float) -> tuple[int | None, int | None, list[str]]:
        """A token's [a, b) to the backing. Both ends in one segment; else marked (a cut runs through it)."""
        ia, ib = self.segment_of(a), self.segment_of(max(a, b - 1))
        if ia is None and ib is None:
            return None, None, ["ngoài vùng đã ánh xạ: không có trong bản đệm"]
        if ia != ib:
            reasons = ["cần kiểm cắt ghép: tiếng nằm ngang điểm ghép"]
            ma = self.segments[ia].map(a) if ia is not None else None
            mb = self.segments[ib].map(b) if ib is not None else None
            return ma, mb, reasons
        seg = self.segments[ia]
        return seg.map(a), seg.map(b), []
