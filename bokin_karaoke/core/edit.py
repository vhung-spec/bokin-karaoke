"""Edit operations, by ID, applied to a project dict. The editor page sends these; the server applies them under the
project's revision. A locked token is never changed by an operation that does not unlock it first; a shift or a stretch
never pushes a token through a locked neighbour.
"""

from __future__ import annotations

from .ass import cs
from .model import SOURCES as SOURCES_OK
from .model import line_index, token_index, unique_id, used_ids
from .seqalign import align
from .text import ROLES, TextError, nfc, review_reasons, safe_text, tokenize


class EditError(ValueError):
    pass


TIME_OPS = {"set_token", "shift", "stretch", "split_token", "merge_tokens", "split_line", "merge_lines", "edit_line_text",
            "set_countin", "set_beats", "fill_ends", "set_line", "apply_proposal", "delete_line", "insert_line", "lock",
            "anchor_section", "nudge_line", "restore_line"}


def _ms(v, what: str, duration: int | None, allow_none: bool = True):
    if v is None:
        if allow_none:
            return None
        raise EditError(f"{what}: thiếu mốc")
    if type(v) is not int:
        raise EditError(f"{what}: mốc phải là số nguyên mili giây")
    if v < 0 or (duration and v > duration):
        raise EditError(f"{what}: mốc {v} ms ngoài bài")
    return v


def _order(p: dict) -> list[dict]:
    return [t for line in p["lines"] for t in line["tokens"]]


def _neighbours(p: dict, ids: set[str]) -> tuple[dict, dict]:
    """For a set of adjacent-or-not tokens: the nearest token before the first and after the last that is not in the set"""
    seq = _order(p)
    pos = [i for i, t in enumerate(seq) if t["id"] in ids]
    before = next((seq[i] for i in range(pos[0] - 1, -1, -1) if seq[i]["id"] not in ids), None)
    after = next((seq[i] for i in range(pos[-1] + 1, len(seq)) if seq[i]["id"] not in ids), None)
    return before, after


def _clear_auto_reasons(t: dict) -> None:
    keep = ("số:", "chữ viết tắt", "không giống", "trong ngoặc")
    t["review_reasons"] = [r for r in t.get("review_reasons", []) if r.startswith(keep)]


def apply_ops(p: dict, ops: list[dict]) -> tuple[bool, list[str]]:
    """Apply in order (all or nothing is the caller's job: it works on a copy). Returns (timing changed, notes)."""
    notes: list[str] = []
    timing = False
    for op in ops:
        kind = op.get("op")
        fn = OPS.get(kind)
        if fn is None:
            raise EditError(f"thao tác không rõ {kind!r}")
        r = fn(p, op)
        if r:
            notes.extend(r if isinstance(r, list) else [r])
        timing = timing or kind in TIME_OPS
    return timing, notes


def op_set_token(p: dict, op: dict):
    idx = token_index(p)
    if op.get("id") not in idx:
        raise EditError(f"không có tiếng {op.get('id')!r}")
    line, t = idx[op["id"]]
    n = p.get("duration_ms")
    unlocking = op.get("locked") is False
    changing = any(k in op for k in ("start_ms", "end_ms", "text"))
    if t.get("locked") and changing and not unlocking:
        raise EditError(f"tiếng '{t['text']}' ({t['id']}) đã khóa: mở khóa trước khi sửa")
    if "text" in op:
        try:
            t["text"] = safe_text(op["text"], t["id"])
        except TextError as e:
            raise EditError(str(e)) from None
        if len(tokenize(t["text"])) > 1 and not op.get("allow_spaces"):
            raise EditError("một tiếng không có khoảng trắng: dùng Tách tiếng")
        line["text"] = " ".join(x["text"] for x in line["tokens"])
    a = _ms(op["start_ms"], t["id"], n) if "start_ms" in op else t.get("start_ms")
    b = _ms(op["end_ms"], t["id"], n) if "end_ms" in op else t.get("end_ms")
    if a is not None and b is not None and (a >= b or cs(b) <= cs(a)):
        raise EditError(f"'{t['text']}': đầu {a} ms phải trước đuôi {b} ms (cách ít nhất 10 ms)")
    if "start_ms" in op or "end_ms" in op:
        t["start_ms"], t["end_ms"] = a, b
        t["source"] = op.get("source", "manual")
        t["review_reasons"] = [r for r in t.get("review_reasons", []) if not r.startswith(("đuôi tạm", "nhả phím"))]
        if op.get("reason"):
            t["review_reasons"].append(op["reason"])
    if "spoken_form" in op:
        t["spoken_form"] = nfc(op["spoken_form"]) if op["spoken_form"] else None
    if op.get("clear_reasons"):
        _clear_auto_reasons(t)
        t["review_reasons"] = [r for r in t["review_reasons"] if not op.get("clear_all_reasons")]
    if "locked" in op:
        t["locked"] = bool(op["locked"])
    return None


