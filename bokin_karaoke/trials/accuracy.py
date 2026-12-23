"""K8: how far each method's marks are from the hand-tapped ones, in a trial set made by setlist.make_projects.

Gold, per syllable and edge (start, end), from the <recording_id>-chuan project a person tapped by ear (or the gold file
given in the list, its hash checked against the one kept when the set was made):
  clear       tapped and locked: scored
  uncertain   tapped, not locked (the person was not sure): counted, not scored
  unlabelled  not tapped: counted, not scored
A gold project that got machine times (Suno's, a model's proposal) is not independent: its song is not measured.

Methods: M1 (the imported marks of the -may project), duoi (M1 with each syllable's end moved to where the voice fades,
aligners.refine: no model) and ban-sua (the -may project as the person has corrected it: not a method, a second ear).
Error = method minus gold in ms on the backing's clock: negative, the words light before the voice. A clear mark the
method gave no time for stays in the denominator (coverage, shares within 50/100/150 ms) and is never an error of 0.
Per song, edge and kind of mark (entry, merged, held, ordinary, missing as in core.reconcile): the signed median, the
median, p90 and p95 of the absolute error (nearest rank, as the review's audit tool), the largest. Across songs each song
counts once (the mean of the per-song values), by group, voice and difficulty tag; values pooled over all marks are
given beside them. Paired: two methods on the same marks, the median of |B| - |A| and how many got better or worse.

The holdout is measured only with the configuration locked after the pilot and unchanged since (setlist.config_state),
and only with the methods locked. A song with no clear gold mark says "chưa đo", with why.

The listening, the lines left to hear, the gates and the time per stage of each machine project are reported apart
(nguoi.csv, cong_doan.csv): they are a person's work, not measured here.
"""

from __future__ import annotations

import csv
import io
import json
import statistics
import time
from pathlib import Path

from .. import __version__
from ..aligners.bench import BenchError, _p, load_gold
from ..aligners.bench import measure as bench_measure
from ..core import model
from ..core.reconcile import MARK_FIELDS
from ..core.reconcile import marks as reconcile_marks
from ..core.store import ProjectStore
from . import setlist as S

METHODS = {"M1": "mốc nhập (M1)", "duoi": "M1 + đuôi theo giọng", "ban-sua": "bản người đã sửa (không phải cách máy)"}
STRATA = ("entry", "merged", "ordinary", "held", "missing")
STRATUM_NAMES = {"all": "tất cả", "entry": "đầu câu", "merged": "trong chữ Suno gộp", "ordinary": "thường",
                 "held": "cuối câu (ngân)", "missing": "M1 thiếu mốc"}
COLUMN = {"M1": "m1_ms", "duoi": "m1_duoi_ms", "ban-sua": "final_ms"}
ERR_FIELDS = ("tap", "lan_hat", "ma_bai", "giong", "nhom_kho", "cach", "bien", "loai", "moc_ro", "moc_chua_chac",
              "moc_chua_cham", "co_du_doan", "thieu", "bao_phu_pct", "lech_co_dau_trung_vi_ms", "tuyet_doi_trung_vi_ms",
              "tuyet_doi_p90_ms", "tuyet_doi_p95_ms", "lon_nhat_ms", "trong_50ms_pct", "trong_100ms_pct",
              "trong_150ms_pct", "sai_cau_truc", "ket_qua", "ghi_chu")
SUM_FIELDS = ("tap", "theo", "gia_tri", "cach", "bien", "so_bai", "bai_da_do", "moc_ro", "tb_lech_co_dau_trung_vi_ms",
              "tb_tuyet_doi_trung_vi_ms", "tb_tuyet_doi_p90_ms", "tb_tuyet_doi_p95_ms", "tb_bao_phu_pct",
              "tb_trong_150ms_pct", "gop_lech_co_dau_trung_vi_ms", "gop_tuyet_doi_trung_vi_ms", "gop_tuyet_doi_p95_ms",
              "ghi_chu")
PAIR_FIELDS = ("tap", "lan_hat", "cach_a", "cach_b", "bien", "moc_so_duoc", "b_tot_hon", "b_kem_hon", "bang",
               "trung_vi_chenh_tuyet_doi_ms")
