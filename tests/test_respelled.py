"""Suno's times for lyrics Suno sang from a respelled copy (Lời Đồng Âm): grouped back onto the approved syllables.
Made-up song and respelling only (no real lyrics)."""

from __future__ import annotations

import json
import random
import unicodedata as ud
from pathlib import Path

import pytest
from conftest import cli_json, run_cli

from bokin_karaoke.core import model
from bokin_karaoke.importers.create import create_project
from bokin_karaoke.importers.respelled import TONES, canon, group, looks_respelled, read_pieces

VOWELS = set("aăâeêioôơuưy")


def _toneless(c: str) -> str:
    return ud.normalize("NFC", "".join(x for x in ud.normalize("NFD", c) if x not in TONES))


def _swap_onset(w: str) -> str:
    """Another spelling sung the same (what the respelling tool does)"""
    low = w.lower()
    for a, b in (("ngh", "ng"), ("ng", "ngh"), ("gh", "g"), ("gi", "d"), ("tr", "ch"), ("ch", "tr"), ("ph", "f"),
                 ("kh", None), ("th", None), ("nh", None), ("qu", None), ("d", "gi"), ("s", "x"), ("x", "s"), ("c", "k"),
                 ("k", "c"), ("r", "d"), ("g", "gh"), ("y", "i")):
        if low.startswith(a):
            if b is None or (a == "gi" and len(low) > 2 and low[2] not in VOWELS and _toneless(low[2]) not in VOWELS):
                return w
            if a == "ngh" and low[3:4] not in ("i", "e", "ê"):
                return w
            out = b + w[len(a):]
            return out[0].upper() + out[1:] if w[0].isupper() else out
    return w


def _onset_len(w: str) -> int:
    n = 0
    while n < len(w) and _toneless(w[n].lower()) not in VOWELS:
        n += 1
    return n


def respell(p: dict, seed: int = 3) -> tuple[str, list[list[tuple[str, str, bool]]]]:
    """The approved lyrics of p respelled: onsets swapped, some syllables split after the onset, some lengthened by
    their last letter without a tone (a piece of its own or doubled in the piece). Returns the text and, per line, the
    pieces with the token id each belongs to and whether the piece is a lengthening letter of its own."""
    rng = random.Random(seed)
    text, per_line = [], []
    for line in p["lines"]:
        row = []
        for t in line["tokens"]:
            word = "".join(c for c in t["text"] if c.isalpha())
            punct = t["text"][len(t["text"].rstrip(".,!?")):]
            w = _swap_onset(word) if rng.random() < 0.6 else word
            k = _onset_len(w)
            parts = [w[:k], w[k:]] if 0 < k < len(w) and rng.random() < 0.35 else [w]
            last = _toneless(word[-1].lower())
            roll = rng.random()
            lengthened = roll < 0.35
            if lengthened:
                parts.append(last)
            elif roll < 0.5 and last not in VOWELS:
                parts[-1] += last
            parts[-1] += punct
            row += [(x, t["id"], lengthened and i == len(parts) - 1) for i, x in enumerate(parts)]
        per_line.append(row)
        text.append(" ".join(x for x, *_ in row))
    return "\n".join(text) + "\n", per_line


def suno_words(p: dict, per_line: list[list[tuple[str, str, bool]]], seed: int = 5
               ) -> tuple[list[dict], set[str], set[str]]:
    """Suno-like words for the respelled text, timed by the answer: each token's letters share its span evenly; a
    piece that ends a token is often written together with the first piece of the next one ("a suống"), a split onset
    with its rime. As on a real song, a word that is only a lengthening letter and the next syllable starts where that
    syllable starts, and the word before it ends there. Returns the rows, the ids of tokens whose start falls inside
    one of Suno's words, and those of them after lengthening letters only."""
    rng = random.Random(seed)
    span = {t["id"]: (t["start_ms"], t["end_ms"]) for _, t in model.all_tokens(p)}
    count = {}
    for row in per_line:
        for x, tid, _ in row:
            count[tid] = count.get(tid, 0) + sum(c.isalpha() for c in x)
    out, shared, held, seen = [], set(), set(), {}
    for row in per_line:
        cur: list[tuple[str, float, float, str, bool]] = []
        first = True
        for i, (x, tid, lengthening) in enumerate(row):
            a, b = span[tid]
            n0, n = seen.get(tid, 0), sum(c.isalpha() for c in x)
            seen[tid] = n0 + n
            step = (b - a) / count[tid]
            cur.append((x, a + step * n0, a + step * (n0 + n), tid, lengthening))
            nxt = row[i + 1][1] if i + 1 < len(row) else None
            joins_next_token = nxt is not None and nxt != tid and seen[tid] == count[tid] and rng.random() < 0.45
            joins_own_rime = nxt == tid and rng.random() < 0.5
            if joins_next_token:
                shared.add(nxt)
            elif not joins_own_rime:
                start = cur[0][1]
                own = [c for c in cur if c[3] == cur[0][3]]
                if (len(own) < len(cur) and all(c[4] for c in own) and out and out[-1]["_tid"] == cur[0][3]):
                    start = cur[len(own)][1]  # the next syllable's start; the word before is held up to it
                    out[-1]["end_s"] = round(start / 1000, 3)
                    held.add(cur[len(own)][3])
                out.append({"word": ("\n" if first else " ") + " ".join(y for y, *_ in cur),
                            "start_s": round(start / 1000, 3), "end_s": round(cur[-1][2] / 1000, 3),
                            "success": True, "p_align": 1, "_tid": cur[-1][3]})
                cur, first = [], False
    for r in out:
        del r["_tid"]
    return out, shared, held


