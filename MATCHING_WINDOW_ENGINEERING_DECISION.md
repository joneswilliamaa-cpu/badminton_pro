# Matching Window — Engineering Decision (ENG-003)

Phase 29 · `ENG-003-MATCHING-WINDOW-WIDTH` · **EXPERIMENTAL_ONLY**

**This document requests a decision. It makes none.** The production window remains **plus/minus 15 frames** and no tie-break was applied.

---

## 1. The distinction that decides this

> S6 reject-if-multiple leaves 576 collisions standing because it constrains the wrong direction of the relation. It does NOT solve collisions.

- The collision is **annotations-per-event (two annotations claiming one event)**.
- `reject-if-multiple` addresses **events-per-annotation (two events available to one annotation)**.

So `reject-if-multiple` must **not** be described as solving collisions. It leaves 576 of them standing.

---

## 2. Measured comparison

| strategy | matched | eligible | exact | near | ambig | contra | same | remaining | no event | rejected | clean ret. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `S1_WINDOW_15_PRODUCTION` | 7468 | 760 | 696 | 6772 | 2355 | 663 | 50 | **713** | 3833 | 0 | 100.0% |
| `S2_WINDOW_9` | 6543 | 787 | 696 | 5847 | 2041 | 53 | 10 | **63** | 3833 | 925 | 108.6% |
| `S3_WINDOW_7` | 6322 | 782 | 696 | 5626 | 1918 | 12 | 4 | **16** | 3833 | 1146 | 107.9% |
| `S4_STRICT_NEAREST_NO_TIEBREAK` | 7407 | 757 | 696 | 6711 | 2324 | 657 | 49 | **706** | 3833 | 61 | 99.6% |
| `S5_QUALITY_GATED` | 4559 | 753 | 427 | 4132 | 0 | 607 | 39 | **646** | 3833 | 2909 | 96.9% |
| `S6_REJECT_IF_MULTIPLE_IN_WINDOW` | 5656 | 603 | 494 | 5162 | 1693 | 544 | 32 | **576** | 3833 | 1812 | 78.9% |

All strategies deterministic on re-run.

---

## 3. A reproduction discrepancy, reported not corrected

The offline reproduction of the production policy gives **713 collisions against the production 711** (663 vs 662 contradictory).

> The offline reproduction of the production policy differs by 2 collision groups (713 vs 711). The production matcher scans outward from offset 0 and takes the FIRST event it encounters, so an exact distance tie resolves by dict iteration order; this reproduction sorts ties by (abs delta, event_id). The difference is confined to tied annotations, which is exactly what S4 refuses. The discrepancy is REPORTED, not corrected, and no production count is restated because of it.

**61 annotations sit at an exact distance tie.** No production count is restated because of this.

---

## 4. Conditions for selection

| condition | met |
|---|---|
| offline evidence complete | YES |
| clean match loss quantified | YES |
| collision reduction quantified | YES |
| deterministic behaviour proven | YES |
| governance or engineering approval recorded | **NO** |

> Four of the five conditions are met. The fifth - an approval record from the matching-layer owner - does not exist, and no owner is registered. Adopting the window without it would be a production change made on my own judgement.

**Recommended for review: `S2_WINDOW_9` (plus/minus 9 frames)** — 787 eligible rows, 63 remaining collisions, 108.6% clean retention. A recommendation is not an approval.

---

```
ENG_003_MATCHING_WINDOW=EXPERIMENTAL_ONLY
PRODUCTION_MATCHING_CHANGED=false
TIE_BREAKS_APPLIED=0
OWNER=UNASSIGNED
```
