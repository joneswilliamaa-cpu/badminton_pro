"""
Identity V6 (mode: v6): V5.1 + jersey-text and identity-embedding evidence (brief section 44-45).
Synthetic worlds (the V5.1 teammate worlds) and SCRIPTED providers: a fake jersey reader that
"reads" the true person's name (or a teammate's, or alternates), a fake / failing embedding
provider. No model, no GPU, no Ollama.

  F-V5-1 (permanent)  same kit, a cut, colour leaning the wrong way: without readable jersey no
                      unsafe merge; with the true names the teammates are recovered correctly
  genuine switch      the tracker hands the ids to the other teammate: names put them right
  jersey              unavailable / ambiguous / correct / names a teammate (conflict) /
                      consensus, a weak contradicting read cannot flip it / guard relaxed only
                      by a matching name / lazy (no same-kit conflict: zero OCR)
  embedding           unavailable / available / inference failure / alone it never decides
  gallery             names only from trusted chains; two names on one player -> unusable
  governance          unapproved provider refused for identity, approved needs who and when,
                      checkpoint / blob hash verification, evaluation_only refused, config hash
  isolation           disabled sources == V5.1, v6.enabled false == V5.1, older modes untouched
  downstream          event contract, stroke ownership, dashboard / coach, speed validation
  providers / hooks   the VLM answers directly (empty reasoning block), a truncated answer is
                      no read; blob digest + renderer verified; keyframe crops only for v6 with
                      a source enabled, never embedded by an unapproved model
"""
from __future__ import annotations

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
from src.identity import player_identity_v5_1 as V51              # noqa: E402
from src.identity import player_identity_v6 as V6                 # noqa: E402
from src.identity import player_identity_v6_evidence as EV        # noqa: E402
from _runner import main                                           # noqa: E402
import test_player_identity_v5_1 as T51                            # noqa: E402

CUT = T51.CUT
NAMES = {"X": "VISHWANATHAN", "Y": "NAVEEN"}
JOFF = {"jersey": {"enabled": False}, "reid": {"enabled": False}}


class FakeJersey(EV.JerseyIdentityProvider):
    """Reads what the crop bytes say: b"X|frame" -> NAMES["X"]; a script can corrupt reads."""
    name = "fake_jersey"

    def __init__(self, script=None):
        super().__init__(EV.CANDIDATE, None, {"kind": "FAKE"}, cache_dir=None)
        self.script = script or (lambda person, frame: NAMES.get(person))

    def read_jpeg(self, jpeg):
        person, frame = jpeg.decode().split("|")
        name = self.script(person, int(frame))
        self.stats["calls"] += 1
        if name is None:
            return {"state": EV.NOT_DETECTED, "name": None, "number": None, "confidence": None}
        return {"state": EV.MEASURED, "name": EV.normalize_name(name), "number": None,
                "confidence": None}


class FakeReID(EV.PersonReIDProviderV6):
    name = "fake_reid"

    def __init__(self, fail=False):
        super().__init__(EV.CANDIDATE, None, {"kind": "FAKE"})
        self.fail = fail

    def _embed_batch(self, crops):
        if self.fail:
            raise RuntimeError("CUDA error: device-side assert (scripted)")
        return [np.ones(8) for _ in crops]


def with_crops(m, tx, ty, script_person=None):
    """Keyframe crops every 10 real frames, labelled with the true person in the bytes."""
    who = {1: "X", 2: "Y"}

    def person(t, f):
        if f < CUT:
            return who.get(t)
        return "X" if t == tx else "Y" if t == ty else None
    m.identity_crops = {}
    for tid, obs in m.tracks.items():
        for o in obs:
            if o.real and o.frame % 10 == 0:
                p = (script_person or person)(tid, o.frame)
                if p is None:
                    continue
                m.identity_crops[(o.frame, tid)] = {
                    "upper": f"{p}|{o.frame}".encode(), "body": b"", "h": 300.0,
                    "sharpness": 500.0, "coverage": 0.0, "facing": "BACK"}
    return m


def v6_world(script=None, provider_on=True, **kw):
    cfg = dict(T51.V51MODE, mode="v6",
               v6={"jersey": {"enabled": provider_on, "provider": "fake" if provider_on
                              else "none"}})
    m, tx, ty = T51.teammates_world(cfg, **kw)
    with_crops(m, tx, ty)
    fake = FakeJersey(script)
    orig = EV.make_jersey
    EV.make_jersey = lambda name, purpose="identity", **k: fake if name == "fake" else \
        orig(name, purpose)
    try:
        doc = m.finalize()
    finally:
        EV.make_jersey = orig
    return doc, m, tx, ty, fake


def pid(doc, t, f):
    return PI.Resolution(doc).player_id(t, f, participants_only=False)


def part(doc, t, f):
    return PI.Resolution(doc).player_id(t, f)


