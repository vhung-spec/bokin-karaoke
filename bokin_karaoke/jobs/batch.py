"""K5: render many songs from a queue kept on disk.

A batch is a folder: lo.db (SQLite: the jobs and what happened to them), lo.log (one JSON line per event), log/ (one
log per job attempt). One runner at a time per batch (an OS lock on lo.lock). Each job runs in its own process,
which holds that job's own lock while it works: a runner that was killed (power cut, closed window) can tell, when it
starts again, a job still running from one that died with it, and only the dead one is queued again. Exports are
written to a temporary folder and renamed (render.package), so a job cut half way leaves nothing to clean.

A job names its project by folder *and* by the project's own id: when the folder now holds another project, the job
fails instead of rendering the wrong song.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time
import traceback
from contextlib import contextmanager
from pathlib import Path

DB = "lo.db"
SCHEMA_VERSION = 1
LABELS = {"queued": "chờ", "running": "đang chạy", "done": "xong", "failed": "lỗi", "cancelled": "đã hủy"}
JOB_HOURS = 4.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project TEXT NOT NULL,
    project_id TEXT NOT NULL,
    title TEXT NOT NULL,
    options TEXT NOT NULL,
    state TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    cancel INTEGER NOT NULL DEFAULT 0,
    added_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    pid INTEGER,
    seconds REAL,
    output TEXT,
    error TEXT,
    log TEXT);
CREATE TABLE IF NOT EXISTS events(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job INTEGER,
    at TEXT NOT NULL,
    what TEXT NOT NULL,
    detail TEXT);
"""


class BatchError(Exception):
    pass


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


# --- OS file locks (held by a live process, gone with it) -------------------------------------------------------------

class FileLock:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.f = None

    def try_acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        f = open(self.path, "a+b")
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return False
        self.f = f
        return True

    def release(self) -> None:
        if self.f is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f.fileno(), fcntl.LOCK_UN)
        finally:
            self.f.close()
            self.f = None

    def held_elsewhere(self) -> bool:
        if self.try_acquire():
            self.release()
            return False
        return True


# --- the batch --------------------------------------------------------------------------------------------------------

