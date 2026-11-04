# Player identity V4 - audit of V3 (before any V4 change)

Code under audit: `src/identity/player_identity.py` (sha e9208c06fd99, the last V3 amendment in
`outputs/player_identity_benchmark/V3_PREREGISTRATION.json`), `config/player_identity.yaml`
(d46cd9c4f463). Evidence: `hardening_results_{validation,test,regression}.json` and the stored
V3 resolutions `*_CANDIDATE_v3_resolution.json`. Line numbers are of that version.

## 1. V3 decision flow

```
ingest (update / ingest_frame, l.627-726)
  -> build_tracklets (l.928)
       cuts: SHOT_CHANGE, DISSOLVE, TELEPORT (v1), KINEMATIC_JUMP (l.~975),
             ENCOUNTER_OVERLAP + ENCOUNTER at every encounter group (l.~985)
       then _appearance_split (l.1039), _trim_occluded (l.1012)
       then _tag_encounters (l.885): before / during / after pieces per group
  -> stitch (l.1425)
       classify EVERY PIECE (l.1070)          <- per-piece candidate classes
       batch by birth; for each batch:
         during pieces -> IDENTITY_UNCERTAIN, unassigned            (l.1443-1460)
         after pieces  -> _resolve_encounter(group) FIRST            (l.1676)
              CONTINUE / SWAP / RECOVERED_* -> _join_encounter       (l.1939)
              UNRESOLVED -> _unsafe(IDENTITY_UNCERTAIN)              (l.1996)
              NO_PRIOR_IDENTITY -> ordinary association
         everything else -> associate / _assign_batch / margin / _join / _unsafe / _found
  -> _reanchor (l.1867, temporal on): ids move to the longest chain of a lineage
  -> _participants (l.2112): ANCHOR + >= 45 real obs + >= 2 s + a CONFIRMED_PLAYER piece
  -> finalize / _map_entry / Resolution
```

## 2. Where V3 does each thing

| question | V3 location |
|---|---|
| splits tracks | `build_tracklets`: an encounter group ALWAYS cuts every member track twice (start and end of the overlap), whatever the evidence; KINEMATIC_JUMP cuts |
| creates new tracklet pieces | the same cuts + `_appearance_split` + `_trim_occluded` |
| rejects short pieces | `classify` per piece: < 10 real obs or < 0.5 s -> TRACK_CANDIDATE; `_found` only for PLAYER/CONFIRMED pieces; `_unsafe` leaves a TRACK_CANDIDATE unassigned |
| marks crossings uncertain | `_resolve_encounter`: `delta is None` (no shirt / lower-body / ReID channel on all four sides) with `swap.unverifiable: uncertain` -> no verdict -> UNRESOLVED; also any Delta in (-0.232, -0.203) |
| discards tracker identity | UNRESOLVED -> `_unsafe(t, IDENTITY_UNCERTAIN, "TEAMMATE_SWAP_UNRESOLVED")`: the after-piece founds a PROVISIONAL identity (never a participant, public id null) - the tracker's link to the before-identity is dropped for the rest of the chain |
| initialises new players | `_found` (ANCHOR) for a PLAYER/CONFIRMED piece with no confident candidate; `_unsafe` (PROVISIONAL) for unsafe joins |
| switches persistent ids | SWAP / RECOVERED_SWAP in `_resolve_encounter`; `_reanchor` moves ids between chains |
| identity confidence | joins: association score (`_combine`); encounter joins: `0.55 + (Delta - continue_threshold)` or 0.9 on court side; founding: obs / 45 x in-court fraction |

## 3. Configuration in force (V3 candidate)

swap: `encounter_coverage 0.25`, `encounter_join_frames 8`, `context_seconds 1.5`,
`min_samples 3`, `continue_threshold -0.203`, `swap_threshold -0.232`, weights appearance 1,
lower_body 1, pose 0.5, motion 0 (+ `require_appearance_channel: true`), `unverifiable:
uncertain`; temporal: `identity_switch_confirmation_frames 15`, `identity_recovery_window
10 s`, `ambiguity_margin 0.30`, `minimum_confirmation_frames 15`; purity: kinematic split at
0.9 box heights / 2 frames; gallery: drift refuse, trusted >= 0.70, contamination 0.02;
candidate: 0.5 s / 10 obs, confirm 2.0 s / 45 obs.

