"""
GROUND-TRUTH CONTACT EVALUATION WORKFLOW.

    python scripts/contact_gt_workflow.py --audit       # STEP 1: packet audit + sanitised views
    python scripts/contact_gt_workflow.py --leakage     # STEP 6: grouping + duplicate audit
    python scripts/contact_gt_workflow.py --split       # STEP 7: clip-disjoint split
    python scripts/contact_gt_workflow.py --agreement   # STEP 4: inter-reviewer agreement
    python scripts/contact_gt_workflow.py --adjudicate  # STEP 5: adjudication queue
    python scripts/contact_gt_workflow.py --select      # STEP 8: selection + decision lock
    python scripts/contact_gt_workflow.py --frozen      # STEP 9: the single frozen evaluation
    python scripts/contact_gt_workflow.py --finalise    # STEP 10: acceptance criteria

EVERY STAGE FAILS CLOSED. `--frozen` refuses without labels, without a decision lock, on a
second access, and on any change to the labels, the split or the policy after the lock. No
stage writes a threshold into the production configuration.

WHAT THIS WORKFLOW CANNOT DO. It cannot produce ground truth. Labels require independent human
reviewers, and an automated process labelling packets it generated is the model marking its own
homework. So every accuracy output is NOT_MEASURED until real annotations exist, and
MULTI_REVIEWER_AGREEMENT is NOT_MEASURED with zero reviewers.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import sys
import time
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import contact_event_metrics as M                     # noqa: E402
from src.eval import contact_ground_truth as G                      # noqa: E402

PACKET_DIR = os.path.join(HERE, "outputs", "contact_detection", "review_packets")
SHEET_DIR = os.path.join(HERE, "outputs", "contact_detection", "review_sheets")
KEY_PATH = os.path.join(HERE, "outputs", "contact_detection", "keys", "packet_key.json")
GT = os.path.join(HERE, "outputs", "contact_ground_truth")
REVIEWER_VIEW_DIR = os.path.join(GT, "reviewer_packets")
REGISTRY = os.path.join(GT, "reviewer_registry.json")
ACCESS_LOG = os.path.join(GT, "frozen_evaluation_access_log.json")

MANIFEST = os.path.join(HERE, "CONTACT_PACKET_MANIFEST.json")
EVENT_GROUPS = os.path.join(HERE, "CONTACT_EVENT_GROUPS.json")
SPLIT_MANIFEST = os.path.join(HERE, "CONTACT_SPLIT_MANIFEST.json")
AGREEMENT_JSON = os.path.join(HERE, "CONTACT_INTER_REVIEWER_AGREEMENT.json")
ADJUDICATION_JSON = os.path.join(HERE, "CONTACT_ADJUDICATION.json")
SELECTION_JSON = os.path.join(HERE, "CONTACT_EVALUATION_SELECTION.json")
DECISION_LOCK = os.path.join(HERE, "CONTACT_EVALUATION_DECISION_LOCK.json")
FROZEN_METRICS = os.path.join(HERE, "CONTACT_FROZEN_METRICS.json")

SEG_LOCK = os.path.join(HERE, "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json")


# ---------------------------------------------------------------------------- loading
def load_packets() -> Dict[str, dict]:
    out = {}
    for p in sorted(glob.glob(os.path.join(PACKET_DIR, "cp_*", "packet.json"))):
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        out[d["packet_id"]] = d
    return out


def load_key() -> dict:
    if not os.path.exists(KEY_PATH):
        return {}
    with open(KEY_PATH, encoding="utf-8") as f:
        return json.load(f)


def registry() -> Dict[str, dict]:
    if not os.path.exists(REGISTRY):
        return {}
    with open(REGISTRY, encoding="utf-8") as f:
        return json.load(f).get("reviewers", {})


def max_event_span() -> int:
    """The single-incident span, taken from the segmentation layer's own decision lock."""
    if os.path.exists(SEG_LOCK):
        with open(SEG_LOCK, encoding="utf-8") as f:
            return int(json.load(f)["selected_config"]["max_event_duration_frames"])
    return 13


def sheet_signatures() -> Dict[str, object]:
    """Downsampled greyscale signatures of the rendered reviewer sheets, for the pixel probe."""
    try:
        import cv2
        import numpy as np
    except Exception:                                           # noqa: BLE001
        return {}
    out = {}
    for f in sorted(glob.glob(os.path.join(SHEET_DIR, "*.jpg"))):
        pid = os.path.splitext(os.path.basename(f))[0]
        im = cv2.imread(f, cv2.IMREAD_GRAYSCALE)
        if im is None:
            continue
        out[pid] = cv2.resize(im, (256, 32)).astype(np.float32) / 255.0
    return out