class Batch:
    def __init__(self, folder: Path, create: bool = False):
        self.folder = Path(folder).resolve()
        if not (self.folder / DB).is_file():
            if not create:
                raise BatchError(f"không có lô ở {self.folder} (tạo bằng: lo them <thư mục lô> <dự án> ...)")
            self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "log").mkdir(exist_ok=True)
        with self.db() as c:
            c.executescript(SCHEMA)
            row = c.execute("SELECT value FROM meta WHERE key='schema'").fetchone()
            if row is None:
                c.execute("INSERT INTO meta VALUES('schema', ?)", (str(SCHEMA_VERSION),))
            elif int(row[0]) > SCHEMA_VERSION:
                raise BatchError(f"lô do bản app mới hơn tạo (lược đồ {row[0]}): cập nhật app trước khi chạy")

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.folder / DB, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        try:
            yield c
        finally:
            c.close()

    def event(self, job: int | None, what: str, **detail) -> None:
        d = json.dumps(detail, ensure_ascii=False) if detail else None
        with self.db() as c:
            c.execute("INSERT INTO events(job, at, what, detail) VALUES(?,?,?,?)", (job, _now(), what, d))
        line = {"at": _now(), "job": job, "what": what, **detail}
        with open(self.folder / "lo.log", "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")

    def job_lock(self, job_id: int) -> FileLock:
        return FileLock(self.folder / "khoa" / f"viec-{job_id}.lock")

    # -- reading

    def jobs(self, ids: list[int] | None = None) -> list[dict]:
        with self.db() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM jobs ORDER BY id")]
        for r in rows:
            r["options"] = json.loads(r["options"])
            r["label"] = LABELS.get(r["state"], r["state"])
        return [r for r in rows if ids is None or r["id"] in ids]

    def job(self, job_id: int) -> dict:
        got = self.jobs([job_id])
        if not got:
            raise BatchError(f"không có việc số {job_id} trong lô")
        return got[0]

    def summary(self) -> dict:
        js = self.jobs()
        counts = {LABELS[k]: sum(j["state"] == k for j in js) for k in LABELS}
        return {"folder": str(self.folder), "jobs": len(js), "counts": counts,
                "runner": "đang chạy" if FileLock(self.folder / "lo.lock").held_elsewhere() else "không chạy"}

    # -- changing

    def add(self, project: Path, *, with_guide: bool = False, template: str | None = None,
            out_root: Path | None = None, gate: str | None = None, with_overlay: bool = False) -> dict:
        from ..core import model
        from ..core.layout import load_template, template_dirs
        from ..core.validate import check
        from ..importers.assets import AssetError, verify
        project = Path(project).resolve()
        try:
            p = model.load(project / "project.json")
        except (OSError, ValueError, model.ProjectError) as e:
            raise BatchError(f"{project}: không đọc được dự án ({e})") from None
        from ..core.gates import GATES
        if gate is not None and gate not in GATES:
            raise BatchError(f"cổng không rõ {gate!r} (có: {', '.join(GATES)})")
        options = {"with_guide": bool(with_guide), "template": template, "out_root": str(out_root) if out_root else None}
        if with_overlay:
            options["with_overlay"] = True
        if gate:
            options["gate"] = gate  # checked again when the job runs (core.gates): a right can end while it waits
        same = json.dumps(options, sort_keys=True)
        with self.db() as c:
            for r in c.execute("SELECT id, options FROM jobs WHERE project_id=? AND state IN ('queued','running')",
                               (p["project_id"],)):
                if json.dumps(json.loads(r["options"]), sort_keys=True) == same:
                    return {"id": r["id"], "skipped": "đã có trong hàng đợi"}
            cur = c.execute("INSERT INTO jobs(project, project_id, title, options, state, added_at) VALUES(?,?,?,?,?,?)",
                            (str(project), p["project_id"], p.get("title") or project.name, json.dumps(options),
                             "queued", _now()))
            job_id = cur.lastrowid
        self.event(job_id, "thêm", project=str(project), title=p.get("title"))
        warn = []
        try:  # tell now what will fail later (the job still goes in the queue: the batch is not stopped by one song)
            tpl = load_template(template or p.get("template") or "moon-v1", template_dirs(project))
            errs = [i for i in check(p, official=True, template=tpl) if i.level == "error"]
            warn = [f"{i.where}: {i.message}" for i in errs[:3]]
            if gate:
                from ..core.gates import evaluate
                g = evaluate(project, p, template=tpl)["gates"][gate]
                warn += [f"chưa qua cổng {GATES[gate]}: {b}" for b in g["blockers"][:4]]
            for role in ("backing",) + (("mix",) if with_guide else ()):
                try:
                    if verify(p, role, project) is None:
                        warn.append(f"chưa có tệp vai {role}")
                except AssetError as e:
                    warn.append(str(e))
        except Exception as e:  # noqa: BLE001 - a warning only
            warn.append(str(e))
        return {"id": job_id, "title": p.get("title"), "warnings": warn}

    def retry(self, ids: list[int] | None = None) -> list[int]:
        """Queue again the failed jobs (or exactly the ones named). A finished job is never run again here."""
        out = []
        for j in self.jobs(ids):
            if ids is None and j["state"] != "failed":
                continue
            if j["state"] not in ("failed", "cancelled"):
                raise BatchError(f"việc {j['id']} đang ở trạng thái '{j['label']}': chỉ chạy lại việc lỗi hoặc đã hủy")
            with self.db() as c:
                c.execute("UPDATE jobs SET state='queued', cancel=0, error=NULL WHERE id=? AND state=?", (j["id"], j["state"]))
            self.event(j["id"], "chạy lại", previous=j["state"], error=j["error"])
            out.append(j["id"])
        return out

    def cancel(self, ids: list[int]) -> list[dict]:
        out = []
        for j in self.jobs(ids):
            with self.db() as c:
                if j["state"] == "queued":
                    c.execute("UPDATE jobs SET state='cancelled', finished_at=? WHERE id=? AND state='queued'", (_now(), j["id"]))
                    out.append({"id": j["id"], "state": "đã hủy"})
                elif j["state"] == "running":
                    c.execute("UPDATE jobs SET cancel=1 WHERE id=?", (j["id"],))
                    out.append({"id": j["id"], "state": "đang dừng"})
                else:
                    out.append({"id": j["id"], "state": j["label"], "note": "không còn gì để hủy"})
            self.event(j["id"], "hủy", was=j["state"])
        return out

    # -- running

    def recover(self, log=None) -> list[int]:
        """Jobs left 'running' by a runner that is gone: wait for those whose process still works, queue the rest"""
        back = []
        for j in self.jobs():
            if j["state"] != "running":
                continue
            lock = self.job_lock(j["id"])
            while lock.held_elsewhere():  # its process outlived the runner: let it finish
                if log:
                    log(f"việc {j['id']} vẫn đang dựng ở tiến trình {j['pid']}: chờ")
                time.sleep(1)
            if self.job(j["id"])["state"] == "running":
                with self.db() as c:
                    c.execute("UPDATE jobs SET state='queued', pid=NULL WHERE id=? AND state='running'", (j["id"],))
                gone = self._drop_half_done(j)
                self.event(j["id"], "khôi phục", note="lần chạy trước bị tắt giữa chừng: chạy lại từ đầu", removed=gone)
                back.append(j["id"])
        return back

    def _drop_half_done(self, j: dict) -> list[str]:
        """The temporary export folders of a job whose process is gone (never a finished export)"""
        import shutil
        o = j["options"]
        root = Path(o["out_root"]) if o.get("out_root") else Path(j["project"]) / "xuat"
        out = []
        for d in root.glob(f".tmp-*-lo{j['id']}") if root.is_dir() else []:
            if d.is_dir():
                shutil.rmtree(d, ignore_errors=True)
                out.append(d.name)
        return out

    def _claim(self) -> dict | None:
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            r = c.execute("SELECT id FROM jobs WHERE state='queued' ORDER BY id LIMIT 1").fetchone()
            if r is None:
                c.execute("COMMIT")
                return None
            c.execute("UPDATE jobs SET state='running', attempts=attempts+1, started_at=?, finished_at=NULL, pid=NULL,"
                      " seconds=NULL, error=NULL WHERE id=?", (_now(), r["id"]))
            c.execute("COMMIT")
        return self.job(r["id"])

    def run(self, *, max_jobs: int | None = None, python: str | None = None, hours: float = JOB_HOURS,
            log=None, should_stop=None) -> dict:
        """Work through the queue, one job at a time, until it is empty (or max_jobs were run)"""
        lock = FileLock(self.folder / "lo.lock")
        if not lock.try_acquire():
            raise BatchError("lô này đang được một cửa sổ khác chạy")
        ran = []
        try:
            back = self.recover(log)
            self.event(None, "bắt đầu chạy", pid=os.getpid(), recovered=back)
            while max_jobs is None or len(ran) < max_jobs:
                if should_stop and should_stop():
                    break
                j = self._claim()
                if j is None:
                    break
                if log:
                    log(f"việc {j['id']}: {j['title']} (lần {j['attempts']})")
                self.event(j["id"], "bắt đầu", attempt=j["attempts"])
                cmd = [python or sys.executable, "-m", "bokin_karaoke.jobs.batch", "_viec", str(self.folder), str(j["id"]),
                       str(j["attempts"])]
                env = dict(os.environ, PYTHONIOENCODING="utf-8")
                proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        env=env)
                try:
                    code = proc.wait(timeout=hours * 3600)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    code = proc.wait()
                    self._finish(j["id"], "failed", error=f"quá {hours:g} giờ: đã dừng")
                except KeyboardInterrupt:
                    proc.terminate()
                    try:
                        proc.wait(timeout=30)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    with self.db() as c:
                        c.execute("UPDATE jobs SET state='queued', pid=NULL WHERE id=? AND state='running'", (j["id"],))
                    self.event(j["id"], "dừng lô", note="người dùng dừng: việc về hàng chờ")
                    raise
                now = self.job(j["id"])
                if now["state"] == "running":  # the job process died before writing its end
                    self._finish(j["id"], "failed", error=f"tiến trình dựng dừng bất thường (mã thoát {code}), xem log")
                    now = self.job(j["id"])
                if log:
                    log(f"việc {j['id']}: {now['label']}" + (f": {now['error']}" if now["error"] else ""))
                ran.append({"id": j["id"], "title": j["title"], "state": now["label"], "error": now["error"],
                            "output": now["output"], "seconds": now["seconds"]})
            self.event(None, "xong lượt chạy", ran=len(ran))
        finally:
            lock.release()
        return {"ran": ran, **self.summary()}

    def _finish(self, job_id: int, state: str, *, error: str | None = None, output: str | None = None,
                seconds: float | None = None) -> None:
        with self.db() as c:
            c.execute("UPDATE jobs SET state=?, finished_at=?, error=?, output=?, seconds=? WHERE id=?",
                      (state, _now(), error, output, seconds, job_id))
        self.event(job_id, LABELS[state], error=error, output=output, seconds=seconds)


