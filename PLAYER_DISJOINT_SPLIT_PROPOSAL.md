# Player-Disjoint Split — Analysis and Proposal

2026-09-15 · **A player-disjoint split is impossible for this corpus. This is proved, not
asserted.**

---

## 1. The proof

A player-disjoint split requires that no player appears in two partitions. Any two matches
sharing a player must therefore land in the *same* partition. That makes the question a
connected-components problem over a graph whose nodes are matches and whose edges join
matches sharing a player: **every component is indivisible**.

Computed from the BFMD annotations (`hit.player_name`), not from filenames:

```
matches                    12
distinct players            9
connected components        1     <- all 12 matches, all 759 rows, one block
player-disjoint possible    FALSE (needs >= 3 components, have 1)
```

**All twelve matches form a single connected component.** Any player-disjoint partition
would have to contain every match, leaving TRAIN or TEST empty. There is no arrangement of
this corpus that separates players across three partitions.

### Why — the player graph

| player | matches | rows |
|---|---|---|
| **Shi Yu Qi** | **7 of 12** | 402 |
| **Anders Antonsen** | **5 of 12** | 388 |
| Chou Tien Chen | 3 | 192 |
| Li Shi Feng | 2 | 165 |
| Wang Zheng Xing | 2 | 65 |
| Lee Chia Hao | 2 | 69 |
| Kunlavut Vitidsarn | 1 | 63 |
| Kodai Naraoka | 1 | 110 |
| Alex Lanier | 1 | 37 |

Shi Yu Qi and Anders Antonsen alone touch **10 of the 12 matches**. They are the bridge
that welds the corpus into one block — which is exactly what an elite-tournament dataset
looks like: the same top players keep meeting each other.

---

## 2. The current split is worse than previously reported

**Correction.** Phase 29 reported "3 of 18 players span partitions". That was derived by
parsing player names out of match *filenames* and is wrong on both numbers.

| | reported | **actual** |
|---|---|---|
| distinct players | 18 | **9** |
| spanning partitions | 3 | **6** |

| player | partitions under the current split |
|---|---|
| **Chou Tien Chen** | **TRAIN + VALIDATION + TEST** |
| **Shi Yu Qi** | **TRAIN + VALIDATION + TEST** |
| Anders Antonsen | TRAIN + TEST |
| Lee Chia Hao | TRAIN + TEST |
| Li Shi Feng | TRAIN + VALIDATION |
| Wang Zheng Xing | VALIDATION + TEST |

**Two thirds of the players appear on both sides of the train/test boundary**, and two of
them appear in all three partitions.

---

## 3. The best achievable alternative

All **531,441** assignments of 12 matches to 3 partitions were enumerated, subject to:
TRAIN largest, no partition below 12% of rows, TRAIN not above 75%. Minimising the number
of players spanning partitions, ties broken deterministically.

```
BEST ACHIEVABLE: 2 of 9 players span partitions   (current: 6)
```

| | rows | matches | rallies | players |
|---|---|---|---|---|
| TRAIN | **460** (60.6%) | 6 | 249 | 7 |
| VALIDATION | **165** (21.7%) | 2 | 97 | 3 |
| TEST | **134** (17.7%) | 4 | 94 | 5 |

| player | partitions |
|---|---|
| **Shi Yu Qi** | TRAIN + VALIDATION + TEST |
| **Anders Antonsen** | TRAIN + TEST |

Every other player is confined to one partition. **Shi Yu Qi and Anders Antonsen cannot be
isolated at any cost** — between them they are in 10 of 12 matches, so no valid three-way
split avoids splitting at least these two.

### Class counts under the proposal

| class | TRAIN | VALIDATION | TEST |
|---|---|---|---|
| `net_shot` | 215 | 66 | 68 |
| `lift` | 91 | 44 | 26 |
| `smash` | 47 | 14 | 7 |
| `drop` | 41 | 18 | 14 |
| `clear` | 40 | 12 | 11 |
| `drive` | 26 | 11 | 8 |

Every class is present in all three partitions. **`smash` (7) and `drive` (8) in TEST are
very thin** — a per-class F1 on 7 samples carries an error bar wider than most differences
worth measuring.

---

## 4. Trade-off, stated plainly

| | current | proposed |
|---|---|---|
| players spanning | **6 of 9** | **2 of 9** |
| players in all three partitions | 2 | 1 |
| TEST rows | 152 | 134 (−18) |
| TEST matches | 3 | 4 |
| VALIDATION rows | 150 | 165 |

The proposal cuts player leakage by two thirds at a cost of 18 test rows. **It does not
eliminate leakage**, and no split of this corpus can.

---

## 5. What this means for any future result

Because Shi Yu Qi and Anders Antonsen necessarily appear in both TRAIN and TEST:

> **Any evaluation on this corpus measures performance on strokes played by players the
> model has already seen. It does not measure generalisation to unseen players, and must
> not be reported as if it did.**

An individual's technique is stable across matches — swing path, contact height, court
positioning — and the 19-feature schema is motion and geometry, precisely the channel that
carries personal style. A model can score well by recognising *who* is playing rather than
*what* they played.

Reporting an accuracy figure from this corpus without that sentence attached would be
technically true and substantively misleading.

---

## 6. Decision required

**Neither split is approved, and I did not adopt either.** The existing split is untouched:
`TRAINING_DATASET_SPLIT.json` still holds the 457/150/152 assignment, and the proposal above
lives only in this document and `PLAYER_DISJOINT_SPLIT_PROPOSAL.json`.

The decision is:

1. **Accept the proposed split** (2 spanning players) and label every result as limited to
   seen players; or
2. **Keep the current split** (6 spanning players) with the same caveat, more strongly; or
3. **Acquire more matches** with disjoint players — the only route to a genuinely
   player-disjoint evaluation; or
4. **Abandon player-disjoint evaluation** for this corpus and state so explicitly in every
   downstream report.

Owner: **UNASSIGNED**. This is an engineering/governance decision about evaluation validity,
and no owner for the split policy is recorded.

```
PLAYER_DISJOINT_POSSIBLE = false
CONNECTED_COMPONENTS = 1
CURRENT_SPANNING_PLAYERS = 6 of 9
BEST_ACHIEVABLE_SPANNING_PLAYERS = 2 of 9
SPLIT_ADOPTED = none
LEAKAGE_CHECKS_PASSED = false
```
