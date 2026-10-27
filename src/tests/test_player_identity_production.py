"""
The production candidate (mode: v6_production) and the track-purity component.

WHAT THIS SUITE IS FOR
    V6 failed F-V6-1: a cross-cut chain containing two men was given one jersey name and
    confirmed to the wrong player, and a same-kit exclusion then handed the teammate's
    identity away by elimination. The production candidate answers that with track purity as
    a first-class component, and these tests pin the three privileges it gates, the asymmetry
    between them, the OCR cost rules, the identity contract, and - most importantly - that
    none of it can be bypassed by an unmeasurable case.

    A unit whose purity cannot be MEASURED is not pure. Several tests below exist only to
    make sure that stays true, because "never shown to be impure" is exactly what F-V6-1's
    chain was.

NOTHING HERE MODIFIES AN EXISTING TEST. The V5.1 and V6 suites are re-run under the new mode
(p30) rather than relaxed.
"""
from __future__ import annotations

import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (ROOT, os.path.dirname(os.path.abspath(__file__))):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.identity import player_identity as PI                     # noqa: E402
from src.identity import player_identity_v5 as V5                  # noqa: E402
from src.identity import player_identity_v5_1 as V51               # noqa: E402
from src.identity import player_identity_v6 as V6                  # noqa: E402
from src.identity import player_identity_v6_evidence as EV         # noqa: E402
from src.identity import player_identity_production as VP          # noqa: E402
from src.identity import track_purity as TP                        # noqa: E402
from src.identity import player_identity_overlay as OV             # noqa: E402
from _runner import main                                           # noqa: E402
import test_player_identity_v5_1 as T51                            # noqa: E402
import test_player_identity_v6 as T6                               # noqa: E402

CUT = T51.CUT
K = T51.L.KIT
PMODE = {"mode": "v6_production"}


# ======================================================================= helpers
class _Obs:
    """The fields the purity analyzer reads. Built directly so a purity test needs no clip."""

    def __init__(self, frame, app=None, low=None, pose=None, h=200.0, facing=None):
        self.frame = int(frame)
        self.real = True
        self.app = app
        self.low = low
        self.pose_vec = pose
        self.h = float(h)
        self.facing = facing
        self.foot_img = (100.0, 500.0)
        self.court = None


def seq(n, emb, start=0, step=3, h=200.0, noise=0.0):
    """`n` observations carrying `emb` on every channel, optionally jittered."""
    out = []
    for i in range(n):
        e = np.asarray(emb, float)
        if noise:
            e = e + noise * np.sin(np.arange(len(e)) + i)
        e = e / max(1e-9, float(np.linalg.norm(e)))
        out.append(_Obs(start + i * step, app=e,
                        low={"shorts": e, "shins": e, "shoes": e}, h=h))
    return out


A = np.array([1.0, 0.0, 0.0, 0.0])
B = np.array([0.0, 1.0, 0.0, 0.0])


def analyzer(**over):
    return TP.TrackPurityAnalyzer(dict({"window_frames": 45, "stride": 1,
                                        "min_samples_per_side": 2}, **over))


def prod_world(cfg_over=None, **kw):
    """The V5.1 teammate world under mode v6_production."""
    cfg = dict(PMODE)
    if cfg_over:
        cfg.update(cfg_over)
    m, tx, ty = T51.teammates_world(cfg, **kw)
    return m, tx, ty


def fork(m, over):
    return m.fork(dict(m.cfg, **over))


def entry(doc, track, frame):
    return PI.Resolution(doc).entry(track, frame)


def key(doc):
    return [(e["track_id"], e["segment_id"], e["start_frame"], e["end_frame"],
             e["player_id"], e["canonical_state"]) for e in doc["track_map"]]


# ======================================================================= contract
def test_p01_the_four_ids_stay_separate():
    """track_id is never used as player_id, and a segment is its own id."""
    m, _tx, _ty = prod_world()
    doc = m.finalize()
    for e in doc["track_map"]:
        assert e["segment_id"] == f"T{e['track_id']}.{e['segment_id'].split('.')[1]}"
        if e["player_id"] is not None:
            assert not str(e["player_id"]).startswith("T"), e
            assert str(e["player_id"]) != str(e["track_id"]), e
    pids = {e["player_id"] for e in doc["track_map"] if e["player_id"]}
    assert pids and all(p.startswith("P") for p in pids), pids


