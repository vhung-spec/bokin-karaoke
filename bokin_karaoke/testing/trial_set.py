"""K8: a made-up trial set for trying the set's commands (bo-thu) without any real song.

Eight short synthetic songs (testing.synth, lyrics written for the tests: lines of the two test songs, four per song, no
line in two songs), three in the pilot group and five held out, with a danh-sach.csv that points at them. `tap` stands
in for the person who taps the gold by ear: it copies the answer with a little jitter into a gold project and locks most
of it. Numbers measured on this set say the commands work, not how well anything is timed on a real song.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import numpy as np

from ..core.store import ProjectStore
from ..core.text import parse_lyrics
from . import synth

VOICES = ("nu", "nam", "nu", "nam", "nu", "song-ca", "nam", "nu")
HARD = ("", "vào nhanh", "ngân dài", "", "ngân dài; vào nhanh", "", "vào nhanh", "ngân dài")
# who corrects the machine's times, and how, while the time is recorded: two people, each does both ways, in turn
OPERATORS = ("NV-A", "NV-B")
ARMS = ("M1", "moi")


def pool() -> list[str]:
    """Every distinct sung line of the two test songs, in order"""
    seen, out = set(), []
    for text in (synth.LYRICS, synth.LYRICS_2):
        for line in parse_lyrics(text).lines:
            if line.text not in seen:
                seen.add(line.text)
                out.append(line.text)
    return out


def song_lyrics(k: int, per_song: int = 4) -> str:
    lines = pool()[k * per_song:(k + 1) * per_song]
    if len(lines) < per_song:
        raise ValueError(f"không đủ câu cho bài thử thứ {k + 1}")
    return "[Phiên khúc 1]\n" + "\n".join(lines) + "\n"


def make_set(folder: Path, *, pilot: int = 3, holdout: int = 5, seconds: int = 42) -> dict:
    """<folder>/nguon/<recording>/ (backing, voiced mix, voice, lyrics, Suno-like words, answer) and <folder>/danh-sach.csv"""
    folder = Path(folder)
    rows = []
    turns: dict[str, int] = {}
    for k in range(pilot + holdout):
        rid, sid = f"R{k + 1:02d}", f"S{k + 1:02d}"
        d = folder / "nguon" / rid
        synth.make(d, seconds=seconds, seed=100 + k, lyrics=song_lyrics(k), title=f"Bài thử đợt đo {k + 1}", intro_bars=2,
                   lean=True)
        rows.append({"recording_id": rid, "song_id": sid, "split": "pilot" if k < pilot else "holdout",
                     "title": f"Bài thử đợt đo {k + 1}", "voice": VOICES[k % len(VOICES)], "style": "âm tổng hợp",
                     "difficulty": HARD[k % len(HARD)], "backing": f"nguon/{rid}/dem.wav",
                     "mix": f"nguon/{rid}/co-giong.wav", "lyrics": f"nguon/{rid}/loi.txt",
                     "suno_words": f"nguon/{rid}/suno-words.json", "gold_by": "NV-C",
                     "operator": (op := OPERATORS[k % 2]), "time_arm": ARMS[(k // 2) % 2] if k >= pilot else "",
                     "order": str(turns.setdefault(op, 0) + 1)})
        turns[op] += 1
    write_list(folder / "danh-sach.csv", rows)
    return {"folder": str(folder), "rows": rows}


def write_list(path: Path, rows: list[dict]) -> None:
    from ..trials.setlist import COLUMNS
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(COLUMNS), lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({c: r.get(c, "") for c in COLUMNS})
    Path(path).write_bytes(("\ufeff" + buf.getvalue()).encode("utf-8"))


def tap(gold_project: Path, answer: Path, *, jitter_ms: int = 15, unsure_every: int = 6, skip_every: int = 10,
        seed: int = 1, by: str = "Người gõ (giả)") -> dict:
    """A stand-in for tapping the gold by ear: every syllable gets the answer's times plus a small jitter, most are
    locked (clear), every `unsure_every`-th is left unlocked (uncertain), every `skip_every`-th is not tapped
    (unlabelled). Edits go through the project store, as the editor's would."""
    st = ProjectStore(gold_project)
    p = st.load()
    ans = {t["id"]: t for line in json.loads(Path(answer).read_text(encoding="utf-8"))["lines"] for t in line["tokens"]}
    rng = np.random.default_rng(seed)
    ops, lock, counts = [], [], {"clear": 0, "uncertain": 0, "unlabelled": 0}
    prev_end = 0
    k = 0
    for line in p["lines"]:
        for t in line["tokens"]:
            k += 1
            a = ans.get(t["id"])
            if a is None or k % skip_every == 0:
                counts["unlabelled"] += 1
                continue
            s = max(prev_end, int(a["start_ms"] + rng.integers(-jitter_ms, jitter_ms + 1)))
            e = max(s + 40, int(a["end_ms"] + rng.integers(-jitter_ms, jitter_ms + 1)))
            prev_end = e
            ops.append({"op": "set_token", "id": t["id"], "start_ms": s, "end_ms": e, "source": "manual"})
            if k % unsure_every == 1:
                counts["uncertain"] += 1
            else:
                lock.append(t["id"])
                counts["clear"] += 1
    ops.append({"op": "lock", "ids": lock})
    st.edit(p["revision"], ops, label=f"gõ mốc chuẩn ({by})")
    return counts


def write_rights(path: Path, song_ids: list[str], *, internal: str = "yes", status: str = "approved",
                 valid_until: str = "2099-12-31", checked_by: str = "NV-Q (giả)") -> None:
    """A made-up quyen.csv: one internal-preview row per song (no karaoke or publishing rights)"""
    from ..core.rights import FIELDS
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(FIELDS), lineterminator="\n")
    w.writeheader()
    for sid in song_ids:
        w.writerow({k: "" for k in FIELDS} | {"song_id": sid, "asset_role": "work", "proof_ref": f"GIA-{sid}",
                                             "grantor": "bên giả", "internal_preview": internal, "status": status,
                                             "valid_until": valid_until, "checked_by": checked_by})
    Path(path).write_bytes(("\ufeff" + buf.getvalue()).encode("utf-8"))


def answer_all(template: str, *, by: str = "NV-C (giả)", day: str = "2026-12-23", answer: str = "co") -> str:
    """The confirmation template with every line answered (a stand-in for the people who check)"""
    rows = list(csv.DictReader(io.StringIO(template.lstrip("\ufeff"))))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow(r | {"ket_qua": answer, "nguoi": by, "ngay": day})
    return "\ufeff" + buf.getvalue()
