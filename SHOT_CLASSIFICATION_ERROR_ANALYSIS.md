# Shot Classification Error Analysis

**Accuracy errors:** `NOT_MEASURED` — no ground truth exists, so no misclassification can be
counted. This document analyses **refusals and degradations**, which is what the layer
actually produces.

---

## 1. What was observed on real footage

ARM C over 4 clip(s), across two arm pairs:

| Record status | Count |
|---|---|
| `UNAVAILABLE` | 1200 |

**Every record is UNAVAILABLE.** Contact event segmentation ships disabled, so no `contact_event` key reaches the classifier and there is nothing to classify. That is the correct answer for the shipped configuration, and **no upstream layer was enabled to raise coverage.** Real classification behaviour is exercised only through the harness, which supplies the event directly.

## 2. Failure-injection outcomes

21 probes, 21 safe,
0 unsafe.

| Resulting status | Probes |
|---|---|
| `AMBIGUOUS` | 1 |
| `CANDIDATE` | 4 |
| `REJECTED` | 3 |
| `UNAVAILABLE` | 13 |

### Every probe

| Probe | Status | Specific reason |
|---|---|---|
| missing contact event | `UNAVAILABLE` | `NO_EVENT_RECORD_TO_CLASSIFY` |
| contact candidate not an event candidate | `UNAVAILABLE` | `NO_VALIDATED_CONTACT_EVENT` |
| event with no id | `UNAVAILABLE` | `EVENT_RECORD_CARRIES_NO_EVENT_ID` |
| invalid provenance digest | `REJECTED` | `MODEL_CONFIG_DIGEST_MISMATCH` |
| missing provenance digest | `REJECTED` | `MODEL_PROVENANCE_DIGEST_IS_MISSING` |
| duplicate event id | `REJECTED` | `EVENT_ID_ALREADY_CLASSIFIED_IN_THIS_VIDEO` |
| stale event beyond retention | `CANDIDATE` |  |
| mismatched feature event id | `UNAVAILABLE` | `COURT_IS_NOT_VALID_SO_COURT_DEPENDENT_FEATURES_ARE_UNAVAILABLE`, `FEATURE_CONTRACT_VIOLATED` |
| invalid court metrics | `UNAVAILABLE` | `FEATURE_CONTRACT_VIOLATED` |
| missing shuttle trajectory | `CANDIDATE` |  |
| missing racket | `CANDIDATE` |  |
| multiple plausible labels / exact tie | `AMBIGUOUS` | `SCORES_TIED_WITHIN_EPSILON_SO_NO_TOP_CANDIDATE_WAS_CHOSEN` |
| NaN feature | `UNAVAILABLE` | `A_FEATURE_VALUE_WAS_NOT_FINITE`, `COURT_IS_NOT_VALID_SO_COURT_DEPENDENT_FEATURES_ARE_UNAVAILABLE` |
| Infinity feature | `UNAVAILABLE` | `A_FEATURE_VALUE_WAS_NOT_FINITE`, `COURT_IS_NOT_VALID_SO_COURT_DEPENDENT_FEATURES_ARE_UNAVAILABLE` |
| unsupported taxonomy version | `UNAVAILABLE` | `SHOT_CLASSIFICATION_DISABLED` |
| model emits an inactive shot label | `UNAVAILABLE` | `SHOT_CLASSIFICATION_COMPONENT_FAILED` |
| model emits a blocked side label | `UNAVAILABLE` | `SHOT_CLASSIFICATION_COMPONENT_FAILED` |
| model raises | `UNAVAILABLE` | `SHOT_CLASSIFICATION_COMPONENT_FAILED` |
| NOT_VALIDATED attribution | `CANDIDATE` |  |
| disabled upstream: no feature record | `UNAVAILABLE` | `NO_SHOT_FEATURE_RECORD_ATTACHED_TO_THIS_EVENT` |
| production contract on real evidence | `UNAVAILABLE` | `NO_VALIDATED_CONTACT_EVENT` |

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