PEOPLE_FIELDS = ("tap", "lan_hat", "giong", "nguoi_sua", "cach_giao", "cach_thuc_te", "nguoi_nghe", "cau", "cau_can_nghe",
                 "cau_con_lai", "cau_danh_dau_mo", "xem_thu", "giao", "phat_hanh", "ly_do_chua_giao")
NOT_MEASURED = "chưa đo"


class AccuracyError(ValueError):
    pass


def _f(v, pct: bool = False) -> str:
    if v is None:
        return NOT_MEASURED
    if pct:
        return f"{100 * v:.1f}"
    if isinstance(v, float):
        return str(int(v)) if v == int(v) else f"{v:.1f}"
    return str(v)


def stats(errs: list[int | None]) -> dict:
    """errs: one value per clear gold mark, None where the method gave no time"""
    n = len(errs)
    d = [e for e in errs if e is not None]
    a = sorted(abs(e) for e in d)
    return {"clear": n, "matched": len(d), "missing": n - len(d), "coverage": len(d) / n if n else None,
            "signed_p50": statistics.median(d) if d else None, "abs_p50": statistics.median(a) if a else None,
            "abs_p90": _p(a, .9), "abs_p95": _p(a, .95), "abs_max": a[-1] if a else None,
            "within_50": sum(x <= 50 for x in a) / n if n else None,
            "within_100": sum(x <= 100 for x in a) / n if n else None,
            "within_150": sum(x <= 150 for x in a) / n if n else None}


# --- gold ---------------------------------------------------------------------------------------------------------------

def _machine_made(p: dict) -> str | None:
    kinds = {i.get("kind") for i in p.get("imports") or []}
    if "suno-words" in kinds:
        return "dự án mốc chuẩn đã nhập mốc Suno"
    if p.get("proposals_applied") or any(t.get("source") == "ai" for _, t in model.all_tokens(p)):
        return "dự án mốc chuẩn đã nhận đề xuất của máy"
    if kinds - {None}:
        return f"dự án mốc chuẩn có mốc nhập từ tệp ({', '.join(sorted(k for k in kinds if k))})"
    return None


def gold_marks(work: Path, row: dict) -> tuple[dict[tuple[str, str], dict], dict]:
    """{(token id, edge): {"ms", "quality", "text"}}, and where it came from (or why it cannot be used: info["error"])"""
    out: dict[tuple[str, str], dict] = {}
    if row.get("chuan"):
        folder = Path(work) / row["chuan"]
        p = ProjectStore(folder).load()
        info = {"source": row["chuan"], "revision": p["revision"]}
        why = _machine_made(p)
        if why:
            return {}, {**info, "error": why + ": không phải chuẩn độc lập"}
        for _, t in model.all_tokens(p):
            for edge, key in (("start", "start_ms"), ("end", "end_ms")):
                v = t.get(key)
                q = "unlabelled" if v is None else "clear" if t.get("locked") else "uncertain"
                out[(t["id"], edge)] = {"ms": v, "quality": q, "text": t["text"]}
        return out, info
    g = row.get("gold") or {}
    if not g.get("file"):
        return {}, {"error": "chưa có mốc gõ tay"}
    try:
        gold = load_gold(Path(g["file"]))
    except (BenchError, OSError, ValueError) as e:
        return {}, {"error": f"mốc chuẩn đọc không được: {e}"}
    if gold.get("sha256") != g.get("sha256"):
        return {}, {"error": "mốc chuẩn đã đổi sau khi nhập đợt đo: không dùng"}
    for t in gold["tokens"]:
        out[(t["id"], "start")] = {"ms": t["start_ms"], "quality": "clear", "text": t["text"]}
        out[(t["id"], "end")] = {"ms": t["end_ms"], "quality": "clear", "text": t["text"]}
    return out, {"source": Path(g["file"]).name, "by": gold.get("by")}


# --- one song -----------------------------------------------------------------------------------------------------------

