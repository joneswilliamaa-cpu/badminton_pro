"""
Ground-truth evaluation driver for CONTACT, RALLY, ATTRIBUTION and SHOT.

    python scripts/run_ground_truth_evaluation.py --all
    python scripts/run_ground_truth_evaluation.py --register --audit --split ...

STAGES, IN THE ONLY ORDER THEY MAY RUN
    register -> audit -> annotate-check -> agreement -> adjudicate -> split
             -> policy-check -> lock -> frozen

    The driver REFUSES an invalid order. `--frozen` before `--lock` is a ConfigError, not a
    warning, because the whole value of a frozen evaluation is that nothing about it was
    decided after seeing it.

WHAT THIS RUN WILL DO TODAY
    Refuse. There are zero registered independent human reviewers and zero settled labels in
    this repository, so there is nothing to evaluate against and no authority has declared
    what passing would mean. Every stage still runs, produces its artefact, and names its
    blocker - a refusal that explains itself is the deliverable when the evidence does not
    exist yet.

WHAT IT WILL NOT DO
    Fabricate a label, register the implementation as a reviewer, invent a threshold, or
    write a frozen manifest that could not support an evaluation.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src.eval import ground_truth_workflow as G                          # noqa: E402

OUT = os.path.join(HERE, "outputs", "ground_truth_evaluation")

# The order is the contract. A stage may only run once every stage before it has.
STAGE_ORDER = ("register", "audit", "annotate_check", "agreement", "adjudicate",
               "split", "policy_check", "lock", "frozen")

POLICY_PATH = os.path.join(HERE, "EVALUATION_POLICY.json")


def write(name: str, doc: Any, sub: Optional[str] = None) -> None:
    path = os.path.join(HERE, sub, name) if sub else os.path.join(HERE, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, default=str)
    print(f"   -> {os.path.relpath(path, HERE)}")


def write_text(name: str, text: str, sub: Optional[str] = None) -> None:
    path = os.path.join(HERE, sub, name) if sub else os.path.join(HERE, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"   -> {os.path.relpath(path, HERE)}")


def load(name: str) -> dict:
    p = os.path.join(HERE, name)
    if not os.path.exists(p):
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:                                                    # noqa: BLE001
        return {}


def state_path() -> str:
    return os.path.join(OUT, "_stage_state.json")


def read_state() -> dict:
    p = state_path()
    if not os.path.exists(p):
        return {"completed": []}
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def mark_done(stage: str) -> None:
    st = read_state()
    if stage not in st["completed"]:
        st["completed"].append(stage)
    os.makedirs(OUT, exist_ok=True)
    with open(state_path(), "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1)


def require_order(stage: str) -> None:
    """A stage may only run once every earlier stage has. Refuses loudly otherwise."""
    done = set(read_state()["completed"])
    idx = STAGE_ORDER.index(stage)
    missing = [s for s in STAGE_ORDER[:idx] if s not in done]
    if missing:
        raise G.StageOrderError(
            f"--{stage.replace('_', '-')} cannot run before {missing}. The order exists so "
            f"nothing about the frozen evaluation is decided after seeing it; running out "
            f"of order would make the result uninterpretable rather than merely untidy.")


# ==================================================================== existing corpus
def _values(node) -> List[dict]:
    """Both artefacts key their entries by id, so a list assumption finds nothing."""
    if isinstance(node, dict):
        return [v for v in node.values() if isinstance(v, dict)]
    if isinstance(node, list):
        return [v for v in node if isinstance(v, dict)]
    return []


def existing_clips() -> List[dict]:
    """
    The clips this repository has ALREADY USED for development, tuning or evaluation.

    These are the COMPARISON set for leakage, not candidates. They are exactly the footage
    a new evaluation clip must not overlap with.
    """
    known, seen = [], set()
    for c in _values(load("CONTACT_CLIP_INVENTORY.json").get("clips")):
        cid = c.get("clip_id")
        if cid and cid not in seen:
            seen.add(cid)
            known.append({"clip_id": cid,
                          "session_id": c.get("session_id") or cid,
                          "source": c.get("source_video") or c.get("path") or "",
                          "file_digest": c.get("source_file_sha256")
                          or c.get("immutable_identifier")})
    return known


def independent_candidates() -> List[dict]:
    """
    Footage already registered BEFORE inspection and marked selection-history independent.

    This repository has 848 such videos from one published research dataset. They satisfy
    pre-registration and selection independence; whether they can support a SPLIT is a
    separate question the split builder answers, and the answer turns on how many distinct
    SESSIONS they represent.
    """
    out = []
    for v in _values(load("ATTRIBUTION_FOOTAGE_REGISTRY.json").get("videos")):
        if v.get("selection_history_status") != "SELECTION_HISTORY_INDEPENDENT":
            continue
        out.append({
            "clip_id": v.get("video_id"),
            # THE SESSION IS THE SOURCE DATASET. 848 clips cut from one published corpus
            # are one session, not 848: they share capture conditions, players and venue,
            # so treating them as independent sessions would manufacture diversity that
            # does not exist.
            "session_id": v.get("source_id"),
            "source": v.get("path") or "",
            "file_digest": v.get("sha256"),
            "selection_history_status": v.get("selection_history_status"),
            "registered_before_inspection": v.get("registered_before_inspection"),
            "pre_registration_violation": v.get("pre_registration_violation"),
            "prior_analytical_use": v.get("prior_analytical_use"),
            "evaluation_role": FROZEN_CANDIDATE_ROLE,
            "annotation_status": "NOT_ANNOTATED",
        })
    return out


FROZEN_CANDIDATE_ROLE = G.FROZEN_CANDIDATE


# ==================================================================== stages
def stage_register(a) -> int:
    """
    Register evaluation CANDIDATES before anything looks at them.

    No new independent footage has been supplied to this repository, so there is nothing to
    register. The registry is written anyway, empty, because "we registered nothing" and
    "we never ran registration" are different facts.
    """
    reg = G.CorpusRegistry()
    new_paths: List[str] = list(a.new_clip or [])
    for i, p in enumerate(new_paths):
        reg.register(clip_id=f"new_{i:03d}_{os.path.basename(p)[:24]}",
                     session_id=f"session_new_{i:03d}", source=p, path=p,
                     declared_domain="badminton",
                     registration_timestamp="SUPPLIED_AT_REGISTRATION",
                     evaluation_role=G.FROZEN_CANDIDATE)
    prior = independent_candidates()
    known = existing_clips()
    sessions = sorted({c["session_id"] for c in prior if c.get("session_id")})
    doc = reg.to_dict()
    doc.update({
        "newly_supplied_clips": len(new_paths),
        "previously_registered_independent_clips": len(prior),
        "previously_registered_sessions": len(sessions),
        "session_ids": sessions,
        "candidates": prior + reg.entries,
        "candidate_count": len(prior) + len(reg.entries),
        "known_existing_clips": len(known),
        "state": "CANDIDATES_PRESENT" if (prior or new_paths) else "EMPTY",
        "pre_registration": {
            "registered_before_inspection": sum(
                1 for c in prior if c.get("registered_before_inspection")),
            "violations": sum(1 for c in prior
                              if c.get("pre_registration_violation")),
        },
        "session_finding":
            (f"{len(prior)} independent clips resolve to {len(sessions)} session(s). A "
             f"session is the capture context - source dataset, venue, players, camera - "
             f"and clips cut from one published corpus share all of it. Counting them as "
             f"{len(prior)} independent sessions would manufacture diversity that does not "
             f"exist, and a session-disjoint three-way split needs at least three."
             if prior else "no independent candidates are registered"),
        "pre_registration_rule":
            "a clip is registered BEFORE decoding, inference or inspection, with role "
            "UNASSIGNED or FROZEN_CANDIDATE. A role assigned after seeing model behaviour "
            "is not an independent split.",
    })
    write("EVALUATION_CORPUS_REGISTRY.json", doc)
    mark_done("register")
    print(f"   candidates: {doc['candidate_count']} "
          f"({doc['previously_registered_independent_clips']} previously registered "
          f"independent + {len(new_paths)} newly supplied)")
    print(f"   distinct sessions among candidates: "
          f"{doc['previously_registered_sessions']} {sessions}")
    print(f"   known already-used clips for leakage comparison: {len(known)}")
    return 0


def stage_audit(a) -> int:
    """Footage leakage and transitive selection provenance."""
    require_order("audit")
    reg = load("EVALUATION_CORPUS_REGISTRY.json")
    candidates = reg.get("candidates") or reg.get("entries") or []
    known = existing_clips()
    leak = G.footage_leakage_audit(candidates, known)
    write("FOOTAGE_LEAKAGE_AUDIT.json", leak)

    # ---- provenance graph, built from what this repository actually records
    g = G.SelectionProvenanceGraph()
    g.add("shuttle_threshold_0.55", "parameter",
          source_clips=["video1_kff", "video2_edwin", "video4_allindia",
                        "video5", "video6"],
          selection_operation="threshold sweep by F1 on a validation split",
          node_digest="shuttle/0.55")
    g.add("camera_cut_detector", "component",
          source_clips=["video1_kff", "video2_edwin"],
          selection_operation="cut-detector tuning")
    g.add("person_detector", "component", source_clips=[],
          selection_operation="pretrained, no clip selection recorded")
    g.add("pose_quality_thresholds", "parameter",
          source_clips=["video1_kff", "video2_edwin"],
          selection_operation="quality gate calibration")
    for node, deps in (
            ("contact_detection_params", ["shuttle_threshold_0.55"]),
            ("contact_event_segmentation_params", ["contact_detection_params"]),
            ("player_racket_attribution_params", ["person_detector"]),
            ("contact_event_attribution_params", ["contact_event_segmentation_params",
                                                  "player_racket_attribution_params"]),
            ("shot_feature_params", ["contact_event_segmentation_params"]),
            ("shot_classification_model", ["shot_feature_params"]),
            ("rally_segmentation_params", ["shuttle_threshold_0.55",
                                           "camera_cut_detector"]),
            ("player_performance_params", ["person_detector"]),
            ("match_analytics_params", ["rally_segmentation_params",
                                        "player_performance_params"])):
        g.add(node, "parameter_set", source_clips=[],
              selection_operation="declared for measurement, not calibrated")
        for d in deps:
            g.depends(node, d)

    evaluated = ["contact_detection_params", "contact_event_segmentation_params",
                 "player_racket_attribution_params", "contact_event_attribution_params",
                 "shot_feature_params", "shot_classification_model",
                 "rally_segmentation_params", "player_performance_params",
                 "match_analytics_params"]
    prov = g.contaminated_clips(evaluated)
    prov.update({
        "graph_nodes": g.nodes, "graph_edges": {k: v for k, v in g.edges.items()},
        "evaluated_parameters": evaluated,
        "first_node_contaminated_clips": sorted(
            {c for n in evaluated for c in (g.nodes[n]["source_clips"] or [])}),
        "why_the_two_differ":
            "a first-node audit asks only which clips a parameter was directly selected "
            "against, and every parameter above was DECLARED rather than selected, so it "
            "reports none. Resolved through the detectors those parameters consume, most "
            "of the corpus is implicated.",
    })
    write("SELECTION_PROVENANCE_GRAPH.json", prov)

    contaminated = prov["contaminated_clips"]
    write_text("SELECTION_PROVENANCE_AUDIT.md", f"""# Selection provenance audit