def test_p02_event_identity_keeps_exactly_four_keys():
    """The frozen contract several earlier phases assert. Widening it is refused here too."""
    m, _tx, _ty = prod_world()
    doc = m.finalize()
    res = PI.Resolution(doc)
    e = next(x for x in doc["track_map"] if x["player_id"])
    got = res.event_identity(e["track_id"], e["start_frame"])
    assert set(got) == {"track_id", "player_id", "player_identity_confidence",
                        "identity_state"}, got


def test_p03_event_contract_publishes_the_segment_id():
    m, _tx, _ty = prod_world()
    doc = m.finalize()
    res = PI.Resolution(doc)
    e = next(x for x in doc["track_map"] if x["player_id"])
    got = res.event_contract(e["track_id"], e["start_frame"])
    for f in ("track_id", "track_segment_id", "player_id", "player_identity_confidence",
              "identity_state"):
        assert f in got, (f, got)
    assert got["track_segment_id"] == e["segment_id"]
    assert got["purity_state"] in TP.PURITY_STATES, got


def test_p04_a_segment_id_distinguishes_two_segments_of_one_track():
    """The whole point of the field: one tracker id, two units, told apart downstream."""
    m, _tx, _ty = prod_world(same_tracks=True)
    doc = m.finalize()
    res = PI.Resolution(doc)
    by_track = {}
    for e in doc["track_map"]:
        by_track.setdefault(e["track_id"], []).append(e)
    split = next((v for v in by_track.values() if len(v) > 1), None)
    assert split, "the world should split a track at the cut"
    a, b = split[0], split[1]
    assert a["segment_id"] != b["segment_id"]
    assert res.event_contract(a["track_id"], a["start_frame"])["track_segment_id"] != \
        res.event_contract(b["track_id"], b["start_frame"])["track_segment_id"]


def test_p05_segments_of_one_track_stay_ordered_and_disjoint():
    """`Resolution.entry` bisects on this; a purity pass that broke it would silently
    return the wrong row."""
    m, _tx, _ty = prod_world(same_tracks=True)
    doc = m.finalize()
    by_track = {}
    for e in doc["track_map"]:
        by_track.setdefault(e["track_id"], []).append(e)
    for tid, rows in by_track.items():
        rows.sort(key=lambda r: r["start_frame"])
        for a, b in zip(rows, rows[1:]):
            assert a["end_frame"] < b["start_frame"], (tid, a, b)


# ======================================================================= purity component
def test_p06_a_pure_sequence_is_pure():
    rep = analyzer().analyze("T1.0", seq(40, A))
    assert rep["purity_state"] == TP.TRACK_PURE, rep
    assert rep["trusted"] is True
    assert rep["purity_score"] > 0.9, rep


def test_p07_a_sequence_of_two_people_is_not_pure():
    rep = analyzer().analyze("T1.0", seq(30, A) + seq(30, B, start=90))
    assert rep["purity_state"] in (TP.TRACK_SUSPECT, TP.TRACK_IMPURE), rep
    assert rep["trusted"] is False
    assert rep["evidence"]["suspect_runs"] or rep["evidence"]["impure_runs"], rep


def test_p08_unmeasurable_purity_is_uncertain_and_never_pure():
    """F-V6-1's first swap had no appearance evidence at all. That must not read as pure."""
    blank = [_Obs(i * 3) for i in range(40)]
    rep = analyzer().analyze("T1.0", blank)
    assert rep["purity_state"] == TP.TRACK_UNCERTAIN, rep
    assert rep["purity_score"] is None, "an unmeasured score is None, not 1.0"
    assert rep["trusted"] is False


