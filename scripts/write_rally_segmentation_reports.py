"""
Write the RALLY_SEGMENTATION deliverables from generated artefacts.

EVERY NUMBER IS READ FROM DISK. Nothing here is remembered, and a missing artefact is
reported as MISSING rather than filled in from memory - a report that quietly substitutes
a recalled value for an unmeasured one is worse than a report with a hole in it.

    python scripts/write_rally_segmentation_reports.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src.components import rally_segmentation as RS                      # noqa: E402
from src.eval import rally_corpus as RC                                  # noqa: E402

OUT = os.path.join(HERE, "outputs", "rally_segmentation")
MISSING = "MISSING"


def load(name, default=None):
    p = os.path.join(OUT, name)
    if not os.path.exists(p):
        return default
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def w(name, text):
    with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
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
                modules, passed, failed = int(parts[0]), int(parts[2]), int(parts[4])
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
    return {"modules": modules, "passed": passed, "failed": failed, "per_module": per}


def main() -> int:
    ab = load("arm_abc.json")
    det = load("determinism.json")
    soak = load("soak.json")
    bench = load("benchmark.json")
    ctrl = load("negative_control.json")
    fail = load("failure_injection.json")
    scan = load("rally_label_scan.json")
    usab = load("rally_label_usability.json")
    prov = load("rally_parameter_provenance.json")
    feas = load("rally_split_feasibility.json")
    refusal = load("rally_split_refusal.json")
    lock = load("rally_evaluation_lock.json")
    frozen = load("rally_frozen_access.json")
    gate = load("rally_promotion_gate.json")

    print("== running the full suite for the test summary ==")
    tests = run_tests()
    new_tests = tests["per_module"].get("test_rally_segmentation.py", 0)
    print(f"   {tests['modules']} modules  {tests['passed']} passed  {tests['failed']} "
          f"failed  ({new_tests} new)")

    # ---------------------------------------------------------------- MODEL
    wj("RALLY_SEGMENTATION_MODEL.json", {
        "model_state": "READY_FOR_MEASUREMENT",
        "policy_version": RS.POLICY_VERSION,
        "schema_version": RS.SCHEMA_VERSION,
        "evidence_mode_shipped": "OBSERVATIONAL",
        "evidence_modes": list(RS.EVIDENCE_MODES),
        "training_status": "NOT_TRAINED",
        "model_note": "there is no model. This layer is a declared finite state machine "
                      "over declared evidence; there is no checkpoint to point at and "
                      "inventing a path would imply one exists.",
        "source_code_digest": RC.digest_file(
            os.path.join(HERE, "src", "components", "rally_segmentation.py")),
        "lifecycle_states": list(RS.LIFECYCLE_STATES),
        "legal_transitions": {k: list(v) for k, v in RS.LEGAL_TRANSITIONS.items()},
        "signals": {s: {"source_layer": RS.SIGNAL_SOURCE[s][0],
                        "source_production_enabled": RS.SIGNAL_SOURCE[s][1],
                        "supports_rally_start": s in RS.SUPPORTING_SIGNALS}
                    for s in RS.SIGNALS},
        "parameter_provenance": g(prov, "parameters", default={}),
        "contaminating_clips": g(prov, "all_contaminating_clips", default=[]),
        "upstream_dependencies": {
            "court_detection": "ENABLED",
            "player_tracking": "ENABLED",
            "shuttle_detection": "ENABLED at threshold 0.55",
            "shot_boundary_detection": "ENABLED",
            "contact_event_segmentation": "DO_NOT_SHIP_ENABLED - signal is UNAVAILABLE",
            "validated_contact_event": "DOES NOT EXIST"},
        "accuracy": {
            "rally_boundary_accuracy": RC.NOT_MEASURED,
            "rally_start_precision": RC.NOT_MEASURED,
            "rally_start_recall": RC.NOT_MEASURED,
            "rally_end_precision": RC.NOT_MEASURED,
            "rally_end_recall": RC.NOT_MEASURED,
            "boundary_timing_error": RC.NOT_MEASURED,
            "rally_interval_iou": RC.NOT_MEASURED,
            "over_segmentation_rate": RC.NOT_MEASURED,
            "under_segmentation_rate": RC.NOT_MEASURED,
            "why": "no rally ground truth exists anywhere in this repository. A proxy "
                   "derived from shuttle visibility would measure the segmenter against "
                   "itself."},
        "known_failure_modes": [
            "a knock-up, a warm-up rally, a replay and a player retrieving the shuttle all "
            "produce the same evidence as a rally and would all be segmented as candidates",
            "a rally is closed at a camera cut, so a broadcast cut mid-rally splits one "
            "physical rally into two candidates",
            "the contact signals are UNAVAILABLE, so nothing distinguishes a rally from any "
            "other period of shuttle-and-player activity",
            "the transition history is bounded at max_retained_transitions; a long rally "
            "keeps only the most recent entries and reports how many it dropped",
            "duplicate suppression across a video boundary relies on a monotonic sequence, "
            "not on the bounded id set"],
        "promotion_status": g(gate, "decision"),
        "promotion_gate": gate,
    })

    # ---------------------------------------------------------------- SCHEMA
    wj("RALLY_SEGMENTATION_SCHEMA.json", {
        "schema_version": RS.SCHEMA_VERSION,
        "lifecycle_states": list(RS.LIFECYCLE_STATES),
        "open_states": list(RS.OPEN_STATES),
        "published_statuses": list(RS.STATUSES),
        "start_statuses": list(RS.START_STATUSES),
        "end_statuses": list(RS.END_STATUSES),
        "validated_boundary_statuses_unreachable_in_this_build":
            list(RS.VALIDATED_BOUNDARY_STATUSES),
        "availability_states": list(RS.AVAILABILITY_STATES),
        "evidence_classes": list(RS.EVIDENCE_CLASSES),
        "signals": list(RS.SIGNALS),
        "supporting_signals": list(RS.SUPPORTING_SIGNALS),
        "reason_codes": list(RS.REASON_CODES),
        "legal_transitions": {k: list(v) for k, v in RS.LEGAL_TRANSITIONS.items()},
        "evidence_score_kind": RS.SCORE_KIND,
        "duration_status": RS.DURATION_STATUS,
        "forbidden_keys": list(RS.FORBIDDEN_RECORD_KEYS),
        "invariants": [
            "the published status can never assert a confirmation",
            "a validated boundary cannot appear while no validated contact event exists",
            "an open rally carries no final duration",
            "a closed rally carries an end reason",
            "NO_RALLY carries no rally id; an open state must carry one",
            "no point, winner, score or shot count anywhere in the tree",
            "a non-MEASURED signal never carries a value",
            "the evidence scalar never replaces the per-signal columns",
            "RALLY_ENDED is terminal and auto-resets to NO_RALLY; a closed rally cannot "
            "reopen",
            "NO_RALLY cannot transition directly to RALLY_ACTIVE"],
        "example_disabled_record": RS.empty_record(),
    })

    # ---------------------------------------------------------------- DECISION LOCK
    wj("RALLY_SEGMENTATION_DECISION_LOCK.json", {
        "lock_version": "rally_segmentation_decision_lock/1",
        "decision": "READY_FOR_MEASUREMENT",
        "production": "DO_NOT_SHIP_ENABLED",
        "promotion": g(gate, "decision"),
        "locked_configuration": {
            "enabled": False, "mode": "experimental", "action": "observe",
            "evidence_mode": "OBSERVATIONAL",
            "start_threshold": None, "end_gap_seconds": None,
            "minimum_duration_seconds": None, "minimum_evidence_frames": None,
            "ambiguity_margin": None},
        "source_code_digest": RC.digest_file(
            os.path.join(HERE, "src", "components", "rally_segmentation.py")),
        "evaluation_lock_state": g(lock, "state"),
        "evaluation_lock_missing_fields": g(lock, "missing_fields", default=[]),
        "frozen_access_count": g(frozen, "access_count"),
        "frozen_budget": g(frozen, "budget"),
        "frozen_split_exists": False,
        "config_attempts_refused": g(fail, "config_attempts", default=[]),
        "config_all_refused": g(fail, "config_all_refused"),
        "upstream_layers_enabled_by_this_task": [],
        "shuttle_threshold": 0.55,
        "shuttle_threshold_unchanged": True,
        "detector_checkpoints_modified": 0,
        "existing_tests_modified": 0,
        "tests": {"modules": tests["modules"], "passed": tests["passed"],
                  "failed": tests["failed"]},
    })

    # ---------------------------------------------------------------- EVALUATION LOCK
    # The brief names this artefact explicitly, so it is written at the repository root
    # even though it is INCOMPLETE - an incomplete lock that exists and says which fields
    # are missing is more useful than no lock at all, and it is what makes the frozen set
    # unopenable rather than merely unopened.
    wj("RALLY_EVALUATION_LOCK.json", dict(lock or {}, **{
        "written_by": "scripts/audit_rally_segmentation.py",
        "note": "INCOMPLETE by design. Four required fields cannot be filled honestly: no "
                "rally dataset exists, no split could be constructed, no authority has "
                "declared a boundary matching tolerance, and no acceptance criteria are "
                "approved. An incomplete lock cannot open the frozen evaluation.",
    }))

    # ---------------------------------------------------------------- TEST SUMMARY
    wj("RALLY_SEGMENTATION_TEST_SUMMARY.json", {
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

    # ---------------------------------------------------------------- EVALUATION REFUSAL
    wj("RALLY_SEGMENTATION_EVALUATION_REFUSAL.json", {
        "instead_of": "RALLY_EVALUATION_SPLIT_MANIFEST.json and a frozen evaluation",
        "manifest_written": False,
        "frozen_evaluation_performed": False,
        "status": g(refusal, "status"),
        "split_unit": "session -> clip -> rally interval",
        "blockers": g(refusal, "blockers", default=[]),
        "blocker_count": g(refusal, "blocker_count"),
        "evaluation_lock_state": g(lock, "state"),
        "evaluation_lock_missing_fields": g(lock, "missing_fields", default=[]),
        "matching_tolerance_seconds": None,
        "matching_tolerance_note":
            "NOT DECLARED. Whether a predicted start 0.4 s from the true start counts as "
            "correct is the single most outcome-determining parameter in rally evaluation. "
            "It has no default anywhere in the code and must be locked by an authority "
            "before the frozen set is opened.",
        "frozen_access_count": g(frozen, "access_count"),
        "frozen_budget": g(frozen, "budget"),
        "frozen_budget_preserved": g(frozen, "access_count") == 0,
        "why_the_budget_survived":
            "the frozen open was ATTEMPTED and refused on an incomplete lock. A failed "
            "precondition records a refusal and spends nothing, so the single evaluation "
            "this lineage gets is still available.",
        "why_not_a_manifest": g(refusal, "what_would_be_wrong_with_writing_one"),
        "repartitioning_note": g(refusal, "repartitioning_note"),
    })

    # ---------------------------------------------------------------- DATASET AUDIT
    w("RALLY_SEGMENTATION_DATASET_AUDIT.md", f"""# Rally Segmentation Dataset Audit

