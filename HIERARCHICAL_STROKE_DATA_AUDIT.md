# Hierarchical stroke — data audit

Measured from the actual files. Machine-readable in `reports/hierarchical_data_mapping.json`.

## Per-model evidence

### Stroke family classifier — data sufficient, licence blocked

| | |
| --- | --- |
| SERVE | **918** (`serve` 833 + `flick_serve` 85) |
| NON_SERVE | **10,383** (8,706 in-taxonomy + 1,677 off-taxonomy) |
| Matches | 12 |
| Imbalance | **1 : 11.3** — recorded, not rebalanced |

The family question is answerable from labels that already exist: BFMD's `serve` is
ambiguous as to *subtype* and completely unambiguous as to *family*.

Off-taxonomy labels (block, net_kill, press, push) are valid NON_SERVE evidence here.
Excluding them would teach the model that only six stroke types exist.

### Non-serve stroke classifier — data sufficient, licence blocked

| Class | Examples | Matches |
| --- | --- | --- |
| Net Shot | 2,875 | 12 |
| Lift | 2,098 | 12 |
| Smash | 1,354 | 12 |
| Drop | 905 | 12 |
| Drive | 868 | 12 |
| Clear | 606 | 12 |
| **Total** | **8,706** | |

**All six classes appear in all 12 matches**, so any match-level split gives every class
train/validation/test evidence. Imbalance 4.7 : 1 (Net Shot : Clear) — recorded, not
rebalanced.

### Serve subtype classifier — data insufficient

| Class | Approved |
| --- | --- |
| High Serve | **0** |
| Flick Serve | **0** (85 labelled, unapproved under `REVIEW_REQUIRED`) |
| Low Serve | **0** |

Review pool: 918 events, all PENDING, all media-eligible.

## Licence gate

| Dataset | Status | Production training |
| --- | --- | --- |
| BFMD | **RESTRICTED** | **BLOCKED** |
| ShuttleSet22 | APPROVED (MIT) | permitted — but **no media**, so 0 examples |
| CoachAI Track 1 | UNKNOWN | blocked, never fetched |
| BadmintonDB | UNKNOWN | blocked, not on disk |

## Player overlap — reported separately, as required

9 distinct players across 12 matches; 6 appear in more than one.

| Player | Matches |
| --- | --- |
| Shi Yu Qi | **7** |
| Anders Antonsen | 5 |
| Chou Tien Chen | 3 |
| Li Shi Feng | 2 |
| Wang Zheng Xing | 2 |

**`player_independent_split_supported: false`.** Match-level splitting is established and
gives match independence. It does not give player independence, and no split of these 12
matches can.
