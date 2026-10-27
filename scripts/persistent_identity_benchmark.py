"""
Persistent identity benchmark (brief sections 23, 25, 26) - every arm on identical frozen data.

    python scripts/persistent_identity_benchmark.py

ARMS
    A  legacy (production)                 E  persistent manager, automatic only (no answers)
    B  V5.1                                F  E + user confirmation (SIMULATED answers, below):
    C  V6 as shipped (no new model)           F1 / F2 / F4 / F8 = 1 / 2 / 4 / 8 answers per clip
    D  V6 + track purity (V6-P, no model)   G  E + ReID  (no APPROVED model: run evaluation-only
                                              with the registered candidate, cannot be admitted)
                                           H  E + jersey (same: evaluation-only candidate)
DATA  the frozen benchmark clips and labels (`player_identity_v5_1_benchmark.ROLES`): two
      development, one validation, three regression, two label-free segments. The FINAL TEST
      `v4_test_compilation_900` is never read. **Every label is MODEL-MADE.**

SIMULATED USER (arm F) - an oracle that answers the review queue the way the frozen labels say,
one answer at a time, re-resolving after each (as a person would see the queue change):
    the labelled person of most of the segment's labelled observations; a segment whose labels
    hold two people (< 90% one person) or no label is SKIPPED (a person shown its start, middle
    and end would see two people); a non-player -> "not a player"; the person of a player's
    reference segment -> that player, but only when that reference is >= 90% one person (else
    SKIPPED: the option's frames show two people); a person in no option -> "new player".
    These answers come from
    model-made labels: F measures the MECHANISM (how much each answer buys), not human accuracy.

METRICS (per clip; scenario breakdowns over labelled player observations)
    IDF1, ID precision / recall, coverage, switches, fragmentation, false merges (same-team /
    cross-team), false splits, player count, background false players; cross-cut precision /
    recall / coverage, re-identified returns, cut false merges, WRONG teammate links (founder
    judge); same-kit IDF1 / coverage; UNCERTAINTY precision (share of uncertain observations
    whose forced best guess would have been wrong) and recall (share of would-be-wrong guesses
    that were flagged uncertain); COVERAGE AT PRECISION 0.95 / 0.99 (ranking by identity_score);
    per scenario - singles, doubles, post-cut, occlusion (box covered >= 20 % by another),
    same-kit, user-confirmed, automatic-only; user-confirmation recovery rate (share of E's
    unresolved labelled observations an arm F resolves correctly) and answers used.

GATES (pre-declared; an arm is ADMISSIBLE when all hold; 7, 8, 11, 12 are evaluated by
scripts/persistent_identity_readiness.py from their own artefacts)
    G1  no regression on regression clips: IDF1 >= legacy - 0.02, false merges <= legacy,
        participants <= legacy
    G2  cross-team false merges 0 and no cross-team WRONG link, every labelled clip
    G3  same-kit false merges ZERO on the frozen safety set (every labelled clip)
    G4  camera-cut recovery improves (re-identified >= legacy on every clip with cuts, > on one)
        with 0 cut false merges and 0 WRONG teammate links
    G5  doubles evaluated independently, and every doubles clip IDF1 >= legacy - 0.02
    G6  false merges <= legacy on every labelled clip (the predefined threshold: never more
        false merges than production)
    G9  no unapproved model enabled
    G10 every track_map row carries provenance (persistent arms)
SELECTION: the simplest admissible arm among E, F1, F2, F4, F8, G, H. None: NO_ADMISSIBLE_ARM.
Writes outputs/player_identity_benchmark/persistent_selection.json.
"""
from __future__ import annotations

