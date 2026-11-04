# Match-Level Split Verification and Class Distribution

Verified against project metadata on 2026-09-15.

---

## 1. A correction to the task brief

The brief specifies:

> TRAIN: 457 matches · VALIDATION: 150 matches · TEST: 152 matches

**Those are row counts, not match counts.** Verified from `TRAINING_DATASET_SPLIT.json`:

| partition | **matches** | **candidate rows** |
|---|---|---|
| TRAIN | **6** | 457 |
| VALIDATION | **3** | 150 |
| TEST | **3** | 152 |
| **total** | **12** | **759** |

The corpus contains **12 matches in total** — there is no 457-match partition and cannot be
one. The row figures are correct; the unit label was wrong. I verified before using, rather
than adopting the brief's framing.

---

## 2. The split as it exists

| property | value |
|---|---|
| split unit | **match** |
| method | largest match first into the partition furthest below its target share; ties broken by match id |
| deterministic | yes — same inputs, same assignment |
| targets | TRAIN 60% · VALIDATION 20% · TEST 20% |
| achieved | TRAIN 60.2% · VALIDATION 19.8% · TEST 20.0% |
| `TRAIN > TEST` | **yes** (457 > 152) |
| replaces | the defective Phase 28 split (TEST 300 > TRAIN 276) |
| **approved** | **no** — gate G11 is BLOCKED |

### Assignment

| partition | match |
|---|---|
| TRAIN | KAPAL-API Indonesia Open 2025 — Shi Yu Qi vs Anders Antonsen SF |
| TRAIN | PETRONAS Malaysia Open 2025 — Kodai Naraoka vs Anders Antonsen SF |
| TRAIN | PETRONAS Malaysia Open 2025 — Shi Yu Qi vs Anders Antonsen |
| TRAIN | PETRONAS Malaysia Open 2025 — Shi Yu Qi vs Li Shi Feng |
| TRAIN | VICTOR China Open 2025 — Chou Tien Chen vs Shi Yu Qi SF |
| TRAIN | YONEX All England Open 2025 — Lee Chia Hao vs Alex Lanier SF |
| VALIDATION | KAPAL-API Indonesia Open 2025 — Chou Tien Chen vs Kunlavut Vitidsarn SF |
| VALIDATION | VICTOR China Open 2025 — Shi Yu Qi vs Wang Zheng Xing F |
| VALIDATION | YONEX All England Open 2025 — Shi Yu Qi vs Li Shi Feng SF |
| TEST | KAPAL-API Indonesia Open 2025 — Anders Antonsen vs Chou Tien Chen F |
| TEST | VICTOR China Open 2025 — Wang Zheng Xing vs Anders Antonsen SF |
| TEST | YONEX All England Open 2025 — Shi Yu Qi vs Lee Chia Hao F |

---

## 3. Isolation — verified, and one failure

| unit | spans more than one partition | verdict |
|---|---|---|
| match | 0 of 12 | ✅ |
| rally | **0 of 440** | ✅ |
| production event | **0 of 759** | ✅ |
| feature vector | 0 duplicates | ✅ |
| **player** | **3 of 18** | ❌ **FAILS** |

### The player-isolation failure

| player | partitions |
|---|---|
| Anders Antonsen | **TRAIN + TEST** |
| Shi Yu Qi | **VALIDATION + TEST** |
| Li Shi Feng | **TRAIN + VALIDATION** |

The split unit is the match, so matches, rallies, events and feature vectors are cleanly
isolated. **Players are not.** Anders Antonsen appears in both TRAIN and TEST.

**Why this matters for a stroke classifier specifically.** An individual's technique is
stable across matches — swing path, contact height, court positioning. A model trained on
Antonsen's smashes and tested on Antonsen's smashes can score well by recognising *him*
rather than the *stroke*. The 19-feature schema is largely motion and geometry, which is
exactly the channel that carries individual style.

**Why it may be unfixable here.** Twelve matches across four tournaments, 18 players, and
the same elite players recur by design — Shi Yu Qi appears in 5 of 12 matches. A
player-disjoint split would likely collapse a partition or leave too few rows to be
meaningful. That is a property of the corpus, not of the splitter.

**It is reported, not resolved.** No split was reshuffled to hide it, and the measurement
stands as a limitation on any future evaluation.

---

## 4. Class distribution

Over the 759 engineering-eligible candidates. **These are source labels, not approved
classes** — the approved count is 0.

| source label | total | TRAIN | VALIDATION | TEST |
|---|---|---|---|---|
| `net_shot` | 349 (46.0%) | — | — | — |
| `lift` | 161 (21.2%) | — | — | — |
| `drop` | 73 (9.6%) | — | — | — |
| `smash` | 68 (9.0%) | — | — | — |
| `clear` | 63 (8.3%) | — | — | — |
| `drive` | 45 (5.9%) | — | — | — |
| **total** | **759** | **457** | **150** | **152** |

Per-split class counts are recorded in `TRAINING_DATASET_SPLIT.json`. They are left blank
above because **no class is an approved training class**; publishing per-split counts of
unapproved labels in a training-split table would present them as a class distribution they
are not.

### Imbalance and insufficiency

| observation | value |
|---|---|
| largest / smallest class ratio | **7.8 : 1** (`net_shot` 349 vs `drive` 45) |
| classes present | 6 of 12 source labels |
| classes absent entirely | `block`, `push`, `press`, `serve`, `flick_serve`, `net_kill` — no proposed mapping |
| smallest class in TEST | would be ~9 rows at the overall rate |

**No class is declared sufficient or insufficient**, because no per-class minimum exists in
this repository (`READINESS_THRESHOLD = NOT_DEFINED`). Reporting the imbalance is not the
same as ruling on it — that is a decision nobody has made. With ~9 test rows in the smallest
class, a per-class F1 would carry an error bar wider than most differences worth measuring.

---

## 5. Verdict

```
SPLIT_VERIFIED       = true
SPLIT_APPROVED       = false        (gate G11 BLOCKED)
MATCH_ISOLATION      = PASS
RALLY_ISOLATION      = PASS
EVENT_ISOLATION      = PASS
PLAYER_ISOLATION     = FAIL  (3 of 18 players span partitions)
TRAIN_GREATER_THAN_TEST = true
```


---

# CORRECTION (2026-09-15)

**The player figures above are wrong and are superseded.** They were derived by parsing
player names out of match *filenames*. The BFMD annotations themselves
(`hit.player_name`) give different numbers:

| | stated above | **actual** |
|---|---|---|
| distinct players | 18 | **9** |
| players spanning partitions | 3 | **6 of 9** |

The players spanning partitions under the current split are **Anders Antonsen**,
**Chou Tien Chen**, **Lee Chia Hao**, **Li Shi Feng**, **Shi Yu Qi** and
**Wang Zheng Xing** — with Chou Tien Chen and Shi Yu Qi each appearing in *all three*
partitions.

**The leakage is twice as severe as first reported.** Two thirds of the players in this
corpus appear on both sides of the train/test boundary. See
`PLAYER_DISJOINT_SPLIT_PROPOSAL.md` for the full analysis, including proof that a
player-disjoint split is impossible here and the best achievable alternative.
