# Shot Event Evidence Traceability & Decision Audit

```
AUDIT LAYER:                     IMPLEMENTED  (read-only projection)
DECISION TRACE:                  IMPLEMENTED
ATTRIBUTION VOCABULARY:          PRESERVED    (ATTRIBUTED / AMBIGUOUS / REJECTED / UNAVAILABLE)
TRAJECTORY SEMANTICS:            PRESERVED    (temporal filter still disabled)
MATCH-VS-PLAYER PARTITION:       EXPLICIT
CROSS-VIDEO ISOLATION:           PASS
ZERO / MISSING / INACTIVE / NOT_DECLARED:  DISTINCT

ACTIVE_LABELS:                   ("SHOT_CANDIDATE",)   UNCHANGED
SERVE:                           INACTIVE              UNCHANGED
HIGH_SERVE / LOW_SERVE / FLICK_SERVE:  NOT_DECLARED    UNCHANGED
shuttle_temporal_filter:         enabled: false        UNCHANGED

Validation status:               NOT_VALIDATED
```

**No new stroke classification rule was introduced.**

**The system reports only deterministic evidence already produced by the existing
pipeline.**

---

## 0. A correction the brief inherited from me

The brief asks that the complete event on `upload_1855839a44` preserve
`feature_completeness_ratio = 1.0` **and** `feature count = 65`.

The ratio is 1.0. **The count is 74**, and always has been.

```
upload_1855839a44  ce_4f83bbc81f40e888   AVAILABLE   ratio 1.0     measured 74   COURT_VALID
upload_5f3b8c2ce1  ce_778c0b53f8c8dc0b   PARTIAL     ratio 0.8784  measured 65   COURT_INVALID
```

65 belongs to a **different event, in a different analysis, that is not complete**. The
number reached the brief through my previous report, where I pasted one event's
`features_measured` into another event's example block while writing up an exploration
dump. Both values are now asserted against the records on disk (`test_12`, `test_13`), so
the confusion cannot recur silently. I have not adjusted anything to make 65 appear —
the instruction that governs here is *do not improve the numbers*.

## 1. The existing upstream evidence chain (§1)

There is one canonical event representation: `shot_event_service.shot_events()`, built
last phase. It already joined the four per-frame blocks on `event_id`. This phase extended
it with the audit fields rather than creating a second model, and the audit service reads
**only** that join — `test_01` scans it for the frame-access idioms (`_block(`,
`_experimental(`, `["experimental_analytics"]`, `frame_records(`) and walks its AST to
confirm no raw block name is ever fetched.

Fields already available before this phase:

```
analysis identity        (none — added this phase; the frames carry only a video digest)
event identity           event_id, start_frame, end_frame, peak_frame, timestamp_seconds
player attribution       attribution_status, track_id, runner_up_track_id
attribution evidence     attribution_evidence (the layer's whole evidence dict)
trajectory evidence      trajectory {status, reason, evidence}
contact evidence         contact_status
feature bundle           feature_status
classification label     label, classification_status, decision, score, score_kind
gate result              via stroke_service.evaluate()
```

Added to the same record this phase, all copied from blocks the pipeline already writes:

```
video_id                          attribution_case              attribution_evidence_level
attribution_reason_codes          racket_detection_id           contact_evidence_status
contact_event_status              court_status                  pose_status
feature_completeness_ratio        features_measured             feature_counts
required_features_measured        required_features_total       feature_contract_status
validation_state                  model_state                   observation_state
decision_policy_version           model_version                 taxonomy_version
label_set_version                 upstream_trust                refused_labels
classifier_reasons                features (19 named features, whole)
```

## 2. Attribution vocabulary (§3)

The canonical tuple is `perception_schema.ATTRIBUTION_STATUSES`:

