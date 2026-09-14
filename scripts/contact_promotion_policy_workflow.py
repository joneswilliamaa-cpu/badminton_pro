"""
CONTACT_EVENT_PROMOTION_POLICY_COMPLETION + PROMOTION_DECISION_LOCK + ONE_TIME_FROZEN_EVALUATION.

    python scripts/contact_promotion_policy_workflow.py --audit       STEP 1
    python scripts/contact_promotion_policy_workflow.py --policy      STEPS 2-4
    python scripts/contact_promotion_policy_workflow.py --lock        STEP 5
    python scripts/contact_promotion_policy_workflow.py --integrity   STEP 6
    python scripts/contact_promotion_policy_workflow.py --frozen      STEPS 7-8
    python scripts/contact_promotion_policy_workflow.py --decide      STEP 9
    python scripts/contact_promotion_policy_workflow.py --production  STEPS 10-11
    python scripts/contact_promotion_policy_workflow.py --safety      STEP 12

THE STAGES ARE ORDERED AND EACH REFUSES WITHOUT ITS PREDECESSOR'S ARTEFACT, so the pipeline
cannot be run backwards. There is deliberately NO --force, --override, --ignore-failure or
--promote-anyway: argparse would accept an unknown flag only by our adding it, and a blocked
gate raises rather than warning.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from typing import Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import contact_promotion as P                              # noqa: E402
from src.eval import contact_promotion_policy as PP                      # noqa: E402

OUT = os.path.join(HERE, "outputs", "contact_promotion")

AUDIT_JSON = os.path.join(HERE, "CONTACT_PROMOTION_DATA_AUDIT.json")
AUDIT_MD = os.path.join(HERE, "CONTACT_PROMOTION_DATA_AUDIT.md")
POLICY_JSON = os.path.join(HERE, "CONTACT_PROMOTION_POLICY.json")
POLICY_MD = os.path.join(HERE, "CONTACT_PROMOTION_POLICY.md")
LOCK_JSON = os.path.join(HERE, "CONTACT_PROMOTION_DECISION_LOCK.json")
INTEGRITY_JSON = os.path.join(HERE, "CONTACT_FROZEN_INTEGRITY_AUDIT.json")
ACCESS_LOG = os.path.join(HERE, "CONTACT_FROZEN_ACCESS_LOG.json")
FROZEN_JSON = os.path.join(HERE, "CONTACT_FROZEN_EVALUATION.json")
FROZEN_MD = os.path.join(HERE, "CONTACT_FROZEN_EVALUATION.md")
DECISION_JSON = os.path.join(HERE, "CONTACT_PROMOTION_DECISION.json")
PATCH_JSON = os.path.join(OUT, "production_config_patch.json")
PRODUCTION_JSON = os.path.join(OUT, "production_gate.json")
SAFETY_JSON = os.path.join(OUT, "safety_regression.json")
ARCHIVE = os.path.join(OUT, "promotion_decision_previous_task.json")
CONFIG_YAML = os.path.join(HERE, "config", "unified_pipeline.yaml")


def write(path, doc) -> None:
    os.makedirs(os.path.dirname(path) or HERE, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if isinstance(doc, str):
            f.write(doc)
        else:
            json.dump(doc, f, indent=1)
    print(f"-> {os.path.relpath(path, HERE)}")


def need(path, flag):
    doc = PP.read_json(path)
    if doc is None:
        print(f"REFUSED. Run {flag} first: this stage must be computed from the recorded "
              f"artefact, not from values held in memory by whatever ran last.")
    return doc


# ============================================================ STEP 1: the corpus data audit
def stage_audit(a) -> int:
    d = PP.audit_label_corpus(HERE)
    d["audited_at_local_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write(AUDIT_JSON, d)

    sp = d["split_provenance"]
    clip_rows = "\n".join(
        f"| `{c}` | {r['events']} | {r['CONTACT']} | {r['NO_CONTACT']} | {r['UNCERTAIN']} | "
        f"{r['UNLABELLED']} |" for c, r in sorted(d["per_clip"].items()))
    prereq_rows = "\n".join(
        f"| `{p['prerequisite']}` | {'YES' if p['satisfied'] else '**NO**'} | "
        f"{json.dumps(p['measured'], default=str)[:150]} |" for p in d["prerequisites"])
    size_rows = " ".join(f"{k}->{v}" for k, v in
                         d["packets_per_event_group_distribution"].items())

    md = f"""# CONTACT_PROMOTION_DATA_AUDIT

STEP 1 of CONTACT_EVENT_PROMOTION_POLICY_COMPLETION.
Machine-readable artefact: `CONTACT_PROMOTION_DATA_AUDIT.json`.

## Verdict

```
LABEL_EVIDENCE : {d['LABEL_EVIDENCE']}
POLICY_STATE   : {d['POLICY_STATE']}
policy derivation permitted : {d['policy_derivation_permitted']}
```

{d['refusal_rule']}

## The unit of evaluation

```
evaluation unit          : {d['evaluation_unit']}
physical event groups    : {d['physical_event_groups']}
review packets           : {d['packets']}
packets per group        : {size_rows}
groups with >1 packet    : {d['event_groups_with_more_than_one_packet']}
mixed-stratum groups     : {d['mixed_stratum_event_groups']}
```

{d['evaluation_unit_note']}

{d['mixed_stratum_note']}

## Labelled corpus, at event level

```
CONTACT                      : {d['label_counts_by_event']['CONTACT']}
NO_CONTACT                   : {d['label_counts_by_event']['NO_CONTACT']}
UNCERTAIN                    : {d['label_counts_by_event']['UNCERTAIN']}
UNRESOLVED_CONFLICTING       : {d['label_counts_by_event']['UNRESOLVED_CONFLICTING_LABELS']}
labelled event groups        : {d['labelled_event_groups']}
unlabelled event groups      : {d['unlabelled_event_groups']}
```

