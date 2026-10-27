"""
Hybrid persistent identity - the brief's 25 tests (section 40), numbered as the brief numbers
them, plus 12 more (configuration, evidence statuses, user-facing payloads, budget, forged
questions, the four-key contract, row partition, the v2 SUSPECT override, the which-player
re-ask guard, "none of these", lower-body evidence), plus 38-48: the policy v3 same-team merge
regression fixtures (reports/HYBRID_IDENTITY_SEGMENT_REGRESSION.md).

Synthetic worlds only (the identity suites' own: same-kit teammates across a cut, F-V5-1). A
"user" here is a TEST principal in a temporary store; every answer is scripted test input,
never a human judgement, and nothing touches the real store.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import types

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _runner import main                                                 # noqa: E402
import test_player_identity_v5_1 as T51                                  # noqa: E402
import test_player_identity_production as TPROD                         # noqa: E402
import test_player_identity_hardening as H                              # noqa: E402
import test_player_identity_layer as L                                  # noqa: E402
import test_player_identity_v4 as T4                                    # noqa: E402
from src.identity import player_identity as PI                           # noqa: E402
from src.identity.hybrid import config as HC                             # noqa: E402
from src.identity.hybrid import evidence as EV                           # noqa: E402
from src.identity.hybrid import gallery as G                             # noqa: E402
from src.identity.hybrid import policy as P                              # noqa: E402
from src.identity.hybrid import questions as Q                           # noqa: E402
from src.identity.hybrid import resolver as R                            # noqa: E402
from src.identity.hybrid import service as SV                            # noqa: E402
from src.identity.hybrid import shadow as SH                             # noqa: E402
from src.identity.hybrid import store as ST                              # noqa: E402

CFG = HC.load(override={"enabled": True, "rollout": "hybrid"})
BASE = {"mode": "persistent"}


def raises(exc, fn, *a, **k):
    try:
        fn(*a, **k)
    except exc as e:
        return e
    raise AssertionError(f"{getattr(fn, '__name__', fn)} did not raise {exc.__name__}")


def world(extra=None):
    m, tx, ty = T51.teammates_world(dict(BASE), lower_after=T51.inverted, extra=extra)
    return m


def by_seg(hyb):
    return {d["identity_segment_id"]: d for d in hyb["decisions"]}


class Sandbox:
    def __init__(self, loaders=None, cfg=None):
        self.tmp = tempfile.mkdtemp(prefix="hybrid_test_")
        self.svc = SV.HybridIdentityService(cfg or CFG, BASE, root=self.tmp)
        for vid, fn in (loaders or {"syn": world}).items():
            self.svc.register_video(vid, fn)

    def user(self, uid):
        return self.svc.issue_user_token(uid, "test")["token"]

    def answer_next(self, tok, vid, choice):
        q = self.svc.question(tok, vid)
        assert q is not None, "a question was expected"
        self.svc.answer(tok, vid, q["question_id"], choice)
        return q

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def _decide(**over):
    base = dict(part=P.PART_WHOLE, canonical_state="CONFIRMED_PLAYER", source="AUTOMATIC",
                category="HIGH", decision="CROSS_CUT_CONFIRMED", segment_purity="TRACK_PURE",
                chain_purity="TRACK_PURE", margin=0.5, ambiguity_margin=0.1,
                measured=["court_position", "appearance_similarity"], candidate="P1",
                base_player="P1", propagated_via=None, user_conflict=False, statement=None,
                user_player=None, policy=CFG["policy"])
    base.update(over)
    return P.decide(**base)


# ============================================================== 1-4 three-state policy
def test_01_strong_evidence_is_assigned_automatically():
    assert _decide()["state"] == P.AUTO_CONFIRMED and _decide()["player_id"] == "P1"
    hyb = R.HybridIdentityResolver(CFG, BASE).resolve(world(), video_id="syn")["hybrid"]
    d = by_seg(hyb)
    for sid in ("T1.0/I0", "T2.0/I0", "T13.0/I0", "T14.0/I0"):
        assert d[sid]["state"] == P.AUTO_CONFIRMED and d[sid]["player_id"], d[sid]
        assert d[sid]["decision_type"] == "AUTO" and d[sid]["rule"] == "R5"


def test_02_weak_evidence_asks_instead_of_guessing():
    for over in ({"category": "MEDIUM"}, {"category": "LOW"},
                 {"measured": ["court_position"]}, {"decision": "CROSS_CUT_CONFIRMED_BY_EXCLUSION",
                                                    "category": "MEDIUM"}):
        d = _decide(**over)
        assert d["state"] == P.NEEDS_CONFIRMATION and d["player_id"] is None, (over, d)
        assert d["candidate_player_id"] == "P1"
    hyb = R.HybridIdentityResolver(CFG, BASE).resolve(world(), video_id="syn")["hybrid"]
    for sid in ("T11.0/I0", "T12.0/I0"):
        x = by_seg(hyb)[sid]
        assert x["state"] == P.NEEDS_CONFIRMATION and x["player_id"] is None
        assert x["candidate_player_id"] is not None


def test_03_conflicting_evidence_never_gets_an_identity():
    for over in ({"canonical_state": "IDENTITY_CONFLICT"},
                 {"decision": "IDENTITY_SWITCH_REJECTED"}, {"user_conflict": True}):
        d = _decide(**over)
        assert d["state"] == P.IDENTITY_CONFLICT and d["player_id"] is None, over
    d = _decide(canonical_state="IDENTITY_UNCERTAIN", base_player=None, candidate=None,
                measured=["appearance_similarity"])
    assert d["state"] == P.UNKNOWN and d["player_id"] is None


def test_04_no_evidence_is_unknown():
    d = _decide(canonical_state="IDENTITY_UNCERTAIN", base_player=None, candidate="P2",
                measured=[])
    assert d["state"] == P.UNKNOWN and d["player_id"] is None and \
        d["candidate_player_id"] is None
    d = _decide(canonical_state="TRACK_CANDIDATE", base_player=None, candidate=None, measured=[])
    assert d["state"] == P.UNKNOWN


# ============================================================== 5-7 confirmation and anchors
def test_05_user_confirmation_creates_an_anchor():
    s = Sandbox()
    try:
        tok = s.user("alice")
        q = s.answer_next(tok, "syn", "Player A")
        assert q["kind"] == Q.WHICH_PLAYER
        prof = s.svc.profile(tok)
        a = prof["confirmed_anchors"]
        assert len(a) == 1 and a[0]["identity_segment_id"] == "T1.0/I0"
        assert a[0]["confirmation_source"] == "USER_CONFIRMED" and a[0]["confidence"] == G.HIGH
        with s.svc.store.read() as c:
            row = ST.rows(c.execute("SELECT * FROM anchors"))[0]
        for k in ("anchor_id", "user_id", "player_profile_id", "identity_segment_id",
                  "source_video_id", "frame_start", "frame_end", "representative_frames_json",
                  "anchor_features_json", "court_context_json", "pose_context_json",
                  "appearance_context_json", "jersey_context_json", "created_at", "confidence",
                  "confirmation_source", "version"):
            assert k in row, k
        assert json.loads(row["anchor_features_json"]), "appearance features are stored"
        hyb = s.svc.decisions(tok, "syn")
        assert by_seg(hyb)["T1.0/I0"]["state"] == P.USER_CONFIRMED
        assert hyb["user"]["player_id"] == by_seg(hyb)["T1.0/I0"]["player_id"]
    finally:
        s.close()


def _gap_world():
    """X's post-cut presence is two tracker ids in ONE shot (a dropout): one chain."""
    def extra(w):
        w.rows = {f: [r for r in rows if not (r["track_id"] == 11 and f >= 440)]
                  for f, rows in w.rows.items()}
        w.walk(21, 460, 599, (4.4, 11.15), (4.4, 11.3), kit="A")
    return world(extra)


def test_06_an_anchor_propagates_to_compatible_segments():
    s = Sandbox({"syn": _gap_world})
    try:
        tok = s.user("alice")
        s.answer_next(tok, "syn", "Player A")
        before = by_seg(s.svc.decisions(tok, "syn"))
        assert before["T21.0/I0"]["state"] != P.USER_CONFIRMED
        # the user (X) answers what is asked: X is tracks 1, 11 and 21
        asked = []
        while True:
            q = s.svc.question(tok, "syn")
            if q is None:
                break
            asked.append(q["identity_segment_ids"])
            mine = {i.split(".")[0] in ("T11", "T21") for i in q["identity_segment_ids"]}
            s.svc.answer(tok, "syn", q["question_id"],
                         Q.YES if mine == {True} else Q.NOT_ME if mine == {False}
                         else Q.NOT_SURE)
        assert any("T11.0/I0" in a for a in asked), asked
        hyb = s.svc.decisions(tok, "syn")
        d = by_seg(hyb)
        assert d["T11.0/I0"]["state"] == P.USER_CONFIRMED and d["T11.0/I0"]["is_user"]
        # the rest of X's post-cut chain follows the answer through the existing machinery
        t21 = d["T21.0/I0"]
        assert t21["is_user"] and t21["player_id"] == hyb["user"]["player_id"], t21
        assert t21["state"] in P.IDENTIFIED and t21["anchor_references"], t21
        # and never globally: the opponents are untouched
        assert d["T13.0/I0"]["player_id"] == before["T13.0/I0"]["player_id"]
    finally:
        s.close()


def test_07_no_redundant_question():
    s = Sandbox()
    try:
        tok = s.user("alice")
        s.answer_next(tok, "syn", "Player A")
        q2 = s.answer_next(tok, "syn", Q.YES)
        assert q2["identity_segment_ids"] == ["T11.0/I0"]
        # T12 overlaps the user's own T11: the user cannot be two people - not asked
        assert s.svc.question(tok, "syn") is None
        hyb = s.svc.decisions(tok, "syn")
        assert by_seg(hyb)["T12.0/I0"]["not_user_by_occupancy"] is True
        assert s.svc.budget(tok)["confirmations_requested"] == 2
        # the same question is never re-issued after it is answered
        raises(SV.Conflict, s.svc.answer, tok, "syn", q2["question_id"], Q.YES)
    finally:
        s.close()


# ============================================================== 8-10 hard cases
def test_08_same_team_ambiguity_asks():
    d = _decide(margin=0.02)
    assert d["state"] == P.NEEDS_CONFIRMATION and d["reason"] == "AMBIGUOUS_MARGIN"
    hyb = R.HybridIdentityResolver(CFG, BASE).resolve(world(), video_id="syn")["hybrid"]
    for sid in ("T11.0/I0", "T12.0/I0"):
        x = by_seg(hyb)[sid]
        assert x["state"] == P.NEEDS_CONFIRMATION and x["player_id"] is None
        assert x["evidence"]["appearance_similarity"]["status"] in (EV.AMBIGUOUS, EV.MEASURED)


def test_09_camera_cut_reassociation_is_conservative():
    """F-V5-1: after the cut the evidence leans toward the WRONG teammate. The hybrid layer
    never turns that lean into an identity."""
    hyb = R.HybridIdentityResolver(CFG, BASE).resolve(world(), video_id="syn")["hybrid"]
    d = by_seg(hyb)
    x_player = d["T1.0/I0"]["player_id"]
    y_player = d["T2.0/I0"]["player_id"]
    assert d["T11.0/I0"]["player_id"] in (None, x_player)
    assert d["T12.0/I0"]["player_id"] in (None, y_player)
    assert d["T11.0/I0"]["evidence"]["camera_cut_context"]["value"] is True


def _two_people_obs():
    return TPROD.seq(30, TPROD.A) + TPROD.seq(30, TPROD.B, start=90)


def test_10_identity_transition_inside_one_tracker_segment():
    res = R.HybridIdentityResolver(CFG, dict(BASE, v6_production={"purity": {
        "window_frames": 45, "stride": 1, "min_samples_per_side": 2}}))
    obs = _two_people_obs()
    f = types.SimpleNamespace(fps=30.0, tracklets=[types.SimpleNamespace(id="T1.0",
                                                                         real_obs=obs)])
    rows = [{"segment_id": "T1.0", "start_frame": 0, "end_frame": obs[-1].frame,
             "purity": {"segment": {"purity_state": "TRACK_IMPURE"}}}]
    parts = res.identity_segments(f, rows)["T1.0"]
    assert [p["part"] for p in parts] == [P.PART_BEFORE, P.PART_TRANSITION, P.PART_AFTER]
    assert parts[0]["frame_start"] == 0 and parts[-1]["frame_end"] == obs[-1].frame
    for a, b in zip(parts, parts[1:]):
        assert a["frame_end"] + 1 == b["frame_start"], "parts partition the tracker segment"
    assert parts[1]["frame_start"] <= 90 <= parts[1]["frame_end"] + 6
    assert _decide(part=P.PART_TRANSITION)["state"] == P.UNKNOWN
    assert _decide(part=P.PART_AFTER)["state"] == P.NEEDS_CONFIRMATION
    # an answer about one part never labels the other part (section 17)
    class Split(R.HybridIdentityResolver):
        def identity_segments(self, f, rows):
            out = super().identity_segments(f, rows)
            out["T11.0"] = [
                {"identity_segment_id": "T11.0/I0", "part": P.PART_BEFORE,
                 "frame_start": 300, "frame_end": 419},
                {"identity_segment_id": "T11.0/I1", "part": P.PART_TRANSITION,
                 "frame_start": 420, "frame_end": 431},
                {"identity_segment_id": "T11.0/I2", "part": P.PART_AFTER,
                 "frame_start": 432, "frame_end": 599}]
            return out
    sp = Split(CFG, BASE)
    m = world()
    st = [{"statement_id": "s1", "identity_segment_id": "T1.0/I0", "me": True, "seq": 1,
           "created_at": "t1", "corrected": False},
          {"statement_id": "s2", "identity_segment_id": "T11.0/I0", "me": True, "seq": 2,
           "created_at": "t2", "corrected": False}]
    hyb = sp.resolve(m, video_id="syn", statements=st)["hybrid"]
    d = by_seg(hyb)
    assert d["T11.0/I0"]["state"] == P.USER_CONFIRMED
    assert d["T11.0/I1"]["state"] == P.UNKNOWN
    assert d["T11.0/I2"]["state"] != P.USER_CONFIRMED and not d["T11.0/I2"]["is_user"]
    assert hyb["user"]["anchors_passed_to_base"] == [], "a partial answer stays local"


