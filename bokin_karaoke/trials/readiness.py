"""K8: is the trial set ready to start on the trial machine, and is each song ready to be measured? Read only.

One answer per recording (mã lần hát) and for the whole set, built on the list check (setlist.check), the rights ledger
(core.rights) and, once imported, the working projects. Every item says who can tell (the machine, or a person who has to
confirm it) and what to do when it is not met.

Two moments:
  the list (danh-sach.csv)        before the import: may the trial start on this machine with these songs?
  the working folder (bo-thu.json) before `bo-thu do`: are the gold marks tapped, independent, the files unchanged, the
                                   time plan followed, the configuration locked for the holdout?

What the machine checks: files there and readable, one song in one group, 3 pilot songs and at least 5 held out, an
approved internal-preview row in quyen.csv for every song, a person named to tap the gold who is not the one correcting
the machine, the time plan (each held-out song done one way, both ways present), FFmpeg and free disk on this machine;
after the import: the projects' files by hash, the gold tapped and locked by hand and not copied from Suno's times, the
control songs given no machine proposal, the lock.
What a person confirms (xac-nhan.csv, which the app only reads): the lyrics are what is sung, the backing and the voiced
mix are of one arrangement, the gold tapper has not seen the machine's times, the rights rows match the papers, this is
the trial machine, one kind of headphones for the whole set, everyone knows the time plan, the real songs stay on the
machine. A confirmation is tied to the files it was given for (ma_bam): when they change, it has to be given again.

Nothing is written, nothing is played, no project is opened through the editor's store.
"""

from __future__ import annotations

import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import shutil
import unicodedata
from pathlib import Path

from .. import __version__
from ..core import model
from ..core import rights as R
from ..core.text import bare
from . import setlist as S

CONFIRM_FILE = "xac-nhan.csv"
CONFIRM_FIELDS = ("ma", "muc", "noi_dung", "ma_bam", "ket_qua", "nguoi", "ngay", "ghi_chu")
YES = {"co", "có", "yes", "x", "dat", "đạt"}
NO = {"khong", "không", "no"}
# a person's confirmations, per recording and for the whole set
HUMAN_SONG = {
    "loi_khop": "Lời duyệt đúng lời hát của lần hát này (nghe hết bài: không thiếu câu, không đổi chữ)",
    "dem_cung_ban": "Nhạc đệm và bản có giọng xuất từ cùng một bản phối, cùng điểm đầu (nghe đầu, giữa, cuối bài)",
    "chuan_doc_lap": "Người gõ mốc chuẩn chưa nghe, chưa xem mốc máy, đề xuất máy hay bản sửa của bài này",
}
HUMAN_SET = {
    "quyen_giay_to": "Người phụ trách quyền đã đối chiếu từng dòng quyen.csv của đợt với giấy tờ (proof_ref)",
    "may_do": "Lệnh này chạy trên đúng máy sẽ đo; trong lúc đo máy không chạy việc nặng khác",
    "tai_nghe": "Cả đợt dùng một loại tai nghe hay loa; đã bấm Đo trễ trên máy đo",
    "phan_cong": "Người sửa biết bài nào làm cách nào (cột time_arm), làm theo thứ tự (cột order), mỗi bài một lần",
    "du_lieu": "Bài thật chỉ nằm trên máy đo: không gửi lên mạng, không đưa vào kho mã",
}
STATES = {"dat": "đạt", "loi": "phải sửa", "cho": "chờ người xác nhận", "khong": "người xác nhận: không",
          "canh_bao": "cảnh báo"}
BLOCKING = {"loi", "cho", "khong"}
GOLD_COVER = 0.8     # below this share of syllables locked in the gold: said (the rest should be what is not heard clearly)
COPIED_MS = 1        # a locked gold start this close to Suno's start counts as the same mark
COPIED_SHARE = 0.2   # this share of locked starts the same as Suno's: the gold was not tapped by ear
COPIED_MIN = 5
EXPIRY_DAYS = 14     # a rights row ending this soon: said, so the trial ends before it
DISK_FREE_MIN = 2 * 1024 ** 3

