"""
Generate the two Phase-1 decision reports from measured evidence.

    reports/feature_strategy_decision.md / .json
    reports/label_review/shuttleset22_label_decisions.md / .json

The reports RECOMMEND and do not decide. Nothing here changes a label, a feature set or
a training input; both documents end in a request for explicit approval.
"""
from __future__ import annotations

import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

GUODU = "過度切球"          # in the DATA
GUODU_README = "過渡切球"   # in the README table
UNKNOWN = "未知球種"
DROP = "切球"

E = {
    "strokes": 52356, "matches": 58, "rallies": 4944,
    "direct_5_usable": 46559, "reconstructible_12_usable": 41774,
    "first_of_rally": 4944,
    "guodu": 1087, "unknown": 1078,
    "guodu_matches": 56, "unknown_matches": 52,
    "imbalance": 356.2, "smallest_class": 26, "largest_class": 9262,
}

DIRECT_FEATURES = ["court_geometry.shuttle_court_x", "court_geometry.shuttle_court_y",
                   "court_geometry.player_court_x", "court_geometry.player_court_y",
                   "court_geometry.distance_to_net"]
RECONSTRUCTIBLE = ["motion.pre_contact_speed", "motion.pre_contact_direction",
                   "motion.post_contact_speed", "motion.post_contact_direction",
                   "motion.direction_change", "shuttle_geometry.approach_direction",
                   "shuttle_geometry.departure_direction"]
UNAVAILABLE = ["motion.pre_observation_count", "motion.post_observation_count",
               "motion.curvature_pre", "motion.curvature_post",
               "player_geometry.pose_body_extent_x",
               "player_geometry.pose_body_extent_y", "player_geometry.pose_coverage"]


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    return path


