"""
Four-player data inventory and training readiness - src/stroke_doubles/{data_inventory,
training_readiness}.py and scripts/four_player_training_readiness.py.

    python tests/test_four_player_training_readiness.py      (or pytest)

Synthetic only: invented folders in a temporary directory laid out like the two external
sources (Drone_BD_ControlArea, Badminton hit detection), invented annotation rows, invented
candidate events and invented byte strings standing in for checkpoints. No dataset, video or
checkpoint is fetched, extracted, loaded or executed, and nothing is trained. The tests prove the
inventory finds what is there (and only that), that no field becomes a label it does not encode,
that splits cannot leak, and that the training decision follows the evidence.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact_events import evaluation as _EV                         # noqa: E402,F401
from src.stroke_doubles import data_inventory as DI                      # noqa: E402
from src.stroke_doubles import doubles_datasets as DD                    # noqa: E402
from src.stroke_doubles import external_sources as ES                    # noqa: E402
from src.stroke_doubles import shared_interface as SI                    # noqa: E402
from src.stroke_doubles import training_readiness as TR                  # noqa: E402

_PASSED, _FAILED = [], []
TAX = {"id": "t4", "labels": ["smash", "clear", "drop"], "owner_approval_reference": "own-1"}
BOX_COLS = ["p%d%s" % (k, s) for k in range(1, 5)
            for s in ("x_output0", "y_output0", "x_output2", "y_output2")]


# ==================================================================== fixtures
class Tree:
    """A temporary folder; files are written from {relative path: text or bytes}."""

    def __init__(self, files=None):
        self.dir = tempfile.mkdtemp(prefix="fp6_")
        for rel, content in (files or {}).items():
            self.write(rel, content)

    def write(self, rel, content):
        full = os.path.join(self.dir, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as fh:
            fh.write(content if isinstance(content, bytes) else content.encode("utf-8"))
        return full

    def files(self):
        out = []
        for dp, _, fn in os.walk(self.dir):
            out += [os.path.relpath(os.path.join(dp, f), self.dir).replace(os.sep, "/")
                    for f in fn]
        return sorted(out)

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def drone_csv(rows, extra_cols=()):
    """rows: [(frame, [box or None] * 4, shuttle or None)] in the source's column form."""
    head = ["frame"] + BOX_COLS + ["shuttle_x", "shuttle_y"] + list(extra_cols)
    lines = [",".join(head)]
    for frame, boxes, shuttle in rows:
        cells = [str(frame)]
        for b in boxes:
            cells += ["", "", "", ""] if b is None else [str(v) for v in b]
        cells += [str(shuttle[0]), str(shuttle[1])] if shuttle else ["", ""]
        cells += ["x"] * len(extra_cols)
        lines.append(",".join(cells))
    return "\n".join(lines) + "\n"


FOUR = [(100, 100, 140, 200), (300, 100, 340, 200), (100, 500, 140, 600), (300, 500, 340, 600)]


def hit_csv(values, extra=""):
    return "frame,player_hit,rally_bound\n" + "".join(
        "%s,%s,0\n" % (f, v) for f, v in values) + extra


def cand(**kw):
    """A candidate event that screens clean; keyword arguments replace whole fields."""
    ev = {"event_id": "e1", "source": "synthetic", "match_id": "m1", "rally_id": "r1",
          "frame": 100, "frame_scope": "MATCH", "fps": 30.0,
          "hit": {"provenance": "OBSERVED", "timing_uncertainty_frames": 1},
          "hitter": {"kind": "PERSON_BOX", "provenance": "HUMAN"},
          "stroke": {"status": "LABELLED", "label": "smash", "taxonomy": "t4"}}
    ev.update(kw)
    return ev


def reasons(ev, taxonomy=None):
    return TR.screen_event(ev, taxonomy or TAX)["reasons"]


def fake_video_probe(path):
    """Stands in for the container probe: a synthetic file is not a real video."""
    return {"present": True, "frames": 300, "fps": 30.0, "width": 1920, "height": 1080}


# ==================================================================== 1. discovery
def test_01_discovery_and_missing_files():
    empty = Tree()
    other = Tree({"videos/match1.mp4": b"not ours", "anything/All.csv": "a\n",
                  "x/train_samples.csv": "a\n", "set/videos/BD_final.mp4": b"v",
                  "labels/hit.csv": "frame,player_hit\n1,1\n"})
    try:
        doc = DI.inventory({"empty": empty.dir, "gone": os.path.join(empty.dir, "nope")})
        assert doc["assets"] == []
        assert {s["root"]: s["exists"] for s in doc["searched"]} == {"empty": True,
                                                                     "gone": False}
        for src in ("drone_bd", "hit_detection"):
            t = doc["eligibility"][src]["tasks"]
            assert t["perception"]["status"] == t["hit_timing"]["status"] == DI.MISSING_DATA
            assert t["stroke_training"]["status"] == DI.INELIGIBLE
            assert t["stroke_training"]["reason"] == "SOURCE_SCHEMA_HAS_NO_SUCH_LABELS"
            assert all(m["expected"] for m in t["perception"]["missing"])
        assert [m["kind"] for m in doc["eligibility"]["hit_detection"]["tasks"]["hit_timing"][
            "missing"]] == ["video", "hit_labels"]
        # a folder with a common name is NOT this source: nothing is attributed by name alone
        assert DI.inventory({"other": other.dir})["assets"] == []
    finally:
        empty.close()
        other.close()
    z = Tree({"am_doubles/match_a/r1.txt": "inside the archive"})
    t = Tree({"datacsv/BD12/Rally-1/1.csv": drone_csv([(0, FOUR, None), (1, FOUR, (5, 6))]),
              "Study_Videos/BD12/Rally-1/1.mp4": b"\x00\x01 not a real container",
              "datacsv/BD12/Rally-2/1.csv": "frame,a\n1\n2,3,4\n",
              "am_doubles/match_a/player_hit/r1.mp4_player_hit.csv": hit_csv([(0, 0), (1, 1)]),
              "am_doubles/match_a/rally_video/r1.mp4": b"\x00\x02",
              "am_doubles_gtpose/match_a/r1_gtpose.csv": "Frame,id,x1,y1,x2,y2\n0,1,1,1,2,2\n",
              "mm_weights/shuttlepose/150.index": b"\x93weights bytes"})
    try:
        with zipfile.ZipFile(os.path.join(t.dir, "am_doubles.zip"), "w") as zf:
            zf.write(os.path.join(z.dir, "am_doubles", "match_a", "r1.txt"), "match_a/r1.txt")
        before = t.files()
        doc = DI.inventory({"synthetic": t.dir})
        assert t.files() == before, "the inventory created or extracted a file"
        by = {a["path"]: a for a in doc["assets"]}
        assert len(by) == 8 and all(a["root"] == "synthetic" for a in by.values())
        assert t.dir not in json.dumps(doc) and os.path.basename(t.dir) not in json.dumps(doc)
        csv1 = by["datacsv/BD12/Rally-1/1.csv"]
        assert (csv1["source"], csv1["kind"], csv1["role"]) == ("drone_bd", "frame_csv",
                                                                DI.ORIGINAL)
        raw = open(os.path.join(t.dir, "datacsv", "BD12", "Rally-1", "1.csv"), "rb").read()
        assert csv1["sha256"] == hashlib.sha256(raw).hexdigest() and csv1["bytes"] == len(raw)
        assert csv1["readable"] is True and csv1["complete"] is True
        assert by["datacsv/BD12/Rally-2/1.csv"]["complete"] is False
        assert by["datacsv/BD12/Rally-2/1.csv"]["why"] == "CSV_RAGGED_ROWS"
        vid = by["Study_Videos/BD12/Rally-1/1.mp4"]
        assert vid["kind"] == "video" and vid["complete"] is False       # no frames in it
        arch = by["am_doubles.zip"]
        assert arch["role"] == DI.ARCHIVE and arch["extracted"] is False
        w = by["mm_weights/shuttlepose/150.index"]
        assert w["role"] == DI.MODEL and w["complete"] is None and "never loaded" in w["why"]
        e = doc["eligibility"]
        # a broken video does not satisfy "a video is present"
        miss = e["drone_bd"]["tasks"]["perception"]
        assert miss["status"] == DI.MISSING_DATA
        assert miss["missing"] == [{"kind": "video", "expected": DI.EXPECTED_LAYOUT["drone_bd"][
            "video"], "on_disk_but_unusable": 1}]
        assert e["hit_detection"]["archives_not_extracted"] == 1
        # with whole videos the files are all there - and the use gate still refuses
        real = DD.video_meta
        DD.video_meta = fake_video_probe
        try:
            e2 = DI.inventory({"synthetic": t.dir})["eligibility"]
        finally:
            DD.video_meta = real
        for src in ("drone_bd", "hit_detection"):
            for task in ("perception", "hit_timing"):
                got = e2[src]["tasks"][task]
                assert got["status"] == DI.INELIGIBLE and got["reason"] == "USE_GATE_REFUSES"
                assert "NO_LICENCE_DECLARED" in got["use_gate"]["reasons"]
            assert e2[src]["tasks"]["stroke_training"]["status"] == DI.INELIGIBLE
            assert e2[src]["tasks"]["stroke_training"]["data_present"] is True
        assert not any(v["status"].startswith("ELIGIBLE") for s in e2.values()
                       for v in s["tasks"].values())
    finally:
        t.close()
        z.close()