# what to do, by the list check's note codes ({col}: the column, {name}: what the file is)
FIX = {
    "id": "sửa mã ở cột {col}: mã ngắn gồm chữ không dấu, số, dấu . _ - (ví dụ R01, S01)",
    "split": "ghi pilot (bài thử) hoặc holdout (bài giữ riêng) ở cột split",
    "voice": "ghi nam, nu, song-ca hoặc khac ở cột voice",
    "time_arm": "ghi M1 (đối chứng) hoặc moi (cách mới) ở cột time_arm",
    "file_empty": "ghi đường dẫn tệp {name} ở cột {col}",
    "file_missing": "chép tệp vào đúng chỗ hoặc sửa đường dẫn ở cột {col} (tương đối so với thư mục chứa danh sách)",
    "url": "tải tệp về máy đo, ghi đường dẫn trên máy ở cột {col}; xóa địa chỉ mạng khỏi danh sách",
    "audio_bad": "xuất lại {name} dạng WAV từ bản gốc, rồi kiểm lại",
    "lyrics_bad": "lưu lời dạng .txt UTF-8, mỗi câu một dòng",
    "respelled": "cột lyrics là lời hiện trên video; lời đổi chữ đã đưa Suno ghi ở cột sung_lyrics",
    "suno_kind": "chọn đúng tệp mốc từng chữ của Suno (.json) ở cột suno_words",
    "sung_unused": "thêm tệp mốc Suno ở cột suno_words, hoặc để trống cột sung_lyrics",
    "length": "xuất lại nhạc đệm và bản có giọng từ cùng dự án phối, cùng điểm đầu",
    "backing_is_mix": "cột backing là nhạc đệm không giọng; bản có giọng ghi ở cột mix",
    "no_voice": "thêm bản có giọng cùng gốc thời gian ở cột mix (để nghe kiểm và đo đuôi)",
    "no_suno": "thêm tệp mốc Suno ở cột suno_words; không có thì bài này không so được với M1",
    "gold_unreadable": "kiểm tệp ở cột gold (tệp chốt mốc chuẩn hoặc thư mục dự án), hoặc để trống để gõ sau khi nhập",
    "gold_lyrics": "mốc chuẩn phải gõ trên đúng lời duyệt: gõ lại, hoặc để trống cột gold",
    "gold_machine": "để trống cột gold: người gõ lại từ đầu trong dự án <mã>-chuan sau khi nhập",
    "gold_imported": "người gõ xác nhận mốc trong tệp là mốc gõ tay; không chắc thì để trống cột gold",
    "gold_frozen": "chỉ dùng khi mốc chuẩn được gõ từ đầu, không sửa từ mốc máy; không chắc thì để trống cột gold",
    "gold_by_operator": "giao mốc chuẩn cho một người khác người sửa mốc máy (cột gold_by khác cột operator)",
    "duplicate_id": "mỗi lần hát một mã recording_id riêng",
    "both_groups": "đưa mọi lần hát của bài này về cùng một nhóm (cột split), rồi kiểm lại số bài mỗi nhóm",
    "same_file_ids": "cùng bài thì dùng cùng song_id; khác bài thì kiểm lại tệp",
    "same_take": "mỗi lần hát một dòng, một bản có giọng riêng",
    "id_lyrics_differ": "kiểm song_id: các lần hát của một bài phải cùng lời",
    "same_lyrics_ids": "cùng bài thì dùng cùng song_id",
    "like_lyrics": "nghe hai bài: cùng bài thì đưa về một nhóm",
    "same_title": "kiểm có phải cùng bài: cùng bài thì đưa về một nhóm",
    "excluded": "bỏ lần hát này khỏi đợt, thay bằng bài chưa qua mốc máy và chưa duyệt",
    "pilot_count": f"nhóm bài thử cần đúng {S.PILOT_N} bài: thêm bài, hoặc chuyển bài giữa hai nhóm ở cột split (mọi lần "
                   "hát của một bài ở cùng nhóm)",
    "holdout_count": f"nhóm giữ riêng cần ít nhất {S.HOLDOUT_MIN} bài: thêm bài chưa dùng ở đâu (cột split holdout)",
    "holdout_voice": "thêm bài giọng còn thiếu vào nhóm giữ riêng nếu có; không có thì ghi vào báo cáo",
    "column": "bỏ cột lạ hoặc sửa tên cột theo mẫu (lệnh bo-thu mau)",
    "ledger_bad": "mở quyen.csv, sửa theo mẫu, lưu lại dạng CSV UTF-8",
}
# list-check warnings that stop the trial: the plan is exactly 3 pilot songs (an extra one belongs to the held-out set)
STOPS = {"pilot_count"}
RIGHTS_FIX = ("thêm vào quyen.csv một dòng cho bài: song_id = {sid}, asset_role = work, internal_preview = yes, "
              "status = approved, proof_ref (mã giấy tờ), checked_by, valid_until (sau ngày đo xong)")


class ReadyError(ValueError):
    pass


def _item(items: list, ma: str, split: str, muc: str, who: str, state: str, text: str, fix: str = "") -> None:
    items.append({"ma": ma, "nhom": split, "muc": muc, "ai": who, "trang_thai": state, "noi_dung": text,
                  "cach_xu_ly": fix if state != "dat" else ""})


# --- a person's confirmations -------------------------------------------------------------------------------------------

def row_key(x: dict) -> str:
    """What a confirmation about one recording was given for: its files (by hash), group and people"""
    files = {k: v.get("sha256") for k, v in sorted((x.get("files") or {}).items())}
    blob = json.dumps({"rid": x["recording_id"], "split": x["split"], "files": files, "gold_by": bare(x.get("gold_by") or ""),
                       "operator": bare(x.get("operator") or "")}, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def set_keys(res: dict) -> dict[str, str]:
    """What a confirmation about the whole set was given for (empty: nothing it depends on can be hashed)"""
    plan = [(x["recording_id"], x["split"], bare(x.get("operator") or ""), x.get("time_arm") or "", x.get("order") or "")
            for x in res["rows"]]
    keys = {k: "" for k in HUMAN_SET}
    keys["phan_cong"] = hashlib.sha256(json.dumps(plan).encode("utf-8")).hexdigest()[:12]
    if res.get("ledger") and Path(res["ledger"]).is_file():
        keys["quyen_giay_to"] = hashlib.sha256(Path(res["ledger"]).read_bytes()).hexdigest()[:12]
    return keys


def confirm_template(res: dict) -> str:
    """xac-nhan.csv with one line per thing a person has to confirm, the hash it is for, and the answer left empty"""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(CONFIRM_FIELDS), lineterminator="\n")
    w.writeheader()
    for x in res["rows"]:
        for muc, text in HUMAN_SONG.items():
            w.writerow({"ma": x["recording_id"], "muc": muc, "noi_dung": text, "ma_bam": row_key(x)})
    keys = set_keys(res)
    for muc, text in HUMAN_SET.items():
        w.writerow({"ma": "*", "muc": muc, "noi_dung": text, "ma_bam": keys[muc]})
    return "\ufeff" + buf.getvalue()


