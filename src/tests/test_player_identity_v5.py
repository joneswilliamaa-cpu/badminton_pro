"""
Identity V5 (mode: v5): persistent-player re-identification across camera cuts. The regression
cases of the V5 brief (section 39). Synthetic worlds whose truth is known by construction; no
GPU, no video.

  camera cuts    hard cut, gradual transition, dissolve; event fields; low confidence
  re-id          same player, same-kit teammates (with / without lower-body evidence),
                 different-kit teammates, tracker id reset and id reuse after a cut, a player
                 entering after a cut, a player leaving before it, all / partial players
  assignment     global (one player never owns two simultaneous chains), ambiguous joint
                 assignment stays IDENTITY_UNCERTAIN, recovery window, RECOVERY_PENDING
  safety         V4-uncertain chains never found players, conflicts kept, background people,
                 line judges, count anomaly, singles, doubles
  ReID           unavailable / disabled / unapproved / missing / hash mismatch / invalid and
                 low-quality crops; never a fabricated score
  gallery        contamination refused, uncertain chains never update a gallery
  downstream     event contract, rally / stroke ownership, dashboard count, AI Coach wording
  isolation      legacy and V4 documents carry no V5 field
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_v5 as V5                 # noqa: E402
from src.identity import person_reid as PR                        # noqa: E402
from _runner import main                                           # noqa: E402
import test_player_identity_layer as L                             # noqa: E402

V5MODE = {"mode": "v5"}
K = L.KIT
CUT = 300


def lower(m, fn):
    """Lower-body embeddings: fn(track, frame) -> kit letter | None."""
    for tid, obs in m.tracks.items():
        for o in obs:
            k = fn(tid, o.frame)
            if k is not None and o.real and o.frame % 6 == 0:
                o.low = {"shorts": K[k] + 0.01, "shoes": K[k] + 0.01}


def doubles_cut(teammate_kits=("A", "A"), lower_body=True, reuse_ids=False, swap_sides=True,
                cfg=None, extra=None):
    """X, Y (near half) and Z (kit B), W (kit C) (far half). A hard cut at f300; after it the
    tracker starts new ids (or REUSES 1 and 2 on the other teammate), and the near teammates
    stand on the other side. X wears lower-body C, Y wears D."""
    w = L.World(600)
    kx, ky = teammate_kits
    w.walk(1, 0, CUT - 1, (1.5, 11.0), (1.6, 11.2), kit=kx)
    w.walk(2, 0, CUT - 1, (4.5, 11.0), (4.4, 11.2), kit=ky)
    w.walk(3, 0, CUT - 1, (1.5, 2.0), (1.6, 2.2), kit="B")
    w.walk(4, 0, CUT - 1, (4.5, 2.0), (4.4, 2.2), kit="C")
    w.bounds.add(CUT)
    xs, ys = ((4.5, 1.5) if swap_sides else (1.5, 4.5))
    tx, ty = ((2, 1) if reuse_ids else (11, 12))
    w.walk(tx, CUT, 599, (xs, 11.0), (xs, 11.3), kit=kx)
    w.walk(ty, CUT, 599, (ys, 11.0), (ys, 11.3), kit=ky)
    w.walk(13, CUT, 599, (1.5, 2.0), (1.7, 2.3), kit="B")
    w.walk(14, CUT, 599, (4.5, 2.0), (4.3, 2.3), kit="C")
    if extra:
        extra(w)
    m = w.manager(dict(V5MODE, **(cfg or {})))
    who = {1: "X", 2: "Y"}

    def person(t, f):
        if f < CUT:
            return who.get(t)
        return "X" if t == tx else "Y" if t == ty else None
    if lower_body:
        lower(m, lambda t, f: {"X": "C", "Y": "D"}.get(person(t, f)))
    return m, tx, ty


def pid(doc, track, frame, participants_only=False):
    return PI.Resolution(doc).player_id(track, frame, participants_only=participants_only)


def entry(doc, track, frame):
    return PI.Resolution(doc).entry(track, frame)


# ======================================================================= modes / isolation
def test_w01_v5_is_opt_in_and_says_so():
    from src.config_validation import resolve_player_identity_config as R
    from src.components import player_identity as CPI
    assert R({})["mode"] == PI.MODE_LEGACY, "V5 must never be auto-enabled"
    assert R(CPI.with_identity_mode({}, "v5"))["mode"] == PI.MODE_V5
    m, _, _ = doubles_cut()
    doc = m.finalize()
    assert doc["identity_version"] == "v5"
    assert doc["camera_cuts"] and "v5" in doc and doc["stats"]["camera_cuts"] == 1


def test_w02_legacy_and_v4_carry_no_v5_field():
    w = L.World(400).walk(1, 0, 199, (1, 10), (2, 10)).walk(5, 200, 399, (2, 10), (2, 11))
    w.bounds.add(200)
    for mode in ({"mode": "legacy"}, {"mode": "candidate"}):
        doc = w.manager(mode).finalize()
        assert "camera_cuts" not in doc and "v5" not in doc
        assert all("cross_cut" not in e for e in doc["track_map"])


def test_w03_invalid_v5_configuration_is_refused():
    for bad in ({"recovery": {"ambiguity_margin": -0.1}},
                {"recovery": {"new_player_max_score": 0.9, "min_identity_score": 0.5}},
                {"assignment": {"method": "nearest_neighbour"}},
                {"recovery": {"typo": 1}},
                {"nonsense": {}}):
        try:
            PI.merge_config({"mode": "v5", "v5": bad})
            raise AssertionError(f"accepted {bad}")
        except PI.PlayerIdentityError:
            pass


# ======================================================================= camera cuts
def test_w04_camera_cut_events_hard_gradual_and_dissolve():
    w = L.World(400).walk(1, 0, 399, (1, 10), (2, 10))
    w.bounds.update({100, 200})
    w.dissolves.add(300)
    m = w.manager(V5MODE)
    m.scene_cut_signal = [{"frame": 200, "change": 40.0, "local_median": 2.0, "ratio": 20.0,
                           "run_frames": 6}]
    m.pixel_cuts = [200]
    m.finalize()
    ev = {e["frame"]: e for e in V5.camera_cut_events(m)}
    assert set(ev) == {100, 200, 300}
    for e in ev.values():
        assert {"event", "frame", "timestamp", "confidence", "previous_shot_id",
                "new_shot_id", "reason"} <= set(e)
    assert ev[100]["reason"] == "SHOT_DETECTOR" and ev[100]["confidence"] == 0.75
    assert ev[200]["reason"] == "GRADUAL_TRANSITION_PIXELS"
    assert ev[300]["reason"] == "DISSOLVE" and ev[300]["confidence"] == 0.5
    assert ev[100]["previous_shot_id"] != ev[100]["new_shot_id"]
    # every boundary still separates scenes, a dissolve included
    assert V5.scene_of(m, 299) != V5.scene_of(m, 301)
    m2 = w.manager(dict(V5MODE, v5={"camera_cut": {"confidence_threshold": 0.8}}))
    m2.finalize()
    labels = {e["frame"]: e["event"] for e in V5.camera_cut_events(m2)}
    assert labels[100] == V5.LOW_CONFIDENCE_BOUNDARY and labels[300] == V5.LOW_CONFIDENCE_BOUNDARY


# ======================================================================= re-identification
def test_w05_same_kit_teammates_with_lower_body_are_recovered_after_a_cut():
    m, tx, ty = doubles_cut()
    doc = m.finalize()
    x, y = pid(doc, 1, 100), pid(doc, 2, 100)
    z, wv = pid(doc, 3, 100), pid(doc, 4, 100)
    assert len({x, y, z, wv}) == 4 and None not in {x, y, z, wv}
    assert pid(doc, tx, 450) == x and pid(doc, ty, 450) == y, "teammates swapped or lost"
    assert pid(doc, 13, 450) == z and pid(doc, 14, 450) == wv
    assert doc["player_count"]["participants"] == 4, "a camera cut must not add players"
    assert entry(doc, tx, 450)["cross_cut"]["decision"] in (V5.D_CONFIRMED, V5.D_RECOVERED)


def test_w06_same_kit_teammates_without_evidence_stay_uncertain_never_merged():
    m, tx, ty = doubles_cut(lower_body=False)
    doc = m.finalize()
    for t in (tx, ty):
        e = entry(doc, t, 450)
        assert e["cross_cut"]["decision"] in (V5.D_AMBIGUOUS, V5.D_LOST, V5.D_KEPT_UNCERTAIN)
        assert PI.Resolution(doc).player_id(t, 450) is None
        assert e["canonical_state"] == PI.IDENTITY_UNCERTAIN
        assert set(e["possible_players"] or []) == {pid(doc, 1, 100), pid(doc, 2, 100)}
        assert e["cross_cut"]["joint_margin"] is not None and \
            e["cross_cut"]["joint_margin"] < 0.10
    # the different-kit opponents are still recovered, and no new player was invented
    assert pid(doc, 13, 450) == pid(doc, 3, 100) and pid(doc, 14, 450) == pid(doc, 4, 100)
    assert doc["player_count"]["participants"] == 4


def test_w07_different_kit_teammates_are_recovered_on_appearance_alone():
    m, tx, ty = doubles_cut(teammate_kits=("A", "D"), lower_body=False)
    doc = m.finalize()
    assert pid(doc, tx, 450) == pid(doc, 1, 100) and pid(doc, ty, 450) == pid(doc, 2, 100)


def test_w08_tracker_id_reuse_after_a_cut_is_not_continuity():
    """After the cut the tracker REUSES ids 1 and 2 - on the other teammate each. V5 must
    follow the people, not the ids."""
    m, tx, ty = doubles_cut(reuse_ids=True)
    assert (tx, ty) == (2, 1)
    doc = m.finalize()
    x_before, y_before = pid(doc, 1, 100), pid(doc, 2, 100)
    assert pid(doc, 2, 450) == x_before and pid(doc, 1, 450) == y_before


def test_w09_player_entering_after_a_cut_and_player_leaving_before_it():
    w = L.World(600)
    w.walk(1, 0, CUT - 1, (3.0, 11.0), (3.2, 11.0), kit="A")
    w.walk(2, 0, CUT - 1, (3.0, 2.0), (3.2, 2.0), kit="B")      # leaves before the cut
    w.bounds.add(CUT)
    w.walk(11, CUT, 599, (3.0, 11.0), (2.8, 11.0), kit="A")     # same player
    w.walk(12, CUT, 599, (3.0, 2.0), (2.8, 2.0), kit="D")       # someone new
    doc = w.manager(V5MODE).finalize()
    assert pid(doc, 11, 450) == pid(doc, 1, 100)
    new = pid(doc, 12, 450)
    assert new is not None and new not in (pid(doc, 1, 100), pid(doc, 2, 100))
    assert entry(doc, 12, 450)["cross_cut"]["decision"] == V5.D_NEW


def test_w10_partial_players_after_a_cut():
    """Only two of four players return; the absent two are not re-assigned to anyone."""
    w = L.World(600)
    for tid, (x, y), k in ((1, (1.5, 11), "A"), (2, (4.5, 11), "D"), (3, (1.5, 2), "B"),
                           (4, (4.5, 2), "C")):
        w.still(tid, 0, CUT - 1, (x, y), kit=k)
    w.bounds.add(CUT)
    w.still(13, CUT, 599, (1.5, 2), kit="B")
    w.still(12, CUT, 599, (4.5, 11), kit="D")
    doc = w.manager(V5MODE).finalize()
    assert pid(doc, 13, 450) == pid(doc, 3, 100) and pid(doc, 12, 450) == pid(doc, 2, 100)
    assert doc["player_count"]["participants"] == 4


# ======================================================================= assignment
def test_w11_global_assignment_never_gives_one_player_two_simultaneous_chains():
    """The brief's example: T41->P1 .91, T41->P2 .90, T42->P1 .89, T42->P2 .20. Independent
    nearest neighbours give both to P1; the joint solution gives T41->P2, T42->P1."""
    from collections import Counter
    r = V5.CrossCutResolver.__new__(V5.CrossCutResolver)
    r.timing = Counter()
    V = np.full((2, 4), V5.NEG)
    V[0, 0], V[0, 1], V[1, 0], V[1, 1] = 0.91, 0.90, 0.89, 0.20
    V[0, 2] = V[1, 3] = 0.35
    total, pairs = r._solve(V)
    got = dict(pairs)
    assert got[0] == 1 and got[1] == 0, got
    assert abs(total - 1.79) < 1e-9
    m, tx, ty = doubles_cut()
    doc = m.finalize()
    owners = [pid(doc, t, 450) for t in (tx, ty, 13, 14)]
    assert len([o for o in owners if o]) == len({o for o in owners if o})


def test_w12_recovery_window_marks_the_frames_before_confirmation():
    m, tx, ty = doubles_cut()
    doc = m.finalize()
    e = entry(doc, tx, 450)
    cf = e["cross_cut"]["confirm_frame"]
    assert cf is not None and CUT < cf < 599
    iv = [i for i in e["intervals"] or [] if i["state"] == PI.RECOVERY_PENDING]
    assert iv and iv[0]["start_frame"] == e["start_frame"] and iv[0]["end_frame"] == cf - 1
    res = PI.Resolution(doc)
    assert res.canonical_state(tx, CUT + 5) == PI.RECOVERY_PENDING
    assert res.canonical_state(tx, 590) == PI.CONFIRMED_PLAYER
    assert res.player_id(tx, CUT + 5) == res.player_id(1, 100), "identity kept while pending"


def test_w13_too_little_post_cut_evidence_is_recovery_pending():
    """Z is off screen after the cut except for 13 frames: it resembles Z, but 13 real frames
    are below confirmation_frames (15) - RECOVERY_PENDING, no identity yet."""
    w = L.World(600)
    w.walk(1, 0, CUT - 1, (3.0, 11.0), (3.2, 11.0), kit="A")
    w.walk(2, 0, CUT - 1, (3.0, 2.0), (3.2, 2.0), kit="B")
    w.bounds.add(CUT)
    w.walk(11, CUT, 599, (3.0, 11.0), (2.8, 11.0), kit="A")
    w.walk(12, 450, 462, (3.0, 2.0), (3.1, 2.0), kit="B")
    doc = w.manager(V5MODE).finalize()
    e = entry(doc, 12, 455)
    assert e["cross_cut"]["decision"] == V5.D_PENDING, e["cross_cut"]
    assert e["canonical_state"] == PI.RECOVERY_PENDING
    assert PI.Resolution(doc).player_id(12, 455) is None
    assert [c["player_id"] for c in e["cross_cut"]["candidates"]] == [pid(doc, 2, 100)]


def test_w14_v4_uncertain_chain_never_founds_a_player():
    m, tx, ty = doubles_cut(lower_body=False)
    doc = m.finalize()
    post = [c for b in doc["v5"]["batches"] for c in b["chains"] if c["start"] >= CUT]
    assert len(post) == 4
    assert not [c for c in post if c["decision"] in (V5.D_NEW, V5.D_FOUNDING)], post
    v4_uncertain = [e for e in m.tracklets if e.start >= CUT and
                    e.cross_cut["decision"] == V5.D_KEPT_UNCERTAIN]
    for t in v4_uncertain:
        assert t.player_id is None or PI.Resolution(doc).player_id(t.track_id, 450) is None


# ======================================================================= safety
def test_w15_identity_conflict_survives_v5():
    w = L.World(300)
    w.walk(1, 0, 149, (1.0, 10.0), (3.0, 10.0)).walk(2, 0, 149, (5.0, 10.0), (3.0, 10.0))
    w.walk(3, 0, 149, (3.0, 12.0), (3.0, 10.0))
    w.walk(1, 150, 299, (3.0, 10.0), (1.0, 10.0)).walk(2, 150, 299, (3.0, 10.0), (5.0, 10.0))
    w.walk(3, 150, 299, (3.0, 10.0), (3.0, 12.0))
    m = w.manager(V5MODE)
    before, after = {1: "A", 2: "B", 3: "C"}, {1: "B", 2: "C", 3: "A"}
    emb = {}
    for tid, obs in m.tracks.items():
        for o in obs:
            if o.frame % 6 == 0:
                emb[(o.frame, tid)] = K[before[tid] if o.frame < 150 else after[tid]] + 0.01
    m.attach_appearance(emb)
    low = {"A": "C", "B": "D", "C": "A"}
    lower(m, lambda t, f: low[before[t] if f < 150 else after[t]])
    doc = m.finalize()
    res = PI.Resolution(doc)
    for t in (1, 2, 3):
        assert res.canonical_state(t, 250) == PI.IDENTITY_CONFLICT
        assert res.player_id(t, 250) is None


def test_w16_background_people_and_line_judges_are_never_players():
    def extra(w):
        w.still(40, 0, 599, (-4.0, 7.0), kit="A")                       # spectator, same kit
        for i, (f0, f1) in enumerate(((0, 120), (130, 290), (CUT, 450), (460, 599))):
            w.still(50 + i, f0, f1, (6.6, 6.0), kit="A", is_player=False)  # line judge
    m, _, _ = doubles_cut(extra=extra)
    doc = m.finalize()
    res = PI.Resolution(doc)
    assert res.player_id(40, 400) is None
    assert all(res.player_id(50 + i, f) is None for i, f in enumerate((60, 200, 400, 500)))
    assert doc["player_count"]["participants"] == 4


def test_w17_singles_doubles_and_count_anomaly():
    w = L.World(600)
    w.walk(1, 0, CUT - 1, (3, 11), (3.2, 11), kit="A").walk(2, 0, CUT - 1, (3, 2), (3.2, 2),
                                                             kit="B")
    w.bounds.add(CUT)
    w.walk(11, CUT, 599, (3, 11), (2.8, 11), kit="A").walk(12, CUT, 599, (3, 2), (2.8, 2),
                                                           kit="B")
    doc = w.manager(V5MODE).finalize()
    assert doc["match_mode"]["inferred"] == PI.SINGLES
    assert doc["player_count"]["status"] == PI.PLAYER_COUNT_CONSISTENT
    assert pid(doc, 11, 450) == pid(doc, 1, 100) and pid(doc, 12, 450) == pid(doc, 2, 100)
    m, _, _ = doubles_cut()
    doc = m.finalize()
    assert doc["match_mode"]["inferred"] == PI.DOUBLES
    assert doc["player_count"]["status"] == PI.PLAYER_COUNT_CONSISTENT
    m, _, _ = doubles_cut(extra=lambda w: (w.still(21, 0, 599, (3.0, 9.0), kit="D"),
                                           w.still(22, 0, 599, (3.0, 4.0), kit="D")))
    assert m.finalize()["player_count"]["status"] == PI.PLAYER_IDENTITY_ANOMALY


# ======================================================================= ReID
def test_w18_reid_unavailable_disabled_and_unapproved():
    for prov in (PR.make_person_reid("none"), PR.make_person_reid(None),
                 PR.make_person_reid("osnet_x1_0"), PR.make_person_reid("x", enabled=False)):
        assert not prov.available()
        assert prov.extract_embedding(np.zeros((128, 64, 3), np.uint8)) is None
        assert prov.meta()["is_a_trained_person_reid_model"] is False
    assert PR.make_person_reid("x", enabled=False).status == PR.DISABLED
    m, tx, _ = doubles_cut()
    doc = m.finalize()
    comps = entry(doc, tx, 450)["cross_cut"]
    rec = next(c for b in doc["v5"]["batches"] for c in b["chains"]
               if c.get("components"))
    assert rec["components"]["reid"]["state"] == V5.UNAVAILABLE
    assert rec["components"]["reid"]["value"] is None
    assert rec["components"]["body_shape"]["state"] == V5.UNAVAILABLE
    assert doc["v5"]["reid"]["status"] == PR.DISABLED
    assert comps["decision"] in V5.ASSIGNED


def test_w19_reid_model_missing_or_tampered_is_unavailable():
    with tempfile.TemporaryDirectory() as d:
        ckpt = os.path.join(d, "m.pt")
        open(ckpt, "wb").write(b"not a model")
        good = hashlib.sha256(b"not a model").hexdigest()
        entry_ = {"name": "m", "path": ckpt, "sha256": good, "architecture": "osnet_x1_0",
                  "training_data": "x", "license": "x", "input_size": [256, 128],
                  "embedding_dim": 512, "approved_by": "x", "approved_at": "x"}
        reg = os.path.join(d, "reg.json")
        for e, why in ((dict(entry_, path=os.path.join(d, "missing.pt")), "not found"),
                       (dict(entry_, sha256="0" * 64), "hash"),
                       (dict(entry_, architecture="imagenet_classifier"), "not a person"),
                       (dict(entry_, license=""), "incomplete"),
                       (entry_, "load failed")):
            json.dump({"models": [e]}, open(reg, "w"))
            p = PR.make_person_reid("m", path=reg)
            assert not p.available() and why in p.reason, (why, p.reason)


def test_w20_invalid_and_low_quality_crops_give_no_embedding():
    class Fake(PR.PersonReIDProvider):
        name = "fake"

        def __init__(self):
            super().__init__(status=PR.AVAILABLE)
            self.reason = None

        def _embed(self, crop):
            return np.ones(8)
    p = Fake()
    rng = np.random.default_rng(0)
    good = rng.integers(0, 255, (128, 64, 3)).astype(np.uint8)
    assert p.extract_embedding(None) is None
    assert p.extract_embedding(np.zeros((128, 64), np.uint8)) is None
    assert p.extract_embedding(np.full((128, 64, 3), np.nan)) is None
    assert p.extract_embedding(good[:20, :10]) is None
    assert p.extract_embedding(np.full((128, 64, 3), 7, np.uint8)) is None
    e = p.extract_embedding(good)
    assert e is not None and abs(np.linalg.norm(e) - 1.0) < 1e-9
    assert set(p.rejected) == {"INVALID_CROP_NONE", "INVALID_CROP_SHAPE",
                               "INVALID_CROP_NONFINITE", "LOW_QUALITY_TOO_SMALL",
                               "LOW_QUALITY_FLAT"}
    assert p.compare(e, e) == 1.0 and p.compare(e, None) is None
    assert p.batch_compare(e, [e, None, -e]) == [1.0, None, 0.0]


# ======================================================================= gallery
def test_w21_gallery_contamination_is_refused():
    m, _, _ = doubles_cut()
    m.finalize()
    r = V5.CrossCutResolver(m)
    a = V5.Player("A", V5.PlayerIdentityGallery(16, 0.0))
    b = V5.Player("B", V5.PlayerIdentityGallery(16, 0.0))
    a.gallery.add({"appearance": K["A"] / 1.0}, 0.0, 1.0)
    b.gallery.add({"appearance": K["B"] / 1.0}, 0.0, 1.0)
    r.players = [a, b]
    chain = V5.Chain("C", 1, [next(t for t in m.tracklets if t.cls == PI.CONFIRMED_PLAYER)],
                     None)
    r._commit(chain, a, {"appearance": K["B"] / 1.0}, conf=0.95, confirm_at=None)
    assert a.gallery.updates == 1 and a.gallery.rejected["CLOSER_TO_ANOTHER_PLAYER"] == 1
    assert chain.record["gallery_updated"] is False
    r._commit(chain, a, {"appearance": K["A"] / 1.0}, conf=0.50, confirm_at=None)
    assert a.gallery.rejected["LOW_CONFIDENCE"] == 1 and a.gallery.updates == 1


def test_w22_uncertain_chains_never_update_a_gallery():
    m, tx, ty = doubles_cut(lower_body=False)
    doc = m.finalize()
    for p in m.v5_players.values():
        for c in p.chains:
            if c.decision not in V5.ASSIGNED:
                raise AssertionError("an undecided chain was attached to a player")
    uncertain = [c for b in doc["v5"]["batches"] for c in b["chains"]
                 if c["decision"] in (V5.D_AMBIGUOUS, V5.D_LOST, V5.D_KEPT_UNCERTAIN)]
    assert uncertain and all(not c.get("gallery_updated") for c in uncertain)


# ======================================================================= downstream
def test_w23_event_contract_rally_and_stroke_ownership():
    m, tx, ty = doubles_cut()
    doc = m.finalize()
    res = PI.Resolution(doc)
    ev = res.event_identity(tx, 450)
    assert set(ev) == {"track_id", "player_id", "player_identity_confidence",
                       "identity_state"}
    assert ev["player_id"] == res.player_id(1, 100) and ev["track_id"] == tx
    from streamlit_app.services import player_identity_service as PIDS
    index = {(450, tx): res.player_id(tx, 450)}
    assert PIDS.owner_key({"track_id": tx, "peak_frame": 450}, index) == res.player_id(1, 100)
    # a stroke on a post-cut chain that stayed uncertain is excluded, never given a track id
    m2, tx2, _ = doubles_cut(lower_body=False)
    doc2 = m2.finalize()
    idx2 = {(450, tx2): PI.Resolution(doc2).player_id(tx2, 450)}
    assert PIDS.owner_key({"track_id": tx2, "peak_frame": 450}, idx2) is None


def test_w24_dashboard_count_and_ai_coach_wording():
    from streamlit_app.services import player_performance_service as PPS
    from streamlit_app.services.ai_coach import coach_context as CC
    from src.components import player_identity as CPI
    m, tx, ty = doubles_cut(lower_body=False)
    doc = m.finalize()
    parts = PI.Resolution(doc).participants()
    analysis = {"session_id": "synthetic", "player_identity": doc,
                "players": [{"analytics_player_id": f"synthetic:player_{p['player_id']}",
                             "identity": {"player_id": p["player_id"]}} for p in parts]}
    assert len(PPS.all_bundles(analysis)) == 4
    cert = CPI.identity_certainty(doc, pid(doc, 1, 100))
    assert cert["identity_version"] == "v5" and cert["camera_cuts_in_span"] == 0
    assert cert["identity_validated"] is False
    bundle = {"identity": {"identity_scope": "PERSISTENT_PLAYER",
                           "identity_certainty": {"status": "PARTLY_UNCERTAIN",
                                                  "uncertain_share": 0.3,
                                                  "camera_cuts_in_span": 2,
                                                  "identity_validated": False}},
              "cells": {}}
    ctx = CC.build("how fast?", "summary", players=[{"label": "Player 2"}], bundles=[bundle])
    s = ctx["players"][0]["identity_status"]
    assert "PARTLY_UNCERTAIN" in s and "30%" in s and "camera cut" in s
    assert "not reliable" in s and "NOT validated" in s
    assert "raw" not in s.lower().split(":")[0]


if __name__ == "__main__":
    main(globals())