# ==================================================================== 2. malformed rows
def test_02_malformed_annotations_and_invalid_timestamps():
    bad_box = [(float("nan"), 1, 2, 3), None, (5, 5, 4, 9), FOUR[3]]
    t = Tree({"datacsv/BD12/Rally-1/1.csv": drone_csv(
        [(0, FOUR, (10, 20)), (1, FOUR, None), (1, FOUR, None), ("x", FOUR, None),
         (-3, FOUR, None), (2, bad_box, None)], extra_cols=("hitter", "stroke")),
        "datacsv/BD13/Rally-1/1.csv": b"\xff\xfe\x00 not text",
        "am_doubles/match_a/player_hit/r1.mp4_player_hit.csv": hit_csv(
            [(0, 0), (1, 1), (2, 1), (3, 0), (4, 2), (5, 2), (6, 2), (7, 0), (8, 7), (8, 1),
             ("q", 1), (2, 2)], extra="9,,0\n"),
        "am_doubles/match_a/ball_trajectory/r1_ball.csv": "Frame,Visibility,X,Y\n0,1,5,5\n"})
    try:
        doc = DI.inventory({"s": t.dir})
        d, h = doc["counts"]["drone_bd"], doc["counts"]["hit_detection"]
        assert d["frames_annotated"] == 3 and d["frames_duplicate"] == 1
        assert d["rows_invalid"] == 2 and d["annotation_files_unreadable"] == 1
        assert d["player_annotations"] == 4 + 4 + 1          # only whole, positive boxes
        assert d["shuttle_annotations"] == 1
        assert (d["matches_or_sessions"], d["rallies"]) == (2, 2)
        # columns the source does not define are never read as labels
        assert d["individual_hitter_identities"] == d["stroke_class_labels"] == 0
        assert h["frames_annotated"] == 9 and h["hit_labelled_frames"] == 6
        assert h["hit_events"] == 3                            # runs: frames 1-2, 4-6 and 8
        assert h["rows_invalid"] == 3 and h["frames_duplicate"] == 1
        assert h["shuttle_annotations"] == 1
        assert h["individual_hitter_identities"] == h["stroke_class_labels"] == 0
    finally:
        t.close()
    for bad in (-1, "3", True, 2.5, None):
        assert "FRAME_INVALID" in reasons(cand(frame=bad)), bad
    for bad in (0, -30.0, float("nan"), None, "30"):
        assert "FPS_INVALID" in reasons(cand(fps=bad)), bad
    assert "HIT_TIMING_UNCERTAINTY_INVALID" in reasons(cand(hit={
        "provenance": "OBSERVED", "timing_uncertainty_frames": -1}))
    assert reasons("row") == ["EVENT_NOT_AN_OBJECT"]
    assert "MISSING:match_id" in reasons(cand(match_id=None))
    assert reasons(cand()) == []


# ==================================================================== 3. frame offsets
def test_03_frame_offset_conversion():
    assert reasons(cand(frame_scope="CLIP")) == ["CLIP_LOCAL_FRAME_WITHOUT_VERIFIED_OFFSET"]
    assert reasons(cand(frame_scope="CLIP", frame_offset_verified="yes")) == [
        "CLIP_LOCAL_FRAME_WITHOUT_VERIFIED_OFFSET"]
    assert reasons(cand(frame_scope="CLIP", frame_offset_verified=True)) == []
    assert reasons(cand(frame_scope=None)) == ["FRAME_SCOPE_UNDECLARED"]
    rows = [{"frame": 7, **{c: v for c, v in zip(BOX_COLS, [x for b in FOUR for x in b])}}]
    p = ES.parse_drone_bd_rows(rows, 1920, 1080, fps=30.0, frame_offset=100)
    assert (p["frames"][0]["source_frame"], p["frames"][0]["frame_index"]) == (7, 107)
    # a declared offset is a declaration: the result never calls it a match frame
    assert p["frame_scope"] == "CLIP" and p["frame_offset_verified"] is False
    c = ES.to_contacts(ES.parse_hit_predictions([{"frame": 40, "label": "hit_far"}]), 30.0,
                       frame_offset=500)[0]
    sp = c["source_prediction"]
    assert (c["frame_index"], sp["source_frame"]) == (540, 40)       # the original is kept
    assert sp["timing_uncertainty_frames"] == ES.HIT_DETECTION["label_relax_frames"] == 6
    assert sp["timing_uncertainty_window"] == [534, 540]
    assert sp["within_project_tolerance"] == "NOT_VALIDATED"
    assert ES.HIT_DETECTION["prediction_index_to_frame_offset"] == 13
    from src.contact_events.evaluation import tolerance_frames
    assert sp["timing_uncertainty_frames"] > tolerance_frames(30.0)   # 6 > 5: not within it
    assert "HIT_TIMING_UNCERTAINTY_EXCEEDS_PROJECT_TOLERANCE" in reasons(cand(hit={
        "provenance": "OBSERVED", "timing_uncertainty_frames": 6}))
    assert reasons(cand(hit={"provenance": "OBSERVED", "timing_uncertainty_frames": 5})) == []
    # a human-labelled frame that is not the contact (a dataset's "shot start") is not a hit time
    assert reasons(cand(hit={"provenance": "OBSERVED", "contact_frame_validated": False})) == [
        "HIT_FRAME_IS_NOT_A_VALIDATED_CONTACT_FRAME"]
    assert reasons(cand(hit={"provenance": "OBSERVED", "contact_frame_validated": True})) == []


# ==================================================================== 4. slots
def test_04_p1_p4_are_slots_not_stable_identities():
    assert reasons(cand(hitter={"kind": "SLOT", "slot": "P3", "provenance": "HUMAN"})) == [
        "HITTER_IS_A_SLOT_NOT_AN_IDENTITY"]
    assert reasons(cand(hitter={"kind": "DATASET_IDENTITY_UNMAPPED", "provenance": "HUMAN"})) \
        == ["HITTER_IDENTITY_NOT_MAPPED_TO_A_TRACK"]
    assert reasons(cand(hitter={"kind": "TRACK_VERIFIED", "provenance": "HUMAN"})) == [
        "HITTER_MAPPING_NOT_RECORDED"]
    assert reasons(cand(hitter={"kind": "TRACK_VERIFIED", "provenance": "HUMAN",
                                "mapping_reference": "map-7"})) == []
    assert "P1_P4_ARE_COLUMN_SLOTS_NOT_IDENTITIES" in DI.SCHEMA_GAPS["drone_bd"]
    rows = [{"frame": 0, **{c: v for c, v in zip(BOX_COLS, [x for b in FOUR for x in b])}}]
    players = ES.parse_drone_bd_rows(rows, 1920, 1080)["frames"][0]["players"]
    assert [p["dataset_slot"] for p in players] == ["P1", "P2", "P3", "P4"]
    assert all(p["track_id"] is None for p in players)


