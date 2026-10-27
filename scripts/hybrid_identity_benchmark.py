"""
Hybrid identity benchmark (brief sections 34-36).

    python scripts/hybrid_identity_benchmark.py

ARMS (identical frozen data; every label MODEL-MADE)
    A  legacy (production)            D  hybrid, automatic only (no question answered)
    B  V5.1                           E  hybrid + SIMULATED user confirmation:
    C  V6-P                              E   the shipped budget (questions.max_per_video)
                                         Eu  no budget (until the system has nothing to ask)
    F  hybrid + REAL user confirmation: NOT MEASURED (no real user has answered anything)

THE SIMULATED USER (E) is one person per clip - the labelled player with the most labelled
observations - answering the system's own questions from the model-made labels:
    Which player are you?   the option whose frames are >= 90 % that person, else "Not sure"
    Is this you?            >= 90 % that person -> yes; >= 90 % someone else -> not me;
                            mixed or unlabelled -> "Not sure"
    Are these all you?      all yes -> yes; all not -> not me; otherwise "Not sure"
    (policy v4, about anyone:)
    Same player in all of these pictures?  every piece >= 90 % one person (>= 5 labelled
                            observations each): all the same -> same; two different -> not the
                            same; any piece unlabelled or mixed -> "Not sure"
    Did these two players swap here?  the labelled person in each player's window before and
                            after: kept -> no swap; exchanged -> swapped; otherwise "Not sure"
E measures the MECHANISM (questions asked, identity bought, mistakes made), never human
accuracy, and is never called user validation.

EXPERIMENTS
    cross-video   SHETTY and NAVEEN appear in upload_85833c4c32 and heldout_compilation_560 (by
                  the labels): answer in one, carry the profile to the other
    correction    a deliberately WRONG first answer, then "this isn't me", then the right
                  answer; compared with the run that never made the mistake
    poisoning     every gallery entry the policy would admit, checked against the labels
    shadow        run twice; the content hashes must be identical

GATES (declared before running; status per arm D and E)
    H1  AUTO precision >= 0.95 on every labelled clip with automatic observations
    H2  D withholds >= 80 % of the observations the persistent automatic arm got wrong
    H3  no AUTO decision below the policy (category, purity, margin, evidence) - structural
    H4  same-team false merges 0 on every labelled clip
    H5  cross-team false merges 0 and no WRONG cross-team link
    H6  camera cuts: 0 cut false merges and 0 WRONG teammate links
    H7  coverage never bought with merges: E coverage > D => E false merges <= D
    H8  0 observations correct in D and wrong in E (an answer never breaks identity)
    H9  0 wrong identity after confirmation (labelled not-the-user on the user's player)
    H10 0 poisoned gallery entries (an admitted entry whose labels are not the user)
    H11 0 automatic cross-video links made on colour alone
    H12 shadow records reproduce (identical content hash)

Writes outputs/hybrid_identity/hybrid_benchmark.json. Never reads the final-test clip.
"""
from __future__ import annotations

import collections
import copy
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                         # noqa: E402
from src.identity.hybrid import config as HC                           # noqa: E402
from src.identity.hybrid import gallery as G                           # noqa: E402
from src.identity.hybrid import policy as P                            # noqa: E402
from src.identity.hybrid import questions as Q                         # noqa: E402
from src.identity.hybrid import resolver as R                          # noqa: E402
from src.identity.hybrid import service as SV                          # noqa: E402
from src.identity.hybrid import shadow as SH                           # noqa: E402

OUT_DIR = os.path.join(ROOT, "outputs", "hybrid_identity")
OUT = os.path.join(OUT_DIR, "hybrid_benchmark.json")
PURE = 0.9
UNBOUNDED = 20
FINAL_TEST = "v4_test_compilation_900"
CROSS = [("SHETTY", "upload_85833c4c32", "heldout_compilation_560"),
         ("SHETTY", "heldout_compilation_560", "upload_85833c4c32"),
         ("NAVEEN", "upload_85833c4c32", "heldout_compilation_560"),
         ("NAVEEN", "heldout_compilation_560", "upload_85833c4c32")]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PB = _load("persistent_identity_benchmark")
