"""The editor's local server: 127.0.0.1 only, one session code per start, nothing reachable from another site.

- The page itself (/, /static/...) holds no secret. The window is opened at /#t=<code>; the page keeps the code and
  sends it in X-Bokin-Token. Media URLs (an <audio> cannot send headers) carry it as ?t=.
- Every request must name this server in Host (no DNS rebinding); a request with an Origin must come from this page;
  a change (POST) must carry the header (not the query) and JSON (no cross-site form can send it).
- Projects and files are only looked for inside the work folders given at start (never the whole disk). A project is
  named by "<root index>/<path inside that root>", never by a bare absolute path.
"""
from __future__ import annotations

import copy
import json
import os
import secrets
import threading
import time
import traceback
import uuid
import webbrowser
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from .. import __version__
from ..core import model
from ..core.edit import EditError, apply_ops
from ..core.gates import evaluate as evaluate_gates
from ..core.layout import derive, list_templates, load_template, ordinary_colours, role_colours, template_dirs
from ..core.review import queue as review_queue
from ..core.review import summary as review_summary
from ..core.store import Conflict, ProjectStore
from ..core.text import ROLES
from ..core.validate import check, listening_status, riskiest, status

WEB = Path(__file__).resolve().parents[1] / "web"
ACTIVITY = ("open", "play", "pause", "watch", "watch_end", "here", "away", "close")
SKIP_DIRS = {"xuat", "xem-thu", "history", ".cache", ".venv", "node_modules", "__pycache__", ".git"}
MEDIA_ROLES = ("backing", "vocal_guide", "mix", "background", "logo")
STATIC_TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                ".html": "text/html; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png"}
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
                               "media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
                               "form-action 'none'",
    "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}


class Jobs:
    """Background renders, one at a time (FFmpeg uses every core), kept in memory with their log"""

    def __init__(self):
        self.items: dict[str, dict] = {}
        self.lock = threading.Lock()
        self.run_lock = threading.Lock()

    def start(self, kind: str, key: str, fn, store: ProjectStore | None = None, **info) -> str:
        """store: the project's store, to log when the job waited, ran and ended (core.timelog)"""
        jid = uuid.uuid4().hex[:12]
        job = {"id": jid, "kind": kind, "key": key, "state": "queued", "progress": 0.0, "log": [], "result": None,
               "error": None, "created": time.time(), "stop": False, **info}
        with self.lock:
            self.items[jid] = job

        def note(event: str, **x):
            if store is not None:
                store.activity(event, kind=kind, job=jid, **x)

        def work():
            note("job_queued")
            with self.run_lock:
                if job["stop"]:
                    job["state"] = "cancelled"
                    note("job_end", state="cancelled")
                    return
                job["state"] = "running"
                note("job_start")
                try:
                    job["result"] = fn(job)
                    job["state"] = "done"
                    job["progress"] = 1.0
                except Exception as e:  # noqa: BLE001 - reported to the page
                    job["state"] = "cancelled" if job["stop"] else "failed"
                    job["error"] = str(e)
                    qc = getattr(e, "qc", None)
                    if qc:
                        job["qc"] = {k: qc.get(k) for k in ("ok", "errors", "warnings", "riskiest", "issues")}
                    job["log"].append(traceback.format_exc(limit=3)[-1500:])
                note("job_end", state=job["state"])
        threading.Thread(target=work, daemon=True).start()
        return jid

    def view(self, jid: str) -> dict:
        job = self.items.get(jid)
        if job is None:
            raise HTTPException(404, "không có việc này")
        return {k: v for k, v in job.items() if k != "stop"}


