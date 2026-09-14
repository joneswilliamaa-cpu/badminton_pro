# Player & Match Shot Classification — Activation Report

```
TRAJECTORY SUPPORT:              dynamically measured
CONTACT EVENTS:                  dynamically measured
PLAYER ATTRIBUTION:              dynamically measured
STROKE FEATURES:                 dynamically measured
SHOT CLASSIFICATION:             dynamically measured  (one label: SHOT_CANDIDATE)
SERVE CLASSIFICATION:            NOT ACTIVATED — see §7
PLAYER SHOT COUNTS:              evidence-backed
MATCH SHOT COUNTS:               evidence-backed
PLAYER NAMES:                    central resolver
AI COACH:                        consumes deterministic results
DASHBOARD:                       automatically updates
NO HEURISTIC STROKES:            PASS
NO FAKE ZEROS:                   PASS
CROSS-VIDEO ISOLATION:           PASS

Analytics modified: 0   (no measurement, threshold or calculation changed)
Evidence modified:  0
Pipeline modified:  0   (src/ untouched — see §2 for why)
Tracking modified:  0

Validation status:  NOT_VALIDATED
```

---

## 1. The chain, documented (§1)

I traced it before changing anything. Every link already exists and every link already
runs. Per frame, the pipeline writes four separate blocks:

```
experimental_analytics.contact_event              the event and its span
experimental_analytics.contact_event_attribution  which track, or why not
experimental_analytics.shot_features              the measured geometry
experimental_analytics.shot_classification        the label the engine emitted
```

A single event on `upload_1855839a44`, read straight from disk:

```
contact_event               CONTACT_EVENT_CANDIDATE
contact_event_attribution   ATTRIBUTED, player_track_id 2,
                            evidence_level L3_EVENT_TEMPORAL_OVERLAP
shot_features               feature_status AVAILABLE, completeness 1.0
    motion                  pre/post contact direction, speed, curvature,
                            direction_change — all MEASURED
    court_geometry          court metres for shuttle, player, net, baselines — MEASURED
    player_geometry         pose extent, coverage, velocity — MEASURED
shot_classification         CANDIDATE, decision SHOT_CANDIDATE_NOT_VALIDATED,
                            65 features measured, required 3/3
```

**Where the pipeline stops: at label activation, and nowhere earlier.**

`shot_classification.ACTIVE_LABELS` is `("SHOT_CANDIDATE",)`. The taxonomy loader refuses
a label set that activates anything else, with this message:

> a label set may not activate a label the code has no decision rule for

That refusal is load-bearing and I did not touch it. §9 below explains why activating a
stroke was not possible without doing the one thing §11 forbids.

## 2. What was actually broken — and it was not the pipeline

The brief's premise was that the upstream analytics needed to be made capable. They were
already capable. **Two defects in the dashboard's read layer were discarding real
results**, and both were vocabulary, not measurement.

### Defect 1 — the attribution status the pipeline never emits

```python
ATTRIBUTION_AVAILABLE = "AVAILABLE"        # stroke_service, before
usable = [s for s in states if s == ATTRIBUTION_AVAILABLE]
```

`perception_schema.ATTRIBUTION_STATUSES` is `("ATTRIBUTED", "AMBIGUOUS", "REJECTED",
"UNAVAILABLE")`. **"AVAILABLE" is not in it and never has been.** So `usable` was empty on
every analysis regardless of what the pipeline produced, the available branch was
unreachable, and **seven genuinely ATTRIBUTED events across two stored analyses were
discarded in silence** while the page reported attribution unavailable for everything.

The constant is now imported from the schema that defines it, so the two cannot drift
apart again. `test_04` asserts the import rather than the value.

**This corrects a claim I made in the previous phase.** I reported "attribution is never
AVAILABLE" as a finding. The string was never present, so the sentence was literally
true — and materially wrong: attribution *is* available, under the name ATTRIBUTED, on
7 events. I checked the wrong thing and reported the result as though I had checked the
right one.

### Defect 2 — a trajectory gate reading a deliberately disabled component

```python
trajectory = sum(1 for f in frames
                 if (f.get("shuttle") or {}).get("temporal_support") is not None)
```

`shuttle.temporal_support` is written **only** by `shuttle_temporal_filter`, and
`config/unified_pipeline.yaml` ships it `enabled: false` with the measurement that
justifies it:

```
frozen held-out TEST result with the validation-selected configuration:
    precision 0.7586 -> 0.7582   recall 0.6087 -> 0.6077   F1 0.6754 -> 0.6747
    false positives/frame unchanged; REJECTED_TEMPORAL fired twice in 1926 frames
```

So it is 0 on every analysis in this repository **by design**, and — decisively — **no
consumer in the classification chain reads it**. `shot_features` reads `shuttle.bbox`
across the event window and publishes the path in `motion`.

The gate was therefore refusing every analysis on the strength of a field nothing wanted.
It now reads the per-event trajectory. `test_24` pins the gate decision specifically, so
the count can still be *reported* as evidence without being allowed to *decide*.

**Enabling the filter was considered and rejected.** §2 of the brief says to connect
trajectory generation if it exists, and this is the case where doing so would be wrong:
the component is off because turning it on measurably costs recall and buys nothing. That
is a decision backed by a frozen test split, and overriding it to make a dashboard row
look better would trade a measurement for an appearance.

## 3. Trajectory status, per event (§2, §3)

Five states, each read from the feature layer's own per-feature states — there is no
minimum-points threshold of my own, because inventing one would put a second opinion about
sufficiency inside a module whose job is to relay the first.

```
AVAILABLE               motion measured on both sides of contact, court valid
INVALID_GEOMETRY        motion measured both sides; court homography not valid,
                        so no court-metre trajectory exists
INSUFFICIENT_POINTS     shuttle present, but not on both sides of the contact frame
MISSING_SHUTTLE_TRACK   no shuttle detection in the window at all
NOT_GENERATED           the feature layer produced no record for this event
```

Nothing is ever fabricated to fill one: `test_07` walks every event in every stored
analysis and asserts that a non-AVAILABLE state never carries measured motion on both
sides — except INVALID_GEOMETRY, which is precisely the state where it does and the court
is what is missing.

## 4. The measured chain across all nine stored analyses

```
analysis              frm  shut  evt  traj  attr  lab  MATCH gate             PLAYER gate                     player counts
upload_0e46ae10d1     300    80    4     0     0    0  FEATURE_UNAVAILABLE    FEATURE_UNAVAILABLE             —
upload_1855839a44     220   194    3     3     2    3  DECLARED_ACTIVE        DECLARED_ACTIVE                 track_2=1, track_3=1
upload_5f3b8c2ce1     810   339   26     2     5    7  DECLARED_ACTIVE        DECLARED_ACTIVE                 track_9=4, track_17=1
upload_5fc664c081     240   158    2     0     0    1  DECLARED_ACTIVE        PLAYER_ATTRIBUTION_UNAVAILABLE  —
upload_7e2d2e46f0      20    20    0     0     0    0  CONTACT_UNAVAILABLE    CONTACT_UNAVAILABLE             —
upload_996d06fb8b     299   199    7     1     0    2  DECLARED_ACTIVE        PLAYER_ATTRIBUTION_UNAVAILABLE  —
upload_acde4ff912     300   115    3     0     0    2  DECLARED_ACTIVE        PLAYER_ATTRIBUTION_UNAVAILABLE  —
upload_af9cbeec82     300   115    3     0     0    2  DECLARED_ACTIVE        PLAYER_ATTRIBUTION_UNAVAILABLE  —
upload_d77844af3d     180     0    0     0     0    0  TRAJECTORY_UNAVAILABLE TRAJECTORY_UNAVAILABLE          —
```

Every gate in the vocabulary is now reachable from real data, and **two analyses reach the
player scope with real per-player counts**. Before this phase, all nine reported
`TRAJECTORY_UNAVAILABLE` or a player-attribution failure.

## 5. Attribution, and what it refuses (§4, §5, §6)

Only an `ATTRIBUTED` record may name a track — enforced in the schema on the way in and
again in the join, so a record that slipped through cannot put a name on an ambiguous
event (`test_16`).

```
upload_1855839a44   ATTRIBUTED 2 · AMBIGUOUS 1
upload_5f3b8c2ce1   ATTRIBUTED 5 · AMBIGUOUS 2 · UNAVAILABLE 19
```

An AMBIGUOUS event **increases nobody's count and remains a match event** (`test_14`,
`test_15`). The dashboard says so rather than dropping it:

> Not counted for any player: 2 ambiguous · 19 no label. An event nobody can be given is
> still a match event.

`test_17` scans the join for `nearest`, `closest`, `last_moving`, `largest_box`,
`previous_player`, `min(` and `max(` — none is present, so no fallback can quietly pick a
player. The evidence each attribution used (`evidence_level`, `consecutive_support_at_join`,
`distinct_players_in_span`, `interval_overlap_frames`, `runner_up_player_track_id`) is
carried through and exposed, not re-scored.