B5, B6, BENCH, HB = PB.B5, PB.B6, PB.BENCH, PB.HB


def hybrid_cfg():
    return HC.load(override={"enabled": True, "rollout": "shadow"})


# ======================================================================= labels
def people(tab, f, d):
    """Labelled people of one identity segment's real observations."""
    t = next((x for x in f.tracklets if x.id == d["track_segment_id"]), None)
    c = collections.Counter()
    for o in (t.real_obs if t else []):
        if d["frame_start"] <= o.frame <= d["frame_end"]:
            v = tab.get((o.frame, t.track_id))
            if v and v[0]:
                c[v[0]] += 1
    return c


def verdict(c, person):
    if not c:
        return None
    top, n = c.most_common(1)[0]
    if n / sum(c.values()) < PURE:
        return "MIXED"
    return "USER" if top == person else "OTHER"


def _window_person(tab, tid, lo, hi):
    c = collections.Counter(tab[(fr, tid)][0] for fr in range(lo, hi + 1)
                            if (fr, tid) in tab and tab[(fr, tid)][0])
    if not c:
        return None
    p, n = c.most_common(1)[0]
    return p if n / sum(c.values()) >= PURE else "MIXED"


def verdict_oracle(q, doc, f, tab):
    """The simulated answer to a v4 structure question, from the model-made labels."""
    if q["kind"] == Q.CONTINUITY:
        decs = {d["identity_segment_id"]: d for d in doc["hybrid"]["decisions"]}
        tops = []
        for iid in q["identity_segment_ids"]:
            c = people(tab, f, decs[iid]) if iid in decs else collections.Counter()
            if sum(c.values()) < 5:
                return Q.NOT_SURE
            p, n = c.most_common(1)[0]
            if n / sum(c.values()) < PURE:
                return Q.NOT_SURE
            tops.append(p)
        return Q.SAME_THROUGHOUT if len(set(tops)) == 1 else Q.NOT_THE_SAME
    ev = next(e for e in doc["hybrid"]["crossing_events"] if e["event_id"] == q["target"])
    a, b = ev["tracks"]
    w = ev["windows"]
    Ab = _window_person(tab, a, *w[str(a)]["before"])
    Aa = _window_person(tab, a, *w[str(a)]["after"])
    Bb = _window_person(tab, b, *w[str(b)]["before"])
    Ba = _window_person(tab, b, *w[str(b)]["after"])
    if None in (Ab, Aa, Bb, Ba) or "MIXED" in (Ab, Aa, Bb, Ba) or Ab == Bb:
        return Q.NOT_SURE
    if Ab == Aa and Bb == Ba:
        return Q.NO_SWAP
    if Ab == Ba and Bb == Aa:
        return Q.SWAPPED
    return Q.NOT_SURE


def oracle(q, doc, f, tab, person):
    if q["kind"] in Q.VERDICT_KINDS:
        return verdict_oracle(q, doc, f, tab)
    decs = {d["identity_segment_id"]: d for d in doc["hybrid"]["decisions"]}
    if q["kind"] == Q.WHICH_PLAYER:
        vs = {o["option"]: verdict(people(tab, f, decs[o["identity_segment_id"]]), person)
              for o in q["options"]}
        for o in q["options"]:
            if vs[o["option"]] == "USER":
                return o["option"]
        # every option clearly shows someone else -> "None of these is me"
        if vs and all(v == "OTHER" for v in vs.values()):
            return Q.NONE_OF_THESE
        return Q.NOT_SURE
    vs = [verdict(people(tab, f, decs[i]), person) for i in q["identity_segment_ids"]]
    if all(v == "USER" for v in vs):
        return Q.YES
    if all(v == "OTHER" for v in vs):
        return Q.NOT_ME
    return Q.NOT_SURE