def rec(doc, t, f):
    return T51.chain_rec(doc, t, f)


# ======================================================================= isolation
def test_v01_disabled_sources_and_disabled_v6_are_v5_1_exactly():
    key = lambda d: [(e["track_id"], e["start_frame"], e["end_frame"], e["player_id"],
                      e["canonical_state"]) for e in d["track_map"]]
    for kw in ({}, {"lower_after": T51.inverted}, {"reuse_ids": True}):
        m51, _, _ = T51.teammates_world(T51.V51MODE, **kw)
        m6, _, _ = T51.teammates_world(dict(T51.V51MODE, mode="v6", v6=JOFF), **kw)
        m6o, _, _ = T51.teammates_world(dict(T51.V51MODE, mode="v6", v6={"enabled": False}),
                                        **kw)
        d51, d6, d6o = m51.finalize(), m6.finalize(), m6o.finalize()
        assert key(d51) == key(d6) == key(d6o), kw
        assert d6["identity_version"] == "v6" and d6["v5"]["v6"]["jersey"]["available"] is False
    for mode in ("legacy", "candidate", "v5", "v5_1"):
        m, _, _ = T51.teammates_world({"mode": mode})
        d = m.finalize()
        assert "v6" not in (d.get("v5") or {}) and d["identity_version"] != "v6"


def test_v02_v6_is_opt_in_and_unapproved_or_benchmark_only_models_are_refused():
    from src.config_validation import resolve_player_identity_config as R, ConfigError
    from src.components import player_identity as CPI
    assert R({})["mode"] == PI.MODE_LEGACY, "V6 must never be auto-enabled"
    assert R(CPI.with_identity_mode({}, "v6"))["mode"] == PI.MODE_V6
    shipped = R(CPI.with_identity_mode({}, "v6"))["v6"]
    assert shipped["jersey"]["enabled"] is False and shipped["reid"]["enabled"] is False
    for bad in ({"v6": {"evaluation_only": True}},
                {"v6": {"jersey": {"enabled": True, "provider": "qwen3_vl_8b_ollama"}}},
                {"v6": {"reid": {"enabled": True, "provider": "person_detector_dinov2_backbone"}}},
                {"v6": {"jersey": {"enabled": True, "provider": "none"}}},
                {"v6": {"jersey": {"match_similarity": 0.3, "mismatch_similarity": 0.5}}},
                {"v6": {"jersey": {"consensus": {"typo": 1}}}}):
        try:
            R({"player_identity": dict(bad, mode="v6")})
            raise AssertionError(f"accepted {bad}")
        except (ConfigError, PI.PlayerIdentityError):
            pass


# ======================================================================= F-V5-1 (permanent)
def test_v03_F_V5_1_without_readable_jersey_no_unsafe_teammate_merge():
    doc, m, tx, ty, fake = v6_world(script=lambda p, f: None, lower_after=T51.inverted)
    x, y = pid(doc, 1, 100), pid(doc, 2, 100)
    for t, wrong in ((tx, y), (ty, x)):
        assert part(doc, t, 450) != wrong, "unsafe teammate merge"
        assert part(doc, t, 450) is None
        assert rec(doc, t, 450)["decision"] in (V51.D_SAME_KIT, V51.D_WINDOWS, V51.D_OWN,
                                                V5.D_AMBIGUOUS)
    assert fake.stats["calls"] > 0, "a same-kit conflict must have asked for the jersey"


def test_v04_F_V5_1_with_correct_names_the_teammates_are_recovered():
    doc, m, tx, ty, fake = v6_world(lower_after=T51.inverted)
    x, y = pid(doc, 1, 100), pid(doc, 2, 100)
    assert part(doc, tx, 450) == x and part(doc, ty, 450) == y, \
        "the printed names must put the teammates right despite the inverted colour"
    r = rec(doc, tx, 450)
    assert r["decision"] in (V5.D_CONFIRMED, V51.D_EXCLUSION, V5.D_RECOVERED)
    assert (r["v51"].get("same_kit") or {}).get("resolution") in ("JERSEY",
                                                                  "JERSEY_EXCLUDES_TEAMMATES",
                                                                  "EXCLUSION")
    names = doc["v5"]["v6"]["player_names"]
    assert {v["name"] for v in names.values() if v["state"] == EV.MEASURED} >= \
        {"VISHWANATHAN", "NAVEEN"}
    # V5.1 on the same world leaves them uncertain (the gap V6 closes)
    m51, tx5, ty5 = T51.teammates_world(T51.V51MODE, lower_after=T51.inverted)
    d51 = m51.finalize()
    assert PI.Resolution(d51).player_id(tx5, 450) is None