def op_lock(p: dict, op: dict):
    idx = token_index(p)
    for tid in op.get("ids", []):
        if tid not in idx:
            raise EditError(f"không có tiếng {tid!r}")
        _, t = idx[tid]
        if op.get("locked", True) and (t.get("start_ms") is None or t.get("end_ms") is None):
            raise EditError(f"'{t['text']}' chưa đủ mốc: chưa khóa được")
        t["locked"] = bool(op.get("locked", True))
        if t["locked"] and op.get("reviewed", True):
            _clear_auto_reasons(t)


def op_shift(p: dict, op: dict):
    ids = set(op.get("ids") or [])
    d = op.get("delta_ms")
    if not ids or type(d) is not int:
        raise EditError("cần danh sách tiếng và độ dịch (ms)")
    idx = token_index(p)
    for tid in ids:
        if tid not in idx:
            raise EditError(f"không có tiếng {tid!r}")
        t = idx[tid][1]
        if t.get("locked"):
            raise EditError(f"'{t['text']}' đã khóa: không dịch qua tiếng khóa")
        if t.get("start_ms") is None or t.get("end_ms") is None:
            raise EditError(f"'{t['text']}' chưa đủ mốc để dịch")
    before, after = _neighbours(p, ids)
    sel = [idx[i][1] for i in ids]
    lo = min(t["start_ms"] for t in sel) + d
    hi = max(t["end_ms"] for t in sel) + d
    n = p.get("duration_ms") or 10**9
    if lo < 0 or hi > n:
        raise EditError("dịch ra ngoài bài")
    if before is not None and before.get("end_ms") is not None and lo < before["end_ms"]:
        raise EditError(f"chạm tiếng trước '{before['text']}' ({before['end_ms']} ms)")
    if after is not None and after.get("start_ms") is not None and hi > after["start_ms"]:
        raise EditError(f"chạm tiếng sau '{after['text']}' ({after['start_ms']} ms)")
    for t in sel:
        t["start_ms"] += d
        t["end_ms"] += d
        t["source"] = "manual"


def op_stretch(p: dict, op: dict):
    """The selected tokens between two anchors moved so that from=[a,b] becomes to=[a2,b2] (relative places kept)"""
    ids = set(op.get("ids") or [])
    (a, b), (a2, b2) = op["from"], op["to"]
    if not (b > a and b2 > a2):
        raise EditError("neo đầu phải trước neo cuối")
    idx = token_index(p)
    sel = [idx[i][1] for i in ids if i in idx]
    if len(sel) != len(ids):
        raise EditError("có tiếng không tồn tại")
    if any(t.get("locked") for t in sel):
        raise EditError("có tiếng đã khóa trong vùng co giãn")
    k = (b2 - a2) / (b - a)
    def f(x):
        return int(round(a2 + (x - a) * k))
    new = {}
    for t in sel:
        if t.get("start_ms") is None or t.get("end_ms") is None:
            continue
        new[t["id"]] = (f(t["start_ms"]), f(t["end_ms"]))
    before, after = _neighbours(p, ids)
    lo = min(v[0] for v in new.values()) if new else None
    hi = max(v[1] for v in new.values()) if new else None
    if lo is not None and before is not None and before.get("end_ms") is not None and lo < before["end_ms"]:
        raise EditError("co giãn chạm tiếng trước")
    if hi is not None and after is not None and after.get("start_ms") is not None and hi > after["start_ms"]:
        raise EditError("co giãn chạm tiếng sau")
    for t in sel:
        if t["id"] in new:
            s, e = new[t["id"]]
            if cs(e) <= cs(s):
                raise EditError(f"'{t['text']}' quá ngắn sau khi co")
            t["start_ms"], t["end_ms"], t["source"] = s, e, "manual"


