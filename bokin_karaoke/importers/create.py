"""Making a karaoke project from files: the backing (required to export), lyrics, times, guide voice, mix, background, beats.

What each kind of input allows (plan step 1):
- backing + approved times + lyrics: check lengths and versions, export right away;
- backing + voice or voiced mix of the same take + lyrics: time by imported times, by hand, or (later) a model;
- backing + lyrics only: tap by ear, or import LRC/ASS, or add a sung take. Times are never "found" in a backing without voice;
- times of another take: imported as hints, every token marked not trusted.
A draft can be saved with anything missing.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core import model
from ..core.clock import ClockMap
from ..core.store import ProjectStore
from ..core.text import nfc
from . import respelled
from . import timing as tm
from .assets import check_sync, register
from .bokin_release import inside_release, read_release, song_fields


class CreateError(ValueError):
    pass


def read_text_file(path: Path) -> str:
    b = Path(path).read_bytes()
    try:
        s = b.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise CreateError(f"{Path(path).name} không phải UTF-8 (byte {e.start}): lưu lại tệp lời dạng UTF-8") from None
    return nfc(s)


def clock_from(offset_ms: int = 0, anchors: list[tuple[int, int]] | None = None,
               changes: list[tuple[int, int]] | None = None) -> ClockMap:
    if anchors and changes:
        raise ValueError("dùng điểm neo hoặc đoạn chèn/cắt, không dùng cả hai")
    if anchors:
        return ClockMap.anchors(anchors)
    if changes:
        return ClockMap.edits(changes, int(offset_ms))
    return ClockMap.offset(int(offset_ms))


def import_timing(p: dict, path: Path, *, offset_ms: int = 0, anchors=None, trust: str = "take",
                  only_ids: set[str] | None = None, changes=None, sung_lyrics: Path | None = None) -> dict:
    """sung_lyrics: the respelled lyrics Suno was given (Lời Đồng Âm), when Suno's words follow those and not the
    approved text: the times are grouped back onto the approved syllables (importers.respelled)."""
    if sung_lyrics is not None:
        if tm.detect_kind(path) != "suno-words":
            raise CreateError("lời đổi chữ chỉ dùng với mốc từng chữ của Suno (tệp .json)")
        sung = read_text_file(Path(sung_lyrics))
        kind = "suno-words"
        words, unit, notes = respelled.read(Path(path), sung, [t["text"] for _, t in model.all_tokens(p)],
                                            p.get("duration_ms"), sung_name=Path(sung_lyrics).name)
    else:
        kind, words, unit, notes = tm.read_any(path, p.get("duration_ms"))
    cm = clock_from(offset_ms, anchors, changes)
    pl = tm.plan(p, words, kind=kind, clock=cm, file=Path(path), unit=unit, notes=notes, trust=trust)
    rec = tm.apply(p, pl, only_ids=only_ids)
    if sung_lyrics is not None:
        rec["sung_lyrics"] = {"file": Path(sung_lyrics).name, "sha256": respelled.sha256_text(sung)}
    if kind == "project":
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        firsts = {line["tokens"][0]["start_ms"]: line["id"] for line in p["lines"] if line["tokens"] and
                  line["tokens"][0].get("start_ms") is not None}
        copied = 0
        for c in data.get("countins", []):
            ticks = [cm.map_point(x) for x in c.get("ticks_ms", [])]
            entry = cm.map_point(c.get("entry_ms"))
            if entry in firsts and None not in ticks and len(ticks) == 3:
                p["countins"] = [x for x in p.get("countins", []) if x.get("line_id") != firsts[entry]]
                p["countins"].append({"id": c["id"], "line_id": firsts[entry], "ticks_ms": ticks, "entry_ms": entry,
                                      "enabled": True})
                copied += 1
        if copied:
            rec["notes"].append(f"chép {copied} chấm báo vào từ dự án nguồn")
    return {**pl.summary(), "batch": rec["id"], "changed": rec["changed"], "skipped_locked": rec["skipped_locked"]}


def _split_voice(mix: Path, backing: Path, folder: Path, report: dict) -> Path | None:
    from ..media.probe import MediaError
    from ..media.separate import voice_from_mix
    out = folder / "giong-tach.flac"
    try:
        r = voice_from_mix(mix, backing, out)
    except (MediaError, OSError) as e:
        report["notes"].append(f"không tách được giọng từ bản có giọng: {e}")
        return None
    report["voice_split"] = r
    if not r["ok"]:
        report["notes"].append(f"không tách giọng (bản có giọng trừ nhạc đệm): {r['why']}")
        return None
    report["notes"].append(f"giọng tách = bản có giọng trừ nhạc đệm, đúng từng mẫu ({r['silent_share']:.0%} chỗ chỉ có nhạc"
                           f" trừ ra im hẳn): {out.name}")
    return out


def create_project(folder: Path, *, title: str, backing: Path | None = None, lyrics: Path | str | None = None,
                   timing: Path | None = None, vocal: Path | None = None, mix: Path | None = None,
                   background: Path | None = None, logo: Path | None = None, beats: Path | None = None,
                   key_label: str = "", genre_label: str = "BOLERO", template: str = "moon-v1", offset_ms: int = 0,
                   anchors=None, trust: str = "take", release: Path | None = None, project_id: str | None = None,
                   backing_approved: bool | None = None, changes=None, sung_lyrics: Path | None = None,
                   split_voice: bool = True, song: dict | None = None,
                   known_sync: dict | None = None) -> tuple[dict, dict]:
    """sung_lyrics: the respelled lyrics Suno sang from, when the times follow them (see import_timing).
    split_voice: with a voiced mix and the backing but no voice of its own, the voice is the mix minus the backing when
    the mix is exactly the two added (media.separate), written to giong-tach.flac in the project.
    song: song_id, arrangement_id, recording_id... of the project (the rights ledger finds the song by them).
    known_sync: the p["sync"] of another project made from the same files: a pair whose two hashes are the same here is
    taken as it was checked there instead of being checked again."""
    folder = Path(folder)
    if inside_release(folder):
        raise CreateError("không tạo dự án trong thư mục bản duyệt (bản duyệt chỉ đọc): chọn thư mục khác")
    if (folder / "project.json").exists():
        raise CreateError(f"đã có dự án ở {folder}")
    report: dict = {"warnings": [], "notes": []}
    p = model.new_project(title, project_id=project_id, key_label=key_label, template=template)
    p["genre_label"] = genre_label
    if song:
        p["song"].update({k: v for k, v in song.items() if k in p["song"] and v})
    if release:
        info = read_release(release)
        report["release"] = {k: info[k] for k in ("project_id", "release_id", "state", "title", "notes", "problems",
                                                  "exceptions")}
        report["warnings"] += info["problems"] + info["notes"]
        p["song"].update(song_fields(info))
        roles = info["roles"]
        sha = {a["path"]: a["sha256"] for a in info["assets"]}
        backing = backing or (Path(roles["backing"]) if roles.get("backing") else None)
        mix = mix or (Path(roles["mix"]) if roles.get("mix") else None)
        voice_is_mix = vocal is None and bool(roles.get("mix")) and roles.get("vocal_guide") == roles.get("mix")
        vocal = vocal or (Path(roles["vocal_guide"]) if roles.get("vocal_guide") else None)
        beats = beats or (Path(roles["beats"]) if roles.get("beats") else None)
        if lyrics is None and roles.get("lyrics"):
            lyrics = Path(roles["lyrics"])
            report["notes"].append("lời lấy từ bản duyệt")
        if timing is None and roles.get("timing"):
            timing = Path(roles["timing"])
            report["notes"].append(f"mốc thực tìm thấy trong bản duyệt: {timing.name}")
        if backing_approved is None and info.get("state") == "approved" and roles.get("backing"):
            backing_approved = True
    else:
        sha = {}
        voice_is_mix = False
    split = None
    if split_voice and backing and mix and (vocal is None or voice_is_mix):
        split = _split_voice(Path(mix), Path(backing), folder, report)
        if split:
            vocal = split
            sha.pop(str(split), None)
    for role, path in (("backing", backing), ("vocal_guide", vocal), ("mix", mix), ("background", background),
                       ("logo", logo)):
        if path:
            extra = {"origin_release": str(release)} if release and str(path) in sha else None
            origin = "bokin-release" if extra else "file"
            if role == "vocal_guide" and split is not None and path == split:
                origin, extra = "tach-giong", {"split_from": {"mix": Path(mix).name, "backing": Path(backing).name},
                                               "split": report["voice_split"]}
            rec, w = register(p, role, Path(path), folder, origin=origin, extra=extra,
                              expect_sha256=sha.get(str(path)))
            if role == "backing" and backing_approved is not None:
                rec["approved"] = bool(backing_approved)
            report["warnings"] += w
    if not backing:
        report["warnings"].append("chưa có nhạc đệm xuất: lưu nháp được, chưa xuất được")
    if p["assets"].get("mix") and p["assets"].get("backing"):
        db, dm = p["assets"]["backing"].get("duration_ms"), p["assets"]["mix"].get("duration_ms")
        if db and dm and abs(db - dm) > 50:
            report["warnings"].append(f"bản có giọng dài {dm} ms, nhạc đệm {db} ms: kiểm hai bản cùng gốc thời gian")
    reused = {}
    for role, rec in (known_sync or {}).items():
        c, me, other = rec.get("check") or {}, p["assets"].get(role), p["assets"].get(rec.get("against"))
        if me and other and c.get("other_sha256") == me.get("sha256") and c.get("ref_sha256") == other.get("sha256"):
            p.setdefault("sync", {})[role] = reused[role] = rec
    todo = tuple(r for r in ("mix", "vocal_guide", "backing") if r not in reused)
    for role, rec in {**reused, **check_sync(p, folder, todo)}.items():
        c = rec["check"]
        names = {"mix": "bản có giọng", "vocal_guide": "giọng tham chiếu", "backing": "nhạc đệm"}
        what = f"{names[role]} so với {names[rec['against']]}"
        if c["ok"]:
            report["notes"].append(f"{what}: {c['message']}")
        else:
            report["warnings"].append(f"{what}: {c['message']}")
    if lyrics is not None:
        raw = read_text_file(Path(lyrics)) if isinstance(lyrics, Path) or (isinstance(lyrics, str) and Path(lyrics).is_file()) \
            else nfc(str(lyrics))
        report["notes"] += model.set_lyrics(p, raw)
        report["lines"] = len(p["lines"])
        report["tokens"] = sum(len(x["tokens"]) for x in p["lines"])
        odd, some = respelled.looks_respelled([t["text"] for _, t in model.all_tokens(p)])
        if odd:
            report["warnings"].append(
                "lời có vẻ là lời đã đổi chữ cho Suno (có tiếng không nguyên âm: " + ", ".join(repr(x) for x in some) +
                "): video hiện đúng chữ này. Lời để hiện là lời gốc; lời đổi chữ đưa vào --loi-suno")
        flagged = sum(1 for _, t in model.all_tokens(p) if t["review_reasons"])
        if flagged:
            report["notes"].append(f"{flagged} tiếng cần ghi cách đọc hoặc kiểm (số, viết tắt, tên riêng, trong ngoặc)")
    if timing:
        if not p["lines"]:
            raise CreateError("cần lời chuẩn trước khi nhập mốc (mốc được gắn vào lời đã duyệt, không thay lời)")
        report["timing"] = import_timing(p, Path(timing), offset_ms=offset_ms, anchors=anchors, trust=trust,
                                         changes=changes, sung_lyrics=sung_lyrics and Path(sung_lyrics))
    if beats:
        b, kind = tm.read_beats(Path(beats))
        cm = clock_from(offset_ms, anchors)
        mapped = [x for x in (cm.map_point(v) for v in b) if x is not None and 0 <= x <= (p.get("duration_ms") or 10**9)]
        p["beats_ms"] = mapped
        p["beats_source"] = {"kind": kind, "file": Path(beats).name, "clock": cm.as_dict()}
        report["beats"] = len(mapped)
    store = ProjectStore(folder)
    p = store.create(p)
    return p, report


def project_from_json(folder: Path, source: Path, *, title: str | None = None) -> tuple[dict, dict]:
    """A whole project JSON (the starter kit's demo.json, or another export's project.json) as a new project: its lines,
    show/hide and count-ins kept; its asset paths taken relative to the JSON's folder (or its parent) and registered."""
    source = Path(source)
    data = model.load(source)
    report = {"warnings": [], "notes": []}
    p = model.migrate(data)
    if title:
        p["title"] = nfc(title)
    assets, p["assets"] = p.get("assets", {}), {}
    for role, rec in assets.items():
        rel = rec.get("path") if isinstance(rec, dict) else rec
        cands = [source.parent / rel, source.parent.parent / rel, Path(rel)]
        f = next((c for c in cands if c.is_file()), None)
        if f is None:
            report["warnings"].append(f"không thấy tệp {rel} ({role})")
            continue
        _, w = register(p, role, f, folder)
        report["warnings"] += w
    p["revision"] = 0
    p = ProjectStore(folder).create(p)
    return p, report
