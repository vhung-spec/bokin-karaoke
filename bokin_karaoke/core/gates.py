"""K7: three separate gates for an output, one function for the editor page, the command line and the batch (the same
decision everywhere). Each gate says ok or not, and every reason that blocks it.

xem_thu   "Xuất xem thử": the file can be made for an internal look. Draft checks pass; when the song has a rights
          ledger, it allows internal preview (no ledger: internal work, said so).
giao      "Đủ điều kiện giao": the product is finished. Official checks pass; a listener approved this timing (only the
          lines changed since need an ear again: core.review); no line is left "sớm", "muộn" or "chưa rõ"; the ledger
          allows making the karaoke video, showing the lyrics and using the backing.
phat_hanh "Được phép phát hành": deliverable, and the ledger allows putting it on the release platform for the target
          channel and territories today, with content_id_reference = ineligible_karaoke for a karaoke output and an AI
          disclosure decided. Machine proposals from a model whose commercial use is still under review block it until
          the ledger has an approved row for that model.

Monetising is a separate decision: shown, never a blocker here. Nothing is uploaded or published by the app.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from . import rights as R
from .review import queue, summary
from .validate import check, listening_status

GATES = {"xem_thu": "Xuất xem thử", "giao": "Đủ điều kiện giao", "phat_hanh": "Được phép phát hành"}


PROPOSED = re.compile(r"máy đề xuất \((?:M\d+ )?([a-z0-9][a-z0-9._-]*)[;)]")  # aligners.run's reason on a syllable


def models_used(p: dict) -> list[str]:
    """Aligner models whose proposals are in the project's times now: the proposal log of the project (K7), else, for a
    project whose proposals were accepted before K7, the method named in the reasons of its machine-made syllables (only
    names the registry knows). "không rõ" when neither says."""
    from ..aligners.registry import KNOWN, NO_MODEL
    seen = []
    for rec in p.get("proposals_applied") or []:
        m = rec.get("model")
        if m and m not in seen:
            seen.append(m)
    ai = [t for line in p.get("lines", []) for t in line["tokens"] if t.get("source") == "ai"]
    if not seen and ai:
        for t in ai:
            for r in t.get("review_reasons", []):
                m = PROPOSED.search(r)
                if m and (m.group(1) in KNOWN or m.group(1) in NO_MODEL) and m.group(1) not in seen:
                    seen.append(m.group(1))
        if not seen:
            seen.append("không rõ")
    return seen


def evaluate(folder: Path, p: dict, *, template: dict | None = None, now: dt.datetime | None = None,
             output: str = "karaoke") -> dict:
    from ..aligners.registry import commercial_state
    now = now or dt.datetime.now(dt.UTC)
    draft = check(p, official=False, template=template)
    official = check(p, official=True, template=template)
    listen = listening_status(p)
    q = queue(p, official)
    rv = summary(q)
    path = R.ledger_path(folder)
    rows, ledger_error = [], None
    if path is not None:
        try:
            rows = R.read(path)
        except (R.RightsError, OSError, UnicodeDecodeError) as e:
            ledger_error = str(e)
    mine = [r for r in rows if r["song_id"] == R.song_key(p)]
    target = dict(p.get("release") or {})
    target.setdefault("platform", "youtube")

    def gate() -> dict:
        return {"ok": True, "blockers": [], "notes": []}

    g = {k: gate() for k in GATES}

    def block(name: str, why: str) -> None:
        for k in list(GATES)[list(GATES).index(name):]:  # a later gate needs every earlier one
            if why not in g[k]["blockers"]:
                g[k]["blockers"].append(why)

    errs = [i for i in draft if i.level == "error"]
    if errs:
        block("xem_thu", f"{len(errs)} lỗi chặn bản nháp (đầu tiên: {errs[0].where}: {errs[0].message})")
    if ledger_error:
        block("xem_thu", f"bảng quyền đọc không được: {ledger_error}")
    elif path is None or not mine:
        g["xem_thu"]["notes"].append("chưa có dòng quyền của bài: chỉ xem thử nội bộ")
        block("giao", "chưa có hồ sơ quyền của bài (quyen.csv)")
    else:
        _, why = R.need(rows, p, "work", "internal_preview", output=output, now=now)
        if why:
            block("xem_thu", why)
    errs = [i for i in official if i.level == "error"]
    if errs:
        block("giao", f"{len(errs)} lỗi chặn bản chính thức (đầu tiên: {errs[0].where}: {errs[0].message})")
    if listen["state"] != "approved":
        block("giao", "người nghe: " + listen["text"])
    if rv["open_verdicts"]:
        bad = [x["line_id"] for x in q if x["state"] in ("early", "late", "unclear")]
        block("giao", f"{len(bad)} câu người nghe còn đánh dấu sớm, muộn hoặc chưa rõ ({', '.join(bad[:6])})")
    if mine:
        for role, use in (("work", "karaoke_video"), ("work", "display_lyrics"), ("backing", "record")):
            _, why = R.need(rows, p, role, use, output=output, now=now)
            if why:
                block("giao", why)
        for role, use in (("work", "distribute_youtube"), ("backing", "distribute_youtube")):
            if target["platform"].lower() != "youtube":
                block("phat_hanh", f"nền tảng {target['platform']}: bảng quyền mới có cột đưa lên YouTube")
                break
            if not target.get("territories"):
                block("phat_hanh", "chưa ghi lãnh thổ phát hành của bài (ví dụ VN)")
                break
            row, why = R.need(rows, p, role, use, output=output, now=now, target=target)
            if why:
                block("phat_hanh", why)
            elif role == "work" and output == "karaoke" and row["content_id_reference"].lower() != R.KARAOKE_CONTENT_ID:
                block("phat_hanh", f"content_id_reference phải là {R.KARAOKE_CONTENT_ID} (bản karaoke không làm tệp "
                                   "tham chiếu Content ID)")
            elif role == "work" and not row["ai_disclosure"]:
                block("phat_hanh", "chưa ghi quyết định khai báo AI (ai_disclosure)")
        row, why = R.need(rows, p, "work", "monetise", output=output, now=now, target=target)
        g["phat_hanh"]["notes"].append("kiếm tiền: " + ("có quyền" if row else f"chưa ({why})") + " (quyết định riêng)")
        soon = R.expiring(rows, p, now=now)
        if soon:
            g["phat_hanh"]["notes"].append("sắp hết hạn: " + "; ".join(soon[:4]))
    for m in models_used(p):
        state, why = commercial_state(m)
        if state == "ok":
            continue
        row, _ = R.need(rows, p, f"model:{m}", "karaoke_video", output=output, now=now) if mine else (None, None)
        if row is None:
            block("phat_hanh", f"có mốc do mô hình {m} đề xuất ({state}: {why}): cần người phụ trách xác nhận trong "
                               f"bảng quyền (asset_role model:{m})")
    for v in g.values():
        v["ok"] = not v["blockers"]
    return {"gates": g, "names": GATES, "listening": listen, "review": rv, "ledger": str(path) if path else None,
            "song_id": R.song_key(p), "target": target, "models": models_used(p),
            "at": now.astimezone(dt.UTC).isoformat(timespec="seconds")}


def short(ev: dict) -> str:
    return " · ".join(f"{ev['names'][k]}: {'đạt' if v['ok'] else 'chưa'}" for k, v in ev["gates"].items())
