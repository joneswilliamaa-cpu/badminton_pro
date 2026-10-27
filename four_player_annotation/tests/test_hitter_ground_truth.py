"""
Tests for the blind hitter-box ground-truth workflow (hitter_truth.py, hitter_truth_app.py).

    .venv313\\Scripts\\python.exe -X utf8 four_player_annotation/tests/test_hitter_ground_truth.py

Everything runs on synthetic worlds built in temporary folders (outside the repository): no real
video is read or decoded, no project governance record is written, nothing is evaluated. The
GROUND_TRUTH path is exercised through `HeldoutTestGate`, a TEST DOUBLE of the project gate over a
synthetic world: no project video is cleared for evaluation today.
"""
from __future__ import annotations

import atexit
import contextlib
import gc
import hashlib
import inspect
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
os.environ["BADMINTON_AUDIT_ANCHOR_DIR"] = tempfile.mkdtemp(prefix="fpa_anchor_guard_")
atexit.register(shutil.rmtree, os.environ["BADMINTON_AUDIT_ANCHOR_DIR"], ignore_errors=True)

from four_player_annotation import demo as D                              # noqa: E402
from four_player_annotation import hitter_truth as H                      # noqa: E402
from four_player_annotation import rights as R                            # noqa: E402
from four_player_annotation import settings as S                          # noqa: E402
from four_player_annotation import store as ST                            # noqa: E402
from four_player_annotation import video as V                             # noqa: E402

_PASSED, _FAILED = [], []
CFG = S.load(S.CONFIG_PATH)
LEGEND = {"P1": "far court, left, red shirt", "P2": "far court, right, red shirt",
          "P3": "near court, left, blue shirt", "P4": "near court, right, blue shirt"}
DEMO_LABEL = "synthetic_demo.mp4 (SYNTHETIC)"
BOX_KEYS = ("ht_x1", "ht_y1", "ht_x2", "ht_y2")
# a key that would carry something model-derived into a record (the two *_shown flags are the
# protocol's own declarations that nothing was shown, and must be False)
PREDICTION_KEY = re.compile(r"track|predict|candidate|model|score|confidence|anchor|suggest|"
                            r"reference|detect|ai_|classif|attribution", re.I)
SHOWN_FLAGS = ("ai_suggestions_shown", "reference_suggestions_shown")
FORBIDDEN_MODULES = (
    "four_player_annotation.ai_outputs", "four_player_annotation.references",
    "four_player_annotation.overlays", "four_player_annotation.annotation",
    "four_player_annotation.blind", "four_player_annotation.navigation",
    "four_player_annotation.export", "four_player_annotation.summary",
    "four_player_annotation.guidance", "src.stroke_doubles", "src.stroke.", "src.stroke_bst",
    "src.stroke_multimodal", "src.contact_events.doubles_attribution",
    "src.contact_events.player_evidence", "src.contact_events.shuttle_trajectory",
    "src.contact_events.production_layers", "src.contact_events.pipeline", "streamlit_app",
    "player_tracking")


# ==================================================================== fixtures
_STORES = []


def opened(store):
    """Track a store so its folder can be deleted even when the test fails midway."""
    _STORES.append(store)
    return store


@contextlib.contextmanager
def tmpdir():
    d = tempfile.mkdtemp(prefix="fpa_ht_")
    try:
        yield d
    finally:
        while _STORES:          # an open SQLite file cannot be deleted on Windows
            try:
                _STORES.pop().close()
            except Exception:                                             # noqa: BLE001
                pass
        gc.collect()        # an unreferenced SQLite connection keeps its file locked on Windows
        shutil.rmtree(d, ignore_errors=True)


class HeldoutTestGate(R.RightsGate):
    """TEST DOUBLE: the project's gate over a temporary synthetic world, with the candidate given a
    HELDOUT partition and (unless `source` is None) a non-synthetic source. No project video is in
    this state: the four-player gate copies no partition from the owner list, so `evaluation` is
    always NO_PARTITION_ASSIGNED for real footage. Used only to exercise the GROUND_TRUTH path."""
    source = "TEST_RECORDING"

    def candidate(self, sha, path, uses):
        c = super().candidate(sha, path, uses)
        c["partition"] = "HELDOUT"
        if self.source:
            c.update(source=self.source, dataset="test_match")
        return c


class World:
    def __init__(self, base: str, purpose: str = H.PRACTICE, **kw):
        if purpose == H.GROUND_TRUTH:
            kw.setdefault("permitted_uses", H.GT_USES)
            kw.setdefault("training_consented", True)
        self.base = base
        self.w = D.build(os.path.join(base, "world"), fresh=True, **kw)
        self.purpose = purpose
        if purpose == H.PRACTICE:
            self.gate = D.gate_for(self.w)
            self.store = opened(ST.Store(os.path.join(base, H.PRACTICE_STORE_FILE),
                                         ST.SYNTHETIC))
        else:
            self.gate = HeldoutTestGate(self.w["paths"], self.w["owner_candidates_path"],
                                        os.path.join(self.w["base"], "uploads"))
            self.store = opened(ST.Store(os.path.join(base, H.STORE_FILE), ST.REAL))
        self.video, self.g = H.open_video(self.w["video_path"], self.gate, purpose)

    def svc(self, actor: str) -> H.HitterTruthService:
        return H.HitterTruthService(self.store, self.gate, actor, self.purpose)

    def legend(self, slots=None):
        return self.svc("adj1").set_legend(self.video, slots or LEGEND)


def box(svc, video, frame, b, slot="P1", **kw):
    args = dict(frame_index=frame, hitter_outcome=H.PERSON_BOX, box=list(b),
                box_source="HUMAN_DRAG", box_confirmed=True, player_slot=slot)
    args.update(kw)
    return svc.save_annotation(video, **args)


def refused(fn, *a, contains: str = "", **kw) -> str:
    try:
        fn(*a, **kw)
    except H.HitterRefused as exc:
        assert contains in str(exc), (contains, str(exc))
        return str(exc)
    raise AssertionError("not refused: %s (expected %s)" % (getattr(fn, "__name__", fn),
                                                           contains))


