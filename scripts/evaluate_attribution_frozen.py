"""
FROZEN attribution evaluation with a strict single-look guard.

    python scripts/evaluate_attribution_frozen.py --lock-policy
    python scripts/evaluate_attribution_frozen.py --preflight   checks, spends nothing
    python scripts/evaluate_attribution_frozen.py --frozen      the ONE look, if allowed
    python scripts/evaluate_attribution_frozen.py --decide      read locked evidence

`--preflight` NEVER consumes frozen access: it reports which preconditions fail and records
a refusal. Only `--frozen` can spend the budget, and it refuses if anything at all is wrong.
There is no override flag and no reset.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import sys
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import yaml                                                              # noqa: E402

from src.eval import attribution_footage as F                            # noqa: E402
from src.eval import attribution_ground_truth as G                       # noqa: E402

OUT = os.path.join(HERE, "outputs", "attribution_independent")
LOG_A = os.path.join(HERE, "ATTRIBUTION_FROZEN_ACCESS_LOG_A.json")
LOG_B = os.path.join(OUT, "frozen_access_log_b.json")


def ledger() -> F.DualFrozenLedger:
    return F.DualFrozenLedger(LOG_A, LOG_B)


# ==================================================================== lineage
def lineage_now() -> dict:
    """Everything a frozen result depends on, digested."""
    cfg_path = os.path.join(HERE, "config", "unified_pipeline.yaml")
    with open(cfg_path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    base_path = os.path.join(HERE, cfg["base_config"])
    ck = {}
    for name, path in (("racket", cfg.get("racket", {}).get("weights")),
                       ("shuttle", cfg.get("shuttle", {}).get("weights"))):
        if path and os.path.exists(path):
            ck[name] = G.digest_file(path)
    with open(base_path, encoding="utf-8") as f:
        base = yaml.safe_load(f)
    for name, path in (("person", (base.get("detector") or {}).get("weights")),
                       ("court", (base.get("court") or {}).get("checkpoint"))):
        if path and os.path.exists(path):
            ck[name] = G.digest_file(path)
    split = (G.read_json(os.path.join(HERE, "ATTRIBUTION_EVALUATION_SPLIT_MANIFEST.json"))
             or G.read_json(os.path.join(HERE,
                                         "ATTRIBUTION_EVALUATION_SPLIT_REFUSAL.json"))
             or {})
    adj = G.read_json(os.path.join(HERE, "ATTRIBUTION_ADJUDICATION.json")) or {}
    return {
        "config_digest": G.digest_file(cfg_path),
        "base_config_digest": G.digest_file(base_path),
        "checkpoint_hashes": ck,
        "attribution_block_digest": G.canonical_digest(
            {k: cfg.get(k) for k in ("player_racket_attribution",
                                     "contact_event_attribution", "racket_association")}),
        "shuttle_threshold": cfg["shuttle"]["threshold"],
        "split_digest": G.canonical_digest(
            {k: split.get(k) for k in ("SPLIT_STATUS", "clips_with_events",
                                       "independent_sessions_with_events")}),
        "labels_digest": adj.get("labels_digest"),
        "annotation_schema_digest": G.canonical_digest(
            {"pr": list(F.PLAYER_RACKET_LABELS), "ce": list(F.CONTACT_EVENT_LABELS),
             "fields": list(F.ANNOTATION_FIELDS)}),
        "evaluation_code_digest": G.digest_file(os.path.abspath(__file__)),
        "model_lineage": "player_racket_attribution/1 + contact_event_attribution/1",
    }


# ==================================================================== policy
# Every dimension is fully DEFINED and every threshold is null. The definitions are the
# work; the numbers require an authority this repository does not have.
def _dim(defn, unit, num, den, pos, neg, amb, unav):
    return {"definition": defn, "unit": unit, "numerator": num, "denominator": den,
            "positive_class": pos, "negative_class": neg, "ambiguous_handling": amb,
            "unavailable_handling": unav, "threshold": None,
            "threshold_authority": F.NOT_APPROVED,
            "parameter_source": "no approved product requirement, documented evaluation "
                                "standard or explicitly approved policy sets this bar"}


EXCL = ("excluded from BOTH numerator and denominator - not an error and not a success")
MISS = "counted as a miss: the layer made no claim"

POLICY_DIMENSIONS = {
    "PLAYER_RACKET_PRECISION": _dim(
        "of the events the layer named a player for, how many named the player the "
        "adjudicated label names", "rate", "events where the named player equals the "
        "adjudicated player", "events with an ATTRIBUTED prediction and a settled label",
        "SAME_PLAYER with the matching letter", "DIFFERENT_PLAYER or NO_ASSOCIATION",
        EXCL, EXCL),
    "PLAYER_RACKET_RECALL": _dim(
        "of the events with a genuine player-racket pair, how many the layer named "
        "correctly", "rate", "correctly named events", "events labelled SAME_PLAYER",
        "SAME_PLAYER", "NO_ASSOCIATION", EXCL, MISS),
    "PLAYER_RACKET_F1": _dim(
        "harmonic mean of the two above", "rate", "-", "-", "-", "-", EXCL, EXCL),
    "CONTACT_EVENT_ATTRIBUTION_ACCURACY": _dim(
        "of the events with an adjudicated contact and a named player, how many the layer "
        "attributed to that player", "rate", "correctly attributed contacts",
        "events whose contact label names a player", "the named player",
        "any other player or NO_PLAYER_ATTRIBUTABLE", EXCL, MISS),
    "WRONG_PLAYER_RATE": _dim(
        "of the events the layer named a player for, how many named a DIFFERENT player "
        "from the label", "rate", "wrong-player events",
        "events with an ATTRIBUTED prediction and a settled label",
        "-", "DIFFERENT_PLAYER", EXCL, EXCL),
    "FALSE_ATTRIBUTION_RATE": _dim(
        "of the events the layer named a player for, how many were on a racket the "
        "adjudicated label says is not associated with anyone at all - a racket detector "
        "false positive propagated into an attribution", "rate",
        "events labelled NO_ASSOCIATION with an ATTRIBUTED prediction",
        "events with an ATTRIBUTED prediction and a settled label",
        "-", "NO_ASSOCIATION", EXCL, EXCL),
    "DECISION_COVERAGE": _dim(
        "share of settled events on which the layer made any decision at all", "rate",
        "events with an ATTRIBUTED or REJECTED prediction", "settled events",
        "-", "-", EXCL, "counted in the denominator"),
    "AMBIGUITY_RATE": _dim(
        "share of settled events the layer answered AMBIGUOUS on", "rate",
        "AMBIGUOUS predictions", "settled events", "-", "-", EXCL, EXCL),
    "CROSS_CLIP_GENERALIZATION": _dim(
        "number of independent SESSIONS contributing settled frozen events", "count",
        "independent sessions with >= 1 settled event", "1", "-", "-", EXCL, EXCL),
    "SAMPLE_ADEQUACY": _dim(
        "structural adequacy of the frozen sample", "boolean", "-", "-", "-", "-",
        EXCL, EXCL),
    "FROZEN_INTEGRITY": _dim(
        "both access logs agree and the effective count is exactly 1 after the look",
        "boolean", "-", "-", "-", "-", "n/a", "n/a"),
}


def stage_lock(a) -> int:
    doc = F.build_policy(POLICY_DIMENSIONS, lineage_now(), approved_by=None,
                         locked_at=None)
    doc["what_would_lock_this"] = [
        "a product owner writes a number against each dimension and records the decision",
        "each number carries one of "
        f"{list(F.APPROVED_AUTHORITIES)}",
        "the file is locked BEFORE the frozen split is scored and its digest is recorded "
        "in both access logs at the moment of the look",
    ]
    doc["built_at_local_time"] = F.now_local()
    G.write_json(os.path.join(HERE, "ATTRIBUTION_PROMOTION_POLICY.json"), doc)
    print("-> ATTRIBUTION_PROMOTION_POLICY.json")
    print(f"  PROMOTION_POLICY {doc['PROMOTION_POLICY']}  unmet {len(doc['unmet'])}  "
          f"digest {doc['policy_digest'][:16]}")
    return 0


# ==================================================================== preconditions
def preconditions() -> dict:
    split_manifest = G.read_json(
        os.path.join(HERE, "ATTRIBUTION_EVALUATION_SPLIT_MANIFEST.json"))
    split = split_manifest or G.read_json(
        os.path.join(HERE, "ATTRIBUTION_EVALUATION_SPLIT_REFUSAL.json")) or {}
    policy = G.read_json(os.path.join(HERE, "ATTRIBUTION_PROMOTION_POLICY.json")) or {}
    foot = G.read_json(os.path.join(HERE, "ATTRIBUTION_FOOTAGE_LEAKAGE_AUDIT.json")) or {}
    ev = G.read_json(os.path.join(HERE, "ATTRIBUTION_EVENT_LEAKAGE_AUDIT.json")) or {}
    adj = G.read_json(os.path.join(HERE, "ATTRIBUTION_ADJUDICATION.json")) or {}
    roster = F.ReviewerRoster.from_dict(
        G.read_json(os.path.join(HERE, "ATTRIBUTION_REVIEWER_REGISTRY.json")) or {})
    lock = F.verify_lock(policy, lineage_now())
    led = ledger()
    integrity = led.integrity()
    frozen_clean = all(
        r.get(F.SELECTION_HISTORY_INDEPENDENT)
        for c, r in (foot.get("clips") or {}).items()
        if c in set(split.get("clips_with_events") or []))
    state = {
        "split is valid": (split_manifest is not None
                           and split.get("SPLIT_STATUS") == F.SPLIT_VALID),
        "policy is locked": policy.get("PROMOTION_POLICY") == "LOCKED",
        "provenance audit passes": bool(foot) and not any(
            r["disqualifying"] for r in (foot.get("clips") or {}).values()),
        "reviewer requirements pass": roster.independent_human_reviewers() >= 2
        and adj.get("settled", 0) >= 1,
        "leakage audit passes": ev.get("LEAKAGE_STATUS") == "CLEAN",
        # These two are gated on the LOCK, not on a comparison: with no lock there is no
        # baseline, and reporting them as mutations would send somebody hunting a change
        # that never happened. `lock_state` carries which of the two situations this is.
        "config digest unchanged": lock["lock_intact"],
        "checkpoint hashes unchanged": lock["lock_intact"],
        "frozen clips free of selection history": bool(frozen_clean),
        "frozen access budget unspent": integrity["effective_access_count"] == 0,
    }
    rep = F.frozen_preconditions(state)
    rep["lock_check"] = lock
    rep["lock_state_note"] = (
        "config/checkpoint gates FAIL because there is no locked baseline to compare "
        "against, NOT because anything moved. lock_check.lock_state says which."
        if lock.get("lock_state") == "NO_LOCK_TO_VERIFY" else
        "config/checkpoint gates reflect a real comparison against the locked lineage.")
    rep["ledger"] = integrity
    rep["independent_human_reviewers"] = roster.independent_human_reviewers()
    rep["settled_labels"] = adj.get("settled", 0)
    rep["split_status"] = split.get("SPLIT_STATUS")
    return rep


def stage_preflight(a) -> int:
    rep = preconditions()
    eid = G.canonical_digest(lineage_now())[:16]
    if not rep["may_open"]:
        ledger().record_refusal(eid, rep["failed"])
    rep["evaluation_id"] = eid
    rep["frozen_access_count"] = ledger().access_count()
    rep["FROZEN_EVALUATION"] = ("MAY_OPEN" if rep["may_open"] else "REFUSED_NOT_OPENED")
    rep["built_at_local_time"] = F.now_local()
    G.write_json(os.path.join(OUT, "frozen_preflight.json"), rep)
    print("-> outputs/attribution_independent/frozen_preflight.json")
    print(f"  {rep['FROZEN_EVALUATION']}  access count {rep['frozen_access_count']}  "
          f"failed {len(rep['failed'])}")
    for f in rep["failed"]:
        print(f"    FAIL  {f}")
    return 0


# ==================================================================== frozen metrics
def frozen_metrics(rows: List[dict]) -> dict:
    """Event-level metrics with SESSION-level resampling. Never packet bootstrapping."""
    sessions = sorted({r["session_id"] for r in rows})

    def per_session(pred, truth):
        out = []
        for s in sessions:
            sub = [r for r in rows if r["session_id"] == s]
            den = sum(1 for r in sub if pred(r))
            out.append((sum(1 for r in sub if pred(r) and truth(r)), den))
        return out

    named = [r for r in rows if r["prediction"] == "ATTRIBUTED"]
    correct = [r for r in named if r["truth"] == F.PR_SAME_PLAYER
               and r["pred_letter"] == r["truth_letter"]]
    wrong = [r for r in named if r["truth"] == F.PR_SAME_PLAYER
             and r["pred_letter"] != r["truth_letter"]]
    false_assoc = [r for r in named if r["truth"] == F.PR_NO_ASSOCIATION]
    positives = [r for r in rows if r["truth"] == F.PR_SAME_PLAYER]
    recalled = [r for r in positives if r["prediction"] == "ATTRIBUTED"
                and r["pred_letter"] == r["truth_letter"]]

    def m(name, num, den, pc):
        return {"metric": name, "numerator": len(num), "denominator": len(den),
                "value": round(len(num) / len(den), 4) if den else None,
                "wilson_ci95": G.wilson_interval(len(num), len(den)),
                "session_bootstrap_ci95": G.clip_bootstrap(pc),
                "independent_sessions": len([1 for _, d in pc if d > 0])}

    p = m("player_racket_precision", correct, named,
          per_session(lambda r: r in named, lambda r: r in correct))
    rc = m("player_racket_recall", recalled, positives,
           per_session(lambda r: r in positives, lambda r: r in recalled))
    f1 = (round(2 * p["value"] * rc["value"] / (p["value"] + rc["value"]), 4)
          if p["value"] and rc["value"] else None)
    ce_named = [r for r in rows if r["contact_truth"] in
                (F.CE_PLAYER_A, F.CE_PLAYER_B, F.CE_OTHER_PLAYER)]
    ce_correct = [r for r in ce_named if r.get("contact_correct")]
    per_sess_rows = {}
    for s in sessions:
        sub = [r for r in rows if r["session_id"] == s]
        per_sess_rows[s] = {
            "events": len(sub),
            "attributed": sum(1 for r in sub if r["prediction"] == "ATTRIBUTED"),
            "correct": sum(1 for r in sub if r in correct),
            "wrong_player": sum(1 for r in sub if r in wrong)}
    return {
        "unit": "PHYSICAL EVENT", "resampling_unit": "SESSION",
        "resampling_note": "events inside one session share court, camera, lighting and "
                           "players; resampling events would narrow the interval on "
                           "evidence that is not there.",
        "player_racket_attribution": {
            "precision": p, "recall": rc, "f1": f1,
            "false_association_rate": m("false_association_rate", false_assoc, named,
                                        per_session(lambda r: r in named,
                                                    lambda r: r in false_assoc)),
            "wrong_player_rate": m("wrong_player_rate", wrong, named,
                                   per_session(lambda r: r in named,
                                               lambda r: r in wrong)),
            "ambiguous_prediction_rate": round(
                sum(1 for r in rows if r["prediction"] == "AMBIGUOUS") / len(rows), 4)
            if rows else None,
            "unavailable_rate": round(
                sum(1 for r in rows if r["prediction"] == "UNAVAILABLE") / len(rows), 4)
            if rows else None,
        },
        "contact_event_attribution": {
            "accuracy": m("contact_event_accuracy", ce_correct, ce_named,
                          per_session(lambda r: r in ce_named,
                                      lambda r: r in ce_correct)),
            "coverage": round(len(ce_named) / len(rows), 4) if rows else None,
            "ambiguous_rate": round(
                sum(1 for r in rows if r["contact_truth"] == F.CE_AMBIGUOUS) / len(rows), 4)
            if rows else None,
        },
        "per_session": per_sess_rows,
        "narrow_interval_warning":
            f"{len(sessions)} independent session(s) contribute. A narrow interval on a "
            f"handful of sessions is a statement about those sessions, not about badminton.",
    }


def error_taxonomy(rows: List[dict]) -> dict:
    items = []
    for r in rows:
        fam = None
        if r["prediction"] == "ATTRIBUTED" and r["truth"] == F.PR_SAME_PLAYER \
                and r["pred_letter"] != r["truth_letter"]:
            fam = "WRONG_PLAYER"
        elif r["prediction"] == "ATTRIBUTED" and r["truth"] == F.PR_NO_ASSOCIATION:
            fam = "FALSE_RACKET_DETECTION"
        elif r["truth"] == F.PR_SAME_PLAYER and r["prediction"] != "ATTRIBUTED":
            codes = " ".join(r.get("reason_codes") or [])
            fam = ("RECOVERED_PLAYER_POLICY" if "RECOVERED" in codes else
                   "PREDICTED_TRACK" if "PREDICTION" in codes else
                   "MULTIPLE_PLAYERS" if "AMBIGUITY" in codes else "OTHER")
        elif r["truth"] in F.UNSETTLED_PR:
            fam = "AMBIGUOUS_EVIDENCE"
        if fam:
            items.append({"event_id": r["event_id"], "clip_id": r["clip_id"],
                          "session_id": r["session_id"], "ground_truth": r["truth"],
                          "prediction": r["prediction"], "failure_family": fam,
                          "reason": (r.get("reason_codes") or [None])[0]})
    return {"families": list(F.ERROR_FAMILIES),
            "items": items,
            "counts": dict(sorted(collections.Counter(
                i["failure_family"] for i in items).items()))}


def stage_frozen(a) -> int:
    rep = preconditions()
    eid = G.canonical_digest(lineage_now())[:16]
    led = ledger()
    if not rep["may_open"]:
        led.record_refusal(eid, rep["failed"])
        doc = {**rep, "FROZEN_EVALUATION": F.DECISION_REFUSED,
               "evaluation_id": eid,
               "frozen_access_count": led.access_count(),
               "budget_spent": False,
               "why": "a refused evaluation consumes nothing. The single look is spent "
                      "only by an evaluation that actually scores the frozen split.",
               "built_at_local_time": F.now_local()}
        G.write_json(os.path.join(HERE, "ATTRIBUTION_FROZEN_EVALUATION.json"), doc)
        print("-> ATTRIBUTION_FROZEN_EVALUATION.json")
        print(f"  REFUSED_NOT_OPENED  access count {doc['frozen_access_count']}")
        for f in rep["failed"]:
            print(f"    FAIL  {f}")
        return 0
    # ---- the ONE look
    info = led.open_once(eid, lineage_now())
    rows = _frozen_rows()
    metrics = frozen_metrics(rows)
    doc = {"FROZEN_EVALUATION": "PERFORMED", "evaluation_id": eid,
           "frozen_access_count": info["effective_access_count"],
           "ledger": info, "metrics": metrics,
           "error_taxonomy": error_taxonomy(rows),
           "events_scored": len(rows), "built_at_local_time": F.now_local()}
    G.write_json(os.path.join(HERE, "ATTRIBUTION_FROZEN_EVALUATION.json"), doc)
    print(f"  PERFORMED  access count {doc['frozen_access_count']}")
    return 0


def _frozen_rows() -> List[dict]:
    """Join adjudicated labels to predictions for the frozen sessions only."""
    adj = G.read_json(os.path.join(HERE, "ATTRIBUTION_ADJUDICATION.json")) or {}
    split = G.read_json(
        os.path.join(HERE, "ATTRIBUTION_EVALUATION_SPLIT_MANIFEST.json")) or {}
    frozen = set(split.get("frozen_sessions") or [])
    groups = G.read_json(os.path.join(HERE, "ATTRIBUTION_EVENT_GROUPS.json")) or {}
    byev = {e["event_id"]: e for e in groups.get("events", [])}
    preds = G.read_json(os.path.join(OUT, "predictions.json")) or {}
    man = G.read_json(os.path.join(OUT, "packet_manifest.json")) or {}
    packets = {p["event_id"]: p for p in man.get("packets", [])}
    rows = []
    for r in adj.get("adjudications", []):
        if r["outcome"] not in F.SETTLED_OUTCOMES or not r.get("final_label"):
            continue
        e = byev.get(r["event_id"])
        if not e or e.get("session_id") not in frozen:
            continue
        p = packets.get(r["event_id"], {})
        key = f"{e['clip_id']}|{e['player_track_id']}|{e['peak_frame']}"
        pred = preds.get(key) or {"status": "UNAVAILABLE"}
        l2t = {k: int(v) for k, v in (p.get("_letter_to_track") or {}).items()}
        letter_of = {v: k for k, v in l2t.items()}
        rows.append({
            "event_id": r["event_id"], "clip_id": e["clip_id"],
            "session_id": e.get("session_id"),
            "truth": r["final_label"]["player_racket_label"],
            "truth_letter": r["final_label"].get("player_letter"),
            "contact_truth": r["final_label"]["contact_event_label"],
            "contact_correct": (
                r["final_label"].get("contact_player_letter") is not None
                and letter_of.get(pred.get("player_track_id"))
                == r["final_label"].get("contact_player_letter")),
            "prediction": pred.get("status"),
            "pred_letter": letter_of.get(pred.get("player_track_id")),
            "reason_codes": pred.get("reason_codes") or [],
        })
    return rows


# ==================================================================== decide
def stage_decide(a) -> int:
    rep = preconditions()
    policy = G.read_json(os.path.join(HERE, "ATTRIBUTION_PROMOTION_POLICY.json")) or {}
    frozen = G.read_json(os.path.join(HERE, "ATTRIBUTION_FROZEN_EVALUATION.json")) or {}
    split = (G.read_json(os.path.join(HERE, "ATTRIBUTION_EVALUATION_SPLIT_MANIFEST.json"))
             or G.read_json(os.path.join(HERE,
                                         "ATTRIBUTION_EVALUATION_SPLIT_REFUSAL.json"))
             or {})
    adequacy = split.get("sample_adequacy") or {"SAMPLE_ADEQUACY": "NOT_APPROVED"}
    measured = None
    if frozen.get("FROZEN_EVALUATION") == "PERFORMED":
        m = frozen["metrics"]
        pr = m["player_racket_attribution"]
        measured = {
            "PLAYER_RACKET_PRECISION": pr["precision"]["value"],
            "PLAYER_RACKET_RECALL": pr["recall"]["value"],
            "PLAYER_RACKET_F1": pr["f1"],
            "CONTACT_EVENT_ATTRIBUTION_ACCURACY":
                m["contact_event_attribution"]["accuracy"]["value"],
            "WRONG_PLAYER_RATE": pr["wrong_player_rate"]["value"],
            "DECISION_COVERAGE": (1.0 - (pr["unavailable_rate"] or 0.0)),
            "AMBIGUITY_RATE": pr["ambiguous_prediction_rate"],
            "CROSS_CLIP_GENERALIZATION": len(m["per_session"]),
            "SAMPLE_ADEQUACY": 1.0 if adequacy.get("SAMPLE_ADEQUACY") == "PASS" else 0.0,
            "FROZEN_INTEGRITY":
                1.0 if frozen["ledger"]["FROZEN_INTEGRITY"] == "PASS" else 0.0,
        }
    gates = {k: v for k, v in rep["preconditions"].items()}
    decision = F.decide(gates, measured, policy, adequacy,
                        frozen.get("ledger") or ledger().integrity())
    decision["frozen_access_count"] = ledger().access_count()
    decision["split_status"] = split.get("SPLIT_STATUS")
    decision["independent_human_reviewers"] = rep["independent_human_reviewers"]
    decision["settled_labels"] = rep["settled_labels"]
    decision["production_state"] = {
        "player_racket_attribution.enabled": False,
        "contact_event_attribution.enabled": False,
        "mode": "experimental", "action": "observe",
        "note": "unchanged by this workflow and unchanged by this decision."}
    decision["built_at_local_time"] = F.now_local()
    G.write_json(os.path.join(HERE, "ATTRIBUTION_PROMOTION_DECISION.json"), decision)
    print("-> ATTRIBUTION_PROMOTION_DECISION.json")
    print(f"  DECISION {decision['DECISION']}  reason {decision['reason']}")
    return 0


STAGES = [("lock-policy", stage_lock), ("preflight", stage_preflight),
          ("frozen", stage_frozen), ("decide", stage_decide)]


def main() -> int:
    ap = argparse.ArgumentParser()
    for n, _ in STAGES:
        ap.add_argument(f"--{n}", action="store_true", dest=n.replace("-", "_"))
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    ran = 0
    for n, fn in STAGES:
        if getattr(a, n.replace("-", "_")):
            print(f"\n== {n} ==")
            rc = fn(a)
            ran += 1
            if rc:
                return rc
    if not ran:
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