def op_split_token(p: dict, op: dict):
    idx = token_index(p)
    line, t = idx.get(op.get("id"), (None, None))
    if t is None:
        raise EditError(f"không có tiếng {op.get('id')!r}")
    if t.get("locked"):
        raise EditError("tiếng đã khóa")
    texts = [nfc(x) for x in op.get("texts") or tokenize(t["text"])]
    if len(texts) < 2:
        raise EditError("cần ít nhất hai phần để tách")
    for x in texts:
        safe_text(x, t["id"])
    at = op.get("at_ms")
    taken = used_ids(p)
    parts = []
    for k, x in enumerate(texts):
        if k == 0:
            nt = t
            nt["text"] = x
        else:
            nt = {"id": unique_id(p, f"{t['id']}s{k}", taken), "text": x, "start_ms": None, "end_ms": None,
                  "source": "manual", "locked": False, "spoken_form": None, "confidence": None,
                  "review_reasons": review_reasons(x)}
        parts.append(nt)
    s, e = t.get("start_ms"), t.get("end_ms")
    if len(parts) == 2 and at is not None and s is not None and e is not None and s < at < e:
        parts[0]["end_ms"], parts[1]["start_ms"], parts[1]["end_ms"] = at, at, e
    else:
        parts[0]["end_ms"] = None
        parts[-1]["end_ms"] = e
        for q in parts:
            q["review_reasons"] = q.get("review_reasons", []) + ["tách tiếng: đặt lại mốc"]
        if e is not None:
            parts[-1]["start_ms"] = None
    i = line["tokens"].index(t)
    line["tokens"][i + 1:i + 1] = parts[1:]
    line["text"] = " ".join(x["text"] for x in line["tokens"])


def op_merge_tokens(p: dict, op: dict):
    ids = op.get("ids") or []
    idx = token_index(p)
    if len(ids) < 2 or any(i not in idx for i in ids):
        raise EditError("cần ít nhất hai tiếng có thật để gộp")
    line = idx[ids[0]][0]
    pos = [line["tokens"].index(idx[i][1]) if idx[i][0] is line else -1 for i in ids]
    if -1 in pos or sorted(pos) != list(range(min(pos), min(pos) + len(pos))):
        raise EditError("chỉ gộp các tiếng liền nhau trong cùng một dòng")
    toks = [line["tokens"][i] for i in sorted(pos)]
    if any(t.get("locked") for t in toks):
        raise EditError("có tiếng đã khóa")
    first = toks[0]
    first["text"] = " ".join(t["text"] for t in toks)
    first["end_ms"] = toks[-1].get("end_ms")
    first["review_reasons"] = sorted({r for t in toks for r in t.get("review_reasons", [])})
    for t in toks[1:]:
        line["tokens"].remove(t)
    line["text"] = " ".join(x["text"] for x in line["tokens"])


def op_split_line(p: dict, op: dict):
    lines = p["lines"]
    li = next((i for i, x in enumerate(lines) if x["id"] == op.get("line_id")), None)
    if li is None:
        raise EditError(f"không có dòng {op.get('line_id')!r}")
    line = lines[li]
    k = next((i for i, t in enumerate(line["tokens"]) if t["id"] == op.get("before")), None)
    if not k:
        raise EditError("chọn tiếng đầu của phần sau (không phải tiếng đầu dòng)")
    new = {**{x: line.get(x) for x in ("role", "section_id")}, "id": unique_id(p, f"{line['id']}b"),
           "slot": None, "show_ms": None, "hide_ms": None, "review_reasons": [], "tokens": line["tokens"][k:]}
    line["tokens"] = line["tokens"][:k]
    for x in (line, new):
        x["text"] = " ".join(t["text"] for t in x["tokens"])
    line["hide_ms"] = None
    line["slot"] = None
    lines.insert(li + 1, new)
    _auto_rows_after(p, li)


def _auto_rows_after(p: dict, li: int):
    for x in p["lines"][li:]:
        x["slot"] = None


def op_merge_lines(p: dict, op: dict):
    lines = p["lines"]
    li = next((i for i, x in enumerate(lines) if x["id"] == op.get("line_id")), None)
    if li is None or li + 1 >= len(lines):
        raise EditError("không có dòng sau để gộp")
    a, b = lines[li], lines[li + 1]
    if op.get("with") and b["id"] != op["with"]:
        raise EditError("chỉ gộp với dòng ngay sau")
    a["tokens"] += b["tokens"]
    a["text"] = " ".join(t["text"] for t in a["tokens"])
    a["hide_ms"] = None
    a["review_reasons"] = a.get("review_reasons", []) + [r for r in b.get("review_reasons", []) if r not in a.get("review_reasons", [])]
    lines.pop(li + 1)
    p["countins"] = [c for c in p.get("countins", []) if c.get("line_id") != b["id"]]
    _auto_rows_after(p, li)


def op_set_line(p: dict, op: dict):
    line = line_index(p).get(op.get("id"))
    if line is None:
        raise EditError(f"không có dòng {op.get('id')!r}")
    n = p.get("duration_ms")
    for k in ("show_ms", "hide_ms"):
        if k in op:
            line[k] = _ms(op[k], line["id"], n)
    if "slot" in op:
        if op["slot"] not in (None, 0, 1):
            raise EditError("hàng phải là 0, 1 hoặc tự động")
        line["slot"] = op["slot"]
    if "role" in op:
        op_set_role(p, {"ids": [line["id"]], "role": op["role"]})
    if op.get("clear_reasons"):
        line["review_reasons"] = []


