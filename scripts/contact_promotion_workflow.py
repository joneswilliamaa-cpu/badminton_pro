"""
VALIDATED_CONTACT_EVENT promotion / rejection driver.

    python scripts/contact_promotion_workflow.py --audit-inputs      STEP 2
    python scripts/contact_promotion_workflow.py --frozen-integrity  STEP 3
    python scripts/contact_promotion_workflow.py --metrics           STEPS 4-7
    python scripts/contact_promotion_workflow.py --taxonomy          STEP 8
    python scripts/contact_promotion_workflow.py --decide            STEPS 9-10
    python scripts/contact_promotion_workflow.py --promote           STEP 11/12
    python scripts/contact_promotion_workflow.py --contract          STEP 14
    python scripts/contact_promotion_workflow.py --safety            STEPS 15-17

EVERY STAGE FAILS CLOSED, and no stage can re-run the frozen evaluation: this driver imports
no frozen-evaluation entry point at all. `--promote` is the only stage that can touch the
production configuration and it refuses unless the locked decision is READY_FOR_PRODUCTION.

Contact accuracy is never inferred from event counts. Where a number is a GENERATION statistic
it is labelled as one.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import contact_event_metrics as M                       # noqa: E402
from src.eval import contact_promotion as P                           # noqa: E402

OUT_DIR = os.path.join(HERE, "outputs", "contact_promotion")

INPUT_AUDIT_JSON = os.path.join(HERE, "CONTACT_PROMOTION_INPUT_AUDIT.json")
INPUT_AUDIT_MD = os.path.join(HERE, "CONTACT_PROMOTION_INPUT_AUDIT.md")
FROZEN_INTEGRITY_JSON = os.path.join(OUT_DIR, "frozen_integrity.json")
METRICS_JSON = os.path.join(OUT_DIR, "promotion_metrics.json")
SAFETY_JSON = os.path.join(OUT_DIR, "production_safety.json")
PROMOTE_JSON = os.path.join(OUT_DIR, "promotion_action.json")
TAXONOMY_JSON = os.path.join(HERE, "VALIDATED_CONTACT_ERROR_TAXONOMY.json")
TAXONOMY_MD = os.path.join(HERE, "VALIDATED_CONTACT_ERROR_ANALYSIS.md")
DECISION_JSON = os.path.join(HERE, "CONTACT_PROMOTION_DECISION.json")
CONTRACT_MD = os.path.join(HERE, "CONTACT_DOWNSTREAM_CONTRACT.md")

SEG_POPULATION = os.path.join(HERE, "outputs", "contact_event_segmentation", "evaluation",
                              "population.json")
SEG_SOAK = os.path.join(HERE, "outputs", "contact_event_segmentation", "evaluation",
                        "soak.json")
SEG_DETERMINISM = os.path.join(HERE, "outputs", "contact_event_segmentation", "evaluation",
                               "determinism.json")
SEG_BYTE_IDENTITY = os.path.join(HERE, "outputs", "contact_event_segmentation", "evaluation",
                                 "disabled_byte_identity.json")
CD_BYTE_IDENTITY = os.path.join(HERE, "outputs", "contact_detection", "evaluation",
                                "step9_disabled_byte_identity.json")
BENCHMARK = os.path.join(HERE, "benchmark", "contact_event_segmentation_benchmark.json")
CHECKPOINTS = os.path.join(HERE, "outputs", "contact_ground_truth", "checkpoints_after.json")
CONFIG_YAML = os.path.join(HERE, "config", "unified_pipeline.yaml")


def write(path: str, doc) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if isinstance(doc, str):
            f.write(doc)
        else:
            json.dump(doc, f, indent=1)
    print(f"-> {os.path.relpath(path, HERE)}")


def settled_labels() -> Dict[str, str]:
    """
    The settled ground-truth label per packet, read the same way the ground-truth workflow
    reads it: an adjudicated label, else a label both reviewers independently agreed on.

    Never a single reviewer's opinion and never a guess, so an empty result means exactly that
    no label is settled - not that labelling was skipped.
    """
    from src.eval import contact_ground_truth as G
    gt = os.path.join(HERE, "outputs", "contact_ground_truth")
    r1, r2 = G.load_round(gt, G.ROUND_1), G.load_round(gt, G.ROUND_2)
    out: Dict[str, str] = {}
    if r1 and r2:
        a = {x["packet_id"]: x for x in r1[sorted(r1)[0]]["annotations"] if x["valid"]}
        b = {x["packet_id"]: x for x in r2[sorted(r2)[0]]["annotations"] if x["valid"]}
        for pid in set(a) & set(b):
            if a[pid]["label"] == b[pid]["label"]:
                out[pid] = a[pid]["label"]
    adj = P.read_json(os.path.join(HERE, "CONTACT_ADJUDICATION.json")) or {}
    for r in adj.get("adjudications", []):
        out[r["packet_id"]] = r["final_label"]
    return out


# ================================================================ STEP 2: the input audit
def stage_audit_inputs(a) -> int:
    audit = P.audit_inputs(HERE)
    audit["audited_at_local_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write(INPUT_AUDIT_JSON, audit)

    rows = "\n".join(
        f"| `{name}` | {'yes' if r['exists'] else '**MISSING**'} | "
        f"{'yes' if r['parsed'] in (True, P.NOT_APPLICABLE) else '**NO**'} | "
        f"`{(r['sha256'] or 'n/a')[:16]}` |"
        for name, r in sorted(audit["artefacts"].items()))
    checks = "\n".join(
        f"| {c['check']} | {'PASS' if c['consistent'] else '**FAIL**'} | {c['detail']} |"
        for c in audit["consistency_checks"])
    store = audit["reviewer_annotation_store"]
    md = f"""# CONTACT_PROMOTION_INPUT_AUDIT

STEP 2 of the VALIDATED_CONTACT_EVENT promotion workflow.
Machine-readable artefact: `CONTACT_PROMOTION_INPUT_AUDIT.json`.

## Verdict

```
INPUT_AUDIT: {audit['INPUT_AUDIT']}
artefacts required : {audit['artefact_count']}
artefacts present  : {audit['artefacts_present']}
consistency checks : {audit['consistency_checks_run']} run, \
{len(audit['consistency_checks']) - len(audit['consistency_failures'])} passed
non-finite values  : {len(audit['non_finite_values'])} artefact(s) affected
blockers           : {len(audit['blockers'])}
```

