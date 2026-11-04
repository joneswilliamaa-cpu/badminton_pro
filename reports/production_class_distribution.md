# Production class distribution

Taxonomy version `production_9_class_v1`. Nine classes, frozen.

## The funnel

Each column is a strictly narrower set than the one before it.

| class | any source | constructible window | DIRECT + window | human approved | training eligible | matches | players |
|---|---|---|---|---|---|---|---|
| smash | 6005 | 1354 | 1354 | 0 | 0 | 12 | 9 |
| drop | 4847 | 905 | 905 | 0 | 0 | 12 | 9 |
| clear | 5606 | 606 | 606 | 0 | 0 | 12 | 9 |
| drive | 1662 | 868 | 868 | 0 | 0 | 12 | 9 |
| lift | 11507 | 2098 | 2098 | 0 | 0 | 12 | 9 |
| net_shot | 12696 | 2875 | 2875 | 0 | 0 | 12 | 9 |
| high_serve | 1029 | 0 | 0 | 0 | 0 | 0 | 0 |
| flick_serve | 85 | 85 | 85 | 0 | 0 | 12 | 9 |
| low_serve | 3054 | 0 | 0 | 0 | 0 | 0 | 0 |

**Totals** - any source: 46491, constructible window: 8791, DIRECT + window: 8791, human approved: 0, training eligible: **0**.

## Where each class comes from

| class | sources |
|---|---|
| smash | BFMD=1354, RoboflowPoseKeypoints=619, ShuttleSet22=4032 |
| drop | BFMD=905, ShuttleSet22=3942 |
| clear | BFMD=606, ShuttleSet22=5000 |
| drive | BFMD=868, ShuttleSet22=794 |
| lift | BFMD=2098, RoboflowPoseKeypoints=578, ShuttleSet22=8831 |
| net_shot | BFMD=2875, RoboflowPoseKeypoints=559, ShuttleSet22=9262 |
| high_serve | ShuttleSet22=1029 |
| flick_serve | BFMD=85 |
| low_serve | ShuttleSet22=3054 |

## Class imbalance among the samples that have media

- largest: `net_shot` = 2875
- smallest present: `flick_serve` = 85
- ratio: **33.8 : 1**
- classes with **zero** samples that have media: `high_serve`, `low_serve`

## Split counts

Match-disjoint over the 12 BFMD singles matches. Every row in every split is still `training_eligible=false`; a split file does not confer eligibility.

| split | samples | smash | drop | clear | drive | lift | net_shot | high_serve | flick_serve | low_serve |
|---|---|---|---|---|---|---|---|---|---|---|
| train | 5966 | 901 | 613 | 458 | 531 | 1441 | 1968 | 0 | 54 | 0 |
| val | 1159 | 190 | 106 | 45 | 169 | 240 | 387 | 0 | 22 | 0 |
| test | 1666 | 263 | 186 | 103 | 168 | 417 | 520 | 0 | 9 | 0 |

- video leakage: **0**, match leakage: **0**, event leakage: **0**
- players shared across splits: **5** - Players DO appear across splits and this is reported, not hidden. player_independent_split_supported is false, so a match-independent split necessarily shares players. Any metric computed on these splits measures generalisation to new MATCHES, not to new PLAYERS.