def keys_of(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield "%s.%s" % (path, k), k, v
            yield from keys_of(v, "%s.%s" % (path, k))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from keys_of(v, "%s[%d]" % (path, i))


def assert_no_prediction_keys(o):
    for p, k, v in keys_of(o):
        if k in SHOWN_FLAGS:
            assert v is False, (p, v)
        else:
            assert not PREDICTION_KEY.search(str(k)), p


def sha_file(p):
    with open(p, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def frozen_gt_problems(doc, protocol_sha):
    from src.stroke_doubles import court_side_validation as CSV
    return CSV.gt_problems(doc, protocol_sha)


# two submitted passes on the demo world: agreement at 20, disagreement at 47/48, only A at 74,
# only B at 90
def two_passes(w, submit=True):
    a, b = w.svc("ann1"), w.svc("ann2")
    box(a, w.video, 20, (230, 60, 270, 140), "P1")
    a.save_annotation(w.video, frame_index=47, hitter_outcome=H.UNSURE,
                      hitter_certainty=H.UNCERTAIN, uncertainty_reasons=["PLAYERS_OVERLAP"],
                      note="far pair overlaps")
    box(a, w.video, 74, (390, 200, 460, 330), "P4")
    box(b, w.video, 20, (230, 60, 270, 140), "P1")
    box(b, w.video, 48, (370, 60, 410, 140), "P2")
    box(b, w.video, 90, (180, 200, 250, 330), "P3")
    if submit:
        a.submit_pass(w.video, True)
        b.submit_pass(w.video, True)


def by_frame(items):
    return {it["frame_index"]: it for it in items}


# ==================================================================== 1. boxes recorded exactly
def test_01_boxes_recorded_exactly():
    with tmpdir() as d:
        w = World(d)
        w.legend()
        a = w.svc("ann1")
        r = box(a, w.video, 20, (231, 61, 269, 139))
        assert r["reading"]["box"] == [231, 61, 269, 139]
        assert r["reading"]["box_source"] == "HUMAN_DRAG" and r["reading"]["box_confirmed"]
        assert r["frame_size"] == [640, 360] and "origin top-left" in r["box_coordinates"]
        assert r["evidence"] == "HUMAN_ONLY" and r["schema_version"] == H.SCHEMA_VERSION
        assert r["ai_suggestions_shown"] is False and r["reference_suggestions_shown"] is False
        assert w.store.get_record(H.ANNOTATION, r["annotation_id"])["reading"] == r["reading"]
        # the whole frame, edge to edge, is a valid box; a typed box keeps its own source
        assert box(a, w.video, 30, (0, 0, 640, 360), "P2")["reading"]["box"] == [0, 0, 640, 360]
        t = box(a, w.video, 40, (10, 10, 20, 20), "P3", box_source="HUMAN_TYPED")
        assert t["reading"]["box_source"] == "HUMAN_TYPED"
        u = a.save_annotation(w.video, frame_index=50, hitter_outcome=H.UNSURE,
                              box=[100, 100, 140, 180], box_source="HUMAN_DRAG",
                              box_confirmed=True, hitter_certainty=H.UNCERTAIN,
                              uncertainty_reasons=["PLAYERS_OVERLAP"])
        assert u["reading"]["box"] == [100, 100, 140, 180] and u["reading"]["player_slot"] == \
            H.SLOT_UNKNOWN
        n = a.save_annotation(w.video, frame_index=60, hitter_outcome=H.NOT_VISIBLE,
                              hitter_certainty=H.UNCERTAIN, uncertainty_reasons=["HITTER_OFF_FRAME"])
        assert n["reading"]["box"] is None
        # the box must be a confirmed human action
        refused(box, a, w.video, 70, (1, 1, 50, 50), box_confirmed=False,
                contains="CONFIRM_THE_BOX_COVERS_THE_INTENDED_PLAYER")
        refused(box, a, w.video, 70, (1, 1, 50, 50), box_confirmed="yes",
                contains="CONFIRM_THE_BOX")
        for src in ("AI_DETECTION", "TRACKER", None):
            refused(box, a, w.video, 70, (1, 1, 50, 50), box_source=src,
                    contains="BOX_SOURCE_MUST_BE_A_HUMAN_ACTION")
        # a drag in source pixels: rounded to whole pixels, cut (and reported) at the frame edge
        assert H.box_from_drag([10.4, 50.6], [20.5, 80.2], 640, 360) == ([10, 20, 51, 80], False)
        assert H.box_from_drag([80, 30], [90, 40], 640, 360) == ([30, 40, 80, 90], False)
        assert H.box_from_drag([-7, 700], [-3, 400], 640, 360) == ([0, 0, 640, 360], True)
        assert H.box_from_drag([600, 650], [10, 20], 640, 360) == ([600, 10, 640, 20], True)
        w.store.close()


# ==================================================================== 2. frame and timestamp
def test_02_frame_and_timestamp_consistent():
    with tmpdir() as d:
        w = World(d)
        w.legend()
        a, v = w.svc("ann1"), w.video
        times = []
        for f, slot in ((0, "P1"), (1, "P2"), (20, "P3"), (95, "P4")):
            r = box(a, v, f, (10, 10, 60, 90), slot)
            assert r["reading"]["frame_index"] == f            # never shifted
            assert r["timestamp_s"] == v.time_of(f)
            assert r["time_source"] == "CONTAINER_PRESENTATION_TIMESTAMP"
            times.append(r["timestamp_s"])
        assert times == sorted(times) and len(set(times)) == 4
        assert abs(v.time_of(20) - 20 / 30.0) < 2e-3          # the demo is 30 fps
        # a supplied timestamp must be the frame's own; one frame off is refused
        ok = box(a, v, 30, (10, 10, 60, 90), timestamp_s=v.time_of(30))
        assert ok["timestamp_s"] == v.time_of(30)
        refused(box, a, v, 31, (10, 10, 60, 90), timestamp_s=v.time_of(32),
                contains="TIMESTAMP_DOES_NOT_MATCH_THE_FRAME")
        refused(box, a, v, 31, (10, 10, 60, 90), timestamp_s="0:01.033",
                contains="TIMESTAMP_DOES_NOT_MATCH")
        # a correction to another frame takes that frame's timestamp
        c = box(a, v, 41, (10, 10, 60, 90), annotation_id=ok["annotation_id"])
        assert c["reading"]["frame_index"] == 41 and c["timestamp_s"] == v.time_of(41)
        w.store.close()


# ==================================================================== 3. invalid boxes
def test_03_invalid_and_out_of_frame_boxes_rejected():
    with tmpdir() as d:
        w = World(d)
        w.legend()
        a, v = w.svc("ann1"), w.video
        n_rec, n_hist = len(w.store.records(H.ANNOTATION)), len(w.store.history())
        bad = [((-1, 0, 10, 10), "BOX_OUTSIDE_THE_FRAME"), ((0, 0, 641, 10), "OUTSIDE"),
               ((0, 0, 10, 361), "OUTSIDE"), ((630, 350, 700, 400), "OUTSIDE"),
               ((10, 10, 5, 20), "BOX_CORNERS_NOT_ORDERED"), ((10, 10, 10, 20), "NOT_ORDERED"),
               ((10, 30, 40, 30), "NOT_ORDERED"), ((10, 10, 12, 30), "BOX_SMALLER_THAN_4_PX"),
               ((10, 10, 40, 13), "SMALLER_THAN"), ((1.5, 2, 30, 40), "FOUR_INTEGER_PIXELS"),
               ((1, 2, 3), "FOUR_INTEGER"), ((True, 2, 30, 40), "FOUR_INTEGER"),
               (("1", "2", "30", "40"), "FOUR_INTEGER"), ((1, 2, 30, 40, 5), "FOUR_INTEGER")]
        for b, why in bad:
            refused(box, a, v, 20, b, contains=why)
        refused(a.save_annotation, v, frame_index=20, hitter_outcome=H.PERSON_BOX, box=None,
                box_source="HUMAN_DRAG", box_confirmed=True, player_slot="P1",
                contains="FOUR_INTEGER")
        for f in (-1, 96, 10 ** 6, "20", 20.0, True, None):
            refused(box, a, v, f, (10, 10, 60, 90), contains="FRAME_OUTSIDE_THE_VIDEO")
        refused(a.save_annotation, v, frame_index=20, hitter_outcome=H.NOT_VISIBLE,
                box=[10, 10, 60, 90], hitter_certainty=H.UNCERTAIN,
                uncertainty_reasons=["HITTER_OFF_FRAME"], contains="NOT_VISIBLE_TAKES_NO_BOX")
        refused(box, a, v, 20, (10, 10, 60, 90), hitter_outcome="MAYBE",
                contains="HITTER_OUTCOME_INVALID")
        # a record without its provenance is refused: no rights reference, no session
        real_rights = H.HitterTruthService._rights
        H.HitterTruthService._rights = lambda self, video, g: {
            **real_rights(self, video, g), "decision_entry_sha256": None}
        try:
            refused(box, a, v, 20, (10, 10, 60, 90),
                    contains="PROVENANCE_MISSING: rights_decision")
        finally:
            H.HitterTruthService._rights = real_rights
        real_check = w.gate.check

        def no_session(sha, path, uses=R.ANNOTATION_USES):
            g = real_check(sha, path, uses)
            g["candidate"].pop("session_id", None)
            return g
        w.gate.check = no_session
        try:
            refused(box, a, v, 20, (10, 10, 60, 90), contains="PROVENANCE_MISSING: session_id")
        finally:
            w.gate.check = real_check
        assert len(w.store.records(H.ANNOTATION)) == n_rec          # nothing was written
        assert len(w.store.history()) == n_hist
        assert "FRAME_SIZE_UNKNOWN" in H.box_problems([1, 1, 10, 10], None, None)
        assert "FRAME_SIZE_UNKNOWN" in H.box_problems([1, 1, 10, 10], 0, 360)
        assert H.box_problems([0, 0, 640, 360], 640, 360) == []
        assert H.box_problems([0, 0, 4, 4], 640, 360) == []
        w.store.close()


# ==================================================================== 4. match-local slots
def test_04_player_slots_match_local_and_consistent():
    with tmpdir() as d:
        w = World(d)
        v, adj, a, b = w.video, w.svc("adj1"), w.svc("ann1"), w.svc("ann2")
        refused(box, a, v, 20, (10, 10, 60, 90), contains="SLOT_LEGEND_NOT_SET")
        refused(a.set_legend, v, LEGEND, contains="ONLY_THE_ADJUDICATOR_SETS_THE_SLOT_LEGEND")
        refused(adj.set_legend, v, {k: LEGEND[k] for k in ("P1", "P2", "P3")},
                contains="LEGEND_NEEDS_A_DESCRIPTION_FOR_EACH_OF_P1_P4")
        refused(adj.set_legend, v, {**LEGEND, "P4": "   "}, contains="LEGEND_NEEDS")
        refused(adj.set_legend, v, {**LEGEND, "P5": "x"}, contains="LEGEND_NEEDS")
        refused(adj.set_legend, v, {**LEGEND, "P2": LEGEND["P1"].upper()},
                contains="LEGEND_DESCRIPTIONS_MUST_DIFFER")
        leg = w.legend()
        assert leg["match_group"] == "demo_match" and leg["slots"] == LEGEND
        assert leg["identity_assurance"] == H.IDENTITY_ASSURANCE
        # keyed by the match group, not the video: the same slots for the whole match
        assert w.store.get_record(H.LEGEND, "%s:demo_match" % H.PRACTICE)["slots"] == LEGEND
        # before any pass starts the adjudicator may revise it (audited)
        leg2 = adj.set_legend(v, {**LEGEND, "P1": "far court, left, white shirt"})
        assert leg2["_revision"] == 2
        ch = [h for h in w.store.history() if h["action"] == "HT_LEGEND_CHANGED"][0]
        assert ch["detail"]["changed"]["slots"][0]["P1"] == LEGEND["P1"]
        # both passes read the same legend
        assert a.legend(v)["slots"] == b.legend(v)["slots"] == leg2["slots"]
        box(a, v, 20, (10, 10, 60, 90), "P1")
        # locked once a pass has started: the slots cannot change meaning mid-match
        refused(adj.set_legend, v, LEGEND, contains="LEGEND_LOCKED")
        assert a.legend(v)["slots"] == leg2["slots"]
        for s in ("P5", "p1", "A", "", None, 1):
            refused(box, a, v, 30, (10, 10, 60, 90), slot=s, contains="PLAYER_SLOT_INVALID")
        w.store.close()


# ==================================================================== 5. unknown identity
def test_05_unknown_identity_and_reasons_preserved():
    with tmpdir() as d:
        w = World(d)
        w.legend()
        a, v = w.svc("ann1"), w.video
        refused(box, a, v, 20, (10, 10, 60, 90), slot=H.SLOT_UNKNOWN,
                contains="UNKNOWN_SLOT_NEEDS_UNCERTAIN_HITTER_AND_A_REASON")
        refused(box, a, v, 20, (10, 10, 60, 90), slot=H.SLOT_UNKNOWN,
                hitter_certainty=H.UNCERTAIN, uncertainty_reasons=["CONTACT_FRAME_UNCERTAIN"],
                contact_certainty=H.UNCERTAIN, contains="UNKNOWN_SLOT_NEEDS")
        r = box(a, v, 20, (10, 10, 60, 90), slot=H.SLOT_UNKNOWN, hitter_certainty=H.UNCERTAIN,
                uncertainty_reasons=["TRACK_SWITCH_SUSPECTED", "PLAYERS_OVERLAP"],
                note="the far pair cross at the net")
        assert r["reading"]["player_slot"] == H.SLOT_UNKNOWN
        assert r["reading"]["uncertainty_reasons"] == ["TRACK_SWITCH_SUSPECTED",
                                                       "PLAYERS_OVERLAP"]
        assert r["reading"]["note"] == "the far pair cross at the net"
        assert r["reading"]["hitter_certainty"] == H.UNCERTAIN
        assert r["reading"]["contact_certainty"] == H.CERTAIN       # the two are kept apart
        # UNSURE and NOT_VISIBLE need a hitter reason, take no slot, and are uncertain
        refused(a.save_annotation, v, frame_index=30, hitter_outcome=H.UNSURE,
                hitter_certainty=H.UNCERTAIN, contains="UNSURE_NEEDS_A_HITTER_REASON")
        refused(a.save_annotation, v, frame_index=30, hitter_outcome=H.UNSURE, player_slot="P1",
                hitter_certainty=H.UNCERTAIN, uncertainty_reasons=["PLAYERS_OVERLAP"],
                contains="UNSURE_HITTER_TAKES_NO_SLOT")
        refused(a.save_annotation, v, frame_index=30, hitter_outcome=H.UNSURE,
                uncertainty_reasons=["PLAYERS_OVERLAP"],
                contains="AN_UNIDENTIFIED_HITTER_IS_UNCERTAIN")
        refused(a.save_annotation, v, frame_index=30, hitter_outcome=H.NOT_VISIBLE,
                player_slot="P2", hitter_certainty=H.UNCERTAIN,
                uncertainty_reasons=["HITTER_OFF_FRAME"], contains="NOT_VISIBLE_TAKES_NO_SLOT")
        refused(a.save_annotation, v, frame_index=30, hitter_outcome=H.NOT_VISIBLE,
                hitter_certainty=H.UNCERTAIN, contains="NOT_VISIBLE_NEEDS_A_HITTER_REASON")
        nv = a.save_annotation(v, frame_index=30, hitter_outcome=H.NOT_VISIBLE,
                               hitter_certainty=H.UNCERTAIN,
                               uncertainty_reasons=["HITTER_OFF_FRAME"], note="behind the net")
        assert nv["reading"]["uncertainty_reasons"] == ["HITTER_OFF_FRAME"]
        # contact certainty and its reason
        refused(box, a, v, 40, (10, 10, 60, 90), contact_certainty=H.UNCERTAIN,
                contains="UNCERTAIN_CONTACT_NEEDS_CONTACT_FRAME_UNCERTAIN")
        c = box(a, v, 40, (10, 10, 60, 90), "P2", contact_certainty=H.UNCERTAIN,
                uncertainty_reasons=["CONTACT_FRAME_UNCERTAIN"])
        assert (c["reading"]["contact_certainty"], c["reading"]["hitter_certainty"]) == \
            (H.UNCERTAIN, H.CERTAIN)
        refused(box, a, v, 50, (10, 10, 60, 90), hitter_certainty=H.UNCERTAIN,
                uncertainty_reasons=["CONTACT_FRAME_UNCERTAIN"], contact_certainty=H.UNCERTAIN,
                contains="UNCERTAIN_HITTER_NEEDS_A_HITTER_REASON")
        for reasons in (["BLURRY"], ["PLAYERS_OVERLAP", "PLAYERS_OVERLAP"], "PLAYERS_OVERLAP"):
            refused(box, a, v, 50, (10, 10, 60, 90), hitter_certainty=H.UNCERTAIN,
                    uncertainty_reasons=reasons, contains="REASONS_INVALID")
        refused(box, a, v, 50, (10, 10, 60, 90), note="x" * (H.MAX_NOTE + 1),
                contains="NOTE_INVALID")
        refused(box, a, v, 50, (10, 10, 60, 90), hitter_certainty="SURE",
                contains="CERTAINTY_INVALID")
        # the reasons are the frozen protocol's condition vocabulary, word for word, and cover
        # the brief's six: hidden player, overlap, partner collision, ambiguous side, unclear
        # contact, suspected identity switch
        from src.stroke_doubles import court_side_validation as CSV
        assert tuple(H.REASONS) == tuple(CSV.CONDITIONS)
        assert set(H.REASON_TEXT) == set(H.REASONS)
        for need in ("HITTER_WRIST_HIDDEN", "PLAYERS_OVERLAP", "PARTNER_COLLISION",
                     "NET_LINE_AMBIGUOUS", "CONTACT_FRAME_UNCERTAIN", "TRACK_SWITCH_SUSPECTED"):
            assert need in H.REASONS
        assert "CONTACT_FRAME_UNCERTAIN" not in H.HITTER_REASONS
        w.store.close()


# ==================================================================== 6. pass isolation
def test_06_passes_cannot_read_each_other():
    with tmpdir() as d:
        w = World(d, annotators=("ann1", "ann2", "ann3"))       # ann3 also holds PASS_1
        w.legend()
        v, a, b, c, adj = w.video, w.svc("ann1"), w.svc("ann2"), w.svc("ann3"), w.svc("adj1")
        a1 = box(a, v, 20, (233, 61, 271, 139), note="ZEBRA-ann1-note")
        aid = a1["annotation_id"]
        mp = b.my_pass(v)
        assert mp == {"pass": "B", "status": "NOT_STARTED", "annotations": []}
        assert b.my_annotations(v) == []
        msgs = [refused(b.save_annotation, v, annotation_id=aid, frame_index=20,
                        hitter_outcome=H.PERSON_BOX, box=[1, 1, 50, 50],
                        box_source="HUMAN_DRAG", box_confirmed=True, player_slot="P2",
                        contains="NO_SUCH_ANNOTATION_IN_YOUR_PASS"),
                refused(b.withdraw_annotation, v, aid, "mine now", contains="NO_SUCH"),
                refused(b.comparison, v, contains="ONLY_THE_ADJUDICATOR"),
                refused(b.adjudications, v, contains="ONLY_THE_ADJUDICATOR"),
                refused(b.ground_truth_document, v, contains="ONLY_THE_ADJUDICATOR"),
                refused(adj.comparison, v, contains="BOTH_PASSES_MUST_BE_SUBMITTED_FIRST"),
                refused(c.my_annotations, v, contains="PASS_A_BELONGS_TO_ANOTHER_ANNOTATOR"),
                refused(box, c, v, 30, (1, 1, 50, 50), contains="PASS_A_BELONGS")]
        assert b.history(v) == []
        # no prefill or inheritance: pass B's record holds only what pass B entered
        b1 = box(b, v, 20, (300, 70, 340, 150), "P2")
        assert b1["reading"]["box"] == [300, 70, 340, 150] and b1["reading"]["note"] == ""
        assert b1["reading"]["player_slot"] == "P2" and b1["annotation_id"] != aid
        b.submit_pass(v, True)
        # pass B submitted first: it still cannot see pass A, and A cannot see B
        assert [x["annotation_id"] for x in b.my_annotations(v)] == [b1["annotation_id"]]
        assert [x["annotation_id"] for x in a.my_annotations(v)] == [aid]
        assert all(h["actor"] == "ann2" for h in b.history(v))
        assert all(h["actor"] == "ann1" for h in a.history(v))
        msgs.append(refused(adj.comparison, v, contains="BOTH_PASSES_MUST_BE_SUBMITTED"))
        # the adjudicator's history hides pass records until both passes are submitted
        hist = adj.history(v)
        for h in hist:
            if h["action"].startswith(("HT_ANNOTATION", "HT_PASS")):
                assert set(h["detail"]) == {"redacted"} and h["event_id"] is None, h
        # no refusal or history carries the other pass's content (the rows' own chain hashes
        # are left out: random hex would match digits by chance)
        rows = [{k: h[k] for k in ("actor", "action", "event_id", "detail")}
                for h in hist + b.history(v)]
        blob = json.dumps(msgs) + json.dumps(rows)
        for leak in ("ZEBRA", aid, "[233, 61, 271, 139]"):
            assert leak not in blob, leak
        assert not [r for r in rows if r["actor"] == "ann1" and r["detail"].get("redacted")
                    is None], "pass A's actions are shown unredacted"
        w.store.close()


# ==================================================================== 7. no predictions
ISOLATION = r'''
import gc, json, os, shutil, sys, tempfile
d = tempfile.mkdtemp(prefix="fpa_ht_iso_")
os.environ["BADMINTON_AUDIT_ANCHOR_DIR"] = os.path.join(d, "anchors")
try:
    from four_player_annotation import demo as D, hitter_truth as H, settings as S
    from four_player_annotation import store as ST
    cfg = json.load(open(S.CONFIG_PATH, encoding="utf-8"))
    cfg.update(store_path=os.path.join(d, "real", "annotations.sqlite"),
               owner_candidates_path=os.path.join(d, "none.json"),
               uploads_dir=os.path.join(d, "uploads"), export_root=os.path.join(d, "exp"))
    with open(os.path.join(d, "cfg.json"), "w", encoding="utf-8") as fh:
        json.dump(cfg, fh)
    os.environ[S.CONFIG_ENV] = os.path.join(d, "cfg.json")
    os.environ[D.DEMO_DIR_ENV] = os.path.join(d, "demo")
    w = D.build()
    gate = D.gate_for(w)
    v, _ = H.open_video(w["video_path"], gate, H.PRACTICE)
    st_ = ST.Store(H.store_path_for(cfg["store_path"], H.PRACTICE, w["base"]), ST.SYNTHETIC)
    H.HitterTruthService(st_, gate, "adj1", H.PRACTICE).set_legend(
        v, {"P1": "a", "P2": "b", "P3": "c", "P4": "d"})
    st_.close()
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(sys.argv[1], default_timeout=240)
    at.run()
    at.selectbox(key="ht_video_choice").set_value(%r).run()
    at.button(key="ht_check").click().run()
    at.text_input(key="ht_actor").input("ann1").run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.get("plotly_chart"), "the frame was not shown"
    bad = sorted(m for m in sys.modules if m.split(".")[0] in (
        "torch", "tensorflow", "keras", "ultralytics", "mmpose") or m.startswith(%r))
    print("MODULES", json.dumps(bad))
finally:
    import streamlit as st
    st.cache_resource.clear()
    gc.collect()
    shutil.rmtree(d, ignore_errors=True)
''' % (DEMO_LABEL, FORBIDDEN_MODULES)


def test_07_no_access_to_predictions_trackers_references_or_anchors():
    # (a) the page and its data layer load nothing model-derived: the page runs a pass in a
    # fresh process, which then lists every module it loaded
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", ISOLATION,
                        os.path.join(APP_DIR, "hitter_truth_app.py")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=600, env={**os.environ, "PYTHONIOENCODING": "utf-8",
                                         "PYTHONPATH": os.pathsep.join(
                                             [os.path.dirname(APP_DIR), ROOT])})
    line = [x for x in r.stdout.splitlines() if x.startswith("MODULES ")]
    assert r.returncode == 0 and line, (r.stdout[-400:], r.stderr[-800:])
    assert json.loads(line[0][8:]) == [], line
    # (b) the source imports none of them either
    imp = re.compile(r"^\s*(from|import)\s+([\w.]+)(\s+import\s+([\w, ]+))?", re.M)
    for f in ("hitter_truth.py", "hitter_truth_app.py"):
        src = open(os.path.join(APP_DIR, f), encoding="utf-8").read()
        for m in imp.finditer(src):
            mods = [m.group(2)] + (["%s.%s" % (m.group(2), x.strip().split(" ")[0])
                                    for x in m.group(4).split(",")] if m.group(4) else [])
            for mod in mods:
                assert not mod.startswith(FORBIDDEN_MODULES) and mod.split(".")[0] not in (
                    "torch", "ultralytics", "requests", "urllib", "socket"), (f, mod)
    # (c) the API has no way in for a prediction
    with tmpdir() as d:
        w = World(d)
        w.legend()
        a, v = w.svc("ann1"), w.video
        for fn in (H.HitterTruthService.save_annotation, H.HitterTruthService.adjudicate,
                   H.HitterTruthService.__init__, H.open_video):
            for p in inspect.signature(fn).parameters:
                assert not PREDICTION_KEY.search(p), (fn.__name__, p)
        for extra in ({"track_id": 3}, {"predicted_slot": "P1"}, {"candidate": "x"},
                      {"reference_label": "smash"}):
            try:
                box(a, v, 20, (10, 10, 60, 90), **extra)
                raise AssertionError("accepted %s" % extra)
            except TypeError:
                pass
        # (d) a full round's records hold no prediction-like field, anywhere
        two_passes(w)
        adj = w.svc("adj1")
        items = by_frame(adj.comparison(v)["items"])
        refused(adj.adjudicate, v, items[20]["item_key"], "RESOLVED", "x",
                final={**items[20]["pass_a"]["reading"], "track_id": 2},
                contains="UNKNOWN_FIELDS_IN_FINAL_READING: track_id")
        adj.adjudicate(v, items[20]["item_key"], "CONFIRMED_AGREEMENT", "same box", choose="A")
        for kind in H.KINDS:
            for rec in w.store.records(kind):
                assert_no_prediction_keys(rec)
        assert_no_prediction_keys(adj.comparison(v))
        assert_no_prediction_keys(adj.ground_truth_document(v)["document"])
        assert_no_prediction_keys([h["detail"] for h in w.store.history()])
        w.store.close()


def test_07b_workflow_opens_no_ai_reference_anchor_or_experiment_file():
    """Every file a full round opens: only the world's governance records, its video, the
    project's config files and code. No AI output (the demo world HAS some, next door), dataset,
    reference, anchor, experiment or diagnostic file - and nothing is written in the repo."""
    root = os.path.normcase(os.path.abspath(ROOT))
    seen, armed = [], [False]

    def hook(event, args):
        if not armed[0] or event not in ("open", "sqlite3.connect") or not args or \
                not isinstance(args[0], (str, bytes, os.PathLike)):
            return
        p = os.path.normcase(os.path.abspath(os.fsdecode(args[0])))
        mode = args[1] if event == "open" and len(args) > 1 else None
        writing = event == "open" and isinstance(mode, str) and any(c in mode for c in "wax+")
        seen.append((p, writing))
    sys.addaudithook(hook)
    with tmpdir() as d:
        w = World(d)
        base = os.path.normcase(os.path.abspath(w.w["base"]))
        assert os.path.isdir(w.w["analysis_dir"])        # the AI outputs exist, next door
        armed[0] = True
        try:
            w2v, _ = H.open_video(w.w["video_path"], w.gate, H.PRACTICE)
            w.legend()
            two_passes(w)
            adj = w.svc("adj1")
            for it in adj.comparison(w.video)["items"]:
                adj.adjudicate(w.video, it["item_key"], "UNRESOLVED_DISAGREEMENT", "test")
            adj.ground_truth_document(w.video)
            w.svc("ann1").history(w.video)
            w.svc("ann2").readiness(w.video)
            w2v.frame(20)
        finally:
            armed[0] = False                     # an audit hook cannot be removed; disarmed
        w.store.close()
    store_dir = os.path.normcase(os.path.abspath(d))
    bad = []
    for p, writing in seen:
        if p.endswith((".py", ".pyc", ".pyd", ".dll")) or "__pycache__" in p or \
                os.sep + ".venv" in p:
            continue
        if p.startswith(base):
            rel = p[len(base) + 1:]
            if not (rel.startswith("governance" + os.sep) or rel in (
                    "owner_candidates.json", "synthetic_demo.mp4")):
                bad.append(p)
        elif p.startswith(root):
            if writing or not (p.startswith(os.path.join(root, "config") + os.sep) and
                               p.endswith(".json")):
                bad.append(p)
        elif p.startswith(store_dir):
            if os.path.basename(p) not in (H.PRACTICE_STORE_FILE,
                                           H.PRACTICE_STORE_FILE + "-journal"):
                bad.append(p)
    assert bad == [], bad[:5]
    assert any(p.endswith("synthetic_demo.mp4") for p, _ in seen)        # the hook was live


# ==================================================================== 8. adjudication
def test_08_adjudicator_sees_both_passes_never_predictions_nothing_automatic():
    with tmpdir() as d:
        w = World(d)
        w.legend()
        v, adj, a, b = w.video, w.svc("adj1"), w.svc("ann1"), w.svc("ann2")
        two_passes(w, submit=False)
        refused(adj.comparison, v, contains="BOTH_PASSES_MUST_BE_SUBMITTED_FIRST")
        a.submit_pass(v, True)
        refused(adj.comparison, v, contains="BOTH_PASSES_MUST_BE_SUBMITTED_FIRST")
        b.submit_pass(v, True)
        for p in (a, b):
            refused(p.comparison, v, contains="ONLY_THE_ADJUDICATOR")
            refused(p.adjudicate, v, "x", "RESOLVED", "x", contains="ONLY_THE_ADJUDICATOR")
        c = adj.comparison(v)
        assert c["pass_annotators"] == {"A": "ann1", "B": "ann2"}
        assert c["tolerance_frames"] == H.tolerance_frames(v.meta["fps"]) == 5
        it = by_frame(c["items"])
        assert sorted(it) == [20, 47, 74, 90]
        assert it[20]["disagreements"] == [] and it[20]["box_iou"] == 1.0
        assert set(it[47]["disagreements"]) == {"CONTACT_TIMING", "HITTER_OUTCOME", "HITTER_BOX",
                                               "PLAYER_SLOT", "UNCERTAINTY_REASONS",
                                               "CERTAINTY"}
        assert it[47]["frame_difference"] == 1
        assert it[74]["disagreements"] == ["CONTACT_FOUND_BY_ONE_PASS_ONLY"] and \
            it[74]["pass_b"] is None
        assert it[90]["pass_a"] is None and it[90]["pass_b"]["reading"]["player_slot"] == "P3"
        # both passes, complete, side by side
        assert it[47]["pass_a"]["reading"]["note"] == "far pair overlaps"
        assert it[47]["pass_b"]["reading"]["box"] == [370, 60, 410, 140]
        for x in c["items"]:
            assert set(x) == {"item_key", "frame_index", "pass_a", "pass_b", "disagreements",
                              "frame_difference", "box_iou"}
        # nothing is resolved automatically, not even an exact agreement
        assert adj.adjudications(v) == []
        k20, k47, k74, k90 = (it[f]["item_key"] for f in (20, 47, 74, 90))
        refused(adj.adjudicate, v, k20, "CONFIRMED_AGREEMENT", "agree",
                contains="CONFIRMED_AGREEMENT_NEEDS_A_CHOSEN_PASS")
        refused(adj.adjudicate, v, k47, "CONFIRMED_AGREEMENT", "agree", choose="A",
                contains="THE_PASSES_DISAGREE")
        refused(adj.adjudicate, v, k20, "CONFIRMED_AGREEMENT", "  ", choose="A",
                contains="A_RATIONALE_IS_REQUIRED")
        refused(adj.adjudicate, v, k20, "MAJORITY", "x", contains="OUTCOME_MUST_BE_ONE_OF")
        refused(adj.adjudicate, v, "pair:nope", "RESOLVED", "x", choose="A",
                contains="NO_SUCH_ITEM")
        r20 = adj.adjudicate(v, k20, "CONFIRMED_AGREEMENT", "both drew the far-left player",
                             choose="A")
        assert r20["final_reading"] == it[20]["pass_a"]["reading"]
        assert r20["resolved_automatically"] is False and r20["adjudicator_id"] == "adj1"
        assert r20["pass_a"] == it[20]["pass_a"] and r20["pass_b"] == it[20]["pass_b"]
        assert r20["schema_version"] == H.SCHEMA_VERSION and r20["adjudicated_at"]
        assert r20["final_timestamp_s"] == v.time_of(20)
        final = {"frame_index": 48, "hitter_outcome": H.PERSON_BOX, "box": [372, 61, 409, 139],
                 "box_source": "HUMAN_TYPED", "box_confirmed": True, "player_slot": "P2",
                 "contact_certainty": H.CERTAIN, "hitter_certainty": H.CERTAIN,
                 "uncertainty_reasons": [], "note": "far right player hits"}
        refused(adj.adjudicate, v, k47, "RESOLVED", "x",
                contains="RESOLVED_NEEDS_EITHER_A_CHOSEN_PASS_OR_YOUR_OWN_READING")
        refused(adj.adjudicate, v, k47, "RESOLVED", "x", choose="B", final=final,
                contains="RESOLVED_NEEDS_EITHER")
        refused(adj.adjudicate, v, k47, "RESOLVED", "x", final={**final, "box": [372, 61, 900,
                                                                               139]},
                contains="INVALID_FINAL_READING: BOX_OUTSIDE_THE_FRAME")
        refused(adj.adjudicate, v, k47, "RESOLVED", "x", final={**final, "box_confirmed": False},
                contains="CONFIRM_THE_BOX")
        refused(adj.adjudicate, v, k47, "RESOLVED", "x", final={**final, "frame_index": 20},
                contains="ANOTHER_ADJUDICATED_CONTACT_ALREADY_HAS_THIS_FRAME")
        refused(adj.adjudicate, v, k74, "RESOLVED", "x", choose="B",
                contains="THAT_PASS_HAS_NO_READING_FOR_THIS_ITEM")
        r47 = adj.adjudicate(v, k47, "RESOLVED", "B's frame and player are right", final=final)
        assert r47["final_reading"] == final and r47["final_timestamp_s"] == v.time_of(48)
        refused(adj.adjudicate, v, k74, "NOT_A_CONTACT", "x", choose="A",
                contains="NO_READING_IS_RECORDED_WITH_NOT_A_CONTACT")
        r74 = adj.adjudicate(v, k74, "NOT_A_CONTACT", "the shuttle is not touched here")
        assert r74["final_reading"] is None
        r90 = adj.adjudicate(v, k90, "UNRESOLVED_DISAGREEMENT", "cannot tell from this angle")
        assert r90["final_reading"] is None and r90["pass_b"] == it[90]["pass_b"]
        # a decision can be revisited; the earlier one stays in the history
        refused(adj.adjudicate, v, k90, "RESOLVED", "on review", choose="B",
                expected_revision=7, contains="RECORD_CHANGED_SINCE_IT_WAS_READ")
        r90b = adj.adjudicate(v, k90, "RESOLVED", "on review the near-left player", choose="B",
                              expected_revision=1)
        assert r90b["_revision"] == 2
        h = [x for x in w.store.history() if x["action"] == "HT_READJUDICATED"][0]
        assert h["detail"]["changed"]["outcome"] == ["UNRESOLVED_DISAGREEMENT", "RESOLVED"]
        # the document: agreement and resolutions as boxes, NOT_A_CONTACT left out
        doc = adj.ground_truth_document(v)
        contacts = doc["document"]["sessions"][0]["contacts"]
        assert [x["frame"] for x in contacts] == [20, 48, 90]
        assert contacts[0]["hitter"] == {"kind": "PERSON_BOX", "box": [230, 60, 270, 140],
                                         "player_slot": "P1"}
        assert contacts[1]["adjudication"] == "RESOLVED" and contacts[1]["hitter"]["box"] == \
            [372, 61, 409, 139]
        assert doc["excluded"] == {"not_a_contact": 1} and doc["evaluation_ready"] is False
        # a final box whose player the adjudicator cannot name is exported as UNSURE, no box
        r74b = adj.adjudicate(v, k74, "RESOLVED", "a contact, but which far player?",
                              expected_revision=1,
                              final={**final, "frame_index": 74, "player_slot": H.SLOT_UNKNOWN,
                                     "hitter_certainty": H.UNCERTAIN,
                                     "uncertainty_reasons": ["PLAYERS_OVERLAP"]})
        assert r74b["final_reading"]["box"] == [372, 61, 409, 139]
        c74 = [x for x in adj.ground_truth_document(v)["document"]["sessions"][0]["contacts"]
               if x["frame"] == 74]
        assert c74 and c74[0]["hitter"] == {"kind": "UNSURE"}
        assert c74[0]["conditions"] == ["PLAYERS_OVERLAP"]
        # the pairwise rules on their own: boxes agree at IoU >= 0.5, any frame gap is timing
        assert H.iou([0, 0, 10, 10], [0, 0, 10, 10]) == 1.0
        assert abs(H.iou([0, 0, 10, 10], [5, 5, 15, 15]) - 25 / 175) < 1e-9
        assert H.iou([0, 0, 10, 10], [20, 20, 30, 30]) == 0.0 and H.iou(None, [0, 0, 1, 1]) == 0
        base = it[20]["pass_a"]

        def pair(box_b, frame_b=20):
            y = json.loads(json.dumps(base))
            y["annotation_id"] = "other"
            y["reading"].update(box=box_b, frame_index=frame_b)
            return H.HitterTruthService._item(base, y, 5)
        assert pair([230, 60, 270, 140])["disagreements"] == []
        assert pair([235, 65, 275, 145])["disagreements"] == []               # IoU 0.70
        assert pair([240, 70, 280, 150])["disagreements"] == ["HITTER_BOX"]   # IoU 0.49
        assert pair([250, 80, 290, 160])["disagreements"] == ["HITTER_BOX"]   # IoU 0.23
        assert pair([230, 60, 270, 140], 21)["disagreements"] == ["CONTACT_TIMING"]
        w.store.close()


# ==================================================================== 9. corrections
def test_09_corrections_preserve_originals_and_history():
    with tmpdir() as d:
        w = World(d)
        w.legend()
        a, v = w.svc("ann1"), w.video
        r = box(a, v, 20, (230, 60, 270, 140), "P1", note="first look")
        aid = r["annotation_id"]
        c = box(a, v, 21, (232, 62, 268, 138), "P2", note="corrected", annotation_id=aid,
                expected_revision=1)
        assert c["_revision"] == 2 and c["created_at"] == r["created_at"]
        assert c["reading"]["frame_index"] == 21 and c["timestamp_s"] == v.time_of(21)
        hist = w.store.history(aid)
        assert [h["action"] for h in hist] == ["HT_ANNOTATION_CREATED", "HT_ANNOTATION_CORRECTED"]
        assert hist[0]["detail"]["after"]["reading"]["box"] == [230, 60, 270, 140]
        before, after = hist[1]["detail"]["changed"]["reading"]
        assert before["box"] == [230, 60, 270, 140] and before["note"] == "first look"
        assert before["player_slot"] == "P1" and after["player_slot"] == "P2"
        assert after["box"] == [232, 62, 268, 138]
        refused(box, a, v, 22, (1, 1, 50, 50), annotation_id=aid, expected_revision=1,
                contains="RECORD_CHANGED_SINCE_IT_WAS_READ")
        refused(box, a, v, 21, (1, 1, 50, 50), "P3", contains="DUPLICATE_CONTACT_FRAME_IN_THIS_PASS")
        refused(a.withdraw_annotation, v, aid, "  ", contains="A_WITHDRAWAL_NEEDS_A_NOTE")
        wd = a.withdraw_annotation(v, aid, "not a contact, a feint")
        assert wd["status"] == H.WITHDRAWN and wd["reading"] == c["reading"]   # kept
        assert w.store.history(aid)[-1]["action"] == "HT_ANNOTATION_WITHDRAWN"
        refused(box, a, v, 23, (1, 1, 50, 50), annotation_id=aid,
                contains="ONLY_A_DRAFT_ANNOTATION_CAN_BE_CORRECTED")
        refused(a.withdraw_annotation, v, aid, "again", contains="ONLY_A_DRAFT")
        n = box(a, v, 21, (232, 62, 268, 138), "P2")       # the frame is free again
        refused(a.submit_pass, v, False, contains="CONFIRM_THE_PASS_IS_COMPLETE")
        sub = a.submit_pass(v, True)
        assert sub["status"] == H.SUBMITTED and sub["contacts"] == 1
        assert w.store.get_record(H.ANNOTATION, n["annotation_id"])["status"] == H.SUBMITTED
        assert w.store.get_record(H.ANNOTATION, aid)["status"] == H.WITHDRAWN
        refused(box, a, v, 30, (1, 1, 50, 50), contains="PASS_ALREADY_SUBMITTED")
        refused(box, a, v, 30, (1, 1, 50, 50), annotation_id=n["annotation_id"],
                contains="PASS_ALREADY_SUBMITTED")
        refused(a.withdraw_annotation, v, n["annotation_id"], "x", contains="ONLY_A_DRAFT")
        refused(a.submit_pass, v, True, contains="PASS_ALREADY_SUBMITTED")
        refused(w.svc("ann2").submit_pass, v, True, contains="NOTHING_ANNOTATED_IN_THIS_PASS")
        # an event id is unique: the store refuses a second record under the same id
        try:
            w.store.insert_record(H.ANNOTATION, n["annotation_id"], v.sha256, {"x": 1}, "ann1",
                                  "HT_ANNOTATION_CREATED", "2026-10-24T00:00:00+00:00")
            raise AssertionError("a duplicate event id was stored")
        except ST.StoreError as exc:
            assert "DUPLICATE_RECORD" in str(exc)
        # the history is hash-chained and append-only
        assert w.store.verify_chain() == []
        for sql in ("UPDATE audit SET actor='x'", "DELETE FROM audit"):
            try:
                w.store._db.execute(sql)
                raise AssertionError("the audit history accepted: " + sql)
            except sqlite3.DatabaseError as exc:
                assert "append-only" in str(exc)
        w.store.close()


# ==================================================================== 10. unauthorized people
def test_10_unauthorized_people_cannot_annotate_or_adjudicate():
    with tmpdir() as d:
        w = World(d)
        v = w.video
        for rid, why in (("", "NO_IDENTITY_GIVEN"), ("   ", "NO_IDENTITY_GIVEN"),
                         ("nobody", "NOT_ASSIGNED_TO_THIS_VIDEO"), ("rev1", "NOT_ASSIGNED"),
                         ("own1", "NOT_ASSIGNED"), ("ann3", "NOT_ASSIGNED"),
                         ("ADJ1", "NOT_ASSIGNED"), ("adj1 ", None)):
            s = w.svc(rid)
            if why is None:                      # surrounding blanks are not a new identity
                assert s.role(v) == H.ADJUDICATOR
                continue
            refused(s.role, v, contains=why)
            refused(s.set_legend, v, LEGEND, contains=why)
            refused(box, s, v, 20, (10, 10, 60, 90), contains=why)
            refused(s.comparison, v, contains=why)
            refused(s.adjudicate, v, "x", "RESOLVED", "x", contains=why)
            refused(s.history, v, contains=why)
        w.legend()
        assert w.store.records(H.ANNOTATION) == []
        rec = box(w.svc("ann1"), v, 20, (10, 10, 60, 90))
        assert rec["identity_assurance"] == H.IDENTITY_ASSURANCE == \
            "LEDGER_AUTHORIZED_TYPED_ID_NOT_AUTHENTICATED"
        assert w.store.get_record(H.SUBMISSION, "%s:A" % v.sha256)["identity_assurance"] == \
            H.IDENTITY_ASSURANCE
        # a person holding BOTH pass permissions cannot do an independent pass
        real_person = w.gate.person
        w.gate.person = lambda rid, perm: (True, "OK") if rid == "ann2" else real_person(rid, perm)
        try:
            refused(w.svc("ann2").role, v, contains="HOLDS_BOTH_PASS_PERMISSIONS")
        finally:
            w.gate.person = real_person
        # an assigned annotator whose pass permission is gone (revoked in the ledger)
        w.gate.person = lambda rid, perm: (False, "REVOKED") if rid == "ann2" else \
            real_person(rid, perm)
        try:
            refused(w.svc("ann2").role, v, contains="NO_PASS_PERMISSION_IN_THE_LEDGER")
            refused(box, w.svc("ann2"), v, 20, (10, 10, 60, 90), contains="NO_PASS_PERMISSION")
        finally:
            w.gate.person = real_person
        # an adjudicator without the permission, or assigned as an annotator too, is refused
        w.gate.person = lambda rid, perm: (False, "NOT_GRANTED") if rid == "adj1" else \
            real_person(rid, perm)
        try:
            refused(w.svc("adj1").role, v, contains="NO_ADJUDICATION_PERMISSION")
            refused(w.svc("adj1").comparison, v, contains="NO_ADJUDICATION_PERMISSION")
        finally:
            w.gate.person = real_person
        # the adjudicator listed as an annotator too: refused here even if a gate let it pass
        real_check = w.gate.check

        def both(sha, path, uses=R.ANNOTATION_USES):
            g = real_check(sha, path, uses)
            g["candidate"]["reviewers"]["annotators"] = ["ann1", "ann2", "adj1"]
            return g
        w.gate.check = both
        try:
            refused(w.svc("adj1").role, v, contains="ASSIGNED_AS_BOTH_ANNOTATOR_AND_ADJUDICATOR")
        finally:
            w.gate.check = real_check
        w.store.close()
    with tmpdir() as d:
        # ... and the project gate already refuses such a video before anything opens
        refused(World, d, annotators=("ann1", "adj1"), contains="REVIEWERS_NOT_DISTINCT")
    with tmpdir() as d:
        # nobody holds any permission in this world's ledger
        try:
            w = World(d, grants=False)
        except H.HitterRefused:
            pass                       # the gate itself refuses: nothing can be annotated
        else:
            refused(w.svc("ann1").role, w.video, contains="NO_PASS_PERMISSION_IN_THE_LEDGER")
            refused(w.svc("adj1").role, w.video, contains="NO_ADJUDICATION_PERMISSION")
            w.store.close()


# ==================================================================== 11. refused before decoding
@contextlib.contextmanager
def no_decoding():
    """Every decoder entry point the video reader uses raises (and is counted) while active."""
    from src.contact_events import timebase as TB
    calls, saved = [], {n: getattr(TB, n) for n in ("probe", "frame_table", "exact_frame")}

    def trap(name):
        def f(*a, **k):
            calls.append(name)
            raise AssertionError("DECODER CALLED: " + name)
        return f
    for n in saved:
        setattr(TB, n, trap(n))
    try:
        yield calls
    finally:
        for n, fn in saved.items():
            setattr(TB, n, fn)


def test_11_rights_blocked_footage_refused_before_decoding():
    with tmpdir() as d:
        worlds = {"rejected": dict(rights_decision="REJECTED"),
                  "licence_blocked": dict(rights_decision="LICENSE_BLOCKED"),
                  "needs_evidence": dict(rights_decision="NEEDS_MORE_EVIDENCE"),
                  "no_decision": dict(rights_decision=None),
                  "consent_withdrawn": dict(consent_status="WITHDRAWN"),
                  "no_owner_list": dict(owner_list=False)}
        built = {k: D.build(os.path.join(d, k), fresh=True, **kw) for k, kw in worlds.items()}
        ok = D.build(os.path.join(d, "ok"), fresh=True)
        other = os.path.join(d, "other_bytes.mp4")
        with open(ok["video_path"], "rb") as fh:
            data = bytearray(fh.read())
        data[-5] ^= 0xFF
        with open(other, "wb") as fh:
            fh.write(bytes(data))
        with no_decoding() as calls:
            for k, w in built.items():
                refused(H.open_video, w["video_path"], D.gate_for(w), H.PRACTICE,
                        contains="VIDEO_NOT_CLEARED_FOR_PRACTICE_ONLY")
            # the demo gate clears its own bytes only; other bytes, even one byte different
            refused(H.open_video, other, D.gate_for(ok), H.PRACTICE,
                    contains=D.SCOPE_REASON)
            # cleared for annotation is not cleared for ground truth
            refused(H.open_video, ok["video_path"], D.gate_for(ok), H.GROUND_TRUTH,
                    contains="THE_DEMO_GATE_CANNOT_CLEAR_GROUND_TRUTH")
            plain = R.RightsGate(ok["paths"], ok["owner_candidates_path"],
                                 os.path.join(ok["base"], "uploads"))
            msg = refused(H.open_video, ok["video_path"], plain, H.GROUND_TRUTH,
                          contains="VIDEO_NOT_CLEARED_FOR_GROUND_TRUTH")
            assert "NO_PARTITION_ASSIGNED" in msg and "evaluation" in msg
            # the root cause, pinned (reports/GOVERNANCE_READINESS_REPORT.md): an owner list
            # cannot designate held-out footage - the gate never copies a `partition` from it,
            # and no project record assigns one. Changing that is a deliberate owner decision.
            owners = json.load(open(ok["owner_candidates_path"], encoding="utf-8"))
            owners["candidates"][0]["partition"] = "HELDOUT"
            with open(ok["owner_candidates_path"], "w", encoding="utf-8") as fh:
                json.dump(owners, fh)
            g_eval = plain.check(ok["sha256"], ok["video_path"], H.GT_USES)
            assert "partition" not in g_eval["candidate"], g_eval["candidate"]
            assert "NO_PARTITION_ASSIGNED" in g_eval["reasons"]
            # the PROJECT's records: bytes they do not know are refused
            refused(H.open_video, other, R.RightsGate(), H.GROUND_TRUTH,
                    contains="VIDEO_NOT_CLEARED_FOR_GROUND_TRUTH")
            refused(H.open_video, other, R.RightsGate(), H.PRACTICE,
                    contains="VIDEO_NOT_CLEARED")
            # and the reader itself refuses a refused gate result before it decodes anything
            g = D.gate_for(built["rejected"]).check(built["rejected"]["sha256"],
                                                    built["rejected"]["video_path"])
            try:
                V.Video(built["rejected"]["video_path"], g)
                raise AssertionError("the reader opened a refused video")
            except V.AccessRefused:
                pass
        assert calls == [], calls


# ==================================================================== 12. changed fingerprint
def test_12_changed_fingerprint_invalidates_the_authorization():
    with tmpdir() as d:
        w = World(d)
        w.legend()
        a, adj, v, path = w.svc("ann1"), w.svc("adj1"), w.video, w.w["video_path"]
        box(a, v, 20, (10, 10, 60, 90))
        n = len(w.store.history())
        with open(path, "ab") as fh:              # (a) bytes appended
            fh.write(b"\0")
        for call in (a.my_annotations, a.my_pass, a.history, adj.legend, adj.comparison,
                     a.readiness):
            refused(call, v, contains="FILE_CHANGED_SINCE_IT_WAS_AUTHORIZED")
        refused(box, a, v, 30, (10, 10, 60, 90), contains="FILE_CHANGED_SINCE_IT_WAS_AUTHORIZED")
        with no_decoding() as calls:
            refused(H.open_video, path, w.gate, H.PRACTICE, contains=D.SCOPE_REASON)
        assert calls == []
        with open(path, "r+b") as fh:             # (b) the exact bytes again: authorized again
            fh.truncate(os.path.getsize(path) - 1)
        assert len(a.my_annotations(v)) == 1
        # (c) changed in place with size and mtime restored: a cached hash would not notice,
        # every write re-reads the bytes (and from then on every read refuses too)
        aid = a.my_annotations(v)[0]["annotation_id"]
        st_ = os.stat(path)
        with open(path, "r+b") as fh:
            fh.seek(-10, os.SEEK_END)
            b = fh.read(1)
            fh.seek(-10, os.SEEK_END)
            fh.write(bytes([b[0] ^ 0xFF]))
        os.utime(path, ns=(st_.st_atime_ns, st_.st_mtime_ns))
        assert R.fingerprint(path) == v.sha256                    # the cache is fooled
        refused(box, a, v, 30, (10, 10, 60, 90), contains="FILE_CHANGED_SINCE_IT_WAS_AUTHORIZED")
        refused(a.withdraw_annotation, v, aid, "x", contains="FILE_CHANGED")
        refused(a.submit_pass, v, True, contains="FILE_CHANGED")
        refused(a.my_annotations, v, contains="FILE_CHANGED")         # detected once: sticks
        refused(adj.set_legend, v, LEGEND, contains="FILE_CHANGED")
        assert len(w.store.history()) == n
        w.store.close()
    with tmpdir() as d:
        # opening re-reads the bytes too: a cache fooled by restored size and mtime opens nothing
        w = World(d)
        path = w.w["video_path"]
        st_ = os.stat(path)
        with open(path, "r+b") as fh:
            fh.seek(-10, os.SEEK_END)
            b = fh.read(1)
            fh.seek(-10, os.SEEK_END)
            fh.write(bytes([b[0] ^ 0xFF]))
        os.utime(path, ns=(st_.st_atime_ns, st_.st_mtime_ns))
        with no_decoding() as calls:
            refused(H.open_video, path, w.gate, H.PRACTICE, contains=D.SCOPE_REASON)
        assert calls == []
        w.store.close()


def test_12b_a_withdrawn_authorization_takes_effect_at_once():
    with tmpdir() as d:
        w = World(d)
        w.legend()
        a, adj, v = w.svc("ann1"), w.svc("adj1"), w.video
        box(a, v, 20, (10, 10, 60, 90))
        # a participant withdraws consent (the consent record's own mechanism) after the video
        # was opened: every read and write refuses from the next call on
        p = w.w["paths"]["consent"]
        doc = json.load(open(p, encoding="utf-8"))
        doc["declarations"][0]["consent_status"] = "WITHDRAWN"
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        for call in (a.my_annotations, a.my_pass, a.history, adj.legend, a.readiness):
            refused(call, v, contains="VIDEO_NOT_CLEARED_FOR_PRACTICE_ONLY")
        refused(box, a, v, 30, (10, 10, 60, 90), contains="VIDEO_NOT_CLEARED")
        refused(a.submit_pass, v, True, contains="VIDEO_NOT_CLEARED")
        w.store.close()


# ==================================================================== 13. demo is practice only
def test_13_demo_output_cannot_become_ground_truth():
    with tmpdir() as d:
        w = World(d)
        w.legend()
        two_passes(w)
        adj, v = w.svc("adj1"), w.video
        assert {r["purpose"] for r in w.store.records(H.ANNOTATION)} == {H.PRACTICE}
        for it in adj.comparison(v)["items"]:
            adj.adjudicate(v, it["item_key"], "UNRESOLVED_DISAGREEMENT", "practice")
        ready = adj.readiness(v)
        assert ready["status"] == "NOT_READY" and ready["evaluation_ready"] is False
        assert "SYNTHETIC_PRACTICE_NEVER_GROUND_TRUTH" in ready["reasons"]
        doc = adj.ground_truth_document(v)
        assert doc["document"]["purpose"] == H.PRACTICE and doc["evaluation_ready"] is False
        probs = frozen_gt_problems(doc["document"], "f" * 64)
        assert "NOT_LABELLED_UNDER_THE_FROZEN_PROTOCOL" in probs
        assert "sessions[0]:NOT_HELDOUT" in probs
        # no combination turns the demo into ground truth
        refused(H.HitterTruthService, w.store, w.gate, "ann1", H.GROUND_TRUTH,
                contains="GROUND_TRUTH_NEEDS_A_REAL_STORE_AND_THE_PROJECT_GATE")
        real = opened(ST.Store(os.path.join(d, "gt", H.STORE_FILE), ST.REAL))
        refused(H.HitterTruthService, real, w.gate, "ann1", H.GROUND_TRUTH,
                contains="GROUND_TRUTH_NEEDS_A_REAL_STORE_AND_THE_PROJECT_GATE")
        refused(H.HitterTruthService, real, w.gate, "ann1", H.PRACTICE,
                contains="PRACTICE_NEEDS_A_SYNTHETIC_STORE")
        refused(H.HitterTruthService, w.store, w.gate, "ann1", "EVALUATION",
                contains="UNKNOWN_PURPOSE")
        refused(H.open_video, w.w["video_path"], w.gate, H.GROUND_TRUTH,
                contains="THE_DEMO_GATE_CANNOT_CLEAR_GROUND_TRUTH")
        # even a gate that clears every ground-truth use cannot make synthetic footage truth
        full = D.build(os.path.join(d, "full"), fresh=True, permitted_uses=H.GT_USES,
                       training_consented=True)
        g = HeldoutTestGate(full["paths"], full["owner_candidates_path"],
                            os.path.join(full["base"], "uploads"))
        g.source = None                          # keep the records' own SYNTHETIC_DEMO source
        assert g.check(full["sha256"], full["video_path"], H.GT_USES)["verdict"] == R.PASS
        refused(H.open_video, full["video_path"], g, H.GROUND_TRUTH,
                contains="SYNTHETIC_FOOTAGE_IS_NEVER_GROUND_TRUTH")
        # the practice store never opens as a real store, and no other store is accepted
        try:
            ST.Store(os.path.join(d, H.PRACTICE_STORE_FILE), ST.REAL)
            raise AssertionError("the practice store opened as REAL")
        except ST.StoreError:
            pass
        other = opened(ST.Store(os.path.join(d, "annotations.sqlite"), ST.SYNTHETIC))
        refused(H.HitterTruthService, other, w.gate, "ann1", H.PRACTICE,
                contains="NOT_A_HITTER_GROUND_TRUTH_STORE")
        # the practice store lives in the demo world, never beside the project's stores
        p = H.store_path_for(CFG["store_path"], H.PRACTICE, w.w["base"])
        assert os.path.dirname(p) == w.w["base"]
        gt = H.store_path_for(CFG["store_path"], H.GROUND_TRUTH)
        assert os.path.basename(gt) == H.STORE_FILE and gt != CFG["store_path"]
        for s in (real, other, w.store):
            s.close()


# ==================================================================== 14. blindness persists
def _app(tmp: str):
    from streamlit.testing.v1 import AppTest
    cfg = json.load(open(S.CONFIG_PATH, encoding="utf-8"))
    cfg.update(store_path=os.path.join(tmp, "real", "annotations.sqlite"),
               export_root=os.path.join(tmp, "real_exports"),
               owner_candidates_path=os.path.join(tmp, "no_owner_list.json"),
               uploads_dir=os.path.join(tmp, "uploads"))
    p = os.path.join(tmp, "cfg.json")
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh)
    os.environ[S.CONFIG_ENV] = p
    os.environ[D.DEMO_DIR_ENV] = os.path.join(tmp, "demo")
    return AppTest.from_file(os.path.join(APP_DIR, "hitter_truth_app.py"), default_timeout=240)