## 4. Exact failure mechanisms (measured)

**F1 - every crossing is a split.** Encounter groups on the V3 runs: 42 (original clip), 78
(final test), 4 (Tokyo, 300 frames). Each one cuts both tracks regardless of what the
evidence later says; a CONTINUE verdict re-joins the pieces, everything else does not.

**F2 - pieces too short to found an identity (Tokyo, IDF1 0.995 -> 0.214).** Line-judge
crossings at f55-61, f148-158, f209-216 cut the two players' tracks into 7-147-frame pieces
while the court was still invalid (`UNCERTAIN_NO_COURT_EVIDENCE` class). Classification is per
piece, so no piece could found an identity until f229; the encounter groups before that had no
identity on either side (`NO_PRIOR_IDENTITY` x3) and so had nothing to continue. v1 kept the
two tracks whole and confirmed both players.

**F3 - "cannot measure" treated as "must not link" (final test, 0.810 -> 0.264).** 32 of 78
groups UNRESOLVED, almost all `NO_MEASURABLE_EVIDENCE`: when two players stay close before
and after a crossing there is no crop with <= 0.25 occlusion in the 1.5 s windows. Where
evidence was measurable, every near-pair verdict was a correct CONTINUE. The policy was
justified on dev by 3 swaps among 11 labelled unmeasurable crossings - the opposite base rate
from the test clip.

**F4 - an unresolved crossing poisons the rest of the scene.** `_unsafe` founds PROVISIONAL
identities; later scene tracks that resemble them become RESEMBLES_PROVISIONAL_IDENTITY ->
provisional (dev clip: 14 UNRESOLVED -> 151 uncertain pieces of 287).

**F5 - re-anchoring adds splits.** `_reanchor` on the final test re-named one chain and created
the only false split (F 0.264 vs E 0.272).

## 5. State transitions (V3)

Tracklet: TRACK_CANDIDATE / PLAYER_CANDIDATE / CONFIRMED_PLAYER / OFF_COURT_PERSON / UNCERTAIN
(class, per piece) x association state CONFIRMED / CANDIDATE / IDENTITY_UNCERTAIN /
IDENTITY_CONFLICT / IDENTITY_REVIEW_REQUIRED / NEW_TRACK_CANDIDATE / OFF_COURT. Encounter
pieces: before -> during (always IDENTITY_UNCERTAIN, unassigned unless CONTINUE) -> after
(CONTINUE: CONFIRMED in the before-identity; SWAP: crosswise; UNRESOLVED: IDENTITY_UNCERTAIN in
a new PROVISIONAL identity).

## 6. Lifecycles

Tracklet: raw track -> cut at every cut / dissolve / teleport / kinematic jump / encounter ->
appearance change points -> occluded edges trimmed -> classified alone -> associated alone (or
decided by its encounter group). Identity: founded (ANCHOR) or provisional -> gains pieces by
stitching / encounter joins -> may be re-anchored -> participant iff ANCHOR with >= 45 obs, 2 s
and one CONFIRMED_PLAYER piece.

## 7. Downstream effects

A provisional identity has a null public id: its frames are excluded from per-player analytics,
stroke ownership (`owner_key` -> NOT_A_CONFIRMED_PARTICIPANT), rally participation and the AI
Coach. V3's coverage collapse is therefore also a collapse of attributed strokes and movement.
The kinematic validity layer (analytics) is independent of the identity mode and stays.

## 8. What V4 must change (derived from F1-F5)

1. A crossing triggers hypothesis evaluation, not a split; the track stays whole unless the
   tracker hypothesis is strongly contradicted (F1).
2. Absence of evidence preserves the tracker hypothesis (lower confidence,
   IDENTITY_UNCERTAIN), never `_unsafe` (F3, F4).
3. Classification and participation are judged on the tracker-consistent chain, so a piece
   never has to qualify alone (F2).
4. No re-anchoring (F5).
5. Legacy (v1) and V3 behaviour stay reproducible and unchanged.