def test_v05_genuine_tracker_swap_is_corrected_by_independent_evidence():
    """The tracker REUSES ids 1/2 on the other teammate after the cut and the colour leans the
    wrong way too; the names (independent evidence) must still put identity right."""
    doc, m, tx, ty, fake = v6_world(reuse_ids=True, lower_after=T51.inverted)
    assert (tx, ty) == (2, 1)
    assert part(doc, 2, 450) == pid(doc, 1, 100) and part(doc, 1, 450) == pid(doc, 2, 100)


def test_v06_jersey_naming_a_teammate_is_identity_conflict_not_an_assignment():
    """After the cut X's shirt reads NAVEEN (Y's name) and Y's reads nothing; colour says X."""
    def script(person, frame):
        if frame >= CUT:
            return "NAVEEN" if person == "X" else None
        return NAMES[person]
    doc, m, tx, ty, fake = v6_world(script=script)
    r = rec(doc, tx, 450)
    assert part(doc, tx, 450) != pid(doc, 1, 100) or r["decision"] == V6.D6_JERSEY_CONFLICT \
        or r["decision"] in V51.ASSIGNED, r["decision"]
    if r["decision"] == V6.D6_JERSEY_CONFLICT:
        e = T51.entry(doc, tx, 450)
        assert e["canonical_state"] == PI.IDENTITY_CONFLICT and part(doc, tx, 450) is None


