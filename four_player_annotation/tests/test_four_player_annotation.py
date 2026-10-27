"""
Tests for the four-player stroke annotation app (four_player_annotation/).

    .venv313\\Scripts\\python.exe -X utf8 four_player_annotation/tests/test_four_player_annotation.py
    (or pytest on this file)

SYNTHETIC ONLY. Every world is generated in a temporary folder outside the repository: a drawn
video, AI outputs in the project's perception format, and a temporary governance world written
through the project's own code. The project's real records are only READ (to show they refuse).
No model is loaded, no checkpoint is opened, nothing is trained. Passing tests show the software
behaves as specified; they are not evidence about any model or dataset.
"""
from __future__ import annotations

import atexit
import contextlib
import copy
import gc
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)
# FPA_REPO_ROOT: the repository, when this file runs from a copy of the app (mutation check)
ROOT = os.environ.get("FPA_REPO_ROOT") or os.path.dirname(APP_DIR)
if ROOT not in sys.path:
    sys.path.append(ROOT)
# Safety net: should any governance log ever be written inside the repository during these
# tests, its audit anchor goes to a throwaway folder, never to the user's real anchor journal.
os.environ["BADMINTON_AUDIT_ANCHOR_DIR"] = tempfile.mkdtemp(prefix="fpa_anchor_guard_")
atexit.register(shutil.rmtree, os.environ["BADMINTON_AUDIT_ANCHOR_DIR"], ignore_errors=True)

from four_player_annotation import ai_outputs as AO                       # noqa: E402
from four_player_annotation import annotation as AN                       # noqa: E402
from four_player_annotation import authorization as AZ                    # noqa: E402
from four_player_annotation import blind as BL                            # noqa: E402
from four_player_annotation import demo as D                              # noqa: E402
from four_player_annotation import export as EX                           # noqa: E402
from four_player_annotation import guidance as GD                         # noqa: E402
from four_player_annotation import navigation as NV                       # noqa: E402
from four_player_annotation import overlays as OV                         # noqa: E402
from four_player_annotation import references as RF                       # noqa: E402
from four_player_annotation import rights as R                            # noqa: E402
from four_player_annotation import schema as SC                           # noqa: E402
from four_player_annotation import settings as S                          # noqa: E402
from four_player_annotation import store as ST                            # noqa: E402
from four_player_annotation import summary as SM                          # noqa: E402
from four_player_annotation import taxonomy as TX                         # noqa: E402
from four_player_annotation import video as V                             # noqa: E402

_PASSED, _FAILED = [], []
DEMO_LABEL = "Synthetic demo — practice only"        # the app's demo-mode option
BANNER = "SYNTHETIC DEMO — PRACTICE ONLY"
SEVEN = ["smash", "clear", "drop", "drive", "net_shot", "lift", "serve"]
CFG = S.load(S.CONFIG_PATH)
TAX = TX.load(CFG["draft_taxonomy_path"], CFG["owner_taxonomy_path"])


# ==================================================================== fixtures
@contextlib.contextmanager
def tmpdir():
    d = tempfile.mkdtemp(prefix="fpa_test_")
    try:
        yield d
    finally:
        gc.collect()        # an unreferenced SQLite connection keeps its file locked on Windows
        shutil.rmtree(d, ignore_errors=True)


class World:
    """A synthetic world, its gate, an opened video and a synthetic store."""

    def __init__(self, base: str, **kw):
        self.w = D.build(os.path.join(base, "world"), fresh=True, **kw)
        self.gate = D.gate_for(self.w)
        self.g = self.gate.check(self.w["sha256"], self.w["video_path"])
        self.store = ST.Store(os.path.join(base, "store.sqlite"), ST.SYNTHETIC)
        self.export_root = os.path.join(base, "exports")
        self.video = V.Video(self.w["video_path"], self.g) if self.g["verdict"] == R.PASS \
            else None
        self.ctx = AN.VideoContext(
            sha256=self.w["sha256"], path=self.w["video_path"], gate=self.g,
            frame_count=self.video.frame_count if self.video else D.N_FRAMES, fps=30.0,
            time_of=self.video.time_of if self.video else (lambda f: f / 30.0))
        self.analysis = AO.Analysis(self.w["analysis_jsonl"], self.w["analysis_summary"])

    def svc(self, actor: str, taxonomy=None) -> AN.AnnotationService:
        return AN.AnnotationService(self.store, taxonomy or TAX, self.gate, actor)

    def close(self):
        self.store.close()


@contextlib.contextmanager
def world(**kw):
    with tmpdir() as d:
        w = World(d, **kw)
        try:
            yield w
        finally:
            w.close()


def refused(fn, *codes):
    try:
        fn()
    except (AN.ActionRefused, EX.ExportRefused, V.AccessRefused, ST.StoreError,
            BL.BlindRefused) as exc:
        for c in codes:
            assert c in str(exc), (c, str(exc))
        return str(exc)
    raise AssertionError("not refused: %s" % (codes,))


def labelled(w, actor="ann1", frame=47, hitter="C", label="smash"):
    """An event created by hand, filled in and submitted by `actor`."""
    s = w.svc(actor)
    e = s.create_manual(w.ctx, frame)
    e = s.edit(w.ctx, e["event_id"], {"hitter": hitter, "stroke_status": SC.LABELLED,
                                      "stroke_label": label, "contact_visibility": "CLEAR",
                                      "contact_quality": "GOOD"}, e["_revision"])
    return s.submit(w.ctx, e["event_id"], e["_revision"], confirm_hitter=True,
                    confirm_stroke=True)


