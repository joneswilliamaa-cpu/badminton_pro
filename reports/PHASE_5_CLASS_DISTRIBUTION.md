# Phase 5 — class distribution

Two tiers, because they differ and the difference is the finding.

- **aligned** (`T2`) — Phase 4's *technically ready*: a class, a valid 31-frame window, alignment PASS, a known identity. **29589 events.**
- **feature-ready** (`T3`) — a (31, 104) tensor can actually be built by the project's own feature pipeline. **8214 events. Only these are training candidates.**

## Feature-ready (T3) — the training-candidate pool

| class | events | % of pool | videos | matches | players | sources | complete windows | with missing evidence |
|---|---|---|---|---|---|---|---|---|
| Smash | **1267** | 15.4% | 12 | 12 | 9 | BFMD 1267 | 1252 | 15 |
| Drop | **866** | 10.5% | 12 | 12 | 9 | BFMD 866 | 862 | 4 |
| Clear | **584** | 7.1% | 12 | 12 | 9 | BFMD 584 | 581 | 3 |
| Drive | **786** | 9.6% | 12 | 12 | 9 | BFMD 786 | 765 | 21 |
| Lift | **1965** | 23.9% | 12 | 12 | 9 | BFMD 1965 | 1915 | 50 |
| Net Shot | **2688** | 32.7% | 12 | 12 | 9 | BFMD 2688 | 2524 | 164 |
| High Serve | **0** | 0.0% | 0 | 0 | 0 | — | 0 | 0 |
| Flick Serve | **58** | 0.7% | 11 | 11 | 9 | BFMD 58 | 0 | 58 |
| Low Serve | **0** | 0.0% | 0 | 0 | 0 | — | 0 | 0 |

**High Serve = 0. Low Serve = 0.** Neither is hidden: both rows are shown at zero.

*Complete window* = the hitter's pose (`player.present`) **and** the shuttle (`shuttle.present`) are present on all 31 frames, measured from the tensor itself. Incomplete windows are not errors: missing evidence is masked by the presence flags, not imputed.

## Aligned (T2) — for comparison

| class | events | videos | matches | players | sources |
|---|---|---|---|---|---|
| Smash | 3448 | 48 | 48 | 33 | BFMD 1354, ShuttleSet 2094 |
| Drop | 3758 | 48 | 48 | 33 | BFMD 905, ShuttleSet 2853 |
| Clear | 3106 | 48 | 48 | 33 | BFMD 606, ShuttleSet 2500 |
| Drive | 2274 | 48 | 48 | 33 | BFMD 868, ShuttleSet 1406 |
| Lift | 6691 | 48 | 48 | 33 | BFMD 2098, ShuttleSet 4593 |
| Net Shot | 9107 | 48 | 48 | 33 | BFMD 2875, ShuttleSet 6232 |
| High Serve | 0 | 0 | 0 | 0 | — |
| Flick Serve | 85 | 12 | 12 | 9 | BFMD 85 |
| Low Serve | 1120 | 33 | 33 | 26 | ShuttleSet 1120 |

**Low Serve is 1120 aligned and 0 feature-ready.** Every one comes from ShuttleSet, whose videos carry no per-frame pose, shuttle or court evidence. The brief's figure of 1,120 is the aligned count, not a trainable one.