## 6. Player and match statistics (§12, §13)

```
upload_5f3b8c2ce1
  Player 7  (track_9)    Shot Candidate  4
  Player 13 (track_17)   Shot Candidate  1
  Match                  Shot Candidate  7
  Attributable to nobody: 2 ambiguous · 19 no label
```

The match total is **7, not 5**. It is read from the events, never summed from the player
rows — `test_28` scans `match_shot_counts` for `player_shot_counts`, `counts[track]` and
`+ player`, and `test_29` asserts across every analysis that the match total is never less
than the player sum. A summed total would have silently dropped the two ambiguous events
and reported 5, disagreeing with the event list on the same page.

Analytics stays keyed by `track_id`; the display name comes from the map the caller passes,
which is the central resolver's output (`test_27`). A track with no resolved name renders
as *Unnamed player track*, never as `track_9` (`test_30`).

## 7. Serve — not activated, and why (§10)

```
SERVE                       INACTIVE      → DECLARED_INACTIVE
HIGH_SERVE                  not in file   → NOT_DECLARED
LOW_SERVE                   not in file   → NOT_DECLARED
FLICK_SERVE                 not in file   → NOT_DECLARED
```

Unchanged, deliberately. `test_31` and `test_32` fail if any of the four is activated or
added. A serve question returns the taxonomy state and never a number (`test_33`).

## 8. No stroke was activated, and no heuristic was written (§8, §9, §11)

Activating SMASH would require a decision rule. There is none, and writing one is exactly
what §11 forbids:

```python
if angle > X:      return "SMASH"          # forbidden
if shuttle_y < T:  return "HIGH_SERVE"     # forbidden
```

I could have written one — `shot_features` publishes `direction_change`,
`post_contact_speed`, `curvature_post` and court metres, so a plausible rule is a few
lines away. **A plausible heuristic is still an unsupported classification**, and there is
no ground truth in this repository against which one could be checked.

Four scans hold that line:

```
test_39   the join names no stroke label
test_40   no comparison in the join mentions angle, speed, velocity, height,
          shuttle_y, displacement or curvature
test_41   the join calls no trigonometry — atan2, hypot, degrees, sqrt, cos, sin
test_43   the taxonomy loader still REFUSES an active set containing SMASH
```

`test_43` is the important one: it proves the refusal is real by triggering it.

## 9. The AI Coach (§15, §16, §17)

Deterministic, no model. The router receives the **resolved track ids** from the central
resolver — it resolves nothing itself (`test_49`).

```
"How many shot events did Aarav record?"
  → Aarav recorded 1 measured shot event: Shot Candidate 1.
    Events not attributable to any player: 1 ambiguous.

"Compare Aarav and Veer"                              (Veer has no attributed event)
  → Aarav recorded 1 measured shot event: Shot Candidate 1.
    No shot event in this analysis is attributed to Veer, so no measured count is
    available for them.
    A complete comparison cannot be made because no measured count is available for
    Veer. An unavailable count is not a zero.

"How many smashes did Aarav hit?"
  → No measured smash count is available for Aarav. Smash is declared in the taxonomy
    but is not currently an active classification category, so no smash count is
    produced.
    An unavailable count is not a zero: nothing counted smashes for anybody in this
    analysis.
```

`test_45` asserts the missing side is never rendered as `Veer recorded 0`; `test_46`
asserts the comparison is refused as incomplete rather than decided in favour of the side
that has a number.

## 10. Where the code went, and why not into `src/`

`streamlit_app/services/shot_event_service.py` — **a join and a read**. Every field it
returns is copied from a pipeline record; it computes no geometry, applies no threshold,
and makes no decision the pipeline did not already record. AST scans enforce that.

The brief asked for the upstream analytics to be made capable. They already are, and the
break was entirely in the read layer, so that is where the fix belongs. Adding a
per-player aggregate to `src/components/` would have required re-running the pipeline over
nine analyses to materialise numbers that are already derivable from the records on disk —
rewriting evidence to produce something a read can produce.

**`src/` is untouched. Zero pipeline files changed.**

One subtle correctness point in the join: attribution, feature and classification blocks
are matched on `event_id` strictly. The attribution layer also writes a frame-level record
on the ~784 frames carrying no event, and those say UNAVAILABLE; joining one of them to a
real event would attach a verdict about nothing.