def simulate(res, m, video_id, tab, person, budget, cfg, base0, profile=None, wrong_first=False):
    """The question loop with an in-memory store (the service's semantics, no database)."""
    st, answered, skipped, seq = [], set(), {}, 0
    log = []
    doc = res.resolve(m, video_id=video_id, statements=[], base0=base0,
                      profile_features=profile)
    asked = 0
    while asked < budget:
        hyb = doc["hybrid"]
        q = Q.next_question(hyb, answered, skipped, asked, dict(
            cfg, questions=dict(cfg["questions"], max_per_video=budget)))
        if q is None:
            break
        f = base0[1]
        ans = oracle(q, doc, f, tab, person)
        if wrong_first and asked == 0 and q["kind"] == Q.WHICH_PLAYER:
            wrong = [o["option"] for o in q["options"] if o["option"] != ans]
            ans = wrong[0] if wrong else ans
        asked += 1
        new = []
        if q["kind"] == Q.WHICH_PLAYER:
            opt = {o["option"]: o for o in q["options"]}.get(ans)
            if ans == Q.NONE_OF_THESE:
                new = [(o["identity_segment_id"], False) for o in q["options"]]
            elif opt:
                new = [(opt["identity_segment_id"], True)]
            else:
                new = [(q["question_id"], None)]
        elif q["kind"] in Q.VERDICT_KINDS:
            new = [(q["target"], Q.VERDICT_ME[ans])]
        else:
            me = {Q.YES: True, Q.NOT_ME: False, Q.NOT_SURE: None}[ans]
            new = [(i, me) for i in q["identity_segment_ids"]]
        for iid, me in new:
            seq += 1
            rec_st = {"statement_id": f"sim{seq}", "identity_segment_id": iid, "me": me,
                      "seq": seq, "created_at": f"2026-01-01T00:00:{seq % 60:02d}+00:00",
                      "corrected": False, "kind": q["kind"]}
            if q["kind"] in Q.VERDICT_KINDS:
                rec_st["ref_digest"] = q["ref_digest"]
            st.append(rec_st)
            if me is None:
                skipped[iid] = (q.get("ref_digest") if q["kind"] in Q.VERDICT_KINDS else
                                (q.get("evidence_keys") or {}).get(iid)) or "SKIPPED"
                if q["kind"] == Q.PROPOSAL:
                    skipped[iid] = "PROPOSAL"
            else:
                answered.add(iid)
        log.append({"kind": q["kind"], "answer": ans, "segments": len(new)})
        doc = res.resolve(m, video_id=video_id, statements=st, base0=base0,
                          profile_features=profile)
    return doc, log, st


# ======================================================================= scoring
def hybrid_extras(doc, f, tab, gt, person, rows, rows_ref, cfg):
    hyb = doc["hybrid"]
    up = hyb["user"]["player_id"]
    lab = {k: v for k, v in tab.items() if v[2] == "PERSON" and v[3] == "PLAYER" and v[0]}
    res = PI.Resolution(doc)
    # the user's labelled observations and everything assigned to the user's player
    u_obs = [k for k, v in lab.items() if v[0] == person]
    u_hit = sum(1 for (fr, t) in u_obs if up and res.player_id(t, fr) == up)
    wrong_after = sum(1 for (fr, t), v in lab.items()
                      if up and v[0] != person and res.player_id(t, fr) == up)
    out = {"user_person": person, "user_player": up,
           "user_observations": len(u_obs),
           "user_coverage": round(u_hit / len(u_obs), 4) if u_obs else None,
           "wrong_identity_after_confirmation": wrong_after if up else None,
           "state_counts": hyb["state_counts"], "state_observations": hyb["state_observations"],
           "identity_segments_split": hyb["identity_segments_split"],
           "cross_video": hyb["cross_video"].get("status")}
    unresolved = sum(1 for r in rows if not r["pred"])
    out["unresolved_identity_share"] = round(unresolved / len(rows), 4) if rows else None
    if rows_ref is not None:
        out["previously_correct_now_wrong"] = sum(
            1 for a, b in zip(rows_ref, rows) if a["correct"] and b["pred"] and not b["correct"])
    # H3 structural: no AUTO decision below policy
    bad = [d["identity_segment_id"] for d in hyb["decisions"] if d["state"] == P.AUTO_CONFIRMED
           and d["rule"] == "R5" and d["reason"] == "STRONG_EVIDENCE" and (
               d["confidence_category"] not in ("HIGH",) or
               d["base"]["segment_purity"] in P.ADVERSE_PURITY or
               d["base"]["chain_purity"] in P.ADVERSE_PURITY)]
    out["auto_below_policy"] = bad
    # H10 poisoning: what the gallery policy would admit for the user's player
    poisoned, admitted = [], 0
    if up:
        for d in hyb["decisions"]:
            if d["state"] == P.AUTO_CONFIRMED and d["player_id"] == up:
                adm = G.admission(d, hyb["decisions"], up, cfg, f.fps)
                if adm["admitted"]:
                    admitted += 1
                    if verdict(people(tab, f, d), person) != "USER":
                        poisoned.append(d["identity_segment_id"])
    out["gallery_admitted_auto"] = admitted
    out["gallery_poisoned"] = poisoned
    return out