@contextlib.contextmanager
def app_env(tmp: str):
    import streamlit as st
    try:
        yield
    finally:
        os.environ.pop(S.CONFIG_ENV, None)
        os.environ.pop(D.DEMO_DIR_ENV, None)
        st.cache_resource.clear()
        gc.collect()


def _ok(at):
    assert not at.exception, [e.value for e in at.exception]


def _page_text(at) -> str:
    parts = []
    for kind in ("markdown", "caption", "info", "error", "success", "warning", "text", "title",
                 "subheader", "header", "code", "json", "table", "dataframe"):
        for e in at.get(kind):
            parts.append(str(getattr(e, "value", "")))
    for e in at.get("plotly_chart"):
        parts.append(json.dumps(_shapes(e)))
    return "\n".join(parts)


def _shapes(chart):
    spec = json.loads(chart.proto.spec)
    return (spec.get("layout") or {}).get("shapes") or []


def _click(at, label: str):
    hits = [b for b in at.button if b.label == label]
    assert hits, (label, [b.label for b in at.button])
    hits[0].click().run()
    _ok(at)


def _open(at, actor: str):
    at.run()
    at.selectbox(key="ht_video_choice").set_value(DEMO_LABEL).run()
    at.button(key="ht_check").click().run()
    at.text_input(key="ht_actor").input(actor).run()
    _ok(at)