# ============================================================== 11-13 corrections, gallery
def test_11_user_correction_is_an_event_not_a_deletion():
    s = Sandbox()
    try:
        tok = s.user("alice")
        s.answer_next(tok, "syn", "Player A")
        s.answer_next(tok, "syn", Q.YES)
        out = s.svc.correct(tok, "syn", "T11.0/I0", False, "that was my partner")
        with s.svc.store.read() as c:
            rows = ST.statements(c, "alice", "syn")
        assert [r["kind"] for r in rows] == [Q.WHICH_PLAYER, Q.IS_THIS_YOU, "CORRECTION"]
        assert rows[1]["me"] == 1, "the original answer is still there"
        corr = json.loads(rows[2]["correction_json"])
        assert corr["old_identity"]["statement"] == rows[1]["statement_id"]
        assert corr["corrected_identity"] == "NOT_ME" and corr["reason"]
        assert corr["affected_identity_segment"] == "T11.0/I0"
        assert rows[2]["user_id"] == "alice" and rows[2]["created_at"] and \
            rows[2]["confirmation_version"]
        raises(SV.HybridError, s.svc.correct, tok, "syn", "T11.0/I0", True, "")
        raises(SV.Conflict, s.svc.correct, tok, "syn", "T11.0/I0", False, "again")
        assert out["statement_id"] == rows[2]["statement_id"]
    finally:
        s.close()


def test_12_correction_recomputes_only_what_depended_on_it():
    s = Sandbox()
    try:
        tok = s.user("alice")
        s.answer_next(tok, "syn", "Player A")
        s.answer_next(tok, "syn", Q.YES)
        before = by_seg(s.svc.decisions(tok, "syn"))
        out = s.svc.correct(tok, "syn", "T11.0/I0", False, "that was my partner")
        after = by_seg(s.svc.decisions(tok, "syn"))
        assert out["changed_decisions"] == ["T11.0/I0"] and \
            out["dependent_changes"] == ["T11.0/I0"] and not out["other_changes"]
        assert out["invalidated_anchors"] == 1 and out["invalidated_gallery_entries"] >= 1
        assert after["T11.0/I0"]["state"] != P.USER_CONFIRMED
        for sid in ("T1.0/I0", "T2.0/I0", "T13.0/I0", "T14.0/I0"):
            assert (after[sid]["state"], after[sid]["player_id"]) == \
                (before[sid]["state"], before[sid]["player_id"]), sid
        prof = s.svc.profile(tok)
        assert {a["identity_segment_id"] for a in prof["confirmed_anchors"]} == {"T1.0/I0"}
    finally:
        s.close()


def test_13_gallery_poisoning_protection():
    hyb = R.HybridIdentityResolver(CFG, BASE).resolve(world(), video_id="syn")["hybrid"]
    d = by_seg(hyb)
    up = d["T1.0/I0"]["player_id"]
    for sid in ("T11.0/I0", "T12.0/I0"):                     # uncertain -> never admitted
        x = dict(d[sid], player_id=up)
        assert not G.admission(x, hyb["decisions"], up, CFG, 30.0)["admitted"]
    a = G.admission(d["T1.0/I0"], hyb["decisions"], up, CFG, 30.0)
    assert set(a["checks"]) >= {"auto_confirmed", "segment_verified_pure",
                                "chain_verified_pure", "enough_evidence", "no_conflict_nearby"}
    if d["T1.0/I0"]["base"]["segment_purity"] != "TRACK_PURE":
        assert not a["admitted"], "unverified purity is not admitted"
    s = Sandbox()
    try:
        tok = s.user("alice")
        s.answer_next(tok, "syn", "Player A")
        s.answer_next(tok, "syn", Q.YES)
        with s.svc.store.read() as c:
            ent = G.valid_entries(c, "alice")
        assert {e["identity_segment_id"] for e in ent if e["trust"] == G.LOW}.isdisjoint(
            {"T11.0/I0", "T12.0/I0"})
        s.svc.correct(tok, "syn", "T11.0/I0", False, "not me")
        with s.svc.store.read() as c:
            ent = G.valid_entries(c, "alice")
            feats = G.profile_features(c, "alice")
        assert "T11.0/I0" not in {e["identity_segment_id"] for e in ent}
        assert feats is not None and all(e["trust"] in (G.HIGH, G.LOW) for e in ent)
    finally:
        s.close()


# ============================================================== 14-17 questions, cross-video
def test_14_new_player_is_never_attached_to_an_existing_identity():
    d = _decide(canonical_state="NEW_TRACK_CANDIDATE", base_player=None, candidate="P2")
    assert d["state"] == P.NEW_TRACK_CANDIDATE and d["player_id"] is None
    fake = [{"identity_segment_id": "N/I0", "state": P.NEW_TRACK_CANDIDATE, "part": "WHOLE",
             "observations": 60, "candidate_player_id": "P9", "candidate_set": ["P9"],
             "evidence": {"camera_cut_context": {"value": False}}, "margin": None,
             "frame_start": 0, "frame_end": 59, "base": {"chain": "C1"},
             "evidence_summary": {"MEASURED": []}}]
    # asked about only if it could be the user
    assert Q.candidates(fake, "P1", set(), {}, CFG) == []
    assert len(Q.candidates(fake, "P9", set(), {}, CFG)) == 1


def _fake(iid, a, b, chain, cand="P1", state=P.NEEDS_CONFIRMATION, cut=False, part="WHOLE"):
    return {"identity_segment_id": iid, "state": state, "part": part, "frame_start": a,
            "frame_end": b, "observations": b - a + 1, "candidate_player_id": cand,
            "candidate_set": [cand], "margin": 0.05,
            "evidence": {"camera_cut_context": {"value": cut}}, "base": {"chain": chain},
            "evidence_summary": {"MEASURED": ["court_position"]}}


def test_15_the_most_useful_question_comes_first():
    short = _fake("A/I0", 0, 149, "C1")            # 5 s
    long_ = _fake("B/I0", 200, 2299, "C2")         # 70 s
    ranked = Q.candidates([short, long_], "P1", set(), {}, CFG)
    assert [d["identity_segment_id"] for d in ranked] == ["B/I0", "A/I0"]
    cut = _fake("C/I0", 3000, 3149, "C3", cut=True)
    ranked = Q.candidates([short, cut], "P1", set(), {}, CFG)
    assert ranked[0]["identity_segment_id"] == "C/I0", "a camera cut raises priority"


def test_16_segments_of_one_person_are_asked_together_only_when_safe():
    a, b, c = _fake("A/I0", 0, 99, "C1"), _fake("B/I0", 200, 299, "C1"), \
        _fake("C/I0", 400, 499, "C1")
    ranked = Q.candidates([a, b, c], "P1", set(), {}, CFG)
    grp = Q.group(ranked[0], ranked, 5)
    assert [d["identity_segment_id"] for d in grp] == ["A/I0", "B/I0", "C/I0"]
    over = _fake("O/I0", 50, 250, "C1")                       # overlaps A and B in time
    other = _fake("X/I0", 600, 699, "C9")                     # another chain
    split = _fake("S/I0", 800, 899, "C1", part="BEFORE")      # a part, not a whole segment
    ranked = Q.candidates([a, over, other, split], "P1", set(), {}, CFG)
    grp = Q.group(next(d for d in ranked if d["identity_segment_id"] == "A/I0"), ranked, 5)
    assert {d["identity_segment_id"] for d in grp} == {"A/I0"}
    hyb = {"decisions": [a, b, c], "user": {"player_id": "P1"}, "cross_video": {}}
    q = Q.next_question(hyb, set(), {}, 0, CFG)
    assert q["kind"] == Q.SAME_PLAYER and len(q["identity_segment_ids"]) == 3


def test_17_cross_video_persistence_is_conservative():
    s = Sandbox({"v1": world, "v2": world})
    try:
        tok = s.user("alice")
        s.answer_next(tok, "v1", "Player A")
        hyb2 = s.svc.decisions(tok, "v2")
        cv = hyb2["cross_video"]
        assert cv["status"] in ("PROPOSED", "NO_MATCH"), cv
        assert cv["status"] != "AUTO_BOUND", "colour alone never links videos"
        assert cv.get("evidence_kinds") == ["appearance_colour"]
        if cv["status"] == "PROPOSED":
            q = s.svc.question(tok, "v2")
            assert q["kind"] == Q.PROPOSAL and q["text"] == "Is this you?"
            s.svc.answer(tok, "v2", q["question_id"], Q.YES)
            assert s.svc.decisions(tok, "v2")["user"]["player_id"] is not None
        # with a second independent evidence kind the same match WOULD link (at LOW trust)
        orig = R.evidence_kinds
        R.evidence_kinds = lambda j, r: ["appearance_colour", "jersey"]
        try:
            res = R.HybridIdentityResolver(CFG, BASE)
            prof = s.svc.profile(tok)
            with s.svc.store.read() as c:
                feats = G.profile_features(c, "alice")
            hyb = res.resolve(world(), video_id="v3", profile_features=feats)["hybrid"]
            if hyb["cross_video"]["status"] == "AUTO_BOUND":
                mine = [d for d in hyb["decisions"] if d["is_user"]]
                assert mine and all(d["user_binding"] == "CROSS_VIDEO_AUTO_LOW_TRUST"
                                    and d["state"] != P.USER_CONFIRMED for d in mine)
        finally:
            R.evidence_kinds = orig
    finally:
        s.close()


# ============================================================== 18-21 determinism, storage
def test_18_decisions_are_deterministic():
    st = [{"statement_id": "s1", "identity_segment_id": "T1.0/I0", "me": True, "seq": 1,
           "created_at": "t", "corrected": False}]
    a = R.HybridIdentityResolver(CFG, BASE).resolve(world(), video_id="syn", statements=st)
    b = R.HybridIdentityResolver(CFG, BASE).resolve(world(), video_id="syn", statements=st)
    assert a["hybrid"]["decisions_sha256"] == b["hybrid"]["decisions_sha256"]
    for k in ("config_digest", "code_fingerprint", "base_config_digest", "resolver_version"):
        assert a["hybrid"][k] and a["hybrid"][k] == b["hybrid"][k], k


def test_19_confirmation_history_is_immutable():
    s = Sandbox()
    try:
        tok = s.user("alice")
        s.answer_next(tok, "syn", "Player A")
        conn = s.svc.store._raw()
        try:
            for sql in ("UPDATE statements SET me=0", "DELETE FROM statements",
                        "UPDATE anchors SET confidence='LOW'", "DELETE FROM gallery",
                        "INSERT OR REPLACE INTO statements SELECT * FROM statements"):
                raises(sqlite3.DatabaseError, conn.execute, sql)
            rows = ST.rows(conn.execute("SELECT * FROM statements ORDER BY seq"))
        finally:
            conn.close()
        assert not ST.verify_chain(rows, "alice")
        assert all(r["record_sha256"] == ST.statement_digest(r) for r in rows)
    finally:
        s.close()


def test_20_unauthorized_identity_access_is_refused():
    s = Sandbox()
    try:
        a, b = s.user("alice"), s.user("bob")
        s.answer_next(a, "syn", "Player A")
        raises(SV.Unauthorized, s.svc.decisions, "hid_" + "0" * 16 + "." + "x" * 43, "syn")
        raises(SV.Unauthorized, s.svc.profile, None)
        raises(SV.Forbidden, s.svc.profile, b, {"user_id": "alice"})
        assert s.svc.profile(b)["confirmed_anchors"] == []
        assert s.svc.decisions(b, "syn")["user"]["player_id"] is None, \
            "alice's answer never changes bob's identity"
        raises(SV.Forbidden, SV.User, "alice", "x")
        tid = s.svc.issue_user_token("carol", "test")
        s.svc.revoke_token(tid["token_id"], "lost")
        raises(SV.Unauthorized, s.svc.profile, tid["token"])
    finally:
        s.close()


def test_21_rollback_is_one_line_and_deletes_nothing():
    off = HC.load(override={"enabled": False, "rollout": "hybrid"})
    assert HC.effective_rollout(off)[0] == HC.OFF
    assert SH.after_identity({"jsonl": "missing.jsonl"}, hcfg=off) is None
    prod = HC.load(override={"enabled": True, "rollout": "production"})
    roll, why = HC.effective_rollout(prod, readiness_path=os.path.join(
        tempfile.gettempdir(), "no_such_readiness.json"))
    assert roll == HC.SHADOW and "refused" in why
    s = Sandbox()
    try:
        tok = s.user("alice")
        s.answer_next(tok, "syn", "Player A")
        n = s.svc.profile(tok)["confidence_summary"]["anchors"]
        HC.validate(dict(CFG, enabled=False))            # switching off touches no store
        again = SV.HybridIdentityService(CFG, BASE, root=s.tmp)
        with again.store.read() as c:
            assert len(G.valid_anchors(c, "alice")) == n == 1
    finally:
        s.close()


# ============================================================== 22-25 production safety
def test_22_legacy_mode_is_byte_identical():
    m = world()
    legacy = dict(m.cfg, mode="legacy")
    before = json.dumps(m.fork(legacy).finalize(), sort_keys=True, default=str)
    R.HybridIdentityResolver(CFG, BASE).resolve(m, video_id="syn")
    after = json.dumps(m.fork(legacy).finalize(), sort_keys=True, default=str)
    strip = lambda s: {k: v for k, v in json.loads(s).items() if k != "timing_seconds"}
    assert strip(before) == strip(after)
    analysis = {"jsonl": "x.jsonl", "player_identity": {"mode": "legacy"}}
    snap = copy.deepcopy(analysis)
    assert SH.after_identity(analysis, hcfg=HC.load()) is None   # the shipped config is OFF
    assert analysis == snap


