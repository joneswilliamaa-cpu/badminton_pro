# Stroke Classification — Leakage and Data Quality Report

Verified 2026-09-15. **`LEAKAGE_CHECKS_PASSED = false`.**

---

## 1. Result

| check | scope | result |
|---|---|---|
| Duplicate feature vectors | 759 candidates | **PASS** — 0 |
| Duplicate sample ids | 759 candidates | **PASS** — 0 |
| One event → one annotation | 759 candidates | **PASS** — 0 events with 2+ |
| Cross-video joins | 759 candidates | **PASS** — 0 |
| Match isolation across splits | 12 matches | **PASS** — 0 span |
| Rally isolation across splits | 440 rallies | **PASS** — 0 span |
| Event isolation across splits | 759 events | **PASS** — 0 span |
| Feature vector across splits | 759 candidates | **PASS** — 0 |
| Provenance completeness | 759 candidates | **PASS** — 0 incomplete |
| Missing values never zero-filled | 759 candidates | **PASS** — complete vectors only |
| Source-label leakage into selection | selection rule | **PASS** — keys on status, completeness, mapping availability |
| **Player isolation across splits** | 18 players | **FAIL** — 3 span partitions |
| **Corpus-level contradictory ownership** | 11,301 annotations | **FAIL** — 662 events carry contradictory labels |

**Eleven pass, two fail.** Both failures are reported rather than waived.

---

## 2. Failure 1 — player leakage across partitions

| player | partitions |
|---|---|
| Anders Antonsen | TRAIN + TEST |
| Shi Yu Qi | VALIDATION + TEST |
| Li Shi Feng | TRAIN + VALIDATION |

The split unit is the match, so every *structural* unit is isolated. Players are not, and
for a stroke classifier that is the leakage channel that matters most: individual technique
is stable across matches, and the 19-feature schema is motion and geometry — exactly where
personal style lives. A model could score well on TEST by recognising the player.

**Not fixable within this corpus without cost.** 12 matches, 18 players, and elite players
recur by design — Shi Yu Qi is in 5 of 12 matches. A player-disjoint split would likely
empty a partition.

**Consequence:** any future held-out metric must be read with this stated, or the split must
be redesigned and re-approved first.

---

## 3. Failure 2 — corpus-level contradictory ownership

`no_feature_record_reused_across_conflicting_labels` fails: **662 project contact events are
matched by BFMD annotations carrying different labels** (Phase 24; `block + smash` is the
largest pair at 249).

Those events are **excluded** from the 759 candidates, so the candidate set itself is clean.
The corpus defect stands, and the check is corpus-level.

Reporting "all leakage checks pass on the candidate set" without that sentence would be true
and misleading.

---

## 4. Data quality of the 759 candidates

| property | value |
|---|---|
| complete 19-feature vectors | 759 / 759 (100%) |
| partial or unavailable vectors | 0 — excluded upstream |
| corrupted or unparseable records | 0 |
| feature schema | `stroke_feature_schema/1`, 19 features, unchanged |
| missing-value policy | absent stays absent; never zero-filled |
| provenance | match, rally key, event id, feature record id, schema version on every row |
| source identifier separation | `source_rally_key` throughout; never `rally_id` |
| `DEFENCE` rows | **0** |
| rows with an approved label | **0** |

---

## 5. Known limitations carried from earlier phases

| limitation | state |
|---|---|
| ENG-002 detector recall | root cause identified, remediation **UNRESOLVED** — 3,614 annotations have no project event; at those contacts the shuttle never comes within the proximity criterion of any detected racket (median gap 0.497 racket diagonals vs 0.0 matched) |
| ENG-003 matching window | **EXPERIMENTAL_ONLY** — ±9 measured, unapproved; production remains ±15 |
| ENG-001 duplicate-contact ownership | **UNRESOLVED** |
| Player identity on events | **UNAVAILABLE** — local `track_id` only; no track → player mapping |
| Two BFMD label sources | disagree on 10 of 12 labels (11,749 vs 11,301) |
| Class imbalance | 7.8 : 1; no per-class minimum exists to judge it against |
| 12 failed rallies | excluded; 219 annotations inside them never processed |

---

## 6. Verdict

```
LEAKAGE_CHECKS_PASSED = false
CHECKS_PASSED = 11 of 13
FAILING = player_isolation_across_splits, corpus_contradictory_ownership
```

Neither failure was waived, hidden, or resolved by reshuffling. The candidate set is clean
at its own level; the dataset is not certifiable as leakage-free until the player-isolation
question is answered by whoever owns the split policy.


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
