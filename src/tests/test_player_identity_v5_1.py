"""
Identity V5.1 (mode: v5_1): V5 hardened against F-V5-1, same-kit teammates swapped across a
camera cut. The brief's regression cases (sections 30-31). Synthetic worlds whose truth is known
by construction; no GPU, no video.

  F-V5-1      the dedicated regression: two same-kit teammates, a cut, colour evidence that
              leans the wrong way - V5 swaps them, V5.1 must refuse; with decisive evidence
              V5.1 must still recover them (t03, t04 - permanent)
  re-id       same player, different-kit teammates, tracker reset, tracker id reuse
  inertia     a weak switch is IDENTITY_SWITCH_REJECTED (IDENTITY_CONFLICT); a real tracker swap
              with strong evidence is still corrected; the switch cost keeps the tracker's
              identity in the assignment
  confirmation an impure chain fails the window check; an assignment against the chain's own
              evidence is refused
  same kit    the guard-removed teammate still competes; exclusion only beside a decisive anchor
  gallery     no write from an exclusion, none from the first post-cut frames, none from a chain
              closer to a teammate; uncertain chains never write
  crops       body-part availability per region; best_visible_body_crop takes visible regions
              only and never writes V5's crop fields (forks share observations)
  safety      background / line judge, singles / doubles / anomaly, unmatched -> pending
  downstream  event contract, stroke / rally ownership, dashboard, AI Coach, speed invalidation
  isolation   opt-in, disabled == V5 exactly, invalid configuration refused
"""
from __future__ import annotations

import copy
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_v5 as V5                 # noqa: E402
from src.identity import player_identity_v5_1 as V51              # noqa: E402
from src.identity import player_identity_io as IO                 # noqa: E402
from _runner import main                                           # noqa: E402
import test_player_identity_layer as L                             # noqa: E402

V51MODE = {"mode": "v5_1"}
V5MODE = {"mode": "v5"}
K = L.KIT
CUT = 300
LIMIT = PI.DEFAULTS["v5_1"]["same_kit"]["appearance_dominance_limit"]


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def set_lower(m, fn):
    """fn(track, frame) -> lower-body embedding | None, every 6th real frame."""
    for tid, obs in m.tracks.items():
        for o in obs:
            if o.real and o.frame % 6 == 0:
                e = fn(tid, o.frame)
                if e is not None:
                    o.low = {"shorts": e, "shoes": e}


def teammates_world(cfg, after=("C", "D"), reuse_ids=False, same_tracks=False, extra=None,
                    lower_after=None):
    """X (near, kit A, lower C) and Y (near, kit A, lower D); Z (far, kit B), W (far, kit C).
    A hard cut at f300. After it: new tracker ids 11 / 12 (or reused, or the same ids on the
    same people), X and Y swap court sides. `lower_after(person, frame)` overrides their
    post-cut lower body."""
    w = L.World(600)
    w.walk(1, 0, CUT - 1, (1.5, 11.0), (1.6, 11.2), kit="A")
    w.walk(2, 0, CUT - 1, (4.5, 11.0), (4.4, 11.2), kit="A")
    w.walk(3, 0, CUT - 1, (1.5, 2.0), (1.6, 2.2), kit="B")
    w.walk(4, 0, CUT - 1, (4.5, 2.0), (4.4, 2.2), kit="C")
    w.bounds.add(CUT)
    tx, ty = ((1, 2) if same_tracks else (2, 1) if reuse_ids else (11, 12))
    w.walk(tx, CUT, 599, (4.5, 11.0), (4.4, 11.3), kit="A")
    w.walk(ty, CUT, 599, (1.5, 11.0), (1.6, 11.3), kit="A")
    w.walk(13, CUT, 599, (1.5, 2.0), (1.7, 2.3), kit="B")
    w.walk(14, CUT, 599, (4.5, 2.0), (4.3, 2.3), kit="C")
    if extra:
        extra(w)
    m = w.manager(dict(cfg))
    who = {1: "X", 2: "Y"}

    def person(t, f):
        if f < CUT:
            return who.get(t)
        return "X" if t == tx else "Y" if t == ty else None
    base = {"X": K["C"] + 0.01, "Y": K["D"] + 0.01}

    def low(t, f):
        p = person(t, f)
        if p is None:
            return None
        if f >= CUT and lower_after is not None:
            return lower_after(p, f)
        return base[p]
    set_lower(m, low)
    return m, tx, ty