def _as(at, actor: str):
    at.text_input(key="ht_actor").input(actor).run()
    _ok(at)


def _page_save(at, frame, b=None, outcome="PERSON_BOX", slot="P1", note="", reasons=(),
               cc="CERTAIN", hc="CERTAIN", confirm=True, label="Save contact at this frame"):
    at.session_state["ht_frame"] = frame
    at.run()
    if b:
        for k, x in zip(BOX_KEYS, b):
            at.number_input(key=k).set_value(x)
        at.run()
    at.radio(key="ht_outcome").set_value(outcome)
    at.selectbox(key="ht_slot").set_value(slot)
    at.radio(key="ht_cc").set_value(cc)
    at.radio(key="ht_hc").set_value(hc)
    if reasons:
        at.multiselect(key="ht_reasons").set_value(list(reasons))
    if note:
        at.text_area(key="ht_note").input(note)
    if confirm:
        at.checkbox(key="ht_confirm").check()
    _click(at, label)


def _legend_on_page(at):
    for s in ("P1", "P2", "P3", "P4"):
        at.text_input(key="ht_leg_%s" % s).input(LEGEND[s])
    _click(at, "Set the slot legend")


def _service_for_page(tmp: str, actor: str):
    w = D.build(os.path.join(tmp, "demo"))
    gate = D.gate_for(w)
    v, _ = H.open_video(w["video_path"], gate, H.PRACTICE)
    store = opened(ST.Store(os.path.join(w["base"], H.PRACTICE_STORE_FILE), ST.SYNTHETIC))
    return H.HitterTruthService(store, gate, actor, H.PRACTICE), v, store


