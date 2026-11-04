# Player Identity V6: camera cuts (brief section 33)

Camera cuts are where persistent identity is won or lost: the tracker resets, and every player
must be re-identified from evidence. Labels are model-made.

## 1. Cut recovery per clip

"Re-identified" counts returning players given their earlier persistent ID after a cut.
Cut precision / recall / coverage are measured over labelled observations after the first cut.

| clip (cuts) | metric | Legacy | V4 | V5 | V5.1 | V6 B | V6 C | V6 D | V6 E |
|---|---|---|---|---|---|---|---|---|---|
| compilation 560 (19) | re-identified | 0/68 | 0/68 | 22/68 | 0/68 | 0/68 | 20/68 | **21/68** | 21/68 |
| | cut precision | 0.649 | 0.649 | 0.732 | – | – | 0.936 | **0.938** | 0.938 |
| | cut recall | 0.044 | 0.044 | 0.390 | 0.000 | 0.000 | 0.354 | 0.368 | 0.368 |
| | cut coverage | 0.069 | 0.069 | 0.533 | 0.000 | 0.000 | 0.378 | 0.393 | 0.393 |
| | cut false merges | 0 | 0 | **11** | 0 | 0 | 1 | 1 | 1 |
| dev 85833c4c32 (11) | re-identified | 0/10 | 2/10 | 2/10 | 2/10 | 2/10 | 2/10 | 2/10 | 2/10 |
| | cut false merges | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Ashith 1000 (4, validation) | re-identified | 3/6 | 3/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| | cut precision / recall | 1.0 / 0.508 | 1.0 / 0.508 | 1.0 / 0.999 | 1.0 / 0.999 | same | same | same | same |
| video5 (4, singles) | re-identified | 3/6 | 3/6 | 4/6 | 4/6 | 4/6 | 4/6 | 4/6 | 4/6 |
| Tokyo 0e46 (2, singles) | re-identified | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |

**Label-free cut segments** (share of in-court observations not confirmed):

| segment | V5 | V5.1 | B | C | D | E |
|---|---|---|---|---|---|---|
| dev compilation 120 | 0.838 | 0.969 | 0.969 | 0.878 | 0.881 | 0.866 |
| val Ashith 140 | 0.574 | 0.818 | 0.818 | 0.665 | 0.769 | 0.790 |

## 2. V5.1 → V6 on cuts

- **Compilation.** V5.1 re-identifies no one after the 19 cuts. V6 re-identifies 21 of 68
  returning players at cut precision 0.938, against V5's 22 at 0.732 with 11 cut false merges.
  The one V6 cut false merge is F-V6-1 (an impure chain).
- **Label-free segments.** The jersey arms reduce the unconfirmed share by 0.09 (dev) and
  0.03–0.15 (val). V5 is still lower on both: it confirms more, including the wrong teammate.
- **Every other labelled clip** is unchanged: V5.1's cut recovery there was already complete
  or limited by non-same-kit factors.

## 3. Cut detection

V6 does not change cut detection. Events come from V5 (`camera_cut_events`): a shot boundary
detected from pixels and the shot detector. Low-confidence boundaries are marked
`CAMERA_CUT_DETECTION_UNCERTAIN`, and cut events are `NOT_VALIDATED` (there are no human cut
labels).

## 4. Why recovery stops at about 40% coverage on the compilation

1. **Front-facing founding chains** (SHETTY's team): no player name to bind.
2. **Small far-court players**: below 200 px the VLM reads nothing correctly (3% read rate).
3. **The thinking model's direct mode invents names** on hard crops; consensus rejects them.
   This prevents the founding name of VISHWANATHAN from becoming MEASURED. His chains are
   recovered only by exclusion of NAVEEN's name.

Gains beyond this need either readable founding names or a roster. A roster (the names of the
four players, declared by the user) would let a name bind without the founding chain. That is
a product decision, not a model one, and is outside this brief.