def test_23_shadow_mode_never_alters_production_output():
    m = world()
    legacy = m.fork(dict(m.cfg, mode="legacy")).finalize()
    snap = json.dumps(legacy, sort_keys=True, default=str)
    tmp = tempfile.mkdtemp()
    try:
        rec = SH.run_shadow(m, "syn", legacy, CFG, BASE, out_dir=tmp)
        again = SH.run_shadow(m, "syn", legacy, CFG, BASE)
        assert json.dumps(legacy, sort_keys=True, default=str) == snap
        assert rec["production_analysis_modified"] is False
        assert rec["content_sha256"] == again["content_sha256"], "shadow reproduces"
        assert os.listdir(tmp) == ["syn.json"]
        assert rec["comparison_with_production"]["real_observations"] > 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_24_cache_isolation():
    s = Sandbox()
    try:
        a, b = s.user("alice"), s.user("bob")
        s.answer_next(a, "syn", "Player A")
        ua = s.svc.authenticate(a)
        ha = s.svc.decisions(a, "syn")
        hb = s.svc.decisions(b, "syn")
        assert ha["user"]["player_id"] and hb["user"]["player_id"] is None
        owners = {k[0][0] for k in s.svc.cache.keys()}
        assert owners == {"alice", "bob"}
        raises(SV.Forbidden, s.svc.cache.get, ("alice", "x"), "k", lambda: 1)
        assert ua.scope()[0] == "alice"
    finally:
        s.close()


def test_25_concurrent_user_sessions():
    s = Sandbox()
    try:
        toks = {u: s.user(u) for u in ("alice", "bob", "carol")}
        choice = {"alice": "Player A", "bob": "Player B", "carol": "Player C"}
        errors = []

        def run(u):
            try:
                s.answer_next(toks[u], "syn", choice[u])
            except Exception as exc:                                     # noqa: BLE001
                errors.append((u, exc))
        ts = [threading.Thread(target=run, args=(u,)) for u in toks]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        assert not errors, errors
        seen = {u: s.svc.decisions(toks[u], "syn")["user"]["reference_identity_segment_id"]
                for u in toks}
        assert seen == {"alice": "T1.0/I0", "bob": "T2.0/I0", "carol": "T3.0/I0"}
        with s.svc.store.read() as c:
            for u in toks:
                assert not ST.verify_chain(ST.statements(c, u), u)
    finally:
        s.close()


# ============================================================== extras
def test_26_configuration_refuses_typos_and_unsafe_values():
    raises(HC.HybridConfigError, HC.load, None, {"enabeld": True})
    raises(HC.HybridConfigError, HC.load, None, {"rollout": "everywhere"})
    raises(HC.HybridConfigError, HC.load, None, {"cross_video": {"min_independent_evidence": 1}})
    raises(HC.HybridConfigError, HC.load, None, {"policy": {"auto_min_category": "SOMETIMES"}})
    shipped = HC.load()
    assert shipped["enabled"] is False and HC.effective_rollout(shipped)[0] == HC.OFF


def test_27_missing_evidence_is_not_negative_evidence():
    vec = EV.vector(frames=(0, 9), provenance={"evidence": {"court": 0.9}}, decision=None,
                    candidate="P1", prev_gap_s=None, court_fraction=None,
                    anchor_similarity=None, anchors_exist=False, after_cut=False,
                    jersey_state="OFF", reid_state="OFF")
    assert set(vec) == set(EV.COMPONENTS)
    assert vec["appearance_similarity"]["status"] == EV.MISSING
    assert vec["appearance_similarity"]["value"] is None
    assert vec["jersey_similarity"]["status"] == EV.UNAVAILABLE
    assert vec["temporal_continuity"]["status"] == EV.UNAVAILABLE
    assert EV.measured_identity_components(vec) == ["court_position"]
    nv = EV.vector(frames=(0, 9), provenance={}, decision=None, candidate=None,
                   prev_gap_s=None, court_fraction=None, anchor_similarity=None,
                   anchors_exist=False, after_cut=False, jersey_state="NOT_APPROVED",
                   reid_state="OFF")
    assert nv["jersey_similarity"]["status"] == EV.NOT_VALIDATED
    for c in vec.values():
        assert c["confidence"] is None and set(c) >= {"value", "status", "validity",
                                                      "source", "frames"}


def test_28_the_user_never_sees_identity_internals():
    s = Sandbox()
    try:
        tok = s.user("alice")
        q1 = s.svc.question(tok, "syn")
        s.svc.answer(tok, "syn", q1["question_id"], "Player A")
        q2 = s.svc.question(tok, "syn")
        view = s.svc.identity(tok, "syn")
        blob = json.dumps([q1, q2, view])
        for word in ("score", "candidate", "reid", "purity", "evidence", "margin", "P1", "P2",
                     "IDF1", "embedding", "priority", "rule", "Hungarian"):
            assert word not in blob, word
        assert set(view["labels"]) <= set(P.UI_LABEL.values())
    finally:
        s.close()


def test_29_the_question_budget_is_respected():
    cfg = HC.load(override={"enabled": True, "rollout": "hybrid",
                            "questions": {"max_per_video": 1}})
    s = Sandbox(cfg=cfg)
    try:
        tok = s.user("alice")
        s.answer_next(tok, "syn", "Player A")
        assert s.svc.question(tok, "syn") is None
    finally:
        s.close()


def test_30_answers_must_match_a_question_this_user_was_asked():
    s = Sandbox()
    try:
        a, b = s.user("alice"), s.user("bob")
        q = s.svc.question(a, "syn")
        raises(SV.Forbidden, s.svc.answer, b, "syn", q["question_id"], "Player A")
        raises(SV.Forbidden, s.svc.answer, a, "syn", "q_forged", "Player A")
        raises(SV.HybridError, s.svc.answer, a, "syn", q["question_id"], "Player Z")
    finally:
        s.close()


def test_31_the_four_key_event_contract_holds_on_hybrid_output():
    doc = R.HybridIdentityResolver(CFG, BASE).resolve(world(), video_id="syn")
    res = PI.Resolution(doc)
    e = next(x for x in doc["track_map"] if x["player_id"])
    assert set(res.event_identity(e["track_id"], e["start_frame"])) == {
        "track_id", "player_id", "player_identity_confidence", "identity_state"}
    n = next(x for x in doc["track_map"] if x["hybrid_state"] == P.NEEDS_CONFIRMATION)
    assert res.player_id(n["track_id"], n["start_frame"]) is None


def test_32_identity_rows_partition_each_track_and_never_overlap():
    doc = R.HybridIdentityResolver(CFG, BASE).resolve(world(), video_id="syn")
    by = {}
    for e in doc["track_map"]:
        by.setdefault(e["track_id"], []).append(e)
    for rows in by.values():
        rows.sort(key=lambda e: e["start_frame"])
        for a, b in zip(rows, rows[1:]):
            assert a["end_frame"] < b["start_frame"]
    for e in doc["track_map"]:
        assert (e["player_id"] is not None) == (e["hybrid_state"] in P.IDENTIFIED)


def test_33_suspect_purity_is_outweighed_only_by_a_decisive_match():
    strong = dict(decision="CROSS_CUT_CONFIRMED", margin=0.62, category="MEDIUM",
                  uncapped_category="HIGH",
                  measured=["court_position", "spatial_continuity", "tracklet_continuity",
                            "pose_consistency", "appearance_similarity",
                            "temporal_continuity"])
    d = _decide(segment_purity="TRACK_SUSPECT", chain_purity="TRACK_SUSPECT", **strong)
    assert d["state"] == P.AUTO_CONFIRMED and \
        d["reason"] == "DECISIVE_MATCH_OUTWEIGHS_SUSPECT_PURITY", d
    for over in ({"segment_purity": "TRACK_IMPURE"}, {"chain_purity": "TRACK_IMPURE"},
                 {"margin": 0.3}, {"decision": "FOUNDING_FIRST_APPEARANCE"},
                 {"measured": ["court_position", "appearance_similarity"]},
                 {"uncapped_category": "MEDIUM"}):
        kw = dict(dict(segment_purity="TRACK_SUSPECT", chain_purity="TRACK_SUSPECT"),
                  **dict(strong, **over))
        assert _decide(**kw)["state"] == P.NEEDS_CONFIRMATION, over
    off = HC.load(override={"policy": {"suspect_override": {"enabled": False}}})
    assert _decide(segment_purity="TRACK_SUSPECT", chain_purity="TRACK_SUSPECT",
                   policy=off["policy"], **strong)["state"] == P.NEEDS_CONFIRMATION


def test_34_not_sure_to_which_player_gets_one_other_set_of_frames():
    def auto(iid, a, b, pid, pure=True):
        return {"identity_segment_id": iid, "state": P.AUTO_CONFIRMED, "part": "WHOLE",
                "player_id": pid, "frame_start": a, "frame_end": b, "observations": b - a + 1,
                "base": {"segment_purity": "TRACK_PURE" if pure else "TRACK_UNCERTAIN",
                         "chain_purity": "TRACK_PURE" if pure else "TRACK_UNCERTAIN"}}
    decs = [auto("A0", 0, 99, "P1", pure=False), auto("A1", 200, 899, "P1"),
            auto("A2", 1000, 1099, "P1"), auto("B0", 0, 99, "P2"), auto("B1", 300, 399, "P2")]
    first = Q.options(decs, 0)
    assert [o["identity_segment_id"] for o in first] == ["A0", "B0"]
    second = Q.options(decs, 1)
    assert [o["identity_segment_id"] for o in second] == ["A1", "B1"], second
    hyb = {"decisions": decs, "user": {"player_id": None}, "cross_video": {}}
    q0 = Q.next_question(hyb, set(), {}, 0, CFG)
    assert q0["attempt"] == 0
    q1 = Q.next_question(hyb, set(), {q0["question_id"]: "SKIPPED"}, 1, CFG)
    assert q1["attempt"] == 1 and q1["question_id"] != q0["question_id"]
    assert Q.next_question(hyb, set(), {q0["question_id"]: "S", q1["question_id"]: "S"}, 2,
                           CFG) is None


def test_35_none_of_these_leads_to_is_this_you_about_the_unknown():
    def dec(iid, a, b, state, pid=None, cand=None):
        return {"identity_segment_id": iid, "state": state, "part": "WHOLE", "player_id": pid,
                "frame_start": a, "frame_end": b, "observations": b - a + 1,
                "candidate_player_id": cand, "candidate_set": [x for x in (pid, cand) if x],
                "margin": None, "evidence": {"camera_cut_context": {"value": False}},
                "evidence_summary": {"MEASURED": []},
                "base": {"chain": iid, "player_id": pid or cand,
                         "segment_purity": "TRACK_PURE", "chain_purity": "TRACK_PURE"}}
    decs = [dec("A0", 0, 99, P.AUTO_CONFIRMED, "P1"), dec("B0", 0, 99, P.AUTO_CONFIRMED, "P2"),
            dec("U", 200, 399, P.UNKNOWN), dec("N", 400, 499, P.NEEDS_CONFIRMATION, cand="P1")]
    hyb = {"decisions": decs, "user": {"player_id": None}, "cross_video": {}}
    q0 = Q.next_question(hyb, set(), {}, 0, CFG)
    assert q0["kind"] == Q.WHICH_PLAYER and Q.NONE_OF_THESE in q0["choices"]
    q1 = Q.next_question(hyb, {"A0", "B0"}, {}, 1, CFG)          # "none of these is me"
    assert q1["kind"] == Q.IS_THIS_YOU and q1["identity_segment_ids"] == ["U"], q1
    # in the world: ruling out every confident player leaves only their own uncertain
    # segments - nothing honest is left to ask, and nothing is guessed
    s = Sandbox()
    try:
        tok = s.user("dave")
        q = s.svc.question(tok, "syn")
        s.svc.answer(tok, "syn", q["question_id"], Q.NONE_OF_THESE)
        with s.svc.store.read() as c:
            rows = ST.statements(c, "dave", "syn")
        assert len(rows) == 4 and all(r["me"] == 0 for r in rows)
        assert s.svc.question(tok, "syn") is None
        assert s.svc.identity(tok, "syn")["known"] is False
    finally:
        s.close()


def test_36_an_answered_which_player_question_is_never_offered_again():
    """Found on the development clip: after "not sure" (attempt 0) then "none of these"
    (attempt 1), attempt 1 was offered again and again."""
    def auto(iid, a, b, pid, pure=True):
        return {"identity_segment_id": iid, "state": P.AUTO_CONFIRMED, "part": "WHOLE",
                "player_id": pid, "frame_start": a, "frame_end": b, "observations": b - a + 1,
                "candidate_player_id": None, "candidate_set": [pid], "margin": None,
                "evidence": {"camera_cut_context": {"value": False}},
                "evidence_summary": {"MEASURED": []},
                "base": {"chain": iid, "player_id": pid, "segment_purity": "TRACK_PURE",
                         "chain_purity": "TRACK_PURE"}}
    decs = [auto("A0", 0, 99, "P1"), auto("A1", 200, 899, "P1"), auto("B0", 0, 99, "P2"),
            auto("B1", 300, 399, "P2")]
    hyb = {"decisions": decs, "user": {"player_id": None}, "cross_video": {}}
    q0 = Q.next_question(hyb, set(), {}, 0, CFG)
    q1 = Q.next_question(hyb, set(), {q0["question_id"]: "S"}, 1, CFG)
    assert q1["attempt"] == 1
    answered = {o["identity_segment_id"] for o in q1["options"]}       # "none of these"
    q2 = Q.next_question(hyb, answered, {q0["question_id"]: "S"}, 2, CFG)
    assert q2 is None or q2["kind"] != Q.WHICH_PLAYER, q2