```
ATTRIBUTED    player_track_id set, evidence_level given
AMBIGUOUS     no player assignment; a runner-up track is named where one competed
REJECTED      attribution explicitly rejected
UNAVAILABLE   no usable attribution evidence (evidence_level L0_NO_EVIDENCE)
```

The audit exposes the layer's word unchanged. `test_06` compares every audit row against
the raw block character for character; `test_05` asserts `AVAILABLE`, `VALID` and
`CONFIRMED` can never appear.

**REJECTED does not occur in any stored analysis.** It is asserted on a synthetic record
(`test_09`) rather than skipped: the handling has to exist before the data does, or the
first REJECTED event ever produced would fall into whichever branch happened to catch it.

Measured evidence levels across all nine analyses:

```
L3_EVENT_TEMPORAL_OVERLAP   15    every ATTRIBUTED and every AMBIGUOUS event
L0_NO_EVIDENCE              33    every UNAVAILABLE event
```

There is no L1 or L2 anywhere in this corpus — attribution is either supported by a
temporal overlap over the event span, or supported by nothing at all.

## 3. Trajectory evidence semantics (§4)

`shuttle.temporal_support` is written **only** by `shuttle_temporal_filter`, which ships
`enabled: false` on a frozen test result. It stays disabled: `test_18` reads
`config/unified_pipeline.yaml` and asserts the resolved value; `test_19` asserts neither
the audit nor the view mentions the field at all.

The real trajectory evidence is per event, in `shot_features.motion`. `test_17` proves the
two are independent: the complete event has `trajectory_status = AVAILABLE` while
`temporal_support` is null on **every one of its analysis's 220 frames**.

**One finding changed the design mid-implementation.** My first `_blocking_gate` put
trajectory before attribution, and reported `TRAJECTORY_INVALID_GEOMETRY` as the blocker
for four events on `upload_5f3b8c2ce1` that were **attributed and classified**, with the
classifier's required features at 3 of 3. An invalid court removes court-metre features;
it stopped nothing. Measured across all nine analyses, **no trajectory state has ever
blocked a classification on this build**. The trajectory state is now reported beside the
gate as evidence, and `test_20` asserts no blocking gate is ever a trajectory state.

## 4. Feature evidence (§5)

Nineteen named features are surfaced whole — value, unit and state — copied from the
feature record:

```
motion.pre_contact_speed / pre_contact_direction / pre_observation_count
motion.post_contact_speed / post_contact_direction / post_observation_count
motion.direction_change / curvature_pre / curvature_post
court_geometry.shuttle_court_x / shuttle_court_y / player_court_x / player_court_y
court_geometry.distance_to_net
player_geometry.pose_body_extent_x / pose_body_extent_y / pose_coverage
shuttle_geometry.approach_direction / departure_direction
```

A feature the layer never published is **absent from the map**, not present holding None:
a key with a null reads as "measured nothing", and the per-feature states exist precisely
to distinguish that from "did not look" (`test_15`).

Nothing is recomputed or rounded. `test_14` compares every surfaced feature against the
raw record; `test_16` walks the AST and fails on any division or call to `round`, `atan2`,
`hypot`, `degrees`, `sqrt`, `cos` or `sin`.

## 5. Classification decision trace (§6)

The classifier already publishes its own rule identifiers. None was invented — a rule
identifier for a rule that does not exist would be the most convincing possible way to
imply one does. `test_25` asserts every identifier shown appears in the classifier's own
record; `test_26` asserts an event with no classifier record says so rather than filling
one in.

```
decision_policy_version   shot_decision_policy/1
model_version             rule_based_experimental/1
feature_contract_version  shot_feature_contract/1
taxonomy_version          shot_taxonomy/1
label_set_version         shot_active_labels/1
model_state               READY_FOR_MEASUREMENT
validation_state          NOT_VALIDATED
observation_state         OBSERVE_ONLY
```

The audit also surfaces `upstream_trust`, the classifier's own trust-ladder verdict, and
`refused_outputs.shot_type_labels` — the layer's own list of what it will not emit.