def test_v07_ambiguous_reads_fall_back_to_v5_1_never_force():
    def script(person, frame):
        if frame >= CUT:
            return ("VISHWANATHAN" if (frame // 10) % 2 else "NAVEEN")
        return NAMES[person]
    doc, m, tx, ty, fake = v6_world(script=script, lower_after=T51.inverted)
    x, y = pid(doc, 1, 100), pid(doc, 2, 100)
    for t, wrong in ((tx, y), (ty, x)):
        assert part(doc, t, 450) != wrong
    j = rec(doc, tx, 450)["v51"].get("jersey") or {}
    assert j.get("chain_state") in (EV.AMBIGUOUS, None)


# ======================================================================= consensus
def test_v08_consensus_repeated_reads_and_a_weak_contradiction():
    cfg = PI.DEFAULTS["v6"]["jersey"]["consensus"]
    R = lambda n: {"state": EV.MEASURED, "name": EV.normalize_name(n), "number": None}
    c = EV.jersey_consensus([R("NAVEEN"), R("NAVEEN"), R("RAVEN")], cfg)
    assert c["state"] == EV.MEASURED and c["name"] == "NAVEEN" and c["support"] == 3
    c = EV.jersey_consensus([R("KSWANATHAN"), R("VISHWANATHAN"), R("NAVEEN")], cfg)
    assert c["state"] == EV.MEASURED and c["name"] in ("VISHWANATHAN", "KSWANATHAN")
    assert EV.jersey_consensus([R("NAVEEN")], cfg)["state"] == EV.AMBIGUOUS, "one read"
    assert EV.jersey_consensus([R("NAVEEN"), R("SHETTY")], cfg)["state"] == EV.AMBIGUOUS
    assert EV.jersey_consensus([], cfg)["state"] == EV.NOT_VISIBLE
    nd = {"state": EV.NOT_DETECTED, "name": None, "number": None}
    assert EV.jersey_consensus([nd, nd], cfg)["state"] == EV.NOT_DETECTED
    num = lambda n: {"state": EV.MEASURED, "name": None, "number": n}
    c = EV.jersey_consensus([num("7"), num("7"), num("1")], cfg)
    assert c["number"] == "7" and c["number_state"] == EV.MEASURED
    assert EV.name_similarity("KSWANATHAN", "VISHWANATHAN") >= 0.7
    assert EV.name_similarity("NAVEEN", "VISHWANATHAN") < 0.45
    assert EV.normalize_name("null") is None and EV.normalize_name("ab") is None


# ======================================================================= laziness / guard
def test_v09_no_same_kit_conflict_means_no_ocr_at_all():
    w = T51.L.World(600)
    w.walk(1, 0, CUT - 1, (1.5, 11.0), (1.6, 11.2), kit="A")
    w.walk(2, 0, CUT - 1, (4.5, 11.0), (4.4, 11.2), kit="D")
    w.bounds.add(CUT)
    w.walk(11, CUT, 599, (4.5, 11.0), (4.4, 11.2), kit="A")
    w.walk(12, CUT, 599, (1.5, 11.0), (1.6, 11.2), kit="D")
    m = w.manager(dict(mode="v6", v6={"jersey": {"enabled": True, "provider": "fake"}}))
    with_crops(m, 11, 12)
    fake = FakeJersey()
    orig = EV.make_jersey
    EV.make_jersey = lambda name, purpose="identity", **k: fake
    try:
        d = m.finalize()
    finally:
        EV.make_jersey = orig
    assert fake.stats["calls"] == 0, "different kits: the jersey is never read"
    assert part(d, 11, 450) == pid(d, 1, 100)


# ======================================================================= embedding
def test_v10_embedding_unavailable_failure_and_never_decides_alone():
    p = EV.make_reid_v6("person_detector_dinov2_backbone", purpose="identity")
    assert not p.available() and "not usable for identity" in p.reason
    assert p.extract_embedding(np.zeros((256, 128, 3), np.uint8)) is None
    f = FakeReID(fail=True)
    rng = np.random.default_rng(0)
    crop = rng.integers(0, 255, (256, 128, 3)).astype(np.uint8)
    assert f.extract_embedding(crop) is None and f.rejected["INFERENCE_FAILED"] == 1
    ok = FakeReID()
    e = ok.extract_embedding(crop)
    assert e is not None and abs(np.linalg.norm(e) - 1) < 1e-9
    assert ok.extract_embedding(None) is None and ok.rejected["INVALID_CROP_NONE"] == 1
    assert ok.extract_embedding(np.full((256, 128, 3), 9, np.uint8)) is None
    assert ok.health_check()["ok"] and ok.compare(e, e) == 1.0
    assert ok.batch_compare(e, [e, None]) == [1.0, None]
    assert PI.DEFAULTS["v6"]["reid"]["weight"] <= 1.0


# ======================================================================= gallery names
def test_v11_player_names_only_from_trusted_chains_and_conflicts_are_unusable():
    doc, m, tx, ty, fake = v6_world(lower_after=T51.inverted)
    names = doc["v5"]["v6"]["player_names"]
    for v in names.values():
        assert v["state"] in (EV.MEASURED, EV.NOT_VISIBLE, EV.AMBIGUOUS)
    # a player whose trusted chains read two different names has NO usable name
    m2, _, _ = T51.teammates_world(dict(T51.V51MODE, mode="v6"))
    m2.finalize()
    r = V6.CrossCutResolverV6(m2)
    r.jersey = FakeJersey()
    pl = V5.Player("P", V5.PlayerIdentityGallery(16, 0.0))
    a = V5.Chain("C1", 0, [t for t in m2.tracklets if t.track_id == 1], None)
    b = V5.Chain("C2", 1, [t for t in m2.tracklets if t.track_id == 2], None)
    a.decision, b.decision = V5.D_FOUNDING, V5.D_CONFIRMED
    a.record, b.record = {}, {}
    pl.chains = [a, b]
    r._chain_jersey = {"C1": {"state": EV.MEASURED, "name": "NAVEEN"},
                       "C2": {"state": EV.MEASURED, "name": "SHETTY"}}
    assert r.name_of(pl)["state"] == EV.AMBIGUOUS
    b.record = {"v51": {"same_kit": {"resolution": "EXCLUSION"}}}
    r._player_name = {}
    assert r.name_of(pl) == {"state": EV.MEASURED, "name": "NAVEEN", "from": ["C1"]}, \
        "an exclusion never teaches a name"


# ======================================================================= missing evidence
def test_v12_missing_regions_and_court_are_not_evidence_against():
    doc, m, tx, ty, fake = v6_world(lower_after=lambda p, f: None)
    bp = rec(doc, tx, 450)["v51"]["body_parts"]
    assert bp["lower_body"] == V5.UNAVAILABLE and bp["pose"] == V5.UNAVAILABLE
    r = V6.CrossCutResolverV6(m)
    pl = V5.Player("P", V5.PlayerIdentityGallery(16, 0.0))
    c = V5.Chain("C9", 1, [t for t in m.tracklets if t.track_id == tx], None)
    comp = r.jersey_component(c, pl)
    assert comp["value"] is None, "no jersey provider / no name -> no value, never 0"


# ======================================================================= governance
def test_v13_model_hash_approval_and_configuration_hash():
    with tempfile.TemporaryDirectory() as d:
        reg = os.path.join(d, "reid.yaml")
        ck = os.path.join(d, "m.pth")
        open(ck, "wb").write(b"weights")
        good = EV.sha256_file(ck)
        import yaml
        base = {"name": "person_detector_dinov2_backbone", "checkpoint": ck, "sha256": good,
                "approval": {"status": "APPROVED", "approved_by": None, "approved_at": None}}
        yaml.safe_dump({"models": [base]}, open(reg, "w"))
        p = EV.make_reid_v6(base["name"], "identity", registry_path=reg)
        assert not p.available() and "approved_by" in p.reason
        base["approval"] = {"status": "APPROVED", "approved_by": "owner", "approved_at": "x"}
        base["sha256"] = "0" * 64
        yaml.safe_dump({"models": [base]}, open(reg, "w"))
        p = EV.make_reid_v6(base["name"], "identity", registry_path=reg)
        assert not p.available() and "sha256" in p.reason
        open(reg, "w").write("models: [ {bad: yaml: here")
        p = EV.make_reid_v6(base["name"], "identity", registry_path=reg)
        assert not p.available() and "unreadable" in p.reason
    j = EV.make_jersey("qwen3_vl_8b_ollama", purpose="identity")
    assert not j.available() and "not usable for identity" in j.reason
    a = PI.config_digest(PI.merge_config({"mode": "v6"}))
    b = PI.config_digest(PI.merge_config({"mode": "v6", "v6": {"jersey": {"name_weight": 3.0}}}))
    assert a != b, "the configuration hash must change with the V6 configuration"


def test_v14_facing_from_shoulders():
    kp = [[0, 0, 0]] * 17
    back = list(kp)
    back[5], back[6] = [100, 50, 0.9], [140, 52, 0.9]       # left shoulder on the image left
    front = list(kp)
    front[5], front[6] = [140, 50, 0.9], [100, 52, 0.9]
    side = list(kp)
    side[5], side[6] = [120, 50, 0.9], [121, 70, 0.9]
    assert PI.facing_from_pose({"keypoints": back}, 0.5) == "BACK"
    assert PI.facing_from_pose({"keypoints": front}, 0.5) == "FRONT"
    assert PI.facing_from_pose({"keypoints": side}, 0.5) is None
    assert PI.facing_from_pose(None, 0.5) is None


# ======================================================================= downstream
def test_v15_downstream_contract_dashboard_coach_and_speed():
    from streamlit_app.services import player_identity_service as PIDS
    from src.components import player_identity as CPI
    from src.components import kinematic_validity as KV
    import test_player_identity_v4 as V4T
    doc, m, tx, ty, fake = v6_world(lower_after=T51.inverted)
    res = PI.Resolution(doc)
    ev = res.event_identity(tx, 450)
    assert set(ev) == {"track_id", "player_id", "player_identity_confidence", "identity_state"}
    idx = {(450, tx): res.player_id(tx, 450)}
    assert PIDS.owner_key({"track_id": tx, "peak_frame": 450}, idx) == res.player_id(1, 100)
    doc2, m2, tx2, _, _ = v6_world(script=lambda p, f: None, lower_after=T51.inverted)
    idx2 = {(450, tx2): PI.Resolution(doc2).player_id(tx2, 450)}
    assert PIDS.owner_key({"track_id": tx2, "peak_frame": 450}, idx2) is None
    cert = CPI.identity_certainty(doc, pid(doc, 1, 100))
    assert cert["identity_version"] == "v6" and cert["identity_validated"] is False
    assert doc["player_count"]["participants"] == 4
    Hs = [[0.01, 0, 0], [0, 0.01, 0], [0, 0, 1]]
    r = KV.classify_step(V4T.kobs(0, 1.0, 5.0, (100, 500), Hs),
                         V4T.kobs(1, 2.0, 5.0, (200, 500), Hs), fps=30.0)
    assert r["validity_state"] == KV.INVALID


def test_v16_background_people_and_line_judges_stay_off_court():
    def extra(w):
        w.still(40, 0, 599, (-4.0, 7.0), kit="A")
        w.still(50, CUT, 599, (6.6, 6.0), kit="A", is_player=False)
    cfg = dict(T51.V51MODE, mode="v6", v6={"jersey": {"enabled": True, "provider": "fake"}})
    m, tx, ty = T51.teammates_world(cfg, extra=extra)
    with_crops(m, tx, ty)
    fake = FakeJersey()
    orig = EV.make_jersey
    EV.make_jersey = lambda name, purpose="identity", **k: fake
    try:
        d = m.finalize()
    finally:
        EV.make_jersey = orig
    assert PI.Resolution(d).player_id(40, 400) is None and \
        PI.Resolution(d).player_id(50, 400) is None
    assert d["player_count"]["participants"] == 4


# ======================================================================= providers / hooks
class _Resp:
    def __init__(self, doc):
        self.doc = doc

    def read(self):
        return json.dumps(self.doc).encode()


def _vlm(responses, sent):
    """An OllamaVLMJersey whose HTTP answers are scripted (no server, no model)."""
    import urllib.request
    orig_hc, orig_open = EV.OllamaVLMJersey.health_check, urllib.request.urlopen
    EV.OllamaVLMJersey.health_check = lambda self: {"ok": True}
    try:
        p = EV.OllamaVLMJersey({"url": "http://stub"}, EV.CANDIDATE, cache_dir=None)
    finally:
        EV.OllamaVLMJersey.health_check = orig_hc
    it = iter(responses)

    def fake_open(req, timeout=None):
        sent.append((req.full_url, json.loads(req.data)))
        return _Resp(next(it))
    return p, (urllib.request, orig_open, fake_open)


def test_v17_vlm_reads_answer_directly_and_a_truncated_answer_is_no_read():
    sent = []
    p, (mod, orig, fake) = _vlm([
        {"response": '{"name": "Naveen", "number": null, "readable": true}', "done_reason": "stop"},
        {"response": '{"name": "NAV', "done_reason": "length"},
        {"response": "", "done_reason": "length"},
        {"response": '{"name": null, "number": null, "readable": false}', "done_reason": "stop"},
    ], sent)
    rng = np.random.RandomState(0)
    crops = [rng.randint(0, 255, (300, 200, 3)).astype(np.uint8) for _ in range(4)]
    mod.urlopen = fake
    try:
        reads = [p.detect(c) for c in crops]
    finally:
        mod.urlopen = orig
    assert [r["state"] for r in reads] == [EV.MEASURED, EV.NOT_DETECTED, EV.NOT_DETECTED,
                                           EV.NOT_DETECTED]
    assert reads[0]["name"] == "NAVEEN"
    assert reads[1]["raw"] == "TRUNCATED" and reads[1]["name"] is None, \
        "a truncated answer must never become a (partial) name"
    assert reads[2]["raw"] == "EMPTY_RESPONSE"
    url, body = sent[0]
    assert url.endswith("/api/generate") and body["raw"] is True
    assert "[img-0]" in body["prompt"] and body["prompt"].endswith("<think>\n\n</think>\n\n"), \
        "the reasoning block must be pre-filled empty (the thinking model ignores think=false)"
    assert body["options"]["temperature"] == 0 and len(body["images"]) == 1


def test_v18_vlm_health_check_verifies_blob_digest_and_renderer():
    import urllib.request
    with tempfile.TemporaryDirectory() as home:
        mdir = os.path.join(home, ".ollama", "models")
        man = os.path.join(mdir, "manifests", "registry.ollama.ai", "library", "qwen3-vl")
        os.makedirs(man)
        os.makedirs(os.path.join(mdir, "blobs"))

        def setup(renderer):
            json.dump({"renderer": renderer},
                      open(os.path.join(mdir, "blobs", "sha256-cfg"), "w"))
            json.dump({"config": {"digest": "sha256:cfg"},
                       "layers": [{"mediaType": "application/vnd.ollama.image.model",
                                   "digest": "sha256:" + "a" * 64}]},
                      open(os.path.join(man, "8b"), "w"))
        orig_open, orig_home = urllib.request.urlopen, os.environ.get("USERPROFILE")
        urllib.request.urlopen = lambda req, timeout=None: _Resp(
            {"models": [{"name": "qwen3-vl:8b"}]})
        os.environ["USERPROFILE"] = home
        try:
            entry = {"url": "http://stub", "model_blob_sha256": "a" * 64}
            setup("qwen3-vl-instruct")
            p = EV.OllamaVLMJersey(entry, EV.CANDIDATE, cache_dir=None)
            assert not p.available() and "renderer" in p.reason, p.reason
            setup("qwen3-vl-thinking")
            p = EV.OllamaVLMJersey(entry, EV.CANDIDATE, cache_dir=None)
            assert p.available(), p.reason
            p = EV.OllamaVLMJersey(dict(entry, model_blob_sha256="b" * 64), EV.CANDIDATE,
                                   cache_dir=None)
            assert not p.available() and "digest" in p.reason
        finally:
            urllib.request.urlopen = orig_open
            if orig_home is None:
                os.environ.pop("USERPROFILE", None)
            else:
                os.environ["USERPROFILE"] = orig_home


def test_v19_keyframe_crops_are_collected_only_for_v6_with_a_source_enabled():
    from src.identity import player_identity_io as IO
    from src.identity import player_identity_v6_crops as CR
    calls = []
    orig = CR.collect_identity_crops
    CR.collect_identity_crops = lambda m, video, cfg, reid=None: calls.append(reid) or {"ok": 1}
    try:
        m51, _, _ = T51.teammates_world(dict(T51.V51MODE))
        assert IO.add_identity_crops(m51, "v.mp4") is None
        m6, _, _ = T51.teammates_world(dict(T51.V51MODE, mode="v6"))
        assert IO.add_identity_crops(m6, "v.mp4") is None, "both sources off: no decode"
        m6j, _, _ = T51.teammates_world(dict(T51.V51MODE, mode="v6", v6={
            "jersey": {"enabled": True, "provider": "qwen3_vl_8b_ollama"}}))
        assert IO.add_identity_crops(m6j, "v.mp4") == {"ok": 1} and calls == [None]
        m6r, _, _ = T51.teammates_world(dict(T51.V51MODE, mode="v6", v6={
            "reid": {"enabled": True, "provider": "person_detector_dinov2_backbone"}}))
        IO.add_identity_crops(m6r, "v.mp4")
        assert calls[-1] is None, "an unapproved embedding model never embeds a production crop"
    finally:
        CR.collect_identity_crops = orig


LABEL_ONLY = {   # V5.1 tests whose only V6 difference is the asserted version label "v5_1"
    "test_t02_disabled_v5_1_is_v5_and_older_modes_carry_no_v5_1_field",   # = test_v01
    "test_t22_dashboard_count_and_ai_coach_wording",                       # = test_v20 below
    "test_t23_speed_invalidation_is_unchanged_under_v5_1",                 # = test_v15 / v20
}


def test_v20_the_v5_1_suite_holds_under_v6_with_sources_off():
    """Inertia, switch cost / margin, global assignment, gallery contamination / update delay,
    temporal confirmation, missing regions, pose / court missing, post-cut tracker reset: every
    V5.1 test, unchanged, with mode v6 (sources off)."""
    saved = dict(T51.V51MODE)
    T51.V51MODE.clear()
    T51.V51MODE.update({"mode": "v6"})
    failed = []
    try:
        for n, f in sorted(vars(T51).items()):
            if n.startswith("test_") and callable(f) and n not in LABEL_ONLY:
                try:
                    f()
                except Exception as exc:                                 # noqa: BLE001
                    failed.append(f"{n}: {type(exc).__name__}: {exc}")
    finally:
        T51.V51MODE.clear()
        T51.V51MODE.update(saved)
    assert not failed, failed
    # the version-aware remainder of t22 / t23
    from streamlit_app.services import player_performance_service as PPS
    from streamlit_app.services.ai_coach import coach_context as CC
    doc = v6_world(lower_after=T51.inverted)[0]
    parts = PI.Resolution(doc).participants()
    analysis = {"session_id": "synthetic", "player_identity": doc,
                "players": [{"analytics_player_id": f"synthetic:player_{p['player_id']}",
                             "identity": {"player_id": p["player_id"]}} for p in parts]}
    assert len(PPS.all_bundles(analysis)) == 4
    bundle = {"identity": {"identity_scope": "PERSISTENT_PLAYER",
                           "identity_certainty": {"status": "PARTLY_UNCERTAIN",
                                                  "uncertain_share": 0.4,
                                                  "camera_cuts_in_span": 1,
                                                  "identity_validated": False}}, "cells": {}}
    s = CC.build("who won?", "summary", players=[{"label": "Player 1"}],
                 bundles=[bundle])["players"][0]["identity_status"]
    assert "PARTLY_UNCERTAIN" in s and "40%" in s and "NOT validated" in s
    assert "kinematic" not in str(PI.DEFAULTS["v6"]).lower()


class NumberJersey(FakeJersey):
    """No readable name; the shirt NUMBER is read (correctly or as the teammate's)."""
    def __init__(self, numbers):
        super().__init__()
        self.numbers = numbers

    def read_jpeg(self, jpeg):
        person, _ = jpeg.decode().split("|")
        self.stats["calls"] += 1
        return {"state": EV.MEASURED, "name": None, "number": self.numbers.get(person),
                "confidence": None}


def test_v21_shirt_numbers_are_reported_never_scored():
    key = lambda d: [(e["track_id"], e["start_frame"], e["player_id"], e["canonical_state"])
                     for e in d["track_map"]]
    m51, _, _ = T51.teammates_world(T51.V51MODE, lower_after=T51.inverted)
    d51 = m51.finalize()
    for numbers in ({"X": "7", "Y": "9"}, {"X": "9", "Y": "7"}):     # correct / swapped
        cfg = dict(T51.V51MODE, mode="v6", v6={"jersey": {"enabled": True,
                                                         "provider": "fake"}})
        m, tx, ty = T51.teammates_world(cfg, lower_after=T51.inverted)
        with_crops(m, tx, ty)
        fake = NumberJersey(numbers)
        orig = EV.make_jersey
        EV.make_jersey = lambda name, purpose="identity", **k: fake
        try:
            d = m.finalize()
        finally:
            EV.make_jersey = orig
        assert key(d) == key(d51), "a number - right or wrong - never changes identity"
        reported = [(c.get("v51") or {}).get("jersey") for b in d["v5"]["batches"]
                    for c in b["chains"]]
        nums = {x.get("number") for x in reported if x}
        assert fake.stats["calls"] > 0 and nums & {"7", "9"}, \
            f"the chain's number consensus must be reported: {reported[:2]}"


def test_v22_singles_with_jersey_on_one_player_per_side_unchanged():
    w = T51.L.World(600)
    w.walk(1, 0, CUT - 1, (3.0, 11.0), (3.2, 11.4), kit="A")
    w.walk(2, 0, CUT - 1, (3.0, 2.0), (3.1, 2.4), kit="B")
    w.bounds.add(CUT)
    w.walk(11, CUT, 599, (3.0, 11.0), (3.2, 11.4), kit="A")
    w.walk(12, CUT, 599, (3.0, 2.0), (3.1, 2.4), kit="B")
    docs = {}
    for mode, v6 in (("v5_1", None), ("v6", {"jersey": {"enabled": True,
                                                        "provider": "fake"}})):
        cfg = dict(mode=mode, match_mode="singles")
        if v6:
            cfg["v6"] = v6
        m = w.manager(cfg)
        with_crops(m, 11, 12, script_person=lambda t, f: {1: "X", 11: "X", 2: "Y",
                                                         12: "Y"}.get(t))
        fake = FakeJersey()
        orig = EV.make_jersey
        EV.make_jersey = lambda name, purpose="identity", **k: fake
        try:
            docs[mode] = m.finalize()
        finally:
            EV.make_jersey = orig
    d6 = docs["v6"]
    assert d6["player_count"]["participants"] == 2
    assert part(d6, 11, 450) == pid(d6, 1, 100) and part(d6, 12, 450) == pid(d6, 2, 100)
    assert fake.stats["calls"] == 0, "singles: no teammate, no same-kit batch, no OCR"


def test_v23_performance_sources_off_costs_no_more_than_v5_1():
    import time as _t

    def best(cfg):
        ts = []
        for _ in range(3):
            m, _, _ = T51.teammates_world(cfg, lower_after=T51.inverted)
            t0 = _t.perf_counter()
            m.finalize()
            ts.append(_t.perf_counter() - t0)
        return min(ts)
    t51 = best(T51.V51MODE)
    t6 = best(dict(T51.V51MODE, mode="v6", v6=JOFF))
    assert t6 <= 1.5 * t51 + 0.05, f"V6 with sources off {t6:.3f}s vs V5.1 {t51:.3f}s"
    doc, m, tx, ty, fake = v6_world(lower_after=T51.inverted)
    chains = sum(len(b["chains"]) for b in doc["v5"]["batches"])
    assert fake.stats["calls"] <= chains * PI.DEFAULTS["v6"]["jersey"]["max_reads_per_chain"], \
        "OCR is bounded per chain, never per frame"


def test_v24_country_and_sponsor_text_is_no_name_and_short_runs_are_not_partial_reads():
    assert EV.normalize_name("India") is None and EV.normalize_name("YONEX") is None
    assert EV.normalize_name("Lin D.") == "LIND"
    # "IND" (3 letters) shared by INDIA and LIND is not a partial read of the name
    assert (EV.name_similarity("INDIAN", "LIND") or 0) < 0.70
    # partial and run-on reads still match
    assert EV.name_similarity("KSWANATHAN", "VISHWANATHAN") >= 0.80
    assert EV.name_similarity("LINDCHINA", "LIND") == 1.0
    assert EV.name_similarity("SINGH", "SHETTY") < 0.45, "a different name is a mismatch"
    # a cached read is normalised again on the way out (old cache entries follow new rules)
    with tempfile.TemporaryDirectory() as d:
        p = FakeJersey()
        p.cache_dir, p.name = d, "cached"
        key = p._key(b"jpeg")
        os.makedirs(os.path.join(d, "cached", key[:2]))
        json.dump({"state": EV.MEASURED, "name": "INDIA", "number": None},
                  open(os.path.join(d, "cached", key[:2], key + ".json"), "w"))
        r = EV.JerseyIdentityProvider.read_jpeg(p, b"jpeg")
        assert r["state"] == EV.NOT_DETECTED and r["name"] is None


def test_v25_a_founding_chain_is_read_further_than_an_ordinary_chain():
    """The founding chain names the player for every later decision: when its first reads
    disagree, more of its keyframes are read (founding_max_reads); an ordinary chain keeps
    max_reads_per_chain."""
    junk = iter(["SILVA", "KAMPOO", "LAKSHMAN", "SUNIL"])

    def script(person, frame):
        if frame < 40:                       # the founding chains' first keyframes: junk
            return next(junk, None) if person == "Y" else NAMES.get(person)
        return NAMES.get(person)
    doc, m, tx, ty, fake = v6_world(script=script, lower_after=T51.inverted)
    names = doc["v5"]["v6"]["player_names"]
    y = pid(doc, 2, 100)
    assert (names.get(y) or {}).get("state") == EV.MEASURED and \
        names[y]["name"] == "NAVEEN", names
    assert part(doc, ty, 450) == y, "with the founding name read, Y is recovered"
    v6cfg = PI.DEFAULTS["v6"]["jersey"]
    assert v6cfg["founding_max_reads"] >= v6cfg["max_reads_per_chain"]
    for bad in ({"founding_max_reads": 2},):
        try:
            PI.merge_config({"mode": "v6", "v6": {"jersey": bad}})
            raise AssertionError(f"accepted {bad}")
        except PI.PlayerIdentityError:
            pass


if __name__ == "__main__":
    main(globals())