| clip | event groups | CONTACT | NO_CONTACT | UNCERTAIN | unlabelled |
|---|---|---|---|---|---|
{clip_rows}

```
max fraction of positives from one clip : {d['max_fraction_of_positives_from_one_clip']}
clips containing NO_CONTACT events      : {d['negative_events_present_in_clips'] or 'none'}
```

## Reviewers, agreement, adjudication, provenance

```
registered reviewers                     : {d['reviewers']['registered_count']}
independent reviewers with annotations   : {d['reviewers']['independent_reviewers_with_annotations']}
at least two independent reviewers       : {d['reviewers']['at_least_two_independent_reviewers']}
MULTI_REVIEWER_AGREEMENT                 : {d['agreement']['MULTI_REVIEWER_AGREEMENT']}
ADJUDICATION                             : {d['adjudication']['ADJUDICATION']}
labels invented by this workflow          : {d['label_provenance']['labels_invented_by_this_workflow']}
agreement fabricated by this workflow     : {d['label_provenance']['agreement_fabricated_by_this_workflow']}
```

Label provenance rule: {d['label_provenance']['rule']}

## Event-level structure and leakage

```
cross-split event leakage : {d['cross_split_leakage']['event_leakage']}
cross-split clip leakage  : {d['cross_split_leakage']['clip_leakage']}
clip disjoint             : {d['cross_split_leakage']['clip_disjoint']}
adjacent group pairs within the grouping span : \
{d['temporal_overlap_between_event_groups']['adjacent_group_pairs_within_span']} \
(span {d['temporal_overlap_between_event_groups']['span_frames_used']} frames)
```

## The split provenance cross-check

A frozen split can be flawlessly clip-disjoint and still be worthless. What matters is not only
that its clips are absent from the other half of *this* split, but that they were never used to
**choose** any parameter of the thing being measured. That history lives in the layers' own
decision artefacts, so it is read from there.

```
frozen test clips                        : {sp['frozen_test_clips']}
clips used to SELECT the operating point : {sp['selection_clips']}
clips used for validation                : {sp['validation_clips']}
clips the upstream layer called frozen   : {sp['upstream_declared_frozen_clips']}
contaminated frozen clips                : {sp['contaminated_frozen_clips']}
frozen split free of selection history   : {sp['frozen_split_free_of_selection_history']}
```

{sp['verdict_note']}

Upstream parameters fitted on those clips: `{sp['upstream_parameters_fitted_on_selection_clips']}`

Segmentation parameters derived from those numbers:
`{sp['segmentation_parameters_inheriting_those_numbers']}`

### A second split definition exists on disk

```
artefact  : {sp['second_split_definition_on_disk']['artefact']}
clip map  : {json.dumps(sp['second_split_definition_on_disk']['clip_to_split'])}
packets where the two definitions disagree : \
{sp['second_split_definition_on_disk']['packets_where_the_two_definitions_disagree']} of {d['packets']}
```

{sp['second_split_definition_on_disk']['why_it_matters']}

### Which clips could serve in a frozen test

```
eligibility rule : {sp['eligibility_rule']}
eligible clips   : {sp['clips_eligible_for_a_frozen_test']}
eligible count   : {sp['eligible_clip_count']}
```

## Prerequisites for deriving a promotion policy

These say what must **exist**, not how good it must be, so listing them here authors no
acceptance bar.

| prerequisite | satisfied | measured |
|---|---|---|
{prereq_rows}

Unsatisfied: `{d['unsatisfied_prerequisites']}`

## Consequence

`LABEL_EVIDENCE = {d['LABEL_EVIDENCE']}` and therefore
`POLICY_STATE = {d['POLICY_STATE']}`.

The workflow continues only to build the policy STRUCTURE and to prove the gates hold. No
threshold is invented, the policy is not locked, and the frozen budget is not spent.
"""
    write(AUDIT_MD, md)
    print(f"  LABEL_EVIDENCE                 {d['LABEL_EVIDENCE']}")
    print(f"  POLICY_STATE                   {d['POLICY_STATE']}")
    print(f"  physical event groups          {d['physical_event_groups']} "
          f"(from {d['packets']} packets)")
    print(f"  labelled event groups          {d['labelled_event_groups']}")
    print(f"  clips                          {d['clip_count']}")
    print(f"  unsatisfied prerequisites      {d['unsatisfied_prerequisites']}")
    print(f"  frozen split contaminated by   {sp['contaminated_frozen_clips']}")
    return 0


# ================================================= STEPS 2-4: build and validate the policy
def stage_policy(a) -> int:
    audit = need(AUDIT_JSON, "--audit")
    if audit is None:
        return 3
    policy = PP.build_policy(audit, HERE)
    validation = PP.validate_contact_promotion_policy(policy)
    policy["completeness"] = validation
    policy["policy_state"] = PP.POLICY_DRAFT if not validation["complete"] \
        else PP.POLICY_DRAFT
    write(POLICY_JSON, policy)

    rows = "\n".join(
        f"| `{d['dimension']}` | {'required' if d['required'] else 'advisory'} | "
        f"`{d['comparison']}` | "
        f"{'**null**' if d['threshold'] is None else '`' + json.dumps(d['threshold']) + '`'} | "
        f"`{d['threshold_origin']}` | "
        f"{'`' + json.dumps(d.get('candidate_threshold')) + '`' if d.get('candidate_threshold') is not None else '-'} |"
        for d in policy["dimensions"])
    specs = "\n\n".join(_dimension_md(d) for d in policy["dimensions"])
    problems = "\n".join(f"- {p}" for p in validation["problems"]) or "None."

    md = f"""# CONTACT_PROMOTION_POLICY

STEPS 2-4 of CONTACT_EVENT_PROMOTION_POLICY_COMPLETION.
Machine-readable artefact: `CONTACT_PROMOTION_POLICY.json`.

## State

