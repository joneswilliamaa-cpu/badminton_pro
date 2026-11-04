# Player identity V4 - architecture

V4 is `player_identity.mode: candidate`. It is opt-in only: the shipped default is still `legacy`
(BASELINE v1), and `production` is refused unless `PRODUCTION_READINESS.json` says
PRODUCTION_READY with every gate PASS. V3 is kept as `mode: v3_rejected`. It reproduces every
stored V3 resolution exactly, and it stays rejected.

Code: `src/identity/player_identity.py` (sha cb7290453608), `config/player_identity.yaml`
(1e92af66813a), section `v4:`. Line numbers below are of that version.

## 1. The principle, as code

| when | V4 does | where |
|---|---|---|
| the tracker is probably right | keep its identity, with no cut | `_v4_evaluate_crossings` -> `PRESERVED` (l.996-1168) |
| evidence is weak or missing | keep the identity, record an `IDENTITY_UNCERTAIN` interval | `PRESERVED_UNCERTAIN` + `v4_intervals` (l.1187-1193) |
| evidence contradicts it | investigate over the long window (if enabled) | `CONTRADICTION_*` branch (l.1114-1137) |
| several independent channels prove it wrong | reassociate | `TRACKER_CONFLICT` -> `_apply_v4_reassociation` (l.2106) |
| the evidence stays ambiguous | preserve, uncertain | `CONTRADICTION_NOT_STRONG` / `_NOT_CONFIRMED` |
| tracker wrong, target unknown | `IDENTITY_CONFLICT`, no public id | `CONFLICT_UNRESOLVED` |

## 2. Identity hierarchy

```
detection  ->  local_track_id (the tracker)  ->  tracklet (a piece of a raw track)  ->  player_id
                                  |                        |
                       TRACKER_CONSISTENT        tracker_state, intervals, tracklet_role
                       TRACKER_CONFLICT          (V4-only map fields)
```

The mapping is still `(track_id, start_frame, end_frame) -> player_id`. A raw track is cut only by:

- a shot change;
- a dissolve;
- a teleport (v1);
- a kinematic jump (> 0.9 box heights within <= 2 frames);
- a crossing group V4 decided is a `TRACKER_CONFLICT`.

A crossing the tracker got right is never cut. That cut was V3's failure F1, which split every
crossing.

## 3. Crossing evaluation (`_v4_evaluate_crossings`)

Crossings are the V3 encounter groups (`_encounter_groups`, l.856): intervals in which two real
boxes overlap by coverage > 0.25. For every member pair (i, j):

1. **Windows.**
   - The short window is `context_frames` (45) before and after the overlap.
   - The long window is `reassociation_window_frames` (300).
   - Both are bounded by the neighbouring crossings of the same track, by its kinematic jumps
     and by its shot. A window never borrows evidence from another crossing.
2. **Court side (decisive).** Two players clearly on opposite halves before and after:
   - same sides -> `TRACKER_CONSISTENT` (`COURT_SIDE_CONSISTENT`);
   - exchanged sides -> `TRACKER_CONFLICT` (`COURT_SIDE_EXCHANGED`).
3. **Evidence Δ = continue - swap.** Per channel (shirt, lower body = shorts/shins/shoes, pose,
   ReID when available): `s(before_i, after_i) - s(before_j, after_i)`, summed over the
   survivors (the full 2x2 hypothesis test, `_pair_delta` l.1904). The channels are combined
   with `swap.*_weight` (appearance 1, lower body 1, pose 0.5, motion 0).
   `require_appearance_channel` means Δ is undefined without a shirt, lower-body or ReID
   channel. Motion is not identity evidence.
4. **Decision.**

| Δ | rule | verdict |
|---|---|---|
| undefined | nothing measurable | CONSISTENT, uncertain (`NO_MEASURABLE_EVIDENCE`) |
| >= -0.10 | `contradiction_threshold` | CONSISTENT (uncertain if < `ambiguity_margin` 0.10) |
| <= -0.234 with >= 2 channels each <= -0.05 and >= 15 after-frames | strong, independent, sustained | **CONFLICT** (`STRONG_CONTRADICTION`) |
| otherwise | investigate over the long window, same strong test | CONFLICT (`CONTRADICTION_CONFIRMED_OVER_WINDOW`), else CONSISTENT, uncertain |

With `temporal_reassociation: false` (the shipped V4 configuration, section 7), the
investigation step is skipped: CONSISTENT, uncertain (`CONTRADICTION_NOT_STRONG`).

5. **Group decision.**