def read_confirmations(path: Path | None) -> tuple[dict[tuple[str, str], dict], list[str]]:
    """{(ma, muc): row} and notes on the file (unknown items, an answer without a name)"""
    if path is None or not Path(path).is_file():
        return {}, []
    try:
        text = Path(path).read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ReadyError(f"{Path(path).name} không phải UTF-8: lưu lại dạng CSV UTF-8") from None
    head = text.split("\n", 1)[0]
    reader = csv.DictReader(io.StringIO(text), delimiter=";" if head.count(";") > head.count(",") else ",")
    if not {"ma", "muc", "ket_qua"} <= {h.strip() for h in reader.fieldnames or []}:
        raise ReadyError(f"{Path(path).name}: thiếu cột ma, muc hoặc ket_qua (dùng mẫu: lệnh bo-thu xac-nhan)")
    out, notes = {}, []
    for r in reader:
        r = {(k or "").strip(): unicodedata.normalize("NFC", (v or "").strip()) for k, v in r.items()}
        if not r.get("ma") and not r.get("muc"):
            continue
        if r["muc"] not in HUMAN_SONG and r["muc"] not in HUMAN_SET:
            notes.append(f"dòng {reader.line_num}: mục lạ {r['muc']!r}, bỏ qua")
            continue
        out[(r["ma"], r["muc"])] = r | {"_line": reader.line_num}
    return out, notes


def _confirmed(conf: dict, ma: str, muc: str, key: str) -> tuple[str, str]:
    """(state, text) of one confirmation"""
    r = conf.get((ma, muc))
    if r is None:
        return "cho", "chưa có dòng xác nhận"
    ans = r.get("ket_qua", "").lower()
    if not ans:
        return "cho", "chưa trả lời"
    if not r.get("nguoi"):
        return "cho", f"dòng {r['_line']}: ghi tên người xác nhận (cột nguoi)"
    if key and r.get("ma_bam") and r["ma_bam"] != key:
        return "cho", f"xác nhận của {r['nguoi']} cho tệp hay bảng cũ (đã đổi sau khi xác nhận): xác nhận lại"
    if ans in YES:
        return "dat", f"{r['nguoi']} xác nhận" + (f" ngày {r['ngay']}" if r.get("ngay") else "")
    if ans in NO:
        return "khong", f"{r['nguoi']} trả lời không" + (f": {r['ghi_chu']}" if r.get("ghi_chu") else "")
    return "cho", f"dòng {r['_line']}: ket_qua {r['ket_qua']!r} (ghi co hoặc khong)"


# --- the machine this runs on -------------------------------------------------------------------------------------------

def machine(folder: Path, need_bytes: int) -> list[dict]:
    """FFmpeg as the app needs it, and free disk where the work will be made"""
    from ..media.probe import ffmpeg_info
    items: list[dict] = []
    try:
        ff = ffmpeg_info()
        missing = [k for k in ("ass_filter", "libx264", "aac") if not ff.get(k)]
        if missing:
            _item(items, "*", "", "ffmpeg", "may", "loi", f"FFmpeg thiếu {', '.join(missing)} ({ff.get('version')})",
                  "cài bản FFmpeg đầy đủ theo docs/ban-giao.md, rồi chạy kiem-may")
        else:
            _item(items, "*", "", "ffmpeg", "may", "dat", f"FFmpeg có libass, libx264, aac ({ff.get('version')})")
    except Exception as e:  # noqa: BLE001 - FFmpeg missing or broken: say it
        _item(items, "*", "", "ffmpeg", "may", "loi", f"không chạy được FFmpeg: {e}",
              "cài FFmpeg theo docs/ban-giao.md, rồi chạy kiem-may")
    d = Path(folder)
    while not d.exists() and d != d.parent:
        d = d.parent
    free = shutil.disk_usage(d).free
    want = need_bytes + DISK_FREE_MIN
    gb = 1024 ** 3
    if free < want:
        _item(items, "*", "", "o_dia", "may", "loi", f"ổ đĩa còn {free / gb:.1f} GB, cần khoảng {want / gb:.1f} GB",
              "dọn ổ đĩa hoặc chọn thư mục làm việc ở ổ khác")
    else:
        _item(items, "*", "", "o_dia", "may", "dat", f"ổ đĩa còn {free / gb:.1f} GB (cần khoảng {want / gb:.1f} GB)")
    return items


# --- the list -----------------------------------------------------------------------------------------------------------