import collections
import copy
import importlib.util
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import identity_confirmations as IC                  # noqa: E402
from src.identity import player_identity as PI                         # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B6 = _load("player_identity_v6_benchmark")
B51, B5, VB, HB, CAL, BENCH, CAL51 = B6.B51, B6.B5, B6.VB, B6.HB, B6.CAL, B6.BENCH, B6.CAL51
OUT = os.path.join(B5.OUT, "persistent_selection.json")
ROLES, LABELLED, LABEL_FREE = B51.ROLES, B51.LABELLED, B51.LABEL_FREE
SINGLES = ("video5_s0", "upload_0e46ae10d1")
BUDGETS = (1, 2, 4, 8)
ORDER = ("E", "F1", "F2", "F4", "F8", "G", "H")
APPROVED_NEEDED = {"G": ("reid", B6.REID), "H": ("jersey", B6.JERSEY)}
GATES = ("G1_no_regression_on_regression_clips", "G2_no_cross_team_false_merges",
         "G3_same_kit_false_merges_zero", "G4_camera_cut_recovery_improves_safely",
         "G5_doubles_evaluated_and_not_regressed", "G6_false_merges_within_threshold",
         "G9_no_unapproved_model", "G10_provenance_complete")


def configs():
    raw = HB.raw_section()
    out = {"A_legacy": CAL.deep(raw, {"mode": PI.MODE_LEGACY}),
           "B_V5_1": CAL.deep(raw, {"mode": PI.MODE_V51}),
           "C_V6": CAL.deep(raw, {"mode": PI.MODE_V6}),
           "D_V6P": CAL.deep(raw, {"mode": PI.MODE_V6P}),
           "E": CAL.deep(raw, {"mode": PI.MODE_PERSISTENT})}
    ev = {"evaluation_only": True}
    out["G"] = CAL.deep(raw, {"mode": PI.MODE_PERSISTENT, "v6": ev,
                              "persistent": {"reid": {"enabled": True,
                                                      "provider": B6.REID}}})
    out["H"] = CAL.deep(raw, {"mode": PI.MODE_PERSISTENT, "v6": ev,
                              "persistent": {"jersey_ocr": {"enabled": True,
                                                            "provider": B6.JERSEY}}})
    return out


# ======================================================================= scoring helpers
def _mapping(pairs):
    """Optimal one-to-one person -> predicted id over co-occurrence counts (as IDF1)."""
    from scipy.optimize import linear_sum_assignment
    cnt = collections.Counter(pairs)
    persons = sorted({p for p, _ in cnt})
    ids = sorted({i for _, i in cnt})
    if not persons or not ids:
        return {}
    M = np.zeros((len(persons), len(ids)))
    for (p, i), n in cnt.items():
        M[persons.index(p), ids.index(i)] = n
    r, c = linear_sum_assignment(-M)
    return {persons[a]: ids[b] for a, b in zip(r, c) if M[a, b] > 0}


def _occluded(m, frame, track, bbox, thr=0.2):
    x1, y1, x2, y2 = bbox
    area = max(1.0, (x2 - x1) * (y2 - y1))
    for t, obs in m.tracks.items():
        if t == track:
            continue
        for o in obs:
            if o.frame != frame:
                continue
            a1, b1, a2, b2 = o.bbox
            iw, ih = max(0.0, min(x2, a2) - max(x1, a1)), max(0.0, min(y2, b2) - max(y1, b1))
            if iw * ih / area >= thr:
                return True
    return False