def test_p09_one_channel_never_decides():
    """min_votes: a single disagreeing channel is not a change point."""
    obs = seq(30, A) + seq(30, A, start=90)
    for o in obs[30:]:                      # only the shirt flips
        o.app = B / np.linalg.norm(B)
    rep = analyzer(min_votes=2).analyze("T1.0", obs)
    assert rep["purity_state"] == TP.TRACK_PURE, rep
    rep1 = analyzer(min_votes=1).analyze("T1.0", obs)
    assert rep1["purity_state"] in (TP.TRACK_SUSPECT, TP.TRACK_IMPURE), rep1


def test_p10_a_missing_channel_does_not_vote():
    """Missing evidence is never evidence of a change (brief sections 14, 17)."""
    obs = seq(40, A)
    for o in obs:
        o.low = {"shorts": o.app}           # shins / shoes absent everywhere
    rep = analyzer().analyze("T1.0", obs)
    ch = rep["evidence"]["worst_boundaries"][0]["channels"]
    assert ch["shins"]["state"] == TP.PI_MISSING and ch["shins"]["value"] is None, ch
    assert rep["purity_state"] == TP.TRACK_PURE, rep


def test_p11_one_noisy_boundary_never_condemns_a_track():
    """Temporal persistence (brief section 7)."""
    obs = seq(40, A)
    obs[20].app = B / np.linalg.norm(B)     # a single bad crop
    obs[20].low = {"shorts": obs[20].app, "shins": obs[20].app, "shoes": obs[20].app}
    rep = analyzer(persistence=3).analyze("T1.0", obs)
    assert rep["purity_state"] == TP.TRACK_PURE, rep


def test_p12_splitting_is_off_by_default_and_cuts_when_asked():
    obs = seq(30, A) + seq(30, B, start=90)
    assert len(analyzer().segment(obs)) == 1, "split is false by default"
    pieces = analyzer(split=True, suspect_similarity=0.95,
                      impure_similarity=0.9).segment(obs)
    assert len(pieces) == 2, [len(p) for p, _ in pieces]
    assert pieces[1][1] == "PURITY_CHANGE_POINT"


def test_p13_a_split_never_leaves_a_stub():
    obs = seq(30, A) + seq(3, B, start=90)
    pieces = analyzer(split=True, suspect_similarity=0.95, impure_similarity=0.9,
                      min_segment_observations=6).segment(obs)
    assert len(pieces) == 1, "a cut that leaves a stub is fragmentation, not a split"


def test_p14_the_privilege_matrix_is_asymmetric_on_purpose():
    """Granting a propagating privilege needs purity established; removing a guarded
    incremental one needs adverse evidence."""
    assert TP.may_write_gallery(TP.TRACK_UNCERTAIN) is True
    assert TP.may_name_player(TP.TRACK_UNCERTAIN) is False
    assert TP.may_anchor_exclusion(TP.TRACK_UNCERTAIN) is False
    for st in (TP.TRACK_SUSPECT, TP.TRACK_IMPURE):
        assert not any((TP.may_write_gallery(st), TP.may_name_player(st),
                        TP.may_anchor_exclusion(st))), st
    for st in (TP.TRACK_PURE, TP.TRACK_SEGMENTED):
        assert all((TP.may_write_gallery(st), TP.may_name_player(st),
                    TP.may_anchor_exclusion(st))), st


def test_p15_a_broken_purity_analyzer_is_uncertain_not_pure():
    rep = TP.unavailable("provider exploded")
    assert rep["purity_state"] == TP.TRACK_UNCERTAIN and rep["trusted"] is False
    assert TP.may_name_player(rep["purity_state"]) is False


def test_p16_a_misconfigured_purity_section_raises():
    for bad in ({"impure_similarity": 0.95}, {"min_votes": 99}, {"window_frames": 1},
                {"persistence": 0}, {"min_measured_channels": 0}):
        try:
            TP.validate(bad)
        except PI.PlayerIdentityError:
            continue
        raise AssertionError(f"{bad} must not be accepted")


# ======================================================================= mode wiring
def test_p17_the_mode_exists_and_is_not_production():
    assert PI.MODE_V6P == "v6_production" and PI.MODE_V6P in PI.MODES
    assert PI.MODE_V6P != PI.MODE_PRODUCTION, "a candidate is not a validated system"
    m = PI.PlayerIdentityManager(dict(PMODE))
    assert m.version == "v6_production" and m._v4_logic and m._cross_cut