def _rights_item(items: list, x: dict, ledger_rows: list[dict] | None, ledger_name: str, now: dt.datetime) -> None:
    rid, split, sid = x["recording_id"], x["split"], x["song_id"]
    if ledger_rows is None:
        _item(items, rid, split, "quyen", "may", "loi", "chưa có quyen.csv: không biết bài được dùng thử nội bộ",
              RIGHTS_FIX.format(sid=sid) + "; đặt quyen.csv cạnh danh sách")
        return
    p = {"project_id": sid, "song": {"song_id": sid, "arrangement_id": x.get("arrangement_id") or None},
         "assets": {"backing": {"sha256": (x["files"].get("backing") or {}).get("sha256")}}}
    if not any(r["song_id"] == sid for r in ledger_rows):
        _item(items, rid, split, "quyen", "may", "loi", f"{ledger_name} chưa có dòng nào của bài {sid}",
              RIGHTS_FIX.format(sid=sid))
        return
    row, why = R.need(ledger_rows, p, "work", "internal_preview", now=now)
    if row is None:
        _item(items, rid, split, "quyen", "may", "loi", f"{ledger_name} không cho xem thử nội bộ: {why}",
              "bỏ bài khỏi đợt, hoặc người phụ trách quyền sửa dòng (status approved, internal_preview yes, còn hạn "
              "tới ngày đo xong)")
        return
    _item(items, rid, split, "quyen", "may", "dat",
          f"được xem thử nội bộ theo dòng {row['proof_ref'] or row['grantor'] or '?'} (đủ cho đợt đo; giao, phát hành xét "
          "riêng ở cổng)")
    if not row.get("checked_by"):
        _item(items, rid, split, "quyen_nguoi_kiem", "may", "canh_bao", "dòng quyền chưa ghi người kiểm",
              "người phụ trách quyền ghi tên ở cột checked_by và ngày ở checked_on")
    soon = R.expiring(ledger_rows, p, days=EXPIRY_DAYS, now=now)
    if soon:
        _item(items, rid, split, "quyen_han", "may", "canh_bao", "quyền sắp hết hạn: " + "; ".join(soon),
              "đo xong trước ngày đó, hoặc gia hạn trong quyen.csv")


def _gold_items(items: list, x: dict, notes: list[dict]) -> None:
    rid, split = x["recording_id"], x["split"]
    if any(n["code"].startswith("gold_") and n["level"] == "error" for n in notes):
        return  # said by the notes
    if any(n["code"] == "gold_by_operator" for n in notes):
        _item(items, rid, split, "moc_chuan", "may", "loi",
              f"người gõ mốc chuẩn ({x['gold_by']}) cũng là người sửa mốc máy: chuẩn không độc lập", FIX["gold_by_operator"])
        return
    if x.get("gold"):
        g = x["gold"]
        _item(items, rid, split, "moc_chuan", "may", "dat",
              f"có mốc chuẩn sẵn: {g['tokens']} tiếng ({g['unclear']} chưa rõ), người gõ {g.get('by') or x['gold_by'] or '?'}")
    elif not x.get("gold_by"):
        _item(items, rid, split, "moc_chuan", "may", "loi", "chưa có mốc chuẩn, chưa ghi người sẽ gõ (cột gold_by)",
              "ghi mã người sẽ gõ mốc chuẩn bằng tai ở cột gold_by (người này khác người sửa mốc máy)")
    else:
        _item(items, rid, split, "moc_chuan", "may", "dat",
              f"kế hoạch: {x['gold_by']} gõ bằng tai trong {rid}-chuan sau khi nhập (dự án không có mốc máy)")


def _plan_items(items: list, rows: list[dict]) -> None:
    """The time plan: each held-out song done one way by one person, both ways present, each person doing both"""
    for x in rows:
        rid, split = x["recording_id"], x["split"]
        if not x.get("operator"):
            _item(items, rid, split, "nguoi_sua", "may", "loi", "chưa ghi người sửa mốc máy (cột operator)",
                  "ghi mã người sửa mốc máy ở cột operator")
        if split != "holdout":
            continue
        if not x.get("time_arm"):
            _item(items, rid, split, "cach_lam", "may", "loi", "chưa ghi cách làm khi đo thời gian (cột time_arm)",
                  "ghi M1 (đối chứng: sửa từ mốc Suno, không nhận đề xuất) hoặc moi (cách mới); chia đều hai cách, mỗi "
                  "người sửa làm cả hai cách")
        elif x["time_arm"] in S.ARMS:
            _item(items, rid, split, "cach_lam", "may", "dat", f"{x['time_arm']}: {S.ARMS[x['time_arm']]}")
        if not x.get("order"):
            _item(items, rid, split, "thu_tu", "may", "canh_bao", "chưa ghi thứ tự giao bài (cột order)",
                  "ghi thứ tự người sửa làm các bài (1, 2, 3...), xen kẽ hai cách")
    held = [x for x in rows if x["split"] == "holdout"]
    arms = {a: [x for x in held if x.get("time_arm") == a] for a in S.ARMS}
    if held and all(x.get("time_arm") for x in held):
        if not all(arms.values()):
            none = [a for a, xs in arms.items() if not xs]
            _item(items, "*", "holdout", "ke_hoach_thoi_gian", "may", "loi",
                  f"nhóm giữ riêng không có bài làm cách {', '.join(none)}: không so được thời gian",
                  "chia các bài giữ riêng cho cả hai cách M1 và moi (cột time_arm)")
        else:
            _item(items, "*", "holdout", "ke_hoach_thoi_gian", "may", "dat",
                  f"đối chứng M1: {len(arms['M1'])} bài, cách mới: {len(arms['moi'])} bài")
        by_op: dict[str, set] = {}
        orders: dict[str, list] = {}
        names: dict[str, str] = {}
        for x in held:
            op = bare(x.get("operator") or "")
            if op:
                names.setdefault(op, x["operator"])
                by_op.setdefault(op, set()).add(x["time_arm"])
                if x.get("order"):
                    orders.setdefault(op, []).append(x["order"])
        one_way = sorted(names[op] for op, a in by_op.items() if len(a) < 2)
        if one_way and all(arms.values()):
            _item(items, "*", "holdout", "nguoi_hai_cach", "may", "canh_bao",
                  f"người sửa chỉ làm một cách: {', '.join(one_way)} (thời gian lẫn tay nghề từng người với cách làm)",
                  "mỗi người sửa làm cả bài M1 và bài moi, xen kẽ thứ tự")
        twice = sorted(names[op] for op, o in orders.items() if len(o) != len(set(o)))
        if twice:
            _item(items, "*", "holdout", "thu_tu", "may", "canh_bao", f"thứ tự trùng ở người sửa {', '.join(twice)}",
                  "mỗi bài của một người một số thứ tự riêng")