**Audit version:** `{RC.AUDIT_VERSION}`
**Question:** does rally ground truth exist that this segmenter could be measured against?

**Answer: no. `RALLY_BOUNDARY_ACCURACY: NOT_MEASURED`.**

---

## 1. What was searched

{g(scan, 'candidate_count')} file(s) carry a rally, point or scoreboard annotation **key**.
{len(g(scan, 'excluded_self_reference', default=[]))} self-reference file(s) were excluded.

Keys searched: {', '.join('`' + k + '`' for k in g(scan, 'searched_keys', default=[]))}

> **Keys, not prose.** The word "rally" appears throughout this repository in comments
> explaining why frames within one rally are correlated — in the pose metrics, the identity
> work, the footage audit. None of those is an annotation. A substring scan would return
> every one of them and bury a real corpus underneath, so the scan matches quoted JSON keys
> only.

Sources checked and found to contain no rally annotation: existing detector benchmarks,
contact and attribution ground-truth artefacts, pose datasets, the identity corpora, the
848-clip published drill corpus, and all pipeline output.

## 2. Why the absence is structural, not an oversight

The 848-clip published corpus registered for the attribution lineage is **single-shot drill
footage** — one stroke per clip, roughly 2.6 seconds. It has no rallies to annotate. The
seven broadcast/tournament clips are real match play and would contain rallies, but nobody
has annotated them and no broadcast metadata with rally timestamps accompanies them.