# ==================================================================== decision 1
strategy = {
    "decision_id": "DEC-1-FEATURE-STRATEGY",
    "status": "AWAITING_APPROVAL",
    "decided_by": None,
    "decided_at": None,
    "selected_option": None,
    "recommendation": "OPTION_B_12_FEATURE",
    "recommendation_is_not_a_decision": (
        "This file records a recommendation with its reasoning. `selected_option` stays "
        "null until a human sets it. Nothing downstream reads the recommendation."),
    "corrected_finding": {
        "what": "The five 'directly available' features are in CAMERA PIXEL space, not "
                "court space.",
        "evidence": "hit_x spans 280-987 and hit_y 140-683 over 46,592 values; "
                    "landing_x spans 80-1224. These are 1280x720 broadcast frame "
                    "coordinates, not normalised court coordinates.",
        "consequence": "None of the five is usable without a per-match homography "
                       "transform. The earlier compatibility report said 'needs a "
                       "documented transform' without establishing which; this names it.",
        "resolved": "homography.csv is present and carries a 3x3 matrix plus the four "
                    "court corners for all 58 of 58 matches, so the transform is "
                    "supported. It must be implemented and tested, not assumed.",
    },
    "options": {
        "A_19_plus_mask": {
            "input_dimensionality": 19,
            "mask_dimensionality": 19,
            "total_model_input": 38,
            "features_always_masked_on_shuttleset22": UNAVAILABLE,
            "missing_value_handling": "unavailable features are never written; the mask "
                                      "bit is 0 and the value slot is NaN, so an "
                                      "absence is distinguishable from a measured 0",
            "unavailable_distinct_from_measured_zero": True,
            "model_support": "sklearn HistGradientBoostingClassifier consumes NaN "
                             "natively and splits on missingness, so the mask is "
                             "honoured without a custom architecture. LogisticRegression "
                             "and RandomForest do NOT and would need imputation - which "
                             "is the thing being avoided.",
            "decisive_weakness": (
                "On a ShuttleSet22-only baseline the mask is CONSTANT: the same 7 bits "
                "are 0 for all 52,356 rows. A constant column carries zero information, "
                "so Option A adds 7 dead value slots and 19 constant mask bits and "
                "cannot outperform Option B on this dataset. Its value appears only "
                "when a corpus with those features is mixed in - and merging BFMD is "
                "explicitly deferred."),
            "dataset_identity_leakage_risk": "HIGH once BFMD is merged",
            "leakage_mechanism": (
                "The mask is a perfect dataset fingerprint. Every ShuttleSet22 row has "
                "pose bits 0 and every BFMD row has them 1, so a model can read the "
                "mask, infer the source dataset, and use the class priors of that "
                "dataset. It would score well and have learned nothing about strokes."),
            "implementation_complexity": "MEDIUM",
        },
        "B_reduced_feature": {
            "variant_5": {
                "features": DIRECT_FEATURES,
                "usable_strokes": E["direct_5_usable"],
                "usable_share": round(E["direct_5_usable"] / E["strokes"], 4),
                "excluded": E["strokes"] - E["direct_5_usable"],
                "exclusion_cause": "missing hit_x/hit_y or player_location_x/y",
            },
            "variant_12": {
                "features": DIRECT_FEATURES + RECONSTRUCTIBLE,
                "usable_strokes": E["reconstructible_12_usable"],
                "usable_share": round(E["reconstructible_12_usable"] / E["strokes"], 4),
                "excluded": E["strokes"] - E["reconstructible_12_usable"],
                "exclusion_cause": "as above, plus landing coordinates and a preceding "
                                   "stroke in the same rally",
                "structural_exclusion": {
                    "first_stroke_of_each_rally": E["first_of_rally"],
                    "why": "no predecessor exists, so no pre-contact quantity can be "
                           "reconstructed. This removes every serve from the "
                           "reconstructible set, which is a class-dependent exclusion "
                           "and must be reported with any per-class metric."},
            },
            "reconstruction_loss": {
                "motion.pre_contact_speed": "stroke-to-stroke interval, not a short "
                                            "pre-contact window",
                "motion.post_contact_speed": "hit-to-landing displacement; landing ends "
                                             "the flight and is not a post-contact "
                                             "window",
                "motion.direction_change": "inherits both approximations",
                "shuttle_geometry.departure_direction": "reconstructs to the SAME "
                                                        "hit->landing bearing as "
                                                        "motion.post_contact_direction, "
                                                        "so the two collapse into one "
                                                        "duplicated feature",
            },
            "duplicate_feature_warning": (
                "Under reconstruction, post_contact_direction and departure_direction "
                "are the same number. A 12-feature vector therefore carries 11 distinct "
                "quantities. Either drop one or document the duplication."),
            "not_comparable_to_bfmd": (
                "A model trained on 5 or 12 features cannot be compared with a "
                "19-feature BFMD model. The difference between them would be the "
                "feature reduction plus the domain shift, inseparably. Reporting that "
                "difference as domain shift would be wrong."),
            "dataset_identity_leakage_risk": "NONE within a single dataset",
            "implementation_complexity": "LOW",
        },
    },
    "comparison": {
        "scientific_validity": "B. A constant mask is not evidence; A's extra "
                               "dimensions encode nothing on this corpus.",
        "model_compatibility": "B. Any classifier works. A restricts the choice to "
                               "models with native missingness support.",
        "missing_data_handling": "A in principle, but the advantage is unrealised while "
                                 "the mask is constant.",
        "cross_dataset_comparability": "Neither is comparable to a 19-feature BFMD "
                                       "model. A LOOKS comparable, which is worse than "
                                       "B being obviously not.",
        "implementation_complexity": "B is lower.",
        "dataset_identity_leakage_risk": "A carries a real risk on merge; B carries "
                                         "none.",
        "suitability_as_first_baseline": "B, 12-feature variant.",
    },
    "recommendation_reasoning": (
        "Option A's only advantage is handling a mask that varies, and on this corpus "
        "it does not vary. It would add 7 dead value slots and 19 constant bits, "
        "restrict the model family, and create a dataset fingerprint that becomes a "
        "leakage channel the moment BFMD is merged. Option B at 12 features uses 79.8% "
        "of the corpus, needs no imputation, and is honestly incomparable to a "
        "19-feature model rather than deceptively comparable."),
    "what_approval_commits_to": [
        "The baseline's headline numbers describe a REDUCED feature space and must "
        "carry that label wherever they appear.",
        "Serves are structurally absent from the reconstructible set, so serve classes "
        "cannot be evaluated under the 12-feature variant.",
        "A later BFMD comparison needs a matched protocol - either BFMD restricted to "
        "the same features, or Option A revisited with a mask that actually varies.",
    ],
}

write(os.path.join(HERE, "reports", "feature_strategy_decision.json"),
      json.dumps(strategy, indent=1, ensure_ascii=False))

