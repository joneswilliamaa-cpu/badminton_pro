"""
Policy v4 controlled ablation (brief section 6).

    python scripts/hybrid_resolution_ablation.py

Every arm runs on the same frozen data (one load per clip), the same labelled-clip manifest and
the same scoring code (persistent_identity_benchmark.score_doc + the extras below). Every label
is MODEL-MADE, and the "user" in assisted arms is SIMULATED from those labels: assisted arms
measure the MECHANISM (questions, coverage recovered, mistakes made), never human performance.
The final-test clip is never read.

ARMS
  1  A_legacy            production (v1)
  2  B_V5_1              V5.1
  3  C_V6P               V6-P
  4a H_v2                hybrid without any crossing rule (policy v2)
  4  H_v3                the hybrid shipped before this work: same-half unverified crossings
                         split, jump carries withheld; user-identity questions only
  5  H_jump_only         hybrid with the jump rule only
  6  H_all_crossings     every unverified crossing on a confirmed row split (v3 first design)
  7  H_v4_evidence       calibrated evidence-based resolution, cross-fitted per source video.
                         No fold met the pre-registered threshold rule
                         (crossing_calibration.json), so there is no model: the arm is v4's
                         automatic stage without evidence decisions and must equal H_v3
  7x H_v4_exploratory_*  EXPLORATORY, UNCALIBRATED, NOT ELIGIBLE FOR ANY RELEASE: equal weights
                         on the clip's own standardized crossing statistics (label-free), threshold
                         0 ("sign") or 2 ("2sigma"); shows what trusting the evidence would buy
                         and cost
  8  *_assisted_3 / _unbounded   simulated confirmation (budget 3 / until nothing is left):
                         H_v3 (user-identity questions) and H_v4 (+ continuity / crossing
                         questions about anyone)
  9  H_v4_provider       an APPROVED ReID / jersey provider: NOT AVAILABLE (none approved);
                         9x = 7x sign with the benchmark-only embedding channel added

PER CLIP AND ARM: IDF1 / IDP / IDR, coverage, false merges (same-team / cross-team), false
splits, identity switches, fragmentation, unresolved share, wrong-person share of identified
observations (each predicted identity's majority person; a split is not a wrong person), the
scenario breakdowns (same kit, post cut, occlusion), and track-clustered bootstrap 95 %
intervals (1,000 resamples of tracks) for coverage and the wrong-person share. Assisted arms add
questions asked, coverage recovered per question, wrong identities after confirmation,
previously-correct-now-wrong observations and poisoned gallery entries.

Writes outputs/hybrid_identity/resolution/ablation.json.
"""
from __future__ import annotations

import collections
import hashlib
import importlib.util
import json
import os
import random
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                          # noqa: E402
from src.identity.hybrid import config as HC                            # noqa: E402
from src.identity.hybrid import crossing_evidence as CE                 # noqa: E402
from src.identity.hybrid import resolver as R                           # noqa: E402

OUT = os.path.join(ROOT, "outputs", "hybrid_identity", "resolution", "ablation.json")
CALIB = os.path.join(ROOT, "outputs", "hybrid_identity", "resolution", "crossing_calibration.json")
PREREG = os.path.join(ROOT, "outputs", "hybrid_identity", "resolution", "PREREGISTRATION.json")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


HBM = _load("hybrid_identity_benchmark")
PB, B5, B6, BENCH = HBM.PB, HBM.B5, HBM.B6, HBM.BENCH
BASE = {"enabled": True, "rollout": "shadow"}


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def cfg_of(arm):
    off_q = {"verdict_questions": False}
    over = {
        "H_v2": {"policy": {"segment_boundaries": {"enabled": False}},
                 "questions": dict(off_q, ask_when_no_player_is_automatic=False)},
        "H_v3": {"questions": off_q},
        "H_jump_only": {"policy": {"segment_boundaries": {"unverified_crossings": False}},
                        "questions": off_q},
        "H_all_crossings": {"policy": {"segment_boundaries": {"same_half_only": False,
                                                              "confirmed_rows_only": True}},
                            "questions": off_q},
        "H_v4": {},
    }[arm]
    return HC.load(override=dict(BASE, **over))