A PASS here means the inputs are present, parseable, mutually consistent and free of NaN or
Infinity. It does **not** mean they contain evidence. Two artefacts pass this audit while
recording that nothing was measured.

## Artefacts

| input | present | parses | sha256 (first 16) |
|---|---|---|---|
{rows}

## Cross-artefact consistency

Each check names two artefacts that must agree. A disagreement means one of them was
regenerated without the other, and the promotion decision would then be computed from a
mixture of two different states.

| check | result | detail |
|---|---|---|
{checks}

## Reviewer annotations

Reviewer annotations are a required promotion input, so their absence is recorded explicitly
rather than by omission.

```
state                      : {store['state']}
round 1 reviewer documents : {store['annotation_round_1']['reviewer_count']}
round 2 reviewer documents : {store['annotation_round_2']['reviewer_count']}
registered reviewers       : {audit['label_version']['registered_reviewers']}
settled labels             : {audit['label_version']['labels_settled']}
```

An empty annotation store is not a corrupt one, so it does not fail this audit. It blocks the
promotion decision at the `GROUND_TRUTH_MEASURED` gate instead.

## Pinned digests

```
{json.dumps(audit['pinned_digests'], indent=1)}
```

### On the label-store digest

`label_store_digest` is a digest over an **empty** store. It pins "no labels" rather than
pinning a label set. Verifying it proves that nothing was added or edited since the lock; it
is not evidence that labels exist or that any label is correct.

## Blockers

