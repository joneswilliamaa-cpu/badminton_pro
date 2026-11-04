"""
Tests for contact inference hardening: the exact-timestamp trial reader, interval mapping,
deterministic warm-up, the training-data gate and feature contract v2, the trial display and
the evaluation-readiness check.

Synthetic videos only (every frame encodes its own index), plus fakes for the pipeline and the
detector, so no GPU and no footage is needed.

    python tests/test_contact_inference_hardening.py      (or pytest)
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from fractions import Fraction

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np                                                        # noqa: E402

from streamlit_app.services import video_eligibility_service as _VE       # noqa: E402
# this file generates its clips in the temp folder; no footage is read
_CLIPS = tempfile.mkdtemp(prefix="hardening_clips_")    # this module's generated clips, and only them
_VE.register_synthetic_dir(_CLIPS)
from src.contact_events import timebase as TB                          # noqa: E402
from src.contact_events import trial_inference as TI                   # noqa: E402
from src.contact_events import trial_reader as TR                      # noqa: E402

_PASSED, _FAILED = [], []
BITS, W, H = 10, 320, 176


def _raises(fn, exc=Exception, fragment=""):
    try:
        fn()
    except exc as e:                                                      # noqa: BLE001
        assert fragment in str(e), f"raised {e!r}, expected {fragment!r}"
        return
    raise AssertionError("did not raise")


def _pattern(i):
    img = np.zeros((H, W, 3), dtype=np.uint8)
    bw = W // BITS
    for b in range(BITS):
        if (i >> b) & 1:
            img[:, b * bw:(b + 1) * bw] = 255
    return img


def _read_index(img):
    bw = W // BITS
    g = img.mean(axis=2)
    return sum((1 << b) for b in range(BITS) if g[:, b * bw + 4:(b + 1) * bw - 4].mean() > 128)


def _write(path, pts_ms):
    import av
    c = av.open(path, "w")
    s = c.add_stream("libx264", rate=25)
    s.width, s.height, s.pix_fmt = W, H, "yuv420p"
    s.time_base = Fraction(1, 1000)
    s.options = {"bf": "2", "g": "12", "crf": "18"}
    for i, t in enumerate(pts_ms):
        f = av.VideoFrame.from_ndarray(_pattern(i), format="bgr24")
        f.pts, f.time_base = int(t), Fraction(1, 1000)
        for pkt in s.encode(f):
            c.mux(pkt)
    for pkt in s.encode():
        c.mux(pkt)
    c.close()


_V = {}


def _videos():
    if _V:
        return _V
    d = tempfile.mkdtemp(prefix="trial_reader_test_", dir=_CLIPS)
    cfr = [i * 40 for i in range(160)]
    vfr, t = [], 0
    for i in range(160):
        vfr.append(t)
        t += 200 if i in (40, 90) else 40
    for name, pts in (("cfr", cfr), ("vfr", vfr)):
        p = os.path.join(d, name + ".mp4")
        _write(p, pts)
        _V[name] = p
    return _V


def _table(pts_ms):
    return TB.FrameTable(tuple(pts_ms), Fraction(1, 1000))


# ==================================================================== fakes
class FakePipeline:
    """Uses `src.unified_pipeline.VideoReader` exactly as the real pipeline does."""

    def __init__(self, cut_at=None, confirm_after=10):
        self.cut_at, self.confirm_after = cut_at, confirm_after

    def run(self, video, on_record=None):
        import src.unified_pipeline as UP
        reader = UP.VideoReader(video, 0.0, 0.0, 1)
        seen = 0
        since_cut = None
        for chunk in reader.chunks(8):
            for fr in chunk:
                cut = self.cut_at is not None and fr.index == self.cut_at
                since_cut = 0 if cut else (None if since_cut is None else since_cut + 1)
                age = seen if since_cut is None else since_cut
                rec = {"frame_index": fr.index, "timestamp_seconds": fr.timestamp,
                       "decoded_index": _read_index(fr.image),
                       "court": {"valid": True},
                       "shot": {"shot_id": 1 if (self.cut_at and fr.index >= self.cut_at)
                                else 0, "is_boundary": cut, "is_dissolve": False},
                       "players": [{"bbox": [100, 100, 160, 300], "local_track_id": k,
                                    "confirmed": age >= self.confirm_after,
                                    "track_age_frames": age,
                                    "pose": {"keypoints": [{"x": 130.0, "y": 150.0,
                                                            "confidence": 0.9}] * 17}}
                                   for k in range(2)],
                       "shuttle": {"bbox": [128, 148, 132, 152], "provenance": "DETECTOR"},
                       "rackets": []}
                seen += 1
                if on_record:
                    on_record(rec)
        reader.release()


class FakeDetector:
    half = 15
    nms_window = 6

    def __init__(self, peaks, threshold=0.8):
        self.peaks, self.threshold = dict(peaks), threshold

    def detect_video(self, video_id, court, poses, shuttle, court_valid, fps,
                     frame_range=None, threshold=None):
        from src.contact import detect as CDET
        frames = sorted(f for f in poses if frame_range is None
                        or frame_range[0] <= f <= frame_range[1])
        p = np.array([self.peaks.get(f, 0.05) for f in frames], dtype=np.float32)
        thr = self.threshold
        ev = CDET.temporal_nms(frames, p, thr, self.nms_window)
        for e in ev:
            e.update(side="near", player_index=0, player_confidence=0.5,
                     association={"status": "ASSOCIATED"})
        return {"detector_version": "fake/1", "model_version": "fake", "threshold": thr,
                "threshold_level": "event", "threshold_source": "test",
                "nms_window_frames": 6, "candidate_reach_frames": 3, "events": ev,
                "event_count": len(ev), "frames_scored": len(frames),
                "frames_not_scored": {}, "candidate_frames": len(frames),
                "association_method": "test", "association_outcomes": {},
                "scored_frames": frames, "scored_probabilities": p}


def _court(_vid, _recs):
    return object()


# ==================================================================== 1. intervals
def test_01_an_interval_maps_to_exactly_the_frames_inside_it():
    t = _table([i * 40 for i in range(100)])
    iv = TR.interval_to_indices(t, 0.4, 0.8)
    assert (iv["first_index"], iv["last_index"], iv["frames"]) == (10, 20, 11)
    assert iv["realised_s"] == [0.4, 0.8] and iv["gaps_inside"] == []
    iv = TR.interval_to_indices(t, 0.41, 0.79)
    assert (iv["first_index"], iv["last_index"]) == (11, 19)


def test_02_gaps_out_of_range_and_reversed_requests_are_refused():
    pts = [i * 40 for i in range(50)] + [50 * 40 + 160 + i * 40 for i in range(50)]
    t = _table(pts)
    gap_mid = (t.index_to_time(49) + t.index_to_time(50)) / 2.0
    _raises(lambda: TR.interval_to_indices(t, gap_mid, 3.0), TR.TrialReaderError, "gap")
    iv = TR.interval_to_indices(t, gap_mid, 3.0, gap_policy="inside")
    assert iv["first_index"] == 50 and iv["notes"]
    iv = TR.interval_to_indices(t, 1.0, 3.0)
    assert iv["gaps_inside"] == [{"before_index": 50, "gap_s": 0.2}]
    _raises(lambda: TR.interval_to_indices(t, -1.0, 1.0), TR.TrialReaderError, "outside")
    _raises(lambda: TR.interval_to_indices(t, 1.0, 99.0), TR.TrialReaderError, "outside")
    _raises(lambda: TR.interval_to_indices(t, 2.0, 1.0), TR.TrialReaderError, "invalid")
    _raises(lambda: TR.interval_to_indices(t, 1.0, 2.0, gap_policy="nearest"),
            TR.TrialReaderError)


# ==================================================================== 2. the reader
def test_03_the_reader_yields_exact_frames_with_presentation_times():
    v = _videos()
    for name in ("cfr", "vfr"):
        table = TB.frame_table(v[name])
        r = TR.PtsFrameReader(v[name], 37, 95, table)
        frames = list(r)
        assert [f.index for f in frames] == list(range(37, 96)), name
        assert all(_read_index(f.image) == f.index for f in frames), name
        assert all(abs(f.timestamp - table.index_to_time(f.index)) < 1e-9 for f in frames)
        assert r.verification["missing_indices"] == [] and \
            r.verification["pts_not_in_table"] == 0
        assert r.effective_fps == 25.0 and r.width == W
    t = TB.frame_table(v["vfr"])
    assert abs(t.index_to_time(95) - 95 / 25.0) > 0.3       # index/fps would be wrong here


def test_04_a_seek_mismatch_or_missing_frame_is_refused():
    v = _videos()
    real = TB.frame_table(v["cfr"])
    phantom = TB.FrameTable(tuple(sorted(real.pts + (real.pts[50] + 1,))), real.time_base)
    r = TR.PtsFrameReader(v["cfr"], 45, 60, phantom)
    _raises(lambda: list(r), TR.TrialReaderError, "skipped")
    lax = TR.PtsFrameReader(v["cfr"], 45, 60, phantom, strict=False)
    got = [f.index for f in lax]
    assert lax.verification["missing_indices"] == [51] and 51 not in got
    _raises(lambda: TR.PtsFrameReader(v["cfr"], 150, 170, real), TR.TrialReaderError,
            "outside")


def test_05_the_pipeline_name_is_swapped_only_inside_the_block():
    import src.unified_pipeline as UP
    original = UP.VideoReader
    v = _videos()
    try:
        with TR.use_pts_reader(v["cfr"], 0, 9):
            assert UP.VideoReader is not original
            _raises(lambda: UP.VideoReader("other.mp4"), TR.TrialReaderError, "opened for")
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert UP.VideoReader is original, "the production reader was not restored"


# ==================================================================== 3. warm-up
def test_06_plan_separates_warmup_scored_and_context():
    t = _table([i * 40 for i in range(200)])
    p = TI.plan_frames(t, 4.0, 5.0, 2.0, 15)
    assert (p["warmup_first"], p["scored_first"], p["scored_last"], p["context_last"]) == \
        (50, 100, 125, 140)
    assert p["warmup_frames"] == 50 == p["requested_warmup_frames"]
    short = TI.plan_frames(t, 0.4, 1.0, 2.0, 15)                # video starts too soon
    assert short["warmup_first"] == 0 and short["warmup_frames"] == 10
    end = TI.plan_frames(t, 7.6, 7.96, 0.0, 15)                  # context clamps at the end
    assert end["context_last"] == 199 and end["warmup_frames"] == 0
    gaps = _table([i * 40 for i in range(50)] + [2000 + 1000 + i * 40 for i in range(150)])
    g = TI.plan_frames(gaps, 3.4, 4.0, 1.0, 15)                 # warm-up counted in TIME
    assert g["warmup_frames"] < 25


def _recs(first, n, cut=None, confirmed_from=None):
    return [{"frame_index": f, "shot": {"is_boundary": f == cut},
             "players": [{"confirmed": confirmed_from is not None and f >= confirmed_from,
                          "track_age_frames": f - first}]} for f in range(first, first + n)]


def test_07_tracker_state_is_cold_partial_reinitialised_or_warm():
    t = _table([i * 40 for i in range(400)])
    cold = TI.plan_frames(t, 4.0, 5.0, 0.0, 15)
    assert TI.tracker_state(cold, _recs(100, 40))["state"] == TI.COLD
    warm = TI.plan_frames(t, 4.0, 5.0, 2.0, 15)
    s = TI.tracker_state(warm, _recs(50, 90, confirmed_from=60))
    assert s["state"] == TI.WARM and s["confirmed_players_at_first_scored_frame"] == 1
    cut = TI.tracker_state(warm, _recs(50, 90, cut=90))
    assert cut["state"] == TI.REINIT and cut["frames_since_last_cut"] == 10
    part = TI.plan_frames(t, 0.4, 1.0, 2.0, 15)
    assert TI.tracker_state(part, _recs(0, 40))["state"] == TI.PARTIAL


def test_08_end_to_end_warmup_events_are_never_results():
    v = _videos()["vfr"]
    table = TB.frame_table(v)
    start, end = table.index_to_time(60), table.index_to_time(110)
    det = FakeDetector({40: 0.95, 75: 0.97, 140: 0.9})          # warm-up, scored, context
    res = TI.run_trial(v, start, end, 1.0, det, FakePipeline(), _court, table=table)
    recs = res.pop("_records")
    assert all(r["decoded_index"] == r["frame_index"] for r in recs), "image/index mismatch"
    # the 1 s warm-up spans the 200 ms gap after frame 40: 21 frames, still the full second
    assert res["roles"] == {"WARMUP": 21, "SCORED": 51, "CONTEXT": 15}
    assert res["plan"]["warmup_truncated_by_video_start"] is False
    frames = [c["frame"] for c in res["candidates"]]
    assert 75 in frames and 40 not in frames and 140 not in frames
    assert {e["role"] for e in res["excluded_outside_scored_interval"]} <= {"WARMUP",
                                                                          "CONTEXT"}
    c = next(c for c in res["candidates"] if c["frame"] == 75)
    assert c["timestamp_s_pts"] == round(table.index_to_time(75), 6)
    assert abs(c["timestamp_s_pts"] - c["timestamp_s_index_over_fps"]) > 0.1   # VFR shows it
    assert res["unverified"] is True and "UNVERIFIED" in res["label"]
    assert res["tracker_state"]["state"] == TI.WARM
    assert res["realised_s"] == [round(start, 6), round(end, 6)]
    assert res["timebase"]["timing_class"] == "VFR_OR_GAPS"
    import src.unified_pipeline as UP
    from src.components.video_reader import VideoReader
    assert UP.VideoReader is VideoReader


def test_09_a_cut_inside_the_warmup_is_recorded():
    v = _videos()["cfr"]
    table = TB.frame_table(v)
    res = TI.run_trial(v, table.index_to_time(80), table.index_to_time(100), 2.0,
                       FakeDetector({}), FakePipeline(cut_at=70), _court, table=table)
    res.pop("_records")
    st = res["tracker_state"]
    assert st["state"] == TI.REINIT and st["camera_cuts_in_warmup"] == [70]
    assert st["frames_since_last_cut"] == 10


def test_10_short_clip_and_out_of_range_requests():
    v = _videos()["cfr"]
    table = TB.frame_table(v)
    res = TI.run_trial(v, 0.2, 0.8, 4.0, FakeDetector({}), FakePipeline(), _court, table=table)
    res.pop("_records")
    assert res["tracker_state"]["state"] == TI.PARTIAL
    assert res["plan"]["warmup_first"] == 0
    _raises(lambda: TI.run_trial(v, 5.0, 9.0, 0.0, FakeDetector({}), FakePipeline(), _court,
                                 table=table), TR.TrialReaderError, "outside")


# ==================================================================== 4. feature contract v2
from src.contact_events import calibration as CAL                     # noqa: E402
from src.contact_events import data_usage as DU                        # noqa: E402
from src.contact_events import feature_contract_v2 as FC               # noqa: E402
from src.contact_events import training_data as TD                     # noqa: E402


def test_11_feature_contract_v2_extends_v1_without_reordering():
    from src.contact import features as CF
    names = FC.feature_names(True)
    assert names[:96] == list(CF.FEATURE_NAMES) and len(names) == 109
    assert len(FC.feature_names(False)) == 105 and len(set(names)) == len(names)
    c = FC.contract(True)
    assert c["groups"] == {"base_v1": 96, "racket": 4, "evidence_density": 5, "masks": 4}
    ok = {"feature_contract": FC.CONTRACT_VERSION, "racket_branch": True, "feature_names": names}
    FC.check_compatible(ok)
    _raises(lambda: FC.check_compatible({"feature_contract": "contact_temporal_features/1",
                                         "feature_names": list(CF.FEATURE_NAMES)}),
            FC.ContractError)
    _raises(lambda: FC.check_compatible(dict(ok, feature_names=names[:-1])), FC.ContractError)


def _rec(f, shuttle=True, racket=True, cut=False, players=2):
    return {"frame_index": f, "court": {"valid": True},
            "shot": {"is_boundary": cut, "is_dissolve": False},
            "players": [{"bbox": [100 + 300 * k, 300, 160 + 300 * k, 500], "local_track_id": k,
                         "pose": {"keypoints": [{"x": 130.0 + 300 * k, "y": 350.0,
                                                 "confidence": 0.9}] * 17}}
                        for k in range(players)],
            "shuttle": ({"bbox": [128, 348, 132, 352], "provenance": "DETECTOR"} if shuttle
                        else None),
            "rackets": [{"bbox": [120, 340, 140, 360], "confidence": 0.7}] if racket else []}


def test_12_v2_extras_mark_missing_evidence_and_never_impute():
    by = {f: _rec(f, shuttle=f % 5 != 0, racket=f < 30, cut=(f == 20)) for f in range(60)}
    rows = FC.extra_features(by, [11, 26, 36, 40])           # 40 is a no-shuttle frame
    names = FC.feature_names(True)[96:]
    col = {n: i for i, n in enumerate(names)}
    r26, r36, r40 = rows[1], rows[2], rows[3]
    assert r26[col["racket.shuttle_inside"]] == 1.0 and r26[col["mask.racket"]] == 1.0
    assert r26[col["mask.shuttle"]] == 1.0
    assert r36[col["racket.min_dist_to_shuttle_h"]] != r36[col["racket.min_dist_to_shuttle_h"]]
    assert r36[col["mask.racket"]] == 0.0                    # no racket -> NaN and mask 0
    assert r40[col["mask.shuttle"]] == 0.0                   # no shuttle -> mask 0
    assert r40[col["racket.shuttle_inside"]] != r40[col["racket.shuttle_inside"]]  # NaN
    assert r40[col["evidence.frames_since_shuttle"]] == 1.0
    assert r26[col["evidence.frames_since_cut"]] == 6.0
    assert rows[0][col["evidence.frames_since_cut"]] == 120.0      # no cut yet: capped
    assert r40[col["evidence.frames_since_perception_start"]] == 40.0


# ==================================================================== 5. training data
def test_13_sample_frames_drop_offsets_that_land_on_another_contact():
    s = TD.sample_frames([100, 104, 200], {150: "BOUNCE"}, (50, 260))
    by = {x["frame"]: x for x in s}
    assert by[100]["label"] == 1 and by[104]["label"] == 1   # 100+4 lands ON 104: positive
    assert all(by[f]["label"] == 0 for f in (96, 98, 102, 106, 108) if f in by)
    assert not any(x["label"] == 0 and abs(x["frame"] - 104) <= 1 for x in s)
    assert not any(x["label"] == 0 and abs(x["frame"] - 100) <= 1 for x in s)
    assert by[96]["kind"] == "HARD_-4" and by[192]["kind"] == "HARD_-8"
    assert by[150]["kind"] == "AT_BOUNCE"
    assert all(abs(x["frame"] - t) > TD.GUARD for x in s if x["kind"] == "MEDIUM"
               for t in (100, 104, 200))


def test_14_window_builder_uses_the_served_builder_plus_v2_extras():
    from src.stroke.court_frame import CourtFrame
    court = CourtFrame("t", [[0.0, 0.0], [1280.0, 0.0], [1280.0, 720.0], [0.0, 720.0]],
                       net=None)
    recs = [_rec(f, shuttle=True, racket=(f % 3 != 0)) for f in range(300)]
    out = TD.build_windows(recs, [100, 180], {}, (40, 260), 30.0, court)
    assert out["feature_count"] == 109 and out["samples"]
    x = out["samples"][0]["x"]
    assert x.shape == (31, 109)
    rk = FC.feature_names(True).index("racket.min_dist_to_shuttle_h")
    mk = FC.feature_names(True).index("mask.racket")
    for row in x:
        assert (row[rk] != row[rk]) == (row[mk] == 0.0)      # NaN exactly where masked


def test_15_training_gate_blocks_unreviewed_research_data_and_consumed_units():
    t = DU.used()
    blocked = TD.training_gate({"S": {"review_levels": {"SINGLE_ANNOTATOR"},
                                      "usages": {"RESEARCH_ONLY_EVALUATION"}, "units": [],
                                      "live_perception": True}}, t, auth=[])
    assert blocked["any_eligible"] is False and len(blocked["sources"]["S"]["reasons"]) == 2
    ok = TD.training_gate({"N": {"review_levels": {"ADJUDICATED"},
                                 "usages": {"PRODUCTION_ELIGIBLE"},
                                 "units": [DU.unit_key("NEW", "v1", None)],
                                 "live_perception": True}}, t, auth=[])
    assert ok["sources"]["N"]["status"] == "ELIGIBLE"
    authed = TD.training_gate({"R": {"review_levels": {"ADJUDICATED"},
                                     "usages": {"RESEARCH_ONLY_EVALUATION"},
                                     "units": [], "live_perception": True}}, t,
                              auth=[{"source": "R", "approved_by": "owner",
                                     "approved_at": "2026-10-10"}])
    assert authed["sources"]["R"]["status"] == "ELIGIBLE"
    plan = json.load(open(os.path.join(ROOT, "outputs", "contact_stroke", "eval", "plan.json"),
                          encoding="utf-8"))
    u = next(x for x in plan["doubles"]["units"] if x["split"] == "FINAL_TEST")
    consumed = TD.training_gate({"C": {"review_levels": {"ADJUDICATED"},
                                       "usages": {"PRODUCTION_ELIGIBLE"},
                                       "units": [DU.unit_key("BFMD_DOUBLES", u["match"],
                                                             u["interval"])],
                                       "live_perception": True}}, t, auth=[])
    assert consumed["sources"]["C"]["status"] == "BLOCKED"
    assert TD.authorizations() == []                         # none recorded in this repository


def test_16_calibration_fits_only_on_permitted_units():
    import random
    rnd = random.Random(3)
    scores, labels = [], []
    for _ in range(400):
        y = rnd.random() < 0.3
        s = min(0.999, max(0.001, rnd.gauss(0.75 if y else 0.35, 0.15)))
        scores.append(s)
        labels.append(int(y))
    units = [DU.unit_key("NEW_CAL", "v", None)]
    m = CAL.platt_fit(scores, labels, units)
    assert CAL.apply(m, 0.9) > CAL.apply(m, 0.5) > CAL.apply(m, 0.2)
    rel = CAL.reliability([CAL.apply(m, s) for s in scores], labels, 5)
    assert sum(b["n"] for b in rel) == 400
    thr = CAL.abstention_threshold([CAL.apply(m, s) for s in scores], labels, 0.8)
    assert thr is not None and 0.0 < thr < 1.0
    trained = [DU.unit_key("BFMD_SINGLES",
                           "YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF",
                           None)]
    _raises(lambda: CAL.platt_fit(scores, labels, trained), CAL.CalibrationError,
            "DETECTOR_TRAINING")
    _raises(lambda: CAL.platt_fit([0.5, 0.6], [1, 1], units), CAL.CalibrationError, "both")


# ==================================================================== 6. readiness and display
def test_17_readiness_is_not_ready_today_and_ready_only_with_every_record():
    import contact_evaluation_readiness as RDY
    from src.contact_events import eval_plan as EP
    now = RDY.check()
    missing = {r["prerequisite"] for r in now["prerequisites"] if not r["met"]}
    assert now["status"] == "NOT_READY"
    assert {"footage", "people", "dataset", "authorization"} <= missing
    d = tempfile.mkdtemp(dir=_CLIPS)
    rights = os.path.join(d, "rights.json")
    json.dump({"rights_basis_values": ["OWNED"], "declarations": [
        {"player_consent_obtained": True, "rights_basis": "OWNED"}]}, open(rights, "w"))
    reg = os.path.join(d, "reg.json")
    json.dump({"reviewers": [
        {"reviewer_id": "a", "status": "ACTIVE", "scope": ["contact_annotation"]},
        {"reviewer_id": "b", "status": "ACTIVE", "scope": ["contact_annotation"]},
        {"reviewer_id": "c", "status": "ACTIVE", "scope": ["contact_adjudication"]}]},
        open(reg, "w"))
    ds = os.path.join(d, "dataset.json")
    json.dump({"units": [{"unit": DU.unit_key("FRESH", "v1", None), "source": "v1",
                          "split": "FINAL_TEST"}]}, open(ds, "w"))
    open(ds + ".sha256", "w").write(EP.sha_file(ds))
    auth = os.path.join(d, "auth.json")
    json.dump({"approved_by": "owner", "approved_at": "x", "dataset_fingerprint": "f"},
              open(auth, "w"))
    full = RDY.check(rights, reg, ds, auth)
    assert full["status"] == "READY", full
    same_person = json.load(open(reg))
    same_person["reviewers"][2]["reviewer_id"] = "a"
    json.dump(same_person, open(reg, "w"))
    assert RDY.check(rights, reg, ds, auth)["status"] == "NOT_READY"


def test_18_the_trial_display_labels_masks_and_warns():
    from streamlit.testing.v1 import AppTest
    d = tempfile.mkdtemp(dir=_CLIPS)
    doc = {"trial_id": "t1", "video": "sha256:abcdef123456", "source_kind": "TEST",
           "trial_version": TI.TRIAL_VERSION,
           "timebase": {"timing_class": "VFR_OR_GAPS", "nominal_fps": 25.0,
                        "opencv_fps": 24.72, "max_deviation_from_cfr_grid_s": 0.35,
                        "gaps_inside_scored_interval": [{"before_index": 441, "gap_s": 0.2}],
                        "interval_notes": []},
           "tracker_state": {"state": "REINITIALISED_BY_CUT", "warmup_frames_processed": 60,
                             "camera_cuts_in_warmup": [400], "frames_since_last_cut": 20},
           "requested_s": [17.0, 19.0], "realised_s": [17.0, 19.0],
           "excluded_outside_scored_interval": [{"frame": 380}],
           "candidates": [{"frame": 450, "timestamp_s_pts": 17.97,
                           "timestamp_s_index_over_fps": 18.2, "status": "CANDIDATE_CONFIRMED",
                           "reasons": [], "detector_probability": 0.93,
                           "nearby_shuttle": [{"frame_offset": -2}, {"frame_offset": 3}],
                           "evidence": {"missing_evidence": ["RACKET_NEAR_PEAK"]},
                           "candidate_player": {"local_track_id": 4}}],
           "detector_run": {"model_version": "m", "threshold": 0.8, "threshold_level": "event"},
           "reader": {"reader": "pts_frame_reader/1", "verification": {"missing_indices": []}}}
    json.dump(doc, open(os.path.join(d, "t1.json"), "w"))
    os.environ["CONTACT_TRIAL_RESULTS"] = d
    try:
        at = AppTest.from_file(os.path.join(ROOT, "trial_apps", "contact_trial_app.py"),
                               default_timeout=60).run()
    finally:
        os.environ.pop("CONTACT_TRIAL_RESULTS", None)
    assert not at.exception, at.exception
    text = " ".join([e.value for e in at.error] + [e.value for e in at.warning]
                    + [c.value for c in at.caption])
    assert "UNVERIFIED" in text and "Timestamp gaps" in text and "REINITIALISED_BY_CUT" in text
    table = at.dataframe[0].value
    assert list(table["Label"]) == ["UNVERIFIED"] and list(table["Racket near"]) == ["no"]
    assert "Shi-Yu-Qi" not in str(at) and ".mp4" not in str(at)


def test_19_trial_code_is_unreachable_from_production_and_the_reader_is_restored():
    import ast
    import src.unified_pipeline as UP
    from src.components.video_reader import VideoReader
    assert UP.VideoReader is VideoReader
    roots = ["streamlit_app/dashboard/app.py", "scripts/analyse_video.py",
             "run_coach_dashboard.py", "scripts/run_unified_pipeline.py"]
    seen, todo, reached = set(), [os.path.join(ROOT, r) for r in roots
                                  if os.path.exists(os.path.join(ROOT, r))], set()
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        for n in ast.walk(ast.parse(open(p, encoding="utf-8").read())):
            mods = []
            if isinstance(n, ast.Import):
                mods = [a.name for a in n.names]
            elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
                mods = [n.module] + [f"{n.module}.{a.name}" for a in n.names]
            for m in mods:
                reached.add(m)
                base = os.path.join(ROOT, *m.split("."))
                for f in (base + ".py", os.path.join(base, "__init__.py")):
                    if os.path.exists(f) and f not in seen:
                        todo.append(f)
    assert len(seen) > 50
    # Premise updated 2026-10-10 by the owner-authorised dashboard wiring (Option A,
    # reports/DASHBOARD_FLAGGED_ANALYSIS_INTEGRATION.md): the coach view may now reach the
    # flag-gated layers through streamlit_app/services/contact_analysis_router.py - default route
    # legacy - and ONLY those. The trial path and the trial app stay unreachable.
    allowed = {"src.contact_events", "src.contact_events.production_flags",
               "src.contact_events.flagged_analysis", "src.contact_events.court_policy",
               "src.contact_events.shot_court_analysis", "src.contact_events.production_layers",
               "src.contact_events.shuttle_trajectory", "src.contact_events.player_evidence",
               "src.contact_events.doubles_attribution", "src.contact_events.temporal_contact",
               "src.contact_events.feature_contract_v2", "src.contact_events.candidates",
               "src.contact_events.stroke_gate", "src.contact_events.evaluation",
               "src.contact_events.evaluation.match",
               # added 2026-10-11 with the disabled court-alignment layer and monitoring
               # (reports/COURT_IDENTITY_ALIGNMENT_DESIGN.md); reached only on the flagged route
               "src.contact_events.court_alignment", "src.contact_events.identity_alignment",
               "src.contact_events.monitoring",
               # added 2026-10-11 (contact production-readiness brief): ONE frame/time timeline
               # for every flagged layer, built on the existing timebase module's container
               # timestamps, and the temporal contact-event detector. Both flagged, default off.
               "src.contact_events.timeline", "src.contact_events.timebase",
               "src.contact_events.event_detector",
               # owner-approved 2026-11-01 (reports/DASHBOARD_WIRING_20261101.md): the side-first
               # attribution and landing layers, attached on the flagged route only, behind
               # config/contact_trajectory_layers.json (absent = off)
               "src.contact_events.trajectory_layers",
               "src.contact_events.hitter_attribution",
               "src.contact_events.landing_estimate"}
    trial = [m for m in reached if m.startswith(("src.contact_events.trial_", "trial_apps",
                                                 "src.contact_events.data_usage"))]
    assert not trial, trial
    extra = sorted(m for m in reached if m.startswith("src.contact_events") and m not in allowed)
    assert not extra, extra


# ==================================================================== 7. court policy
from src.contact_events import court_policy as CP                      # noqa: E402


def _hom_for(quad):
    """image->court-metres homography whose inverse maps the court corners onto `quad`."""
    from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M
    from src.stroke.court_frame import _homography
    court = [[0.0, 0.0], [COURT_WIDTH_M, 0.0], [COURT_WIDTH_M, COURT_LENGTH_M],
             [0.0, COURT_LENGTH_M]]
    return _homography(quad, court).tolist()


GOOD = [[380.0, 320.0], [900.0, 320.0], [1070.0, 680.0], [210.0, 680.0]]


def test_20_quad_checks_reject_flipped_mirrored_tiny_and_inverted_courts():
    assert CP.check_quad(GOOD, (1280, 720)) == []
    rt = CP.quad_from_homography(_hom_for(GOOD))
    assert max(abs(a - b) for p, q in zip(rt, GOOD) for a, b in zip(p, q)) < 1e-6
    flipped = [GOOD[3], GOOD[2], GOOD[1], GOOD[0]]
    assert "FLIPPED" in CP.check_quad(flipped, (1280, 720))
    mirrored = [GOOD[1], GOOD[0], GOOD[3], GOOD[2]]
    assert "MIRRORED" in CP.check_quad(mirrored, (1280, 720))
    tiny = [[650, 440], [670, 440], [672, 460], [648, 460]]
    assert "TOO_SMALL" in CP.check_quad(tiny, (1280, 720))
    bowtie = [GOOD[0], GOOD[2], GOOD[1], GOOD[3]]
    assert "NON_CONVEX" in CP.check_quad(bowtie, (1280, 720))
    inverted = [[100.0, 320.0], [1180.0, 320.0], [900.0, 680.0], [380.0, 680.0]]
    assert "PERSPECTIVE_INVERTED" in CP.check_quad(inverted, (1280, 720))
    assert CP.check_quad(None, (1280, 720)) == ["NON_FINITE"]


def test_21_shot_consensus_ignores_other_camera_shots_and_degenerate_courts():
    replay = [[673.8, 452.7], [669.5, 443.8], [824.9, 768.3], [651.4, 406.5]]   # measured
    recs = []
    for f in range(0, 120):
        shot = 0 if f < 40 else 1
        q = replay if shot == 0 else [[x + (f % 3), y] for x, y in GOOD]
        recs.append({"frame_index": f, "shot": {"shot_id": shot},
                     "court": {"valid": True, "homography_image_to_court": _hom_for(q)},
                     "trial_role": "SCORED" if f >= 60 else "WARMUP"})
    sel = CP.select(recs, (1280, 720), sample_every=1)
    assert sel["shot_used"] == 1 and sel["scored_shots"] == {1: 60}
    assert max(abs(a - b) for p, q in zip(sel["quad"], GOOD) for a, b in zip(p, q)) <= 2.0
    from streamlit_app.services.contact_stroke_service import court_frame_for
    prod = court_frame_for("x", recs)                         # production: first valid frame
    assert abs(prod.quad[0][0] - replay[0][0]) < 1e-3, "production would take the replay court"
    only_bad = [dict(r, court={"valid": True, "homography_image_to_court": _hom_for(replay)})
                for r in recs]
    none = CP.select(only_bad, (1280, 720), sample_every=1)
    assert none["quad"] is None and none["rejected"]
    assert CP.court_fn(CP.SHOT_CONSENSUS)("v", only_bad) is None      # declines, never guesses
    _raises(lambda: CP.court_fn("best_guess"), ValueError)


def test_22_trial_results_never_carry_a_file_path_or_name():
    import contact_trial_run as R
    doc = {"video": "sha256:abc", "reader": {"video": r"E:\badmitnton\dataset\x\Player-A-vs-B.mp4"},
           "candidates": [{"frame": 1}]}
    out = R.scrub(doc)
    assert out["reader"]["video"] == "sha256:abc"
    _raises(lambda: R.scrub({"video": "sha256:abc", "note": "from clip Some-Match.mp4"}),
            SystemExit, "file path")
    _raises(lambda: R.scrub({"video": "sha256:abc", "src": "dataset/BFMD_data/videos/x"}),
            SystemExit, "file path")
    folder = os.path.join(ROOT, "outputs", "contact_stroke", "trial", "results")
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        blob = open(os.path.join(folder, name), encoding="utf-8").read()
        assert ".mp4" not in blob.lower(), name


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
