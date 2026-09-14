# BFMD Acquisition + Annotation Audit

Phase 15. Generated 2026-09-11T12:58:36.114300+00:00.

```
BFMD_FOUND                        YES
BFMD_VERSION                      NO_TAGGED_RELEASE (commit c7c7e8e4c815)
BFMD_RECORDS                      11,301
BFMD_MATCHES                      12
BFMD_TRAINING_READY               False
STROKE_CLASSIFIER_TRAINING_READY  False
FIT_CALLS                         0
```

BFMD is real, it is large, and it contains **8,706 shots in six classes spelled exactly
like six of this project's seven targets**. It is the most useful external corpus this
project has found, and it does not make the stroke classifier trainable. Those two
statements are both true and the rest of this document keeps them apart.

---

## 1. Source and licence

```
repository      https://github.com/Ning-D/BFMD
commit          c7c7e8e4c815085dda42746f16e07f1172503312
dataset page    https://ning-d.github.io/BFMD-Dataset/
download        https://drive.google.com/drive/folders/1wQr4DpMbx-e8jFnvOH9WUJXxfXgTC1IJ
paper           BFMD: A Full-Match Badminton Dense Dataset for Dense Shot Captioning, Ding, Fujii & Tamaki, CVPR 2026 Workshops (CVSports), pp. 9909-9918
```

**The GitHub repository contains no dataset.** It holds 11 files — a VideoMAE captioning
model, training scripts, and two short demo clips. Every annotation lives in a Google
Drive folder, which is the mechanism the project's own README documents.

Two provenance facts worth recording plainly:

```
VERSION    NO_TAGGED_RELEASE — no release, no tag. The commit hash IS the version.
LICENCE    NO_SPDX_LICENCE_DECLARED — the repository carries no licence file at all.
```

The dataset page states the terms: *provided solely for non-commercial academic research
and must not be redistributed*; video copyright belongs to BWF TV. Those terms bind what
this project may do with it, and they are recorded rather than summarised.

```
dataset_digest  f3c60947b8fe6ddb9c43639319f584030cf6f23943d7cc90da2ccf046a44c029
```

That digest is SHA-256 over the sorted `path:file-digest` lines, so it does not depend on
walk order, install location or download time. Two people can compare one hex string and
know whether they audited the same bytes.

## 2. What was acquired

```
files       120
bytes       1,825,406,708
videos      NONE — the package redistributes none and the audit needed none
```

- `caption` — 12 files
- `court` — 12 files
- `court_perframe` — 12 files
- `hit_inferred` — 12 files
- `hits_doubles` — 7 files
- `metadata` — 12 files
- `package_root` — 5 files
- `player_bbox` — 12 files
- `pose` — 12 files
- `shot_type` — 12 files
- `shuttle` — 12 files

## 3. Structure

Granularities present: EVENT_LEVEL, FRAME_LEVEL, MATCH_LEVEL.

**Three coordinate systems in one package**, and no file states its own unit — only the
README does:

| annotation | units |
|---|---|
| `court`, `court_perframe`, `pose.bbox` | pixels |
| `pose.keypoints` | normalised 0–1 |
| `player_bbox`, `shuttle` | percent 0–100 |

An importer that does not carry the unit explicitly per annotation type will silently mix
them. The frame index is consistent throughout: 0-based decode order, and the shuttle
layer records the shift that produced it — *"0-based decode order (shifted -1 from 1-based Label Studio export, 2026-07-10)"*.

## 4. Raw shot labels

Verbatim, from `hit_inferred` — **11,301 records, 12 distinct labels**.
Nothing lower-cased, merged, renamed or discarded.

| raw_label | count | share | matches | rallies |
|---|---|---|---|---|
| `net_shot` | 2875 | 25.44% | 12 | 850 |
| `lift` | 2098 | 18.56% | 12 | 824 |
| `smash` | 1354 | 11.98% | 12 | 716 |
| `block` | 919 | 8.13% | 12 | 529 |
| `drop` | 905 | 8.01% | 12 | 477 |
| `drive` | 868 | 7.68% | 12 | 456 |
| `serve` | 833 | 7.37% | 12 | 831 |
| `clear` | 606 | 5.36% | 12 | 328 |
| `push` | 510 | 4.51% | 12 | 379 |
| `press` | 155 | 1.37% | 12 | 132 |
| `net_kill` | 93 | 0.82% | 12 | 92 |
| `flick_serve` | 85 | 0.75% | 12 | 85 |