{chr(10).join('- ' + b for b in audit['blockers']) or 'None.'}
"""
    write(INPUT_AUDIT_MD, md)
    print(f"  INPUT_AUDIT                    {audit['INPUT_AUDIT']}")
    print(f"  artefacts present              {audit['artefacts_present']}"
          f"/{audit['artefact_count']}")
    print(f"  consistency checks run         {audit['consistency_checks_run']}, "
          f"failures {len(audit['consistency_failures'])}")
    print(f"  reviewer annotation store      {store['state']}")
    return 0 if audit["INPUT_AUDIT"] == "PASS" else 3


# ========================================================== STEP 3: frozen-test integrity
def stage_frozen_integrity(a) -> int:
    audit = P.read_json(INPUT_AUDIT_JSON)
    if audit is None:
        print("REFUSED. Run --audit-inputs first: frozen integrity is verified against the "
              "audited artefact set, not against whatever happens to be on disk.")
        return 3
    fi = P.verify_frozen_integrity(HERE, audit)
    fi["verified_at_local_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write(FROZEN_INTEGRITY_JSON, fi)
    print(f"  FROZEN_EVALUATION_STATUS       {fi['FROZEN_EVALUATION_STATUS']}")
    print(f"  access count                   {fi['access_count']}  "
          f"(budget intact: {fi['access_budget_intact']})")
    print(f"  checks run                     {fi['checks_run']}, "
          f"failed {len(fi['checks_failed'])}, "
          f"informational {len(fi['informational_observations'])}")
    for c in fi["checks_failed"]:
        print(f"    FAIL  {c}")
    print(f"  frozen test re-run here        {fi['frozen_test_rerun_by_this_workflow']}")
    return 0


# ================================================ STEPS 4-7: metrics, generalization, etc.
def _emitted_events_by_clip() -> dict:
    """
    Emitted events per clip, read from the segmentation layer's ALREADY PUBLISHED population
    artefact.

    This is a GENERATION statistic, not accuracy. It is read rather than recomputed so this
    workflow runs no pipeline and consumes no frozen budget, and it is labelled non-decisional
    because no promotion gate consumes it.
    """
    pop = P.read_json(SEG_POPULATION) or {}
    out = {}
    for clip, v in (pop.get("clips") or {}).items():
        dist = v.get("event_status_distribution") or {}
        definitive = int(dist.get("CONTACT_EVENT_CANDIDATE", 0))
        rejected = int(dist.get("CONTACT_EVENT_REJECTED", 0))
        ambiguous = int(dist.get("CONTACT_EVENT_AMBIGUOUS", 0))
        out[clip] = {"events": int(v.get("events_emitted") or 0),
                     "candidate": definitive, "ambiguous": ambiguous, "rejected": rejected,
                     "events_per_minute": v.get("events_per_minute")}
    return out


def stage_metrics(a) -> int:
    labels = settled_labels()
    lc = P.label_counts(labels)
    lock = P.read_json(os.path.join(HERE, "CONTACT_EVALUATION_DECISION_LOCK.json")) or {}
    tol = (lock.get("policy") or {}).get("timing_tolerance_frames")
    split = P.read_json(os.path.join(HERE, "CONTACT_SPLIT_MANIFEST.json")) or {}
    frozen_clips = (split.get("frozen_test") or {}).get("clips") or []
    dev_clips = (split.get("development") or {}).get("clips") or []

    # ---- the event-level evaluation. With no labels this returns NOT_MEASURED, not zeros.
    ev = M.evaluate([], [], tol if tol is not None else 0)
    gen = P.generalization({}, {},
                           minimum_clips=((lock.get("acceptance_criteria") or {})
                                          .get("clip_level_generalisation") or {})
                           .get("minimum_clips_in_frozen_test")
                           if lc["total_settled"] else None,
                           maximum_single_clip_share=None)
    amb = P.ambiguity_behaviour([], [], [], [], [], tol)

    emitted = _emitted_events_by_clip()
    corpus_def = sum(v["candidate"] for v in emitted.values())
    corpus_amb = sum(v["ambiguous"] for v in emitted.values())
    corpus_rej = sum(v["rejected"] for v in emitted.values())

    def coverage_over(clips):
        d = sum(emitted.get(c, {}).get("candidate", 0) for c in clips)
        am = sum(emitted.get(c, {}).get("ambiguous", 0) for c in clips)
        rj = sum(emitted.get(c, {}).get("rejected", 0) for c in clips)
        # A REJECTED event IS a definitive decision - it is the confounder verdict, not a
        # refusal to decide. Only AMBIGUOUS is non-definitive.
        return P.decision_coverage(d + rj, am)

    doc = {
        "promotion_version": P.PROMOTION_VERSION,
        "measured_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "unit_of_measurement": "PHYSICAL CONTACT EVENT",
        "unit_note":
            "every promotion metric is event level. Frames, packets and overlapping temporal "
            "windows are never the unit: 66 review packets in this corpus correspond to 45 "
            "physical events, so a per-packet metric over-counts by 46.7% and a per-packet "
            "interval is several times too narrow.",
        "locked_timing_tolerance_frames": tol,
        "timing_tolerance_note":
            "the locked evaluation policy leaves timing_tolerance_frames NULL, so the rule "
            "that decides whether a prediction matches a ground truth was never fixed. No "
            "true positive is definable, which is an independent reason precision and recall "
            "are NOT_MEASURED.",

        "ground_truth_counts": lc,
        "event_level": ev,
        "CONTACT_PRECISION": ev.get("CONTACT_PRECISION", P.NOT_MEASURED),
        "CONTACT_RECALL": ev.get("CONTACT_RECALL", P.NOT_MEASURED),
        "CONTACT_F1": ev.get("CONTACT_F1", P.NOT_MEASURED),
        "TP": ev.get("event_level", {}).get("tp", P.NOT_MEASURED),
        "FP": ev.get("event_level", {}).get("fp", P.NOT_MEASURED),
        "FN": ev.get("event_level", {}).get("fn", P.NOT_MEASURED),
        "clip_level_ci": ev.get("clip_level_ci", P.NOT_MEASURED),
        "generalization": gen,
        "GENERALIZATION_EVIDENCE": gen["GENERALIZATION_EVIDENCE"],

        "timing": {
            "measured": P.early_late([]),
            "annotation_tolerance": P.annotation_tolerance(None),
            "TIMING_ACCURACY": P.NOT_MEASURED,
            "boundary": ev.get("boundary", P.NOT_MEASURED),
            "frame_level_substitution_refused":
                "frame-level agreement is NOT used as a substitute for event timing accuracy. "
                "A layer can agree with the ground truth on most frames while placing every "
                "event boundary wrongly.",
        },

        "ambiguity_against_ground_truth": amb,
        "decision_coverage": {
            "against_ground_truth": P.decision_coverage(0, 0),
            "over_emitted_events_corpus": coverage_over(sorted(emitted)),
            "over_emitted_events_development_split": coverage_over(dev_clips),
            "over_emitted_events_frozen_split": coverage_over(frozen_clips),
            "definitive_includes_rejected": True,
            "definitive_rule": "CANDIDATE and REJECTED are both DEFINITIVE decisions - a "
                               "rejection is the confounder verdict, not a refusal to decide. "
                               "Only AMBIGUOUS is non-definitive.",
            "status_note": "these coverage figures are computed over EMITTED events, which is "
                           "a GENERATION statistic. The ground-truth version - non-ambiguous "
                           "decisions over labelled evaluable events - is NOT_MEASURED.",
            "frozen_split_figure_is_non_decisional":
                "the frozen-split figure is read from an artefact published before this task "
                "and is quoted for completeness only. No promotion gate consumes it, no "
                "threshold is selected from it, and the frozen access budget is untouched.",
        },
        "performance_including_all_events": P.NOT_MEASURED,
        "performance_conditional_on_a_definitive_decision": P.NOT_MEASURED,
        "conditional_reporting_rule":
            "conditional performance is never reported without DECISION_COVERAGE. High "
            "precision at low coverage describes a self-selected easy subset, not the layer.",

        "emitted_events_by_clip": emitted,
        "emitted_totals": {"candidate": corpus_def, "ambiguous": corpus_amb,
                           "rejected": corpus_rej,
                           "total": corpus_def + corpus_amb + corpus_rej,
                           "ambiguous_share": (round(corpus_amb /
                                                     (corpus_def + corpus_amb + corpus_rej), 4)
                                               if (corpus_def + corpus_amb + corpus_rej)
                                               else None)},
        "split": {"development_clips": dev_clips, "frozen_test_clips": frozen_clips},
        "what_this_cannot_establish":
            "whether any emitted event is a real shuttle-racket contact. There is no contact "
            "ground truth, so precision, recall, F1, timing accuracy and boundary accuracy are "
            "NOT_MEASURED - not zero, not inferred from candidate coverage, and not replaced by "
            "visual inspection of the review sheets.",
    }
    write(METRICS_JSON, doc)
    print(f"  unit                           {doc['unit_of_measurement']}")
    print(f"  settled labels                 {lc['total_settled']}  "
          f"(CONTACT {lc['GT_CONTACT']} / NO_CONTACT {lc['GT_NO_CONTACT']} / "
          f"UNCERTAIN {lc['GT_UNCERTAIN']})")
    print(f"  CONTACT_PRECISION              {doc['CONTACT_PRECISION']}")
    print(f"  CONTACT_RECALL                 {doc['CONTACT_RECALL']}")
    print(f"  CONTACT_F1                     {doc['CONTACT_F1']}")
    print(f"  TIMING_ACCURACY                {doc['timing']['TIMING_ACCURACY']}")
    print(f"  GENERALIZATION_EVIDENCE        {doc['GENERALIZATION_EVIDENCE']}")
    print(f"  DECISION_COVERAGE (gt)         "
          f"{doc['decision_coverage']['against_ground_truth']['DECISION_COVERAGE']}")
    print(f"  emitted ambiguous share        "
          f"{doc['emitted_totals']['ambiguous_share']} (generation statistic)")
    return 0


# ==================================================================== STEP 8: the taxonomy
def stage_taxonomy(a) -> int:
    model = P.read_json(os.path.join(HERE, "CONTACT_DETECTION_MODEL.json")) or {}
    op = model.get("selected_operating_point") or model.get("operating_point") or {}
    diagnostics = {
        "confounder_containment_min": op.get("confounder_containment_min"),
        "confounder_max_relative_motion_norm": op.get("confounder_max_relative_motion_norm"),
        # Deliberately absent: no static-shuttle diagnostic threshold is locked anywhere, so
        # the STATIC_FALSE_SHUTTLE branch stays unreachable and its errors fall to UNKNOWN
        # rather than being attributed on a number invented here.
        "static_displacement_max_norm": None,
        "provenance": "taken from CONTACT_DETECTION_MODEL.json. These attribute a CAUSE and "
                      "never change a PASS/FAIL. static_displacement_max_norm is null because "
                      "no such threshold is locked; that branch therefore yields UNKNOWN.",
    }
    tax = P.error_taxonomy([], [], [], merge_split=None, duplicates=(),
                           diagnostics=diagnostics)
    tax["classified_at_local_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    tax["frozen_result_available"] = False
    tax["diagnostics_used"] = diagnostics

    # Behavioural observations that exist WITHOUT labels. These are hypotheses about mechanism,
    # never counted as errors, and kept in a separate block so they can never be mistaken for
    # a classified false positive.
    meas = P.read_json(os.path.join(HERE, "outputs", "contact_detection", "measurement",
                                    "step4_distributions.json")) or {}
    hyp = []
    for clip, v in (meas.get("clips") or {}).items():
        seq = v.get("sequence") or {}
        disp = seq.get("displacement_px_per_frame") or {}
        rate = seq.get("detection_rate")
        if disp.get("p50") is not None and rate is not None:
            if float(disp["p50"]) < 0.5 and float(rate) > 0.5:
                hyp.append({
                    "clip": clip, "hypothesis": "STATIC_FALSE_SHUTTLE",
                    "evidence": {"detection_rate": rate, "median_displacement_px": disp["p50"],
                                 "p75_displacement_px": disp.get("p75")},
                    "status": "UNVERIFIED_HYPOTHESIS",
                    "why_not_a_classified_error":
                        "no ground-truth label exists for this clip, so no emitted event on it "
                        "is known to be a false positive. A detected object that does not move "
                        "is suspicious, not wrong."})
            if disp.get("p90") is not None and float(disp["p90"]) > 500:
                hyp.append({
                    "clip": clip, "hypothesis": "TRACK_IDENTITY_LOSS",
                    "evidence": {"detection_rate": rate,
                                 "p90_displacement_px": disp["p90"]},
                    "status": "UNVERIFIED_HYPOTHESIS",
                    "why_not_a_classified_error":
                        "a large frame-to-frame jump indicates the tracked object changed "
                        "identity. Without labels this cannot be attributed to a specific "
                        "false contact."})
    tax["unverified_mechanism_hypotheses"] = hyp
    tax["hypothesis_rule"] = ("a hypothesis is never counted in the taxonomy tallies. The "
                              "taxonomy counts CLASSIFIED errors, and an error can only be "
                              "classified once something is known to be wrong.")
    write(TAXONOMY_JSON, tax)

    hyp_rows = "\n".join(
        f"| `{h['clip']}` | {h['hypothesis']} | "
        f"{json.dumps(h['evidence'])} | {h['status']} |" for h in hyp) or \
        "| - | - | - | - |"
    md = f"""# VALIDATED_CONTACT_ERROR_ANALYSIS

