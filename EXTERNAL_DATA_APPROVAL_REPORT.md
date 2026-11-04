# External Data Approval Report — ShuttleSet SERVE / DEFENCE

2026-09-15 · **Integration BLOCKED. 2 of 10 gates pass.**

```
SERVE_DEFENCE_DATA_APPROVED = false
STROKE_CLASSIFIER_TRAINING_APPROVED = false
LEAKAGE_CHECKS_PASSED = false
UNSEEN_PLAYER_GENERALIZATION = NOT_MEASURABLE
```

---

## 1. Reviewer status — the root blocker

**0 registered reviewers.** Verified live via `domain_review_service.domain_reviewers()`.
I registered nobody, used no `test_reviewer`, fabricated no identity, and the
self-registration prohibition is intact.

### Registration requirements

```python
domain_review_service.register_reviewer(
    reviewer_id          = "...",   # required, non-blank
    name_or_handle       = "...",   # required, non-blank
    role                 = "BADMINTON_DOMAIN_REVIEWER" | "APPROVING_AUTHORITY",
    qualification_basis  = "...",   # REQUIRED, free text, supplied by the caller
)
```

`qualification_basis` is mandatory and **nothing infers it**. The service's own docstring:
*"a reviewer is a badminton authority because somebody stated the basis, not because a
role string was passed."* Roles `REPOSITORY_AUTHOR`, `SOFTWARE_DEVELOPER` and
`ANNOTATION_REVIEWER` exist but **cannot** make domain decisions. A forbidden-identity list
prevents this process registering itself.

**Because there is no reviewer, every decision below is `UNDECIDED`.** The decision packets
are prepared in `TAXONOMY_APPROVAL_RECORD.json` with every decision field `null`.

---

## 2. Decisions required — all open

### A. `SERVE` — UNDECIDED

Questions put: does `發短球` (4,781) map to `SERVE`? does `發長球` (1,300)? do short and
long serve belong to **one** class? are subclasses required? plus inclusion, exclusion,
required evidence and ambiguous cases.

**Structural blocker:** `SERVE` is `INACTIVE` in the project taxonomy and **absent from the
seven pending stroke definitions**. Admitting 6,081 serve samples requires a *formal
taxonomy expansion* — a different decision from approving a mapping.

### B. `DEFENCE` — UNDECIDED, and it must be decided first

The reviewer must choose what `DEFENCE` names: the tactical **situation**, the physical
**stroke shape**, the **response to an attacking shot**, or another documented criterion.
**These must not be mixed.**

This is not a formality. It determines C entirely:

> `防守回抽` is a **DRIVE** by stroke shape and **DEFENCE** by situation.
> `防守回挑` is a **LIFT** by stroke shape and **DEFENCE** by situation.

Until the axis is chosen, neither label can be mapped. `DEFENCE` is currently
`NOT_ESTABLISHED` — it has no definition for them to satisfy.

### C. Defensive source labels — reviewed separately, neither mapped

| source label | gloss | proposed | strokes | ambiguity | decision |
|---|---|---|---|---|---|
| `防守回挑` | defensive return lob | `DEFENCE` | 871 | LIFT vs DEFENCE — different axes | **none** |
| `防守回抽` | defensive return drive | `DEFENCE` | 807 | DRIVE vs DEFENCE — different axes | **none** |

**They were not mapped together.** One may describe a drive-like action and the other a
defensive situation; treating them as one decision is exactly the error the brief warns
against.

### D. Related labels — none merged

| label | gloss | strokes | assigned |
|---|---|---|---|
| `擋小球` | return net | 8,607 | `NEEDS_REVIEW` |
| `推球` | push | 5,085 | `NEEDS_REVIEW` |
| `過度切球` | passive drop | 2,159 | `NEEDS_REVIEW` |
| `BLOCK`, `LIFT`, `PUSH`, `PASSIVE DROP`, `RETURN NET` | — | — | `NEEDS_REVIEW` |

Each awaits one of: approved project class · `NEEDS_REVIEW` · excluded from this training
version · separate future class. **None was merged into `DEFENCE`.**

### E. Missing video references — UNDECIDED, samples retained

**ShuttleSet22's `match.csv` has no `url` column at all** — it carries `db` where
ShuttleSet carries `url`. 12,849 retained rows have no video reference.

**Handled as a reported limitation, not a rejection.** An earlier pass of mine treated it
as disqualifying and rejected 14,971 rows (58%) — discarding the larger dataset over a
column it never had. Corrected: rows are retained and flagged.

The reviewer must still decide: is annotation metadata sufficient? is video mandatory? can
samples without video be approved? how does this limit evaluation? **All four are `null`.**

> **A second, independent limitation:** even *with* a URL, no ShuttleSet video is present
> locally, so the project's 19-feature schema cannot be computed for any external row.
> Video *reference* and video *availability* are different problems, and both are open.

---

## 3. Duplicates — detected, grouped, and pinned together

| | |
|---|---|
| shared match folders | **8** |
| duplicate strokes removed | **2,122** |
| duplicate groups | 2,122 |
| retained rows carrying a duplicate group id | 2,122 |