def test_14_blindness_persists_through_reloads_errors_exports_and_direct_access():
    with tmpdir() as d, app_env(d):
        at = _app(d)
        _open(at, "adj1")
        _legend_on_page(at)
        _as(at, "ann1")
        _page_save(at, 20, (233, 61, 271, 139), note="ZEBRA-ann1-note")
        assert any("Saved (frame 20)" in s.value for s in at.success)
        svc, v, store = _service_for_page(d, "ann1")
        aid = svc.my_annotations(v)[0]["annotation_id"]
        assert svc.my_annotations(v)[0]["reading"]["box_source"] == "HUMAN_TYPED"
        # an unsaved box is in this session's inputs ...
        at.session_state["ht_frame"] = 30
        at.run()
        for k, x in zip(BOX_KEYS, (301, 71, 341, 151)):
            at.number_input(key=k).set_value(x)
        at.run()
        assert at.session_state["ht_x1"] == 301
        # ... and gone the moment another identity uses the same browser session: the inputs
        # are written back to empty (not just forgotten) and the chart is a new one
        gen = at.session_state["ht_gen"]
        _as(at, "ann2")
        state = at.session_state.filtered_state
        assert all(k in state and state[k] is None for k in BOX_KEYS), \
            {k: state.get(k) for k in BOX_KEYS}
        assert at.session_state["ht_gen"] > gen
        assert not [k for k in state if str(k).startswith("ht_plot_%d_" % gen)]
        # written, so the browser empties the fields too (see test 16)
        assert all(at.number_input(key=k).proto.set_value for k in BOX_KEYS)
        blob = json.dumps({k: str(x) for k, x in state.items()})
        for leak in ("ZEBRA", aid):
            assert leak not in blob, leak
        assert not [k for k in state if k in ("ht_drag_box", "ht_box_frame", "ht_edit",
                                              "ht_last_drag")], sorted(state)
        at.session_state["ht_frame"] = 20
        at.run()
        text = _page_text(at)
        for leak in ("ZEBRA", aid, "your box"):
            assert leak not in text, leak
        assert all(s.get("x0") != 233 for c in at.get("plotly_chart") for s in _shapes(c))
        # an error on pass B's side shows nothing of pass A
        _page_save(at, 20, (300, 70, 340, 150), slot="P2", confirm=False)
        assert any("CONFIRM_THE_BOX" in e.value for e in at.error)
        assert "ZEBRA" not in _page_text(at) and aid not in _page_text(at)
        # a reload (a new session) as pass B: still nothing of pass A, no export
        at2 = _app(d)
        _open(at2, "ann2")
        at2.session_state["ht_frame"] = 20
        at2.run()
        text = _page_text(at2)
        assert "ZEBRA" not in text and aid not in text
        assert not at2.get("download_button")
        assert all(s.get("x0") != 233 for c in at2.get("plotly_chart") for s in _shapes(c))
        # the adjudicator: no comparison and no export before both passes are submitted
        at3 = _app(d)
        _open(at3, "adj1")
        assert "ZEBRA" not in _page_text(at3) and not at3.get("download_button")
        assert any("Comparison not available yet" in i.value for i in at3.info)
        # direct access to the data layer, as pass B: the same rules
        b = H.HitterTruthService(store, svc.gate, "ann2", H.PRACTICE)
        assert all(r["annotator_id"] == "ann2" for r in b.my_annotations(v))
        refused(b.ground_truth_document, v, contains="ONLY_THE_ADJUDICATOR")
        refused(b.comparison, v, contains="ONLY_THE_ADJUDICATOR")
        assert "ZEBRA" not in json.dumps(b.history(v)) + json.dumps(b.readiness(v))
        store.close()


