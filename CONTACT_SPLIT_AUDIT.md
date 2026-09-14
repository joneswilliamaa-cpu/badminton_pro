# CONTACT_SPLIT_AUDIT

STEP 7 of the Ground-Truth Contact Evaluation workflow.

Produced by `scripts/contact_gt_workflow.py --split`.
Machine-readable artefact: `CONTACT_SPLIT_MANIFEST.json`.

---

## 1. Verdict

```
clip_disjoint            : true
event_leakage            : 0
clip_leakage             : 0
leakage_free             : true
stratified               : false
FROZEN_TEST_FEASIBILITY  : INSUFFICIENT
```

The split is **structurally valid and leakage-free**. It is **not a usable test set**,
because it contains zero labels.

> A structurally valid split over unlabelled packets is not a test set.

---

## 2. The split (MEASURED)

Seed `20260826`. Split level: **CLIP**.

| Split | Clips | Clip count | Packets | Event groups |
|---|---|---|---|---|
| Development | `night_portrait`, `video3_usopen`, `video4_allindia`, `video5_lindan` | 4 | 34 | 25 |
| Frozen test | `video1_kff`, `video2_edwin` | 2 | 32 | 20 |
| **Total** | | **6** | **66** | **45** |

Label distribution in both splits: `CONTACT: null`, `NO_CONTACT: null`,
`UNCERTAIN: null`, `labelled_packets: 0`, `uncertain_share: null`.

**Null, not zero.** A distribution of `{CONTACT: 0, NO_CONTACT: 0}` would assert that the
split was examined and found to contain no contacts. Nothing was examined. Null is the only
honest value.

---

## 3. Why the split is at clip level

Each capture clip is a **distinct source video**, so clip disjointness is also source
disjointness. Nothing from a frozen-test clip — court, lighting, camera, players, the
detector's clip-specific failure modes — appears in development.

Rejected alternatives:

| Alternative | Why rejected |
|---|---|
| Event-level split | The same court, lighting and players would appear on both sides. A model that memorised one clip's appearance would score well on a "held-out" event from that clip. That is leakage with extra steps. |
| Stratified split | Balancing strata requires moving individual items across the boundary, which breaks clip disjointness. The brief forbids it. Class balance is **reported**, never enforced. |
| Manufacturing extra clips | The brief forbids manufacturing a test split. Six clips exist; six clips were split. |

The cost of choosing clip-level is visible and accepted: with 6 clips there is no way to
put more than 2 in the frozen test while leaving 4 for development, and 2 clips is below
the 3-clip minimum in the proposed acceptance criteria. That is a real limitation of the
corpus, and it is reported rather than engineered away.

---

## 4. Leakage checks performed (MEASURED)

`G.cross_split_leakage` checks two independent conditions:

1. **Event leakage** — no event group id appears in both splits.
   Result: `events_in_multiple_splits: []`, count **0**.
2. **Clip leakage** — no clip appears in both splits.
   Result: `clips_in_multiple_splits: []`, count **0**.

Both are asserted in `test_18_cross_split_leakage_is_rejected`, which also proves the
function *rejects* a deliberately leaky split rather than merely passing a clean one.

Determinism: `test_19_the_split_is_clip_disjoint_and_deterministic` builds the same split
twice from the same seed and compares serialised output.

Grouping precedes splitting, and this ordering is load-bearing. Splitting the 66 packets
directly would have placed members of the same physical incident on both sides — including
the 8 pairs that share 24 of 26 frames. The split is over the **45 event groups**; packets
follow their group.

---

## 5. Frozen-test feasibility

```
FROZEN_TEST_FEASIBILITY : INSUFFICIENT
reason  : there are ZERO ground-truth labels, so no frozen test can measure anything.
          A structurally valid split over unlabelled packets is not a test set.
ground_truth_labels_available : 0
```

`build_split` returns `INSUFFICIENT` for a *tiny* labelled set as well, not only an empty
one (`test_20`). Feasibility is a statement about statistical power, not about whether a
file parses.

---

## 6. Frozen-test access budget

The frozen split was defined and then **not opened**. Access count remains **0**. See
`CONTACT_FROZEN_EVALUATION.md`.