def _duoi(folder: Path, imported: dict) -> tuple[dict | None, str | None]:
    from ..aligners import run as arun
    try:
        prop = arun.propose(folder, "duoi", mode="all", base=imported)
    except (arun.AlignError, OSError, ValueError) as e:
        return None, str(e)
    if prop.get("error"):
        return None, str(prop["error"])
    return prop, None


def song(work: Path, row: dict, methods: list[str]) -> dict:
    """Every mark of one recording with the gold and each method's time, and the numbers per edge and kind"""
    work = Path(work)
    st = ProjectStore(work / row["may"])
    cur = st.load()
    imported = st.imported()
    res = {"row": row, "methods": {}, "notes": [], "marks": [], "error": None}
    gold, ginfo = gold_marks(work, row)
    res["gold"] = ginfo
    if ginfo.get("error"):
        res["error"] = ginfo["error"]
    if imported is None:
        res["error"] = res["error"] or "dự án máy không còn mốc nhập (history/import.json.gz)"
        return res
    if row.get("chuan"):
        gp = ProjectStore(work / row["chuan"]).load()
        ga = ((gp.get("assets") or {}).get("backing") or {}).get("sha256")
        if ga != ((cur.get("assets") or {}).get("backing") or {}).get("sha256"):
            res["error"] = res["error"] or "nhạc đệm của dự án chuẩn khác dự án máy"
    texts = {t["id"]: t["text"] for _, t in model.all_tokens(imported)}
    differ = sorted({tid for (tid, _), g in gold.items() if tid in texts and texts[tid] != g["text"]})
    if differ:
        res["notes"].append(f"{len(differ)} tiếng có lời khác giữa hai dự án (đầu tiên {differ[0]}): không chấm các tiếng đó")
    vals = {"M1": {t["id"]: t for _, t in model.all_tokens(imported)},
            "ban-sua": {t["id"]: t for _, t in model.all_tokens(cur)}}
    if "ban-sua" in methods and cur.get("timing_revision") == imported.get("timing_revision"):
        res["notes"].append("người chưa sửa mốc nào: bản sửa bằng M1")
    if "duoi" in methods and not res["error"]:
        prop, why = _duoi(work / row["may"], imported)
        if prop is None:
            res["methods"]["duoi"] = {"error": why}
        else:
            got = prop.get("proposals") or {}
            vals["duoi"] = {tid: ({**t, "start_ms": got[tid]["start_ms"], "end_ms": got[tid]["end_ms"]} if tid in got else t)
                            for tid, t in vals["M1"].items()}
            res["notes"].append(f"đuôi theo giọng: đề xuất {prop.get('proposed')} tiếng, còn lại giữ M1")
    rows, _ = reconcile_marks(imported, imported, None, row["recording_id"], row["split"], None)
    for r in rows:
        key = (r["token_id"], r["edge"])
        g = gold.get(key) or {"ms": None, "quality": "unlabelled"}
        k = "start_ms" if r["edge"] == "start" else "end_ms"
        q = g["quality"] if r["token_id"] not in differ else "unlabelled"
        r.update(quality=q, gold_ms="" if g["ms"] is None or q == "unlabelled" else str(g["ms"]))
        for m, col in COLUMN.items():
            if m in vals:
                v = vals[m].get(r["token_id"], {}).get(k)
                r[col] = "" if v is None else str(v)
        if "duoi" in vals:
            r["hybrid_ms"] = r[COLUMN["duoi"]]  # the machine's hand-over before any edit (M1 kept where no end found)
        r["m3_offer_ms"] = ""
    res["marks"] = rows
    if res["error"]:
        return res
    for m in methods:
        if m in res["methods"]:
            continue
        per = {}
        for edge in ("start", "end"):
            mine = [r for r in rows if r["edge"] == edge]
            q = {x: sum(r["quality"] == x for r in mine) for x in ("clear", "uncertain", "unlabelled")}
            for kind in ("all", *STRATA):
                sel = [r for r in mine if r["quality"] == "clear" and r["role"] == "eval" and (kind == "all" or r["stratum"] == kind)]
                errs = [None if r[COLUMN[m]] == "" else int(r[COLUMN[m]]) - int(r["gold_ms"]) for r in sel]
                per[(edge, kind)] = {**stats(errs), **({"uncertain": q["uncertain"], "unlabelled": q["unlabelled"]}
                                                     if kind == "all" else {})}
        clear_ids = [tid for tid in dict.fromkeys(r["token_id"] for r in rows)
                     if gold.get((tid, "start"), {}).get("quality") == "clear"
                     and gold.get((tid, "end"), {}).get("quality") == "clear" and tid not in differ]
        g = {"tokens": [{"id": tid, "text": texts[tid], "start_ms": gold[(tid, "start")]["ms"],
                         "end_ms": gold[(tid, "end")]["ms"]} for tid in clear_ids], "duration_ms": imported["duration_ms"]}
        g["tokens"].sort(key=lambda t: t["start_ms"])
        pred = {tid: {"text": t["text"], "start_ms": t.get("start_ms"), "end_ms": t.get("end_ms")} for tid, t in vals[m].items()}
        structural = bench_measure(g, pred)["structural"] if g["tokens"] else None
        res["methods"][m] = {"per": per, "structural": structural}
    return res


