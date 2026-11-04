# Player identity V5.1 - same-kit teammates

Labels are model-made. "Team" means one kit.

## 1. Per-team metrics (IDF1 / coverage / same-team false merges)

| clip | team | legacy | V4 | V5 | V5.1 (shipped) |
|---|---|---|---|---|---|
| upload_85833c4c32 (dev) | SHETTY team | 0.303 / 0.395 / 3 | 0.392 / 0.385 / 1 | 0.414 / 0.312 / 1 | 0.414 / 0.312 / 1 |
| | NAVY team | 0.322 / 0.553 / 3 | 0.319 / 0.623 / 3 | 0.401 / 0.733 / 3 | 0.404 / 0.720 / 3 |
| heldout_compilation_560 (dev, F-V5-1) | NAVY | 0.113 / 0.114 / 0 | 0.113 / 0.114 / 0 | 0.519 / 0.642 / **2** | 0.112 / 0.059 / **0** |
| | LIGHTBLUE | 0.122 / 0.144 / 1 | 0.122 / 0.144 / 1 | 0.587 / 0.478 / **2** | 0.131 / 0.070 / **0** |
| heldout_ashith_1000 (validation) | YELLOW | 0.810 / 0.680 / 0 | 0.810 / 0.680 / 0 | 0.997 / 0.993 / 0 | 0.997 / 0.993 / 0 |
| video5_s0 (regression) | A | 0.582 / 0.771 / 0 | 0.582 / 0.771 / 0 | 0.704 / 0.771 / 0 | 0.704 / 0.771 / 0 |
| upload_acde4ff912 (regression) | NAVY, RED | 1.0 / 1.0 / 0 | 1.0 / 1.0 / 0 | 1.0 / 1.0 / 0 | 1.0 / 1.0 / 0 |

**Reading.**

- On the compilation, V5.1 removes every same-team merge V5 made (4 -> 0). It also removes the
  right same-kit links: both teams fall back to about V4's IDF1, with half V4's coverage.
- On the validation clip (YELLOW, one same-kit team) V5.1 keeps V5's 0.997. There the teammates
  are told apart on their own evidence, or their links are not same-kit decisions at all.
- The development clip's 3 NAVY same-team merges come from within-shot decisions shared by every
  arm, not from cross-cut links.

## 2. How V5.1 decides between teammates

| situation | V5 | V5.1 |
|---|---|---|
| shirt, shorts and gallery saturate at 1.0 for both teammates | pose + history decide | they cannot create a margin; only appearance-type evidence (shirt, lower body, ReID) does |
| the true teammate is removed by the cross-team guard (raw 0.795 < 0.80) | the other teammate is forced onto the wrong player | the removed teammate still competes; the decision stays unresolved |
| the joint margin comes from the "new player" column | counted as evidence | ignored: the margin is measured against the teammate |
| one teammate decisive, the other on screen with it after the cut | joint assignment | the other follows by EXCLUSION (no gallery write) |
| the colour evidence leans the wrong way (C10.P44: 0.167, 5/5 windows) | confirmed | unresolved unless the margin >= 0.3546 |
| a wrong commit | writes the teammate's crops into the gallery | no write from exclusion or the first post-cut frames; a CLOSER_TO_TEAMMATE check on shirt + lower body |

## 3. The calibration and its consequence

The rule was declared before the run (`player_identity_v5_1_calibrate.py`): the largest decisive
own margin of a WRONG link + 0.05, iterated until development shows no wrong link.

| iteration | limit | wrong links | right links |
|---|---|---|---|
| 0 | 0 | 4 (C10.P42 0.128, C10.P44 0.125, C11.P47 0.305, C13.P55 0.116) | 29 |
| 1 | **0.3546** | **0** | 3 |

**Risk curve on development data** (`v5_1_limit_scan_dev.json`, arm E with the selected B/C
values):

| limit | wrong | right | wrong decisions above the limit |
|---|---|---|---|
| 0.05-0.10 | 7 | 28-30 | scene 10 pair, recoveries |
| 0.13 | 6 | 27 | |
| 0.17-0.20 | 4 | 14-15 | C10.P44 at 0.222, C17.P73 at 0.255 |
| 0.21-0.29 | 2 | 11-18 | **C17.P73 at 0.297**: the colour evidence leaned the wrong way by 0.30 with clean galleries |
| 0.30 | 0 | 11 | |
| 0.3546 (selected) | 0 | 3 | |

**What the curve shows.**

- On this footage the teammates' colour evidence can be wrong by a margin of 0.30. No colour
  threshold that stays clear of that leaves useful recall.
- The smallest error-free limit (0.30) would have kept 11 right links instead of 3. It was not
  chosen after the fact, because the pre-registered rule stands.
- Neither value makes V5.1 admissible: both fail DG6 on the same-kit compilation.

## 4. What would separate same-kit teammates

| signal | on this footage | status |
|---|---|---|
| shirt / shorts colour | saturates for one kit (teammate AUC 0.56) | measured, useless between teammates |
| shins / shoes colour | sometimes discriminating (knee supports, shoe colour) but inverted in scenes 10 and 17 (shins -0.20) | measured, unreliable |
| pose proportions | right as often as wrong | measured, chance |
| court position across a cut | 51% (nearest last position) | measured, chance |
| tracker continuity | 55% for teammates on the compilation, 100% elsewhere | used for inertia only |
| learned person-ReID | - | **no approved model** (config/reid_models.json is empty) |
| printed names on shirts (the label protocol's main cue) | - | **no jersey-name OCR** is wired or approved |

**Recommendation for V5.2.** The missing piece is a discriminating identity signal, not a
threshold.

- Candidates: an approved person-ReID checkpoint, or a jersey-name OCR channel. Each must be
  licence- and provenance-checked and never silently downloaded.
- Develop it on new labelled development footage.