### The two label sources disagree

BFMD ships the shot labels **three times**: the `shot_type` manual timeline, the
`hit_inferred` list, and a copy inside `caption`. `caption` and `hit_inferred` agree
record-for-record on all 12 files. The manual timeline does not:

```
shot_type typed intervals   11,749
hit_inferred records        11,301
difference                  +448
```

Neither is corrected against the other here. `hit_inferred` is used as authoritative
because the README names it so, it carries a player and a rally on every record, and it
agrees with the caption layer.

### The doubles contribute nothing

The 7 doubles matches carry generic hit markers only — `hit`, `bounce`, `net_hit` — and
**zero typed shot labels**. They add 5,450 hit events and cannot supply a single training
row for a stroke classifier.

## 5. Target taxonomy coverage

| target | BFMD label | lexical_state | count | mapping_status |
|---|---|---|---|---|
| SMASH | smash | DIRECT_MATCH | 1354 | NOT_AUTHORISED |
| CLEAR | clear | DIRECT_MATCH | 606 | NOT_AUTHORISED |
| DROP | drop | DIRECT_MATCH | 905 | NOT_AUTHORISED |
| DRIVE | drive | DIRECT_MATCH | 868 | NOT_AUTHORISED |
| LIFT | lift | DIRECT_MATCH | 2098 | NOT_AUTHORISED |
| NET_SHOT | net_shot | DIRECT_MATCH | 2875 | NOT_AUTHORISED |
| DEFENCE | — | NO_MATCH | — | NOT_AUTHORISED |

| unmatched BFMD label | count | state |
|---|---|---|
| `block` | 919 | POSSIBLE_MAPPING_REQUIRES_DOMAIN_REVIEW |
| `serve` | 833 | NOT_APPLICABLE |
| `push` | 510 | POSSIBLE_MAPPING_REQUIRES_DOMAIN_REVIEW |
| `press` | 155 | POSSIBLE_MAPPING_REQUIRES_DOMAIN_REVIEW |
| `net_kill` | 93 | POSSIBLE_MAPPING_REQUIRES_DOMAIN_REVIEW |
| `flick_serve` | 85 | NOT_APPLICABLE |

**Six exact spellings, and not one authorised mapping.** These are two independent axes
and this audit never collapses them:

- `lexical_state` — does it spell the same. Measured here.
- `mapping_status` — may we use it. **NOT_AUTHORISED everywhere**, including all six.

The reason is not caution. Every one of this project's seven stroke definitions is still
**PENDING** — no domain reviewer has approved what CLEAR means *here*. A mapping is a
claim that two definitions agree, and one side of every such claim does not exist yet.

## 6. The refusals

| proposed | applied |
|---|---|
| `block` → DEFENCE | refused |
| `push` → DRIVE | refused |
| `net_kill` → NET_SHOT | refused |
| `hit` → ANY_STROKE | refused |
| `press` → DEFENCE | refused |
| `forehand` → CLEAR | refused |
| `backhand` → DRIVE | refused |

**block → DEFENCE is the one that matters.** BFMD has 919 `block` records; this project
has DEFENCE with no corpus behind it. The arithmetic is inviting and the equation is not
established.

A block is a specific reply - a short, soft return of a smash, usually played in front of the body toward the net. DEFENCE, as this project declares it, has no approved definition yet, so there is nothing for `block` to be equal to. Mapping the two would not be a translation; it would be an act of definition, performed by a script, for the one class in the taxonomy that has no evidence behind it.

```
DEFENCE_COUNT = NOT_ESTABLISHED
```

Not zero. Zero would claim BFMD contains no defensive shots, which is false and is not
what was measured.

## 7. Exact class counts

| target | BFMD label | raw | matches | rallies | sets | players | contact frames |
|---|---|---|---|---|---|---|---|
| SMASH | smash | 1354 | 12 | 716 | 29 | 9 | 1354 |
| CLEAR | clear | 606 | 12 | 328 | 29 | 9 | 606 |
| DROP | drop | 905 | 12 | 477 | 29 | 9 | 905 |
| DRIVE | drive | 868 | 12 | 456 | 29 | 9 | 868 |
| LIFT | lift | 2098 | 12 | 824 | 29 | 9 | 2098 |
| NET_SHOT | net_shot | 2875 | 12 | 850 | 29 | 9 | 2875 |
| **BLOCK** | block | 919 | 12 | 529 | 29 | 9 | 919 |

