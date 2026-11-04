# Feature strategy for the ShuttleSet22 baseline — decision required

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
| 5-feature | court geometry only | 46,559 | 88.9% | 5,797 |
| 12-feature | + 7 reconstructible | 41,774 | 79.8% | 10,582 |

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
4,944 strokes. That removes **every serve**. Serve classes cannot be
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