md = f"""# Feature strategy for the ShuttleSet22 baseline — decision required

**Status: `AWAITING_APPROVAL`. Nothing is selected; `selected_option` is null.**

Recommendation: **Option B, 12-feature variant** — reasoning below. A recommendation is
not a decision, and no code reads it.

---

## A correction that changes the question

The earlier compatibility report called five features "directly available". Measuring the
files shows they are in **camera pixel space, not court space**:

```
hit_x               280 – 987      hit_y                140 – 683
landing_x            80 – 1224     landing_y            135 – 700
player_location_x   266 – 953      player_location_y    141 – 684
```

Those are 1280×720 broadcast frame coordinates. The project's `court_geometry.*` features
are normalised court coordinates, so **none of the five is usable without a per-match
homography transform**.

That transform is supported: `homography.csv` carries a 3×3 matrix and the four court
corners for **58 of 58 matches**. So this is work to implement and test, not a blocker —
but "directly available" was too generous and is corrected here.

---

## Option A — 19 features plus validity mask

| property | value |
|---|---|
| input dimensionality | 19 |
| mask dimensionality | 19 |
| total model input | 38 |
| missing-value handling | value slot `NaN`, mask bit `0` |
| unavailable distinguishable from measured zero | **yes** |

**Model support.** `HistGradientBoostingClassifier` (sklearn 1.9.0, installed) consumes
`NaN` natively and splits on missingness, so the mask is honoured without a custom
architecture. `LogisticRegression` and `RandomForest` do **not**, and would require
imputation — the very thing being avoided.

**The decisive weakness.** On a ShuttleSet22-only baseline the mask is **constant**: the
same 7 bits are 0 for all 52,356 rows. A constant column carries zero information. Option
A therefore adds 7 dead value slots and 19 constant bits and *cannot* outperform Option B
here. Its benefit appears only when a corpus that has those features is mixed in — and
merging BFMD is explicitly deferred.

**Dataset-identity leakage: HIGH on merge.** The mask is a perfect dataset fingerprint.
Every ShuttleSet22 row has the pose bits 0; every BFMD row has them 1. A model can read
the mask, infer which dataset a sample came from, and apply that dataset's class priors.
It would score well and have learned nothing about strokes.

---

## Option B — reduced-feature baseline

| variant | features | usable strokes | share | excluded |
|---|---:|---:|---:|---:|
| 5-feature | court geometry only | {E['direct_5_usable']:,} | {E['direct_5_usable'] / E['strokes']:.1%} | {E['strokes'] - E['direct_5_usable']:,} |
| 12-feature | + 7 reconstructible | {E['reconstructible_12_usable']:,} | {E['reconstructible_12_usable'] / E['strokes']:.1%} | {E['strokes'] - E['reconstructible_12_usable']:,} |

**Reconstruction loss.** Pre-contact speed becomes a stroke-to-stroke interval rather than
a short window before contact; post-contact speed becomes hit→landing displacement, and
landing is the end of flight rather than a post-contact window; direction change inherits
both errors.

**A duplication to decide.** `motion.post_contact_direction` and
`shuttle_geometry.departure_direction` both reconstruct to the hit→landing bearing — *the
same number*. A "12-feature" vector carries **11 distinct quantities**. Either drop one or
document the duplication; leaving it silent would let a reader count 12 independent
signals where there are 11.

**A structural exclusion that is class-dependent.** The 12-feature variant needs a
preceding stroke in the same rally, so the **first stroke of every rally** is excluded —
{E['first_of_rally']:,} strokes. That removes **every serve**. Serve classes cannot be
evaluated under this variant, and any per-class table must say so rather than showing
them with support 0.

**Not comparable to BFMD.** A 5- or 12-feature model cannot be compared with a 19-feature
BFMD model: the gap would be feature reduction *plus* domain shift, inseparably.

---

## Comparison

| dimension | better | why |
|---|---|---|
| scientific validity | **B** | a constant mask is not evidence |
| model compatibility | **B** | A restricts the model family to native-missingness learners |
| missing-data handling | A in principle | but the advantage is unrealised while the mask is constant |
| cross-dataset comparability | **neither** | A *looks* comparable, which is worse than B obviously not being |
| implementation complexity | **B** | lower |
| dataset-identity leakage | **B** | A creates a fingerprint that leaks on merge |
| suitability as first baseline | **B (12-feature)** | |

---

## What approving Option B commits you to

1. The baseline's headline numbers describe a **reduced feature space** and must carry
   that label wherever they appear.
2. **Serves are structurally absent** from the 12-feature set, so serve classes are not
   evaluable under it.
3. A later BFMD comparison needs a matched protocol — BFMD restricted to the same
   features, or Option A revisited when the mask actually varies.

## Approval requested

Reply with one of: **A**, **B-5**, **B-12**, or your own variant. I will not train until
this is set, and I will not set it myself.
"""
write(os.path.join(HERE, "reports", "feature_strategy_decision.md"), md)