## 6. Blocking gates, all nine analyses

```
analysis              ev MATCH ATTR UNASS complete  blocking gates
upload_0e46ae10d1      4     0    0     0        0  CONTACT_NOT_A_CANDIDATE 2 · FEATURE_RECORD_UNAVAILABLE 2
upload_1855839a44      3     3    2     1        2  PLAYER_ATTRIBUTION_AMBIGUOUS 1 · LABEL_SET 2
upload_5f3b8c2ce1     26     7    5     2        0  PLAYER_ATTRIBUTION_AMBIGUOUS 2 · CONTACT_NOT_A_CANDIDATE 7
                                                     · FEATURE_RECORD_UNAVAILABLE 12 · LABEL_SET 5
upload_5fc664c081      2     1    0     1        0  PLAYER_ATTRIBUTION_UNAVAILABLE 1 · CONTACT_NOT_A_CANDIDATE 1
upload_7e2d2e46f0      0     0    0     0        0  (no contact event)
upload_996d06fb8b      7     2    0     2        0  CONTACT_NOT_A_CANDIDATE 1 · FEATURE_RECORD_UNAVAILABLE 4
                                                     · PLAYER_ATTRIBUTION_UNAVAILABLE 1 · _AMBIGUOUS 1
upload_acde4ff912      3     2    0     2        0  FEATURE_RECORD_UNAVAILABLE 1 · PLAYER_ATTRIBUTION_AMBIGUOUS 2
upload_af9cbeec82      3     2    0     2        0  FEATURE_RECORD_UNAVAILABLE 1 · PLAYER_ATTRIBUTION_AMBIGUOUS 2
upload_d77844af3d      0     0    0     0        0  (no contact event)
```

**Seven events across two analyses stop only at `LABEL_SET`.** Every upstream link is
satisfied, the player is attributed, the feature contract reads SATISFIED — and no stroke
name can be emitted, because the active label set contains one label. That is a decision
recorded in a taxonomy file, not a limitation of the footage, and it is now visible per
event rather than inferred. `test_27` asserts the number is greater than zero, so the
claim fails loudly if it stops being true.

## 7. Match versus player (§7)

Presented as a **partition**, never as an addition:

```
upload_5f3b8c2ce1

   MATCH EVENTS        7
   PLAYER-ATTRIBUTED   5      (Player 7 → 4, Player 13 → 1)
   UNASSIGNED          2      (2 ambiguous)
```

`4 + 1 = 7` is false and the layout must not invite it. Three separate figures are shown
with the relationship stated: the match total is read from the events, and the other two
partition them. `test_30` asserts `player_attributed + unassigned == match_events` on
every analysis; `test_31` asserts behaviourally that on this analysis the match total and
the player-row sum **differ**.

## 8. Example: a complete event

```
Event            ce_4f83bbc81f40e888
Analysis         upload_1855839a44
Video digest     ea675ebaca6c1b955b6d18eb74f7d5ca
Frames           133–135, peak 135, duration 3, support 3

Contact          CONTACT_EVENT_CANDIDATE     evidence MEASURED
Attribution      ATTRIBUTED                  player_track_id 2 → Player 2
                 case A_SINGLE_PLAYER_THROUGHOUT
                 evidence_level L3_EVENT_TEMPORAL_OVERLAP
Trajectory       AVAILABLE                   court COURT_VALID
Features         AVAILABLE                   ratio 1.0   measured 74   required 3 of 3
                 contract SATISFIED
Classification   SHOT_CANDIDATE              SHOT_CANDIDATE_NOT_VALIDATED
                 score 1.0 (MODEL_SCORE_UNCALIBRATED — not a probability)
Blocking gate    LABEL_SET
Scope            PLAYER_ATTRIBUTED
```

## 9. Example: ambiguous events

