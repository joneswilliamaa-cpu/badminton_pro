# CONTACT_LEAKAGE_AUDIT

STEP 6 of the Ground-Truth Contact Evaluation workflow.

Produced by `scripts/contact_gt_workflow.py --leakage`.
Machine-readable artefact: `CONTACT_EVENT_GROUPS.json`.

---

## 1. The central finding

> **The 66 packets are not 66 independent samples. They are 45 physical contact
> incidents.** Fifteen of those incidents appear in the corpus **twice — once as a model
> hit and once as a model miss.**

| Quantity | Value | Evidence |
|---|---|---|
| Packets | 66 | MEASURED |
| Distinct physical event groups | **45** | MEASURED |
| Over-count if packets are treated as independent | **21** (+46.7%) | MEASURED |
| Mixed-stratum groups (same incident as both model-positive and model-negative) | **15** | MEASURED |
| Ambiguous groups (grouping could not decide) | **0** | MEASURED |
| Severity | **HIGH** | — |

Consequence: any statistic computed per packet over-counts by up to 46.7%, and a
confidence interval computed over packets is materially too narrow. **Every count in this
workflow is therefore reported at event level, and only the event level may be quoted.**

### 1.1 Root cause

`scripts/make_contact_packets.py::thin()` applies its minimum-spacing rule
(`min_spacing=12`) **within each sampling stratum separately, and never across strata**.
Model-positive candidates are thinned against other model-positives; model-negatives
against other model-negatives. Nothing prevents a positive and a negative from landing
**1 frame apart on the same clip**, and 15 times they did.

This is a defect in the packet generator, not in the reviewer packets or in this
evaluation. It is not repaired here, because regenerating the corpus would invalidate the
audit trail of the packets that already exist. It is recorded as a required fix before the
corpus is extended.

### 1.2 Why a mixed-stratum group is worse than a duplicate

A duplicate inflates a count. A mixed-stratum group **contradicts itself**: the same
physical incident is present as evidence that the model fired and as evidence that it did
not. Scored per packet, one human decision about one real-world event would be counted as
both a hit and a miss. Only event-level scoring can resolve it, and only a reviewer
labelling the *event group* (not the packet) produces a coherent answer.

---

## 2. The grouping rule, and the alternatives rejected

**Rule: same clip AND centre frames within 13 frames, transitively closed.**

The 13-frame span is not chosen; it is **read from the layer under evaluation** —
`CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json → selected_config.max_event_duration_frames
= 13`. That is the segmentation layer's own widest accepted span for a single incident. Any
narrower span would let the grouping call two packets separate events that the layer itself
would merge, and the grouping would then disagree with the thing it is auditing.

Rejected alternatives:

| Candidate rule | Why rejected |
|---|---|
| SHA-256 of the packet | Finds only byte-identical files. Two packets 1 frame apart are not byte-identical. Also explicitly forbidden by the brief as a sole criterion. |
| Filename or clip id | Groups an entire clip into one event. Useless. |
| Pixel similarity as primary | Same-clip sheets share a static court, so *everything* in a clip looks similar. Demoted to **CORROBORATING ONLY**. |
| Model event_id | Reads identity from the system under test. Circular. |

### 2.1 Fail-closed behaviour

If a transitive chain grows to a span greater than **2× the bound (26 frames)**, the
grouping **raises `GroundTruthError`** rather than guess. A chain that long means either
the bound is wrong or the packets genuinely blur into each other, and both cases require a
human decision.

On this corpus: **0 ambiguous groups**. Observed spans: 0, 1, 3, 12, 13, 18, 21 frames.
Spans of 18 and 21 exceed 13 because transitive closure chains links that are each within
13 — which is the intended behaviour, and remains under the 26-frame fail-closed bound.

Malformed clip names or unparseable frame indices also raise rather than being silently
bucketed (`test_17c`).

---

## 3. Group structure (MEASURED)

Group size distribution:

| Packets in group | Groups | Packets accounted |
|---|---|---|
| 1 | 30 | 30 |
| 2 | 10 | 20 |
| 3 | 4 | 12 |
| 4 | 1 | 4 |
| **Total** | **45** | **66** |

Event groups per clip: `video5_lindan` 13, `video2_edwin` 12, `video4_allindia` 10,
`video1_kff` 8, `video3_usopen` 1, `night_portrait` 1.

Worked example of the largest group, `eg_video1_kff_00006234`:

```
packets      cp_0005, cp_0024, cp_0036, cp_0056
centre frames 6234, 6235, 6247, 6255
span          21 frames (chained: 6234-6235 = 1, 6235-6247 = 12, 6247-6255 = 8)
strata        MODEL_NEGATIVE_NEAR_RACKET and MODEL_POSITIVE  -> MIXED
```

Four packets, one incident, and the model both fired and did not fire on it. Scored per
packet this single incident would carry four times the weight of a clean one.

---

## 4. Duplicate audit (MEASURED)

| Signal | Result |
|---|---|
| Exact duplicate content digests | **0** |
| Content-overlap pairs (share ≥1 frame) | **42** |
| High-overlap pairs (frame Jaccard ≥ 0.5) | **16** |
| Pixel near-duplicate pairs at threshold 0.02 | **99** |
| Role of the pixel signal | **CORROBORATING ONLY** |

Eight pairs share 24 of 26 frames (Jaccard 0.9231) with centres 1 frame apart:
`cp_0006/cp_0010`, `cp_0012/cp_0019`, `cp_0022/cp_0031`, `cp_0029/cp_0032`,
`cp_0034/cp_0058`, `cp_0036/cp_0056`, `cp_0038/cp_0045`, `cp_0064/cp_0065`. These are
overwhelmingly the same footage presented twice.

The pixel signal reports **more** pairs (99) than temporal grouping reports events, which
is exactly why it cannot be primary: within a clip the court is static, so a low pixel
difference is suggestive and a high one is **not exculpatory**. It corroborates; it never
decides.

---

## 5. Status

```
LEAKAGE_STATUS: AUDITED_GROUPED_AND_CLIP_DISJOINT
```

`CONTACT_EVENT_GROUPS.json` carries its own `LEAKAGE_STATUS`, whose value depends on whether
a split exists yet:

- `GROUPED_NO_CROSS_SPLIT_LEAKAGE_POSSIBLE_YET` — grouping is complete but no split manifest
  exists, so cross-split leakage is not yet a meaningful question. This was the value on the
  first run of `--leakage`.
- `SEE_SPLIT_MANIFEST` — a split manifest exists, so the authoritative leakage answer lives
  there. This is the current value.

The two values are a deterministic function of the inputs present, not a nondeterministic
output. Two consecutive `--audit --leakage` runs produce content-identical artefacts
(verified by a recursive structural diff), and `test_30d_the_workflow_is_deterministic`
asserts that grouping and splitting are reproducible from the same inputs.

STEP 7 produced a clip-disjoint split with 0 event leakage and 0 clip leakage; see
`CONTACT_SPLIT_AUDIT.md`.

---

## 6. Required action before the corpus grows

1. Fix `thin()` in `scripts/make_contact_packets.py` to enforce minimum spacing **across
   strata**, not within each stratum.
2. Annotate **the 45 event groups**, not the 66 packets. One human decision per physical
   incident.
3. Keep event-level reporting permanently. Even with the generator fixed, packets drawn
   from the same rally are correlated.
