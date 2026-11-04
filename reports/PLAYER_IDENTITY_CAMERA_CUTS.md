# Player identity: camera cuts

Sources: `production_selection.json`, `production_attribution.json`,
`src/identity/player_identity_v5.py` (`camera_cut_events`), `player_identity_production.py`.

All labels are **model-made**.

---

## 1. Detection

A scene boundary is the union of the pipeline's shot boundaries and its dissolves, plus
pixel-level cuts found in the video pass. `camera_cut_events` reports every event with a
confidence, and a weak one is labelled `CAMERA_CUT_DETECTION_UNCERTAIN` rather than silently
treated as certain or silently dropped. Cut detection itself carries `NOT_VALIDATED`: it has
never been checked against a human.

A scene boundary always splits a tracklet (`SHOT_CHANGE`, `DISSOLVE`), so no tracking unit ever
spans a cut. That is why cross-cut identity is a separate problem from within-shot identity.

| clip | camera cuts |
|---|---|
| `heldout_compilation_560` | 19 |
| `upload_85833c4c32` | 11 |
| `heldout_ashith_1000` | 4 |
| `upload_acde4ff912` | 0 |

---

## 2. Recovery behaviour (brief section 25)

Every tracklet born at a cut begins unassigned. It is **not** turned into a new player if an
existing player is plausible: the batch of chains born together after a cut is assigned
jointly, one-to-one, against every player not then on screen, with a per-chain "not an
existing player" reservation column priced at `new_player_max_score`. Then the V5.1 checks
decide whether to accept: identity inertia, same-kit protection, temporal confirmation,
exclusion.

Outcomes are `CONFIRMED_PLAYER`, `RECOVERY_PENDING` (confirmation still pending — the frames
before the confirmation frame carry a `RECOVERY_PENDING` interval), or `IDENTITY_UNCERTAIN`.
There is no path from "best guess" to confirmed.

---

## 3. Measured cut recovery

`heldout_compilation_560` — 19 cuts, doubles, same-kit teams. 68 returning appearances:

| | re-identified | **cut false merges** | **wrong same-team links** | precision | coverage |
|---|---|---|---|---|---|
| Legacy / V4 | 0/68 | 0 | – | 0.517 | 0.128 |
| V5 | 22/68 | **11** | **8** | 0.763 | 0.563 |
| V5.1 | 0/68 | 0 | 0 | 1.000 | 0.064 |
| V6 shipped | 0/68 | 0 | 0 | 1.000 | 0.064 |
| V6_D | 21/68 | **1** | **2** | 0.947 | 0.432 |
| **P1 (candidate)** | **14/68** | **0** | **0** | **0.989** | **0.298** |

`heldout_ashith_1000` (validation, 4 cuts): V5 onwards and every production arm recover 6/6
with 0 false merges. Legacy and V4: 3/6.

`upload_85833c4c32` (11 cuts): 2/10 for V5 onwards including the candidate, 0 false merges.

`video5_s0`: 4/6, `upload_0e46ae10d1`: 2/2 — candidate identical to V5.1.

---

## 4. The trade-off, three ways

This clip has carried the same dilemma through three phases:

- **V5** recovered 22 of 68 and paid 11 cut false merges and 8 teammate swaps. Too dangerous.
- **V5.1** eliminated the merges by recovering nothing: 0 of 68. Its "0 wrong links" is zero
  out of zero links. Safe and useless.
- **V6** recovered 21 of 68 with 1 false merge and 2 wrong links — nearly V5's recovery at a
  fraction of the damage, but still damage, and the 2 wrong links are F-V6-1.
- **The candidate** recovers 14 of 68 with **0 false merges and 0 wrong links** at precision
  0.989.

So the candidate is the first configuration on this clip to make cross-cut links and get all of
them right. It recovers two-thirds of what V6 did, and none of what it recovers is wrong.

That is the ordering the brief asks for — correctness, then safety, then coverage — and it is
also why gate PG10 fails: pre-declared "material" recovery required the label-free development
segment's unconfirmed share to fall by 0.05, and it fell by 0.041. The coverage half of that
gate passes by a wide margin (+0.234 against the +0.10 required); the second half misses by
0.009. The gate is not relaxed.

---

## 5. What changed at the cut, mechanically

Nothing in cut detection or in the joint assignment. The candidate changes only what a chain
born at a cut is *allowed to do*:

- a chain whose purity is not positively established may not supply a jersey name, so it cannot
  bind itself to a player by a read taken from part of its span;
- it may not anchor a same-kit **exclusion**, so the batch's other teammate chain cannot be
  handed the remaining identity by elimination;
- `production_attribution.json` confirms these two gates have no measured effect on any other
  metric — they only remove the F-V6-1 path.

---

## 6. Not established

- Cut detection accuracy is `NOT_VALIDATED` against humans.
- 54 of 68 returning appearances on the compilation are still not recovered. The main reason is
  not the resolver: one team's two founding chains have no readable printed name at all.
- Every number here is against model-made labels.