def test_p18_production_stays_legacy_in_the_shipped_configuration():
    import yaml
    raw = yaml.safe_load(open(os.path.join(ROOT, "config", "player_identity.yaml"),
                              encoding="utf-8"))["player_identity"]
    assert raw["mode"] == "legacy", raw["mode"]
    p = raw["v6_production"]
    assert p["purity"]["split"] is False, "splitting must not ship on"
    # The two gates that contain F-V6-1 must ship ON. The gallery gate is shipped OFF
    # because the attribution run measured it as the sole source of every regression - that
    # is a deliberate, evidenced default and not an oversight.
    assert p["privileges"]["purity_gates_naming"] is True, p["privileges"]
    assert p["privileges"]["purity_gates_exclusion"] is True, p["privileges"]
    assert p["privileges"]["purity_gates_gallery"] is False, (
        "shipped off on measured evidence; see production_attribution.json")


def test_p19_purity_disabled_is_v6_exactly():
    m, _tx, _ty = prod_world()
    off = fork(m, {"v6_production": dict(m.cfg["v6_production"], enabled=False)})
    v6 = fork(m, {"mode": "v6"})
    assert key(off.finalize()) == key(v6.finalize())


def test_p20_v6_disabled_under_the_production_mode_is_v5_1_exactly():
    m, _tx, _ty = prod_world()
    off = fork(m, {"v6": dict(m.cfg["v6"], enabled=False)})
    v51 = fork(m, {"mode": "v5_1"})
    assert key(off.finalize()) == key(v51.finalize())


def test_p21_only_the_production_mode_publishes_purity():
    m, _tx, _ty = prod_world()
    assert all(e.get("purity") for e in m.finalize()["track_map"])
    for mode in ("v6", "v5_1", "v5", "candidate", "legacy"):
        doc = fork(m, {"mode": mode}).finalize()
        assert all("purity" not in e for e in doc["track_map"]), mode


# ======================================================================= gating
def test_p22_an_impure_chain_may_not_name_a_player():
    """F-V6-1's cause, in miniature. The gate is selective: a chain whose purity is not
    established is refused, and a pure one in the same run is still read - a blanket refusal
    would be safe but useless."""
    doc, _m, _tx, _ty, _fake = _jersey_world(impure=True)
    pur = doc["v5"]["purity"]
    assert pur["withheld"]["jersey_chains"] >= 1, pur
    assert pur["withheld"]["naming_chains"] >= 1, pur
    # every chain the analyzer could not vouch for carries the refusal, not a name
    bad = {s for s in pur["chain_states"] if s in TP.NOT_ESTABLISHED}
    assert bad, pur["chain_states"]
    names = doc["v5"]["v6"].get("player_names") or {}
    for v in names.values():
        assert v.get("state") != EV.MEASURED or v.get("name"), v


def test_p23_a_pure_chain_still_names_a_player():
    """The gate must not be a blanket refusal."""
    doc, _m, _tx, _ty, fake = _jersey_world(impure=False)
    assert fake.stats["calls"] > 0, "a pure chain must still be readable"
    pur = doc["v5"].get("purity") or {}
    assert pur["withheld"]["jersey_chains"] == 0, pur