def scenario_metrics(doc, m, tab, gt, fmt, cuts):
    """Per labelled player observation: correct / assigned / uncertain / scenario flags."""
    res = PI.Resolution(doc)
    teams = collections.Counter(v.get("team") for v in gt["persons"].values() if v.get("team"))
    obs_by = {(o.frame, t): o for t, os_ in m.tracks.items() for o in os_}
    rows = []
    for (f, t), (person, team, lvl, role) in tab.items():
        if lvl != "PERSON" or role != "PLAYER" or not person:
            continue
        e = res.entry(t, f) or {}
        pred = res.player_id(t, f)
        state = res.canonical_state(t, f)
        prov = e.get("provenance") or {}
        cands = [x.get("player_id") for x in ((e.get("cross_cut") or {}).get("candidates")
                                              or []) if x.get("player_id")]
        forced = pred or (cands[0] if cands else None) or \
            ((e.get("possible_players") or [None])[0])
        score = prov.get("identity_score") if prov else e.get("association_confidence")
        if prov.get("source") in ("USER_CONFIRMED", "USER_REFERENCE"):
            score = 1.0
        o = obs_by.get((f, t))
        rows.append({"person": person, "pred": pred, "forced": forced, "state": state,
                     "score": score, "source": prov.get("source") or "AUTOMATIC",
                     "post_cut": bool(cuts) and f >= cuts[0],
                     "occluded": bool(o) and _occluded(m, f, t, o.bbox),
                     "same_kit": teams.get(team, 0) >= 2})
    mp = _mapping([(r["person"], r["pred"]) for r in rows if r["pred"]])
    for r in rows:
        r["correct"] = r["pred"] is not None and mp.get(r["person"]) == r["pred"]
        r["forced_correct"] = r["forced"] is not None and mp.get(r["person"]) == r["forced"]
        r["uncertain"] = r["state"] not in (PI.CONFIRMED_PLAYER, PI.OFF_COURT_PERSON)

    def summ(sel):
        n = len(sel)
        a = [r for r in sel if r["pred"]]
        c = sum(r["correct"] for r in sel)
        return {"n": n, "coverage": round(len(a) / n, 4) if n else None,
                "precision": round(c / len(a), 4) if a else None,
                "recall": round(c / n, 4) if n else None}
    scen = {"all": summ(rows),
            "singles" if fmt == PI.SINGLES else "doubles": summ(rows),
            "post_cut": summ([r for r in rows if r["post_cut"]]),
            "occlusion": summ([r for r in rows if r["occluded"]]),
            "same_kit": summ([r for r in rows if r["same_kit"]]),
            "user_confirmed": summ([r for r in rows if r["source"] in (
                "USER_CONFIRMED", "USER_REFERENCE", "PROPAGATED_FROM_USER")]),
            "automatic_only": summ([r for r in rows if r["source"] == "AUTOMATIC"])}
    unc = [r for r in rows if r["uncertain"]]
    wrong = [r for r in rows if not r["forced_correct"]]
    up = round(sum(not r["forced_correct"] for r in unc) / len(unc), 4) if unc else None
    ur = round(sum(r["uncertain"] for r in wrong) / len(wrong), 4) if wrong else None
    ranked = sorted((r for r in rows if r["pred"]), key=lambda r: -(r["score"] or 0.0))
    cov = {}
    for thr in (0.95, 0.99):
        best, ok = 0, 0
        for k, r in enumerate(ranked, 1):
            ok += r["correct"]
            if ok / k >= thr:
                best = k
        cov[str(thr)] = round(best / len(rows), 4) if rows else None
    return {"scenarios": scen, "uncertainty_precision": up, "uncertainty_recall": ur,
            "coverage_at_precision": cov, "_rows": rows}


# ======================================================================= the simulated user
def _segment_people(tab, m, seg_id):
    t = next((x for x in m.tracklets if x.id == seg_id), None)
    if t is None:
        return collections.Counter(), None
    c = collections.Counter()
    role = None
    for o in t.real_obs:
        v = tab.get((o.frame, t.track_id))
        if v and v[0]:
            c[v[0]] += 1
            role = role or v[3]
    return c, role


def oracle_answer(doc, m, tab, gt, item):
    """One answer to one review item from the frozen labels, or None (skipped)."""
    people, _ = _segment_people(tab, m, item["track_segment_id"])
    if not people:
        return None, "NO_LABEL"
    person, n = people.most_common(1)[0]
    if n / sum(people.values()) < 0.9:
        return None, "LABELS_HOLD_TWO_PEOPLE"
    role = (gt["persons"].get(person) or {}).get("role")
    if role and role != "PLAYER":
        return (IC.IGNORE, None), "NOT_A_PLAYER"
    impure_match = False
    for o in doc["persistent"]["review"]["player_options"]:
        rp, _ = _segment_people(tab, m, o["reference_segment_id"] or "")
        if rp and rp.most_common(1)[0][0] == person:
            if rp.most_common(1)[0][1] / sum(rp.values()) >= 0.9:
                return (IC.PLAYER, o), "MATCHES_PLAYER"
            impure_match = True
    if impure_match:
        # the person IS a shown player, but that player's reference frames show two people:
        # a careful person would not trust the option, and "new player" would duplicate them
        return None, "REFERENCE_HOLDS_TWO_PEOPLE"
    return (IC.NEW_PLAYER, None), "NOT_AMONG_PLAYERS"