# --- the whole set ------------------------------------------------------------------------------------------------------

def _mean(xs: list) -> float | None:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _err_rows(results: list[dict], methods: list[str]) -> list[dict]:
    out = []
    for res in results:
        row = res["row"]
        head = {"tap": row["split"], "lan_hat": row["recording_id"], "ma_bai": row["song_id"],
                "giong": S.VOICES.get(row.get("voice") or "", "?"), "nhom_kho": "; ".join(row.get("difficulty") or [])}
        for m in methods:
            mres = res["methods"].get(m) or {}
            why = res.get("skip") or res.get("error") or mres.get("error")
            for edge in ("start", "end"):
                kinds = ("all", *STRATA) if not why else ("all",)
                for kind in kinds:
                    s = (mres.get("per") or {}).get((edge, kind)) or {}
                    if not why and kind != "all" and not s.get("clear"):
                        continue
                    measured = not why and s.get("clear")
                    out.append({**head, "cach": m, "bien": "đầu" if edge == "start" else "đuôi",
                                "loai": STRATUM_NAMES[kind], "moc_ro": s.get("clear", 0) if not why else NOT_MEASURED,
                                "moc_chua_chac": s.get("uncertain", "") if kind == "all" and not why else "",
                                "moc_chua_cham": s.get("unlabelled", "") if kind == "all" and not why else "",
                                "co_du_doan": _f(s.get("matched")) if measured else NOT_MEASURED,
                                "thieu": _f(s.get("missing")) if measured else NOT_MEASURED,
                                "bao_phu_pct": _f(s.get("coverage"), True),
                                "lech_co_dau_trung_vi_ms": _f(s.get("signed_p50")),
                                "tuyet_doi_trung_vi_ms": _f(s.get("abs_p50")), "tuyet_doi_p90_ms": _f(s.get("abs_p90")),
                                "tuyet_doi_p95_ms": _f(s.get("abs_p95")), "lon_nhat_ms": _f(s.get("abs_max")),
                                "trong_50ms_pct": _f(s.get("within_50"), True),
                                "trong_100ms_pct": _f(s.get("within_100"), True),
                                "trong_150ms_pct": _f(s.get("within_150"), True),
                                "sai_cau_truc": _f(mres.get("structural")) if measured and edge == "start" and kind == "all"
                                else "",
                                "ket_qua": "đo được" if measured else f"{NOT_MEASURED}: " + (why or "chưa có mốc rõ (đã khóa)"),
                                "ghi_chu": "; ".join(res["notes"]) if kind == "all" and edge == "start" else ""})
    return out


