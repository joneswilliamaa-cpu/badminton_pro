# Hybrid identity: the segment fix (policy v3)

**Status: still NOT_READY_FOR_PRODUCTION.** `persistent_identity.enabled` is still `false`, and
production identity is still `player_identity.mode: legacy`. This fix does not authorize a
rollout.

Related reports:
- Why the two merges happened: `HYBRID_IDENTITY_SAME_TEAM_FAILURE_ANALYSIS.md`.
- What the fix does on every clip: `HYBRID_IDENTITY_SEGMENT_REGRESSION.md`.

## 1. What changed, in one paragraph

- **Identity segments now have boundaries the tracker never drew.**
  - **Unverified crossing:** V4 kept the tracker's identity at a crossing without verifying it,
    between two people on the same half of the court. The crossing becomes a TRANSITION
    (UNKNOWN), and the pieces around it become separate identity segments that are never
    automatic.
  - **Jump carry:** a segment that holds an earlier segment's player across a jump the tracker
    itself split on, with no decisive match of its own, is never automatic.
- **Supporting changes:**
  - a user's answer now applies only to the frames it was given about;
  - uncertain segments get the same boundaries, so one "Yes, this is me" cannot cover two
    people;
  - every decision records the evidence behind its boundaries;
  - the resolver version is now `hybrid_resolver/2`.
- **Untouched:** the tracker output (track ids, track segment ids) and every identity threshold.

## 2. Boundaries independent of tracker segments

A tracker segment `Tn.k` is one identity segment (`Tn.k/I0`, WHOLE) unless something inside it
says the person may have changed. There are now two sources.

| source | since | window that becomes TRANSITION |
|---|---|---|
| V6-P purity verdict SUSPECT / IMPURE (unless outweighed, policy v2) | v1 | the strongest persistent change run ± `transition_half_window_frames` (6) |
| **an unverified crossing** (§3) | **v3** | **V4's own uncertainty interval** for that crossing, clipped to the segment |

- **Windows that overlap or touch merge into one TRANSITION.**
- **Parts:**
  - BEFORE (first piece);
  - TRANSITION;
  - BETWEEN (a piece between two transitions; new in v3);
  - AFTER (last piece).
- **Ids are positional.**
  - The piece before window *k* is `/I{2k}`, window *k* is `/I{2k+1}`, and the last piece is
    `/I{2n}`. So one window gives BEFORE `/I0`, TRANSITION `/I1`, AFTER `/I2`, exactly as in v2.
  - An empty piece leaves its id unused.
- **The window is V4's interval, not a tuned width.** V4 marks IDENTITY_UNCERTAIN from the
  crossing's start through its re-association window, and that span is used as is.

## 3. Rule A — an unverified crossing is a boundary

An IDENTITY_UNCERTAIN interval on a row becomes a TRANSITION when **all** of these hold:

1. `policy.segment_boundaries.enabled` and `.unverified_crossings` are true.
2. The row is a person (not OFF_COURT_PERSON). With `confirmed_rows_only: false` (shipped), any
   person row qualifies, not only CONFIRMED ones.
3. The interval's reason contains one of `unverified_reasons`:
   - NO_MEASURABLE_EVIDENCE (V4 measured nothing it counts);
   - CONTRADICTION_NOT_STRONG (V4 measured a contradiction too weak to act on).
4. At least one partner track **of this pair** was left unverified by V4. An interval's reason
   pools every pair of the crossing group, so a partner whose own pair V4 verified (court side,
   agreeing evidence) does not count. A missing pair record counts as unverified.
5. Not every such partner is measured on the **opposite half** of the court
   (`same_half_only: true`):
   - The side follows the identity layer's own rule: median of at least 3 court positions, at
     least `swap.court_side_min_distance_m` (1 m) from the net. It is taken over the crossing
     frames, else over V4's context window (45 frames).
   - An unknown side is a boundary. The conservative default holds.
   - **Why opposite halves are exempt:** an invisible swap needs both people on the same half. A
     box handed across the net would move metres on court, and the tracker splits on that
     (Rule B covers that case).