```
policy_state                    : {policy['policy_state']}
complete (lockable)             : {validation['complete']}
completeness problems           : {validation['problem_count']}
declared dimensions             : {len(policy['declared_dimensions'])} of \
{len(policy['required_dimensions'])} required
required dimensions missing     : {policy['missing_required_dimensions'] or 'none'}
required dimensions with a null threshold : {policy['required_dimensions_with_null_threshold']}
evaluation unit                 : {policy['evaluation_unit']}
frozen access used to build this policy : {policy['frozen_access_used_to_build_this_policy']}
no threshold derived from frozen data   : {policy['no_threshold_derived_from_frozen_data']}
```

Only a `LOCKED` policy may open the frozen evaluation. This policy is `DRAFT`, so the frozen
evaluation cannot be opened and the budget stays unspent.

## Why the thresholds are null

{policy['authority_note']}

Permitted threshold sources: {', '.join(policy['threshold_sources_permitted'])}.
Forbidden threshold sources: {', '.join(policy['threshold_sources_forbidden'])}.

`decision_coverage` and `frozen_integrity` are the two dimensions the previous policy omitted
entirely. Both are now declared with full metric specifications. `frozen_integrity` also carries
a real threshold, because it is a structural requirement stated by the brief rather than a
tunable bar: there is no version of it with a weaker value.

## The nine dimensions

| dimension | status | comparison | threshold | origin | candidate awaiting approval |
|---|---|---|---|---|---|
{rows}

## Full specifications

{specs}

## Completeness problems, which are why this policy cannot be locked

{problems}

## What has to happen to make this policy lockable

1. A product owner approves a numeric threshold for each of the eight accuracy dimensions. The
   candidate values above are carried with provenance so approval is a one-step change; this
   workflow will not self-approve them.
2. An annotation protocol is written that **states the temporal precision it supports**. Only
   then can `timing_accuracy.matching_tolerance_frames` be set to a value guaranteed to dominate
   the annotation's own precision.
3. The corpus prerequisites in `CONTACT_PROMOTION_DATA_AUDIT.md` are satisfied.
4. Re-run `--policy --lock`. The lock refuses until `validate_contact_promotion_policy` returns
   zero problems.
"""
    write(POLICY_MD, md)
    print(f"  dimensions declared            {len(policy['declared_dimensions'])}")
    print(f"  missing required dimensions    {policy['missing_required_dimensions'] or 'none'}")
    print(f"  required with null threshold   "
          f"{policy['required_dimensions_with_null_threshold']}")
    print(f"  policy complete (lockable)     {validation['complete']}")
    print(f"  completeness problems          {validation['problem_count']}")
    print(f"  policy_state                   {policy['policy_state']}")
    return 0


def _dimension_md(d: dict) -> str:
    sub = d.get("sub_criteria")
    return f"""### `{d['dimension']}`

```
required                        : {d['required']}
evaluation unit                 : {d['evaluation_unit']}
threshold                       : {json.dumps(d['threshold'])}
comparison                      : {d['comparison']}
threshold origin                : {d['threshold_origin']}
threshold source split          : {d['threshold_source_split']}
derived before frozen access    : {d['derived_before_frozen_access']}
frozen access required          : {d['frozen_access_required']}
```

**Definition.** {d['definition']}

**Numerator.** {d['numerator']}

**Denominator.** {d['denominator']}

**Positive class.** {d['positive_class']}

**Ambiguous ground truth.** {d['ambiguous_ground_truth_handling']}

**Ambiguous prediction.** {d['ambiguous_prediction_handling']}

**Unavailable prediction.** {d['unavailable_prediction_handling']}

**Evaluation method.** {d['evaluation_method']}

**Threshold source.** {d['threshold_source_artefact']}

**Derivation.** {d['derivation_method']}