# ==================================================================== 15. never evaluation-ready
def test_15_never_evaluation_ready_without_the_separate_approvals():
    gt_store = H.store_path_for(CFG["store_path"], H.GROUND_TRUTH)
    existed = os.path.exists(gt_store)
    with tmpdir() as d:
        w = World(d, H.GROUND_TRUTH)
        assert w.g["verdict"] == R.PASS and set(H.GT_USES) <= set(w.g["uses"])
        w.legend()
        two_passes(w)
        adj, v = w.svc("adj1"), w.video
        it = by_frame(adj.comparison(v)["items"])
        adj.adjudicate(v, it[20]["item_key"], "CONFIRMED_AGREEMENT", "agree", choose="B")
        adj.adjudicate(v, it[47]["item_key"], "RESOLVED", "B is right", choose="B")
        adj.adjudicate(v, it[74]["item_key"], "NOT_A_CONTACT", "no touch")
        adj.adjudicate(v, it[90]["item_key"], "UNRESOLVED_DISAGREEMENT", "unclear")
        assert {r["purpose"] for r in w.store.records(H.ANNOTATION)} == {H.GROUND_TRUTH}
        perception = {"path": "records/frozen.jsonl", "sha256": "a" * 64}
        ready = adj.readiness(v, perception)
        assert ready["status"] == "NOT_READY" and ready["evaluation_ready"] is False
        joined = " | ".join(ready["reasons"])
        for need in ("IDENTITY_NOT_AUTHENTICATED", "HELDOUT_REGISTRATION_MISSING",
                     "PRIOR_DATA_USE_NOT_CHECKED_HERE"):
            assert need in joined, need
        for gone in ("SYNTHETIC_PRACTICE", "PASS_A_NOT_SUBMITTED", "ITEMS_NOT_ADJUDICATED",
                     "RIGHTS_NOT_CLEARED", "PERCEPTION_RECORDS_NOT_FROZEN"):
            assert gone not in joined, gone
        doc = adj.ground_truth_document(v, perception)
        assert doc["evaluation_ready"] is False
        s = doc["document"]["sessions"][0]
        assert s["partition"] == "UNREGISTERED" and doc["document"]["protocol_sha256"] is None
        assert s["annotators"] == {"pass_1": "ann1", "pass_2": "ann2", "adjudicator": "adj1"}
        assert s["permissions"]["consent_ref"] and s["permissions"]["rights_decision_ref"]
        assert [c["frame"] for c in s["contacts"]] == [20, 48, 90]
        assert s["contacts"][2]["hitter"] == {"kind": "UNSURE"}         # unresolved: nobody
        # the frozen protocol's own check: well formed, refused ONLY for not being registered
        probs = frozen_gt_problems(doc["document"], "f" * 64)
        assert sorted(probs) == ["NOT_LABELLED_UNDER_THE_FROZEN_PROTOCOL",
                                 "sessions[0]:NOT_HELDOUT"], probs
        # the label-file hashes are the records' own content
        recs = [r for r in w.store.records(H.ANNOTATION) if r["pass"] == "A"]
        assert s["label_files"]["pass_1_sha256"] == hashlib.sha256(H._canon(
            [{k: x for k, x in r.items() if k != "_revision"} for r in recs]).encode()
        ).hexdigest()
        # there is no way to register, approve, freeze, enable or promote anything here
        names = dir(H) + dir(H.HitterTruthService)
        assert [n for n in names if re.search(r"regist|approv|freeze|enable|release|promot|"
                                              r"evaluate", n, re.I)] == []
        w.store.close()
    # no ground-truth record was created in the project
    assert os.path.exists(gt_store) == existed


