# Hybrid identity: doubles calibration and footage collection

**Status: BLOCKED. No new footage was collected.**

- **Why:** collecting doubles matches is a physical and legal action this work cannot take. The local candidates are licence-blocked or need rights review, and the registries hold 0 footage declarations and 0 first-party consents.
- **What follows:** automatic crossing resolution stays **disabled** by its pre-registered rule.
- **What this report fixes, before any collection:** what to collect, how much, and what "pass" means. The calibration rules are preserved unchanged.

## 1. Where calibration stands [MEASURED]

**The pre-registration.** `outputs/hybrid_identity/resolution/PREREGISTRATION.json` (sha256 `60103212…`) was written before any calibration. It fixes:

- the channels;
- the antisymmetric logistic fit on label-free CONTINUE anchors and their mirrors;
- the threshold rule: the smallest t with mirrored false-SAME ≤ 0.005 and a one-sided 95 % Clopper–Pearson bound ≤ 0.02, on the FIT groups;
- the enable conditions: on every held-out fold, false-SAME ≤ 0.01 with its bound ≤ 0.03; 0 model-labelled swaps decided SAME; and the anchor truth check.

The only later amendment (`PREREGISTRATION_AMENDMENTS.json`) concerns the `decide()` routing.

**The result.** `crossing_calibration.json` records `evidence_resolution_enabled: false`.

| clip | group | crossing events | label-free anchors |
|---|---|---|---|
| upload_85833c4c32 | COMP | 22 | 6 |
| heldout_compilation_560 | COMP | 48 | 2 |
| v4_dev_compilation_120 | COMP | 48 | 0 |
| heldout_ashith_1000 | ASHITH | 56 | 2 |
| v4_val_ashith_140 | ASHITH | 46 | 1 |
| upload_acde4ff912 | ACDE | 1 | 2 |
| singles (2 clips) | — | 3 | 0 |
| **total (doubles)** | | **221** | **13** |

- Both held-out folds fail with "no threshold met the rule on the fit groups": 5 and 8 fit anchors, 0 evaluable.
- The anchor truth check passes: 24 tracks, 0 changed person (model-made labels).

**[INFERRED from the measured yield]:**

- about 14 minutes of doubles footage gave 221 crossing events (about 15.6/min) and 13 anchors (about 0.9/min);
- anchors are rare because they need clean windows, clearance from other crossings and spacing.

## 2. What the rule needs: sample sizes, computed from the rule itself [INFERRED]

**Fit side.** With 0 observed false-SAME among n mirrored anchors, the one-sided 95 % Clopper–Pearson upper bound is 1 − 0.05^(1/n).

- A bound ≤ 0.02 needs **n ≥ 149** anchors in the fit groups.

**Held-out side.** A bound ≤ 0.03 needs **n ≥ 99** anchors in each held-out fold.

**Both folds together.** Each of the two folds fits on one side and evaluates on the other, so each side must reach 149 anchors. That is **≥ 298 anchors** in total.

**Footage this implies.**

- At the measured yield of about 0.9 anchors per minute, that is roughly **5.5 hours of doubles footage**.
- This is an estimate. The yield depends on camera, crowding and how often players cross.

## 3. The collection plan, declared before any collection

| item | requirement | why |
|---|---|---|
| sampling unit | a crossing event between two players of the SAME team (`X<a>-<b>@…`, same half); continuity units for the questions | the failure being calibrated is the same-team swap/merge |
| independence unit | the **teammate pair** (two specific people); matches and sources for grouping | false-SAME risk is driven by how alike two particular teammates look (`HYBRID_RESOLUTION_AUDIT.md` §4) |
| anchors | ≥ 149 per calibration side, ≥ 298 in total (§2) | the pre-registered threshold and enable rules |
| teammate pairs | **≥ 30 distinct pairs**, ≥ 10 of them same-kit (identical shirts) | with 0 of k pairs failing, about 3/k bounds the share of pairs the rule fails on (0.10 at k = 30) |
| matches / sources | ≥ 6 matches from ≥ 4 independent sources (different events or recordings) | a fold must not be one match |
| diversity | near and far halves; at least 2 camera set-ups (broadcast-high, side or club camera); men's, women's and mixed doubles; daylight and indoor lighting | the evidence channels (size, torso, shoes, motion) depend on view and kit |
| final test (separate) | whole sources never used for calibration or development; ≥ 300 same-team crossing events and ≥ 30 **human-verified** swaps | 0 false merges in 300 opportunities bounds the rate at ≤ 1 % (95 %); 30 swaps let swap recall be estimated with a usable interval |
| labels | calibration stays label-free (anchors), as pre-registered; the anchor truth check and the final test use HUMAN ground truth (`HYBRID_IDENTITY_HUMAN_GROUND_TRUTH.md`) | model-made labels never decide release |
| acceptance | the pre-registered enable conditions, unchanged; then gates R19–R21 and R13 on the final test | no rule is relaxed to fit the footage |

**Rights and consent come before footage enters the repository.** The owner records, for each source:

- a `footage_rights_declaration.json` entry (`rights_basis`, for example SELF_RECORDED_OWN_EQUIPMENT);
- a `first_party_recording_consent.json` entry for every depicted player.

Downloaded broadcast footage is not acceptable: `DOWNLOADED_FROM_YOUTUBE` is an explicitly refused basis.

## 4. Footage inventory [MEASURED from the registries]

| source | format | used by identity work? | rights | usable now? |
|---|---|---|---|---|
| video_1_kff_singapore: Rankireddy/Shetty vs Lee/Yang (BWF TV) | men's doubles | no | **LICENSE_BLOCKED** | no |
| video_2_yonex_us_open: Su Li Yang vs Kidambi Srikanth (BWF TV) | singles | no | LICENSE_BLOCKED | no |
| video_3_ashith_amrutha (ace52375) | mixed doubles | yes (ASHITH: consumed) | NEEDS_HUMAN_RIGHTS_REVIEW | no: not independent |
| video_4_akshan_shetty (f274affa) | doubles compilation | yes (COMP: development) | NEEDS_HUMAN_RIGHTS_REVIEW | no: not independent |
| video_5_videoplayback (5232bc4e) | unknown, 47 min, 1080p | no | NEEDS_HUMAN_RIGHTS_REVIEW | only after a rights review and consent, and only if it is doubles |
| first-party recordings | — | — | 0 declarations, 0 consents | none exist |

**Collection is the owner's action:**

1. Record or obtain doubles matches with the players' consent.
2. Declare them in the two registries.
3. Run perception.
4. Assign whole sources to CALIBRATION or FINAL before anyone looks at them.

Then the existing scripts apply unchanged: `scripts/hybrid_crossing_calibration.py` and `scripts/hybrid_resolution_ablation.py`.

**Gate effect:** R19 stays BLOCKED. Crossing resolution stays `enabled: false` in `config/hybrid_identity.yaml`.