def run_assisted(m, cfg, tab, gt, budget):
    """Answer the queue one item at a time, re-resolving after each answer."""
    answers, log, skipped = [], [], set()
    f = m.fork(cfg)
    f.identity_confirmations = []
    doc = f.finalize()
    while len(answers) < budget:
        items = [it for it in doc["persistent"]["review"]["items"]
                 if it["track_segment_id"] not in skipped]
        if not items:
            break
        it = items[0]
        ans, why = oracle_answer(doc, f, tab, gt, it)     # the RESOLVED manager's segments
        if ans is None:
            skipped.add(it["track_segment_id"])
            log.append({"segment": it["track_segment_id"], "answer": None, "why": why})
            continue
        decision, opt = ans
        answers.append(IC.make_confirmation(
            doc["video_id"], it["track_segment_id"], decision,
            confirmed_by="SIMULATED_ORACLE_MODEL_MADE_LABELS", track_id=it["track_id"],
            start_frame=it["start_frame"], end_frame=it["end_frame"],
            target_player_id=(opt or {}).get("player_id"),
            target_reference_segment_id=(opt or {}).get("reference_segment_id"),
            presented_frames=[x["frame"] for x in it["representative_frames"]]))
        log.append({"segment": it["track_segment_id"], "answer": decision,
                    "target": (opt or {}).get("label"), "why": why,
                    "observations": it["observations"]})
        f = m.fork(cfg)
        f.identity_confirmations = list(answers)
        doc = f.finalize()
    return doc, log


# ======================================================================= one clip
def score_doc(name, doc, m, gt, tab, events, meta, dt):
    r = VB.score(doc, m, gt, meta["format"], dt)
    r.update(B5.cross_cut_metrics(doc, m, tab, events, gt))
    cuts = sorted(e["frame"] for e in events)
    if cuts:
        res = PI.Resolution(doc)
        lab = {k: v for k, v in tab.items() if v[2] == "PERSON" and v[3] == "PLAYER"}
        post = {k: v for k, v in lab.items() if k[0] >= cuts[0]}
        pred = {k: res.player_id(k[1], k[0]) for k in post}
        g = dict(BENCH.metrics(pred, post, gt, None, None))
        r.update(cross_cut_precision=g.get("IDP"), cross_cut_recall=g.get("IDR"),
                 cross_cut_coverage=g.get("coverage"))
    teams = {p: v.get("team") for p, v in gt["persons"].items()}
    if doc.get("v5"):
        j = CAL51.judge(doc, m, tab, teams)
        r["links"] = {"verdicts": dict(collections.Counter(x["verdict"] for x in j)),
                      "wrong_same_team": sum(1 for x in j if x["relation"] == "SAME_TEAM"),
                      "wrong_cross_team": sum(1 for x in j if x["relation"] == "CROSS_TEAM")}
    r["same_kit"] = B6.same_kit_metrics(doc, m, tab, gt, r, r.get("links"))
    sm = scenario_metrics(doc, m, tab, gt, meta["format"], cuts)
    rows = sm.pop("_rows")
    r.update(sm)
    pers = doc.get("persistent") or {}
    r["provenance_complete"] = pers.get("provenance_complete") if pers else None
    r["confidence_counts"] = pers.get("confidence_counts") if pers else None
    r["review_pending_segments"] = ((pers.get("review") or {}).get("pending_segments")
                                    if pers else None)
    return r, rows