def check_list(manifest: Path, *, ledger: Path | None = None, exclude=(), confirm: Path | None = None,
               now: dt.datetime | None = None, check_machine: bool = True, work: Path | None = None) -> dict:
    """The items of every recording and of the set, before the import. Reads only."""
    now = now or dt.datetime.now(dt.UTC)
    manifest = Path(manifest)
    res = S.check(manifest, ledger=ledger, exclude=exclude, now=now)
    items: list[dict] = []
    ledger_path = Path(res["ledger"]) if res.get("ledger") else None
    ledger_rows = None
    if ledger_path is not None:
        try:
            ledger_rows = R.read(ledger_path)
        except (R.RightsError, OSError, UnicodeDecodeError):
            ledger_rows = []  # said by the set's notes
    for x in res["rows"]:
        rid, split = x["recording_id"], x["split"]
        notes = x.get("notes") or []
        for n in notes:
            if n["code"] in ("rights_denied", "gold_by_operator"):
                continue  # the rights and gold items below say these
            fix = FIX.get(n["code"], "").format(col=n.get("col") or "", name=S.FILES.get(n.get("col") or "", "tệp"))
            _item(items, rid, split, n["code"], "may", "loi" if n["level"] == "error" else "canh_bao", n["text"], fix)
        _rights_item(items, x, ledger_rows, ledger_path.name if ledger_path else R.LEDGER, now)
        _gold_items(items, x, notes)
    _plan_items(items, res["rows"])
    for n in res["notes"]:
        fix = FIX.get(n["code"], "")
        state = "loi" if n["level"] == "error" or n["code"] in STOPS else "canh_bao"
        for rid in n["rids"] or ["*"]:
            x = next((r for r in res["rows"] if r["recording_id"] == rid), None)
            _item(items, rid, x["split"] if x else "", n["code"], "may", state, n["text"], fix)
    c = res["counts"]
    if not any(n["code"] in ("pilot_count", "holdout_count") for n in res["notes"]):
        _item(items, "*", "", "nhom", "may", "dat", f"{c['pilot']['songs']} bài thử, {c['holdout']['songs']} bài giữ riêng")
    if ledger_path is None:
        _item(items, "*", "", "bang_quyen", "may", "loi", "không thấy quyen.csv (cạnh danh sách, thư mục cha hoặc ông)",
              "đặt quyen.csv theo mẫu cạnh danh-sach.csv, hoặc chỉ rõ bằng --quyen")
    elif ledger_rows:
        _item(items, "*", "", "bang_quyen", "may", "dat", f"{ledger_path.name}: {len(ledger_rows)} dòng")
    conf_path = Path(confirm) if confirm else _find_confirm(manifest.parent, work)
    conf, conf_notes = read_confirmations(conf_path)
    for t in conf_notes:
        _item(items, "*", "", "xac_nhan_tep", "may", "canh_bao", t, "sửa mục theo mẫu (lệnh bo-thu xac-nhan)")
    for x in res["rows"]:
        key = row_key(x)
        for muc, text in HUMAN_SONG.items():
            state, why = _confirmed(conf, x["recording_id"], muc, key)
            _item(items, x["recording_id"], x["split"], muc, "nguoi", state, f"{text}: {why}",
                  "người được giao nghe, kiểm rồi ghi co hoặc khong, tên, ngày vào xac-nhan.csv")
    keys = set_keys(res)
    for muc, text in HUMAN_SET.items():
        state, why = _confirmed(conf, "*", muc, keys[muc])
        _item(items, "*", "", muc, "nguoi", state, f"{text}: {why}",
              "người phụ trách ghi co hoặc khong, tên, ngày vào xac-nhan.csv")
    if check_machine:
        size = sum(f.get("bytes") or Path(f["path"]).stat().st_size for x in res["rows"] for f in x["files"].values()
                   if f.get("path") and Path(f["path"]).is_file())
        items += machine(work or manifest.parent, 3 * size)
    return {"res": res, "items": items, "confirm": str(conf_path) if conf_path else None}


def _find_confirm(*folders) -> Path | None:
    for d in folders:
        if d and (Path(d) / CONFIRM_FILE).is_file():
            return Path(d) / CONFIRM_FILE
    return None


# --- the working folder -------------------------------------------------------------------------------------------------

def _load(folder: Path) -> dict | None:
    f = Path(folder) / "project.json"
    if not f.is_file():
        return None
    try:
        return model.load(f)
    except (OSError, ValueError, model.ProjectError):
        return None


def _imported(folder: Path) -> dict | None:
    f = Path(folder) / "history" / "import.json.gz"
    if not f.is_file():
        return None
    try:
        with gzip.open(f, "rt", encoding="utf-8") as g:
            return json.loads(g.read())
    except (OSError, ValueError):
        return None


