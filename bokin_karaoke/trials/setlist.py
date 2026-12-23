"""K8: the trial set's song list, read only.

Two groups that never share a song (the review's plan, part 1):
  pilot    bài thử: 3 songs to try the methods on and choose the configuration, which is then locked (`lock_config`)
  holdout  bài giữ riêng: at least 5 other songs, measured once with the locked configuration
A song in both groups would let the configuration be tuned on the songs it is judged on, so every arrangement and take of
one song stays in one group. Two rows are the same song when they have the same song_id, a file with the same bytes or
the same decoded sound, or lyrics that share most of their runs of three syllables. Titles are only compared to warn
(two songs can share a title; one song can be written two ways). A perceptual check of re-encoded audio (an MP3 of the
same take) is not made: the lyrics and the song_id catch those.

The list is a CSV the person fills (`template`), one row per recording (lần hát). File paths are relative to the CSV's
folder, or absolute; nothing is searched for and nothing is written beside the files. IDs are short anonymous codes,
never a path or a title (they name folders and rows in tables that may be shared). The check reads every file and
says what is missing or wrong: missing required files and unreadable files are errors, a missing voiced mix or Suno
times a warning (the song can still be tapped, not measured for M1). The rights ledger (quyen.csv beside the list, as
core.rights finds it) decides only what the gates decide: no row for a song means internal preview only.

`make_projects` makes, for each row, two projects in a new working folder (the sources stay as they are):
  <recording_id>-may    the machine's: lyrics, backing, voice, Suno's times imported (M1, kept in history/import.json.gz)
  <recording_id>-chuan  the gold: the same lyrics and audio, no times. A person taps every syllable by ear there (M0) and
                        locks what they are sure of; it never gets machine times, so it is an independent reference.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import shutil
import time
import unicodedata
from pathlib import Path

from .. import __version__
from ..core import model
from ..core import rights as R
from ..core.text import bare, match_form

COLUMNS = ("recording_id", "song_id", "split", "arrangement_id", "title", "voice", "style", "difficulty", "backing", "mix",
           "vocal", "lyrics", "suno_words", "sung_lyrics", "gold", "gold_by", "operator", "order", "note")
REQUIRED_COLUMNS = ("recording_id", "song_id", "split", "voice", "backing", "lyrics")
FILES = {"backing": "nhạc đệm", "mix": "bản có giọng", "vocal": "giọng riêng", "lyrics": "lời duyệt",
         "suno_words": "mốc từng chữ của Suno", "sung_lyrics": "lời đổi chữ đã đưa Suno", "gold": "mốc chuẩn gõ tay"}
AUDIO = ("backing", "mix", "vocal")
SPLITS = {"pilot": "bài thử", "holdout": "bài giữ riêng"}
VOICES = {"nam": "nam", "nu": "nữ", "song-ca": "song ca", "khac": "khác"}
PILOT_N = 3
HOLDOUT_MIN = 5
SAME_LYRICS = 0.6   # share of the shorter lyrics' three-syllable runs found in the other: the same song
LIKE_LYRICS = 0.3   # partly the same: said, for a person to look at
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
URL_RE = re.compile(r"^[a-z][a-z0-9+.-]*://|[?&](token|sig|signature|x-amz-[a-z-]+|key|expires)=", re.IGNORECASE)
CONFIG = "cau-hinh-khoa.json"
SET_FILE = "bo-thu.json"
# the code that makes M1 and M1 + ends: a change to any of these after the lock is a new configuration
PIPELINE = ("importers/timing.py", "importers/respelled.py", "core/clock.py", "media/separate.py", "aligners/refine.py",
            "aligners/run.py", "aligners/windows.py", "aligners/ctc.py", "aligners/bench.py")


class SetError(ValueError):
    pass


# --- the CSV ----------------------------------------------------------------------------------------------------------

def template() -> str:
    """The empty list with one example row of made-up codes (paths relative to the list's folder)"""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(COLUMNS)
    w.writerow(["R01", "S01", "pilot", "", "", "nu", "ngân dài", "vào nhanh", "nguon/R01/dem.wav", "nguon/R01/co-giong.wav",
                "", "nguon/R01/loi.txt", "nguon/R01/suno-words.json", "", "", "Người gõ A", "Người sửa B", "1", ""])
    return "\ufeff" + buf.getvalue()


def _delimiter(text: str) -> str:
    head = text.split("\n", 1)[0]
    return ";" if head.count(";") > head.count(",") else ","  # Excel with Vietnamese settings saves with ";"


def read_rows(path: Path) -> tuple[list[dict], list[str]]:
    """The rows (with their line number in '_line') and notes on the columns"""
    try:
        text = Path(path).read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise SetError(f"{Path(path).name} không phải UTF-8 (byte {e.start}): lưu lại dạng CSV UTF-8") from None
    reader = csv.DictReader(io.StringIO(text), delimiter=_delimiter(text))
    head = [h.strip() for h in (reader.fieldnames or [])]
    if len(set(head)) != len(head):
        raise SetError("tiêu đề cột bị trùng")
    missing = [c for c in REQUIRED_COLUMNS if c not in head]
    if missing:
        raise SetError("thiếu cột " + ", ".join(missing) + " (dùng mẫu: lệnh bo-thu mau)")
    notes = [f"cột lạ, bỏ qua: {c}" for c in head if c not in COLUMNS and c]
    rows = []
    for raw in reader:
        if None in raw:
            raise SetError(f"dòng {reader.line_num}: thừa ô so với tiêu đề")
        r = {k.strip(): unicodedata.normalize("NFC", (v or "").strip()) for k, v in raw.items() if k}
        if not any(r.values()):
            continue
        rows.append({**{c: r.get(c, "") for c in COLUMNS}, "_line": reader.line_num})
    return rows, notes


def _resolve(base: Path, value: str) -> Path:
    if os.sep == "/":
        value = value.replace("\\", "/")
    p = Path(value)
    return p if p.is_absolute() else base / p


def _voice(v: str) -> str | None:
    k = bare(v.replace(" ", "-")) if v else ""
    k = {"songca": "song-ca", "nu": "nu", "nam": "nam", "khac": "khac"}.get(k.replace("-", ""), k)
    return k if k in VOICES else None


def _tags(v: str) -> list[str]:
    return [x.strip() for x in v.replace(",", ";").split(";") if x.strip()]


# --- lyrics -----------------------------------------------------------------------------------------------------------

def runs(lines: list[list[str]]) -> set[tuple[str, ...]]:
    out = set()
    for ln in lines:
        if 0 < len(ln) < 3:
            out.add(tuple(ln))
        for i in range(len(ln) - 2):
            out.add(tuple(ln[i:i + 3]))
    return out


def overlap(a: set, b: set) -> float:
    """Share of the smaller set found in the other (a verse alone of a song still matches the whole song)"""
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


_audio_seen: dict[tuple[str, int, int], dict | None] = {}


def _audio(path: Path) -> dict | None:
    """The file's hash and length, and the SHA-256 of its decoded sound (8 kHz mono: the same take in WAV and FLAC gives
    the same value); None when it has no sound. Kept for the file as it is (size, time), so a second check is quick."""
    from ..media.probe import MediaError, decode, describe
    st = Path(path).stat()
    key = (str(Path(path).resolve()), st.st_size, st.st_mtime_ns)
    if key not in _audio_seen:
        d = describe(path)
        if d.get("kind") not in ("audio", "video") or not any(s.get("type") == "audio" for s in d.get("streams", [])):
            _audio_seen[key] = None
        else:
            try:
                sound = hashlib.sha256(decode(path, rate=8000).tobytes()).hexdigest()
            except MediaError:
                sound = None
            _audio_seen[key] = {"sha256": d.get("sha256"), "duration_ms": d.get("duration_ms"), "sound_sha256": sound}
    return _audio_seen[key]


# --- the check --------------------------------------------------------------------------------------------------------

def _rights(rows: list[dict], song_id: str, arrangement: str, backing_sha: str | None, now) -> tuple[str, str | None]:
    """(what the ledger allows, an error when it refuses even internal preview)"""
    mine = [r for r in rows if r["song_id"] == song_id]
    if not mine:
        return "chỉ xem thử nội bộ (chưa có dòng quyền của bài)", None
    p = {"project_id": song_id, "song": {"song_id": song_id, "arrangement_id": arrangement or None},
         "assets": {"backing": {"sha256": backing_sha}} if backing_sha else {}}
    _, why = R.need(rows, p, "work", "internal_preview", now=now)
    if why:
        return f"không được xem thử: {why}", f"bảng quyền không cho xem thử nội bộ ({why})"
    missing = []
    for role, use in (("work", "karaoke_video"), ("work", "display_lyrics"), ("backing", "record")):
        _, why = R.need(rows, p, role, use, now=now)
        if why:
            missing.append(why)
    if missing:
        return "chỉ xem thử nội bộ (" + "; ".join(missing[:2]) + ")", None
    return "đủ quyền làm bản giao (phát hành xét riêng ở cổng)", None


def _gold_info(path: Path, lyrics: list[dict], split: str) -> tuple[dict, list[str], list[str]]:
    """A gold given in the list: a frozen gold file (chot-chuan), or a project whose locked syllables are the answer"""
    from ..aligners.bench import BenchError, load_gold
    errs, warns = [], []
    if path.is_dir() and not (path / "chuan").is_dir() and (path / "project.json").is_file():
        path = path / "project.json"  # a project whose locked syllables are the answer
    try:
        g = load_gold(path)
    except (BenchError, OSError, ValueError, KeyError) as e:
        return {}, [f"mốc chuẩn đọc không được: {e}"], []
    want = {t["id"]: t["text"] for t in lyrics}
    bad = [t["id"] for t in g["tokens"] if want.get(t["id"]) != t["text"]]
    if bad:
        errs.append(f"mốc chuẩn không khớp lời duyệt ở {len(bad)} tiếng (đầu tiên {bad[0]})")
    src = path if path.is_file() else None
    raw = {}
    if src is not None and src.suffix.lower() == ".json":
        try:
            raw = json.loads(src.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            raw = {}
    kinds = {i.get("kind") for i in raw.get("imports") or []} if raw.get("lines") else set()
    if "suno-words" in kinds or raw.get("proposals_applied") or any(
            t.get("source") == "ai" for line in raw.get("lines") or [] for t in line.get("tokens", [])):
        msg = "mốc chuẩn lấy từ dự án đã nhập mốc Suno hoặc nhận đề xuất máy: không phải chuẩn độc lập"
        (errs if split == "holdout" else warns).append(msg)
    elif kinds:
        warns.append(f"dự án mốc chuẩn có mốc nhập từ tệp ({', '.join(sorted(k for k in kinds if k))}): kiểm đó là mốc người gõ")
    elif g.get("kind") == "bokin-karaoke-gold" and "lines" not in raw and split == "holdout":
        warns.append("mốc chuẩn chốt từ một dự án khác: chỉ dùng khi người gõ từ đầu, không sửa từ mốc máy")
    info = {"file": str(path), "sha256": g.get("sha256"), "tokens": len(g["tokens"]),
            "unclear": len(g.get("unclear_ids") or []), "by": g.get("by")}
    return info, errs, warns


def _excluded(paths: list[Path]) -> list[dict]:
    out = []
    for f in paths:
        f = Path(f)
        pj = f / "project.json" if f.is_dir() else f
        try:
            p = model.load(pj)
        except (OSError, ValueError, model.ProjectError) as e:
            raise SetError(f"không đọc được dự án loại trừ {f}: {e}") from None
        lines = [[x for x in (match_form(t["text"]) for t in line["tokens"]) if x] for line in p.get("lines", [])]
        out.append({"name": p.get("title") or pj.parent.name, "song_id": (p.get("song") or {}).get("song_id"),
                    "hashes": {a.get("sha256") for a in (p.get("assets") or {}).values() if isinstance(a, dict)} - {None},
                    "runs": runs(lines)})
    return out


def check(manifest: Path, *, ledger: Path | None = None, exclude: list[Path] | tuple = (), now=None) -> dict:
    """Every row and file of the list, then the rules across rows. Reads only."""
    import datetime as dt

    from ..importers import respelled
    from ..importers import timing as tm
    from ..importers.create import CreateError, read_text_file
    from ..media.probe import MediaError
    now = now or dt.datetime.now(dt.UTC)
    manifest = Path(manifest)
    base = manifest.parent
    rows, col_notes = read_rows(manifest)
    errors: list[str] = []
    warnings: list[str] = list(col_notes)
    ledger = Path(ledger) if ledger else R.ledger_path(base)
    ledger_rows, ledger_error = [], None
    if ledger is not None:
        try:
            ledger_rows = R.read(ledger)
        except (R.RightsError, OSError, UnicodeDecodeError) as e:
            ledger_error = str(e)
            errors.append(f"bảng quyền {ledger.name} đọc không được: {e}")
    out_rows = []
    private: list[dict] = []  # what is compared across rows and never written out (the lyric runs)
    for r in rows:
        rid = r["recording_id"] or "?"
        here = f"dòng {r['_line']} ({rid})"
        errs, warns = [], []
        for c in ("recording_id", "song_id"):
            if not ID_RE.fullmatch(r[c]):
                errs.append(f"{c} {r[c]!r}: cần mã ngắn chỉ gồm chữ không dấu, số, . _ - (không dùng tên bài, đường dẫn)")
        if r["arrangement_id"] and not ID_RE.fullmatch(r["arrangement_id"]):
            errs.append(f"arrangement_id {r['arrangement_id']!r}: cần mã ngắn như song_id")
        if r["split"] not in SPLITS:
            errs.append(f"split {r['split']!r}: ghi pilot (bài thử) hoặc holdout (bài giữ riêng)")
        voice = _voice(r["voice"])
        if voice is None:
            errs.append(f"voice {r['voice']!r}: ghi nam, nu, song-ca hoặc khac")
        files: dict[str, dict] = {}
        for col, name in FILES.items():
            v = r[col]
            if not v:
                if col in ("backing", "lyrics"):
                    errs.append(f"thiếu {name} (cột {col})")
                elif col == "mix" and not r["vocal"]:
                    warns.append("không có bản có giọng hoặc giọng riêng: không nghe kiểm, không tách giọng, không đo đuôi")
                elif col == "suno_words":
                    warns.append("không có mốc Suno: không đo được M1 (chỉ gõ tay)")
                continue
            if URL_RE.search(v):
                errs.append(f"{col}: ghi đường dẫn tệp trên máy, không ghi địa chỉ mạng hay mã truy cập")
                continue
            f = _resolve(base, v)
            if not (f.is_file() or (col == "gold" and f.is_dir())):
                errs.append(f"không thấy tệp {name} (cột {col}): {v}")
                continue
            rec = {"path": str(f.resolve()), "name": f.name}
            if col in AUDIO:
                try:
                    d = _audio(f)
                except (MediaError, OSError) as e:
                    errs.append(f"{name} đọc không được ({f.name}): {e}")
                    continue
                if d is None:
                    errs.append(f"{name} ({f.name}) không có tiếng")
                    continue
                rec.update(d)
            elif f.is_file():
                from ..media.probe import sha256_file
                rec["sha256"] = sha256_file(f)
            files[col] = rec
        lyric = None
        lyric_tokens: list[dict] = []
        lines: list[list[str]] = []
        if "lyrics" in files:
            try:
                p = model.new_project("x")
                model.set_lyrics(p, read_text_file(Path(files["lyrics"]["path"])))
                lyric_tokens = [{"id": t["id"], "text": t["text"]} for _, t in model.all_tokens(p)]
                lines = [[x for x in (match_form(t["text"]) for t in line["tokens"]) if x] for line in p["lines"]]
            except (CreateError, model.ProjectError, ValueError) as e:
                errs.append(f"lời đọc không được: {e}")
            if not any(lines):
                if not errs or not errs[-1].startswith("lời đọc"):
                    errs.append("lời không có tiếng nào")
            else:
                odd, some = respelled.looks_respelled([t["text"] for t in lyric_tokens])
                if odd:
                    warns.append("lời có vẻ là lời đã đổi chữ cho Suno (" + ", ".join(repr(x) for x in some[:3]) +
                                 "): cột lyrics là lời hiện trên video, lời đổi chữ ghi ở sung_lyrics")
                flat = "\n".join(" ".join(ln) for ln in lines)
                lyric = {"lines": len(lines), "tokens": len(lyric_tokens),
                         "sha256": hashlib.sha256(flat.encode("utf-8")).hexdigest()}
        private.append({"runs": runs(lines)})
        if "suno_words" in files and tm.detect_kind(Path(files["suno_words"]["path"])) != "suno-words":
            errs.append("suno_words không phải tệp mốc từng chữ của Suno (.json có words/aligned_words)")
        if "sung_lyrics" in files and "suno_words" not in files:
            warns.append("có lời đổi chữ mà không có mốc Suno: lời đổi chữ không dùng tới")
        if "backing" in files and "mix" in files:
            db, dm = files["backing"].get("duration_ms"), files["mix"].get("duration_ms")
            if db and dm and abs(db - dm) > 50:
                warns.append(f"bản có giọng dài {dm} ms, nhạc đệm {db} ms: kiểm hai bản cùng gốc thời gian")
            if files["backing"].get("sha256") == files["mix"].get("sha256"):
                errs.append("nhạc đệm và bản có giọng là cùng một tệp")
        gold = None
        if "gold" in files and lyric_tokens:
            gold, ge, gw = _gold_info(Path(files["gold"]["path"]), lyric_tokens, r["split"])
            errs += ge
            warns += gw
        if r["gold_by"] and r["operator"] and bare(r["gold_by"]) == bare(r["operator"]):
            warns.append("người gõ mốc chuẩn cũng là người sửa mốc máy: chuẩn không độc lập với bản sửa")
        rights_text = "không đọc được bảng quyền" if ledger_error else None
        if rights_text is None:
            rights_text, rerr = _rights(ledger_rows, r["song_id"], r["arrangement_id"],
                                        (files.get("backing") or {}).get("sha256"), now)
            if rerr:
                errs.append(rerr)
        errors += [f"{here}: {m}" for m in errs]
        warnings += [f"{here}: {m}" for m in warns]
        out_rows.append({"line": r["_line"], "recording_id": r["recording_id"], "song_id": r["song_id"],
                         "split": r["split"], "arrangement_id": r["arrangement_id"], "title": r["title"],
                         "voice": voice, "style": _tags(r["style"]), "difficulty": _tags(r["difficulty"]),
                         "gold_by": r["gold_by"], "operator": r["operator"], "order": r["order"], "note": r["note"],
                         "files": files, "lyrics": lyric, "gold": gold, "rights": rights_text,
                         "errors": errs, "warnings": warns})
    excluded = _excluded(list(exclude))
    _across(out_rows, private, errors, warnings, excluded)
    counts = {}
    for s in SPLITS:
        mine = [x for x in out_rows if x["split"] == s]
        voices: dict[str, int] = {}
        for x in {x["song_id"]: x for x in mine}.values():
            voices[x["voice"] or "?"] = voices.get(x["voice"] or "?", 0) + 1
        counts[s] = {"songs": len({x["song_id"] for x in mine}), "recordings": len(mine), "voices": voices,
                     "with_suno": sum("suno_words" in x["files"] for x in mine),
                     "with_voice": sum(bool({"mix", "vocal"} & set(x["files"])) for x in mine),
                     "with_gold": sum(bool(x["gold"]) for x in mine),
                     "preview_only": sum(x["rights"].startswith("chỉ xem thử") for x in mine)}
    n = counts["pilot"]["songs"]
    if n < PILOT_N:
        errors.append(f"nhóm bài thử (pilot) cần {PILOT_N} bài, mới có {n}")
    elif n > PILOT_N:
        warnings.append(f"nhóm bài thử có {n} bài (kế hoạch: {PILOT_N}): bài thừa nên để sang nhóm giữ riêng")
    n = counts["holdout"]["songs"]
    if n < HOLDOUT_MIN:
        errors.append(f"nhóm bài giữ riêng (holdout) cần ít nhất {HOLDOUT_MIN} bài, mới có {n}")
    hv = counts["holdout"]["voices"]
    for v in ("nam", "nu"):
        if not hv.get(v):
            warnings.append(f"nhóm giữ riêng chưa có bài giọng {VOICES[v]}: chưa báo riêng được giọng này")
    return {"kind": "bokin-karaoke-kiem-bo-thu", "ok": not errors, "errors": errors, "warnings": warnings,
            "rows": out_rows, "counts": counts,
            "manifest": {"file": manifest.name, "sha256": hashlib.sha256(manifest.read_bytes()).hexdigest()},
            "ledger": str(ledger) if ledger else None, "excluded": [x["name"] for x in excluded],
            "app": __version__, "at": now.astimezone(dt.UTC).isoformat(timespec="seconds")}


def _across(rows: list[dict], private: list[dict], errors: list[str], warnings: list[str], excluded: list[dict]) -> None:
    """The rules between rows: one recording once, one song in one group, one file for one song"""
    def tag(x):
        return f"dòng {x['line']} ({x['recording_id']})"
    seen: dict[str, dict] = {}
    for x in rows:
        if x["recording_id"] in seen:
            errors.append(f"{tag(x)}: recording_id trùng với {tag(seen[x['recording_id']])}")
        seen.setdefault(x["recording_id"], x)
    by_song: dict[str, list[dict]] = {}
    for x in rows:
        by_song.setdefault(x["song_id"], []).append(x)
    for sid, xs in by_song.items():
        if len({x["split"] for x in xs}) > 1:
            errors.append(f"ca khúc {sid} có ở cả nhóm bài thử và nhóm giữ riêng ({', '.join(tag(x) for x in xs)}): mọi "
                          "bản phối, lần hát của một bài phải ở cùng một nhóm")
    by_hash: dict[str, list[tuple[dict, str]]] = {}
    for x in rows:
        for col in AUDIO + ("lyrics",):
            f = x["files"].get(col) or {}
            for key in ("sha256", "sound_sha256"):
                if f.get(key):
                    by_hash.setdefault(f"{key}:{f[key]}", []).append((x, col))
    said = set()
    for key, xs in by_hash.items():
        recs = {id(x): (x, col) for x, col in xs}
        if len(recs) < 2:
            continue
        group = list(recs.values())
        what = ", ".join(f"{tag(x)} {col}" for x, col in group)
        how = "cùng nội dung âm thanh" if key.startswith("sound") else "cùng tệp"
        if len({x["split"] for x, _ in group}) > 1:
            msg = f"{how} ở hai nhóm ({what}): một bài chỉ ở một nhóm"
            target = errors
        elif len({x["song_id"] for x, _ in group}) > 1:
            if all(col == "lyrics" for _, col in group):
                continue  # the lyric texts are compared below
            msg = f"{how} cho hai mã ca khúc khác nhau ({what}): cùng bài thì dùng cùng song_id"
            target = errors
        elif any(col in ("mix", "vocal") for _, col in group) and len({x["recording_id"] for x, _ in group}) > 1:
            msg = f"{how} cho hai lần hát ({what}): mỗi lần hát một dòng"
            target = errors
        else:
            continue
        if msg not in said:
            said.add(msg)
            target.append(msg)
    for i, x in enumerate(rows):
        for j in range(i + 1, len(rows)):
            y = rows[j]
            share = overlap(private[i]["runs"], private[j]["runs"])
            if x["song_id"] == y["song_id"]:
                if private[i]["runs"] and private[j]["runs"] and share < LIKE_LYRICS:
                    warnings.append(f"{tag(x)} và {tag(y)} cùng song_id {x['song_id']} mà lời khác hẳn: kiểm mã")
                continue
            cross = x["split"] != y["split"]
            if share >= SAME_LYRICS:
                msg = (f"{tag(x)} và {tag(y)}: lời trùng {share:.0%} (cùng bài, khác song_id)" +
                       (" ở hai nhóm: một bài chỉ ở một nhóm" if cross else ": cùng bài thì dùng cùng song_id"))
                (errors if cross else warnings).append(msg)
            elif share >= LIKE_LYRICS and cross:
                warnings.append(f"{tag(x)} và {tag(y)}: lời giống {share:.0%} ở hai nhóm: nghe kiểm có phải cùng bài")
            if cross and x["title"] and y["title"] and bare(x["title"]) == bare(y["title"]):
                warnings.append(f"{tag(x)} và {tag(y)}: cùng tên bài ở hai nhóm: kiểm có phải cùng bài")
    for x, pv in zip(rows, private):
        for ex in excluded:
            hs = {f.get(k) for f in x["files"].values() for k in ("sha256",) if f.get(k)}
            if ex["song_id"] and ex["song_id"] == x["song_id"]:
                why = "cùng song_id"
            elif hs & ex["hashes"]:
                why = "cùng tệp"
            elif overlap(pv["runs"], ex["runs"]) >= SAME_LYRICS:
                why = f"lời trùng {overlap(pv['runs'], ex['runs']):.0%}"
            else:
                continue
            errors.append(f"{tag(x)}: trùng bài loại trừ '{ex['name']}' ({why}): bài đã qua mốc máy hoặc đã duyệt không "
                          "dùng làm chuẩn độc lập")


# --- written reports ----------------------------------------------------------------------------------------------------

def report_md(res: dict) -> str:
    c = res["counts"]
    out = [f"# Kiểm danh sách đợt đo ({res['manifest']['file']})", "",
           (f"Kết quả: **{'đạt' if res['ok'] else 'chưa đạt'}** · {len(res['errors'])} lỗi · "
            f"{len(res['warnings'])} cảnh báo · lúc {res['at']} · bản {res['app']}"), "",
           "| Nhóm | Bài | Lần hát | Giọng | Có mốc Suno | Có giọng | Có mốc chuẩn | Chỉ xem thử |",
           "|---|---|---|---|---|---|---|---|"]
    for s, name in SPLITS.items():
        v = ", ".join(f"{VOICES.get(k, k)} {n}" for k, n in sorted(c[s]["voices"].items()))
        out.append(f"| {name} ({s}) | {c[s]['songs']} | {c[s]['recordings']} | {v or '-'} | {c[s]['with_suno']} | "
                   f"{c[s]['with_voice']} | {c[s]['with_gold']} | {c[s]['preview_only']} |")
    for title, items in (("Lỗi (phải sửa trước khi nhập)", res["errors"]), ("Cảnh báo", res["warnings"])):
        out += ["", f"## {title}", ""] + ([f"- {m}" for m in items] or ["- không có"])
    out += ["", "## Từng lần hát", "", "| Dòng | Mã lần hát | Mã bài | Nhóm | Giọng | Tiếng | Quyền |", "|---|---|---|---|---|---|---|"]
    for x in res["rows"]:
        out.append(f"| {x['line']} | {x['recording_id']} | {x['song_id']} | {x['split']} | {VOICES.get(x['voice'] or '', '?')} | "
                   f"{(x['lyrics'] or {}).get('tokens', '-')} | {x['rights']} |")
    out += ["", "Danh sách và tệp chỉ được đọc. Kết quả này là kiểm máy: chưa ai nghe."]
    return "\n".join(out) + "\n"


def _new_folder(out: Path) -> Path:
    out = Path(out)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise SetError(f"đã có {out}: chọn thư mục mới (không ghi đè)")
    tmp = out.with_name(f".tmp-{out.name}-{os.getpid()}")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    return tmp


def _finish(tmp: Path, out: Path) -> None:
    if out.exists():
        out.rmdir()
    tmp.rename(out)


def write_check(res: dict, out: Path) -> Path:
    out = Path(out)
    tmp = _new_folder(out)
    (tmp / "kiem.json").write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (tmp / "kiem.md").write_text(report_md(res), encoding="utf-8")
    _finish(tmp, out)
    return out


# --- the working projects ---------------------------------------------------------------------------------------------

def _readonly(f: Path) -> None:
    try:
        os.chmod(f, 0o444)
    except OSError:
        pass


def make_projects(manifest: Path, work: Path, *, ledger: Path | None = None, exclude: list[Path] | tuple = (),
                  template_name: str = "moon-v1", log=None) -> dict:
    """The list checked again, then the two projects of each row in a new working folder (made apart, renamed at the
    end: a failure leaves nothing half made). Refused while the check has errors."""
    from ..importers.assets import AssetError
    from ..importers.create import CreateError, create_project
    from ..media.probe import MediaError
    res = check(manifest, ledger=ledger, exclude=exclude)
    if not res["ok"]:
        raise SetError("danh sách còn lỗi, chưa nhập: " + "; ".join(res["errors"][:5]) +
                       (f" (và {len(res['errors']) - 5} lỗi nữa)" if len(res["errors"]) > 5 else ""))
    work = Path(work).resolve()
    src = Path(manifest).resolve().parent
    if any(Path(f["path"]).resolve().is_relative_to(work) for x in res["rows"] for f in x["files"].values()):
        raise SetError("thư mục làm việc chứa tệp nguồn: chọn thư mục khác")
    tmp = _new_folder(work)
    made = []
    try:
        for x in res["rows"]:
            f = {k: Path(v["path"]) for k, v in x["files"].items()}
            song = {"song_id": x["song_id"], "arrangement_id": x["arrangement_id"], "recording_id": x["recording_id"]}
            title = x["title"] or x["recording_id"]
            if log:
                log(f"{x['recording_id']}: dự án máy (M1)")
            pm, rep_m = create_project(tmp / f"{x['recording_id']}-may", title=title, backing=f["backing"],
                                      lyrics=f["lyrics"], timing=f.get("suno_words"), vocal=f.get("vocal"),
                                      mix=f.get("mix"), sung_lyrics=f.get("sung_lyrics"), template=template_name,
                                      project_id=f"k8-{x['recording_id']}-may", song=song)
            chuan = None
            if not x["gold"]:
                if log:
                    log(f"{x['recording_id']}: dự án mốc chuẩn (gõ tay)")
                create_project(tmp / f"{x['recording_id']}-chuan", title=title, backing=f["backing"], lyrics=f["lyrics"],
                               vocal=f.get("vocal"), mix=f.get("mix"), template=template_name,
                               project_id=f"k8-{x['recording_id']}-chuan", song=song, known_sync=pm.get("sync"))
                chuan = f"{x['recording_id']}-chuan"
            made.append({**{k: x[k] for k in ("recording_id", "song_id", "split", "arrangement_id", "title", "voice",
                                              "style", "difficulty", "gold_by", "operator", "order")},
                         "files": {k: {"name": v["name"], "sha256": v.get("sha256"), "sound_sha256": v.get("sound_sha256")}
                                   for k, v in x["files"].items()},
                         "may": f"{x['recording_id']}-may", "chuan": chuan, "gold": x["gold"],
                         "import": {k: rep_m.get("timing", {}).get(k) for k in ("matched", "changed", "kind")
                                    if rep_m.get("timing")},
                         "warnings": x["warnings"] + rep_m.get("warnings", [])})
    except (CreateError, AssetError, MediaError, model.ProjectError, OSError, ValueError) as e:
        shutil.rmtree(tmp, ignore_errors=True)
        raise SetError(f"nhập không xong, không giữ gì: {e}") from None
    rec = {"kind": "bokin-karaoke-dot-do", "manifest": res["manifest"], "source_folder": str(src),
           "made_at": time.strftime("%Y-%m-%d %H:%M:%S"), "app": __version__, "rows": made,
           "warnings": res["warnings"], "counts": res["counts"]}
    (tmp / SET_FILE).write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (tmp / "kiem.md").write_text(report_md(res), encoding="utf-8")
    _readonly(tmp / SET_FILE)
    _finish(tmp, work)
    return {"folder": str(work), "projects": sum(1 + bool(m["chuan"]) for m in made), "rows": len(made),
            "warnings": res["warnings"]}


def load_set(work: Path) -> dict:
    f = Path(work) / SET_FILE
    if not f.is_file():
        raise SetError(f"{work} không phải thư mục đợt đo (thiếu {SET_FILE}: lệnh bo-thu nhap)")
    return json.loads(f.read_text(encoding="utf-8"))


# --- the locked configuration ------------------------------------------------------------------------------------------

def config_digest() -> dict:
    """The app version and the hash of each file of the timing pipeline (line ends as LF: the same on Windows)"""
    root = Path(__file__).resolve().parents[1]
    files = {}
    for rel in PIPELINE:
        b = (root / rel).read_bytes().replace(b"\r\n", b"\n")
        files[rel] = hashlib.sha256(b).hexdigest()
    from ..aligners.bench import LIMITS
    whole = hashlib.sha256(json.dumps({"files": files, "limits": LIMITS}, sort_keys=True).encode()).hexdigest()
    return {"app": __version__, "files": files, "limits": LIMITS, "sha256": whole}


def lock_config(work: Path, by: str, *, methods: list[str], note: str = "") -> dict:
    """After the pilot: the configuration the holdout is measured with, read only. Locking twice is refused (a new
    configuration is a new trial: make a new working folder)."""
    if not by.strip():
        raise SetError("ghi tên người khóa cấu hình")
    work = Path(work)
    s = load_set(work)
    f = work / CONFIG
    if f.exists():
        raise SetError(f"đã khóa cấu hình ({f.name}): đổi cấu hình thì làm đợt đo mới")
    bad = [m for m in methods if m not in ("M1", "duoi")]
    if bad:
        raise SetError(f"cách đo không có: {', '.join(bad)} (M1, duoi)")
    from ..core.store import ProjectStore
    pilot = []
    for r in s["rows"]:
        if r["split"] != "pilot":
            continue
        tapped = 0
        if r["chuan"]:
            p = ProjectStore(work / r["chuan"]).load()
            tapped = sum(1 for _, t in model.all_tokens(p) if t.get("locked"))
        pilot.append({"recording_id": r["recording_id"], "locked_gold_tokens": tapped + ((r["gold"] or {}).get("tokens") or 0)})
    rec = {"kind": "bokin-karaoke-cau-hinh", "by": by.strip(), "note": note, "at": time.strftime("%Y-%m-%d %H:%M:%S"),
           "methods": methods, "config": config_digest(), "pilot": pilot, "set": s["manifest"]}
    f.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    _readonly(f)
    return {**rec, "file": str(f)}


def config_state(work: Path) -> dict:
    """Whether the holdout may be measured now: locked, and the pipeline still the one locked"""
    f = Path(work) / CONFIG
    if not f.is_file():
        return {"locked": False, "same": False, "text": "chưa khóa cấu hình (lệnh bo-thu khoa sau khi thử 3 bài)"}
    rec = json.loads(f.read_text(encoding="utf-8"))
    now = config_digest()
    if rec["config"]["sha256"] != now["sha256"]:
        changed = [k for k, v in now["files"].items() if rec["config"]["files"].get(k) != v]
        return {"locked": True, "same": False, "methods": rec["methods"], "by": rec["by"], "at": rec["at"],
                "changed": changed, "text": "cấu hình đã đổi sau khi khóa (" + (", ".join(changed) or "ngưỡng đo") +
                                            "): kết quả nhóm giữ riêng không tính"}
    return {"locked": True, "same": True, "methods": rec["methods"], "by": rec["by"], "at": rec["at"],
            "text": f"đã khóa ({rec['by']}, {rec['at']}): {', '.join(rec['methods'])}"}