class Workspace:
    def __init__(self, roots: list[Path]):
        self.roots = [Path(r).resolve() for r in roots]

    def path(self, key: str, *, must_exist: bool = True) -> Path:
        """'<root index>/<relative path>' to a path inside that root"""
        if not isinstance(key, str) or "/" not in key and not key.isdigit():
            raise HTTPException(400, "đường dẫn không hợp lệ")
        idx, _, rel = key.partition("/")
        if not idx.isdigit() or int(idx) >= len(self.roots):
            raise HTTPException(400, "không có thư mục làm việc này")
        root = self.roots[int(idx)]
        if "\x00" in rel or Path(rel).is_absolute():
            raise HTTPException(400, "đường dẫn không hợp lệ")
        p = (root / rel).resolve()
        if p != root and not p.is_relative_to(root):
            raise HTTPException(403, "ngoài thư mục làm việc")
        if must_exist and not p.exists():
            raise HTTPException(404, f"không thấy {rel}")
        return p

    def key(self, path: Path) -> str | None:
        path = Path(path).resolve()
        for i, r in enumerate(self.roots):
            if path == r or path.is_relative_to(r):
                rel = path.relative_to(r).as_posix()
                return f"{i}/{rel}" if rel != "." else f"{i}/"
        return None

    def projects(self, limit: int = 500) -> list[dict]:
        out = []
        for i, root in enumerate(self.roots):
            for dirpath, dirnames, filenames in os.walk(root):
                depth = len(Path(dirpath).relative_to(root).parts)
                dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".") and depth < 3]
                if "project.json" in filenames:
                    f = Path(dirpath) / "project.json"
                    try:
                        p = json.loads(f.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                    toks = [t for line in p.get("lines", []) for t in line.get("tokens", [])]
                    timed = sum(1 for t in toks if t.get("start_ms") is not None and t.get("end_ms") is not None)
                    try:
                        lis = listening_status(p)
                    except (TypeError, AttributeError):
                        lis = {"state": "waiting", "text": "?"}
                    out.append({"key": self.key(Path(dirpath)), "folder": Path(dirpath).name, "title": p.get("title"),
                                "revision": p.get("revision"), "duration_ms": p.get("duration_ms"),
                                "tokens": len(toks), "timed": timed, "modified": f.stat().st_mtime, "listening": lis})
                    dirnames[:] = []
                if len(out) >= limit:
                    return out
        out.sort(key=lambda x: -x["modified"])
        return out


def create_app(roots: list[Path], token: str, port: int) -> FastAPI:
    app = FastAPI(title="BOKIN Karaoke Studio", docs_url=None, redoc_url=None, openapi_url=None)
    ws = Workspace(roots)
    jobs = Jobs()
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origins = {f"http://{h}" for h in hosts}
    app.state.ws, app.state.jobs, app.state.token = ws, jobs, token

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.headers.get("host") not in hosts:
            return JSONResponse({"error": "máy chủ chỉ nhận yêu cầu tới chính nó"}, 403)
        origin = request.headers.get("origin")
        if origin is not None and origin not in origins:
            return JSONResponse({"error": "yêu cầu từ trang khác"}, 403)
        path = request.url.path
        if path.startswith(("/api/", "/media/", "/files/")):
            given = request.headers.get("x-bokin-token")
            if request.method == "GET" and given is None:
                given = request.query_params.get("t")
            if not given or not secrets.compare_digest(given, token):
                return JSONResponse({"error": "thiếu hoặc sai mã phiên: mở lại app"}, 401)
            if request.method != "GET":
                if request.headers.get("x-bokin-token") is None:
                    return JSONResponse({"error": "mã phiên phải ở header"}, 401)
                if not (request.headers.get("content-type") or "").startswith("application/json"):
                    return JSONResponse({"error": "cần JSON"}, 415)
        resp = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            resp.headers.setdefault(k, v)
        return resp

    # --- page -----------------------------------------------------------------------------------------------------

    @app.get("/")
    def index():
        return HTMLResponse((WEB / "index.html").read_text(encoding="utf-8"))

    @app.get("/static/{name}")
    def static(name: str):
        f = (WEB / name).resolve()
        if not f.is_relative_to(WEB) or not f.is_file() or f.suffix not in STATIC_TYPES:
            raise HTTPException(404)
        return Response(f.read_bytes(), media_type=STATIC_TYPES[f.suffix])

    # --- helpers ------------------------------------------------------------------------------------------------------

    def store_of(key: str) -> ProjectStore:
        folder = ws.path(key)
        st = ProjectStore(folder)
        if not st.file.is_file():
            raise HTTPException(404, "thư mục này chưa có dự án")
        return st

    def view(key: str, p: dict, st: ProjectStore, notes: list[str] | None = None) -> dict:
        tpl = load_template(p.get("template") or "moon-v1", template_dirs(st.folder))
        lay = derive(p, tpl)
        issues = check(p, official=True, template=tpl, layout=lay)
        media = {}
        for role in MEDIA_ROLES:
            a = p["assets"].get(role)
            if a:
                media[role] = {"name": a.get("name"), "kind": a.get("kind"), "duration_ms": a.get("duration_ms"),
                               "sha256": (a.get("sha256") or "")[:12]}
        q = review_queue(p, issues)
        try:
            gates = evaluate_gates(st.folder, p, template=tpl)
        except Exception as e:  # noqa: BLE001 - the page still opens; the gates say why they could not be read
            gates = {"error": str(e)}
        return {"key": key, "project": p, "layout": lay.as_dict(), "issues": [i.as_dict() for i in issues],
                "riskiest": riskiest(issues), "errors": sum(1 for i in issues if i.level == "error"),
                "warnings": sum(1 for i in issues if i.level == "warning"), "stack": st.stack_info(), "media": media,
                "notes": notes or [], "template": tpl["id"], "status": status(p, issues),
                "templates": list_templates(template_dirs(st.folder)), "review": q, "review_summary": review_summary(q),
                "gates": gates, "role_colours": {r: (role_colours(tpl, r) or ordinary_colours(tpl))["sung"] for r in ROLES}}

    def body_key(body: dict) -> str:
        k = body.get("key")
        if not isinstance(k, str):
            raise HTTPException(400, "thiếu key dự án")
        return k

    # --- read ---------------------------------------------------------------------------------------------------------

    @app.get("/api/state")
    def state():
        from ..media.probe import ffmpeg_info
        try:
            ff = ffmpeg_info()
        except Exception as e:  # noqa: BLE001
            ff = {"error": str(e)}
        return {"version": __version__, "roots": [{"key": f"{i}/", "name": r.name or str(r), "path": str(r)}
                                                  for i, r in enumerate(ws.roots)],
                "templates": list_templates([r / "mau" for r in ws.roots]), "ffmpeg": ff, "aligners": aligners()}

    def aligners() -> list[dict]:
        from ..aligners.registry import listing
        out = [{"id": "duoi", "name": "Đuôi theo năng lượng giọng (không mô hình)"}]
        out += [{"id": m["name"], "name": f"{m['method']} {m['name']}"} for m in listing() if m["state"] == "sẵn sàng"]
        return out

    @app.get("/api/projects")
    def projects():
        return {"projects": ws.projects()}

    @app.get("/api/folder")
    def folder(key: str):
        from ..importers.assets import AssetError, scan_folder
        d = ws.path(key)
        if not d.is_dir():
            raise HTTPException(400, "không phải thư mục")
        try:
            scan = scan_folder(d)
        except AssetError as e:
            raise HTTPException(400, str(e)) from None
        subdirs = sorted([x.name for x in d.iterdir() if x.is_dir() and not x.name.startswith(".")
                          and x.name not in SKIP_DIRS], key=str.lower)[:300]
        files = [{**{k: v for k, v in f.items() if k != "path"}, "key": ws.key(Path(f["path"]))} for f in scan["files"]]
        return {"key": ws.key(d), "name": d.name, "parent": ws.key(d.parent) if d != ws.path(key.split("/")[0] + "/") else None,
                "dirs": [{"name": n, "key": ws.key(d / n)} for n in subdirs], "files": files,
                "warnings": scan["warnings"], "is_project": (d / "project.json").is_file(),
                "is_release": (d / "manifest.json").is_file() and (d / "files").is_dir()}

    @app.get("/api/project")
    def project(key: str):
        st = store_of(key)
        return view(key, st.load(), st)

    @app.get("/api/peaks")
    def peaks(key: str, role: str):
        """The sound's outline: the loudest sample in each 10 ms, 0-255, cached by the file's hash"""
        import numpy as np

        from ..importers.assets import resolve
        from ..media.probe import decode
        st = store_of(key)
        p = st.load()
        a = p["assets"].get(role)
        if role not in ("backing", "vocal_guide", "mix") or not a:
            raise HTTPException(404, "chưa có tệp cho vai này")
        cache = st.folder / ".cache" / f"peaks-{role}-{(a.get('sha256') or 'x')[:16]}.json"
        if cache.is_file():
            return Response(cache.read_bytes(), media_type="application/json")
        f = resolve(p, role, st.folder)
        if f is None:
            raise HTTPException(404, "không thấy tệp")
        x = decode(f, rate=8000)
        n = len(x) // 80
        env = np.abs(x[: n * 80]).reshape(n, 80).max(axis=1) if n else np.zeros(0)
        top = float(env.max()) if n else 1.0
        vals = (np.sqrt(env / (top + 1e-9)) * 255).round().astype(int).tolist()
        data = json.dumps({"role": role, "per_second": 100, "peaks": vals}).encode()
        cache.parent.mkdir(exist_ok=True)
        tmp = cache.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, cache)
        return Response(data, media_type="application/json")

    @app.get("/media/{role}")
    def media(role: str, key: str):
        from ..importers.assets import resolve
        st = store_of(key)
        p = st.load()
        if role not in MEDIA_ROLES or not p["assets"].get(role):
            raise HTTPException(404)
        f = resolve(p, role, st.folder)
        if f is None or not f.is_file():
            raise HTTPException(404, "không thấy tệp")
        return FileResponse(f, headers={"Cache-Control": "no-store"})

    @app.get("/files/{kind}/{name}")
    def files(kind: str, name: str, key: str):
        """A made preview or export file (to play it in the page)"""
        st = store_of(key)
        if kind not in ("xem-thu", "xuat") or "/" in name or "\\" in name or name.startswith("."):
            raise HTTPException(404)
        base = (st.folder / kind).resolve()
        if kind == "xuat":
            folder, _, fname = name.partition("~")
            f = (base / folder / fname).resolve()
        else:
            f = (base / name).resolve()
        if not f.is_relative_to(base) or not f.is_file() or f.suffix not in (".mp4", ".json", ".ass", ".lrc"):
            raise HTTPException(404)
        return FileResponse(f)

    # --- change -------------------------------------------------------------------------------------------------------

    @app.post("/api/edit")
    def edit(body: dict):
        key = body_key(body)
        st = store_of(key)
        ops = body.get("ops")
        if not isinstance(ops, list) or not ops:
            raise HTTPException(400, "thiếu thao tác")
        try:
            p, notes = st.edit(int(body.get("base_revision", -1)), ops, label=str(body.get("label") or "")[:80])
        except Conflict as e:
            return JSONResponse({"error": str(e), "current": e.current}, 409)
        except EditError as e:
            return JSONResponse({"error": str(e)}, 422)
        return view(key, p, st, notes)

    @app.post("/api/activity")
    def activity(body: dict):
        """What the person does between saves (core.timelog): play and pause, watching a preview, the page out of sight"""
        key = body_key(body)
        st = store_of(key)
        ev = body.get("event")
        if ev not in ACTIVITY:
            raise HTTPException(400, "việc không rõ")
        info = {}
        for k in ("role", "line_id"):
            v = body.get(k)
            if isinstance(v, str) and len(v) <= 40:
                info[k] = v
        if isinstance(body.get("ms"), int):
            info["ms"] = body["ms"]
        st.activity(ev, **info)
        return {"ok": True}

    @app.post("/api/undo")
    def undo(body: dict):
        return _jump(body, "undo")

    @app.post("/api/redo")
    def redo(body: dict):
        return _jump(body, "redo")

    def _jump(body: dict, how: str):
        key = body_key(body)
        st = store_of(key)
        try:
            p = (st.undo if how == "undo" else st.redo)(int(body.get("base_revision", -1)))
        except Conflict as e:
            return JSONResponse({"error": str(e), "current": e.current}, 409)
        except LookupError as e:
            return JSONResponse({"error": str(e)}, 422)
        return view(key, p, st)

    @app.post("/api/import-timing")
    def import_timing_(body: dict):
        from ..importers.create import import_timing
        key = body_key(body)
        st = store_of(key)
        f = ws.path(str(body.get("file") or ""))
        p = st.load()
        rev = int(body.get("base_revision", -1))
        if p["revision"] != rev:
            return JSONResponse({"error": "bản đã thay đổi: tải lại", "current": p["revision"]}, 409)
        changes = [tuple(int(v) for v in c) for c in body.get("changes") or []] or None
        sung = ws.path(str(body["sung_lyrics"])) if body.get("sung_lyrics") else None  # respelled lyrics Suno sang
        try:
            rep = import_timing(p, f, offset_ms=int(body.get("offset_ms") or 0), trust=body.get("trust") or "take",
                                changes=changes, sung_lyrics=sung)
        except (ValueError, OSError) as e:
            return JSONResponse({"error": str(e)}, 422)
        try:
            p = st.save(p, rev, timing=True, label=f"nhập mốc {f.name}")
        except Conflict as e:
            return JSONResponse({"error": str(e), "current": e.current}, 409)
        return {**view(key, p, st), "import": rep}

    @app.post("/api/assign")
    def assign(body: dict):
        from ..importers.assets import AssetError, check_sync, register
        key = body_key(body)
        st = store_of(key)
        role = body.get("role")
        if role not in MEDIA_ROLES:
            raise HTTPException(400, "vai không rõ")
        f = ws.path(str(body.get("file") or ""))
        p = st.load()
        rev = int(body.get("base_revision", -1))
        try:
            _, warnings = register(p, role, f, st.folder)
            if role in ("backing", "mix", "vocal_guide"):
                check_sync(p, st.folder)
            p = st.save(p, rev, timing=False, label=f"gán {role}: {f.name}")
        except AssetError as e:
            return JSONResponse({"error": str(e)}, 422)
        except Conflict as e:
            return JSONResponse({"error": str(e), "current": e.current}, 409)
        return {**view(key, p, st), "notes": warnings}

    @app.post("/api/create")
    def create(body: dict):
        from ..importers.assets import AssetError
        from ..importers.create import CreateError, create_project
        parent = ws.path(str(body.get("dir") or ""))
        from ..importers.bokin_release import inside_release
        name = model.slug(str(body.get("folder") or body.get("title") or "bai-moi"))[:60] or "bai-moi"
        moved = None
        if inside_release(parent):  # a release is read only: the project goes to <work folder>/karaoke
            root = ws.roots[int(str(body.get("dir")).partition("/")[0])]
            parent, moved = root / "karaoke", True
        folder = parent / name
        try:
            load_template(str(body.get("template") or "moon-v1"), template_dirs(folder))
        except Exception as e:  # noqa: BLE001
            return JSONResponse({"error": str(e)}, 422)
        if (folder / "project.json").exists():
            return JSONResponse({"error": f"đã có dự án '{name}' ở đây"}, 409)
        files = body.get("files") or {}

        def f(role):
            k = files.get(role)
            return ws.path(k) if k else None
        try:
            p, rep = create_project(folder, title=str(body.get("title") or name), backing=f("backing"),
                                    lyrics=f("lyrics") if files.get("lyrics") else body.get("lyrics_text"),
                                    timing=f("timing"), vocal=f("vocal_guide"), mix=f("mix"), background=f("background"),
                                    logo=f("logo"), beats=f("beats"), key_label=str(body.get("key_label") or ""),
                                    template=str(body.get("template") or "moon-v1"),
                                    offset_ms=int(body.get("offset_ms") or 0), trust=body.get("trust") or "take",
                                    release=f("release"), sung_lyrics=f("sung_lyrics"),
                                    split_voice=body.get("split_voice", True) is not False,
                                    changes=[tuple(int(v) for v in c) for c in body.get("changes") or []] or None)
        except (CreateError, AssetError, ValueError, OSError) as e:
            return JSONResponse({"error": str(e)}, 422)
        key = ws.key(folder)
        if moved:
            rep.setdefault("notes", []).insert(0, f"dự án lưu ở karaoke/{name} (không ghi vào thư mục bản duyệt)")
        return {**view(key, p, ProjectStore(folder)), "report": rep}

    @app.post("/api/release")
    def release(body: dict):
        from ..importers.bokin_release import ReleaseError, read_release
        d = ws.path(str(body.get("dir") or ""))
        try:
            info = read_release(d)
        except (ReleaseError, OSError, ValueError) as e:
            return JSONResponse({"error": str(e)}, 422)
        roles = {r: ws.key(Path(v)) for r, v in (info.get("roles") or {}).items() if v}
        return {k: info.get(k) for k in ("project_id", "release_id", "state", "title", "notes", "problems",
                                         "exceptions")} | {"roles": roles, "dir": ws.key(d)}

    @app.post("/api/preview")
    def preview_(body: dict):
        from ..render.package import preview
        key = body_key(body)
        st = store_of(key)
        a, b = int(body.get("start_ms", 0)), int(body.get("end_ms", 0))
        tpl = body.get("template")
        audio = body.get("audio") or "backing"
        if audio not in ("backing", "mix", "vocal_guide"):
            raise HTTPException(400, "nguồn tiếng không rõ")

        other, tag = None, ""
        if body.get("old_line"):  # "bản cũ" of a line (before the machine's proposal), for an A/B comparison
            other = copy.deepcopy(st.load())
            try:
                apply_ops(other, [{"op": "restore_line", "line_id": str(body["old_line"])}])
            except EditError as e:
                return JSONResponse({"error": str(e)}, 422)
            tag = "ban-cu"

        def run(job):
            r = preview(st.folder, a, b, template_name=tpl, on_progress=lambda f: job.update(progress=f),
                        should_stop=lambda: job["stop"], audio=audio, project=other, tag=tag)
            return {**{k: r[k] for k in ("name", "revision", "timing_revision", "start_ms", "end_ms", "seconds", "audio")},
                    "url": f"/files/xem-thu/{r['name']}", "checks_ok": r["checks"]["ok"],
                    "problems": r["checks"]["problems"]}
        return {"job": jobs.start("preview", key, run, store=st, start_ms=a, end_ms=b)}

    @app.post("/api/align")
    def align_(body: dict):
        """Proposals from an aligner (its own process for a model), applied only to unlocked tokens whose times have not
        changed meanwhile; each one carries a reason to listen. Undo takes them all back."""
        from ..aligners import run as arun
        key = body_key(body)
        st = store_of(key)
        method = str(body.get("method") or "duoi")
        mode = body.get("mode") or "warned"
        if mode not in ("warned", "missing", "all"):
            raise HTTPException(400, "phạm vi không rõ")
        if method not in [x["id"] for x in aligners()]:
            raise HTTPException(400, "cách căn chưa sẵn sàng")

        def run(job):
            info = arun.propose(st.folder, method, mode=mode, should_stop=lambda: job["stop"])
            if info.get("error"):
                raise arun.AlignError(info["error"] + " (dự án giữ nguyên mốc)")
            notes = ["không có đề xuất nào"]
            if info.get("proposals"):
                _, notes = arun.apply(st.folder, Path(info["file"]))
            return {"proposed": info.get("proposed"), "missing": len(info.get("missing") or {}), "notes": notes[:8],
                    "seconds": info.get("wall_seconds") or info.get("seconds")}
        return {"job": jobs.start("align", key, run, store=st)}

    @app.post("/api/export")
    def export_(body: dict):
        from ..render.package import export
        key = body_key(body)
        st = store_of(key)

        def run(job):
            r = export(st.folder, with_guide=bool(body.get("with_guide")), template_name=body.get("template"),
                       official=bool(body.get("official", True)), gate=body.get("gate") or None,
                       on_progress=lambda f: job.update(progress=f), with_overlay=bool(body.get("with_overlay")),
                       should_stop=lambda: job["stop"], log=lambda s: job["log"].append(s))
            folder = Path(r["folder"])
            outs = {n: f"/files/xuat/{folder.name}~{n}" for n in r["manifest"]["outputs"] if n.endswith(".mp4")}
            also = [{"name": n, "bytes": (folder / n).stat().st_size} for n in r["manifest"]["outputs"] if n.endswith((".mov", ".srt"))]
            return {"folder": str(folder), "name": folder.name, "also": also, "qc": r["qc"], "seconds": r["manifest"]["seconds"],
                    "outputs": outs}
        return {"job": jobs.start("export", key, run, store=st)}

    @app.get("/api/jobs/{jid}")
    def job(jid: str):
        return jobs.view(jid)

    @app.post("/api/jobs/{jid}/cancel")
    def cancel(jid: str, body: dict | None = None):
        j = jobs.items.get(jid)
        if j is None:
            raise HTTPException(404)
        j["stop"] = True
        return {"ok": True}

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        resp = JSONResponse({"error": exc.detail or "lỗi"}, exc.status_code)
        for k, v in SECURITY_HEADERS.items():
            resp.headers.setdefault(k, v)
        return resp

    return app


def serve(port: int = 8765, open_browser: bool = True, roots: list[Path] | None = None, token: str | None = None) -> int:
    import uvicorn
    roots = [Path(r) for r in (roots or [Path.cwd()])]
    for r in roots:
        if not r.is_dir():
            print(f"không thấy thư mục làm việc {r}")
            return 2
    token = token or secrets.token_urlsafe(24)
    app = create_app(roots, token, port)
    url = f"http://127.0.0.1:{port}/#t={token}"
    print("BOKIN Karaoke Studio đang chạy. Mở trang này trên máy này (đừng gửi cho người khác):")
    print(url)
    print("Thư mục làm việc: " + ", ".join(str(r) for r in roots))
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    return 0