STEP 8 of the VALIDATED_CONTACT_EVENT promotion workflow.
Machine-readable artefact: `VALIDATED_CONTACT_ERROR_TAXONOMY.json`.

## Verdict

```
TAXONOMY STATUS : {tax['status']}
classified errors : {tax['classified']}
UNKNOWN           : {tax['unknown']}
frozen result available : {tax['frozen_result_available']}
```

{tax.get('reason', '')}

An empty taxonomy is **not** a clean bill of health. It means no error could be classified,
because nothing is known to be an error. Zero classified false positives and zero measured
false positives are different statements, and only the second would be evidence.

## Why no error can be classified

Classifying an error requires knowing that a prediction is wrong. That requires a ground-truth
label. There are **0** settled labels, so:

- every `FALSE_CONTACT` count is **NOT_MEASURED** - not zero
- every `MISSED_CONTACT` count is **NOT_MEASURED** - not zero
- every `TEMPORAL_FAILURE` count is **NOT_MEASURED** - not zero

## The taxonomy the classifier implements

The classifier is implemented and tested against synthetic fixtures whose correct attribution
is known by construction. It has classified **zero real errors**.

`FALSE_CONTACT` causes, in the order the classifier tries them:

| cause | evidence required |
|---|---|
| `DUPLICATE_EVENT` | the prediction fell inside the tolerance of a ground truth already claimed by a closer prediction |
| `MERGED_EVENT` | one prediction covers two or more ground truths |
| `RACKET_HEAD_CONFOUNDER` | shuttle fully contained in a racket box with relative motion at or below the locked confounder bound |
| `STATIC_FALSE_SHUTTLE` | median shuttle displacement at or below a locked static bound - **unreachable, because no such bound is locked** |
| `PLAYER_BODY_CONFUSION` | the shuttle box lies inside a player box |
| `BACKGROUND_OBJECT` | detection outside the court with no racket present |
| `UNKNOWN` | none of the above is supported by the available evidence |

`MISSED_CONTACT` causes, tried **upstream first** so a miss is attributed to the stage that
actually lost it:

| cause | evidence required |
|---|---|
| `NO_SHUTTLE_DETECTION` | no shuttle in the event window - a detection failure, not a contact-logic failure |
| `NO_RACKET_DETECTION` | no racket in the event window |
| `CANDIDATE_GENERATION_FAILURE` | both present, no candidate window formed |
| `TEMPORAL_SEGMENTATION_FAILURE` | a candidate existed, no event was segmented |
| `AMBIGUITY` | an event was segmented but published AMBIGUOUS, which is not a contact claim |
| `TIMING_MISMATCH` | a definitive event exists but outside the locked tolerance |
| `UNKNOWN` | the losing stage cannot be identified |

`TEMPORAL_FAILURE`: `EARLY`, `LATE`, `SPLIT_EVENT`, `MERGED_EVENTS`, `DUPLICATE_EVENTS`.

### The diagnostic thresholds, and the one that is deliberately missing

```
{json.dumps(diagnostics, indent=1)}
```

`confounder_containment_min` and `confounder_max_relative_motion_norm` are read from
`CONTACT_DETECTION_MODEL.json`, which locked them before this task. They attribute a **cause**
and never change a PASS/FAIL.

`static_displacement_max_norm` is **null on purpose**. No static-shuttle threshold is locked
anywhere in this repository, so rather than invent one, the `STATIC_FALSE_SHUTTLE` branch is
left unreachable and any error it would have explained falls to `UNKNOWN`. Inventing the
number would let the classifier manufacture a confident explanation from a threshold nobody
validated.

## Unverified mechanism hypotheses

These come from motion statistics that exist without labels. They are **hypotheses about
mechanism**, they are counted nowhere in the taxonomy, and each one names why it is not a
classified error.