```
in the six direct classes   8,706
block                       919
unresolved                  1,676   (serve 833, push 510, press 155, net_kill 93, flick_serve 85)
total                       11,301
```

## 8. Duplicates

```
raw_records              11,301
unique_records           11,301
duplicate_records        0
match+frame collisions   0
fingerprint collisions   0
```

Clean. BFMD publishes **no shot identifier**, so identity had to be reconstructed from
`(match, set, rally, frame, label, player)`; nothing was deduplicated.

One stray file: `metadata\YONEX-All-England-Open-2025-Lee-Chia-Hao-TPE-vs.-Alex-Lanier-FRA-SF.json.bak`.
A `.json.bak` shipped in the release. It is excluded from every count here — counting it
would have produced a thirteenth match that does not exist.

## 9. Splits

```
SPLIT_STATUS = NOT_PROVIDED
train_matches = None   validation_matches = None   test_matches = None
```

Null, not zero — a split that does not exist has no sizes. No split was invented.

The authoritative grouping unit is `match_id`. Rally numbering **restarts every game**, so
a rally is identified only by (match, game, rally) together.

### The finding that matters for whoever builds a split

```
distinct players              9
matches                       12
players in >1 match           6
```

- Shi Yu Qi — 7 of 12 matches
- Anders Antonsen — 5 of 12 matches
- Chou Tien Chen — 3 of 12 matches
- Li Shi Feng — 2 of 12 matches
- Wang Zheng Xing — 2 of 12 matches

**A match-level split is not player-disjoint.** Nine players produce twelve matches and one
appears in seven. Split by match and the same player still appears on both sides, so a
classifier can learn a person's habits and have it scored as stroke recognition.

## 10 & 11. Pose

```
persons           623,611
keypoint entries  10,601,387
keypoints/person  17 (uniform: True)
frames w/ 1 person 11,857   w/ 2 persons 305,877
```

### The keypoint order is declared nowhere

```
keypoint_names    NOT_DECLARED_IN_THE_DATA
keypoint_order    ASSERTED_BY_README_PROSE_ONLY
```

This is the single most important pose finding. **No BFMD pose file declares a joint name
or an ordering anywhere.** The COCO-17 order comes from one README sentence and from
nothing in the data. A permutation could not be detected by reading the files — so an
importer must pin the assumed order explicitly and treat it as an assumption.

Compare with our own corpus, where the order is re-derived from the category declarations
and verified against the model's own metadata. Here there is nothing to verify against:

```
counts agree          True
orders comparable     False
reordering required   UNKNOWN_UNTIL_BFMD_DECLARES_AN_ORDER
mapping_version       None
```

**No keypoint was permuted, renamed or reindexed.**

### Quality

```
confidence      min 0.0068   max 1.1994   mean 0.7019
exceeds 1.0     True  → a heatmap score, NOT a probability
visibility      NOT_MEASURED — BFMD publishes no visibility or occlusion flag
missing joints  null keypoints 0, zero-coords 0
missing rate    NOT_MEASURED
left/right      NOT_MEASURED
player identity UNAVAILABLE
```

Three things must not be inferred from that table:

1. **A missing-joint rate of 0 is not available.** Every person carries all 17 joints with
   a score; there is no "absent joint" representation, so the rate is NOT_MEASURED.
2. **A low confidence is not an occlusion statement.** BFMD ships no visibility field.
3. **Left/right reliability is unmeasured, not good.** This project measured an 11.4%
   whole-person mirror rate on its *own* pose. No equivalent measurement exists for BFMD.

And a pose frame holds an **unlabelled list of persons** — nothing says which entry is
which player, or which is the hitter.

Also worth noting: 115 x-coordinates and
333 y-coordinates fall outside 0–1, so the
normalisation is not a guarantee. An importer that clamps silently would hide it.

## 12. Shot ↔ pose alignment

```
shots checked   11,301
EXACT           10,871   96.19%
WITHIN_WINDOW   87   0.77%
UNALIGNED       343   3.04%
```

Alignment is essentially free — both layers key to the same 0-based decode frame numbering
of the same file. **No frame was shifted.** The UNALIGNED residue is hits annotated just
outside the pose rally interval, reported with its measured offset rather than nudged.

## 13. Player alignment

BFMD identifies the hitter by a **real human name** plus a court **side**. This project's
resolver names a **track inside one video**. Those are different kinds of thing.

```
mapping_state   UNAVAILABLE
```

`player1_name` is a slot in a match record; Player 1 here is a track. Equating them is an
assumption the source metadata does not support, and it is not made. No second resolver
was created.