A crossing that fails condition 4 or 5 is still recorded on the segment as
`crossings_not_split`, with kind ONLY_VERIFIED_PAIRS_NOT_SPLIT or CROSS_NET_PAIR_NOT_SPLIT and the
same evidence fields. Every crossing the rule considered is auditable.

**Decisions:**

| part | state | rule / reason |
|---|---|---|
| TRANSITION | UNKNOWN | R1 TRANSITION_BETWEEN_PEOPLE |
| BEFORE / BETWEEN / AFTER, with a candidate | NEEDS_CONFIRMATION | R4 UNVERIFIED_CROSSING_IN_TRACKER_SEGMENT (POSSIBLE_PERSON_CHANGE_IN_TRACKER_SEGMENT when a purity run also bounds it) |
| BEFORE / BETWEEN / AFTER, no candidate | UNKNOWN | R4 (same reasons) |

## 4. Rule B — an identity carried across a tracker jump is never automatic

A segment is NEEDS_CONFIRMATION (R4 IDENTITY_CARRIED_ACROSS_TRACK_JUMP) when **all** of these
hold:

1. `segment_boundaries.enabled` and `.kinematic_jump_carry` are true.
2. Its `split_reason` is one of `jump_split_reasons` (KINEMATIC_JUMP, TELEPORT). The tracker
   itself cut the track because the box moved implausibly.
3. It is CONFIRMED_PLAYER, and an **earlier** CONFIRMED segment of the same track holds the same
   player. The rule looks back past short uncertain blips such as `T35.1`.
4. Its own cross-cut decision is not a decisive match: either it is not a match, or its margin is
   below the ambiguity margin.
5. Its source is not the user's own anchor. A USER_CONFIRMED / USER_REFERENCE segment stays
   USER_CONFIRMED.

The decision records `carried_across_jump`:
- the segment the player was carried from and its end frame;
- the segments in between;
- the player and the jump frame;
- the split reason;
- the segment's own decision, association method and margin.

## 5. Decision order (policy.decide)

1. U1, a user statement about this identity segment: USER_CONFIRMED / "not them".
2. R1, TRANSITION: UNKNOWN.
3. R2, off court.
4. R3, conflict.
5. **R4, a part of a split segment: NEEDS / UNKNOWN.**
6. **R4, a jump carry: NEEDS.**
7. R5–R7, as before.

A user's answer therefore outranks both new rules. Nothing outranks a TRANSITION except the
user's own statement about that exact transition, and transitions are never asked about.

## 6. A user confirmation applies only to its own identity segment

- **Bound to frames, not just an id.**
  - Each statement's hashed evidence snapshot already records the frame span it was made about.
  - A statement now applies only where the identity segment has the same id **and** the same
    span (`resolver.bind_statements`).
  - A statement whose segment was cut differently since is never re-targeted onto other frames.
    It is listed in `hybrid.user.statements_not_applied` with the reason SEGMENT_SPAN_CHANGED or
    SEGMENT_NOT_IN_THIS_RESOLUTION.
  - The service counts a segment as answered or skipped only for statements bound to its
    current span, so a re-cut segment can be asked about again (test 44).
- **Partial answers stay local, as in v2.** A "me" on a BEFORE / BETWEEN / AFTER part makes only
  that part USER_CONFIRMED. Only WHOLE-segment statements become anchors that the base
  propagates (tests 10 and 43).
- **Repeating an answer is not a conflict.**
  - For example, "None of these is me" after one of them was corrected to "not me".
  - A *different* answer still needs a correction.
  - A second "me" never creates a second anchor (test 49; found by the benchmark's correction
    experiment under v3).
- **Corrections** invalidate anchors and gallery entries by identity segment id, as in v2. After
  a re-cut this can invalidate an older entry made for a longer span with the same id. That
  errs toward removing trust, never adding it.