# ==================================================================== 16. the page, practice
def test_16_page_runs_a_full_practice_round_on_the_demo():
    with tmpdir() as d, app_env(d):
        at = _app(d)
        at.run()
        _ok(at)
        assert any("PRACTICE ONLY" in e.value for e in at.error)          # the banner
        _open(at, "ann1")
        assert any("not described yet" in i.value for i in at.info)       # legend first
        assert not at.get("plotly_chart")
        _as(at, "adj1")
        _legend_on_page(at)
        assert "far court, left, red shirt" in _page_text(at)
        _as(at, "ann1")
        assert at.get("plotly_chart")                                    # the frame
        # a box belongs to the frame it was drawn on: moving on clears it
        at.session_state["ht_frame"] = 40
        at.run()
        for k, x in zip(BOX_KEYS, (10, 10, 60, 90)):
            at.number_input(key=k).set_value(x)
        at.run()
        assert at.session_state["ht_x1"] == 10
        gen = at.session_state["ht_gen"]
        _click(at, "+1")
        assert at.session_state["ht_frame"] == 41
        assert all(at.session_state.filtered_state.get(k) is None for k in BOX_KEYS)
        assert at.session_state["ht_gen"] > gen         # the abandoned drag cannot come back
        gen = at.session_state["ht_gen"]
        _page_save(at, 20, (230, 60, 270, 140))
        # after a save every input is written back to empty and the chart is new. "Written"
        # matters: Streamlit sends a written value to the browser (set_value); a merely removed
        # key leaves the browser showing, and later re-sending, the old value
        st_ = at.session_state.filtered_state
        assert {k: st_.get(k) for k in BOX_KEYS + ("ht_outcome", "ht_slot", "ht_cc", "ht_hc",
                                                   "ht_confirm", "ht_note", "ht_reasons")} == {
            **{k: None for k in BOX_KEYS}, "ht_outcome": None, "ht_slot": None, "ht_cc": None,
            "ht_hc": None, "ht_confirm": False, "ht_note": "", "ht_reasons": []}, st_
        assert at.session_state["ht_gen"] > gen
        pushed = [at.number_input(key=k) for k in BOX_KEYS] + [
            at.radio(key="ht_outcome"), at.radio(key="ht_cc"), at.radio(key="ht_hc"),
            at.selectbox(key="ht_slot"), at.checkbox(key="ht_confirm"),
            at.text_area(key="ht_note"), at.multiselect(key="ht_reasons")]
        assert all(w.proto.set_value for w in pushed), [w.key for w in pushed
                                                         if not w.proto.set_value]
        _page_save(at, 47, None, outcome="UNSURE", slot="UNKNOWN", hc="UNCERTAIN",
                   reasons=["PLAYERS_OVERLAP"], confirm=False)
        svc, v, store = _service_for_page(d, "ann1")
        mine = sorted(svc.my_annotations(v), key=lambda r: r["reading"]["frame_index"])
        assert [r["reading"]["frame_index"] for r in mine] == [20, 47]
        assert mine[0]["reading"]["box"] == [230, 60, 270, 140]
        assert mine[0]["timestamp_s"] == v.time_of(20)
        # correct the first one through the page: the box moves, the history keeps the original
        _click_key(at, "ht_fix_%s" % mine[0]["annotation_id"])
        assert at.session_state["ht_x1"] == 230 and at.session_state["ht_frame"] == 20
        at.number_input(key="ht_x1").set_value(228)
        at.run()
        at.checkbox(key="ht_confirm").check()
        _click(at, "Save correction")
        fixed = store.get_record(H.ANNOTATION, mine[0]["annotation_id"])
        assert fixed["reading"]["box"] == [228, 60, 270, 140] and fixed["_revision"] == 2
        at.checkbox(key="ht_submit_ok").check().run()
        _click(at, "Submit pass A (final)")
        assert any("submitted and final" in s.value for s in at.success)
        _as(at, "ann2")
        _page_save(at, 21, (229, 59, 271, 141))
        at.checkbox(key="ht_submit_ok").check().run()
        _click(at, "Submit pass B (final)")
        _as(at, "adj1")
        adj = H.HitterTruthService(store, svc.gate, "adj1", H.PRACTICE)
        items = by_frame(adj.comparison(v)["items"])
        at.selectbox(key="ht_item").set_value(items[20]["item_key"]).run()
        _ok(at)
        assert "Pass A" in _page_text(at) and "Pass B" in _page_text(at)
        at.radio(key="ht_adj_outcome").set_value("RESOLVED")
        at.radio(key="ht_adj_choose").set_value("B")
        at.text_area(key="ht_adj_rationale").input("pass B's frame shows the racket contact")
        _click(at, "Record decision")
        done = adj.adjudications(v)
        assert len(done) == 1 and done[0]["chosen_pass"] == "B" and \
            done[0]["final_reading"]["frame_index"] == 21
        assert done[0]["adjudicator_id"] == "adj1" and done[0]["rationale"]
        at.selectbox(key="ht_item").set_value(items[47]["item_key"]).run()
        at.radio(key="ht_adj_outcome").set_value("NOT_A_CONTACT")
        at.text_area(key="ht_adj_rationale").input("no contact")
        _click(at, "Record decision")
        dl = at.get("download_button")
        assert dl and "PRACTICE ONLY" in dl[0].proto.label
        assert "NOT_READY" in _page_text(at)
        assert store.verify_chain() == []
        store.close()
        # nothing was written beside the project's stores
        assert not os.path.exists(os.path.join(d, "real"))