# ==================================================================== 5. near / far
def test_05_near_far_is_a_side_and_predictions_are_not_ground_truth():
    assert reasons(cand(hitter={"kind": "SIDE", "side": "NEAR", "provenance": "MODEL"})) == [
        "HITTER_IS_A_SIDE_NOT_A_PERSON"]
    assert "NEAR_FAR_IS_A_SIDE_NOT_A_PLAYER" in DI.SCHEMA_GAPS["hit_detection"]
    # the adapter's own output on a synthetic four-player rally: a rule hitter, then only a side
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import test_four_player_event_adapter as F5
    ok = F5.adapt([F5.pred()])
    side_only = F5.adapt([F5.pred(label="hit_far")])
    for res, hitter_reason in ((ok, "HITTER_IS_A_RULE_OUTPUT_NOT_GROUND_TRUTH"),
                               (side_only, "HITTER_IS_A_SIDE_NOT_A_PERSON")):
        cands = TR.candidates_from_hit_adapter(res, F5.FPS)
        assert len(cands) == 1
        r = reasons(cands[0])
        assert "HIT_IS_NOT_A_HUMAN_OBSERVATION:PREDICTED" in r
        assert "HIT_TIMING_UNCERTAINTY_EXCEEDS_PROJECT_TOLERANCE" in r
        assert "STROKE_LABEL_MISSING" in r and hitter_reason in r
        out = TR.screen(cands, TAX)
        assert out["accepted"] == [] and len(out["quarantined"]) == 1
    # the source's uncertainty window travels with the adapter's event
    sp = ok["events"][0]["source_prediction"]
    assert sp["timing_uncertainty_frames"] == 6 and sp["source_frame"] == F5.CONTACT


# ==================================================================== 6. stroke labels
def _manifest():
    def session(sid, part, group, sha, events):
        return {"session_id": sid, "dataset": "synthetic", "video_sha256": sha * 64,
                "match_format": "DOUBLES", "partition": part, "group": group,
                "permissions": {"rights_decision_ref": "r-1", "consent_ref": "c-1",
                                "declaration_sha256": "e" * 64},
                "provenance": {"source": "synthetic", "obtained_by": "x"},
                "player_slots": ["P1", "P2", "P3", "P4"],
                "annotators": {"pass_1": "a1", "pass_2": "a2", "adjudicator": "a3"},
                "label_files": {k: "b" * 64 for k in ("pass_1_sha256", "pass_2_sha256",
                                                      "adjudicated_sha256")},
                "events": events, "exclusions": [{"frames": [0, 10], "reason": "warm-up"}]}

    def ev(frame, stroke="smash", status="LABELLED", kind="PERSON_BOX"):
        h = {"kind": kind}
        if kind == "PERSON_BOX":
            h.update({"box": [10, 10, 60, 160], "player_slot": "P3"})
        return {"frame": frame, "timestamp_s": frame / 30.0, "hitter": h, "stroke": stroke,
                "stroke_status": status, "conditions": []}
    singles = session("s9", "HELDOUT", "g9", "9", [ev(50)])
    singles.update({"match_format": "SINGLES", "player_slots": ["P1", "P3"]})
    return {"schema": "doubles_stroke_evaluation_manifest/1", "template": False,
            "manifest_version": "1", "annotation_version": "v3",
            "classifier_taxonomy": {"id": "t4", "labels": ["smash", "clear", "drop"]},
            "acceptance_criteria": {"path": "c.json", "sha256": "c" * 64},
            "contact_manifest": {"path": "m.json", "sha256": "d" * 64},
            "sessions": [
                session("s1", "TRAIN", "g1", "1",
                        [ev(5), ev(48), ev(90, None, "UNSURE"), ev(140, None, "NOT_A_STROKE"),
                         ev(200, "clear", kind="UNSURE"), ev(260, "drop", kind="NOT_VISIBLE"),
                         ev(300, "drop")]),
                session("s2", "DEV", "g2", "2", [ev(40, "clear")]),
                session("s3", "HELDOUT", "g3", "3", [ev(70, "drop")]), singles]}


def test_06_missing_and_ambiguous_stroke_labels():
    S = lambda **s: reasons(cand(stroke=s))                              # noqa: E731
    assert S(status=None, label="smash", taxonomy="t4") == ["STROKE_LABEL_MISSING"]
    assert S(status="UNSURE", label=None, taxonomy="t4") == ["STROKE_LABEL_AMBIGUOUS"]
    assert S(status="NOT_A_STROKE", label=None, taxonomy="t4") == ["NOT_A_STROKE"]
    assert S(status="LABELLED", label=None, taxonomy="t4") == ["STROKE_LABEL_MISSING"]
    assert S(status="LABELLED", label="lob", taxonomy="t4") == ["STROKE_NOT_IN_TARGET_TAXONOMY"]
    assert S(status="LABELLED", label="kill", taxonomy="other") == [
        "STROKE_TAXONOMY_HAS_NO_MAPPING"]
    mapped = {**TAX, "mappings": {"other": {"labels": {"kill": "smash", "push": None}}}}
    ev = cand(stroke={"status": "LABELLED", "label": "kill", "taxonomy": "other"})
    assert reasons(ev, mapped) == ["STROKE_MAPPING_NOT_VERIFIED"]         # never guessed
    mapped["mappings"]["other"]["verified_by"] = "label-review-3"
    assert TR.screen_event(ev, mapped) == {"reasons": [], "label": "smash"}
    ev["stroke"]["label"] = "push"
    assert reasons(ev, mapped) == ["STROKE_LABEL_HAS_NO_TARGET_CLASS"]
    ev["stroke"]["label"] = "flick"
    assert reasons(ev, mapped) == ["STROKE_LABEL_NOT_IN_MAPPING"]
    # no owner-approved target taxonomy: nothing is accepted, whatever the labels say
    for tax, code in ((None, "NO_TARGET_TAXONOMY"),
                      ({"id": "t4", "labels": ["smash"]}, "TARGET_TAXONOMY_NOT_OWNER_APPROVED"),
                      ({**TAX, "labels": ["a", "a"]}, "TARGET_TAXONOMY_INVALID"),
                      ({**TAX, "mappings": {"o": {"labels": {"k": "nope"}}}},
                       "MAPPING_TARGET_NOT_IN_TAXONOMY:o:nope")):
        out = TR.screen([cand()], tax)
        assert out["status"] == "NO_USABLE_TARGET_TAXONOMY" and code in out["problems"]
        assert out["accepted"] == [] and out["exclusion_counts"] == {
            "NO_USABLE_TARGET_TAXONOMY": 1}
    # the project's own manifest as the source of candidates
    tpl = json.load(open(os.path.join(ROOT, "config",
                                      "doubles_stroke_evaluation_manifest.template.json"),
                         encoding="utf-8"))
    refused = TR.candidates_from_manifest(tpl)
    assert refused["candidates"] == [] and "TEMPLATE_IS_NOT_A_DATASET" in refused["problems"]
    got = TR.candidates_from_manifest(_manifest(), {"s1": 30.0, "s2": 30.0, "s9": 30.0})
    assert got["problems"] == [] and len(got["candidates"]) == 9      # frame 5 is excluded
    out = TR.screen(got["candidates"], TAX)
    assert sorted(a["event_id"] for a in out["accepted"]) == ["s1:300", "s1:48", "s2:40",
                                                              "s9:50"]
    assert out["exclusion_counts"] == {"FPS_INVALID": 1, "HITTER_NOT_VISIBLE": 1,
                                       "HITTER_UNSURE": 1, "NOT_A_STROKE": 1,
                                       "STROKE_LABEL_AMBIGUOUS": 1}
    assert sum(out["exclusion_counts"].values()) + len(out["accepted"]) == out["candidates"]