def sha_file(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write((r if isinstance(r, str) else json.dumps(r)) + "\n")
    return path


# ==================================================================== 1. AI-output parsing
def test_01_ai_records_valid_and_invalid():
    good = D.analysis_records(n_frames=3)[1]
    clean, probs = AO.clean_record(good)
    assert probs == [] and clean["frame_index"] == 1 and len(clean["players"]) == 4
    assert all(len(p["keypoints"]) == 17 for p in clean["players"])
    assert clean["shuttle"]["bbox"] and clean["court_valid"] is True
    assert "video_id" not in clean                         # never carried: it can hold names
    for change, code in ((("frame_index", -1), "FRAME_INDEX_INVALID"),
                         (("frame_index", True), "FRAME_INDEX_INVALID"),
                         (("frame_index", "3"), "FRAME_INDEX_INVALID")):
        bad = dict(good)
        bad[change[0]] = change[1]
        assert AO.clean_record(bad) == (None, [code])
    assert AO.clean_record([1, 2]) == (None, ["RECORD_NOT_AN_OBJECT"])
    bad = json.loads(json.dumps(good))
    bad["players"][0]["bbox"] = [10, 10, 5, 50]                 # x2 < x1
    bad["players"][1]["pose"]["keypoints"] = bad["players"][1]["pose"]["keypoints"][:16]
    bad["players"][2]["local_track_id"] = "3"
    bad["players"][3]["provenance"] = "guessed"
    bad["shuttle"]["bbox"] = [1, 2, 3]
    bad["timestamp_seconds"] = float("nan")
    clean, probs = AO.clean_record(bad)
    assert sorted(probs) == sorted(["PLAYER_BOX_INVALID", "POSE_MALFORMED",
                                    "PLAYER_WITHOUT_TRACK_ID", "PLAYER_PROVENANCE_UNKNOWN",
                                    "SHUTTLE_BOX_INVALID", "TIMESTAMP_INVALID"])
    assert len(clean["players"]) == 3                       # the bad box is left out, not fixed
    assert clean["players"][0]["keypoints"] is None         # the short pose is not padded
    assert clean["players"][1]["track_id"] is None and clean["players"][2]["provenance"] is None
    assert clean["shuttle"] is None and clean["timestamp_seconds"] is None
    with tmpdir() as d:
        rows = D.analysis_records(n_frames=12, contacts=(5,))
        rows[7]["experimental_analytics"]["contact_event"] = {
            "event_key": "x|9", "peak_frame": None}                     # no peak
        lines = [rows[0], "{not json", rows[1], rows[1], [3]] + rows[2:]
        an = AO.Analysis(jsonl(os.path.join(d, "a.jsonl"), lines))
        assert an.problems == {"LINE_NOT_JSON": 1, "DUPLICATE_FRAME_INDEX": 1,
                               "RECORD_NOT_AN_OBJECT": 1, "AI_EVENT_WITHOUT_PEAK_FRAME": 1}
        assert len(an.by_frame) == 12 and an.frame_range == (0, 11)
        assert [(c["frame"], c["source_ref"]) for c in an.candidates] == [(5, "synthetic|5")]
        c = an.candidates[0]
        assert c["interval"] == [4, 7] and c["source"] == AO.AI_CONTACT_EVENT
        assert c["ai_reasons"] == ["SYNTHETIC_DEMO_EVENT_NOT_A_CONFIRMED_CONTACT"]


# ==================================================================== 2. frames and time
def test_02_frame_time_and_fps_edge_cases():
    with world() as w:
        v = w.video
        assert v.frame_count == 96 and abs(v.meta["fps"] - 30.0) < 0.01
        assert v.meta["timing_class"] == "CFR" and v.time_of(0) == 0.0
        assert abs(v.time_of(30) - 1.0) < 1e-3 and v.index_of(v.time_of(47)) == 47
        assert v.frame(47).shape == (360, 640, 3)
        for bad in (-1, 96):
            try:
                v.frame(bad)
                raise AssertionError("frame %d accepted" % bad)
            except IndexError:
                pass
    from src.contact_events import timebase as TB
    with tmpdir() as d:
        p25 = os.path.join(d, "v25.mp4")
        D.write_video(p25, 30, fps=25)
        t = TB.frame_table(p25)
        assert len(t) == 30 and abs(t.index_to_time(25) - 1.0) < 1e-3
        gap = os.path.join(d, "gap.mp4")
        D.write_video(gap, 40, fps=25, skip_after=(10, 20))
        assert TB.probe(gap)["timing_class"] == "VFR_OR_GAPS"
        tg = TB.frame_table(gap)
        assert len(tg) == 40 and abs(tg.index_to_time(11) - 0.48) < 1e-3   # the gap is kept
        try:
            tg.time_to_index(0.44)                                        # no frame there
            raise AssertionError("a time inside a gap was mapped to a frame")
        except TB.TimebaseError:
            pass
        # AI timestamps computed as index / fps drift from the container's times: flagged
        g = {"verdict": R.PASS, "uses": ["annotation"], "sha256": R.fingerprint(gap)}
        vg = V.Video(gap, g)
        rows = D.analysis_records(n_frames=40)
        for r in rows:
            r["timestamp_seconds"] = round(r["frame_index"] / 25.0, 4)
        an = AO.Analysis(jsonl(os.path.join(d, "g.jsonl"), rows))
        al = an.alignment(vg, g["sha256"])
        assert al["status"] == "MISALIGNED" and al["max_timestamp_drift_s"] >= 0.079
        assert any(x.startswith("AI_TIMESTAMPS_DRIFT") for x in al["reasons"])
        assert al["binding"] == "UNVERIFIED_NO_VIDEO_PATH_IN_SUMMARY"
        rows2 = D.analysis_records(n_frames=50)                     # 10 frames past the video
        an2 = AO.Analysis(jsonl(os.path.join(d, "h.jsonl"), rows2))
        al2 = an2.alignment(vg, g["sha256"])
        assert al2["frames_beyond_video"] == 10 and al2["status"] == "MISALIGNED"


# ==================================================================== 3. create / edit / delete
def test_03_event_create_edit_delete_and_stable_ids():
    with world() as w:
        s = w.svc("ann1")
        e = s.create_manual(w.ctx, 30)
        eid = e["event_id"]
        assert e["status"] == SC.DRAFT and e["hitter"] == SC.HITTER_UNRESOLVED
        assert e["stroke_status"] == SC.UNRESOLVED and e["contact_time_s"] == w.video.time_of(30)
        assert e["rally_id"] == "demo_match_r001" and e["match_id"] == "demo_match"
        e = s.edit(w.ctx, eid, {"contact_frame": 33, "rally_number": 2}, e["_revision"])
        assert e["event_id"] == eid and e["contact_frame"] == 33          # the id never changes
        assert e["rally_id"] == "demo_match_r002" and e["contact_time_s"] == w.video.time_of(33)
        refused(lambda: s.edit(w.ctx, eid, {"status": SC.VERIFIED}, e["_revision"]),
                "NOT_EDITABLE")
        refused(lambda: s.edit(w.ctx, eid, {"hitter": "E"}, e["_revision"]), "INVALID_RECORD",
                "HITTER")
        refused(lambda: s.edit(w.ctx, eid, {"hitter": "A"}, e["_revision"] - 1),
                "EVENT_CHANGED_SINCE_IT_WAS_READ")
        refused(lambda: w.svc("ann2").delete(w.ctx, eid, e["_revision"], "mine?"),
                "ONLY_THE_CREATING_ANNOTATOR_MAY_DELETE")
        refused(lambda: s.delete(w.ctx, eid, e["_revision"], " "), "A_REASON_IS_REQUIRED")
        s.delete(w.ctx, eid, e["_revision"], "created at the wrong moment")
        assert w.store.events(w.ctx.sha256) == []
        kept = w.store.events(w.ctx.sha256, include_deleted=True)
        assert len(kept) == 1 and kept[0]["deleted"] is True                 # hidden, kept
        assert [h["action"] for h in w.store.history(eid)] == ["CREATE_MANUAL", "EDIT", "DELETE"]
        refused(lambda: s.edit(w.ctx, eid, {"hitter": "A"}, 3), "EVENT_IS_DELETED")
        v = labelled(w, frame=60)
        v = w.svc("adj1").review(w.ctx, v["event_id"], v["_revision"], "APPROVE")
        refused(lambda: s.delete(w.ctx, v["event_id"], v["_revision"], "x"),
                "ONLY_DRAFT_OR_PENDING_EVENTS_CAN_BE_DELETED")
        # the same AI event always gives the same id, in any store
        assert SC.event_id("a" * 64, SC.AI_PROPOSED, "ai:k|1") == \
            SC.event_id("a" * 64, SC.AI_PROPOSED, "ai:k|1")


# ==================================================================== 4. save and reload
def test_04_save_reload_and_resume():
    with tmpdir() as d:
        w = World(d)
        e = labelled(w, frame=40)
        w.svc("ann1").set_slot_map(w.ctx, [{"slot": "A", "track_id": 3, "first_frame": 0,
                                            "last_frame": 95}])
        before = w.store.events()
        hist = w.store.history()
        w.store.close()
        again = ST.Store(os.path.join(d, "store.sqlite"), ST.SYNTHETIC)
        assert again.events() == before and again.history() == hist
        assert again.setting(w.ctx.sha256, "slot_map")["value"][0]["track_id"] == 3
        assert again.verify_chain() == []
        w.store = again                         # resume: the next action continues the history
        r = w.svc("adj1").review(w.ctx, e["event_id"], before[0]["_revision"], "APPROVE")
        assert r["status"] == SC.VERIFIED and len(again.history()) == len(hist) + 1
        # the store itself refuses a stale revision: two writers that read the same revision
        cur = again.get(e["event_id"])
        rec = {k: v for k, v in cur.items() if k != "_revision"}
        again.update_event(rec, cur["_revision"], "ann1", "EDIT", SC.now())
        try:
            again.update_event(rec, cur["_revision"], "ann1", "EDIT", SC.now())
            raise AssertionError("a stale revision was accepted")
        except ST.ConflictError as exc:
            assert "EVENT_CHANGED_SINCE_IT_WAS_READ" in str(exc)
        again.close()
        try:
            ST.Store(os.path.join(d, "store.sqlite"), ST.REAL)
            raise AssertionError("a synthetic store opened as real")
        except ST.StoreError as exc:
            assert "never mixed" in str(exc)


# ==================================================================== 5. export round trip
def test_05_jsonl_and_csv_export_round_trip():
    with world() as w:
        labelled(w, frame=40)
        w.svc("ann1").import_ai_candidates(w.ctx, w.analysis.candidates)
        w.svc("ann1").set_team_map(w.ctx, {"T1": ["A", "B"], "T2": ["C", "D"]})
        out = EX.export(w.store, TAX, w.gate, w.export_root, actor="ann1")
        back = EX.load(out["dir"], TAX)
        assert back["problems"] == [] and len(back["records"]) == 4
        m = back["manifest"]
        assert m["schema"] == EX.EXPORT_SCHEMA and m["record_schema"] == SC.SCHEMA_VERSION
        assert m["taxonomy"]["status"] == TX.DRAFT and m["synthetic"] is True
        assert m["counts"] == {"records": 4, "by_class": {"DRAFT": 3, "PENDING": 1,
                                                          "VERIFIED": 0, "REJECTED": 0},
                               "training_eligible": 0,
                               "by_partition": {EX.AI_UNREVIEWED: 3, EX.REVIEW_PENDING: 1,
                                                EX.ADJUDICATED: 0, EX.EXCLUDED: 0}}
        r = next(x for x in back["records"] if x["contact_frame"] == 40)
        assert r["team"] == "T2" and r["contact_frame"] == 40 and r["record_class"] == "PENDING"
        assert r["contact_time_s"] == w.video.time_of(40) and r["video_ref"].startswith("vid_")
        assert [x["contact_frame"] for x in back["records"]] == [20, 40, 47, 74]
        # reproducible: the same state gives byte-identical record files, in a NEW folder
        out2 = EX.export(w.store, TAX, w.gate, w.export_root, actor="ann1")
        assert out2["dir"] != out["dir"]
        for name in (EX.RECORDS_JSONL, EX.RECORDS_CSV):
            assert sha_file(os.path.join(out["dir"], name)) == \
                sha_file(os.path.join(out2["dir"], name))
        assert back["records"][0]["video_sha256"] == w.ctx.sha256
        assert "export_root" not in json.dumps(m)


# ==================================================================== 6. missing data
def test_06_missing_detections_pose_and_candidates():
    with tmpdir() as d:
        rows = D.analysis_records(n_frames=30, contacts=())
        for r in rows[10:15]:
            r["players"] = []
        for r in rows[15:20]:
            for p in r["players"]:
                p["pose"] = {"status": "NOT_ATTEMPTED", "keypoints": []}
            r["shuttle"] = None
        del rows[22:24]                                           # two frames with no record
        an = AO.Analysis(jsonl(os.path.join(d, "m.jsonl"), rows))
        assert an.candidates == [] and an.missing_frames == 2 and an.problems == {}
        assert all(p["keypoints"] is None for p in an.record(16)["players"])
        warns = an.window_warnings(8, 25)
        assert "NO_AI_RECORD_FOR_2_FRAMES" in warns and "NO_SHUTTLE_DETECTION_IN_5_FRAMES" in warns
        import numpy as np
        img = np.zeros((360, 640, 3), np.uint8)
        assert OV.draw(img, an.record(16)).shape == img.shape          # pose absent: no crash
        assert (OV.draw(img, None) == img).all()                       # nothing drawn from nothing
        assert (OV.draw(img, an.record(12), shuttle=False) == img).all()  # no players drawn
    with world() as w:
        r = w.svc("ann1").import_ai_candidates(w.ctx, [])               # none supplied
        assert r == {"created": [], "skipped": []} and w.store.events() == []
        e = w.svc("ann1").create_manual(w.ctx, 5)                       # by hand instead
        assert e["origin"] == SC.MANUAL and e["source_refs"] == []


# ==================================================================== 7. duplicates and range
def test_07_duplicates_and_out_of_range_frames():
    with world() as w:
        s = w.svc("ann1")
        r = s.import_ai_candidates(w.ctx, w.analysis.candidates)
        assert len(r["created"]) == 3
        again = s.import_ai_candidates(w.ctx, w.analysis.candidates)
        assert again["created"] == [] and {x[1] for x in again["skipped"]} == {"ALREADY_IMPORTED"}
        refused(lambda: s.create_manual(w.ctx, 47), "DUPLICATE_CONTACT_FRAME")
        near = s.create_manual(w.ctx, 50)
        assert near["near_duplicate_of"] is not None                       # flagged, not hidden
        for f in (-1, 96, 1.5, True):
            refused(lambda f=f: s.create_manual(w.ctx, f), "CONTACT_FRAME_OUT_OF_RANGE")
        e = w.store.events(w.ctx.sha256)[0]
        refused(lambda: s.edit(w.ctx, e["event_id"], {"contact_frame": 47}, e["_revision"]),
                "DUPLICATE_CONTACT_FRAME")
        refused(lambda: s.edit(w.ctx, e["event_id"], {"contact_interval": [25, 30]},
                               e["_revision"]), "CONTACT_FRAME_OUTSIDE_INTERVAL")
        refused(lambda: s.edit(w.ctx, e["event_id"], {"contact_interval": [10, 200]},
                               e["_revision"]), "INVALID_RECORD")
        # the store itself refuses a second row for the same source
        dup = dict(w.store.get(e["event_id"]))
        dup.pop("_revision")
        dup["event_id"] = "fpe_other"
        try:
            w.store.insert_event(dup, "ai:synthetic|20", "ann1", "TEST", SC.now())
            raise AssertionError("duplicate source accepted")
        except ST.StoreError:
            pass


# ==================================================================== 8. unknown / unresolved
def test_08_unknown_and_unresolved_stay_distinct():
    with world() as w:
        s = w.svc("ann1")
        e = s.create_manual(w.ctx, 30)
        refused(lambda: s.submit(w.ctx, e["event_id"], e["_revision"], confirm_hitter=True,
                                 confirm_stroke=True), "HITTER_UNRESOLVED")
        e = s.edit(w.ctx, e["event_id"], {"hitter": "UNKNOWN"}, e["_revision"])
        refused(lambda: s.submit(w.ctx, e["event_id"], e["_revision"], confirm_hitter=True,
                                 confirm_stroke=True), "STROKE_UNRESOLVED")
        e = s.edit(w.ctx, e["event_id"], {"stroke_status": SC.UNKNOWN}, e["_revision"])
        # "unknown" is a decision and needs its reason, for the hitter and for the stroke
        refused(lambda: s.submit(w.ctx, e["event_id"], e["_revision"], confirm_hitter=True,
                                 confirm_stroke=True), "HITTER_UNKNOWN_NEEDS_A_REASON")
        e = s.edit(w.ctx, e["event_id"], {"hitter_uncertainty": SC.uncertainty(
            "PLAYERS_OVERLAP", ["A", "B"])}, e["_revision"])
        refused(lambda: s.submit(w.ctx, e["event_id"], e["_revision"], confirm_hitter=True,
                                 confirm_stroke=True), "STROKE_UNKNOWN_NEEDS_A_REASON")
        e = s.edit(w.ctx, e["event_id"], {"stroke_uncertainty": SC.uncertainty(
            "CONTACT_NOT_VISIBLE")}, e["_revision"])
        e = s.submit(w.ctx, e["event_id"], e["_revision"], confirm_hitter=True,
                     confirm_stroke=True)
        assert (e["status"], e["hitter"], e["stroke_status"], e["stroke_label"]) == \
            (SC.PENDING, "UNKNOWN", "UNKNOWN", None)
        e = w.svc("adj1").review(w.ctx, e["event_id"], e["_revision"], "APPROVE")
        assert e["status"] == SC.VERIFIED                   # a person decided "unknown"
        reasons = EX.eligibility(e, TAX, {"verdict": R.PASS})
        assert "HITTER_NOT_IDENTIFIED:UNKNOWN" in reasons and "STROKE_NOT_LABELLED:UNKNOWN" in \
            reasons
        f = s.create_manual(w.ctx, 70)
        f = s.flag_needs_review(w.ctx, f["event_id"], f["_revision"], "two players swung")
        assert f["status"] == SC.NEEDS_REVIEW and f["hitter"] == SC.HITTER_UNRESOLVED
        statuses = {x["status"] for x in w.store.events()}
        assert statuses == {SC.VERIFIED, SC.NEEDS_REVIEW}
        bad = dict(e)
        bad["stroke_status"] = SC.UNKNOWN
        bad["stroke_label"] = "smash"
        assert "LABEL_ON_A_NON_LABELLED_STROKE" in SC.validate_event(bad, TAX)


# ==================================================================== 9. human confirmation
def test_09_a_person_must_confirm_and_a_different_person_review():
    with world() as w:
        s = w.svc("ann1")
        s.import_ai_candidates(w.ctx, w.analysis.candidates)
        for e in w.store.events():
            # an AI suggestion fills nothing a person must decide
            assert (e["hitter"], e["stroke_status"], e["status"], e["hitter_confirmed_by"]) == \
                (SC.HITTER_UNRESOLVED, SC.UNRESOLVED, SC.DRAFT, None)
            assert e["source_refs"][0]["verified"] is False and e["ai_suggestions_shown"] is True
        e = w.store.events()[1]
        e = s.edit(w.ctx, e["event_id"], {"hitter": "B", "stroke_status": SC.LABELLED,
                                          "stroke_label": "drop"}, e["_revision"])
        for ch, cs in ((False, True), (True, False), (False, False), (1, True)):
            refused(lambda: s.submit(w.ctx, e["event_id"], e["_revision"], confirm_hitter=ch,
                                     confirm_stroke=cs), "HUMAN_CONFIRMATION_REQUIRED")
        e = s.submit(w.ctx, e["event_id"], e["_revision"], confirm_hitter=True,
                     confirm_stroke=True)
        assert e["hitter_confirmed_by"] == e["stroke_confirmed_by"] == "ann1"
        refused(lambda: w.svc("ann1").review(w.ctx, e["event_id"], e["_revision"], "APPROVE"),
                "NOT_PERMITTED_TO_REVIEW")
        refused(lambda: w.svc("ann2").review(w.ctx, e["event_id"], e["_revision"], "APPROVE"),
                "NOT_PERMITTED_TO_REVIEW")
        refused(lambda: w.svc("adj1").review(w.ctx, e["event_id"], e["_revision"], "RETURN"),
                "NOTES_REQUIRED_WHEN_RETURNING")
        v = w.svc("adj1").review(w.ctx, e["event_id"], e["_revision"], "APPROVE", "ok")
        assert v["status"] == SC.VERIFIED and v["reviewer_id"] == "adj1"
        # editing a verified record sends it back: confirmations and review cleared
        x = s.edit(w.ctx, v["event_id"], {"stroke_label": "smash"}, v["_revision"])
        assert (x["status"], x["review_status"], x["reviewer_id"], x["hitter_confirmed_by"]) == \
            (SC.DRAFT, "NOT_REVIEWED", None, None)
        # a record claiming confirmation it does not have is invalid
        forged = dict(x)
        forged["status"] = SC.PENDING
        assert "HITTER_NOT_CONFIRMED_BY_A_PERSON" in SC.validate_event(forged, TAX)
        forged.update({"status": SC.VERIFIED, "review_status": "APPROVED", "reviewer_id": "ann1",
                       "hitter_confirmed_by": "ann1", "stroke_confirmed_by": "ann1"})
        assert "REVIEWER_IS_THE_ANNOTATOR" in SC.validate_event(forged, TAX)
    # review state rules: only a submitted event is approved; a rejection on review is final
    with world() as w:
        s, adj = w.svc("ann1"), w.svc("adj1")
        e = labelled(w, frame=40)
        f = s.flag_needs_review(w.ctx, e["event_id"], e["_revision"], "unsure of the wrist")
        refused(lambda: adj.review(w.ctx, f["event_id"], f["_revision"], "APPROVE", "ok"),
                "ONLY_A_SUBMITTED_(PENDING)_EVENT_CAN_BE_APPROVED")
        e = labelled(w, frame=70)
        r = adj.review(w.ctx, e["event_id"], e["_revision"], "REJECT", "no contact here")
        assert (r["status"], r["review_status"]) == (SC.REJECTED, "REJECTED")
        refused(lambda: s.edit(w.ctx, r["event_id"], {"contact_frame": 71}, r["_revision"]),
                "REJECTED_ON_REVIEW_IS_CLOSED")
    # reassignment: someone who annotated or confirmed events on a video is later made its
    # adjudicator. The project's gate only requires the CURRENT assignment to be distinct, so
    # the video still passes; that person still never reviews those events.
    with world() as w:
        from src.stroke_temporal import governance as GV
        s1, s2 = w.svc("ann1"), w.svc("ann2")
        own = labelled(w, actor="ann1", frame=40)
        e = s2.create_manual(w.ctx, 70)                    # created by ann2 ...
        e = s2.edit(w.ctx, e["event_id"], {"hitter": "A", "stroke_status": SC.UNKNOWN,
                                           "stroke_uncertainty": SC.uncertainty(
                                               "TRAJECTORY_UNCLEAR")}, e["_revision"])
        e = s1.submit(w.ctx, e["event_id"], e["_revision"], confirm_hitter=True,
                      confirm_stroke=True)                 # ... confirmed by ann1
        assert e["annotator_id"] == "ann2" and e["hitter_confirmed_by"] == "ann1"
        GV.Governance(w.w["paths"]["reviewers"], w.w["paths"]["ledger"]).grant(
            "ann1", GV.ADJUDICATE, authorised_by=GV.OWNER, reference=D.REF, effective_from=D.ISO)
        with open(w.w["owner_candidates_path"], encoding="utf-8") as fh:
            doc = json.load(fh)
        doc["candidates"][0]["reviewers"] = {"annotators": ["ann2", "ann3"],
                                             "adjudicator": "ann1"}
        with open(w.w["owner_candidates_path"], "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        g = w.gate.check(w.w["sha256"], w.w["video_path"])
        assert g["verdict"] == R.PASS and w.gate.roles("ann1", g)["review"], g["reasons"]
        for ev in (own, e):
            refused(lambda: w.svc("ann1").review(w.ctx, ev["event_id"], ev["_revision"],
                                                 "APPROVE", "ok"),
                    "A_REVIEWER_CANNOT_REVIEW_THEIR_OWN_ANNOTATION")


# ==================================================================== 10. audit history
def test_10_audit_history_is_recorded_and_append_only():
    with world() as w:
        e = labelled(w, frame=40)
        w.svc("adj1").review(w.ctx, e["event_id"], e["_revision"], "RETURN", "check the wrist")
        h = w.store.history(e["event_id"])
        assert [x["action"] for x in h] == ["CREATE_MANUAL", "EDIT", "SUBMIT", "REVIEW_RETURN"]
        assert [x["actor"] for x in h] == ["ann1", "ann1", "ann1", "adj1"]
        assert h[1]["detail"]["changed"]["hitter"] == ["UNRESOLVED", "C"]
        assert h[3]["detail"]["notes"] == "check the wrist"
        assert w.store.verify_chain() == []
        db = sqlite3.connect(w.store.path)
        for sql in ("UPDATE audit SET actor='x' WHERE seq=1", "DELETE FROM audit WHERE seq=1"):
            try:
                db.execute(sql)
                db.commit()
                raise AssertionError("audit row changed: %s" % sql)
            except sqlite3.DatabaseError as exc:
                assert "append-only" in str(exc)
        db.execute("DROP TRIGGER audit_no_update")                # tampering, deliberately
        db.execute("UPDATE audit SET actor='someone' WHERE seq=2")
        db.commit()
        db.close()
        assert w.store.verify_chain() == ["entry 2: content changed"]


# ==================================================================== 11. rights gate
def test_11_rights_gate_refusals_fail_closed():
    with world() as w:
        assert w.g["verdict"] == R.PASS and w.g["reasons"] == []
        # the PROJECT's real records: no declaration, no decision, no permission -> refused
        real = R.RightsGate(None, w.w["owner_candidates_path"])
        gr = real.check(w.w["sha256"], w.w["video_path"])
        assert gr["verdict"] != R.PASS
        assert {"NO_RIGHTS_REVIEW_DECISION", "NO_RIGHTS_DECLARATION"} <= set(gr["reasons"])
        refused(lambda: V.Video(w.w["video_path"], gr), "has not cleared this video")
        svc_real = AN.AnnotationService(w.store, TAX, real, "ann1")
        refused(lambda: svc_real.create_manual(w.ctx, 10), "VIDEO_NOT_CLEARED_FOR_ANNOTATION")
        refused(lambda: V.Video(w.w["video_path"], {**w.g, "sha256": "0" * 64}),
                "not the bytes the gate cleared")
        refused(lambda: V.Video(w.w["video_path"], {**w.g, "uses": ["training"]}),
                "has not cleared")
        # a typed identity that holds no permission, or is not assigned
        refused(lambda: w.svc("ann3").create_manual(w.ctx, 10),
                "NOT_AN_ASSIGNED_ANNOTATOR_FOR_THIS_VIDEO")
        refused(lambda: w.svc("someone").create_manual(w.ctx, 10), "NO_ANNOTATION_PERMISSION")
        refused(lambda: w.svc("").create_manual(w.ctx, 10), "NO_IDENTITY_GIVEN")
        # revoking the rights decision mid-session stops the very next action
        from src.stroke_temporal import rights_review as RR
        rr = RR.RightsReviews(w.w["paths"]["rights_reviews"], w.w["paths"]["reviewers"],
                              w.w["paths"]["ledger"])
        decl = json.load(open(w.w["paths"]["rights"], encoding="utf-8"))["declarations"][0]
        cur = rr.current(w.w["sha256"], RR.declaration_sha(decl))
        rr.invalidate(decision_entry_sha256=cur["entry_sha256"], actor="rev1",
                      reason="new evidence", evidence_reference="synthetic")
        refused(lambda: w.svc("ann1").create_manual(w.ctx, 10),
                "DECISION_INVALIDATED_PENDING_RECONSIDERATION")
    cases = [({"licence_blocked_finding": True}, "DOCUMENTARY_FINDING:LICENSE_BLOCKED"),
             ({"permitted_uses": ("storage",)}, "USES_NOT_CLEARED_BY_REVIEW:annotation"),
             ({"rights_decision": "NEEDS_MORE_EVIDENCE"}, "RIGHTS_REVIEW:NEEDS_MORE_EVIDENCE"),
             ({"rights_decision": None}, "NO_RIGHTS_REVIEW_DECISION"),
             ({"consent_status": "PENDING"}, "CONSENT_DECLARATION_NOT_COMPLETE:PENDING"),
             ({"approve_contract": False}, "ANNOTATION_CONTRACT_NOT_APPROVED"),
             ({"owner_list": False}, "NO_SESSION_ID_FOR_CONSENT"),
             ({"annotators": ("ann1",)}, "NEEDS_TWO_ANNOTATORS_AND_AN_ADJUDICATOR")]
    for kw, code in cases:
        with world(**kw) as w:
            assert w.g["verdict"] != R.PASS and code in w.g["reasons"], (kw, w.g["reasons"])
            assert w.video is None
            refused(lambda: w.svc("ann1").create_manual(w.ctx, 10),
                    "VIDEO_NOT_CLEARED_FOR_ANNOTATION")
    # the owner's list can fill what no record knows, never re-label footage a record knows
    with world() as w:
        json.dump({"videos": {w.w["sha256"]: {"sources": ["BWF_TV"]}}},
                  open(w.w["paths"]["hash_index"], "w"))
        g = w.gate.check(w.w["sha256"], w.w["video_path"])
        assert g["candidate"]["source"] == "BWF_TV"           # the owner list said SYNTHETIC_DEMO
        assert g["candidate"]["session_id"] == "demo_session"  # filled from the owner list
        gt = w.gate.check(w.w["sha256"], w.w["video_path"], R.TRAINING_USES)
        assert any(r.startswith("RESEARCH_ONLY_SOURCE_NOT_PERMITTED_FOR") for r in gt["reasons"])
    # a failure while reading the records is a refusal, never a pass
    with world() as w:
        from src.stroke_temporal import data_readiness as DR
        real_load = DR.load_context
        DR.load_context = lambda *a, **k: (_ for _ in ()).throw(OSError("disk"))
        try:
            g = w.gate.check(w.w["sha256"], w.w["video_path"])
        finally:
            DR.load_context = real_load
        assert g["verdict"] == R.BLOCKED and g["reasons"] == ["RIGHTS_GATE_ERROR:OSError"]
    # annotation permission is not training permission
    with world() as w:
        gt = w.gate.check(w.w["sha256"], w.w["video_path"], R.TRAINING_USES)
        assert w.g["verdict"] == R.PASS and gt["verdict"] != R.PASS
        assert "USES_NOT_CLEARED_BY_REVIEW:training" in gt["reasons"]


# ==================================================================== 12. taxonomy
def test_12_unapproved_taxonomy_is_a_draft_and_refuses_training():
    assert TAX["status"] == TX.DRAFT and TAX["source"] == "APP_DRAFT"
    owner = CFG["owner_taxonomy_path"]
    if not os.path.isfile(owner):
        assert TAX["not_approved_because"] == [
            "NO_OWNER_DOUBLES_TAXONOMY_AT_THE_CONFIGURED_LOCATION"]
    with tmpdir() as d:
        p = os.path.join(d, "owner.json")
        json.dump({"id": "doubles_v1", "labels": ["smash", "drop"]}, open(p, "w"))
        t = TX.load(CFG["draft_taxonomy_path"], p)
        assert t["status"] == TX.DRAFT and \
            "OWNER_TAXONOMY:TARGET_TAXONOMY_NOT_OWNER_APPROVED" in t["not_approved_because"]
        json.dump({"id": "doubles_v1", "labels": ["smash", "drop"],
                   "owner_approval_reference": "synthetic"}, open(p, "w"))
        t = TX.load(CFG["draft_taxonomy_path"], p)
        assert t["status"] == TX.APPROVED and t["labels"] == ["smash", "drop"]
        open(p, "w").write("{broken")
        assert TX.load(CFG["draft_taxonomy_path"], p)["not_approved_because"] == [
            "OWNER_TAXONOMY_FILE_UNREADABLE"]
        bad = os.path.join(d, "draft.json")
        for doc, why in (({**json.load(open(CFG["draft_taxonomy_path"])),
                           "labels": ["smash", "unknown"]}, "status, never a class"),
                         ({**json.load(open(CFG["draft_taxonomy_path"])), "status": "APPROVED"},
                          "only ever be a draft")):
            json.dump(doc, open(bad, "w"))
            try:
                TX.load(bad, None)
                raise AssertionError("accepted %s" % doc)
            except ValueError as exc:
                assert why in str(exc)
    with world() as w:
        s = w.svc("ann1")
        e = s.create_manual(w.ctx, 30)
        refused(lambda: s.edit(w.ctx, e["event_id"], {"stroke_status": SC.LABELLED,
                                                      "stroke_label": "block"}, e["_revision"]),
                "LABEL_NOT_IN_TAXONOMY")
        assert "TAXONOMY_NOT_APPROVED" in EX.eligibility(e, TAX, {"verdict": R.PASS})


# ==================================================================== 13. export refusals
def test_13_export_refuses_unverified_or_ineligible_records():
    with world() as w:
        refused(lambda: EX.export(w.store, TAX, w.gate, w.export_root, actor="ann1"),
                "NOTHING_TO_EXPORT")
        assert not os.path.isdir(w.export_root) or os.listdir(w.export_root) == []
        e = labelled(w, frame=40)
        v = w.svc("adj1").review(w.ctx, e["event_id"], e["_revision"], "APPROVE")
        msg = refused(lambda: EX.export(w.store, TAX, w.gate, w.export_root, actor="ann1",
                                        training_ready=True), "TRAINING_READY_EXPORT_REFUSED")
        for code in ("SYNTHETIC_DATA_IS_NEVER_TRAINING_DATA", "TAXONOMY_NOT_APPROVED",
                     "FOOTAGE_NOT_CLEARED_FOR_TRAINING", EX.NO_POLICY):
            assert code in msg, code
        assert not os.path.isdir(w.export_root) or os.listdir(w.export_root) == []
        out = EX.export(w.store, TAX, w.gate, w.export_root, actor="ann1")
        assert out["manifest"]["training_ready"] is False
        rec = EX.load(out["dir"], TAX)["records"][0]
        assert rec["training_eligible"] is False and rec["record_class"] == "VERIFIED"
        # every condition is needed; the doubles labelling policy has no approval at all
        approved = {**TAX, "status": "APPROVED"}
        ok = {**v, "synthetic": False, "taxonomy_status": "APPROVED", "ai_suggestions_shown":
              False}
        assert EX.eligibility(ok, approved, {"verdict": R.PASS}) == [EX.NO_POLICY]
        for change, code in (({"status": SC.PENDING}, "NOT_VERIFIED:PENDING"),
                             ({"ai_suggestions_shown": True},
                              "AI_SUGGESTIONS_WERE_VISIBLE_WHILE_LABELLING"),
                             ({"synthetic": True}, "SYNTHETIC_DATA_IS_NEVER_TRAINING_DATA"),
                             ({"taxonomy_version": "old"},
                              "LABELLED_UNDER_A_DIFFERENT_TAXONOMY_VERSION")):
            assert code in EX.eligibility({**ok, **change}, approved, {"verdict": R.PASS})
        assert "FOOTAGE_NOT_CLEARED_FOR_TRAINING" in EX.eligibility(ok, approved,
                                                                     {"verdict": R.FAIL})
        # a failure while writing leaves no folder and no partial file behind
        before = sorted(os.listdir(w.export_root))
        real_rename = EX.os.rename
        EX.os.rename = lambda *a: (_ for _ in ()).throw(OSError("disk full"))
        try:
            EX.export(w.store, TAX, w.gate, w.export_root, actor="ann1")
            raise AssertionError("export reported success")
        except OSError:
            pass
        finally:
            EX.os.rename = real_rename
        assert sorted(os.listdir(w.export_root)) == before
        # an earlier export is never touched by a later one
        first = {n: sha_file(os.path.join(out["dir"], n)) for n in os.listdir(out["dir"])}
        labelled(w, frame=70)
        EX.export(w.store, TAX, w.gate, w.export_root, actor="ann1")
        assert {n: sha_file(os.path.join(out["dir"], n)) for n in os.listdir(out["dir"])} == \
            first


# ==================================================================== 14. sources unchanged
def test_14_source_files_are_never_modified():
    with world() as w:
        files = [w.w["video_path"], w.w["analysis_jsonl"], w.w["analysis_summary"],
                 w.w["owner_candidates_path"]] + [p for p in w.w["paths"].values()
                                                   if os.path.isfile(p)]
        before = {p: sha_file(p) for p in files}
        s = w.svc("ann1")
        s.import_ai_candidates(w.ctx, w.analysis.candidates)
        e = labelled(w, frame=40)
        w.svc("adj1").review(w.ctx, e["event_id"], e["_revision"], "APPROVE")
        [w.video.frame(i) for i in (0, 47, 95)]
        w.analysis.alignment(w.video, w.ctx.sha256)
        EX.export(w.store, TAX, w.gate, w.export_root, actor="ann1")
        w.gate.check(w.w["sha256"], w.w["video_path"], R.TRAINING_USES)
        assert {p: sha_file(p) for p in files} == before


# ==================================================================== 15. production untouched
PROTECTED = ("src/stroke/feature_builder.py", "src/stroke/stroke_inference.py",
             "src/stroke/model.py", "src/stroke/court_frame.py",
             "src/stroke_doubles/four_player_stroke_adapter.py",
             "src/stroke_temporal/data_readiness.py", "src/stroke_temporal/governance.py",
             "src/stroke_temporal/rights_review.py", "src/contact_events/timebase.py",
             "streamlit_app/services/contact_stroke_service.py",
             "config/four_player_stroke_adapter.json", "config/doubles_stroke_classification.json",
             "config/stroke_classification.json", "config/stroke_taxonomy.production.json",
             "config/reviewer_registry.json", "config/footage_rights_declaration.json",
             "config/first_party_recording_consent.json",
             "config/stroke_video_rights_registry.json", "production_model_manifest.json",
             "outputs/stroke_models/BFMD_offline_tcn.pt")
ABSENT = ("config/stroke_permission_ledger.jsonl", "config/footage_rights_review_ledger.jsonl",
          "config/doubles_stroke_taxonomy.json")


def _state():
    from src.contact_events import rollout as RO
    return {"hashes": {p: sha_file(os.path.join(ROOT, p)) for p in PROTECTED},
            "absent": {p: os.path.exists(os.path.join(ROOT, p)) for p in ABSENT},
            "rollout": RO.state()["state"],
            "flags": {p: json.load(open(os.path.join(ROOT, p), encoding="utf-8")).get("enabled")
                      for p in ("config/four_player_stroke_adapter.json",
                                "config/doubles_stroke_classification.json",
                                "config/stroke_classification.json")}}


def test_15_production_flags_protected_files_and_isolation():
    before = _state()
    assert before["rollout"] == "LEGACY_ALL_OFF" and set(before["flags"].values()) == {False}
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
                       "sqlite3.connect") and args:
            path, writing = args[0], True
        if writing and isinstance(path, (str, os.PathLike)):
            full = os.path.normcase(os.path.abspath(os.fspath(path)))
            if full.startswith(root) and not full.startswith(tmp) and \
                    "__pycache__" not in full:      # Python's own bytecode cache
                seen.append((event, full))
    sys.addaudithook(hook)
    try:
        with world() as w:
            w.svc("ann1").import_ai_candidates(w.ctx, w.analysis.candidates)
            e = labelled(w, frame=40)
            w.svc("adj1").review(w.ctx, e["event_id"], e["_revision"], "APPROVE")
            EX.export(w.store, TAX, w.gate, w.export_root, actor="ann1")
            R.RightsGate().check(w.w["sha256"], w.w["video_path"])     # the REAL records
    finally:
        armed[0] = False                       # an audit hook cannot be removed; disarmed
    assert seen == [], seen[:5]
    assert _state() == before
    # nothing the app runs loads a model framework or stroke-classification code
    # the app under test first, then the repository (the same folder, except when this file runs
    # from a copy of the app: the mutation check found the copy's modules were never imported)
    code = ("import sys, os, tempfile; sys.path[:0] = [%r, %r]\n"
            "from four_player_annotation import demo as D, rights as R, video as V, "
            "ai_outputs as AO, overlays as OV, store as ST, annotation as AN, export as EX\n"
            "d = tempfile.mkdtemp(); w = D.build(os.path.join(d, 'w'))\n"
            "g = D.gate_for(w).check(w['sha256'], w['video_path'])\n"
            "v = V.Video(w['video_path'], g); OV.draw(v.frame(5), "
            "AO.Analysis(w['analysis_jsonl']).record(5))\n"
            "bad = sorted(m for m in sys.modules if m.split('.')[0] in ('torch', 'tensorflow', "
            "'keras', 'ultralytics', 'mmpose') or m.startswith(('src.stroke.', "
            "'src.stroke_bst', 'src.stroke_multimodal', 'streamlit_app')))\n"
            "print(g['verdict'], bad)" % (os.path.dirname(APP_DIR), ROOT))
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True,
                       text=True, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 0 and r.stdout.strip() == "PASS []", (r.stdout, r.stderr[-600:])
    # no stroke-classifier, network or training code in the app's source
    banned = re.compile(r"^\s*(import|from)\s+(torch|tensorflow|keras|ultralytics|requests|"
                        r"urllib|socket|streamlit_app|src\.stroke\b|src\.stroke\.|src\.stroke_bst|"
                        r"src\.stroke_multimodal)|torch\.load|load_state_dict|\.fit\(|\.train\(\)",
                        re.M)
    for dp, dn, fn in os.walk(APP_DIR):
        dn[:] = [d for d in dn if d not in ("__pycache__", "tests")]
        for f in fn:
            if f.endswith(".py"):
                m = banned.search(open(os.path.join(dp, f), encoding="utf-8").read())
                assert m is None, (f, m.group(0))
    # the project's repository-wide rally-label audit finds nothing in the app's own files
    from src.eval import rally_corpus as RC
    scan = RC.scan_for_rally_labels(APP_DIR)
    assert scan["candidate_count"] == 0, scan["candidates"]
    assert not os.path.exists(os.path.join(APP_DIR, "pages"))     # no inherited pages
    # a synthetic world is never built inside the repository (its governance logs would be
    # anchored into the user's real anchor journal), also when the app runs from a copy. The
    # target's parent is a FILE, so even with the guard broken nothing can be created there.
    blocker = os.path.join(ROOT, "four_player_annotation", "data", ".gitignore")
    assert os.path.isfile(blocker)
    target = os.path.join(blocker, "synthetic_world")
    real_root = S.ROOT
    assert not D._inside_repository(os.path.join(tempfile.gettempdir(), "fpa_world"))
    for app_root in (real_root, tempfile.gettempdir()):
        S.ROOT = app_root
        try:
            assert D._inside_repository(os.path.join(ROOT, "four_player_annotation", "data",
                                                     "synthetic_world"))
            D.build(target)
            raise AssertionError("a synthetic world build started inside the repository")
        except ValueError as exc:
            assert "outside the repository" in str(exc)
        except OSError as exc:
            raise AssertionError("the guard let a build start inside the repository: %r" % exc)
        finally:
            S.ROOT = real_root
    assert os.path.isfile(blocker)
    # nothing outside the app imports or names it. Checked LAST, so a failure here can never
    # hide the checks above (until 2026-10-25 it came first, and from 2026-10-22 its failure
    # left the rally-label audit, the pages check and the demo-world guard unenforced). The
    # condition is unchanged; the message says, per line, what kind of reference each hit is.
    uses = re.compile(r"\bfour_player_annotation\b")
    hits, where = [], []
    for top in ("src", "streamlit_app", "scripts", "player_tracking", "tests", "config"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [d for d in dn if d != "__pycache__"]
            for f in fn:
                if f.endswith((".py", ".json", ".yaml", ".yml")) and uses.search(
                        open(os.path.join(dp, f), encoding="utf-8", errors="ignore").read()):
                    hits.append(os.path.relpath(os.path.join(dp, f), ROOT))
    for f in ("pipeline.py", "run_dashboard.py", "run_coach_dashboard.py"):
        p = os.path.join(ROOT, f)
        if os.path.isfile(p) and uses.search(open(p, encoding="utf-8", errors="ignore").read()):
            hits.append(f)
    for rel in hits:
        lines = open(os.path.join(ROOT, rel), encoding="utf-8", errors="ignore").read().splitlines()
        for n, line in enumerate(lines, 1):
            if uses.search(line):
                where.append("%s:%d %s" % (rel, n, _reference_kind(line)))
    assert hits == [], where


def _reference_kind(line: str) -> str:
    """What a line naming the app does with it (for the message only; any hit fails)."""
    if re.search(r"^\s*(import|from)\s+four_player_annotation\b|import_module\(\s*['\"]"
                 r"four_player_annotation|__import__\(\s*['\"]four_player_annotation", line):
        return "IMPORT"
    if re.search(r"four_player_annotation['\"]\s*,\s*['\"]|four_player_annotation[/\\]", line):
        return "FILE_PATH"
    return "NAME"


# ==================================================================== 16. window warnings
def test_16_track_switch_and_missing_frame_warnings():
    with tmpdir() as d:
        rows = D.analysis_records(n_frames=60, contacts=())
        for r in rows[30:]:                       # the tracker swaps the near pair's ids
            for p in r["players"]:
                if p["local_track_id"] in (3, 4):
                    p["local_track_id"] = 7 - p["local_track_id"]
        rows[35]["players"].append(dict(rows[35]["players"][0]))      # one id twice
        for p in rows[36]["players"]:
            p["provenance"] = "predicted" if p["local_track_id"] == 2 else p["provenance"]
        rows[40]["players"][1]["bbox"] = list(rows[40]["players"][0]["bbox"])  # overlap
        rows[44]["shot"]["is_boundary"] = True
        an = AO.Analysis(jsonl(os.path.join(d, "s.jsonl"), rows))
        warns = an.window_warnings(25, 45)
        for code in ("TRACK_3_JUMPS_AT_30_POSSIBLE_ID_SWITCH", "DUPLICATE_TRACK_ID_AT_FRAME_35",
                     "TRACK_2_PREDICTED_NOT_DETECTED_AT_36", "TRACKS_1_AND_2_OVERLAP_AT_40",
                     "CAMERA_CUT_AT_FRAME_44"):
            assert code in warns, (code, warns)
        assert an.window_warnings(0, 20) == []


# ==================================================================== 17. the UI
def _app(tmp: str):
    from streamlit.testing.v1 import AppTest
    cfg = json.load(open(S.CONFIG_PATH, encoding="utf-8"))
    cfg["store_path"] = os.path.join(tmp, "real_store.sqlite")
    cfg["export_root"] = os.path.join(tmp, "real_exports")
    cfg["owner_candidates_path"] = os.path.join(tmp, "no_owner_list.json")
    p = os.path.join(tmp, "cfg.json")
    json.dump(cfg, open(p, "w", encoding="utf-8"))
    os.environ[S.CONFIG_ENV] = p
    os.environ[D.DEMO_DIR_ENV] = os.path.join(tmp, "demo")
    return AppTest.from_file(os.path.join(APP_DIR, "app.py"), default_timeout=180)


def test_17_app_launches_refuses_real_footage_and_annotates_the_demo():
    with tmpdir() as d:
        try:
            at = _app(d)
            at.run()
            assert not at.exception, [e.value for e in at.exception]
            assert any("DRAFT" in i.value for i in at.info)
            # real records: a video with no rights record is refused and never decoded
            w = D.build(os.path.join(d, "other"))
            at.selectbox(key="video_choice").set_value("Other file...").run()
            at.text_input(key="other_path").input(w["video_path"]).run()
            at.text_input(key="actor").input("ann1").run()
            at.button(key="check_rights").click().run()
            assert not at.exception, [e.value for e in at.exception]
            assert any("REFUSED" in e.value for e in at.error)
            assert len(at.get("image")) == 0 and len(at.get("video")) == 0  # nothing shown
            assert not os.path.exists(os.path.join(d, "real_store.sqlite"))
            # the synthetic demo: cleared by its own temporary records, through the same gate
            at.radio(key="mode").set_value(DEMO_LABEL).run()
            at.selectbox(key="video_choice").set_value("synthetic_demo.mp4 (SYNTHETIC)").run()
            at.button(key="check_rights").click().run()
            assert not at.exception, [e.value for e in at.exception]
            assert any("PASS for annotation" in s.value for s in at.success)
            assert len(at.get("image")) > 0     # the selector used above does find frames
            at.button(key="create").click().run()
            at.button(key="import_ai").click().run()
            at.button(key="fwd_n").click().run()
            assert at.session_state["frame"] == 5 and not at.exception
            demo = ST.Store(os.path.join(d, "demo", "store.sqlite"), ST.SYNTHETIC)
            evs = demo.events()
            demo.close()
            assert len(evs) == 4 and {e["status"] for e in evs} == {SC.DRAFT}
            assert all(e["synthetic"] for e in evs)
            at.button(key="export_training").click().run()
            assert any("TRAINING_READY_EXPORT_REFUSED" in e.value for e in at.error)
        finally:
            os.environ.pop(S.CONFIG_ENV, None)
            os.environ.pop(D.DEMO_DIR_ENV, None)
            import streamlit as st
            st.cache_resource.clear()       # releases the app's cached store and decoder


def test_18_the_ui_submits_what_is_shown_and_preselects_nothing():
    """Three UI defects found in the readiness round, each pinned here:
    D1 a person's confirmation applied to the SAVED values while the form showed unsaved ones;
    D2 the stroke-label box pre-selected a label nobody chose, and saving kept it;
    D3 the native player re-read the whole video file on every frame step."""
    from streamlit.runtime import memory_media_file_storage as MMS
    reads, orig = [], MMS.MemoryMediaFileStorage._read_file

    def counting(self, filename):
        data = orig(self, filename)
        reads.append(len(data))
        return data

    MMS.MemoryMediaFileStorage._read_file = counting
    with tmpdir() as d:
        try:
            at = _app(d)
            at.run()
            at.radio(key="mode").set_value(DEMO_LABEL).run()
            at.text_input(key="actor").input("ann1").run()
            at.selectbox(key="video_choice").set_value("synthetic_demo.mp4 (SYNTHETIC)").run()
            at.button(key="check_rights").click().run()
            assert not at.exception, [e.value for e in at.exception]
            # D3: stepping frames reads no video file; the player reads it only when shown
            del reads[:]
            for _ in range(3):
                at.button(key="fwd_1").click().run()
            assert reads == [], reads
            at.toggle(key="native_player").set_value(True).run()
            assert len(reads) >= 1
            at.toggle(key="native_player").set_value(False).run()
            del reads[:]
            at.button(key="fwd_1").click().run()
            assert reads == [] and at.session_state["frame"] == 4

            def event():
                s = ST.Store(os.path.join(d, "demo", "store.sqlite"), ST.SYNTHETIC)
                try:
                    return s.events()[0]
                finally:
                    s.close()

            # D2: a new event's label box is empty; LABELLED with no label chosen is refused
            at.button(key="create").click().run()
            e = event()
            k = "ed_%s_%d_" % (e["event_id"], e["_revision"])
            assert at.selectbox(key=k + "label").value is None
            at.radio(key=k + "hitter").set_value("A")
            at.radio(key=k + "sstat").set_value(SC.LABELLED)
            at.button(key=k + "save").click().run()
            assert any("LABELLED_WITHOUT_LABEL" in x.value for x in at.error)
            e = event()
            assert (e["hitter"], e["stroke_status"], e["stroke_label"]) == (
                SC.HITTER_UNRESOLVED, SC.UNRESOLVED, None)
            # D1: what is shown is what is saved and submitted, with both confirmations
            k = "ed_%s_%d_" % (e["event_id"], e["_revision"])
            at.radio(key=k + "hitter").set_value("B")
            at.radio(key=k + "sstat").set_value(SC.LABELLED)
            at.selectbox(key=k + "label").set_value("drop")
            at.button(key=k + "save_submit").click().run()
            assert any("HUMAN_CONFIRMATION_REQUIRED" in x.value for x in at.error)
            e = event()
            assert (e["hitter"], e["stroke_label"], e["status"]) == ("B", "drop", SC.DRAFT)
            at.run()                        # the saved revision's form (new widget keys)
            k = "ed_%s_%d_" % (e["event_id"], e["_revision"])
            assert at.radio(key=k + "hitter").value == "B"
            assert not at.checkbox(key=k + "conf_h").value     # never carried over
            at.radio(key=k + "hitter").set_value("C")
            at.checkbox(key=k + "conf_h").check()
            at.checkbox(key=k + "conf_s").check()
            at.button(key=k + "save_submit").click().run()
            assert not at.exception, [x.value for x in at.exception]
            e = event()
            assert (e["hitter"], e["stroke_label"], e["status"], e["hitter_confirmed_by"],
                    e["stroke_confirmed_by"]) == ("C", "drop", SC.PENDING, "ann1", "ann1")
        finally:
            MMS.MemoryMediaFileStorage._read_file = orig
            os.environ.pop(S.CONFIG_ENV, None)
            os.environ.pop(D.DEMO_DIR_ENV, None)
            import streamlit as st
            st.cache_resource.clear()


def test_19_files_saved_with_a_byte_order_mark_are_read():
    """Windows tools (PowerShell 5.1 `Set-Content -Encoding utf8`, Notepad) start UTF-8 files
    with a BOM. Found in the readiness round: such an app config stopped the app with a
    JSONDecodeError, and such an owner list read as UNREADABLE. The content - and therefore
    every decision - is the same with or without the BOM."""
    bom = b"\xef\xbb\xbf"

    def with_bom(src, dst, doc=None):
        data = json.dumps(doc).encode("utf-8") if doc is not None else open(src, "rb").read()
        with open(dst, "wb") as fh:
            fh.write(bom + data)
        return dst

    with tmpdir() as d:
        assert S.load(with_bom(S.CONFIG_PATH, os.path.join(d, "cfg.json"))) == S.load(
            S.CONFIG_PATH)
        draft = with_bom(CFG["draft_taxonomy_path"], os.path.join(d, "draft.json"))
        t = TX.load(draft, None)
        assert (t["status"], t["labels"]) == (TX.DRAFT, TAX["labels"])
        owner = with_bom(None, os.path.join(d, "owner.json"),
                         {"id": "doubles_v1", "labels": ["smash", "drop"],
                          "owner_approval_reference": "synthetic"})
        assert TX.load(CFG["draft_taxonomy_path"], owner)["status"] == TX.APPROVED
    with world() as w:
        p = w.w["owner_candidates_path"]
        before = w.gate.check(w.w["sha256"], w.w["video_path"])
        with_bom(p, p + ".bom")
        os.replace(p + ".bom", p)
        assert open(p, "rb").read(3) == bom
        after = w.gate.check(w.w["sha256"], w.w["video_path"])
        assert before["verdict"] == after["verdict"] == R.PASS
        assert after["candidate_facts"]["owner_list"] == ["FOUND"]
        assert after["candidate"] == before["candidate"]


def _rights_records():
    """The project's real rights, consent, people and approval records: sha256, or None when
    absent. A practice session must leave every one exactly as it was."""
    from src.stroke_temporal import data_readiness as DR
    return {k: (sha_file(p) if os.path.isfile(p) else None) for k, p in sorted(DR.PATHS.items())}


def test_20_synthetic_demo_practice_mode_end_to_end():
    """The practice workflow through the real UI: a real-mode video is refused and never
    decoded, the demo opens only its own asset, a person labels and confirms, a different
    person verifies, the practice export is marked as practice, and the records survive a
    restart - while no rights record, real store or anchor journal is touched."""
    from src.contact_events import timebase as TB
    from src.stroke_temporal import audit_anchor as AA
    calls, real_fns = [], {n: getattr(TB, n) for n in ("probe", "frame_table", "exact_frame")}

    def counted(name):
        def fn(*a, **k):
            calls.append(name)
            return real_fns[name](*a, **k)
        return fn

    records_before = _rights_records()
    anchors_before = os.path.isdir(AA.default_dir())
    real_store_before = os.path.exists(CFG["store_path"])
    guard = os.environ["BADMINTON_AUDIT_ANCHOR_DIR"]
    with tmpdir() as d:
        for n in real_fns:
            setattr(TB, n, counted(n))
        try:
            at = _app(d)
            at.run()
            assert not at.exception, [e.value for e in at.exception]
            # a video with no project rights record, in real mode: refused, nothing decoded,
            # and the way to practise is shown - no override of any kind is offered
            stand_in = D.build(os.path.join(d, "not_cleared"))
            at.selectbox(key="video_choice").set_value("Other file...").run()
            at.text_input(key="other_path").input(stand_in["video_path"]).run()
            at.text_input(key="actor").input("ann1").run()
            at.button(key="check_rights").click().run()
            assert any("REFUSED" in e.value for e in at.error)
            assert any(DEMO_LABEL in i.value for i in at.info)
            assert calls == [] and len(at.get("image")) == 0 and len(at.get("video")) == 0
            assert not any(BANNER in e.value for e in at.error)
            # practice mode: the unmistakable banner, and the demo video is the only choice
            at.radio(key="mode").set_value(DEMO_LABEL).run()
            assert not at.exception, [e.value for e in at.exception]
            assert any(BANNER in e.value for e in at.sidebar.error)
            assert any(x.value.startswith("### " + BANNER) for x in at.warning)   # main banner
            assert at.selectbox(key="video_choice").options == ["synthetic_demo.mp4 (SYNTHETIC)"]
            at.selectbox(key="video_choice").set_value("synthetic_demo.mp4 (SYNTHETIC)").run()
            at.button(key="check_rights").click().run()
            assert any("PASS for annotation" in s.value for s in at.success)
            assert calls and len(at.get("image")) > 0       # the demo, and only it, is decoded
            for _ in range(2):
                at.button(key="fwd_1").click().run()
            assert at.session_state["frame"] == 2
            # a person creates, labels from the seven draft labels, and confirms
            at.button(key="create").click().run()
            demo_store = os.path.join(d, "demo", "store.sqlite")

            def event():
                s = ST.Store(demo_store, ST.SYNTHETIC)
                try:
                    return s.events()[0]
                finally:
                    s.close()

            e = event()
            assert (e["contact_frame"], e["synthetic"], e["status"]) == (2, True, SC.DRAFT)
            k = "ed_%s_%d_" % (e["event_id"], e["_revision"])
            assert at.selectbox(key=k + "label").options == SEVEN
            assert at.selectbox(key=k + "label").value is None
            at.radio(key=k + "hitter").set_value("D")
            at.radio(key=k + "sstat").set_value(SC.LABELLED)
            at.selectbox(key=k + "label").set_value("net_shot")
            at.checkbox(key=k + "conf_h").check()
            at.checkbox(key=k + "conf_s").check()
            at.button(key=k + "save_submit").click().run()
            e = event()
            assert (e["hitter"], e["stroke_label"], e["status"], e["stroke_confirmed_by"]) == (
                "D", "net_shot", SC.PENDING, "ann1")
            # the annotator cannot verify their own event; the assigned adjudicator can
            assert at.button(key="review_go").disabled
            at.text_input(key="actor").input("adj1").run()
            at.button(key="review_go").click().run()
            assert not at.exception, [x.value for x in at.exception]
            e = event()
            assert (e["status"], e["reviewer_id"]) == (SC.VERIFIED, "adj1")
            # the practice export is named, marked and refused as practice
            at.button(key="export_go").click().run()
            exports = os.listdir(os.path.join(d, "demo", "exports"))
            assert len(exports) == 1 and exports[0].startswith(EX.PRACTICE_PREFIX + "_"), exports
            back = EX.load(os.path.join(d, "demo", "exports", exports[0]), TAX)
            m = back["manifest"]
            assert back["problems"] == [] and m["synthetic"] is True
            assert (m["purpose"], m["store_mode"], m["training_ready"]) == (
                EX.PURPOSE_PRACTICE, ST.SYNTHETIC, False)
            assert all(r["synthetic"] and not r["training_eligible"] and
                       "SYNTHETIC_DATA_IS_NEVER_TRAINING_DATA" in r["training_ineligible_reasons"]
                       for r in back["records"])
            at.button(key="export_training").click().run()
            assert any("TRAINING_READY_EXPORT_REFUSED" in x.value for x in at.error)
            # save and reload: a fresh session finds the practice record where it was left
            import streamlit as st
            st.cache_resource.clear()
            at2 = _app(d)
            at2.run()
            at2.radio(key="mode").set_value(DEMO_LABEL).run()
            at2.text_input(key="actor").input("ann2").run()
            at2.button(key="check_rights").click().run()
            assert any("VERIFIED" in o for o in at2.selectbox(key="event_sel").options)
            # nothing reached the real side
            assert not os.path.exists(os.path.join(d, "real_store.sqlite"))
            assert os.path.exists(CFG["store_path"]) == real_store_before
        finally:
            for n, fn in real_fns.items():
                setattr(TB, n, fn)
            os.environ.pop(S.CONFIG_ENV, None)
            os.environ.pop(D.DEMO_DIR_ENV, None)
            import streamlit as st
            st.cache_resource.clear()
    assert _rights_records() == records_before          # no rights record changed
    assert os.path.isdir(AA.default_dir()) == anchors_before
    assert os.listdir(guard) == []                      # not even the throwaway journal was used


def test_21_seven_draft_labels_demo_scope_and_unknown_status_fail_closed():
    assert TAX["labels"] == SEVEN and TAX["status"] == TX.DRAFT
    # every one of the seven draft labels can be chosen, confirmed and verified; a missing or
    # foreign label is refused
    with world() as w:
        s, adj = w.svc("ann1"), w.svc("adj1")
        for i, lab in enumerate(SEVEN):
            e = s.create_manual(w.ctx, 5 + 12 * i)
            e = s.edit(w.ctx, e["event_id"], {"hitter": SC.SLOTS[i % 4],
                                              "stroke_status": SC.LABELLED, "stroke_label": lab},
                       e["_revision"])
            e = s.submit(w.ctx, e["event_id"], e["_revision"], confirm_hitter=True,
                         confirm_stroke=True)
            v = adj.review(w.ctx, e["event_id"], e["_revision"], "APPROVE")
            assert (v["stroke_label"], v["status"]) == (lab, SC.VERIFIED)
        e = s.create_manual(w.ctx, 90)
        for bad, code in ((None, "LABELLED_WITHOUT_LABEL"), ("", "LABELLED_WITHOUT_LABEL"),
                          ("lob", "LABEL_NOT_IN_TAXONOMY"), ("unknown", "NOT_A_STROKE_CLASS"),
                          ("Smash", "LABEL_NOT_IN_TAXONOMY")):
            refused(lambda: s.edit(w.ctx, e["event_id"], {"stroke_status": SC.LABELLED,
                                                          "stroke_label": bad}, e["_revision"]),
                    code)
        out = EX.export(w.store, TAX, w.gate, w.export_root, actor="adj1")
        recs = EX.load(out["dir"], TAX)["records"]
        assert sorted(r["stroke_label"] for r in recs if r["stroke_label"]) == sorted(SEVEN)
        assert not any(r["training_eligible"] for r in recs)
        assert os.path.basename(out["dir"]).startswith(EX.PRACTICE_PREFIX + "_")
    with tmpdir() as d:
        # the demo cannot clear another video - even one its OWN records would clear
        a = D.build(os.path.join(d, "a"))
        os.makedirs(os.path.join(d, "b"))
        D.write_video(os.path.join(d, "b", "synthetic_demo.mp4"), n_frames=60)
        b = D.build(os.path.join(d, "b"))
        assert a["sha256"] != b["sha256"]
        ga, gb = D.gate_for(a), D.gate_for(b)
        pass_a, pass_b = ga.check(a["sha256"], a["video_path"]), gb.check(b["sha256"],
                                                                          b["video_path"])
        assert pass_a["verdict"] == pass_b["verdict"] == R.PASS
        for uses in (R.ANNOTATION_USES, R.TRAINING_USES):
            x = ga.check(b["sha256"], b["video_path"], uses)
            assert (x["verdict"], x["reasons"], x["candidate"]) == (
                R.BLOCKED, [D.SCOPE_REASON], None)
        refused(lambda: V.Video(b["video_path"], ga.check(b["sha256"], b["video_path"])),
                "has not cleared", D.SCOPE_REASON)
        refused(lambda: V.Video(b["video_path"], pass_a), "not the bytes the gate cleared")
        store = ST.Store(os.path.join(d, "s.sqlite"), ST.SYNTHETIC)

        def ctx(world_, gate_result, n):
            return AN.VideoContext(sha256=world_["sha256"], path=world_["video_path"],
                                   gate=gate_result, frame_count=n, fps=30.0,
                                   time_of=lambda f: f / 30.0)

        try:
            refused(lambda: AN.AnnotationService(store, TAX, ga, "ann1").create_manual(
                ctx(b, pass_b, 60), 5), "VIDEO_NOT_CLEARED_FOR_ANNOTATION", D.SCOPE_REASON)
            # the real gate never clears the demo asset
            real = R.RightsGate(None, CFG["owner_candidates_path"], CFG["uploads_dir"])
            assert real.check(a["sha256"], a["video_path"])["verdict"] != R.PASS
            # an unknown, pending or missing verdict is a refusal, never a pass
            for g in (None, {}, {"uses": ["annotation"], "sha256": a["sha256"]},
                      *({"verdict": v, "uses": ["annotation"], "sha256": a["sha256"]}
                        for v in ("UNKNOWN", "PENDING_REVIEW", None, "pass", ""))):
                refused(lambda: V.Video(a["video_path"], g), "has not cleared")

            class Odd(R.RightsGate):
                def __init__(self, verdict):
                    super().__init__(a["paths"], a["owner_candidates_path"])
                    self.verdict = verdict

                def check(self, sha, path, uses=R.ANNOTATION_USES):
                    return {"verdict": self.verdict, "uses": list(uses), "sha256": sha,
                            "checks": [], "reasons": [], "candidate": None}

            for verdict in ("UNKNOWN", "PENDING", None, "pass"):
                refused(lambda: AN.AnnotationService(store, TAX, Odd(verdict), "ann1")
                        .create_manual(ctx(a, pass_a, D.N_FRAMES), 5),
                        "VIDEO_NOT_CLEARED_FOR_ANNOTATION")
            assert store.events() == []
        finally:
            store.close()


# ==================================================================== review workflow
def test_22_seven_draft_candidates_and_draft_guidance_leave_the_production_taxonomy_alone():
    prod_path = os.path.join(ROOT, "config", "stroke_taxonomy.production.json")
    prod_before, draft_before = sha_file(prod_path), sha_file(CFG["draft_taxonomy_path"])
    assert TAX["labels"] == SEVEN and TAX["status"] == TX.DRAFT
    g = GD.load(TAX)
    assert g["status"] == GD.DRAFT and sorted(g["labels"]) == sorted(SEVEN)
    assert "POSSIBLE_PUSH_RUSH" in g["push_rush"]["rule"]
    # the authoritative production taxonomy is a different thing (nine classes) and untouched
    prod = json.load(open(prod_path, encoding="utf-8"))
    names = [c if isinstance(c, str) else c.get("name") for c in prod["classes"]]
    assert len(names) == 9 and set(names) != set(SEVEN)
    # guidance applies only to its own taxonomy; an approved-looking or mismatched file is refused
    assert GD.load({**TAX, "id": "doubles_v1"}) is None
    base = json.load(open(GD.DEFAULT_PATH, encoding="utf-8"))
    with tmpdir() as d:
        p = os.path.join(d, "g.json")
        for doc, why in (({**base, "status": "APPROVED"}, "only ever be a draft"),
                         ({**base, "labels": {k: v for k, v in base["labels"].items()
                                              if k != "serve"}}, "exactly the taxonomy"),
                         ({**base, "labels": {**base["labels"], "push": "a push"}},
                          "exactly the taxonomy"),
                         ({**base, "push_rush": {}}, "push/rush rule")):
            json.dump(doc, open(p, "w", encoding="utf-8"))
            try:
                GD.load(TAX, p)
                raise AssertionError("accepted: %s" % why)
            except ValueError as exc:
                assert why in str(exc), (why, str(exc))
    # every event records the guidance and taxonomy draft it was made under
    with world() as w:
        e = AN.AnnotationService(w.store, TAX, w.gate, "ann1", guidance=g).create_manual(w.ctx,
                                                                                         12)
        assert (e["guidance_version"], e["taxonomy_version"], e["taxonomy_status"]) == (
            g["ref"], TAX["version"], TX.DRAFT)
    assert (sha_file(prod_path), sha_file(CFG["draft_taxonomy_path"])) == (prod_before,
                                                                           draft_before)


def test_23_unknown_unresolved_out_of_scope_and_push_rush_never_become_classes():
    with world() as w:
        s, adj = w.svc("ann1"), w.svc("adj1")
        e = s.create_manual(w.ctx, 20)
        # status words are refused as labels, even under a taxonomy that lists them
        permissive = {**TAX, "labels": TAX["labels"] + ["unknown", "unresolved", "out",
                                                         "out_of_scope", "Unknown "]}
        for word in ("unknown", "UNRESOLVED", "out", "out_of_scope", "Unknown "):
            rec = {**e, "stroke_status": SC.LABELLED, "stroke_label": word}
            assert "NOT_A_STROKE_CLASS" in SC.validate_event(rec, permissive), word
        # push / rush is not a draft label, and is never recorded as drive or net_shot
        for word in ("push", "rush", "push/rush", "push_rush"):
            refused(lambda: s.edit(w.ctx, e["event_id"], {"stroke_status": SC.LABELLED,
                                                          "stroke_label": word},
                                   e["_revision"]), "LABEL_NOT_IN_TAXONOMY")
        for lab in ("drive", "net_shot"):
            refused(lambda: s.edit(w.ctx, e["event_id"], {
                "stroke_status": SC.LABELLED, "stroke_label": lab,
                "stroke_uncertainty": SC.uncertainty("POSSIBLE_PUSH_RUSH", ["drive"])},
                e["_revision"]), "LABELLED_STROKE_WITH_UNCERTAINTY")
        e = s.edit(w.ctx, e["event_id"], {"hitter": "B", "stroke_status": SC.UNKNOWN,
                                          "stroke_uncertainty": SC.uncertainty(
                                              "POSSIBLE_PUSH_RUSH", ["drive", "net_shot"],
                                              "fast flat push from mid-court")}, e["_revision"])
        e = s.submit(w.ctx, e["event_id"], e["_revision"], confirm_hitter=True,
                     confirm_stroke=True)
        v = adj.review(w.ctx, e["event_id"], e["_revision"], "APPROVE", "agreed: push/rush")
        assert (v["status"], v["stroke_status"], v["stroke_label"]) == (SC.VERIFIED, SC.UNKNOWN,
                                                                        None)
        out = EX.export(w.store, TAX, w.gate, w.export_root, actor="adj1")
        back = EX.load(out["dir"], TAX)
        assert back["problems"] == []
        rec = back["records"][0]
        assert rec["stroke_label"] is None and rec["stroke_uncertainty"]["reason"] == \
            "POSSIBLE_PUSH_RUSH" and not rec["training_eligible"]
        assert "TAXONOMY_REVIEW_PENDING:POSSIBLE_PUSH_RUSH" in rec["training_ineligible_reasons"]
        sm = SM.review_summary(w.store, TAX)
        assert sm["stroke_labels"] == {lab: 0 for lab in SEVEN}     # counted as no class at all
        assert sm["taxonomy_review"]["by_reason"]["POSSIBLE_PUSH_RUSH"] == 1
        assert sm["taxonomy_review"]["possible_push_rush_resembles"] == {"drive": 1,
                                                                         "net_shot": 1}


def test_24_hitter_and_stroke_uncertainty_stay_separate():
    with world() as w:
        s = w.svc("ann1")
        e = s.create_manual(w.ctx, 25)
        # a guessed slot is never stored as the hitter
        refused(lambda: s.edit(w.ctx, e["event_id"], {
            "hitter": "A", "hitter_uncertainty": SC.uncertainty("PLAYERS_OVERLAP", ["A", "B"])},
            e["_revision"]), "HITTER_SLOT_WITH_UNCERTAINTY")
        e = s.edit(w.ctx, e["event_id"], {
            "hitter": "UNKNOWN", "stroke_status": SC.LABELLED, "stroke_label": "smash",
            "hitter_uncertainty": SC.uncertainty("PLAYERS_OVERLAP", ["A", "B"], "partners crossed")},
            e["_revision"])
        assert e["stroke_uncertainty"] is None and e["hitter_uncertainty"]["candidates"] == ["A",
                                                                                            "B"]
        # editing one side leaves the other side's state as it was
        e2 = s.edit(w.ctx, e["event_id"], {"stroke_label": "drop"}, e["_revision"])
        assert (e2["hitter"], e2["hitter_uncertainty"]) == ("UNKNOWN", e["hitter_uncertainty"])
        e3 = s.edit(w.ctx, e2["event_id"], {"hitter": "C", "hitter_uncertainty": None},
                    e2["_revision"])
        assert (e3["stroke_status"], e3["stroke_label"], e3["stroke_uncertainty"]) == (
            SC.LABELLED, "drop", None)
        # candidates are checked: slots for the hitter, draft labels for the stroke
        for change, code in (
                ({"hitter": "UNKNOWN", "hitter_uncertainty": SC.uncertainty("OTHER", ["E"], "x")},
                 "HITTER_UNCERTAINTY_CANDIDATE_NOT_ALLOWED"),
                ({"stroke_status": SC.UNKNOWN, "stroke_uncertainty": SC.uncertainty(
                    "BETWEEN_CANDIDATES", ["drive", "push"])},
                 "STROKE_UNCERTAINTY_CANDIDATE_NOT_ALLOWED"),
                ({"stroke_status": SC.UNKNOWN, "stroke_uncertainty": SC.uncertainty(
                    "BETWEEN_CANDIDATES", ["drive"])}, "STROKE_UNCERTAINTY_NEEDS_TWO_CANDIDATES"),
                ({"stroke_status": SC.UNKNOWN, "stroke_uncertainty": SC.uncertainty(
                    "NOT_A_CANDIDATE_LABEL")}, "STROKE_UNCERTAINTY_NOTE_REQUIRED"),
                ({"stroke_status": SC.UNKNOWN, "stroke_uncertainty": {"reason": "GUESS"}},
                 "STROKE_UNCERTAINTY_REASON"),
                ({"stroke_uncertainty": SC.uncertainty("BETWEEN_CANDIDATES", ["drive", "drop"])},
                 "LABELLED_STROKE_WITH_UNCERTAINTY")):
            refused(lambda: s.edit(w.ctx, e3["event_id"], change, e3["_revision"]), code)
        # DEFINITION_UNCLEAR may accompany a chosen draft label, and sends it to taxonomy review
        e4 = s.edit(w.ctx, e3["event_id"], {"stroke_uncertainty": SC.uncertainty(
            "DEFINITION_UNCLEAR", [], "drop or net shot, from the service line?")}, e3["_revision"])
        assert e4["stroke_label"] == "drop" and e4["hitter"] == "C"
        assert "TAXONOMY_REVIEW_PENDING:DEFINITION_UNCLEAR" in EX.eligibility(
            e4, TAX, {"verdict": R.PASS})
        # the record itself refuses a submitted UNKNOWN without its reason, on each side
        sub = {**e4, "status": SC.PENDING, "hitter_confirmed_by": "ann1",
               "stroke_confirmed_by": "ann1", "stroke_uncertainty": None}
        assert "HITTER_UNKNOWN_WITHOUT_REASON" in SC.validate_event({**sub, "hitter": "UNKNOWN"},
                                                                    TAX)
        assert "STROKE_UNKNOWN_WITHOUT_REASON" in SC.validate_event(
            {**sub, "stroke_status": SC.UNKNOWN, "stroke_label": None}, TAX)
        assert SC.validate_event(sub, TAX) == []


def test_25_uncertain_events_go_to_review_and_disagreements_are_summarised():
    with world() as w:
        s, adj = w.svc("ann1"), w.svc("adj1")
        e = s.create_manual(w.ctx, 30)
        e = s.edit(w.ctx, e["event_id"], {
            "hitter": "UNKNOWN", "hitter_uncertainty": SC.uncertainty("OCCLUDED_AT_CONTACT"),
            "stroke_status": SC.UNKNOWN,
            "stroke_uncertainty": SC.uncertainty("BETWEEN_CANDIDATES", ["drop", "net_shot"])},
            e["_revision"])
        e = s.submit(w.ctx, e["event_id"], e["_revision"], confirm_hitter=True,
                     confirm_stroke=True)
        assert (e["status"], e["stroke_label"]) == (SC.PENDING, None)     # no class forced
        # a reviewer's different reading is recorded only with RETURN / REJECT, and checked
        for decision, sugg, code in (
                ("APPROVE", {"stroke_status": SC.LABELLED, "stroke_label": "drop"},
                 "ONLY_WHEN_RETURNING_OR_REJECTING"),
                ("RETURN", {"stroke_status": SC.LABELLED, "stroke_label": "push"},
                 "SUGGESTED_LABEL_NOT_IN_TAXONOMY"),
                ("RETURN", {"stroke_label": "drop"}, "SUGGESTED_LABEL_NEEDS_STATUS_LABELLED"),
                ("RETURN", {"hitter": "E"}, "SUGGESTED_HITTER_INVALID"),
                ("RETURN", {"confidence": 0.9}, "SUGGESTION_FIELDS_NOT_ALLOWED")):
            refused(lambda: adj.review(w.ctx, e["event_id"], e["_revision"], decision, "x",
                                       suggestion=sugg), code)
        r = adj.review(w.ctx, e["event_id"], e["_revision"], "RETURN", "I read a drop by C",
                       suggestion={"hitter": "C", "stroke_status": SC.LABELLED,
                                   "stroke_label": "drop"})
        # the annotator's reading stays; nothing is resolved for them
        assert (r["status"], r["hitter"], r["stroke_status"], r["stroke_label"]) == (
            SC.NEEDS_REVIEW, "UNKNOWN", SC.UNKNOWN, None)
        f = labelled(w, frame=60, hitter="A", label="clear")
        adj.review(w.ctx, f["event_id"], f["_revision"], "APPROVE", "ok")
        s.create_manual(w.ctx, 80)                                         # left as a draft
        sm = SM.review_summary(w.store, TAX)
        assert sm["by_review_state"] == {"draft": 1, "needs_review": 1, "reviewed": 1}
        assert (sm["stroke_labels"]["clear"], sm["stroke_labels_reviewed"]["clear"]) == (1, 1)
        assert sum(sm["stroke_labels"].values()) == 1
        assert sm["stroke_not_labelled"] == {SC.UNKNOWN: 1, SC.UNRESOLVED: 1}
        assert sm["hitters"]["UNKNOWN"] == 1 and sm["hitter_uncertainty_reasons"] == {
            "OCCLUDED_AT_CONTACT": 1}
        assert sm["taxonomy_review"]["between_candidates"] == {"drop / net_shot": 1}
        dis = sm["disagreements"]
        assert len(dis) == 1 and dis[0]["hitter_differs"] and dis[0]["stroke_differs"]
        assert (dis[0]["annotated"], dis[0]["suggested"]) == (
            "hitter UNKNOWN / stroke UNKNOWN", "hitter C / stroke drop")
        assert sm["resolved_automatically"] == 0 and sm["evidence_status"] == SM.PRACTICE
    with tmpdir() as d:
        real = ST.Store(os.path.join(d, "r.sqlite"), ST.REAL)
        try:
            assert SM.review_summary(real, TAX)["evidence_status"] == SM.OBSERVED
        finally:
            real.close()


def test_26_ui_guidance_uncertainty_review_reading_and_summary():
    with tmpdir() as d:
        try:
            at = _app(d)
            at.run()
            at.radio(key="mode").set_value(DEMO_LABEL).run()
            at.text_input(key="actor").input("ann1").run()
            at.button(key="check_rights").click().run()
            assert not at.exception, [x.value for x in at.exception]
            panel = [x for x in at.expander if "Draft labelling guidance" in x.label]
            assert panel and "NOT approved" in panel[0].label
            text = " ".join(m.value for m in panel[0].markdown)
            assert all("**%s**" % lab in text for lab in SEVEN) and "POSSIBLE_PUSH_RUSH" in text

            def event():
                s = ST.Store(os.path.join(d, "demo", "store.sqlite"), ST.SYNTHETIC)
                try:
                    return s.events()[0]
                finally:
                    s.close()

            at.button(key="create").click().run()
            e = event()
            k = "ed_%s_%d_" % (e["event_id"], e["_revision"])
            # evidence typed without a reason is refused, never silently dropped
            at.text_input(key=k + "s_note").input("looks like a push")
            at.button(key=k + "save").click().run()
            assert any("Nothing was saved" in x.value for x in at.error)
            assert event()["_revision"] == e["_revision"]
            at.radio(key=k + "hitter").set_value("UNKNOWN")
            at.selectbox(key=k + "h_reason").set_value("PLAYERS_OVERLAP")
            at.multiselect(key=k + "h_cands").select("A").select("B")
            at.radio(key=k + "sstat").set_value(SC.UNKNOWN)
            at.selectbox(key=k + "s_reason").set_value("POSSIBLE_PUSH_RUSH")
            at.multiselect(key=k + "s_cands").select("drive")
            at.checkbox(key=k + "conf_h").check()
            at.checkbox(key=k + "conf_s").check()
            at.button(key=k + "save_submit").click().run()
            assert not at.exception, [x.value for x in at.exception]
            e = event()
            assert (e["status"], e["hitter"], e["stroke_status"], e["stroke_label"]) == (
                SC.PENDING, "UNKNOWN", SC.UNKNOWN, None)
            assert e["hitter_uncertainty"]["candidates"] == ["A", "B"]
            assert (e["stroke_uncertainty"]["reason"], e["stroke_uncertainty"]["note"]) == (
                "POSSIBLE_PUSH_RUSH", "looks like a push")
            assert e["guidance_version"] == GD.load(TAX)["ref"]
            # the reviewer returns it with a different reading, which is kept as a disagreement
            at.text_input(key="actor").input("adj1").run()
            at.radio(key="review_decision").set_value("RETURN")
            at.text_area(key="review_notes").input("this is a drive to me")
            at.selectbox(key="review_sugg_stroke").set_value("drive")
            at.button(key="review_go").click().run()
            assert not at.exception, [x.value for x in at.exception]
            e = event()
            assert (e["status"], e["stroke_status"], e["stroke_label"]) == (
                SC.NEEDS_REVIEW, SC.UNKNOWN, None)
            assert any("not evidence" in x.value for x in at.warning)
            md = " ".join(m.value for m in at.markdown)
            assert "Taxonomy review**: 1 flagged" in md
            assert "nothing is resolved automatically): 1" in md      # the reading was kept
        finally:
            os.environ.pop(S.CONFIG_ENV, None)
            os.environ.pop(D.DEMO_DIR_ENV, None)
            import streamlit as st
            st.cache_resource.clear()


# ==================================================================== blind two-pass protocol
L_, U_ = SC.LABELLED, SC.UNKNOWN


def _blind(w, actor):
    return BL.BlindReviewService(w.store, TAX, w.gate, actor)


def _unlabelled(w, frames=(10, 40, 70)):
    s = w.svc("ann1")
    return [s.create_manual(w.ctx, f)["event_id"] for f in frames]


def _both(w, sid, item, ra, rb):
    _blind(w, "ann1").save_pass(w.ctx, sid, item, ra, submit=True, confirm=True)
    _blind(w, "ann2").save_pass(w.ctx, sid, item, rb, submit=True, confirm=True)


def _blind_state(w, sid, item):
    return (w.store.get_record(BL.PASS, BL.pass_key(sid, item, 1)),
            w.store.get_record(BL.PASS, BL.pass_key(sid, item, 2)),
            w.store.get_record(BL.ADJUDICATION, BL.adjudication_key(sid, item)))


def test_27_blind_roles_identity_and_one_shared_sample():
    with world() as w:
        ids = _unlabelled(w)
        # the pass comes from the permission ledger and the video's assignment, never a choice
        assert (_blind(w, "ann1").pass_of(w.ctx), _blind(w, "ann2").pass_of(w.ctx)) == (1, 2)
        for actor, code in (("", "NO_IDENTITY_GIVEN"), ("ann3", "NOT_AN_ASSIGNED_ANNOTATOR"),
                            ("adj1", "NOT_AN_ASSIGNED_ANNOTATOR"),
                            ("someone", "NOT_AN_ASSIGNED_ANNOTATOR")):
            refused(lambda: _blind(w, actor).pass_of(w.ctx), code)
        # only the assigned adjudicator (the coordinator) fixes a sample
        for actor in ("ann1", "ann2", "", "someone"):
            refused(lambda: _blind(w, actor).create_sample(w.ctx, ids),
                    "NOT_PERMITTED_TO_COORDINATE_OR_ADJUDICATE")
        # an event that already carries a reading cannot enter a sample (no label travels in)
        lab = labelled(w, frame=88)
        refused(lambda: _blind(w, "adj1").create_sample(w.ctx, ids + [lab["event_id"]]),
                "EVENT_ALREADY_CARRIES_A_READING")
        smp = _blind(w, "adj1").create_sample(w.ctx, ids)
        assert [it["contact_frame"] for it in smp["items"]] == [10, 40, 70]
        assert all(set(it) == {"item_id", "event_id", "contact_frame", "contact_interval"}
                   for it in smp["items"])                      # frames only, no reading
        refused(lambda: _blind(w, "adj1").create_sample(w.ctx, ids[:1]),
                "EVENT_ALREADY_IN_A_BLIND_SAMPLE")
        # both passes label the same items
        v1 = _blind(w, "ann1").my_pass(w.ctx, smp["sample_id"])
        v2 = _blind(w, "ann2").my_pass(w.ctx, smp["sample_id"])
        assert [i["item_id"] for i in v1["items"]] == [i["item_id"] for i in v2["items"]]
        # while sampled, an event's contact and reading cannot be set in the single-pass workflow
        e = w.store.get(ids[0])
        for change in ({"hitter": "A"}, {"stroke_status": U_}, {"contact_frame": 11}):
            refused(lambda: w.svc("ann1").edit(w.ctx, ids[0], change, e["_revision"]),
                    "EVENT_IN_A_BLIND_SAMPLE")
        refused(lambda: _blind(w, "someone").samples(w.ctx), "NOT_AN_ASSIGNED_ANNOTATOR")
    with world(rights_decision=None) as w:                       # a refused video blocks all
        refused(lambda: _blind(w, "ann1").pass_of(w.ctx), "VIDEO_NOT_CLEARED_FOR_ANNOTATION")
        refused(lambda: _blind(w, "adj1").create_sample(w.ctx, ["x"]),
                "VIDEO_NOT_CLEARED_FOR_ANNOTATION")


def test_28_pass_b_never_sees_pass_a_and_a_submitted_pass_is_final():
    secret = "PASS-A-PRIVATE-NOTE"
    with world() as w:
        sid = _blind(w, "adj1").create_sample(w.ctx, _unlabelled(w))["sample_id"]
        a, b, adj = _blind(w, "ann1"), _blind(w, "ann2"), _blind(w, "adj1")
        ra = a.save_pass(w.ctx, sid, "it001", {"hitter": "C", "stroke_status": L_,
                                               "stroke_label": "smash", "note": secret},
                         submit=True, confirm=True)
        # everything pass B can reach holds nothing of pass A
        view = b.my_pass(w.ctx, sid)
        assert all(it["own_record"] is None for it in view["items"])
        assert secret not in json.dumps(view) and "smash" not in json.dumps(view)
        refused(lambda: b.compare(w.ctx, sid), "NOT_PERMITTED_TO_COORDINATE_OR_ADJUDICATE")
        refused(lambda: b.summary(w.ctx), "NOT_PERMITTED_TO_COORDINATE_OR_ADJUDICATE")
        refused(lambda: a.summary(w.ctx), "NOT_PERMITTED_TO_COORDINATE_OR_ADJUDICATE")
        assert secret not in json.dumps(BL.redact_history(w.store.history()), default=str)
        # the adjudicator, too, sees no reading until both passes are submitted
        row = adj.compare(w.ctx, sid)["items"][0]
        assert row["passes_submitted"] == [1] and "pass_1" not in row
        # a submitted pass is final for everyone; only assigned pass annotators write passes
        good = {"hitter": "A", "stroke_status": L_, "stroke_label": "lift"}
        refused(lambda: a.save_pass(w.ctx, sid, "it001", good, expected_revision=ra["_revision"]),
                "PASS_ALREADY_SUBMITTED")
        refused(lambda: adj.save_pass(w.ctx, sid, "it001", good), "NOT_AN_ASSIGNED_ANNOTATOR")
        rb = b.save_pass(w.ctx, sid, "it001", {"hitter": "D", "stroke_status": L_,
                                               "stroke_label": "drop"})
        assert (rb["pass"], rb["status"], rb["annotator_id"]) == (2, BL.DRAFT, "ann2")
        refused(lambda: b.save_pass(w.ctx, sid, "it001", good), "RECORD_CHANGED_SINCE")
        b.save_pass(w.ctx, sid, "it001", {"hitter": "D", "stroke_status": L_,
                                          "stroke_label": "drop"},
                    expected_revision=rb["_revision"], submit=True, confirm=True)
        assert _blind_state(w, sid, "it001")[0]["reading"]["note"] == secret       # A untouched
        h1 = w.store.history(BL.pass_key(sid, "it001", 1))
        h2 = w.store.history(BL.pass_key(sid, "it001", 2))
        assert [x["action"] for x in h1] == ["BLIND_PASS_SUBMIT"]
        assert [x["action"] for x in h2] == ["BLIND_PASS_SAVE", "BLIND_PASS_SUBMIT"]
        assert {x["actor"] for x in h1} == {"ann1"} and {x["actor"] for x in h2} == {"ann2"}
        # submission rules: confirmation, reasons, no status words, no push/rush mapping
        for reading, kw, code in (
                ({"hitter": "UNKNOWN", "stroke_status": L_, "stroke_label": "lift"},
                 {"submit": True, "confirm": True}, "HITTER_UNKNOWN_WITHOUT_REASON"),
                ({"hitter": "B", "stroke_status": U_}, {"submit": True, "confirm": True},
                 "STROKE_UNKNOWN_WITHOUT_REASON"),
                (good, {"submit": True, "confirm": False}, "HUMAN_CONFIRMATION_REQUIRED"),
                ({"stroke_status": L_, "stroke_label": "push"}, {}, "LABEL_NOT_IN_TAXONOMY"),
                ({"stroke_status": L_, "stroke_label": "unresolved"}, {}, "NOT_A_STROKE_CLASS"),
                ({"stroke_status": L_, "stroke_label": "out_of_scope"}, {},
                 "NOT_A_STROKE_CLASS"),
                ({"stroke_status": L_, "stroke_label": "drive",
                  "stroke_uncertainty": SC.uncertainty("POSSIBLE_PUSH_RUSH")}, {},
                 "LABELLED_STROKE_WITH_UNCERTAINTY"),
                ({"hitter": "A", "hitter_uncertainty": SC.uncertainty("PLAYERS_OVERLAP",
                                                                      ["A", "B"])}, {},
                 "HITTER_SLOT_WITH_UNCERTAINTY"),
                ({"confidence": 0.9}, {}, "READING_MALFORMED")):
            refused(lambda: b.save_pass(w.ctx, sid, "it002", reading, **kw), code)
        refused(lambda: b.save_pass(w.ctx, sid, "it999", good), "NO_SUCH_ITEM")


def test_29_adjudication_keeps_both_passes_and_resolves_nothing_by_itself():
    with world() as w:
        sid = _blind(w, "adj1").create_sample(w.ctx, _unlabelled(w, (10, 40, 70, 90)))[
            "sample_id"]
        adj = _blind(w, "adj1")
        smash = {"hitter": "C", "stroke_status": L_, "stroke_label": "smash"}
        unclear = {"hitter": "A", "stroke_status": L_, "stroke_label": "drop",
                   "stroke_uncertainty": SC.uncertainty("DEFINITION_UNCLEAR")}
        _both(w, sid, "it001", smash, smash)
        _both(w, sid, "it002", {"hitter": "A", "stroke_status": L_, "stroke_label": "drop"},
              {"hitter": "A", "stroke_status": L_, "stroke_label": "net_shot"})
        _both(w, sid, "it003", {"hitter": "B", "stroke_status": U_, "stroke_uncertainty":
                                SC.uncertainty("POSSIBLE_PUSH_RUSH", ["drive"])},
              {"hitter": "D", "stroke_status": L_, "stroke_label": "drive"})
        _both(w, sid, "it004", unclear, unclear)
        for actor, args, code in (
                ("ann1", ("it001", "CONFIRMED_AGREEMENT", "x"), "NOT_PERMITTED"),
                ("adj1", ("it001", "CONFIRMED_AGREEMENT", " "), "A_RATIONALE_IS_REQUIRED"),
                ("adj1", ("it002", "CONFIRMED_AGREEMENT", "x"), "THE_PASSES_DISAGREE"),
                ("adj1", ("it002", "RESOLVED", "x"), "RESOLVED_NEEDS_THE_ADJUDICATED_READING"),
                ("adj1", ("it002", "MAJORITY", "x"), "OUTCOME_MUST_BE_ONE_OF")):
            refused(lambda: _blind(w, actor).adjudicate(w.ctx, sid, *args), code)
        refused(lambda: adj.adjudicate(w.ctx, sid, "it002", "UNRESOLVED_DISAGREEMENT", "x",
                                       final_reading=smash), "NO_READING_IS_RECORDED_WITH")
        refused(lambda: adj.adjudicate(w.ctx, sid, "it003", "RESOLVED", "x", final_reading={
            "hitter": "B", "stroke_status": L_, "stroke_label": "drive",
            "stroke_uncertainty": SC.uncertainty("POSSIBLE_PUSH_RUSH")}),
                "LABELLED_STROKE_WITH_UNCERTAINTY")
        j1 = adj.adjudicate(w.ctx, sid, "it001", "CONFIRMED_AGREEMENT", "a clear smash")
        j2 = adj.adjudicate(w.ctx, sid, "it002", "RESOLVED", "falls short of the service line",
                            final_reading={"hitter": "A", "stroke_status": L_,
                                           "stroke_label": "drop"})
        j3 = adj.adjudicate(w.ctx, sid, "it003", "UNRESOLVED_DISAGREEMENT",
                            "push/rush pending the owner's review")
        j4 = adj.adjudicate(w.ctx, sid, "it004", "CONFIRMED_AGREEMENT", "both chose drop")
        assert j1["final_reading"]["stroke_label"] == "smash" and j3["final_reading"] is None
        # both original readings and the rationale are kept; the passes are untouched
        for j, item in ((j2, "it002"), (j3, "it003")):
            p1, p2, _ = _blind_state(w, sid, item)
            assert (j["pass_1"]["reading"], j["pass_2"]["reading"]) == (p1["reading"],
                                                                        p2["reading"])
            assert (p1["status"], p2["status"]) == (BL.SUBMITTED, BL.SUBMITTED)
        assert (j2["pass_1"]["reading"]["stroke_label"], j2["pass_2"]["reading"]["stroke_label"],
                j2["rationale"]) == ("drop", "net_shot", "falls short of the service line")
        assert _blind_state(w, sid, "it003")[0]["reading"]["stroke_status"] == U_   # no mapping
        # a second look keeps the first in the history
        j2b = adj.adjudicate(w.ctx, sid, "it002", "REFERRED_TO_TAXONOMY_REVIEW",
                             "drop / net_shot boundary", expected_revision=j2["_revision"])
        h = w.store.history(BL.adjudication_key(sid, "it002"))
        assert [x["action"] for x in h] == ["BLIND_ADJUDICATE", "BLIND_RE_ADJUDICATE"]
        assert j2b["re_review_of_revision"] == 1 and h[1]["detail"]["changed"]["outcome"] == [
            "RESOLVED", "REFERRED_TO_TAXONOMY_REVIEW"]
        refused(lambda: adj.adjudicate(w.ctx, sid, "it002", "UNRESOLVED_DISAGREEMENT", "y",
                                       expected_revision=1), "RECORD_CHANGED_SINCE")
        # evaluation: nothing is finalized; uncertain items are excluded, never negatives
        base = ["SYNTHETIC_PRACTICE_NEVER_EVALUATION_DATA", "TAXONOMY_NOT_APPROVED",
                "FOOTAGE_NOT_CLEARED_FOR_EVALUATION"]
        assert BL.evaluation_exclusions(*_blind_state(w, sid, "it001"), TAX, True, False) == base
        assert "UNRESOLVED_DISAGREEMENT" in BL.evaluation_exclusions(*_blind_state(w, sid, "it003"),
                                                                      TAX, True, False)
        assert "DEFINITION_UNCLEAR_PENDING_RE_REVIEW" in BL.evaluation_exclusions(
            *_blind_state(w, sid, "it004"), TAX, True, False)
        # the gate can open (approved taxonomy, cleared footage, real data) ...
        appr = {**TAX, "status": "APPROVED"}
        assert BL.evaluation_exclusions(*_blind_state(w, sid, "it001"), appr, False, True) == []
        # ... but a definition-unclear item stays out until re-reviewed under that taxonomy
        p1, p2, j4r = _blind_state(w, sid, "it004")
        assert "DEFINITION_UNCLEAR_PENDING_RE_REVIEW" in BL.evaluation_exclusions(
            p1, p2, j4r, appr, False, True)
        re_review = {**j4r, "taxonomy": {**j4r["taxonomy"], "status": "APPROVED"},
                     "final_reading": {**j4r["final_reading"], "stroke_uncertainty": None}}
        assert BL.evaluation_exclusions(p1, p2, re_review, appr, False, True) == []
        # the single-pass export is unaffected: nothing training-eligible
        out = EX.export(w.store, TAX, w.gate, w.export_root, actor="adj1")
        assert not any(r["training_eligible"] for r in EX.load(out["dir"], TAX)["records"])


def test_30_agreement_summary_denominators_not_measured_and_practice_scope():
    nm = {"numerator": None, "denominator": 0, "value": BL.NOT_MEASURED}
    with tmpdir() as d:
        real = ST.Store(os.path.join(d, "r.sqlite"), ST.REAL)
        try:
            sm = BL.blind_summary(real, TAX)
        finally:
            real.close()
    assert (sm["scope"], sm["events_assigned_to_both_passes"],
            sm["excluded_from_evaluation"]) == (BL.REAL_SCOPE, BL.NOT_MEASURED, BL.NOT_MEASURED)
    for m in (sm["events_with_both_passes_submitted"], sm["stroke_label_agreement"]["matching"],
              sm["hitter_identity_agreement"]["matching"], sm["finalized_evaluation_labels"],
              sm["definition_unclear"], *sm["per_class_stroke_agreement"].values()):
        assert m == nm, m                                     # empty: NOT MEASURED, never 0
    assert "not correctness" in sm["agreement_note"] and sm["accuracy"].startswith(
        "NOT REPORTED")
    with world() as w:
        sid = _blind(w, "adj1").create_sample(w.ctx, _unlabelled(w))["sample_id"]
        smash = {"hitter": "C", "stroke_status": L_, "stroke_label": "smash"}
        _both(w, sid, "it001", smash, smash)
        _both(w, sid, "it002", {"hitter": "A", "stroke_status": L_, "stroke_label": "drop"},
              {"hitter": "A", "stroke_status": L_, "stroke_label": "net_shot"})
        _blind(w, "ann1").save_pass(w.ctx, sid, "it003", smash, submit=True, confirm=True)
        _blind(w, "ann2").save_pass(w.ctx, sid, "it003", {"hitter": "D"})       # a draft
        sm = _blind(w, "adj1").summary(w.ctx)
        assert sm["scope"] == BL.PRACTICE_SCOPE and sm["events_assigned_to_both_passes"] == 3
        assert sm["events_with_both_passes_submitted"] == {"numerator": 2, "denominator": 3,
                                                           "value": round(2 / 3, 4)}
        # hitter and stroke are reported apart: hitters agree twice, strokes once
        assert sm["stroke_label_agreement"]["matching"] == {"numerator": 1, "denominator": 2,
                                                            "value": 0.5}
        assert sm["hitter_identity_agreement"]["matching"] == {"numerator": 2, "denominator": 2,
                                                               "value": 1.0}
        pc = sm["per_class_stroke_agreement"]
        assert (pc["smash"]["numerator"], pc["smash"]["denominator"]) == (1, 1)
        assert pc["drop"] == {"numerator": 0, "denominator": 1, "value": 0.0}
        assert pc["clear"] == nm                              # nobody chose it: not measured
        assert sm["unresolved_drafts"]["pass_2"]["numerator"] == 1
        assert (sm["awaiting_adjudication"]["disagreeing"]["numerator"],
                sm["awaiting_adjudication"]["all"]["numerator"]) == (1, 2)
        ex = sm["excluded_from_evaluation"]
        assert ex["denominator"] == 3 and ex["by_reason"][
            "SYNTHETIC_PRACTICE_NEVER_EVALUATION_DATA"] == 3
        assert sm["finalized_evaluation_labels"]["numerator"] == 0
        assert sm["resolved_automatically"] == 0


def _reassign(w, annotators, adjudicator, grants=()):
    from src.stroke_temporal import governance as GV
    gov = GV.Governance(w.w["paths"]["reviewers"], w.w["paths"]["ledger"])
    for rid, perm in grants:
        gov.grant(rid, getattr(GV, perm), authorised_by=GV.OWNER, reference=D.REF,
                  effective_from=D.ISO)
    with open(w.w["owner_candidates_path"], encoding="utf-8") as fh:
        doc = json.load(fh)
    doc["candidates"][0]["reviewers"] = {"annotators": list(annotators),
                                         "adjudicator": adjudicator}
    with open(w.w["owner_candidates_path"], "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def test_32_blind_edge_cases_shared_slots_double_permission_and_reassignment():
    with world() as w:
        ids = _unlabelled(w)
        sid = _blind(w, "adj1").create_sample(w.ctx, ids)["sample_id"]
        smash = {"hitter": "C", "stroke_status": L_, "stroke_label": "smash"}
        # a sampled event cannot be submitted in the single-pass workflow either
        e = w.store.get(ids[1])
        refused(lambda: w.svc("ann1").submit(w.ctx, ids[1], e["_revision"], confirm_hitter=True,
                                             confirm_stroke=True), "EVENT_IN_A_BLIND_SAMPLE")
        # nothing is adjudicated before both passes are in
        _blind(w, "ann1").save_pass(w.ctx, sid, "it001", smash, submit=True, confirm=True)
        refused(lambda: _blind(w, "adj1").adjudicate(w.ctx, sid, "it001", "UNRESOLVED_DISAGREEMENT",
                                                     "x"), "BOTH_PASSES_MUST_BE_SUBMITTED_FIRST")
        # two assigned pass-1 annotators: the first to write holds the slot; the other sees no
        # content and cannot write it
        _reassign(w, ["ann1", "ann2", "ann3"], "adj1")
        assert _blind(w, "ann3").pass_of(w.ctx) == 1
        it = _blind(w, "ann3").my_pass(w.ctx, sid)["items"][0]
        assert it["own_record"] == {"status": "TAKEN_BY_ANOTHER_ANNOTATOR"}
        refused(lambda: _blind(w, "ann3").save_pass(w.ctx, sid, "it001", smash),
                "PASS_RECORD_BELONGS_TO_ANOTHER_ANNOTATOR")
        _blind(w, "ann2").save_pass(w.ctx, sid, "it001", smash, submit=True, confirm=True)
        # the store itself refuses a stale write to a blind record
        key = BL.pass_key(sid, "it001", 2)
        refused(lambda: w.store.update_record(BL.PASS, key, w.store.get_record(BL.PASS, key), 99,
                                              "ann2", "BLIND_PASS_SAVE", SC.now()),
                "RECORD_CHANGED_SINCE_IT_WAS_READ")
        # someone made adjudicator after annotating an item never adjudicates it
        _reassign(w, ["ann2", "ann3"], "ann1", grants=[("ann1", "ADJUDICATE")])
        assert w.gate.check(w.w["sha256"], w.w["video_path"])["verdict"] == R.PASS
        refused(lambda: _blind(w, "ann1").adjudicate(w.ctx, sid, "it001", "CONFIRMED_AGREEMENT",
                                                     "x"), "A_PASS_ANNOTATOR_CANNOT_ADJUDICATE")
    with world() as w:
        # a person holding both pass permissions cannot take part blind
        _reassign(w, ["ann1", "ann2"], "adj1", grants=[("ann1", "PASS_2")])
        refused(lambda: _blind(w, "ann1").pass_of(w.ctx), "HOLDS_BOTH_PASS_PERMISSIONS")


def _page_text(at) -> str:
    parts = []
    for kind in ("markdown", "caption", "info", "warning", "error", "success", "json", "code"):
        parts += [str(getattr(el, "value", "")) for el in at.get(kind)]
    parts += [str(el.value) for el in list(at.text_area) + list(at.text_input)]
    parts += [el.value.to_string() for el in at.dataframe]
    return " ".join(parts)


def test_31_ui_blind_two_pass_end_to_end():
    secret = "PASS-ONE-PRIVATE-NOTE"
    with tmpdir() as d:
        try:
            at = _app(d)
            at.run()
            at.radio(key="mode").set_value(DEMO_LABEL).run()
            at.text_input(key="actor").input("ann1").run()
            at.button(key="check_rights").click().run()
            at.button(key="create").click().run()
            at.button(key="fwd_n").click().run()
            at.button(key="create").click().run()

            def store():
                return ST.Store(os.path.join(d, "demo", "store.sqlite"), ST.SYNTHETIC)

            s = store()
            ids = [e["event_id"] for e in s.events()]
            s.close()
            at.text_input(key="actor").input("adj1").run()
            at.multiselect(key="bl_new_sample").set_value(ids).run()
            at.button(key="bl_create").click().run()
            assert not at.exception, [x.value for x in at.exception]
            s = store()
            sid = s.records(BL.SAMPLE)[0]["sample_id"]
            s.close()
            # pass 1 labels item 1 and submits
            at.text_input(key="actor").input("ann1").run()
            assert "You annotate pass 1" in _page_text(at)
            k = "bp_%s_it001_None_" % sid
            at.radio(key=k + "hitter").set_value("C")
            at.radio(key=k + "sstat").set_value(L_)
            at.selectbox(key=k + "label").set_value("smash")
            at.text_area(key=k + "note").input(secret)
            at.checkbox(key=k + "conf").check()
            at.button(key=k + "submit").click().run()
            assert not at.exception, [x.value for x in at.exception]
            s = store()
            assert s.get_record(BL.PASS, BL.pass_key(sid, "it001", 1))["status"] == BL.SUBMITTED
            s.close()
            # pass 2's whole page - every tab - holds nothing of pass 1
            at.text_input(key="actor").input("ann2").run()
            at.radio(key="hist_scope").set_value("Whole store (latest 50)").run()
            page = _page_text(at)
            assert "You annotate pass 2" in page and secret not in page
            assert BL.REDACTED in page                       # the History tab is redacted
            # the adjudicator waits for both passes
            at.text_input(key="actor").input("adj1").run()
            assert any("Waiting for pass 2" in x.value for x in at.info)
            assert secret not in _page_text(at)
            # pass 2 submits; now the adjudicator sees both and a practice-only summary
            at.text_input(key="actor").input("ann2").run()
            at.radio(key=k + "hitter").set_value("C")
            at.radio(key=k + "sstat").set_value(L_)
            at.selectbox(key=k + "label").set_value("drop")
            at.checkbox(key=k + "conf").check()
            at.button(key=k + "submit").click().run()
            at.text_input(key="actor").input("adj1").run()
            page = _page_text(at)
            assert secret in page and "stroke agrees: **False**" in page
            assert any("practice counts, not evidence" in x.value for x in at.warning)
            ka = "adj_%s_it001_None_" % sid
            at.radio(key=ka + "outcome").set_value("UNRESOLVED_DISAGREEMENT")
            at.text_area(key=ka + "rationale").input("smash or drop: deceptive swing")
            at.button(key=ka + "go").click().run()
            assert not at.exception, [x.value for x in at.exception]
            s = store()
            try:
                j = s.get_record(BL.ADJUDICATION, BL.adjudication_key(sid, "it001"))
                p1 = s.get_record(BL.PASS, BL.pass_key(sid, "it001", 1))
            finally:
                s.close()
            assert (j["outcome"], j["final_reading"], p1["reading"]["stroke_label"]) == (
                "UNRESOLVED_DISAGREEMENT", None, "smash")
        finally:
            os.environ.pop(S.CONFIG_ENV, None)
            os.environ.pop(D.DEMO_DIR_ENV, None)
            import streamlit as st
            st.cache_resource.clear()


# ==================================================================== video preparation
def test_33_navigation_timestamps_frames_timeline_and_the_unvalidated_heuristic():
    import types
    assert [NV.fmt_time(s) for s in (None, 0, 1 / 30, 61.5, 600.0004)] == [
        "-", "0:00.000", "0:00.033", "1:01.500", "10:00.000"]
    # frames around a moment: clamped to the video, and the moment itself is always among them
    assert NV.neighbours(47, 96, 6, 2) == [41, 43, 45, 47, 49, 51, 53]
    assert NV.neighbours(1, 96, 3, 1) == [0, 1, 2, 3, 4]
    assert NV.neighbours(94, 96, 6, 2) == [88, 90, 92, 94, 95]
    assert NV.neighbours(5, 96, 2, 3) == [3, 5, 6]
    assert NV.play_frames(90, 96, 15) == list(range(90, 96))
    assert NV.play_frames(-3, 96, 2) == [0, 1] and NV.play_frames(10, 96, 0) == []
    rows = [{"frame": f} for f in (74, 20, 47)]
    assert [NV.step_candidate(rows, 20, 1), NV.step_candidate(rows, 20, -1),
            NV.step_candidate(rows, 50, -1), NV.step_candidate(rows, 74, 1)] == [47, None, 47, None]
    # the timeline: candidates on the top half, events on the bottom half, this frame across
    img = NV.timeline_image(96, 47, [20], [74], width=96, height=10)

    def px(y, x):
        return tuple(int(v) for v in img[y, x])

    assert img.shape == (10, 96, 3)
    assert px(0, 20) == NV.COL_CAND and px(9, 20) == NV.COL_BG
    assert px(9, 74) == NV.COL_EVENT and px(0, 74) == NV.COL_BG
    assert px(0, 47) == px(9, 47) == NV.COL_NOW and px(5, 60) == NV.COL_BG

    # the heuristic: deterministic, labelled, and carrying nothing but a frame and its source
    with world() as w:
        h = NV.shuttle_turn_candidates(w.analysis)
        assert [c["frame"] for c in h] == [13, 26, 40, 53, 67, 80, 94]
        assert h == NV.shuttle_turn_candidates(w.analysis)
        assert all(set(c) == set(NV.CANDIDATE_FIELDS) and c["source"] == NV.HEURISTIC for c in h)
        # the demo's shuttle path is drawn, not hit: none of the proposals is one of its three
        # synthetic contacts - the reason the heuristic is labelled UNVALIDATED
        assert not {c["frame"] for c in h} & set(D.CONTACTS)

    def track(points):
        return types.SimpleNamespace(by_frame={
            f: {"shuttle": {"bbox": [x - 1, y - 1, x + 1, y + 1]}} for f, (x, y) in points.items()})

    jitter = track({f: (100 + 0.5 * (f % 2), 50) for f in range(20)})
    assert NV.shuttle_turn_candidates(jitter) == []                 # slower than the floor
    assert [c["frame"] for c in NV.shuttle_turn_candidates(jitter, min_speed_px=0.1)] == [1, 9, 17]
    holes = track({0: (0, 0), 1: (10, 0), 5: (0, 0)})               # spans a 4-frame gap
    assert NV.shuttle_turn_candidates(holes) == []
    assert [c["frame"] for c in NV.shuttle_turn_candidates(holes, max_hole=4)] == [1]
    assert NV.shuttle_turn_candidates(types.SimpleNamespace(
        by_frame={f: {"shuttle": None} for f in range(10)})) == []

    # statuses: an event made from the candidate, an event near it, or neither. A rejected
    # event hides nothing; the rows carry the candidate's fields only - no hitter, no stroke
    with world() as w:
        s = w.svc("ann1")
        c20, c47, c74 = w.analysis.candidates
        s.import_ai_candidates(w.ctx, [c20])
        s.create_manual(w.ctx, 49)
        gone = s.create_manual(w.ctx, 76)
        s.reject_candidate(w.ctx, gone["event_id"], gone["_revision"], "no contact here")
        rows = NV.candidate_rows(w.analysis.candidates, w.store.events(w.w["sha256"]),
                                 w.ctx.time_of, 5)
        assert [(r["frame"], r["status"]) for r in rows] == [
            (20, NV.IMPORTED), (47, NV.NEAR_EVENT), (74, NV.UNCONFIRMED)]
        assert all(set(r) == set(NV.CANDIDATE_FIELDS) | {"time_s", "status", "event_id",
                                                         "event_status"} for r in rows)
        assert rows[0]["time_s"] == w.ctx.time_of(20) and rows[2]["event_id"] is None


def test_34_a_candidate_creates_nothing_and_its_event_names_no_hitter_or_stroke():
    with world() as w:
        before = (len(w.store.events()), len(w.store.history()))
        h = NV.shuttle_turn_candidates(w.analysis)
        NV.candidate_rows(w.analysis.candidates + h, w.store.events(w.w["sha256"]),
                          w.ctx.time_of, 5)
        assert before[0] == 0 and (len(w.store.events()), len(w.store.history())) == before
        # only an assigned annotator's action creates an event (ann3 holds PASS_1, unassigned)
        refused(lambda: w.svc("ann3").import_ai_candidates(w.ctx, h[:1]),
                "NOT_PERMITTED_TO_ANNOTATE")
        s = w.svc("ann1")
        r = s.import_ai_candidates(w.ctx, [h[1]], ai_shown=True, analysis_ref="demo.jsonl")
        assert len(r["created"]) == 1 and r["skipped"] == []
        e = w.store.get(r["created"][0])
        assert (e["status"], e["hitter"], e["stroke_status"], e["stroke_label"],
                e["hitter_track_id_at_contact"], e["hitter_uncertainty"],
                e["stroke_uncertainty"]) == (SC.DRAFT, SC.HITTER_UNRESOLVED, SC.UNRESOLVED,
                                             None, None, None, None)
        assert (e["contact_frame"], e["origin"]) == (h[1]["frame"], SC.AI_PROPOSED)
        ref = e["source_refs"][0]
        assert (ref["source"], ref["source_ref"], ref["verified"]) == (
            NV.HEURISTIC, h[1]["source_ref"], False)
        assert [x["action"] for x in w.store.history(e["event_id"])] == [
            "CREATE_FROM_AI_CANDIDATE"]
        assert s.import_ai_candidates(w.ctx, [h[1]])["skipped"] == [
            (h[1]["source_ref"], "ALREADY_IMPORTED")]
        # it cannot be submitted until a person chooses: a hitter and a stroke, or UNKNOWN with
        # a reason for each
        eid = e["event_id"]

        def submit(e, **kw):
            return s.submit(w.ctx, eid, e["_revision"], **{"confirm_hitter": True,
                                                            "confirm_stroke": True, **kw})

        refused(lambda: submit(e), "HITTER_UNRESOLVED")
        e = s.edit(w.ctx, eid, {"hitter": "B"}, e["_revision"])
        refused(lambda: submit(e), "STROKE_UNRESOLVED")
        e = s.edit(w.ctx, eid, {"hitter": "UNKNOWN", "stroke_status": SC.UNKNOWN},
                   e["_revision"])
        refused(lambda: submit(e), "HITTER_UNKNOWN_NEEDS_A_REASON")
        e = s.edit(w.ctx, eid, {"hitter_uncertainty": SC.uncertainty("PLAYERS_OVERLAP")},
                   e["_revision"])
        refused(lambda: submit(e), "STROKE_UNKNOWN_NEEDS_A_REASON")
        e = s.edit(w.ctx, eid, {"stroke_uncertainty": SC.uncertainty("POSSIBLE_PUSH_RUSH")},
                   e["_revision"])
        refused(lambda: submit(e, confirm_hitter=False), "HUMAN_CONFIRMATION_REQUIRED")
        e = submit(e)
        assert (e["status"], e["hitter"], e["stroke_status"], e["stroke_label"]) == (
            SC.PENDING, "UNKNOWN", SC.UNKNOWN, None)
        hist = w.store.history(eid)
        assert [x["action"] for x in hist][0] == "CREATE_FROM_AI_CANDIDATE"
        assert hist[-1]["action"] == "SUBMIT" and all(x["at"] for x in hist)
        assert [x["seq"] for x in hist] == sorted(x["seq"] for x in hist)


def test_35_ui_timeline_playback_and_candidate_inspection_leave_every_choice_to_the_person():
    with tmpdir() as d:
        try:
            at = _app(d)
            at.run()
            at.radio(key="mode").set_value(DEMO_LABEL).run()
            at.text_input(key="actor").input("ann1").run()
            at.button(key="check_rights").click().run()
            assert not at.exception, [x.value for x in at.exception]
            demo_store = os.path.join(d, "demo", "store.sqlite")

            def events():
                s = ST.Store(demo_store, ST.SYNTHETIC)
                try:
                    return s.events()
                finally:
                    s.close()

            def candidates():
                return next(x.value for x in at.dataframe if "source" in x.value.columns)

            # scrubbing, typing a frame, stepping and playing move one shared position
            at.slider(key="timeline").set_value(30).run()
            assert at.session_state["frame"] == 30 and at.number_input(key="frame").value == 30
            at.number_input(key="frame").set_value(10).run()
            assert at.slider(key="timeline").value == 10
            assert "time **0:00.333** of 0:03.167" in _page_text(at)
            at.selectbox(key="play_len").set_value(0.5).run()
            at.button(key="play").click().run()
            assert at.session_state["frame"] == 25 and not at.exception
            at.button(key="pause").click().run()             # nothing playing: stays put
            assert at.session_state["frame"] == 25
            at.session_state["play_pos"] = 40                # as left by an interrupted playback
            at.button(key="pause").click().run()
            assert at.session_state["frame"] == 40
            at.button(key="fwd_1").click().run()
            at.button(key="pause").click().run()             # the old position is gone
            assert at.session_state["frame"] == 41
            at.session_state["play_pos"] = 60                # a step during a playback goes
            at.button(key="fwd_1").click().run()             # on from the frame reached
            assert at.session_state["frame"] == 61
            at.number_input(key="frame").set_value(90).run()
            at.button(key="play").click().run()              # never past the last frame
            assert at.session_state["frame"] == 95 and at.button(key="play").disabled

            # the candidates: UNCONFIRMED, synthetic examples, no hitter and no stroke anywhere
            page = _page_text(at)
            assert "Candidate contact moments - UNCONFIRMED" in page
            assert "synthetic examples, not ground truth" in page
            cand = candidates()
            assert list(cand["frame"]) == list(D.CONTACTS)
            assert set(cand["status"]) == {NV.UNCONFIRMED}
            assert not {"hitter", "stroke", "player", "slot", "label"} & set(cand.columns)
            at.session_state["play_pos"] = 60                # interrupting a playback
            at.button(key="cand_next").click().run()
            assert (at.session_state["frame"], at.session_state["cand_sel"]) == (74, "synthetic|74")
            at.number_input(key="frame").set_value(0).run()
            at.button(key="cand_next").click().run()
            assert (at.session_state["frame"], at.session_state["cand_sel"]) == (20, "synthetic|20")
            at.button(key="cand_next").click().run()
            at.button(key="cand_prev").click().run()
            assert at.session_state["frame"] == 20
            at.selectbox(key="cand_sel").set_value("synthetic|74").run()
            assert at.session_state["frame"] == 74
            at.button(key="cand_prev").click().run()
            assert (at.session_state["frame"], at.session_state["cand_sel"]) == (47, "synthetic|47")
            # the frames before and after, each with its frame number and time
            caps = [i.caption for im in at.get("image") for i in im.proto.imgs]
            assert "candidate +0 · f47 · 0:01.567" in caps
            assert {"-6 · f41 · 0:01.367", "+6 · f53 · 0:01.767"} <= set(caps)
            at.button(key="cand_play").click().run()        # plays 41..53 slowly
            assert at.session_state["frame"] == 53
            # the unvalidated heuristic is off until a person turns it on
            at.toggle(key="cand_heuristic").set_value(True).run()
            assert len(candidates()) == 10
            assert set(candidates()["source"]) == {AO.AI_CONTACT_EVENT, NV.HEURISTIC}
            at.toggle(key="cand_heuristic").set_value(False).run()
            assert events() == []                            # looking created nothing
            # only an assigned annotator may turn a candidate into an event
            at.button(key="cand_prev").click().run()
            at.text_input(key="actor").input("ann3").run()
            assert at.button(key="cand_create").disabled
            at.text_input(key="actor").input("ann1").run()
            at.button(key="cand_create").click().run()
            assert not at.exception, [x.value for x in at.exception]
            (e,) = events()
            assert (e["contact_frame"], e["status"], e["hitter"], e["stroke_status"],
                    e["stroke_label"], e["origin"], e["synthetic"]) == (
                47, SC.DRAFT, SC.HITTER_UNRESOLVED, SC.UNRESOLVED, None, SC.AI_PROPOSED, True)
            assert e["source_refs"][0]["verified"] is False
            assert any("UNRESOLVED until you choose them" in x.value for x in at.success)
            assert dict(zip(candidates()["frame"], candidates()["status"]))[47] == NV.IMPORTED
            assert at.session_state["event_sel"] == e["event_id"]
            assert "cand_create" not in [b.key for b in at.button]
            # the editor preselects nothing, and submitting needs the person's choices
            k = "ed_%s_%d_" % (e["event_id"], e["_revision"])
            assert at.radio(key=k + "hitter").value == SC.HITTER_UNRESOLVED
            assert at.selectbox(key=k + "label").value is None
            at.checkbox(key=k + "conf_h").check()
            at.checkbox(key=k + "conf_s").check()
            at.button(key=k + "save_submit").click().run()
            assert any("HITTER_UNRESOLVED" in x.value for x in at.error)
            at.radio(key=k + "hitter").set_value("UNKNOWN")
            at.radio(key=k + "sstat").set_value(SC.UNKNOWN)
            at.checkbox(key=k + "conf_h").check()
            at.checkbox(key=k + "conf_s").check()
            at.button(key=k + "save_submit").click().run()
            assert any("HITTER_UNKNOWN_NEEDS_A_REASON" in x.value for x in at.error)
            (e,) = events()
            assert e["status"] == SC.DRAFT
            at.run()                                         # the saved revision's form
            k = "ed_%s_%d_" % (e["event_id"], e["_revision"])
            at.selectbox(key=k + "h_reason").set_value("PLAYERS_OVERLAP")
            at.selectbox(key=k + "s_reason").set_value("POSSIBLE_PUSH_RUSH")
            at.checkbox(key=k + "conf_h").check()
            at.checkbox(key=k + "conf_s").check()
            at.button(key=k + "save_submit").click().run()
            assert not at.exception, [x.value for x in at.exception]
            (e,) = events()
            assert (e["status"], e["hitter"], e["stroke_status"], e["stroke_label"],
                    e["hitter_uncertainty"]["reason"], e["stroke_uncertainty"]["reason"]) == (
                SC.PENDING, "UNKNOWN", SC.UNKNOWN, None, "PLAYERS_OVERLAP", "POSSIBLE_PUSH_RUSH")
            s = ST.Store(demo_store, ST.SYNTHETIC)
            try:
                hist = s.history(e["event_id"])
            finally:
                s.close()
            assert hist[0]["action"] == "CREATE_FROM_AI_CANDIDATE"
            assert hist[-1]["action"] == "SUBMIT" and all(x["at"] for x in hist)
            # blind mode: no AI outputs, so no candidates and no candidate controls
            at.toggle(key="show_ai").set_value(False).run()
            assert "hidden (blind mode)" in _page_text(at)
            assert not {"cand_next", "cand_prev", "cand_create", "cand_heuristic"} & {
                x.key for x in list(at.button) + list(at.toggle)}
        finally:
            os.environ.pop(S.CONFIG_ENV, None)
            os.environ.pop(D.DEMO_DIR_ENV, None)
            import streamlit as st
            st.cache_resource.clear()


def test_36_ui_a_refused_video_gets_no_player_timeline_or_candidates():
    records_before = _rights_records()
    opened, real_init = [], V.Video.__init__

    def counting(self, *a, **k):
        opened.append(a[0] if a else k.get("path"))
        return real_init(self, *a, **k)

    V.Video.__init__ = counting
    nav_keys = {"timeline", "frame", "play", "pause", "play_len", "play_speed", "cand_next",
                "cand_prev", "cand_sel", "cand_heuristic", "cand_create", "cand_play"}
    with tmpdir() as d:
        try:
            at = _app(d)
            at.run()
            stand_in = D.build(os.path.join(d, "not_cleared"))
            at.selectbox(key="video_choice").set_value("Other file...").run()
            at.text_input(key="other_path").input(stand_in["video_path"]).run()
            at.text_input(key="actor").input("ann1").run()
            at.button(key="check_rights").click().run()
            assert any("REFUSED" in e.value for e in at.error)

            def keys():
                return {x.key for x in list(at.button) + list(at.slider) + list(at.toggle) +
                        list(at.selectbox) + list(at.number_input)}

            assert not keys() & nav_keys
            assert "Candidate contact moments" not in _page_text(at)
            assert opened == [] and len(at.get("image")) == 0
            assert not os.path.exists(os.path.join(d, "real_store.sqlite"))
            # the same check on the demo opens it, so the counter above does see openings
            at.radio(key="mode").set_value(DEMO_LABEL).run()
            at.button(key="check_rights").click().run()
            assert nav_keys - {"cand_create", "cand_play"} <= keys()
            assert len(opened) == 1 and os.path.abspath(opened[0]).startswith(
                os.path.abspath(os.path.join(d, "demo")))
        finally:
            V.Video.__init__ = real_init
            os.environ.pop(S.CONFIG_ENV, None)
            os.environ.pop(D.DEMO_DIR_ENV, None)
            import streamlit as st
            st.cache_resource.clear()
    assert _rights_records() == records_before


# ==================================================================== rights authorization
def _rewrite(path, change):
    """Edit one synthetic record file in place (a temporary world's, never a real one)."""
    doc = json.load(open(path, encoding="utf-8"))
    change(doc)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def _check(w, path=None, uses=R.ANNOTATION_USES, gate=None):
    g = (gate or w.gate).check(w.w["sha256"] if path is None else R.fingerprint(path, fresh=True),
                               path or w.w["video_path"], uses)
    return g, {r["check"]: r for r in AZ.checklist(g)}


def _gov(w):
    from src.stroke_temporal import governance as GV
    return GV, GV.Governance(w.w["paths"]["reviewers"], w.w["paths"]["ledger"])


HUMAN = ("rights_review", "rights_declaration", "player_consent", "collection_context",
         "storage_permitted", "reviewer_authorization", "annotation_contract", "near_duplicate",
         "rights_reviewer_independence")


def test_37_a_fully_authorized_video_passes_only_what_it_is_authorized_for():
    from src.stroke_temporal import rights_review as RR
    with world() as w:
        g, rows = _check(w)
        assert g["verdict"] == R.PASS and g["uses"] == ["storage", "annotation"]
        assert {rows[c]["state"] for c in HUMAN} == {AZ.APPROVED}, {c: rows[c] for c in HUMAN}
        assert rows["documentary_finding"]["state"] == AZ.NOT_APPLICABLE
        assert all(r["missing"] == "" and r["command"] == "" for r in rows.values())
        decl = json.load(open(w.w["paths"]["rights"], encoding="utf-8"))["declarations"][0]
        ev = g["evidence"]
        assert ev["declaration_sha256"] == RR.declaration_sha(decl)
        assert (ev["rights_reviewer"], ev["rights_review"]["permitted_uses"]) == (
            "rev1", ["annotation", "storage"])
        src = AZ.source_facts(g, os.path.getsize(w.w["video_path"]))
        assert src["sha256"] == w.w["sha256"] and src["rights_declaration"].startswith("VERIFIED")
        # the same records do not authorize training: each refusing record is named
        gt, rt = _check(w, uses=R.TRAINING_USES)
        assert gt["verdict"] != R.PASS
        assert (rt["rights_declaration"]["state"], rt["player_consent"]["state"],
                rt["partition"]["state"]) == (AZ.REJECTED, AZ.REJECTED, AZ.MISSING)
        assert rt["rights_review"]["missing"].endswith("training")
    # a decision that clears annotation but not storage authorizes nothing: holding the bytes
    # is a use the reviewer must name
    with world(permitted_uses=("annotation",)) as w:
        g, rows = _check(w)
        assert g["verdict"] != R.PASS and "USES_NOT_CLEARED_BY_REVIEW:storage" in g["reasons"]
        assert rows["storage_permitted"]["gate_status"] == R.PASS      # the declaration is fine
        assert rows["storage_permitted"]["state"] != AZ.APPROVED
        assert AZ.source_facts(g)["rights_declaration"].startswith("CLAIM")
        assert w.video is None
        refused(lambda: w.svc("ann1").create_manual(w.ctx, 10), "VIDEO_NOT_CLEARED")


def test_38_each_missing_invalid_expired_or_withdrawn_authorization_keeps_the_video_blocked():
    def blocked(w, reason, check, state):
        g, rows = _check(w)
        assert g["verdict"] != R.PASS, reason
        assert any(reason in r for r in g["reasons"]), (reason, g["reasons"])
        assert rows[check]["state"] == state, (reason, rows[check])
        assert rows[check]["missing"] and rows[check]["role"]
        refused(lambda: w.svc("ann1").create_manual(w.ctx, 10), "VIDEO_NOT_CLEARED")
        return g, rows

    # missing rights review: the declaration is then only a claim awaiting review
    with world(rights_decision=None) as w:
        g, rows = blocked(w, "NO_RIGHTS_REVIEW_DECISION", "rights_review", AZ.MISSING)
        assert rows["rights_declaration"]["state"] == AZ.PENDING
        assert w.w["sha256"] in rows["rights_review"]["command"]
        assert "--uses storage,annotation" in rows["rights_review"]["command"]
    # missing, malformed or refused rights declaration (an edit also makes the decision stale)
    with world() as w:
        _rewrite(w.w["paths"]["rights"], lambda d: d.update(declarations=[]))
        blocked(w, "NO_RIGHTS_DECLARATION", "rights_declaration", AZ.MISSING)
        _, rows = _check(w)
        assert rows["storage_permitted"]["state"] == AZ.MISSING
    with world() as w:
        _rewrite(w.w["paths"]["rights"], lambda d: d["declarations"][0].pop("rights_evidence"))
        blocked(w, "RIGHTS_DECLARATION_MALFORMED", "rights_declaration", AZ.BLOCKED)
    with world() as w:
        _rewrite(w.w["paths"]["rights"], lambda d: d["declarations"][0].update(
            rights_basis="DOWNLOADED_FROM_YOUTUBE"))
        _, rows = blocked(w, "RIGHTS_BASIS_NOT_ACCEPTED", "rights_declaration", AZ.REJECTED)
        assert rows["rights_review"]["state"] == AZ.PENDING        # STALE against the edit
        assert rows["storage_permitted"]["state"] == AZ.REJECTED
    # consent and collection context
    with world() as w:
        _rewrite(w.w["owner_candidates_path"], lambda d: d["candidates"][0].pop("session_id"))
        blocked(w, "NO_SESSION_ID_FOR_CONSENT", "player_consent", AZ.MISSING)
    with world() as w:
        _rewrite(w.w["owner_candidates_path"],
                 lambda d: d["candidates"][0].update(session_id="another_session"))
        blocked(w, "NO_CONSENT_DECLARATION", "collection_context", AZ.MISSING)
    with world() as w:
        _rewrite(w.w["paths"]["consent"],
                 lambda d: d["declarations"][0].update(recording_location=""))
        blocked(w, "COLLECTION_CONTEXT_INCOMPLETE", "collection_context", AZ.BLOCKED)
    with world(consent_status="PENDING") as w:
        blocked(w, "CONSENT_DECLARATION_NOT_COMPLETE:PENDING", "player_consent", AZ.PENDING)
    # consent withdrawn mid-session: the very next action is refused
    with world() as w:
        s = w.svc("ann1")
        s.create_manual(w.ctx, 10)
        _rewrite(w.w["paths"]["consent"], lambda d: d["declarations"][0]["participants"][1]
                 .update(consent_document_reference="WITHDRAWN 2026-10-20"))
        refused(lambda: s.create_manual(w.ctx, 20), "CONSENT_WITHDRAWN")
        blocked(w, "CONSENT_WITHDRAWN", "player_consent", AZ.REJECTED)
    # people: unauthorized annotator, missing or unauthorized adjudicator, expired, revoked
    with world(annotators=("ann1", "nobody")) as w:
        blocked(w, "ANNOTATOR_NOT_AUTHORISED", "reviewer_authorization", AZ.BLOCKED)
    with world(adjudicator="") as w:
        blocked(w, "NEEDS_TWO_ANNOTATORS_AND_AN_ADJUDICATOR", "reviewer_authorization",
                AZ.MISSING)
    with world(adjudicator="ann3") as w:
        blocked(w, "ADJUDICATOR_NOT_AUTHORISED", "reviewer_authorization", AZ.BLOCKED)
    with world() as w:
        GV, gov = _gov(w)
        gov.grant("adj1", GV.ADJUDICATE, authorised_by=GV.OWNER, reference=D.REF,
                  effective_from=D.ISO, effective_until="2026-10-02T00:00:00+00:00")
        g, _ = blocked(w, "ADJUDICATOR_NOT_AUTHORISED", "reviewer_authorization", AZ.EXPIRED)
        assert {p["reviewer_id"]: p[GV.ADJUDICATE] for p in g["evidence"]["people"]}[
            "adj1"] == "GRANT_EXPIRED"
    with world() as w:
        GV, gov = _gov(w)
        gov.revoke("ann2", GV.PASS_2, authorised_by=GV.OWNER, reference=D.REF)
        blocked(w, "ANNOTATOR_NOT_AUTHORISED", "reviewer_authorization", AZ.BLOCKED)
    # the annotation contract: never approved, or its approver's permission revoked
    with world(approve_contract=False) as w:
        _, rows = blocked(w, "ANNOTATION_CONTRACT_NOT_APPROVED", "annotation_contract",
                          AZ.MISSING)
        assert "approve-contract" in rows["annotation_contract"]["command"]
    with world() as w:
        GV, gov = _gov(w)
        gov.revoke("own1", GV.CONTRACT_APPROVE, authorised_by=GV.OWNER, reference=D.REF)
        _, rows = blocked(w, "ANNOTATION_CONTRACT_NOT_APPROVED", "annotation_contract",
                          AZ.PENDING)
        assert "APPROVER_NO_LONGER_AUTHORISED" in rows["annotation_contract"]["missing"]
    # rejected, licence-blocked or invalidated decisions
    with world(rights_decision="REJECTED") as w:
        blocked(w, "RIGHTS_REVIEW:REJECTED", "rights_review", AZ.REJECTED)
    with world(rights_decision="LICENSE_BLOCKED") as w:
        blocked(w, "RIGHTS_REVIEW:LICENSE_BLOCKED", "rights_review", AZ.REJECTED)
    with world() as w:
        from src.stroke_temporal import rights_review as RR
        rr = RR.RightsReviews(w.w["paths"]["rights_reviews"], w.w["paths"]["reviewers"],
                              w.w["paths"]["ledger"])
        g, _ = _check(w)
        cur = rr.current(w.w["sha256"], g["evidence"]["declaration_sha256"])
        rr.invalidate(decision_entry_sha256=cur["entry_sha256"], actor="rev1",
                      reason="new evidence", evidence_reference="synthetic")
        blocked(w, "DECISION_INVALIDATED_PENDING_RECONSIDERATION", "rights_review", AZ.PENDING)
    # separation of duties: whoever cleared the rights may not annotate or adjudicate the video
    for role in ("annotator", "adjudicator"):
        kw = {"annotators": ("ann1", "rev1")} if role == "annotator" else {"adjudicator": "rev1"}
        with world(**kw) as w:
            GV, gov = _gov(w)
            gov.grant("rev1", GV.PASS_2 if role == "annotator" else GV.ADJUDICATE,
                      authorised_by=GV.OWNER, reference=D.REF, effective_from=D.ISO)
            g, rows = blocked(w, "RIGHTS_REVIEWER_IS_ASSIGNED_TO_THIS_VIDEO",
                              "rights_reviewer_independence", AZ.REJECTED)
            assert rows["reviewer_authorization"]["gate_status"] == R.PASS     # only this
            assert g["verdict"] == R.FAIL


def test_39_authorization_is_bound_to_the_exact_bytes():
    with world() as w:
        real = R.RightsGate(w.w["paths"], w.w["owner_candidates_path"])
        assert _check(w, gate=real)[0]["verdict"] == R.PASS         # the records clear these bytes
        # a copy with one byte appended: different bytes, so no record names them
        altered = os.path.join(w.w["base"], "altered.mp4")
        with open(w.w["video_path"], "rb") as src, open(altered, "wb") as dst:
            dst.write(src.read() + b"\0")
        g, rows = _check(w, path=altered, gate=real)
        assert g["sha256"] != w.w["sha256"] and g["verdict"] != R.PASS
        assert {"NO_RIGHTS_REVIEW_DECISION", "NO_RIGHTS_DECLARATION",
                "NO_SESSION_ID_FOR_CONSENT"} <= set(g["reasons"])
        assert g["candidate_facts"]["owner_list"] == ["VIDEO_NOT_IN_OWNER_CANDIDATE_LIST"]
        assert _check(w, path=altered)[0]["reasons"] == [D.SCOPE_REASON]   # practice scope
        refused(lambda: V.Video(altered, w.g), "not the bytes the gate cleared")
        # bytes changed IN PLACE with size and modification time restored: the cached hash
        # cannot see it, an explicit re-read does, and opening the video re-reads
        inplace = os.path.join(w.w["base"], "inplace.mp4")
        shutil.copyfile(w.w["video_path"], inplace)
        assert R.fingerprint(inplace) == w.w["sha256"]
        st0 = os.stat(inplace)
        with open(inplace, "r+b") as fh:
            fh.seek(st0.st_size // 2)
            b = fh.read(1)
            fh.seek(st0.st_size // 2)
            fh.write(bytes([b[0] ^ 0xFF]))
        os.utime(inplace, ns=(st0.st_atime_ns, st0.st_mtime_ns))
        assert R.fingerprint(inplace) == w.w["sha256"]                # the cache's blind spot
        assert R.fingerprint(inplace, fresh=True) != w.w["sha256"]
        assert R.fingerprint(inplace) != w.w["sha256"]                # the cache now knows
        os.utime(inplace, ns=(st0.st_atime_ns, st0.st_mtime_ns))
        with open(inplace, "r+b") as fh:                              # restore, then alter
            fh.seek(st0.st_size // 2)
            fh.write(b)
        os.utime(inplace, ns=(st0.st_atime_ns, st0.st_mtime_ns))
        R.fingerprint(inplace, fresh=True)
        with open(inplace, "r+b") as fh:
            fh.seek(st0.st_size // 2)
            fh.write(bytes([b[0] ^ 0xFF]))
        os.utime(inplace, ns=(st0.st_atime_ns, st0.st_mtime_ns))
        refused(lambda: V.Video(inplace, {**w.g, "sha256": w.w["sha256"]}),
                "not the bytes the gate cleared")
    # records naming OTHER bytes authorize nothing for these
    with world(rights_decision=None) as w:
        from src.stroke_temporal import rights_review as RR
        rr = RR.RightsReviews(w.w["paths"]["rights_reviews"], w.w["paths"]["reviewers"],
                              w.w["paths"]["ledger"])
        decl = json.load(open(w.w["paths"]["rights"], encoding="utf-8"))["declarations"][0]
        rr.record(content_sha256="a" * 64, decision="RIGHTS_CLEARED", reviewer="rev1",
                  evidence_reference="synthetic", permitted_uses=["storage", "annotation"],
                  declaration_sha256=RR.declaration_sha(decl))
        g, rows = _check(w)
        assert "NO_RIGHTS_REVIEW_DECISION" in g["reasons"] and rows["rights_review"]["state"] \
            == AZ.MISSING
        _rewrite(w.w["paths"]["rights"],
                 lambda d: d["declarations"][0].update(video_sha256="b" * 64))
        _rewrite(w.w["owner_candidates_path"],
                 lambda d: d["candidates"][0].update(content_sha256="c" * 64))
        g, _ = _check(w)
        assert {"NO_RIGHTS_DECLARATION", "NO_SESSION_ID_FOR_CONSENT",
                "NEEDS_TWO_ANNOTATORS_AND_AN_ADJUDICATOR"} <= set(g["reasons"])


def test_40_ui_read_only_checklist_for_refused_and_cleared_videos():
    records_before = _rights_records()
    with tmpdir() as d:
        try:
            at = _app(d)
            at.run()
            stand_in = D.build(os.path.join(d, "not_cleared"))
            at.selectbox(key="video_choice").set_value("Other file...").run()
            at.text_input(key="other_path").input(stand_in["video_path"]).run()
            at.text_input(key="actor").input("ann1").run()
            at.button(key="check_rights").click().run()
            assert not at.exception, [x.value for x in at.exception]
            assert any("REFUSED" in e.value for e in at.error)
            frames = [x.value for x in at.dataframe]
            table = next(f for f in frames if "who must supply or approve it" in f.columns)
            states = dict(zip(table["requirement"], table["state"]))
            for item in ("Rights review decision", "Rights declaration (source and licence)",
                         "Participant consent", "Two annotators and an adjudicator",
                         "Annotation contract approval", "Near-duplicate check"):
                assert states[item] == AZ.MISSING, (item, states)
            assert AZ.APPROVED not in states.values()
            assert any("DATASET_RIGHTS_REVIEW" in r for r in table["who must supply or approve it"])
            facts = next(f for f in frames if "fact" in f.columns)
            facts = dict(zip(facts["fact"], facts["value"]))
            assert (facts["sha256"], facts["known_from"]) == (stand_in["sha256"],
                                                              "NO_PROJECT_RECORD")
            codes = [c.value for c in at.code]
            assert any(stand_in["sha256"] in c and "rights-decision" in c and
                       "--uses storage,annotation" in c for c in codes), codes
            assert "Storage location and retention" in _page_text(at)
            # read-only: nothing to type or press but the check itself; nothing decoded or stored
            assert {b.key for b in at.button} == {"check_rights"}
            assert {t.key for t in at.text_input} == {"actor", "other_path"}
            assert len(at.get("image")) == 0
            assert not os.path.exists(os.path.join(d, "real_store.sqlite"))
            # the demo: cleared for storage and annotation, every human record APPROVED
            at.radio(key="mode").set_value(DEMO_LABEL).run()
            at.button(key="check_rights").click().run()
            assert any("PASS for annotation" in s.value for s in at.success)
            assert "for: storage, annotation" in _page_text(at)
            at.toggle(key="show_authz").set_value(True).run()
            table = next(x.value for x in at.dataframe
                         if "who must supply or approve it" in x.value.columns)
            assert set(table["state"]) <= {AZ.APPROVED, AZ.NOT_APPLICABLE, "-"}
            # consent withdrawn while the page is open: the next page update refuses
            demo_consent = os.path.join(d, "demo", "governance", "consent.json")
            _rewrite(demo_consent, lambda doc: doc["declarations"][0]["participants"][0]
                     .update(consent_document_reference="WITHDRAWN 2026-10-21"))
            at.run()
            assert any("REFUSED" in e.value for e in at.error)
            table = next(x.value for x in at.dataframe
                         if "who must supply or approve it" in x.value.columns)
            assert dict(zip(table["requirement"], table["state"]))["Participant consent"] == \
                AZ.REJECTED
            assert len(at.get("image")) == 0
            _rewrite(demo_consent, lambda doc: doc["declarations"][0]["participants"][0]
                     .update(consent_document_reference="syn-1"))
            at.run()
            assert any("PASS for annotation" in s.value for s in at.success)
            # bytes changed in place with size and time restored: a page update cannot see it
            # (cached hash), pressing the check does
            video = os.path.join(d, "demo", "synthetic_demo.mp4")
            st0 = os.stat(video)
            with open(video, "r+b") as fh:
                fh.seek(st0.st_size // 2)
                b = fh.read(1)
                fh.seek(st0.st_size // 2)
                fh.write(bytes([b[0] ^ 0xFF]))
            os.utime(video, ns=(st0.st_atime_ns, st0.st_mtime_ns))
            at.run()
            assert any("PASS for annotation" in s.value for s in at.success)
            at.button(key="check_rights").click().run()
            assert any("REFUSED" in e.value for e in at.error)
            assert D.SCOPE_REASON in _page_text(at)
        finally:
            os.environ.pop(S.CONFIG_ENV, None)
            os.environ.pop(D.DEMO_DIR_ENV, None)
            import streamlit as st
            st.cache_resource.clear()
    assert _rights_records() == records_before


def test_41_the_app_records_no_approval_and_changes_no_flag():
    """Every approval is recorded by its designated person through the project's procedures;
    the app's own modules never call a recording function. (demo.py writes its SYNTHETIC
    world's records through those functions, in a temporary folder - test 15 guards where.)"""
    # the governance write calls: a rights decision, an invalidation, a grant or revocation,
    # an approval (an.record(frame) - reading an AI record - is not one)
    pattern = re.compile(r"\.(invalidate|grant|revoke|approve)\(|RightsReviews\(|ApprovalLog\("
                         r"|\.record\(\s*content_sha256")
    for name in ("app.py", "authorization.py", "rights.py", "annotation.py", "blind.py",
                 "export.py", "video.py", "navigation.py", "summary.py", "store.py",
                 "references.py"):
        src = open(os.path.join(APP_DIR, name), encoding="utf-8").read()
        assert not pattern.search(src), (name, pattern.search(src).group(0))
    assert "four_player_annotation" not in open(os.path.join(
        ROOT, "src", "stroke_temporal", "data_readiness.py"), encoding="utf-8").read()
    state = _state()
    assert state["rollout"] == "LEGACY_ALL_OFF" and set(state["flags"].values()) == {False}
    # no permission ledger, rights-review ledger or doubles taxonomy has been created
    assert not any(state["absent"].values()), state["absent"]
    from src.contact_events import release_gates as RG
    assert RG.evaluate()["release_state"] == "INTEGRATED_DISABLED"


# ==================================================================== dataset references
SEVEN_DRAFT = TAX["labels"]


def _ls_export(path, hits, strokes, video=None, rallies=()):
    """A Label Studio export in BFMD's shape: `hit` timeline points, `Rally` intervals and
    `shotType` choices. `video` defaults to the file the export is named after."""
    res = [{"id": "h%d" % i, "from_name": "timeline", "type": "timelinelabels",
            "value": {"timelinelabels": ["hit"], "ranges": [{"start": f, "end": f}]}}
           for i, f in enumerate(hits)]
    res += [{"id": "r%d" % i, "from_name": "timeline", "type": "timelinelabels",
             "value": {"timelinelabels": ["Rally"], "ranges": [{"start": s, "end": e}]}}
            for i, (s, e) in enumerate(rallies)]
    res += [{"id": "s%d" % i, "from_name": "shotType", "type": "choices",
             "value": {"choices": [c] if c else [], "ranges": [{"start": f, "end": f + 3}]}}
            for i, (f, c) in enumerate(strokes)]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    json.dump({"id": 1, "data": {"video": video or "/data/%s.mp4" % stem}, "predictions": [],
               "annotations": [{"result": res}]}, open(path, "w", encoding="utf-8"))


def test_42_the_datasets_on_disk_bind_only_to_their_own_bytes():
    idx = RF.ReferenceIndex.load()
    st = {s["dataset"]: s for s in idx.sources}
    assert {st[k]["status"] for k in (RF.S2, RF.BFMD, RF.FB)} == {"LOADED"}, idx.sources
    by = {}
    for e in idx.events:
        by.setdefault(e["source_dataset"], []).append(e)
    ids = [e["source_record_id"] for e in idx.events]
    assert len(ids) == len(set(ids))
    s2, bfmd, fb = by[RF.S2], by[RF.BFMD], by[RF.FB]
    # S²: four-player hitter and stroke on every shot, and no video - never aligned anywhere
    assert len(s2) == 1907 and all(e["hitter_slot"] in "ABCD" and e["stroke_source_label"]
                                   for e in s2)
    assert all(e["binding"] is None and e["source_record_id"].startswith("s2:s2_m") for e in s2)
    # BFMD: every hit bound through the project's content-hash index; no hitter; 926 strokes
    shas = {e["binding"]["video_sha256"] for e in bfmd}
    assert len(bfmd) == 5450 and len(shas) == 7 and {e["binding"]["method"] for e in bfmd} == \
        {RF.HASH_INDEX}
    assert not any(e["hitter_slot"] for e in bfmd)
    assert sum(1 for e in bfmd if e["stroke_source_label"]) == 926
    assert all(re.fullmatch(r"bfmd_d_[0-9a-f]{10}:hit:.+", e["source_record_id"]) for e in bfmd)
    # FineBadminton-20K: singles; its court half is never a hitter
    assert len(fb) == 20757 and {e["format"] for e in fb} == {RF.SINGLES}
    assert not any(e["hitter_slot"] for e in fb)
    assert {e["court_half"] for e in fb} <= {"top", "bottom", None}
    # nothing aligns with the app's selected upload, the demo, or another BFMD match's bytes
    for sha in ("a7fda09d8f8d02b9a6f1b23f9626a12e60b7ca32cee7a4d3afbc0086e97e9620",
                "da70380a4e18cd61e764a215544485e27dc4db5ee840bb77d39264f87e0890e1"):
        assert idx.suggestions(sha, 10 ** 6, SEVEN_DRAFT) == []
    one = sorted(shas)[0]
    sug = idx.suggestions(one, 10 ** 7, SEVEN_DRAFT)
    assert sug and {s["source_dataset"] for s in sug} == {RF.BFMD}      # no S² or FB label
    assert len({s["source_record_id"].split(":")[0] for s in sug}) == 1  # one match only
    # the labelled match on its own bytes: missing hitters stay missing, unmatched names too
    d05 = next(e["binding"]["video_sha256"] for e in bfmd if e["stroke_source_label"])
    sug = idx.suggestions(d05, 10 ** 7, SEVEN_DRAFT)
    assert len(sug) == 943 and not any(s["hitter_slot"] for s in sug)
    unmapped = {s["stroke_source_label"] for s in sug if s["stroke_source_label"]
                and not s["stroke_candidate"]}
    assert unmapped == {"push", "block", "net kill", "press down", "serve"}
    assert sum(1 for s in sug if s["stroke_mapping"] == RF.NO_LABEL) == 17
    # the source's `serve` gives a serve candidate only on a rally's first hit
    serves = [s for s in sug if s["stroke_source_label"] == "serve"]
    assert {s["rally_position"] for s in serves if s["stroke_candidate"] == "serve"} == {0}
    assert all(s["rally_position"] != 0 for s in serves if s["stroke_mapping"] == RF.SERVE_CONTEXT)
    assert (sum(1 for s in serves if s["stroke_candidate"]), len(serves)) == (96, 198)
    assert sum(1 for s in sug if s["stroke_candidate"]) == 654
    assert st[RF.BFMD]["exports_naming_another_file"] == 0
    assert {s["stroke_candidate"] for s in sug if s["stroke_source_label"] == "net shot"} == \
        {"net_shot"}
    summary = {r["dataset"]: r for r in idx.unaligned_summary(d05, 10 ** 7)}
    assert summary[RF.S2]["unaligned"] == {RF.NO_VIDEO: 1907}
    assert summary[RF.FB]["unaligned"] == {RF.SINGLES_EXCLUDED: 20757}
    assert summary[RF.BFMD]["aligned"] == 943


def test_43_suggestions_need_a_traceable_binding_to_these_bytes_and_a_frame_inside_them():
    sha, other = "a" * 64, "b" * 64
    bind = {"method": RF.DEMO_BINDING, "video_sha256": sha, "evidence": "fixture"}

    def ev(**kw):
        base = dict(source_dataset=RF.DEMO, source_record_id="r", format=RF.DOUBLES, frame=5,
                    frame_semantics="test", binding=bind, hitter_slot="A",
                    stroke_source_label="smash")
        base.update(kw)
        return RF.event(**base)

    def why(e, frames=10):
        return RF.alignment(e, sha, frames)[0]

    assert why(ev()) == RF.ALIGNED
    assert why(ev(source_record_id="")) == RF.NOT_TRACEABLE
    assert why(ev(binding={"method": RF.DEMO_BINDING, "video_sha256": sha})) == RF.NOT_TRACEABLE
    assert why(ev(binding={"method": "FILENAME", "video_sha256": sha, "evidence": "x"})) == \
        RF.NOT_TRACEABLE
    assert why(ev(binding={**bind, "video_sha256": other})) == RF.OTHER_VIDEO
    for f in (10, -1, 3.0, True, None):
        assert why(ev(frame=f)) == RF.OUT_OF_RANGE, f
    single = ev(format=RF.SINGLES, court_half="top")
    assert why(single) == RF.SINGLES_EXCLUDED and single["hitter_slot"] is None
    assert ev(hitter_slot="E")["hitter_slot"] is None
    assert why(ev(source_dataset=RF.S2, binding=None)) == RF.NO_VIDEO
    assert why(ev(source_dataset=RF.FB, binding=None)) == RF.NOT_BOUND
    assert [RF.stroke_candidate(x, SEVEN_DRAFT) for x in ("net shot", "Net-Shot", "push",
                                                         "net kill", None, "殺球")] == [
        ("net_shot", RF.EXACT), ("net_shot", RF.EXACT), (None, RF.NO_CANDIDATE),
        (None, RF.NO_CANDIDATE), (None, RF.NO_LABEL), (None, RF.NO_CANDIDATE)]
    idx = RF.ReferenceIndex([ev(), ev(source_record_id="far", frame=99),
                             ev(source_record_id="s2", source_dataset=RF.S2, binding=None)])
    assert [s["source_record_id"] for s in idx.suggestions(sha, 10, SEVEN_DRAFT)] == ["r"]
    s = idx.suggestions(sha, 10, SEVEN_DRAFT)[0]
    assert (s["alignment"]["method"], s["stroke_candidate"], s["stroke_mapping"]) == (
        RF.DEMO_BINDING, "smash", RF.EXACT)
    # the BFMD reader: bound only through a single hash-index entry; a stroke only on a frame
    # that holds exactly one hit and one choice; an empty choice stays missing
    with tmpdir() as d:
        stem = "Some-Match-2024-QF"
        key = hashlib.sha256(stem.encode()).hexdigest()[:12]
        _ls_export(os.path.join(d, "annotations", "hits_doubles", stem + ".json"),
                   hits=[10, 20, 20, 30], strokes=[(10, "smash"), (20, "lift"), (30, None)])
        index = os.path.join(d, "index.json")
        json.dump({"videos": {sha: {"sources": ["BFMD_DOUBLES"], "video_key_refs": [key]}}},
                  open(index, "w"))
        evs, stat = RF.bfmd_events(d, index)
        assert stat["matches_without_a_byte_binding"] == 0
        got = {(e["frame"], e["stroke_source_label"]) for e in evs}
        assert got == {(10, "smash"), (20, None), (30, None)}
        assert {e["stroke_link"] for e in evs if e["frame"] == 20} == {"AMBIGUOUS_FRAME"}
        assert all(e["binding"]["video_sha256"] == sha and e["hitter_slot"] is None for e in evs)
        json.dump({"videos": {sha: {"sources": ["BFMD_DOUBLES"], "video_key_refs": [key]},
                              other: {"sources": ["BFMD_DOUBLES"], "video_key_refs": [key]}}},
                  open(index, "w"))
        evs, stat = RF.bfmd_events(d, index)
        assert stat["matches_without_a_byte_binding"] == 1 and all(e["binding"] is None
                                                                   for e in evs)
        # the export must itself name the file whose bytes the index holds
        json.dump({"videos": {sha: {"sources": ["BFMD_DOUBLES"], "video_key_refs": [key]}}},
                  open(index, "w"))
        _ls_export(os.path.join(d, "annotations", "hits_doubles", stem + ".json"),
                   hits=[10], strokes=[(10, "smash")], video="/data/another-file.mp4")
        evs, stat = RF.bfmd_events(d, index)
        assert (stat["exports_naming_another_file"], evs[0]["binding"]) == (1, None)


def _demo_refs(w):
    return RF.ReferenceIndex.load(project=False, extra=D.synthetic_references(w.w))


def test_44_a_person_decides_and_the_reference_label_is_kept_apart():
    with world() as w:
        idx, s = _demo_refs(w), w.svc("ann1")
        sug = {x["source_record_id"]: x for x in idx.suggestions(w.w["sha256"], w.ctx.frame_count,
                                                                  SEVEN_DRAFT)}
        assert sorted(sug) == ["demo_ref:1", "demo_ref:2", "demo_ref:3"]
        why = {r["dataset"]: r for r in idx.unaligned_summary(w.w["sha256"], w.ctx.frame_count)}
        assert why[RF.DEMO]["unaligned"] == {RF.OUT_OF_RANGE: 1, RF.OTHER_VIDEO: 1}
        for rid in ("demo_ref:4", "demo_ref:other_bytes", "s2:s2_m001:set1:r1:b1"):
            refused(lambda: s.decide_reference(w.ctx, idx, rid, AN.REF_ACCEPT, verified=True),
                    "REFERENCE_NOT_ALIGNED_WITH_THIS_VIDEO")
        refused(lambda: s.decide_reference(w.ctx, idx, "demo_ref:1", AN.REF_ACCEPT),
                "VISUAL_VERIFICATION_REQUIRED")
        refused(lambda: s.decide_reference(w.ctx, idx, "demo_ref:1", "MAYBE", verified=True),
                "REFERENCE_DECISION_INVALID")
        for who, code in (("ann3", "NOT_PERMITTED_TO_ANNOTATE"),
                          ("adj1", "NOT_PERMITTED_TO_ANNOTATE")):
            refused(lambda: w.svc(who).decide_reference(w.ctx, idx, "demo_ref:1", AN.REF_ACCEPT,
                                                        verified=True), code)
        assert w.store.events() == [] and w.store.records(AN.REF_KIND) == []
        # ACCEPT after looking: a DRAFT event with the accepted values; the reference kept apart
        r = s.decide_reference(w.ctx, idx, "demo_ref:1", AN.REF_ACCEPT, verified=True)
        e = w.store.get(r["event_id"])
        assert (e["status"], e["origin"], e["contact_frame"], e["hitter"], e["stroke_status"],
                e["stroke_label"]) == (SC.DRAFT, SC.REFERENCE_SUGGESTED, 20, "C", SC.LABELLED,
                                       "smash")
        ref = e["source_refs"][0]
        assert (ref["source"], ref["source_ref"], ref["verified"]) == (
            "REFERENCE:" + RF.DEMO, "demo_ref:1", False)
        assert ref["reference_label"] == {"frame": 20, "hitter_slot": "C",
                                          "stroke_source_label": "smash",
                                          "stroke_candidate": "smash", "stroke_mapping": RF.EXACT,
                                          "rally_position": None}
        assert (r["reference"]["source_record_id"], r["visual_verification"], r["decided_by"]) == (
            "demo_ref:1", True, "ann1")
        assert [h["action"] for h in w.store.history(e["event_id"])] == ["CREATE_FROM_REFERENCE"]
        key = "%s|demo_ref:1" % w.w["sha256"]
        assert [h["action"] for h in w.store.history(key)] == ["REFERENCE_ACCEPT"]
        refused(lambda: s.submit(w.ctx, e["event_id"], e["_revision"], confirm_hitter=False,
                                 confirm_stroke=False),
                "HUMAN_CONFIRMATION_REQUIRED")                       # still the person's call
        refused(lambda: s.decide_reference(w.ctx, idx, "demo_ref:1", AN.REF_REJECT, note="x"),
                "REFERENCE_ALREADY_ACCEPTED")
        # a missing stroke stays missing when accepted; nothing is invented
        r3 = s.decide_reference(w.ctx, idx, "demo_ref:3", AN.REF_ACCEPT, verified=True)
        e3 = w.store.get(r3["event_id"])
        assert (e3["hitter"], e3["stroke_status"], e3["stroke_label"]) == ("B", SC.UNRESOLVED, None)
        # CORRECT: the person's values on the event; the reference's (no hitter, `push`) kept
        refused(lambda: s.decide_reference(w.ctx, idx, "demo_ref:2", AN.REF_CORRECT,
                                           verified=True, corrected={}),
                "A_CORRECTION_MUST_CHANGE_SOMETHING")
        refused(lambda: s.decide_reference(w.ctx, idx, "demo_ref:2", AN.REF_CORRECT,
                                           verified=True, corrected={"annotator_id": "x"}),
                "CORRECTION_FIELDS_NOT_ALLOWED")
        r2 = s.decide_reference(w.ctx, idx, "demo_ref:2", AN.REF_CORRECT, verified=True,
                                corrected={"hitter": "D", "stroke_status": SC.UNKNOWN})
        e2 = w.store.get(r2["event_id"])
        assert (e2["hitter"], e2["stroke_status"], e2["stroke_label"]) == ("D", SC.UNKNOWN, None)
        assert (e2["source_refs"][0]["reference_label"]["hitter_slot"],
                e2["source_refs"][0]["reference_label"]["stroke_source_label"]) == (None, "push")
        assert r2["human_values"]["hitter"] == "D" and r2["reference"]["hitter_slot"] is None
    # REJECT / UNKNOWN / UNRESOLVED create nothing; changing them is audited
    with world() as w:
        idx, s = _demo_refs(w), w.svc("ann1")
        refused(lambda: s.decide_reference(w.ctx, idx, "demo_ref:2", AN.REF_REJECT),
                "A_NOTE_IS_REQUIRED")
        refused(lambda: s.decide_reference(w.ctx, idx, "demo_ref:2", AN.REF_UNKNOWN),
                "A_NOTE_IS_REQUIRED")
        s.decide_reference(w.ctx, idx, "demo_ref:2", AN.REF_REJECT, note="no contact here")
        s.decide_reference(w.ctx, idx, "demo_ref:2", AN.REF_UNKNOWN, note="cannot tell")
        s.decide_reference(w.ctx, idx, "demo_ref:3", AN.REF_UNRESOLVED)
        assert w.store.events() == []
        rec = w.store.get_record(AN.REF_KIND, "%s|demo_ref:2" % w.w["sha256"])
        assert (rec["decision"], rec["event_id"], rec["_revision"]) == (AN.REF_UNKNOWN, None, 2)
        hist = w.store.history("%s|demo_ref:2" % w.w["sha256"])
        assert [h["action"] for h in hist] == ["REFERENCE_REJECT", "REFERENCE_UNKNOWN"]
        assert hist[1]["detail"]["changed"]["decision"] == [AN.REF_REJECT, AN.REF_UNKNOWN]
        # an uncertain one can still be accepted later, after looking
        r = s.decide_reference(w.ctx, idx, "demo_ref:2", AN.REF_ACCEPT, verified=True)
        e = w.store.get(r["event_id"])
        assert (e["hitter"], e["stroke_status"], e["stroke_label"]) == (
            SC.HITTER_UNRESOLVED, SC.UNRESOLVED, None)              # no hitter, `push` unmapped


def test_45_references_grant_no_access_and_nothing_derived_is_training_data():
    with world() as w:
        idx = _demo_refs(w)
        real = AN.AnnotationService(w.store, TAX, R.RightsGate(None, w.w["owner_candidates_path"]),
                                    "ann1")
        refused(lambda: real.decide_reference(w.ctx, idx, "demo_ref:1", AN.REF_ACCEPT,
                                              verified=True), "VIDEO_NOT_CLEARED_FOR_ANNOTATION")
        assert w.store.events() == [] and w.store.records(AN.REF_KIND) == []
        # a reference aligned with some bytes opens nothing: their gate still decides, and refuses
        other = os.path.join(w.w["base"], "other.mp4")
        with open(w.w["video_path"], "rb") as src, open(other, "wb") as dst:
            dst.write(src.read() + b"\0")
        osha = R.fingerprint(other, fresh=True)
        bound = RF.ReferenceIndex([RF.event(
            source_dataset=RF.DEMO, source_record_id="r", format=RF.DOUBLES, frame=5,
            frame_semantics="test", hitter_slot="A", stroke_source_label="smash",
            binding={"method": RF.DEMO_BINDING, "video_sha256": osha, "evidence": "fixture"})])
        assert len(bound.suggestions(osha, 96, SEVEN_DRAFT)) == 1
        g = w.gate.check(osha, other)
        assert g["verdict"] != R.PASS
        refused(lambda: V.Video(other, g), "has not cleared")
        # a reference-derived event is never training data, synthetic or not
        r = w.svc("ann1").decide_reference(w.ctx, idx, "demo_ref:1", AN.REF_ACCEPT, verified=True)
        rows, _ = EX.build_rows(w.store, TAX, w.gate)
        row = next(x for x in rows if x["event_id"] == r["event_id"])
        assert not row["training_eligible"]
        assert {"SYNTHETIC_DATA_IS_NEVER_TRAINING_DATA",
                "REFERENCE_SOURCE_NOT_CLEARED_FOR_TRAINING:" + RF.DEMO} <= set(
            row["training_ineligible_reasons"])
        as_real = {**w.store.get(r["event_id"]), "synthetic": False}
        assert "REFERENCE_SOURCE_NOT_CLEARED_FOR_TRAINING:" + RF.DEMO in EX.eligibility(
            as_real, TAX, {"verdict": R.PASS})
    src = open(os.path.join(APP_DIR, "references.py"), encoding="utf-8").read()
    for word in ("cv2", "import av", "VideoCapture", "fingerprint(", "open_video", "getsize"):
        assert word not in src, word                 # the reference reader touches no video
    opened = re.findall(r"open\(([^,)]*)", src)
    assert opened and all("mp4" not in o and "video" not in o for o in opened), opened


def test_46_ui_reference_panel_shows_only_aligned_references_and_records_decisions():
    with tmpdir() as d:
        try:
            at = _app(d)
            at.run()
            at.radio(key="mode").set_value(DEMO_LABEL).run()
            at.text_input(key="actor").input("ann1").run()
            at.button(key="check_rights").click().run()
            assert not at.exception, [x.value for x in at.exception]
            assert "Reference Suggestions" in _page_text(at)
            frames = [x.value for x in at.dataframe]
            summary = next(f for f in frames if "aligned with this video" in f.columns)
            rows = {r["dataset"]: r for r in summary.to_dict("records")}
            assert rows[RF.S2]["aligned with this video"] == 0 and "NO_VIDEO_IN_SOURCE 1907" in \
                rows[RF.S2]["not aligned, because"]
            assert rows[RF.BFMD]["aligned with this video"] == 0
            assert rows[RF.FB]["aligned with this video"] == 0 and RF.SINGLES_EXCLUDED in \
                rows[RF.FB]["not aligned, because"]
            assert rows[RF.DEMO]["aligned with this video"] == 3
            table = next(f for f in frames if "reference stroke" in f.columns)
            assert list(table["record"]) == ["demo_ref:1", "demo_ref:2", "demo_ref:3"]
            assert set(table["dataset"]) == {RF.DEMO} and set(table["matched by"]) == {
                RF.DEMO_BINDING}
            at.selectbox(key="ref_sel").set_value("demo_ref:1").run()
            assert at.session_state["frame"] == 20
            caps = [i.caption for im in at.get("image") for i in im.proto.imgs]
            assert "reference +0 · f20 · 0:00.667" in caps
            k = "refd_demo_ref:1_"
            at.radio(key=k + "decision").set_value(AN.REF_ACCEPT)
            at.button(key=k + "go").click().run()
            assert any("VISUAL_VERIFICATION_REQUIRED" in x.value for x in at.error)

            def store():
                return ST.Store(os.path.join(d, "demo", "store.sqlite"), ST.SYNTHETIC)

            s = store()
            assert s.events() == [] and s.records(AN.REF_KIND) == []
            s.close()
            at.radio(key=k + "decision").set_value(AN.REF_ACCEPT)
            at.checkbox(key=k + "verified").check()
            at.button(key=k + "go").click().run()
            assert not at.exception, [x.value for x in at.exception]
            assert any("Recorded Accept for demo_ref:1" in x.value for x in at.success)
            s = store()
            (e,) = s.events()
            assert (e["origin"], e["contact_frame"], e["hitter"], e["stroke_label"]) == (
                SC.REFERENCE_SUGGESTED, 20, "C", "smash")
            s.close()
            assert any("Decided ACCEPT" in x.value for x in at.info)
            # reject needs a note; a reason recorded instead of a label
            at.selectbox(key="ref_sel").set_value("demo_ref:3").run()
            k = "refd_demo_ref:3_"
            at.radio(key=k + "decision").set_value(AN.REF_REJECT)
            at.button(key=k + "go").click().run()
            assert any("A_NOTE_IS_REQUIRED" in x.value for x in at.error)
            at.radio(key=k + "decision").set_value(AN.REF_REJECT)
            at.text_input(key=k + "note").input("no contact at this frame")
            at.button(key=k + "go").click().run()
            s = store()
            assert len(s.events()) == 1
            assert s.get_record(AN.REF_KIND, "%s|demo_ref:3" % e["video_sha256"])["decision"] == \
                AN.REF_REJECT
            s.close()
            # blind mode: no references at all
            at.toggle(key="show_ai").set_value(False).run()
            assert "Hidden in blind mode" in _page_text(at)
            assert "ref_sel" not in [x.key for x in at.selectbox]
        finally:
            os.environ.pop(S.CONFIG_ENV, None)
            os.environ.pop(D.DEMO_DIR_ENV, None)
            import streamlit as st
            st.cache_resource.clear()


def _tamper(w, eid, change):
    """Write a changed copy of an event straight into the store, past the service (as a hand
    edit, an old tool or a bad migration could)."""
    e = w.store.get(eid)
    rev = e.pop("_revision")
    change(e)
    w.store.update_event(e, rev, "someone", "HAND_EDIT", SC.now())


def test_48_reference_events_cannot_become_training_data_by_any_export_path():
    with world() as w:
        idx = _demo_refs(w)
        eid = w.svc("ann1").decide_reference(w.ctx, idx, "demo_ref:1", AN.REF_ACCEPT,
                                             verified=True)["event_id"]
        good = w.store.get(eid)
        assert SC.validate_event({k: v for k, v in good.items() if k != "_revision"}, TAX) == []
        # every malformed or legacy form of a reference event is invalid, so export refuses
        cases = [(lambda e: e.update(source_refs=[]),
                  "REFERENCE_EVENT_WITHOUT_EXACTLY_ONE_REFERENCE_SOURCE"),
                 (lambda e: e.update(origin=SC.MANUAL),
                  "REFERENCE_SOURCE_ON_A_NON_REFERENCE_EVENT"),
                 (lambda e: e["source_refs"][0].update(verified=True), "REFERENCE_MARKED_VERIFIED"),
                 (lambda e: e["source_refs"][0].pop("reference_label"), "REFERENCE_LABEL_MISSING"),
                 (lambda e: e["source_refs"][0].update(source="REFERENCE:"),
                  "REFERENCE_SOURCE_INCOMPLETE"),
                 (lambda e: e.update(ai_suggestions_shown=False),
                  "REFERENCE_EVENT_WITHOUT_SUGGESTIONS_SHOWN"),
                 (lambda e: e.update(schema_version="four_player_stroke_annotation/1"),
                  "SCHEMA_VERSION")]
        for change, code in cases:
            _tamper(w, eid, lambda e: (e.clear(), e.update({k: copy.deepcopy(v) for k, v in
                                                            good.items() if k != "_revision"})))
            _tamper(w, eid, change)
            refused(lambda: EX.export(w.store, TAX, w.gate, w.export_root, actor="ann1"), code)
        _tamper(w, eid, lambda e: (e.clear(), e.update({k: copy.deepcopy(v) for k, v in
                                                        good.items() if k != "_revision"})))
        # defence in depth: the eligibility rule alone also catches an origin without a source
        bare = {**good, "source_refs": [], "synthetic": False}
        assert "REFERENCE_SOURCE_NOT_CLEARED_FOR_TRAINING:UNKNOWN" in EX.eligibility(
            bare, TAX, {"verdict": R.PASS})
        # the valid record exports as ineligible, and a training-ready export is refused
        msg = refused(lambda: EX.export(w.store, TAX, w.gate, w.export_root, actor="ann1",
                                        training_ready=True), "TRAINING_READY_EXPORT_REFUSED")
        assert "REFERENCE_SOURCE_NOT_CLEARED_FOR_TRAINING:" + RF.DEMO in msg
        out = EX.export(w.store, TAX, w.gate, w.export_root, actor="ann1")
        back = EX.load(out["dir"], TAX)
        assert back["problems"] == [] and not back["records"][0]["training_eligible"]
        # an export edited to claim eligibility is caught on reading, from the record itself
        p = os.path.join(out["dir"], EX.RECORDS_JSONL)
        rows = [json.loads(l) for l in open(p, encoding="utf-8")]
        rows[0].update(training_eligible=True, training_ineligible_reasons=[])
        data = EX._jsonl(rows)
        open(p, "wb").write(data)
        m = json.load(open(os.path.join(out["dir"], EX.MANIFEST), encoding="utf-8"))
        m["files"][EX.RECORDS_JSONL]["sha256"] = hashlib.sha256(data).hexdigest()
        json.dump(m, open(os.path.join(out["dir"], EX.MANIFEST), "w", encoding="utf-8"))
        probs = EX.load(out["dir"], TAX)["problems"]
        assert any(x.startswith("NEVER_TRAINING_DATA_BUT_NOT_MARKED:SYNTHETIC+REFERENCE_DERIVED")
                   for x in probs), probs
        # and a reference event can never be created claiming no suggestions were shown
        assert w.store.get(eid)["ai_suggestions_shown"] is True


def test_49_blind_mode_and_blind_samples_leave_reference_decisions_alone():
    with world() as w:
        idx, s = _demo_refs(w), w.svc("ann1")
        e1 = s.decide_reference(w.ctx, idx, "demo_ref:1", AN.REF_ACCEPT, verified=True)["event_id"]
        s.decide_reference(w.ctx, idx, "demo_ref:3", AN.REF_REJECT, note="no contact")
        e2 = s.decide_reference(w.ctx, idx, "demo_ref:2", AN.REF_ACCEPT,
                                verified=True)["event_id"]
        records = json.dumps(w.store.records(AN.REF_KIND), sort_keys=True)
        # an edit made with AI outputs hidden keeps the reference and the visibility record
        e = w.store.get(e1)
        s.edit(w.ctx, e1, {"annotator_notes": "checked in blind mode"}, e["_revision"],
               ai_shown=False)
        after = w.store.get(e1)
        assert after["ai_suggestions_shown"] is True and after["source_refs"] == e["source_refs"]
        assert json.dumps(w.store.records(AN.REF_KIND), sort_keys=True) == records
        # an event from a reference (here with no hitter and no stroke) cannot enter a blind
        # sample: whoever accepted it saw the reference's labels
        assert w.store.get(e2)["hitter"] == SC.HITTER_UNRESOLVED
        adj = _blind(w, "adj1")
        refused(lambda: adj.create_sample(w.ctx, [e2]), "EVENT_DERIVED_FROM_A_REFERENCE")
        m = s.create_manual(w.ctx, 60)
        assert adj.create_sample(w.ctx, [m["event_id"]])["items"][0]["event_id"] == m["event_id"]
    # the UI: switching blind mode on and off changes no event, decision or history
    with tmpdir() as d:
        try:
            at = _app(d)
            at.run()
            at.radio(key="mode").set_value(DEMO_LABEL).run()
            at.text_input(key="actor").input("ann1").run()
            at.button(key="check_rights").click().run()
            at.selectbox(key="ref_sel").set_value("demo_ref:1").run()
            k = "refd_demo_ref:1_"
            at.radio(key=k + "decision").set_value(AN.REF_ACCEPT)
            at.checkbox(key=k + "verified").check()
            at.button(key=k + "go").click().run()

            def snapshot():
                st_ = ST.Store(os.path.join(d, "demo", "store.sqlite"), ST.SYNTHETIC)
                try:
                    return json.dumps([st_.events(), st_.records(AN.REF_KIND),
                                       [(h["action"], h["entry_sha256"]) for h in st_.history()]],
                                      sort_keys=True)
                finally:
                    st_.close()

            before = snapshot()
            for flag in (False, True, False, True):
                at.toggle(key="show_ai").set_value(flag).run()
                assert not at.exception, [x.value for x in at.exception]
            assert snapshot() == before
        finally:
            os.environ.pop(S.CONFIG_ENV, None)
            os.environ.pop(D.DEMO_DIR_ENV, None)
            import streamlit as st
            st.cache_resource.clear()


def test_50_reload_redecision_after_a_deleted_event_and_changed_references():
    with world() as w:
        idx, s = _demo_refs(w), w.svc("ann1")
        r1 = s.decide_reference(w.ctx, idx, "demo_ref:1", AN.REF_ACCEPT, verified=True)
        refused(lambda: s.decide_reference(w.ctx, idx, "demo_ref:1", AN.REF_UNKNOWN, note="x"),
                "REFERENCE_ALREADY_ACCEPTED")
        e = w.store.get(r1["event_id"])
        s.delete(w.ctx, e["event_id"], e["_revision"], "wrong frame")
        assert not s.linked_event_active(w.store.get_record(AN.REF_KIND,
                                                            "%s|demo_ref:1" % w.w["sha256"]))
        r2 = s.decide_reference(w.ctx, idx, "demo_ref:1", AN.REF_ACCEPT, verified=True)
        assert r2["event_id"] != r1["event_id"] and w.store.get(r2["event_id"])["deleted"] is False
        key = "%s|demo_ref:1" % w.w["sha256"]
        assert [h["action"] for h in w.store.history(key)] == ["REFERENCE_ACCEPT",
                                                               "REFERENCE_ACCEPT"]
        # a rejected event frees its reference too
        r3 = s.decide_reference(w.ctx, idx, "demo_ref:3", AN.REF_ACCEPT, verified=True)
        e3 = w.store.get(r3["event_id"])
        s.reject_candidate(w.ctx, e3["event_id"], e3["_revision"], "not a contact")
        s.decide_reference(w.ctx, idx, "demo_ref:3", AN.REF_REJECT, note="not a contact")
        # everything survives a reload of the store
        path = w.store.path
        w.store.close()
        w.store = ST.Store(path, ST.SYNTHETIC)
        s = w.svc("ann1")
        rec = w.store.get_record(AN.REF_KIND, key)
        assert (rec["decision"], rec["event_id"], rec["_revision"]) == (AN.REF_ACCEPT,
                                                                        r2["event_id"], 2)
        assert rec["reference"]["stroke_source_label"] == "smash"
        refused(lambda: s.decide_reference(w.ctx, idx, "demo_ref:1", AN.REF_REJECT, note="x"),
                "REFERENCE_ALREADY_ACCEPTED")
        assert w.store.verify_chain() == []
        # a decision made on a different version of the reference is recognised as such
        sug = {x["source_record_id"]: x for x in idx.suggestions(w.w["sha256"],
                                                                  w.ctx.frame_count, SEVEN_DRAFT)}
        assert not AN.reference_changed(rec, sug["demo_ref:1"])
        assert AN.reference_changed(rec, {**sug["demo_ref:1"], "stroke_source_label": "lift"})
        assert AN.reference_changed(rec, {**sug["demo_ref:1"], "frame": 21})


def test_51_the_serve_context_rule_and_its_source_records():
    with tmpdir() as d:
        sha = "c" * 64
        stem = "Match-2024-F"
        _ls_export(os.path.join(d, "annotations", "hits_doubles", stem + ".json"),
                   hits=[10, 20, 30, 150], rallies=[(5, 100)],
                   strokes=[(10, "serve"), (20, "serve"), (30, "smash"), (150, "serve")])
        index = os.path.join(d, "index.json")
        json.dump({"videos": {sha: {"sources": ["BFMD_DOUBLES"], "video_key_refs": [
            hashlib.sha256(stem.encode()).hexdigest()[:12]]}}}, open(index, "w"))
        evs, _ = RF.bfmd_events(d, index)
        sug = {x["frame"]: x for x in RF.ReferenceIndex(evs).suggestions(sha, 1000, SEVEN_DRAFT)}
        assert [(f, sug[f]["rally_position"], sug[f]["stroke_candidate"], sug[f]["stroke_mapping"])
                for f in sorted(sug)] == [(10, 0, "serve", RF.EXACT),
                                         (20, 1, None, RF.SERVE_CONTEXT),
                                         (30, 2, "smash", RF.EXACT),
                                         (150, RF.OUTSIDE_RALLY, None, RF.SERVE_CONTEXT)]
    # sources with no rally structure (the demo) are not affected by the rule
    assert RF.stroke_candidate("serve", SEVEN_DRAFT, None) == ("serve", RF.EXACT)
    assert RF.stroke_candidate("serve", SEVEN_DRAFT, 0) == ("serve", RF.EXACT)
    assert RF.stroke_candidate("smash", SEVEN_DRAFT, 3) == ("smash", RF.EXACT)


def test_52_export_writes_each_record_to_exactly_one_partition_and_no_training_file():
    # the separate outputs (2026-10-25): unreviewed AI proposals, records awaiting review,
    # adjudicated (VERIFIED), excluded or unresolved; a training file only for records passing
    # every check - which no record can today
    import shutil
    with world() as w:
        w.svc("ann1").import_ai_candidates(w.ctx, w.analysis.candidates)        # 3 AI drafts
        pend = labelled(w, frame=40)                                             # PENDING
        ok = labelled(w, frame=30, hitter="A", label="clear")
        w.svc("adj1").review(w.ctx, ok["event_id"], ok["_revision"], "APPROVE")  # VERIFIED
        bad = labelled(w, frame=60, hitter="B", label="drop")
        w.svc("adj1").review(w.ctx, bad["event_id"], bad["_revision"], "REJECT",
                             notes="not a contact")                              # REJECTED
        ai = [e for e in w.store.events(w.ctx.sha256) if e["origin"] == SC.AI_PROPOSED]
        touched = w.svc("ann1").edit(w.ctx, ai[0]["event_id"], {"hitter": "D"},
                                     ai[0]["_revision"])                          # human draft
        stroked = w.svc("ann1").edit(w.ctx, ai[1]["event_id"], {"stroke_status": SC.UNKNOWN},
                                     ai[1]["_revision"])                          # human draft
        out = EX.export(w.store, TAX, w.gate, w.export_root, actor="adj1")
        back = EX.load(out["dir"], TAX)
        assert back["problems"] == [], back["problems"]
        m = back["manifest"]
        assert m["counts"]["by_partition"] == {EX.AI_UNREVIEWED: 1, EX.REVIEW_PENDING: 1,
                                               EX.ADJUDICATED: 1, EX.EXCLUDED: 3}, m["counts"]
        seen = []
        for p, name in EX.PARTITION_FILES.items():
            rows = [json.loads(l) for l in open(os.path.join(out["dir"], name), encoding="utf-8")]
            assert all(EX.partition(r) == p for r in rows), p
            seen += [r["event_id"] for r in rows]
        assert sorted(seen) == sorted(r["event_id"] for r in back["records"]), "exactly once"
        part = {r["event_id"]: EX.partition(r) for r in back["records"]}
        assert part[pend["event_id"]] == EX.REVIEW_PENDING
        assert part[ok["event_id"]] == EX.ADJUDICATED and part[bad["event_id"]] == EX.EXCLUDED
        assert part[touched["event_id"]] == EX.EXCLUDED     # a human acted: no longer a proposal
        assert part[stroked["event_id"]] == EX.EXCLUDED
        # no record is eligible (synthetic, draft taxonomy, no policy): no training file at all
        assert m["partitions"]["training_eligible_file"] is None
        assert not os.path.exists(os.path.join(out["dir"], EX.TRAINING_FILE))
        # tampering is found: a moved record, and a training file nobody may write
        tmp = out["dir"] + "_tampered"
        shutil.copytree(out["dir"], tmp)
        adj = os.path.join(tmp, EX.PARTITION_FILES[EX.ADJUDICATED])
        pen = open(os.path.join(tmp, EX.PARTITION_FILES[EX.REVIEW_PENDING]), "rb").read()
        open(adj, "ab").write(pen)
        with open(os.path.join(tmp, EX.TRAINING_FILE), "wb") as fh:
            fh.write(pen)
        probs = EX.load(tmp, TAX)["problems"]
        assert "PARTITION_CONTENT_WRONG:%s" % EX.PARTITION_FILES[EX.ADJUDICATED] in probs, probs
        assert "HASH_MISMATCH:%s" % EX.PARTITION_FILES[EX.ADJUDICATED] in probs, probs
        assert "TRAINING_FILE_PRESENT_WITHOUT_ELIGIBLE_RECORDS" in probs, probs
        shutil.rmtree(tmp, ignore_errors=True)
        # a training-ready export is still refused, whole
        refused(lambda: EX.export(w.store, TAX, w.gate, w.export_root, actor="adj1",
                                  training_ready=True), "TRAINING_READY_EXPORT_REFUSED")


def test_47_ui_a_refused_video_gets_no_reference_panel():
    with tmpdir() as d:
        try:
            at = _app(d)
            at.run()
            stand_in = D.build(os.path.join(d, "not_cleared"))
            at.selectbox(key="video_choice").set_value("Other file...").run()
            at.text_input(key="other_path").input(stand_in["video_path"]).run()
            at.text_input(key="actor").input("ann1").run()
            at.button(key="check_rights").click().run()
            assert any("REFUSED" in e.value for e in at.error)
            assert "Reference Suggestions" not in _page_text(at)
            assert len(at.get("image")) == 0
            assert not os.path.exists(os.path.join(d, "real_store.sqlite"))
        finally:
            os.environ.pop(S.CONFIG_ENV, None)
            os.environ.pop(D.DEMO_DIR_ENV, None)
            import streamlit as st
            st.cache_resource.clear()


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items()
                  if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    only = sys.argv[1:]                  # optional name filters, e.g. test_15 (default: all)
    for name, fn in _all():
        if only and not any(o in name for o in only):
            continue
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}")
        except Exception as exc:                                          # noqa: BLE001
            import traceback
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
            if os.environ.get("FPA_TRACE"):
                traceback.print_exc(limit=6)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)