# --- one job, in its own process --------------------------------------------------------------------------------------

def run_job(folder: Path, job_id: int, attempt: int) -> int:
    """Run one claimed attempt of a job. A process started for an earlier attempt (its runner died before it got
    going, and the job was queued and claimed again) finds another attempt number and leaves."""
    from ..core import model
    from ..render.package import ExportError, export
    b = Batch(folder)
    lock = b.job_lock(job_id)
    t0 = time.time()
    while not lock.try_acquire():
        if time.time() - t0 > 10:
            return 3
        time.sleep(0.2)
    try:
        j = b.job(job_id)
        if j["state"] != "running" or j["attempts"] != attempt:
            return 3
        logf = b.folder / "log" / f"viec-{job_id}-lan-{j['attempts']}.log"
        with b.db() as c:
            c.execute("UPDATE jobs SET pid=?, log=? WHERE id=?", (os.getpid(), str(logf), job_id))
        t0 = time.time()
        last = {"t": 0.0, "stop": False}

        def should_stop() -> bool:
            if time.time() - last["t"] >= 1:
                last["t"] = time.time()
                last["stop"] = bool(b.job(job_id)["cancel"])
            return last["stop"]

        with open(logf, "a", encoding="utf-8") as lf:
            def log(s):
                lf.write(f"{_now()} {s}\n")
                lf.flush()
            log(f"việc {job_id}, lần {j['attempts']}: {j['title']} ({j['project']})")
            o = j["options"]
            try:
                p = model.load(Path(j["project"]) / "project.json")
                if p["project_id"] != j["project_id"]:
                    raise ExportError(f"thư mục giờ là dự án khác ({p['project_id']}, không phải {j['project_id']}): "
                                      "không dựng")
                r = export(Path(j["project"]), out_root=Path(o["out_root"]) if o.get("out_root") else None,
                           job_id=f"{time.strftime('%Y%m%d-%H%M%S')}-lo{job_id}", with_guide=o.get("with_guide", False),
                           template_name=o.get("template"), should_stop=should_stop, log=log, gate=o.get("gate"),
                           with_overlay=o.get("with_overlay", False))
            except ExportError as e:
                log(f"lỗi: {e}")
                state = "cancelled" if should_stop() else "failed"
                b._finish(job_id, state, error=str(e)[:2000], seconds=round(time.time() - t0, 1))
                return 0
            except Exception as e:  # noqa: BLE001 - recorded on the job; the batch goes on
                log(traceback.format_exc())
                state = "cancelled" if should_stop() else "failed"
                b._finish(job_id, state, error=f"{type(e).__name__}: {e}"[:2000], seconds=round(time.time() - t0, 1))
                return 0
            sec = round(time.time() - t0, 1)
            log(f"việc {job_id} xong sau {sec} s")
            b._finish(job_id, "done", output=r["folder"], seconds=sec)
            return 0
    finally:
        lock.release()


