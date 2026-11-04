# Hybrid persistent player identity: architecture

> Automatic whenever evidence is strong. One minimal question when it is not. Never "I don't
> know, but I'll guess."

The hybrid layer wraps the existing identity pipeline; it does not replace any of it. It is
**off** by default (`config/hybrid_identity.yaml`, `enabled: false`), and production identity
stays `player_identity.mode: legacy`.

## 1. Where it sits

```
video -> detector -> ByteTrack (+ Kalman recovery) -> frame records          (unchanged)
      -> production identity post-pass (legacy)  -> analytics, AI Coach      (unchanged)
      -> HYBRID LAYER (only if enabled):
           base identity    the existing persistent stack in mode `persistent`:
                            V4 within-shot stitching, V5 cross-cut assignment,
                            V5.1 same-kit protection, V6-P track purity, user anchors
           identity segments  track segment -> identity segment(s)
           evidence vector  ten components, each MEASURED / MISSING / UNAVAILABLE /
                            AMBIGUOUS / NOT_VALIDATED
           policy           AUTO_CONFIRMED | NEEDS_CONFIRMATION | UNKNOWN | USER_CONFIRMED |
                            IDENTITY_CONFLICT | OFF_COURT | NEW_TRACK_CANDIDATE
           questions        "Which player are you?" / "Is this you?" / "Are these all you?"
           anchors, gallery, profile   per user, append-only
```

`scripts/analyse_video.py` calls `src/identity/hybrid/shadow.after_identity(result)` after the
production post-pass. It returns at once when the layer is off. It never modifies `result`, and
a failure never fails the analysis.

## 2. The identity hierarchy (brief section 3)

```
detection -> track_id (ByteTrack) -> track_segment_id (V4: "T33.1") ->
identity_segment_id ("T33.1/I0" ...) -> player_id
```

- A track segment holds ONE identity segment (`/I0`, part WHOLE), unless its own V6-P purity
  verdict is SUSPECT or IMPURE.
- In that case the identity layer, never the tracker, splits it at the strongest persistent
  change run of V6-P's own analyzer:
  - `/I0` BEFORE;
  - `/I1` TRANSITION (the change run ± `transition_half_window_frames`);
  - `/I2` AFTER.
- The parts partition the track segment exactly. Neither part is automatic; TRANSITION is
  UNKNOWN.
- Raw `track_id` and `track_segment_id` stay on every row.

## 3. The decision policy (brief sections 5, 7, 16)

`src/identity/hybrid/policy.py`, rules in order. Every decision names the rule that made it.

