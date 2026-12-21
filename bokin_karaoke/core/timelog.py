"""K7: a person's time per stage on one song (cong_doan.csv, the columns of the review's template), from what the
project folder already records: every save (history/log.jsonl: time, ops) and what happens between saves
(history/activity.jsonl: play, pause, watching a preview, the page out of sight, jobs waiting and running).

Each stretch between two recorded moments goes to one stage:
  listen    the sound was playing (from play to pause)
  verify    a preview video was playing, or the stretch ended with a listening verdict (song or line)
  adjust    the stretch ended with a timing edit
  setup     the stretch ended with making the project, importing or assigning files, settings
  (a stretch that ends with no save goes to the stage of the last thing done: verify after a preview, adjust after
  a pause, the stage of the last save otherwise)
  blocked   the person had nothing to do but wait for a job (no other moment inside the job)
  idle      the page was out of sight or closed, or nothing at all happened for more than IDLE_S (only IDLE_S counts)
Background compute is the jobs' own running time (the editor's jobs, and exports made from the command line or a
batch, by their manifests), counted apart from the person's time.

The numbers are as good as the records: saves made before K7 have no op names (their label is used), and a project
edited before activity logging existed has no listening time ("không khôi phục được" where a stage cannot be told).
"""

from __future__ import annotations

import csv
import io
import json
import platform
from pathlib import Path

FIELDS = ("song_id", "asset_sha256", "arrangement_id", "operator_id", "method", "assignment_order", "duration_s",
          "setup_s", "listen_s", "adjust_s", "verify_s", "blocked_wait_s", "background_compute_s", "excluded_idle_s",
          "changes_n", "critical_misses_n", "audit_sample_n", "first_pass", "windows_build", "app_revision")
IDLE_S = 120.0  # a gap longer than this with nothing recorded counts this much; the rest is idle
MAX_PLAY_S = 20 * 60.0  # sound left playing longer than this: the rest is idle
VERIFY_OPS = {"listen", "review_line"}
SETUP_OPS = {"set_meta", "set_beats"}
SETUP_LABELS = ("tạo", "nhập", "gán", "gan", "phách máy dò", "import")


def _read_jsonl(f: Path) -> list[dict]:
    out = []
    if f.is_file():
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and isinstance(d.get("at"), (int, float)):
                out.append(d)
    return out


def _save_stage(rec: dict) -> str:
    ops = set(rec.get("ops") or [])
    label = str(rec.get("label") or "").lower()
    if ops & VERIFY_OPS or label.startswith(("nghe", "duyệt", "listen", "review_line")):
        return "verify"
    if (ops and ops <= SETUP_OPS) or label.startswith(SETUP_LABELS):
        return "setup"
    return "adjust" if rec.get("timing") or ops else "setup"


