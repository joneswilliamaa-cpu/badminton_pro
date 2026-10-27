"""
Blind annotation app reliability (player identity V5.1 brief, section 27): a video-decoder crash
must not lose saved annotations, and the reviewer resumes where they were.

  r01  real decoder: serialised reads from many threads never crash and agree with serial reads
  r02  decoder failures: re-open, then the nearest readable frame (reported), then UNREADABLE
  r03  write-ahead journal: a save cut before / after the store write is UNCOMMITTED / RECOVERED
  r04  a crash mid-write (truncated last line): labels intact, explicit backed-up repair
  r05  checkpoint: position + unsaved form, atomic, a damaged checkpoint is ignored
  r06  a process killed right after the store write: the label is in the store and recovered
  r07  supervisor: restarts after a crash, logs every exit, gives up on a crash loop
  r08  the app stays blind, isolated (one page) and writes labels only through the contract
  r09  the live app renders, checkpoints into the configured place and resumes from it
All stores, journals and checkpoints here are temporary: the real annotation store is never
written.
"""
from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import threading

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.external_validation import annotation as A               # noqa: E402
from src.external_validation import annotation_safety as S        # noqa: E402
from src.external_validation import common as K                   # noqa: E402
from _runner import main                                           # noqa: E402

TEST_REG = [{"reviewer_id": "TEST_REVIEWER_NOT_A_PERSON", "status": "ACTIVE",
             "scope": ["external_validation_annotation"]}]
RID = "TEST_REVIEWER_NOT_A_PERSON"
VIDEO = os.path.join(ROOT, "outputs", "uploads", "a7fda09d8f8d02b9a6f1b23f9626a12e.mp4")
APP = os.path.join(ROOT, "streamlit_app", "external_validation_annotation_app.py")


def _record(store, frame, label="REVIEW_REQUIRED"):
    old = A.LOCKED_DIR
    A.LOCKED_DIR = os.path.join(os.path.dirname(store), "locked")
    try:
        return A.record("EV-T09", frame, 25.0, "far", label, "LOW", RID, "test",
                        store=store, registry=TEST_REG)
    finally:
        A.LOCKED_DIR = old


# ======================================================================= decoding
def test_r01_real_decoder_serialised_reads_from_many_threads():
    if not os.path.exists(VIDEO):
        return
    with tempfile.TemporaryDirectory() as d:
        r = S.SafeVideoReader(VIDEO, log_path=os.path.join(d, "dec.jsonl"))
        frames = [3, 40, 7, 90, 15, 60, 3, 25]
        serial = {f: r.read(f) for f in frames}
        assert all(v[2] == S.OK and v[1] == f for f, v in serial.items()), \
            {f: v[2] for f, v in serial.items()}
        got, errors = {}, []

        def worker(fs):
            try:
                for f in fs:
                    got.setdefault(f, []).append(r.read(f))
            except Exception as exc:                                     # noqa: BLE001
                errors.append(exc)
        ts = [threading.Thread(target=worker, args=(frames,)) for _ in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert not errors, errors
        for f, rows in got.items():
            for img, g, st in rows:
                assert st == S.OK and g == f
                assert np.array_equal(img, serial[f][0]), f"frame {f} differs under threads"
    assert os.environ.get("OPENCV_FFMPEG_CAPTURE_OPTIONS"), "frame threading must be off"


class FakeCap:
    """Fails on `bad` frames always and on `flaky` frames until re-opened once."""

    def __init__(self, bad, flaky, opened):
        self.bad, self.flaky, self.f = set(bad), flaky, 0
        opened.append(self)

    def set(self, prop, f):
        self.f = int(f)

    def read(self):
        if self.f in self.bad or (self.f in self.flaky and len(self.flaky_opened) == 1):
            return False, None
        return True, np.full((4, 4, 3), self.f % 255, np.uint8)

    def release(self):
        pass


def test_r02_reopen_then_nearest_safe_frame_then_unreadable():
    opened = []

    def factory(path, bad=frozenset(range(100, 103)) | frozenset(range(300, 330))):
        c = FakeCap(bad, {50}, opened)
        c.flaky_opened = opened
        return c
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "dec.jsonl")
        r = S.SafeVideoReader("x.mp4", search=5, capture_factory=factory, log_path=log)
        img, g, st = r.read(50)
        assert st == S.OK_AFTER_REOPEN and g == 50 and len(opened) == 2
        img, g, st = r.read(101)
        assert st == S.NEAREST_SAFE_FRAME and g in (99, 103) and img is not None
        img, g, st = r.read(310)
        assert st == S.UNREADABLE and img is None and g is None
        kinds = [json.loads(x)["kind"] for x in open(log, encoding="utf-8")]
        assert "READ_FAILED" in kinds and "NEAREST_SAFE_FRAME" in kinds and "UNREADABLE" in kinds


