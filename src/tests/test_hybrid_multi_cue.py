"""
Multi-cue identity evidence (src/identity/hybrid/cues): roster, jersey number, printed name,
shoes, fusion, the keyframe pass, resolver integration and safeguards.

Everything here is SYNTHETIC: generated images and videos, scripted fake providers, test
rosters. Nothing is a human label and nothing touches production configuration or stores.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import tempfile
from collections import Counter

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _runner import main                                                 # noqa: E402
import test_hybrid_identity as T                                         # noqa: E402
from src.identity.hybrid import config as HC                             # noqa: E402
from src.identity.hybrid import crossings as CX                          # noqa: E402
from src.identity.hybrid import resolver as R                            # noqa: E402
from src.identity.hybrid.cues import common as C                         # noqa: E402
from src.identity.hybrid.cues import diagnostics as D                    # noqa: E402
from src.identity.hybrid.cues import extract as X                        # noqa: E402
from src.identity.hybrid.cues import fusion as F                         # noqa: E402
from src.identity.hybrid.cues import roster as RO                        # noqa: E402
from src.identity.hybrid.cues import shoes as SH                         # noqa: E402
from src.identity.hybrid.cues import text as TX                          # noqa: E402

raises = T.raises


def mc_cfg(**over):
    base = {"enabled": True, "jersey_number": {"enabled": True},
            "player_name": {"enabled": True}, "shoes": {"enabled": True}}
    for k, v in over.items():
        base[k] = dict(base.get(k) or {}, **v) if isinstance(v, dict) else v
    return HC.multi_cue_config(base, "benchmark")


def roster_doc(verified=True, dup=False):
    v = {"verification_status": "VERIFIED", "verified_by": "TEST", "verified_at": "2026-01-01"} \
        if verified else {"verification_status": "UNVERIFIED"}
    return {"schema": RO.SCHEMA, "match_id": "test_match",
            "teams": [{"team_id": "A"}, {"team_id": "B"}],
            "players": [dict(v, roster_player_id="p_chandran", team_id="A",
                             display_name="TEST C", printed_name="CHANDRAN",
                             jersey_number="7", source="TEST"),
                        dict(v, roster_player_id="p_devaraj", team_id="A",
                             display_name="TEST D", printed_name="DEVARAJ",
                             jersey_number="7" if dup else "9", source="TEST")]}


def read(frame, cue, value, tid=1, state=C.MEASURED, facing="BACK", cov=0.0):
    return {"cue": cue, "frame": frame, "track_id": tid, "state": state,
            "value": value if state == C.MEASURED else None, "raw": value,
            "provider": "fake", "crop": {"sha256": f"s{frame}", "bbox": [0, 0, 1, 1]},
            "quality": {"facing": facing, "coverage": cov, "h": 200}}


NCFG = dict(HC.DEFAULTS["multi_cue"]["jersey_number"], max_overlap=0.1)
MCFG = dict(HC.DEFAULTS["multi_cue"]["player_name"], max_overlap=0.1)


# ================================================================ roster
def test_01_roster_verifies_readings_never_supplies_them():
    r = RO.Roster(roster_doc())
    assert r.match_number("7")["status"] == RO.VERIFIED_UNIQUE
    assert r.match_number("07")["players"] == ["p_chandran"]
    assert r.match_number("42")["status"] == RO.NOT_IN_ROSTER
    assert r.match_number("abc")["status"] == RO.INVALID_VALUE
    assert r.match_name("chandran")["players"] == ["p_chandran"]
    assert r.match_name("KSHANDRAN")["status"] in (RO.VERIFIED_UNIQUE, RO.NOT_IN_ROSTER)
    assert RO.Roster(roster_doc(dup=True)).match_number("7")["status"] == RO.MULTIPLE
    assert RO.Roster(roster_doc(False)).match_number("9")["status"] == RO.UNVERIFIED_UNIQUE
    bad = roster_doc()
    bad["players"][0].pop("verified_by")
    raises(RO.RosterError, RO.Roster, bad)
    bad = roster_doc()
    bad["players"][1]["roster_player_id"] = "p_chandran"
    raises(RO.RosterError, RO.Roster, bad)
    bad = roster_doc()
    bad["players"][0]["team_id"] = "Z"
    raises(RO.RosterError, RO.Roster, bad)
    # audit: an amendment is a new version and the old one is kept in history
    new = r.amend(dict(roster_doc(), players=roster_doc()["players"][:1]), "TEST", "drop D")
    r2 = RO.Roster(new)
    assert r2.version != r.version and r2.doc["history"][-1]["version_sha256"] == r.version
    raises(RO.RosterError, r.amend, roster_doc(), "", "")
    tmp = tempfile.mkdtemp()
    try:
        assert RO.load("nothing_here", tmp) is None
        with open(os.path.join(tmp, "broken.json"), "w") as fh:
            json.dump({"schema": "x"}, fh)
        raises(RO.RosterError, RO.load, "broken", tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ================================================================ jersey number / name
def test_02_adjacent_frames_are_one_view_not_a_consensus():
    burst = [read(f, TX.NUMBER, "7") for f in range(100, 110, 2)]
    e = TX.aggregate(burst, TX.NUMBER, NCFG)
    assert e["state"] == C.AMBIGUOUS and e["views"] == 1, e
    spread = [read(f, TX.NUMBER, "7") for f in (100, 140, 180)]
    e = TX.aggregate(spread, TX.NUMBER, NCFG, RO.Roster(roster_doc()))
    assert e["state"] == C.MEASURED and e["views"] == 3
    assert e["roster_status"] == RO.VERIFIED_UNIQUE and e["roster_players"] == ["p_chandran"]
    # a read every 25 frames for 300 frames is many views, never one chained view
    assert len(C.views([{"frame": f} for f in range(0, 300, 25)], 30)) >= 6


def test_03_contradictions_conflict_and_nothing_is_forced():
    reads = [read(f, TX.NUMBER, v) for f, v in ((0, "7"), (40, "7"), (80, "9"), (120, "9"))]
    e = TX.aggregate(reads, TX.NUMBER, NCFG)
    assert e["state"] == C.CONFLICT, e
    # unreadable stays unreadable, even with a one-player roster
    one = roster_doc()
    one["players"] = one["players"][:1]
    e = TX.aggregate([read(f, TX.NUMBER, None, state=C.NOT_DETECTED) for f in (0, 40)],
                     TX.NUMBER, NCFG, RO.Roster(one))
    assert e["state"] == C.NOT_DETECTED and e["value"] is None and not e["roster_players"]
    assert TX.aggregate([], TX.NUMBER, NCFG)["state"] == C.NOT_VISIBLE
    un = [read(f, TX.NUMBER, None, state=C.UNAVAILABLE) for f in (0, 40)]
    assert TX.aggregate(un, TX.NUMBER, NCFG)["state"] == C.UNAVAILABLE
    # numbers outside the valid range are refused, not read
    e = TX.aggregate([read(f, TX.NUMBER, "123") for f in (0, 40)], TX.NUMBER, NCFG)
    assert e["excluded"].get("invalid_number") == 2 and e["state"] == C.NOT_VISIBLE


def test_04_crop_association_guards_and_back_facing_names():
    reads = [read(f, TX.NAME, "CHANDRAN") for f in (0, 40, 80)]
    e = TX.aggregate(reads, TX.NAME, MCFG, guard_ranges=[(30, 90)])
    assert e["excluded"]["crossing_guard"] == 2 and e["state"] == C.AMBIGUOUS
    e = TX.aggregate([dict(r, quality=dict(r["quality"], coverage=0.5)) for r in reads],
                     TX.NAME, MCFG)
    assert e["excluded"]["overlapped_crop"] == 3 and e["state"] == C.NOT_VISIBLE
    e = TX.aggregate([read(f, TX.NAME, "CHANDRAN", facing="FRONT") for f in (0, 40)],
                     TX.NAME, MCFG)
    assert e["excluded"]["not_back_facing"] == 2
    e = TX.aggregate([read(0, TX.NAME, "CHANDRAN"), read(40, TX.NAME, "KCHANDRAN")],
                     TX.NAME, MCFG)
    assert e["state"] == C.MEASURED and e["value"] in ("CHANDRAN", "KCHANDRAN")


def test_05_number_and_name_agree_conflict_or_stand_alone():
    ro = RO.Roster(roster_doc())
    num = TX.aggregate([read(f, TX.NUMBER, "7") for f in (0, 40)], TX.NUMBER, NCFG, ro)
    nam = TX.aggregate([read(f, TX.NAME, "CHANDRAN") for f in (0, 40)], TX.NAME, MCFG, ro)
    ti = TX.text_identity(num, nam)
    assert ti["state"] == C.MEASURED and ti["roster_player"] == "p_chandran"
    assert "NUMBER_AND_NAME_AGREE" in ti["reasons"] and ti["roster_status"] == RO.VERIFIED_UNIQUE
    other = TX.aggregate([read(f, TX.NAME, "DEVARAJ") for f in (0, 40)], TX.NAME, MCFG, ro)
    assert TX.text_identity(num, other)["state"] == C.CONFLICT
    alone = TX.aggregate([read(f, TX.NAME, "DEVARAJ") for f in (0, 40)], TX.NAME, MCFG)
    ti = TX.text_identity({"state": C.NOT_DETECTED}, alone)
    assert ti["key"] == "player_name:DEVARAJ" and ti["roster_status"] == RO.NO_ROSTER


# ================================================================ shoes
def _scene(shoe_bgr=(0, 220, 255), cast=(1.0, 1.0, 1.0), floor=(120, 120, 120), seed=0):
    rng = np.random.default_rng(seed)
    img = np.clip(np.full((400, 400, 3), floor, np.float64) +
                  rng.normal(0, 6, (400, 400, 3)), 0, 255)
    box = [150, 100, 230, 300]
    img[100:270, 150:230] = (200, 60, 40)                      # shirt and shorts
    for ax in (170, 210):
        img[270:288, ax - 4:ax + 4] = (90, 120, 170)           # legs
        img[286:298, ax - 8:ax + 8] = shoe_bgr                 # shoes around the ankles
    img = np.clip(img * np.array(cast), 0, 255).astype(np.uint8)
    legs = (None, None, None, None, (170.0, 290.0), (210.0, 290.0))
    return img, box, legs


SCFG = dict(HC.DEFAULTS["multi_cue"]["shoes"])


def test_06_shoe_colour_is_normalised_measured_and_refused_when_unreliable():
    img, box, legs = _scene()
    a = SH.describe(img, box, legs, [], SCFG)
    assert a["state"] == C.MEASURED and set(a["sides"]) == {"left", "right"}, a
    warm, _, _ = _scene(cast=(0.8, 1.0, 1.25))
    b = SH.describe(warm, box, legs, [], SCFG)
    green, _, _ = _scene(shoe_bgr=(40, 200, 40), seed=1)
    c = SH.describe(green, box, legs, [], SCFG)
    h = lambda d: d["sides"]["left"]["chroma_hist"]                # noqa: E731
    assert SH.similarity(h(a), h(b)) > SH.similarity(h(a), h(c)), \
        (SH.similarity(h(a), h(b)), SH.similarity(h(a), h(c)))
    assert SH.describe(img, box, None, [], SCFG)["state"] == C.NOT_VISIBLE
    near = SH.describe(img, box, legs, [[160, 280, 220, 310]], SCFG)
    assert all(s.get("why") == "OVERLAPS_ANOTHER_PERSON" for s in near["sides"].values())
    tiny = SH.describe(img, box, legs, [], dict(SCFG, min_patch_px=40))
    assert all(s.get("why") == "TOO_SMALL" for s in tiny["sides"].values())
    floorish, _, _ = _scene(shoe_bgr=(120, 120, 120))
    fl = SH.describe(floorish, box, legs, [], SCFG)
    assert fl["state"] == C.LOW_QUALITY and \
        any(s.get("why") in ("MOSTLY_FLOOR", "BLURRED") for s in fl["sides"].values())
    assert SH.describe(None, box, legs, [], SCFG)["state"] == C.LOW_QUALITY
    one = SH.aggregate([{"frame": 0, "shoe": a}], dict(SCFG))
    assert one["state"] == C.AMBIGUOUS                          # one view never suffices
    many = SH.aggregate([{"frame": f, "shoe": a} for f in (0, 40, 80)], dict(SCFG))
    assert many["state"] == C.MEASURED and many["left_right_similarity"] > 0.5


# ================================================================ fusion
EV = {"event_id": "X1-2@100-120", "tracks": [1, 2], "frames": [100, 120],
      "track_segments": {"1": {"before": "T1.0", "after": "T1.0"},
                         "2": {"before": "T2.0", "after": "T2.0"}}}
SEGS = {"T1.0": {"track_id": 1, "frames": [0, 299]}, "T2.0": {"track_id": 2, "frames": [0, 299]}}
BEFORE, AFTER = (0, 40, 80), (140, 180, 220)


def _index(names, shoes=None):
    reads = []
    for (tid, side), nm in names.items():
        for f in (BEFORE if side == "b" else AFTER):
            if nm:
                reads.append(read(f, TX.NAME, nm, tid=tid))
    sh = []
    for (tid, side), col in (shoes or {}).items():
        img, box, legs = _scene(shoe_bgr=col)
        d = SH.describe(img, box, legs, [], SCFG)
        for f in (BEFORE if side == "b" else AFTER):
            sh.append({"frame": f, "track_id": tid, "shoe": d})
    return {"reads": reads, "shoes": sh, "segments": SEGS}


def _decide(names, shoes=None, roster=None, **cfg_over):
    cfg = mc_cfg(fusion=dict({"require_roster": False}, **cfg_over))
    return F.event_decision(EV, F.Evidence(_index(names, shoes), [EV], cfg, roster))


def test_07_fusion_proposes_from_text_and_abstains_otherwise():
    cont = {(1, "b"): "CHANDRAN", (1, "a"): "CHANDRAN", (2, "b"): "DEVARAJ", (2, "a"): "DEVARAJ"}
    swap = {(1, "b"): "CHANDRAN", (1, "a"): "DEVARAJ", (2, "b"): "DEVARAJ", (2, "a"): "CHANDRAN"}
    d = _decide(cont)
    assert d["proposal"] == "CONTINUE" and d["decidable"], d
    assert _decide(swap)["proposal"] == "SWAP"
    shared = {k: "INDIA" for k in cont}
    d = _decide(shared)
    assert not d["decidable"] and "NON_IDENTIFYING_TEXT" in d["reasons"]
    d = _decide({**cont, (2, "a"): None})
    assert not d["decidable"] and "TEXT_NOT_ON_ALL_SIDES" in d["reasons"]
    d = _decide({**cont, (2, "a"): "CHANDRAN"})
    assert not d["decidable"]
    # the roster requirement: without a verified roster, a proposal is only "supported"
    cfg = mc_cfg()
    d = F.event_decision(EV, F.Evidence(_index(cont), [EV], cfg, None))
    assert d["status"] == "SUPPORTED_NOT_ROSTER_VERIFIED" and not d["decidable"]
    d = F.event_decision(EV, F.Evidence(_index(cont), [EV], cfg, RO.Roster(roster_doc())))
    assert d["decidable"] and d["roster_verified"]
    d = F.event_decision(EV, F.Evidence(_index(cont), [EV], cfg,
                                        RO.Roster(roster_doc(False))))
    assert not d["decidable"]


def test_08_shoes_support_or_contradict_never_decide():
    cont = {(1, "b"): "CHANDRAN", (1, "a"): "CHANDRAN", (2, "b"): "DEVARAJ", (2, "a"): "DEVARAJ"}
    Y, G = (0, 220, 255), (40, 200, 40)
    agree = {(1, "b"): Y, (1, "a"): Y, (2, "b"): G, (2, "a"): G}
    against = {(1, "b"): Y, (1, "a"): G, (2, "b"): G, (2, "a"): Y}
    d = _decide(cont, agree)
    assert d["decidable"] and any(s["cue"] == "shoes" for s in d["supporting"]), d
    d = _decide(cont, against)
    assert d["status"] == F.CONTRADICTED and not d["decidable"], d
    # shoes alone (no text) never decide
    d = _decide({k: None for k in cont}, against)
    assert d["proposal"] is None and not d["decidable"]
    # teammates in identical shoes: uninformative, neither support nor contradiction
    d = _decide(cont, {k: Y for k in agree})
    assert d["decidable"] and "SHOES_UNINFORMATIVE_TEAMMATES_ALIKE" in d["reasons"]


def test_09_cut_links_are_proposed_and_merges_are_questioned_never_applied():
    cfg = mc_cfg(fusion={"require_roster": False})
    segs = {"T1.0": {"track_id": 1, "frames": [0, 99]}, "T3.0": {"track_id": 3, "frames": [110, 299]},
            "T2.0": {"track_id": 2, "frames": [0, 299]}}
    reads = [read(f, TX.NAME, "CHANDRAN", tid=1) for f in (0, 40, 80)] + \
        [read(f, TX.NAME, "CHANDRAN", tid=3) for f in (120, 160)] + \
        [read(f, TX.NAME, "DEVARAJ", tid=2) for f in (0, 40, 160, 200)]
    E = F.Evidence({"reads": reads, "shoes": [], "segments": segs}, [], cfg)
    links = F.cut_links(E, [105], 300)
    assert [l_["key"] for l_ in links] == ["player_name:CHANDRAN"]
    assert links[0]["status"] == "LINK_PROPOSED_NOT_APPLIED"
    decs = [{"identity_segment_id": "T1.0/I0", "track_segment_id": "T1.0", "player_id": "P1",
             "frame_start": 0, "frame_end": 99},
            {"identity_segment_id": "T2.0/I0", "track_segment_id": "T2.0", "player_id": "P1",
             "frame_start": 0, "frame_end": 299}]
    chk = F.identity_checks(decs, E)
    assert chk and chk[0]["status"] == "POSSIBLE_FALSE_MERGE", chk


# ================================================================ keyframe pass + resolver
SHIRT = {"C": (40, 40, 220), "D": (220, 60, 40)}        # BGR: C red, D blue
SHOE = {"C": (0, 220, 255), "D": (40, 200, 40)}
NAMES = {"C": "CHANDRAN", "D": "DEVARAJ"}


class FakeOCR:
    """Scripted stand-in for an OCR provider: reads the shirt colour of the crop."""
    name, status = "fake_ocr", "APPROVED"

    def __init__(self, fail=False):
        self.stats, self.fail, self.calls = Counter(), fail, 0

    def available(self):
        return True

    def read_jpeg(self, jpeg):
        import cv2
        self.calls += 1
        if self.fail:
            raise TimeoutError("scripted timeout")
        img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        b, g, r = img.reshape(-1, 3).mean(axis=0)
        nm = NAMES["C"] if r > b + 40 else NAMES["D"] if b > r + 40 else None
        return {"state": C.MEASURED if nm else C.NOT_DETECTED, "name": nm, "number": None,
                "confidence": None, "raw": nm}


def _world(swap=True):
    m, person = T.crossing(swap=swap)
    for tid, obs in m.tracks.items():
        for o in obs:
            x1, y1, x2, y2 = o.bbox
            w, h = x2 - x1, y2 - y1
            o.facing = "BACK"
            o.legs = ((x1 + .35 * w, y1 + .55 * h), (x1 + .65 * w, y1 + .55 * h),
                      (x1 + .35 * w, y1 + .75 * h), (x1 + .65 * w, y1 + .75 * h),
                      (x1 + .35 * w, y1 + .90 * h), (x1 + .65 * w, y1 + .90 * h))
    return m, person


def _video(m, person, path):
    import cv2
    n = max(o.frame for obs in m.tracks.values() for o in obs) + 1
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), 30.0, (720, 576))
    rng = np.random.default_rng(0)
    by_f = {}
    for tid, obs in m.tracks.items():
        for o in obs:
            by_f.setdefault(o.frame, []).append((tid, o))
    for f in range(n):
        img = np.clip(np.full((576, 720, 3), 120.0) + rng.normal(0, 6, (576, 720, 3)), 0, 255)
        for tid, o in by_f.get(f, []):
            p = person(tid, f)
            x1, y1, x2, y2 = [int(v) for v in o.bbox]
            img[y1:y2, x1:x2] = (90, 90, 90)
            h = y2 - y1
            img[y1 + int(.05 * h):y1 + int(.6 * h), x1:x2] = SHIRT[p]
            for lx in (o.legs[4][0], o.legs[5][0]):
                ay = int(o.legs[4][1])
                img[ay - 2:ay + 6, int(lx) - 7:int(lx) + 7] = SHOE[p]
        vw.write(img.astype(np.uint8))
    vw.release()
    return path


def _cue_cfg(**over):
    return mc_cfg(keyframes={"min_height_px": 100.0, "min_sharpness": 0.0},
                  budget={"max_reads_per_track_segment": 20},
                  shoes={"min_patch_px": 6, "min_sharpness": 0.0}, **over)


def test_10_the_keyframe_pass_reads_selectively_and_never_raises():
    m, person = _world()
    tmp = tempfile.mkdtemp(prefix="mc_test_")
    try:
        video = _video(m, person, os.path.join(tmp, "v.avi"))
        res = R.HybridIdentityResolver(T.CFG, T.BASE)
        doc0, f0 = res.finalize(m, [])
        cfg = _cue_cfg()
        ocr = FakeOCR()
        idx = X.extract(m, f0, video, cfg, provider=ocr, purpose="benchmark")
        assert idx["status"] == "OK", idx["status"]
        # every planned text keyframe is accounted for (two reads each: number and name),
        # capped at max_reads_per_track_segment per segment (two segments here); a crop
        # outside the frame is recorded NOT_VISIBLE and costs no provider call
        n = idx["counts"]["text_keyframes"]
        assert 0 < n <= 2 * 20 and len(idx["reads"]) == 2 * n, (n, len(idx["reads"]))
        outside = sum(1 for r in idx["reads"] if r.get("raw") == "CROP_OUTSIDE_FRAME") // 2
        assert ocr.calls == n - outside, (ocr.calls, n, outside)
        assert all(r["crop"]["sha256"] and r["crop"]["bbox"] for r in idx["reads"]
                   if r.get("raw") != "CROP_OUTSIDE_FRAME")
        assert not any("png" in r or "jpeg" in r for r in idx["reads"])        # no raw crops
        assert any(s["shoe"]["state"] == C.MEASURED for s in idx["shoes"])
        # failure is a state: a provider error is UNAVAILABLE (never NOT_DETECTED)
        bad = X.extract(m, f0, video, cfg, provider=FakeOCR(fail=True), purpose="benchmark")
        inside = [r for r in bad["reads"] if r.get("raw") != "CROP_OUTSIDE_FRAME"]
        assert inside and all(r["state"] == C.UNAVAILABLE and r.get("why") == "PROVIDER_ERROR"
                              for r in inside)
        assert X.extract(m, f0, None, cfg, provider=ocr)["status"] == "NO_VIDEO"
        broken = os.path.join(tmp, "broken.avi")
        open(broken, "wb").write(b"not a video")
        assert X.extract(m, f0, broken, cfg, provider=ocr)["status"] in (
            "VIDEO_UNREADABLE", "DECODE_STOPPED_EARLY")
        t = iter(range(0, 10 ** 6, 1000))
        over = X.extract(m, f0, video, dict(cfg, budget=dict(cfg["budget"],
                                                             max_seconds_per_video=0.5)),
                         provider=FakeOCR(), purpose="benchmark", clock=lambda: next(t))
        assert any(r.get("raw") == "BUDGET" and r["state"] == C.UNAVAILABLE
                   for r in over["reads"])
        # no provider: text is UNAVAILABLE, shoes still measured
        none = X.extract(m, f0, video, cfg, provider=None,
                         provider_status={"status": C.UNAVAILABLE, "why": "not approved"})
        assert all(r["state"] == C.UNAVAILABLE for r in none["reads"]
                   if r.get("raw") != "CROP_OUTSIDE_FRAME")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _resolve_with(m, video, cfg, purpose, statements=(), roster=None, index=None):
    res = R.HybridIdentityResolver(T.CFG, T.BASE)
    base0 = res.finalize(m, [])
    idx = index or X.extract(m, base0[1], video, cfg, provider=FakeOCR(), purpose=purpose)
    return res.resolve(m, video_id="syn", base0=base0, statements=statements,
                       cues={"index": idx, "cfg": cfg, "purpose": purpose,
                             "roster": roster})["hybrid"], idx


def test_11_resolver_applies_cue_proposals_only_when_allowed_and_users_win():
    m, person = _world(swap=True)
    tmp = tempfile.mkdtemp(prefix="mc_test_")
    try:
        video = _video(m, person, os.path.join(tmp, "v.avi"))
        plain = R.HybridIdentityResolver(T.CFG, T.BASE).resolve(m, video_id="syn")["hybrid"]
        # cues computed but not allowed to act: decisions identical to no cues at all
        cfg = _cue_cfg()
        h, idx = _resolve_with(m, video, cfg, "benchmark")
        assert h["decisions_sha256"] == plain["decisions_sha256"]
        ev = h["multi_cue"]["events"]["X1-2@133-166"]
        assert ev["proposal"] == "SWAP" and ev["status"] == "SUPPORTED_NOT_ROSTER_VERIFIED", ev
        assert not h["multi_cue"]["applied"]
        # benchmark, roster requirement off, application on: the swap is applied
        cfg2 = _cue_cfg(fusion={"apply_to_crossings": True, "require_roster": False})
        h2, _ = _resolve_with(m, video, cfg2, "benchmark", index=idx)
        assert h2["multi_cue"]["applied"] == ["X1-2@133-166"]
        e = next(x for x in h2["crossing_events"] if x["event_id"] == "X1-2@133-166")
        assert e["outcome"] == CX.DIFFERENT and e.get("outcome_source") == "MULTI_CUE", e
        assert not T.merged(h2, person)
        # identity purpose without a calibration: never applied, whatever the cues say
        cfg3 = copy.deepcopy(cfg2)
        h3, _ = _resolve_with(m, video, cfg3, "identity", index=idx)
        assert not h3["multi_cue"]["applied"] and \
            "no calibration" in h3["multi_cue"]["apply_why"]
        # a user's crossing verdict wins over the cue proposal
        st = [{"statement_id": "s1", "identity_segment_id": "X1-2@133-166", "me": 1, "seq": 1}]
        h4, _ = _resolve_with(m, video, cfg2, "benchmark", statements=st, index=idx)
        e = next(x for x in h4["crossing_events"] if x["event_id"] == "X1-2@133-166")
        assert e["outcome"] == CX.SAME and e.get("outcome_source") == "USER_CROSSING", e
        # a stale index (another segmentation) is refused and changes nothing
        stale = dict(idx, source_digest="0" * 64)
        h5, _ = _resolve_with(m, video, cfg2, "benchmark", index=stale)
        assert h5["multi_cue"]["status"] == "STALE_INDEX" and not h5["multi_cue"]["applied"]
        assert h5["decisions_sha256"] == plain["decisions_sha256"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_12_every_decision_has_a_diagnostic_record_without_raw_crops():
    m, person = _world(swap=True)
    tmp = tempfile.mkdtemp(prefix="mc_test_")
    try:
        video = _video(m, person, os.path.join(tmp, "v.avi"))
        h, _ = _resolve_with(m, video, _cue_cfg(), "benchmark")
        diag = h["multi_cue"]["diagnostics"]
        assert len(diag) == len(h["decisions"]) and diag
        need = {"identity_segment_id", "track_segment_id", "candidate_player_id",
                "jersey_number", "player_name", "shoes", "supporting_cues",
                "contradicting_cues", "evidence_frames", "roster_version",
                "calibration_status", "decision_status", "resolver_version", "config_sha256",
                "reason_codes"}
        for r in diag:
            assert need <= set(r), need - set(r)
            assert r["decision_status"] in (D.AUTOMATIC, D.HUMAN_CONFIRMED, D.UNRESOLVED)
        blob = json.dumps(h["multi_cue"])
        assert "png" not in blob and "jpeg" not in blob.lower()
        # telemetry never carries a read name (personal data)
        from src.identity.hybrid import telemetry as TM
        snap = json.dumps({"r": TM.log_resolution(h), "s": TM.snapshot()}, default=str)
        assert "CHANDRAN" not in snap and "DEVARAJ" not in snap
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_13_providers_are_gated_and_local_only():
    cfg = mc_cfg(text_provider="qwen3_vl_8b_ollama")
    p, st = X.provider_for(cfg, "identity")
    assert p is None and st["status"] == C.UNAVAILABLE                  # not approved
    assert X.provider_for(mc_cfg(), "identity")[0] is None              # none configured
    p, st = X.provider_for(mc_cfg(text_provider="no_such_provider"), "benchmark")
    assert p is None
    # a provider whose endpoint is not this machine is refused even when usable
    from src.identity import player_identity_v6_evidence as V6E
    real = V6E.make_jersey

    class Remote:
        url, status, reason = "http://example.com:11434", "APPROVED", None

        def available(self):
            return True
    try:
        V6E.make_jersey = lambda name, purpose="identity": Remote()
        p, st = X.provider_for(mc_cfg(text_provider="anything"), "identity")
        assert p is None and "not local" in st["why"]
    finally:
        V6E.make_jersey = real


def test_14_configuration_and_production_isolation():
    prod = HC.load(os.path.join(ROOT, "config", "hybrid_identity.yaml"))
    assert prod["multi_cue"]["enabled"] is False and HC.effective_rollout(prod)[0] == HC.OFF
    for c in ("jersey_number", "player_name", "shoes"):
        assert prod["multi_cue"][c]["enabled"] is False
    assert prod["multi_cue"]["fusion"]["apply_to_crossings"] is False
    for over in ({"jersey_number": {"min_views": 1}}, {"text_region": "anywhere"},
                 {"fusion": {"require_roster": False}},
                 {"fusion": {"apply_to_crossings": True}}, {"bogus": 1}):
        raises(HC.HybridConfigError, HC.multi_cue_config, over, "identity")
    raises(HC.HybridConfigError, HC.multi_cue_config, {}, "production")
    # each cue can be switched off on its own
    cfg = mc_cfg(shoes={"enabled": False})
    E = F.Evidence(_index({(1, "b"): "CHANDRAN"}), [EV], cfg)
    assert E.at(1, 0, 99)["shoes"]["state"] == C.UNAVAILABLE
    # the production hook stays off whatever the multi-cue section says
    from src.identity.hybrid import shadow as SHD
    over = copy.deepcopy(prod)
    over["multi_cue"]["enabled"] = True
    assert SHD.after_identity({"jsonl": "never-read.jsonl"}, over) is None


def test_15_the_diagnostics_page_explains_and_changes_nothing():
    from streamlit.testing.v1 import AppTest
    m, person = _world(swap=True)
    tmp = tempfile.mkdtemp(prefix="mc_diag_")
    try:
        video = _video(m, person, os.path.join(tmp, "v.avi"))
        h, _ = _resolve_with(m, video, _cue_cfg(), "benchmark")
        with open(os.path.join(tmp, "syn.fake.json"), "w", encoding="utf-8") as fh:
            json.dump({"clip": "syn", "provider": "fake", "note": "SYNTHETIC",
                       "resolver_version": h["resolver_version"],
                       "multi_cue": h["multi_cue"]}, fh, default=str)
        script = f"""