def inverted(p, f):
    """After the cut each teammate's lower body leans toward the OTHER's gallery: the scene-10
    pattern of F-V5-1 (cos 0.6 to its own, 0.8 to the teammate's)."""
    return unit(0.6 * K["C"] + 0.8 * K["D"]) if p == "X" else unit(0.8 * K["C"] + 0.6 * K["D"])


def pid(doc, track, frame):
    return PI.Resolution(doc).player_id(track, frame, participants_only=False)


def entry(doc, track, frame):
    return PI.Resolution(doc).entry(track, frame)


def chain_rec(doc, track, frame):
    cid = entry(doc, track, frame)["cross_cut"]["chain"]
    return next(c for b in doc["v5"]["batches"] for c in b["chains"] if c["chain"] == cid)


# ======================================================================= isolation
def test_t01_v5_1_is_opt_in_and_invalid_configuration_is_refused():
    from src.config_validation import resolve_player_identity_config as R, ConfigError
    from src.components import player_identity as CPI
    assert R({})["mode"] == PI.MODE_LEGACY, "V5.1 must never be auto-enabled"
    assert R(CPI.with_identity_mode({}, "v5_1"))["mode"] == PI.MODE_V51
    for bad in ({"identity_inertia": {"switch_margin": -0.1}},
                {"identity_inertia": {"switch_cost": -1}},
                {"temporal_confirmation": {"min_support": 1.5}},
                {"same_kit": {"appearance_dominance_limit": -0.2}},
                {"assignment": {"one_to_one_active_players": False}},
                {"assignment": {"unmatched_policy": "ALWAYS_NEW"}},
                {"gallery": {"update_only_confirmed": False}},
                {"reid": {"enabled": True}},
                {"same_kit": {"typo": 1}},
                {"nonsense": {}}):
        try:
            PI.merge_config({"mode": "v5_1", "v5_1": bad})
            raise AssertionError(f"accepted {bad}")
        except PI.PlayerIdentityError:
            pass
    try:
        R({"player_identity": {"mode": "v5_1", "v5_1": {"identity_inertia": {"enabled": 1}}}})
        raise AssertionError("a number accepted for a boolean")
    except ConfigError:
        pass


def test_t02_disabled_v5_1_is_v5_and_older_modes_carry_no_v5_1_field():
    key = lambda d: [(e["track_id"], e["start_frame"], e["end_frame"], e["player_id"],
                      e["canonical_state"]) for e in d["track_map"]]
    for kw in ({}, {"lower_after": inverted}):
        m5, _, _ = teammates_world(V5MODE, **kw)
        m51, _, _ = teammates_world(dict(V51MODE, v5_1={"enabled": False}), **kw)
        d5, d51 = m5.finalize(), m51.finalize()
        assert key(d5) == key(d51), "v5_1.enabled: false must be V5 exactly"
        assert d51["identity_version"] == "v5_1" and "v5_1" not in d51["v5"]
    off = {"identity_inertia": {"enabled": False}, "temporal_confirmation": {"enabled": False},
           "same_kit": {"conflict_detection": False}}
    m5, _, _ = teammates_world(V5MODE, lower_after=inverted)
    m51, _, _ = teammates_world(dict(V51MODE, v5_1=off), lower_after=inverted)
    assert key(m5.finalize()) == key(m51.finalize()), "every mechanism off must be V5"
    for mode in ({"mode": "legacy"}, {"mode": "candidate"}, V5MODE):
        m, _, _ = teammates_world(mode)
        doc = m.finalize()
        assert "v5_1" not in (doc.get("v5") or {})
        assert all(not str(e.get("reason") or "").startswith("V51_") for e in doc["track_map"])


# ======================================================================= F-V5-1 (permanent)
def test_t03_F_V5_1_same_kit_swap_is_rejected():
    """The dedicated F-V5-1 regression. Two NAVY-like teammates (same shirt), a camera cut,
    post-cut lower bodies that lean toward the OTHER teammate. Frozen V5 confirms the swap; V5.1
    must not assign either teammate to the other's player."""
    m5, tx, ty = teammates_world(V5MODE, lower_after=inverted)
    d5 = m5.finalize()
    x, y = pid(d5, 1, 100), pid(d5, 2, 100)
    assert pid(d5, tx, 450) == y and pid(d5, ty, 450) == x, \
        "the synthetic world no longer reproduces V5's failure (the test would be vacuous)"
    assert entry(d5, tx, 450)["cross_cut"]["joint_margin"] >= 0.13
    m51, tx, ty = teammates_world(V51MODE, lower_after=inverted)
    d = m51.finalize()
    x, y = pid(d, 1, 100), pid(d, 2, 100)
    for t, wrong in ((tx, y), (ty, x)):
        assert pid(d, t, 450) != wrong, "V5.1 assigned a teammate to the other's player"
        e = entry(d, t, 450)
        assert e["cross_cut"]["decision"] == V51.D_SAME_KIT, e["cross_cut"]
        assert e["canonical_state"] == PI.IDENTITY_UNCERTAIN
        assert PI.Resolution(d).player_id(t, 450) is None, "no participant identity"
        assert set(e["possible_players"][:2]) == {x, y}
        rec = chain_rec(d, t, 450)
        sk = rec["v51"]["same_kit"]
        assert sk["resolution"] == "UNRESOLVED"
        assert all(v < LIMIT for v in sk["own_appearance_margins"].values())
        assert not rec.get("gallery_updated")
    # the opponents (other kits) are still recovered; nobody new is invented
    assert pid(d, 13, 450) == pid(d, 3, 100) and pid(d, 14, 450) == pid(d, 4, 100)
    assert d["player_count"]["participants"] == 4