def test_37_lower_body_evidence_is_counted():
    """Found on the validation clip: the lower-body channel was missing, so a decisive match
    (court, tracklet, pose, appearance, lower body) counted 4 components, not 5."""
    ev = {"court": 1.0, "footpoint": None, "motion": None, "tracklet": 0.9989, "pose": 0.8431,
          "appearance": 1.0, "lower_body": 0.9891, "jersey": None, "reid": None}
    row = {"provenance": {"evidence": ev}, "cross_cut": {
        "decision": "CROSS_CUT_CONFIRMED", "candidates": [
            {"player_id": "P1", "score": 0.9761}, {"player_id": "P2", "score": 0.35}]}}
    assert R.stage_measured(row) == 5
    vec = EV.vector(frames=(0, 9), provenance={"evidence": ev}, decision="CROSS_CUT_CONFIRMED",
                    candidate="P1", prev_gap_s=None, court_fraction=None,
                    anchor_similarity=None, anchors_exist=False, after_cut=False,
                    jersey_state="OFF", reid_state="OFF")
    assert vec["lower_body_similarity"]["status"] == EV.MEASURED
    measured = EV.measured_identity_components(vec)
    d = _decide(segment_purity="TRACK_SUSPECT", chain_purity="TRACK_SUSPECT",
                decision="CROSS_CUT_CONFIRMED", margin=R.margin_of(row), measured=measured,
                category="MEDIUM", uncapped_category="HIGH")
    assert d["state"] == P.AUTO_CONFIRMED, (measured, d)


# ============================================================== 38-47 policy v3 regression
# The development clip's two same-team false merges (reports/HYBRID_IDENTITY_SAME_TEAM_FAILURE_
# ANALYSIS.md), rebuilt synthetically: (1) same-kit teammates swap at a crossing V4 kept WITHOUT
# verification, inside one tracker segment V6-P calls pure; (2) a player carried across a
# tracker jump onto someone else. Each world is run with the fix OFF (it must reproduce the
# merge) and ON (it must not), plus the crossings the fix must leave alone.
OFF_V3 = HC.load(override={"enabled": True, "rollout": "hybrid",
                           "policy": {"segment_boundaries": {"enabled": False}}})


def crossing(swap, measure=False):
    """Same-kit teammates X (lower body C) and Y (D) cross at f150 (H.crossing_world).
    Unmeasurable: V4 has nothing to compare and keeps the tracker identity unverified
    (NO_MEASURABLE_EVIDENCE). measure: lower body only (CONTRADICTION_NOT_STRONG on a swap)."""
    w, person = H.crossing_world(swap)
    if not measure:
        return w.manager(dict(BASE), appearance=False), person
    m = w.manager(dict(BASE))
    H.low_of(m, person)
    return m, person


def jump(metres, teammate_tracked=False):
    """Track 1 follows X, then jumps `metres` onto Y (same kit) and stays on Y."""
    w = L.World(300)
    w.walk(1, 0, 149, (1.0, 10.0), (1.5, 10.0))
    if teammate_tracked:
        w.walk(2, 0, 149, (1.5 + metres, 10.5), (1.5 + metres, 10.0))
    w.walk(1, 150, 299, (1.5 + metres, 10.0), (1.0 + metres, 10.5))
    return w.manager(dict(BASE)), (lambda tid, f: {1: "X" if f < 150 else "Y", 2: "Y"}[tid])


def people_of(d, person):
    return {person(d["track_id"], f) for f in range(d["frame_start"], d["frame_end"] + 1)}


def merged(hyb, person):
    """player_id -> the people its identified segments cover, where that is more than one."""
    by = {}
    for d in hyb["decisions"]:
        if d["player_id"] is not None:
            by.setdefault(d["player_id"], set()).update(people_of(d, person))
    return {p: s for p, s in by.items() if len(s) > 1}


def core(hyb):
    return [(d["identity_segment_id"], d["part"], d["frame_start"], d["frame_end"], d["state"],
             d["player_id"]) for d in hyb["decisions"]]


def run(cfg, m, **kw):
    return R.HybridIdentityResolver(cfg, BASE).resolve(m, video_id="syn", **kw)["hybrid"]


def test_38_same_kit_swap_at_an_unverified_crossing_is_split_never_merged():
    m, person = crossing(swap=True)
    off = run(OFF_V3, m)
    assert merged(off, person), "the fixture must reproduce the false merge with the fix off"
    hyb = run(CFG, m)
    assert not merged(hyb, person), merged(hyb, person)
    d = by_seg(hyb)
    assert [d[f"T1.0/I{k}"]["part"] for k in range(3)] == [P.PART_BEFORE, P.PART_TRANSITION,
                                                          P.PART_AFTER]
    assert d["T1.0/I1"]["state"] == P.UNKNOWN
    for k in (0, 2):
        x = d[f"T1.0/I{k}"]
        assert x["state"] == P.NEEDS_CONFIRMATION and x["player_id"] is None
        assert x["reason"] == "UNVERIFIED_CROSSING_IN_TRACKER_SEGMENT"
        assert len(people_of(x, person)) == 1, "each side of the boundary is one person"
    ev = d["T1.0/I1"]["boundary_evidence"][0]
    assert ev["kind"] == "UNVERIFIED_CROSSING" and ev["reason"] == "NO_MEASURABLE_EVIDENCE"
    assert ev["partner_tracks"] == [2] and ev["v4"]["1-2"]["why"] == "NO_MEASURABLE_EVIDENCE"
    assert d["T1.0/I0"]["boundary_evidence"] == d["T1.0/I1"]["boundary_evidence"]
    # version pin: updated deliberately for the policy v4 resolver (hybrid_resolver/3)
    assert d["T1.0/I0"]["decision_version"] == R.RESOLVER_VERSION == "hybrid_resolver/3"


def test_39_one_channel_same_kit_swap_keeps_both_boundary_sources():
    m, person = crossing(swap=True, measure=True)
    for cfg in (OFF_V3, CFG):
        assert not merged(run(cfg, m), person), "V6-P already catches this one"
    t = by_seg(run(CFG, m))["T1.0/I1"]
    kinds = {s["kind"] for s in t["boundary_evidence"]}
    assert kinds == {"PURITY_CHANGE_RUN", "UNVERIFIED_CROSSING"}, kinds
    assert any(s.get("reason") == "CONTRADICTION_NOT_STRONG" for s in t["boundary_evidence"])


def test_40_an_ambiguous_crossing_without_a_swap_stays_unresolved_never_forced():
    m, person = crossing(swap=False)
    hyb = run(CFG, m)
    for d in hyb["decisions"]:
        assert d["player_id"] is None, "nothing may be forced across an unverified crossing"
        if d["part"] != P.PART_TRANSITION:
            assert d["state"] == P.NEEDS_CONFIRMATION
            assert d["candidate_player_id"] == d["base"]["player_id"]
    # a crossing V4 VERIFIED (the lower body agrees) is no boundary: whole and automatic
    m, person = crossing(swap=False, measure=True)
    on, off = run(CFG, m), run(OFF_V3, m)
    assert core(on) == core(off)
    assert all(d["part"] == P.PART_WHOLE and d["state"] == P.AUTO_CONFIRMED
               for d in on["decisions"])


def test_41_cross_team_and_measured_different_kit_crossings_are_untouched():
    w = L.World(300)
    w.walk(1, 0, 299, (0.5, 5.6), (5.5, 5.6))
    w.walk(2, 0, 299, (5.5, 7.8), (0.5, 7.8), kit="B")
    m = w.manager(dict(BASE))
    on = run(CFG, m)
    assert core(on) == core(run(OFF_V3, m))
    assert all(d["state"] == P.AUTO_CONFIRMED for d in on["decisions"])
    # different shirts: V4 measures the swap itself and re-associates; nothing is merged
    w, person = H.crossing_world(swap=True)
    m = T4.swap_world(cfg=dict(BASE))
    on = run(CFG, m)
    assert not merged(on, person)
    assert not any(s["kind"] == "UNVERIFIED_CROSSING" for d in on["decisions"]
                   for s in d.get("boundary_evidence") or [])


def test_42_a_player_carried_across_a_track_jump_is_never_automatic():
    m, person = jump(2.0)                                   # a KINEMATIC_JUMP onto Y
    off = run(OFF_V3, m)
    assert merged(off, person), "the fixture must reproduce the carry with the fix off"
    hyb = run(CFG, m)
    assert not merged(hyb, person), merged(hyb, person)
    x = by_seg(hyb)["T1.1/I0"]
    assert x["state"] == P.NEEDS_CONFIRMATION and x["player_id"] is None
    assert x["reason"] == "IDENTITY_CARRIED_ACROSS_TRACK_JUMP"
    c = x["carried_across_jump"]
    assert c["carried_from_segment"] == "T1.0" and c["split_reason"] == "KINEMATIC_JUMP"
    assert by_seg(hyb)["T1.0/I0"]["state"] == P.AUTO_CONFIRMED, "the side before is kept"
    # the rule on rows (as test 10 does): a TELEPORT carry past a short uncertain blip is
    # flagged; the same row with a decisive cross-cut match of its own is not (that match
    # decides; same-kit teammates can still fool it - reported as unresolved, not fixed here)
    res = R.HybridIdentityResolver(CFG, BASE)
    f = types.SimpleNamespace(fps=30.0, tracklets=[])
    rows = [{"segment_id": "T9.0", "track_id": 9, "start_frame": 0, "end_frame": 99,
             "canonical_state": PI.CONFIRMED_PLAYER, "player_id": "P1"},
            {"segment_id": "T9.1", "track_id": 9, "start_frame": 100, "end_frame": 103,
             "canonical_state": PI.IDENTITY_UNCERTAIN, "player_id": "P7",
             "split_reason": "TELEPORT"},
            {"segment_id": "T9.2", "track_id": 9, "start_frame": 104, "end_frame": 199,
             "canonical_state": PI.CONFIRMED_PLAYER, "player_id": "P1",
             "split_reason": "KINEMATIC_JUMP",
             "cross_cut": {"decision": "NEW_PLAYER_NO_EXISTING_MATCH"}}]
    c = res.identity_segments(f, rows)["T9.2"][0]["carried_across_jump"]
    assert c["carried_from_segment"] == "T9.0" and c["segments_between"] == ["T9.1"]
    rows[2]["split_reason"] = "TELEPORT"
    assert res.identity_segments(f, rows)["T9.2"][0].get("carried_across_jump")
    rows[2]["cross_cut"] = {"decision": "CROSS_CUT_CONFIRMED", "candidates": [
        {"player_id": "P1", "score": 0.95}, {"player_id": "P2", "score": 0.3}]}
    assert not res.identity_segments(f, rows)["T9.2"][0].get("carried_across_jump")
    # the base re-associated the jump itself (the teammate's own track ended there): untouched
    m, person = jump(2.0, teammate_tracked=True)
    on = run(CFG, m)
    assert core(on) == core(run(OFF_V3, m)) and not merged(on, person)
    assert not any(d.get("carried_across_jump") for d in on["decisions"])
    # the policy: a user's own anchor still wins; nothing else does
    assert _decide(carried_across_jump=True)["state"] == P.NEEDS_CONFIRMATION
    assert _decide(carried_across_jump=True, source="USER_CONFIRMED")["state"] == \
        P.USER_CONFIRMED


def test_43_a_statement_about_one_part_stays_on_that_part_and_out_of_the_gallery():
    m, person = crossing(swap=True)
    b = by_seg(run(CFG, m))["T1.0/I0"]
    st = [{"statement_id": "s1", "identity_segment_id": "T1.0/I0", "me": True, "seq": 1,
           "created_at": "t1", "corrected": False, "frames": [b["frame_start"], b["frame_end"]]}]
    hyb = run(CFG, m, statements=st)
    d = by_seg(hyb)
    assert d["T1.0/I0"]["state"] == P.USER_CONFIRMED
    assert d["T1.0/I1"]["state"] == P.UNKNOWN
    assert d["T1.0/I2"]["state"] != P.USER_CONFIRMED and not d["T1.0/I2"]["is_user"]
    assert hyb["user"]["anchors_passed_to_base"] == [], "a partial answer stays local"
    assert d["T2.0/I2"]["state"] in (P.NEEDS_CONFIRMATION, P.UNKNOWN), \
        "the user's frames on the other track are not claimed without evidence"
    up = "P1"
    for x in hyb["decisions"]:
        if x["part"] != P.PART_WHOLE:          # never, even were it automatic and the user's
            forced = dict(x, player_id=up, state=P.AUTO_CONFIRMED)
            assert not G.admission(forced, hyb["decisions"], up, CFG, 30.0)["admitted"], \
                x["identity_segment_id"]
        elif x["state"] != P.AUTO_CONFIRMED:
            assert not G.admission(dict(x, player_id=up), hyb["decisions"], up, CFG,
                                   30.0)["admitted"], x["identity_segment_id"]


def test_44_a_statement_is_never_retargeted_onto_other_frames():
    m, person = crossing(swap=True)
    whole = by_seg(run(OFF_V3, m))["T1.0/I0"]
    assert whole["part"] == P.PART_WHOLE
    st = [{"statement_id": "s1", "identity_segment_id": "T1.0/I0", "me": True, "seq": 1,
           "created_at": "t1", "corrected": False,
           "frames": [whole["frame_start"], whole["frame_end"]]}]
    hyb = run(CFG, m, statements=st)
    assert by_seg(hyb)["T1.0/I0"]["state"] != P.USER_CONFIRMED
    na = hyb["user"]["statements_not_applied"]
    assert [x["reason"] for x in na] == ["SEGMENT_SPAN_CHANGED"], na
    assert na[0]["current_frames"] == [by_seg(hyb)["T1.0/I0"]["frame_start"],
                                       by_seg(hyb)["T1.0/I0"]["frame_end"]]
    assert hyb["user"]["statements_applied"] == 0
    off = run(OFF_V3, m, statements=st)            # where it was made, it still applies
    assert by_seg(off)["T1.0/I0"]["state"] == P.USER_CONFIRMED
    assert off["user"]["statements_not_applied"] == []
    # through the service: an answer given under one segmentation is not counted for another
    s = Sandbox(loaders={"syn": lambda: crossing(swap=True)[0]}, cfg=OFF_V3)
    try:
        tok = s.user("alice")
        s.answer_next(tok, "syn", "Player A")
        with s.svc.store.read() as c:
            said = [x for x in ST.statements(c, "alice", "syn") if x["me"]]
        assert len(said) == 1
        iid = said[0]["identity_segment_id"]
        on = SV.HybridIdentityService(CFG, BASE, root=s.tmp)
        on.register_video("syn", lambda: crossing(swap=True)[0])
        res = on.resolution(tok, "syn")["hybrid"]
        now = by_seg(res)
        assert now[iid]["part"] != P.PART_WHOLE, "the answered segment is re-cut by the fix"
        assert iid in {x["identity_segment_id"] for x in res["user"]["statements_not_applied"]}
        assert now[iid]["state"] != P.USER_CONFIRMED
        q = on.question(tok, "syn")
        assert q is not None, "the re-cut segment's question is open again, not 'answered'"
    finally:
        s.close()


