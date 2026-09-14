# Shot Classification Promotion Policy

**Gate version:** `shot_promotion_gate/1`
**Current decision:** `REFUSED`
**Frozen evaluation access count:** 0 (never opened, and cannot be opened)

---

## 1. The three decisions, and why they are not interchangeable

| Decision | Means |
|---|---|
| `REFUSED` | A prerequisite is missing. **Nothing was measured, so nothing failed.** |
| `NOT_PROMOTED` | Everything was in place, a valid frozen evaluation ran once, and the model missed a criterion declared *before* that evaluation. |
| `PROMOTED` | Everything was in place and every predeclared criterion was met. |

Reporting `NOT_PROMOTED` today would be a claim about the model's *performance*. No
performance was measured. The distinction is enforced in code: `promotion_gate` returns
`REFUSED` whenever any requirement is missing and carries a `why_not_NOT_PROMOTED` field
explaining the difference, and it cannot return `NOT_PROMOTED` without a supplied frozen
measurement.

All three states are reachable — a test drives the gate to each one on fixtures, because a
gate that can only refuse proves nothing by refusing.

---

## 2. The eighteen requirements

| # | Requirement | Status | What is missing |
|---|---|---|---|
| 1 | Approved shot taxonomy | **MISSING** | The taxonomy exists and is versioned; no authority has approved activating any class label. |
| 2 | Approved promotion policy | **MISSING** | This document is a draft. No owner has signed it. |
| 3 | Authoritative thresholds | **MISSING** | All null. No authority has set one, and none is invented. |
| 4 | Independent human ground truth | **MISSING** | Zero annotations exist. Labels found in a published corpus are clip-level, single-authority. |
| 5 | Inter-reviewer agreement | **MISSING** | Requires ≥2 independent human reviewers. There are 0. |
| 6 | Adjudication | **MISSING** | Nothing to adjudicate without disagreement to adjudicate. |
| 7 | Leakage-clean dataset | **MISSING** | Not established for a shot lineage. |
| 8 | Selection-provenance audit | **MISSING** | Not performed for a shot lineage. |
| 9 | Clip/session-disjoint development split | **MISSING** | Refused — one session holds 69.9% of the corpus. |
| 10 | Independent validation split | **MISSING** | Same blocker. |
| 11 | Frozen split independent of selection history | **MISSING** | Same blocker, plus the labels were visible in filenames throughout. |
| 12 | Frozen access count exactly one | **NOT REACHED** | Currently 0. Cannot be spent while 1–11 are missing. |
| 13 | Adequate sample size per class | **NOT_APPROVED** | No minimum declared. Two classes have ≤1 registered example. |
| 14 | Acceptable ambiguity rate | **MISSING** | No bound declared. |
| 15 | Acceptable unavailable rate | **MISSING** | No bound declared. |
| 16 | Per-class accuracy requirements | **MISSING** | No criterion declared. |
| 17 | Negative-control behaviour | **SATISFIED** | Football footage produces no shot label and no validated claim. |
| 18 | Upstream dependency requirements | **MISSING** | No validated contact event and no validated hitter exist. |

**Satisfied: 1 of 18.**

---

## 3. Thresholds

Every threshold is `null` with `authority_status: NOT_APPROVED`.

| Dimension | Threshold | Direction |
|---|---|---|
| `top_1_accuracy` | `null` | higher is better |
| `macro_f1` | `null` | higher is better |
| `min_per_class_recall` | `null` | higher is better |
| `min_per_class_precision` | `null` | higher is better |
| `max_ambiguity_rate` | `null` | lower is better |
| `max_unavailable_rate` | `null` | lower is better |
| `min_coverage` | `null` | higher is better |
| `min_events_per_class` | `null` | higher is better |
| `min_independent_sessions` | `null` | higher is better |
| `max_negative_control_shot_claims` | `0` | lower is better |

Only the last is set, because zero is not a tuned value — it is the definition of the
control passing.

### Where thresholds may not come from