| group | decision | cut |
|---|---|---|
| no conflicting pair | `PRESERVED` / `PRESERVED_UNCERTAIN` | none. Uncertain members get an interval `f0 .. f1 + context_frames` |
| 2 members, conflict | `REASSOCIATED_SWAP` (both survived) / `REASSOCIATED_TAKEOVER` | both tracks |
| more members, ONE conflicting pair whose members agree with everyone else | confined `SWAP` / `TAKEOVER` | that pair only |
| anything else | `CONFLICT_UNRESOLVED` | the conflicting tracks: `IDENTITY_CONFLICT`, public id null |

Every pair carries a per-hypothesis component record (brief section 11). For CONTINUE and SWAP
it has `tracker_continuity` (1 / 0), `appearance`, `lower_body`, `pose`, `reid` when available,
and `total`, weighted by `tracker_continuity_weight` and the channel weights.

## 4. Tracklets

| role | meaning |
|---|---|
| `EXISTING_PLAYER_TRACKLET` | joined an existing player (stitched) |
| `NEW_PLAYER_CANDIDATE` | founded an identity, or no existing player was compatible |
| null | uncertain / conflicting: it could be either |

A short tracklet of an existing player attaches through ordinary association.
`short_track_existing_player_attach: false` leaves it unassigned
(`SHORT_TRACKLET_ATTACHMENT_DISABLED`). Initialisation is unchanged from v1: a participant needs
an ANCHOR identity, >= 45 real observations, >= 2 s, and a CONFIRMED_PLAYER piece.

## 5. Gallery

- Interval frames never enter a gallery (`_gallery_obs`, l.2423).
- An `IDENTITY_UNCERTAIN` or `IDENTITY_CONFLICT` tracklet never updates a gallery (`_absorb`).
- A sample closer to another live identity is refused (contamination).
- Appearance drift on a join follows `v4.drift_action`:
  - `flag` (default): joined, `IDENTITY_REVIEW_REQUIRED`, kept out of the gallery;
  - `refuse`: `IDENTITY_CONFLICT`.

## 6. Read side and downstream

| element | V4 behaviour |
|---|---|
| `Resolution.canonical_state(track, frame)` | returns `IDENTITY_UNCERTAIN` inside an interval of a confirmed tracklet; the identity is kept, only certainty is lowered |
| `Resolution.tracker_state(track, frame)` | returns `TRACKER_CONSISTENT` / `TRACKER_CONFLICT` |
| `Resolution.event_identity` | keeps its 4-key contract. Inside an interval the event is owned by the preserved player |
| V4-only map fields | `tracker_state`, `intervals`, `tracklet_role` appear only in V4 documents; legacy and v3_rejected documents are byte-for-byte as before |
| every resolution | says `identity_version` (`v1` / `v3` / `v4`). `--identity-mode candidate` (`scripts/analyse_video.py`, `scripts/resolve_player_identity.py`) is the only way to run V4 |
| failure | a V4 failure is reported as `player_identity_error`; legacy output is never substituted for it |

## 7. Configuration (`config/player_identity.yaml`, `v4:`)

| key | value | basis |
|---|---|---|
| tracker_consistency | true | V4 itself |
| temporal_reassociation | **false** | pre-declared simplest-arm rule (`v4_selection.json`): F (no temporal) = G on every dev / regression metric |
| preserve_tracker_on_ambiguity | true | the brief |
| tracker_continuity_weight | 1.0 | declared |
| contradiction_threshold | 0.10 | declared |
| strong_contradiction_threshold | 0.234 | dev rule: min reviewed CONTINUE Δ (-0.184) - 0.05 (`v4_dev_selection.json`) |
| ambiguity_margin | 0.10 | declared |
| min_contradicting_channels | 2 | declared (independence) |
| channel_contradiction_floor | 0.05 | declared |
| context_frames / reassociation_window_frames / identity_switch_confirmation_frames | 45 / 300 / 15 | inherited from V3 |
| short_track_existing_player_attach | true | the brief |
| drift_action | flag | v1 behaviour (one contradicting channel never refuses a join) |

ReID stays unavailable (`make_reid_provider("none")`); no checkpoint was introduced.

## 8. What V4 cannot do (by construction)

- **A swap between teammates in IDENTICAL kits whose only disagreeing channel is lower body is
  never reassociated.** One channel is not independent evidence. Such a crossing is preserved
  with an `IDENTITY_UNCERTAIN` interval (test_v07), so it is flagged but not fixed.
- **A crossing with no measurable channel (no shirt or lower-body crop on either side) is never
  reassociated.** Pose alone does not define Δ.
- **Intervals are bounded by `context_frames`.** A wrong preserved identity stays wrong after the
  interval ends.
