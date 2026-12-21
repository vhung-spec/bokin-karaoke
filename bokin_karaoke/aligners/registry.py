"""Alignment models the app may use: only those whose licence was checked, from a local folder, each file pinned by its
SHA-256. The app never downloads a model; a person adds one with `mo-hinh them` after checking its licence and source.

<models>/<name>/bokin-model.json   {name, method, engine, licence, source, revision, files: {file: sha256}, checked_by, ...}
<models>/<name>/<the model's files>
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

from ..media.probe import sha256_file

MANIFEST = "bokin-model.json"

KNOWN = {
    "whisper-base": {
        "method": "M2", "engine": "stable-ts", "licence": "MIT (mã và trọng số Whisper)",
        "source": "https://github.com/openai/whisper (base, đa ngôn ngữ, có vi); thư viện stable-ts (MIT)",
        "needs": [["base.pt"]], "ram": "khoảng 1-1,5 GB khi chạy trên CPU",
        "python": ["stable-ts", "openai-whisper", "torch (CPU)"]},
    "whisper-small": {
        "method": "M2", "engine": "stable-ts", "licence": "MIT (mã và trọng số Whisper)",
        "source": "https://github.com/openai/whisper (small, đa ngôn ngữ, có vi); thư viện stable-ts (MIT)",
        "needs": [["small.pt"]], "ram": "khoảng 2-3 GB khi chạy trên CPU",
        "python": ["stable-ts", "openai-whisper", "torch (CPU)"]},
    "dragonswing-vi": {
        "method": "M3", "engine": "wav2vec2-ctc", "licence": "Apache-2.0 (theo thẻ mô hình: kiểm lại khi thêm)",
        "source": "https://huggingface.co/dragonSwing/wav2vec2-base-vietnamese (giọng 16 kHz)",
        "needs": [["config.json"], ["vocab.json"], ["preprocessor_config.json"],
                  ["model.safetensors", "pytorch_model.bin"]],
        "optional": ["tokenizer_config.json", "special_tokens_map.json"],
        "ram": "khoảng 0,5-1 GB khi chạy trên CPU", "python": ["transformers", "torch (CPU)"],
        # the K6 review (21/12/2026): the card says Apache-2.0, but the 100 h of labelled training data could not be
        # traced; the VLSP 2020 ASR-T1 data agreement allows research only. Proposals stay suggestions a person accepts;
        # a release with its marks waits for the person responsible (an approved ledger row, asset_role model:<name>).
        "commercial": "commercial_review_pending",
        "commercial_note": "chưa xác minh được nguồn và điều khoản dữ liệu huấn luyện (100 giờ có nhãn)"},
}
NO_MODEL = {"duoi": "không dùng mô hình (năng lượng giọng)"}

# Never, whatever folder they are found in (non-commercial weights)
FORBIDDEN = {
    "nguyenvulebinh/lyric-alignment": "trọng số CC BY-NC 4.0: không dùng thương mại",
    "nguyenvulebinh/wav2vec2-base-vi-vlsp2020": "CC BY-NC 4.0 (đường mặc định của WhisperX cho tiếng Việt): không dùng",
}


def commercial_state(name: str) -> tuple[str, str]:
    """("ok" | "commercial_review_pending" | "unknown", why) for proposals made by `name` in a release"""
    if name in NO_MODEL:
        return "ok", NO_MODEL[name]
    info = KNOWN.get(name)
    if info is None:
        return "unknown", "mô hình không có trong danh sách đã kiểm giấy phép, hoặc mốc máy đề xuất chưa ghi mô hình"
    state = info.get("commercial", "ok")
    return state, info.get("commercial_note", info["licence"])


class ModelError(Exception):
    pass


def models_dir(given: str | os.PathLike | None = None) -> Path:
    if given:
        return Path(given).resolve()
    if os.environ.get("BOKIN_MODELS"):
        return Path(os.environ["BOKIN_MODELS"]).resolve()
    return Path.home() / ".bokin-karaoke" / "models"


def _forbidden(text: str) -> str | None:
    low = text.lower()
    for k, why in FORBIDDEN.items():
        if k.lower() in low or k.split("/")[-1].lower() in low:
            return f"{k}: {why}"
    return None


def add(name: str, src: Path, *, checked_by: str, revision: str = "", root: Path | None = None, note: str = "") -> dict:
    """Copy a model's files into the models folder and pin them. The person names who checked the licence."""
    if name not in KNOWN:
        raise ModelError(f"mô hình {name!r} chưa có trong danh sách đã kiểm giấy phép ({', '.join(KNOWN)})")
    if not checked_by.strip():
        raise ModelError("ghi tên người đã kiểm giấy phép và nguồn")
    src = Path(src)
    bad = _forbidden(f"{src} {revision} {note}")
    for cfg in ("config.json", "README.md"):
        if (src / cfg).is_file():
            bad = bad or _forbidden((src / cfg).read_text(encoding="utf-8", errors="replace")[:20000])
    if bad:
        raise ModelError(f"không dùng: {bad}")
    info = KNOWN[name]
    files = []
    for choice in info["needs"]:
        hit = next((c for c in choice if (src / c).is_file()), None)
        if hit is None:
            raise ModelError(f"thiếu tệp {' hoặc '.join(choice)} trong {src}")
        files.append(hit)
    files += [f for f in info.get("optional", []) if (src / f).is_file()]
    root = models_dir(root)
    dest = root / name
    if dest.exists():
        raise ModelError(f"đã có {dest}: xóa thư mục đó trước nếu muốn thay")
    tmp = root / f".tmp-{name}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        sums = {}
        for f in files:
            shutil.copy2(src / f, tmp / f)
            sums[f] = sha256_file(tmp / f)
        man = {"name": name, "method": info["method"], "engine": info["engine"], "licence": info["licence"],
               "source": info["source"], "revision": revision, "files": sums, "checked_by": checked_by.strip(),
               "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"), "note": note}
        (tmp / MANIFEST).write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        tmp.rename(dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return man


def verify(folder: Path) -> dict:
    """The manifest of a model folder after re-checking every pinned file (size and SHA-256)"""
    folder = Path(folder)
    f = folder / MANIFEST
    if not f.is_file():
        raise ModelError(f"{folder} không có {MANIFEST}: thêm mô hình bằng lệnh mo-hinh them")
    man = json.loads(f.read_text(encoding="utf-8"))
    if man.get("name") not in KNOWN:
        raise ModelError(f"mô hình {man.get('name')!r} không có trong danh sách đã kiểm giấy phép")
    for name, digest in (man.get("files") or {}).items():
        p = folder / name
        if not p.is_file():
            raise ModelError(f"thiếu {name} trong {folder}")
        if sha256_file(p) != digest:
            raise ModelError(f"{name} khác mã băm đã ghi khi thêm: không dùng (tệp bị đổi hoặc hỏng)")
    return man


def listing(root: Path | None = None) -> list[dict]:
    root = models_dir(root)
    out = []
    for name, info in KNOWN.items():
        row = {"name": name, "method": info["method"], "licence": info["licence"], "ram": info["ram"],
               "python": info["python"], "folder": str(root / name), "commercial": commercial_state(name)[0]}
        try:
            man = verify(root / name)
            row.update(state="sẵn sàng", checked_by=man.get("checked_by"), revision=man.get("revision"))
        except ModelError as e:
            row.update(state="chưa có", detail=str(e))
        out.append(row)
    return out
