"""K5: check the licences, then pack the app into a zip (never over an earlier one).

What goes in: the files tracked by git (the app, templates, fonts, docs, tests and the owner's starter kit used by the
self-checks), a GIAY-PHEP.md made from the check, and goi.json (version, commit, sha256 of every file). What never
goes in: virtual environments, model weights, projects, audio of real songs, session notes. Python libraries are not
packed: pip installs them from requirements-khoa.txt, written here with exactly the versions whose licences were
checked (all the libraries requirements.txt pulls in).
"""

from __future__ import annotations

import hashlib
import importlib.metadata as md
import json
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from . import __version__

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ["numpy", "fastapi", "uvicorn", "pillow", "fonttools"]  # requirements.txt without the test tools
ALLOWED = {"MIT", "MIT-CMU", "BSD-2-Clause", "BSD-3-Clause", "0BSD", "Apache-2.0", "PSF-2.0", "Python-2.0", "ISC",
           "Zlib", "CC0-1.0", "HPND", "Unlicense", "MPL-2.0"}
CLASSIFIERS = {"MIT License": "MIT", "BSD License": "BSD-3-Clause", "Apache Software License": "Apache-2.0",
               "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0", "Python Software Foundation License": "PSF-2.0",
               "ISC License (ISCL)": "ISC", "Historical Permission Notice and Disclaimer (HPND)": "HPND",
               "The Unlicense (Unlicense)": "Unlicense"}
NOTES = {"MPL-2.0": "MPL-2.0: dùng nguyên, không sửa mã của thư viện thì không phải công bố gì thêm"}
LEFT_OUT = {"CLAUDE.md", ".gitignore"}
WEIGHTS = {".pt", ".pth", ".bin", ".safetensors", ".onnx", ".ckpt", ".gguf"}
SECRET = re.compile(rb"(-----BEGIN [A-Z ]*PRIVATE KEY-----|\bhf_[A-Za-z0-9]{30,}|\bghp_[A-Za-z0-9]{30,}|"
                    rb"\bsk-[A-Za-z0-9_-]{30,}|\bAKIA[0-9A-Z]{16}\b)")
EXTERNAL = [  # used as separate programs or optional parts, never packed
    {"ten": "FFmpeg", "giay_phep": "GPL (bản có libx264)", "cach_dung": "chương trình riêng trên máy, gọi bằng danh sách "
     "tham số; không đóng gói"},
    {"ten": "Phông Noto (fonts/)", "giay_phep": "SIL OFL 1.1", "cach_dung": "đóng gói kèm NOTICE_Noto.txt"},
    {"ten": "Mô hình căn (K4, tùy chọn)", "giay_phep": "xem docs/can-tu-dong.md", "cach_dung": "không đóng gói; thêm "
     "trên từng máy bằng `mo-hinh them` sau khi kiểm giấy phép; CC BY-NC bị từ chối"},
    {"ten": "espeak-ng", "giay_phep": "GPL-3.0", "cach_dung": "chỉ bài thử `bai-thu --noi`; không đóng gói"},
]


class PackError(Exception):
    pass


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _installed() -> dict[str, md.Distribution]:
    return {_norm(d.metadata["Name"]): d for d in md.distributions()}


def closure(names: list[str]) -> list[str]:
    """The installed libraries these requirements pull in (extras left out; other markers kept: stricter)"""
    have = _installed()
    seen: list[str] = []
    todo = [_norm(n) for n in names]
    while todo:
        n = todo.pop(0)
        if n in seen:
            continue
        if n not in have:
            raise PackError(f"thư viện {n} chưa cài trong môi trường này: không kiểm được giấy phép")
        seen.append(n)
        for req in have[n].metadata.get_all("Requires-Dist") or []:
            if "extra ==" in req.replace("extra==", "extra =="):
                continue
            m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", req)
            if m and _norm(m.group(1)) in have:
                todo.append(_norm(m.group(1)))
    return seen


def licence_of(d: md.Distribution) -> tuple[str, list[str]]:
    m = d.metadata
    expr = (m.get("License-Expression") or "").strip()
    if not expr:
        lic = (m.get("License") or "").strip()
        if lic and len(lic) < 40 and "\n" not in lic:
            expr = lic
    if not expr:
        found = [CLASSIFIERS.get(c.split("::")[-1].strip(), c.split("::")[-1].strip())
                 for c in m.get_all("Classifier") or [] if c.startswith("License ::")]
        expr = " AND ".join(dict.fromkeys(found))
    ids = [t for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9.+-]*", expr) if t not in ("AND", "OR", "WITH")]
    return expr, ids


def check_licences(names: list[str] = RUNTIME) -> list[dict]:
    have = _installed()
    rows = []
    for n in closure(names):
        d = have[n]
        expr, ids = licence_of(d)
        if not ids:
            ok = False
        elif " OR " in expr and " AND " not in expr:
            ok = any(i in ALLOWED for i in ids)
        else:
            ok = all(i in ALLOWED for i in ids)
        rows.append({"thu_vien": d.metadata["Name"], "phien_ban": d.version, "giay_phep": expr or "không rõ", "dat": ok,
                     "ghi_chu": "; ".join(NOTES[i] for i in ids if i in NOTES)})
    return rows


