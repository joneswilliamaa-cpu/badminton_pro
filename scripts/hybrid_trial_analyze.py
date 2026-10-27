"""
Analyse the hybrid identity real-user trial (NON-PRODUCTION). Reproducible: the inputs are
hashed, the bootstrap is seeded, and the result carries the sha256 of its own content.

    set HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml
    python scripts/hybrid_trial_analyze.py                 # real participants only
    python scripts/hybrid_trial_analyze.py --include-test  # pipeline check over TEST principals
                                                           # only - never results

Writes outputs/hybrid_identity_trial/trial_analysis.json (or trial_analysis_TEST_ONLY.json).

POPULATION. Real participants: not a test principal, not withdrawn, and with a recorded
"I agree". Test principals, withdrawn participants and refusals are COUNTED (so the exclusion
can be checked) and never analysed. --include-test analyses test principals ONLY, never mixed
with real participants.

UNITS. A session (completion, abandonment, burden), a participant (bootstrap resampling unit),
an item answer (the FINAL answer = the last ANSWER or CHANGE; the FIRST answer is kept for
corrections), an item (agreement, unresolved cases).

METRICS
  accuracy     only against independent human ground truth (item_ground_truth.json, written by
               scripts/hybrid_trial_item_truth.py from FROZEN, adjudicated identity ground truth);
               items whose truth is UNDETERMINED are excluded; "I can't tell" is an abstention,
               not an error: accuracy is over decided answers, coverage = decided / scored
  response     server-measured, first SHOWN of an item to its first ANSWER (ms)
  burden       items answered per session, session duration, time per item by position
  corrections  CHANGE events; with ground truth: wrong->right, right->wrong, abstain->decided
  abstentions  "I can't tell" share of final answers, by kind, participant and item
  unresolved   per item: NO_DATA, ABSTAINED (most final answers are "I can't tell"),
               CONTESTED (decided answers split, no 2/3 majority), AGREED; and items whose
               ground truth is UNDETERMINED
  agreement    Fleiss' kappa over final answers of items answered by >= 2 participants

REPRODUCIBILITY. inputs.* records the sha256 of the trial records, the manifest, the ground
truth, this script and the hybrid code; result_sha256 covers every result field. A session still
inside its timeout is reported OPEN, so the result is stable once every session has finished or
timed out (session_timeout_minutes).
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import random
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity.hybrid import config as HC                            # noqa: E402
from src.identity.hybrid import questions as Q                          # noqa: E402
from src.identity.hybrid import trial as TR                             # noqa: E402

GT_FILE = "item_ground_truth.json"
GT_LABELS = {Q.SAME_THROUGHOUT, Q.NOT_THE_SAME, Q.NO_SWAP, Q.SWAPPED, "UNDETERMINED"}
SEED = 20261009
BOOT = 2000


def _canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), default=str)


def _sha(o):
    return hashlib.sha256(_canon(o).encode()).hexdigest()


def _q(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 1)


def _rate(n, d):
    return round(n / d, 3) if d else None


def fleiss_kappa(table):
    """table: per-item Counter of categories (items rated by >= 2 count)."""
    cats = sorted({c for row in table for c in row})
    rows = [[row.get(c, 0) for c in cats] for row in table if sum(row.values()) >= 2]
    if len(rows) < 2:
        return None
    p_i, tot = [], collections.Counter()
    for r in rows:
        n = sum(r)
        p_i.append((sum(x * x for x in r) - n) / (n * (n - 1)))
        for c, x in zip(cats, r):
            tot[c] += x
    N = sum(tot.values())
    pe = sum((v / N) ** 2 for v in tot.values())
    return None if pe >= 1 else round((sum(p_i) / len(p_i) - pe) / (1 - pe), 3)


def load_gt(root, manifest=None):
    path = os.path.join(root, GT_FILE)
    if not os.path.exists(path):
        try:
            shown = os.path.relpath(path, ROOT).replace("\\", "/")
        except ValueError:                      # another drive than the repository
            shown = path
        return None, "BLOCKED: no independent human ground truth for the trial items (" + \
            shown + " does not exist)"
    gt = json.load(open(path, encoding="utf-8"))
    bad = [k for k, v in gt.items() if v.get("label") not in GT_LABELS or not v.get("source")
           or not v.get("adjudicated_by") or "MODEL" in str(v.get("source")).upper()]
    if bad:
        return None, f"REFUSED: {len(bad)} ground-truth entries lack an adjudication source"
    return gt, None


def population(ex, include_test):
    """Who is analysed, and how many of everyone else were left out (counts only)."""
    test = {p["participant_id"] for p in ex["participants"] if p["is_test"]}
    everyone = {p["participant_id"] for p in ex["participants"]}
    withdrawn = {w["participant_id"] for w in ex["withdrawals"]}
    last = {}
    for c in sorted(ex["consents"], key=lambda r: r["seq"]):
        last[c["participant_id"]] = c["agreed"]
    pool = test if include_test else everyone - test
    keep = {p for p in pool if p not in withdrawn and last.get(p) == 1}
    excluded = {("real_participants_not_in_a_test_run" if include_test
                 else "test_principals"): len(everyone - pool),
                "withdrawn": len(pool & withdrawn),
                "declined_consent": len({p for p in pool - withdrawn if last.get(p) == 0}),
                "no_consent_record": len({p for p in pool - withdrawn if p not in last})}
    return keep, excluded


def analyse(ex, items, gt, include_test=False, timeout_ms=60 * 60_000, now_ms=None):
    """Pure: the same export, items and ground truth always give the same result."""
    keep, excluded = population(ex, include_test)
    sessions = [s for s in ex["sessions"] if s["participant_id"] in keep]
    by_s = collections.defaultdict(list)
    for e in ex["events"]:
        by_s[e["session_id"]].append(e)
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    per_session, answers = [], []
    for s in sorted(sessions, key=lambda r: r["seq"]):
        ev = sorted(by_s[s["session_id"]], key=lambda e: e["seq"])
        shown, first, final, conf, changes = {}, {}, {}, {}, collections.defaultdict(list)
        for e in ev:
            if e["kind"] == "SHOWN":
                shown.setdefault(e["item_id"], e["at_ms"])
            elif e["kind"] == "ANSWER":
                first[e["item_id"]] = (e["choice"], e["at_ms"])
                final[e["item_id"]] = e["choice"]
                conf[e["item_id"]] = e["confidence"]
            elif e["kind"] == "CHANGE":
                changes[e["item_id"]].append((final.get(e["item_id"]), e["choice"]))
                final[e["item_id"]] = e["choice"]
        order = json.loads(s["order_json"])
        for pos, iid in enumerate([i for i in order if i in first]):
            ch, at = first[iid]
            answers.append({"participant": s["participant_id"], "session": s["session_id"],
                            "item": iid, "kind": items[iid]["kind"] if iid in items else None,
                            "first": ch, "final": final[iid], "changes": changes[iid],
                            "confidence": conf.get(iid), "position": pos + 1,
                            "response_ms": at - shown[iid] if iid in shown else None})
        fin = [e for e in ev if e["kind"] == "FINISH"]
        last = ev[-1]["at_ms"] if ev else None
        state = "FINISHED" if fin else ("TIMED_OUT" if last is None or
                                        now_ms - last > timeout_ms else "OPEN")
        early = bool(fin and json.loads(fin[-1]["detail_json"] or "{}").get("stopped_early"))
        t0 = min((e["at_ms"] for e in ev if e["kind"] == "SHOWN"), default=None)
        t1 = fin[-1]["at_ms"] if fin else last
        per_session.append({"session": s["session_id"], "participant": s["participant_id"],
                            "state": state, "stopped_early": early, "answered": len(first),
                            "of": len(order), "duration_s": round((t1 - t0) / 1000, 1)
                            if t0 is not None and t1 is not None else None,
                            "evidence_changed": sum(e["kind"] == "EVIDENCE_CHANGED"
                                                    for e in ev)})
    out = {"population": ("TEST principals only - a pipeline check, NOT results"
                          if include_test else "real participants (consented, not test, not "
                                               "withdrawn)"),
           "participants": len(keep), "excluded_counts_only": excluded,
           "sessions": len(per_session), "answers": len(answers)}
    rts = [a["response_ms"] for a in answers if a["response_ms"] is not None]
    by_kind = collections.defaultdict(list)
    for a in answers:
        by_kind[a["kind"]].append(a)
    out["response_ms"] = {
        "all_median_iqr": [_q(rts, .5), _q(rts, .25), _q(rts, .75)] if rts else None,
        "by_kind_median": {k: _q([a["response_ms"] for a in v if a["response_ms"] is not None],
                                 .5) for k, v in sorted(by_kind.items())},
        "by_position_median": {p: _q([a["response_ms"] for a in answers
                                      if a["position"] == p and a["response_ms"] is not None],
                                     .5) for p in sorted({a["position"] for a in answers})}}
    done = [p for p in per_session if p["answered"] == p["of"]]
    out["burden"] = {
        "items_per_session": len(items),
        "answered_per_session_median": _q([p["answered"] for p in per_session], .5),
        "session_duration_s_median_iqr": [_q([p["duration_s"] for p in per_session
                                              if p["duration_s"] is not None], x)
                                          for x in (.5, .25, .75)] if per_session else None,
        "sessions_complete": len(done),
        "sessions_abandoned": sum(1 for p in per_session if p["answered"] < p["of"]),
        "sessions_stopped_early": sum(p["stopped_early"] for p in per_session),
        "sessions_timed_out_unfinished": sum(p["state"] == "TIMED_OUT" for p in per_session),
        "abandoned_after_median_items": _q([p["answered"] for p in per_session
                                            if p["answered"] < p["of"]], .5)}
    nf = len(answers)
    out["abstentions"] = {
        "final_cant_tell_rate": _rate(sum(a["final"] == Q.NOT_SURE for a in answers), nf),
        "first_cant_tell_rate": _rate(sum(a["first"] == Q.NOT_SURE for a in answers), nf),
        "by_kind": {k: _rate(sum(a["final"] == Q.NOT_SURE for a in v), len(v))
                    for k, v in sorted(by_kind.items())},
        "by_participant": {p: _rate(sum(a["final"] == Q.NOT_SURE for a in answers
                                        if a["participant"] == p),
                                    sum(1 for a in answers if a["participant"] == p))
                           for p in sorted(keep)},
        "confidence_given": sum(a["confidence"] is not None for a in answers)}
    corr = {"answers_changed": sum(1 for a in answers if a["changes"]),
            "change_events": sum(len(a["changes"]) for a in answers),
            "participants_who_changed": len({a["participant"] for a in answers
                                             if a["changes"]}),
            "abstain_to_decided": sum(1 for a in answers if a["changes"] and
                                      a["first"] == Q.NOT_SURE and a["final"] != Q.NOT_SURE),
            "decided_to_abstain": sum(1 for a in answers if a["changes"] and
                                      a["first"] != Q.NOT_SURE and a["final"] == Q.NOT_SURE)}
    table, per_item = [], {}
    for iid in sorted(items):
        got = [a for a in answers if a["item"] == iid]
        c = collections.Counter(a["final"] for a in got)
        if c:
            table.append(c)
        dec = collections.Counter(a["final"] for a in got if a["final"] != Q.NOT_SURE)
        top = dec.most_common(1)[0] if dec else (None, 0)
        if not got:
            status = "NO_DATA"
        elif c[Q.NOT_SURE] * 2 > len(got):
            status = "ABSTAINED"
        elif top[1] * 3 >= 2 * sum(dec.values()) and len(got) >= 1:
            status = "AGREED"
        else:
            status = "CONTESTED"
        per_item[iid] = {"answers": len(got), "final": dict(sorted(c.items())),
                         "status": status, "majority_decided": top[0]}
    out["agreement_fleiss_kappa"] = fleiss_kappa(table)
    out["unresolved"] = {"items_by_status": dict(collections.Counter(
        v["status"] for v in per_item.values())), "per_item": per_item}
    if gt is None:
        out["accuracy"] = None
    else:
        out["unresolved"]["items_with_undetermined_truth"] = sorted(
            k for k, v in gt.items() if v["label"] == "UNDETERMINED" and k in items)
        scored = [a for a in answers if a["item"] in gt and gt[a["item"]]["label"]
                  != "UNDETERMINED"]
        dec = [a for a in scored if a["final"] != Q.NOT_SURE]

        def acc(xs):
            return _rate(sum(a["final"] == gt[a["item"]]["label"] for a in xs), len(xs))
        conf = collections.defaultdict(collections.Counter)
        for a in scored:
            conf[gt[a["item"]]["label"]][a["final"]] += 1
        parts = sorted({a["participant"] for a in dec})
        boot, rng = [], random.Random(SEED)
        for _ in range(BOOT if len(parts) >= 2 else 0):
            pick = [rng.choice(parts) for _ in parts]
            vals = [a["final"] == gt[a["item"]]["label"] for p in pick for a in dec
                    if a["participant"] == p]
            if vals:
                boot.append(sum(vals) / len(vals))
        for a in answers:
            if a["changes"] and a["item"] in gt and gt[a["item"]]["label"] != "UNDETERMINED":
                t = gt[a["item"]]["label"]
                if a["first"] != Q.NOT_SURE and a["final"] != Q.NOT_SURE:
                    key = ("wrong_to_right" if a["first"] != t and a["final"] == t else
                           "right_to_wrong" if a["first"] == t and a["final"] != t else
                           "wrong_to_wrong")
                    corr[key] = corr.get(key, 0) + 1
        first_dec = [a for a in scored if a["first"] != Q.NOT_SURE]
        out["accuracy"] = {
            "scored_answers": len(scored), "decided": len(dec),
            "coverage_decided_over_scored": _rate(len(dec), len(scored)),
            "accuracy_of_decided_final": acc(dec),
            "accuracy_of_decided_first": _rate(sum(a["first"] == gt[a["item"]]["label"]
                                                   for a in first_dec), len(first_dec)),
            "by_kind": {k: acc([a for a in dec if a["kind"] == k])
                        for k in sorted({a["kind"] for a in dec})},
            "confusion_truth_by_final": {t: dict(sorted(c.items()))
                                         for t, c in sorted(conf.items())},
            "participant_bootstrap_95": [_q(boot, .025), _q(boot, .975)] if boot else None,
            "bootstrap": {"seed": SEED, "replicates": len(boot)}, "participants": len(parts)}
    out["corrections"] = corr
    out["per_session"] = per_session
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--include-test", action="store_true")
    args = ap.parse_args(argv)
    cfg = HC.load()
    if cfg["instance"] != "trial":
        raise SystemExit("refused: HYBRID_IDENTITY_CONFIG must name a trial configuration")
    timeout_ms = int(cfg["trial"].get("session_timeout_minutes") or 60) * 60_000
    root = HC.store_root(cfg)
    store = TR.TrialStore(os.path.join(root, "trial", "trial.sqlite3"))
    ex = {t: store.rows(f"SELECT * FROM {t} ORDER BY seq") for t in TR._TABLE_NAMES}
    man_path = TR._abs(cfg["trial"]["manifest"])
    man = TR.load_manifest(man_path)
    items = {it["item_id"]: it for it in man["items"]}
    gt, why = load_gt(root, man)
    gt_path = os.path.join(root, GT_FILE)
    res = analyse(ex, items, gt, args.include_test, timeout_ms)
    res["inputs"] = {"trial_records_sha256": _sha(ex),
                     "manifest_sha256": TR.file_sha256(man_path),
                     "ground_truth_sha256": TR.file_sha256(gt_path) if gt else None,
                     "ground_truth": why or "independent adjudicated ground truth loaded",
                     "analysis_script_sha256": TR.file_sha256(os.path.abspath(__file__)),
                     "code_fingerprint": HC.code_fingerprint(),
                     "bootstrap_seed": SEED}
    res["result_sha256"] = _sha({k: v for k, v in res.items() if k != "per_session"
                                 and k != "inputs"})
    res["measured_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    res["footage_use_confirmed_by"] = cfg["trial"]["footage_use_confirmed_by"]
    name = "trial_analysis_TEST_ONLY.json" if args.include_test else "trial_analysis.json"
    out = os.path.join(root, name)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k not in ("per_session", "unresolved")},
                     indent=1))
    print("written", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