Blocked by:
- no local video corresponds to any BFMD match, so there is no track to map a BFMD name onto
- BFMD pose persons carry no identity, so even within BFMD the hitter is not keyed to a pose entry

## 14. Shuttle trajectory

```
points          314,533
enabled         100.0%
coordinates     percent 0-100 of frame width/height
confidence      NOT_MEASURED
missingness     NOT_MEASURED
```

**This layer is a model's output, not human annotation** — TrackNet predictions shipped as
an annotation. It is evidence of what TrackNet saw, not ground truth about where the
shuttle was. Feeding it into this project's trajectory features would substitute one
detector's output for another's: a change to the measurement, not a change of input.

## 15. Videos

```
redistributed   False
availability    REFERENCED_NOT_REDISTRIBUTED
access_method   the package's own download_youtube.py, using yt-dlp, at <=720p to match the annotation frame numbering
entries         19 ({'singles': 12, 'doubles': 7})
total hours     22.11
downloaded      False
```

No video was downloaded and no access control was tested or circumvented. The package's
VERIFIED status is the authors' claim, recorded as theirs — **whether each URL still
resolves was not tested**, because a URL existing is not a video being available.

## 16. Local video matching

```
BFMD_MATCHES      19
LOCAL_VIDEOS      25
EXACT_MATCHES     0
POSSIBLE_MATCHES  0
REJECTED_MATCHES  475
```

Decided on duration, not filenames. The longest local video is 1313 s; the shortest BFMD match is 3140 s. No local file is long enough to BE a BFMD match, so the result does not depend on the tolerance.

## 17. Contact-event compatibility

```
BFMD shot annotations                      11,301
project contact events on BFMD footage     0
EXACT_MATCH / CANDIDATE / UNMATCHED        0 / 0 / 11,301
```

Everything is UNMATCHED, and the reason has nothing to do with schemas: **this project has
never decoded a BFMD video**, so there is no contact event on the other side of the
pairing. No CANDIDATE was manufactured — a candidate asserts that two things might be the
same event, and with zero events on one side there is nothing that might be.

Contact detection was not modified.

## 18. Feature pipeline compatibility

| target | events | pose | trajectory | contact | player | feature vector possible |
|---|---|---|---|---|---|---|
| SMASH | AVAILABLE | AVAILABLE | AVAILABLE | UNAVAILABLE | PARTIAL | False |
| CLEAR | AVAILABLE | AVAILABLE | AVAILABLE | UNAVAILABLE | PARTIAL | False |
| DROP | AVAILABLE | AVAILABLE | AVAILABLE | UNAVAILABLE | PARTIAL | False |
| DRIVE | AVAILABLE | AVAILABLE | AVAILABLE | UNAVAILABLE | PARTIAL | False |
| LIFT | AVAILABLE | AVAILABLE | AVAILABLE | UNAVAILABLE | PARTIAL | False |
| NET_SHOT | AVAILABLE | AVAILABLE | AVAILABLE | UNAVAILABLE | PARTIAL | False |
| DEFENCE | UNAVAILABLE | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE | False |

```
BASE   stroke_feature_schema/1                    19 features — UNCHANGED
POSE   pose_feature_schema/1                      13 computable — UNCHANGED
BOTH   experimental_stroke_pose_representation/1  EXPERIMENTAL
```

**The blocking layer is CONTACT_EVENTS.** BFMD supplies events, pose and
trajectory for every class it labels. What it cannot supply is a *project* contact event —
the 19 production features are computed from project measurements of a project analysis.
They are not fields to be copied out of somebody else's annotation file.

## 19 & 20. Label separation and provenance

Four fields, never copied into one another:

```
source_label            what BFMD's annotators wrote
approved_target_label   what a domain reviewer authorised          → null everywhere
ground_truth_label      what a registered reviewer recorded about PROJECT footage → null
classification_label    what a model predicted                     → null
```

source_label, approved_target_label, ground_truth_label and classification_label are four different fields and no code path copies one into another. source_label is what BFMD's annotators wrote. approved_target_label would be what a domain reviewer authorised. ground_truth_label is what a registered reviewer recorded about PROJECT footage. classification_label is what a model predicted. Collapsing any two of them would make a model's evaluation a measurement of itself.

Every record carries a deterministic 16-hex fingerprint over its source coordinates —
dataset, commit, file, record index, match, set, rally, frame and source label.
**It deliberately excludes any target label**, so a fingerprint cannot change when a
mapping is later approved: the record is the same record whatever this project decides to
call it. 0 collisions across 11,301 records.

