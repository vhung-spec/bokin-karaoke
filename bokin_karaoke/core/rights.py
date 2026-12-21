"""K7: the rights ledger (quyen.csv) of a song, read only: one row per asset or right granted by one party, never one
"has rights" box for a whole song. The app keeps reference IDs and hashes only (proof_ref, evidence_hash); the
documents stay with the person responsible.

Where: quyen.csv in the project folder, else its parent, else its grandparent (a ledger for a whole catalogue). Rows
belong to a song by song_id (the project's song.song_id, else its project_id), to an arrangement by arrangement_id
(empty: every arrangement), to an output by output_kind (empty: every output; karaoke, hat_mau).

A right counts only when its row is approved, inside valid_from..valid_until (dates in the row's timezone, Vietnam time
when empty) and says yes for that use. A pending, expired or revoked row, the wrong channel or territory, or a missing
row blocks the gate that needs it, with the reason. The columns are those of the review's template.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
from pathlib import Path

FIELDS = ("song_id", "arrangement_id", "output_kind", "asset_role", "asset_hash", "proof_ref", "owner", "grantor",
          "authority", "evidence_hash", "basis", "internal_preview", "karaoke_video", "display_lyrics", "adapt", "record",
          "distribute_youtube", "monetise", "train_model", "platform", "channel", "territories", "valid_from",
          "valid_until", "timezone", "attribution", "restrictions", "ai_disclosure", "content_id_reference", "status",
          "checked_by", "checked_on", "next_review")
USES = ("internal_preview", "karaoke_video", "display_lyrics", "adapt", "record", "distribute_youtube", "monetise",
        "train_model")
USE_NAMES = {"internal_preview": "xem thử nội bộ", "karaoke_video": "làm video karaoke", "display_lyrics": "hiện lời",
             "adapt": "sửa, phối lại", "record": "thu, dùng bản ghi", "distribute_youtube": "đưa lên YouTube",
             "monetise": "kiếm tiền", "train_model": "dùng để huấn luyện mô hình"}
ROLE_NAMES = {"work": "nhạc và lời", "backing": "bản đệm", "mix": "bản có giọng", "vocal_guide": "giọng mẫu",
              "background": "nền", "logo": "logo", "font": "phông"}
YES = {"yes", "y", "có", "co", "x", "1", "true", "đúng"}
APPROVED = {"approved", "đã duyệt", "da duyet", "active"}
WORLD = {"*", "world", "worldwide", "toàn cầu", "toan cau", "all"}
KARAOKE_CONTENT_ID = "ineligible_karaoke"  # YouTube: karaoke recordings cannot be Content ID references
LEDGER = "quyen.csv"
# timezones without the tz database (Windows without the tzdata package): Vietnam's and its neighbours'
OFFSETS = {"asia/ho_chi_minh": 7, "asia/saigon": 7, "asia/bangkok": 7, "asia/jakarta": 7, "utc": 0, "etc/utc": 0}


class RightsError(ValueError):
    pass


def ledger_path(folder: Path) -> Path | None:
    folder = Path(folder).resolve()
    for d in (folder, folder.parent, folder.parent.parent):
        f = d / LEDGER
        if f.is_file():
            return f
    return None


def read(path: Path) -> list[dict]:
    text = Path(path).read_text(encoding="utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    if rows and not {"song_id", "asset_role", "status"} <= set(rows[0]):
        raise RightsError(f"{path}: thiếu cột song_id, asset_role hoặc status (dùng mẫu quyen.csv)")
    return [{k: (r.get(k) or "").strip() for k in FIELDS} for r in rows]


def song_key(p: dict) -> str:
    return (p.get("song") or {}).get("song_id") or p.get("project_id") or ""


def _yes(v: str) -> bool:
    return v.strip().lower() in YES


def _tz(name: str) -> dt.tzinfo:
    name = (name or "Asia/Ho_Chi_Minh").strip()
    if name[:1] in "+-" and ":" in name:
        h, m = name[1:].split(":", 1)
        sign = -1 if name[0] == "-" else 1
        return dt.timezone(sign * dt.timedelta(hours=int(h), minutes=int(m)))
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:  # noqa: BLE001 - no tz database on this machine
        if name.lower() in OFFSETS:
            return dt.timezone(dt.timedelta(hours=OFFSETS[name.lower()]))
        raise RightsError(f"múi giờ không rõ {name!r} (ghi kiểu Asia/Ho_Chi_Minh hoặc +07:00)") from None


def _date(v: str, what: str) -> dt.date | None:
    if not v:
        return None
    try:
        return dt.date.fromisoformat(v[:10])
    except ValueError:
        raise RightsError(f"{what} {v!r}: ghi ngày kiểu 2026-12-31") from None


def _list(v: str) -> set[str]:
    return {x.strip().lower() for x in v.replace(",", ";").split(";") if x.strip()}


def row_problem(r: dict, now: dt.datetime) -> str | None:
    """Why a row does not count today, or None"""
    st = r["status"].lower()
    if st not in APPROVED:
        return {"pending": "đang chờ", "expired": "đã hết hạn", "revoked": "đã thu hồi"}.get(st, f"trạng thái {r['status']!r}")
    try:
        today = now.astimezone(_tz(r["timezone"])).date()
        a, b = _date(r["valid_from"], "valid_from"), _date(r["valid_until"], "valid_until")
    except RightsError as e:
        return str(e)
    if a and today < a:
        return f"chưa tới ngày hiệu lực {a.isoformat()}"
    if b and today > b:
        return f"hết hạn ngày {b.isoformat()}"
    return None


def _matches(r: dict, p: dict, role: str, output: str, asset_hash: str | None) -> bool:
    if r["song_id"] != song_key(p):
        return False
    arr = (p.get("song") or {}).get("arrangement_id") or ""
    if r["arrangement_id"] and r["arrangement_id"] != arr:
        return False
    if r["output_kind"] and r["output_kind"].lower() not in (output, "*"):
        return False
    if r["asset_role"].lower() != role:
        return False
    return not (r["asset_hash"] and asset_hash and r["asset_hash"].lower() != asset_hash.lower())


def need(rows: list[dict], p: dict, role: str, use: str, *, output: str = "karaoke", now: dt.datetime | None = None,
         target: dict | None = None) -> tuple[dict | None, str | None]:
    """The row that gives `use` of the asset in `role` for this song and output today (and for the target's platform,
    channel and territories when given), or (None, why not)"""
    now = now or dt.datetime.now(dt.UTC)
    sha = None
    if role not in ("work", "font") and not role.startswith("model:"):
        sha = (p.get("assets", {}).get(role) or {}).get("sha256")
    cand = [r for r in rows if _matches(r, p, role, output, sha)]
    what = f"{USE_NAMES.get(use, use)} ({ROLE_NAMES.get(role, role)})"
    if not cand:
        return None, f"chưa có dòng quyền cho {what}"
    why = []
    for r in cand:
        if not _yes(r.get(use, "")):
            why.append(f"dòng {r['proof_ref'] or r['grantor'] or '?'} không cho {USE_NAMES.get(use, use)}")
            continue
        bad = row_problem(r, now)
        if bad:
            why.append(f"dòng {r['proof_ref'] or r['grantor'] or '?'}: {bad}")
            continue
        if target:
            if target.get("platform") and r["platform"] and r["platform"].lower() != target["platform"].lower():
                why.append(f"dòng {r['proof_ref'] or '?'}: nền tảng {r['platform']}")
                continue
            if target.get("channel") and r["channel"] and r["channel"].lower() not in ("*", target["channel"].lower()):
                why.append(f"dòng {r['proof_ref'] or '?'}: kênh {r['channel']}")
                continue
            want = {t.lower() for t in target.get("territories") or []}
            have = _list(r["territories"])
            if want and not (have & WORLD) and not want <= have:
                why.append(f"dòng {r['proof_ref'] or '?'}: lãnh thổ {r['territories'] or 'chưa ghi'}, cần "
                           f"{', '.join(sorted(want)).upper()}")
                continue
        return r, None
    return None, f"{what}: " + "; ".join(why[:3])


def expiring(rows: list[dict], p: dict, *, days: int = 30, now: dt.datetime | None = None) -> list[str]:
    """Approved rows of this song that end within `days` (for a reminder: nothing is taken down or posted)"""
    now = now or dt.datetime.now(dt.UTC)
    out = []
    for r in rows:
        if r["song_id"] != song_key(p) or r["status"].lower() not in APPROVED or row_problem(r, now):
            continue
        b = _date(r["valid_until"], "valid_until")
        if b and (b - now.astimezone(_tz(r["timezone"])).date()).days <= days:
            out.append(f"{ROLE_NAMES.get(r['asset_role'], r['asset_role'])} ({r['proof_ref'] or '?'}) hết hạn {b.isoformat()}")
    return out