def op_set_role(p: dict, op: dict):
    """Who sings these lines: {"ids": [line, ...]} or {"section_id": ...}, "role". It changes colours only, no time: what a
    listener approved stays approved."""
    role = op.get("role")
    if role not in ROLES:
        raise EditError(f"vai không rõ {role!r}: {', '.join(ROLES)}")
    known = line_index(p)
    if op.get("section_id") is not None:
        lines = [line for line in p["lines"] if line.get("section_id") == op["section_id"]]
        if not lines:
            raise EditError(f"không có đoạn {op['section_id']!r}")
    else:
        ids = op.get("ids")
        if not isinstance(ids, list) or not ids:
            raise EditError("thiếu dòng để đặt vai")
        bad = next((x for x in ids if x not in known), None)
        if bad is not None:
            raise EditError(f"không có dòng {bad!r}")
        lines = [known[x] for x in ids]
    for line in lines:
        line["role"] = role
    return [f"{len(lines)} dòng: {ROLES[role]}"]


def op_edit_line_text(p: dict, op: dict):
    line = line_index(p).get(op.get("id"))
    if line is None:
        raise EditError(f"không có dòng {op.get('id')!r}")
    new_texts = tokenize(op.get("text", ""))
    if not new_texts:
        raise EditError("dòng không thể rỗng: dùng Xóa dòng")
    for x in new_texts:
        try:
            safe_text(x, line["id"])
        except TextError as e:
            raise EditError(str(e)) from None
    old = line["tokens"]
    pairs = align([t["text"] for t in old], new_texts)
    taken = used_ids(p)
    out = []
    for pr in pairs:
        if pr.ours is not None and pr.theirs is None:
            t = old[pr.ours]
            if t.get("locked"):
                raise EditError(f"không xóa được '{t['text']}': đã khóa")
            continue
        if pr.ours is None:
            x = new_texts[pr.theirs]
            out.append({"id": unique_id(p, f"{line['id']}T{len(out) + 1:02d}n", taken), "text": x, "start_ms": None,
                        "end_ms": None, "source": "manual", "locked": False, "spoken_form": None, "confidence": None,
                        "review_reasons": review_reasons(x) + ["tiếng mới thêm: đặt mốc"]})
            continue
        t = old[pr.ours]
        x = new_texts[pr.theirs]
        if x != t["text"]:
            if t.get("locked"):
                raise EditError(f"không sửa được '{t['text']}': đã khóa")
            t["text"] = x
            t["review_reasons"] = [r for r in t.get("review_reasons", []) if not r.startswith(("số:", "chữ viết", "không giống"))]
            t["review_reasons"] += review_reasons(x)
        out.append(t)
    line["tokens"] = out
    line["text"] = " ".join(t["text"] for t in out)


def op_delete_line(p: dict, op: dict):
    line = line_index(p).get(op.get("id"))
    if line is None:
        raise EditError(f"không có dòng {op.get('id')!r}")
    if any(t.get("locked") for t in line["tokens"]):
        raise EditError("dòng có tiếng đã khóa")
    p["lines"].remove(line)
    p["countins"] = [c for c in p.get("countins", []) if c.get("line_id") != line["id"]]


def op_insert_line(p: dict, op: dict):
    texts = tokenize(op.get("text", ""))
    if not texts:
        raise EditError("dòng mới rỗng")
    after = op.get("after")
    li = 0 if after is None else next((i + 1 for i, x in enumerate(p["lines"]) if x["id"] == after), None)
    if li is None:
        raise EditError("không thấy dòng đứng trước")
    taken = used_ids(p)
    lid = unique_id(p, f"L{len(p['lines']) + 1:02d}n", taken)
    toks = []
    for k, x in enumerate(texts, 1):
        safe_text(x, lid)
        toks.append({"id": unique_id(p, f"{lid}T{k:02d}", taken), "text": x, "start_ms": None, "end_ms": None,
                     "source": "manual", "locked": False, "spoken_form": None, "confidence": None,
                     "review_reasons": review_reasons(x)})
    p["lines"].insert(li, {"id": lid, "slot": None, "role": "solo", "section_id": None, "show_ms": None, "hide_ms": None,
                           "text": " ".join(texts), "review_reasons": [], "tokens": toks})
    _auto_rows_after(p, li)