def test_45_the_fix_is_one_switch_and_configuration_refuses_typos():
    shipped = HC.load()
    assert shipped["enabled"] is False, "the layer itself still ships off"
    sb = shipped["policy"]["segment_boundaries"]
    assert sb["enabled"] is True and set(sb["unverified_reasons"]) == {
        "NO_MEASURABLE_EVIDENCE", "CONTRADICTION_NOT_STRONG"}
    assert set(sb["jump_split_reasons"]) == {"KINEMATIC_JUMP", "TELEPORT"}
    assert sb["same_half_only"] is True
    raises(HC.HybridConfigError, HC.load, None,
           {"policy": {"segment_boundaries": {"enabeld": True}}})
    m, person = crossing(swap=True)
    off = run(OFF_V3, m)
    assert not any(d.get("boundary_evidence") or d.get("carried_across_jump")
                   for d in off["decisions"])


def test_46_two_unverified_crossings_give_positional_parts_that_partition():
    w = L.World(600)
    for tid, xs in ((1, (1.0, 3.0, 5.0, 3.0, 1.0)), (2, (5.0, 3.0, 1.0, 3.0, 5.0))):
        for k in range(4):
            w.walk(tid, 150 * k, 150 * k + 149, (xs[k], 10.0), (xs[k + 1], 10.0))
    m = w.manager(dict(BASE), appearance=False)
    doc = R.HybridIdentityResolver(CFG, BASE).resolve(m, video_id="syn")
    parts = [d for d in doc["hybrid"]["decisions"] if d["track_id"] == 1]
    assert [d["part"] for d in parts] == [P.PART_BEFORE, P.PART_TRANSITION, P.PART_BETWEEN,
                                          P.PART_TRANSITION, P.PART_AFTER], \
        [d["part"] for d in parts]
    assert [d["identity_segment_id"] for d in parts] == [f"T1.0/I{k}" for k in range(5)]
    assert parts[0]["frame_start"] == 0 and parts[-1]["frame_end"] == 599
    for a, b in zip(parts, parts[1:]):
        assert a["frame_end"] + 1 == b["frame_start"], "parts partition the tracker segment"
    assert all(d["player_id"] is None for d in parts)
    rows = [e for e in doc["track_map"] if e["track_id"] == 1]
    assert [e["identity_segment_id"] for e in rows] == [d["identity_segment_id"] for d in parts]


def test_47_legacy_output_is_unchanged_by_the_fix():
    for m in (crossing(swap=True)[0], jump(2.0)[0]):
        legacy = dict(m.cfg, mode="legacy")
        before = json.dumps(m.fork(legacy).finalize(), sort_keys=True, default=str)
        run(CFG, m)
        run(OFF_V3, m)
        after = json.dumps(m.fork(legacy).finalize(), sort_keys=True, default=str)
        strip = lambda s: {k: v for k, v in json.loads(s).items() if k != "timing_seconds"}
        assert strip(before) == strip(after)
    assert SH.production_identity_section()["mode"] == "legacy"


def test_48_a_pair_measured_on_opposite_halves_is_no_boundary():
    """An invisible swap needs both people on one half; a pair MEASURED on opposite halves
    (PI's own court-side definition) is not split, and is recorded as considered. A side that
    cannot be measured (too few court positions, or too near the net) is still a boundary."""
    res = R.HybridIdentityResolver(CFG, BASE)

    def world_rows(y2, partner_court=True, why="NO_MEASURABLE_EVIDENCE"):
        def obs(y, court):
            return [types.SimpleNamespace(frame=k, real=True,
                                          court=(3.0, y) if court else None)
                    for k in range(200)]
        f = types.SimpleNamespace(fps=30.0, tracklets=[
            types.SimpleNamespace(id="T1.0", track_id=1, real_obs=obs(10.0, True)),
            types.SimpleNamespace(id="T2.0", track_id=2, real_obs=obs(y2, partner_court))])
        g = {"id": "E1", "f0": 90, "f1": 110, "pairs": [[1, 2], [2, 3]],
             "v4_decision": "PRESERVED_UNCERTAIN",
             "v4_pairs": {"1-2": {"verdict": "TRACKER_CONSISTENT", "why": why},
                          "2-3": {"verdict": "TRACKER_CONSISTENT",
                                  "why": "NO_MEASURABLE_EVIDENCE"}}}
        rows = [{"segment_id": f"T{k}.0", "track_id": k, "start_frame": 0, "end_frame": 199,
                 "canonical_state": PI.CONFIRMED_PLAYER, "player_id": f"P{k}",
                 "intervals": [{"start_frame": 80, "end_frame": 120,
                                "state": PI.IDENTITY_UNCERTAIN, "group": "E1",
                                "reason": "|".join(sorted({why, "NO_MEASURABLE_EVIDENCE"})),
                                "crossing": g}]}
                for k in (1, 2)]
        return f, rows

    split = [P.PART_BEFORE, P.PART_TRANSITION, P.PART_AFTER]
    f, rows = world_rows(3.0)                                  # near vs far: no swap possible
    parts = res.identity_segments(f, rows)["T1.0"]
    assert [p["part"] for p in parts] == [P.PART_WHOLE]
    ns = parts[0]["crossings_not_split"][0]
    assert ns["kind"] == "CROSS_NET_PAIR_NOT_SPLIT" and ns["group"] == "E1"
    assert ns["court_sides"] == {"1": "near", "2": "far"}
    f, rows = world_rows(9.0)                                  # both near: a boundary
    assert [p["part"] for p in res.identity_segments(f, rows)["T1.0"]] == split
    f, rows = world_rows(6.4)                                  # within 1 m of the net: unknown
    assert [p["part"] for p in res.identity_segments(f, rows)["T1.0"]] == split
    f, rows = world_rows(3.0, partner_court=False)             # partner side unmeasured
    assert [p["part"] for p in res.identity_segments(f, rows)["T1.0"]] == split
    # the interval's reason pools the group; V4 VERIFIED this track's own pair (another pair
    # of the group was not): no boundary for this track, recorded as considered
    f, rows = world_rows(9.0, why="EVIDENCE_AGREES")
    parts = res.identity_segments(f, rows)["T1.0"]
    assert [p["part"] for p in parts] == [P.PART_WHOLE]
    assert parts[0]["crossings_not_split"][0]["kind"] == "ONLY_VERIFIED_PAIRS_NOT_SPLIT"
    off = R.HybridIdentityResolver(HC.load(override={
        "enabled": True, "rollout": "hybrid",
        "policy": {"segment_boundaries": {"same_half_only": False}}}), BASE)
    f, rows = world_rows(3.0)
    assert [p["part"] for p in off.identity_segments(f, rows)["T1.0"]] == split


def test_50_uncertain_rows_get_the_same_boundaries_but_never_an_identity():
    """An uncertain row is a question unit: split at its unverified crossing it cannot carry
    one "Yes, this is me" across two people. Off-court rows are never split."""
    def rows_for(state):
        obs = [types.SimpleNamespace(frame=k, real=True, court=(3.0, 10.0)) for k in range(200)]
        f = types.SimpleNamespace(fps=30.0, tracklets=[
            types.SimpleNamespace(id=f"T{k}.0", track_id=k, real_obs=obs) for k in (1, 2)])
        g = {"id": "E1", "f0": 90, "f1": 110, "pairs": [[1, 2]],
             "v4_pairs": {"1-2": {"verdict": "TRACKER_CONSISTENT",
                                  "why": "NO_MEASURABLE_EVIDENCE"}}}
        rows = [{"segment_id": "T1.0", "track_id": 1, "start_frame": 0, "end_frame": 199,
                 "canonical_state": state, "player_id": "P4",
                 "intervals": [{"start_frame": 80, "end_frame": 120,
                                "state": PI.IDENTITY_UNCERTAIN, "group": "E1",
                                "reason": "NO_MEASURABLE_EVIDENCE", "crossing": g}]}]
        return f, rows
    res = R.HybridIdentityResolver(CFG, BASE)
    f, rows = rows_for(PI.IDENTITY_UNCERTAIN)
    parts = res.identity_segments(f, rows)["T1.0"]
    assert [p["part"] for p in parts] == [P.PART_BEFORE, P.PART_TRANSITION, P.PART_AFTER]
    for p in parts:
        d = _decide(part=p["part"], canonical_state=PI.IDENTITY_UNCERTAIN, base_player=None,
                    candidate="P4", part_reason=p.get("part_reason"))
        assert d["player_id"] is None and d["state"] in (P.NEEDS_CONFIRMATION, P.UNKNOWN)
    f, rows = rows_for(PI.OFF_COURT_PERSON)
    assert [p["part"] for p in res.identity_segments(f, rows)["T1.0"]] == [P.PART_WHOLE]
    only = R.HybridIdentityResolver(HC.load(override={
        "enabled": True, "rollout": "hybrid",
        "policy": {"segment_boundaries": {"confirmed_rows_only": True}}}), BASE)
    f, rows = rows_for(PI.IDENTITY_UNCERTAIN)
    assert [p["part"] for p in only.identity_segments(f, rows)["T1.0"]] == [P.PART_WHOLE]


# ============================================================== 51-64 policy v4 (resolution)
def swap_sandbox():
    return Sandbox(loaders={"syn": lambda: crossing(swap=True)[0]})


def test_51_crossing_events_are_first_class_auditable_records():
    m, person = crossing(swap=True)
    hyb = run(CFG, m)
    assert hyb["crossing_model"]["status"] == "DISABLED"
    ev = hyb["crossing_events"][0]
    for k in ("event_id", "video_id", "tracks", "track_segments", "frames", "time_s", "groups",
              "windows", "sides", "evidence", "statistic", "hypotheses", "model_decision",
              "outcome", "outcome_source", "needs_user_confirmation", "ref_digest", "v4"):
        assert k in ev, k
    assert set(ev["hypotheses"]) == {"CONTINUE", "SWAP"}
    assert ev["outcome"] == "NEEDS_USER_CONFIRMATION" and ev["needs_user_confirmation"]
    assert ev["model_decision"]["reason"] == "NO_CALIBRATED_MODEL"
    # without a calibrated model the identities are exactly policy v3's
    off = HC.load(override={"enabled": True, "rollout": "hybrid",
                            "questions": {"verdict_questions": False}})
    assert core(hyb) == core(run(off, m))


def test_52_only_a_calibrated_release_eligible_pinned_model_can_decide():
    raises(HC.HybridConfigError, HC.load, None,
           {"policy": {"crossing_resolution": {"enabled": True}}})
    raises(HC.HybridConfigError, HC.load, None,
           {"policy": {"crossing_resolution": {"channels": "arm9"}}})
    tmp = tempfile.mkdtemp()
    try:
        def model_file(meta):
            p = os.path.join(tmp, f"m{len(os.listdir(tmp))}.json")
            json.dump({"weights": {"size": 1.0}, "scales": {"size": 1.0}, "threshold": 1.0,
                       "meta": meta}, open(p, "w"))
            import hashlib
            return p, hashlib.sha256(open(p, "rb").read()).hexdigest()
        for meta in ({"benchmark_only": True, "release_eligible": True},
                     {"release_eligible": False}):
            p, h = model_file(meta)
            raises(HC.HybridConfigError, HC.load, None, {"policy": {"crossing_resolution": {
                "enabled": True, "model_file": p, "model_sha256": h}}})
        p, h = model_file({"release_eligible": True})
        raises(HC.HybridConfigError, HC.load, None, {"policy": {"crossing_resolution": {
            "enabled": True, "model_file": p, "model_sha256": "0" * 64}}})
        ok = HC.load(override={"enabled": True, "policy": {"crossing_resolution": {
            "enabled": True, "model_file": p, "model_sha256": h}}})
        model, st = HC.crossing_model(ok)
        assert model is not None and st["status"] == "CALIBRATED"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_53_decided_crossings_join_or_keep_apart_never_assign_silently():
    """Rows-level: a SAME resolution removes the boundary; a DIFFERENT one keeps it and makes
    the partner's earlier player the candidate of the piece after it - never an identity."""
    res = R.HybridIdentityResolver(CFG, BASE)
    obs = [types.SimpleNamespace(frame=k, real=True, court=(3.0, 10.0)) for k in range(200)]
    f = types.SimpleNamespace(fps=30.0, tracklets=[
        types.SimpleNamespace(id=f"T{k}.0", track_id=k, real_obs=obs) for k in (1, 2)])
    g = {"id": "E1", "f0": 90, "f1": 110, "pairs": [[1, 2]],
         "v4_pairs": {"1-2": {"verdict": "TRACKER_CONSISTENT",
                              "why": "NO_MEASURABLE_EVIDENCE"}}}

    def rows(outcome):
        return [{"segment_id": "T1.0", "track_id": 1, "start_frame": 0, "end_frame": 199,
                 "canonical_state": PI.CONFIRMED_PLAYER, "player_id": "P1",
                 "intervals": [{"start_frame": 80, "end_frame": 120,
                                "state": PI.IDENTITY_UNCERTAIN, "group": "E1",
                                "reason": "NO_MEASURABLE_EVIDENCE", "crossing": g,
                                "resolution": {2: {"outcome": outcome, "source": "EVIDENCE",
                                                   "partner_player_before": "P2"}}}]}]
    same = res.identity_segments(f, rows("SAME_IDENTITY"))["T1.0"]
    assert [p["part"] for p in same] == [P.PART_WHOLE]
    assert same[0]["crossings_not_split"][0]["kind"] == "RESOLVED_SAME_IDENTITY"
    diff = res.identity_segments(f, rows("DIFFERENT_IDENTITIES"))["T1.0"]
    assert [p["part"] for p in diff] == [P.PART_BEFORE, P.PART_TRANSITION, P.PART_AFTER]
    assert diff[2]["part_reason"] == "IDENTITY_CHANGED_AT_CROSSING"
    assert diff[2]["candidate_override"] == "P2"
    d = _decide(part=P.PART_AFTER, candidate="P2", part_reason="IDENTITY_CHANGED_AT_CROSSING")
    assert d["state"] == P.NEEDS_CONFIRMATION and d["player_id"] is None
    open_ = res.identity_segments(f, rows("NEEDS_USER_CONFIRMATION"))["T1.0"]
    assert [p["part"] for p in open_] == [P.PART_BEFORE, P.PART_TRANSITION, P.PART_AFTER]


