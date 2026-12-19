"""Registering a file in a role, finding it again, and checking it is still the same file.

A path is never the identity of a file: the SHA-256 is. Each asset keeps its SHA-256, size, length, where its sound starts,
its kind and where it came from (a file chosen by hand, or a BOKIN approved release). Moving a file is fine; a file with
another hash in its place is reported and the timing checks must be run again (the old record stays in history).
No token, signed URL or login is ever written in an asset record.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from ..core.model import ROLES, now_iso
from ..media.probe import describe, sha256_cached

AUDIO_ROLES = ("backing", "vocal_guide", "mix")


class AssetError(ValueError):
    pass


_SECRETS = re.compile(r"(token|signature|sig|x-amz|expires|key|auth)=", re.I)


def clean_origin(s: str | None) -> str | None:
    if not s:
        return s
    if "://" in s and _SECRETS.search(s):
        return s.split("?", 1)[0] + " (đã bỏ phần tham số có thể là khóa)"
    return s


def register(p: dict, role: str, path: Path, project_dir: Path, *, origin: str = "file", extra: dict | None = None,
             expect_sha256: str | None = None) -> tuple[dict, list[str]]:
    """Describe the file (hash, probe) and put it in p['assets'][role]. Returns (record, warnings)."""
    if role not in ROLES:
        raise AssetError(f"vai không rõ {role!r}")
    path = Path(path)
    if not path.is_file():
        raise AssetError(f"không thấy tệp {path}")
    rec = describe(path)
    warns = []
    if expect_sha256 and rec.get("sha256") != expect_sha256:
        raise AssetError(f"{path.name}: mã băm khác bản kê ({rec.get('sha256', '')[:12]}… ≠ {expect_sha256[:12]}…)")
    if role in AUDIO_ROLES:
        if rec["kind"] not in ("audio", "video") or not any(s["type"] == "audio" for s in rec.get("streams", [])):
            raise AssetError(f"{path.name} không có tiếng: không dùng làm {role}")
        if rec.get("start_ms"):
            warns.append(f"{path.name}: luồng tiếng bắt đầu ở {rec['start_ms']} ms (không phải 0): kiểm độ trễ giải mã")
        if path.suffix.lower() == ".mp3":
            warns.append(f"{path.name}: MP3 có độ trễ mã hóa; dùng WAV gốc nếu có")
    if role in ("background", "logo") and rec["kind"] not in ("image", "video"):
        raise AssetError(f"{path.name} không phải ảnh hoặc video")
    if role == "background" and rec["kind"] == "video" and any(s["type"] == "audio" for s in rec.get("streams", [])):
        warns.append(f"{path.name}: video nền có tiếng; tiếng này sẽ bị bỏ khi dựng")
    try:
        rel = os.path.relpath(path.resolve(), Path(project_dir).resolve())
    except ValueError:  # another drive on Windows
        rel = None
    rec["path"] = str(path.resolve())
    rec["rel"] = rel if rel and not rel.startswith("..") else None
    rec["role"] = role
    rec["origin"] = clean_origin(origin)
    if extra:
        rec.update(extra)
    old = p["assets"].get(role)
    if old and old.get("sha256") and old.get("sha256") != rec.get("sha256"):
        rec["replaced"] = {"sha256": old.get("sha256"), "name": old.get("name")}
        warns.append(f"đã thay {old.get('name')} bằng {path.name} (khác mã băm): chạy lại kiểm tra đồng bộ")
        p.setdefault("sync", {}).pop(role, None)
    p["assets"][role] = rec
    if role == "backing" and rec.get("duration_ms"):
        exact = rec.get("duration_ms_exact")
        new = int(round(exact)) if exact else int(rec["duration_ms"])
        if p.get("duration_ms") and abs(p["duration_ms"] - new) > 1:
            warns.append(f"thời lượng bài đổi từ {p['duration_ms']} thành {new} ms theo nhạc đệm mới")
        p["duration_ms"] = new
    return rec, warns


def resolve(p: dict, role: str, project_dir: Path) -> Path | None:
    a = p.get("assets", {}).get(role)
    if not a:
        return None
    for cand in (Path(project_dir) / a["rel"] if a.get("rel") else None, Path(a["path"]) if a.get("path") else None):
        if cand is not None and cand.is_file():
            return cand
    raise AssetError(f"không thấy tệp {a.get('name') or a.get('path')} ({role}): tệp đã chuyển chỗ? chọn lại tệp")


def verify(p: dict, role: str, project_dir: Path) -> Path | None:
    """The file of a role, checked against its SHA-256"""
    f = resolve(p, role, project_dir)
    if f is None:
        return None
    want = p["assets"][role].get("sha256")
    if want and sha256_cached(f) != want:
        raise AssetError(f"{f.name} ({role}) đã đổi nội dung (mã băm khác lúc chọn): chọn lại để kiểm tra")
    return f


ROLE_HINTS = [
    ("backing", re.compile(r"(nhac[-_ ]?dem|nhạc[-_ ]?đệm|\bdem\b|beat|karaoke|instrumental|inst\b|khong[-_ ]?giong|"
                           r"không[-_ ]?giọng|no[-_ ]?vocal|minus|backing|tone)", re.I)),
    ("mix", re.compile(r"(co[-_ ]?giong|có[-_ ]?giọng|full|mix|hat[-_ ]?mau|demo|master)", re.I)),
    ("vocal_guide", re.compile(r"(vocal|giong|giọng|voice|acapella|a[-_ ]?cappella|SUNO-AI)", re.I)),
    ("lyrics", re.compile(r"(loi|lời|lyric)", re.I)),
    ("background", re.compile(r"(nen|nền|background|bg|canh|cảnh)", re.I)),
    ("logo", re.compile(r"logo", re.I)),
]


def guess_role(path: Path) -> str | None:
    name = Path(path).stem
    ext = Path(path).suffix.lower()
    from ..importers.timing import detect_kind
    if ext == ".txt":
        return "lyrics"
    if ext in (".lrc",):
        return "timing"
    if ext == ".json":
        k = detect_kind(path)
        if k in ("suno-words", "project"):
            return "timing"
        if "timeline" in name.lower() or "analysis" in name.lower():
            return "beats"
        return None
    from ..media.probe import kind_of
    kind = kind_of(path)
    if kind in ("image",):
        return "logo" if "logo" in name.lower() else "background"
    if kind == "video":
        return "background"
    if kind != "audio":
        return None
    for role, rx in ROLE_HINTS:
        if role in AUDIO_ROLES and rx.search(name):
            if role == "vocal_guide" and re.search(r"co[-_ ]?giong|có[-_ ]?giọng", name, re.I):
                return "mix"
            return role
    return None


def scan_folder(folder: Path, depth: int = 1) -> dict:
    """The files of one chosen folder (and its subfolders to depth), with a role guessed from the name and warnings for
    names that are nearly the same. Never the whole disk."""
    import difflib
    folder = Path(folder)
    if not folder.is_dir():
        raise AssetError(f"không phải thư mục: {folder}")
    files = []
    def walk(d: Path, level: int):
        try:
            entries = sorted(d.iterdir(), key=lambda x: x.name.lower())
        except OSError:
            return
        for e in entries:
            if e.name.startswith((".", "~$")):
                continue
            if e.is_dir() and level < depth and e.name not in ("history", "cache", "xuat", "xem-thu", "node_modules"):
                walk(e, level + 1)
            elif e.is_file():
                files.append(e)
    walk(folder, 0)
    rows = []
    from ..media.probe import kind_of
    for f in files[:500]:
        rows.append({"path": str(f), "name": f.name, "rel": str(f.relative_to(folder)), "bytes": f.stat().st_size,
                     "kind": kind_of(f), "role": guess_role(f)})
    warnings = []
    media = [r for r in rows if r["kind"] in ("audio", "video", "image")]
    for i, a in enumerate(media):
        for b in media[i + 1:]:
            sa, sb = Path(a["name"]).stem.lower(), Path(b["name"]).stem.lower()
            if sa != sb and difflib.SequenceMatcher(None, sa, sb).ratio() >= 0.9:
                warnings.append(f"hai tệp tên gần giống: '{a['name']}' và '{b['name']}': kiểm đúng bản trước khi chọn")
    if (folder / "manifest.json").is_file() and (folder / "files").is_dir():
        warnings.insert(0, "thư mục này là một bản duyệt BOKIN: dùng 'Mở từ bản duyệt BOKIN' để đọc bản kê")
    return {"folder": str(folder), "files": rows, "warnings": warnings, "truncated": len(files) > 500}


SYNC_PAIRS = (("mix", "backing", "wave"), ("vocal_guide", "mix", "wave"))  # (role, checked against, method)


def check_sync(p: dict, project_dir: Path, roles: tuple[str, ...] | None = None) -> dict[str, dict]:
    """Each sound against the one it must share a clock with (the mix against the backing, the guide voice against the
    mix): short windows where both have sound, one lag each. Stored in p["sync"][role] with the files' hashes; a pair
    that disagrees is a warning to listen, never a reason to shift anything by itself."""
    from ..media.sync import compare, summarize
    out = {}
    for role, against, method in SYNC_PAIRS:
        if roles is not None and role not in roles:
            continue
        a, b = p["assets"].get(against), p["assets"].get(role)
        if not a or not b:
            continue
        fa, fb = resolve(p, against, project_dir), resolve(p, role, project_dir)
        if fa is None or fb is None:
            continue
        s = summarize(compare(fa, fb, method=method))
        s.update(ref=against, other=role, method=method, ref_sha256=a.get("sha256"), other_sha256=b.get("sha256"))
        rec = {"against": against, "offset_ms": -(s["offset_ms"] or 0) if s["ok"] else None, "check": s,
               "checked_at": now_iso()}
        p.setdefault("sync", {})[role] = rec
        out[role] = rec
    return out