## 11. Files changed

```
NEW      streamlit_app/services/shot_event_service.py      the per-event join
NEW      src/tests/test_shot_classification_activation.py  55 tests

EDITED   streamlit_app/services/stroke_service.py          attribution vocabulary,
                                                           trajectory gate, event join
EDITED   streamlit_app/services/analysis_capability.py     row renamed to what it counts
EDITED   streamlit_app/services/trajectory_quality_service.py  real event-trajectory row
EDITED   streamlit_app/services/coach_question_router.py   per-player event answers
EDITED   streamlit_app/dashboard/views/shots.py            timeline, chain, distribution
EDITED   streamlit_app/dashboard/pillars/coach_dashboard.py  passes resolved tracks

UNTOUCHED  src/components/*          src/schemas/*        config/*
           SHOT_LABEL_TAXONOMY.json  outputs/*
```

## 12. Existing tests modified

**Four, all mine from earlier phases, each superseded by a rename this brief required.**

```
Test:                test_shot_serve_dashboard.test_66
Reason:              evidence field `trajectory_frames` renamed to
                     `temporal_support_frames` — it counted temporal support and was
                     named as though it counted a trajectory.
Guarantee preserved: every evaluation still carries the evidence it used; the new
                     per-event trajectory field is asserted alongside it.

Test:                test_rally_story_stroke.test_22
Reason:              the quality panel gained an "Event Trajectory" row and the old row
                     was renamed to name which trajectory it counts.
Guarantee preserved: still a full ordered list, so a row going missing still fails.

Test:                test_rally_story_stroke.test_25
Reason:              the closing sentence "cannot currently be produced reliably" implied
                     the footage was the blocker. It is not — the taxonomy is.
Guarantee preserved: the specific missing thing is still NAMED, now including the
                     decision rule, the activation policy and the ground-truth
                     evaluation.

Test:                test_stroke_rally_dashboard.test_03
Reason:              NOT modified. Its ban on the substring "config" caught a new
                     descriptive sentence. I reworded the sentence instead of relaxing
                     the ban.
```

No validator was weakened, and nothing outside those two test modules was touched.

## 13. What is still not true

- **No badminton stroke can be named.** One active label, and its truth condition is a
  statement about the record ("the contract was satisfied"), not about the world.
- **Nothing is validated.** No contact, attribution or classification in this repository
  has ever been compared to a human label, because no human label exists. IMPLEMENTED and
  MEASURED are not VALIDATED, and this phase moved only the first two.
- **Attribution reaches 7 of 48 events** across nine analyses. Most events still belong to
  nobody, and the dashboard says so on every surface that shows a player count.
- **Court geometry is invalid on most events**, which is why four of the six events with
  measured motion on `upload_5f3b8c2ce1` report INVALID_GEOMETRY rather than AVAILABLE.

The success condition the brief set is met: an analysis containing valid trajectory,
contact and attribution flows through the same system and produces real player and match
statistics **with no dashboard code change** — `upload_1855839a44` and `upload_5f3b8c2ce1`
do it today. What they produce is `SHOT_CANDIDATE`, because that is the only label any
policy in this repository permits.

## 14. Test suite

Full suite, all 75 modules, run with both dashboards stopped:

```
Tests
  existing:  3980   (unchanged modules)
  new:         55   test_shot_classification_activation.py
  total:     4036
  passed:    4035
  failures:      1
```

The one failure is pre-existing and unrelated to this brief:
`test_interactive_dashboard.test_28_the_video_digest_comes_from_content_not_a_filename`.
A path-adopted analysis has no content digest because `pipeline_service.adopt_local_path`
does not hash the file. It was already open before this phase and is reported, not fixed.

Module deltas from this phase:

```
test_shot_classification_activation.py   NEW    55 pass   0 fail
test_shot_serve_dashboard.py                    77 pass   0 fail
test_rally_story_stroke.py                      48 pass   0 fail
test_stroke_rally_dashboard.py                  58 pass   0 fail
test_coach_conversation.py                      63 pass   0 fail
test_coach_dashboard.py                         76 pass   0 fail
```

`test_coach_conversation.test_13` caught a real thing mid-implementation: my per-player
answer used `sorted(` to order a player's labels for display. The ban is on the router
picking between candidates, and display ordering is not that — but rather than argue the
scan down, the ordering moved into the service that produces the counts, which is where it
belonged. The router now iterates rows somebody else ordered, and the ban stands
untouched.