def test_54_one_continuity_answer_restores_a_segment_split_at_a_benign_crossing():
    m, person = crossing(swap=False)
    hyb = run(CFG, m)
    assert not any(d["state"] == P.AUTO_CONFIRMED for d in hyb["decisions"])
    unit = next(u for u in hyb["verdict_units"] if u["target"] == "C:T1.0")
    assert unit["if_confirmed_state"] == P.AUTO_CONFIRMED and unit["value"] > 0
    st = [{"statement_id": "v1", "identity_segment_id": "C:T1.0", "me": True, "seq": 1,
           "created_at": "t", "corrected": False, "kind": "CONTINUITY",
           "ref_digest": unit["ref_digest"]}]
    after = run(CFG, m, statements=st)
    d = by_seg(after)
    assert d["T1.0/I0"]["part"] == P.PART_WHOLE and d["T1.0/I0"]["state"] == P.AUTO_CONFIRMED
    assert d["T2.0/I0"]["part"] == P.PART_WHOLE, "the crossing is settled for both tracks"
    assert not merged(after, person)
    ev = after["crossing_events"][0]
    assert ev["outcome"] == "SAME_IDENTITY" and ev["outcome_source"] == "USER_CONTINUITY"
    assert ev["statement_id"] == "v1" and after["verdicts"]["applied"] == {
        "C:T1.0": {"statement_id": "v1", "same": True}}


def test_55_continuity_no_then_crossing_question_localizes_a_swap():
    s = swap_sandbox()
    try:
        tok = s.user("alice")
        q = s.svc.question(tok, "syn")
        assert q["kind"] == Q.CONTINUITY and "review_card" in q
        card = s.svc.review_card(tok, "syn", q["question_id"])
        assert len(card["items"]) == len(q["identity_segment_ids"]) >= 2
        s.svc.answer(tok, "syn", q["question_id"], Q.NOT_THE_SAME)
        q2 = s.svc.question(tok, "syn")
        assert q2["kind"] == Q.CROSSING
        card = s.svc.review_card(tok, "syn", q2["question_id"])
        assert [p["label"] for p in card["people"]] == ["Player 1", "Player 2"]
        assert card["sequence"] and all(p["before"]["frames"] and p["after"]["frames"]
                                        for p in card["people"])
        assert set(card["hypotheses"]) == {Q.NO_SWAP, Q.SWAPPED, Q.NOT_SURE}
        blob = json.dumps(card)
        assert "T1." not in blob and "P1" not in blob and "score" not in blob
        s.svc.answer(tok, "syn", q2["question_id"], Q.SWAPPED)
        hyb = s.svc.decisions(tok, "syn")
        d = by_seg(hyb)
        assert d["T1.0/I2"]["candidate_player_id"] == d["T2.0/I0"]["base"]["player_id"]
        assert d["T1.0/I2"]["player_id"] is None and d["T1.0/I2"]["reason"] == \
            "IDENTITY_CHANGED_AT_CROSSING"
        assert hyb["crossing_events"][0]["outcome_source"] == "USER_CROSSING"
        q3 = s.svc.question(tok, "syn")
        assert q3 is None or q3["kind"] != Q.CONTINUITY, "no question about settled crossings"
    finally:
        s.close()


def test_56_verdicts_are_never_retargeted_onto_changed_frames():
    m, person = crossing(swap=False)
    st = [{"statement_id": "v1", "identity_segment_id": "C:T1.0", "me": True, "seq": 1,
           "created_at": "t", "corrected": False, "kind": "CONTINUITY",
           "ref_digest": "0123456789abcdef"},
          {"statement_id": "v2", "identity_segment_id": "X1-2@1-2", "me": True, "seq": 2,
           "created_at": "t", "corrected": False, "kind": "CROSSING", "ref_digest": "x"}]
    hyb = run(CFG, m, statements=st)
    na = {x["target"]: x["reason"] for x in hyb["verdicts"]["not_applied"]}
    assert na == {"C:T1.0": "UNIT_CHANGED", "X1-2@1-2": "EVENT_NOT_IN_THIS_RESOLUTION"}
    assert not any(d["state"] == P.AUTO_CONFIRMED for d in hyb["decisions"])


def test_57_not_sure_is_final_until_what_was_shown_changes():
    s = swap_sandbox()
    try:
        tok = s.user("alice")
        q = s.svc.question(tok, "syn")
        s.svc.answer(tok, "syn", q["question_id"], Q.NOT_SURE)
        q2 = s.svc.question(tok, "syn")
        assert q2 is None or q2.get("identity_segment_ids") != q["identity_segment_ids"]
    finally:
        s.close()


def test_58_the_question_budget_stops_offering_not_resolving():
    s = Sandbox(loaders={"syn": lambda: crossing(swap=False)[0]},
                cfg=HC.load(override={"enabled": True, "rollout": "hybrid",
                                      "questions": {"max_per_video": 1}}))
    try:
        tok = s.user("alice")
        q = s.svc.question(tok, "syn")
        s.svc.answer(tok, "syn", q["question_id"], Q.NOT_SURE)
        assert s.svc.question(tok, "syn") is None, "the system stops offering"
        q2 = s.svc.question(tok, "syn", more=True)
        assert q2 is not None and q2["question_id"] != q["question_id"], \
            "a person who asks for more keeps getting the next most useful question"
    finally:
        s.close()


def test_59_a_verdict_can_be_corrected_and_followed_by_another_answer():
    s = Sandbox(loaders={"syn": lambda: crossing(swap=False)[0]})
    try:
        tok = s.user("alice")
        q = s.svc.question(tok, "syn")
        assert q["kind"] == Q.CONTINUITY
        s.svc.answer(tok, "syn", q["question_id"], Q.SAME_THROUGHOUT)
        hyb = s.svc.decisions(tok, "syn")
        assert any(d["state"] == P.AUTO_CONFIRMED for d in hyb["decisions"])
        target = next(t for t in hyb["verdicts"]["applied"])
        raises(SV.Conflict, s.svc.correct_verdict, tok, "syn", target, True, "same again")
        out = s.svc.correct_verdict(tok, "syn", target, False, "looked again: two people")
        assert out["changed_decisions"]
        hyb = s.svc.decisions(tok, "syn")
        assert not any(d["state"] == P.AUTO_CONFIRMED for d in hyb["decisions"])
        with s.svc.store.read() as c:
            sts = [x for x in ST.statements(c, "alice", "syn") if x["identity_segment_id"] == target]
            assert ST.verify_chain(ST.statements(c, "alice"), "alice") == []
        assert [x["kind"] for x in sts] == [Q.CONTINUITY, "CORRECTION"], "appended, not replaced"
        q2 = s.svc.question(tok, "syn")             # another answer after the correction
        if q2 is not None:
            s.svc.answer(tok, "syn", q2["question_id"], Q.NOT_SURE)
    finally:
        s.close()


def test_60_an_interrupted_answer_leaves_no_partial_record():
    s = Sandbox()
    try:
        tok = s.user("alice")
        q = s.svc.question(tok, "syn")
        with s.svc.store.read() as c:
            n0 = len(ST.statements(c, "alice"))

        def boom(*a, **k):
            raise RuntimeError("power cut")
        s.svc._anchor = boom
        raises(RuntimeError, s.svc.answer, tok, "syn", q["question_id"], q["choices"][0])
        with s.svc.store.read() as c:
            assert len(ST.statements(c, "alice")) == n0
            assert ST.verify_chain(ST.statements(c, "alice"), "alice") == []
    finally:
        s.close()


def test_61_malformed_requests_are_refused():
    s = swap_sandbox()
    try:
        tok = s.user("alice")
        q = s.svc.question(tok, "syn")
        raises(SV.HybridError, s.svc.answer, tok, "syn", q["question_id"], "PROBABLY")
        raises(SV.Forbidden, s.svc.review_card, tok, "syn", "q_0000000000000000")
        raises(SV.HybridError, s.svc.correct_verdict, tok, "syn", "T1.0/I0", True, "x")
        raises(SV.HybridError, s.svc.correct_verdict, tok, "syn", "C:T1.0", True, " ")
        raises(SV.NotFound, s.svc.correct_verdict, tok, "syn", "C:T99.0", True, "x")
        other = s.user("bob")
        raises(SV.Forbidden, s.svc.review_card, other, "syn", q["question_id"])
    finally:
        s.close()


def test_62_a_broken_crossing_model_never_breaks_identity():
    m, person = crossing(swap=True)
    cfg = copy.deepcopy(CFG)
    cfg["policy"]["crossing_resolution"].update(enabled=True, model_file="missing.json",
                                                model_sha256="0" * 64)
    res = R.HybridIdentityResolver(cfg, BASE)                 # an unvalidated, broken config
    assert res.crossing_model is None and res.crossing_model_status["status"] == "INVALID"
    hyb = res.resolve(m, video_id="syn")["hybrid"]
    assert not merged(hyb, person)
    assert all(e["outcome"] in ("NEEDS_USER_CONFIRMATION", "UNRESOLVED")
               for e in hyb["crossing_events"])
    from src.identity.hybrid import telemetry as TM
    TM.log_resolution(hyb)
    assert TM.snapshot().get("event.crossing_model_invalid", 0) >= 1


def test_63_structure_answers_write_no_gallery_and_no_anchor():
    s = Sandbox(loaders={"syn": lambda: crossing(swap=False)[0]})
    try:
        tok = s.user("alice")
        q = s.svc.question(tok, "syn")
        assert q["kind"] == Q.CONTINUITY
        s.svc.answer(tok, "syn", q["question_id"], Q.SAME_THROUGHOUT)
        with s.svc.store.read() as c:
            assert G.valid_anchors(c, "alice") == []
            assert G.valid_entries(c, "alice") == [], "no user, so nothing may enter a gallery"
    finally:
        s.close()


def test_64_telemetry_never_logs_personal_data():
    from src.identity.hybrid import telemetry as TM
    rec = TM.emit("answer", user=TM.anon("alice@example.invalid"), kind="CONTINUITY")
    blob = json.dumps(rec)
    assert "alice" not in blob and len(rec["user"]) == 8
    s = swap_sandbox()
    try:
        tok = s.user("carol")
        s.svc.question(tok, "syn")
        assert "carol" not in json.dumps(TM.snapshot())
    finally:
        s.close()


def test_65_the_screen_shows_structure_questions_without_internals():
    from streamlit.testing.v1 import AppTest
    tmp = tempfile.mkdtemp(prefix="hybrid_view_")
    script = f'''
import sys
sys.path.insert(0, {ROOT!r}); sys.path.insert(0, {os.path.join(ROOT, "src", "tests")!r})
import test_hybrid_identity as T
from src.identity.hybrid import config as HC, service as SV
from streamlit_app.services import hybrid_identity_service as HIS
from streamlit_app.dashboard.views import hybrid_identity as V
import streamlit as st
if "svc" not in st.session_state:
    svc = SV.HybridIdentityService(T.CFG, T.BASE, root={tmp!r})
    svc.register_video("syn", lambda: T.crossing(swap=True)[0])
    st.session_state["svc"] = svc
    st.session_state[V.TOKEN_KEY] = svc.issue_user_token("viewer", "test")["token"]
svc = st.session_state["svc"]
HIS.service = lambda: svc
HIS.rollout = lambda: (HC.HYBRID, None)
HIS.video_for = lambda analysis: "syn"
V.render({{"analysis": {{"session_id": "syn"}}}})
'''
    try:
        at = AppTest.from_string(script, default_timeout=120).run()
        assert not at.exception, at.exception
        labels = [b.label for b in at.button]
        assert V_BUTTON_SAME in labels and "I can't tell" in labels, labels
        text = " ".join([m.value for m in at.markdown] + [c.value for c in at.caption] +
                        [x.value for x in at.subheader])
        assert "Moment 1" in text and "T1." not in text and "P1" not in text
        assert "score" not in text.lower()
    finally:
        try:
            from src.identity_gt import frames as _fr          # release shared readers if any
            getattr(_fr, "release", lambda: None)()
        except Exception:
            pass
        shutil.rmtree(tmp, ignore_errors=True)


V_BUTTON_SAME = "Yes, the same player throughout"


def test_49_none_of_these_after_a_correction_is_not_a_conflict():
    """Found by the benchmark's correction experiment under policy v3: after "this isn't me"
    on a wrongly chosen player, the next round's "None of these is me" repeats that "not me".
    A repeat is redundant, not a contradiction; a DIFFERENT answer still needs a correction."""
    s = Sandbox()
    try:
        tok = s.user("alice")
        q = s.answer_next(tok, "syn", "Player A")
        with s.svc.store.read() as c:
            iid = next(x["identity_segment_id"] for x in ST.statements(c, "alice", "syn")
                       if x["me"])
        s.svc.correct(tok, "syn", iid, False, "picked the wrong player")
        q2 = s.svc.question(tok, "syn")
        assert q2 is not None and q2["kind"] == Q.WHICH_PLAYER and \
            Q.NONE_OF_THESE in q2["choices"], q2
        again = [o["option"] for o in q2["options"] if o["identity_segment_id"] == iid]
        assert again, "the new round re-offers the corrected player (the case under test)"
        # choosing it again ("me") contradicts the correction: refused
        raise_ = raises(SV.Conflict, s.svc.answer, tok, "syn", q2["question_id"], again[0])
        assert "correction" in str(raise_)
        s.svc.answer(tok, "syn", q2["question_id"], Q.NONE_OF_THESE)
        with s.svc.store.read() as c:
            sts = ST.statements(c, "alice", "syn")
            anchors = [a for a in G.valid_anchors(c, "alice") if a["identity_segment_id"] == iid]
        assert [bool(x["me"]) for x in sts if x["identity_segment_id"] == iid][-1] is False
        assert anchors == [], "the corrected anchor stays invalid"
        assert q["question_id"] != q2["question_id"]
    finally:
        s.close()