def test_p24_adverse_purity_withholds_a_gallery_write():
    """Driven directly, because a chain the resolver never commits never reaches the gate -
    and a test that passed only because the write was never attempted would prove nothing."""
    m, _tx, _ty = prod_world()
    # the gate ships OFF (measured harmful), so the MECHANISM is driven with it switched on:
    # a switch that is off must still work when turned on
    base = m.cfg["v6_production"]
    f = fork(m, {"v6_production": dict(
        base, privileges=dict(base["privileges"], purity_gates_gallery=True))})
    f.build_tracklets()
    f.stitch()
    r = VP.CrossCutResolverProduction(f)
    assert r.priv["purity_gates_gallery"] is True
    chains = r.chains()
    assert chains, "the world should produce chains"
    c = chains[0]
    r._chain_purity[c.id] = dict(TP.unavailable("scripted"),
                                 purity_state=TP.TRACK_IMPURE, trusted=False)
    assert r.may_gallery(c) is False
    p = V5.Player("V1", V5.PlayerIdentityGallery(8, 0.0))
    r.players.append(p)                   # V5.1's gallery rules look the player up by id
    c.decision, c.record = V5.D_CONFIRMED, {}
    r._commit(c, p, r.profile(c), conf=1.0, confirm_at=None)
    assert c.record["gallery_updated"] is False, c.record
    assert str(c.record["gallery_refused"]).startswith("PURITY_"), c.record
    assert p.gallery.updates == 0, "nothing may have entered the gallery"
    # and the same write IS allowed once purity is established
    r._chain_purity[c.id] = dict(TP.unavailable("scripted"), purity_state=TP.TRACK_PURE,
                                 trusted=True)
    c.record = {}
    r._commit(c, p, r.profile(c), conf=1.0, confirm_at=None)
    assert c.record.get("gallery_refused") is None, c.record


def test_p25_each_gate_can_be_switched_off_independently():
    """So the benchmark can attribute an effect to a mechanism, not to "purity"."""
    m, _tx, _ty = prod_world()
    base = m.cfg["v6_production"]
    for k in ("purity_gates_gallery", "purity_gates_naming", "purity_gates_exclusion"):
        cfg = dict(base, privileges=dict(base["privileges"], **{k: False}))
        doc = fork(m, {"v6_production": cfg}).finalize()
        assert (doc["v5"]["purity"]["privileges"][k]) is False, k


def test_p26_uncertainty_is_reported_not_converted():
    """An adverse purity verdict lowers certainty over its own span and keeps the identity."""
    doc, _m, _tx, _ty, _f = _jersey_world(impure=True)
    ivs = [iv for e in doc["track_map"] for iv in (e.get("intervals") or [])
           if str(iv.get("reason", "")).startswith("PURITY_")]
    assert ivs, "an adverse purity verdict must leave a trace on the frames it objects to"
    for iv in ivs:
        assert iv["state"] in (PI.IDENTITY_UNCERTAIN, PI.RECOVERY_PENDING), iv
        assert iv["start_frame"] <= iv["end_frame"], iv


def test_p27_no_path_from_a_guess_to_a_confirmed_player():
    m, _tx, _ty = prod_world()
    doc = m.finalize()
    parts = {p["player_id"] for p in doc["players"] if p.get("participant")}
    for e in doc["track_map"]:
        if e["canonical_state"] == PI.CONFIRMED_PLAYER:
            assert e["player_id"] in parts, e
            assert e["identity_state"] in (PI.CONFIRMED, PI.CANDIDATE), e


# ======================================================================= OCR cost
def _jersey_world(impure: bool, script=None, reads=None, cfg_over=None):
    """The V6 jersey world under mode v6_production; `impure` makes the post-cut chains
    carry two different lower bodies so purity objects to them."""
    over = {"v6": {"jersey": {"enabled": True, "provider": "fake"}}}
    if reads is not None:
        over["v6"]["jersey"]["max_reads_per_chain"] = reads
        over["v6"]["jersey"]["founding_max_reads"] = max(reads, 12)
    if cfg_over:
        over.update(cfg_over)
    cfg = dict(PMODE, **over)
    kw = {}
    if impure:
        # each post-cut teammate's lower body drifts to the other half-way through: a
        # sustained, corroborated discontinuity inside one chain
        def lower_after(p, f):
            late = f > CUT + 150
            if p == "X":
                return T51.unit(K["D"] if late else K["C"])
            return T51.unit(K["C"] if late else K["D"])
        kw["lower_after"] = lower_after
    m, tx, ty = T51.teammates_world(cfg, **kw)
    T6.with_crops(m, tx, ty)
    fake = T6.FakeJersey(script)
    orig = EV.make_jersey
    EV.make_jersey = lambda name, purpose="identity", **k: fake if name == "fake" else \
        orig(name, purpose)
    try:
        doc = m.finalize()
    finally:
        EV.make_jersey = orig
    return doc, m, tx, ty, fake