def _summary_rows(results: list[dict], methods: list[str]) -> list[dict]:
    out = []
    for split in S.SPLITS:
        mine = [r for r in results if r["row"]["split"] == split]
        if not mine:
            continue
        keys = [("nhóm", S.SPLITS[split], mine)]
        for v in sorted({r["row"].get("voice") or "?" for r in mine}):
            keys.append(("giọng", S.VOICES.get(v, v), [r for r in mine if (r["row"].get("voice") or "?") == v]))
        for tag in sorted({t for r in mine for t in r["row"].get("difficulty") or []}):
            keys.append(("nhóm khó", tag, [r for r in mine if tag in (r["row"].get("difficulty") or [])]))
        for by, value, rs in keys:
            for m in methods:
                for edge in ("start", "end"):
                    for kind in ("all", *STRATA):
                        if by != "nhóm" and kind != "all":
                            continue
                        per = [((r["methods"].get(m) or {}).get("per") or {}).get((edge, kind)) for r in rs
                               if not r.get("skip") and not r.get("error") and not (r["methods"].get(m) or {}).get("error")]
                        per = [s for s in per if s and s["clear"]]
                        pooled = []
                        for r in rs:
                            if r.get("skip") or r.get("error") or (r["methods"].get(m) or {}).get("error"):
                                continue
                            for x in r["marks"]:
                                if x["edge"] == edge and x["quality"] == "clear" and x["role"] == "eval" and (
                                        kind == "all" or x["stratum"] == kind):
                                    pooled.append(None if x[COLUMN[m]] == "" else int(x[COLUMN[m]]) - int(x["gold_ms"]))
                        if kind != "all" and not pooled:
                            continue
                        ps = stats(pooled)
                        out.append({"tap": split, "theo": by if kind == "all" else "loại mốc",
                                    "gia_tri": value if kind == "all" else STRATUM_NAMES[kind], "cach": m,
                                    "bien": "đầu" if edge == "start" else "đuôi", "so_bai": len({r["row"]["song_id"] for r in rs}),
                                    "bai_da_do": len(per), "moc_ro": ps["clear"],
                                    "tb_lech_co_dau_trung_vi_ms": _f(_mean([s["signed_p50"] for s in per])),
                                    "tb_tuyet_doi_trung_vi_ms": _f(_mean([s["abs_p50"] for s in per])),
                                    "tb_tuyet_doi_p90_ms": _f(_mean([s["abs_p90"] for s in per])),
                                    "tb_tuyet_doi_p95_ms": _f(_mean([s["abs_p95"] for s in per])),
                                    "tb_bao_phu_pct": _f(_mean([s["coverage"] for s in per]), True),
                                    "tb_trong_150ms_pct": _f(_mean([s["within_150"] for s in per]), True),
                                    "gop_lech_co_dau_trung_vi_ms": _f(ps["signed_p50"]),
                                    "gop_tuyet_doi_trung_vi_ms": _f(ps["abs_p50"]),
                                    "gop_tuyet_doi_p95_ms": _f(ps["abs_p95"]),
                                    "ghi_chu": "" if per else "chưa bài nào có mốc rõ"})
    return out


def _pair_rows(results: list[dict], methods: list[str]) -> list[dict]:
    out = []
    pairs = [(a, b) for i, a in enumerate(methods) for b in methods[i + 1:]]
    for res in results:
        if res.get("skip") or res.get("error"):
            continue
        for a, b in pairs:
            if (res["methods"].get(a) or {}).get("error") or (res["methods"].get(b) or {}).get("error"):
                continue
            for edge in ("start", "end"):
                d = []
                for x in res["marks"]:
                    if x["edge"] != edge or x["quality"] != "clear" or x["role"] != "eval":
                        continue
                    if x[COLUMN[a]] == "" or x[COLUMN[b]] == "":
                        continue
                    g = int(x["gold_ms"])
                    d.append(abs(int(x[COLUMN[b]]) - g) - abs(int(x[COLUMN[a]]) - g))
                out.append({"tap": res["row"]["split"], "lan_hat": res["row"]["recording_id"], "cach_a": a, "cach_b": b,
                            "bien": "đầu" if edge == "start" else "đuôi", "moc_so_duoc": len(d),
                            "b_tot_hon": sum(x < 0 for x in d), "b_kem_hon": sum(x > 0 for x in d),
                            "bang": sum(x == 0 for x in d),
                            "trung_vi_chenh_tuyet_doi_ms": _f(statistics.median(d) if d else None)})
    return out