# ============================================================== 66-71 the real-user trial
TRIAL_CFG_PATH = os.path.join(ROOT, "config", "hybrid_identity.trial.yaml")


def _trial_world(confirmed="test owner"):
    """A sandbox trial: its own root, a 2-item synthetic manifest with real picture files."""
    import cv2
    from src.identity.hybrid import trial as TR
    tmp = tempfile.mkdtemp(prefix="hybrid_trial_")
    cfg = copy.deepcopy(HC.load(TRIAL_CFG_PATH))
    cfg["trial"]["footage_use_confirmed_by"] = confirmed

    def pic(name, v):
        path = os.path.join(tmp, name)
        cv2.imwrite(path, np.full((16, 8, 3), v, np.uint8))
        return {"path": path, "sha256": TR.file_sha256(path)}
    items = [{"item_id": "i01", "kind": Q.CONTINUITY, "question": Q.TEXT[Q.CONTINUITY],
              "choices": Q.CHOICES[Q.CONTINUITY],
              "images": [dict(pic("a.jpg", 10), label="Moment 1", time_s=1.0, frame=30),
                         dict(pic("b.jpg", 20), label="Moment 2", time_s=2.0, frame=60)],
              "sequence": [], "internal": {"clip": "secret_clip_name", "category": "SWAP",
                                           "target": "C:T7.0", "model_category": "SWAP"}},
             {"item_id": "i02", "kind": Q.CROSSING, "question": Q.TEXT[Q.CROSSING],
              "choices": Q.CHOICES[Q.CROSSING],
              "images": [dict(pic(f"p{n}{s}.jpg", 30 + n), label=f"Player {n} {s}",
                              time_s=3.0, frame=90)
                         for n in (1, 2) for s in ("before", "after")],
              "sequence": [dict(pic("s1.jpg", 50), time_s=3.1, frame=93)],
              "internal": {"clip": "secret_clip_name", "category": "CONTINUE",
                           "target": "X1-2@90-99", "model_category": "CONTINUE"}}]
    man = {"schema": "hybrid_trial_manifest/1", "items": items}
    svc = SV.HybridIdentityService(cfg, BASE, root=tmp)
    return tmp, cfg, TR.TrialService(cfg, svc, root=tmp, manifest=man), TR


def test_66_a_trial_runs_only_on_its_own_instance_and_store():
    from src.identity.hybrid import trial as TR
    prod = HC.load(os.path.join(ROOT, "config", "hybrid_identity.yaml"))
    assert prod["instance"] == "production" and HC.effective_rollout(prod)[0] == HC.OFF
    raises(TR.TrialRefused, TR.TrialService, prod, None)
    tcfg = HC.load(TRIAL_CFG_PATH)
    assert tcfg["instance"] == "trial" and "trial" in tcfg["store_dir"]
    bad = copy.deepcopy(tcfg)
    bad["store_dir"] = HC.PRODUCTION_STORE_DIR
    raises(HC.HybridConfigError, HC.validate, bad)
    bad = copy.deepcopy(tcfg)
    bad["rollout"] = HC.PRODUCTION
    raises(HC.HybridConfigError, HC.validate, bad)
    bad = copy.deepcopy(prod)
    bad["trial"]["enabled"] = True
    raises(HC.HybridConfigError, HC.validate, bad)
    os.environ["HYBRID_IDENTITY_ROOT"] = os.path.join(ROOT, HC.PRODUCTION_STORE_DIR)
    try:
        raises(HC.HybridConfigError, HC.store_root, tcfg)
    finally:
        os.environ.pop("HYBRID_IDENTITY_ROOT", None)
    raises(TR.TrialRefused, TR.TrialService, tcfg, None,
           root=os.path.join(ROOT, HC.PRODUCTION_STORE_DIR), manifest={"items": []})
    # a production instance configured to ask people runs as shadow; a trial never hooks
    p2 = copy.deepcopy(prod)
    p2.update(enabled=True, rollout=HC.HYBRID)
    assert HC.effective_rollout(HC.validate(p2))[0] == HC.SHADOW
    assert SH.after_identity({"jsonl": "never-read.jsonl"}, tcfg) is None


