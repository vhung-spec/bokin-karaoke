"""K7: listening review line by line, so that an edit reopens only what it changed.

A line's fingerprint (`line_hash`) covers what a listener judged for that line: its words, its times, its count-in (the
stored one, or the beats an automatic one is made from) and the backing it plays over. A verdict on a line holds while
the fingerprint stays the same. The whole-song approval (`op_listen`) keeps the fingerprints of every line it was given
for: after an edit only the lines whose fingerprint changed need an ear again, and once each of them has a fresh "Đúng"
the song is approved again without listening to all of it.

Verdicts a listener gives a line (the four choices of the review):
  ok       Đúng
  early    Chữ chạy sớm: the words light before the voice (nudge them later)
  late     Chữ chạy muộn: the words light after the voice (nudge them earlier)
  unclear  Chưa rõ: needs another ear or a closer look
Only "ok" approves; the other three are open items until the line is changed and heard again. A line with no verdict of
its own is heard when the whole-song approval still holds for it (`song_cover`); a line's own verdict on the line as it
is now always wins over the song's.
"""

from __future__ import annotations

import hashlib
import json

VERDICTS = {"ok": "Đúng", "early": "Chữ chạy sớm", "late": "Chữ chạy muộn", "unclear": "Chưa rõ"}
COUNTIN_REACH_MS = 8000  # beats this far before a line's first syllable can make its automatic count-in


def _backing(p: dict) -> str | None:
    return (p.get("assets", {}).get("backing") or {}).get("sha256")


def line_hash(p: dict, line: dict) -> str:
    toks = [[t.get("id"), t.get("text"), t.get("start_ms"), t.get("end_ms")] for t in line.get("tokens", [])]
    first = next((t.get("start_ms") for t in line.get("tokens", []) if t.get("start_ms") is not None), None)
    stored = [[c.get("ticks_ms"), c.get("enabled", True)] for c in p.get("countins", []) if c.get("line_id") == line["id"]]
    beats = []
    if p.get("countins_auto") and not stored and first is not None:
        beats = [b for b in p.get("beats_ms") or [] if first - COUNTIN_REACH_MS <= b <= first]
    # "role" is always "solo" here: who sings a line changes its colour, not its times (approvals given before keep their mark)
    data = {"line": line["id"], "role": "solo", "tokens": toks, "countin": stored, "beats": beats,
            "backing": _backing(p)}
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def hashes(p: dict) -> dict[str, str]:
    return {line["id"]: line_hash(p, line) for line in p.get("lines", [])}


def line_state(p: dict, line: dict, h: str | None = None) -> dict:
    """{"state": waiting | stale | ok | early | late | unclear, "verdict", "by", "at"} for one line"""
    rec = (p.get("line_reviews") or {}).get(line["id"])
    if not rec:
        return {"state": "waiting"}
    out = {"verdict": rec.get("verdict"), "by": rec.get("by"), "at": rec.get("at"), "note": rec.get("note", "")}
    if rec.get("hash") != (h or line_hash(p, line)):
        return {"state": "stale", **out}
    return {"state": rec.get("verdict"), **out}


def song_cover(p: dict) -> tuple[dict, dict | None] | None:
    """The whole-song approval that still speaks for its lines: (record, the line fingerprints it was given for), or
    (record, None) for an approval from before K7 that still holds (same timing, same backing: every line). None when
    there is no approval, it was "chưa đạt", or the backing changed since."""
    rec = p.get("listening")
    if not rec or not rec.get("ok") or rec.get("backing_sha256") != _backing(p):
        return None
    then = rec.get("line_hashes")
    if isinstance(then, dict):
        return rec, then
    if rec.get("timing_revision") == p.get("timing_revision"):
        return rec, None
    return None


def changed_lines(p: dict, rec: dict) -> list[str] | None:
    """Lines whose fingerprint differs from the one a song approval was given for (new lines too), in song order; None
    when the approval kept no fingerprints (made before K7: the whole song is reopened by any timing change)."""
    then = rec.get("line_hashes")
    if not isinstance(then, dict):
        return None
    return [lid for lid, h in hashes(p).items() if then.get(lid) != h]


def reheard(p: dict, rec: dict, lines: list[str]) -> tuple[list[str], list[str]]:
    """Of the changed lines: those heard again ("Đúng" on their present fingerprint, given after the song approval), and
    those still waiting."""
    now = hashes(p)
    done, left = [], []
    for lid in lines:
        r = (p.get("line_reviews") or {}).get(lid) or {}
        fresh = r.get("verdict") == "ok" and r.get("hash") == now[lid] and int(r.get("revision") or 0) > int(
            rec.get("revision") or 0)
        (done if fresh else left).append(lid)
    return done, left


def where_line(p: dict) -> dict[str, str]:
    """Token, line and count-in IDs to their line ID (to group the checks by line)"""
    out = {}
    for line in p.get("lines", []):
        out[line["id"]] = line["id"]
        out[f"c-{line['id']}"] = line["id"]
        for t in line.get("tokens", []):
            out[t["id"]] = line["id"]
    for c in p.get("countins", []):
        if c.get("id") and c.get("line_id"):
            out[c["id"]] = c["line_id"]
    return out


def queue(p: dict, issues: list) -> list[dict]:
    """Every line in song order with what a listener should hear there (warnings and errors grouped by line), its
    review state and whether there are older times to compare with (before the machine's proposal)."""
    of = where_line(p)
    reasons: dict[str, list[dict]] = {}
    for i in issues:
        d = i if isinstance(i, dict) else i.as_dict()
        if d["level"] not in ("warning", "error") or d["where"] not in of:
            continue
        reasons.setdefault(of[d["where"]], []).append({"level": d["level"], "where": d["where"], "message": d["message"],
                                                       "start_ms": d.get("start_ms")})
    out = []
    cover = song_cover(p)
    for line in p.get("lines", []):
        h = line_hash(p, line)
        st = line_state(p, line, h)
        if cover and st["state"] in ("waiting", "stale"):  # no verdict of its own on the line as it is now
            rec, then = cover
            song = {"verdict": "ok", "by": rec.get("by"), "at": rec.get("at"), "note": "", "via": "song"}
            if then is None or then.get(line["id"]) == h:
                st = {"state": "ok", **song}  # heard in the whole-song approval, unchanged since
            elif then is not None:
                st = {"state": "stale", **song}  # changed after the whole-song approval: hear it again
        ts = [t for t in line["tokens"] if t.get("start_ms") is not None and t.get("end_ms") is not None]
        out.append({"line_id": line["id"], "text": " ".join(t["text"] for t in line["tokens"]),
                    "from_ms": ts[0]["start_ms"] if ts else None, "to_ms": ts[-1]["end_ms"] if ts else None,
                    "reasons": reasons.get(line["id"], []), "hash": h, **st,
                    "has_old": any(isinstance(t.get("before_ai"), dict) for t in line["tokens"]),
                    "locked": all(t.get("locked") for t in line["tokens"]) if line["tokens"] else False})
    return out


def summary(q: list[dict]) -> dict:
    """Counts for the first screen: lines with something to hear and what is left of them"""
    flagged = [x for x in q if x["reasons"] or x["state"] in ("stale", "early", "late", "unclear")]
    left = [x for x in flagged if x["state"] != "ok"]
    return {"lines": len(q), "to_hear": len(flagged), "left": len(left),
            "open_verdicts": sum(1 for x in q if x["state"] in ("early", "late", "unclear")),
            "first_left": left[0]["line_id"] if left else None}