# ==================================================================== 7. duplicates
def test_07_duplicate_events():
    evs = [cand(event_id="a", frame=100), cand(event_id="b", frame=100),
           cand(event_id="c", frame=104), cand(event_id="d", frame=106),
           cand(event_id="e", frame=100, match_id="m2"),
           cand(event_id="f", frame=400)]
    out = TR.screen(evs, TAX)
    assert [a["event_id"] for a in out["accepted"]] == ["a", "d", "f", "e"]
    assert out["exclusion_counts"] == {"DUPLICATE_WITHIN_EVENT_TOLERANCE": 2}
    assert {q["event_id"]: q["reasons"] for q in out["quarantined"]} == {
        "b": ["DUPLICATE_WITHIN_EVENT_TOLERANCE_OF_FRAME_100"],
        "c": ["DUPLICATE_WITHIN_EVENT_TOLERANCE_OF_FRAME_100"]}
    rng = random.Random(3)
    for _ in range(5):                       # the result does not depend on the input order
        shuffled = evs[:]
        rng.shuffle(shuffled)
        again = TR.screen(shuffled, TAX)
        assert sorted(a["frame"] for a in again["accepted"]) == [100, 100, 106, 400]
        assert again["exclusion_counts"] == out["exclusion_counts"]


# ==================================================================== 8. unknown / null
def test_08_unknown_hitter_and_null_classifier_outputs():
    for kind, code in ((None, "HITTER_MISSING_OR_UNKNOWN_KIND:None"),
                       ("UNSURE", "HITTER_UNSURE"), ("NOT_VISIBLE", "HITTER_NOT_VISIBLE"),
                       ("A", "HITTER_MISSING_OR_UNKNOWN_KIND:A")):
        assert reasons(cand(hitter={"kind": kind, "provenance": "HUMAN"})) == [code]
    assert reasons(cand(hitter={"kind": "PERSON_BOX", "provenance": "MODEL"})) == [
        "HITTER_IS_NOT_HUMAN_GROUND_TRUTH:MODEL"]
    assert reasons(cand(hitter=None)) == ["HITTER_MISSING_OR_UNKNOWN_KIND:None"]
    # the null classifier's output carries no class: it can never be a training label
    null = SI.make_output(event_id="e1", event_status=SI.NO_VERIFIED_MODEL, model_id=None,
                          model_version=None, hitter_track_id=None)
    assert null["stroke_class"] is None and null["hitter_id"] == SI.UNKNOWN_HITTER
    from_null = cand(hit={"provenance": "PREDICTED"},
                     hitter={"kind": None, "provenance": None},
                     stroke={"status": "LABELLED" if null["stroke_class"] else None,
                             "label": null["stroke_class"], "taxonomy": null["taxonomy"]})
    r = reasons(from_null)
    assert {"HIT_IS_NOT_A_HUMAN_OBSERVATION:PREDICTED", "STROKE_LABEL_MISSING",
            "HITTER_MISSING_OR_UNKNOWN_KIND:None"} <= set(r)
    # and a model's class is not a label either, even when it names one
    model_says = cand(hit={"provenance": "PREDICTED"})
    assert reasons(model_says) == ["HIT_IS_NOT_A_HUMAN_OBSERVATION:PREDICTED"]


# ==================================================================== 9. splits
def _units():
    return [{"match_id": "m1", "players": ["pa", "pb", "pc", "pd"], "video_sha256": "1" * 64},
            {"match_id": "m2", "players": ["pa", "pe", "pf", "pg"], "video_sha256": "2" * 64},
            {"match_id": "m3", "players": ["ph", "pi", "pj", "pk"], "video_sha256": "3" * 64},
            {"match_id": "m4", "players": ["pl", "pm", "pn", "po"], "video_sha256": "3" * 64},
            {"match_id": "m5", "players": ["pp", "pq", "pr", "ps"], "video_sha256": "5" * 64},
            {"match_id": "m6", "players": ["pt", "pu", "pv", "pw"], "video_sha256": "6" * 64},
            {"match_id": "m7", "players": ["px", "py", "pz", "p0"], "video_sha256": "7" * 64}]


FR = {"TRAIN": 0.6, "DEV": 0.2, "HELDOUT": 0.2}


def test_09_match_disjoint_splits_and_leakage():
    units = _units()
    g = TR.independent_groups(units)
    assert g["groups"] == [["m1", "m2"], ["m3", "m4"], ["m5"], ["m6"], ["m7"]]
    assert g["player_overlap"] == "ASSESSED"
    plan = TR.plan_split(units, 7, FR)
    assert plan["ok"] and set(plan["assignment"]) == {u["match_id"] for u in units}
    a = plan["assignment"]
    assert a["m1"] == a["m2"] and a["m3"] == a["m4"]          # shared player; shared video
    assert set(a.values()) == set(TR.PARTITIONS)              # no empty partition
    assert TR.verify_split(units, a) == []
    assert TR.plan_split(list(reversed(units)), 7, FR)["assignment"] == a   # order-free
    assert TR.plan_split(units, 7, FR)["assignment"] == a                    # deterministic
    assert len({json.dumps(TR.plan_split(units, s, FR)["assignment"], sort_keys=True)
                for s in range(12)}) > 1                       # the seed does decide
    # too few independent matches: no split, and no claim of one
    two = TR.plan_split(units[:3], 7, FR)
    assert two["ok"] is False and "assignment" not in two
    assert two["problems"] == ["TOO_FEW_INDEPENDENT_GROUPS:2_OF_3"]
    assert TR.plan_split(units, 7, {"TRAIN": 0.8, "DEV": 0.2})["ok"] is False
    assert TR.plan_split(units, 7, {"TRAIN": 0.5, "DEV": 0.2, "HELDOUT": 0.2})["ok"] is False
    assert TR.plan_split(units, "7", FR)["problems"] == ["SEED_NOT_AN_INTEGER"]
    assert TR.plan_split(units + [units[0]], 7, FR)["problems"] == [
        "MATCH_IDS_MISSING_OR_DUPLICATE"]
    # every leak is named
    other = next(p for p in TR.PARTITIONS if p != a["m1"])
    assert "GROUP_ON_SEVERAL_SIDES:m1+m2" in TR.verify_split(units, {**a, "m2": other})
    other3 = next(p for p in TR.PARTITIONS if p != a["m3"])
    leak = TR.verify_split(units, {**a, "m4": other3})
    assert "SAME_VIDEO_ON_SEVERAL_SIDES:333333333333" in leak
    assert "MATCH_NOT_ASSIGNED:m7" in TR.verify_split(units, {k: v for k, v in a.items()
                                                             if k != "m7"})
    ex = [{"event_id": "x1", "match_id": "m5", "frame": 10, "stroke_class": "smash"},
          {"event_id": "x2", "match_id": "m5", "frame": 10, "stroke_class": "smash",
           "partition": next(p for p in TR.PARTITIONS if p != a["m5"])},
          {"event_id": "x3", "match_id": "zz", "frame": 1, "stroke_class": "smash"}]
    got = TR.verify_split(units, a, ex)
    assert got == ["EXAMPLE_NOT_WITH_ITS_MATCH:x2", "EXAMPLE_OF_AN_UNDECLARED_MATCH:x3",
                   "SAME_EVENT_ON_SEVERAL_SIDES:x2"]
    # no identity metadata: the overlap is reported as unknown, never as absent
    anon = [{"match_id": "n%d" % i, "players": None, "video_sha256": str(i) * 64}
            for i in range(1, 5)]
    assert TR.independent_groups(anon)["player_overlap"].startswith("UNKNOWN_FOR_4_OF_4")
    # the project's manifest: its validator does not see one video on two sides; this does
    from src.stroke_doubles import evaluation_manifest as EM
    m = _manifest()
    assert EM.validate(m) == [] and TR.manifest_leakage(m) == []
    m["sessions"][1]["video_sha256"] = m["sessions"][0]["video_sha256"]
    assert EM.validate(m) == []
    assert TR.manifest_leakage(m) == ["GROUP_ON_SEVERAL_SIDES:s1+s2",
                                      "SAME_VIDEO_ON_SEVERAL_SIDES:111111111111"]
    m2 = _manifest()
    m2["sessions"][1]["group"] = "g1"
    assert "GROUP_ON_SEVERAL_SIDES:s1+s2" in TR.manifest_leakage(m2)