def stages(folder: Path) -> dict:
    """Seconds per stage, from the records in history/ (see the module's note)"""
    hist = Path(folder) / "history"
    saves = _read_jsonl(hist / "log.jsonl")
    acts = _read_jsonl(hist / "activity.jsonl")
    ev = [(d["at"], "save", d) for d in saves] + [(d["at"], d.get("event", "?"), d) for d in acts]
    ev.sort(key=lambda x: x[0])
    out = {k: 0.0 for k in ("setup", "listen", "adjust", "verify", "blocked", "idle", "compute")}
    playing = watching = away = False
    last = "setup"  # the stage of the last thing done, for a stretch that does not end with a save
    jobs: dict[str, dict] = {}
    for i, (t, kind, d) in enumerate(ev):
        # what this moment changes, then the stretch up to the next moment
        if kind == "play":
            playing, away = True, False
        elif kind in ("pause", "close"):
            playing = watching = False
            away = kind == "close"
            last = "adjust" if kind == "pause" else last
        elif kind == "watch":
            watching, away = True, False
        elif kind == "watch_end":
            watching, last = False, "verify"
        elif kind == "away":
            playing, watching, away = False, False, True
        elif kind in ("here", "open", "save"):
            away = False
            if kind == "save":
                last = _save_stage(d)
        elif kind == "job_queued":
            jobs.setdefault(d.get("job", "?"), {})["queued"] = t
        elif kind == "job_start":
            jobs.setdefault(d.get("job", "?"), {})["start"] = t
        elif kind == "job_end":
            j = jobs.pop(d.get("job", "?"), {})
            if j.get("start") is not None:
                out["compute"] += t - j["start"]
        if i + 1 == len(ev):
            break
        t2, kind2, d2 = ev[i + 1]
        gap = max(0.0, t2 - t)
        if playing:
            out["listen"] += min(gap, MAX_PLAY_S)
            out["idle"] += max(0.0, gap - MAX_PLAY_S)
        elif watching:
            out["verify"] += min(gap, MAX_PLAY_S)
            out["idle"] += max(0.0, gap - MAX_PLAY_S)
        elif away:
            out["idle"] += gap
        elif jobs and kind.startswith("job_") and kind2.startswith("job_"):
            out["blocked"] += gap  # nothing but the job between two of its own moments: the person waited
        else:
            stage = _save_stage(d2) if kind2 == "save" else last
            out[stage] += min(gap, IDLE_S)
            out["idle"] += max(0.0, gap - IDLE_S)
    return {k: round(v, 1) for k, v in out.items()} | {"saves": len(saves), "events": len(acts)}


def _batch_compute(folder: Path, covered: float) -> float:
    """Running time of exports whose manifests are in the project's xuat/ (command line, batch), less what the editor's
    jobs already counted"""
    total = 0.0
    for m in sorted((Path(folder) / "xuat").glob("*/render_manifest.json")):
        try:
            total += float(json.loads(m.read_text(encoding="utf-8"))["seconds"]["total"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return max(0.0, total - covered)


def method_of(p: dict) -> str:
    models = []
    for r in p.get("proposals_applied") or []:
        if r.get("model") and r["model"] not in models:
            models.append(r["model"])
    if not models:
        return "M1+ai?" if any(t.get("source") == "ai" for x in p.get("lines", []) for t in x["tokens"]) else "M1"
    if models == ["duoi"]:
        return "M1+duoi"
    return "lai:" + "+".join(models)


def first_pass(p: dict) -> str:
    log = p.get("listening_log") or []
    lines = p.get("review_log") or []
    if not log and not lines:
        return ""
    if any(r.get("verdict") != "ok" for r in lines):
        return "no"
    return "yes" if log and log[0].get("ok") else "no"


def row(folder: Path, p: dict, *, operator: str | None = None, method: str | None = None, order: str = "",
        app_revision: str = "") -> dict:
    from .rights import song_key
    st = stages(folder)
    compute = st["compute"] + _batch_compute(folder, st["compute"])
    people = []
    for r in (p.get("listening_log") or []) + (p.get("review_log") or []):
        if r.get("by") and r["by"] not in people:
            people.append(r["by"])
    person = st["setup"] + st["listen"] + st["adjust"] + st["verify"] + st["blocked"]
    return {"song_id": song_key(p), "asset_sha256": (p.get("assets", {}).get("backing") or {}).get("sha256") or "",
            "arrangement_id": (p.get("song") or {}).get("arrangement_id") or "",
            "operator_id": operator or ";".join(people), "method": method or method_of(p),
            "assignment_order": order, "duration_s": round(person, 1), "setup_s": st["setup"], "listen_s": st["listen"],
            "adjust_s": st["adjust"], "verify_s": st["verify"], "blocked_wait_s": st["blocked"],
            "background_compute_s": round(compute, 1), "excluded_idle_s": st["idle"],
            "changes_n": sum(1 for d in _read_jsonl(Path(folder) / "history" / "log.jsonl")
                             if d.get("timing") and _save_stage(d) == "adjust"),
            "critical_misses_n": "", "audit_sample_n": "",  # from an independent check, written by the person
            "first_pass": first_pass(p),
            "windows_build": platform.platform() if platform.system() == "Windows" else "",
            "app_revision": app_revision}


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in FIELDS})
    return "\ufeff" + buf.getvalue()