# ======================================================================= journal / store
def test_r03_write_ahead_journal_recovers_or_reports_never_writes():
    with tempfile.TemporaryDirectory() as d:
        store, jr = os.path.join(d, "gt.jsonl"), os.path.join(d, "journal")
        p = {"kind": "record", "video": "EV-T09", "frame": 10, "label": "REVIEW_REQUIRED",
             "reviewer": RID, "event_id": A.event_id("EV-T09", 10, "far")}
        t1 = S.begin(RID, p, root=jr)                    # crash BEFORE the store write
        pend = S.recover(RID, store=store, root=jr)
        assert [x["status"] for x in pend] == ["UNCOMMITTED"] and pend[0]["txn"] == t1
        assert not os.path.exists(store), "recovery must never write a label itself"
        S.dismiss(RID, t1, root=jr)
        assert S.recover(RID, store=store, root=jr) == []
        p2 = dict(p, frame=20, event_id=A.event_id("EV-T09", 20, "far"))
        S.begin(RID, p2, root=jr)                        # crash AFTER the write, before COMMIT
        _record(store, 20)
        pend = S.recover(RID, store=store, root=jr)
        assert [x["status"] for x in pend] == ["RECOVERED"]
        assert S.recover(RID, store=store, root=jr) == [], "a recovered save is closed"
        p3 = dict(p, frame=30, event_id=A.event_id("EV-T09", 30, "far"))
        t3 = S.begin(RID, p3, root=jr)
        rec = _record(store, 30)
        S.durable(store)
        S.commit(RID, t3, rec["event_id"], root=jr)
        assert S.recover(RID, store=store, root=jr) == []
        # an interrupted WITHDRAWAL is recognised as such
        tw = S.begin(RID, {"kind": "withdraw", "event_id": rec["event_id"], "reviewer": RID},
                     root=jr)
        A.withdraw(rec["event_id"], RID, "test", store=store, registry=TEST_REG)
        assert [x["status"] for x in S.recover(RID, store=store, root=jr)] == ["RECOVERED"]
        assert tw


def test_r04_crash_mid_write_keeps_every_label_and_repair_is_explicit():
    with tempfile.TemporaryDirectory() as d:
        store = os.path.join(d, "gt.jsonl")
        for f in (10, 20, 30):
            _record(store, f)
        before = A.ground_truth(store)
        with open(store, "ab") as fh:                    # the process died mid-line
            fh.write(b'{"schema": "x", "validation_video_id": "EV-T09", "event_id": "EV-T')
        try:
            K.jl(store)
            raise AssertionError("the strict reader should refuse a truncated line")
        except json.JSONDecodeError:
            pass
        good, bad = S.read_store(store)
        assert len(good) == 3 and len(bad) == 1 and bad[0]["last_line"]
        assert sorted(r["event_id"] for r in S.latest_per_event(good)) == \
            sorted(r["event_id"] for r in before), "a damaged line must not hide labels"
        rep = S.repair_store(store)
        assert rep["status"] == "REPAIRED" and rep["records"] == 3 and rep["quarantined"] == 1
        assert os.path.exists(rep["backup"]) and os.path.exists(store + ".quarantine.jsonl")
        assert len(K.jl(store)) == 3 and len(A.ground_truth(store)) == 3
        assert S.repair_store(store)["status"] == "NOTHING_TO_REPAIR"


