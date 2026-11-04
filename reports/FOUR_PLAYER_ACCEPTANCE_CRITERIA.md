# Four-player perception and pipeline: acceptance criteria (proposal)

**Version:** 1 (2026-10-21). **Status: PROPOSAL for the owner. Not project policy, and not a gate change.**

- Nothing in this document is enforced, and no configuration was edited.
- Every threshold marked **[R] SUGGESTION** is a starting point for the owner to accept, change or reject.
- Evidence labels are as in `FOUR_PLAYER_OWNER_DECISIONS.md`: **[V]** verified, **[H]** historical, **[R]** recommendation, **[D]** decision pending.

**Who decides:**
- `PROJECT_OWNER` records acceptance values (`acceptance_criteria.record_owner_values` for stroke criteria; the contact-criteria change log for contact).
- A `STROKE_REQUIREMENTS_APPROVE` holder freezes them before any held-out label exists (`heldout_freeze.py`).

**Why three layers are measured separately.** A four-player stroke label is only as good as its contact (when) and its hitter (who). The stroke classifier itself is specified in `config/stroke_acceptance_criteria.proposed.json`: per-class recall floor and abstention ceiling, both still unset by the owner [V].

---

## 0. What has been measured so far, with exact definitions

| figure | value | definition and denominator | caveats |
|---|---|---|---|
| **contact recall (doubles)** | **0.5583** (158 / 283; 95% CI 0.500–0.615) | production contact detector, split `FINAL_TEST`, source `DOUBLES`. **30 scored units** (rallies) holding 283 reference contacts. A match is one-to-one, greedy by smallest time difference, within 166.7 ms (5 frames at 30 fps), on the clip's own timebase [V, `outputs/contact_stroke/eval/final_results.json`, measured 2026-10-10; matching rules from `contact_evaluation_plan.v1.json`] | the 30 units are **BFMD doubles** rallies (`data_usage_registry.jsonl`: 30 `BFMD_DOUBLES` units in `CONSUMED_FINAL_TEST`) [V]. Their reference contacts come from BFMD's hit annotations. 25 units were excluded (22 clock mismatch, 3 unobservable). **This test is consumed and must not be reused for acceptance** |
| contact precision (doubles) | 0.7315 (158 / 216; CI 0.669–0.786) | same run. Scope: detections inside `EXHAUSTIVE` and `PRE_SERVE` units only (positives-only regions cannot show a false contact) [V] | as above |
| false contacts | 58; **14.8 per minute** (CI 11.3–19.2) over 3.911 scored minutes | same run [V] | as above |
| serve contact recall | 0.4333 (13 / 30) | same run, role `SERVE` [V] | small n |
| timing error | median absolute 1 frame; mean 1.557 frames; p90 100 ms; 91.1% within 100 ms | over the 158 matched contacts [V] | conditional on a match |
| latency / memory | 1.27 ms per frame; process RSS 968 MB; GPU peak 53.5 MB | **detector + candidate layer only, over stored perception; perception itself not included** [V] | the whole pipeline ran at a median 0.078 s of video per second of wall clock, about 13 minutes per minute of video [H, `reports/PRODUCTION_READINESS_REPORT.md`] |
| **hitter-attribution coverage (doubles)** | **0.072** (10 / 139) | "known-player coverage": the share of contacts given a track. **21 development doubles rallies**, per-shot court, measured 2026-10-10 [H, `reports/DOUBLES_PLAYER_ATTRIBUTION_IMPLEMENTATION.md` §3] | **The denominator is not fully specified:** the table says "contacts attributed 10 / 139" without stating whether the 139 are reference contacts or detected candidates. The 21 rallies are the `BFMD_DOUBLES` development units in the usage registry [V]. Measured **before** the motion-agreement rule was added, so "likely lower now" [H, `DOUBLES_STROKE_CLASSIFICATION.md` row 3] |
| hitter-attribution accuracy | **NOT MEASURED** | no reference hitter labels exist [V] | — |
| stroke accuracy on doubles | **NOT MEASURED** | no authorised labels; no doubles classifier [V] | — |