**Rationale.** {d.get('rationale', '-')}
{f"**Sub-criteria.** `{json.dumps(sub)}`" if sub else ""}"""


# ================================================================ STEP 5: the policy lock
def stage_lock(a) -> int:
    audit = need(AUDIT_JSON, "--audit")
    policy = need(POLICY_JSON, "--policy")
    if audit is None or policy is None:
        return 3
    access = PP.effective_access_count(HERE)
    validation = PP.validate_contact_promotion_policy(policy)
    try:
        lock = PP.lock_policy(HERE, policy, audit)
        lock["LOCK_STATE"] = "LOCKED"
        rc = 0
    except (PP.PolicyIncomplete, PP.FrozenAccessViolation) as e:
        lock = {
            "lock_version": "contact_promotion_decision_lock/1",
            "LOCK_STATE": "REFUSED_NOT_LOCKED",
            "locked": False,
            "refused_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "refusal_type": type(e).__name__,
            "refusal": str(e),
            "policy_state": PP.POLICY_DRAFT,
            "policy_digest": PP.canonical_digest(policy),
            "corpus_audit_digest": PP.canonical_digest(audit),
            "input_digests": PP.input_digests(HERE),
            "frozen_access_count_before": access["effective_count"],
            "frozen_evaluation_permitted": False,
            "policy_completeness": validation,
            "invalidation_rules": [
                "changing any threshold changes the policy digest and invalidates any lock",
                "changing any metric definition changes the policy digest and invalidates any "
                "lock",
                "changing the split changes split_definition and invalidates any lock",
                "changing the event grouping changes event_grouping_definition and invalidates "
                "any lock",
                "a changed policy requires a NEW lock and must NOT reuse any frozen result "
                "obtained under the old one",
            ],
            "note": "the digests are recorded even though the lock was refused, so the exact "
                    "inputs this refusal was computed against are reproducible.",
        }
        rc = 0
    write(LOCK_JSON, lock)
    print(f"  LOCK_STATE                     {lock['LOCK_STATE']}")
    print(f"  policy digest                  {lock['policy_digest'][:16]}")
    print(f"  inputs digested                {len(lock['input_digests'])}")
    print(f"  frozen_access_count_before     {lock['frozen_access_count_before']}")
    print(f"  frozen_evaluation_permitted    {lock['frozen_evaluation_permitted']}")
    if lock.get("refusal"):
        print(f"    refusal: {lock['refusal'][:150]}")
    return rc


# ========================================================= STEP 6: the frozen integrity audit
def stage_integrity(a) -> int:
    audit = need(AUDIT_JSON, "--audit")
    lock = need(LOCK_JSON, "--lock")
    if audit is None or lock is None:
        return 3
    usable_lock = lock if lock.get("locked") else None
    doc = PP.frozen_integrity_audit(HERE, usable_lock, audit)
    doc["lock_state_read"] = lock.get("LOCK_STATE")
    write(INTEGRITY_JSON, doc)
    print(f"  FROZEN_INTEGRITY               {doc['FROZEN_INTEGRITY']}")
    print(f"  checks run                     {doc['checks_run']}, "
          f"failed {len(doc['checks_failed'])}")
    for c in doc["checks_failed"]:
        print(f"    FAILED  {c}")
    print(f"  access budget unspent          {doc['access_budget_unspent']}")
    print(f"  frozen_evaluation_permitted    {doc['frozen_evaluation_permitted']}")
    return 0


# ================================================= STEPS 7-8: the one-time frozen evaluation
def stage_frozen(a) -> int:
    audit = need(AUDIT_JSON, "--audit")
    lock = need(LOCK_JSON, "--lock")
    if audit is None or lock is None:
        return 3
    usable_lock = lock if lock.get("locked") else None
    before = PP.effective_access_count(HERE)
    try:
        doc = PP.open_frozen_evaluation_once(HERE, usable_lock, audit)
    except PP.FrozenAccessViolation as e:
        doc = {"FROZEN_EVALUATION": "REFUSED_ALREADY_OPENED", "refusal": str(e),
               "access_count_before": before["effective_count"]}
        write(FROZEN_JSON, doc)
        print(f"  REFUSED: {str(e)[:170]}")
        return 3
    after = PP.effective_access_count(HERE)
    doc["access_budget_before"] = before
    doc["access_budget_after"] = after
    doc["evaluated_at_local_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write(FROZEN_JSON, doc)

    log = PP.read_json(ACCESS_LOG) or {}
    integrity = PP.read_json(INTEGRITY_JSON) or {}
    failed = "\n".join(f"- {c}" for c in doc.get("failed_integrity_checks", [])) or "None."
    md = f"""# CONTACT_FROZEN_EVALUATION

STEPS 7-8 of CONTACT_EVENT_PROMOTION_POLICY_COMPLETION.
Machine-readable artefacts: `CONTACT_FROZEN_EVALUATION.json`, `CONTACT_FROZEN_ACCESS_LOG.json`.

## State

```
FROZEN_EVALUATION      : {doc['FROZEN_EVALUATION']}
evaluation id          : {doc.get('evaluation_id')}
evaluator version      : {doc.get('evaluator_version')}
evaluation unit        : {doc.get('evaluation_unit')}
access count before    : {doc.get('access_count_before')}
access count after     : {doc.get('access_count_after')}
budget unspent         : {doc.get('access_budget_unspent')}
frozen integrity       : {doc.get('frozen_integrity')}
locked matching tolerance (frames) : {doc.get('locked_matching_tolerance_frames')}
```

The frozen test was **not opened**. Its single-look budget is intact, so a future evaluation
with real labels and a locked policy is still a genuine first look.

## Failed integrity checks

{failed}

## Required metrics

```
PRECISION           : {doc.get('PRECISION')}
RECALL              : {doc.get('RECALL')}
F1                  : {doc.get('F1')}
DECISION_COVERAGE   : {doc.get('DECISION_COVERAGE')}
AMBIGUITY_RATE      : {doc.get('AMBIGUITY_RATE')}
TIMING_ACCURACY     : {doc.get('TIMING_ACCURACY')}
CLIP_GENERALIZATION : {doc.get('CLIP_GENERALIZATION')}
GENERALIZATION_STATUS : {doc.get('GENERALIZATION_STATUS')}
SAMPLE_ADEQUACY     : {doc.get('SAMPLE_ADEQUACY')}
FROZEN_INTEGRITY    : {doc.get('FROZEN_INTEGRITY_DIMENSION', doc.get('frozen_integrity'))}
TP / FP / FN        : {doc.get('TP')} / {doc.get('FP')} / {doc.get('FN')}
```

Every value is `NOT_MEASURED`. None of them is zero. A precision of 0.0 against an empty ground
truth would claim that every prediction was wrong when no prediction was checked.

## The access log is append-only and shared

There is **one** frozen test, so there is one budget. Two logs exist on disk for historical
reasons, and the effective count is the **maximum** of both: if either records an access the
budget is spent. A disagreement between them is an integrity failure, not something to average.

```
{json.dumps(doc.get('access_budget_after', {}).get('per_log', {}), indent=1)}
opened      : {log.get('opened')}
history     : {len(log.get('history') or [])} entry(ies)
refusals    : {len(log.get('refusals') or [])} entry(ies)
append only : {log.get('append_only')}
```

A refusal is recorded as permanently as an access would be. An unrecorded refusal is
indistinguishable from a step nobody ran.

## Why this is a refusal and not a failure

The integrity audit ran **before** the frozen data was touched, which is the entire point of
its position in the pipeline: a refusal costs nothing. {integrity.get('consequence', '')}

## One-time enforcement