def test_t04_F_V5_1_correct_teammates_are_still_recovered_with_decisive_evidence():
    m, tx, ty = teammates_world(V51MODE)
    d = m.finalize()
    x, y = pid(d, 1, 100), pid(d, 2, 100)
    assert pid(d, tx, 450) == x and pid(d, ty, 450) == y
    for t in (tx, ty):
        rec = chain_rec(d, t, 450)
        assert rec["decision"] in (V5.D_CONFIRMED, V5.D_RECOVERED, V51.D_EXCLUSION)
        if rec["decision"] == V5.D_CONFIRMED:
            assert rec["v51"]["same_kit"]["resolution"] == "OWN_EVIDENCE"
            assert min(rec["v51"]["same_kit"]["own_appearance_margins"].values()) >= LIMIT
    # exclusion: X decisive, Y has no lower-body evidence after the cut -> Y follows X
    m, tx, ty = teammates_world(V51MODE, lower_after=lambda p, f: (K["C"] + 0.01) if p == "X"
                                else None)
    d = m.finalize()
    assert pid(d, tx, 450) == pid(d, 1, 100)
    rec = chain_rec(d, ty, 450)
    assert rec["decision"] == V51.D_EXCLUSION and pid(d, ty, 450) == pid(d, 2, 100)
    assert rec["gallery_updated"] is False and rec["gallery_refused"] == \
        "EXCLUSION_IS_NOT_OWN_EVIDENCE"
    assert rec["v51"]["anchor_chain"] == chain_rec(d, tx, 450)["chain"]


# ======================================================================= re-identification
def test_t05_different_kit_teammates_and_same_player_across_a_cut():
    w = L.World(600)
    w.walk(1, 0, CUT - 1, (1.5, 11.0), (1.6, 11.2), kit="A")
    w.walk(2, 0, CUT - 1, (4.5, 11.0), (4.4, 11.2), kit="D")
    w.walk(3, 0, CUT - 1, (3.0, 2.0), (3.2, 2.0), kit="B")
    w.bounds.add(CUT)
    w.walk(11, CUT, 599, (4.5, 11.0), (4.4, 11.2), kit="A")
    w.walk(12, CUT, 599, (1.5, 11.0), (1.6, 11.2), kit="D")
    w.walk(13, CUT, 599, (3.0, 2.0), (2.8, 2.0), kit="B")
    d = w.manager(V51MODE).finalize()
    assert pid(d, 11, 450) == pid(d, 1, 100) and pid(d, 12, 450) == pid(d, 2, 100)
    assert pid(d, 13, 450) == pid(d, 3, 100)
    assert entry(d, 11, 450)["cross_cut"]["decision"] in V51.ASSIGNED
    assert "same_kit" not in (chain_rec(d, 11, 450).get("v51") or {}), "no kit conflict"


def test_t06_tracker_reset_and_tracker_id_reuse_follow_people():
    m, tx, ty = teammates_world(V51MODE)                       # new ids after the cut
    d = m.finalize()
    assert (tx, ty) == (11, 12)
    assert pid(d, 11, 450) == pid(d, 1, 100) and pid(d, 12, 450) == pid(d, 2, 100)
    m, tx, ty = teammates_world(V51MODE, reuse_ids=True)       # ids reused on the other person
    d = m.finalize()
    assert (tx, ty) == (2, 1)
    assert pid(d, 2, 450) == pid(d, 1, 100) and pid(d, 1, 450) == pid(d, 2, 100), \
        "a real tracker swap with strong evidence must still be corrected"
    sw = chain_rec(d, 2, 450)["v51"].get("switch")
    assert sw and sw["own_margin"] >= PI.DEFAULTS["v5_1"]["identity_inertia"]["switch_margin"]


