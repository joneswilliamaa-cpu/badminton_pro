"""
Persistent identity manager (mode: persistent) - brief section 28.

Synthetic worlds (the identity layer's and V5.1's), no model, no GPU. A "user" here is a test
fixture: answers are scripted, recorded with `confirmed_by="test"`, and never written to the
real confirmation store.

  vocabulary    detection / track / segment / player ids stay separate; contract fields
  lifecycle     states, segments, candidates, scores, missing / conflicting evidence
  protection    same-kit teammates, camera cuts, no forced identity, off-court people
  user          confirm / reject / ignore / new player / conflicting answers / revoke /
                stale ids / numbering stability / one answer propagates by exclusion
  product       provenance completeness, confidence categories, review queue,
                representative frames, overlay, no automatic cross-video identity
  integration   records -> identity -> contract -> ownership / analytics / dashboard overlay;
                the V5.1 and V6 suites hold under mode persistent; rollback; determinism
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.identity import identity_confirmations as IC                  # noqa: E402
from src.identity import persistent_identity_manager as PM             # noqa: E402
from src.identity import player_identity as PI                         # noqa: E402
from src.identity import reid_provider as RP                           # noqa: E402
from _runner import main                                               # noqa: E402
import test_player_identity_layer as L                                 # noqa: E402
import test_player_identity_v5_1 as T51                                # noqa: E402

CUT = T51.CUT
PERS = {"mode": "persistent"}


def world(**kw):
    """The F-V5-1 world (same-kit teammates X / Y across a cut) under mode persistent."""
    return T51.teammates_world(dict(PERS), lower_after=T51.inverted, **kw)


def resolve(m, confirmations=None, cfg=None):
    f = m.fork(cfg or m.cfg)
    f.identity_confirmations = list(confirmations or [])
    return f.finalize()


def seg(doc, t, f):
    return PI.Resolution(doc).entry(t, f)["segment_id"]


def pid(doc, t, f):
    return PI.Resolution(doc).player_id(t, f)


def ref_of(doc, player_id):
    return next(o for o in doc["persistent"]["review"]["player_options"]
                if o["player_id"] == player_id)


def answer(doc, t, f, decision, player_id=None, who="test"):
    e = PI.Resolution(doc).entry(t, f)
    ref = ref_of(doc, player_id) if player_id else {}
    return IC.make_confirmation("synthetic", e["segment_id"], decision, confirmed_by=who,
                                track_id=t, start_frame=e["start_frame"],
                                end_frame=e["end_frame"], target_player_id=player_id,
                                target_reference_segment_id=ref.get("reference_segment_id"),
                                presented_frames=[f])


def prov(doc, t, f):
    return PI.Resolution(doc).entry(t, f)["provenance"]


# ======================================================================= vocabulary
def test_p01_id_vocabulary_is_separate_and_the_contract_carries_all_of_it():
    m, tx, ty = world()
    doc = resolve(m)
    for e in doc["track_map"]:
        assert e["segment_id"] == f"T{e['track_id']}.{e['segment_id'].split('.')[1]}"
        assert e["player_id"] is None or not str(e["player_id"]).isdigit()
        assert e["public_player_id"] != e["track_id"]
    mgr = PM.PersistentIdentityManager(PERS, video_id="synthetic", fps=L.FPS)
    mgr.m = m
    mgr.resolve()
    c = mgr.player_of(1, 100)
    assert set(c) == {"frame_id", "player_id", "track_id", "track_segment_id",
                      "identity_state", "confidence_category", "source"}
    assert c["track_id"] == 1 and c["player_id"].startswith("P") and \
        c["track_segment_id"].startswith("T1.")
    # the frozen four-key contract is untouched
    assert set(PI.Resolution(doc).event_identity(1, 100)) == {
        "track_id", "player_id", "player_identity_confidence", "identity_state"}


def test_p02_lifecycle_states_and_no_forced_identity():
    m, tx, ty = world()
    doc = resolve(m)
    states = {e["canonical_state"] for e in doc["track_map"]}
    assert states <= set(PI.CANONICAL_STATES) | {PI.UNASSIGNED}
    # F-V5-1: without an answer the post-cut teammates stay uncertain - never guessed
    for t in (tx, ty):
        assert PI.Resolution(doc).canonical_state(t, 450) != PI.CONFIRMED_PLAYER
        assert pid(doc, t, 450) is None
        assert prov(doc, t, 450)["confidence_category"] == PM.UNCERTAIN


def test_p03_track_segments_are_contiguous_and_reported():
    m, tx, ty = world()
    mgr = PM.PersistentIdentityManager(PERS, video_id="synthetic", fps=L.FPS)
    mgr.m = m
    mgr.resolve()
    segs = mgr.segments()
    need = {"segment_id", "track_id", "first_frame", "last_frame", "duration_s",
            "court_positions", "footpoints", "pose_summary", "motion", "appearance_evidence",
            "jersey_evidence", "quality", "identity_candidates", "assigned_player_id",
            "confidence", "confidence_category", "uncertainty_reasons", "source"}
    assert segs and all(need <= set(s) for s in segs)
    by_track = {}
    for s in segs:
        by_track.setdefault(s["track_id"], []).append(s)
    for ss in by_track.values():
        ss.sort(key=lambda s: s["first_frame"])
        for a, b in zip(ss, ss[1:]):
            assert a["last_frame"] < b["first_frame"], "segments of a track never overlap"
    # a track that exists only before the cut closes there
    assert all(s["last_frame"] < CUT for s in by_track[1])


def test_p04_identity_score_is_decomposable_and_never_a_probability():
    m, tx, ty = world()
    x = PI.Resolution(resolve(m)).player_id(1, 100)
    doc = resolve(m, [answer(resolve(m), tx, 450, IC.PLAYER, x)])
    for e in doc["track_map"]:
        p = e["provenance"]
        assert p["identity_score_is_probability"] is False
        assert set(p["evidence"]) == {"court", "footpoint", "motion", "tracklet", "pose",
                                      "appearance", "lower_body", "jersey", "reid"}
        assert p["evidence"]["footpoint"] is None, "never a fabricated value"
        assert all(v is None or 0.0 <= v <= 1.0 for v in p["evidence"].values())
    assert doc["persistent"]["identity_score_is_probability"] is False


def test_p05_missing_evidence_is_null_and_conflicting_evidence_is_not_merged():
    m, tx, ty = world()
    doc = resolve(m)
    founders = [e for e in doc["track_map"] if e["provenance"]["decision"] ==
                "FOUNDING_FIRST_APPEARANCE"]
    assert founders and all(v is None for e in founders
                            for v in e["provenance"]["evidence"].values())
    # conflicting (inverted lower body vs shirt): the teammates are not merged into one
    ids = {pid(doc, t, 450) for t in (tx, ty)}
    assert ids == {None}
    assert doc["player_count"]["participants"] == 4


# ======================================================================= cuts / stitching
def test_p06_camera_cut_states_and_switching_cut_recovery_off():
    m, tx, ty = T51.teammates_world(dict(PERS), after=("C", "D"))
    on = resolve(m)
    states = {e["provenance"]["cross_cut_state"] for e in on["track_map"]}
    assert states <= {None, PM.CROSS_CUT_CONFIRMED, PM.CROSS_CUT_AMBIGUOUS,
                      PM.CROSS_CUT_REJECTED}
    off_cfg = PI.merge_config({"mode": "persistent",
                               "persistent": {"camera_cut_recovery": {"enabled": False}}})
    off = resolve(m, cfg=off_cfg)
    after = [e for e in off["track_map"] if e["start_frame"] >= CUT]
    assert all(e["provenance"]["cross_cut_state"] != PM.CROSS_CUT_CONFIRMED for e in after)
    assert all(pid(off, e["track_id"], e["start_frame"]) is None for e in after), \
        "with cut recovery off nothing is linked across the cut automatically"


def test_p07_tracklet_stitching_bridges_an_occlusion_gap_only_when_enabled():
    w = L.World(400)
    w.walk(7, 0, 150, (1.0, 10.0), (2.0, 10.5))
    w.walk(13, 160, 399, (2.05, 10.5), (3.0, 11.0))
    on = w.manager(dict(PERS)).finalize()
    off = w.manager({"mode": "persistent",
                     "persistent": {"tracklet_stitching": {"enabled": False}}}).finalize()
    r_on, r_off = PI.Resolution(on), PI.Resolution(off)
    assert r_on.player_id(7, 50, participants_only=False) == \
        r_on.player_id(13, 300, participants_only=False)
    assert r_off.player_id(7, 50, participants_only=False) != \
        r_off.player_id(13, 300, participants_only=False)


# ======================================================================= the user
def test_p08_one_answer_anchors_a_player_and_propagates_by_exclusion():
    m, tx, ty = world()
    d0 = resolve(m)
    x, y = PI.Resolution(d0).player_id(1, 100), PI.Resolution(d0).player_id(2, 100)
    c = answer(d0, tx, 450, IC.PLAYER, x)
    d = resolve(m, [c])
    assert pid(d, tx, 450) == x and pid(d, ty, 450) == y
    assert pid(d, 1, 100) == x and pid(d, 2, 100) == y, "an answer never renumbers players"
    p_x, p_y = prov(d, tx, 450), prov(d, ty, 450)
    assert p_x["source"] == PM.SOURCE_USER and p_x["confirmation_id"] == c["confirmation_id"]
    assert p_x["confirmed_by"] == "test" and p_x["confidence_category"] == PM.HIGH
    assert p_y["source"] == PM.SOURCE_PROPAGATED and p_y["propagated_via"] == \
        PM.PROPAGATION_EXCLUSION and c["confirmation_id"] in p_y["anchor_confirmations"]
    assert p_y["confidence_category"] in (PM.MEDIUM, PM.LOW), \
        "decided by elimination: never HIGH"
    # the reference the person compared against is marked as such
    assert prov(d, 1, 100)["source"] == PM.SOURCE_REFERENCE


def test_p08b_an_answer_never_strips_the_reference_players_own_chain():
    """Measured on upload_85833c4c32: the reference segment's within-shot chain was suspect,
    the old rule split it, and one answer unassigned 470 correctly identified frames of the
    very player the person named. A reference chain now stays whole whatever its purity."""
    from src.identity import track_purity as TP
    w = L.World(600)
    w.walk(1, 0, 140, (1.5, 11.0), (1.55, 11.1), kit="A")          # X, first piece
    w.walk(5, 150, CUT - 1, (1.56, 11.1), (1.6, 11.2), kit="A")    # X, stitched within shot
    w.walk(2, 0, CUT - 1, (4.5, 11.0), (4.4, 11.2), kit="A")       # Y
    w.walk(3, 0, CUT - 1, (1.5, 2.0), (1.6, 2.2), kit="B")
    w.walk(4, 0, CUT - 1, (4.5, 2.0), (4.4, 2.2), kit="C")
    w.bounds.add(CUT)
    w.walk(11, CUT, 599, (4.5, 11.0), (4.4, 11.3), kit="A")        # X after the cut
    w.walk(12, CUT, 599, (1.5, 11.0), (1.6, 11.3), kit="A")        # Y after the cut
    w.walk(13, CUT, 599, (1.5, 2.0), (1.7, 2.3), kit="B")
    w.walk(14, CUT, 599, (4.5, 2.0), (4.3, 2.3), kit="C")
    m = w.manager(dict(PERS))
    who = {1: "X", 5: "X", 2: "Y", 11: "X", 12: "Y"}
    T51.set_lower(m, lambda t, f: (None if t not in who else
                                   T51.inverted(who[t], f) if f >= CUT else
                                   T51.K["C" if who[t] == "X" else "D"] + 0.01))
    d0 = resolve(m)
    x = PI.Resolution(d0).player_id(1, 50)
    assert x is not None and PI.Resolution(d0).player_id(5, 200) == x, "precondition"
    orig = PM.CrossCutResolverPersistent.chain_purity

    def suspect(self, chain):
        rep = orig(self, chain)
        return dict(rep, purity_state=TP.TRACK_SUSPECT) if chain.id.endswith("~whole") else rep
    c = answer(d0, 11, 450, IC.PLAYER, x)
    PM.CrossCutResolverPersistent.chain_purity = suspect
    try:
        d = resolve(m, [c])
        # the rule itself: the chain holding the reference keeps ALL of its segments
        f = m.fork(m.cfg)
        f.identity_confirmations = [c]
        f.finalize()
        segs = {t.id: (t.track_id, t.start, t.end, {o.frame for o in t.real_obs})
                for t in f.tracklets}
        f.user_constraints = IC.UserConstraints.build([c], segs, "synthetic", 8)
        r_ = PM.CrossCutResolverPersistent(f)
        user = [ch for ch in r_.chains() if ch.id in r_.user_chain and ch.scene == 0]
    finally:
        PM.CrossCutResolverPersistent.chain_purity = orig
    assert len(user) == 1 and {t.track_id for t in user[0].tracklets} >= {1, 5}, \
        [[t.id for t in ch.tracklets] for ch in user]
    r = PI.Resolution(d)
    assert r.player_id(11, 450) == x
    assert r.player_id(1, 50) == x and r.player_id(5, 200) == x, \
        "the named player's own within-shot chain must not be stripped by the answer"


def test_p09_user_rejection_makes_the_pairing_impossible():
    m, tx, ty = T51.teammates_world(dict(PERS), after=("C", "D"))
    d0 = resolve(m)
    x = PI.Resolution(d0).player_id(1, 100)
    auto = pid(d0, tx, 450)
    assert auto == x, "precondition: the clean world links X automatically"
    d = resolve(m, [answer(d0, tx, 450, IC.REJECT, x)])
    assert pid(d, tx, 450) != x
    assert d["v5"]["persistent"]["stats"].get("user_rejections_enforced", 0) >= 1


def test_p10_not_a_player_is_off_court_with_no_player_id():
    m, tx, ty = world()
    d0 = resolve(m)
    d = resolve(m, [answer(d0, tx, 450, IC.IGNORE)])
    e = PI.Resolution(d).entry(tx, 450)
    assert e["canonical_state"] == PI.OFF_COURT_PERSON and e["player_id"] is None
    assert e["provenance"]["source"] == PM.SOURCE_IGNORED
    assert all(tx not in p["track_ids"] for p in d["players"])


def test_p11_new_player_creates_a_participant():
    m, tx, ty = world()
    d0 = resolve(m)
    before = d0["player_count"]["participants"]
    d = resolve(m, [answer(d0, tx, 450, IC.NEW_PLAYER)])
    p = pid(d, tx, 450)
    assert p is not None and p not in {pid(d, t, 100) for t in (1, 2, 3, 4)}
    assert d["player_count"]["participants"] == before + 1
    assert prov(d, tx, 450)["source"] == PM.SOURCE_USER


def test_p12_contradictory_answers_are_reported_not_applied():
    m, tx, ty = world()
    d0 = resolve(m)
    x = PI.Resolution(d0).player_id(1, 100)
    a, b = answer(d0, tx, 450, IC.PLAYER, x), answer(d0, ty, 450, IC.PLAYER, x)
    d = resolve(m, [a, b])                   # tx and ty are on screen together
    st = d["persistent"]["user_constraints"]["status_counts"]
    assert st.get(IC.CONFLICT, 0) == 2
    assert pid(d, tx, 450) is None and pid(d, ty, 450) is None, "never forced"
    assert "USER_CONFIRMATION_CONFLICT" in prov(d, tx, 450)["uncertainty_reasons"]


def test_p13_latest_answer_wins_and_revoke_withdraws():
    m, tx, ty = world()
    d0 = resolve(m)
    x, y = PI.Resolution(d0).player_id(1, 100), PI.Resolution(d0).player_id(2, 100)
    first = answer(d0, tx, 450, IC.PLAYER, y)
    second = answer(d0, tx, 450, IC.PLAYER, x)
    d = resolve(m, [first, second])
    assert pid(d, tx, 450) == x
    assert d["persistent"]["user_constraints"]["superseded"] == 1
    rev = answer(d0, tx, 450, IC.REVOKE)
    d2 = resolve(m, [first, second, rev])
    assert pid(d2, tx, 450) is None, "revoked: back to automatic (uncertain)"


def test_p14_an_answer_for_a_segment_that_no_longer_exists_is_stale_or_remapped():
    m, tx, ty = world()
    d0 = resolve(m)
    x = PI.Resolution(d0).player_id(1, 100)
    c = answer(d0, tx, 450, IC.PLAYER, x)
    stale = dict(c, track_segment_id="T999.0", track_id=999)
    d = resolve(m, [stale])
    assert d["persistent"]["user_constraints"]["status_counts"] == {IC.STALE: 1}
    moved = dict(c, track_segment_id=f"T{tx}.9")       # same track, same span: remapped
    d2 = resolve(m, [moved])
    assert pid(d2, tx, 450) == x
    assert d2["persistent"]["user_constraints"]["remapped"] == {f"T{tx}.9": seg(d0, tx, 450)}


# ======================================================================= scenarios
def test_p15_off_court_people_and_line_judges_never_get_a_player_id():
    w = L.World(300)
    w.walk(1, 0, 299, (1.5, 11.0), (2.0, 11.5), kit="A")
    w.walk(2, 0, 299, (4.0, 2.0), (4.5, 2.5), kit="B")
    for k, (f0, f1) in enumerate(((0, 60), (70, 140), (150, 220), (230, 299))):
        w.still(50 + k, f0, f1, (-2.5, 6.7), kit="C", is_player=False)
    d = w.manager(dict(PERS), mode="singles").finalize()
    for k in range(4):
        e = PI.Resolution(d).entry(50 + k, 60 + 80 * k if k < 3 else 250)
        assert e is None or PI.Resolution(d).player_id(50 + k, e["start_frame"]) is None
    assert d["player_count"]["participants"] == 2


def test_p16_singles_doubles_three_and_four_players():
    for mode, n in (("singles", 2), ("doubles", 4)):
        w = L.World(300)
        spots = [(1.5, 11), (4.5, 11), (1.5, 2), (4.5, 2)][:n]
        for i, p in enumerate(spots):
            w.walk(i + 1, 0, 299, p, (p[0] + 0.3, p[1] + 0.2), kit="AB"[i // 2 if n == 4 else i])
        d = w.manager(dict(PERS), mode=mode).finalize()
        assert d["player_count"]["participants"] == n
    # three people for a doubles match: reported, never padded or merged to four
    w = L.World(300)
    for i, p in enumerate([(1.5, 11), (4.5, 11), (1.5, 2)]):
        w.walk(i + 1, 0, 299, p, (p[0] + 0.3, p[1] + 0.2), kit="AAB"[i])
    d = w.manager(dict(PERS), mode="doubles").finalize()
    assert d["player_count"]["participants"] == 3
    assert d["player_count"]["status"] != PI.PLAYER_COUNT_CONSISTENT
    # four people in a singles match: reported as an anomaly, not forced to two
    w = L.World(300)
    for i, p in enumerate([(1.5, 11), (4.5, 11), (1.5, 2), (4.5, 2)]):
        w.walk(i + 1, 0, 299, p, (p[0] + 0.3, p[1] + 0.2), kit="ABCD"[i])
    d = w.manager(dict(PERS), mode="singles").finalize()
    assert d["player_count"]["participants"] == 4
    assert d["player_count"]["status"] == PI.PLAYER_IDENTITY_ANOMALY


def test_p17_no_automatic_cross_video_identity():
    with tempfile.TemporaryDirectory() as d:
        reg = IC.UserPlayerRegistry(os.path.join(d, "users.json"))
        vid_a = reg.video_identity_id("match_a", "P2")
        assert reg.user_of(vid_a) is None
        try:
            reg.link(vid_a, confirmed_by="")
            raise AssertionError("a link without a person was accepted")
        except IC.ConfirmationError:
            pass
        rec = reg.link(vid_a, confirmed_by="coach", display_name="me", profile=[1, 0, 0, 0])
        assert rec["user_player_id"] == "user_player_1" and rec["status"] == "CONFIRMED"
        vid_b = reg.video_identity_id("match_b", "P2")
        props = reg.proposals({vid_b: [0.99, 0.05, 0, 0]}, min_similarity=0.9)
        assert props[0]["status"] == "PROPOSED" and \
            props[0]["candidates"][0]["user_player_id"] == "user_player_1"
        assert reg.user_of(vid_b) is None, "a proposal is never a link"
    m, tx, ty = world()
    doc = resolve(m)
    assert "never automatic" in doc["persistent"]["identity_namespace"]["cross_video"]


def test_p18_deterministic_output():
    m, tx, ty = world()
    d0 = resolve(m)
    c = [answer(d0, tx, 450, IC.PLAYER, PI.Resolution(d0).player_id(1, 100))]

    def strip(d):
        d = copy.deepcopy(d)
        d.pop("timing_seconds", None)
        d.get("v5", {}).pop("seconds", None)
        d.get("v5", {}).pop("timing", None)
        return json.dumps(d, sort_keys=True, default=str)
    assert strip(resolve(m, c)) == strip(resolve(m, c))


def test_p19_every_row_has_complete_provenance():
    m, tx, ty = world()
    d0 = resolve(m)
    d = resolve(m, [answer(d0, tx, 450, IC.PLAYER, PI.Resolution(d0).player_id(1, 100))])
    assert d["persistent"]["provenance_complete"] is True
    keys = {"player_id", "track_id", "track_segment_id", "identity_state", "source",
            "decision", "identity_score", "confidence_category", "evidence",
            "uncertainty_reasons"}
    for e in d["track_map"]:
        assert keys <= set(e["provenance"]) and e["provenance"]["source"] in PM.SOURCES
        if e["provenance"]["source"] in (PM.SOURCE_USER, PM.SOURCE_REFERENCE):
            assert e["provenance"]["confirmation_id"].startswith("uc_")


def test_p20_rollback_is_one_line_and_earlier_modes_carry_no_new_field():
    m, tx, ty = world()
    leg = m.fork(PI.merge_config({"mode": "legacy"})).finalize()
    v6p = m.fork(PI.merge_config({"mode": "v6_production"})).finalize()
    for d in (leg, v6p):
        assert "persistent" not in d and all("provenance" not in e for e in d["track_map"])
    from src.config_validation import resolve_player_identity_config as R
    assert R({})["mode"] == PI.MODE_LEGACY, "never auto-enabled"
    assert R({"player_identity": {"mode": "persistent"}})["mode"] == "persistent"


def test_p21_confidence_categories_follow_declared_thresholds():
    cfg = {"high": 0.85, "medium": 0.70}
    f = PM.confidence_category
    assert f(PI.CONFIRMED_PLAYER, PM.SOURCE_AUTOMATIC, 0.9, "CROSS_CUT_CONFIRMED", None,
             cfg) == PM.HIGH
    assert f(PI.CONFIRMED_PLAYER, PM.SOURCE_AUTOMATIC, 0.75, "CROSS_CUT_CONFIRMED", None,
             cfg) == PM.MEDIUM
    assert f(PI.CONFIRMED_PLAYER, PM.SOURCE_AUTOMATIC, 0.5, "CROSS_CUT_CONFIRMED", None,
             cfg) == PM.LOW
    assert f(PI.IDENTITY_UNCERTAIN, PM.SOURCE_AUTOMATIC, 0.99, None, None, cfg) == PM.UNCERTAIN
    assert f(PI.CONFIRMED_PLAYER, PM.SOURCE_AUTOMATIC, 0.99,
             "CROSS_CUT_CONFIRMED_BY_EXCLUSION", None, cfg) == PM.MEDIUM
    assert f(PI.CONFIRMED_PLAYER, PM.SOURCE_AUTOMATIC, 0.99, "CROSS_CUT_CONFIRMED",
             "TRACK_SUSPECT", cfg) == PM.MEDIUM
    assert f(PI.OFF_COURT_PERSON, PM.SOURCE_AUTOMATIC, None, None, None, cfg) == PM.NOT_A_PLAYER
    for bad in ({"high": 0.6, "medium": 0.7}, {"high": 1.2, "medium": 0.7}):
        try:
            PI.merge_config({"mode": "persistent", "persistent": {"confidence": bad}})
            raise AssertionError(f"accepted {bad}")
        except PI.PlayerIdentityError:
            pass


def test_p22_review_queue_and_representative_frames():
    m, tx, ty = world()
    d = resolve(m)
    q = d["persistent"]["review"]
    segs = {it["track_segment_id"] for it in q["items"]}
    assert {seg(d, tx, 450), seg(d, ty, 450)} <= segs
    assert {o["label"] for o in q["player_options"]} == {f"Player {i}" for i in range(1, 5)}
    assert all(o["reference_segment_id"] and o["reference_frames"] for o in q["player_options"])
    for it in q["items"]:
        fr = it["representative_frames"]
        assert 1 <= len(fr) <= 8, "a handful of frames, never dozens"
        roles = {r for f in fr for r in f["roles"]}
        assert {"beginning", "middle", "end", "highest_quality"} <= roles
        frames = [f["frame"] for f in fr]
        assert frames == sorted(set(frames))
        assert all(b - a >= 0.5 * L.FPS for a, b in zip(frames, frames[1:]))
    it = next(x for x in q["items"] if x["track_segment_id"] == seg(d, tx, 450))
    assert any("post_camera_cut" in f["roles"] for f in it["representative_frames"])
    # the frames a person was shown are stored with their answer
    c = answer(d, tx, 450, IC.PLAYER, PI.Resolution(d).player_id(1, 100))
    assert c["presented_frames"] == [450]


def test_p22b_an_answer_binds_to_the_players_first_appearance():
    """Measured on upload_85833c4c32: with the LONGEST segment as reference, an answer pulled
    a later segment into a class that founded a new player and split "Player 1" in two."""
    rows = [{"segment_id": "T8.1", "public_player_id": "P1", "start_frame": 58,
             "end_frame": 120, "canonical_state": PI.CONFIRMED_PLAYER},
            {"segment_id": "T10.3", "public_player_id": "P1", "start_frame": 1300,
             "end_frame": 2900, "canonical_state": PI.CONFIRMED_PLAYER},
            {"segment_id": "T2.0", "public_player_id": "P1", "start_frame": 10,
             "end_frame": 40, "canonical_state": PI.IDENTITY_UNCERTAIN}]
    assert PM._reference_segment(rows, "P1")["segment_id"] == "T8.1"
    m, tx, ty = world()
    d = resolve(m)
    for o in d["persistent"]["review"]["player_options"]:
        firsts = [e for e in d["track_map"] if e.get("public_player_id") == o["player_id"]
                  and e["canonical_state"] == PI.CONFIRMED_PLAYER]
        assert o["reference_segment_id"] == min(firsts, key=lambda e: e["start_frame"])[
            "segment_id"]


def test_p23_overlay_never_shows_an_uncertain_player_as_identified():
    from src.identity import player_identity_overlay as OV
    m, tx, ty = world()
    d0 = resolve(m)
    r0 = PI.Resolution(d0)
    text, shown = OV.label_for(r0, tx, 450)
    assert shown is None and text.startswith("UNKNOWN / ID: UNCERTAIN / SRC: AUTO")
    assert "REASON: SAME_KIT_CONFLICT_UNRESOLVED" in text
    d = resolve(m, [answer(d0, tx, 450, IC.PLAYER, r0.player_id(1, 100))])
    text, shown = OV.label_for(PI.Resolution(d), tx, 450)
    assert shown is not None and "ID: HIGH / SRC: USER" in text
    text, _ = OV.label_for(PI.Resolution(d), ty, 450)
    assert "SRC: AUTO+USER" in text


def test_p24_reid_is_off_and_unapproved_models_are_refused():
    p = RP.make_reid_provider()
    assert not p.available() and p.extract_embedding(np.zeros((64, 32, 3), np.uint8)) is None
    q = RP.make_reid_provider("person_detector_dinov2_backbone", purpose="identity")
    md = q.metadata()
    assert not q.available() and md["approval_status"] == "LICENCE_VERIFIED_NOT_APPROVED"
    assert md["decides_alone"] is False and md["sha256"]
    from src.config_validation import resolve_player_identity_config as R, ConfigError
    for k, name in (("reid", "person_detector_dinov2_backbone"),
                    ("jersey_ocr", "qwen3_vl_8b_ollama")):
        try:
            R({"player_identity": {"mode": "persistent",
                                   "persistent": {k: {"enabled": True, "provider": name}}}})
            raise AssertionError(f"{k}: an unapproved model was enabled")
        except ConfigError:
            pass
    m, tx, ty = world()
    feats = resolve(m)["persistent"]["features"]
    assert feats["reid"]["enabled"] is False and feats["jersey_ocr"]["enabled"] is False
    assert all({"enabled", "version", "model", "thresholds", "license_status",
                "approval_status"} <= set(v) for v in feats.values())


def test_p25_confirmation_store_is_append_only_and_tolerates_a_damaged_line():
    with tempfile.TemporaryDirectory() as d:
        st = IC.ConfirmationStore(d)
        c1 = IC.make_confirmation("v", "T1.0", IC.IGNORE, confirmed_by="a")
        c2 = IC.make_confirmation("v", "T2.0", IC.NEW_PLAYER, confirmed_by="a")
        st.append(c1)
        st.append(c2)
        with open(st.path_for("v"), "a", encoding="utf-8") as fh:
            fh.write('{"schema": "identity_confirmation/1", "broken\n')
        recs, bad = st.read("v")
        assert [r["confirmation_id"] for r in recs] == [c1["confirmation_id"],
                                                        c2["confirmation_id"]]
        assert bad == [3]
    for bad in ({"decision": "MAYBE"}, {"confirmed_by": ""}):
        try:
            IC.make_confirmation("v", "T1.0", bad.get("decision", IC.PLAYER),
                                 confirmed_by=bad.get("confirmed_by", "a"),
                                 target_reference_segment_id="T2.0")
            raise AssertionError(f"accepted {bad}")
        except IC.ConfirmationError:
            pass


# ======================================================================= integration
def test_p26_records_to_identity_to_downstream_contract():
    """tracker records -> PersistentIdentityManager -> contract -> ownership / analytics."""
    from streamlit_app.services import player_identity_service as PIDS
    w = L.World(300)
    w.walk(1, 0, 299, (1.5, 11.0), (2.0, 11.5), kit="A")
    w.walk(2, 0, 299, (4.0, 2.0), (4.5, 2.5), kit="B")
    mgr = PM.PersistentIdentityManager(PERS, video_id="synthetic", fps=L.FPS,
                                       match_mode="singles")
    for f in range(w.n):
        mgr.ingest({"frame_index": f, "timestamp_seconds": f / L.FPS,
                    "court": {"valid": True},
                    "players": [{"local_track_id": r["track_id"],
                                 "bbox": list(L.box_at(r["x"], r["y"])), "confidence": 0.9,
                                 "provenance": "detected", "is_player": True,
                                 "court_position": {"x": r["x"], "y": r["y"]}}
                                for r in w.rows[f]]})
    doc = mgr.resolve()
    c = mgr.player_of(1, 150)
    assert c["player_id"] and c["identity_state"] == PI.CONFIRMED_PLAYER
    res = PI.Resolution(doc)
    idx = {(150, 1): res.player_id(1, 150)}
    assert PIDS.owner_key({"track_id": 1, "peak_frame": 150}, idx) == c["player_id"]
    from src.components import player_identity as CPI
    cert = CPI.identity_certainty(doc, c["player_id"])
    assert cert["identity_version"] == "persistent" and cert["identity_validated"] is False
    assert [g["player_id"] for g in mgr.gallery() if g["participant"]] == sorted(
        {res.player_id(1, 150), res.player_id(2, 150)})
    assert all(g["video_identity_id"].startswith("synthetic:") for g in mgr.gallery())
    ov = mgr.overlay(150)
    assert {o["track_id"] for o in ov} == {1, 2} and all(o["identified"] for o in ov)


LABEL_ONLY_51 = {"test_t02_disabled_v5_1_is_v5_and_older_modes_carry_no_v5_1_field",
                 "test_t22_dashboard_count_and_ai_coach_wording",
                 "test_t23_speed_invalidation_is_unchanged_under_v5_1"}


def test_p27_the_v5_1_suite_holds_under_mode_persistent_without_answers():
    saved = dict(T51.V51MODE)
    T51.V51MODE.clear()
    T51.V51MODE.update(PERS)
    failed = []
    try:
        for n, f in sorted(vars(T51).items()):
            if n.startswith("test_") and callable(f) and n not in LABEL_ONLY_51:
                try:
                    f()
                except Exception as exc:                                 # noqa: BLE001
                    failed.append(f"{n}: {type(exc).__name__}: {exc}")
    finally:
        T51.V51MODE.clear()
        T51.V51MODE.update(saved)
    assert not failed, failed


def test_p28_persistent_without_answers_equals_v6_production_jersey_off():
    def key(d):
        return [(e["track_id"], e["start_frame"], e["end_frame"], e["player_id"],
                 e["canonical_state"]) for e in d["track_map"]]
    for kw in ({}, {"after": ("C", "D")}, {"reuse_ids": True}):
        m, _, _ = T51.teammates_world(dict(PERS), lower_after=T51.inverted, **kw)
        p = resolve(m)
        v = m.fork(PI.merge_config({"mode": "v6_production"})).finalize()
        assert key(p) == key(v), kw


def test_p29_performance_overhead_is_bounded():
    import time as _t
    m, _, _ = world()

    def best(cfg, conf=None):
        ts = []
        for _ in range(3):
            f = m.fork(cfg)
            f.identity_confirmations = conf
            t0 = _t.perf_counter()
            f.finalize()
            ts.append(_t.perf_counter() - t0)
        return min(ts)
    t6p = best(PI.merge_config({"mode": "v6_production"}))
    tp = best(PI.merge_config(PERS), [])
    assert tp <= 1.5 * t6p + 0.05, f"persistent {tp:.3f}s vs V6-P {t6p:.3f}s"


if __name__ == "__main__":
    main(globals())