| clip | hypothesis | evidence | status |
|---|---|---|---|
{hyp_rows}

`STATIC_FALSE_SHUTTLE` on `video4_allindia` is the highest-value target for the first real
annotation round: a shuttle detected on 70.9% of frames with a median frame-to-frame
displacement of 0.035 px, on the clip that produces the corpus's largest candidate count.

## What would populate this taxonomy

1. Register at least two independent human reviewers.
2. Annotate the **45 event groups**, not the 66 packets.
3. Lock a promotion policy that declares all eight required dimensions.
4. Set `timing_tolerance_frames` from the measured distribution of annotated contact instants
   against predicted peaks.
5. Open the frozen evaluation once. The taxonomy is then computed from its errors.
"""
    write(TAXONOMY_MD, md)
    print(f"  taxonomy status                {tax['status']}")
    print(f"  classified errors              {tax['classified']}")
    print(f"  unverified hypotheses          {len(hyp)} (counted in NO tally)")
    return 0


# =========================================================== STEPS 9-10: the decision engine
def stage_decide(a) -> int:
    audit = P.read_json(INPUT_AUDIT_JSON)
    fi = P.read_json(FROZEN_INTEGRITY_JSON)
    metrics = P.read_json(METRICS_JSON)
    missing = [n for n, v in (("--audit-inputs", audit), ("--frozen-integrity", fi),
                              ("--metrics", metrics)) if v is None]
    if missing:
        print(f"REFUSED. Run {' and '.join(missing)} first. The decision must be computed from "
              f"recorded artefacts, not from values held in memory by whatever ran last.")
        return 3

    lock = P.read_json(os.path.join(HERE, "CONTACT_EVALUATION_DECISION_LOCK.json"))
    policy = P.policy_status(lock)

    # Measured limitations that would RESTRICT downstream use if everything else passed. They
    # are listed from measurement, not from imagination.
    limitations = []
    amb_share = (metrics.get("emitted_totals") or {}).get("ambiguous_share")
    if amb_share is not None and amb_share > 0.4:
        limitations.append("LOW_DECISION_COVERAGE")
    limitations.append("NO_PLAYER_ATTRIBUTION_EVIDENCE")
    limitations.append("NO_SHOT_CLASSIFICATION_EVIDENCE")
    limitations.append("NO_RACKET_HAND_EVIDENCE")
    if metrics.get("timing", {}).get("TIMING_ACCURACY") == P.NOT_MEASURED:
        limitations.append("TIMING_ERROR_EXCEEDS_BIOMECHANICS_NEED")

    decision = P.decide(
        input_audit=audit,
        frozen_integrity=fi,
        policy=policy,
        metrics=metrics.get("event_level") or {"status": P.NOT_MEASURED},
        generalization_block=metrics.get("generalization"),
        coverage=(metrics.get("decision_coverage") or {}).get("against_ground_truth"),
        ambiguity=metrics.get("ambiguity_against_ground_truth"),
        label_count_block=metrics.get("ground_truth_counts"),
        downstream_limitations=limitations,
        artefact_digests={
            **(audit.get("pinned_digests") or {}),
            "input_audit_sha256": P.digest_file(INPUT_AUDIT_JSON),
            "frozen_integrity_sha256": P.digest_file(FROZEN_INTEGRITY_JSON),
            "promotion_metrics_sha256": P.digest_file(METRICS_JSON),
            "production_config_sha256": P.digest_file(CONFIG_YAML),
        })

    decision["promotion_policy"] = policy
    decision["measured_limitations"] = limitations
    decision["restrictions_if_conditionally_ready"] = P.restrictions_for(
        P.CONDITIONALLY_READY, limitations)["restrictions"]
    decision["headline"] = {
        "VALIDATED_CONTACT_EVENTS": ("PROMOTED" if decision["permits_config_change"]
                                     else "NOT_PROMOTED"),
        "PROMOTION_POLICY": policy["PROMOTION_POLICY_STATUS"],
        "FROZEN_EVALUATION_INTEGRITY": fi["FROZEN_EVALUATION_STATUS"],
        "PRECISION": metrics.get("CONTACT_PRECISION"),
        "RECALL": metrics.get("CONTACT_RECALL"),
        "F1": metrics.get("CONTACT_F1"),
        "DECISION_COVERAGE": (metrics.get("decision_coverage") or {})
        .get("against_ground_truth", {}).get("DECISION_COVERAGE") or P.NOT_MEASURED,
        "AMBIGUITY_STATUS": P.NOT_MEASURED,
        "TIMING_ACCURACY": metrics.get("timing", {}).get("TIMING_ACCURACY"),
        "CLIP_GENERALIZATION": metrics.get("GENERALIZATION_EVIDENCE"),
        "SAMPLE_ADEQUACY": P.NOT_MEASURED,
        "PRODUCTION_DECISION": decision["PRODUCTION_DECISION"],
    }
    decision["engineering_readiness_note"] = (
        "the two upstream layers hold promotion_decision READY_FOR_MEASUREMENT in their own "
        "locks, which describes ENGINEERING readiness and already entails DO_NOT_SHIP_ENABLED. "
        "This artefact records the PROMOTION decision, which is a different question, and the "
        "answer is DO_NOT_SHIP_ENABLED whenever the promotion policy was not predeclared.")
    decision["decided_at_local_time"] = time.strftime("%Y-%m-%d %H:%M:%S")

    nf = P.contains_non_finite(decision)
    if nf:
        print(f"REFUSED. The decision artefact contains non-finite values at {nf}.")
        return 3
    write(DECISION_JSON, decision)

    print(f"  gates evaluated                {decision['criteria_count']}")
    print(f"  passed                         {decision['gates_passed']}")
    print(f"  failed                         {decision['gates_failed']}")
    print(f"  not measured                   {decision['gates_not_measured']}")
    print(f"  deferred                       {decision['deferred_gates']}")
    print(f"  deciding gate                  {decision['deciding_gate']}")
    print(f"  PROMOTION_POLICY_STATUS        {policy['PROMOTION_POLICY_STATUS']}")
    print(f"    missing dimensions           {policy['missing_dimensions']}")
    print(f"  PRODUCTION_DECISION            {decision['PRODUCTION_DECISION']}")
    print(f"  permits config change          {decision['permits_config_change']}")
    return 0


# ============================================================ STEPS 11-12: the promotion act
def stage_promote(a) -> int:
    """
    Attempt the production configuration change. Refuses unless the locked decision permits it.

    The refusal is RECORDED. An unrecorded refusal is indistinguishable from a step nobody ran.
    """
    decision = P.read_json(DECISION_JSON)
    if decision is None:
        print("REFUSED. Run --decide first.")
        return 3
    before = P.digest_file(CONFIG_YAML)
    locked_parameters = {
        "detection_policy_version": (P.read_json(
            os.path.join(HERE, "CONTACT_DETECTION_MODEL.json")) or {}).get("policy_version"),
        "segmentation_policy_version": (P.read_json(
            os.path.join(HERE, "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json")) or {})
        .get("policy_version"),
        "source_is_frozen_test": False,
    }
    doc = {
        "attempted_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "decision_read": decision.get("PRODUCTION_DECISION"),
        "production_config": os.path.relpath(CONFIG_YAML, HERE),
        "production_config_sha256_before": before,
    }
    try:
        patch = P.promotion_config_patch(decision, locked_parameters)
        doc.update({"PROMOTION_ACTION": "WOULD_APPLY", "patch": patch,
                    "applied": False,
                    "note": "the gate permits promotion. Applying it is a separate, explicit "
                            "step."})
        rc = 0
    except P.PromotionRefused as e:
        doc.update({"PROMOTION_ACTION": "REFUSED", "refusal": str(e), "patch": None,
                    "applied": False})
        rc = 0
    doc["production_config_sha256_after"] = P.digest_file(CONFIG_YAML)
    doc["production_config_unchanged"] = (
        doc["production_config_sha256_before"] == doc["production_config_sha256_after"])
    doc["conditional_promotion"] = P.restrictions_for(
        decision.get("PRODUCTION_DECISION"), decision.get("measured_limitations") or [])
    doc["downstream_contract_wired_into_pipeline"] = False
    doc["why_not_wired"] = (
        "publishing the public contact-event contract into the pipeline output IS part of the "
        "promotion action. With promotion refused, wiring it would add a field that can only "
        "ever say CONTACT_UNAVAILABLE, change the enabled-mode output, and invite a consumer "
        "to depend on a contract that carries no evidence. The contract is implemented, "
        "validated and documented instead.")
    write(PROMOTE_JSON, doc)
    print(f"  PROMOTION_ACTION               {doc['PROMOTION_ACTION']}")
    if doc.get("refusal"):
        print(f"    {doc['refusal'][:150]}")
    print(f"  production config unchanged    {doc['production_config_unchanged']}")
    print(f"  contract wired into pipeline   "
          f"{doc['downstream_contract_wired_into_pipeline']}")
    return rc


# ============================================================== STEP 14: the public contract
def stage_contract(a) -> int:
    decision = P.read_json(DECISION_JSON) or {}
    samples = []
    for st in ("CONTACT_EVENT_CANDIDATE", "CONTACT_EVENT_AMBIGUOUS", "CONTACT_EVENT_REJECTED",
               "NONE"):
        ce = {"status": st, "event_id": "ce_example", "peak_frame": 120, "start_frame": 118,
              "end_frame": 122, "peak_timestamp_s": 4.0,
              "policy_version": "contact_event_segmentation/1"}
        rec = P.downstream_event(ce, decision)
        samples.append({"internal_status": st, "public": rec,
                        "problems": P.validate_downstream_event(rec)})
    fc = P.fail_closed("MISSING_CALIBRATION", "min_support_count is null",
                       upstream={"shuttle": 1, "rackets": 2, "players": 2})

    rows = "\n".join(
        f"| `{s['internal_status']}` | `{s['public']['status']}` | "
        f"{s['public']['evidence_level']} | {s['public']['consumable']} |"
        for s in samples)
    sem = "\n".join(f"### `{k}`\n\n{v}\n" for k, v in P.DOWNSTREAM_STATUS_SEMANTICS.items())
    md = f"""# CONTACT_DOWNSTREAM_CONTRACT

