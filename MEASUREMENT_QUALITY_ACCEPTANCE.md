# Measurement Quality, Comparability & Quality-Aware Analytics — Acceptance

```
MEASUREMENT QUALITY:              IMPLEMENTED
COMPARABILITY ENGINE:             IMPLEMENTED
QUALITY-AWARE CHARTS:             IMPLEMENTED
QUALITY-AWARE DETERMINISTIC REPORTS: IMPLEMENTED

POLICY STATUS:                    NOT_LOCKED
THRESHOLD AUTHORITY:              NOT_SET
VALIDATION STATUS:                NOT_VALIDATED

TESTS:
  existing: 2745
  new:        51
  total:    2796
  failures:    0

Production files modified:  3
Analytics values modified:  0
Evidence values modified:   0
Pipeline modules modified:  0
Existing tests modified:    0
```

---

## The headline: the system will not classify, and that is the implementation

Every threshold in `configs/measurement_quality_config.yaml` is `null`. **19 thresholds
are unset**, no authority is named, and no version is recorded — so the shipped state is:

```
policy_status : POLICY_NOT_LOCKED
mode          : DIAGNOSTIC_ONLY
```

The §1 example output showing `"quality": "LOW"` is **unreachable in production**. That
is not an omission; it is what §13 asks for. A threshold chosen by looking at this
pipeline's own output would be fitted to the data it is meant to judge, and the resulting
label would mean only that the system agrees with itself.

The classifier is fully built and tested — HIGH, MODERATE, LOW, INSUFFICIENT,
NOT_AVAILABLE all work — but only against an **explicitly synthetic locked policy** in
the test fixture, never against the shipped config, and the fixture says so in its
authority field.

## What runs regardless of policy

Diagnostics are always computed and always carry evidence: tracking duration, frames
observed, detection availability, visibility, pose availability, predicted-frame share,
track fragments. Withholding the label is not the same as withholding the data.

## The distinction that decides everything else

Two kinds of comparability answer, and only one needs a policy:

| Case | Answer | Needs a threshold? |
|---|---|---|
| One side missing | `NOT_COMPARABLE` | **No** — there is nothing to compare |
| Both missing | `NOT_COMPARABLE` | **No** |
| Court geometry known-failed | `NOT_COMPARABLE` | **No** |
| Both measured, conditions differ | `POLICY_NOT_LOCKED` | **Yes** — withheld |

Refusing the impossible comparison is always right. Calling a *possible* one unreliable
is a judgement that needs an owner, so it is withheld with every measured difference
attached — ratios and gaps shown, verdict absent.

## Live output (real data, 5 tracks)

```
Comparison status: NOT COMPARABLE. Movement Distance is not available for Track 1.

Comparison status: not classified. Both values are measured, but no approved
policy exists to decide whether the observation conditions were similar enough
to compare them.
```

Ranking, gated by comparability rather than availability:

```
The system cannot determine which track recorded the most movement distance
because the measurements are not comparable across all selected tracks.
```

Subset ranking, only when explicitly requested (§11):

```
Among the compared tracks, Track 6 recorded the largest measured movement
distance at 19.43 m.
This ranking includes only tracks with available measurements and does not
represent overall player performance.
Excluded: Track 1, Track 4.
```

## Two defects found while building

**1. "Highest measured speed" answered with distance.** The metric hint required
`"highest speed"` adjacent, so *"which track has the highest measured speed"* fell back to
movement distance — answering a speed question with a distance, which reads perfectly
well and is wrong. Speed is now resolved by token, with the explicit metric name beating
the superlative: *"highest **average** speed"* resolves to average speed, not maximum.

**2. Court geometry conflated "unknown" with "failed".** The inference read *no coverage
cell at all* the same as *coverage measured and failed*, manufacturing a defect out of an
absence. It is now three-state (`available` True / False / None with a `known` flag), and
only a **known** failure downgrades a metric or blocks a comparison.

## Authority

`quality_service.policy_state()` reuses `src/eval/threshold_authority.check_authority`
rather than reimplementing it, so the existing refusal of `claude`, `ai`, `model`, `llm`
and `system` applies here. Verified by test: a policy naming *"Claude"*, *"an AI
assistant"*, *"the model"* or *"automated system"* as authority does **not** lock.

The layer that judges reliability must not be allowed to authorise its own thresholds.

## Four properties, kept apart

| Property | Meaning |
|---|---|
| MEASURED | The pipeline computed a value |
| MEASUREMENT QUALITY | How well the pipeline was able to observe it |
| COMPARABLE | Whether two values satisfy the comparison rules |
| VALIDATED | Whether it was checked against independent ground truth |

Shown side by side at the top of the Measurement Quality page, with the rule stated:
**high measurement quality is not validation; comparable is not correct; measured is not
accurate.**

## Quality describes the measurement, never the player

Every record carries `describes: MEASUREMENT_NOT_PLAYER`. Every status meaning is checked
by test to contain no reference to a player. "Low measurement quality" means the pipeline
saw someone briefly and partly — there is no field in the layer that could carry a claim
about how they played.

## Determinism (§19)

10 identical runs of quality, comparability and report text each produce **one distinct
output**. Ranking order is stable across 10 runs.

## Isolation (§17)

Verified by test: the quality modules import no pipeline component, no `torch`, no
`cv2`, no `ultralytics`. Reading quality does not mutate the evidence bundle — asserted by
digesting a real bundle before and after `track_quality`, `compare_all` and
`quality_table`.

Production files modified: `narration_service.py` (routing), `interactive_charts.py`
(quality-aware bar), `report_service/__init__.py` (exports). Nothing else.

## Limitations and blockers

- **No quality classification is available, and none can be until a human declares
  thresholds.** This is the intended state, not a bug. The blocker is a policy decision,
  not code.
- **Court geometry is inferred, not read.** The pipeline emits no calibration status, so
  availability is inferred from whether a court-relative coverage value exists. Labelled
  as an inference everywhere it appears.
- **`CONFLICTED` is handled but never produced** by the current pipeline; tested against
  synthetic input only.
- **Sample-count and position-count conditions are declared in config but not yet wired**
  into the comparability check — the thresholds are null, so nothing depends on them
  today, but they are structure rather than behaviour at present.
- **Nothing anywhere is VALIDATED.** No validation against declared criteria has run, so
  none is claimed.