def op_set_countin(p: dict, op: dict):
    lid = op.get("line_id")
    if lid not in line_index(p):
        raise EditError(f"không có dòng {lid!r}")
    p.setdefault("countins", [])
    p["countins"] = [c for c in p["countins"] if c.get("line_id") != lid]
    if op.get("auto"):
        return
    line = line_index(p)[lid]
    entry = line["tokens"][0].get("start_ms")
    if op.get("enabled") is False:
        p["countins"].append({"id": f"c-{lid}", "line_id": lid, "enabled": False, "ticks_ms": [], "entry_ms": entry})
        return
    ticks = op.get("ticks_ms")
    if not isinstance(ticks, list) or len(ticks) != 3 or any(type(x) is not int for x in ticks):
        raise EditError("cần đúng 3 mốc chấm (ms)")
    if entry is None:
        raise EditError("tiếng đầu dòng chưa có mốc")
    ticks = sorted(ticks)
    if not ticks[-1] < entry or ticks[0] < 0:
        raise EditError("chấm cuối phải trước tiếng đầu")
    p["countins"].append({"id": f"c-{lid}", "line_id": lid, "ticks_ms": ticks, "entry_ms": entry, "enabled": True})


def op_set_beats(p: dict, op: dict):
    beats = op.get("beats_ms")
    if not isinstance(beats, list) or any(type(x) is not int for x in beats):
        raise EditError("phách phải là danh sách mili giây")
    p["beats_ms"] = sorted(set(beats))
    src = op.get("source", "manual")
    if isinstance(src, dict):  # the machine's guess: what made it and how sure it was (media.beats)
        keep = ("kind", "method", "bpm", "clarity", "repeat", "on_beat", "even", "prior_bpm", "file")
        src = {k: src[k] for k in keep if k in src and isinstance(src[k], (str, int, float))}
        if not isinstance(src.get("kind"), str):
            raise EditError("nguồn phách cần 'kind'")
    elif not isinstance(src, str):
        raise EditError("nguồn phách không hợp lệ")
    p["beats_source"] = src


def op_set_meta(p: dict, op: dict):
    for k in ("title", "key_label", "genre_label"):
        if k in op:
            v = op[k] or ""
            if v:
                try:
                    safe_text(v, k)
                except TextError as e:
                    raise EditError(str(e)) from None
            p[k] = nfc(v)
    if "template" in op:
        p["template"] = str(op["template"])
    if "countins_auto" in op:
        p["countins_auto"] = bool(op["countins_auto"])
    if "release" in op:  # where it may go (core.gates checks the rights ledger against it): platform, channel, territories
        r = op["release"] or {}
        if not isinstance(r, dict):
            raise EditError("nơi phát hành không hợp lệ")
        out = {}
        for k in ("platform", "channel"):
            v = nfc(str(r.get(k) or "")).strip()
            if len(v) > 120:
                raise EditError(f"{k} quá dài")
            if v:
                try:
                    safe_text(v, k)
                except TextError as e:
                    raise EditError(str(e)) from None
                out[k] = v
        terr = r.get("territories") or []
        if isinstance(terr, str):
            terr = [x for x in terr.replace(",", ";").split(";")]
        terr = [str(x).strip().upper() for x in terr if str(x).strip()]
        if any(not x.replace("-", "").isalnum() or len(x) > 20 for x in terr):
            raise EditError("lãnh thổ ghi mã kiểu VN, US")
        if terr:
            out["territories"] = terr
        p["release"] = out
    if "settings" in op:
        for k, v in op["settings"].items():
            if k == "background_fit":
                if v not in ("crop", "pad"):
                    raise EditError("background_fit: crop hoặc pad")
                p["settings"][k] = v
            elif k in p["settings"] and type(v) is int:
                p["settings"][k] = v
            else:
                raise EditError(f"thiết lập không hợp lệ {k}")
    if "song" in op:
        for k, v in op["song"].items():
            if k in p["song"]:
                p["song"][k] = v


def op_fill_ends(p: dict, op: dict):
    """Tentative ends (asked for, never automatic): next start - gap, at most max_ms; marked to be heard"""
    gap, most = int(op.get("gap_ms", 40)), int(op.get("max_ms", 1500))
    seq = _order(p)
    ids = set(op.get("ids") or [t["id"] for t in seq])
    for i, t in enumerate(seq):
        if t["id"] not in ids or t.get("locked") or t.get("start_ms") is None or t.get("end_ms") is not None:
            continue
        nxt = next((x for x in seq[i + 1:] if x.get("start_ms") is not None), None)
        end = t["start_ms"] + most if nxt is None else min(nxt["start_ms"] - gap, t["start_ms"] + most)
        if cs(end) > cs(t["start_ms"]):
            t["end_ms"] = min(end, p.get("duration_ms") or end)
            t["review_reasons"] = t.get("review_reasons", []) + ["đuôi tạm: nghe và chỉnh"]


