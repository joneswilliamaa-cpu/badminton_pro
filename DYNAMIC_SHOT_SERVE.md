# Dynamic Shot & Serve Classification — Implementation Report

```
DYNAMIC SHOT DATA:                  IMPLEMENTED
DYNAMIC SERVE DATA:                 IMPLEMENTED
DYNAMIC TAXONOMY:                   IMPLEMENTED
CATEGORY GATE ENGINE:               IMPLEMENTED
MATCH-LEVEL SHOT EVENTS:            IMPLEMENTED
PLAYER-LEVEL ATTRIBUTION:           IMPLEMENTED
STATIC VALUES REMOVED:              VERIFIED
ZERO != MISSING:                    PASS
INACTIVE != ZERO:                   PASS
NOT_DECLARED != INACTIVE:           PASS
NO HEURISTIC STROKE INFERENCE:      PASS

Analytics modified: 0
Evidence modified:  0
Pipeline modified:  0
Tracking modified:  0
Validation status:  NOT_VALIDATED
```

---

## 1. The premise, checked first

The brief says the page "is not a static template" needs fixing, and §23 asks for a
static-content audit. I ran that audit before changing anything.

**There were no hardcoded display values.** No `SHOT_TYPES = ["Clear", "Drop", ...]`, no
`115 / 300`, no `3 candidates`, no player names. Labels already came from
`SHOT_LABEL_TAXONOMY.json`, counts from `analysis_capability` and `analytics_service`,
names from `ctx["labels"]`.

**Two real staleness defects were there, and neither was hardcoding.**

### Defect 1 — the label list was frozen at import

```python
SHOT_LABELS = tuple(name for name in _level_three() if "SERVE" not in name.upper())
```

Statuses were re-read on every call, so patching SMASH to ACTIVE *did* move its gate
immediately. But the **list of labels** was computed once at import and frozen for the
life of the process. Adding a label to the taxonomy would leave the dashboard showing the
old list until somebody restarted Streamlit — **with nothing on screen saying the list was
stale**. A page can be wrong without holding a single hardcoded value.

`SHOT_LABELS`, `SERVE_LABELS` and `STROKE_TAXONOMY` are now live views over the file
(`_LiveLabels`, a tuple subclass that re-reads its source on every access). `test_58` adds
a label and asserts it appears with no restart; `test_59` removes one and asserts its row
disappears.

### Defect 2 — the state legend had drifted off the states

The "What these states mean" expander carried a hand-copied dictionary in the view. It
named an `INPUT_UNAVAILABLE` state that this phase had already split into three, so the
legend **described a state no row could show and omitted the three that could**. It is now
derived from `STK.GATES` and `STK.GATE_REASON`, so a gate cannot be added, split or
renamed without the legend following. `test_76` asserts the legend and the gate tuple are
the same list; `test_77` asserts the view does not spell one out again.

## 2. Live results across five real analyses

The strongest evidence the page is dynamic is that five analyses produce five pages:

```
analysis               players frames shuttle traj contact cands  candidate gate
upload_0e46ae10d1            8    300      80    0       2  None  TRAJECTORY_UNAVAILABLE
upload_1855839a44            3    220     194    0       3     3  DECLARED_ACTIVE
upload_5f3b8c2ce1           13    810     339    0      14     7  DECLARED_ACTIVE
upload_5fc664c081            6    240     158    0       1     1  DECLARED_ACTIVE
upload_7e2d2e46f0            3     20      20    0       0  None  TRAJECTORY_UNAVAILABLE
```

Every column varies, **including the gate**: two analyses cannot classify at all and name
which input is missing; three reach `DECLARED_ACTIVE` with candidate counts of 3, 7 and 1.

## 3. Eight gates, not one "unavailable"

§4 and §15 asked for the input gate to be split. It was one state; it is now three, because
"an input is missing" does not say which, and the three have different remedies:

```
NOT_DECLARED                     the label is not in the vocabulary
DECLARED_INACTIVE                declared, not an active classification category
TRAJECTORY_UNAVAILABLE           active, but no shuttle trajectory was measured
CONTACT_UNAVAILABLE              active, but no contact event was detected
FEATURE_UNAVAILABLE              active with inputs, but the feature contract failed
PLAYER_ATTRIBUTION_UNAVAILABLE   events exist; a match-level count is still available
NOT_VALIDATED                    present, unchecked against ground truth
DECLARED_ACTIVE                  usable
```

First failure wins. `test_62` asserts no two gates share a reason string — two gates with
the same sentence would be one gate wearing two names. Every evaluation also carries the
`evidence` it used (trajectory frames, contact frames, shuttle frames, frames total, event
count, attribution status), so a reader can check the verdict against its inputs.

## 4. Match versus player (§17)

```
SHOT_CANDIDATE   MATCH  -> DECLARED_ACTIVE                  count = 2
SHOT_CANDIDATE   PLAYER -> PLAYER_ATTRIBUTION_UNAVAILABLE   count = None
```