# ==================================================================== 10. checkpoints
def test_10_checkpoint_integrity_and_schema_compatibility():
    t = Tree({"model.safetensors": b"\x00not a real model\x01" * 50})
    path = os.path.join(t.dir, "model.safetensors")
    try:
        rec = TR.checkpoint_record(path, io_schema=SI.VERSION, taxonomy=TAX,
                                   split_manifest_sha256="a" * 64, config_sha256="b" * 64,
                                   load_policy="SAFETENSORS")
        assert rec["sha256"] == hashlib.sha256(open(path, "rb").read()).hexdigest()
        assert TR.verify_checkpoint(path, rec, TAX) == []
        assert json.loads(json.dumps(rec)) == rec
        raw = open(path, "rb").read()
        open(path, "wb").write(raw[:-1] + b"\x02")                 # same size, one byte changed
        assert TR.verify_checkpoint(path, rec, TAX) == ["CHECKPOINT_SHA256_MISMATCH"]
        open(path, "ab").write(b"x")
        assert TR.verify_checkpoint(path, rec, TAX) == ["CHECKPOINT_SIZE_MISMATCH",
                                                        "CHECKPOINT_SHA256_MISMATCH"]
        open(path, "wb").write(raw)
        assert TR.verify_checkpoint(path, rec, TAX) == []
        assert TR.verify_checkpoint(path, {**rec, "io_schema": "shared_stroke_classifier_io/0"},
                                    TAX) == ["IO_SCHEMA_INCOMPATIBLE:"
                                             "shared_stroke_classifier_io/0!=" + SI.VERSION]
        assert TR.verify_checkpoint(path, rec, {**TAX, "labels": ["clear", "smash", "drop"]}) \
            == ["TAXONOMY_INCOMPATIBLE"]                           # label ORDER is part of it
        assert TR.verify_checkpoint(path, rec, {**TAX, "id": "t5"}) == ["TAXONOMY_INCOMPATIBLE"]
        assert TR.verify_checkpoint(path, {**rec, "load_policy": "PICKLE"}, TAX) == [
            "UNSAFE_LOAD_POLICY:PICKLE"]
        for k in ("sha256", "split_manifest_sha256", "load_policy"):
            assert TR.verify_checkpoint(path, {**rec, k: None}, TAX) == [
                "CHECKPOINT_RECORD_INCOMPLETE"]
        assert TR.verify_checkpoint(os.path.join(t.dir, "gone.pt"), rec, TAX) == [
            "CHECKPOINT_FILE_MISSING"]
    finally:
        t.close()


# ==================================================================== 11. reproducibility
def test_11_manifests_are_reproducible():
    t = Tree({"datacsv/BD12/Rally-1/1.csv": drone_csv([(0, FOUR, None)]),
              "datacsv/BD12/Rally-1/2.csv": drone_csv([(0, FOUR, (1, 2))]),
              "am_doubles/match_a/player_hit/r1.mp4_player_hit.csv": hit_csv([(0, 1)])})
    try:
        one = DI.inventory({"s": t.dir})
        two = DI.inventory({"s": t.dir})
        assert one == two and one["content_sha256"] == DI.content_sha256(one)
        order = [(a["source"], a["root"], a["path"]) for a in one["assets"]]
        assert order == sorted(order) and len(order) == 3            # a fixed, stated order
        assert not re.search(r"\d{4}-\d{2}-\d{2}T", json.dumps(one))       # no timestamp in it
        os.utime(os.path.join(t.dir, "datacsv", "BD12", "Rally-1", "1.csv"), (1, 1))
        assert DI.inventory({"s": t.dir})["content_sha256"] == one["content_sha256"]
        t.write("datacsv/BD12/Rally-1/1.csv", drone_csv([(1, FOUR, None)]))    # one frame number
        changed = DI.inventory({"s": t.dir})
        assert changed["content_sha256"] != one["content_sha256"]
        t.write("datacsv/BD12/Rally-9/1.csv", drone_csv([(0, FOUR, None)]))
        assert len(DI.inventory({"s": t.dir})["assets"]) == 4
    finally:
        t.close()
    units = _units()
    plan = TR.plan_split(units, 7, FR)
    ex = [{"event_id": "e%d" % i, "match_id": "m%d" % (1 + i % 7), "frame": 10 * i,
           "stroke_class": ("smash", "clear", "drop")[i % 3]} for i in range(30)]
    src = {"labels": "c" * 64}
    m1 = TR.split_manifest(units, plan, ex, src)
    m2 = TR.split_manifest(list(reversed(units)), TR.plan_split(units, 7, FR),
                           list(reversed(ex)), dict(src))
    assert m1 == m2 and m1["content_sha256"] == m2["content_sha256"]
    assert sum(c["examples"] for c in m1["composition"].values()) == 30
    assert sum(c["matches"] for c in m1["composition"].values()) == 7
    assert sum(sum(c["classes"].values()) for c in m1["composition"].values()) == 30
    assert TR.split_manifest(units, plan, ex, {"labels": "d" * 64})["content_sha256"] != \
        m1["content_sha256"]
    other = next(s for s in range(1, 30) if TR.plan_split(units, s, FR)["assignment"]
                 != plan["assignment"])
    assert TR.split_manifest(units, TR.plan_split(units, other, FR), ex, src)[
        "content_sha256"] != m1["content_sha256"]
    for bad_plan in ({"ok": False, "problems": ["TOO_FEW_INDEPENDENT_GROUPS:2_OF_3"]},
                     {**plan, "assignment": {**plan["assignment"], "m2": next(
                         p for p in TR.PARTITIONS if p != plan["assignment"]["m1"])}}):
        try:
            TR.split_manifest(units, bad_plan, ex, src)
            raise AssertionError("a missing or leaking split was recorded")
        except ValueError:
            pass


# ==================================================================== 12. the decision
def _ready():
    el = {"x": {"tasks": {"stroke_training": {"status": "ELIGIBLE_FOR_STROKE_TRAINING"}}}}
    return dict(eligibility=el, screening={"candidates": 5, "accepted": [1, 2, 3],
                                           "exclusion_counts": {}},
                split={"ok": True}, acceptance_state="VALID", acceptance_missing=[],
                taxonomy=TAX, rights={"ledger_present": True, "decisions": 3,
                                      "cleared_naming_training": 3})