def op_apply_proposal(p: dict, op: dict):
    """An aligner's proposal for some tokens, accepted only where the token is unlocked and its times are still those the
    proposal was made from (base_start/base_end): a late result never overwrites newer work."""
    idx = token_index(p)
    applied, skipped = 0, []
    for tid, prop in (op.get("proposals") or {}).items():
        if tid not in idx:
            skipped.append(f"{tid}: không còn")
            continue
        t = idx[tid][1]
        if t.get("locked"):
            skipped.append(f"{tid}: đã khóa")
            continue
        if (t.get("start_ms"), t.get("end_ms")) != (prop.get("base_start"), prop.get("base_end")):
            skipped.append(f"{tid}: đã sửa sau khi gửi căn")
            continue
        if t["text"] != prop.get("text", t["text"]):
            skipped.append(f"{tid}: chữ đã đổi")
            continue
        a, b = prop.get("start_ms"), prop.get("end_ms")
        if a is None or b is None or b <= a:
            skipped.append(f"{tid}: đề xuất thiếu mốc")
            continue
        if not isinstance(t.get("before_ai"), dict):  # the times before any machine proposal: "Giữ bản cũ" goes back
            t["before_ai"] = {"start_ms": t.get("start_ms"), "end_ms": t.get("end_ms"), "source": t.get("source"),
                              "reasons": list(t.get("review_reasons", []))}
        t["start_ms"], t["end_ms"], t["source"] = a, b, "ai"
        t["confidence"] = prop.get("confidence")
        # the tentative times are gone, and their reason with them ("mốc tạm" is importers.timing.TEMP_REASON)
        kept = [r for r in t.get("review_reasons", []) if not r.startswith("mốc tạm")]
        t["review_reasons"] = kept + list(prop.get("reasons", []))
        applied += 1
    if applied:  # which model's marks are in the project (core.gates: a release waits on a model still under review)
        from .model import now_iso
        p.setdefault("proposals_applied", []).append({"model": str(op.get("model") or "không rõ")[:80],
                                                      "file": str(op.get("file") or "")[:200], "applied": applied,
                                                      "at": now_iso()})
    return [f"nhận {applied} đề xuất, bỏ {len(skipped)}"] + skipped[:20]


def op_listen(p: dict, op: dict):
    """A listener's verdict on the current timing (not a timing change): who, ok or not, a note"""
    by, note = _person(op)
    from .model import now_iso
    from .review import hashes
    rec = {"ok": bool(op.get("ok")), "by": by, "note": note, "at": now_iso(), "revision": int(p.get("revision", 0)) + 1,
           "timing_revision": p.get("timing_revision"),
           "backing_sha256": (p.get("assets", {}).get("backing") or {}).get("sha256"),
           "line_hashes": hashes(p)}  # an edit later reopens only the lines it changed (core.review)
    p["listening"] = rec
    p.setdefault("listening_log", []).append(rec)
    return ["đã ghi: " + ("đạt" if rec["ok"] else "chưa đạt") + " (" + by + ")"]


def _person(op: dict) -> tuple[str, str]:
    by = nfc(str(op.get("by") or "")).strip()
    note = nfc(str(op.get("note") or "")).strip()
    if not by:
        raise EditError("cần tên người nghe")
    if len(by) > 80 or len(note) > 500:
        raise EditError("tên hoặc ghi chú quá dài")
    for v, what in ((by, "tên"), (note, "ghi chú")):
        if v:
            try:
                safe_text(v, what)
            except TextError as e:
                raise EditError(str(e)) from None
    return by, note


def _line_of(p: dict, op: dict) -> dict:
    lid = op.get("line_id")
    line = line_index(p).get(lid) if isinstance(lid, str) else None
    if line is None:
        raise EditError(f"không có dòng {lid!r}")
    return line


def op_review_line(p: dict, op: dict):
    """A listener's verdict on one line as it is now (not a timing change): Đúng / Chữ chạy sớm / Chữ chạy muộn / Chưa
    rõ. With "hash", refused when the line changed since the listener heard it."""
    from .model import now_iso
    from .review import VERDICTS, line_hash
    line = _line_of(p, op)
    verdict = op.get("verdict")
    if verdict not in VERDICTS:
        raise EditError(f"lựa chọn nghe phải là {', '.join(VERDICTS)}")
    by, note = _person(op)
    h = line_hash(p, line)
    if op.get("hash") not in (None, h):
        raise EditError(f"dòng {line['id']} đã đổi sau khi nghe: nghe lại")
    # a syllable with no start cannot have been heard right; a missing end is a technical error the gates hold anyway
    if verdict == "ok" and any(t.get("start_ms") is None for t in line["tokens"]):
        raise EditError(f"dòng {line['id']} còn tiếng chưa có mốc: chưa duyệt được")
    rec = {"verdict": verdict, "by": by, "note": note, "at": now_iso(), "revision": int(p.get("revision", 0)) + 1,
           "hash": h}
    p.setdefault("line_reviews", {})[line["id"]] = rec
    p.setdefault("review_log", []).append({"line_id": line["id"], **rec})
    return [f"{line['id']}: {VERDICTS[verdict]} ({by})"]