def _files_items(items: list, rid: str, split: str, name: str, p: dict, folder: Path) -> None:
    from ..importers.assets import AssetError, verify
    bad = []
    for role in sorted(p.get("assets") or {}):
        try:
            verify(p, role, folder)
        except (AssetError, OSError) as e:
            bad.append(str(e))
    if bad:
        _item(items, rid, split, "tep_du_an", "may", "loi", f"{name}: " + "; ".join(bad[:3]),
              "đặt lại tệp gốc đúng chỗ, đúng nội dung lúc nhập (không sửa tệp nguồn trong lúc đo)")


def _gold_project(items: list, x: dict, work: Path, m1: dict | None) -> None:
    from .accuracy import _machine_made
    rid, split = x["recording_id"], x["split"]
    folder = Path(work) / x["chuan"]
    g = _load(folder)
    if g is None:
        _item(items, rid, split, "moc_chuan_go", "may", "loi", f"không đọc được dự án {x['chuan']}",
              "không xóa, không đổi tên thư mục dự án trong thư mục làm việc")
        return
    why = _machine_made(g)
    if why:
        _item(items, rid, split, "moc_chuan_go", "may", "loi", why + ": không phải chuẩn độc lập",
              "nhập lại đợt vào thư mục mới và gõ lại mốc chuẩn từ đầu (không nhập mốc, không nhận đề xuất ở dự án chuẩn)")
        return
    _files_items(items, rid, split, x["chuan"], g, folder)
    toks = [t for _, t in model.all_tokens(g)]
    locked = [t for t in toks if t.get("locked") and t.get("start_ms") is not None]
    tapped = [t for t in toks if t.get("start_ms") is not None]
    if not locked:
        _item(items, rid, split, "moc_chuan_go", "may", "loi",
              f"{x['chuan']}: " + (f"{len(tapped)} tiếng đã gõ nhưng chưa khóa tiếng nào" if tapped else "chưa gõ tiếng nào"),
              f"{x.get('gold_by') or 'người gõ'} mở {x['chuan']} trên màn biên tập, gõ từng tiếng bằng tai, khóa tiếng chắc chắn")
        return
    m1_start = {t["id"]: t.get("start_ms") for _, t in model.all_tokens(m1)} if m1 else {}
    same = [t for t in locked if m1_start.get(t["id"]) is not None and abs(t["start_ms"] - m1_start[t["id"]]) <= COPIED_MS]
    if len(same) >= COPIED_MIN and len(same) >= COPIED_SHARE * len(locked):
        _item(items, rid, split, "moc_chuan_go", "may", "loi",
              f"{x['chuan']}: {len(same)}/{len(locked)} tiếng khóa trùng mốc Suno tới {COPIED_MS} ms: có vẻ chép từ mốc máy",
              "gõ lại mốc chuẩn bằng tai trong một dự án chuẩn mới; người gõ không mở dự án -may của bài")
        return
    share = len(locked) / len(toks) if toks else 0
    _item(items, rid, split, "moc_chuan_go", "may", "dat" if share >= GOLD_COVER else "canh_bao",
          f"{x['chuan']}: {len(locked)}/{len(toks)} tiếng đã khóa ({share:.0%}), {len(tapped) - len(locked)} gõ chưa khóa",
          "gõ tiếp; tiếng không nghe rõ thì để trống hoặc không khóa (không tính vào sai số)")