## 7. The gallery stays clean

Admission is unchanged. An automatic (LOW-trust) entry still needs all of:
- AUTO_CONFIRMED and the user's player;
- **part WHOLE**;
- segment and chain TRACK_PURE;
- at least 2 measured components and at least 2 s;
- no conflict nearby.

So:
- **Split parts:** BEFORE, BETWEEN and AFTER parts are never admitted automatically.
- **Jump carries:** they are NEEDS, never AUTO.
- **A user-confirmed part** gets a HIGH-trust entry built only from that part's own frames. Rule
  A's boundaries now keep those frames to one person in the known cases.

Test 43 checks every split part, even when forced to AUTO, and every non-automatic segment.

## 8. Questions

- **New switch:** `questions.ask_when_no_player_is_automatic: true`.
- **What it fixes:** when no player is automatic, "Which player are you?" has nothing to offer.
  In v2 the flow then asked nothing at all. It now asks "Is this you?" about the most useful
  uncertain segment.
- **Why it matters here:** the fix makes such clips more common.

## 9. What every decision records (audit)

**Per decision:**
- `decision_version` (`hybrid_resolver/2`);
- `part` and `part_reason`;
- `boundary_evidence`, on every part next to a boundary:

  | boundary kind | fields recorded |
  |---|---|
  | unverified crossing | group, interval, crossing frames, V4 decision; partner tracks and unverified partners; court sides; V4's per-pair verdict, why, uncertainty, delta, channels and evidence frames |
  | purity run | change-run frames, purity state, worst agreement |

- `carried_across_jump` (§4);
- `crossings_not_split` (§3).

**Per resolution:**
- `resolver_version`, `config_digest`, `base_config_digest`, `code_fingerprint`;
- `statements_applied` and `statements_not_applied`.

## 10. Configuration

`config/hybrid_identity.yaml` → `persistent_identity.policy.segment_boundaries`:

```yaml
segment_boundaries:
  enabled: true
  unverified_crossings: true
  unverified_reasons: [NO_MEASURABLE_EVIDENCE, CONTRADICTION_NOT_STRONG]
  same_half_only: true
  confirmed_rows_only: false
  kinematic_jump_carry: true
  jump_split_reasons: [KINEMATIC_JUMP, TELEPORT]
```

and `persistent_identity.questions.ask_when_no_player_is_automatic: true`.

- **Unknown keys are refused** (test 45).
- **Policy v2, decision for decision:** set `segment_boundaries.enabled: false` and
  `questions.ask_when_no_player_is_automatic: false` (§11).
- **The jump rule alone:** set `unverified_crossings: false`. It removes case 2 only, at no
  measured cost (`HYBRID_IDENTITY_SEGMENT_REGRESSION.md`).
- **Rollback of the whole layer:** `enabled: false`, unchanged.

## 11. Fix off = policy v2, verified decision for decision

`outputs/hybrid_identity/policy_v2_decisions_reference.json` holds the decisions of the pre-fix
package on all 8 benchmark clips:
- code fingerprint `5da86230620ae30e…`, the fingerprint of the stored pre-fix benchmark;
- 12 fields per decision: ids, part, frames, state, player, candidate, rule, reason, is_user,
  observations.

The regression script resolves every clip with both switches off and compares the result with
the reference. **Identical on all 8 clips** (634 decisions).

## 12. Not touched

- **Perception and tracking:** the detector, ByteTrack, the Kalman recovery, track ids and track
  segment ids.
- **Identity modes:** legacy, V3, V4, V5, V5.1, V6, V6-P and persistent.
- **Thresholds:** every identity threshold.
- **Production and gates:** `config/player_identity.yaml` (still `mode: legacy`), the readiness
  gates (H1–H12, R01–R18; none edited or relaxed), and the production post-pass (test 47 checks
  that legacy output is byte-identical with the fix on).