def _people_rows(work: Path, s: dict) -> tuple[list[dict], list[dict]]:
    from ..core import gates as G
    from ..core import timelog
    people, times = [], []
    for row in s["rows"]:
        folder = Path(work) / row["may"]
        p = ProjectStore(folder).load()
        ev = G.evaluate(folder, p)
        g = ev["gates"]
        people.append({"tap": row["split"], "lan_hat": row["recording_id"], "giong": S.VOICES.get(row.get("voice") or "", "?"),
                       "nguoi_sua": row.get("operator") or "", "cach_giao": row.get("time_arm") or "",
                       "cach_thuc_te": timelog.method_of(p), "nguoi_nghe": ev["listening"]["text"], "cau": ev["review"]["lines"],
                       "cau_can_nghe": ev["review"]["to_hear"], "cau_con_lai": ev["review"]["left"],
                       "cau_danh_dau_mo": ev["review"]["open_verdicts"],
                       **{k: "đạt" if g[k]["ok"] else "chưa" for k in ("xem_thu", "giao", "phat_hanh")},
                       "ly_do_chua_giao": "; ".join(g["giao"]["blockers"][:3])})
        times.append(timelog.row(folder, p, operator=row.get("operator") or None, order=row.get("order") or "",
                                 app_revision=__version__))
    return people, times