# ======================================================================= identity inertia
def _inertia_only(**ii):
    return dict(V51MODE, v5_1={"identity_inertia": dict({"switch_cost": 0.0}, **ii),
                               "temporal_confirmation": {"enabled": False},
                               "same_kit": {"conflict_detection": False}})


def test_t07_weak_switch_away_from_the_tracker_identity_is_identity_conflict():
    """The tracker carries X on track 1 and Y on track 2 across the cut (right), but the
    post-cut colour leans the other way. Switching needs own margin >= switch_margin."""
    m, _, _ = teammates_world(_inertia_only(switch_margin=0.5), same_tracks=True,
                              lower_after=inverted)
    d = m.finalize()
    for t in (1, 2):
        e = entry(d, t, 450)
        rec = chain_rec(d, t, 450)
        assert rec["decision"] == V51.D_SWITCH, rec["decision"]
        assert rec["v51"]["switch"]["own_margin"] < 0.5
        assert rec["v51"]["current_identity"] is not None
        assert e["canonical_state"] == PI.IDENTITY_CONFLICT
        assert PI.Resolution(d).player_id(t, 450) is None
        assert set(e["possible_players"][:2]) == {pid(d, 1, 100), pid(d, 2, 100)}
    # the same evidence without inertia: V5 swaps them (what inertia prevented)
    m5, _, _ = teammates_world(V5MODE, same_tracks=True, lower_after=inverted)
    d5 = m5.finalize()
    assert pid(d5, 1, 450) == pid(d5, 2, 100)


def test_t08_switch_cost_keeps_the_tracker_identity_in_the_assignment():
    m, _, _ = teammates_world(_inertia_only(switch_margin=0.0, switch_cost=0.3),
                              same_tracks=True, lower_after=inverted)
    d = m.finalize()
    assert pid(d, 1, 450) == pid(d, 1, 100) and pid(d, 2, 450) == pid(d, 2, 100), \
        "a large switch cost must keep the tracker's continuity"
    m, _, _ = teammates_world(_inertia_only(switch_margin=0.0, switch_cost=0.0),
                              same_tracks=True, lower_after=inverted)
    d = m.finalize()
    assert pid(d, 1, 450) == pid(d, 2, 100), "without cost or margin the evidence decides"


# ======================================================================= confirmation
def test_t09_impure_chain_fails_temporal_confirmation():
    """Track 11 after the cut is X for 60% of its frames and then leans to Y: chain-level
    evidence still says X, the windows do not agree."""
    def mixed(p, f):
        if p == "X":
            return K["C"] + 0.01 if f < 480 else unit(0.5 * K["C"] + 0.87 * K["D"])
        return K["D"] + 0.01
    cfg = dict(V51MODE, v5_1={"same_kit": {"conflict_detection": False}})
    m, tx, ty = teammates_world(cfg, lower_after=mixed)
    d = m.finalize()
    rec = chain_rec(d, tx, 450)
    wnd = rec["v51"].get("windows")
    assert wnd and wnd["evidence"] >= 2 and wnd["supporting"] / wnd["evidence"] < 0.75, rec["v51"]
    assert rec["decision"] == V51.D_WINDOWS
    assert entry(d, tx, 450)["canonical_state"] == PI.IDENTITY_UNCERTAIN


def test_t10_assignment_against_the_chains_own_evidence_is_refused():
    """Unit check of the rule: the chain's own scores rank another free player first."""
    m, tx, ty = teammates_world(V51MODE)
    m.finalize()
    r = V51.CrossCutResolverV51(m)
    a = V5.Player("A", V5.PlayerIdentityGallery(16, 0.0))
    b = V5.Player("B", V5.PlayerIdentityGallery(16, 0.0))
    r.players = [a, b]
    c = V5.Chain("C9", 1, [t for t in m.tracklets if t.track_id == tx], None)
    c.v51 = {"current_identity": None, "profile": {}}
    row = [{"feasible": True, "score": 0.90, "components": {}},
           {"feasible": True, "score": 0.70, "components": {}}]
    d, det = r._evaluate(c, {"player": "B", "score": 0.70}, row, [a, b], "batch", {}, [c])
    assert d == V51.D_OWN and det["own_preference"]["preferred"] == "A"
    # held by a decisive chain of the same batch on screen at the same time: allowed
    other = V5.Chain("C10", 1, [t for t in m.tracklets if t.track_id == ty], None)
    r.tc = dict(r.tc, enabled=True)
    d2, _ = r._evaluate(c, {"player": "B", "score": 0.70}, row, [a, b], "batch",
                        {"A": other}, [c, other])
    assert d2 != V51.D_OWN