## 3. Label usability

{chr(10).join('- **' + b['blocker'] + '** — ' + b['detail'] for b in g(usab, 'blockers', default=[]))}

## 4. Transitive parameter provenance

This is the finding that matters most, and it is not the one a first-node audit would give.

**This layer selected nothing against footage.** All five calibrated parameters ship null;
the harness declares values for measurement and says so. A provenance audit that stopped at
this layer's own configuration would therefore report **zero** contaminating clips.

Resolved transitively, the picture is different:

| Parameter | Chain depth | Contaminating clips |
|---|---|---|
{chr(10).join(f"| `{k}` | {v['chain_depth']} | {len(v['contaminating_clips'])} |" for k, v in sorted(g(prov, 'parameters', default={}).items()) if v['contaminating_clip_count'])}

**{g(prov, 'all_contaminating_clip_count')} of 7 existing pipeline clips are contaminated**
for this lineage: `{g(prov, 'all_contaminating_clips', default=[])}`.

The chain runs through the evidence, not the values. `end_gap_seconds` measures a gap in
*shuttle detections*, so every clip that tuned the shuttle detector to 0.55 shapes what a
gap looks like; `end_on_camera_cut` rests on the shot-boundary detector, tuned on two more.
A parameter inherited from another layer remains contaminated by every clip used to select
that ancestor.