def score(name, doc, m, gt, tab, events, meta, dt):
    r, rows = PB.score_doc(name, doc, m, gt, tab, events, meta, dt)
    return r, rows


def user_person(tab):
    c = collections.Counter(v[0] for v in tab.values() if v[2] == "PERSON" and v[3] == "PLAYER"
                            and v[0])
    return c.most_common(1)[0][0] if c else None


def run_clip(name, cfgs, hcfg, budget):
    meta = B5.CLIPS[name]
    m, info = B6.load(name)
    gt = json.load(open(os.path.join(B5.GT_DIR, meta["gt"]), encoding="utf-8"))
    tab = BENCH.gt_table(gt, m)
    events = B5.cut_events(m)
    person = user_person(tab)
    res = R.HybridIdentityResolver(hcfg, PB.HB.raw_section())
    out = {"role": PB.ROLES[name], "format": meta["format"], "camera_cuts": len(events),
           "frames": m.frames_ingested, "seconds": round(m.frames_ingested / m.fps, 1),
           "user_person": person, "results": {}}
    rows_pers = None
    for arm, key in (("A_legacy", "A_legacy"), ("B_V5_1", "B_V5_1"), ("C_V6P", "D_V6P"),
                     ("persistent_E", "E")):
        t0 = time.perf_counter()
        f = m.fork(cfgs[key])
        if key == "E":
            f.identity_confirmations = []
        doc = f.finalize()
        r, rows = score(name, doc, m, gt, tab, events, meta, time.perf_counter() - t0)
        if key == "E":
            rows_pers = rows
        out["results"][arm] = r
        PB._print(name, arm, r)
    t0 = time.perf_counter()
    base0 = res.finalize(m, [])
    doc = res.resolve(m, video_id=name, base0=base0)
    dt = time.perf_counter() - t0
    r, rows_d = score(name, doc, m, gt, tab, events, meta, dt)
    r["hybrid"] = hybrid_extras(doc, base0[1], tab, gt, person, rows_d, None, hcfg)
    wrong_p = [i for i, x in enumerate(rows_pers) if x["pred"] and not x["correct"]]
    r["hybrid"]["persistent_wrong_observations"] = len(wrong_p)
    r["hybrid"]["withheld_of_persistent_wrong"] = (
        round(sum(1 for i in wrong_p if not rows_d[i]["pred"]) / len(wrong_p), 4)
        if wrong_p else None)
    out["results"]["D_hybrid_auto"] = r
    PB._print(name, "D_hybrid", r)
    for arm, b in (("E_hybrid_simulated", budget), ("Eu_hybrid_simulated_unbounded",
                                                    UNBOUNDED)):
        t0 = time.perf_counter()
        doc, log, st = simulate(res, m, name, tab, person, b, hcfg, base0)
        r, rows = score(name, doc, m, gt, tab, events, meta, time.perf_counter() - t0)
        r["hybrid"] = hybrid_extras(doc, base0[1], tab, gt, person, rows, rows_d, hcfg)
        r["questions"] = {"asked": len(log), "log": log,
                          "answers": dict(collections.Counter(x["answer"] for x in log)),
                          "per_minute": round(len(log) / (out["seconds"] / 60.0), 3)}
        out["results"][arm] = r
        PB._print(name, arm, r)
    out["results"]["F_hybrid_real_user"] = {"status": "NOT_MEASURED",
                                            "why": "no real user has answered any question"}
    return out, (m, base0, tab, gt, res)


