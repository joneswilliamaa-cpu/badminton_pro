# Engineering Decision — Contact-Detector Temporal Resolution

Phase 27 · `audit_id: CONTACT_DETECTOR_TEMPORAL/1`

**This document requests decisions. It makes none.** Nothing was deployed, no label was
approved, no training was authorised, no production behaviour was changed.

> **The current downstream matching strategies cannot resolve the temporal-resolution
> mismatch. A production change requires a separately approved detector/event-resolution
> design.**

---

## 1. Root-cause finding — the premise was wrong

The brief asked why the detector emits one event for multiple consecutive strokes. It does
not.

> The detector emits a **short event for one stroke** (mean duration **3.18 frames**) and
> emits **nothing** for the other. The orphaned annotation is then captured by the
> **±15-frame matching window**, roughly **five times** the mean event duration.

| evidence | value |
|---|---|
| mean event duration / mean annotation separation | **3.18 / 14.2 frames** |
| events whose duration spans the separation | **5 of 700** |
| orphan signature / merge signature | **81.1% / 4.9%** |
| mean nearest \|Δ\| / farthest \|Δ\| | **2.29 / 12.42** |
| collision share at \|Δ\| 10–15 | **82%** (92% at 15) |
| collision share at \|Δ\| 0–3 | **11%** |
| clean matches in the \|Δ\| 10–15 band | **84 of 470** |
| groups with no free neighbouring event | **545 of 662** |

So there are **two** defects, and they had been conflated into one:

1. **Detector recall** — 8,476 events against 11,301 annotations; the missed stroke is
   disproportionately a fast one (smash 76%, clear 77%, serve 76%) versus soft near-net
   strokes (net_kill 7%, block 22%).
2. **Matching window width** — ±15 frames lets an orphaned annotation reach another
   stroke's event.

**Only the second produces the collisions.** The first determines how many orphans exist.

---

## 2. Hypothesis evidence

| # | hypothesis | verdict | why |
|---|---|---|---|
| H1 | cooldown / suppression | **REJECTED** | no cooldown parameter exists; dedup window 5 frames ≪ 14-frame separation |
| H2 | event merging | **REJECTED** | events don't span both contacts (5 of 700); `max_gap_frames = 3` forces closure |
| H3 | temporal smoothing | **REJECTED** | no smoothing stage exists; 1–4 frame durations inconsistent with a broadened response |
| H4 | peak-frame collapse | **REJECTED** | peak selection spans 3.18 frames on average; peak sits on one annotation |
| H5 | insufficient temporal resolution | **REJECTED** | 30 fps, 0.47 s separation; displacement equal at missed (16.9 px) and detected (17.9 px) |
| H6 | missing player separation | **UNRESOLVED** | `separate_on_racket_change` already enabled; 0 events carry player identity; mapping `UNAVAILABLE` |
| H7 | missing shuttle direction change | **UNAVAILABLE** | thresholds configured but no per-frame trajectory series is published |
| H8 | segmentation boundaries / emission lag | **CONFIRMED_PARTIAL** | lag +5…+10 frames is real; but the **window**, not the boundaries, causes the collision |

No verdict rests on correlation alone. Each rejection rests on a structural impossibility —
an event too short to span both contacts, a gap parameter that forces closure, a sampling
rate far finer than the separation.

**H5 is worth calling out: it refutes the explanation that looked most plausible before it
was measured.** Fast-motion sampling loss is not what is happening.

---

## 3. Measured results

Prototype D1 (matching-window tightening), applied offline as a post-filter on existing
correspondences:

| window | eligible | vs A | contested resolved | collisions left | clean lost | collision:clean |
|---|---|---|---|---|---|---|
| **15 (production)** | 759 | +0 | **0** | 400 | 0 | — |
| **±9** | **786** | **+27** | **371** | 24 | 84 | **4.6 : 1** |
| ±7 | 781 | +22 | **386** | 6 | 124 | 3.3 : 1 |
| ±5 | 775 | +16 | 379 | 1 | 180 | 2.4 : 1 |
| ±4 | 770 | +11 | 377 | 1 | 225 | 1.9 : 1 |
| ±3 | 755 | **−4** | 361 | 1 | 291 | 1.5 : 1 |

Every prototype passed one-event/one-label, duplicate-vector, cross-split-leakage,
cross-video and provenance checks, and was deterministic on re-run.

```
MISMATCH_RESOLVED = true (partially)
INVARIANT_SATISFIED_BY = MIXED
CONTESTED_EVENTS_RESOLVED = 371   (at the ±9 operating point)
```

**This is the first approach across Phases 24–27 that resolves contested events rather than
excluding them.** Phase 26's four strategies resolved 0 of 711 between them.

**It is also not free, and not the whole story:** at ±9, 24 collisions survive; the
resolution is partial, and the underlying recall gap is untouched.

**Correcting a figure carried since Phase 25.** The "±1 loses 1,975 matches (47.5%)" number
is true but misleading as a guide: ±1 cuts into the legitimate peak at \|Δ\| 1–2 (2,756
matches). The cost of removing collisions is concentrated in \|Δ\| 4–15, where matches are
mostly orphans. At ±9 the cost is **84 clean matches**, not 1,975.

