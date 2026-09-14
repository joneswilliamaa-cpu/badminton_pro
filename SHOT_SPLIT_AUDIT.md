# Shot Split Audit

**Split unit:** session → clip → physical shot event. **Never** packet, never frame.
**Outcome:** `REFUSED_INSUFFICIENT_INDEPENDENT_EVIDENCE`
**Manifest written:** False

---

## 1. Why the unit is the session

Two clips from the same recording session share a venue, a lighting rig, a camera pose and
usually the same players. Splitting between them measures how well a model memorises a
backdrop. The unit is the session, and a session never crosses a split.

## 2. Session structure

| Metric | Value |
|---|---|
| Clips | 848 |
| Sessions | 50 |
| Largest session | 593 clips |
| Largest session share | **69.9%** |
| Grouping rule | mean best-match dhash Hamming ≤ 16 between sampled frames, transitively closed |

### Largest sessions

| Session | Clips |
|---|---|
| `session_001` | 593 |
| `session_002` | 39 |
| `session_003` | 30 |
| `session_004` | 26 |
| `session_005` | 15 |
| `session_006` | 10 |
| `session_007` | 9 |
| `session_008` | 9 |
| `session_009` | 8 |
| `session_010` | 8 |
| `session_011` | 7 |
| `session_012` | 7 |

## 3. Blockers

### SESSION_CONCENTRATION

the largest session holds 593 of 848 clips (69.9%). It can sit in exactly one split, so every other split is drawn from the remaining 255.

### SINGLE_SESSION_CLASSES

2 class(es) occur in only one session and therefore cannot appear in more than one split: ['Backhand_drop', 'Forehand_Smash']

### AUTHORITY

annotation authority is PUBLISHED_DATASET_AUTHOR with 0 independent human reviewer(s); at least 2 are required before agreement can be measured

### GRANULARITY

labels are at clip granularity but the classifier operates on contact_event. Attaching a clip label to an event requires trusting an unvalidated contact layer to have found the right event

### SIDE_AXIS

11 of 12 classes carry a side prefix, and the FOREHAND/BACKHAND axis is BLOCKED - not merely inactive


## 4. Audited leakage axes

| Axis | Status |
|---|---|
| Byte duplicates | 0 findings (prior footage audit) |
| Perceptual duplicates | 0 findings against existing pipeline clips |
| Temporal overlap | 0 findings against existing pipeline clips |
| Shared source footage | **Severe internally** — one session is 69.9% of the corpus |
| Selection-history contamination | Labels visible in filenames and clip ids throughout |
| Validation-history contamination | None — never used for validation |
| Frozen-history contamination | None — never used as frozen; access count remains 0 |
| Model-assisted annotation leakage | 30 clips processed by a model; no shot label was read or produced |

> `CLIP_DISJOINT` and `SELECTION_HISTORY_INDEPENDENT` are **different properties** and are
> reported separately. A clip can be disjoint from every other clip and still have had its
> label read.

## 5. The refusal

No `SHOT_EVALUATION_SPLIT_MANIFEST.json` exists. `build_split_or_refuse` cannot be persuaded
to write one: with blockers it returns a refusal, and with no blockers it **raises**, because
no approved split-construction policy exists and a split must be constructed by an owner
rather than synthesised because nothing objected.

**Frozen access count: 0. Untouched by this task.**