def label_free(name, hcfg):
    m, info = B6.load(name)
    base = PB.HB.raw_section()
    legacy = m.fork(PB.configs()["A_legacy"]).finalize()
    a = SH.run_shadow(m, name, legacy, hcfg, base)
    b = SH.run_shadow(m, name, legacy, hcfg, base)
    return {"role": PB.ROLES[name], "shadow": a,
            "shadow_reproduced": a["content_sha256"] == b["content_sha256"]}


def cross_video(loaded, hcfg, budget):
    out = []
    for person, v1, v2 in CROSS:
        if v1 not in loaded or v2 not in loaded:
            continue
        m1, b1, tab1, _, res = loaded[v1]
        m2, b2, tab2, _, _ = loaded[v2]
        doc1, log1, st1 = simulate(res, m1, v1, tab1, person, budget, hcfg, b1)
        f1 = b1[1]
        me = [d for d in doc1["hybrid"]["decisions"] if d["state"] == P.USER_CONFIRMED]
        obs = [o for d in me for t in f1.tracklets if t.id == d["track_segment_id"]
               for o in t.real_obs if d["frame_start"] <= o.frame <= d["frame_end"]]
        prof = R.mean_appearance(obs)
        rec = {"user": person, "video_1": v1, "video_2": v2, "questions_video_1": len(log1),
               "anchors_video_1": len(me)}
        if prof is None:
            out.append(dict(rec, status="NO_PROFILE_FEATURES"))
            continue
        prof = [float(x) for x in prof]
        doc2 = res.resolve(m2, video_id=v2, base0=b2, profile_features=prof)
        cv = doc2["hybrid"]["cross_video"]
        rec["cross_video_status"] = cv["status"]
        rec["auto_linked_on_colour_alone"] = cv["status"] == "AUTO_BOUND" and \
            len(cv.get("evidence_kinds") or []) < 2
        if cv.get("player_id"):
            segs = [d for d in doc2["hybrid"]["decisions"] if d["player_id"] == cv["player_id"]]
            c = collections.Counter()
            for d in segs:
                c.update(people(tab2, b2[1], d))
            rec["proposed_player_is_user"] = (c.most_common(1)[0][0] == person) if c else None
            rec["similarity"], rec["margin"] = cv.get("similarity"), cv.get("margin")
        d2, log2, _ = simulate(res, m2, v2, tab2, person, budget, hcfg, b2, profile=prof)
        d0, log0, _ = simulate(res, m2, v2, tab2, person, budget, hcfg, b2)
        rec["questions_video_2_with_profile"] = [x["kind"] + ":" + x["answer"] for x in log2]
        rec["questions_video_2_without_profile"] = [x["kind"] + ":" + x["answer"] for x in log0]
        rec["user_known_video_2_with_profile"] = d2["hybrid"]["user"]["player_id"] is not None
        out.append(rec)
    return out