---

## 4. Selected approach

**None is selected for production.** D1 is selected as the **experimental** candidate and
as the basis of the design that needs approval.

| classification | |
|---|---|
| audit-only | no |
| **experimental-only** | **YES** |
| implementation-ready | **no** — it is a production matching change, forbidden here and unapproved |

**Rejected:** D2 improved local peaks (no room in a 3.18-frame event), D3 multi-peak
segmentation (events already separate), D4 player-aware separation (mapping `UNAVAILABLE`;
≤120 ceiling), D5 trajectory-aware separation (no published series), D6 combined resolver
(two of four inputs unavailable). D7 `UNRESOLVED_MULTI_CONTACT` is **recommended as a
companion** to whichever is approved — it makes today's silent exclusion explicit, and
resolves nothing on its own.

---

## 5. Coverage trade-offs and remaining uncertainty

At the ±9 operating point: **+27 eligible rows, 371 contested events resolved, 84 clean
matches lost.** At ±7: +22 rows, 386 resolved, 124 clean lost — more events resolved,
slightly fewer rows retained. The operating point is a judgement between recovering
contested events and retaining clean long-delta matches, and it is not mine to make.

**Remaining uncertainty:**

- **34 of 700 pairs show a merge-like signature** the orphan account does not explain.
- **The recall mechanism is unknown.** Why fast strokes are missed is not established; the
  obvious explanation is refuted.
- **H7 is unevaluable** without a published trajectory series.
- **H6 is unresolved** without a track → player mapping.
- The post-filter does not model **re-grading** of `AMBIGUOUS`/`REJECTED` events.
- 24 collisions at ±9 remain **unresolved by any available means**.

---

## 6. Is a new detector necessary?

**For the collisions: no.** They are a matching-window defect and D1 addresses them without
touching the detector.

**For the missing strokes: yes.** ~2,800 annotations have no project event at all, and 76%
of missed strokes in contested pairs are smashes. No matching change recovers a contact
that was never detected. That remains `ENG-002-TEMPORAL-RESOLUTION-DETECTOR`.

These are **separate decisions** and should not be bundled. The cheap one (D1) does not
require the expensive one (a new detector), and the expensive one does not remove the need
for the cheap one.

---

## 7. Production implementation requirements

If D1 is approved:

1. The window becomes a **declared, justified** parameter with the bimodal evidence recorded
   beside it — not a tuned constant.
2. The effect on all 4,158 matched correspondences is measured and published **before**
   adoption, not after.
3. `UNMATCHED` stays first-class; an annotation outside the window is never reassigned.
4. D7's `UNRESOLVED_MULTI_CONTACT` accompanies it, so the surviving 24 collisions are
   *named* rather than silently dropped.
5. The dataset fingerprint changes, and the corpus must be re-audited.

---

## 8. Regression-test requirements

Added and passing this phase (`src/tests/test_contact_detector_temporal.py`): detector
audit reproducibility, diagnostic-set reconciliation, one-event/one-label,
same-label and contradictory collision handling, no label-dependent event selection, no
implicit tie-break, deterministic experimental output, duplicate feature-vector detection,
cross-video isolation, cross-split leakage, production code and configuration unchanged, no
production artefact overwritten, `FIT_CALLS = 0`, `TRAINING_ELIGIBLE = 0`.

Required **before** any promotion: that the threshold is applied identically on re-run; that
an annotation outside it becomes `UNMATCHED` and not reassigned; that a surviving collision
is named rather than dropped; and that no rule reads a stroke label.

---

## 9. Owners and dependencies

| role | needed for | registered |
|---|---|---|
| contact-detection / matching layer owner | D1 approval, ENG-002 | **UNASSIGNED** |
| registered badminton domain reviewer | any label decision; not required for D1 | **0** |
| approving authority | `LABEL_MAPPING_APPROVED`, `GOVERNANCE_PERMITS_TRAINING` | **0** |

**No owner or reviewer was invented.** D1 needs **no domain review** — it touches no label.
It needs an engineering owner, and none is recorded.

---

## 10. Training remains prohibited

Nothing here authorises training. A promising offline result is not authorisation.

```
TRAINING_ELIGIBLE = 0
FIT_CALLS = 0
STROKE_CLASSIFIER_TRAINING_APPROVED = false
LEAKAGE_CHECKS_PASSED = false
```

Even at the ±9 operating point the dataset would hold 786 rows with **no approved label
mapping**, `DEFENCE` `NOT_ESTABLISHED`, and 15 of 17 training-approval gates blocked.

---

```
TEMPORAL_RESOLUTION_RESOLVED = PARTIAL
INVARIANT_SATISFIED_BY = MIXED
CONTESTED_EVENTS_RESOLVED = 371
TEMPORAL_RESOLUTION_STATUS = EXPERIMENTAL_ONLY
NEW_DETECTOR_REQUIRED_FOR_COLLISIONS = false
NEW_DETECTOR_REQUIRED_FOR_MISSED_STROKES = true
PRODUCTION_MATCHING_CHANGED = false
TIE_BREAKS_APPLIED = 0
ENGINEERING_DECISION_REQUIRED = true
GOVERNANCE_REVIEW_REQUIRED = true
```