def op_nudge_line(p: dict, op: dict):
    """Move a whole line by delta_ms (the review's 20 and 50 ms steps: later when the words run early, earlier when they
    run late). A touching syllable before it ends where the line now starts; the line's last syllable ends before the
    next one starts. Locked syllables are never moved."""
    line = _line_of(p, op)
    d = op.get("delta_ms")
    if type(d) is not int or not 0 < abs(d) <= 1000:
        raise EditError("độ nhích phải là số nguyên mili giây, khác 0, tối đa 1000")
    toks = line["tokens"]
    if any(t.get("start_ms") is None for t in toks):
        raise EditError(f"dòng {line['id']} còn tiếng chưa có mốc")
    if any(t.get("locked") for t in toks):
        raise EditError(f"dòng {line['id']} có tiếng đã khóa: mở khóa trước khi nhích cả dòng")
    seq = _order(p)
    i0 = next(i for i, t in enumerate(seq) if t["id"] == toks[0]["id"])
    before = next((x for x in reversed(seq[:i0]) if x.get("end_ms") is not None), None)
    after = next((x for x in seq[i0 + len(toks):] if x.get("start_ms") is not None), None)
    end = toks[-1].get("end_ms")  # a tapped line may have no end yet: it stays without one
    first, last = toks[0]["start_ms"] + d, (toks[-1]["start_ms"] if end is None else end) + d
    n = p.get("duration_ms") or 10**9
    if first < 0 or last > n:
        raise EditError("nhích ra ngoài bài")
    if before is not None and first < before["end_ms"] and (before.get("locked") or cs(first) <= cs(before["start_ms"])):
        raise EditError(f"chạm tiếng trước '{before['text']}' ({before['end_ms']} ms)")
    if after is not None and last > after["start_ms"]:
        last = after["start_ms"]
        if cs(last) <= cs(toks[-1]["start_ms"] + d):
            raise EditError(f"chạm tiếng sau '{after['text']}' ({after['start_ms']} ms)")
    if before is not None and first < before["end_ms"]:
        before["end_ms"] = first
        before["source"] = "manual"
    for t in toks:
        t["start_ms"] += d
        if t.get("end_ms") is not None:
            t["end_ms"] += d
        t["source"] = "manual"
    if end is not None:
        toks[-1]["end_ms"] = min(toks[-1]["end_ms"], last)
    for c in p.get("countins", []):  # a hand-placed count-in keeps its line's entry
        if c.get("line_id") == line["id"]:
            c["entry_ms"] = toks[0]["start_ms"]
    return [f"{line['id']}: nhích {d:+d} ms"]


def op_restore_line(p: dict, op: dict):
    """"Giữ bản cũ": a line's syllables back to their times before the machine's proposal (with the reasons they had
    then). The syllable before the line gets its old end back too when the proposal had moved it."""
    line = _line_of(p, op)
    old = [t for t in line["tokens"] if isinstance(t.get("before_ai"), dict)]
    if not old:
        raise EditError(f"dòng {line['id']} không có bản cũ (máy chưa đề xuất cho dòng này)")
    locked = [t["text"] for t in old if t.get("locked")]
    if locked:
        raise EditError(f"'{locked[0]}' đã khóa: mở khóa trước khi giữ bản cũ")
    seq = _order(p)
    i0 = next(i for i, t in enumerate(seq) if t["id"] == line["tokens"][0]["id"])
    before = seq[i0 - 1] if i0 else None
    group = list(old)
    if before is not None and isinstance(before.get("before_ai"), dict) and not before.get("locked"):
        group.insert(0, before)
    for t in group:
        b = t["before_ai"]
        if t is before:
            t["end_ms"] = b.get("end_ms")  # only its end: its start belongs to its own line
        else:
            t["start_ms"], t["end_ms"] = b.get("start_ms"), b.get("end_ms")
            t["source"] = b.get("source") if b.get("source") in SOURCES_OK else "import"
            t["review_reasons"] = list(b.get("reasons") or [])
            t.pop("confidence", None)
            del t["before_ai"]
    prev_end, prev = None, None
    for t in _order(p):
        a, e = t.get("start_ms"), t.get("end_ms")
        if a is not None and prev_end is not None and a < prev_end:
            raise EditError(f"bản cũ của '{t['text']}' chồng lên '{prev['text']}': sửa tay")
        if e is not None:
            prev_end, prev = e, t
    return [f"{line['id']}: giữ bản cũ ({len(old)} tiếng)"]