def exploratory_model(events, channels, threshold):
    """EXPLORATORY ONLY: equal weights on this clip's standardized statistics."""
    scales = {}
    for c in channels:
        v = [e["statistic"][c] for e in events if e["statistic"].get(c) is not None]
        scales[c] = float(np.std(np.concatenate([v, -np.array(v)]))) if len(v) >= 3 else 0.0
    w = {c: 1.0 for c in channels if scales[c] > 1e-9}
    return CE.CrossingModel(w, scales, threshold, {"exploratory": True, "calibrated": False})


def own_rows(doc, tab):
    res = PI.Resolution(doc)
    out = []
    for (f, t), (person, team, lvl, role) in tab.items():
        if lvl != "PERSON" or role != "PLAYER" or not person:
            continue
        out.append((t, person, res.player_id(t, f)))
    return out


def extra_metrics(rows, n_boot=1000, seed=0):
    def stats(sel):
        ident = [(p, q) for _, p, q in sel if q]
        maj = {}
        for q in {q for _, q in ident}:
            maj[q] = collections.Counter(p for p, qq in ident if qq == q).most_common(1)[0][0]
        wrong = sum(1 for p, q in ident if maj[q] != p)
        return (len(ident) / len(sel) if sel else None,
                wrong / len(ident) if ident else None)
    cov, wr = stats(rows)
    by_t = collections.defaultdict(list)
    for r in rows:
        by_t[r[0]].append(r)
    tids = sorted(by_t)
    rng = random.Random(seed)
    bc, bw = [], []
    for _ in range(n_boot if tids else 0):
        sel = [r for t in (rng.choice(tids) for _ in tids) for r in by_t[t]]
        c, w = stats(sel)
        if c is not None:
            bc.append(c)
        if w is not None:
            bw.append(w)

    def ci(v):
        return [round(float(np.percentile(v, 2.5)), 4),
                round(float(np.percentile(v, 97.5)), 4)] if v else None
    return {"coverage": None if cov is None else round(cov, 4), "coverage_ci95": ci(bc),
            "wrong_person_share": None if wr is None else round(wr, 4),
            "wrong_person_share_ci95": ci(bw), "tracks": len(tids),
            "unresolved_share": None if cov is None else round(1 - cov, 4)}


KEYS = ("IDF1", "IDP", "IDR", "coverage", "false_merges", "same_team_merges",
        "cross_team_merges", "false_splits", "id_switches", "fragmentation", "resolver_seconds")


def summarize(r, rows):
    out = {k: r.get(k) for k in KEYS}
    out["scenarios"] = {k: v for k, v in (r.get("scenarios") or {}).items()
                        if k in ("same_kit", "post_cut", "occlusion", "all")}
    out["merge_detail"] = r.get("false_merge_detail")
    out.update(extra_metrics(rows))
    return out