Resolution: **TRANSITIVE**. Contamination flows through every edge, so resolution follows
every edge rather than stopping at the first node.

## The two answers this audit can give

| method | contaminated clips |
|---|---|
| first node only | `{prov['first_node_contaminated_clips']}` |
| **transitive** | `{contaminated}` |

{prov['why_the_two_differ']}

## Per parameter

| parameter | resolved source clips | provenance |
|---|---|---|
{chr(10).join(f"| `{n}` | `{prov['per_node'][n]['source_clips']}` | "
              f"{prov['per_node'][n].get('provenance')} |" for n in evaluated)}

## Consequence

{len(contaminated)} clip(s) cannot serve as independent evaluation footage for any layer
whose parameters resolve to them. Re-partitioning the existing corpus would produce a split
that is disjoint by clip id and contaminated by provenance — which is the failure this audit
exists to make visible.

Parameters with no provenance node are marked `PROVENANCE_UNVERIFIED` and never silently
counted as independent.
""")
    mark_done("audit")
    print(f"   leakage: {leak['severity_counts']} | independent={leak['independent']}")
    print(f"   provenance: transitive contamination = {len(contaminated)} clip(s) "
          f"{contaminated}")
    return 0


def stage_annotate_check(a) -> int:
    """Reviewer registry, annotation presence and label contamination."""
    require_order("annotate_check")
    reviewers = G.ReviewerRegistry()
    # NOTHING IS REGISTERED HERE. Registering the implementation, or the same person twice,
    # is precisely what the identity rule exists to prevent.
    rdoc = reviewers.to_dict()
    rdoc.update({
        "state": "EMPTY",
        "why_empty":
            "no independent human reviewer has been registered. This implementation is not "
            "a reviewer and may not register as one: agreement between two instances of the "
            "same process measures nothing, and a model's reading of footage is exactly the "
            "prediction the evaluation is supposed to test.",
        "existing_repository_state": {
            "contact_reviewers": (load("ATTRIBUTION_REVIEWER_REGISTRY.json")
                                  .get("independent_human_reviewers")),
            "contact_labels_settled": (load("CONTACT_GROUND_TRUTH_FINAL.json")
                                       .get("labels_settled")),
        },
    })
    write("REVIEWER_REGISTRY.json", rdoc)

    # ---- corpora, one per domain. All empty, all written.
    counts = {}
    for domain, labels in (("contact", G.CONTACT_LABELS), ("rally", G.RALLY_STATUSES),
                           ("attribution", G.ATTRIBUTION_LABELS), ("shot", G.SHOT_LABELS)):
        existing_candidates = 0
        if domain == "contact":
            existing_candidates = int(load("CONTACT_GROUND_TRUTH_FINAL.json")
                                      .get("unique_physical_contact_events") or 0)
        doc = {
            "corpus_version": G.WORKFLOW_VERSION, "domain": domain,
            "unit": {"contact": "physical contact incident",
                     "rally": "human-annotated rally interval",
                     "attribution": "physical event plus responsible player",
                     "shot": "physical shot event plus human label"}[domain],
            "label_vocabulary": list(labels),
            "protocol_version": G.PROTOCOL_VERSION,
            "events": [],
            "annotated_events": 0,
            "candidate_events_awaiting_review": existing_candidates,
            "candidate_note":
                "candidate events are model-proposed incidents queued for human review. "
                "They are NOT labels and are never counted as ground truth.",
            "reviewers": [],
            "state": "EMPTY",
            "why_empty": "no independent human reviewer has produced a label for this "
                         "domain.",
        }
        write(f"{domain.upper()}_GROUND_TRUTH_CORPUS.json", doc)
        counts[domain] = {"annotated": 0, "candidates": existing_candidates}

    contam = G.label_contamination_audit([], declared=None)
    write("LABEL_CONTAMINATION_AUDIT.json", {
        **contam,
        "annotations_audited": 0,
        "conclusion": "every check is UNVERIFIED because there are no labels and no process "
                      "asserting how they were made. UNVERIFIED blocks use as ground truth "
                      "exactly as FAIL does.",
    })
    mark_done("annotate_check")
    print(f"   reviewers: {rdoc['independent_human_reviewers']} independent human")
    print(f"   annotated events: {sum(c['annotated'] for c in counts.values())} "
          f"(candidates awaiting review: "
          f"{sum(c['candidates'] for c in counts.values())})")
    return 0


def stage_agreement(a) -> int:
    """Inter-reviewer agreement, per domain."""
    require_order("agreement")
    reg = load("REVIEWER_REGISTRY.json")
    humans = reg.get("independent_human_ids") or []
    out = {"agreement_version": G.WORKFLOW_VERSION,
           "independent_human_reviewers": len(humans),
           "domains": {d: G.agreement_report(d, {}, humans) for d in G.DOMAINS},
           "what_this_is_not":
               "agreement is not accuracy. It answers whether reviewers agree with each "
               "other, never whether the model is correct.",
           "state": G.NOT_MEASURED}
    write("INTER_REVIEWER_AGREEMENT.json", out)
    mark_done("agreement")
    print(f"   agreement: {out['state']} ({len(humans)} independent human reviewers)")
    return 0


def stage_adjudicate(a) -> int:
    """Adjudication of reviewer disagreements."""
    require_order("adjudicate")
    ledger = G.AdjudicationLedger()
    doc = ledger.to_dict()
    doc.update({
        "state": "NOT_APPLICABLE",
        "why": "adjudication resolves disagreements between two independent readings. With "
               "zero reviewers there are no readings, so there is nothing to adjudicate - "
               "which is different from having adjudicated everything.",
    })
    write("ADJUDICATION_RECORD.json", doc)
    mark_done("adjudicate")
    print(f"   adjudication: {doc['state']} (queued {doc['queued']}, "
          f"adjudicated {doc['adjudicated']})")
    return 0


def stage_split(a) -> int:
    """Build a clip- and session-disjoint split, or refuse."""
    require_order("split")
    reg = load("EVALUATION_CORPUS_REGISTRY.json")
    prov = load("SELECTION_PROVENANCE_GRAPH.json")
    rev = load("REVIEWER_REGISTRY.json")
    policy = G.load_evaluation_policy(POLICY_PATH)
    cands = reg.get("candidates") or reg.get("entries") or []
    adequacy = G.adequacy_check(
        {"physical_events": 0, "independent_clips": len(cands),
         "independent_sessions": len({c.get("session_id") for c in cands
                                      if c.get("session_id")}),
         "positives": 0, "negatives": 0, "ambiguous": 0,
         "players": 0, "shot_classes": 0},
        policy.get("policy") if policy["status"] == "LOCKED" else None)
    write("CORPUS_ADEQUACY.json", adequacy)

    split = G.build_split_or_refuse(
        clips=reg.get("candidates") or reg.get("entries") or [], events=[],
        contaminated=prov.get("contaminated_clips") or [],
        adequacy=adequacy,
        independent_humans=int(rev.get("independent_human_reviewers") or 0))
    split.update({"manifest_version": G.WORKFLOW_VERSION,
                  "split_unit_note": "splits are built on clip and session identity. A "
                                     "packet- or frame-level split would put correlated "
                                     "observations of one physical event on both sides."})
    write("EVALUATION_SPLIT_MANIFEST.json", split)
    write("EVENT_LEAKAGE_AUDIT.json", {
        "audit_version": G.WORKFLOW_VERSION,
        "events_examined": 0,
        "events_crossing_splits": G.NOT_MEASURED,
        "state": G.NOT_MEASURED,
        "reason": "no split was built and no annotated events exist, so no event could "
                  "cross a boundary. This is not a pass.",
        "rule": "no physical event may appear in two splits, and no session may cross a "
                "split where session-level correlation exists.",
    })
    mark_done("split")
    print(f"   split: {split['status']} ({split.get('blocker_count', 0)} blocker(s))")
    for b in split.get("blockers", []):
        print(f"      - {b['blocker']}: {b['detail']}")
    return 0


def stage_policy_check(a) -> int:
    """Load the authorised evaluation policy, or record that none exists."""
    require_order("policy_check")
    policy = G.load_evaluation_policy(POLICY_PATH)
    write("EVALUATION_POLICY.json", {
        "policy_version": G.WORKFLOW_VERSION,
        "status": policy["status"],
        "authority": policy.get("authority"),
        "required_dimensions": {d: list(v) for d, v in G.POLICY_DIMENSIONS.items()},
        "declared_values": policy.get("policy"),
        "missing_dimensions": policy.get("missing_dimensions"),
        "reason": policy.get("reason"),
        "authority_rule":
            "thresholds must come from a named human authority or an approved policy "
            "document. This implementation is not an authority: a threshold it chose, "
            "after seeing what the system scores, would be a description of the result "
            "rather than a criterion for it.",
    })
    write("EVALUATION_POLICY_LOCK.json", {
        "lock_version": G.WORKFLOW_VERSION,
        "state": policy["status"],
        "policy_digest": policy.get("policy_digest"),
        "locked": policy["status"] == "LOCKED",
        "reason": policy.get("reason"),
    })
    mark_done("policy_check")
    print(f"   policy: {policy['status']}")
    return 0


def stage_lock(a) -> int:
    """Build the pre-evaluation lock. Incomplete is a state, not a failure to record."""
    require_order("lock")
    split = load("EVALUATION_SPLIT_MANIFEST.json")
    policy = load("EVALUATION_POLICY_LOCK.json")
    lock = G.build_lock(
        dataset_digest=None,
        split_manifest_digest=(G.digest(split) if split.get("status") == "BUILT"
                               else None),
        annotation_digest=None,
        adjudication_digest=G.digest(load("ADJUDICATION_RECORD.json")),
        protocol_digest=G.digest({"version": G.PROTOCOL_VERSION,
                                  "contact": list(G.CONTACT_LABELS),
                                  "rally": list(G.RALLY_STATUSES),
                                  "attribution": list(G.ATTRIBUTION_LABELS),
                                  "shot": list(G.SHOT_LABELS)}),
        model_checkpoint_digest=G.digest(
            load("EXPERIMENTAL_FULL_STACK_PROVENANCE.json").get("checkpoint_hashes") or {}),
        config_digest=(load("EXPERIMENTAL_FULL_STACK_PROVENANCE.json")
                       .get("config_digest_after")),
        threshold_digest=None,
        evaluation_policy_digest=(policy.get("policy_digest")
                                  if policy.get("locked") else None),
        code_version=G.WORKFLOW_VERSION,
        environment_metadata={"python": sys.version.split()[0],
                              "platform": sys.platform})
    lock["cannot_lock_because"] = {
        "dataset_digest": "no annotated dataset exists",
        "annotation_digest": "no annotations exist",
        "split_manifest_digest": "the split was refused",
        "threshold_digest": "no authority has declared thresholds",
        "evaluation_policy_digest": "no policy is locked",
    }
    write("CONTACT_RALLY_ATTRIBUTION_SHOT_LOCK.json", lock)
    mark_done("lock")
    print(f"   lock: {lock['state']} (missing {len(lock['missing_fields'])} field(s): "
          f"{lock['missing_fields']})")
    return 0


def stage_frozen(a) -> int:
    """
    Attempt the frozen evaluation. Refuses unless all six preconditions hold.

    A REFUSAL COSTS NOTHING. The precondition check runs before the budget check, so a run
    that never saw the data leaves the single look intact.
    """
    require_order("frozen")
    lock = load("CONTACT_RALLY_ATTRIBUTION_SHOT_LOCK.json")
    split = load("EVALUATION_SPLIT_MANIFEST.json")
    prov = load("SELECTION_PROVENANCE_GRAPH.json")
    contam = load("LABEL_CONTAMINATION_AUDIT.json")
    policy = load("EVALUATION_POLICY_LOCK.json")

    ledger = G.FrozenAccessLedger(load("FROZEN_EVALUATION_ACCESS_LOG.json"))
    pre = G.frozen_preconditions(
        lock_ok=(lock.get("state") == "LOCKED"),
        provenance_clean=not (prov.get("contaminated_clips") or []),
        split_valid=(split.get("status") == "BUILT"),
        annotation_independent=bool(contam.get("usable_as_ground_truth")),
        policy_locked=bool(policy.get("locked")),
        access_count=ledger.opened)
    result = ledger.open_once("gt_eval_cycle_1", pre, at="STAGE_FROZEN")
    write("FROZEN_EVALUATION_ACCESS_LOG.json", ledger.to_dict())

    if not result["opened"]:
        doc = {
            "state": "REFUSED",
            "opened": False,
            "budget_spent": result["budget_spent"],
            "remaining": result["remaining"],
            "preconditions": pre,
            "failed_preconditions": sorted(k for k, v in pre.items() if not v),
            "order_enforced": list(G.FROZEN_PRECONDITION_ORDER),
            "refusal_costs_nothing":
                "the preconditions are checked BEFORE the budget, so this refusal left the "
                "single look intact. The frozen data was not read.",
            "results": {d: {"status": G.NOT_MEASURED} for d in G.DOMAINS},
        }
        write("FROZEN_EVALUATION_RESULTS.json", doc)
        for d, fname in (("contact", "CONTACT_EVALUATION.json"),
                         ("rally", "RALLY_EVALUATION.json"),
                         ("attribution", "ATTRIBUTION_EVALUATION.json"),
                         ("shot", "SHOT_EVALUATION.json")):
            write(fname, {
                "domain": d, "status": G.NOT_MEASURED,
                "reason": "the frozen evaluation refused to open; no metric was computed",
                "failed_preconditions": doc["failed_preconditions"],
                "metrics": None,
                "evaluator_note":
                    "the evaluator for this domain is implemented and tested against "
                    "synthetic fixtures. It has no ground truth to run on.",
            })
        mark_done("frozen")
        print(f"   frozen: REFUSED. failed = {doc['failed_preconditions']}")
        print(f"   budget: {result['budget_spent']}/1 spent, "
              f"{result['remaining']} remaining")
        return 0

    # Unreachable today; retained so the path exists when the evidence does.
    raise G.FrozenIntegrityError(
        "frozen evaluation opened but no annotated data is available to evaluate. This "
        "state is unreachable while the split refuses, and reaching it would be a bug.")


# ==================================================================== driver
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    for s in STAGE_ORDER:
        ap.add_argument(f"--{s.replace('_', '-')}", action="store_true", dest=s)
    ap.add_argument("--new-clip", action="append", default=[],
                    help="path to newly acquired independent footage")
    ap.add_argument("--reset", action="store_true",
                    help="clear stage state to start a new evaluation cycle")
    a = ap.parse_args()

    if a.reset:
        if os.path.exists(state_path()):
            os.remove(state_path())
        print("stage state cleared; a new evaluation cycle may begin")
        return 0

    stages = [(s, globals()[f"stage_{s}"]) for s in STAGE_ORDER]
    selected = [s for s, _ in stages if getattr(a, s)] if not a.all else list(STAGE_ORDER)
    if not selected:
        ap.print_help()
        return 0

    rc = 0
    for name, fn in stages:
        if name not in selected:
            continue
        print(f"== {name} ==")
        try:
            rc = fn(a) or rc
        except G.StageOrderError as exc:
            print(f"   REFUSED: {exc}")
            return 2
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