```
Event            ce_801a56d21152c14c        (upload_1855839a44)
Frames           103–106, peak 104, duration 4, support 4
Attribution      AMBIGUOUS                  no player assignment
                 case E_COMPETITIVE_CANDIDATES
                 evidence_level L3_EVENT_TEMPORAL_OVERLAP
                 runner_up_player_track_id 3
                 distinct_players_in_span 2
Blocking gate    PLAYER_ATTRIBUTION_AMBIGUOUS
Scope            MATCH_ONLY
```

Two players had competitive evidence over this event. It counts for the match and for
nobody, and it is not silently dropped from the match total (`test_30`).

## 10. Taxonomy activation status (§6)

```
SHOT_CANDIDATE    ACTIVE        DECLARED_ACTIVE      the one emitted label
CLEAR             INACTIVE      DECLARED_INACTIVE
DROP              INACTIVE      DECLARED_INACTIVE
SMASH             INACTIVE      DECLARED_INACTIVE
DRIVE             INACTIVE      DECLARED_INACTIVE
LIFT              INACTIVE      DECLARED_INACTIVE
NET_SHOT          INACTIVE      DECLARED_INACTIVE
DEFENCE           INACTIVE      DECLARED_INACTIVE
SERVE             INACTIVE      DECLARED_INACTIVE
HIGH_SERVE        —             NOT_DECLARED
LOW_SERVE         —             NOT_DECLARED
FLICK_SERVE       —             NOT_DECLARED
```

`test_47` reads the taxonomy file and asserts the active set is exactly
`("SHOT_CANDIDATE",)` and that no serve subtype was added; `test_48` asserts every stroke
and SERVE is still INACTIVE.

## 11. Cross-video isolation (§9)

Every audit row carries the `analysis_id` its caller supplied and the frames' own
`video_id`. The id is not derived from the event: two analyses can hold events at the same
frame numbers, and a frame carries only a video digest.

```
test_36   every row's analysis_id is the analysis it came from
test_37   two analyses share no event id, no video digest, and a track_2 in each
          is two different players — nothing joins them
test_38   auditing analysis A, then B, then A again returns identical rows
```

## 12. Zero, missing, inactive, not declared (§10)

```
measured zero        completeness ratio 0.0, features_measured 0   → shown as 0
no measurement       None                                          → shown as —
declared inactive    DECLARED_INACTIVE                             → shown as inactive
not declared         NOT_DECLARED                                  → shown as NOT_DECLARED
```

`test_39` asserts a synthetic event with no feature record reports `None` and never `0`;
`test_40` finds a real measured-zero ratio in the corpus and asserts it survives as `0.0`;
`test_41` asserts the audit renderer has no `or 0` / `else 0` and does render an em dash.

## 13. Static and behavioural safety scans (§14)

Preferring AST and behaviour over substrings, because a substring scan matches its own
refusal:

```
test_42   no second player resolver in any view, the audit, or the join
test_43   AST: no comparison in the audit or join mentions angle, speed, velocity,
          height, shuttle_y, displacement, curvature or direction_change
test_44   no stroke name is a string literal in the audit or the view
test_45   no fallback model
test_46   AST: no arithmetic on a measurement in the view (list operands excluded —
          a column-width list is layout)
test_47   no undeclared label activated
test_48   no inactive label activated
test_18   shuttle_temporal_filter still resolves to false
test_31   the match total is not summed from player rows — asserted behaviourally on
          the analysis where the two differ
```

Two of these scans had to be narrowed during implementation, both the same trap:

- `test_01` first banned the token `contact_event_attribution` in the audit. But the
  audit's `"source": "contact_event_attribution.status"` is exactly what makes it an
  audit — it tells the reader which layer produced the verdict. The scan now targets the
  access idioms and walks the AST for a fetch, so naming a source stays legal and reading
  one does not.
- `test_45` caught the word "fallback" in a trailing comment on an import guard. I
  reworded the comment rather than loosening the ban.

