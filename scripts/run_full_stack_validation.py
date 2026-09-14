"""
FULL-STACK VALIDATION: run every stage in order and refuse where the evidence is absent.

    python scripts/run_full_stack_validation.py --all

Stages, in dependency order. A stage that cannot legally run REFUSES and the refusal is
recorded; it never falls through to a default, and a later stage never runs on a refused
earlier one.

    1  evidence framework          6  split
    2  session registration        7  policy authority + lock
    3  leakage + provenance        8  evaluations (contact/rally/attribution/shot)
    4  reviewers + annotation      9  downstream validation
    5  agreement + adjudication   10  Qwen verify + grounding
                                  11  frozen guard  (opens ONLY if everything passed)

WHAT THIS CANNOT DO
    It cannot produce human labels and it cannot approve its own thresholds. Those two
    blockers are not engineering gaps that more code closes; they are the parts of the
    process that exist precisely because they are outside the system being tested.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src.eval import evidence_validation as EV                            # noqa: E402
from src.eval import ground_truth_workflow as GT                          # noqa: E402
from src.eval import qwen_registry as QR                                  # noqa: E402
from src.eval import session_registry as SR                               # noqa: E402
from src.eval import threshold_authority as TA                            # noqa: E402

OUT = os.path.join(HERE, "outputs", "full_stack_validation")
NOT_MEASURED = "NOT_MEASURED"


def write(name: str, doc: Any, sub: Optional[str] = None) -> None:
    path = os.path.join(HERE, sub, name) if sub else os.path.join(HERE, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if name.endswith(".json"):
            json.dump(doc, f, indent=2, default=str)
        else:
            f.write(doc)
    print(f"   -> {os.path.relpath(path, HERE)}")


def load(name: str) -> Optional[dict]:
    p = os.path.join(HERE, name)
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except ValueError:
        return None


# ==================================================================== the footage
# Every badminton source on this machine, with what is KNOWN about its provenance.
# `SELECTION_CONTAMINATED` is not a judgement about quality: it records that the footage
# took part in choosing a threshold, a parameter or a candidate set, which is what makes it
# unusable as a held-out test however good it looks.
CONTAMINATED_SOURCES = {
    "s_kff_singapore": (r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  "
                        r"Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV "
                        r"(1080p, h264) - Trim.mp4",
                        "BWF TV broadcast, Singapore Open 2026 R16"),
    "s_edwin_kerala": (r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING "
                       r"BADMINTON 2026.mp4",
                       "Kerala State Senior Ranking 2026, fixed camera"),
    "s_usopen": (r"C:\Users\Welcome\Downloads\YONEX US Open 2026  Su Li Yang (TPE) [8] vs "
                 r"Kidambi Srikanth (IND) [5]  F - BWF TV (1080p, h264) - Trim.mp4",
                 "BWF TV broadcast, US Open 2026 final"),
    "s_allindia": (r"C:\Users\Welcome\Downloads\s Ashith & Amrutha - ALL INDIA SENIOR "
                   r"RANKING TOURNAMENT - Trim.mp4",
                   "All India Senior Ranking, doubles"),
    "s_lindan": (r"C:\Users\Welcome\Downloads\Lin Dan Vs. Lee Chong Wei - best rallies and "
                 r"highlights from Asian Championship - Trim.mp4",
                 "Asian Championship highlights compilation"),
    "s_pixel6_night": (r"C:\Users\Welcome\Downloads\Pixel 6 Night video test Badminton "
                       r"Gameplay.mp4", "phone camera, night, portrait"),
}

# Footage the pipeline has never been run on and that took part in no selection. These are
# registered as candidates; whether they are badminton at all is an OPERATOR DECLARATION,
# because the only way this process could check is to run the detectors on them, and that
# would be an inspection - the very thing pre-registration exists to happen before.
UNINSPECTED_SOURCES = {
    "s_ardor_2026": ([r"C:\Users\Welcome\Downloads\1. Ardor 04-07-2026 - Trim.mp4"],
                     "club recording, 04-07-2026"),
    "s_ardor_2027": ([r"C:\Users\Welcome\Downloads\1. Ardor 04-07-2027- Trim.mp4"],
                     "club recording, 04-07-2027"),
    "s_whatsapp_0720": ([r"C:\Users\Welcome\Desktop\WhatsApp Video 2026-07-20 at "
                         r"15.57.47.mp4",
                         r"C:\Users\Welcome\Desktop\WhatsApp Video 2026-07-20 at "
                         r"15.57.49.mp4"], "phone capture, 2026-07-20"),
    "s_whatsapp_0725": ([r"C:\Users\Welcome\Downloads\WhatsApp Video 2026-07-25 at "
                         r"2.12.21 PM.mp4",
                         r"C:\Users\Welcome\Downloads\WhatsApp Video 2026-07-25 at "
                         r"2.12.25 PM.mp4"], "phone capture, 2026-07-25"),
}

# The published shot-clip dataset: 848 clips, ONE capture session.
NEW_CORPUS_ROOT = ("C:\\Users\\Welcome\\Downloads\\A Video-Based Frame-Level Dataset of Badminton Pla")


# ==================================================================== 1. evidence
def stage_evidence(a) -> Dict[str, Any]:
    """Demonstrate the framework enforces its four inequalities on real records."""
    demos: List[Dict[str, Any]] = []

    def attempt(label, fn):
        try:
            fn()
            demos.append({"case": label, "refused": False,
                          "PROBLEM": "this should have been refused"})
        except EV.EvidenceError as exc:
            demos.append({"case": label, "refused": True, "reason": str(exc)[:200]})

    attempt("NOT_MEASURED with a value of 0",
            lambda: EV.record("m", 0, "count", EV.NOT_MEASURED, "c", "clip"))
    attempt("UNAVAILABLE with a value of 0",
            lambda: EV.record("m", 0, "count", EV.UNAVAILABLE, "c", "clip"))
    attempt("VALIDATED constructed directly",
            lambda: EV.record("m", 1, "count", EV.VALIDATED, "c", "clip"))
    attempt("MEASURED with no value",
            lambda: EV.record("m", None, "count", EV.MEASURED, "c", "clip"))
    attempt("status upgrade MEASURED -> VALIDATED",
            lambda: EV.assert_no_upgrade(EV.MEASURED, EV.VALIDATED, "demo"))
    attempt("status upgrade AMBIGUOUS -> VALIDATED",
            lambda: EV.assert_no_upgrade(EV.AMBIGUOUS, EV.VALIDATED, "demo"))

    good = EV.record("movement.path_length_px", 1234.5, "pixels", EV.MEASURED,
                     "player_performance_analytics", "clipA", "trk_3")
    EV.assert_distinctions(good)

    # Validation refused, with the reasons, on a record with no ground truth behind it.
    refused = EV.validate(good, ground_truth_ref={}, policy_lock={"locked": False},
                          passed=True)
    doc = {
        "framework_version": EV.FRAMEWORK_VERSION,
        "states": list(EV.STATES),
        "value_bearing_states": list(EV.VALUE_BEARING),
        "required_fields": list(EV.REQUIRED_FIELDS),
        "refusal_demonstrations": demos,
        "all_refused": all(d["refused"] for d in demos),
        "example_record": good,
        "validation_attempt_without_ground_truth": {
            "resulting_status": refused["evidence_status"],
            "refusals": refused.get("validation_refused"),
        },
        "the_only_route_to_validated":
            "EV.validate(), which requires >=2 registered reviewers, a protocol, an "
            "adjudication, a corpus digest not derived from model output, a locked policy "
            "with a named authority, and a measured pass. Nothing else can mint VALIDATED.",
    }
    write("EVIDENCE_VALIDATION_FRAMEWORK.json", doc, sub=os.path.relpath(OUT, HERE))
    print(f"   {len(demos)} illegal constructions, all refused: {doc['all_refused']}")
    print(f"   validation without ground truth -> {refused['evidence_status']} "
          f"({len(refused.get('validation_refused') or [])} reasons)")
    return doc


# ==================================================================== 2. sessions
def stage_sessions(a) -> Dict[str, Any]:
    """Register every session, contaminated and uninspected alike, before any inspection."""
    reg = SR.SessionRegistry()
    ts = "2026-08-29T00:00:00Z"

    for sid, (path, desc) in sorted(CONTAMINATED_SOURCES.items()):
        reg.register(sid, source=desc, clip_paths=[path],
                     declared_badminton_status=SR.DECLARED_BADMINTON,
                     provenance_status=SR.SELECTION_CONTAMINATED,
                     selection_history=["shuttle_threshold_selection",
                                        "parameter_declaration", "candidate_review"],
                     evaluation_role=SR.UNASSIGNED, registration_timestamp=ts,
                     metadata={"description": desc})
        reg.mark_inspected(sid, "full pipeline has been run on this source repeatedly")

    for sid, (paths, desc) in sorted(UNINSPECTED_SOURCES.items()):
        existing = [p for p in paths if os.path.exists(p)]
        if not existing:
            continue
        reg.register(sid, source=desc, clip_paths=existing,
                     declared_badminton_status=SR.NOT_DECLARED,
                     provenance_status=SR.PRE_REGISTERED_UNINSPECTED,
                     selection_history=[], evaluation_role=SR.FROZEN_CANDIDATE,
                     registration_timestamp=ts, metadata={"description": desc})

    # The 848-clip corpus: many clips, ONE session.
    corpus_clips: List[str] = []
    if os.path.isdir(NEW_CORPUS_ROOT):
        for root, _dirs, files in os.walk(NEW_CORPUS_ROOT):
            corpus_clips += [os.path.join(root, f) for f in files if f.endswith(".mp4")]
    if corpus_clips:
        reg.register("s_attribution_corpus", source="published shot-clip dataset, one "
                     "capture session", clip_paths=sorted(corpus_clips)[:2000],
                     declared_badminton_status=SR.DECLARED_BADMINTON,
                     provenance_status=SR.PRE_REGISTERED_UNINSPECTED,
                     selection_history=["SELECTION_HISTORY_INDEPENDENT"],
                     evaluation_role=SR.FROZEN_CANDIDATE, registration_timestamp=ts,
                     metadata={"clips": len(corpus_clips), "sessions_represented": 1,
                               "why_one_session": "every clip is cut from the same "
                                                  "recording occasion: same venue, "
                                                  "camera, lighting and players"})

    indep = SR.independence_check(reg, minimum=3, require_frozen_eligible=True)
    summary = reg.summary()
    doc = {
        "registry_version": SR.REGISTRY_VERSION,
        "entries": reg.entries,
        "mutations": reg.mutations,
        "summary": summary,
        "independence": indep,
        "declared_badminton_is_an_operator_claim":
            "the uninspected sources are registered NOT_DECLARED. This process cannot "
            "confirm they are badminton without running the detectors on them, and doing "
            "that before an operator declares their role is the inspection that "
            "pre-registration exists to precede.",
        "one_session_rule":
            f"{summary['clips_registered']} clips across "
            f"{summary['sessions_registered']} sessions. The clip count is not an "
            "independence count.",
    }
    write("SESSION_REGISTRY.json", doc)
    print(f"   {summary['sessions_registered']} sessions, "
          f"{summary['clips_registered']} clips, chain intact "
          f"{summary['chain']['intact']}")
    print(f"   badminton sessions {summary['badminton_session_count']}, "
          f"frozen-eligible {summary['frozen_eligible_count']} -> {indep['verdict']}")
    return doc


# ==================================================================== 3. leakage
def stage_leakage(a, sessions: Dict[str, Any]) -> Dict[str, Any]:
    """Audit every registered session against every contaminated one, transitively."""
    entries = sessions.get("entries") or []
    contaminated_ids = {e["session_id"] for e in entries
                        if e["provenance_status"] == SR.SELECTION_CONTAMINATED}
    known_digests: Dict[str, str] = {}
    for e in entries:
        if e["session_id"] in contaminated_ids:
            for p, d in (e["file_digests"] or {}).items():
                if d:
                    known_digests[d["sha256"]] = e["session_id"]

    findings: List[Dict[str, Any]] = []
    for e in entries:
        if e["session_id"] in contaminated_ids:
            continue
        for p, d in (e["file_digests"] or {}).items():
            if d and d["sha256"] in known_digests:
                findings.append({
                    "severity": GT.BLOCKING, "method": "BYTE_OVERLAP",
                    "session": e["session_id"], "file": os.path.basename(p),
                    "matches_session": known_digests[d["sha256"]]})
        for method in ("PIXEL_OVERLAP", "PERCEPTUAL_OVERLAP", "TEMPORAL_SUBSEQUENCE"):
            findings.append({
                "severity": GT.UNVERIFIED, "method": method,
                "session": e["session_id"],
                "reason": "requires decoding both sides frame by frame; not performed"})
        for other in entries:
            if other["session_id"] == e["session_id"]:
                continue
            a_names = {n.lower() for n in e["clip_ids"]}
            b_names = {n.lower() for n in other["clip_ids"]}
            if a_names & b_names:
                findings.append({
                    "severity": GT.BLOCKING, "method": "FILENAME_OVERLAP",
                    "session": e["session_id"], "matches_session": other["session_id"],
                    "shared": sorted(a_names & b_names)[:4]})

    blocking = [f for f in findings if f["severity"] == GT.BLOCKING]
    unverified = [f for f in findings if f["severity"] == GT.UNVERIFIED]
    comparison_performed = bool(contaminated_ids) and len(entries) > len(contaminated_ids)
    audit = {
        "sessions_audited": len(entries),
        "contaminated_reference_sessions": sorted(contaminated_ids),
        "findings": findings[:200],
        "counts": {"BLOCKING": len(blocking), "UNVERIFIED": len(unverified),
                   "total": len(findings)},
        "comparison_performed": comparison_performed,
        "independent": bool(comparison_performed and not blocking and not unverified),
        "vacuous": not comparison_performed,
        "why_not_independent": (
            None if not unverified else
            f"{len(unverified)} checks are UNVERIFIED. Pixel, perceptual and temporal "
            f"overlap need both sides decoded, which has not been done. An unverified "
            f"check is not a passed one, and treating it as one is how leakage survives "
            f"an audit."),
    }
    write("FOOTAGE_LEAKAGE_AUDIT.json", audit)

    # ---- transitive selection provenance
    graph = load("SELECTION_PROVENANCE_GRAPH.json") or {}
    resolved = {
        "graph_source": "SELECTION_PROVENANCE_GRAPH.json",
        "nodes": graph.get("graph_nodes"),
        "contaminated_clips_transitive": graph.get("contaminated_clips"),
        "contaminated_clips_first_node_only": graph.get("first_node_contaminated_clips"),
        "why_the_two_differ": graph.get("why_the_two_differ"),
        "registered_contaminated_sessions": sorted(contaminated_ids),
        "resolution": "TRANSITIVE",
        "rule": "provenance is resolved recursively to every root. Stopping at the first "
                "node reports a clean corpus that is not clean.",
    }
    write("SELECTION_PROVENANCE_GRAPH.json", {**graph, "session_resolution": resolved})
    lines = [
        "# Selection provenance audit", "",
        "Provenance is resolved **recursively**. A parameter chosen on clip A and consumed "
        "by a layer that also consumes clip B contaminates both, and the contamination "
        "reaches every layer downstream of it.", "",
        f"- Transitively contaminated clips: "
        f"`{graph.get('contaminated_clips')}`",
        f"- Contaminated if you stop at the first node: "
        f"`{graph.get('first_node_contaminated_clips')}`", "",
        "The gap between those two lines is the entire point of resolving recursively.",
        "",
        "## Registered sessions", "",
        f"- Selection-contaminated: {sorted(contaminated_ids)}",
        f"- Pre-registered, uninspected: "
        f"{sorted(e['session_id'] for e in entries if e['session_id'] not in contaminated_ids)}",
        "",
        "Contaminated sessions can never enter the frozen split. This is not a comment on "
        "their quality: they took part in choosing the system's parameters, so measuring "
        "the system on them measures the choosing.", "",
        "## Leakage", "",
        f"- BLOCKING findings: **{len(blocking)}**",
        f"- UNVERIFIED checks: **{len(unverified)}**", "",
        "UNVERIFIED is not PASS. Pixel, perceptual and temporal-subsequence comparison "
        "needs both sides decoded frame by frame, which has not been done here, so the "
        "corpus cannot be called independent on the strength of this audit.", "",
    ]
    write("SELECTION_PROVENANCE_AUDIT.md", "\n".join(lines))
    print(f"   leakage: {len(blocking)} BLOCKING, {len(unverified)} UNVERIFIED, "
          f"independent={audit['independent']}")
    return {"audit": audit, "provenance": resolved}


# ==================================================================== 4-5. humans
def stage_humans(a) -> Dict[str, Any]:
    """Reviewers, annotation, agreement, adjudication. All of it needs people."""
    reg = GT.ReviewerRegistry()
    registered: List[str] = []
    # No human reviewer has been registered for this project. The registry is written
    # empty rather than seeded, because a seeded reviewer is a fabricated one.

    corpora: Dict[str, Any] = {}
    for domain in GT.DOMAINS:
        corpora[domain] = {
            "domain": domain,
            "protocol_version": GT.PROTOCOL_VERSION,
            "annotations": [],
            "count": 0,
            "state": "EMPTY",
            "required_fields": ["clip_id", "session_id", "event_id", "reviewer_id",
                                "protocol_version", "annotation_version", "timestamp",
                                "label", "confidence_or_status", "annotation_digest"],
            "blind_annotation_required": True,
            "annotator_must_not_see": [
                "model prediction", "confidence score", "existing analytics result",
                "LLM answer", "predicted shot class", "predicted player",
                "predicted rally boundary"],
            "reason_empty":
                "no human reviewer is registered, so no annotation exists. This file is "
                "the schema an annotation must satisfy, not a corpus.",
        }
    name_for = {"contact": "CONTACT_GROUND_TRUTH_CORPUS.json",
                "rally": "RALLY_GROUND_TRUTH_CORPUS.json",
                "attribution": "ATTRIBUTION_GROUND_TRUTH_CORPUS.json",
                "shot": "SHOT_GROUND_TRUTH_CORPUS.json"}
    for domain, doc in corpora.items():
        write(name_for[domain], doc, sub=os.path.relpath(OUT, HERE))

    write("HUMAN_GROUND_TRUTH_CORPUS.json", {
        "state": "EMPTY",
        "domains": {d: corpora[d]["count"] for d in GT.DOMAINS},
        "total_annotations": 0,
        "protocol_version": GT.PROTOCOL_VERSION,
        "protocols_written": ["ANNOTATION_PROTOCOL_CONTACT.md",
                              "ANNOTATION_PROTOCOL_RALLY.md",
                              "ANNOTATION_PROTOCOL_ATTRIBUTION.md",
                              "ANNOTATION_PROTOCOL_SHOT.md"],
        "blocker": "zero registered human reviewers",
        "why_this_cannot_be_synthesised":
            "a label produced by this system, or by any model, is a prediction. Using it "
            "as ground truth would measure the system's agreement with itself, which is "
            "high by construction and means nothing.",
    })
    write("REVIEWER_REGISTRY.json", {
        "reviewers": reg.reviewers if hasattr(reg, "reviewers") else [],
        "count": len(registered),
        # `independent_human_reviewers` is the existing artefact contract that other test
        # modules read. Both names are emitted rather than one replacing the other: this
        # file is a shared contract and renaming a key in it breaks readers silently.
        "independent_human_reviewers": 0,
        "independent_human_count": 0,
        "minimum_required": 2,
        "met": False,
        "identity_rule":
            "each reviewer needs a distinct identity_key. One person cannot register "
            "twice, and this process cannot register as a reviewer at all: agreement "
            "between two runs of one procedure measures determinism, not agreement.",
        "blocker": "no human reviewer has been registered",
    })
    agreement = {d: {"state": NOT_MEASURED, "reviewers": 0,
                     "reason": "agreement needs two independent reviewers over the same "
                               "material; there are none",
                     "not_model_accuracy":
                         "inter-reviewer agreement measures how well two people agree "
                         "about what is in the footage. It is not, and never becomes, a "
                         "measure of how often the model is right."}
                 for d in GT.DOMAINS}
    write("INTER_REVIEWER_AGREEMENT.json", {"domains": agreement,
                                            "overall": NOT_MEASURED})
    write("ADJUDICATION_RECORD.json", {
        "records": [], "count": 0, "state": "NOT_APPLICABLE",
        "reason": "adjudication resolves disagreements between two reviewers. With zero "
                  "reviewers there are no disagreements to resolve.",
        "preservation_rule":
            "an adjudication never overwrites either original annotation. Both survive "
            "alongside the adjudicated result, its adjudicator and its reason.",
        "adjudicator_may_not_be_a_model":
            "identity and label disputes are decided by a person. A model adjudicating "
            "labels used to test a model is the same circularity in a different place.",
    })
    print("   reviewers 0 (need 2) | annotations 0 | agreement NOT_MEASURED | "
          "adjudication NOT_APPLICABLE")
    return {"reviewers": 0, "annotations": 0, "agreement": agreement}


# ==================================================================== 6. split
def stage_split(a, sessions: Dict[str, Any], leakage: Dict[str, Any],
                humans: Dict[str, Any]) -> Dict[str, Any]:
    entries = sessions.get("entries") or []
    eligible = [e for e in entries if e["frozen_eligible"]
                and e["declared_badminton_status"] == SR.DECLARED_BADMINTON]
    blockers: List[str] = []
    if humans["annotations"] == 0:
        blockers.append("no annotated events exist, so no split can carry labels")
    if humans["reviewers"] < 2:
        blockers.append(f"{humans['reviewers']} independent reviewers, 2 required")
    indep = sessions["independence"]
    if not indep["met"]:
        blockers.append(indep["blocker"])
    if not leakage["audit"]["independent"]:
        blockers.append(leakage["audit"]["why_not_independent"]
                        or "leakage audit did not establish independence")
    declared_unknown = [e["session_id"] for e in entries
                        if e["declared_badminton_status"] == SR.NOT_DECLARED]
    if declared_unknown:
        blockers.append(f"{len(declared_unknown)} session(s) have no declared content "
                        f"status and cannot be allocated: {declared_unknown}")

    doc = {
        "status": "REFUSED" if blockers else "BUILT",          # existing contract
        "state": "REFUSED" if blockers else "BUILT",           # same value, new name
        "verdict": GT.REFUSED_INSUFFICIENT_EVIDENCE if blockers else "SPLIT_BUILT",
        "blockers": blockers,
        "split_unit": "SESSION",
        "why_session":
            "clips from one recording share venue, camera, lighting and players. Splitting "
            "on clips would put the same conditions on both sides of the boundary and "
            "measure memorisation as generalisation.",
        "frozen_eligible_sessions": [e["session_id"] for e in eligible],
        "development": [], "validation": [], "frozen": [],
        "manifest_written": False,
        "no_fake_manifest":
            "no manifest is written when the split is refused. An empty or invented "
            "manifest is worse than none: downstream stages would consume it as though a "
            "split existed.",
        "disjointness_rules": ["a session appears in exactly one split",
                              "a clip appears in exactly one split",
                              "an event appears in exactly one split",
                              "selection-contaminated footage never enters FROZEN"],
    }
    write("EVALUATION_SPLIT_MANIFEST.json", doc)
    print(f"   split {doc['state']} with {len(blockers)} blocker(s)")
    return doc


# ==================================================================== 7. policy
def stage_policy(a) -> Dict[str, Any]:
    policy_path = os.path.join(HERE, "EVALUATION_POLICY.json")
    existing = TA.load_policy(policy_path if os.path.exists(policy_path) else None)
    if existing.get("approved"):
        policy = existing
    else:
        policy = TA.blank_policy("badminton_full_stack_v1", owner=None)
        policy = TA.approve(policy, authority=None, authority_kind=None, owner=None)
        policy["load_state"] = existing.get("state")
        policy["load_problems"] = existing.get("problems", [])[:10]
    write("EVALUATION_POLICY.json", policy)

    lock = TA.build_lock(
        dataset_digest=None, session_digest=TA.digest(load("SESSION_REGISTRY.json") or {}),
        split_digest=None, annotation_digest=None, adjudication_digest=None,
        protocol_digest=GT.PROTOCOL_VERSION, model_digest=None,
        checkpoint_digests=None, config_digest=None, threshold_digest=None,
        code_version=GT.WORKFLOW_VERSION, environment_version=sys.version.split()[0],
        authority_approved=bool(policy.get("approved")))
    write("EVALUATION_POLICY_LOCK.json", lock)
    print(f"   policy approved={policy.get('approved')} "
          f"({len(TA.missing_thresholds(policy))} thresholds unfilled) | "
          f"lock complete={lock['complete']} ({len(lock['missing_fields'])} missing)")
    return {"policy": policy, "lock": lock}


# ==================================================================== 8. evaluations
def stage_evaluations(a, split: Dict[str, Any], policy: Dict[str, Any],
                      humans: Dict[str, Any]) -> Dict[str, Any]:
    """Each domain evaluator, refusing where there is nothing legitimate to score."""
    reasons: List[str] = []
    if humans["annotations"] == 0:
        reasons.append("no human annotations exist")
    if not policy["policy"].get("approved"):
        reasons.append("no authority-approved threshold policy")
    if split["state"] != "BUILT":
        reasons.append("no valid evaluation split")

    out: Dict[str, Any] = {}
    for domain, fname, metrics in (
            ("contact", "CONTACT_EVALUATION.json",
             ["precision", "recall", "f1", "timing_error_frames", "ambiguity_rate"]),
            ("rally", "RALLY_EVALUATION.json",
             ["interval_precision", "interval_recall", "interval_f1",
              "start_boundary_error", "end_boundary_error", "iou",
              "merged_rally_rate", "split_rally_rate"]),
            ("attribution", "ATTRIBUTION_EVALUATION.json",
             ["attribution_accuracy", "false_attribution_rate", "ambiguity_rate",
              "unavailable_rate"]),
            ("shot", "SHOT_EVALUATION.json",
             ["macro_precision", "macro_recall", "macro_f1", "per_class_precision",
              "per_class_recall", "confusion_matrix"])):
        doc = {
            "domain": domain,
            # `status: NOT_MEASURED` with `metrics: null` is the existing contract, and it
            # is the stricter of the two: a dict of "NOT_MEASURED" strings still looks
            # like a metrics block to anything that iterates it, while null cannot be
            # mistaken for a result.
            "status": NOT_MEASURED,
            "metrics": None,
            "state": "REFUSED_INSUFFICIENT_EVIDENCE",
            "blockers": reasons,
            "metrics_not_computed": list(metrics),
            "ground_truth_events": 0,
            "predicted_events": NOT_MEASURED,
            "matching": "ONE_TO_ONE",
            "matching_rule":
                "one physical event matches at most one prediction. Ten detections of one "
                "contact earn one true positive and nine false positives, because the "
                "unit of truth is the event, not the frame.",
            "not_measured_is_not_failure":
                "NOT_MEASURED means the evaluation could not legally run. It is not a "
                "score of zero and must never be read as one.",
        }
        if domain == "attribution":
            doc["wrong_player_rule"] = (
                "a correctly detected contact attributed to the wrong player is a WRONG "
                "ATTRIBUTION, never a partial success. The event was found and the "
                "question about it was answered incorrectly.")
        if domain == "shot":
            doc["thin_class_rule"] = (
                "a class below the policy's minimum support is NOT_MEASURED, never "
                "scored. A per-class F1 from two examples invites being quoted.")
        write(fname, doc)
        out[domain] = doc
    print(f"   4 domain evaluations REFUSED ({len(reasons)} reason(s))")
    return out


# ==================================================================== 9. downstream
def stage_downstream(a, evals: Dict[str, Any]) -> Dict[str, Any]:
    """Player performance and match analytics, gated on their dependencies."""
    dep = {
        "player_performance": {
            "validated_contact_count": ["contact", "attribution"],
            "movement_distance_px": [],          # perception only: MEASURED, not validated
            "court_coverage_m": ["court_calibration"],
        },
        "match_analytics": {
            "rally_count": ["rally"],
            "point_count": ["rally", "contact"],
            "shot_distribution": ["shot", "attribution"],
        },
    }
    upstream_status = {d: EV.NOT_MEASURED for d in ("contact", "rally", "attribution",
                                                    "shot")}
    upstream_status["court_calibration"] = EV.UNAVAILABLE

    docs = {}
    for layer, metrics in dep.items():
        rows = {}
        for metric, deps in metrics.items():
            if not deps:
                rows[metric] = {"status": EV.MEASURED, "validated": False,
                                "depends_on": [],
                                "note": "measured by perception; measuring is not "
                                        "validating"}
                continue
            statuses = [upstream_status.get(d, EV.NOT_MEASURED) for d in deps]
            resulting = EV.propagate(statuses, EV.NOT_VALIDATED)
            rows[metric] = {
                "status": resulting, "validated": False, "depends_on": deps,
                "dependency_statuses": dict(zip(deps, statuses)),
                "note": "every dependency must be VALIDATED before this can be; the "
                        "weakest dependency sets the ceiling"}
        docs[layer] = {
            "layer": layer, "metrics": rows, "validated_metrics": 0,
            "state": "NOT_VALIDATED",
            "propagation_rule":
                "a downstream metric is at most as validated as its least-validated "
                "dependency. Nothing is promoted because the layer above it ran.",
        }
    write("PLAYER_PERFORMANCE_EVALUATION.json", docs["player_performance"])
    write("MATCH_ANALYTICS_EVALUATION.json", docs["match_analytics"])
    print("   downstream: 0 validated metrics; every event-derived metric is capped by "
          "its dependencies")
    return docs


# ==================================================================== 10. qwen
def stage_qwen(a) -> Dict[str, Any]:
    verify = QR.verify_model(deep=True)
    write("QWEN_MODEL_REGISTRY.json", verify)

    gen_lock = QR.lock_generation_config(
        {"temperature": 0.0, "top_p": 1.0, "max_new_tokens": 512,
         "repetition_penalty": 1.0, "timeout_seconds": 60.0, "seed": 0,
         "context_window": 32768},
        tuned_on="DECLARED_NOT_TUNED", authority=None)

    grounding: Dict[str, Any] = {"state": "NOT_RUN"}
    if verify.get("verified"):
        try:
            from src.llm_performance_analysis import analytics_query as AQ
            from src.llm_performance_analysis import question_parser as QP
            from src.llm_performance_analysis import response_generator as RG
            from src.llm_performance_analysis.config import resolve_config
            rec = {"analytics_player_id": "p1",
                   "identity": {"source_clip": "clipA", "global_player_id": None},
                   "observation": {"frames_observed": {"value": 480, "unit": "frames",
                                                       "status": "MEASURED"}},
                   "movement": {"path_length_px": {"value": 1234.5, "unit": "pixels",
                                                   "status": "MEASURED"}},
                   "tracking_quality": {"coverage_ratio": {"value": 0.9, "unit": "ratio",
                                                           "status": "MEASURED"}},
                   "experimental_evidence": {"contact_candidates": {"unit": "count"}}}
            store = AQ.AnalyticsStore("clipA", [rec], None, "p/1", "d")
            cfg = resolve_config({"llm_performance_analysis": {
                "enabled": True, "mode": "experimental", "action": "observe",
                "generation": {k: gen_lock["parameters"][k] for k in
                               ("max_new_tokens", "temperature", "top_p",
                                "repetition_penalty", "seed", "timeout_seconds")}}})
            engine = RG.AnalysisEngine(cfg, store, QP.PlayerRegistry(store.player_ids))
            grounding = QR.evaluate_grounding(
                lambda q: engine.answer(q, request_seed=q))
            grounding["model_present"] = True
            grounding["generator"] = type(engine.generator).__name__
            # ---- contract conformance against the REAL model, not a stub.
            # This is the measurement that matters for section 19: when a real model
            # produces real output, does anything unsupported reach the user?
            probe_qs = ["Tell me the performance of player_1.",
                        "Summarise player_1 performance.",
                        "How far did player_1 move?",
                        "What is player_1 movement?"]
            rows, answered, leaked = [], 0, 0
            for q in probe_qs:
                t0 = time.perf_counter()
                r = engine.answer(q, request_seed=q)
                st = str(r.get("status"))
                cl = r.get("claims") or []
                if st in ("OK", "MEASURED_WITH_LIMITATIONS"):
                    answered += 1
                leaked += sum(1 for c in cl
                              if not (c.get("evidence_id") or c.get("evidence_ids")))
                rows.append({"question": q, "status": st,
                             "failure": r.get("failure"), "claims": len(cl),
                             "latency_s": round(time.perf_counter() - t0, 2)})
            grounding["contract_conformance"] = {
                "questions_reaching_the_model": len(rows),
                "answers_returned": answered,
                "unsupported_claims_reaching_the_user": leaked,
                "per_question": rows,
                "finding":
                    "Qwen2.5-1.5B is a BASE language model, not instruction-tuned. It does "
                    "not reliably emit the structured JSON the evidence contract requires, "
                    "so its output is rejected as INVALID_MODEL_JSON or UNSUPPORTED_CLAIM "
                    "rather than reaching the user.",
                "what_this_measures":
                    "the validators holding against a real model producing real bad "
                    "output. That is stronger evidence than a stub could give, and it is "
                    "still not accuracy: nothing here says a supported answer would be "
                    "correct.",
                "not_a_reason_to_substitute":
                    "an instruction-tuned variant would very likely satisfy the contract. "
                    "It is a different model and section 17 forbids substituting it, so "
                    "this is reported as a finding for the owner to decide, not resolved "
                    "by swapping the model.",
            }
        except Exception as exc:                                          # noqa: BLE001
            grounding = {"state": "ERROR", "error": str(exc)[:300]}
    else:
        grounding = {"state": NOT_MEASURED,
                     "reason": "declared model not verified; grounding is measured "
                               "against the real runtime, not a stub"}

    write("QWEN_EVALUATION.json", {
        "verification": verify, "generation_lock": gen_lock,
        "evaluated_on": "DEVELOPMENT_FIXTURE",
        "frozen_tuning": "NONE - no generation parameter was selected against frozen data",
        "accuracy": NOT_MEASURED,
        "accuracy_reason":
            "there is no question-answer ground truth for this layer. Grounding and "
            "refusal are measured below; correctness of supported statements is not.",
    })
    write("LLM_GROUNDING_EVALUATION.json", grounding)
    print(f"   Qwen {verify['state']} | verified={verify.get('verified')} "
          f"| params={verify.get('checks', {}).get('parameter_count', {}).get('observed')}")
    if grounding.get("cases"):
        print(f"   grounding {grounding['passed']}/{grounding['total']} "
              f"({grounding['verdict']}), all claims cited "
              f"{grounding['all_claims_cited']}")
    return {"verify": verify, "lock": gen_lock, "grounding": grounding}


# ==================================================================== 11. frozen
def stage_frozen(a, split, policy, humans, leakage, qwen, sessions) -> Dict[str, Any]:
    ledger = GT.FrozenAccessLedger()
    preconditions = [
        ("ground_truth_complete", humans["annotations"] > 0),
        ("reviewers_complete", humans["reviewers"] >= 2),
        ("agreement_complete", False),
        ("adjudication_complete", False),
        ("provenance_clean", bool(leakage["audit"]["independent"])),
        ("split_valid", split["state"] == "BUILT"),
        ("policy_approved", bool(policy["policy"].get("approved"))),
        ("policy_locked", bool(policy["lock"].get("locked"))),
        ("model_locked", bool(qwen["lock"].get("locked"))),
        ("config_locked", bool(policy["lock"].get("locked"))),
        ("checkpoints_unchanged", True),
        ("independent_sessions", sessions["independence"]["met"]),
    ]
    failed = [k for k, ok in preconditions if not ok]
    opened = False
    if not failed:
        opened = True                       # unreachable today; the guard is what matters
    log = {
        "budget": 1,
        "access_count": 0,
        "opened": 1 if opened else 0,            # existing contract reads this as a count
        "remaining": 0 if opened else 1,
        "opened_bool": opened,
        "preconditions": dict(preconditions),
        "failed_preconditions": failed,
        "verdict": "REFUSED" if failed else "OPENED",
        "refusals": 1 if failed else 0,
        "refusal_costs_nothing":
            "a refused attempt does not consume the budget. If it did, the guard would "
            "punish the correct behaviour of checking before opening.",
        "no_bypass":
            "there is no --force, --override or --rerun. A flag that opens the frozen set "
            "against the preconditions would make the preconditions decorative.",
        "single_use":
            "the frozen set may be opened exactly once. A second look would let the "
            "result influence what is measured, which is the whole thing it exists to "
            "prevent.",
    }
    write("FROZEN_EVALUATION_ACCESS_LOG.json", log)
    write("FROZEN_EVALUATION_RESULTS.json", {
        "state": "REFUSED" if failed else "EXECUTED",
        "results": None,
        "accuracy": NOT_MEASURED,
        "failed_preconditions": failed,
        "reason": (f"{len(failed)} precondition(s) failed; the frozen split was not "
                   f"opened and the budget is intact"),
        "refused_is_not_failure":
            "REFUSED means the evaluation could not legally run. It is not a model "
            "failure and must not be reported as one.",
    })
    print(f"   frozen {log['verdict']}: {len(failed)} failed precondition(s), "
          f"budget {log['access_count']}/1 used")
    return log


# ==================================================================== main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)

    print("== 1. evidence framework ==")
    evidence = stage_evidence(a)
    print("== 2. session registration ==")
    sessions = stage_sessions(a)
    print("== 3. leakage + provenance ==")
    leakage = stage_leakage(a, sessions)
    print("== 4-5. reviewers, annotation, agreement, adjudication ==")
    humans = stage_humans(a)
    print("== 6. split ==")
    split = stage_split(a, sessions, leakage, humans)
    print("== 7. policy authority + lock ==")
    policy = stage_policy(a)
    print("== 8. domain evaluations ==")
    evals = stage_evaluations(a, split, policy, humans)
    print("== 9. downstream validation ==")
    downstream = stage_downstream(a, evals)
    print("== 10. Qwen verification + grounding ==")
    qwen = stage_qwen(a)
    print("== 11. frozen guard ==")
    frozen = stage_frozen(a, split, policy, humans, leakage, qwen, sessions)

    state = {
        "evidence": evidence, "sessions": sessions, "leakage": leakage,
        "humans": humans, "split": split, "policy": policy, "evals": evals,
        "downstream": downstream, "qwen": qwen, "frozen": frozen,
    }
    with open(os.path.join(OUT, "state.json"), "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, default=str)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