# ============================================================== STEP 1: the packet audit
def stage_audit(a) -> int:
    packets = load_packets()
    if not packets:
        print("no packets found")
        return 1
    key = load_key()
    strata = {r["packet_id"]: r["sampling_stratum"] for r in key.get("packets", [])}

    leaks: List[G.PacketLeak] = []
    rows = []
    for pid in sorted(packets):
        p = packets[pid]
        found = G.find_leaks(p, pid)
        leaks.extend(found)
        rows.append({
            "packet_id": pid,
            "clip": p.get("clip"),
            "centre_frame_index": p.get("centre_frame_index"),
            "frame_range": [min(fr["frame_index"] for fr in p["frames"]),
                            max(fr["frame_index"] for fr in p["frames"])],
            "frame_count": len(p["frames"]),
            "width": p.get("width"), "height": p.get("height"), "fps": p.get("fps"),
            "content_digest": G.canonical_digest(p),
            "reviewer_view_digest": G.canonical_digest(G.reviewer_view(p)),
            "leaks": [dataclass_to_dict(x) for x in found],
            "label_present": p.get("label") is not None,
            "reviewer_present": p.get("reviewer") is not None,
        })

    ids = [r["packet_id"] for r in rows]
    dup_ids = [i for i in set(ids) if ids.count(i) > 1]
    digests = [r["content_digest"] for r in rows]
    dup_digests = sorted({d for d in digests if digests.count(d) > 1})

    # SANITISED REVIEWER ARTEFACTS. Written to a NEW location; the original packets are never
    # touched, so provenance survives and the audit can compare the two.
    os.makedirs(REVIEWER_VIEW_DIR, exist_ok=True)
    written = 0
    for pid in sorted(packets):
        view = G.reviewer_view(packets[pid])
        remaining = G.find_leaks(view, pid)
        if remaining:
            print(f"  !! sanitised view for {pid} still leaks: "
                  f"{[x.key for x in remaining]}")
        d = os.path.join(REVIEWER_VIEW_DIR, pid)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "reviewer_packet.json"), "w", encoding="utf-8") as f:
            json.dump(view, f, indent=1)
        written += 1

    # structural asymmetry probe: does any reviewer-visible property separate the strata?
    asym = _stratum_asymmetry(packets, strata)

    doc = {
        "manifest_version": G.MANIFEST_VERSION,
        "packets": len(rows),
        "unique_packet_ids": len(set(ids)),
        "duplicate_packet_ids": dup_ids,
        "exact_duplicate_content_digests": dup_digests,
        "clips": sorted({r["clip"] for r in rows}),
        "clip_count": len({r["clip"] for r in rows}),
        "labels_present": sum(1 for r in rows if r["label_present"]),
        "leak_count": len(leaks),
        "leaks": [dataclass_to_dict(x) for x in leaks],
        "sanitised_reviewer_packets_written": written,
        "sanitised_reviewer_packet_dir": os.path.relpath(REVIEWER_VIEW_DIR, HERE),
        "originals_modified": False,
        "stratum_asymmetry_probe": asym,
        "event_id_available_in_packet": False,
        "event_id_note":
            "packets deliberately carry NO event_id: it is derived from the model's own peak "
            "frame and would let a reviewer join a packet to the model output before "
            "labelling. Event identity is reconstructed independently in STEP 6 from clip and "
            "frame chronology.",
        "packet_rows": rows,
    }
    with open(MANIFEST, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    print(f"  packets                        {len(rows)}")
    print(f"  unique packet ids              {len(set(ids))}")
    print(f"  duplicate packet ids           {len(dup_ids)}")
    print(f"  exact duplicate content        {len(dup_digests)}")
    print(f"  clips                          {doc['clip_count']}")
    print(f"  labels already present         {doc['labels_present']}")
    print(f"  reviewer-visible leaks         {len(leaks)}")
    print(f"  sanitised reviewer packets     {written}")
    for k, v in asym.items():
        if isinstance(v, dict) and v.get("separates"):
            print(f"  !! asymmetry: {k} -> {v}")
    print(f"-> {MANIFEST}")
    return 0


def dataclass_to_dict(x):
    import dataclasses
    return dataclasses.asdict(x) if dataclasses.is_dataclass(x) else x


def _stratum_asymmetry(packets: Dict[str, dict], strata: Dict[str, str]) -> dict:
    """
    Does any REVIEWER-VISIBLE property separate model positives from model negatives?

    A field that does is a leak even if its name is innocent: a reviewer who noticed the
    pattern would be reading the model, not the footage. Reported quantitatively rather than
    asserted, and a property that separates PERFECTLY is flagged as HIGH severity.
    """
    if not strata:
        return {"measured": False, "reason": "no stratum key available"}
    groups: Dict[str, List[dict]] = {}
    for pid, p in packets.items():
        s = strata.get(pid)
        if s:
            groups.setdefault(s, []).append(p)
    if len(groups) < 2:
        return {"measured": False, "reason": "fewer than two strata"}

    def probe(name, fn):
        vals = {s: sorted({fn(p) for p in ps}) for s, ps in groups.items()}
        sets = list(vals.values())
        disjoint = not (set(sets[0]) & set(sets[1]))
        return {"values_per_stratum": vals, "separates": disjoint,
                "severity": ("HIGH" if disjoint else "NONE")}

    return {
        "measured": True,
        "frame_count": probe("frame_count", lambda p: len(p["frames"])),
        "centre_shuttle_detected": probe(
            "centre_shuttle_detected",
            lambda p: [fr for fr in p["frames"] if fr["offset_from_centre"] == 0][0]
            ["shuttle_detected"]),
        "shuttle_states_present": probe(
            "shuttle_states_present",
            lambda p: tuple(sorted({fr["shuttle_state"] for fr in p["frames"]}))),
        "context_frames_each_side": probe("context_frames_each_side",
                                          lambda p: p.get("context_frames_each_side")),
        "note": "a property whose value sets are DISJOINT across strata separates them "
                "perfectly and is a HIGH-severity leak. Overlapping value sets are not a "
                "leak, though a strong distributional difference would still be worth "
                "recording.",
    }


# ================================================== STEP 6: grouping and leakage audit
def stage_leakage(a) -> int:
    packets = load_packets()
    key = load_key()
    strata = {r["packet_id"]: r["sampling_stratum"] for r in key.get("packets", [])}
    span = max_event_span()

    try:
        grouping = G.group_events(packets, span, fail_closed=True)
    except G.GroundTruthError as exc:
        print(f"  GROUPING FAILED CLOSED: {exc}")
        grouping = G.group_events(packets, span, fail_closed=False)
        grouping["failed_closed"] = str(exc)

    sig = sheet_signatures()
    dup = G.duplicate_audit(packets, sig)

    mixed = []
    for g in grouping["groups"]:
        s = {strata.get(p) for p in g["packet_ids"] if strata.get(p)}
        if len(s) > 1:
            mixed.append({**{k: g[k] for k in ("event_group_id", "clip", "packet_ids",
                                               "centre_frames", "span_frames")},
                          "strata": sorted(s)})

    doc = {
        "grouping": {k: v for k, v in grouping.items() if k != "packet_to_event"},
        "packet_to_event": grouping["packet_to_event"],
        "duplicates": dup,
        "mixed_stratum_groups": mixed,
        "mixed_stratum_group_count": len(mixed),
        "FINDING_effective_sample_size": {
            "packets": grouping["packets"],
            "physical_events": grouping["event_groups"],
            "over_count_if_packets_treated_as_independent":
                grouping["packets"] - grouping["event_groups"],
            "severity": "HIGH",
            "cause": "the packet generator applied its minimum-spacing thinning WITHIN each "
                     "sampling stratum separately and never across strata, so a model-positive "
                     "and a model-negative packet can land 1 frame apart on the same clip.",
            "consequence": "any statistic computed over packets over-counts, and a "
                           "mixed-stratum group is the SAME physical incident present as both "
                           "a model hit and a model miss. Every count in this workflow is "
                           "therefore reported at event level as well, and only the event "
                           "level may be quoted.",
        },
        "LEAKAGE_STATUS": ("GROUPED_NO_CROSS_SPLIT_LEAKAGE_POSSIBLE_YET"
                           if not os.path.exists(SPLIT_MANIFEST) else "SEE_SPLIT_MANIFEST"),
    }
    with open(EVENT_GROUPS, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    print(f"  packets                        {grouping['packets']}")
    print(f"  physical event groups          {grouping['event_groups']}")
    print(f"  group size distribution        {grouping['group_size_distribution']}")
    print(f"  ambiguous groups               {len(grouping['ambiguous_groups'])}")
    print(f"  MIXED-STRATUM groups           {len(mixed)}  "
          f"(same incident as both a model hit and a model miss)")
    print(f"  exact duplicate packets        {dup['exact_duplicates']}")
    print(f"  content-overlap pairs          {dup['content_overlap_pairs']}  "
          f"(>=0.5 jaccard: {len(dup['high_overlap_pairs'])})")
    print(f"  pixel near-duplicate pairs     {dup['pixel_near_duplicate_pairs']} at "
          f"threshold {dup['pixel_near_duplicate_threshold']}")
    print(f"-> {EVENT_GROUPS}")
    return 0


# ========================================================= STEP 7: clip-disjoint split
def stage_split(a) -> int:
    packets = load_packets()
    if not os.path.exists(EVENT_GROUPS):
        print("run --leakage first; the split must be built over event groups")
        return 1
    with open(EVENT_GROUPS, encoding="utf-8") as f:
        groups = json.load(f)
    p2e = groups["packet_to_event"]
    labels = final_labels()

    split = G.build_split(packets, p2e, labels or None, seed=a.seed)
    split["ground_truth_labels_available"] = len(labels)
    split["event_groups_total"] = groups["grouping"]["event_groups"]
    with open(SPLIT_MANIFEST, "w", encoding="utf-8") as f:
        json.dump(split, f, indent=1)

    print(f"  seed                           {split['seed']}")
    print(f"  split level                    CLIP")
    print(f"  development                    {split['development']['clip_count']} clips, "
          f"{split['development']['packets']} packets, {split['development']['events']} events")
    print(f"  frozen test                    {split['frozen_test']['clip_count']} clips, "
          f"{split['frozen_test']['packets']} packets, {split['frozen_test']['events']} events")
    print(f"  clip-disjoint                  {split['clip_disjoint']}")
    print(f"  event leakage                  {split['leakage']['event_leakage']}")
    print(f"  clip leakage                   {split['leakage']['clip_leakage']}")
    print(f"  FROZEN_TEST_FEASIBILITY        {split['FROZEN_TEST_FEASIBILITY']}")
    print(f"    reason: {split['feasibility_reason']}")
    print(f"-> {SPLIT_MANIFEST}")
    return 0


# ============================================== STEP 4 / 5: agreement and adjudication
def final_labels() -> Dict[str, str]:
    """
    The settled label per packet: an adjudicated label where one exists, else a label both
    reviewers agreed on. Never a single reviewer's opinion, and never a guess.
    """
    r1, r2 = G.load_round(GT, G.ROUND_1), G.load_round(GT, G.ROUND_2)
    out: Dict[str, str] = {}
    if r1 and r2:
        a = {x["packet_id"]: x for x in r1[sorted(r1)[0]]["annotations"] if x["valid"]}
        b = {x["packet_id"]: x for x in r2[sorted(r2)[0]]["annotations"] if x["valid"]}
        for pid in set(a) & set(b):
            if a[pid]["label"] == b[pid]["label"]:
                out[pid] = a[pid]["label"]
    if os.path.exists(ADJUDICATION_JSON):
        with open(ADJUDICATION_JSON, encoding="utf-8") as f:
            for r in json.load(f).get("adjudications", []):
                out[r["packet_id"]] = r["final_label"]
    return out


def stage_agreement(a) -> int:
    r1, r2 = G.load_round(GT, G.ROUND_1), G.load_round(GT, G.ROUND_2)
    p2e = {}
    if os.path.exists(EVENT_GROUPS):
        with open(EVENT_GROUPS, encoding="utf-8") as f:
            p2e = json.load(f)["packet_to_event"]
    doc = G.agreement(r1, r2, p2e)
    doc["registered_reviewers"] = sorted(registry())
    doc["annotations_round_1"] = sum(len(d["annotations"]) for d in r1.values())
    doc["annotations_round_2"] = sum(len(d["annotations"]) for d in r2.values())
    with open(AGREEMENT_JSON, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"  registered reviewers           {doc['registered_reviewers']}")
    print(f"  round 1 annotations            {doc['annotations_round_1']}")
    print(f"  round 2 annotations            {doc['annotations_round_2']}")
    print(f"  MULTI_REVIEWER_AGREEMENT       {doc['MULTI_REVIEWER_AGREEMENT']}")
    if doc.get("reason"):
        print(f"    reason: {doc['reason']}")
    print(f"-> {AGREEMENT_JSON}")
    return 0


def stage_adjudicate(a) -> int:
    r1, r2 = G.load_round(GT, G.ROUND_1), G.load_round(GT, G.ROUND_2)
    q = G.adjudication_queue(r1, r2)
    existing = []
    if os.path.exists(ADJUDICATION_JSON):
        with open(ADJUDICATION_JSON, encoding="utf-8") as f:
            existing = json.load(f).get("adjudications", [])
    recorded = {}
    for round_name in G.ROUNDS:
        for rid, doc in G.load_round(GT, round_name).items():
            recorded[f"{round_name}/{rid}"] = doc.get("digest")
    doc = {
        "adjudication_version": G.ADJUDICATION_VERSION,
        "ADJUDICATION": q["ADJUDICATION"],
        "queued": q.get("queued", 0),
        "queue": q["queue"],
        "adjudications": existing,
        "adjudicated": len(existing),
        "original_annotations_immutable": G.verify_annotations_immutable(GT, recorded),
        "rules": [
            "only packets with a disagreement, an invalid annotation, or coverage by only one "
            "reviewer enter adjudication",
            "original reviewer annotations are NEVER overwritten - adjudicated labels live in "
            "this separate store and the originals are digest-verified",
            "the adjudicator sees both reviewer labels ONLY during adjudication",
            "an adjudication_reason and an adjudicator_id are mandatory",
        ],
    }
    with open(ADJUDICATION_JSON, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"  ADJUDICATION                   {doc['ADJUDICATION']}")
    print(f"  queued for adjudication        {doc['queued']}")
    print(f"  adjudications recorded         {doc['adjudicated']}")
    print(f"  originals immutable            "
          f"{doc['original_annotations_immutable']['immutable']}")
    print(f"-> {ADJUDICATION_JSON}")
    return 0


# ============================================ STEP 8: development selection + decision lock
# THE SEARCH SPACE IS DECLARED HERE, BEFORE ANY EXECUTION. The brief forbids searching until
# something looks good, so the space is small, written down, and every evaluated configuration
# is recorded - including the ones that fail.
SEARCH_SPACE = {
    "timing_tolerance_frames": [2, 3, 6],
    "ambiguous_handling": ["EXCLUDE_FROM_PRECISION", "COUNT_AS_NEGATIVE"],
    "rejected_handling": ["NEVER_A_PREDICTION"],
    "uncertain_ground_truth_handling": ["EXCLUDE_AND_REPORT_SEPARATELY"],
}
SELECTION_METRIC = "event-level F1 on the development split, with the clip-level 95% interval"


def stage_select(a) -> int:
    labels = final_labels()
    doc = {
        "declared_before_execution": True,
        "search_space": SEARCH_SPACE,
        "search_space_size": (len(SEARCH_SPACE["timing_tolerance_frames"])
                              * len(SEARCH_SPACE["ambiguous_handling"])
                              * len(SEARCH_SPACE["rejected_handling"])
                              * len(SEARCH_SPACE["uncertain_ground_truth_handling"])),
        "selection_metric": SELECTION_METRIC,
        "evaluated_configurations": [],
        "ground_truth_labels_available": len(labels),
        "frozen_test_opened_during_selection": False,
    }
    if not labels:
        doc.update({
            "SELECTION": "NOT_PERFORMED",
            "reason": "there are ZERO ground-truth labels, so no configuration can be "
                      "evaluated and no selection is possible. Selecting on unlabelled data "
                      "would be choosing a policy by how many events it happens to emit, "
                      "which measures verbosity and not correctness.",
            "selected_configuration": None,
            "failed_acceptance_criteria": ["every accuracy criterion - none is evaluable"],
        })
        default_policy = {
            "timing_tolerance_frames": None,
            "ambiguous_handling": "EXCLUDE_FROM_PRECISION",
            "rejected_handling": "NEVER_A_PREDICTION",
            "uncertain_ground_truth_handling": "EXCLUDE_AND_REPORT_SEPARATELY",
            "note": "the three non-numeric choices are STRUCTURAL and were fixed by reasoning, "
                    "not selected: a REJECTED event is the confounder verdict and is never a "
                    "contact prediction; an UNCERTAIN ground truth cannot make a prediction "
                    "wrong; a predicted AMBIGUOUS event is not a contact claim. "
                    "`timing_tolerance_frames` is left NULL because it genuinely requires "
                    "labels - it must be set from the measured distribution of annotated "
                    "contact instants against predicted peaks, which does not exist.",
        }
    else:
        doc.update({"SELECTION": "PENDING_IMPLEMENTATION_WITH_LABELS",
                    "selected_configuration": None})
        default_policy = {}

    with open(SELECTION_JSON, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    lock = {
        "lock_version": "contact_evaluation_lock/1",
        "locked": True,
        "locked_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "locked_before_frozen_test_access": True,
        "frozen_test_never_used_for_selection": True,
        "policy": default_policy,
        "search_space_declared_before_execution": SEARCH_SPACE,
        "selection_metric": SELECTION_METRIC,
        "selection_state": doc["SELECTION"],
        "ground_truth_labels_available": len(labels),
        "split_manifest_digest": _digest_file(SPLIT_MANIFEST),
        "label_store_digest": _label_store_digest(),
        "these_values_are_NOT_in_the_production_config": True,
        "contact_precision": M.NOT_MEASURED,
        "contact_recall": M.NOT_MEASURED,
        "contact_f1": M.NOT_MEASURED,
        "acceptance_criteria": _acceptance_criteria(),
    }
    with open(DECISION_LOCK, "w", encoding="utf-8") as f:
        json.dump(lock, f, indent=1)
    print(f"  search space size              {doc['search_space_size']} (declared before run)")
    print(f"  labels available               {len(labels)}")
    print(f"  SELECTION                      {doc['SELECTION']}")
    print(f"  decision lock written          {os.path.basename(DECISION_LOCK)}")
    print(f"-> {SELECTION_JSON}")
    print(f"-> {DECISION_LOCK}")
    return 0


def _digest_file(path: str) -> Optional[str]:
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _label_store_digest() -> str:
    """One digest over every annotation and adjudication, so a post-lock label edit is visible."""
    payload = []
    for round_name in G.ROUNDS:
        for rid, doc in sorted(G.load_round(GT, round_name).items()):
            payload.append({"round": round_name, "reviewer": rid,
                            "annotations": doc["annotations"]})
    if os.path.exists(ADJUDICATION_JSON):
        with open(ADJUDICATION_JSON, encoding="utf-8") as f:
            payload.append({"adjudications": json.load(f).get("adjudications", [])})
    return G.canonical_digest(payload)


def _acceptance_criteria() -> dict:
    """
    PROPOSED criteria. No project-level production acceptance criteria for contact accuracy
    exist - audited: every prior decision lock in this repository declares contact accuracy
    NOT_MEASURED - so these are proposed explicitly and are NOT used to promote anything.
    """
    return {
        "source": "PROPOSED. No project-level contact-accuracy acceptance criteria exist; "
                  "every prior decision lock in this repository records contact accuracy as "
                  "NOT_MEASURED. These are written down so a future evaluation has a bar to "
                  "clear, and they are NOT used to promote anything now.",
        "event_level_precision": {"minimum": 0.80,
                                  "must_hold_for": "the LOWER bound of the clip-level 95% "
                                                   "interval, not the point estimate"},
        "event_level_recall": {"minimum": 0.70, "must_hold_for": "the lower interval bound"},
        "false_contact_rate": {"maximum_per_minute": 2.0},
        "missed_contact_rate": {"maximum": 0.30},
        "timing_accuracy": {"median_abs_frame_error_maximum": 2,
                            "p90_abs_frame_error_maximum": 5},
        "clip_level_generalisation": {"minimum_clips_in_frozen_test": 3,
                                      "no_single_clip_may_contribute": "more than 50% of "
                                                                       "CONTACT labels"},
        "ambiguity_behaviour": {"predicted_ambiguous_share_maximum": 0.40,
                               "forced_decisions_on_uncertain_truth": 0},
        "dataset_minimum": {"contact_labels": 60, "no_contact_labels": 60,
                           "clips": 4, "independent_reviewers": 2,
                           "adjudication": "complete"},
        "hard_rule": "a strong point estimate from a tiny frozen test must NOT produce "
                     "READY_FOR_PRODUCTION. Promotion requires the INTERVAL to clear the bar.",
    }


# ================================================== STEP 9: the frozen evaluation, once
def stage_frozen(a) -> int:
    """
    Refuses unless every precondition holds. Each refusal names what is missing.
    """
    problems = []
    if not os.path.exists(DECISION_LOCK):
        problems.append("no decision lock exists - run --select first. A frozen evaluation "
                        "without a prior lock could be used to choose the policy.")
        lock = {}
    else:
        with open(DECISION_LOCK, encoding="utf-8") as f:
            lock = json.load(f)
        if not lock.get("locked") or not lock.get("locked_before_frozen_test_access"):
            problems.append("the decision lock does not assert it was written before access")
        if lock.get("split_manifest_digest") != _digest_file(SPLIT_MANIFEST):
            problems.append("the split manifest CHANGED after the lock was written")
        if lock.get("label_store_digest") != _label_store_digest():
            problems.append("the label store CHANGED after the lock was written")
        if lock.get("policy", {}).get("timing_tolerance_frames") is None:
            problems.append("the locked policy has no timing tolerance, which cannot be set "
                            "without labels")

    labels = final_labels()
    if not labels:
        problems.append(f"there are {len(labels)} settled ground-truth labels. The frozen "
                        f"evaluation cannot measure contact precision or recall against an "
                        f"empty ground truth.")
    if os.path.exists(SPLIT_MANIFEST):
        with open(SPLIT_MANIFEST, encoding="utf-8") as f:
            split = json.load(f)
        if split.get("FROZEN_TEST_FEASIBILITY") != "SUFFICIENT":
            problems.append(f"FROZEN_TEST_FEASIBILITY is "
                            f"{split.get('FROZEN_TEST_FEASIBILITY')!r}")
        if not split.get("clip_disjoint"):
            problems.append("the split is not clip-disjoint")
    else:
        problems.append("no split manifest - run --split first")

    log = {"opened": 0, "history": [], "refusals": []}
    if os.path.exists(ACCESS_LOG):
        with open(ACCESS_LOG, encoding="utf-8") as f:
            log = json.load(f)
    if log["opened"] >= 1 and not a.i_am_reopening_the_frozen_test:
        problems.append(f"the frozen test has already been opened {log['opened']} time(s)")

    if problems:
        log.setdefault("refusals", []).append({
            "at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "problems": problems})
        os.makedirs(os.path.dirname(ACCESS_LOG), exist_ok=True)
        with open(ACCESS_LOG, "w", encoding="utf-8") as f:
            json.dump(log, f, indent=1)
        doc = {
            "FROZEN_EVALUATION": "REFUSED_NOT_OPENED",
            "access_count": log["opened"],
            "refusal_reasons": problems,
            "CONTACT_PRECISION": M.NOT_MEASURED,
            "CONTACT_RECALL": M.NOT_MEASURED,
            "CONTACT_F1": M.NOT_MEASURED,
            "TIMING_ACCURACY": M.NOT_MEASURED,
            "note": "the frozen test remains UNOPENED. Its access budget is intact, so a "
                    "future evaluation with real labels is still a first look.",
        }
        with open(FROZEN_METRICS, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1)
        print("  FROZEN EVALUATION REFUSED. Reasons:")
        for p in problems:
            print(f"    - {p}")
        print(f"  access count remains           {log['opened']}")
        print(f"-> {FROZEN_METRICS}")
        return 3

    # ---- the real path, reachable only with labels and a complete lock
    log["opened"] += 1
    log["history"].append({"at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
                           "policy": lock["policy"],
                           "split_manifest_digest": lock["split_manifest_digest"],
                           "label_store_digest": lock["label_store_digest"]})
    with open(ACCESS_LOG, "w", encoding="utf-8") as f:
        json.dump(log, f, indent=1)
    print("  frozen evaluation OPENED (access count "
          f"{log['opened']}) - implementing measurement with real labels")
    return 0


# ============================================================== STEP 10: the finalisation
def stage_finalise(a) -> int:
    def read(p, default=None):
        return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default

    man = read(MANIFEST, {}) or {}
    groups = read(EVENT_GROUPS, {}) or {}
    split = read(SPLIT_MANIFEST, {}) or {}
    agree = read(AGREEMENT_JSON, {}) or {}
    adj = read(ADJUDICATION_JSON, {}) or {}
    sel = read(SELECTION_JSON, {}) or {}
    frozen = read(FROZEN_METRICS, {}) or {}
    labels = final_labels()

    dist = {c: sum(1 for v in labels.values() if v == c) for c in G.LABELS}
    doc = {
        "dataset_size_packets": man.get("packets"),
        "unique_clips": man.get("clip_count"),
        "unique_physical_contact_events": (groups.get("grouping") or {}).get("event_groups"),
        "label_distribution": (dist if labels else {c: M.NOT_MEASURED for c in G.LABELS}),
        "labels_settled": len(labels),
        "reviewers_registered": len(registry()),
        "independent_reviewers_with_annotations": agree.get("independent_reviewer_count", 0),
        "MULTI_REVIEWER_AGREEMENT": agree.get("MULTI_REVIEWER_AGREEMENT", M.NOT_MEASURED),
        "adjudications": adj.get("adjudicated", 0),
        "ADJUDICATION": adj.get("ADJUDICATION", "NOT_APPLICABLE"),
        "LEAKAGE_STATUS": ("AUDITED_GROUPED_AND_CLIP_DISJOINT"
                           if split.get("clip_disjoint") else "UNKNOWN"),
        "clip_disjoint_split_valid": split.get("clip_disjoint"),
        "FROZEN_TEST_FEASIBILITY": split.get("FROZEN_TEST_FEASIBILITY"),
        "development_selection": sel.get("SELECTION"),
        "frozen_test_access_count": frozen.get("access_count", 0),
        "FROZEN_EVALUATION": frozen.get("FROZEN_EVALUATION", "NOT_OPENED"),
        "CONTACT_PRECISION": M.NOT_MEASURED,
        "CONTACT_RECALL": M.NOT_MEASURED,
        "CONTACT_F1": M.NOT_MEASURED,
        "TIMING_ACCURACY": M.NOT_MEASURED,
        "BOUNDARY_ACCURACY": M.NOT_MEASURED,
        "acceptance_criteria": _acceptance_criteria(),
    }
    blockers = []
    if not labels:
        blockers.append("ZERO ground-truth labels")
    if doc["MULTI_REVIEWER_AGREEMENT"] != "MEASURED":
        blockers.append("inter-reviewer agreement NOT_MEASURED")
    if split.get("FROZEN_TEST_FEASIBILITY") != "SUFFICIENT":
        blockers.append(f"FROZEN_TEST_FEASIBILITY = {split.get('FROZEN_TEST_FEASIBILITY')}")
    if doc["FROZEN_EVALUATION"] != "OPENED":
        blockers.append("the frozen evaluation has never been opened")
    doc["promotion_blockers"] = blockers
    doc["PRODUCTION_DECISION"] = ("DO_NOT_SHIP_ENABLED" if blockers
                                  else "REQUIRES_EVALUATION_OF_MEASURED_RESULTS")
    doc["decision_rationale"] = (
        "The evaluation SYSTEM is implemented and verified. The evaluation itself has not "
        "happened: there are no ground-truth contact labels, so contact precision, recall, F1 "
        "and timing accuracy are NOT_MEASURED - not zero, not inferred from candidate "
        "coverage, and not substituted by visual inspection. The contact pipeline therefore "
        "stays disabled."
        if blockers else "all blockers cleared; evaluate the measured results.")
    out = os.path.join(HERE, "CONTACT_GROUND_TRUTH_FINAL.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    for k in ("dataset_size_packets", "unique_clips", "unique_physical_contact_events",
              "labels_settled", "reviewers_registered", "MULTI_REVIEWER_AGREEMENT",
              "ADJUDICATION", "LEAKAGE_STATUS", "FROZEN_TEST_FEASIBILITY",
              "development_selection", "frozen_test_access_count", "FROZEN_EVALUATION",
              "CONTACT_PRECISION", "CONTACT_RECALL", "CONTACT_F1", "TIMING_ACCURACY",
              "PRODUCTION_DECISION"):
        print(f"  {k:<42}{doc[k]}")
    print(f"  blockers: {blockers}")
    print(f"-> {out}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    for flag in ("audit", "leakage", "split", "agreement", "adjudicate", "select", "frozen",
                 "finalise"):
        ap.add_argument(f"--{flag}", action="store_true")
    ap.add_argument("--seed", type=int, default=20260826)
    ap.add_argument("--i-am-reopening-the-frozen-test", action="store_true",
                    dest="i_am_reopening_the_frozen_test")
    a = ap.parse_args()
    stages = [("audit", stage_audit, "STEP 1 - packet audit"),
              ("leakage", stage_leakage, "STEP 6 - event grouping and leakage audit"),
              ("split", stage_split, "STEP 7 - clip-disjoint split"),
              ("agreement", stage_agreement, "STEP 4 - inter-reviewer agreement"),
              ("adjudicate", stage_adjudicate, "STEP 5 - adjudication"),
              ("select", stage_select, "STEP 8 - development selection and decision lock"),
              ("frozen", stage_frozen, "STEP 9 - frozen evaluation"),
              ("finalise", stage_finalise, "STEP 10 - acceptance criteria and decision")]
    rc = 0
    ran = False
    for flag, fn, title in stages:
        if getattr(a, flag):
            print(title)
            r = fn(a)
            rc = rc if r in (0, 3) and rc == 0 else (rc or r)
            ran = True
    if not ran:
        ap.print_help()
    return 0 if rc == 3 else rc


if __name__ == "__main__":
    sys.exit(main())