def _csv(rows: list[dict], fields: tuple[str, ...]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(fields), lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in fields})
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def run(work: Path, out: Path, *, methods: list[str] = ("M1",), log=None) -> dict:
    """Measure every song of the set, write the tables to a new folder `out`. Reads the projects; the duoi method writes
    its proposal in the machine project's de-xuat/ (it is never applied)."""
    work, out = Path(work), Path(out)
    methods = list(dict.fromkeys(methods))
    bad = [m for m in methods if m not in METHODS]
    if bad:
        raise AccuracyError(f"cách đo không có: {', '.join(bad)} (có: {', '.join(METHODS)})")
    s = S.load_set(work)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise S.SetError(f"đã có {out}: chọn thư mục mới (không ghi đè)")
    cfg = S.config_state(work)
    results = []
    for row in s["rows"]:
        if log:
            log(f"đo {row['recording_id']}")
        skip = None
        use = methods
        if row["split"] == "holdout":
            if not cfg["same"]:
                skip = cfg["text"]
            else:
                use = [m for m in methods if m in cfg["methods"] or m == "ban-sua"]
        res = song(work, row, use) if not skip else {"row": row, "methods": {}, "notes": [], "marks": [], "error": None}
        res["skip"] = skip
        for m in methods:
            if m not in use and not skip:
                res["methods"][m] = {"error": "không nằm trong cấu hình đã khóa"}
        results.append(res)
    people, times = _people_rows(work, s)
    from ..core import timelog
    tmp = S._new_folder(out)
    (tmp / "moc").mkdir()
    for res in results:
        if res["marks"]:
            (tmp / "moc" / f"{res['row']['recording_id']}.csv").write_bytes(
                _csv(res["marks"], MARK_FIELDS + ("m1_duoi_ms", "final_ms", "revision", "note")))
    errs = _err_rows(results, methods)
    summ = _summary_rows(results, methods)
    pairs = _pair_rows(results, methods)
    files = {"sai-so.csv": _csv(errs, ERR_FIELDS), "tong-hop.csv": _csv(summ, SUM_FIELDS),
             "cap.csv": _csv(pairs, PAIR_FIELDS), "nguoi.csv": _csv(people, PEOPLE_FIELDS),
             "cong_doan.csv": timelog.to_csv(times).encode("utf-8")}
    for name, b in files.items():
        (tmp / name).write_bytes(b)
    measured = {sp: sum(1 for r in results if r["row"]["split"] == sp and not r.get("skip") and not r.get("error")
                        and any(((r["methods"].get(m) or {}).get("per") or {}).get(("start", "all"), {}).get("clear")
                                for m in methods))
                for sp in S.SPLITS}
    summary = {"kind": "bokin-karaoke-do-bo-thu", "at": time.strftime("%Y-%m-%d %H:%M:%S"), "app": __version__,
               "set": s["manifest"], "methods": methods, "config": cfg, "measured_songs": measured,
               "songs": {sp: len({r["song_id"] for r in s["rows"] if r["split"] == sp}) for sp in S.SPLITS},
               "skipped": {r["row"]["recording_id"]: r["skip"] or r["error"] for r in results if r.get("skip") or r.get("error")}}
    (tmp / "do.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (tmp / "bao-cao.md").write_text(report_md(summary, errs, summ, pairs, people), encoding="utf-8")
    S._finish(tmp, out)
    with open(work / "do.log.jsonl", "a", encoding="utf-8") as f:  # every run, so a holdout measured twice shows
        f.write(json.dumps({"at": summary["at"], "out": out.name, "methods": methods, "config": cfg.get("text"),
                            "measured": measured}, ensure_ascii=False) + "\n")
    return {**summary, "folder": str(out)}


def report_md(summary: dict, errs: list[dict], summ: list[dict], pairs: list[dict], people: list[dict]) -> str:
    ms = summary["measured_songs"]
    out = ["# Đo sai số mốc so với mốc gõ tay (đợt đo K8)", "",
           (f"Lúc {summary['at']} · bản {summary['app']} · danh sách {summary['set']['file']} · cách: "
            f"{', '.join(summary['methods'])}"), "",
           f"- Cấu hình: {summary['config']['text']}",
           (f"- Bài thử đo được: {ms['pilot']}/{summary['songs']['pilot']} · bài giữ riêng đo được: "
            f"{ms['holdout']}/{summary['songs']['holdout']}")]
    for rid, why in summary["skipped"].items():
        out.append(f"- {rid}: {NOT_MEASURED} ({why})")
    out += ["", "## Phần máy đo", "",
            ("Sai số = mốc của cách đo trừ mốc gõ tay, mili giây; âm là chữ sáng trước giọng. Chỉ chấm mốc rõ (đã khóa); "
             "mốc thiếu vẫn ở mẫu số. TB: trung bình đều theo bài (mỗi bài một phiếu); gộp: gộp mọi mốc."), "",
            ("| Nhóm | Theo | Giá trị | Cách | Biên | Bài đo/có | Mốc rõ | Lệch có dấu, TB trung vị | Sai tuyệt đối, TB "
             "trung vị | TB P90 | TB P95 | Gộp P95 | TB bao phủ % |"),
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in summ:
        if r["theo"] == "loại mốc":
            continue
        out.append(f"| {r['tap']} | {r['theo']} | {r['gia_tri']} | {r['cach']} | {r['bien']} | {r['bai_da_do']}/{r['so_bai']} | "
                   f"{r['moc_ro']} | {r['tb_lech_co_dau_trung_vi_ms']} | {r['tb_tuyet_doi_trung_vi_ms']} | "
                   f"{r['tb_tuyet_doi_p90_ms']} | {r['tb_tuyet_doi_p95_ms']} | {r['gop_tuyet_doi_p95_ms']} | "
                   f"{r['tb_bao_phu_pct']} |")
    out += ["", ("Từng bài: sai-so.csv · theo loại mốc: tong-hop.csv · so cặp cách trên cùng mốc: cap.csv · từng mốc (mẫu "
                 "đối soát moc.csv): moc/."), "", "## Phần cần người (không chấm ở đây)", "",
            "| Nhóm | Lần hát | Giọng | Người nghe | Câu còn phải nghe | Xem thử | Giao | Phát hành |",
            "|---|---|---|---|---|---|---|---|"]
    for r in people:
        out.append(f"| {r['tap']} | {r['lan_hat']} | {r['giong']} | {r['nguoi_nghe']} | {r['cau_con_lai']}/{r['cau_can_nghe']} | "
                   f"{r['xem_thu']} | {r['giao']} | {r['phat_hanh']} |")
    out += ["", ("Thời gian theo công đoạn: cong_doan.csv (từ nhật ký của dự án máy). Số đo ở đây không nói bài hát theo "
                 "được hay không: việc đó cần người nghe.")]
    return "\n".join(out) + "\n"