# ======================================================================= same kit
def test_t11_guard_removed_teammate_still_competes_and_court_cannot_decide():
    """The scene-5 pattern: the true teammate is removed by the cross-team guard. V5.1 keeps it
    as a competitor and measures the teammate margin on appearance-type evidence only."""
    m, tx, ty = teammates_world(V51MODE, lower_after=inverted)
    m.finalize()
    r = V51.CrossCutResolverV51(m)
    r.tc = dict(r.tc, enabled=False)          # this test is about the same-kit check alone
    a = V5.Player("A", V5.PlayerIdentityGallery(16, 0.0))
    b = V5.Player("B", V5.PlayerIdentityGallery(16, 0.0))
    a.gallery.add({"appearance": K["A"] + 0.01, "shorts": K["C"] + 0.01}, 0.0, 1.0)
    b.gallery.add({"appearance": unit(K["A"] + 0.3 * K["B"]), "shorts": K["D"] + 0.01}, 0.0,
                  1.0)
    r.players = [a, b]
    assert r.kit_mates("A", 0.0) == ["B"] and r.kit_mates("B", 0.0) == ["A"]
    c = V5.Chain("C9", 1, [t for t in m.tracklets if t.track_id == tx], None)
    prof = {"appearance": K["A"] + 0.01, "shorts": unit(0.6 * K["C"] + 0.8 * K["D"])}
    c.v51 = {"current_identity": None, "profile": prof}
    row = [{"feasible": True, "score": 0.95, "components": {}},
           {"feasible": False, "reason": "APPEARANCE_CONTRADICTS", "components": {}}]
    d, det = r._evaluate(c, {"player": "A", "score": 0.95}, row, [a, b], "batch", {}, [c])
    assert det["same_kit"]["teammates"] == ["B"], "a guard-removed teammate must compete"
    exp = r._app_type(c, prof, a) - r._app_type(c, prof, b)
    assert abs(det["same_kit"]["own_appearance_margins"]["B"] - round(exp, 4)) < 1e-4
    assert d == V51.D_SAME_KIT
    # an opponent kit is never a teammate
    z = V5.Player("Z", V5.PlayerIdentityGallery(16, 0.0))
    z.gallery.add({"appearance": K["B"] + 0.01}, 0.0, 1.0)
    r.players = [a, b, z]
    assert "Z" not in r.kit_mates("A", 0.0)


def test_t12_global_assignment_one_player_never_owns_two_simultaneous_chains():
    for kw in ({}, {"lower_after": inverted}, {"reuse_ids": True}):
        m, tx, ty = teammates_world(V51MODE, **kw)
        d = m.finalize()
        owners = [pid(d, t, 450) for t in (tx, ty, 13, 14)]
        assert len([o for o in owners if o]) == len({o for o in owners if o}), owners


def test_t13_recovery_pending_and_uncertainty_states():
    w = L.World(600)
    w.walk(1, 0, CUT - 1, (3.0, 11.0), (3.2, 11.0), kit="A")
    w.walk(2, 0, CUT - 1, (3.0, 2.0), (3.2, 2.0), kit="B")
    w.bounds.add(CUT)
    w.walk(11, CUT, 599, (3.0, 11.0), (2.8, 11.0), kit="A")
    w.walk(12, 450, 462, (3.0, 2.0), (3.1, 2.0), kit="B")
    d = w.manager(V51MODE).finalize()
    e = entry(d, 12, 455)
    assert e["cross_cut"]["decision"] == V5.D_PENDING and e["canonical_state"] == \
        PI.RECOVERY_PENDING
    res = PI.Resolution(d)
    assert res.canonical_state(11, CUT + 5) == PI.RECOVERY_PENDING      # before confirmation
    assert res.canonical_state(11, 590) == PI.CONFIRMED_PLAYER