def correction(name, loaded, hcfg, budget):
    """Wrong which-player answer -> 'this isn't me' -> the right answer, through the SERVICE
    (real store semantics) in a temporary root; compared with the clean run."""
    m, b0, tab, gt, res = loaded[name]
    doc0 = res.resolve(m, video_id=name, base0=b0)
    q0 = Q.next_question(doc0["hybrid"], set(), {}, 0, hcfg)
    # the most-observed labelled player whom some option shows clearly (>= 90 %)
    counts = collections.Counter(v[0] for v in tab.values() if v[2] == "PERSON" and
                                 v[3] == "PLAYER" and v[0])
    person = next((p for p, _ in counts.most_common()
                   if q0 and q0["kind"] == Q.WHICH_PLAYER and
                   oracle(q0, doc0, b0[1], tab, p) != Q.NOT_SURE), None)
    if person is None:
        return {"status": "NOT_APPLICABLE",
                "why": "no labelled player is shown clearly by any first-round option"}
    tmp = tempfile.mkdtemp(prefix="hybrid_corr_")
    try:
        svc = SV.HybridIdentityService(hcfg, PB.HB.raw_section(), root=tmp)
        svc.register_video(name, lambda: m)
        svc._videos[name]["base0"] = b0
        tok = svc.issue_user_token("simulated-user", "benchmark")["token"]
        q = svc.question(tok, name)
        if not q or q["kind"] != Q.WHICH_PLAYER:
            return {"status": "NOT_APPLICABLE", "first_question": q and q["kind"]}
        doc = svc.resolution(tok, name)
        right = oracle(q, doc, b0[1], tab, person)
        wrong = next((o for o in q["options"] if o["option"] != right), None)
        svc.answer(tok, name, q["question_id"], wrong["option"])
        wrong_doc = svc.decisions(tok, name)
        corr = svc.correct(tok, name, wrong["identity_segment_id"], False,
                           "benchmark: the simulated user picked the wrong player first")
        q2 = svc.question(tok, name)
        rec = {"user": person, "wrong_option": wrong["option"], "right_option": right,
               "correction": corr,
               "user_player_after_wrong": wrong_doc["user"]["player_id"],
               "next_question_after_correction": q2 and q2["kind"]}
        if q2 and q2["kind"] == Q.WHICH_PLAYER and right in q2["choices"]:
            svc.answer(tok, name, q2["question_id"], right)
        fixed = svc.decisions(tok, name)
        # the run that never made the mistake: the right answer to the first question
        # ("None of these is me" is "not me" on every option shown, as the service records it)
        clean_st = ([{"statement_id": f"c{i}", "identity_segment_id": o["identity_segment_id"],
                      "me": False, "seq": i, "created_at": "x", "corrected": False}
                     for i, o in enumerate(q["options"], 1)] if right == Q.NONE_OF_THESE else
                    [{"statement_id": "c1", "identity_segment_id": next(
                        o["identity_segment_id"] for o in q["options"] if o["option"] == right),
                      "me": True, "seq": 1, "created_at": "x", "corrected": False}])
        clean = res.resolve(m, video_id=name, base0=b0, statements=clean_st)["hybrid"]
        key = lambda h: [(d["identity_segment_id"], d["state"], d["player_id"])
                         for d in h["decisions"]]
        rec["final_equals_clean_run"] = key(fixed) == key(clean)
        rec["differences_from_clean"] = [a for a, b in zip(key(fixed), key(clean)) if a != b]
        prof = svc.profile(tok)
        rec["profile_after"] = prof["confidence_summary"]
        return rec
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def gates(res):
    why = collections.defaultdict(list)
    lab = {n: c for n, c in res["clips"].items() if "results" in c}
    for n, c in lab.items():
        d, e = c["results"]["D_hybrid_auto"], c["results"]["E_hybrid_simulated"]
        sc = d["scenarios"]["all"]
        if sc.get("precision") is not None and sc["precision"] < 0.95:
            why["H1"].append(f"{n}: AUTO precision {sc['precision']}")
        w = d["hybrid"]["withheld_of_persistent_wrong"]
        if w is not None and w < 0.8:
            why["H2"].append(f"{n}: withheld {w} of the persistent arm's wrong observations")
        for arm, r in (("D", d), ("E", e)):
            if r["hybrid"]["auto_below_policy"]:
                why["H3"].append(f"{n} {arm}: {r['hybrid']['auto_below_policy'][:3]}")
            if r.get("same_team_merges"):
                why["H4"].append(f"{n} {arm}: {r['same_team_merges']} same-team merges")
            if r.get("cross_team_merges") or (r.get("links") or {}).get("wrong_cross_team"):
                why["H5"].append(f"{n} {arm}")
            if c["camera_cuts"] and (r.get("cross_cut_false_merges") or
                                     (r.get("links") or {}).get("wrong_same_team")):
                why["H6"].append(f"{n} {arm}: cut false merges {r.get('cross_cut_false_merges')}"
                                 f", WRONG teammate links {(r.get('links') or {}).get('wrong_same_team')}")
        if (e.get("coverage") or 0) > (d.get("coverage") or 0) and \
                (e.get("false_merges") or 0) > (d.get("false_merges") or 0):
            why["H7"].append(f"{n}: coverage {d.get('coverage')} -> {e.get('coverage')} with "
                             f"false merges {d.get('false_merges')} -> {e.get('false_merges')}")
        for arm in ("E_hybrid_simulated", "Eu_hybrid_simulated_unbounded"):
            hx = c["results"][arm]["hybrid"]
            if hx.get("previously_correct_now_wrong"):
                why["H8"].append(f"{n} {arm}: {hx['previously_correct_now_wrong']}")
            if hx.get("wrong_identity_after_confirmation"):
                why["H9"].append(f"{n} {arm}: {hx['wrong_identity_after_confirmation']}")
            if hx.get("gallery_poisoned"):
                why["H10"].append(f"{n} {arm}: {hx['gallery_poisoned']}")
    for x in res.get("cross_video") or []:
        if x.get("auto_linked_on_colour_alone"):
            why["H11"].append(f"{x['user']} {x['video_1']}->{x['video_2']}")
    for n, c in res["clips"].items():
        if "shadow_reproduced" in c and not c["shadow_reproduced"]:
            why["H12"].append(n)
    return {g: {"status": "FAIL" if why.get(g) else "PASS", "why": why.get(g) or []}
            for g in ("H1", "H2", "H3", "H4", "H5", "H6", "H7", "H8", "H9", "H10", "H11",
                      "H12")}