**Both doubles figures come from BFMD doubles footage,** which is `LICENSE_BLOCKED` and research-only. They describe the software on research footage. They are not acceptance evidence, and they say nothing about first-party footage.

---

## 1. Contact detection

### 1.1 Measurements (all against human-verified contacts: two passes and adjudication, ±5 frames)

| measurement | how |
|---|---|
| precision, recall, F1 | one-to-one matching within 166.7 ms on the clip timebase (the existing matcher). Report the **clip-level (or match-level) 95% interval**, not only the point estimate |
| timing error | signed and absolute error, in frames at the clip rate **and** in ms; median and p90; share within 33 / 67 / 100 / 167 ms |
| false contacts | per scored minute **and** per rally; by kind (at bounce, at net hit, near a true contact, unexplained); only in exhaustively labelled regions |
| missed contacts | by role (serve, rally shot) |
| strata | camera view and court fit; camera cut in window; occlusion at contact; players in frame (3–4, ≥ 5); shuttle detections near contact (0–3, 4–8, ≥ 9); wrist visibility; front / rear court; doubles / singles |

### 1.2 Criteria (existing proposal, unchanged)

These are already **proposed** in the protected record `CONTACT_GROUND_TRUTH_FINAL.json` and pre-registered in `outputs/contact_stroke/next_eval/contact_evaluation_plan.v1.json` (`PRE_REGISTERED_NOT_RUN`) [V].

| criterion | proposed bar |
|---|---|
| event precision | ≥ 0.80 on the **lower** bound of the clip-level 95% interval |
| event recall | ≥ 0.70 on the lower bound |
| false contacts | ≤ 2.0 per minute |
| missed-contact rate | ≤ 0.30 |
| timing | median absolute error ≤ 2 frames; p90 ≤ 5 frames |
| generalisation | at least 3 clips in the frozen test; no clip > 50% of contact labels |
| ambiguity | predicted-ambiguous share ≤ 0.40; 0 forced decisions on uncertain truth |
| dataset minimum | 60 contact + 60 no-contact labels, 4 clips, 2 independent reviewers, adjudication complete |
| hard rule | a strong point estimate from a tiny test never promotes; the **interval** must clear the bar |

**They change only through an owner-approved entry in `config/contact_acceptance_policy_changes.json`** (none exists). The release gate also needs `config/contact_acceptance_criteria_authorisation.json` (absent) [V]. This package changes neither.

**On the consumed BFMD test, today's detector would not meet these bars** (recall 0.558, precision 0.732, 14.8 false contacts per minute) [V].

### 1.3 [R] SUGGESTION for the pilot stage

- **Contact acceptance is not a precondition for building the event dataset.** Human-marked contacts are the ground truth for labelling and for training the stroke classifier. The detector's acceptance matters for **end-to-end deployment**, not for annotation.
- The owner should decide whether to adopt §1.2 as-is for first-party doubles, or record a **doubles-specific** change. One option is a separate serve-recall floor, since serves are 10.9% of S² shots and serve recall was 0.43.
- Pilot (100–200 events): report every §1.1 measurement on first-party footage as **diagnostic only**, with no pass / fail. A pilot is too small for the dataset minimum's clip and interval rules.

---

## 2. Hitter attribution

### 2.1 Measurements (on human-verified contacts that carry a human-verified hitter)

| measurement | definition |
|---|---|
| **coverage** | attributed contacts ÷ all reference contacts with a known hitter. UNKNOWN counts as not attributed. **Always reported next to accuracy, never merged with it** |
| **accuracy on attributed** | correct ÷ attributed |
| **accuracy, UNKNOWN counted wrong** | correct ÷ all reference contacts with a known hitter (the existing two-form definition [V, `DOUBLES_PLAYER_ATTRIBUTION_IMPLEMENTATION.md` §2]) |
| **four-player confusion matrix** | true slot A–D × predicted A–D + UNKNOWN; per match (slots are match-local) |
| partner-swap rate | wrong-but-same-team ÷ attributed (the dominant doubles error) |
| strata | overlap at contact; player crossing within ±0.5 s; uncertain or recently switched track identity; same kit; front / rear; near / far half; validated court vs court-free |
| UNKNOWN reasons | counts per reason (e.g. overlap at contact, no player within reach, side conflict, no observed shuttle) |