def op_anchor_section(p: dict, op: dict):
    """Section anchor: this syllable starts at start_ms and the rest of its section (the same sung pass) moves by the same
    amount; with to_end, everything after it too. For imported times that are off by a fixed amount from some point (an
    interlude made longer, another edit of the backing)."""
    idx = token_index(p)
    tid = op.get("id")
    if tid not in idx:
        raise EditError(f"không có tiếng {tid!r}")
    line, t = idx[tid]
    new = _ms(op.get("start_ms"), tid, p.get("duration_ms"), allow_none=False)
    if t.get("start_ms") is None:
        raise EditError(f"'{t['text']}' chưa có đầu: bấm mốc trước rồi mới neo")
    d = new - t["start_ms"]
    if d == 0:
        return ["không đổi"]
    sec = line.get("section_id")
    lines = p["lines"]
    li = next(i for i, x in enumerate(lines) if x["id"] == line["id"])
    span_lines = [line]
    for x in lines[li + 1:]:
        if not op.get("to_end") and (x.get("section_id") != sec or sec is None):
            break
        span_lines.append(x)
    moving = []
    for x in span_lines:
        for k in x["tokens"]:
            if x is line and line["tokens"].index(k) < line["tokens"].index(t):
                continue
            moving.append(k)
    locked = [k for k in moving if k.get("locked")]
    if locked:
        raise EditError(f"'{locked[0]['text']}' ({locked[0]['id']}) đã khóa trong đoạn: mở khóa hoặc neo sau tiếng đó")
    ids = {k["id"] for k in moving}
    before, after = _neighbours(p, ids)
    timed = [k for k in moving if k.get("start_ms") is not None or k.get("end_ms") is not None]
    lo = min(v for k in timed for v in (k.get("start_ms"), k.get("end_ms")) if v is not None) + d
    hi = max(v for k in timed for v in (k.get("start_ms"), k.get("end_ms")) if v is not None) + d
    n = p.get("duration_ms") or 10**9
    if lo < 0 or hi > n:
        raise EditError("dời ra ngoài bài")
    if before is not None and before.get("end_ms") is not None and lo < before["end_ms"]:
        raise EditError(f"chạm tiếng trước '{before['text']}' ({before['end_ms']} ms)")
    if after is not None and after.get("start_ms") is not None and hi > after["start_ms"]:
        raise EditError(f"chạm tiếng sau đoạn '{after['text']}' ({after['start_ms']} ms)")
    for k in timed:
        for f in ("start_ms", "end_ms"):
            if k.get(f) is not None:
                k[f] += d
        k["source"] = "manual"
        k["review_reasons"] = [r for r in k.get("review_reasons", []) if not r.startswith("lệch neo")]
    for x in span_lines:
        for f in ("show_ms", "hide_ms"):
            if x.get(f) is not None:
                x[f] = max(0, x[f] + d)
    moved = {k["id"] for k in timed}
    entered = {x["id"] for x in span_lines if x["tokens"] and x["tokens"][0]["id"] in moved}
    for c in p.get("countins", []):  # a hand-placed count-in goes with its line's entry
        if c.get("line_id") in entered:
            c["ticks_ms"] = [v + d for v in c.get("ticks_ms", [])]
            if c.get("entry_ms") is not None:
                c["entry_ms"] += d
    return [f"neo {'tới hết bài' if op.get('to_end') else 'đoạn'}: dời {len(moved)} tiếng {d:+d} ms"]


OPS = {
    "listen": op_listen, "anchor_section": op_anchor_section, "review_line": op_review_line,
    "nudge_line": op_nudge_line, "restore_line": op_restore_line,
    "set_token": op_set_token, "lock": op_lock, "shift": op_shift, "stretch": op_stretch, "split_token": op_split_token,
    "merge_tokens": op_merge_tokens, "split_line": op_split_line, "merge_lines": op_merge_lines, "set_line": op_set_line,
    "set_role": op_set_role,
    "edit_line_text": op_edit_line_text, "delete_line": op_delete_line, "insert_line": op_insert_line,
    "set_countin": op_set_countin, "set_beats": op_set_beats, "set_meta": op_set_meta, "fill_ends": op_fill_ends,
    "apply_proposal": op_apply_proposal,
}