def test_r05_checkpoint_is_atomic_and_a_damaged_one_is_ignored():
    with tempfile.TemporaryDirectory() as d:
        st = {"video": "EV-A01", "frame": 1234, "candidate_index": 3,
              "draft": {"d_label": "Smash", "d_notes": "half typed"}}
        S.save_checkpoint(RID, st, root=d)
        got = S.load_checkpoint(RID, root=d)
        assert got["frame"] == 1234 and got["draft"]["d_notes"] == "half typed"
        assert not [p for p in os.listdir(d) if p.endswith(".part")]

        errors = []

        def w(i):
            try:
                S.save_checkpoint(RID, dict(st, frame=i), root=d)
            except Exception as exc:                                     # noqa: BLE001
                errors.append(exc)
        ts = [threading.Thread(target=w, args=(i,)) for i in range(20)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert not errors, errors[:2]
        assert isinstance(S.load_checkpoint(RID, root=d).get("frame"), int)
        assert not [p for p in os.listdir(d) if p.endswith(".part")], "no temp file survives"
        path = os.path.join(d, os.listdir(d)[0])
        open(path, "w").write("{half a fi")
        assert S.load_checkpoint(RID, root=d) == {}


def test_r06_a_killed_process_after_the_write_loses_nothing():
    with tempfile.TemporaryDirectory() as d:
        store, jr = os.path.join(d, "gt.jsonl"), os.path.join(d, "journal")
        code = (
            "import sys, os\n"
            f"sys.path.insert(0, {ROOT!r})\n"
            "from src.external_validation import annotation as A, annotation_safety as S\n"
            f"A.LOCKED_DIR = {os.path.join(d, 'locked')!r}\n"
            f"reg = {TEST_REG!r}\n"
            f"p = {{'kind': 'record', 'video': 'EV-T09', 'frame': 77, 'label': 'Smash',"
            f" 'reviewer': {RID!r}, 'event_id': A.event_id('EV-T09', 77, 'far')}}\n"
            f"t = S.begin({RID!r}, p, root={jr!r})\n"
            f"A.record('EV-T09', 77, 25.0, 'far', 'Smash', 'HIGH', {RID!r}, '', "
            f"store={store!r}, registry=reg)\n"
            "os._exit(134)\n")                         # dies like the decoder abort, no COMMIT
        rc = subprocess.call([sys.executable, "-c", code])
        assert rc == 134
        assert [r["event_id"] for r in A.ground_truth(store)] == [A.event_id("EV-T09", 77,
                                                                              "far")]
        assert [x["status"] for x in S.recover(RID, store=store, root=jr)] == ["RECOVERED"]


def test_r07_supervisor_restarts_logs_and_stops_a_crash_loop():
    spec = __import__("importlib.util").util.spec_from_file_location(
        "sup", os.path.join(ROOT, "scripts", "run_annotation_app_supervised.py"))
    sup = __import__("importlib.util").util.module_from_spec(spec)
    spec.loader.exec_module(sup)
    with tempfile.TemporaryDirectory() as d:
        exits, log = os.path.join(d, "exits.jsonl"), os.path.join(d, "app.log")
        open(log, "w").write("Assertion fctx->async_lock failed at libavcodec/pthread_frame.c\n")
        codes = iter([3, 3, 0])
        r = sup.supervise(["x"], max_restarts=5, backoff_s=0, log_path=log, exits_path=exits,
                          sleep=lambda s: None, run=lambda cmd: next(codes))
        assert r == {"status": "STOPPED_CLEANLY", "runs": 3}
        rows = [json.loads(x) for x in open(exits, encoding="utf-8")]
        assert [x["exit_code"] for x in rows] == [3, 3, 0]
        assert "async_lock" in " ".join(rows[0]["log_tail"])
        r = sup.supervise(["x"], max_restarts=2, backoff_s=0, log_path=log,
                          exits_path=os.path.join(d, "e2.jsonl"), sleep=lambda s: None,
                          run=lambda cmd: 3)
        assert r["status"] == "GAVE_UP_CRASH_LOOP" and r["runs"] == 3


# ======================================================================= the app
def test_r08_app_stays_blind_isolated_and_uses_the_contract():
    app = open(APP, encoding="utf-8").read()
    imports = set(re.findall(r"^\s*(?:from|import)\s+([\w.]+)", app, re.M))
    banned = [i for i in imports if any(b in i for b in (
        "stroke_alternatives", "stroke_multimodal", "runner", "registry", "inference", "torch",
        "sklearn", "xgboost", "evaluation"))]
    assert not banned, banned
    assert "CANDIDATE_HINTS" not in app and "candidate_source_labels" not in app
    assert "predictions" not in app and "probabilities" not in app
    assert "st.navigation([st.Page(annotate" in app and app.count("st.Page(") == 1
    assert "A.record(" in app and "A.authorised(" in app and "A.withdraw(" in app
    assert "cv2.VideoCapture" not in app and "S.SafeVideoReader(" in app
    i_begin, i_rec, i_commit = app.index("S.begin("), app.index("A.record("), \
        app.index("S.commit(")
    assert i_begin < i_rec < i_commit, "the journal must wrap the contract's write"
    assert app.index("S.durable(") < i_commit
    assert "S.save_checkpoint(" in app and "S.load_checkpoint(" in app and "S.recover(" in app
    assert "repair_store" in app and "st.button(\"Repair" in app, "repair only on request"


def test_r09_live_app_renders_checkpoints_and_resumes():
    from streamlit.testing.v1 import AppTest
    if not (os.path.exists(K.INVENTORY) and os.path.exists(os.path.join(K.OUT_DIR,
                                                                         "leakage.json"))):
        return
    with tempfile.TemporaryDirectory() as d:
        old = (S.CHECKPOINT_DIR, S.JOURNAL_DIR, S.DECODER_LOG)
        S.CHECKPOINT_DIR, S.JOURNAL_DIR = os.path.join(d, "s"), os.path.join(d, "j")
        S.DECODER_LOG = os.path.join(d, "dec.jsonl")
        before = open(K.GROUND_TRUTH, "rb").read() if os.path.exists(K.GROUND_TRUTH) else None
        try:
            at = AppTest.from_file(APP, default_timeout=120)
            at.run()
            assert not at.exception, at.exception
            assert any("blind stroke annotation" in t.value for t in at.title)
            ck = glob.glob(os.path.join(d, "s", "*.json"))
            if A.reviewers():
                assert ck, "the position must be checkpointed"
                saved = json.load(open(ck[0], encoding="utf-8"))
                saved["frame"] = 4321
                json.dump(saved, open(ck[0], "w", encoding="utf-8"))
                at2 = AppTest.from_file(APP, default_timeout=120)
                at2.run()
                assert not at2.exception, at2.exception
                assert at2.session_state["frame"] == 4321, "a restart must resume the position"
        finally:
            S.CHECKPOINT_DIR, S.JOURNAL_DIR, S.DECODER_LOG = old
        after = open(K.GROUND_TRUTH, "rb").read() if os.path.exists(K.GROUND_TRUTH) else None
        assert before == after, "the real label store must be untouched by tests"


if __name__ == "__main__":
    main(globals())