def run_labelled(name, cfgs):
    meta = B5.CLIPS[name]
    m, info = B6.load(name)
    gt = json.load(open(os.path.join(B5.GT_DIR, meta["gt"]), encoding="utf-8"))
    tab = BENCH.gt_table(gt, m)
    events = B5.cut_events(m)
    out = {"role": ROLES[name], "format": meta["format"], "camera_cuts": len(events),
           "results": {}}
    rows_e = None
    for arm, cfg in cfgs.items():
        t0 = time.perf_counter()
        f = m.fork(cfg)
        if arm in ("E", "G", "H"):
            f.identity_confirmations = []
        doc = f.finalize()
        r, rows = score_doc(name, doc, m, gt, tab, events, meta, time.perf_counter() - t0)
        if arm == "E":
            rows_e = rows
        out["results"][arm] = r
        _print(name, arm, r)
    for k in BUDGETS:
        t0 = time.perf_counter()
        doc, log = run_assisted(m, cfgs["E"], tab, gt, k)
        r, rows = score_doc(name, doc, m, gt, tab, events, meta, time.perf_counter() - t0)
        r["answers"] = log
        r["answers_used"] = sum(1 for x in log if x["answer"])
        if rows_e is not None:
            open_e = [i for i, x in enumerate(rows_e) if not x["correct"]]
            fixed = sum(1 for i in open_e if rows[i]["correct"])
            broke = sum(1 for i, x in enumerate(rows_e) if x["correct"] and not rows[i]["correct"])
            r["user_confirmation_recovery"] = {
                "unresolved_in_E": len(open_e), "resolved_correctly": fixed,
                "rate": round(fixed / len(open_e), 4) if open_e else None,
                "previously_correct_now_wrong": broke,
                "per_answer": round(fixed / r["answers_used"], 1) if r["answers_used"] else None}
        out["results"][f"F{k}"] = r
        _print(name, f"F{k}", r)
    return out


def run_label_free(name, cfgs):
    meta = B5.CLIPS[name]
    m, info = B6.load(name)
    events = B5.cut_events(m)
    out = {"role": ROLES[name], "results": {}}
    for arm, cfg in cfgs.items():
        f = m.fork(cfg)
        if arm in ("E", "G", "H"):
            f.identity_confirmations = []
        doc = f.finalize()
        r = B5.label_free_v5(doc, m, meta["format"], events)
        pers = doc.get("persistent") or {}
        r["provenance_complete"] = pers.get("provenance_complete") if pers else None
        r["review_pending_segments"] = ((pers.get("review") or {}).get("pending_segments")
                                        if pers else None)
        out["results"][arm] = r
        print(f"   {arm:8s} unconfirmed={r.get('unconfirmed_share')} "
              f"participants={r.get('participants')}", flush=True)
    return out


def _print(name, arm, r):
    lk = (r.get("links") or {}).get("verdicts")
    print("   %-8s IDF1=%s P=%s R=%s cov=%s FM=%s(team %s/x %s) FS=%s sw=%s frag=%s reid=%s/%s "
          "ccfm=%s parts=%s links=%s uncP=%s uncR=%s cov@.99=%s answers=%s" % (
              arm, r.get("IDF1"), r.get("IDP"), r.get("IDR"), r.get("coverage"),
              r.get("false_merges"), r.get("same_team_merges"), r.get("cross_team_merges"),
              r.get("false_splits"), r.get("id_switches"), r.get("fragmentation"),
              r.get("successful_reidentifications"), r.get("returning_with_prior_id"),
              r.get("cross_cut_false_merges"), r.get("predicted_participants"), lk,
              r.get("uncertainty_precision"), r.get("uncertainty_recall"),
              (r.get("coverage_at_precision") or {}).get("0.99"), r.get("answers_used")),
          flush=True)