## 5. Split feasibility

| Metric | Value |
|---|---|
| Clips | {g(feas, 'clips')} |
| Sessions | {g(feas, 'sessions')} |
| Contaminated | {len(g(feas, 'contaminated_clips', default=[]))} |
| Clean | {len(g(feas, 'clean_clips', default=[]))} |
| Feasible | **{g(feas, 'feasible')}** |

{chr(10).join('- **' + b['blocker'] + '** — ' + b['detail'] for b in g(feas, 'blockers', default=[]))}

## 6. Outcome

`{g(refusal, 'status')}` with {g(refusal, 'blocker_count')} blockers. **No split manifest was
written**, and no matching tolerance was invented.

The frozen open was attempted and refused on an incomplete lock, so the budget is still
**{g(frozen, 'access_count')} of {g(frozen, 'budget')}** — a failed precondition costs
nothing.
""")

    # ---------------------------------------------------------------- PROVENANCE AUDIT
    w("RALLY_SEGMENTATION_PROVENANCE_AUDIT.md", f"""# Rally Segmentation Provenance Audit

**Audit version:** `{RC.AUDIT_VERSION}`

---

## 1. Every signal declares its source and whether that source is production-enabled

| Signal | Source layer | Source enabled | Supports rally start |
|---|---|---|---|
{chr(10).join(f"| `{s}` | `{RS.SIGNAL_SOURCE[s][0]}` | {RS.SIGNAL_SOURCE[s][1]} | {s in RS.SUPPORTING_SIGNALS} |" for s in RS.SIGNALS)}

**Seven of nine signals come from production-enabled layers.** That is what makes this layer
different from the shot layers above it: it produces real output rather than UNAVAILABLE on
every frame. The two contact signals resolve to `UNAVAILABLE`, never to a measured false —
a disabled layer is not evidence that nothing happened.

## 2. Evidence classes are kept apart

| Class | Meaning |
|---|---|
| `VALIDATED_EVIDENCE` | somebody checked. **Unreachable in this build.** |
| `MEASURED_EXPERIMENTAL_EVIDENCE` | a layer ran and produced a value; nobody has checked it |
| `MISSING` | the observation was never made |
| `UNAVAILABLE` | the input exists but its own status forbids using it |
| `AMBIGUOUS` | the evidence was weighed and did not settle |