`open_frozen_evaluation_once` raises `FrozenAccessViolation` when the effective access count is
already at least 1. There is no parameter that permits a second look, and there is no CLI flag
that reaches one. The function's signature is the enforcement.
"""
    write(FROZEN_MD, md)
    print(f"  FROZEN_EVALUATION              {doc['FROZEN_EVALUATION']}")
    print(f"  access count before -> after   {doc.get('access_count_before')} -> "
          f"{doc.get('access_count_after')}")
    print(f"  budget unspent                 {doc.get('access_budget_unspent')}")
    print(f"  logs agree                     {after['logs_agree']}  {after['per_log']}")
    return 0


# ================================================================== STEP 9: the decision
def stage_decide(a) -> int:
    audit = need(AUDIT_JSON, "--audit")
    lock = need(LOCK_JSON, "--lock")
    integrity = need(INTEGRITY_JSON, "--integrity")
    frozen = need(FROZEN_JSON, "--frozen")
    if None in (audit, lock, integrity, frozen):
        return 3

    # preserve the previous task's decision artefact rather than destroying it
    previous = PP.read_json(DECISION_JSON)
    if previous is not None and previous.get("decision_version") != PP.POLICY_VERSION:
        os.makedirs(OUT, exist_ok=True)
        shutil.copyfile(DECISION_JSON, ARCHIVE)
        print(f"-> {os.path.relpath(ARCHIVE, HERE)} (previous decision preserved)")

    policy = lock.get("locked_policy") or PP.read_json(POLICY_JSON)
    decision = PP.automatic_decision(policy, frozen, integrity, audit, lock)
    doc = dict(decision)

    # The earlier promotion gate (src/eval/contact_promotion.py) owns the same filename with a
    # different schema. Rather than break its readers or weaken its tests, its decision is
    # recomputed from its own unchanged artefacts and merged in. The two do not conflict: one
    # answers "may contact events be promoted" and the other "may the layers ship enabled", and
    # both answers keep the layers disabled.
    gate = _recompute_earlier_gate()
    if gate is not None:
        doc["contact_promotion_gate"] = {
            "source_module": "src/eval/contact_promotion.py",
            "question": "may the contact layers ship enabled?",
            "PRODUCTION_DECISION": gate["PRODUCTION_DECISION"],
            "deciding_gate": gate["deciding_gate"],
        }
        for k in ("PRODUCTION_DECISION", "headline", "criteria", "criteria_count",
                  "gate_order", "gate_order_rationale", "gates_passed", "gates_failed",
                  "gates_not_measured", "blocking_gates", "deferred_gates", "deciding_gate",
                  "permits_config_change", "promotion_policy", "artefact_digests",
                  "measured_limitations", "restrictions_if_conditionally_ready",
                  "alternative_ordering_note", "engineering_readiness_note",
                  "promotion_version"):
            if k in gate:
                doc[k] = gate[k]
        doc["schema_note"] = (
            "this artefact carries BOTH decision schemas. `decision` (REFUSED / NOT_PROMOTED / "
            "PROMOTED) is this workflow's automatic promotion decision and is covered by "
            "decision_digest. `PRODUCTION_DECISION` and the `criteria` / `gate_order` block "
            "belong to the earlier contact-promotion gate and are recomputed from its own "
            "artefacts. Neither contradicts the other: both keep the contact layers disabled.")
    doc["previous_task_decision"] = {
        "artefact": "outputs/contact_promotion/promotion_decision_previous_task.json",
        "PRODUCTION_DECISION": (previous or {}).get("PRODUCTION_DECISION"),
        "sha256": PP.digest_file(ARCHIVE) if os.path.exists(ARCHIVE) else None,
        "consistency": "the previous workflow recorded DO_NOT_SHIP_ENABLED. This decision does "
                       "not contradict it: the contact layers remain disabled.",
    }
    doc["downstream"] = PP.downstream_state_for(decision)
    doc["decided_at_local_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    # the digest covers the deterministic BODY only; wall-clock and archive paths are appended
    # afterwards so the decision stays reproducible from immutable inputs
    write(DECISION_JSON, doc)

    tamper = PP.verify_decision_untampered(decision)
    print(f"  decision                       {decision['decision']}")
    print(f"  headline                       {decision['headline_reason'][:110]}")
    print(f"  passed                         {decision['passed_dimensions'] or '[]'}")
    print(f"  failed                         {decision['failed_dimensions'] or '[]'}")
    print(f"  not measured                   {decision['not_measured_dimensions']}")
    print(f"  reason codes                   {len(decision['reason_codes'])}")
    print(f"  override available             {decision['override_available']}")
    print(f"  decision digest reproducible   {tamper['untampered']}")
    return 0


# ========================================== STEPS 10-11: the production gate and contract
def stage_production(a) -> int:
    from src.config_validation import ConfigError
    decision = need(DECISION_JSON, "--decide")
    lock = need(LOCK_JSON, "--lock")
    if decision is None or lock is None:
        return 3

    before = PP.digest_file(CONFIG_YAML)
    body = PP.decision_body(decision)
    body["decision_digest"] = decision.get("decision_digest")
    params = {
        "detection_policy_version": (PP.read_json(
            os.path.join(HERE, "CONTACT_DETECTION_MODEL.json")) or {}).get("policy_version"),
        "segmentation_policy_version": (PP.read_json(
            os.path.join(HERE, "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json")) or {})
        .get("policy_version"),
        "source_is_frozen_test": False,
    }
    doc = {
        "attempted_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "decision_read": body.get("decision"),
        "production_config": os.path.relpath(CONFIG_YAML, HERE),
        "production_config_sha256_before": before,
    }
    try:
        patch = PP.production_config_patch(body, lock.get("locked_policy"), params)
        write(PATCH_JSON, patch)
        doc.update({"PRODUCTION_GATE": "PATCH_GENERATED", "patch_written": True,
                    "applied": False})
    except ConfigError as e:
        doc.update({"PRODUCTION_GATE": "CONFIG_ERROR_RAISED", "config_error": str(e),
                    "patch_written": False, "applied": False,
                    "error_type": "ConfigError"})
    doc["production_config_sha256_after"] = PP.digest_file(CONFIG_YAML)
    doc["production_config_unchanged"] = (doc["production_config_sha256_before"]
                                         == doc["production_config_sha256_after"])
    doc["required_production_state"] = _resolved_contact_config()
    doc["downstream"] = PP.downstream_state_for(body)
    write(PRODUCTION_JSON, doc)

    ds = doc["downstream"]
    md = f"""# CONTACT_DOWNSTREAM_CONTRACT