def test_p28_ocr_stops_on_agreement():
    doc, _m, _tx, _ty, fake = _jersey_world(impure=False, reads=12)
    cost = doc["v5"]["v6_production"]["jersey_cost"]
    assert cost["reads_spent"] <= 6 * max(1, len(doc["players"])), cost
    assert fake.stats["calls"] == cost["reads_spent"], (fake.stats, cost)


def test_p29_ocr_stops_on_persistent_disagreement():
    """Brief section 20: NAVEEN / ANTONSEN / NAVEEN / ANTONSEN is OCR_CONFLICT, not a budget
    to spend. V6 measured a chain still AMBIGUOUS after 12 and 16 reads at 3-19 s each."""
    flip = {"n": 0}

    def script(person, frame):
        flip["n"] += 1
        return "NAVEEN" if flip["n"] % 2 else "ANTONSEN"
    doc, _m, _tx, _ty, fake = _jersey_world(impure=False, script=script, reads=12)
    cost = doc["v5"]["v6_production"]["jersey_cost"]
    assert cost["ocr_conflicts"] >= 1, cost
    stopped = [c for b in doc["v5"]["batches"] for c in b["chains"]]
    assert fake.stats["calls"] < 12 * max(1, len(stopped)), (fake.stats, len(stopped))


def test_p30_the_v5_1_and_v6_suites_hold_under_the_production_mode():
    """Re-run, not relaxed: if the new mode broke an earlier guarantee, this fails."""
    import subprocess
    here = os.path.dirname(os.path.abspath(__file__))
    bad = []
    for mod in ("test_player_identity_v5_1.py", "test_player_identity_v6.py"):
        p = subprocess.run([sys.executable, os.path.join(here, mod)], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace",
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        out = (p.stdout or "") + (p.stderr or "")
        if p.returncode != 0 or ", 0 failed" not in out:
            bad.append(f"{mod}: rc={p.returncode}")
    assert not bad, bad


# ======================================================================= failure safety
def test_p31_an_unavailable_jersey_provider_is_never_a_mismatch():
    """Brief section 17: an OCR failure is missing evidence, never evidence against."""
    m, _tx, _ty = prod_world({"v6": {"jersey": {"enabled": False}}})
    doc = m.finalize()
    j = doc["v5"]["v6"]["jersey"]
    assert j["available"] is False and j["ocr_reads"] == 0, j
    for c in [c for b in doc["v5"]["batches"] for c in b["chains"]]:
        for name, comp in (c.get("components") or {}).items():
            if "jersey" not in name:
                continue
            # it may be absent or UNAVAILABLE; it may never be a measured 0
            st = comp.get("state") if isinstance(comp, dict) else None
            val = comp.get("value") if isinstance(comp, dict) else comp
            assert st != V5.MEASURED or val != 0.0, (c["chain"], name, comp)


def test_p32_a_crashing_reid_provider_does_not_stop_the_pipeline():
    m, _tx, _ty = prod_world({"v6": {"reid": {"enabled": True, "provider": "fake"}}})
    fake = T6.FakeReID(fail=True)
    orig = EV.make_reid_v6
    EV.make_reid_v6 = lambda name, purpose="identity", **k: fake if name == "fake" else \
        orig(name, purpose)
    try:
        doc = m.finalize()
    finally:
        EV.make_reid_v6 = orig
    assert doc["track_map"], "the pipeline must finish"
    assert doc["stats"]["participants"] >= 1


def test_p33_a_purity_analyzer_that_raises_degrades_to_uncertain():
    m, _tx, _ty = prod_world()
    f = fork(m, {})
    f.build_tracklets()
    f.stitch()
    r = VP.CrossCutResolverProduction(f)

    class Boom:
        cfg = {"split": False}
        stats = {"splits": 0}

        def analyze(self, *a, **k):
            raise RuntimeError("scripted purity failure")

        def summary(self):
            return {}
    r.purity = Boom()
    chains = r.chains()
    assert chains, "the world should produce chains"
    rep = r.chain_purity(chains[0])
    assert rep["purity_state"] == TP.TRACK_UNCERTAIN, rep
    assert r.may_name(chains[0]) is False


# ======================================================================= observability
def test_p34_every_decision_is_traceable():
    doc, _m, _tx, _ty, _f = _jersey_world(impure=True)
    for e in doc["track_map"]:
        for f in ("track_id", "segment_id", "player_id", "identity_state",
                  "canonical_state", "association_confidence", "association_reason",
                  "split_reason", "purity"):
            assert f in e, (f, e["segment_id"])
        p = e["purity"]
        assert set(p) == {"segment", "chain", "privileges"}, p
        assert p["chain"]["purity_state"] in TP.PURITY_STATES, p
    for c in [c for b in doc["v5"]["batches"] for c in b["chains"]]:
        assert "decision" in c and "chain" in c, c


def test_p35_the_overlay_shows_all_three_ids_and_changes_nothing():
    m, _tx, _ty = prod_world()
    doc = m.finalize()
    res = PI.Resolution(doc)
    before = json.dumps(doc, sort_keys=True, default=str)
    e = next(x for x in doc["track_map"] if x["player_id"])
    text, pid = OV.label_for(res, e["track_id"], e["start_frame"])
    assert f"T{e['track_id']}" in text and f"S{e['segment_id'][1:]}" in text, text
    assert str(e["player_id"]) in text, text
    assert json.dumps(doc, sort_keys=True, default=str) == before, \
        "a debug overlay must never alter inference"


def test_p36_purity_is_summarised_for_an_operator():
    doc, _m, _tx, _ty, _f = _jersey_world(impure=True)
    pur = doc["v5"]["purity"]
    for f in ("enabled", "analyzer", "chain_states", "segment_states", "privileges",
              "privilege_policy", "withheld", "errors"):
        assert f in pur, f
    assert set(pur["chain_states"]) <= set(TP.PURITY_STATES), pur["chain_states"]


# ======================================================================= performance
def test_p37_the_purity_pass_is_reported_and_bounded():
    doc, _m, _tx, _ty, _f = _jersey_world(impure=True)
    t = doc["v5"]["timing"]
    assert "purity_s" in t, t
    assert t["purity_s"] >= 0.0
    frames = doc["stats"]["frames"] or 1
    assert t["purity_s"] / frames < 0.01, f"{t['purity_s']}s over {frames} frames"


def test_p38_purity_latency_scales_with_the_stride():
    obs = seq(400, A)
    out = {}
    for stride in (1, 9):
        an = analyzer(stride=stride)
        t0 = time.perf_counter()
        an.analyze("T1.0", obs)
        out[stride] = time.perf_counter() - t0
    assert out[9] <= out[1] + 1e-6, out


# ======================================================================= determinism
def test_p39_the_same_input_resolves_identically_twice():
    m, _tx, _ty = prod_world()
    a = fork(m, {}).finalize()
    b = fork(m, {}).finalize()
    assert key(a) == key(b)
    assert json.dumps(a["v5"]["purity"]["chain_states"], sort_keys=True) == \
        json.dumps(b["v5"]["purity"]["chain_states"], sort_keys=True)


def test_p40_the_configuration_digest_moves_with_the_purity_section():
    m, _tx, _ty = prod_world()
    base = PI.config_digest(m.cfg)
    cfg = dict(m.cfg)
    cfg["v6_production"] = dict(cfg["v6_production"],
                                purity=dict(cfg["v6_production"]["purity"],
                                            suspect_similarity=0.5))
    assert PI.config_digest(cfg) != base


# ======================================================================= rollback
def test_p41_rollback_is_one_configuration_value():
    m, _tx, _ty = prod_world()
    legacy = fork(m, {"mode": "legacy"}).finalize()
    assert legacy["identity_version"] == "v1"
    assert all("purity" not in e for e in legacy["track_map"])
    assert legacy["track_map"], "rollback must still resolve"


def test_p42_the_raw_track_id_survives_for_diagnostics():
    """No downstream datum may depend exclusively on the candidate's identity."""
    m, _tx, _ty = prod_world()
    doc = m.finalize()
    assert all(isinstance(e["track_id"], int) for e in doc["track_map"])
    for p in doc["players"]:
        assert p["track_ids"], p["player_id"]


if __name__ == "__main__":
    main(dict(globals()), "player identity production")