def _click_key(at, key: str):
    at.button(key=key).click().run()
    _ok(at)


def test_17_page_refuses_footage_the_gate_does_not_clear_before_decoding():
    with tmpdir() as d, app_env(d):
        other = D.build(os.path.join(d, "other_world"))
        at = _app(d)
        at.run()
        at.radio(key="ht_mode").set_value("Ground truth (project data, rights-gated)").run()
        _ok(at)
        assert not any("PRACTICE ONLY" in e.value for e in at.error)
        at.selectbox(key="ht_video_choice").set_value("Other file...").run()
        at.text_input(key="ht_other_path").input(other["video_path"]).run()
        at.text_input(key="ht_actor").input("ann1").run()
        with no_decoding() as calls:
            at.button(key="ht_check").click().run()
            _ok(at)
            at.run()
        assert calls == []
        assert any("REFUSED before decoding" in e.value for e in at.error), \
            [e.value for e in at.error]
        assert not at.get("plotly_chart")
        assert not os.path.exists(os.path.join(d, "real"))        # no store was even created


# ==================================================================== 18. repository isolation
def test_18_repository_isolation_and_frozen_protocol_untouched():
    # (that the page never names or loads either attribution rule or the evaluator is test 7's
    # module check plus the project's own name scans over this folder; repeating those names
    # here would make this file one of their hits)
    outside = re.compile(r"\bhitter_truth(_app)?\b")
    hits = []
    for top in ("src", "streamlit_app", "scripts", "player_tracking", "tests", "config"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [x for x in dn if x != "__pycache__"]
            for f in fn:
                if f.endswith((".py", ".json", ".yaml", ".yml")) and outside.search(
                        open(os.path.join(dp, f), encoding="utf-8", errors="ignore").read()):
                    hits.append(os.path.relpath(os.path.join(dp, f), ROOT))
    assert hits == [], hits
    assert not os.path.exists(os.path.join(APP_DIR, "pages"))
    from src.eval import rally_corpus as RC
    scan = RC.scan_for_rally_labels(APP_DIR)
    assert scan["candidate_count"] == 0, scan["candidates"]
    # the frozen protocol still verifies (nothing it hashes was touched)
    from src.stroke_doubles import court_side_validation as CSV
    assert CSV.verify_freeze() == []


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items()
                  if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    only = sys.argv[1:]
    for name, fn in _all():
        if only and not any(o in name for o in only):
            continue
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}", flush=True)
        except Exception as exc:                                          # noqa: BLE001
            import traceback
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}", flush=True)
            if os.environ.get("FPA_TRACE"):
                traceback.print_exc(limit=8)
            if os.environ.get("FPA_FAILFAST"):     # the mutation check: one failure is a kill
                break
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)