**The canonicalisation that made this visible.** ShuttleSet writes `ball_round` as `1.0`
and `frame_num` as `10478.0`; ShuttleSet22 writes `1` and `18300`. Identical content,
different strings. My first content key hashed the raw strings and found **zero**
duplicates — which would have let one copy land in TRAIN and the other in TEST.

**Partition rule recorded:** every retained row carries `duplicate_group_id`; a duplicate
group must never be split across partitions. No partition has been assigned.

---

## 4. Player overlap — the finding that compounds

| | count |
|---|---|
| players, existing corpus | 9 |
| players, external | 43 |
| players, combined | 47 |
| **players in BOTH** | **5** |
| external rows touching an overlapping player | **7,814 (33%)** |

Chou Tien Chen · **Anders Antonsen** · **Shi Yu Qi** · Kunlavut Vitidsarn · Li Shi Feng.

Reported separately from match overlap because technique is stable across matches and
tournaments — match-level isolation does not close this channel.

**Why it compounds.** Shi Yu Qi and Anders Antonsen are exactly the two players the
existing corpus cannot isolate at any cost (10 of its 12 matches), and both are in the
external data. Merging adds thousands of strokes from players already on both sides of the
boundary.

```
UNSEEN_PLAYER_GENERALIZATION = NOT_MEASURABLE
```

---

## 5. Split options — none adopted

| # | option | matches | players | rallies | samples | player overlap |
|---|---|---|---|---|---|---|
| 1 | current match-level | 12 | 9 | 440 | 759 | **6 of 9 span** |
| 2 | player-disjoint | 12 | 9 | 440 | 759 | **IMPOSSIBLE** |
| 3 | minimise overlap | 12 | 9 | 440 | 759 | **2 of 9 span** (best of 531,441) |
| 4 | expanded with external | 114 | 47 | ~7,000 | 24,369 | 5 players shared |

**Option 2 is mathematically impossible on the existing corpus** — all 12 matches form a
single connected component through shared players, so any player-disjoint partition
contains every match.

**Option 4 changes that**: the combined corpus has **3 connected components**
(16,793 / 7,406 / 170 rows), so a player-disjoint split becomes possible in principle.

> **But option 4 supplies nothing trainable.** External rows carry **no project 19-feature
> vectors** — the schema is computed by this project's own pipeline from video, and no
> ShuttleSet video is local. Option 4 buys the *possibility* of a clean split and delivers
> zero usable rows. The components are also badly unbalanced (170 rows in the smallest).

**No split was adopted.** `TRAINING_DATASET_SPLIT.json` is untouched, and
`SPLIT_APPROVAL_RECORD.json` records `SPLIT_APPROVED = false` with no selected option.

---

## 6. Integration gates

| gate | state |
|---|---|
| `registered_domain_reviewer_exists` | **false** ← first blocker |
| `taxonomy_approved` | false |
| `SERVE_mapping_approved` | false |
| `DEFENCE_mapping_approved` | false |
| `related_label_policy_approved` | false |
| `missing_video_policy_approved` | false |
| `split_policy_approved` | false |
| **`duplicate_handling_verified`** | **true** |
| **`player_overlap_reported`** | **true** |
| `approved_samples > 0` | false |

**2 of 10 pass. Integration remains blocked.** `TRAINING_DATASET.jsonl` still holds **0
rows** and no external sample was merged into it.

---

## 7. Files

**Created/updated:** `SERVE_CANDIDATES.jsonl` (6,081) · `DEFENCE_CANDIDATES.jsonl` (1,678)
· `NEEDS_REVIEW.jsonl` (15,851) · `EXTERNAL_DATA_MANIFEST.jsonl` (23,610) ·
`DUPLICATE_STROKES_REPORT.json` · `PROPOSED_LABEL_MAPPING.json` ·
`PLAYER_OVERLAP_REPORT.json` · `SPLIT_OPTIONS_REPORT.json` · `SPLIT_APPROVAL_RECORD.json`
· `TAXONOMY_APPROVAL_RECORD.json` · `VIDEO_REFERENCE_LIMITATION_REPORT.json` ·
`EXTERNAL_DATA_INTEGRATION_GATES.json` · this report.

Every manifest row preserves source dataset and version, original sample/match/rally IDs,
player, verbatim Traditional Chinese label, English gloss, proposed project label, full
source annotation, frame and timestamp, provenance, `duplicate_group_id`, player-overlap
information, review status, `reviewer_decision` (**null**), taxonomy version, and
`split_assignment` (**null** — assigned only after approval).

**No original label was overwritten.**

---

## 8. Production unchanged

Matching window **15 frames** · `DEFENCE = NOT_ESTABLISHED` · `FIT_CALLS = 0` ·
`TRAINING_ELIGIBLE = 0` · tie-breaks 0 · ENG-001/ENG-002/ENG-003 untouched · detector,
tracking, matching and thresholds untouched.

```
SERVE_DEFENCE_DATA_APPROVED = false
STROKE_CLASSIFIER_TRAINING_APPROVED = false
LEAKAGE_CHECKS_PASSED = false
INTEGRATION_BLOCKED = true
```