## 14. The AI Coach (§12)

The coach consumes the audit and may state the partition:

```
7 shot candidates were detected.
Attributed to a player: Veer 1, Aarav 4.
7 events at match level, 5 attributed to a player and 2 left unassigned: 2 ambiguous.
A shot candidate means an event record satisfied the feature contract. It is not a
smash, a drop, a clear, a drive, a lift or a net shot, and it is never mapped into one.
```

`test_50` attempts the prohibited statement directly — "Who hit more smashes?", "How many
smashes did Aarav hit?", "Did Aarav play more drops than Veer?" — and asserts no answer
contains "hit more", "played more", or a smash count. `test_51` asserts no answer claims
validation.

## 15. Files

```
NEW      streamlit_app/services/shot_audit_service.py     the audit projection
NEW      src/tests/test_shot_evidence_audit.py            54 tests

EDITED   streamlit_app/services/shot_event_service.py     audit fields on the canonical
                                                          event; no new read of any block
EDITED   streamlit_app/dashboard/views/shots.py           scope split + audit expander
EDITED   streamlit_app/services/coach_question_router.py  states the partition

INTENTIONALLY UNTOUCHED
  src/                          the whole pipeline, schemas and components
  config/unified_pipeline.yaml  shuttle_temporal_filter stays disabled
  SHOT_LABEL_TAXONOMY.json      no label added, none activated
  outputs/                      no analysis re-run, no record rewritten
  streamlit_app/services/analysis_capability.py, stroke_service.py, and every
  numeric or attribution validator
```

## 16. Regression

Full suite, all 76 modules, run with both dashboards stopped:

```
Tests
  existing:  4036   (baseline from the previous phase)
  new:         56   test_shot_evidence_audit.py
  total:     4092
  passed:    4091
  failures:      1
```

Baseline was 4035 passed / 1 failed. The one failure is the same pre-existing, unrelated
`test_interactive_dashboard.test_28_the_video_digest_comes_from_content_not_a_filename` —
untouched, as instructed.

**No existing test was modified by this phase.** Every module that touches the changed
services was re-run and is green:

```
test_shot_evidence_audit.py            NEW   56 pass   0 fail
test_shot_classification_activation.py       55 pass   0 fail
test_shot_serve_dashboard.py                 77 pass   0 fail
test_coach_conversation.py                   63 pass   0 fail
test_rally_story_stroke.py                   48 pass   0 fail
test_stroke_rally_dashboard.py               58 pass   0 fail
test_coach_dashboard.py                      76 pass   0 fail
```

## 17. Confirmations

```
ACTIVE_LABELS                    ("SHOT_CANDIDATE",)          unchanged
SERVE                            INACTIVE                     unchanged
HIGH_SERVE / LOW_SERVE /
  FLICK_SERVE                    NOT_DECLARED                 unchanged
shuttle_temporal_filter          enabled: false               unchanged
Validation status                NOT_VALIDATED                unchanged
Analytics modified               0
Evidence modified                0
Pipeline modified                0
Tracking modified                0
```

## 18. A second silent null, found while checking the report

While verifying the frame numbers quoted in §8 I found that `peak_frame` was read as
`contact_event.evidence.peak_frame_index` — **a key the record does not have**. It lives
at the top level of `contact_event`. The audit field was therefore null on every event in
the repository, which is worse than an absent field: a reader takes a null peak as "no
peak was found". `contact_event.evidence` holds `peak_score`, `peak_temporal_support`,
`candidate_count` and gap measurements — scores, not frame indices.

Fixed, and `duration_frames` and `support_count` added alongside. `test_55` compares the
audit's value to the raw record; `test_56` generalises the guard — it fails on **any**
audit field that is null across the whole nine-analysis corpus, since such a field is
either dead or misread.

That check is the reason the §8 and §9 examples in this report carry real frame numbers
(133–135 and 103–106) rather than the ones I first wrote from memory.