# --- command line -----------------------------------------------------------------------------------------------------

def _print(x) -> None:
    print(json.dumps(x, ensure_ascii=False, indent=1))


def cli(a) -> int:
    from ..cli import GATE_ARG
    args = list(a.args or [])
    if not args:
        print("cần thư mục lô: lo <lệnh> <thư mục lô> ...", file=sys.stderr)
        return 2
    folder, rest = Path(args[0]), args[1:]
    log = (lambda s: print(s, file=sys.stderr))
    try:
        if a.lenh == "them":
            if not rest:
                print("cần ít nhất một thư mục dự án", file=sys.stderr)
                return 2
            b = Batch(folder, create=True)
            out = []
            for x in rest:
                try:
                    out.append(b.add(Path(x), with_guide=a.hat_mau, template=a.mau, out_root=Path(a.ra) if a.ra else None,
                                     gate=GATE_ARG.get(a.cong) if getattr(a, "cong", None) else None,
                                     with_overlay=getattr(a, "mov_trong_suot", False)))
                except BatchError as e:
                    out.append({"project": x, "error": str(e)})
            _print(out)
            return 0 if all("error" not in r for r in out) else 2
        b = Batch(folder)
        if a.lenh == "xem":
            _print({**b.summary(), "list": [{k: j[k] for k in ("id", "title", "label", "attempts", "seconds", "output",
                                                                "error", "log")} for j in b.jobs()]})
            return 0
        if a.lenh == "chay":
            try:
                r = b.run(max_jobs=a.toi_da, hours=a.gio_toi_da, log=log)
            except KeyboardInterrupt:
                print("đã dừng lô; việc đang dựng về hàng chờ", file=sys.stderr)
                return 130
            _print(r)
            return 0 if not any(x["state"] != "xong" for x in r["ran"]) else 1
        ids = [int(x) for x in rest] or None
        if a.lenh == "chay-lai":
            _print({"queued_again": b.retry(ids)})
            return 0
        if a.lenh == "huy":
            if not ids:
                print("cần số việc", file=sys.stderr)
                return 2
            _print(b.cancel(ids))
            return 0
    except BatchError as e:
        print(str(e), file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "_viec":
        sys.exit(run_job(Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])))
    print("dùng: python -m bokin_karaoke lo ...", file=sys.stderr)
    sys.exit(2)