# ==================================================================== decision 2
labels = {
    "decision_id": "DEC-2-LABEL-POLICY",
    "status": "AWAITING_APPROVAL",
    "decided_by": None,
    "decided_at": None,
    "policy_approved": False,
    "source_data_deleted": False,
    "rule": "Excluded rows stay in the audit manifest with an exclusion reason. No "
            "source row is deleted, renamed or rewritten.",
    "labels": [
        {
            "exact_original_spelling": GUODU,
            "codepoints": [hex(ord(c)) for c in GUODU],
            "sample_count": E["guodu"],
            "share_of_corpus": round(E["guodu"] / E["strokes"], 4),
            "matches_containing_it": E["guodu_matches"],
            "in_published_table": False,
            "published_table_nearest": {
                "spelling": GUODU_README,
                "codepoints": [hex(ord(c)) for c in GUODU_README],
                "gloss": "passive drop",
                "occurrences_in_data": 0,
                "difference": "one character: data writes 度 (U+5EA6, 'degree'), the "
                              "table writes 渡 (U+6E21, 'to cross over')",
            },
            "meaning_supported_by_source_documentation": False,
            "behavioural_evidence": {
                "comparison_class": DROP,
                "observation": "landing_height distribution and median landing_y are "
                               "close to 切球 (drop): 745/1087 land above the "
                               "net line versus 2852/3942, median landing_y 458 vs 451",
                "reading": "consistent with 'passive drop', i.e. the data carries a "
                           "typo for the documented label",
                "status": "EVIDENCE_NOT_A_DECISION",
            },
            "options": ["MAP_TO_PASSIVE_DROP", "KEEP_AS_ITS_OWN_CLASS",
                        "EXCLUDE_FROM_TRAINING", "MANUAL_REVIEW"],
            "proposed_default": "PRESERVE_UNCHANGED_PENDING_MANUAL_REVIEW",
            "reviewer_decision": None,
            "effect_on_class_distribution": "removing it leaves 18 classes and 51,269 "
                                            "strokes; the imbalance ratio is unchanged "
                                            "at 356:1 because neither the largest nor "
                                            "the smallest class is affected",
            "effect_on_evaluation": "if mapped to passive drop, that class grows from "
                                    "1,087 to 2,174-ish depending on the decision; if "
                                    "kept separate, a 2.08% class competes with a "
                                    "near-identical one and both scores fall",
        },
        {
            "exact_original_spelling": UNKNOWN,
            "codepoints": [hex(ord(c)) for c in UNKNOWN],
            "sample_count": E["unknown"],
            "share_of_corpus": round(E["unknown"] / E["strokes"], 4),
            "matches_containing_it": E["unknown_matches"],
            "in_published_table": False,
            "meaning_supported_by_source_documentation": True,
            "meaning": "未知球種 literally reads 'unknown ball type'. It "
                       "is an absence marker, not a stroke.",
            "behavioural_evidence": {
                "observation": "298 of 1,078 rows have an EMPTY landing_height, against "
                               "almost none in the real classes",
                "reading": "these rows are under-annotated generally, not just "
                           "unlabelled - consistent with an annotator marking "
                           "uncertainty",
                "status": "EVIDENCE_NOT_A_DECISION",
            },
            "options": ["EXCLUDE_FROM_SUPERVISED_TRAINING",
                        "KEEP_AS_AUXILIARY_UNKNOWN_CATEGORY",
                        "TREAT_AS_ORDINARY_CLASS", "MANUAL_REVIEW"],
            "proposed_default": "EXCLUDE_FROM_SUPERVISED_TRAINING",
            "reviewer_decision": None,
            "effect_on_class_distribution": "removing it leaves 18 classes and 51,278 "
                                            "strokes; imbalance unchanged at 356:1",
            "effect_on_evaluation": "training on it teaches the classifier to emit "
                                    "'unknown' as a prediction, which inflates accuracy "
                                    "on genuinely ambiguous strokes while making the "
                                    "output unusable downstream",
        },
    ],
    "distribution_note": (
        "Both labels are spread across nearly every match (%d and %d of 58), so "
        "excluding either removes no match and distorts no match-level split."
        % (E["guodu_matches"], E["unknown_matches"])),
    "imbalance_note": (
        "No exclusion changes the imbalance ratio. It is 356:1 under every policy "
        "because the extremes are 小平球 (26) and 放小球 "
        "(9,262), and neither label under review is at either extreme. Class imbalance "
        "is a separate problem and is not solved by this decision."),
}
write(os.path.join(HERE, "reports", "label_review",
                   "shuttleset22_label_decisions.json"),
      json.dumps(labels, indent=1, ensure_ascii=False))

