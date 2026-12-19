"""Open a BOKIN approved release (bản duyệt): <store>/<project_id>/<release_id>/manifest.json + files/.

Read only. The manifest says, for each file, its kind (master, heard, stem, arrangement, timeline...), size and SHA-256 (and
for a WAV the SHA-256 of its samples). This reader checks the manifest's own checksum, finds each file, and proposes roles:

- backing (Nhạc đệm xuất): a master WAV without voice (no CO-GIONG / SUNO-AI in its name);
- mix (Bản có giọng): the master WAV with the approved voice;
- vocal_guide (Giọng để căn): a vocal stem (SUNO-AI / vocal), else the mix (only to listen while timing: never exported);
- beats: analysis/timeline.json;
- lyrics, timing: the approved lyrics (.txt) and word times of the same take (Suno words, LRC) when the release has them
  ("real times if found"); the times are then imported onto the lyrics, never the other way round.

A release with only the voiced master (master_only) cannot make a karaoke video by itself: that is said plainly, and the
backing has to be exported from the arrangement first (by the arrangement project, not here).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

MANIFEST, MANIFEST_SUM, FILES = "manifest.json", "manifest.sha256", "files"


class ReleaseError(ValueError):
    pass


def inside_release(path: Path) -> Path | None:
    """The release folder that contains this path (itself or a parent with manifest.json and files/), if any"""
    path = Path(path).resolve()
    for d in (path, *path.parents):
        if (d / MANIFEST).is_file() and (d / FILES).is_dir():
            return d
    return None


def _voiced(name: str) -> bool:
    n = name.upper()
    return "CO-GIONG" in n or "SUNO-AI" in n or "CÓ-GIỌNG" in n


def read_release(folder: Path, *, full_hash: bool = False) -> dict:
    folder = Path(folder)
    mf = folder / MANIFEST
    if not mf.is_file():
        raise ReleaseError(f"không có {MANIFEST} trong {folder}")
    body = mf.read_bytes()
    problems, notes = [], []
    sum_file = folder / MANIFEST_SUM
    if sum_file.is_file():
        want = sum_file.read_text().strip().split()[0]
        if hashlib.sha256(body).hexdigest() != want:
            problems.append("manifest.json không khớp manifest.sha256: bản kê đã bị sửa")
    else:
        notes.append("không có manifest.sha256: chưa kiểm được bản kê")
    m = json.loads(body.decode("utf-8"))
    if m.get("schema_version") != 1:
        notes.append(f"bản kê phiên bản {m.get('schema_version')!r}: đọc thử theo phiên bản 1")
    assets = []
    for a in m.get("assets", []):
        f = folder / FILES / a["path"]
        row = {"path": str(f), "rel": a["path"], "kind": a.get("kind"), "bytes": a.get("bytes"), "sha256": a.get("sha256"),
               "pcm": a.get("pcm"), "ai_voice": a.get("ai_voice", False), "rights": a.get("rights", ""), "exists": f.is_file()}
        if not f.is_file():
            row["problem"] = "thiếu tệp"
        elif f.stat().st_size != a.get("bytes"):
            row["problem"] = f"kích thước {f.stat().st_size} khác bản kê {a.get('bytes')}"
        elif full_hash:
            from ..media.probe import sha256_cached
            if sha256_cached(f) != a.get("sha256"):
                row["problem"] = "mã băm khác bản kê"
        if row.get("problem"):
            problems.append(f"{a['path']}: {row['problem']}")
        assets.append(row)
    roles = propose_roles(assets)
    if not roles.get("backing"):
        notes.insert(0, "bản duyệt này không có nhạc đệm không giọng (chỉ có bản có giọng): chưa xuất karaoke được; "
                        "cần xuất bản đệm từ đúng bản phối đã duyệt rồi chọn tay")
    info = {
        "folder": str(folder), "project_id": m.get("project_id"), "release_id": m.get("release_id"), "state": m.get("state"),
        "title": m.get("title"), "approval": m.get("approval", {}), "created_at": m.get("created_at"),
        "exceptions": [e.get("what") if isinstance(e, dict) else str(e) for e in m.get("exceptions", [])],
        "rights": m.get("rights", {}), "assets": assets, "roles": roles, "problems": problems, "notes": notes,
    }
    if m.get("state") != "approved":
        info["notes"].insert(0, f"trạng thái bản: {m.get('state')!r} (chưa phải approved)")
    return info


def propose_roles(assets: list[dict]) -> dict:
    masters = [a for a in assets if a["kind"] == "master" and a["rel"].lower().endswith(".wav")]
    stems = [a for a in assets if a["kind"] == "stem"]
    out = {}
    unvoiced = [a for a in masters if not _voiced(Path(a["rel"]).name)]
    voiced = [a for a in masters if _voiced(Path(a["rel"]).name)]
    if len(unvoiced) == 1:
        out["backing"] = unvoiced[0]["path"]
    elif len(unvoiced) > 1:
        out["backing_choices"] = [a["path"] for a in unvoiced]
    if len(voiced) == 1:
        out["mix"] = voiced[0]["path"]
    elif len(voiced) > 1:
        out["mix_choices"] = [a["path"] for a in voiced]
    vox = [a for a in stems if any(k in Path(a["rel"]).name.lower() for k in ("vocal", "giong", "voice")) or a.get("ai_voice")]
    if vox:
        out["vocal_guide"] = vox[0]["path"]
        if len(vox) > 1:
            out["vocal_guide_choices"] = [a["path"] for a in vox]
    elif out.get("mix"):
        out["vocal_guide"] = out["mix"]
        out["vocal_guide_note"] = "chưa có stem giọng riêng: nghe căn trên bản có giọng (không dùng để xuất)"
    tl = [a for a in assets if a["kind"] == "timeline"]
    if tl:
        out["beats"] = tl[0]["path"]
    lyr = [a for a in assets if a["kind"] == "lyrics" or (a["kind"] in (None, "text") and a["rel"].lower().endswith(".txt"))]
    if len(lyr) == 1:
        out["lyrics"] = lyr[0]["path"]
    words = [a for a in assets if a["kind"] in ("timing", "words", "lyrics_timing") or
             (a["rel"].lower().endswith((".json", ".lrc")) and any(k in Path(a["rel"]).name.lower() for k in ("words", "moc", "lrc")))]
    if len(words) == 1:
        out["timing"] = words[0]["path"]
    elif len(words) > 1:
        out["timing_choices"] = [a["path"] for a in words]
    return out


def song_fields(info: dict) -> dict:
    return {"song_id": info.get("project_id"), "arrangement_id": info.get("release_id"), "release_id": info.get("release_id"),
            "release_state": info.get("state"), "release_folder": info.get("folder")}