## 21. Size report

| | measured |
|---|---|
| DATASET | BFMD |
| RAW_RECORDS | 11301 |
| UNIQUE_MATCHES | 12 |
| UNIQUE_RALLIES | 1053 |
| UNIQUE_SHOTS | 11301 |
| SMASH | 1354 |
| CLEAR | 606 |
| DROP | 905 |
| DRIVE | 868 |
| LIFT | 2098 |
| NET_SHOT | 2875 |
| BLOCK | 919 |
| OTHER | 1676 |
| UNRESOLVED | 1676 |
| DEFENCE | NOT_ESTABLISHED |

### Where the README disagrees with itself

```
overview       19 matches, 1,687 rallies, 16,751 hit events
data package   12 singles + 7 doubles, 1,058 rallies, 11,301 shots
```

**Hit events reconcile exactly:**

```
11,301 singles hit records + 5,450 doubles hit markers = 16,751   ✓ matches the README
```

**Rallies do not.** Four defensible counts exist and they differ:

```
metadata, singles                 1058
manual timeline, singles          1054
rallies containing a hit          1053
doubles timeline                  634
README overview                   1687   ← matches none of them exactly
```

This audit counts a rally as a (match, game, rally) triple that carries a hit record —
**1053** — and states that choice rather than hiding it.

## 22. Training readiness

| flag | value | why |
|---|---|---|
| BFMD_ANNOTATIONS_READY | **True** | The package is present and 11,301 labelled shot records parse. |
| BFMD_VIDEO_READY | **False** | No video was downloaded. BFMD redistributes none and this audit needed none. |
| BFMD_POSE_READY | **False** | The pose layer is uniform and complete, but its keypoint ORDER is declared nowhere in the data. Until the order is established by something other than a README sentence, importing these joints means assuming a permutation rather than reading one. |
| BFMD_ALIGNMENT_READY | **True** | 10,871 of 11,301 shots sit exactly on a frame that has pose. |
| BFMD_FEATURE_READY | **False** | No feature vector is possible for any class: the project has no contact event on BFMD footage. |
| BFMD_LABEL_MAPPING_READY | **False** | No mapping is authorised. This project's own seven definitions are still PENDING, so there is nothing for a BFMD label to be checked against. |
| BFMD_TRAINING_READY | **False** | Every one of the six above must hold. Four do not. |

```
STROKE_CLASSIFIER_TRAINING_READY = False
```

BFMD contains six labels spelled like six of this project's targets. That is a fact about spelling. Training on them would require an approved mapping, project feature vectors for BFMD footage, and a governance decision that an external corpus may serve as ground truth. None of the three exists, and the count of matching labels has no bearing on any of them.

### Governance is untouched

- `HUMAN_ANNOTATED` — BLOCKED
- `DEFINITIONS_APPROVED` — BLOCKED
- `DOMAIN_QUESTIONS_RESOLVED` — BLOCKED
- `INTER_RATER_POLICY_APPROVED` — BLOCKED
- `GROUND_TRUTH_APPROVED` — BLOCKED
- `FEATURE_SCHEMA_COMPATIBLE` — PASS
- `FEATURE_VECTOR_IMMUTABLE` — NOT_CHECKED
- `PROVENANCE_COMPLETE` — NOT_CHECKED
- `SPLIT_ISOLATION_VERIFIED` — PASS
- `EVALUATION_POLICY_APPROVED` — BLOCKED

BFMD changes none of them. They ask about **human annotation of project footage**, and an
external corpus is not an answer to that question.

---

## What BFMD actually gives you

Real and valuable:

- **8,706 shots** in six classes spelled like six targets, across 12 matches and 29 games
- **96.2% exact** shot-to-pose frame alignment, free, because both key to the same decode order
- 623,611 posed persons and a full shuttle trajectory layer
- Zero duplicates and clean, reconstructable provenance

What it does not give you, in the order these would have to be solved:

1. **An approved mapping.** Blocked on this project's own definitions, which are PENDING.
2. **Project contact events on BFMD footage.** Requires downloading the videos under their
   licence and running them through this pipeline.
3. **A declared keypoint order**, so the pose can be imported without assuming a permutation.
4. **A split.** None is provided, and a match-level split would not be player-disjoint.

None of the four is a software problem except the second. The first needs a domain
reviewer — the same blocker that has stood since Phase 9.