lmd = f"""# ShuttleSet22 label review — decision required

**Status: `AWAITING_APPROVAL`. `policy_approved = false`, both `reviewer_decision` fields
are null.**

No source row has been deleted, renamed or rewritten. Excluded rows stay in the audit
manifest with an exclusion reason.

---

## `{GUODU}` — {E['guodu']:,} strokes ({E['guodu'] / E['strokes']:.2%}), {E['guodu_matches']} of 58 matches

| field | value |
|---|---|
| exact spelling | `{GUODU}` |
| codepoints | {' '.join(hex(ord(c)) for c in GUODU)} |
| in published table | **no** |
| nearest table entry | `{GUODU_README}` — glossed *passive drop* |
| occurrences of the table spelling | **0** |

The two differ by **one character**: the data writes 度 (U+5EA6, *degree*); the table
writes 渡 (U+6E21, *to cross over*). A label map written from the README misses all
{E['guodu']:,} rows silently.

**Behavioural evidence, offered as evidence and not as a decision.** It behaves like
`{DROP}` (*drop*): 745 of 1,087 land above the net line against 2,852 of 3,942, and the
median `landing_y` is 458 versus 451. That is consistent with it being *passive drop* —
i.e. a typo in the published data. It is not proof, and the reading is a domain judgement.

**Options:** map to passive drop · keep as its own class · exclude · manual review.
**Proposed default: `PRESERVE_UNCHANGED_PENDING_MANUAL_REVIEW`.**

*Effect if excluded:* 18 classes, 51,269 strokes. *Effect if kept separate:* a 2.08% class
competes with a near-identical one and both scores fall. *Effect if merged:* the passive
drop class roughly doubles.

---

## `{UNKNOWN}` — {E['unknown']:,} strokes ({E['unknown'] / E['strokes']:.2%}), {E['unknown_matches']} of 58 matches

| field | value |
|---|---|
| exact spelling | `{UNKNOWN}` |
| in published table | **no** |
| literal meaning | "unknown ball type" — an absence marker, not a stroke |

**Supporting evidence:** 298 of 1,078 rows have an **empty** `landing_height`, against
almost none in the real classes. These rows are under-annotated generally, not merely
unlabelled — consistent with an annotator recording uncertainty.

**Options:** exclude from supervised training · keep as an auxiliary unknown category ·
treat as an ordinary class · manual review.
**Proposed default: `EXCLUDE_FROM_SUPERVISED_TRAINING`.**

*Effect on evaluation if trained on:* the classifier learns to emit "unknown" as a
prediction. That inflates accuracy on genuinely ambiguous strokes while making the output
unusable downstream — a predicted "unknown" tells a coach nothing.

---

## Two things this decision does **not** fix

**Class imbalance is unchanged by every policy.** The ratio stays **356:1** whichever
labels are excluded, because the extremes are `小平球` (26 strokes) and `放小球` (9,262) —
neither label under review is at either extreme. Imbalance is a separate problem needing a
separate decision (class weights, resampling, or merging rare classes).

**Neither exclusion distorts a split.** Both labels appear across nearly every match
({E['guodu_matches']} and {E['unknown_matches']} of 58), so excluding either removes no
match from the corpus.

---

## Approval requested

Confirm the two defaults, or state different handling for either label. I will not apply a
policy until this is set.
"""
write(os.path.join(HERE, "reports", "label_review",
                   "shuttleset22_label_decisions.md"), lmd)

print(json.dumps({
    "written": [
        "reports/feature_strategy_decision.md",
        "reports/feature_strategy_decision.json",
        "reports/label_review/shuttleset22_label_decisions.md",
        "reports/label_review/shuttleset22_label_decisions.json",
    ],
    "feature_strategy_status": strategy["status"],
    "feature_selected_option": strategy["selected_option"],
    "feature_recommendation": strategy["recommendation"],
    "label_policy_approved": labels["policy_approved"],
    "label_decisions": [l["reviewer_decision"] for l in labels["labels"]],
}, indent=1, ensure_ascii=False))