# ======================================================================= gates
def gates(res, arm, providers):
    why = collections.defaultdict(list)
    lab = {n: c for n, c in res["clips"].items() if c["role"] != "LABEL_FREE"}
    for n, c in lab.items():
        r, a = c["results"][arm], c["results"]["A_legacy"]
        lk = r.get("links") or {}
        if c["role"] == "REGRESSION" and (
                (r.get("IDF1") or 0) < (a.get("IDF1") or 0) - 0.02 or
                (r.get("false_merges") or 0) > (a.get("false_merges") or 0) or
                r["predicted_participants"] > a["predicted_participants"]):
            why["G1_no_regression_on_regression_clips"].append(n)
        if r.get("cross_team_merges") or lk.get("wrong_cross_team"):
            why["G2_no_cross_team_false_merges"].append(n)
        if r.get("same_team_merges"):
            why["G3_same_kit_false_merges_zero"].append(
                f"{n}: {r.get('same_team_merges')} same-team merges")
        if c["camera_cuts"] and (r.get("cross_cut_false_merges") or lk.get("wrong_same_team")):
            why["G4_camera_cut_recovery_improves_safely"].append(
                f"{n}: cut false merges {r.get('cross_cut_false_merges')}, WRONG teammate "
                f"links {lk.get('wrong_same_team')}")
        if c["format"] == PI.DOUBLES and (r.get("IDF1") or 0) < (a.get("IDF1") or 0) - 0.02:
            why["G5_doubles_evaluated_and_not_regressed"].append(n)
        if (r.get("false_merges") or 0) > (a.get("false_merges") or 0):
            why["G6_false_merges_within_threshold"].append(
                f"{n}: {r.get('false_merges')} vs legacy {a.get('false_merges')}")
        if r.get("provenance_complete") is not True:
            why["G10_provenance_complete"].append(n)
    cut_clips = [c for c in lab.values() if c["camera_cuts"]]
    gain = [(c["results"][arm].get("successful_reidentifications") or 0) -
            (c["results"]["A_legacy"].get("successful_reidentifications") or 0)
            for c in cut_clips]
    if not cut_clips or min(gain) < 0 or max(gain) <= 0:
        why["G4_camera_cut_recovery_improves_safely"].append(
            f"re-identified vs legacy per cut clip: {gain}")
    need = APPROVED_NEEDED.get(arm)
    if need and not (providers.get(need[0]) or {}).get("approved_for_identity"):
        why["G9_no_unapproved_model"].append(f"{need[1]} is not owner-approved")
    return {g: {"status": "FAIL" if why.get(g) else "PASS", "why": why.get(g) or []}
            for g in GATES}


def main():
    HB.check_gt_frozen()
    cfgs = configs()
    res = {"schema": "persistent_identity_benchmark/1",
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "labels": "MODEL_MADE",
           "final_test_read": False, "roles": ROLES, "providers": B6.providers_status(),
           "simulated_user": "oracle from the frozen MODEL-MADE labels; skips segments whose "
                             "labels hold two people; measures the mechanism, not humans",
           "budgets": list(BUDGETS), "configs": {k: {"mode": v["mode"],
                                                     "persistent": v.get("persistent")}
                                                 for k, v in cfgs.items()},
           "clips": {}}
    for name in LABELLED:
        print(name, ROLES[name], flush=True)
        res["clips"][name] = run_labelled(name, cfgs)
    for name in LABEL_FREE:
        print(name, ROLES[name], flush=True)
        res["clips"][name] = run_label_free(name, cfgs)
    res["gates"] = {arm: gates(res, arm, res["providers"]) for arm in ORDER}
    adm = [a for a in ORDER if all(g["status"] == "PASS" for g in res["gates"][a].values())]
    res["selection"] = {"rule": "the simplest admissible arm among " + ", ".join(ORDER),
                        "admissible": adm, "selected": adm[0] if adm else None,
                        "status": "SELECTED" if adm else "NO_ADMISSIBLE_ARM"}
    for arm in ORDER:
        print("GATES", arm, {k: v["status"] for k, v in res["gates"][arm].items()})
    print("SELECTION", res["selection"])
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, default=str)
    print("written", OUT)


if __name__ == "__main__":
    main()