def main():
    HB.check_gt_frozen()
    assert FINAL_TEST not in PB.LABELLED + PB.LABEL_FREE, "the final test is never read"
    hcfg = hybrid_cfg()
    budget = int(hcfg["questions"]["max_per_video"])
    cfgs = PB.configs()
    out = {"schema": "hybrid_identity_benchmark/1",
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "labels": "MODEL_MADE",
           "final_test_read": False, "simulated_user": __doc__.split("THE SIMULATED USER")[1]
           .split("EXPERIMENTS")[0].strip(), "budget": budget,
           "config_digest": HC.digest(hcfg), "code_fingerprint": HC.code_fingerprint(),
           "clips": {}}
    loaded = {}
    os.makedirs(OUT_DIR, exist_ok=True)

    def checkpoint(status):
        with open(OUT, "w", encoding="utf-8") as fh:
            json.dump(dict(out, status=status), fh, indent=1, default=str)
    for name in PB.LABELLED:
        print(name, PB.ROLES[name], flush=True)
        out["clips"][name], loaded[name] = run_clip(name, cfgs, hcfg, budget)
        checkpoint("PARTIAL")
    for name in PB.LABEL_FREE:
        print(name, "LABEL_FREE", flush=True)
        out["clips"][name] = label_free(name, hcfg)
        checkpoint("PARTIAL")
    # one labelled clip's shadow reproducibility too
    m, b0, tab, gt, res = loaded["upload_85833c4c32"]
    legacy = m.fork(cfgs["A_legacy"]).finalize()
    s1 = SH.run_shadow(m, "upload_85833c4c32", legacy, hcfg, PB.HB.raw_section())
    s2 = SH.run_shadow(m, "upload_85833c4c32", legacy, hcfg, PB.HB.raw_section())
    out["clips"]["upload_85833c4c32"]["shadow"] = s1
    out["clips"]["upload_85833c4c32"]["shadow_reproduced"] = \
        s1["content_sha256"] == s2["content_sha256"]
    print("cross-video", flush=True)
    out["cross_video"] = cross_video(loaded, hcfg, budget)
    print("correction", flush=True)
    out["correction"] = correction("upload_85833c4c32", loaded, hcfg, budget)
    out["gates"] = gates(out)
    for g, v in out["gates"].items():
        print("GATE", g, v["status"], v["why"][:3])
    checkpoint("COMPLETE")
    print("written", OUT)


if __name__ == "__main__":
    main()