@pytest.fixture(scope="module")
def answer(short_song) -> dict:
    return json.loads((short_song / "moc-chuan.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def sung(answer, tmp_path_factory) -> tuple[Path, Path, set[str], list[dict]]:
    d = tmp_path_factory.mktemp("doi-chu")
    text, per_line = respell(answer)
    rows, shared, held = suno_words(answer, per_line)
    (d / "loi-suno.txt").write_text(text, encoding="utf-8")
    (d / "suno.json").write_text(json.dumps({"words": rows}, ensure_ascii=False), encoding="utf-8")
    return d / "loi-suno.txt", d / "suno.json", shared, rows, held


def test_respellings_read_the_same():
    for a, b in (("kon", "con"), ("Triều", "Chiều"), ("dờ", "giờ"), ("dì", "gì"), ("Iêu", "Yêu"), ("fố", "phố"),
                 ("Nghồi", "Ngồi"), ("ghỗ", "gỗ"), ("xông", "sông"), ("dừng", "rừng"), ("dề", "về"), ("li", "lý"),
                 ("quí", "quý"), ("hoà", "hòa"), ("kéo", "kéo"), ("chở", "trở")):
        assert canon(a) == canon(b), (a, b)
    for a, b in (("sông", "sâng"), ("nan", "nang"), ("lan", "nan"), ("ba", "bà ba")):
        assert canon(a) != canon(b), (a, b)


def test_lengthening_letters_stay_with_their_syllable():
    pieces = read_pieces("[Verse]\nTr iều u nay y m ưa a suốngg b ến n sưa\nMưa a à à thuyềnn")
    g = group(["Chiều", "nay", "mưa", "xuống", "bến", "xưa", "Mưa", "à", "à", "thuyền"], pieces)
    got = [(k, [p.text for p in pieces[a:b]]) for k, _, a, b in g]
    assert got == [("match", ["Tr", "iều", "u"]), ("match", ["nay", "y"]), ("match", ["m", "ưa", "a"]),
                   ("match", ["suốngg"]), ("match", ["b", "ến", "n"]), ("match", ["sưa"]), ("match", ["Mưa", "a"]),
                   ("match", ["à"]), ("match", ["à"]), ("match", ["thuyềnn"])]


def test_a_word_sung_otherwise_and_an_extra_piece_are_reported():
    pieces = read_pieces("Kon thuyền nh ỏ o ơi ơi đợi người tr ở ơ qua")
    g = group(["Con", "thuyền", "nhỏ", "đợi", "người", "đưa", "qua"], pieces)
    kinds = [(k, [p.text for p in pieces[a:b]]) for k, _, a, b in g]
    assert ("subst", ["tr", "ở", "ơ"]) in kinds and ("extra", ["ơi", "ơi"]) in kinds
    assert [k for k, _ in kinds].count("match") == 6


def test_times_of_the_respelled_take_land_on_the_approved_syllables(short_song, answer, sung, tmp_path):
    loi_suno, suno, shared, rows, held = sung
    p, rep = create_project(tmp_path / "du-an", title="Bài thử đổi chữ", backing=short_song / "dem.wav",
                            lyrics=short_song / "loi.txt", timing=suno, sung_lyrics=loi_suno)
    t = rep["timing"]
    toks = [x for _, x in model.all_tokens(p)]
    assert t["stats"]["same"] == len(toks) and t["tokens_with_times"] == len(toks), t
    assert any("đổi chữ" in n for n in t["notes"])
    assert p["imports"][-1]["sung_lyrics"]["file"] == "loi-suno.txt"
    want = {x["id"]: (x["start_ms"], x["end_ms"]) for _, x in model.all_tokens(answer)}
    longest = max(round((r["end_s"] - r["start_s"]) * 1000) for r in rows)
    exact = 0
    for i, x in enumerate(toks):
        a, b = want[x["id"]]
        nxt = toks[i + 1]["id"] if i + 1 < len(toks) else None
        if x["id"] not in shared:
            assert abs(x["start_ms"] - a) <= 2, (x["id"], x["start_ms"], a)
            exact += 1
        else:
            assert abs(x["start_ms"] - a) <= longest
        if nxt not in shared:
            assert abs(x["end_ms"] - b) <= 2, (x["id"], x["end_ms"], b)
        temp = [r for r in x["review_reasons"] if r.startswith("mốc tạm")]
        assert not temp or x["id"] in shared
    assert exact >= len(toks) // 2 and shared
    flagged = [x for x in toks if any(r.startswith("mốc tạm: ranh giới") for r in x["review_reasons"])]
    assert flagged and all(x["id"] in shared for x in flagged)
    # after lengthening letters only: on the next syllable's start, the syllable before held up to it; still listened to
    assert held and held < shared
    for i, x in enumerate(toks):
        if x["id"] in held:
            assert abs(x["start_ms"] - want[x["id"]][0]) <= 2, (x["id"], x["start_ms"], want[x["id"]])
            assert toks[i - 1]["end_ms"] == x["start_ms"]
            assert any("sau chữ kéo dài" in r for r in x["review_reasons"] if r.startswith("mốc tạm: ranh giới"))
        elif x["id"] in shared:
            assert not any("sau chữ kéo dài" in r for r in x["review_reasons"])
    assert any("sau chữ kéo dài" in n for n in t["notes"])


def test_suno_wrote_a_letter_differently(short_song, sung, tmp_path):
    loi_suno, _, _, rows, _ = sung
    rows = json.loads(json.dumps(rows))
    i = next(k for k, r in enumerate(rows) if len([c for c in r["word"] if c.isalpha()]) >= 3)
    rows[i]["word"] = rows[i]["word"].replace(next(c for c in rows[i]["word"] if c.isalpha()), "", 1)
    f = tmp_path / "suno-thieu-chu.json"
    f.write_text(json.dumps({"words": rows}, ensure_ascii=False), encoding="utf-8")
    _, rep = create_project(tmp_path / "du-an", title="Bài thử", lyrics=short_song / "loi.txt", timing=f,
                            sung_lyrics=loi_suno)
    assert rep["timing"]["tokens_with_times"] == rep["timing"]["tokens"]
    assert any("chữ cái của lời đổi chữ không có trong mốc Suno" in n for n in rep["timing"]["notes"])


def test_command_line_and_the_respelled_text_given_as_the_lyrics(short_song, sung, tmp_path):
    loi_suno, suno, *_ = sung
    rep = cli_json("tao", tmp_path / "a", "--ten", "Bài thử", "--loi", short_song / "loi.txt", "--moc", suno,
                   "--loi-suno", loi_suno, "--lech-ms", "-50")
    assert rep["timing"]["stats"]["same"] == rep["tokens"]
    rep = cli_json("nhap-moc", tmp_path / "a", suno, "--loi-suno", loi_suno)
    assert rep["stats"]["same"] == rep["tokens"]
    # the respelled copy is not the text to show
    rep = cli_json("tao", tmp_path / "b", "--ten", "Bài thử", "--loi", loi_suno)
    assert any("đổi chữ" in w for w in rep["warnings"])
    approved = [t for line in short_song.joinpath("loi.txt").read_text(encoding="utf-8").splitlines()
                if not line.startswith("[") for t in line.split()]
    assert not looks_respelled(approved)[0]
    # a respelled lyric with LRC times is refused in plain words
    lrc = tmp_path / "x.lrc"
    lrc.write_text("[00:29.00]Chiều nay\n", encoding="utf-8")
    r = run_cli("nhap-moc", tmp_path / "a", lrc, "--loi-suno", loi_suno, check=False)
    assert r.returncode == 2 and "Suno" in r.stderr and "Traceback" not in r.stderr


def test_the_editor_server_takes_the_respelled_lyrics(short_song, sung, tmp_path):
    import shutil

    from fastapi.testclient import TestClient

    from bokin_karaoke.api.server import create_app
    loi_suno, suno, *_ = sung
    work = tmp_path / "lam"
    (work / "nhac").mkdir(parents=True)
    for f in (short_song / "dem.wav", short_song / "loi.txt", loi_suno, suno):
        shutil.copy(f, work / "nhac")
    c = TestClient(create_app([work], "phien-thu-0123456789", 8791), base_url="http://127.0.0.1:8791")
    h = {"X-Bokin-Token": "phien-thu-0123456789"}
    r = c.post("/api/create", headers=h, json={"dir": "0/", "folder": "doi-chu", "title": "Bài thử", "files": {
        "backing": "0/nhac/dem.wav", "lyrics": "0/nhac/loi.txt", "timing": f"0/nhac/{suno.name}",
        "sung_lyrics": f"0/nhac/{loi_suno.name}"}})
    assert r.status_code == 200, r.text
    t = r.json()["report"]["timing"]
    assert t["stats"]["same"] == t["tokens"] and any("đổi chữ" in n for n in t["notes"])
    v = r.json()
    r = c.post("/api/import-timing", headers=h, json={"key": v["key"], "base_revision": v["project"]["revision"],
                                                      "file": f"0/nhac/{suno.name}", "sung_lyrics": f"0/nhac/{loi_suno.name}"})
    assert r.status_code == 200, r.text
    assert r.json()["import"]["stats"]["same"] == t["tokens"]