- **Not** from the development metrics they will judge. A threshold derived from the
  distribution it evaluates is a description of that distribution, not a standard.
- **Not** from the frozen set, under any circumstance.
- **Not** from this implementation. Choosing the number that decides the outcome is the
  owner's decision.

If no authority exists for a threshold, it stays `null`, `authority_status` stays
`NOT_APPROVED`, and promotion refuses. There is no default and no override.

---

## 4. Frozen evaluation rules

1. The frozen split is opened **exactly once, ever**.
2. Opening increments the access record. A second evaluation is refused, not warned about.
3. There is no retry, no re-open, no reset, and no `force` argument anywhere in the gate.
4. Access is refused unless the integrity audit passes **and** the effective count is 0.
5. Where two access logs exist for one resource, the effective count is
   `max(log_A, log_B)` — never an average. Two logs for one budget would otherwise be two
   budgets, and disagreement between them is an integrity failure, not a rounding question.
6. Thresholds must be **locked before** the frozen set is opened. A lock records the input
   digests; if an input moves, the lock reports `INPUTS_MOVED` rather than silently
   validating something else.

The current count is **0** and this task did not open it. No shot frozen split exists to
open — `build_split_or_refuse` wrote a refusal artefact instead of a manifest, which is why
the budget is intact rather than merely unspent.

---

## 5. Statistical requirements

- Confidence intervals resample **clips or sessions**, never events and never frames.
  Events inside one clip share a rally, a player, a camera pose and a lighting rig;
  bootstrapping them as independent draws narrows the interval by roughly the square root of
  the events per clip and fabricates precision.
- With fewer than 10 independent units, the interval carries an explicit precision warning
  and no narrow reading of it is supported.
- Cohen's kappa is reported only when valid. With expected chance agreement above 0.9 — which
  the found corpus's class skew would produce — kappa is unstable and misleading, so it is
  withheld with the reason recorded rather than forced.
- Calibration metrics (Brier, ECE) are computed **only** if the score is declared calibrated
  as a probability. The current score is not; it is a coverage ranking, and running it
  through a Brier score would give a ranking device the units of a probability.

---

## 6. Upstream dependency requirements

The classifier cannot be promoted above the evidence it consumes.

| Dependency | Required rung | Actual rung |
|---|---|---|
| Contact event | `VALIDATED_CONTACT_EVENT` | `CONTACT_EVENT_CANDIDATE` |
| Hitter identity | `VALIDATED_HITTER` | `ATTRIBUTED` (accuracy NOT_MEASURED) |
| Shot features | measured geometry | measured geometry ✓ |

**A promoted shot classifier over an unvalidated contact layer would attribute a shot type
to an event that may not have happened.** This requirement cannot be satisfied by any amount
of shot annotation; it needs the contact and attribution layers to be promoted first, in
that order.

---

## 7. What would change the decision

In dependency order:

1. Promote contact event detection and temporal segmentation (validated contact events).
2. Promote player–racket and contact-event attribution (validated hitter).
3. An owner resolves the `DEFENCE` axis conflict and the side-collapse question.
4. Acquire or annotate an **event-level** shot corpus, session-diverse, with ≥2 independent
   human reviewers.
5. Measure agreement; adjudicate disagreements without overwriting.
6. Build session-disjoint development / validation / frozen splits, frozen registered before
   inspection.
7. An authority sets all ten thresholds.
8. Lock the policy and the input digests.
9. Open the frozen evaluation once.

Steps 1 and 2 are not shortcuts around 4–9; they are prerequisites to them.

---

## 8. What this policy does not permit

- Promoting because the layer is well engineered. Structural safety is not accuracy.
- Promoting because the negative control passed. One satisfied requirement of eighteen.
- Deriving a threshold from the data it will judge.
- Re-partitioning inspected clips into a "frozen" split.
- Reporting `NOT_PROMOTED` in place of `REFUSED` to make the result look measured.
- Any `force`, `override`, `bypass`, `ignore_failure` or `promote_anyway` flag. None exists
  in the code, and a test asserts none appears.