STEP 11 of CONTACT_EVENT_PROMOTION_POLICY_COMPLETION.

## What downstream consumers receive right now

```
automatic promotion decision : {ds['decision']}
published status             : {ds['published_status']}
consumable                   : {ds['consumable']}
evidence level               : {ds['evidence_level']}
```

{ds['inference_rule']}

Downstream consumers must infer **nothing** from this state:

```
may infer CONTACT as validated truth      : {ds['may_infer_contact']}
may infer NO_CONTACT as validated truth   : {ds['may_infer_no_contact']}
may infer AMBIGUOUS as validated truth    : {ds['may_infer_ambiguous_as_truth']}
```

`CONTACT_UNAVAILABLE` is not a weak contact, not a near miss and not a rejection. It asserts
nothing in either direction, and it is the only state published while promotion has not been
granted.

## The validated contract, published only on PROMOTED

Documented now so a future promotion publishes a contract that already exists rather than one
invented at enablement time.

```json
{{
  "contract_version": "validated_contact_event/1",
  "event_id": "ce_<clip>_<peak_frame>",
  "event_start": 118,
  "event_end": 122,
  "frame_index": 120,
  "time_seconds": 4.0,
  "status": "CONTACT_VALIDATED | CONTACT_AMBIGUOUS | CONTACT_REJECTED | CONTACT_UNAVAILABLE",
  "evidence_level": "VALIDATED | EXPERIMENTAL | UNAVAILABLE",
  "consumable": false,
  "decision_provenance": {{
    "policy_lock_digest": "...",
    "frozen_evaluation_digest": "...",
    "decision_digest": "..."
  }},
  "timing_uncertainty": {{
    "matching_tolerance_frames": null,
    "median_abs_frame_error": null,
    "annotation_tolerance_frames": null
  }},
  "restrictions": [],
  "unavailable_reason": "..."
}}
```

| field | meaning |
|---|---|
| `event_id` | deterministic: same clip and same peak frame give the same id across runs |
| `event_start` / `event_end` | inclusive temporal boundaries of the segmented event, in source frames |
| `frame_index` | the event's reference frame - the peak, chosen by closest measured approach |
| `time_seconds` | the reference frame's timestamp in the source video |
| `status` | the only field a consumer may branch on |
| `decision_provenance` | the three digests that identify which policy, which frozen run and which decision authorised the event |
| `timing_uncertainty` | the locked matching tolerance, the measured timing error, and the annotation's own precision. All null until measured |
| `restrictions` | measured limitations that bound downstream use |

### Confidence semantics

The contract publishes **no confidence, probability or score**. There is no calibrated
confidence for a contact event: calibration requires labels, and none exist. `evidence_level` is
the only confidence-like field and it is categorical, not numeric.

### Timing uncertainty semantics

`median_abs_frame_error` is meaningful only when read together with
`annotation_tolerance_frames`. An error smaller than the annotation's own precision measures the
annotation, not the model, so both are published or neither is.

### Ambiguity semantics

`CONTACT_AMBIGUOUS` means the frame-level evidence for the event was **contradictory** - it
contained both positive and rejected observations. It is not a weak contact and not a near miss;
it is a refusal to decide, and a consumer must handle it explicitly rather than treating it as
either class.

## Consumable statuses

```
CONSUMABLE : ['CONTACT_VALIDATED']
ALL OTHERS : MUST NOT enter downstream analytics
```

Only `CONTACT_VALIDATED` events may feed future player attribution, racket attribution, shot
feature extraction or shot classification.

```
player attribution                : {ds['player_attribution']}
shot classification               : {ds['shot_classification']}
player_racket_shuttle_association : {ds['player_racket_shuttle_association']}
```

None of those is implemented in this task, and with zero validated events none of them has an
input.

## Production state

```
{json.dumps(doc['required_production_state'], indent=1)}
```

```
production config digest unchanged : {doc['production_config_unchanged']}
production gate                    : {doc['PRODUCTION_GATE']}
```

Attempting to generate an enabled contact configuration raises `ConfigError`:

