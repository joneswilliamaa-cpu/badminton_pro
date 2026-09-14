# ATTRIBUTION SPLIT AUDIT

**SPLIT_STATUS: REFUSED_SELECTION_CONTAMINATION**

No `ATTRIBUTION_SPLIT_MANIFEST.json` was written. A manifest naming a frozen split that does not validly exist would make every later number look supported by held-out evidence. The refusal artefact is `ATTRIBUTION_FROZEN_SPLIT_REFUSAL.json`.

## Structural checks

| requirement | required | result | why it matters |
|---|---|---|---|
| `minimum_frozen_eligible_badminton_clips` | 2 | **FAIL** | one clip is one observation. A frozen result from a single clip cannot separate the system's behaviour from that clip's conditions, so no generalization claim is available from it at any accuracy level. |
| `at_least_one_clip_free_of_selection_history` | true | **FAIL** | a clip that helped choose any parameter reaching attribution reports the selection back to itself. |
| `negative_control_excluded_from_badminton_diversity` | true | **PASS** | a football clip cannot contain a badminton contact; counting it would satisfy the clip minimum without satisfying its purpose. |
| `settled_labels_exist` | 1 | **PASS** | a frozen split without an answer key cannot be scored. |

## Composition

- DEVELOPMENT: `night_portrait`, `video1_kff`, `video2_edwin`, `video3_usopen`, `video4_allindia`, `video5_lindan`
- VALIDATION: — none available
- FROZEN_TEST: — **refused**
- NEGATIVE_CONTROL: `video21_amateur`

## The negative control question, settled

`video21_amateur` is a football screen recording. It may sit in a frozen split as a **robustness control** and it may test false-attribution and rejection behaviour, but it contains no badminton contact and therefore **never counts toward badminton frozen diversity**. `counts_toward_badminton_diversity` is false for it, and a test pins that.

This also settles the open question left by the contact corpus registry, which listed three frozen-eligible clips including this one. For the attribution lineage the answer is unambiguous: it is a control, not diversity.

## What a valid frozen split would need

1. At least two badminton clips that are **absent from the transitive provenance of every parameter reaching attribution**. Today: zero.
2. Each carrying at least two physical events.
3. No prior publication of this layer's measured behaviour on them.
4. Settled labels produced before the split is scored.

Requirement 1 cannot be met by re-partitioning what is here. It needs footage this repository does not contain.