def check_work(work: Path, *, ledger: Path | None = None, exclude=(), confirm: Path | None = None,
               now: dt.datetime | None = None, check_machine: bool = True) -> dict:
    """The list's items again (from the list the set was imported from), then the projects. Reads only."""
    from ..core.timelog import method_of
    from ..core.validate import listening_status
    work = Path(work)
    s = S.load_set(work)
    items: list[dict] = []
    manifest = Path(s["source_folder"]) / s["manifest"]["file"]
    if not manifest.is_file():
        raise ReadyError(f"không thấy danh sách gốc {manifest}: đặt lại đúng chỗ lúc nhập để kiểm tệp nguồn")
    out = check_list(manifest, ledger=ledger, exclude=exclude, confirm=confirm, now=now, check_machine=check_machine,
                     work=work)
    items = out["items"]
    if hashlib.sha256(manifest.read_bytes()).hexdigest() != s["manifest"]["sha256"]:
        _item(items, "*", "", "danh_sach_doi", "may", "canh_bao", "danh sách đã sửa sau khi nhập: dự án làm theo bản lúc nhập",
              "sửa danh sách thì nhập lại vào thư mục mới; chỉ sửa cột ghi chú thì không sao")
    cfg = S.config_state(work)
    listed = {x["recording_id"] for x in out["res"]["rows"]}
    for x in s["rows"]:
        rid, split = x["recording_id"], x["split"]
        if rid not in listed:
            _item(items, rid, split, "danh_sach_doi", "may", "loi", "lần hát có lúc nhập mà danh sách hiện không có",
                  "đặt lại dòng đó vào danh sách, hoặc nhập lại đợt vào thư mục mới")
        folder = work / x["may"]
        p = _load(folder)
        if p is None:
            _item(items, rid, split, "du_an_may", "may", "loi", f"không đọc được dự án {x['may']}",
                  "không xóa, không đổi tên thư mục dự án trong thư mục làm việc")
            continue
        _files_items(items, rid, split, x["may"], p, folder)
        m1 = _imported(folder)
        if m1 is None:
            _item(items, rid, split, "m1", "may", "canh_bao", f"{x['may']}: không có bản mốc lúc nhập (M1): không đo được M1",
                  "nhập lại với tệp mốc Suno (cột suno_words)")
        for role, rec in (p.get("sync") or {}).items():
            if (rec.get("check") or {}).get("ok") is False:
                _item(items, rid, split, "khop_thoi_gian", "may", "canh_bao",
                      f"{x['may']}: máy chưa khớp được {role} với nhạc đệm", "nghe kiểm đầu, giữa, cuối bài (mục dem_cung_ban)")
        if x.get("chuan"):
            _gold_project(items, x, work, m1)
        elif x.get("gold"):
            from .accuracy import gold_marks
            _, info = gold_marks(work, x)
            if info.get("error"):
                _item(items, rid, split, "moc_chuan_go", "may", "loi", info["error"],
                      "đặt lại tệp mốc chuẩn đúng như lúc nhập")
            else:
                _item(items, rid, split, "moc_chuan_go", "may", "dat", f"mốc chuẩn có sẵn: {info.get('source')}")
        method = method_of(p)
        arm = x.get("time_arm") or ""
        if arm == "M1" and method != "M1":
            _item(items, rid, split, "cach_lam_thuc", "may", "loi",
                  f"bài đối chứng M1 đã nhận đề xuất máy ({method}): thời gian không còn là đối chứng",
                  "ghi vào báo cáo, không tính bài này vào so sánh thời gian; bài đối chứng không nhận đề xuất")
        elif arm == "moi" and method == "M1" and listening_status(p).get("state") == "approved":
            _item(items, rid, split, "cach_lam_thuc", "may", "canh_bao",
                  "bài cách mới đã nghe duyệt mà chưa nhận đề xuất máy nào",
                  "ghi vào báo cáo: bài này làm như đối chứng")
        if split == "holdout" and not cfg["same"]:
            _item(items, rid, split, "cau_hinh", "may", "loi", cfg["text"],
                  "đo 3 bài thử, chọn cách, rồi chạy bo-thu khoa; cấu hình đổi sau khi khóa thì làm đợt mới")
    _item(items, "*", "", "cau_hinh", "may", "dat" if cfg["same"] else "canh_bao",
          cfg["text"] if not cfg["same"] else "cấu hình đã khóa, chưa đổi từ lúc khóa",
          "" if cfg["same"] else "khóa sau khi đo 3 bài thử (bo-thu khoa)")
    return out | {"set": s, "config": cfg}


# --- one answer ---------------------------------------------------------------------------------------------------------

def ready(source: Path, *, ledger: Path | None = None, exclude=(), confirm: Path | None = None,
          now: dt.datetime | None = None, check_machine: bool = True) -> dict:
    """The answer for a list (before the import) or a working folder (before measuring)"""
    now = now or dt.datetime.now(dt.UTC)
    source = Path(source)
    if confirm is not None and not Path(confirm).is_file():
        raise ReadyError(f"không thấy tệp xác nhận {confirm} (tạo bằng lệnh bo-thu xac-nhan, hoặc bỏ --xac-nhan)")
    if source.is_dir():
        if not (source / S.SET_FILE).is_file():
            raise ReadyError(f"{source} không phải thư mục đợt đo (thiếu {S.SET_FILE}) hay tệp danh sách")
        stage = "truoc-khi-do"
        out = check_work(source, ledger=ledger, exclude=exclude, confirm=confirm, now=now, check_machine=check_machine)
    else:
        stage = "truoc-khi-nhap"
        out = check_list(source, ledger=ledger, exclude=exclude, confirm=confirm, now=now, check_machine=check_machine)
    items = sorted(out["items"], key=lambda i: (i["ma"] == "*", i["ma"], i["ai"] != "may", i["trang_thai"] == "dat"))
    rows = out["res"]["rows"]
    per: dict[str, dict] = {}
    for x in rows:
        mine = [i for i in items if i["ma"] == x["recording_id"]]
        per[x["recording_id"]] = {
            "split": x["split"], "ready": not any(i["trang_thai"] in BLOCKING for i in mine),
            "machine": sum(i["trang_thai"] == "loi" for i in mine),
            "person": sum(i["trang_thai"] in ("cho", "khong") for i in mine),
            "warnings": sum(i["trang_thai"] == "canh_bao" for i in mine)}
    whole = [i for i in items if i["ma"] == "*"]
    groups = {s: {"ready": sum(v["ready"] for v in per.values() if v["split"] == s),
                  "of": sum(v["split"] == s for v in per.values())} for s in S.SPLITS}
    machine_bad = sum(i["trang_thai"] == "loi" for i in items)
    said_no = sum(i["trang_thai"] == "khong" for i in items)
    waiting = sum(i["trang_thai"] == "cho" for i in items)
    ok = all(v["ready"] for v in per.values()) and not any(i["trang_thai"] in BLOCKING for i in whole) and bool(rows)
    if ok:
        verdict = ("ĐỦ ĐIỀU KIỆN BẮT ĐẦU THỬ TRÊN MÁY NÀY" if stage == "truoc-khi-nhap" else "ĐỦ ĐIỀU KIỆN ĐO (bo-thu do)")
    elif not machine_bad and not said_no:
        verdict = f"MÁY KIỂM ĐẠT, CHỜ NGƯỜI XÁC NHẬN {waiting} MỤC"
    else:
        verdict = (f"CHƯA ĐỦ: {machine_bad} việc máy kiểm phải sửa, {said_no} mục người trả lời không, {waiting} mục chờ "
                   "người xác nhận")
    return {"kind": "bokin-karaoke-san-sang", "stage": stage, "ready": ok, "verdict": verdict,
            "source": str(source), "confirm_file": out.get("confirm"), "app": __version__,
            "at": now.astimezone(dt.UTC).isoformat(timespec="seconds"), "recordings": per, "groups": groups,
            "left": {"machine": machine_bad, "said_no": said_no, "waiting": waiting}, "items": items, "check": out["res"]}