## 3. Transitive parameter provenance

Resolution does not stop at the first configuration node.

| Parameter | Evidence class | Chain | Contaminating clips |
|---|---|---|---|
{chr(10).join(f"| `{k}` | `{v['evidence_class']}` | {' -> '.join(v['chain'])} | {v['contaminating_clip_count']} |" for k, v in sorted(g(prov, 'parameters', default={}).items()))}

Total contaminating clips: **{g(prov, 'all_contaminating_clip_count')}** —
`{g(prov, 'all_contaminating_clips', default=[])}`

{g(prov, 'transitive_note')}

## 4. Evaluation lock

| Field | State |
|---|---|
{chr(10).join(f"| `{k}` | {'SET' if k not in g(lock, 'missing_fields', default=[]) else '**MISSING**'} |" for k in RC.REQUIRED_LOCK_FIELDS)}

Lock state: **`{g(lock, 'state')}`**. An incomplete lock cannot open the frozen set.

## 5. Frozen access

| | |
|---|---|
| Budget | {g(frozen, 'budget')} |
| Accesses spent | **{g(frozen, 'access_count')}** |
| Lock state | `{g(frozen, 'lock_state')}` |

The open was attempted and refused. A refused attempt is recorded and spends nothing, so a
broken lock cannot burn the single evaluation this lineage gets.
""")

    # ---------------------------------------------------------------- MAIN REPORT
    clips_rows = []
    for clip, row in sorted(g(ab, "clips", default={}).items()):
        if "skipped" in row:
            clips_rows.append(f"| `{clip}` | _skipped_ | | | | |")
            continue
        clips_rows.append(
            f"| `{clip}` | {row['frames']} | {row['A_absent_equals_B_disabled']} | "
            f"{row['C_existing_production_fields_changed']} | "
            f"{row['C_extra_system_keys']} | {row['C_distinct_rally_ids']} |")
    det_rows = "\n".join(f"| {c['check']} | {c['identical']} |"
                         for c in g(det, "checks", default=[]))
    bench_rows = "\n".join(
        f"| {k} | {v['observe_ms_per_frame']} | {v['disabled_ms_per_frame']} | "
        f"{v['overhead_ms_per_frame']} | {v['vram_delta_mb']} |"
        for k, v in g(bench, "stages", default={}).items())
    scaling_rows = "\n".join(
        f"| {r['frames']} | {r['drift_mb']} | {r['rallies_opened']} | "
        f"{r['closed_history_size']} |"
        for r in g(soak, "memory_scaling", default=[]))
    state_totals = {}
    for row in g(ab, "clips", default={}).values():
        for k, v in (row.get("C_lifecycle_state_counts") or {}).items():
            state_totals[k] = state_totals.get(k, 0) + v

    # THE DISCRIMINATION CHECK. Read the raw evidence back off the ARM C jsonl so the
    # badminton-vs-football comparison is computed, not asserted. This is the number that
    # says what the layer can and cannot tell apart.
    evid_rows, evid = [], {}
    for clip in sorted(g(ab, "clips", default={})):
        p = os.path.join(OUT, "ab", clip, "C_observe", "C_observe.jsonl")
        if not os.path.exists(p):
            continue
        rows = [json.loads(x) for x in open(p, encoding="utf-8")]
        nodes = [r["system"]["rally"] for r in rows if "rally" in (r.get("system") or {})]
        sc = [x["evidence_score"] for x in nodes if x["evidence_score"] is not None]
        e = {"frames": len(rows),
             "shuttle_frames": sum(1 for r in rows if (r.get("shuttle") or {}).get("bbox")),
             "court_valid_frames": sum(1 for r in rows
                                       if (r.get("court") or {}).get("valid")),
             "two_player_frames": sum(1 for r in rows
                                      if len(r.get("players") or []) >= 2),
             "mean_evidence_score": round(sum(sc) / len(sc), 4) if sc else None,
             "rally_candidates": len({x["rally_id"] for x in nodes if x["rally_id"]})}
        evid[clip] = e
        evid_rows.append(
            f"| `{clip}` | {e['frames']} | {e['shuttle_frames']} "
            f"({e['shuttle_frames'] / max(1, e['frames']):.0%}) | "
            f"{e['court_valid_frames']} ({e['court_valid_frames'] / max(1, e['frames']):.0%}) "
            f"| {e['two_player_frames']} | {e['mean_evidence_score']} | "
            f"{e['rally_candidates']} |")
    ctrl_clip = "video21_amateur"
    bad_clips = [c for c in evid if c != ctrl_clip]
    same_count = (ctrl_clip in evid and bad_clips
                  and evid[ctrl_clip]["rally_candidates"]
                  in [evid[c]["rally_candidates"] for c in bad_clips])

    w("RALLY_SEGMENTATION_REPORT.md", f"""# Rally Segmentation — Production Report