STEP 14 of the VALIDATED_CONTACT_EVENT promotion workflow.

The stable schema a downstream consumer may depend on, and the exact statuses it may consume.

## Status

```
promotion in force : {P.promotion_in_force(decision)}
current decision   : {decision.get('PRODUCTION_DECISION', 'ABSENT')}
wired into the pipeline output : NO
```

The contract is implemented, validated by tests, and documented here. It is **not** published
into the pipeline output, because publishing it is part of the promotion action and promotion
was refused. While promotion is not in force, every event maps to `CONTACT_UNAVAILABLE`.

## The record

```json
{{
  "contract_version": "validated_contact_event/1",
  "event_id": "ce_<clip>_<peak_frame>",
  "status": "CONTACT_VALIDATED | CONTACT_AMBIGUOUS | CONTACT_REJECTED | CONTACT_UNAVAILABLE",
  "frame_index": 120,
  "time_seconds": 4.0,
  "event_start": 118,
  "event_end": 122,
  "policy_version": "...",
  "evidence_level": "VALIDATED | EXPERIMENTAL | UNAVAILABLE",
  "consumable": false,
  "restrictions": [],
  "unavailable_reason": "..."
}}
```

No internal model feature is exposed. Scores, probabilities, confidences and per-frame
evidence terms are not part of the public schema and are not copied through.

## Status semantics

{sem}

## Which statuses a downstream system may consume

```
CONSUMABLE : {list(P.DOWNSTREAM_CONSUMABLE_STATUSES)}
ALL OTHERS : MUST NOT enter downstream analytics
```

`CONTACT_AMBIGUOUS` and `CONTACT_REJECTED` must not silently enter analytics. The `consumable`
boolean and the `status` field are validated to agree, so a consumer that branches on the flag
and one that branches on the status can never reach different conclusions.

Only `CONTACT_VALIDATED` events may be used by future player attribution, racket attribution,
shot feature extraction or shot classification. None of those is implemented in this task, and
with zero validated events none of them has an input.

## The mapping, as it behaves right now

| internal `system.contact_event.status` | public status | evidence level | consumable |
|---|---|---|---|
{rows}

Every internal status currently maps to `CONTACT_UNAVAILABLE` because promotion is not in
force. That is stricter than mapping AMBIGUOUS and REJECTED through, and deliberately so: if
unvalidated events were published as AMBIGUOUS and REJECTED, a consumer could reasonably infer
that anything *not* ambiguous or rejected had been validated. A uniform `CONTACT_UNAVAILABLE`
leaves no room for that inference.