import sys
sys.path.insert(0, {ROOT!r})
from streamlit_app.dashboard.views import identity_diagnostics as V
V.DIAG_DIR = {tmp!r}
V.render({{}})
"""
        at = AppTest.from_string(script, default_timeout=120).run()
        assert not at.exception, at.exception
        text = " ".join(x.value for x in at.subheader)
        assert "Crossings" in text and "Decisions" in text, text
        assert len(at.dataframe) >= 2
        assert not at.button                       # nothing on this page acts
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_16_reads_are_planned_where_crossing_decisions_need_them():
    m, person = _world(swap=True)
    res = R.HybridIdentityResolver(T.CFG, T.BASE)
    doc0, f0 = res.finalize(m, [])
    events = res.crossing_events("syn", doc0, f0)
    cfg = mc_cfg(keyframes={"min_height_px": 100.0, "min_sharpness": 0.0},
                 budget={"max_reads_per_track_segment": 1, "reads_per_crossing_side": 3,
                         "crossing_window_frames": 120})
    without = X.plan(m, f0, cfg)
    with_ev = X.plan(m, f0, cfg, events)
    n0 = sum(len(v) for v in without["text"].values())
    n1 = sum(len(v) for v in with_ev["text"].values())
    assert n1 > n0, (n0, n1)
    g = cfg["association"]["crossing_guard_frames"]
    for ev in events:
        e0, e1 = ev["frames"]
        for tid in ev["tracks"]:
            frames = sorted(f for f, v in with_ev["text"].items() for t, _o, _c in v if t == tid)
            assert any(e0 - g - 120 <= f < e0 - g for f in frames), (tid, frames)
            assert any(e1 + g < f <= e1 + g + 120 for f in frames), (tid, frames)
    raises(HC.HybridConfigError, HC.multi_cue_config,
           {"budget": {"reads_per_crossing_side": -1}}, "benchmark")


def test_17_a_persons_answer_wins_and_the_conflict_is_kept_for_review():
    m, person = _world(swap=True)
    tmp = tempfile.mkdtemp(prefix="mc_test_")
    try:
        video = _video(m, person, os.path.join(tmp, "v.avi"))
        cfg = _cue_cfg(fusion={"apply_to_crossings": True, "require_roster": False})
        st = [{"statement_id": "s1", "identity_segment_id": "X1-2@133-166", "me": 1, "seq": 1}]
        h, _ = _resolve_with(m, video, cfg, "benchmark", statements=st)
        conf = h["multi_cue"]["user_cue_conflicts"]
        assert conf == [{"event_id": "X1-2@133-166", "user_outcome": "CONTINUE",
                         "cue_proposal": "SWAP", "statement_id": "s1", "applied": "USER",
                         "status": "REVIEW"}], conf
        assert h["multi_cue"]["fusion_rules_version"] == F.FUSION_RULES_VERSION
        d = h["multi_cue"]["diagnostics"]
        assert all(r["fusion_rules_version"] == F.FUSION_RULES_VERSION for r in d)
        crops = [c for r in d for c in r["evidence_crops"]]
        assert crops and all(c["crop_sha256"] and c["bbox"] and "frame" in c for c in crops)
        groups = d[0]["correlated_evidence_groups"]
        assert any(g["group"] == "printed_text" for g in groups)
        # agreeing answers are not conflicts
        st2 = [dict(st[0], me=0)]
        h2, _ = _resolve_with(m, video, cfg, "benchmark", statements=st2)
        assert h2["multi_cue"]["user_cue_conflicts"] == []
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_18_the_diagnostics_page_never_shows_read_names():
    from streamlit.testing.v1 import AppTest
    m, person = _world(swap=True)
    tmp = tempfile.mkdtemp(prefix="mc_diag_")
    try:
        video = _video(m, person, os.path.join(tmp, "v.avi"))
        cfg = _cue_cfg(fusion={"apply_to_crossings": True, "require_roster": False})
        st = [{"statement_id": "s1", "identity_segment_id": "X1-2@133-166", "me": 1, "seq": 1}]
        h, _ = _resolve_with(m, video, cfg, "benchmark", statements=st)
        with open(os.path.join(tmp, "syn.fake.json"), "w", encoding="utf-8") as fh:
            json.dump({"clip": "syn", "provider": "fake", "note": "SYNTHETIC",
                       "multi_cue": h["multi_cue"]}, fh, default=str)
        script = f"""
import sys
sys.path.insert(0, {ROOT!r})
from streamlit_app.dashboard.views import identity_diagnostics as V
V.DIAG_DIR = {tmp!r}
V.render({{}})
"""
        at = AppTest.from_string(script, default_timeout=120).run()
        assert not at.exception, at.exception
        shown = json.dumps([[str(x) for x in df.value.values.tolist()] for df in at.dataframe]
                           + [x.value for x in at.markdown] + [x.value for x in at.caption])
        for nm in NAMES.values():
            assert nm not in shown, nm
        assert "text#" in shown or "player_name#" in shown
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main(globals(), "hybrid_multi_cue")