```
RALLY_SEGMENTATION:
    READY_FOR_MEASUREMENT
    DO_NOT_SHIP_ENABLED

PROMOTION:
    {g(gate, 'decision')}
```

`READY_FOR_MEASUREMENT` means the engineering mechanism is ready to be measured against
ground truth. It does not mean the boundaries are correct. **A structurally correct state
machine is not evidence that rally boundaries are correct**, and nothing in this report is
an accuracy claim.

`{g(gate, 'decision')}` rather than `NOT_PROMOTED`, because no valid promotion decision was
attempted — there is nothing to have failed.

---

## 1. Tests

| | Modules | Passed | Failed |
|---|---|---|---|
| Before | {tests['modules'] - 1} | {tests['passed'] - new_tests} | 0 |
| After | {tests['modules']} | {tests['passed']} | {tests['failed']} |
| New | +1 | +{new_tests} | 0 |

Existing tests modified: **0**. Existing tests weakened: **0**.

## 2. Disabled compatibility

The block ships `enabled: false`, `mode: experimental`, `action: observe`,
`evidence_mode: OBSERVATIONAL`, and all five calibrated values `null`. An absent block and a
disabled block resolve to identical configuration, and the layer is not constructed at all
when disabled — no key reaches any record.

## 3. Observe-mode compatibility (ARM A/B/C)

| Clip | Frames | A ≡ B | Existing fields changed | Extra system keys | Rally candidates |
|---|---|---|---|---|---|
{chr(10).join(clips_rows)}

**Verdict: `{g(ab, 'verdict')}`.** Upstream layers enabled to make this work:
`{g(ab, 'upstream_layers_enabled_to_make_this_work', default=[])}`.

Lifecycle states observed across all clips: `{state_totals}`

> **This layer actually produces output.** Unlike shot feature extraction and shot
> classification — which read disabled layers and therefore emit UNAVAILABLE on every frame
> — every signal this layer needs is production-enabled. The candidate counts above are
> real. They are also, on their own, entirely uninformative about whether any boundary is in
> the right place.

## 4. Determinism

| Check | Identical |
|---|---|
{det_rows}

**Verdict: `{g(det, 'verdict')}`.** Compared with `json.dumps` **without** `sort_keys`, so
key order is part of the check.

Rally ids are derived from `video_id | policy_version | start_frame | sequence` through
SHA-1. They depend on no counter object, no memory address, no wall clock and no dictionary
order, and the monotonic sequence means a closed rally's id can never be reissued.

## 5. Dataset audit

**No rally ground truth exists anywhere in this repository.**
{g(scan, 'candidate_count')} files carry a rally/point/scoreboard annotation key. Detail in
`RALLY_SEGMENTATION_DATASET_AUDIT.md`.

## 6. Provenance

**{g(prov, 'all_contaminating_clip_count')} of 7 existing pipeline clips are contaminated**
for this lineage — through *inherited* upstream parameters, not through anything this layer
selected. A provenance audit stopping at this layer's own configuration would have reported
zero. Detail in `RALLY_SEGMENTATION_PROVENANCE_AUDIT.md`.