# --- written --------------------------------------------------------------------------------------------------------------

ITEM_FIELDS = ("ma", "nhom", "muc", "ai", "trang_thai", "noi_dung", "cach_xu_ly")


def items_csv(r: dict) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(ITEM_FIELDS), lineterminator="\n")
    w.writeheader()
    for i in r["items"]:
        w.writerow({**i, "ai": "máy" if i["ai"] == "may" else "người", "trang_thai": STATES[i["trang_thai"]]})
    return "\ufeff" + buf.getvalue()


def _cell(v: str) -> str:
    return str(v).replace("|", "/").replace("\n", " ")


def report_md(r: dict) -> str:
    stage = "trước khi nhập (danh sách)" if r["stage"] == "truoc-khi-nhap" else "trước khi đo (thư mục làm việc)"
    out = [f"# Kiểm sẵn sàng đợt đo: {stage}", "", f"**{r['verdict']}**", "",
           (f"Lúc {r['at']} · bản {r['app']} · nguồn {Path(r['source']).name} · xác nhận: "
            f"{Path(r['confirm_file']).name if r['confirm_file'] else 'chưa có xac-nhan.csv'}"), "",
           "| Nhóm | Sẵn sàng | Tổng |", "|---|---|---|"]
    for s, name in S.SPLITS.items():
        out.append(f"| {name} ({s}) | {r['groups'][s]['ready']} | {r['groups'][s]['of']} |")
    out += ["", "## Từng lần hát", "", "| Mã | Nhóm | Sẵn sàng | Máy: phải sửa | Người: chờ xác nhận | Cảnh báo |",
            "|---|---|---|---|---|---|"]
    for rid, v in r["recordings"].items():
        out.append(f"| {rid} | {v['split']} | {'có' if v['ready'] else 'chưa'} | {v['machine']} | {v['person']} | "
                   f"{v['warnings']} |")
    for who, title in (("may", "## Máy kiểm"), ("nguoi", "## Người xác nhận (máy không kiểm được)")):
        out += ["", title, "", "| Mã | Mục | Trạng thái | Nội dung | Cách xử lý |", "|---|---|---|---|---|"]
        mine = [i for i in r["items"] if i["ai"] == who]
        out += [f"| {i['ma']} | {i['muc']} | {STATES[i['trang_thai']]} | {_cell(i['noi_dung'])} | {_cell(i['cach_xu_ly'])} |"
                for i in mine] or ["| | | | không có | |"]
    out += ["", ("Lệnh này chỉ đọc danh sách, tệp, bảng quyền, xác nhận và dự án: không ghi, không phát, không sửa gì. "
                 "Máy kiểm không nói chữ chạy có khớp giọng: phần đó là việc của người nghe.")]
    return "\n".join(out) + "\n"


def summary_text(r: dict) -> str:
    """A few lines for the console: the verdict, what the machine says must be fixed and how, what a person still has to
    confirm, by recording"""
    out = [r["verdict"]]
    for s, name in S.SPLITS.items():
        out.append(f"  {name}: {r['groups'][s]['ready']}/{r['groups'][s]['of']} lần hát sẵn sàng")
    fix = [i for i in r["items"] if i["trang_thai"] in ("loi", "khong")]
    if fix:
        out.append("Phải sửa:")
        for i in fix:
            out.append(f"  [{i['ma']}] {i['muc']}: {i['noi_dung']}")
            if i["cach_xu_ly"]:
                out.append(f"        → {i['cach_xu_ly']}")
    wait: dict[str, list[str]] = {}
    for i in r["items"]:
        if i["trang_thai"] == "cho":
            wait.setdefault(i["ma"], []).append(i["muc"])
    if wait:
        out.append("Chờ người xác nhận (ghi co/khong, tên, ngày vào xac-nhan.csv; mẫu: lệnh bo-thu xac-nhan):")
        out += [f"  [{ma}] {', '.join(mucs)}" for ma, mucs in wait.items()]
    warn = sum(i["trang_thai"] == "canh_bao" for i in r["items"])
    if warn:
        out.append(f"Cảnh báo: {warn} (không chặn; đọc trong san-sang.md hoặc san-sang.csv)")
    return "\n".join(out)


def write(r: dict, out: Path) -> Path:
    """The answer into a new folder (never over an old one)"""
    tmp = S._new_folder(Path(out))
    (tmp / "san-sang.md").write_text(report_md(r), encoding="utf-8")
    (tmp / "san-sang.csv").write_bytes(items_csv(r).encode("utf-8"))
    (tmp / "san-sang.json").write_text(json.dumps({k: v for k, v in r.items() if k != "check"}, ensure_ascii=False,
                                                  indent=1) + "\n", encoding="utf-8")
    S._finish(tmp, Path(out))
    return Path(out)