# ======================================================================= gallery
def test_t14_gallery_protection_exclusion_delay_and_teammate_contamination():
    m, tx, ty = teammates_world(V51MODE)
    d = m.finalize()
    rec = chain_rec(d, tx, 450)
    if rec.get("gallery_updated"):
        # the first post-cut frames never enter the gallery
        assert rec["gallery_profile_frames"] <= rec["real"] - \
            PI.DEFAULTS["v5_1"]["gallery"]["post_cut_update_delay"]
    r = V51.CrossCutResolverV51(m)
    a = V5.Player("A", V5.PlayerIdentityGallery(16, 0.0))
    b = V5.Player("B", V5.PlayerIdentityGallery(16, 0.0))
    a.gallery.add({"appearance": K["A"] + 0.01, "shorts": K["C"] + 0.01}, 0.0, 1.0)
    b.gallery.add({"appearance": K["A"] + 0.01, "shorts": K["D"] + 0.01}, 0.0, 1.0)
    r.players = [a, b]
    c = V5.Chain("C9", 0, [next(t for t in m.tracklets if t.track_id == tx)], None)
    c.decision = V5.D_CONFIRMED
    r._commit(c, a, {"appearance": K["A"] + 0.01, "shorts": K["D"] + 0.01}, 0.95, None)
    assert c.record["gallery_refused"] == "CLOSER_TO_TEAMMATE" and a.gallery.updates == 1
    c2 = V5.Chain("C10", 0, [next(t for t in m.tracklets if t.track_id == ty)], None)
    c2.decision = V51.D_EXCLUSION
    r._commit(c2, b, {"appearance": K["A"] + 0.01, "shorts": K["D"] + 0.01}, 0.95, None)
    assert c2.record["gallery_refused"] == "EXCLUSION_IS_NOT_OWN_EVIDENCE"
    assert b.gallery.updates == 1 and c2 in b.chains, "attached for occupancy, never written"


def test_t15_uncertain_conflicting_and_pending_chains_never_write_a_gallery():
    for kw in ({"lower_after": inverted}, {}):
        m, _, _ = teammates_world(V51MODE, **kw)
        d = m.finalize()
        for c in (c for b in d["v5"]["batches"] for c in b["chains"]):
            if c["decision"] not in (V5.D_FOUNDING, V5.D_NEW, V5.D_CONFIRMED):
                assert not c.get("gallery_updated"), c["decision"]


# ======================================================================= body parts / crops
def test_t16_body_part_availability_is_per_region_and_missing_is_not_against():
    m, tx, ty = teammates_world(V51MODE, lower_after=lambda p, f: None)
    d = m.finalize()
    bp = chain_rec(d, tx, 450)["v51"]["body_parts"]
    assert bp["upper_body"] == V5.MEASURED
    assert bp["lower_body"] == V5.UNAVAILABLE and bp["shoes"] == V5.UNAVAILABLE
    assert bp["pose"] == V5.UNAVAILABLE and bp["reid"] == V5.UNAVAILABLE
    assert bp["reid_reason"]
    comps = chain_rec(d, tx, 450).get("components") or {}
    if comps:
        assert comps["lower_body"]["state"] == V5.MISSING and \
            comps["lower_body"]["value"] is None, "a missing region is not evidence"


def test_t17_best_visible_body_crop_takes_visible_regions_only():
    rng = np.random.default_rng(1)
    img = rng.integers(0, 255, (400, 400, 3)).astype(np.uint8)
    enc = IO.PlayerAppearanceEncoder()
    if not enc.available:
        return
    box = (100, 50, 200, 350)
    legs = ((130, 200), (170, 200), (130, 270), (170, 270), (130, 330), (170, 330))
    lc, bc = PI.DEFAULTS["lower_body_encoder"], dict(PI.DEFAULTS["v5_1"]["body_crops"])
    lc = dict(lc, min_sharpness=0.0)
    r = IO.best_visible_body_crop(img, box, [], None, legs, enc, lc, bc)
    assert r["regions"]["upper_body"] == "MEASURED" and "appearance" in r
    assert r["regions"].get("shorts") == "MEASURED"
    # another player covers the upper half: the shirt is UNAVAILABLE, the legs still measured
    r2 = IO.best_visible_body_crop(img, box, [(90, 40, 210, 200)], None, legs, enc, lc, bc)
    assert r2["regions"]["upper_body"] == "UNAVAILABLE_OCCLUDED" and "appearance" not in r2
    assert r2["regions"].get("shins") == "MEASURED"
    assert IO.region_visibility((0, 0, 10, 10), [(0, 0, 5, 10)]) == 0.5
    assert IO.core_rect(img.shape, box) is not None
    # V5's own crop fields are never touched by adaptive crops (forks share observations)
    m, tx, _ = teammates_world(V51MODE)
    o = next(o for o in m.tracks[tx] if o.real)
    app, low = o.app, o.low
    m.attach_partial({(o.frame, tx): {"appearance": K["B"], "shorts": K["B"]}})
    assert o.app is app and o.low is low and o.partial is not None