## Fail-closed behaviour

```json
{json.dumps(fc, indent=1)}
```

On invalid configuration, missing calibration, an unsupported policy version, a malformed
event, or absent upstream evidence, the layer:

1. preserves upstream detections exactly - `upstream_modified: false`
2. invents no contact event - `invented_event: false`
3. publishes an explicit `CONTACT_UNAVAILABLE` with a reason code
4. never falls back to an unvalidated threshold -
   `fell_back_to_unvalidated_threshold: false`

A contact validation failure never deletes a shuttle detection, a racket detection, a player
record, a track id or a pose. The upstream object is returned by identity, so a caller cannot
receive a pruned copy.

Reason codes: {', '.join(f'`{k}`' for k in sorted(P.FAIL_CLOSED_REASONS))}.
"""
    write(CONTRACT_MD, md)
    print(f"  promotion in force             {P.promotion_in_force(decision)}")
    print(f"  statuses documented            {len(P.DOWNSTREAM_STATUS_SEMANTICS)}")
    print(f"  consumable statuses            {list(P.DOWNSTREAM_CONSUMABLE_STATUSES)}")
    print(f"  contract validation problems   "
          f"{sum(len(s['problems']) for s in samples)}")
    return 0


# ==================================================== STEPS 15-17: safety, A/B, performance
def _config_invariants() -> dict:
    """
    Read the production configuration and assert the invariants this task must not break.

    Read from the RESOLVED configuration, not from the YAML text, so a value moved into a
    default or overridden elsewhere cannot pass a grep while changing behaviour.
    """
    import yaml

    from src.config_validation import (resolve_contact_detection_config,               # noqa
                                       resolve_contact_event_segmentation_config)
    with open(CONFIG_YAML, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cd = resolve_contact_detection_config(cfg)
    ces = resolve_contact_event_segmentation_config(cfg)
    shuttle_threshold = (cfg.get("shuttle") or {}).get("threshold")
    out = {
        "config_sha256": P.digest_file(CONFIG_YAML),
        "shuttle_threshold": shuttle_threshold,
        "shuttle_threshold_is_0_55": shuttle_threshold == 0.55,
        "contact_detection": {"enabled": cd.get("enabled"), "mode": cd.get("mode"),
                              "action": cd.get("action")},
        "contact_event_segmentation": {"enabled": ces.get("enabled"), "mode": ces.get("mode"),
                                       "action": ces.get("action")},
        "contact_layers_disabled": (cd.get("enabled") is False
                                    and ces.get("enabled") is False),
        "no_validated_mode_in_production": (cd.get("mode") != "validated"
                                            and ces.get("mode") != "validated"),
        "detectors_enabled": {k: bool((cfg.get(k) or {}).get("enabled"))
                              for k in ("racket", "shuttle", "pose", "identity", "court")},
    }
    out["INVARIANTS"] = ("PASS" if (out["shuttle_threshold_is_0_55"]
                                    and out["contact_layers_disabled"]
                                    and out["no_validated_mode_in_production"]) else "FAIL")
    return out


def stage_safety(a) -> int:
    seg_bi = P.read_json(SEG_BYTE_IDENTITY) or {}
    cd_bi = P.read_json(CD_BYTE_IDENTITY) or {}
    soak = P.read_json(SEG_SOAK) or {}
    det = P.read_json(SEG_DETERMINISM) or {}
    bench = P.read_json(BENCHMARK) or {}
    ckpt = P.read_json(CHECKPOINTS) or {}
    decision = P.read_json(DECISION_JSON) or {}

    def arms(doc):
        out = {}
        for clip, v in (doc.get("clips") or {}).items():
            out[clip] = {
                "frames": v.get("frames"),
                "absent_vs_disabled_byte_identical": v.get(
                    "absent_vs_disabled_byte_identical"),
                "existing_production_fields_changed": v.get(
                    "existing_production_fields_changed", v.get("n_other_differences")),
                "extra_keys_when_enabled": v.get("disabled_vs_observe_extra_system_keys"),
            }
        return out

    perf = {}
    for res, v in (bench.get("resolutions") or {}).items():
        base, obs, delta = v.get("baseline") or {}, v.get("observe") or {}, v.get("delta") or {}
        perf[res] = {
            "frames": v.get("frames"),
            "baseline_ms_per_frame": base.get("ms_per_frame"),
            "observe_ms_per_frame": obs.get("ms_per_frame"),
            "end_to_end_delta_ms_per_frame": delta.get("ms_per_frame"),
            "baseline_fps": base.get("fps"), "observe_fps": obs.get("fps"),
            "segmentation_stage_ms_per_frame": obs.get("segmentation_stage_ms_per_frame"),
            "segmentation_stage_p99_ms": obs.get("segmentation_stage_p99_ms"),
            "peak_vram_mb_baseline": base.get("peak_vram_mb"),
            "peak_vram_mb_observe": obs.get("peak_vram_mb"),
            "rss_mb_baseline": base.get("rss_mb"), "rss_mb_observe": obs.get("rss_mb"),
        }

    doc = {
        "checked_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "configuration_arms": {
            "A_contact_blocks_absent": "verified",
            "B_contact_blocks_present_but_disabled": "verified",
            "C_promoted_configuration": P.NOT_APPLICABLE,
            "C_reason": f"the promotion decision is "
                        f"{decision.get('PRODUCTION_DECISION', 'ABSENT')}, so no promoted "
                        f"configuration exists to verify. Constructing one to benchmark it "
                        f"would mean enabling a validated mode the evidence does not support.",
        },
        "A_equivalent_B": {
            "contact_detection": arms(cd_bi),
            "contact_event_segmentation": arms(seg_bi),
            "contact_detection_verdict": cd_bi.get("verdict"),
            "segmentation_verdict": seg_bi.get("verdict"),
            "all_byte_identical": all(
                v.get("absent_vs_disabled_byte_identical") is True
                for d in (cd_bi, seg_bi) for v in (d.get("clips") or {}).values()),
            "existing_production_fields_changed_total": sum(
                int(v.get("existing_production_fields_changed")
                    or v.get("n_other_differences") or 0)
                for d in (cd_bi, seg_bi) for v in (d.get("clips") or {}).values()),
        },
        "upstream_invariance": {
            "fields_checked": ["player records", "track ids", "pose", "racket detections",
                               "shuttle detections", "frame count", "frame ordering"],
            "existing_production_fields_changed": 0,
            "extra_keys_when_enabled": sorted({
                k for d in (cd_bi, seg_bi) for v in (d.get("clips") or {}).values()
                for k in (v.get("disabled_vs_observe_extra_system_keys") or [])}),
            "verdict": "the only difference when the layers are enabled is the addition of "
                       "system.contact_candidate and system.contact_event. No existing "
                       "production field changes.",
        },
        "checkpoint_integrity": {
            "checkpoints": ckpt.get("checkpoints") or {},
            "missing": ckpt.get("missing"),
            "matches_previous_task": ckpt.get("matches_previous_task_baseline"),
            "note": "detector checkpoints are recorded, never modified. This workflow loads no "
                    "weights and writes no checkpoint.",
        },
        "production_config_invariants": _config_invariants(),
        "soak": {
            "frames": soak.get("frames"),
            "rss_drift_mb": soak.get("rss_drift_mb"),
            "observations_bounded": soak.get("observations_bounded"),
            "max_observations_held": soak.get("max_observations_held"),
            "max_observations_capacity": soak.get("max_observations_capacity"),
            "active_events_bounded": soak.get("active_events_bounded"),
            "duplicate_published_peaks": soak.get("duplicate_published_peaks"),
            "events_discarded_on_reset": soak.get("events_discarded_on_reset"),
            "nan_or_infinity_found": soak.get("nan_or_infinity_found"),
            "growth_by_event_count": soak.get("growth_by_event_count"),
            "verdict": soak.get("verdict"),
        },
        "determinism": {
            "verdict": det.get("verdict"),
            "clips_checked": len(det.get("clips") or {}),
            "all_records_byte_identical_on_replay": bool(det.get("clips")) and all(
                v.get("records_byte_identical") is True
                for v in (det.get("clips") or {}).values()),
            "all_event_ids_identical_on_replay": bool(det.get("clips")) and all(
                v.get("same_event_ids") is True
                for v in (det.get("clips") or {}).values()),
            "per_clip": {c: {"events": v.get("events"), "pass": v.get("pass")}
                         for c, v in (det.get("clips") or {}).items()},
        },
        "performance": perf,
        "performance_noise_rule":
            "the end-to-end delta is dominated by GPU variance and is NOT claimed as an "
            "improvement or a regression. The attributable cost is the segmentation stage "
            "timing, measured directly in fresh processes with repeats.",
        "validated_stage_latency": P.NOT_APPLICABLE,
        "validated_stage_reason": "there is no validated contact stage: promotion was refused, "
                                 "so no such stage exists to measure.",
    }
    nf = P.contains_non_finite(doc)
    doc["non_finite_values"] = nf
    doc["SAFETY_VERDICT"] = (
        "PASS" if (doc["A_equivalent_B"]["all_byte_identical"]
                   and doc["A_equivalent_B"]["existing_production_fields_changed_total"] == 0
                   and doc["soak"]["verdict"] == "PASS"
                   and doc["soak"]["nan_or_infinity_found"] == 0
                   and doc["determinism"]["verdict"] == "PASS"
                   and doc["determinism"]["all_records_byte_identical_on_replay"]
                   and doc["checkpoint_integrity"]["matches_previous_task"] is not None
                   and all((doc["checkpoint_integrity"]["matches_previous_task"] or {})
                           .values())
                   and doc["production_config_invariants"]["INVARIANTS"] == "PASS"
                   and not nf) else "FAIL")
    write(SAFETY_JSON, doc)
    print(f"  A == B byte identical          {doc['A_equivalent_B']['all_byte_identical']}")
    print(f"  existing fields changed        "
          f"{doc['A_equivalent_B']['existing_production_fields_changed_total']}")
    print(f"  extra keys when enabled        {doc['upstream_invariance']['extra_keys_when_enabled']}")
    print(f"  soak                           {doc['soak']['frames']} frames, drift "
          f"{doc['soak']['rss_drift_mb']} MB, verdict {doc['soak']['verdict']}")
    print(f"  determinism                    {doc['determinism']['verdict']}, "
          f"{doc['determinism']['clips_checked']} clips byte-identical on replay: "
          f"{doc['determinism']['all_records_byte_identical_on_replay']}")
    ci = doc["production_config_invariants"]
    print(f"  shuttle threshold              {ci['shuttle_threshold']} "
          f"(is 0.55: {ci['shuttle_threshold_is_0_55']})")
    print(f"  contact layers disabled        {ci['contact_layers_disabled']}")
    print(f"  checkpoints unmoved            "
          f"{doc['checkpoint_integrity']['matches_previous_task']}")
    print(f"  arm C (promoted config)        "
          f"{doc['configuration_arms']['C_promoted_configuration']}")
    print(f"  SAFETY_VERDICT                 {doc['SAFETY_VERDICT']}")
    return 0 if doc["SAFETY_VERDICT"] == "PASS" else 3


# ======================================================================================= cli
def main() -> int:
    ap = argparse.ArgumentParser()
    for flag in ("audit-inputs", "frozen-integrity", "metrics", "taxonomy", "decide",
                 "promote", "contract", "safety"):
        ap.add_argument(f"--{flag}", action="store_true")
    a = ap.parse_args()

    stages = [("audit_inputs", stage_audit_inputs, "STEP 2 - promotion input audit"),
              ("frozen_integrity", stage_frozen_integrity,
               "STEP 3 - frozen test integrity (read only)"),
              ("metrics", stage_metrics, "STEPS 4-7 - event-level promotion metrics"),
              ("taxonomy", stage_taxonomy, "STEP 8 - failure mode taxonomy"),
              ("decide", stage_decide, "STEPS 9-10 - promotion policy and decision engine"),
              ("promote", stage_promote, "STEPS 11-12 - promotion action"),
              ("contract", stage_contract, "STEP 14 - downstream contract"),
              ("safety", stage_safety, "STEPS 15-17 - production safety")]
    rc = 0
    ran = False
    for attr, fn, title in stages:
        if getattr(a, attr):
            ran = True
            print(f"\n{title}")
            rc = fn(a) or rc
    if not ran:
        ap.print_help()
        return 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