The match count **survives** the attribution failure. The events happened; only the
question of whose they were is unanswerable, and suppressing the count would lose a real
measurement to a limitation of a different layer. `test_71` pins that.

`match_count()` reads the events. `test_67` asserts its body contains no `sum(`,
`+ player` or `player_counts`: a match total assembled from per-player rows would be a
number no analytics layer publishes, and it would silently exclude every unattributed
event — which, here, is all of them.

## 5. Three zero states (§11, §24)

```
detection = MEASURED, total = 0   the detector ran and found none — a measurement
detection = MISSING               the detector could run and produced nothing
detection = UNAVAILABLE           there were no frames to run on
```

Each renders differently, and a measured zero says so on the page: *"The detector ran and
found none. That is a measurement."* `test_70` asserts an absent analysis reports `None`,
never `0`.

## 6. The dynamic-taxonomy fixture (§24)

`test_57` patches `SMASH` to `ACTIVE` in the taxonomy file and asserts the gate moves off
`DECLARED_INACTIVE` **with no dashboard code change**. The file is restored in a `finally`,
so a failing assertion cannot leave the repository holding an activated stroke label.

If that test needed a code change to pass, the taxonomy would not be the source of truth —
it would be a second copy of a list living somewhere else.

## 7. Static-content audit (§23)

```
Hardcoded counts in the view:        none  (test_74 bans 115, 300, 298, 296, "3 candidates")
Hardcoded label lists in the view:   none  (test_75 bans SHOT_TYPES = and a literal CLEAR)
Hardcoded state legend in the view:  none  (test_77, added after finding one)
Hardcoded player names:              none  (names come from ctx["labels"])
```

The one literal list left is `UNDECLARED_SERVE_SUBTYPES` — the three names §10 asks to be
shown as `NOT_DECLARED`. It is deliberately a list of names the taxonomy does *not*
contain, which is the one thing that cannot be read from the taxonomy.

## 8. Existing tests modified

**Three, all written by me in the previous phase, all superseded by this brief's finer
gates. Nothing outside `test_shot_serve_dashboard.py` was touched, and no validator was
weakened.**

```
Test:                test_43_the_six_gates_are_declared_and_distinct
Reason:              §4/§15 split INPUT_UNAVAILABLE into three, so six gates became
                     eight.
Guarantee preserved: the same ordered-tuple assertion over the longer list, plus a
                     distinctness check that no longer hardcodes the count.

Test:                test_46_a_declared_inactive_label_stops_at_the_second_gate
Reason:              the reason string gained "in the taxonomy" and "active
                     classification category".
Guarantee preserved: it still asserts the reason names the INACTIVITY, matched on the two
                     words that carry it rather than one exact sentence.

Test:                test_47_attribution_blocks_a_player_level_category
Reason:              the reason now states the positive half — a match-level count IS
                     available — not only that the player-level one is not.
Guarantee preserved: the same asymmetry, asserted against the new sentence.
```

## 9. Final verification (§Final Verification, items 1-10)

```
 1. Two different analyses loaded           5 loaded
 2. Capability counts change                shuttle 20 / 80 / 158 / 194 / 339
 3. Shot candidate count changes            None / 1 / 3 / 7
 4. Player list changes                     3 / 3 / 6 / 8 / 13
 5. Taxonomy state changes dynamically      test_57, test_58, test_59
 6. Zero remains zero                       test_70
 7. Missing never becomes zero              test_70
 8. Inactive categories never show zero     test_51, test_08
 9. NOT_DECLARED comes from inspection      test_04, test_45
10. No stroke inferred from heuristics      test_13, test_23, test_26
```

## 10. What is still blocked, on every analysis in this repository

- **Trajectory support is 0 frames on all five analyses.** No footage here has it.
- **Player attribution is never AVAILABLE**, so no per-player shot or serve count is
  reachable regardless of taxonomy state.
- **Every level-3 stroke and SERVE is INACTIVE**; the three serve subtypes are not in the
  taxonomy at all.
- Nothing is validated against independent ground truth. The page says so.

The dashboard is now dynamic in the sense the brief asked for: change the data and the
page changes; change the taxonomy and the page changes. It does not become able to name a
stroke, because nothing upstream can.

## 11. Test suite

Full suite, all 74 modules, run with both dashboards stopped:

```
TOTAL 3909 passed, 1 failed
  test_shot_serve_dashboard.py     77 pass   0 fail   (56 -> 77, +21 this phase)
  test_interactive_dashboard.py    66 pass   1 fail
```

The one failure is pre-existing and unrelated to this brief:
`test_28_the_video_digest_comes_from_content_not_a_filename`. A path-adopted analysis has
no content digest because `pipeline_service.adopt_local_path` does not hash the file. It
sits in the pipeline layer, which these presentation briefs are forbidden to modify, and
it was already open before this phase started. It is reported, not hidden, and not fixed.