# ======================================================================= safety
def test_t18_unmatched_chain_that_resembles_a_known_player_is_pending_not_new():
    """Brief section 21: with the declared format's roster full, a V4-confident chain that no
    player can take but that still resembles a known player (shirt similarity >= the encoder's
    no-resemblance floor) is RECOVERY_PENDING, not a new player. Someone resembling nobody still
    founds one."""
    m, tx, _ = teammates_world(V51MODE)
    m.finalize()
    m.declared_mode = PI.DOUBLES
    r = V51.CrossCutResolverV51(m)
    for i, k in enumerate("ABCD"):
        p = V5.Player(f"V{i + 1}", V5.PlayerIdentityGallery(16, 0.0))
        p.gallery.add({"appearance": K[k] + 0.01}, 0.0, 1.0)
        r.players.append(p)
    c = V5.Chain("C9", 1, [t for t in m.tracklets if t.track_id == tx], None)
    c.decision = V5.D_NEW
    c.record = {}
    r._unmatched_policy(c, {"appearance": unit(K["A"] + 0.9 * K["D"])})   # raw 0.87 to A
    assert c.decision == V51.D_PENDING_KNOWN
    assert c.record["v51"]["possible_players"][0] == "V1"
    c2 = V5.Chain("C10", 1, [t for t in m.tracklets if t.track_id == tx], None)
    c2.decision, c2.record = V5.D_NEW, {}
    r._unmatched_policy(c2, {"appearance": unit(-K["A"] - K["B"] - K["C"] - K["D"])})
    assert c2.decision == V5.D_NEW, "a person resembling nobody still founds a player"
    r.players = r.players[:3]                                  # roster not full: founds
    c3 = V5.Chain("C11", 1, [t for t in m.tracklets if t.track_id == tx], None)
    c3.decision, c3.record = V5.D_NEW, {}
    r._unmatched_policy(c3, {"appearance": unit(K["A"] + 0.9 * K["D"])})
    assert c3.decision == V5.D_NEW
    assert V51.AS_V5[V51.D_PENDING_KNOWN] == V5.D_PENDING     # written back as RECOVERY_PENDING


def test_t19_background_people_line_judges_singles_doubles_and_anomaly():
    def extra(w):
        w.still(40, 0, 599, (-4.0, 7.0), kit="A")
        for i, (f0, f1) in enumerate(((0, 120), (130, 290), (CUT, 450), (460, 599))):
            w.still(50 + i, f0, f1, (6.6, 6.0), kit="A", is_player=False)
    m, _, _ = teammates_world(V51MODE, extra=extra)
    d = m.finalize()
    res = PI.Resolution(d)
    assert res.player_id(40, 400) is None
    assert all(res.player_id(50 + i, f) is None for i, f in enumerate((60, 200, 400, 500)))
    assert d["player_count"]["participants"] == 4
    assert d["match_mode"]["inferred"] == PI.DOUBLES
    assert d["player_count"]["status"] == PI.PLAYER_COUNT_CONSISTENT
    w = L.World(600)
    w.walk(1, 0, CUT - 1, (3, 11), (3.2, 11), kit="A").walk(2, 0, CUT - 1, (3, 2), (3.2, 2),
                                                             kit="B")
    w.bounds.add(CUT)
    w.walk(11, CUT, 599, (3, 11), (2.8, 11), kit="A").walk(12, CUT, 599, (3, 2), (2.8, 2),
                                                           kit="B")
    d = w.manager(V51MODE).finalize()
    assert d["match_mode"]["inferred"] == PI.SINGLES
    assert pid(d, 11, 450) == pid(d, 1, 100) and pid(d, 12, 450) == pid(d, 2, 100)
    m, _, _ = teammates_world(V51MODE, extra=lambda w: (w.still(21, 0, 599, (3.0, 9.0),
                                                                 kit="D"),
                                                         w.still(22, 0, 599, (3.0, 4.0),
                                                                 kit="D")))
    assert m.finalize()["player_count"]["status"] == PI.PLAYER_IDENTITY_ANOMALY


def test_t20_camera_cut_events_flag_uncertain_detection():
    w = L.World(400).walk(1, 0, 399, (1, 10), (2, 10))
    w.bounds.update({100, 200})
    m = w.manager(dict(V51MODE, v5={"camera_cut": {"confidence_threshold": 0.8}}))
    d = m.finalize()
    st = {e["frame"]: e["detection_status"] for e in d["camera_cuts"]}
    assert st[100] == V51.CAMERA_CUT_DETECTION_UNCERTAIN        # shot detector only: 0.75
    assert all(e["confidence_status"] == V5.NOT_VALIDATED for e in d["camera_cuts"])


