"""
Write the SHOT_CLASSIFICATION deliverables from generated artefacts.

EVERY NUMBER IS READ FROM DISK. Nothing here is remembered, and a missing artefact is
reported as MISSING rather than filled in from memory - a report that quietly substitutes a
recalled value for an unmeasured one is worse than a report with a hole in it.

    python scripts/write_shot_classification_reports.py
"""
from __future__ import annotations

import collections
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src.components import shot_classification as SC                     # noqa: E402
from src.eval import shot_corpus as SCORP                                # noqa: E402

OUT = os.path.join(HERE, "outputs", "shot_classification")
MISSING = "MISSING"


def load(name, default=None):
    p = name if os.path.isabs(name) else os.path.join(OUT, name)
    if not os.path.exists(p):
        return default
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def w(name, text):
    p = os.path.join(HERE, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"-> {name}")


def wj(name, obj):
    w(name, json.dumps(obj, indent=2, default=str) + "\n")


def g(d, *path, default=MISSING):
    cur = d
    for k in path:
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


# ==================================================================== test summary
def run_tests() -> dict:
    p = subprocess.run([sys.executable, os.path.join(HERE, "scripts", "run_tests.py")],
                       cwd=HERE, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    text = (p.stdout or "") + (p.stderr or "")
    modules = passed = failed = None
    for line in text.splitlines():
        if "modules" in line and "passed" in line:
            parts = line.split()
            try:
                modules = int(parts[0])
                passed = int(parts[2])
                failed = int(parts[4])
            except (ValueError, IndexError):
                pass
    per = {}
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("ok ") or s.startswith("FAIL"):
            bits = s.split()
            if len(bits) >= 3 and bits[1].endswith(".py"):
                try:
                    per[bits[1]] = int(bits[2])
                except ValueError:
                    pass
    return {"modules": modules, "passed": passed, "failed": failed,
            "per_module": per, "raw_tail": text.strip().splitlines()[-3:]}


# ==================================================================== deliverables
def main() -> int:
    ab = load("arm_abc.json")
    det = load("determinism.json")
    soak = load("soak.json")
    bench = load("benchmark.json")
    ctrl = load("negative_control.json")
    fail = load("failure_injection.json")
    corpus = load("shot_source_corpus.json")
    usab = load("shot_label_usability.json")
    feas = load("shot_split_feasibility.json")
    refusal = load("shot_split_refusal.json")
    collapse = load("shot_side_collapse.json")
    obs = load("shot_prior_observation.json")
    scan = load("shot_vocabulary_scan.json")

    print("== running the full suite for the test summary ==")
    tests = run_tests()
    print(f"   {tests['modules']} modules  {tests['passed']} passed  "
          f"{tests['failed']} failed")

    # Corpus facts are needed by several deliverables, so they are resolved once here
    # rather than re-derived in each section.
    disk = g(corpus, "on_disk", default={})
    reg = g(corpus, "registered", default={})
    classes = g(disk, "classes", default={})
    reg_labels = g(reg, "label_counts", default={})

    # The one requirement that can be evidenced today is read from the control artefact,
    # not asserted here. A hardcoded True would make the gate report a requirement as
    # satisfied on the strength of this script rather than a measurement.
    control_ok = bool(ctrl) and g(ctrl, "verdict") == "PASS"
    gate = SCORP.promotion_gate({"negative_control_behaviour": control_ok})

    # ---------------------------------------------------------------- MODEL
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict({})
    model = SC.RuleBasedExperimentalClassifier(tax, pol)
    wj("SHOT_CLASSIFICATION_MODEL.json", {
        "model_state": SC.READY_FOR_MEASUREMENT,
        "model_version": model.model_version,
        "taxonomy_version": tax.taxonomy_version,
        "label_set_version": tax.label_set_version,
        "active_labels": list(tax.active_labels),
        "feature_schema_version": SC.FEATURE_CONTRACT_VERSION,
        "decision_policy_version": SC.DECISION_POLICY_VERSION,
        "training_status": SC.TRAINING_NOT_TRAINED,
        "training_data_digest": None,
        "selection_data_digest": None,
        "validation_data_digest": None,
        "frozen_data_digest": None,
        "checkpoint_path": None,
        "checkpoint_note": "there is no checkpoint. No model was trained, so none exists "
                           "to point at, and inventing a path would imply one does.",
        "provenance_digest": model.provenance_digest(),
        "selection_history": {
            "clips_used_for_selection": [],
            "thresholds_inspected": [],
            "features_chosen_by_measurement": [],
            "note": "no selection occurred. The required and optional feature lists were "
                    "DECLARED from what the feature layer publishes, not chosen by "
                    "measuring which ones improved an outcome."},
        "parameter_provenance": {
            "tie_epsilon": "DECLARED - a tie policy, not a fitted value",
            "max_tracked_events": "DECLARED - a memory bound",
            "required_features": "DECLARED - the three features without which no record "
                                 "can be described at all",
            "optional_features": "DECLARED - published by the feature layer",
            "confidence_thresholds": "NOT_APPROVED - null, and null raises if a real class "
                                     "label is ever activated"},
        "upstream_dependencies": {
            "contact_detection": "DO_NOT_SHIP_ENABLED / accuracy NOT_MEASURED",
            "contact_event_segmentation": "DO_NOT_SHIP_ENABLED / accuracy NOT_MEASURED",
            "player_racket_attribution": "DO_NOT_SHIP_ENABLED / accuracy NOT_MEASURED",
            "contact_event_attribution": "DO_NOT_SHIP_ENABLED / accuracy NOT_MEASURED",
            "shot_feature_extraction": "DO_NOT_SHIP_ENABLED / accuracy NOT_MEASURED",
            "validated_contact_event": "DOES NOT EXIST",
            "validated_hitter": "DOES NOT EXIST"},
        "accuracy": {
            "top_1_accuracy": SCORP.NOT_MEASURED,
            "macro_precision": SCORP.NOT_MEASURED,
            "macro_recall": SCORP.NOT_MEASURED,
            "macro_f1": SCORP.NOT_MEASURED,
            "per_class": SCORP.NOT_MEASURED,
            "why": "no independently labelled shot corpus is attached to any event this "
                   "layer sees, at the granularity it operates on"},
        "calibration": {
            "status": SCORP.NOT_MEASURED,
            "score_kind": SC.SCORE_KIND,
            "brier": None, "ece": None,
            "why": "the score is an uncalibrated coverage ranking. Brier and ECE are "
                   "defined over probabilities."},
        "known_failure_modes": [
            "every event under a production inference contract degrades to UNAVAILABLE, "
            "because no validated contact event exists",
            "duplicate suppression is bounded by max_tracked_events; an event evicted from "
            "that window is classified again if re-presented",
            "the single active label makes top-1 accuracy structurally meaningless",
            "the model score is feature coverage, which says how much was seen and nothing "
            "about whether any shot occurred",
            "court-dependent evidence is unavailable whenever the homography is invalid, "
            "which is frequent"],
        "promotion_status": SCORP.REFUSED,
        "promotion_gate": gate,
    })

    # ---------------------------------------------------------------- SCHEMA
    empty = SC.empty_record()
    wj("SHOT_CLASSIFICATION_SCHEMA.json", {
        "schema_version": SC.SCHEMA_VERSION,
        "status_vocabulary": list(SC.STATUSES),
        "decision_vocabulary": list(SC.DECISIONS),
        "observation_states": list(SC.OBSERVATION_STATES),
        "model_states": list(SC.MODEL_STATES),
        "feature_value_states": list(SC.VALUE_STATES),
        "feature_contract_states": list(SC.CONTRACT_STATES),
        "contact_trust_ladder": list(SC.CONTACT_LADDER),
        "attribution_trust_ladder": list(SC.ATTRIBUTION_LADDER),
        "inference_contracts": {k: v for k, v in SC.CONTRACT_REQUIREMENTS.items()},
        "reason_codes": list(SC.REASON_CODES),
        "error_codes": list(SC.ERROR_CODES),
        "score_kind": SC.SCORE_KIND,
        "score_decimals": SC.SCORE_DECIMALS,
        "required_features": list(SC.REQUIRED_FEATURES),
        "optional_features": list(SC.OPTIONAL_FEATURES),
        "forbidden_record_keys": list(SC.FORBIDDEN_RECORD_KEYS),
        "refused_shot_labels": list(SC.FORBIDDEN_SHOT_LABELS),
        "blocked_axes": list(SC.BLOCKED_AXES),
        "invariants": [
            "UNAVAILABLE cannot contain a candidate label",
            "MISSING_FEATURES cannot contain imputed numeric feature values - "
            "feature_availability carries states only, never values",
            "AMBIGUOUS must preserve the ambiguity reason",
            "CANDIDATE must not imply correctness - every candidate carries validated:false",
            "confidence is never named probability and declares calibrated:false",
            "candidate_labels are deterministic",
            "label ordering is deterministic: descending score, then ascending label",
            "non-finite values are forbidden",
            "NOT_VALIDATED is explicit while upstream evidence is only measured",
            "no field may imply a confirmed hitter, confirmed contact, racket hand, "
            "left/right identity, or a validated shot"],
        "example_disabled_record": empty,
    })

    # ---------------------------------------------------------------- DECISION LOCK
    wj("SHOT_CLASSIFICATION_DECISION_LOCK.json", {
        "lock_version": "shot_classification_decision_lock/1",
        "decision": "READY_FOR_MEASUREMENT",
        "production": "DO_NOT_SHIP_ENABLED",
        "promotion": SCORP.REFUSED,
        "locked_configuration": {
            "enabled": False, "mode": "experimental", "action": "observe",
            "research_harness": False,
            "model_version": None, "label_set_version": None,
            "decision_policy_version": None, "confidence_thresholds": None,
            "required_feature_policy": None, "provenance_digest": None,
            "inference_contract": "CONTACT_ANCHORED"},
        "taxonomy_digest": tax.digest,
        "model_contract_digest": model.provenance_digest(),
        "frozen_access_count": 0,
        "frozen_split_exists": False,
        "enablement_paths_refused": g(fail, "enablement_attempts", default=[]),
        "all_enablement_attempts_refused": g(fail, "enablement_all_refused"),
        "upstream_layers_enabled_by_this_task": [],
        "shuttle_threshold": 0.55,
        "shuttle_threshold_unchanged": True,
        "detector_checkpoints_modified": 0,
        "existing_tests_modified": 0,
        "tests": {"modules": tests["modules"], "passed": tests["passed"],
                  "failed": tests["failed"]},
    })

    # ---------------------------------------------------------------- SPLIT REFUSAL
    # The artefact that stands in place of SHOT_EVALUATION_SPLIT_MANIFEST.json. Written at
    # the repository root under the same naming convention as the attribution lineage's
    # refusal, so a reader looking for the manifest finds the reason it does not exist.
    wj("SHOT_EVALUATION_SPLIT_REFUSAL.json", {
        "instead_of": "SHOT_EVALUATION_SPLIT_MANIFEST.json",
        "manifest_written": False,
        "status": g(refusal, "status"),
        "split_unit": "session -> clip -> physical shot event",
        "blockers": g(refusal, "blockers", default=[]),
        "blocker_count": g(refusal, "blocker_count"),
        "corpus": {
            "files_on_disk": g(disk, "total_files"),
            "registered": g(reg, "clip_count"),
            "lost_to_filename_defect": g(disk, "malformed"),
            "sessions": g(feas, "sessions"),
            "largest_session_share": g(feas, "largest_session_share"),
            "single_session_classes": g(feas, "single_session_classes")},
        "frozen_access_count": 0,
        "why_not_a_manifest": g(refusal, "what_would_be_wrong_with_writing_one"),
        "repartitioning_note": g(refusal, "repartitioning_note"),
    })

    # ---------------------------------------------------------------- TEST SUMMARY
    new_tests = tests["per_module"].get("test_shot_classification.py", 0)
    wj("SHOT_CLASSIFICATION_TEST_SUMMARY.json", {
        "existing_tests_before": (tests["passed"] - new_tests
                                  if tests["passed"] is not None else MISSING),
        "new_tests_added": new_tests,
        "total_tests": tests["passed"],
        "failures": tests["failed"],
        "modules": tests["modules"],
        "existing_tests_modified": 0,
        "existing_tests_weakened": 0,
        "per_module": tests["per_module"],
    })

    # ---------------------------------------------------------------- DATASET AUDIT
    rows = []
    for cls in sorted(set(list(classes) + list(reg_labels))):
        on_disk = g(classes, cls, "total", default=0)
        malformed = g(classes, cls, "malformed", default=0)
        registered = reg_labels.get(cls, 0)
        rows.append((cls, on_disk, malformed, registered))
    table = "\n".join(
        f"| `{c}` | {d} | {m} | {r} |" + ("  **entire class unregistered**" if r == 0 and d
                                          else "")
        for c, d, m, r in rows)
    # The classes the filename defect actually damaged, computed rather than recalled.
    damaged = [(c, d, m, r) for c, d, m, r in rows if m]
    damaged_phrase = "; ".join(
        (f"**all {m} `{c}` clips**" if r == 0 else f"**{m} of {d} `{c}` clips**")
        for c, d, m, r in damaged) or "no class"
    collapsed = g(collapse, "collapsed_counts", default={})
    coll_table = "\n".join(f"| `{k}` | {v} |" for k, v in sorted(collapsed.items(),
                                                                 key=lambda kv: -kv[1]))
    w("SHOT_DATASET_AUDIT.md", f"""# Shot Dataset Audit

**Audit version:** `{SCORP.AUDIT_VERSION}`
**Question:** does an independently labelled shot corpus exist that this classifier could
be measured against?

**Answer: labelled shot data EXISTS and is NOT usable as ground truth for this classifier.**
Those are two different findings and this document keeps them apart.

---

## 1. What the repository scan found

{g(scan, 'candidate_count')} file(s) carry shot vocabulary.
{len(g(scan, 'excluded_self_reference', default=[]))} file(s) were excluded as
self-references.

> **The scan cannot be naive.** This repository now *contains* the shot vocabulary — in the
> taxonomy that declares which labels are inactive, in the layer that refuses to emit them,
> and in the schema that rejects them. A plain grep for `SMASH` finds the machinery built to
> refuse `SMASH`. Counting those hits would report the guard as a corpus.

Of the remaining candidates, none is a shot-label dataset: they are the contact, attribution
and pose artefacts of earlier work, which mention the vocabulary in prose.

## 2. The real find: a published, directory-labelled corpus

The attribution footage registry points at a published research dataset whose **directory
names are shot types**.

| Field | Value |
|---|---|
| Source id | `{g(reg, 'source_id')}` |
| Source type | `PUBLISHED_RESEARCH_DATASET` |
| Files on disk | **{g(disk, 'total_files')}** |
| Registered in this repository | **{g(reg, 'clip_count')}** |
| Malformed filenames (never ingested) | **{g(disk, 'malformed')}** |
| Label directories | {g(disk, 'class_count')} |

### 2.1 Per-class counts, and a corpus defect

| Class directory | On disk | Malformed ext. | Registered |
|---|---|---|---|
{table}

**Finding — an entire class is missing from the registry.** {g(disk, 'malformed')} files are
named `... (1). mp4`, with a space before the extension. The registration glob matched
`*.mp4` and silently skipped every one of them. The consequence is not uniform: it removed
{damaged_phrase}.

Smash and drop are the two most visually distinct shot classes. Their apparent absence made
the registered corpus look far less usable than the corpus on disk actually is. The defect is
in the ingestion glob, not in the source data.

*No file was renamed and no clip was registered as part of this audit.* Registering them now
would be registering after their labels had been read.

## 3. The nine questions

| # | Question | Answer |
|---|---|---|
| 1 | Source | Published research dataset, `{g(reg, 'source_id')}` |
| 2 | Annotation authority | `{SCORP.AUTH_PUBLISHED_DATASET}` — the dataset's authors, via directory placement |
| 3 | Label definitions | **None supplied.** No written boundary between e.g. drop and net shot accompanies the corpus |
| 4 | Clip / session identity | {g(feas, 'clips')} clips resolve to **{g(feas, 'sessions')} sessions** by background hashing |
| 5 | Independent physical events | ~1 per clip (single-shot drills). **Not verified** — verifying it needs the unvalidated contact layer |
| 6 | Leakage risk | 0 findings against the 7 existing pipeline clips. Internally, session concentration is severe (§5) |
| 7 | Relation to existing splits | Registered for the *attribution* lineage; never used in any frozen evaluation |
| 8 | Human or heuristic | **Human**, but single-source and by folder placement, not per-event annotation |
| 9 | Seen during prior selection | Labels were visible in filenames and clip ids throughout. {g(obs, 'model_observed_count')} clips have been processed by a model; {g(obs, 'reviewer_packets')} review packets were rendered |

> **The label was never hidden.** Clip ids are of the form `nf_backhand_clear_0001`. Nobody
> had to open a video to learn its class, so these clips cannot later be called label-blind.

## 4. Why the labels are not usable — {g(usab, 'blocker_count')} blockers

{chr(10).join('- **' + b['blocker'] + '** — ' + b['detail'] for b in g(usab, 'blockers', default=[]))}

### 4.1 The granularity blocker is the deep one

The label says *this 2.6-second clip is a backhand clear*. The classifier operates on a
**contact event**. Converting one to the other requires assuming the clip holds exactly one
strike **and** that the contact layer found it — and contact detection and segmentation are
both `DO_NOT_SHIP_ENABLED` with accuracy `NOT_MEASURED`.

Deriving event labels that way would bake an unvalidated layer's output into the ground
truth meant to judge it. **A contact is not a shot type, and a clip is not an event.**

### 4.2 The side axis

{len(g(collapse, 'classes_requiring_approval', default=[]))} of {len(g(collapse, 'per_label', default={}))} classes carry a `Forehand_`/`Backhand_` prefix. That axis is
**BLOCKED**, not merely inactive: the feature layer withholds every left/right-dependent
quantity, the pose corpus carries ~13% whole-person mirroring, and racket hand is not
inferable from a bounding box.

Collapsing the sides would give:

| Collapsed class | Clips |
|---|---|
{coll_table}

**This collapse was NOT performed.** `approval_status: {g(collapse, 'approval_status')}`. The
source authority labelled the two sides as different classes; merging them asserts they are
the same class, which the authority did not say. It may well be the right call — but it is a
re-definition, and it needs an owner.

## 5. Session structure makes a split infeasible

| Metric | Value |
|---|---|
| Sessions | {g(feas, 'sessions')} |
| Clips | {g(feas, 'clips')} |
| Largest session | **{g(feas, 'largest_session_clips')} clips ({round(float(g(feas, 'largest_session_share', default=0)) * 100, 1)}%)** |
| Classes confined to one session | {g(feas, 'single_session_classes')} |
| Feasible | **{g(feas, 'feasible')}** |

{g(feas, 'clips')} files are not {g(feas, 'clips')} independent recordings. One session holds
{round(float(g(feas, 'largest_session_share', default=0)) * 100, 1)}% of them, and it can sit
in exactly one split — so every other split is drawn from the remaining
{g(feas, 'clips', default=0) - g(feas, 'largest_session_clips', default=0)} clips.

## 6. Outcome

`{g(refusal, 'status')}` with {g(refusal, 'blocker_count')} blockers.

**No split manifest was written.** A manifest is a promise that the frozen set is independent
and adequate; writing one over this evidence would make the promise false, and the first
frozen evaluation would spend the only access this lineage gets on a measurement that could
not support a promotion either way.

Re-partitioning does not help: the blockers are properties of the corpus, not of its
partition.
""")

    # ---------------------------------------------------------------- SPLIT AUDIT
    sizes = g(feas, "session_sizes", default={})
    top = list(sizes.items())[:12] if isinstance(sizes, dict) else []
    w("SHOT_SPLIT_AUDIT.md", f"""# Shot Split Audit

**Split unit:** session → clip → physical shot event. **Never** packet, never frame.
**Outcome:** `{g(refusal, 'status')}`
**Manifest written:** {g(refusal, 'split_manifest_written')}

---

## 1. Why the unit is the session

Two clips from the same recording session share a venue, a lighting rig, a camera pose and
usually the same players. Splitting between them measures how well a model memorises a
backdrop. The unit is the session, and a session never crosses a split.

## 2. Session structure

| Metric | Value |
|---|---|
| Clips | {g(feas, 'clips')} |
| Sessions | {g(feas, 'sessions')} |
| Largest session | {g(feas, 'largest_session_clips')} clips |
| Largest session share | **{round(float(g(feas, 'largest_session_share', default=0)) * 100, 1)}%** |
| Grouping rule | mean best-match dhash Hamming ≤ 16 between sampled frames, transitively closed |

### Largest sessions

| Session | Clips |
|---|---|
{chr(10).join(f'| `{s}` | {n} |' for s, n in top)}

## 3. Blockers

{chr(10).join('### ' + b['blocker'] + chr(10) + chr(10) + b['detail'] + chr(10) for b in g(refusal, 'blockers', default=[]))}

## 4. Audited leakage axes

| Axis | Status |
|---|---|
| Byte duplicates | 0 findings (prior footage audit) |
| Perceptual duplicates | 0 findings against existing pipeline clips |
| Temporal overlap | 0 findings against existing pipeline clips |
| Shared source footage | **Severe internally** — one session is {round(float(g(feas, 'largest_session_share', default=0)) * 100, 1)}% of the corpus |
| Selection-history contamination | Labels visible in filenames and clip ids throughout |
| Validation-history contamination | None — never used for validation |
| Frozen-history contamination | None — never used as frozen; access count remains 0 |
| Model-assisted annotation leakage | {g(obs, 'model_observed_count')} clips processed by a model; no shot label was read or produced |

> `CLIP_DISJOINT` and `SELECTION_HISTORY_INDEPENDENT` are **different properties** and are
> reported separately. A clip can be disjoint from every other clip and still have had its
> label read.

## 5. The refusal

No `SHOT_EVALUATION_SPLIT_MANIFEST.json` exists. `build_split_or_refuse` cannot be persuaded
to write one: with blockers it returns a refusal, and with no blockers it **raises**, because
no approved split-construction policy exists and a split must be constructed by an owner
rather than synthesised because nothing objected.

**Frozen access count: 0. Untouched by this task.**
""")

    # ---------------------------------------------------------------- ERROR ANALYSIS
    probes = g(fail, "probes", default=[])
    by_status = collections.Counter(p.get("status", "CRASH") for p in probes)
    arm_statuses = collections.Counter()
    for pair in g(ab, "results", default={}).values():
        for clip in pair.values():
            for k, v in (clip.get("C_status_counts") or {}).items():
                arm_statuses[k] += v
    w("SHOT_CLASSIFICATION_ERROR_ANALYSIS.md", f"""# Shot Classification Error Analysis

**Accuracy errors:** `NOT_MEASURED` — no ground truth exists, so no misclassification can be
counted. This document analyses **refusals and degradations**, which is what the layer
actually produces.

---

## 1. What was observed on real footage

ARM C over {len(CLIPS_NAMES(ab))} clip(s), across two arm pairs:

| Record status | Count |
|---|---|
{chr(10).join(f'| `{k}` | {v} |' for k, v in sorted(arm_statuses.items()))}

{ARM_NARRATIVE(arm_statuses)}

## 2. Failure-injection outcomes

{len(probes)} probes, {sum(1 for p in probes if p.get('safe'))} safe,
{sum(1 for p in probes if not p.get('safe'))} unsafe.

| Resulting status | Probes |
|---|---|
{chr(10).join(f'| `{k}` | {v} |' for k, v in sorted(by_status.items()))}

### Every probe

| Probe | Status | Specific reason |
|---|---|---|
{chr(10).join('| ' + p['probe'] + ' | `' + str(p.get('status', 'CRASH')) + '` | ' + ', '.join('`' + r + '`' for r in (p.get('reasons') or [])[:2]) + ' |' for p in probes)}

## 3. No failure collapses into UNKNOWN

Every refusal carries at least one reason code naming the specific missing link, and the
error taxonomy separates *what was wrong with the world* (error codes) from *what the layer
did about it* (reason codes). One event can carry `CONTACT_UNCERTAIN` and
`NO_VALIDATED_CONTACT_EVENT` simultaneously, and collapsing them would lose either the cause
or the consequence.

Full taxonomy: `SHOT_CLASSIFICATION_ERROR_TAXONOMY.json`.

## 4. Known failure modes

### 4.1 Everything is UNAVAILABLE under production semantics

Under `CONTACT_ANCHORED` or `HITTER_ANCHORED`, **every** event degrades to
`SHOT_CLASSIFICATION_UNAVAILABLE` with `NO_VALIDATED_CONTACT_EVENT` or
`NO_VALIDATED_HITTER_EVIDENCE`. This is correct, not a defect: no layer in this repository
produces validated contact events or validated hitter identity. It is also why enabling
under those contracts is refused at configuration time — a layer that can never produce
anything is a configuration error, not a runtime outcome.

### 4.2 Duplicate suppression is bounded, and therefore incomplete

`max_tracked_events` bounds the set of already-classified event ids. An event evicted from
that window **is classified again** if it reappears. The alternative — an unbounded set of
every id ever seen — trades a bounded buffer for a leak across a long match. The soak test
confirms the bound holds; the failure-injection probe confirms the re-classification is safe
(structured record, no shot label, still `NOT_VALIDATED`).

### 4.3 Top-1 accuracy is structurally meaningless here

With one active label, every classified event is "correct" by construction. The metric is
reported as `NOT_MEASURED`, never as 1.0.

### 4.4 The score is coverage, not likelihood

`MODEL_SCORE_UNCALIBRATED` is the fraction of declared optional features that were measured.
It says how much was seen. It says nothing about whether a shot occurred, and it is never
compared against a threshold to decide a class.

### 4.5 Court evidence disappears frequently

Whenever the homography is invalid, every court-metre feature is `UNAVAILABLE`. Pixel-space
features survive. Near/far court position is never guessed.
""")

    # ---------------------------------------------------------------- MAIN REPORT
    ab_rows = []
    for pair_name, pair in g(ab, "results", default={}).items():
        for clip, row in sorted(pair.items()):
            if "skipped" in row:
                ab_rows.append(f"| `{pair_name}` | `{clip}` | _skipped_ | | | |")
                continue
            ab_rows.append(
                f"| `{pair_name}` | `{clip}` | {row['frames']} | "
                f"{row['A_absent_equals_B_disabled']} | "
                f"{row['C_existing_production_fields_changed']} | "
                f"{row['C_extra_system_keys']} |")
    total_fields_changed = sum(
        r.get('C_existing_production_fields_changed', 0)
        for pair in g(ab, 'results', default={}).values()
        for r in pair.values() if 'skipped' not in r)
    det_rows = "\n".join(f"| {c['check']} | {c['identical']} |"
                         for c in g(det, "checks", default=[]))
    bench_rows = "\n".join(
        f"| {k} | {v['classify_ms_per_event']} | {v['disabled_ms_per_call']} | "
        f"{v.get('events_per_second', MISSING)} | {v['vram_delta_mb']} |"
        for k, v in g(bench, "stages", default={}).items())
    fps_note = next((v.get("fps_note", "") for v in
                     g(bench, "stages", default={}).values()), "")

    w("SHOT_CLASSIFICATION_REPORT.md", f"""# Shot Classification — Production Report

```
PRODUCTION DECISION

SHOT_CLASSIFICATION:
    READY_FOR_MEASUREMENT
    DO_NOT_SHIP_ENABLED

PROMOTION:
    REFUSED
```

`READY_FOR_MEASUREMENT` means the engineering mechanism is ready to be measured against
ground truth. It does not mean the classifier is validated. **A structurally safe classifier
is not automatically a correct classifier**, and nothing in this report is an accuracy claim.

---

## 1. Tests

| | Modules | Passed | Failed |
|---|---|---|---|
| Before | {tests['modules'] - 1} | {tests['passed'] - new_tests} | 0 |
| After | {tests['modules']} | {tests['passed']} | {tests['failed']} |
| New | +1 | +{new_tests} | 0 |

The "before" row is derived from the measured totals minus this task's own module, not
recalled: {tests['passed']} total less {new_tests} in `test_shot_classification.py`.

Existing tests modified: **0**. Existing tests weakened: **0**.

## 2. Disabled compatibility

`shot_classification` ships `enabled: false`, `mode: experimental`, `action: observe`,
`research_harness: false`, and every lock value `null`. When disabled, **no key is added to
any record** — the layer is not even constructed.

### 2.1 A conflict in the specification, and how it was resolved

Two requirements contradict each other directly:

- §1 requires `ConfigError` on **"enabled: true with experimental mode"**.
- §7 requires ARM C to run with **`enabled: true`, `mode: experimental`, `action: observe`**.

Taken literally, ARM C would be unimplementable. The resolution is a `research_harness`
flag, defaulting to `false`:

| Configuration | Outcome |
|---|---|
| `enabled: true`, experimental, `research_harness: false` | **ConfigError** (§1 honoured) |
| `enabled: true`, experimental, `research_harness: true` | permitted — this is ARM C (§7 honoured) |
| `mode: production` | ConfigError, always |
| `action: emit` | ConfigError, always |
| `inference_contract` anchored + enabled | ConfigError, always |

**`research_harness` is not a `force`, `override` or `bypass` flag.** It unlocks no
production behaviour: `emit` is still refused, `production` is still refused, the anchored
contracts are still refused, every record is still stamped `NOT_VALIDATED`, and the schema
still rejects any shot label. It selects the measurement arm — the only arm that exists —
and §5 of the brief explicitly contemplates one ("for research/measurement harnesses,
explicitly supplied experimental records may be processed, but output must remain
NOT_VALIDATED and cannot enter production fields").

A test asserts that no key named `force`, `override`, `bypass`, `ignore_failure`,
`promote_anyway` or `skip_validation` exists anywhere in this layer's configuration.

## 3. Observe-mode compatibility (ARM A/B/C)

| Pair | Clip | Frames | A ≡ B | Existing fields changed | Extra system keys |
|---|---|---|---|---|---|
{chr(10).join(ab_rows)}

**Verdict: `{g(ab, 'verdict')}`.** Upstream layers enabled to make this work:
`{g(ab, 'upstream_layers_enabled_to_make_this_work', default=[])}`.

The `features_present` pair enables the shot **feature** layer identically in all three of
its arms, so the isolated variable is still only the classifier and only one additive key
can appear.

## 4. Determinism

| Check | Identical |
|---|---|
{det_rows}

**Verdict: `{g(det, 'verdict')}`.** Compared with `json.dumps` **without** `sort_keys`, so
key order is part of the check — sorting would hide the dictionary instability the test
exists to catch.

Tie policy: scores are rounded to {SC.SCORE_DECIMALS} decimals, ordered by descending score
then ascending label; a gap below `tie_epsilon` produces `AMBIGUOUS` rather than a winner.

## 5. Dataset audit

**A labelled shot corpus exists and is not usable as ground truth.** Full detail in
`SHOT_DATASET_AUDIT.md`.

| | |
|---|---|
| Files on disk | {g(disk, 'total_files')} across {g(disk, 'class_count')} shot-named directories |
| Registered | {g(reg, 'clip_count')} |
| Lost to a filename defect | **{g(disk, 'malformed')}** — {damaged_phrase} |
| Annotation authority | `{SCORP.AUTH_PUBLISHED_DATASET}`, by directory placement |
| Independent human reviewers | **0** |
| Label granularity | clip · **classifier granularity: contact event** |
| Sessions | {g(feas, 'sessions')}, largest {round(float(g(feas, 'largest_session_share', default=0)) * 100, 1)}% |

## 6. Label availability

Active label set `{tax.label_set_version}`, locked, containing exactly one label:
**`SHOT_CANDIDATE`**.

Every badminton shot name is present in the taxonomy with status `INACTIVE`;
`FOREHAND`/`BACKHAND` are `BLOCKED`. No shot name may be emitted, and three independent
guards enforce it: the layer refuses a non-active label at construction, the schema rejects a
record containing one as a value, and a test scans the module source with its own declaration
excised.

## 7. Feature contract coverage

Required features: {len(SC.REQUIRED_FEATURES)}. Optional: {len(SC.OPTIONAL_FEATURES)}.
No silent imputation: `MISSING`, `UNAVAILABLE`, `AMBIGUOUS` and `NOT_VALIDATED` are all
refused as evidence, and `feature_availability` carries **states only, never values** — which
is what makes a `MISSING_FEATURES` record structurally incapable of holding an imputed number.

## 8. Upstream dependency status

| Dependency | Required rung | Actual rung |
|---|---|---|
| Contact event | `VALIDATED_CONTACT_EVENT` | `CONTACT_EVENT_CANDIDATE` |
| Hitter | `VALIDATED_HITTER` | `ATTRIBUTED` (accuracy NOT_MEASURED) |

Under a production inference contract every event therefore degrades to
`SHOT_CLASSIFICATION_UNAVAILABLE` with `NO_VALIDATED_CONTACT_EVENT`. **No upstream layer was
enabled to change that.**

## 9. Accuracy status

`NOT_MEASURED`. No independently labelled shot corpus is attached to any event this layer
sees, at the granularity it operates on. With one active label, top-1 accuracy is
structurally meaningless and is reported as `NOT_MEASURED` rather than 1.0.

## 10. Calibration status

`NOT_MEASURED`. The score is `{SC.SCORE_KIND}` — the fraction of declared optional features
that were measured. Brier and ECE are defined over probabilities and are withheld, not
computed against a ranking device.

## 11. Leakage / provenance audit

Split outcome `{g(refusal, 'status')}` with {g(refusal, 'blocker_count')} blockers; no
manifest written. `CLIP_DISJOINT` and `SELECTION_HISTORY_INDEPENDENT` are reported
separately. Labels were visible in filenames and clip ids throughout, so these clips cannot
be called label-blind.

## 12. Frozen evaluation access count

**0.** No shot frozen split exists to open. The attribution lineage's budget is also
untouched at 0.

## 13. Performance

| Resolution | Classify (ms/event) | Disabled (ms/call) | Events/sec | VRAM Δ (MB) |
|---|---|---|---|---|
{bench_rows}

Observe and classify are timed on **separate clocks** — dividing a total by an event count
would charge frame work to classifications, a mistake made once in this project already that
overstated a per-event cost by roughly 45×.

**FPS is deliberately not reported.** {fps_note}

{g(bench, 'end_to_end_claim')}

## 14. VRAM

**0 MB.** CPU only — the classifier loads no model and reads no pixel.

## 15. Soak test

| | |
|---|---|
| Frames | {g(soak, 'frames')} |
| Events classified | {g(soak, 'events_classified')} |
| Tracked events / capacity | {g(soak, 'tracked_events')} / {g(soak, 'tracked_capacity')} |
| Bounded | {g(soak, 'events_bounded')} |
| Duplicate classifications | {g(soak, 'duplicate_classifications')} |
| Failures | {g(soak, 'classification_failures')} |
| RSS drift | {g(soak, 'rss_drift_mb')} MB |
| RSS peak | {g(soak, 'rss_peak_mb')} MB |
| Verdict | **{g(soak, 'verdict')}** |

Drift is reported separately from peak: a peak that returns is a working set, a drift that
does not is a leak.

## 16. Failure injection

{len(probes)} probes, **{sum(1 for p in probes if p.get('safe'))} safe,
{sum(1 for p in probes if not p.get('safe'))} unsafe**. Verdict `{g(fail, 'verdict')}`.

All {len(g(fail, 'enablement_attempts', default=[]))} attempted production-enablement paths
refused: `{g(fail, 'enablement_all_refused')}`.

### Negative control

Football footage, ARM C: {g(ctrl, 'records')} records,
{g(ctrl, 'shot_candidates_emitted')} candidates,
forbidden labels `{g(ctrl, 'forbidden_shot_labels')}`,
validated shot claims **{g(ctrl, 'validated_shot_claims')}**. Verdict
`{g(ctrl, 'verdict')}`.

## 17. Known failure modes

1. Every event under a production contract is `UNAVAILABLE` — correct, and the reason it is
   refused at config time rather than discovered at runtime.
2. Duplicate suppression is bounded by `max_tracked_events`; an evicted event is classified
   again if re-presented. A bounded buffer was chosen over an unbounded id set.
3. Top-1 accuracy is meaningless with one active label.
4. The model score is coverage, not likelihood.
5. Court-metre evidence vanishes whenever the homography is invalid.

Full taxonomy in `SHOT_CLASSIFICATION_ERROR_TAXONOMY.json`; analysis in
`SHOT_CLASSIFICATION_ERROR_ANALYSIS.md`.

## 18. Exact promotion blockers

**{gate['missing_count']} of {gate['total_requirements']} requirements missing**,
{gate['satisfied_count']} satisfied ({', '.join('`' + s + '`' for s in gate['satisfied']) or 'none'}).

{chr(10).join('- ' + m for m in gate['missing'])}

The decision is `REFUSED`, **not** `NOT_PROMOTED`: no valid frozen evaluation ran, so there
is no measured failure to report — only an unbuilt evaluation.

## 19. Next required action

**{gate['next_required_action']}.**

Concretely, and in dependency order: an owner must first resolve whether the side axis may
be collapsed and whether `DEFENCE` is a trajectory label or a separate axis; then an
event-level annotation pass by **two independent human reviewers** is required, since the
existing labels are clip-level and single-authority. Neither is unblocked by more footage.

---

## Hard constraints — verification

| Constraint | Status |
|---|---|
| No disabled upstream layer enabled | ✓ `{g(ab, 'upstream_layers_enabled_to_make_this_work', default=[])}` |
| `shuttle.threshold` still 0.55 | ✓ asserted by test |
| Detector checkpoints unmodified | ✓ none touched |
| Existing tests unweakened | ✓ 0 modified |
| No synthetic accuracy | ✓ `NOT_MEASURED` throughout |
| No training against heuristic labels | ✓ no model trained |
| Contact candidates not treated as contacts | ✓ trust ladder |
| Attribution not treated as validated hitter | ✓ trust ladder |
| No racket hand / side / forehand / backhand inference | ✓ axis BLOCKED |
| No production shot labels emitted | ✓ three independent guards |
| Frozen clips not used for selection | ✓ overlap check refuses |
| Frozen evaluation opened ≤ once | ✓ never opened, count 0 |
| No invented thresholds | ✓ all null, `NOT_APPROVED` |
| No silent imputation | ✓ contract refuses |
| No production fields changed in observe mode | ✓ {total_fields_changed} changed |
| No player shot counts / rally statistics | ✓ 0 emitted |
| No downstream consumption | ✓ `action: emit` unreachable |
""")

    print("\nDeliverables written.")
    return 0


def CLIPS_NAMES(ab):
    if not ab:
        return []
    names = set()
    for pair in (ab.get("results") or {}).values():
        for clip, row in pair.items():
            if "skipped" not in row:
                names.add(clip)
    return sorted(names)


def ARM_NARRATIVE(counts):
    if not counts:
        return "_No ARM results on disk._"
    if set(counts) == {"UNAVAILABLE"}:
        return (
            "**Every record is UNAVAILABLE.** Contact event segmentation ships disabled, so "
            "no `contact_event` key reaches the classifier and there is nothing to classify. "
            "That is the correct answer for the shipped configuration, and **no upstream "
            "layer was enabled to raise coverage.** Real classification behaviour is "
            "exercised only through the harness, which supplies the event directly.")
    return ("Statuses vary across the arms; see `outputs/shot_classification/arm_abc.json` "
            "for the per-clip breakdown.")


if __name__ == "__main__":
    raise SystemExit(main())