def run_clip(name, cfgs_pb):
    meta = B5.CLIPS[name]
    m, _info = B6.load(name)
    gt = json.load(open(os.path.join(B5.GT_DIR, meta["gt"]), encoding="utf-8"))
    tab = BENCH.gt_table(gt, m)
    events_cut = B5.cut_events(m)
    person = HBM.user_person(tab)
    arms = {}

    def score(doc, dt):
        return PB.score_doc(name, doc, m, gt, tab, events_cut, meta, dt)

    for arm, key in (("A_legacy", "A_legacy"), ("B_V5_1", "B_V5_1"), ("C_V6P", "D_V6P")):
        t0 = time.perf_counter()
        doc = m.fork(cfgs_pb[key]).finalize()
        arms[arm] = summarize(score(doc, time.perf_counter() - t0)[0], own_rows(doc, tab))
    base_section = PB.HB.raw_section()
    shared_base0 = None
    v4_events = None
    for arm in ("H_v2", "H_v3", "H_jump_only", "H_all_crossings", "H_v4"):
        hcfg = cfg_of(arm)
        res = R.HybridIdentityResolver(hcfg, base_section)
        if shared_base0 is None:
            shared_base0 = res.finalize(m, [])
        t0 = time.perf_counter()
        doc = res.resolve(m, video_id=name, base0=shared_base0)
        dt = time.perf_counter() - t0
        r_auto, rows_auto = score(doc, dt)
        rec = summarize(r_auto, own_rows(doc, tab))
        rec["crossing_model"] = doc["hybrid"].get("crossing_model")
        rec["crossing_outcomes"] = dict(collections.Counter(
            e["outcome"] for e in doc["hybrid"].get("crossing_events") or []))
        arms["H_v4_evidence" if arm == "H_v4" else arm] = rec
        if arm == "H_v4":
            v4_events = doc["hybrid"].get("crossing_events") or []
        for budget, tag in ((int(hcfg["questions"]["max_per_video"]), "assisted_3"),
                            (HBM.UNBOUNDED, "assisted_unbounded")):
            if arm not in ("H_v3", "H_v4"):
                continue
            t0 = time.perf_counter()
            d2, log, st = HBM.simulate(res, m, name, tab, person, budget, hcfg, shared_base0)
            r2, rows2 = score(d2, time.perf_counter() - t0)
            ex = HBM.hybrid_extras(d2, shared_base0[1], tab, gt, person, rows2, rows_auto, hcfg)
            rr = summarize(r2, own_rows(d2, tab))
            rr["questions"] = {"asked": len(log), "by_kind": dict(collections.Counter(
                x["kind"] for x in log)), "answers": dict(collections.Counter(
                    x["answer"] for x in log))}
            rr["hybrid"] = {k: ex.get(k) for k in ("user_coverage",
                                                   "wrong_identity_after_confirmation",
                                                   "previously_correct_now_wrong",
                                                   "gallery_poisoned", "gallery_admitted_auto")}
            gained = (rr["coverage"] or 0) - (rec["coverage"] or 0)
            rr["coverage_recovered_per_question"] = (round(gained / len(log), 4)
                                                     if log else None)
            arms[f"{arm}_{tag}"] = rr
    # exploratory arms (benchmark-only injection; never configurable)
    if v4_events:
        for tag, chans, thr in (("sign", CE.PRODUCTION_CHANNELS, 0.0),
                                ("2sigma", CE.PRODUCTION_CHANNELS, 2.0),
                                ("sign_with_benchmark_embedding", CE.CHANNELS, 0.0)):
            model = exploratory_model(v4_events, chans, thr)
            res = R.HybridIdentityResolver(cfg_of("H_v4"), base_section, crossing_model=model,
                                           crossing_channels=chans, crossing_model_status={
                                               "status": "EXPLORATORY_UNCALIBRATED_BENCHMARK_ONLY",
                                               "threshold": thr, "channels": list(chans)})
            t0 = time.perf_counter()
            doc = res.resolve(m, video_id=name, base0=shared_base0)
            rec = summarize(score(doc, time.perf_counter() - t0)[0], own_rows(doc, tab))
            rec["crossing_outcomes"] = dict(collections.Counter(
                e["outcome"] for e in doc["hybrid"].get("crossing_events") or []))
            key = ("H_v4_provider_x_" + tag) if "embedding" in tag else f"H_v4_exploratory_{tag}"
            arms[key] = rec
    arms["H_v4_provider"] = {"status": "NOT_AVAILABLE",
                             "why": "no person-ReID or jersey provider is owner-approved "
                                    "(config/player_identity_reid.yaml, "
                                    "config/player_identity_jersey.yaml)"}
    return {"role": PB.ROLES[name], "format": meta["format"],
            "frames": m.frames_ingested, "user_person": person, "arms": arms}


def main() -> int:
    PB.HB.check_gt_frozen()
    assert HBM.FINAL_TEST not in PB.LABELLED, "the final test is never read"
    calib = json.load(open(CALIB, encoding="utf-8"))
    out = {"schema": "hybrid_resolution_ablation/1",
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "labels": "MODEL_MADE",
           "simulated_user": True, "final_test_read": False,
           "code_fingerprint": HC.code_fingerprint(),
           "preregistration_sha256": sha(PREREG), "calibration_sha256": sha(CALIB),
           "evidence_resolution_enabled_by_calibration": calib["evidence_resolution_enabled"],
           "clips": {}}
    cfgs_pb = PB.configs()
    for name in PB.LABELLED:
        print(name, flush=True)
        out["clips"][name] = run_clip(name, cfgs_pb)
        for arm, r in out["clips"][name]["arms"].items():
            if "IDF1" in r:
                q = (r.get("questions") or {}).get("asked")
                print(f"  {arm:40s} IDF1 {r['IDF1']}  IDP {r['IDP']}  cov {r['coverage']}  "
                      f"FM {r['false_merges']} ({r['same_team_merges']})  FS {r['false_splits']}"
                      f"  wrong {r['wrong_person_share']}  q {q}", flush=True)
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8") as fh:
            json.dump(dict(out, status="PARTIAL"), fh, indent=1, default=str)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(dict(out, status="COMPLETE"), fh, indent=1, default=str)
    print("written", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