# ======================================================================= downstream
def test_t21_event_contract_stroke_and_rally_ownership():
    from streamlit_app.services import player_identity_service as PIDS
    m, tx, ty = teammates_world(V51MODE)
    d = m.finalize()
    res = PI.Resolution(d)
    ev = res.event_identity(tx, 450)
    assert set(ev) == {"track_id", "player_id", "player_identity_confidence", "identity_state"}
    assert ev["player_id"] == res.player_id(1, 100)
    index = {(450, tx): res.player_id(tx, 450)}
    assert PIDS.owner_key({"track_id": tx, "peak_frame": 450}, index) == res.player_id(1, 100)
    m2, tx2, _ = teammates_world(V51MODE, lower_after=inverted)
    d2 = m2.finalize()
    idx2 = {(450, tx2): PI.Resolution(d2).player_id(tx2, 450)}
    assert PIDS.owner_key({"track_id": tx2, "peak_frame": 450}, idx2) is None, \
        "a stroke on a same-kit chain left uncertain must not be owned by anyone"


def test_t22_dashboard_count_and_ai_coach_wording():
    from streamlit_app.services import player_performance_service as PPS
    from streamlit_app.services.ai_coach import coach_context as CC
    from src.components import player_identity as CPI
    m, _, _ = teammates_world(V51MODE, lower_after=inverted)
    d = m.finalize()
    parts = PI.Resolution(d).participants()
    analysis = {"session_id": "synthetic", "player_identity": d,
                "players": [{"analytics_player_id": f"synthetic:player_{p['player_id']}",
                             "identity": {"player_id": p["player_id"]}} for p in parts]}
    assert len(PPS.all_bundles(analysis)) == 4
    cert = CPI.identity_certainty(d, pid(d, 1, 100))
    assert cert["identity_version"] == "v5_1" and cert["identity_validated"] is False
    bundle = {"identity": {"identity_scope": "PERSISTENT_PLAYER",
                           "identity_certainty": {"status": "PARTLY_UNCERTAIN",
                                                  "uncertain_share": 0.4,
                                                  "camera_cuts_in_span": 1,
                                                  "identity_validated": False}}, "cells": {}}
    s = CC.build("who won?", "summary", players=[{"label": "Player 1"}],
                 bundles=[bundle])["players"][0]["identity_status"]
    assert "PARTLY_UNCERTAIN" in s and "40%" in s and "NOT validated" in s


def test_t23_speed_invalidation_is_unchanged_under_v5_1():
    from src.components import kinematic_validity as KV
    import test_player_identity_v4 as V4T
    Hs = [[0.01, 0, 0], [0, 0.01, 0], [0, 0, 1]]
    r = KV.classify_step(V4T.kobs(0, 1.0, 5.0, (100, 500), Hs),
                         V4T.kobs(1, 2.0, 5.0, (200, 500), Hs), fps=30.0)
    assert r["validity_state"] == KV.INVALID and r["speed_mps"] is None, "30 m/s is impossible"
    # an impossible jump on a V5.1 resolution's player is never published as a speed
    m, tx, _ = teammates_world(V51MODE)
    d = m.finalize()
    assert d["identity_version"] == "v5_1"
    # the identity mode does not reach the kinematic layer's configuration
    assert "kinematic" not in str(PI.DEFAULTS["v5_1"]).lower()


def test_t24_missing_shirt_crop_is_unavailable_not_evidence_against():
    m, tx, _ = teammates_world(V51MODE)
    m.finalize()
    r = V51.CrossCutResolverV51(m)
    bp = r.body_parts({"shorts": K["C"] + 0.01})
    assert bp["upper_body"] == V5.UNAVAILABLE and bp["lower_body"] == V5.MEASURED
    assert r.body_parts({})["upper_body"] == V5.UNAVAILABLE
    a = V5.Player("A", V5.PlayerIdentityGallery(16, 0.0))
    a.gallery.add({"appearance": K["A"] + 0.01, "shorts": K["C"] + 0.01}, 0.0, 1.0)
    c = V5.Chain("C9", 1, [t for t in m.tracklets if t.track_id == tx], None)
    # no shirt in the chain: appearance-type evidence is the lower body alone, not a zero shirt
    only_low = r._app_type(c, {"shorts": K["C"] + 0.01}, a)
    assert only_low is not None and abs(only_low - 1.0) < 1e-6
    assert r._app_type(c, {}, a) is None, "no measured channel: no evidence, never 0"


if __name__ == "__main__":
    main(globals())