- **Frozen contracts:** the 4-key `event_identity` contract (test 31) and the identity
  ground-truth contracts.

## 13. Files

**Changed (hybrid package and config only):**

| file | change |
|---|---|
| `src/identity/hybrid/resolver.py` | rules A and B in `identity_segments`; `bind_statements`; boundary evidence on decisions; `hybrid_resolver/2` |
| `src/identity/hybrid/policy.py` | PART_BETWEEN; R4 for every split part with its reason; the jump-carry rule |
| `src/identity/hybrid/config.py` | `policy.segment_boundaries` and `questions.ask_when_no_player_is_automatic` defaults |
| `src/identity/hybrid/service.py` | statements carry their frame span; answered / skipped bound to current spans; repeat answers |
| `src/identity/hybrid/questions.py` | the "nobody automatic" fall-through |
| `config/hybrid_identity.yaml` | the new keys, documented |
| `src/tests/test_hybrid_identity.py` | tests 38–50 (13 new; tests 1–37 unchanged) |

**Created:**
- `scripts/hybrid_identity_segment_regression.py`;
- `outputs/hybrid_identity/policy_v2_decisions_reference.json`;
- the three reports.

## 14. How the design got here (disclosed)

v3 was revised twice after measuring. Each step is in `segment_regression.json` as a variant.

1. **First design:** every unverified crossing on a confirmed row was a boundary
   (`all_crossings`).
   - It removed both merges.
   - It also collapsed automatic coverage on clips with no merges at all. On the validation clip
     IDF1 fell from 0.954 to 0.157, and on `upload_0e46ae10d1` from 0.995 to 0.000.
2. **Measured the crossings themselves** (`crossing_anatomy`). Every labelled person change sat
   at a same-half pair, so the **same-half condition** and the **per-pair verdict** were added on
   physical grounds:
   - `upload_0e46ae10d1` recovered to 0.759 and `video5_s0` fully.
   - The validation clip did not: its crossings are same-half teammates.
3. **Remaining mixed question units:** extended to **uncertain rows**, which costs no automatic
   identity.

**Consequences:**
- The six labelled clips informed v3, so they are **development evidence for v3, not held-out
  evidence**.
- The final test clip (`v4_test_compilation_900`) was not read.
- The "mixed units" metric and the crossing anatomy are evaluation code written during this
  work.

## 15. Hashes and commands

| item | value |
|---|---|
| resolver version | `hybrid_resolver/2` (was `hybrid_resolver/1`) |
| code fingerprint (sha256 over `src/identity/hybrid/*.py`) | `ed655152fc633eae5d40e86754c59f6c97fd00d313118f3a183c8ef8720f27d9` (was `5da86230620ae30e…`) |
| `config/hybrid_identity.yaml` sha256 | `62929f03d291e802…` |
| shipped configuration digest (`enabled: false`) | `d7019ad979fb9e8e…` |
| benchmark configuration digest (`enabled: true`, `rollout: shadow`) | `04e2861d804dbeb3…` (was `99f0d143407772cc…`) |
| `config/player_identity.yaml` (production, unchanged, `mode: legacy`) | `6109858ecd2bd18d…` |
| `src/identity/hybrid/resolver.py` / `policy.py` / `config.py` / `service.py` / `questions.py` | `2a2720ed…` / `5314d00d…` / `6cd2ae10…` / `81e44b56…` / `59039f9f…` |
| `policy_v2_decisions_reference.json` | `26b9c16f9516c4ba…` |

Commands (repository root, `.venv313`):

```
python src/tests/test_hybrid_identity.py               # 50 tests
python scripts/hybrid_identity_segment_regression.py   # cases, variants, v2 equivalence, affected segments
python scripts/hybrid_identity_benchmark.py            # development benchmark, gates H1-H12
python scripts/hybrid_identity_performance.py
python scripts/hybrid_identity_tests.py                # + 20 existing modules vs baseline
python scripts/hybrid_identity.py readiness
```
