from copy import deepcopy
import json
import re
import unittest
import unicodedata
from karaoke_demo import ROOT, compile_ass, tags, validate, clock, cs
from score_timing import score


class Fixture(unittest.TestCase):
    def setUp(self):
        self.p=json.loads((ROOT/"example/demo.json").read_text(encoding="utf-8"))
        self.line=self.p["lines"][0]
        self.t=self.line["tokens"][0]

    def test_two_slot_and_24_tokens(self):
        data=compile_ass(self.p)
        self.assertEqual(data.count(r"\kf"),24)
        self.assertEqual(data.count(",Song,"),4)
        self.assertEqual(data.count(",Cue,"),6)

    def test_gap_and_hold(self):
        self.assertIn(r"{\k180}\h{\kf49}Trăng",tags(self.line))
        self.assertIn(r"lên{\k46}\h{\kf35}bên",tags(self.line))
        self.assertIn(r"{\kf330}em…",tags(self.p["lines"][-1]))

    def test_absolute_rounding(self):
        self.assertEqual(clock(3599999),"1:00:00.00")
        self.t["end_ms"]+=6
        self.line["tokens"][1]["start_ms"]+=3
        for l in self.p["lines"]:
            v=tags(l)
            durations=list(map(int,re.findall(r"\\kf?(\d+)",v)))
            self.assertEqual(sum(durations),cs(l["tokens"][-1]["end_ms"])-cs(l["show_ms"]))

    def test_nfc_and_no_input_mutation(self):
        self.t["text"]=unicodedata.normalize("NFD","Trăng")
        before=deepcopy(self.p)
        self.assertIn("Trăng",compile_ass(self.p))
        self.assertEqual(self.p,before)

    def test_unsafe_rejected(self):
        for s in [r"{\pos(0,0)}",r"\N","a\nb","", "a\x00b"]:
            self.t["text"]=s
            with self.assertRaises(ValueError):
                compile_ass(self.p)

    def test_overlapping_lines_same_slot(self):
        self.p["lines"][1]["slot"]=0
        with self.assertRaises(ValueError):
            validate(self.p)

    def test_overlap_across_slots(self):
        self.p["lines"][1]["tokens"][0]["start_ms"]=7680
        with self.assertRaises(ValueError):
            validate(self.p)

    def test_invalid_duration(self):
        for end in [3000,3001,4400,False,3300.0,32200]:
            self.t["end_ms"]=end
            with self.assertRaises(ValueError):
                validate(self.p)

    def test_repeated_lyric_unique_ids(self):
        self.line["tokens"][1]["text"]=self.t["text"]
        validate(self.p)
        self.line["tokens"][1]["id"]=self.t["id"]
        with self.assertRaises(ValueError):
            validate(self.p)

    def test_wrong_count_in(self):
        self.p["countins"][0]["entry_ms"]=3200
        with self.assertRaises(ValueError):
            validate(self.p)

    def test_grade_offset(self):
        p=deepcopy(self.p)
        for l in p["lines"]:
            for t in l["tokens"]:
                t["start_ms"]+=191
                t["end_ms"]+=191
        report=score(self.p,p)
        self.assertEqual(report["onset"]["median_signed_ms"],191)
        self.assertEqual(report["offset"]["p90_abs_ms"],191)
        self.assertEqual(report["onset_within_150ms_all_gold"],0)
        self.assertEqual(report["held_offset"]["n"],2)

    def test_grade_partial(self):
        p=deepcopy(self.p)
        p["lines"][0]["tokens"].pop()
        p["lines"][1]["tokens"][0]["text"]="Khác"
        p["lines"][2]["tokens"][0]["start_ms"]=None
        q=score(self.p,p)
        self.assertEqual(q["matched_n"],21)
        self.assertEqual(q["mean_iou_all_gold"],.875)
        self.assertEqual(q["missing_ids"],["L01T06"])
        self.assertEqual(q["invalid_ids"],["L03T01"])
        self.assertEqual(q["text_mismatch_ids"],["L02T01"])

    def test_grade_mixed_versions(self):
        d=deepcopy(self.p)
        d["project_id"]="other"
        with self.assertRaises(ValueError):
            score(self.p,d)