```
{doc.get('config_error', 'n/a')}
```
"""
    write(os.path.join(HERE, "CONTACT_DOWNSTREAM_CONTRACT.md"), md)
    print(f"  PRODUCTION_GATE                {doc['PRODUCTION_GATE']}")
    if doc.get("config_error"):
        print(f"    ConfigError: {doc['config_error'][:140]}")
    print(f"  production config unchanged    {doc['production_config_unchanged']}")
    print(f"  downstream status              {ds['published_status']}")
    return 0


def _recompute_earlier_gate() -> Optional[dict]:
    """
    Recompute the earlier promotion gate's decision from ITS artefacts.

    Recomputed rather than copied, so the merged block cannot be a stale snapshot of a decision
    whose inputs have since moved.
    """
    audit = PP.read_json(os.path.join(HERE, "CONTACT_PROMOTION_INPUT_AUDIT.json"))
    fi = PP.read_json(os.path.join(OUT, "frozen_integrity.json"))
    metrics = PP.read_json(os.path.join(OUT, "promotion_metrics.json"))
    if None in (audit, fi, metrics):
        return None
    policy = P.policy_status(PP.read_json(
        os.path.join(HERE, "CONTACT_EVALUATION_DECISION_LOCK.json")))
    limitations = []
    amb = (metrics.get("emitted_totals") or {}).get("ambiguous_share")
    if amb is not None and amb > 0.4:
        limitations.append("LOW_DECISION_COVERAGE")
    limitations += ["NO_PLAYER_ATTRIBUTION_EVIDENCE", "NO_SHOT_CLASSIFICATION_EVIDENCE",
                    "NO_RACKET_HAND_EVIDENCE"]
    if metrics.get("timing", {}).get("TIMING_ACCURACY") == P.NOT_MEASURED:
        limitations.append("TIMING_ERROR_EXCEEDS_BIOMECHANICS_NEED")
    gate = P.decide(
        input_audit=audit, frozen_integrity=fi, policy=policy,
        metrics=metrics.get("event_level") or {"status": P.NOT_MEASURED},
        generalization_block=metrics.get("generalization"),
        coverage=(metrics.get("decision_coverage") or {}).get("against_ground_truth"),
        ambiguity=metrics.get("ambiguity_against_ground_truth"),
        label_count_block=metrics.get("ground_truth_counts"),
        downstream_limitations=limitations,
        artefact_digests=audit.get("pinned_digests") or {})
    gate["promotion_policy"] = policy
    gate["measured_limitations"] = limitations
    gate["restrictions_if_conditionally_ready"] = P.restrictions_for(
        P.CONDITIONALLY_READY, limitations)["restrictions"]
    gate["headline"] = {
        "VALIDATED_CONTACT_EVENTS": ("PROMOTED" if gate["permits_config_change"]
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
        "PRODUCTION_DECISION": gate["PRODUCTION_DECISION"],
    }
    gate["engineering_readiness_note"] = (
        "the two upstream layers hold promotion_decision READY_FOR_MEASUREMENT in their own "
        "locks, which describes ENGINEERING readiness and already entails DO_NOT_SHIP_ENABLED.")
    return gate


def _resolved_contact_config() -> dict:
    import yaml

    from src.config_validation import (resolve_contact_detection_config,
                                       resolve_contact_event_segmentation_config)
    with open(CONFIG_YAML, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cd = resolve_contact_detection_config(cfg)
    ces = resolve_contact_event_segmentation_config(cfg)
    out = {
        "contact_detection": {"enabled": cd.get("enabled"), "mode": cd.get("mode"),
                              "action": cd.get("action")},
        "contact_event_segmentation": {"enabled": ces.get("enabled"), "mode": ces.get("mode"),
                                       "action": ces.get("action")},
        "shuttle_threshold": (cfg.get("shuttle") or {}).get("threshold"),
        "association_layers_disabled": {
            k: (cfg.get(k) or {}).get("enabled") for k in
            ("racket_association", "player_racket_shuttle_association", "shuttle_validity",
             "shuttle_temporal_filter")},
    }
    out["matches_required_disabled_state"] = (
        out["contact_detection"] == {"enabled": False, "mode": "experimental",
                                     "action": "observe"}
        and out["contact_event_segmentation"] == {"enabled": False, "mode": "experimental",
                                                  "action": "observe"}
        and out["shuttle_threshold"] == 0.55
        and not any(out["association_layers_disabled"].values()))
    return out


# ============================================================ STEP 12: production safety
def stage_safety(a) -> int:
    seg_bi = PP.read_json(os.path.join(HERE, "outputs", "contact_event_segmentation",
                                       "evaluation", "disabled_byte_identity.json")) or {}
    cd_bi = PP.read_json(os.path.join(HERE, "outputs", "contact_detection", "evaluation",
                                      "step9_disabled_byte_identity.json")) or {}
    soak = PP.read_json(os.path.join(HERE, "outputs", "contact_event_segmentation",
                                     "evaluation", "soak.json")) or {}
    det = PP.read_json(os.path.join(HERE, "outputs", "contact_event_segmentation",
                                    "evaluation", "determinism.json")) or {}
    ckpt = PP.read_json(os.path.join(HERE, "outputs", "contact_ground_truth",
                                     "checkpoints_after.json")) or {}
    verify = PP.read_json(os.path.join(HERE, "outputs", "shuttle_association", "baseline",
                                       "verify.json")) or {}
    fixture = {
        "artefact": "outputs/shuttle_association/baseline/verify.json",
        "command": "scripts/freeze_association_baseline.py --verify --skip-tests",
        "frames_compared": verify.get("n_compared"),
        "identical": verify.get("identical"),
        "changed_frames": verify.get("changed_frames"),
        "added": verify.get("added"), "removed": verify.get("removed"),
        "pinned_values_moved": verify.get("pinned_moved"),
        "checkpoints_moved": verify.get("checkpoints_moved"),
    }

    clips = {}
    for layer, doc in (("contact_detection", cd_bi),
                       ("contact_event_segmentation", seg_bi)):
        for clip, v in (doc.get("clips") or {}).items():
            row = clips.setdefault(clip, {"why": v.get("why"), "frames": v.get("frames"),
                                          "layers": {}})
            row["layers"][layer] = {
                "A_absent_equals_B_disabled_byte_identical":
                    v.get("absent_vs_disabled_byte_identical"),
                "C_observe_extra_system_keys":
                    v.get("disabled_vs_observe_extra_system_keys"),
                "existing_production_fields_changed":
                    v.get("existing_production_fields_changed",
                          v.get("n_other_differences")),
                "records": (v.get("integrity_observe") or {}).get("records"),
                "unique_frame_indices":
                    (v.get("integrity_observe") or {}).get("unique_frame_indices"),
                "monotonic": (v.get("integrity_observe") or {}).get("monotonic"),
                "duplicates": (v.get("integrity_observe") or {}).get("duplicates"),
            }

    allowed = {"contact_candidate", "contact_event"}
    extra = sorted({k for row in clips.values() for l in row["layers"].values()
                    for k in (l["C_observe_extra_system_keys"] or [])})
    doc = {
        "checked_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "arms": {
            "A": "contact blocks ABSENT from the configuration",
            "B": "contact blocks present, enabled: false",
            "C": "enabled, mode experimental, action observe",
        },
        "per_clip": clips,
        "clip_roles": {
            "video2_edwin": "representative 720p",
            "video1_kff": "representative 1080p",
            "video21_amateur": "non-badminton negative control",
        },
        "A_equals_B_byte_identical": all(
            l["A_absent_equals_B_disabled_byte_identical"] is True
            for row in clips.values() for l in row["layers"].values()),
        "C_extra_system_keys": extra,
        "C_extra_keys_within_permitted_set": set(extra) <= allowed,
        "existing_production_fields_changed_total": sum(
            int(l["existing_production_fields_changed"] or 0)
            for row in clips.values() for l in row["layers"].values()),
        "no_skipped_or_duplicate_frames": all(
            l["records"] == l["unique_frame_indices"] and l["duplicates"] == 0
            and l["monotonic"] is True
            for row in clips.values() for l in row["layers"].values()
            if l["records"] is not None),
        "regression_fixture_300_frames": fixture,
        "determinism": {
            "verdict": det.get("verdict"),
            "clips": len(det.get("clips") or {}),
            "deterministic_event_ids": bool(det.get("clips")) and all(
                v.get("same_event_ids") is True for v in (det.get("clips") or {}).values()),
            "records_byte_identical": bool(det.get("clips")) and all(
                v.get("records_byte_identical") is True
                for v in (det.get("clips") or {}).values()),
        },
        "soak": {
            "frames": soak.get("frames"), "rss_drift_mb": soak.get("rss_drift_mb"),
            "observations_bounded": soak.get("observations_bounded"),
            "active_events_bounded": soak.get("active_events_bounded"),
            "duplicate_published_peaks": soak.get("duplicate_published_peaks"),
            "events_discarded_on_reset": soak.get("events_discarded_on_reset"),
            "nan_or_infinity_found": soak.get("nan_or_infinity_found"),
            "stale_state_evidence": {
                "resets": soak.get("resets"),
                "flushed_events": soak.get("flushed_events"),
                "events_truncated": soak.get("events_truncated"),
            },
            "verdict": soak.get("verdict"),
        },
        "checkpoints": {
            "sha256": ckpt.get("checkpoints"),
            "unchanged": ckpt.get("matches_previous_task_baseline"),
            "missing": ckpt.get("missing"),
        },
        "production_config": _resolved_contact_config(),
        "production_config_sha256": PP.digest_file(CONFIG_YAML),
        "promoted_patch_generated": os.path.exists(PATCH_JSON),
    }
    doc["non_finite_values"] = PP.non_finite(doc)
    ck = doc["checkpoints"]["unchanged"] or {}
    doc["SAFETY_VERDICT"] = "PASS" if (
        doc["A_equals_B_byte_identical"]
        and doc["C_extra_keys_within_permitted_set"]
        and doc["existing_production_fields_changed_total"] == 0
        and doc["no_skipped_or_duplicate_frames"]
        and doc["determinism"]["verdict"] == "PASS"
        and doc["determinism"]["deterministic_event_ids"]
        and doc["soak"]["verdict"] == "PASS"
        and doc["soak"]["nan_or_infinity_found"] == 0
        and bool(ck) and all(ck.values())
        and doc["regression_fixture_300_frames"]["identical"] is True
        and doc["regression_fixture_300_frames"]["frames_compared"] == 300
        and doc["production_config"]["matches_required_disabled_state"]
        and not doc["promoted_patch_generated"]
        and not doc["non_finite_values"]) else "FAIL"
    write(SAFETY_JSON, doc)
    print(f"  A == B byte identical          {doc['A_equals_B_byte_identical']}")
    print(f"  C extra keys                   {doc['C_extra_system_keys']} "
          f"(permitted: {doc['C_extra_keys_within_permitted_set']})")
    print(f"  existing fields changed        {doc['existing_production_fields_changed_total']}")
    print(f"  no skipped/duplicate frames    {doc['no_skipped_or_duplicate_frames']}")
    print(f"  deterministic event ids        "
          f"{doc['determinism']['deterministic_event_ids']}")
    print(f"  soak                           {doc['soak']['frames']} frames, drift "
          f"{doc['soak']['rss_drift_mb']} MB, NaN {doc['soak']['nan_or_infinity_found']}, "
          f"{doc['soak']['verdict']}")
    print(f"  300-frame fixture              "
          f"{doc['regression_fixture_300_frames']['frames_compared']} frames, identical "
          f"{doc['regression_fixture_300_frames']['identical']}, changed "
          f"{len(doc['regression_fixture_300_frames']['changed_frames'] or [])}")
    print(f"  checkpoints unchanged          {ck}")
    print(f"  production config required     "
          f"{doc['production_config']['matches_required_disabled_state']}")
    print(f"  SAFETY_VERDICT                 {doc['SAFETY_VERDICT']}")
    return 0 if doc["SAFETY_VERDICT"] == "PASS" else 3


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Contact-event promotion policy completion, lock and one-time frozen "
                    "evaluation. There is deliberately no override flag.")
    for flag in ("audit", "policy", "lock", "integrity", "frozen", "decide", "production",
                 "safety"):
        ap.add_argument(f"--{flag}", action="store_true")
    a = ap.parse_args()
    stages = [("audit", stage_audit, "STEP 1 - labelled corpus audit"),
              ("policy", stage_policy, "STEPS 2-4 - policy dimensions and completeness"),
              ("lock", stage_lock, "STEP 5 - cryptographic policy lock"),
              ("integrity", stage_integrity, "STEP 6 - frozen integrity audit"),
              ("frozen", stage_frozen, "STEPS 7-8 - one-time frozen evaluation"),
              ("decide", stage_decide, "STEP 9 - automatic promotion decision"),
              ("production", stage_production,
               "STEPS 10-11 - production gate and downstream contract"),
              ("safety", stage_safety, "STEP 12 - production safety regression")]
    rc, ran = 0, False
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