def files_to_pack(root: Path = ROOT) -> list[Path]:
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        raise PackError("cần git để biết tệp nào thuộc app (đóng gói từ bản lấy bằng git)") from None
    names = [x.decode("utf-8") for x in out.split(b"\0") if x]
    return [root / n for n in names if n not in LEFT_OUT and not n.startswith(".github/") and (root / n).is_file()]


def check_files(files: list[Path], root: Path = ROOT) -> list[str]:
    problems = []
    for f in files:
        rel = f.relative_to(root).as_posix()
        if f.suffix.lower() in WEIGHTS:
            problems.append(f"{rel}: tệp trọng số mô hình không được đóng gói")
        if f.stat().st_size > 50 * 1024 * 1024:
            problems.append(f"{rel}: tệp quá lớn ({f.stat().st_size // 1048576} MB)")
        if SECRET.search(f.read_bytes()):
            problems.append(f"{rel}: có chuỗi giống khóa bí mật")
    fonts = [f for f in files if f.suffix.lower() in (".ttf", ".otf") and f.parent.name == "fonts"]
    for f in fonts:  # the notice beside the fonts or one folder up (the starter kit keeps it there)
        notice = next((d / "NOTICE_Noto.txt" for d in (f.parent, f.parent.parent) if (d / "NOTICE_Noto.txt").is_file()), None)
        if not f.name.startswith("Noto") or notice is None or "Open Font License" not in notice.read_text("utf-8"):
            problems.append(f"{f.relative_to(root).as_posix()}: phông không có giấy phép đi kèm")
    return problems


def _commit(root: Path) -> str | None:
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True)
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root, capture_output=True,
                               text=True).stdout.strip()
        return r.stdout.strip() + ("+sửa chưa commit" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return None


def licence_md(rows: list[dict]) -> str:
    out = ["# Giấy phép (tạo khi đóng gói)", "", f"BOKIN Karaoke Studio {__version__}. Mã của app viết riêng cho BOKIN.", "",
           "## Thư viện Python (pip cài từ requirements.txt)", "", "| Thư viện | Phiên bản | Giấy phép | Ghi chú |",
           "|---|---|---|---|"]
    out += [f"| {r['thu_vien']} | {r['phien_ban']} | {r['giay_phep']} | {r['ghi_chu']} |" for r in rows]
    out += ["", "## Ngoài gói", "", "| Phần | Giấy phép | Cách dùng |", "|---|---|---|"]
    out += [f"| {e['ten']} | {e['giay_phep']} | {e['cach_dung']} |" for e in EXTERNAL]
    return "\n".join(out) + "\n"


def pack(out_dir: Path, root: Path = ROOT, log=print) -> dict:
    out_dir = Path(out_dir)
    log("1/3 kiểm giấy phép thư viện…")
    rows = check_licences()
    bad = [r for r in rows if not r["dat"]]
    if bad:
        raise PackError("giấy phép chưa được chấp nhận: " + ", ".join(f"{r['thu_vien']} ({r['giay_phep']})" for r in bad))
    log("2/3 kiểm tệp (trọng số mô hình, khóa, phông)…")
    files = files_to_pack(root)
    problems = check_files(files, root)
    if problems:
        raise PackError("không đóng gói:\n" + "\n".join(f"- {p}" for p in problems[:20]))
    log("3/3 đóng gói…")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = f"bokin-karaoke-{__version__}-{stamp}"
    final = out_dir / f"{name}.zip"
    if final.exists():
        raise PackError(f"đã có {final}: không ghi đè")
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir / f".tmp-{name}.zip"
    listing = []
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            rel = f.relative_to(root).as_posix()
            data = f.read_bytes()
            listing.append({"path": rel, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
            z.writestr(f"{name}/{rel}", data)
        text = licence_md(rows)
        z.writestr(f"{name}/GIAY-PHEP.md", text)
        # the exact versions whose licences were checked: installing from this gets those, not newer ones
        lock = ["# Đúng các phiên bản đã kiểm giấy phép khi đóng gói (pip install -r requirements-khoa.txt)"]
        lock += [f"{r['thu_vien']}=={r['phien_ban']}" for r in rows]
        z.writestr(f"{name}/requirements-khoa.txt", "\n".join(lock) + "\n")
        manifest = {"app": "BOKIN Karaoke Studio", "version": __version__, "commit": _commit(root), "packed_at": stamp,
                    "python": ">=3.11", "packed_with": sys.version.split()[0], "licences": rows, "external": EXTERNAL,
                    "files": listing}
        z.writestr(f"{name}/goi.json", json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() is not None:
            raise PackError("tệp zip hỏng")
    shutil.move(tmp, final)
    return {"zip": str(final), "bytes": final.stat().st_size, "files": len(listing), "version": __version__,
            "commit": manifest["commit"], "licences": len(rows)}