def test_12_the_training_decision_follows_the_evidence():
    d = TR.decision(**_ready())
    assert d["status"] == TR.PREREQUISITES_MET and d["blockers"] == []
    assert d["training_started"] is False and "approval" in d["note"]     # never "train now"
    cases = [("eligibility", {"x": {"tasks": {"stroke_training": {"status": "INELIGIBLE"}}}},
              "NO_SOURCE_ELIGIBLE_FOR_STROKE_TRAINING"),
             ("taxonomy", None, "TARGET_TAXONOMY_NOT_USABLE"),
             ("screening", {"candidates": 9, "accepted": [], "exclusion_counts": {"A": 9}},
              "NO_SUPERVISED_EXAMPLES"),
             ("split", {"ok": False, "problems": ["TOO_FEW_INDEPENDENT_GROUPS:2_OF_3"]},
              "NO_VALID_MATCH_LEVEL_SPLIT"),
             ("split", None, "NO_VALID_MATCH_LEVEL_SPLIT"),
             ("acceptance_state", "PROPOSED", "ACCEPTANCE_CRITERIA_NOT_SET"),
             ("rights", {"ledger_present": False, "decisions": 0,
                         "cleared_naming_training": 0}, "NO_RIGHTS_DECISION_PERMITTING_TRAINING")]
    for key, value, code in cases:
        d = TR.decision(**{**_ready(), key: value})
        assert d["status"] == TR.BLOCKED and [b["code"] for b in d["blockers"]] == [code], key
        assert d["training_started"] is False
    t = Tree({"ledger.jsonl": "\n".join(json.dumps(e) for e in (
        {"action": "DECIDE", "decision": "RIGHTS_CLEARED", "permitted_uses": ["evaluation"]},
        {"action": "DECIDE", "decision": "RIGHTS_CLEARED", "permitted_uses": ["training"]},
        {"action": "DECIDE", "decision": "LICENSE_BLOCKED"}, {"action": "INVALIDATE"})) +
        "\nnot json\n"})
    try:
        assert TR.rights_evidence(os.path.join(t.dir, "ledger.jsonl")) == {
            "ledger_present": True, "decisions": 3, "cleared_naming_training": 1}
        assert TR.rights_evidence(os.path.join(t.dir, "none.jsonl")) == {
            "ledger_present": False, "decisions": 0, "cleared_naming_training": 0}
    finally:
        t.close()
    # the real project, through the script: blocked, nothing trained, nothing claimed
    script = os.path.join(ROOT, "scripts", "four_player_training_readiness.py")
    if not os.path.isfile(script):
        print("    (script not installed here: the live check is skipped)")
        return
    r = subprocess.run([sys.executable, "-X", "utf8", script, "--check"], capture_output=True,
                       text=True, cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode in (0, 3), (r.returncode, r.stdout[-400:], r.stderr[-400:])
    doc = json.loads(r.stdout)
    # the answer must follow from today's records; no fixed "it is blocked" premise
    blocked = doc["decision"] == TR.BLOCKED
    assert (r.returncode == 3) == blocked and doc["training_started"] is False
    assert blocked == (not all(doc["gates"].values())) and set(doc["gates"]) == set(TR.GATES)
    assert blocked == bool(doc["blockers"])
    if not doc["project_manifest_present"]:
        assert blocked and doc["supervised_examples"] == 0
    for src, v in doc["requested_sources"].items():
        assert v["tasks"]["stroke_training"] == DI.INELIGIBLE, src      # by schema, always
        if v["data_files"] == 0:                 # nothing on disk can only be MISSING_DATA
            assert v["tasks"]["perception"] == v["tasks"]["hit_timing"] == DI.MISSING_DATA, v
    print("    live: %s; gates passed %d of %d; blockers %d; external data files %s" % (
        doc["decision"], sum(doc["gates"].values()), len(doc["gates"]), len(doc["blockers"]),
        {s: v["data_files"] for s, v in doc["requested_sources"].items()}))


# ==================================================================== 13. isolation
NEW = ("data_inventory.py", "training_readiness.py")
PROTECTED = ("src/stroke/feature_builder.py", "src/stroke/court_frame.py",
             "src/stroke/stroke_inference.py", "streamlit_app/services/contact_stroke_service.py",
             "src/unified_pipeline.py", "src/stroke_multimodal/input_adapter.py",
             "src/stroke_multimodal/fingerprint.py", "config/stroke_taxonomy.production.json",
             "STROKE_LABEL_SPECIFICATION.json", "config/unified_pipeline.yaml",
             "config/doubles_stroke_classification.json",
             "config/doubles_stroke_acceptance_criteria.json",
             "streamlit_app/services/stroke_service.py")


def _hashes():
    return {p: hashlib.sha256(open(os.path.join(ROOT, p), "rb").read()).hexdigest()
            for p in PROTECTED}


def test_13_isolation_nothing_trained_nothing_written():
    before = _hashes()
    root = os.path.normcase(os.path.abspath(ROOT))
    tmp = os.path.normcase(os.path.abspath(tempfile.gettempdir()))
    seen, armed = [], [True]

    def hook(event, args):
        if not armed[0]:
            return
        path, writing = None, False
        if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
            path = args[0]
            mode, flags = (args[1] if len(args) > 1 else None), (args[2] if len(args) > 2
                                                                  else 0)
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                bool(isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR |
                                                         os.O_APPEND | os.O_CREAT))
        elif event in ("os.rename", "os.remove", "os.rmdir", "os.mkdir", "shutil.rmtree",
                       "shutil.move", "shutil.copyfile", "socket.connect") and args:
            path, writing = (args[0] if event != "socket.connect" else root), True
        if writing and isinstance(path, (str, os.PathLike)):
            full = os.path.normcase(os.path.abspath(os.fspath(path)))
            if full.startswith(root) and not full.startswith(tmp):
                seen.append((event, full))
    t = Tree({"datacsv/BD12/Rally-1/1.csv": drone_csv([(0, FOUR, None)])})
    sys.addaudithook(hook)
    try:
        DI.inventory({"s": t.dir})
        TR.screen([cand()], TAX)
        TR.split_manifest(_units(), TR.plan_split(_units(), 1, FR), [], {})
        TR.decision(**_ready())
    finally:
        armed[0] = False                     # an audit hook cannot be removed; it is disarmed
        t.close()
    assert seen == [], seen[:5]
    assert _hashes() == before
    # no framework, network, archive-extraction or training code in the two modules
    banned = re.compile(r"\bimport\s+(torch|tensorflow|keras|pickle|subprocess|socket)\b|"
                        r"\btorch\.|\brequests\b|\burllib\b|http\.client|\.extractall\(|"
                        r"\.extract\(|pickle\.load|load_state_dict|\.backward\(|optim\.|"
                        r"\.fit\(|\.train\(\)")
    pkg = os.path.dirname(os.path.abspath(DI.__file__))
    for f in NEW:
        m = banned.search(open(os.path.join(pkg, f), encoding="utf-8").read())
        assert m is None, (f, m.group(0))
    # nothing outside the doubles package, the script and this test reaches the new modules
    uses = re.compile(r"stroke_doubles(\.|\s+import\s+)(data_inventory|training_readiness)\b")
    assert uses.search("from src.stroke_doubles import data_inventory as DI")
    assert uses.search("import src.stroke_doubles.training_readiness")
    allowed = {os.path.normpath("scripts/four_player_training_readiness.py")}
    hits = []
    for top in ("src", "streamlit_app", "scripts", "player_tracking", "config"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [d for d in dn if d not in ("__pycache__", "stroke_doubles")]
            for f in fn:
                rel = os.path.normpath(os.path.relpath(os.path.join(dp, f), ROOT))
                if f.endswith((".py", ".yaml", ".yml", ".json")) and rel not in allowed and \
                        uses.search(open(os.path.join(dp, f), encoding="utf-8",
                                         errors="ignore").read()):
                    hits.append(rel)
    assert hits == [], hits
    # while the decision is blocked, no model exists and no result is claimed
    weights = (".pt", ".pth", ".ckpt", ".safetensors", ".h5", ".onnx", ".bin")
    assert not [f for f in os.listdir(pkg) if f.endswith(weights)]       # never in the package
    FS = _script()
    if FS.assess(FS.PATHS, {}, {"candidates": [], "units": []}, {})["decision"][
            "status"] == TR.BLOCKED:
        assert not os.path.exists(os.path.join(ROOT, "reports",
                                               "FOUR_PLAYER_TRAINING_RESULTS.md"))
        out = os.path.join(ROOT, "outputs", "stroke_classification", "four_player")
        for dp, _, fn in os.walk(out):
            assert not [f for f in fn if f.endswith(weights)], dp
    cfg = json.load(open(os.path.join(ROOT, "config", "doubles_stroke_classification.json"),
                         encoding="utf-8"))
    assert cfg["enabled"] is False and cfg["classifier_backend"] is None
    # (the acceptance criteria are covered by the hash comparison above: unchanged by this code,
    # whatever the owner has or has not recorded in them)
    assert copy.deepcopy(DI.approved_roots()).keys() == {
        "project:dataset", "project:badminton_dataset", "external_datasets"}


# ==================================================================== 14. the project's manifest
def _world():
    """A synthetic record set in a temporary folder: four videos cleared for every use by a
    rights-review decision, and the manifest of test 06 pointing at them."""
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import stroke_governance_fixtures as FX
    from src.stroke_temporal import rights_review as RR
    tmp = tempfile.mkdtemp(prefix="fp7_")
    decls = [FX.rights_decl(FX.sha(i)) for i in range(4)]
    paths = FX.world(tmp, declarations=decls, review_shas=[FX.sha(i) for i in range(4)])
    rr = RR.RightsReviews(paths["rights_reviews"], paths["reviewers"], paths["ledger"])
    m = _manifest()
    for i, s in enumerate(m["sessions"]):
        s["video_sha256"] = FX.sha(i)
        s["permissions"]["declaration_sha256"] = RR.declaration_sha(FX.rights_decl(FX.sha(i)))
        s["permissions"]["rights_decision_ref"] = rr.history(FX.sha(i))[-1]["entry_sha256"][:16]
    return tmp, paths, rr, m, FX, RR


def _passed(gates):
    return [g["gate"] for g in gates if g["passed"]]


def _failed(m, tax=TAX, state="VALID"):
    return [g["gate"] for g in TR.gates(m, tax, state, []) if not g["passed"]]


def test_14_project_manifest_and_the_eight_gates():
    tmp, paths, rr, m, FX, RR = _world()
    try:
        ok = TR.manifest_readiness(m, rr, TAX)
        assert ok["valid"] and ok["rights_problems"] == [] and ok["split_problems"] == []
        assert (ok["doubles_sessions"], ok["doubles_sessions_rights_in_order"]) == (3, 3)
        assert ok["events"] == {"doubles_candidates": 8, "in_rights_cleared_sessions": 8,
                                "with_contact_frame": 8, "with_hitter_box": 6,
                                "with_stroke_label": 6, "with_hitter_box_and_stroke_label": 4}
        assert ok["screening"]["accepted"] == 4 and ok["screening"]["exclusion_counts"] == {
            "HITTER_NOT_VISIBLE": 1, "HITTER_UNSURE": 1, "NOT_A_STROKE": 1,
            "STROKE_LABEL_AMBIGUOUS": 1}
        assert {p: (c["doubles_sessions"], c["groups"], c["examples"])
                for p, c in ok["composition"].items()} == {
            "TRAIN": (1, 1, 2), "DEV": (1, 1, 1), "HELDOUT": (1, 1, 1)}
        assert ok["composition"]["TRAIN"]["classes"] == {"drop": 1, "smash": 1}
        assert ok["player_overlap"].startswith("UNKNOWN")           # never reported as absent
        assert _passed(TR.gates(ok, TAX, "VALID", [])) == list(TR.GATES)
        # one fault at a time, and the gate that answers for it
        assert _failed(ok, state="PROPOSED") == ["ACCEPTANCE_CRITERIA"]
        m1 = copy.deepcopy(m)
        m1["sessions"][1]["video_sha256"] = FX.sha(9)                 # never reviewed
        r1 = TR.manifest_readiness(m1, rr, TAX)
        assert r1["rights_problems"][0].startswith("sessions[1]:RIGHTS_NOT_DECIDED")
        assert r1["split_problems"] == ["NO_FOUR_PLAYER_EXAMPLES_IN_DEV"]
        assert _failed(r1) == ["RIGHTS_CLEARED_DOUBLES_FOOTAGE", "MATCH_DISJOINT_SPLIT"]
        m2 = copy.deepcopy(m)
        for s in m2["sessions"]:
            for ev in s["events"]:
                ev["hitter"] = {"kind": "UNSURE"}
        assert _failed(TR.manifest_readiness(m2, rr, TAX)) == [
            "INDIVIDUAL_HITTER_IDENTITIES", "ANNOTATIONS_VALID", "MATCH_DISJOINT_SPLIT"]
        m3 = copy.deepcopy(m)
        for s in m3["sessions"]:
            for ev in s["events"]:
                ev.update(stroke=None, stroke_status="UNSURE")
        assert _failed(TR.manifest_readiness(m3, rr, TAX)) == [
            "STROKE_LABELS", "ANNOTATIONS_VALID", "MATCH_DISJOINT_SPLIT"]
        m4 = copy.deepcopy(m)                                  # one video on two sides
        m4["sessions"][1]["video_sha256"] = m4["sessions"][0]["video_sha256"]
        m4["sessions"][1]["permissions"] = dict(m4["sessions"][0]["permissions"])
        r4 = TR.manifest_readiness(m4, rr, TAX)
        assert "SAME_VIDEO_ON_SEVERAL_SIDES:" + FX.sha(0)[:12] in r4["split_problems"]
        assert _failed(r4) == ["MATCH_DISJOINT_SPLIT"]
        # the owner's taxonomy: absent, unapproved, or not the one the labels were made in
        assert _failed(TR.manifest_readiness(m, rr, None), tax=None) == [
            "ANNOTATIONS_VALID", "MATCH_DISJOINT_SPLIT", "OWNER_TAXONOMY"]
        other = {**TAX, "labels": ["smash", "clear", "lift"]}
        r5 = TR.manifest_readiness(m, rr, other)
        assert r5["taxonomy_problems"] == ["MANIFEST_TAXONOMY_IS_NOT_THE_OWNER_TAXONOMY"]
        assert "OWNER_TAXONOMY" in _failed(r5, tax=other)
        unapproved = {k: v for k, v in TAX.items() if k != "owner_approval_reference"}
        assert "OWNER_TAXONOMY" in _failed(TR.manifest_readiness(m, rr, unapproved),
                                           tax=unapproved)
        # no manifest, or not a real one: the six data gates fail together and say why
        none = TR.gates(TR.manifest_readiness(None, None, TAX), TAX, "VALID", [])
        assert _passed(none) == ["OWNER_TAXONOMY", "ACCEPTANCE_CRITERIA"]
        assert all(g["evidence"] == {"reason": "NO_PROJECT_MANIFEST"} for g in none[:6])
        tpl = json.load(open(os.path.join(ROOT, "config",
                                          "doubles_stroke_evaluation_manifest.template.json"),
                             encoding="utf-8"))
        bad = TR.gates(TR.manifest_readiness(tpl, rr, TAX), TAX, "VALID", [])
        assert _passed(bad) == ["OWNER_TAXONOMY", "ACCEPTANCE_CRITERIA"]
        assert bad[0]["evidence"]["reason"] == "PROJECT_MANIFEST_INVALID"
        # no doubles session with its rights in order: nothing is counted, not even a contact
        m8 = copy.deepcopy(m)
        for i in range(3):
            m8["sessions"][i]["video_sha256"] = FX.sha(20 + i)
        r8 = TR.manifest_readiness(m8, rr, TAX)
        assert r8["doubles_sessions_rights_in_order"] == 0
        assert r8["events"]["with_contact_frame"] == 0 and r8["events"]["doubles_candidates"] == 8
        assert _failed(r8) == list(TR.GATES[:6])
        # the manifest must cite the decision that is current, not merely claim one
        m7 = copy.deepcopy(m)
        m7["sessions"][2]["permissions"]["rights_decision_ref"] = "deadbeef"
        assert TR.manifest_readiness(m7, rr, TAX)["rights_problems"] == [
            "sessions[2]:RIGHTS_REFERENCE_DOES_NOT_NAME_THE_CURRENT_DECISION"]
        # a TRAIN session cleared for evaluation only: its partition's use is not permitted
        rr.record(content_sha256=FX.sha(0), decision="RIGHTS_CLEARED", reviewer="rev1",
                  evidence_reference=FX.REF, permitted_uses=["evaluation"],
                  declaration_sha256=RR.declaration_sha(FX.rights_decl(FX.sha(0))))
        m6 = copy.deepcopy(m)
        m6["sessions"][0]["permissions"]["rights_decision_ref"] = \
            rr.history(FX.sha(0))[-1]["entry_sha256"][:16]
        r6 = TR.manifest_readiness(m6, rr, TAX)
        assert r6["rights_problems"] == ["sessions[0]:TRAINING_USE_NOT_PERMITTED"]
        assert "RIGHTS_CLEARED_DOUBLES_FOOTAGE" in _failed(r6)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # the frame rate is what the session's own events state, or nothing
    ev = lambda f, t: {"frame": f, "timestamp_s": t}                      # noqa: E731
    assert TR.manifest_fps({"events": [ev(50, 2.0), ev(125, 5.0)]}) == 25.0
    assert TR.manifest_fps({"events": [ev(48, 1.6), ev(300, 10.0)]}) == 30.0
    assert TR.manifest_fps({"events": [ev(50, 2.0), ev(300, 10.0)]}) is None   # they disagree
    assert TR.manifest_fps({"events": [ev(0, 0.0), {"frame": 9}]}) is None
    assert TR.manifest_fps({"events": []}) is None


# ==================================================================== 15. the script's decision
def _script():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import four_player_training_readiness as FS
    return FS


def test_15_script_gates_decision_and_outputs():
    FS = _script()
    tmp, paths, rr, m, FX, RR = _world()
    try:
        from src.stroke_doubles import acceptance as AC
        crit = AC.load()
        for rows in crit["thresholds"].values():                 # a synthetic, complete copy
            for r in rows:
                r["value"] = 2 if r["metric"] == "timing.abs_median_frames" else 0.5
        crit["owner_approval_reference"] = "synthetic-owner-approval"

        def put(name, doc):
            p = os.path.join(tmp, name)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(doc if isinstance(doc, str) else json.dumps(doc))
            return p
        P = {"manifest": put("manifest.json", m), "taxonomy": put("taxonomy.json", TAX),
             "acceptance_criteria": put("criteria.json", crit),
             "rights_reviews": paths["rights_reviews"], "reviewers": paths["reviewers"],
             "ledger": paths["ledger"], "rights_registry": paths["registry"],
             "consent": paths["consent"], "rights_declarations": paths["rights"]}
        nothing = {"candidates": [], "units": []}
        a = FS.assess(P, {}, nothing, {})
        assert [g["gate"] for g in a["gates"] if g["passed"]] == list(TR.GATES)
        d = a["decision"]
        assert d["status"] == TR.PREREQUISITES_MET and d["blockers"] == []
        assert d["supervised_examples"] == 4 and d["training_started"] is False
        # every gate passed, and this script still trains nothing
        assert a["baseline_experiment"] == {
            "run": False, "reason": "PREREQUISITES_MET_BUT_THIS_SCRIPT_NEVER_TRAINS"}
        assert a["footage_records"]["rights_review_log"]["cleared_naming_training"] == 4
        assert a["footage_records"]["footage_rights_declarations"] == 4
        assert a["footage_records"]["first_party_consent_declarations"] == 1
        assert a["footage_records"]["rights_registry"] == {
            "present": True, "videos": 0, "by_state": {}, "rights_cleared": 0}
        os.remove(P["taxonomy"])
        b = FS.assess(P, {}, nothing, {})
        assert b["decision"]["status"] == TR.BLOCKED
        assert "TARGET_TAXONOMY_NOT_USABLE" in [x["code"] for x in b["decision"]["blockers"]]
        assert "GATES_AND_DECISION_DISAGREE" not in [x["code"] for x in
                                                     b["decision"]["blockers"]]
        assert b["baseline_experiment"] == {"run": False, "reason": "GATES_FAILED"}
        P["taxonomy"] = put("taxonomy.json", TAX)
        # cleared footage whose events name no individual hitter is not eligible data
        no_hitters = copy.deepcopy(m)
        for s in no_hitters["sessions"]:
            for ev in s["events"]:
                ev["hitter"] = {"kind": "UNSURE"}
        P["manifest"] = put("manifest.json", no_hitters)
        e = FS.assess(P, {}, nothing, {})
        codes = [x["code"] for x in e["decision"]["blockers"]]
        assert e["decision"]["status"] == TR.BLOCKED and e["decision"]["supervised_examples"] == 0
        assert codes == ["NO_SOURCE_ELIGIBLE_FOR_STROKE_TRAINING", "NO_SUPERVISED_EXAMPLES",
                         "NO_VALID_MATCH_LEVEL_SPLIT"], codes
        P["manifest"] = put("manifest.json", "{ not json")
        c = FS.assess(P, {}, nothing, {})
        assert c["project_manifest"] == {"present": True, "valid": False,
                                         "problems": ["MANIFEST_UNREADABLE"],
                                         "problem_count": 1}
        assert c["decision"]["status"] == TR.BLOCKED
        # outputs: a labelled run goes to a NEW folder; nothing existing is ever overwritten
        docs = {"inventory.json": {"a": 1}, "training_readiness.json": {"b": 2}}
        run = os.path.join(tmp, "runs", "r1")
        FS.save(docs, run, fresh_folder=True)
        assert json.load(open(os.path.join(run, "inventory.json"), encoding="utf-8")) == {"a": 1}
        for fresh in (True, False):
            try:
                FS.save({"inventory.json": {"a": 9}}, run, fresh_folder=fresh)
                raise AssertionError("an existing run was overwritten")
            except FileExistsError:
                pass
        assert json.load(open(os.path.join(run, "inventory.json"), encoding="utf-8")) == {"a": 1}
        try:                                  # a labelled run never adds to an existing folder
            FS.save({"new_name.json": {}}, run, fresh_folder=True)
            raise AssertionError("a labelled run wrote into an existing folder")
        except FileExistsError:
            pass
        FS.save({"other.json": {}}, run, fresh_folder=False)        # a new name is fine
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for bad in ("../x", "a/b", "", ".hidden", "x" * 65):
        assert FS.main(["--run-label", bad]) == 2, bad               # refused before any work
    # the real project's records, whatever they hold today: the answer must follow from them.
    # (No fixed "it is blocked" premise: the owner may clear footage or approve values later.)
    live = FS.assess(FS.PATHS, {}, {"candidates": [], "units": []}, {})
    ok_gates = [g["gate"] for g in live["gates"] if g["passed"]]
    blocked = live["decision"]["status"] == TR.BLOCKED
    assert blocked == (len(ok_gates) < len(TR.GATES))
    assert live["decision"]["training_started"] is False and \
        live["baseline_experiment"]["run"] is False
    fr = live["footage_records"]
    if not live["project_manifest"].get("present"):
        assert blocked and not set(ok_gates) & set(TR.GATES[:6])
    if fr["rights_review_log"]["cleared_naming_training"] == 0:
        assert "RIGHTS_CLEARED_DOUBLES_FOOTAGE" not in ok_gates and blocked
    print("    live: %s; gates passed %d of %d; manifest present %s; rights registry %s; "
          "consent declarations %s; rights declarations %s; rights decisions %s" % (
              live["decision"]["status"], len(ok_gates), len(TR.GATES),
              bool(live["project_manifest"].get("present")),
              fr["rights_registry"]["by_state"], fr["first_party_consent_declarations"],
              fr["footage_rights_declarations"], fr["rights_review_log"]["decisions"]))


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items()
                  if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    for name, fn in _all():
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}")
        except Exception as exc:                                          # noqa: BLE001
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)