def test_67_a_session_records_consent_order_timing_and_changes_append_only():
    import time as _t
    tmp, cfg, ts, TR = _trial_world(confirmed=None)
    try:
        r = ts.register_participant("operator")
        tok = r["token"]
        e = raises(TR.TrialRefused, ts.start_session, tok)
        assert "footage" in str(e)
        ts.cfg["trial"]["footage_use_confirmed_by"] = "test owner"
        e = raises(TR.TrialRefused, ts.start_session, tok)
        assert "consent" in str(e)
        ts.consent(tok, True)
        sid = ts.start_session(tok)
        it = ts.next_item(tok, sid)
        assert ts.next_item(tok, sid)["item_id"] == it["item_id"]     # a rerun, not a showing
        _t.sleep(0.06)
        res = ts.answer(tok, sid, it["item_id"], it["choices"][-1]["choice"], confidence=2)
        assert res["response_ms"] >= 60, res
        raises(TR.TrialError, ts.answer, tok, sid, it["item_id"], it["choices"][0]["choice"])
        raises(TR.TrialError, ts.answer, tok, sid, "i99", Q.NOT_SURE)
        it2 = ts.next_item(tok, sid)
        assert it2["item_id"] != it["item_id"]
        raises(TR.TrialError, ts.answer, tok, sid, it2["item_id"], "SOMETHING_ELSE")
        ts.answer(tok, sid, it2["item_id"], Q.NOT_SURE)
        assert ts.next_item(tok, sid) is None
        ts.change_answer(tok, sid, it["item_id"], it["choices"][0]["choice"])
        ts.finish(tok, sid)
        ex = ts.export()
        ev = [x for x in ex["events"] if x["session_id"] == sid]
        assert [x["kind"] for x in ev] == ["SHOWN", "ANSWER", "SHOWN", "ANSWER", "CHANGE",
                                           "FINISH"], [x["kind"] for x in ev]
        assert json.loads(ev[4]["detail_json"])["previous"] == it["choices"][-1]["choice"]
        assert ex["sessions"][0]["order_json"] and ex["sessions"][0]["seed"] is not None
        assert ex["consents"][0]["consent_text_sha256"] == ts.consent_text_sha256
        assert ts.verify_chains() == []
        conn = sqlite3.connect(ts.store.path)
        try:
            for sql in ("UPDATE events SET choice='X'", "DELETE FROM events",
                        "UPDATE consents SET agreed=1", "DELETE FROM participants"):
                raises(sqlite3.DatabaseError, conn.execute, sql)
        finally:
            conn.close()
        raises(TR.TrialRefused, ts.answer, tok, sid, it["item_id"], Q.NOT_SURE)  # finished
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_68_tampering_and_changed_pictures_are_detected_never_shown():
    tmp, cfg, ts, TR = _trial_world()
    try:
        tok = ts.register_participant("operator", is_test=True)["token"]
        ts.consent(tok, True)
        sid = ts.start_session(tok)
        first = json.loads(ts.store.rows("SELECT order_json FROM sessions")[0]["order_json"])[0]
        victim = ts.items[first]["images"][0]["path"]
        with open(victim, "ab") as fh:
            fh.write(b"changed")
        it = ts.next_item(tok, sid)
        assert it is not None and it["item_id"] != first
        kinds = [x["kind"] for x in ts.export()["events"]]
        assert kinds[0] == "EVIDENCE_CHANGED", kinds
        ts.answer(tok, sid, it["item_id"], Q.NOT_SURE)
        copy_db = os.path.join(tmp, "tamper.sqlite3")
        shutil.copy(ts.store.path, copy_db)
        conn = sqlite3.connect(copy_db)
        conn.execute("DROP TRIGGER ro_events_update")
        conn.execute("UPDATE events SET choice='SWAPPED' WHERE kind='ANSWER'")
        conn.commit()
        conn.close()
        ts2 = TR.TrialService(cfg, ts.svc, root=tmp, manifest=ts.manifest)
        ts2.store = TR.TrialStore(copy_db)
        probs = ts2.verify_chains()
        assert probs and "does not match" in probs[0], probs
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_69_sessions_time_out_and_withdrawn_participants_are_refused():
    import time as _t
    tmp, cfg, ts, TR = _trial_world()
    try:
        tok = ts.register_participant("operator")["token"]
        ts.consent(tok, True)
        sid = ts.start_session(tok)
        assert ts.current_session(tok) == sid and ts.session_state(sid) == "OPEN"
        far = int(_t.time() * 1000) + 61 * 60_000
        assert ts.session_state(sid, now_ms=far) == "TIMED_OUT"
        ts._timeout_ms = lambda: -1
        assert ts.current_session(tok) is None
        raises(TR.TrialRefused, ts.next_item, tok, sid)
        pid = ts.store.rows("SELECT participant_id FROM participants")[0]["participant_id"]
        ts.withdraw(pid, "operator", "asked to withdraw")
        e = raises(TR.TrialRefused, ts.start_session, tok)
        assert "withdrawn" in str(e)
        raises(TR.TrialRefused, ts.consent, tok, True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_70_a_participant_sees_no_model_outcome_category_or_tracker_id():
    from src.identity.hybrid import trial as TR
    item = {"item_id": "i01", "kind": Q.CROSSING, "question": "q",
            "choices": Q.CHOICES[Q.CROSSING],
            "images": [{"label": "Player 1 before", "path": "x", "sha256": "y", "frame": 5,
                        "time_s": 0.2}], "sequence": [{"path": "s", "sha256": "t", "frame": 7}],
            "internal": {"clip": "clip_sentinel", "category": "category_sentinel",
                         "model_category": "model_sentinel", "target": "X1-2@3-4"}}
    out = TR.user_facing_item(item)
    flat = json.dumps(out)
    assert set(out) <= set(TR.USER_FACING_ITEM_KEYS)
    # the answer codes (NO_SWAP / SWAPPED / NOT_SURE) are what the client sends back; what must
    # never reach it is the item's internal record: clip, selection category, model category,
    # target and frame numbers
    for leak in ("internal", "clip_sentinel", "category_sentinel", "model_sentinel", "X1-2",
                 "category", "frame"):
        assert leak not in flat, leak
    assert [c["label"] for c in out["choices"]] == [TR.LABELS[Q.CROSSING][c]
                                                    for c in Q.CHOICES[Q.CROSSING]]


def test_71_the_trial_screen_asks_with_plain_labels_and_no_internals():
    from streamlit.testing.v1 import AppTest
    tmp, cfg, ts, TR = _trial_world()
    tok = ts.register_participant("operator", is_test=True)["token"]
    ts.consent(tok, True)
    sid = ts.start_session(tok)
    holder = os.path.join(tmp, "holder.json")
    with open(holder, "w") as fh:
        json.dump({"tmp": tmp, "tok": tok, "sid": sid,
                   "manifest": ts.manifest}, fh)
    script = f'''
import sys, json
sys.path.insert(0, {ROOT!r}); sys.path.insert(0, {os.path.join(ROOT, "src", "tests")!r})
import test_hybrid_identity as T
from src.identity.hybrid import trial as TR, service as SV
from streamlit_app.services import hybrid_identity_service as HIS
from streamlit_app.dashboard.views import hybrid_identity as V, hybrid_trial as VT
import streamlit as st
h = json.load(open({holder!r}))
if "ts" not in st.session_state:
    import copy
    from src.identity.hybrid import config as HC
    cfg = copy.deepcopy(HC.load(T.TRIAL_CFG_PATH))
    cfg["trial"]["footage_use_confirmed_by"] = "test owner"
    st.session_state["ts"] = TR.TrialService(
        cfg, SV.HybridIdentityService(cfg, T.BASE, root=h["tmp"]), root=h["tmp"],
        manifest=h["manifest"])
    st.session_state[VT.TOKEN] = h["tok"]
    st.session_state[VT.SID] = h["sid"]
HIS.trial_service = lambda: st.session_state["ts"]
HIS.is_trial_instance = lambda: True
V.render({{"analysis": None}})
'''
    try:
        at = AppTest.from_string(script, default_timeout=120).run()
        assert not at.exception, at.exception
        labels = [b.label for b in at.button]
        assert "I can't tell" in labels and "Stop here" in labels, labels
        assert ("Same player" in labels) or ("Yes - they swapped" in labels), labels
        text = " ".join([m.value for m in at.markdown] + [c.value for c in at.caption] +
                        [x.value for x in at.subheader])
        assert "non-production" in text and "Question 1 of 2" in text, text[:300]
        for leak in ("secret_clip_name", "C:T7.0", "X1-2@90-99", "SWAP", "CONTINUE",
                     "category", "score"):
            assert leak not in text, leak
        at.button(key=next(b.key for b in at.button if b.label == "I can't tell")).click().run()
        assert not at.exception, at.exception
        kinds = [x["kind"] for x in ts.export()["events"] if x["session_id"] == sid]
        assert kinds.count("ANSWER") == 1 and kinds.count("SHOWN") == 2, kinds
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _script(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_72_item_truth_comes_only_from_adjudicated_ground_truth():
    TT = _script("hybrid_trial_item_truth")
    TA = _script("hybrid_trial_analyze")

    def rec(track, f0, f1, label):
        return {"track_id": track, "frame_start": f0, "frame_end": f1,
                "semantic_identity": label, "identity_segment_id": f"seg{track}.{f0}"}

    def records(*rs):
        out = {}
        for r in rs:
            out.setdefault(("vsha", r["track_id"]), []).append(r)
        return out

    def pic(seg, frame, **k):
        return {"frame": frame, "boxes": [dict(track_segment_id=seg, bbox=[0, 0, 1, 1], **k)]}
    cross = {"kind": Q.CROSSING}
    prov = {"pictures": {"p1b": pic("T1.0", 10, player=1, side="before"),
                         "p1a": pic("T1.1", 50, player=1, side="after"),
                         "p2b": pic("T2.0", 10, player=2, side="before"),
                         "p2a": pic("T2.1", 50, player=2, side="after"),
                         "seq_30.jpg": pic("T1.0", 30, player=1)}}
    swapped = records(rec(1, 0, 40, "PLAYER_1"), rec(1, 41, 99, "PLAYER_2"),
                      rec(2, 0, 40, "PLAYER_2"), rec(2, 41, 99, "PLAYER_1"))
    kept = records(rec(1, 0, 99, "PLAYER_1"), rec(2, 0, 99, "PLAYER_2"))
    unknown = records(rec(1, 0, 99, "PLAYER_1"), rec(2, 0, 40, "PLAYER_2"),
                      rec(2, 41, 99, S_UNKNOWN))
    assert TT.item_truth(cross, prov, swapped, "vsha")[0] == Q.SWAPPED
    assert TT.item_truth(cross, prov, kept, "vsha")[0] == Q.NO_SWAP
    assert TT.item_truth(cross, prov, unknown, "vsha")[0] == TT.UNDETERMINED
    assert TT.item_truth(cross, prov, kept, "another video")[0] == TT.UNDETERMINED
    cont = {"kind": Q.CONTINUITY}
    cprov = {"pictures": {"m1": pic("T1.0", 10, moment=1), "m2": pic("T1.1", 50, moment=2)}}
    assert TT.item_truth(cont, cprov, kept, "vsha")[0] == Q.SAME_THROUGHOUT
    assert TT.item_truth(cont, cprov, swapped, "vsha")[0] == Q.NOT_THE_SAME
    # the analysis refuses truth that does not name its adjudication source
    tmp = tempfile.mkdtemp(prefix="trial_gt_")
    try:
        with open(os.path.join(tmp, TA.GT_FILE), "w") as fh:
            json.dump({"i01": {"label": Q.SWAPPED, "source": "", "adjudicated_by": "x"}}, fh)
        gt, why = TA.load_gt(tmp, {})
        assert gt is None and why.startswith("REFUSED")
        with open(os.path.join(tmp, TA.GT_FILE), "w") as fh:
            json.dump({"i01": {"label": "SWAP", "source": "MODEL_MADE labels",
                               "adjudicated_by": "x"}}, fh)
        assert TA.load_gt(tmp, {})[0] is None
        os.remove(os.path.join(tmp, TA.GT_FILE))
        assert TA.load_gt(tmp, {})[1].startswith("BLOCKED")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


S_UNKNOWN = "UNKNOWN"


def test_73_an_unapproved_or_failed_provider_can_never_decide_a_crossing():
    """The ReID provider is not approved (config/player_identity_reid.yaml): its channel is
    never read in production, even when a value is present, and a provider that produced
    nothing leaves the channel unmeasured - never a substitute value."""
    from src.identity.hybrid import crossing_evidence as CE
    from src.identity.hybrid import crossings as CX
    assert "reid_benchmark" not in CE.PRODUCTION_CHANNELS
    reid_only = CE.CrossingModel({"reid_benchmark": 5.0}, {"reid_benchmark": 1.0}, 0.1)
    ev = {"both_continue": True, "tracks": [1, 2],
          "windows": {"1": {"before_frames": [1], "after_frames": [2]},
                      "2": {"before_frames": [1], "after_frames": [2]}},
          "statistic": {"reid_benchmark": 0.9, "appearance": None}}
    d = CX.decide(ev, reid_only, CE.PRODUCTION_CHANNELS)
    assert d["outcome"] == CX.NEEDS_USER and d["reason"] == "NOT_EVALUABLE", d
    # in a benchmark run the same value would decide - the production restriction is the guard
    assert CX.decide(ev, reid_only, CE.CHANNELS)["outcome"] == "SAME_IDENTITY"
    # a provider that failed or timed out leaves no value: the channel is unmeasured
    def obs(reid):
        return [types.SimpleNamespace(real=True, t=f / 30.0, frame=f, v6_reid=reid(f), app=None,
                                      low=None, pose_vec=None, h=100.0, torso=None, court=None,
                                      foot_img=None, is_player=True, shot=0)
                for f in range(10)]
    size = CE.SizeModel({})
    failed = CE.window_features(obs(lambda f: None), size, "before")
    assert failed["reid_benchmark"] is None and failed["reid_benchmark_n"] == 0
    partial = CE.window_features(obs(lambda f: np.ones(4) if f == 0 else None), size, "before")
    assert partial["reid_benchmark"] is None and partial["reid_benchmark_n"] == 1
    ok = CE.window_features(obs(lambda f: np.ones(4)), size, "before")
    assert ok["reid_benchmark"] is not None and ok["reid_benchmark_n"] == 10
    ev2 = dict(ev, statistic={"reid_benchmark": None})
    assert CX.decide(ev2, reid_only, CE.CHANNELS)["reason"] == "NOT_EVALUABLE"


def test_74_trial_analysis_is_exact_reproducible_and_never_counts_test_accounts():
    """A hand-built SYNTHETIC export (never results) with hand-computed expectations."""
    TA = _script("hybrid_trial_analyze")
    C, X = Q.CONTINUITY, Q.CROSSING
    items = {"i1": {"kind": C}, "i2": {"kind": X}, "i3": {"kind": X}}
    gt = {"i1": {"label": Q.SAME_THROUGHOUT}, "i2": {"label": Q.SWAPPED},
          "i3": {"label": "UNDETERMINED"}}
    seq = iter(range(1, 1000))

    def ev(sid, pid, kind, item=None, choice=None, at=0, conf=None, detail=None):
        return {"seq": next(seq), "session_id": sid, "participant_id": pid, "kind": kind,
                "item_id": item, "choice": choice, "confidence": conf, "at_ms": at,
                "detail_json": json.dumps(detail) if detail else None}
    events = [
        # P1: right; wrong then corrected to right; abstains; finishes
        ev("s1", "p1", "SHOWN", "i1", at=0), ev("s1", "p1", "ANSWER", "i1", C_SAME, 1000, 3),
        ev("s1", "p1", "SHOWN", "i2", at=1100), ev("s1", "p1", "ANSWER", "i2", Q.NO_SWAP, 3100),
        ev("s1", "p1", "CHANGE", "i2", Q.SWAPPED, 3500, detail={"previous": Q.NO_SWAP}),
        ev("s1", "p1", "SHOWN", "i3", at=3600), ev("s1", "p1", "ANSWER", "i3", Q.NOT_SURE, 4600),
        ev("s1", "p1", "FINISH", at=5000, detail={"stopped_early": False, "answered": 3}),
        # P2: abstains, then wrong; stops early
        ev("s2", "p2", "SHOWN", "i2", at=0), ev("s2", "p2", "ANSWER", "i2", Q.NOT_SURE, 2000),
        ev("s2", "p2", "SHOWN", "i1", at=2100),
        ev("s2", "p2", "ANSWER", "i1", Q.NOT_THE_SAME, 2600),
        ev("s2", "p2", "FINISH", at=3000, detail={"stopped_early": True, "answered": 2}),
        # a TEST principal and a WITHDRAWN participant: must change nothing
        ev("st", "t1", "SHOWN", "i1", at=0), ev("st", "t1", "ANSWER", "i1", Q.NOT_THE_SAME, 10),
        ev("sw", "w1", "SHOWN", "i1", at=0), ev("sw", "w1", "ANSWER", "i1", Q.NOT_THE_SAME, 10)]
    ex = {"participants": [{"seq": 1, "participant_id": "p1", "is_test": 0},
                           {"seq": 2, "participant_id": "p2", "is_test": 0},
                           {"seq": 3, "participant_id": "t1", "is_test": 1},
                           {"seq": 4, "participant_id": "w1", "is_test": 0}],
          "consents": [{"seq": k, "participant_id": p, "agreed": 1}
                       for k, p in enumerate(("p1", "p2", "t1", "w1"), 1)],
          "withdrawals": [{"seq": 1, "participant_id": "w1"}],
          "sessions": [{"seq": k, "session_id": s, "participant_id": p,
                        "order_json": json.dumps(o)}
                       for k, (s, p, o) in enumerate((("s1", "p1", ["i1", "i2", "i3"]),
                                                      ("s2", "p2", ["i2", "i1", "i3"]),
                                                      ("st", "t1", ["i1", "i2", "i3"]),
                                                      ("sw", "w1", ["i1", "i2", "i3"])), 1)],
          "events": events}
    r = TA.analyse(ex, items, gt, now_ms=10 ** 7)
    assert r["participants"] == 2 and r["answers"] == 5, r
    assert r["excluded_counts_only"]["test_principals"] == 1
    assert r["excluded_counts_only"]["withdrawn"] == 1
    a = r["accuracy"]
    assert (a["scored_answers"], a["decided"]) == (4, 3), a
    assert a["accuracy_of_decided_final"] == 0.667 and a["accuracy_of_decided_first"] == 0.333
    assert a["coverage_decided_over_scored"] == 0.75
    assert r["corrections"]["wrong_to_right"] == 1 and r["corrections"]["answers_changed"] == 1
    assert r["abstentions"]["final_cant_tell_rate"] == 0.4
    assert r["burden"]["sessions_complete"] == 1 and r["burden"]["sessions_stopped_early"] == 1
    assert r["response_ms"]["all_median_iqr"][0] == 1000.0
    st = {k: v["status"] for k, v in r["unresolved"]["per_item"].items()}
    assert st == {"i1": "CONTESTED", "i2": "AGREED", "i3": "ABSTAINED"}, st
    assert r["unresolved"]["items_with_undetermined_truth"] == ["i3"]
    # reproducible: the same inputs give the same result, byte for byte
    assert json.dumps(r, sort_keys=True) == json.dumps(TA.analyse(ex, items, gt, now_ms=10 ** 7),
                                                       sort_keys=True)
    # the test principal is analysed only on its own, never mixed with real participants
    rt = TA.analyse(ex, items, None, include_test=True, now_ms=10 ** 7)
    assert rt["participants"] == 1 and rt["answers"] == 1 and rt["accuracy"] is None
    assert rt["population"].startswith("TEST principals only")


C_SAME = Q.SAME_THROUGHOUT


def test_75_collection_intake_requires_independence_rights_and_per_player_consent():
    """SYNTHETIC records only (no declaration is real): the intake gate of new footage."""
    CI = _script("hybrid_collection_intake")
    dev_sha = "f274affa4d4f35b1f88e3d781189aefc0c5dbba6f0500656a21f608de6cd4f2d"
    known = {dev_sha: ["lineage:upload_85833c4c32"]}
    rights = {"rights_basis_values": ["SELF_RECORDED_OWN_EQUIPMENT"], "declarations": [
        {"video_sha256": s, "rights_basis": b, "commercial_training_permitted": True,
         "deployment_permitted": True, "player_consent_obtained": True}
        for s, b in (("a" * 64, "SELF_RECORDED_OWN_EQUIPMENT"),
                     ("b" * 64, "BROADCAST_RECORDING"),
                     (dev_sha, "SELF_RECORDED_OWN_EQUIPMENT"),
                     ("c" * 64, "SELF_RECORDED_OWN_EQUIPMENT"))]}
    consent = {"declarations": [{"session_id": "fp1", "declaration_status": "COMPLETE",
                                 "participant_consent": True, "temporal_annotation": True,
                                 "commercial_ml_training": True,
                                 "participants": [{"participant_id": p,
                                                   "consent_document_reference": f"doc-{p}"}
                                                  for p in ("p1", "p2", "p3", "p4")]}]}

    def src(sid, sha, teams=(("p1", "p2"), ("p3", "p4")), split="CALIBRATION", kit=(True, False)):
        return {"source_id": sid, "video_sha256": sha, "consent_session_id": "fp1",
                "teams": [list(t) for t in teams], "same_kit_teams": list(kit),
                "split": split, "split_assigned_by": "SYNTHETIC",
                "split_assigned_at": "2026-01-01T00:00:00", "match_id": sid,
                "camera_setup": "side", "format": "MD", "lighting": "indoor",
                "duration_s": 3600}
    man = {"sources": [src("ok", "a" * 64),
                       src("broadcast", "b" * 64),
                       src("leaked", dev_sha),
                       src("no_consent", "c" * 64, teams=(("p1", "p2"), ("p3", "p9"))),
                       src("dup", "a" * 64)]}
    r = CI.evaluate(man, rights, consent, known)
    rows = {x["source_id"]: x for x in r["sources"]}
    assert rows["ok"]["eligible"], rows["ok"]
    assert any("not accepted" in p for p in rows["broadcast"]["problems"])
    assert any("NOT INDEPENDENT" in p for p in rows["leaked"]["problems"])
    assert any("p9" in p for p in rows["no_consent"]["problems"])
    assert any("duplicate" in p for p in rows["dup"]["problems"])
    c = r["per_split"]["CALIBRATION"]
    assert (c["eligible_sources"], c["distinct_teammate_pairs"], c["same_kit_pairs"]) == (1, 2, 1)
    assert r["status"] == "IN_PROGRESS" and r["calibration_progress"]["teammate_pairs"] == [2, 30]
    assert CI.evaluate(None, rights, consent, known)["status"] == "NOT_STARTED"
    late = dict(src("late", "a" * 64), analysed_at="2025-12-31T00:00:00")
    assert any("after the footage was analysed" in p for p in
               CI.evaluate({"sources": [late]}, rights, consent, known)["sources"][0]["problems"])


if __name__ == "__main__":
    main(globals(), "hybrid_identity")