| rule | condition | state |
|---|---|---|
| U1 | the user said "this is me" about this identity segment | USER_CONFIRMED |
| U1 | the user said "not me", and the base says the user's player | UNKNOWN |
| R1 | a TRANSITION part | UNKNOWN |
| R2 | off-court person | OFF_COURT |
| R3 | base IDENTITY_CONFLICT, a rejected identity switch, contradictory answers | IDENTITY_CONFLICT |
| R4 | a BEFORE / AFTER part of a suspected person change | NEEDS_CONFIRMATION |
| R5 | confirmed base assignment with adverse purity of the segment or its chain | NEEDS_CONFIRMATION (v2: unless SUSPECT, never IMPURE, and the segment's cross-cut match is decisive) |
| R5 | propagated from a user anchor by within-shot continuity | AUTO_CONFIRMED (anchored) |
| R5 | category below `auto_min_category` (HIGH) | NEEDS_CONFIRMATION |
| R5 | margin to the next candidate below the EXISTING `v5.recovery.ambiguity_margin` | NEEDS_CONFIRMATION |
| R5 | fewer than `min_measured_evidence` (2) valid components, unless the assignment founded or newly created the player | NEEDS_CONFIRMATION |
| R5 | otherwise | AUTO_CONFIRMED |
| R6 | a new track matching no player | NEW_TRACK_CANDIDATE |
| R7 | a scored candidate and at least one valid component / nothing usable | NEEDS_CONFIRMATION / UNKNOWN |

- **A player_id is emitted only for AUTO_CONFIRMED and USER_CONFIRMED.** A candidate is never an
  identity, so nothing downstream can mistake one for an answer.
- No existing identity threshold is changed or copied. The ambiguity margin is read from the
  existing V5 configuration, and the confidence categories are the persistent manager's own.
- identity_score is never presented as a probability.

## 4. Questions (brief sections 10, 11, 19-21, 28, 30)

`src/identity/hybrid/questions.py`. The user is asked about themselves only.

- **Which player are you?**
  - Asked when the user's player in this video is unknown.
  - The options are the automatically identified players, each shown by frames of its first
    confident appearance.
  - After "Not sure", one second attempt uses each player's longest verified-pure segment.
- **Is this you?** One uncertain segment that could be the user. It is offered only if the
  user's player is among its scored candidates, and only if it does not overlap the user's own
  segments in time (one person cannot be two boxes).
- **Are these all you?** Several uncertain whole segments of ONE within-shot chain with the same
  candidate and no time overlap, asked once.
- **Is this you? (proposal)** The player a profile from earlier videos resembles, when the
  evidence is not strong enough to link silently.

**Priority.** Unresolved observations the answer can settle (the segment plus the later
undecided segments of its chain) × a camera-cut factor. The confidence gap breaks ties.

**Never asked:**
- a segment already answered;
- a skip whose evidence has not changed;
- a segment shorter than 15 real boxes;
- a transition;
- anything beyond `max_per_video` (3).

A correction starts a new round, so a question may be asked again after the user fixes an
earlier answer.

**What the user sees** (`user_facing`, `identity()`): the words, the choices, pictures, and the
labels High confidence / Confirmed by you / Needs your help / Unknown / Not a player. Never a
score, candidate, tracker id, model name or player id.

## 5. Statements, anchors, propagation (brief sections 9, 12, 17, 18)

- An answer is stored as a STATEMENT about an identity segment ("me" / "not me" / "not sure"),
  never as a player id.
- At resolve time:
  - the earliest whole-segment "me" is the user's REFERENCE;
  - every other whole "me" becomes a persistent PLAYER confirmation against it;
  - every whole "not me" becomes a REJECT.
- The existing persistent resolver propagates them through its own within-shot and
  same-kit-exclusion paths. There is no second propagation algorithm.
- A statement about a PART of a tracker segment stays local: it never labels the other part.
- An IdentityAnchor (USER_CONFIRMED, HIGH trust) is written for every "me". It holds the frames,
  appearance features, and court / pose / appearance / jersey context.

## 6. Gallery and profile (brief sections 13, 14, 26, 27)

- **PlayerProfile** (`PP_<hash>`) is derived from the user's append-only anchors and gallery
  entries. It is never stored as a mutable object.
- **HIGH** trust: the user's own anchors. They are the only entries used to link a new video.
- **LOW** trust: an AUTO_CONFIRMED segment of the user's player that passes all of these:
  - the segment and its chain are verified TRACK_PURE;
  - at least 2 valid components were measured;
  - at least 2 s long;
  - no conflict or uncertain segment involving the user's player within 2 s.
  
  LOW entries are recorded for later validation and never used to link videos.
- **Never admitted:** NEEDS_CONFIRMATION, UNKNOWN, IDENTITY_CONFLICT, NEW_TRACK_CANDIDATE, or a
  segment the user said is not them.
- A correction appends INVALIDATED events for the anchor it contradicts, the gallery entries
  made from it, and every LOW entry admitted while that segment was the user's reference.
- **Cross-video:** a new video is linked silently only with `min_independent_evidence` (2)
  INDEPENDENT kinds of evidence. Colour appearance is one kind; an approved ReID or jersey reader
  would be others. With colour alone, the best match is PROPOSED ("Is this you?"). "Same shirt" is
  never "same person". An automatic link would be LOW trust and never USER_CONFIRMED.

## 7. Storage and access (brief sections 22, 23, 40)

- **Store:** SQLite at `outputs/hybrid_identity/store/hybrid_identity.sqlite3`.
  - Triggers abort every UPDATE, DELETE and INSERT OR REPLACE on all 11 tables.
  - Each user's statements form a sha256 hash chain.
  - A segment already answered cannot be re-answered by a plain answer; only an explicit
    CORRECTION with a reason supersedes it. There is no last-write-wins.
- **Access:**
  - Identity comes only from a server-held user token (sha256 stored).
  - A request naming another user is refused.
  - Every query is keyed by the user, and the cache key starts with the user's scope.
  - One user's answers never change another user's view.

## 8. Rollout (brief sections 1, 33, 39)

| `enabled` / `rollout` | what runs | what users see |
|---|---|---|
| `false` (shipped) | nothing (the hook returns at once) | unchanged |
| `true` / `shadow` | hybrid after every analysis; `outputs/hybrid_identity/shadow/<video>.json` with the comparison to production | unchanged |
| `true` / `hybrid` | shadow + the hidden dashboard section `?section=whoami` | questions; analytics still read production identity |
| `true` / `production` | REFUSED unless `HYBRID_READINESS.json` says READY_FOR_PRODUCTION; runs as shadow and says why | unchanged |

**Rollback** is one line, `enabled: false`. Disabling never re-runs perception and deletes no
track data, anchors, answers, video or stroke data.

## 9. Determinism and audit (brief sections 31, 32)

Every resolution carries:

- the configuration digest;
- the base configuration digest;
- the code fingerprint (sha256 of the hybrid package's own sources);
- the resolver version;
- a `decisions_sha256` that excludes timestamps.

Identical tracker output, statements, configuration and code give identical decisions. Every
decision records:

- decision type and source (AUTOMATIC / USER_CONFIRMED / USER_CORRECTED / UNKNOWN);
- the rule and reason;
- the player id;
- the identity segment and frame range;
- the score (never a probability) and confidence category;
- the full evidence vector and its summary;
- the component scores;
- the anchor references (statement ids and persistent confirmation ids);
- the base decision and purity;
- the decision version.