### 2.2 [R] SUGGESTION: pilot thresholds (none exists in the project today)

| criterion | suggested pilot bar | why (reasoning, not evidence) |
|---|---|---|
| accuracy on attributed | ≥ 0.90, lower 95% bound ≥ 0.85 | a wrong hitter puts a correct stroke on the wrong player; errors should be rare when a hitter is given |
| partner-swap rate | ≤ 0.05 | swaps are invisible to stroke metrics and hurt player analytics most |
| coverage | ≥ 0.60 for the first pilot; target ≥ 0.80 before deployment | coverage today is about 0.07 [H]; abstaining is safer than guessing, but very low coverage makes the product useless |
| accuracy, UNKNOWN counted wrong | reported; no bar in the pilot | it combines the two above |
| sample | ≥ 300 reference contacts with known hitters, from ≥ 4 matches, no match > 40% | so the interval is informative |

**[D]** The owner sets or rejects these. There is no mechanism yet that stores an attribution threshold [V]. The owner should name where it lives: for example, a new owner-written section of the acceptance-criteria record, approved through the existing process.

---

## 3. End-to-end event pipeline

### 3.1 Measurements

| measurement | definition |
|---|---|
| **event success rate** | human-verified strokes with **both** a matched predicted contact (≤ 166.7 ms) **and** the correct hitter ÷ all human-verified strokes |
| with stroke | as above, **and** the correct stroke class: reported once a stroke model exists |
| failure attribution (each missed or wrong event gets one primary cause, in this order) | 1. detector: no player box or track at contact; 2. tracking: identity switched or lost within ±0.5 s; 3. pose: hitter keypoints missing or low-confidence (wrists); 4. contact localisation: no matched contact, or timing outside tolerance; 5. attribution: UNKNOWN or wrong hitter; 6. stroke: wrong class. Secondary causes are listed too |
| cost | wall-clock per video minute for the **whole** pipeline (perception included); peak RSS and GPU memory; per-layer split |

### 3.2 [R] SUGGESTION: pilot targets

| criterion | suggested pilot bar |
|---|---|
| event success rate (contact + hitter) | reported with its interval; **≥ 0.50** as a first go / no-go for proceeding to the full dataset build. For scale: today's figures multiply to about 0.56 × 0.07 ≈ 0.04, an illustration, not a measurement |
| failure attribution | complete: every failed event has a primary cause; "unexplained" ≤ 10% |
| cost | reported; a bar only if the owner sets a product latency requirement (none exists [V]) |

---

## 4. Statistical and procedural rules (proposed for all three layers)

1. **Freeze first.** Criteria and the test set are frozen and approved before any test label is scored (`heldout_freeze.py`, `STROKE_REQUIREMENTS_APPROVE`).
2. **Score once.** The test is scored once under a recorded authorisation. A consumed test (such as the BFMD doubles `CONSUMED_FINAL_TEST`) is never reused for acceptance [V, registry].
3. **Intervals, not points.** Bars apply to the lower (or upper) 95% bound, computed by match or clip, so rallies from the same match are not treated as independent.
4. **Grouped test sets.** Test matches and players are disjoint from training and development (see the checklist §3).
5. **Report by format.** Singles and doubles are reported separately, and a singles result never stands in for doubles.
6. **No silent tuning.** Any rule change after seeing test results invalidates the test (the existing plan's `not_allowed_after_registration` list).

## 5. Owner record (fields to fill; all blank)

| field | value |
|---|---|
| contact criteria for doubles: adopt §1.2 as-is / recorded change (reference) | *pending* |
| attribution: coverage bar, accuracy bar, partner-swap bar, sample size, and where the record lives | *pending* |
| end-to-end: success-rate bar and failure-attribution completeness | *pending* |
| stroke: `per_class_recall.floor`, `abstention_rate.ceiling` (`config/stroke_acceptance_criteria.proposed.json`) | *pending* |
| latency / cost requirement for the product, if any | *pending* |
| approver and date (`PROJECT_OWNER`); freeze by a `STROKE_REQUIREMENTS_APPROVE` holder | *pending* |
