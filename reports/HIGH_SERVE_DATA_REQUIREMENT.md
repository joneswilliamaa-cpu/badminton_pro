# High Serve — data requirement

**High Serve has 0 examples in every tier.** No source annotates it, and none was manufactured: no Low or Flick Serve was relabelled, nothing was oversampled.

## Why it is zero

- **No source labels it.** BFMD and BadmintonDB label Flick Serve directly; nobody labels High Serve.
- **ShuttleSet's *long serve* cannot be split.** A long serve is a high serve *or* a flick serve. Both arrive above the net (`landing_height` = 1 on 97%) and both land deep. The separator is trajectory shape — a high serve climbs steeply, a flick is flatter and faster — which no annotation records.

## A practical target, from the evaluation it must support

The binding constraint is the **test** partition, not training volume: a class you cannot measure in test is a class you cannot claim.

| quantity | value | basis |
|---|---|---|
| test examples for a ±10 pt recall interval at recall 0.80 | **62** | normal approximation, 95% |
| test examples for a ±7.5 pt recall interval at recall 0.80 | **110** | normal approximation, 95% |
| test share under the inherited split | ~15% | video-disjoint 70/15/15 target |
| **total High Serve examples needed** | **≈ 734** | 110 ÷ 0.15 |
| long serves per ShuttleSet match (observed) | 9.3 | 373 long serves over 40 matches |
| **matches of footage needed** | **≥ 79** | a LOWER bound: it assumes every long serve is a high serve. Some are flicks, so the real number is higher |

The test examples must also come from **matches that are not in training** — the split is video-disjoint — so the 110 test examples need their own matches, not a share of the training ones.

For comparison, Flick Serve has **58** feature-ready examples — far below this target too.

## Where High Serves could actually come from

| route | pool | what it needs | feature-ready? |
|---|---|---|---|
| **BFMD generic serves** | **833** (549 with a built window) | a person to subtype each serve from the video, aided by BFMD's own annotated shuttle trajectory | **yes** — BFMD carries per-frame pose, shuttle and court |
| ShuttleSet long serves | 373 | trajectory measurement or human review; plus per-frame pose/shuttle/court from perception; plus a verified contact instant | no |
| first-party recording | unlimited | the serve collection protocol; written participant consent | yes, once perception runs |

**The BFMD generic serves are the fastest route by far.** They already have 31x104 windows, and BFMD's human-annotated shuttle positions make the subtype *measurable* — apex height and flight time over the window — rather than guessed. Subtyping them also yields feature-ready **Low Serves**, which the pool currently has none of.

**Every route above except the last is `LICENSE_BLOCKED`.** BFMD's terms restrict it to non-commercial research and the footage belongs to BWF TV. Those routes can produce a research model. Only first-party footage with consent can produce a production one.