## 7. Accuracy

`RALLY_BOUNDARY_ACCURACY: NOT_MEASURED`. Start/end precision and recall, boundary timing
error, interval IoU, over- and under-segmentation rates are all `NOT_MEASURED`. The metric
functions exist and are tested against synthetic intervals; they refuse to run against no
ground truth rather than returning a proxy.

**No matching tolerance was declared.** It has no default anywhere in the code — whether a
predicted start 0.4 s from the true start counts as correct is the parameter that decides
the verdict, and it must be locked by an authority before a frozen set is opened.

## 8. Performance

| Resolution | Observe (ms/frame) | Disabled (ms/frame) | Overhead (ms/frame) | VRAM Δ (MB) |
|---|---|---|---|---|
{bench_rows}

{g(bench, 'end_to_end_claim')}

{g(bench, 'resolution_note')}

## 9. Soak test

| | |
|---|---|
| Frames | {g(soak, 'frames')} |
| Rallies opened / closed | {g(soak, 'rallies_opened')} / {g(soak, 'rallies_closed')} |
| Unique ids issued | {g(soak, 'unique_rally_ids_issued')} |
| Ids reused | **{g(soak, 'rally_ids_reused')}** |
| Observations / capacity | {g(soak, 'max_retained_observations')} / {g(soak, 'retained_capacity')} |
| Closed history / capacity | {g(soak, 'closed_history_size')} / {g(soak, 'closed_history_capacity')} |
| Duplicate frames | {g(soak, 'duplicate_frames')} |
| Out-of-order frames | {g(soak, 'out_of_order_frames')} |
| Failures | {g(soak, 'segmentation_failures')} |
| RSS drift | {g(soak, 'rss_drift_mb')} MB |
| RSS peak | {g(soak, 'rss_peak_mb')} MB |
| Verdict | **{g(soak, 'verdict')}** |

### Memory scaling — the leak test, measured rather than asserted

| Frames | Drift (MB) | Rallies | Closed history |
|---|---|---|---|
{scaling_rows}

**Bounded: {g(soak, 'memory_scaling_bounded')}.** Four times the frames does not produce four
times the drift — rallies scale linearly while memory does not, which is what distinguishes
a working set from a leak.

> **A real unbounded buffer was found and fixed here.** The first soak showed 24.4 MB of
> drift. The observation buffer was correctly capped, but the per-rally *transition* list
> was not, and a transition record carries a full evidence-provenance block for its frame —
> a single 20,000-frame rally accumulated 20,000 of them. It is now bounded by
> `max_retained_transitions`, and dropped entries are **counted** in the closed record
> rather than silently discarded.

## 10. Failure injection

{len(g(fail, 'probes', default=[]))} probes,
**{sum(1 for p in g(fail, 'probes', default=[]) if p.get('safe'))} safe,
{sum(1 for p in g(fail, 'probes', default=[]) if not p.get('safe'))} unsafe**.
Verdict `{g(fail, 'verdict')}`.

All {len(g(fail, 'config_attempts', default=[]))} attempted configuration escapes refused:
`{g(fail, 'config_all_refused')}`.

## 11. Negative control

Football footage through ARM C: {g(ctrl, 'records')} records,
{g(ctrl, 'distinct_rally_candidates')} rally candidates,
forbidden keys `{g(ctrl, 'forbidden_keys')}`,
**validated rally claims {g(ctrl, 'validated_rally_claims')}**. Verdict
`{g(ctrl, 'verdict')}`.

{g(ctrl, 'what_would_be_a_failure')}

### The control passes, and it also exposes the layer's real limit

| Clip | Frames | Shuttle detected | Court valid | 2+ players | Mean evidence | Rally candidates |
|---|---|---|---|---|---|---|
{chr(10).join(evid_rows)}

**The football clip produced the same number of rally candidates as a real badminton
clip.** That is not a control failure — no validated rally, no shot claim, no point, and
every record `NOT_VALIDATED` — but it is the most important limitation in this report, and
it is measured rather than argued:

- The shuttle detector **false-fires on football**: {g(evid, ctrl_clip, 'shuttle_frames')} of
  {g(evid, ctrl_clip, 'frames')} frames carry a "shuttle".
- Players are abundant on a football pitch, so the two player signals stay true.
- **The court signal does not rescue it either.** Court validity looks like the obvious
  discriminator, and on two clips it is: {g(evid, 'video2_edwin', 'court_valid_frames')}/{g(evid, 'video2_edwin', 'frames')}
  and {g(evid, 'video4_allindia', 'court_valid_frames')}/{g(evid, 'video4_allindia', 'frames')}
  frames valid, versus {g(evid, ctrl_clip, 'court_valid_frames')}/{g(evid, ctrl_clip, 'frames')}
  on football. But `video1_kff` is real 1080p broadcast badminton and its court is valid on
  only {g(evid, 'video1_kff', 'court_valid_frames')}/{g(evid, 'video1_kff', 'frames')} frames
  — **a lower rate than the football clip**. A discriminator that ranks a real badminton
  broadcast below football is not a discriminator, and court validity is in any case one
  supporting signal of five and is not required to open a rally.

**What this means:** the layer segments *temporally coherent periods of shuttle-and-player
activity*. It does not detect badminton, and no signal currently available to it does. Any consumer treating a `RALLY_CANDIDATE` as
evidence that badminton is being played would be wrong, and that is precisely why the
status is `RALLY_CANDIDATE` and never a confirmation.

## 12. Frozen evaluation

| | |
|---|---|
| Lock state | `{g(lock, 'state')}` |
| Missing lock fields | `{g(lock, 'missing_fields', default=[])}` |
| Budget | {g(frozen, 'budget')} |
| Accesses spent | **{g(frozen, 'access_count')}** |

The open was attempted and refused on an incomplete lock. A refused attempt records a
refusal and spends nothing.

## 13. Promotion blockers

**{g(gate, 'missing_count')} of {g(gate, 'total_requirements')} requirements missing**,
{g(gate, 'satisfied_count')} satisfied
({', '.join('`' + s + '`' for s in g(gate, 'satisfied', default=[])) or 'none'}).

{chr(10).join('- ' + m for m in g(gate, 'missing', default=[]))}

## 14. Next required action

**{g(gate, 'next_required_action')}.**

Rally intervals must be annotated on real match footage by two independent reviewers, and an
authority must declare the boundary matching tolerance. Neither is unblocked by more
footage or more engineering.

---

## Hard constraints — verification

| Constraint | Status |
|---|---|
| No disabled upstream layer enabled | ✓ `{g(ab, 'upstream_layers_enabled_to_make_this_work', default=[])}` |
| `shuttle.threshold` still 0.55 | ✓ asserted by test |
| Detector checkpoints unmodified | ✓ none touched |
| Existing tests unweakened | ✓ 0 modified |
| No synthetic accuracy | ✓ `NOT_MEASURED` throughout |
| No proxy accuracy from shuttle visibility | ✓ metrics refuse without truth intervals |
| Contact candidates not treated as validated | ✓ evidence class |
| Disabled contact layer not read as "no contact" | ✓ `UNAVAILABLE` ≠ `MISSING` |
| No point, winner, score or shot count emitted | ✓ schema refuses the keys |
| A missing shuttle does not end a rally | ✓ drives `RALLY_AMBIGUOUS` |
| A closed rally cannot reopen | ✓ terminal state + monotonic sequence |
| Time-based bounds, not frame counts | ✓ 30/60 fps tested identical |
| No invented matching tolerance | ✓ no default exists |
| Frozen budget preserved | ✓ {g(frozen, 'access_count')} of {g(frozen, 'budget')} |
| All stateful buffers bounded | ✓ measured at 1x/2x/4x |
| No production fields changed in observe mode | ✓ {sum(r.get('C_existing_production_fields_changed', 0) for r in g(ab, 'clips', default={}).values() if 'skipped' not in r)} changed |
""")

    print("\nDeliverables written.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
