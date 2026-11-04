# Hybrid identity resolution: crossing events and identity resolution (policy v4)

Root cause and evidence audit: `HYBRID_RESOLUTION_AUDIT.md`. Code:

- `src/identity/hybrid/crossings.py` and `crossing_evidence.py`;
- the resolver, questions and service changes listed in `HYBRID_RESOLUTION_IMPLEMENTATION_PLAN.md`.

The identity contract is unchanged:
`track_id → track_segment_id → identity_segment_id → player_id`.

## 1. A crossing is a first-class event

Every crossing V4 kept **without verification** becomes one event record in
`hybrid.crossing_events`. Unverified here means an IDENTITY_UNCERTAIN interval whose own pair
verdict is NO_MEASURABLE_EVIDENCE or CONTRADICTION_NOT_STRONG. Clusters of V4 groups of the
same pair whose frames overlap are merged into one event.

| field | content |
|---|---|
| `event_id` | `X<a>-<b>@<f0>-<f1>`: a pure function of the pair and the clustered crossing frames |
| `video_id`, `frames`, `time_s`, `groups` | where it is; the V4 groups it merges |
| `tracks`, `track_segments` | the two tracks, and the tracker segment of each before and after |
| `windows` | the evidence windows (frame ranges) before and after on each track. Each is bounded by neighbouring crossings, jumps, cuts and segment edges, and skips 6 frames next to the crossing |
| `sides`, `same_half`, `both_continue` | court sides; whether a swap is physically possible; whether both tracks go on |
| `hypotheses` | CONTINUE (each track kept its person) and SWAP (the two exchanged) |
| `evidence`, `statistic`, `samples` | per channel: MEASURED or MISSING, the crossing statistic, and the sample counts behind it |
| `v4` | V4's own per-pair verdict, reason, delta and channels for each merged group |
| `model_decision` | outcome, z, threshold, per-channel contributions and reason (`NO_CALIBRATED_MODEL`, `NOT_EVALUABLE`, `EVIDENCE_NOT_DECISIVE`, `EVIDENCE_DECISIVE`, `A_TRACK_DOES_NOT_CONTINUE`), plus `askable` |
| `outcome`, `outcome_source`, `statement_id` | the effective resolution and who made it (`EVIDENCE`, `USER_CROSSING`, `USER_CONTINUITY`, `NONE`) |
| `needs_user_confirmation`, `value` | whether a person can resolve it; the observations a "same players" answer would make identified again |
| `ref_digest` | the digest of exactly what a person is shown (pair, frames, windows); a verdict binds to it |

**Outcomes:**

| outcome | when | effect on identity segments |
|---|---|---|
| `SAME_IDENTITY` | calibrated evidence z ≥ t\*, or a person: "same players" / "same player throughout" | **no boundary**: the tracker segment can be whole and automatic again |
| `DIFFERENT_IDENTITIES` | calibrated evidence z ≤ −t\*, or a person: "they swapped" | boundary kept. The piece after it is NEEDS_CONFIRMATION with the **partner's earlier player as candidate**, never an identity |
| `UNRESOLVED` | not evaluable, not decisive, or a track does not continue | boundary (policy v3 behaviour) |
| `NEEDS_USER_CONFIRMATION` | UNRESOLVED, and every window has frames a person can look at | boundary, and the event can be asked about |

Nothing infers a swap from a crossing or from a track change alone.

## 2. Evidence on both sides of a crossing

For a pair similarity s_c per channel (higher = more alike), the crossing statistic is

    S_c = s_c(A_before, A_after) + s_c(B_before, B_after) − s_c(A_before, B_after) − s_c(B_before, A_after)

- **S_c > 0 favours CONTINUE**, S_c < 0 favours SWAP.
- **The statistic is antisymmetric:** exchanging the after-windows (the other hypothesis)
  negates it.
- **The channels:**
  - appearance (shirt);
  - shorts, shins and shoes (cosine of the window means);
  - limb proportions (−mean |Δ|);
  - **size** and **torso**: box or torso height over the shot's perspective-expected height at
    that foot row, fitted per shot from every player box (label-free); −|log ratio|;
  - **motion**: constant-velocity extrapolation across the crossing; −error in metres.
- **The benchmark-only DINOv2 embedding** is a channel only in benchmark runs. A configuration
  can never select it.
- **A channel with too few samples is MISSING** and contributes nothing. Missing evidence is not
  negative evidence.

The decision value is z = Σ w_c S_c / scale_c, with outcomes SAME at z ≥ t\* and DIFFERENT at
z ≤ −t\*.

## 3. Calibration (pre-registered; currently infeasible)

- **Label-free truth.** Anchors are moments when two teammates are visible together on the same
  half, each inside one tracker segment, with no encounter, jump, cut or segment edge near the
  windows. There each track's continuity is the truth, and the mirror is a guaranteed swap.
- **Fit.** An antisymmetric logistic model (no intercept, L2 = 1) on anchors and their mirrors.
- **Threshold.** The smallest t with mirrored false-SAME ≤ 0.5 % and its one-sided 95 %
  Clopper-Pearson bound ≤ 2 %.
- **Held-out.** Folds by source video (COMP vs ASHITH + ACDE). Every clip is resolved with the
  model fitted without its own group.
- **Enable only if every held-out fold has:**
  - false SAME ≤ 1 % (bound ≤ 3 %);
  - zero model-labelled swaps resolved SAME;
  - a passing anchor-truth check.
- **A production model must be a pinned artifact.** `config.validate` refuses anything else:
  - the file exists and its sha256 matches;
  - production channels only;
  - `meta.release_eligible: true` from passing those conditions.
- **Today:** 13 anchors in all footage, so no fold has a threshold and
  `crossing_resolution.enabled: false` (`HYBRID_RESOLUTION_AUDIT.md` §4).

## 4. Verdicts: a person's answer about the identity's structure

Verdicts are statements stored in the same append-only, hash-chained statements table, with a
target instead of an identity segment:

| target | answer | effect |
|---|---|---|
| `C:<track segment>`: "Is this the same player in all of these pictures?" | yes → every crossing of that track is SAME (for both tracks of each crossing); no → nothing is joined, and crossing questions on that track become available | resolves crossings; never names anyone |
| `X<a>-<b>@<f0>-<f1>`: "Did these two players swap places here?" | no swap → SAME; swapped → DIFFERENT (partner's identity becomes the candidate after it) | one crossing |
| `J:<track segment>`: the jump-carry unit (a segment with the one its player was carried from) | yes → the carry is accepted; no → the carry is rejected and the candidate cleared | one jump |

- **Bound to what was shown.** Each verdict carries the `ref_digest` of exactly what was shown,
  in its hashed snapshot. A verdict whose event or pieces have changed since is **never
  re-targeted**: `hybrid.verdicts.not_applied` lists it, with `EVENT_CHANGED`, `UNIT_CHANGED` or
  `..._NOT_IN_THIS_RESOLUTION`.
- **Two-pass resolution.** Continuity units are defined on the pieces of the first pass (what
  was shown). Continuity and jump verdicts then apply in a second pass, so an answer stays bound
  to its pieces.
- **Precedence:** a crossing verdict beats a continuity verdict, and a continuity verdict beats
  the evidence model.
- **No anchors or gallery entries.** A verdict never creates an anchor or a gallery entry. It
  changes which segments are whole; admission then follows the unchanged gallery policy (§7).
- **Corrections** (`correct_verdict`) append a CORRECTION bound to the current reference. The
  original answer stays on record. A repeat of the answer on record is a Conflict; a following
  answer works normally.

## 5. The confirmation workflow

**Order of questions:**

1. Who the user is first: "Which player are you?", or a cross-video proposal.
2. Then the user's own uncertain segments ("Is this you?" / "Are these all you?") and the v4
   structure questions about anyone ("Is this the same player in all of these pictures?",
   "Did these two players swap places here?"), competing on **value**: the observations an
   answer can make identified again.

**How each question's value is computed:**

| question | value |
|---|---|
| continuity | the tracker segment's observations when its whole segment would be automatic |
| crossing (after a "not the same player" answer) | the track's value shared over its open crossings |
| crossing (where no continuity question can cover it, e.g. at the end of the video) | the event's own value |
| any question | must reach `min_verdict_value_observations` (30) |

**When a question is not offered:**

- the same question again, unless a correction opened a new round;
- a skipped question, until what it showed changes;
- a continuity question on a track whose crossings are all settled;
- anything once `max_per_video` is reached. The system then stops offering, but a person who
  asks for more ("Keep helping") gets the next most useful question
  (`questions.continue_after_budget`). There is no hard cap that would prevent resolution.

**The review card** (`service.review_card`) contains only frame numbers, boxes, times and court
positions:

- **continuity:** 3 pictures per moment;
- **crossing:** both players before and after, a synchronized sequence of up to 10 frames across
  the crossing with Player 1 / Player 2 boxes drawn, and the meaning of each answer in plain
  words;
- **never:** a tracker id, a player id, a score or a model name;
- **"I can't tell"** is always a choice, and nothing is guessed from it.

**Answers:**

| question | answers |
|---|---|
| continuity | same player throughout / not always the same player / can't tell |
| crossing | no swap / swapped / can't tell |
| which player | a player / none of these is me / not sure |
| is this you | yes / not me / not sure |

Any of them can be changed later ("Change my answer").

## 6. Trust policy

| source | can name a player | can join pieces | enters a gallery |
|---|---|---|---|
| automatic, strong evidence (R5) | yes (AUTO, WHOLE segments only) | — | LOW trust, only for the user's player, only WHOLE + pure + measured + 2 s |
| calibrated crossing evidence (SAME) | no (it only removes a boundary; the segment is then judged by R5) | yes | through R5 only |
| a person's verdict | no | yes | no |
| a person's "this is me" | the user (USER_CONFIRMED) | partial answers stay local | HIGH trust, that segment's frames only |
| unresolved / NEEDS / transition | no | no | never |

**What is never promoted:**

- **A model's agreement with itself.** Gallery admission requires the user's player, which is
  established only by a person's statement, so a model-only prediction is never promoted because
  it agrees with an earlier model prediction.
- **Low-trust evidence across videos.** Cross-video features use HIGH-trust entries only. A link
  between videos needs two independent evidence kinds; colour alone only proposes.

## 7. Telemetry

`src/identity/hybrid/telemetry.py` writes one JSON line per event on the `identity.hybrid`
logger and keeps process counters.

- **What is logged:** resolutions (state counts, crossing outcomes and sources, verdicts
  applied or not applied, model status), questions, answers (given / not sure / none of these),
  corrections, an invalid crossing model, and a failed shadow run.
- **What is never logged:** user ids (an 8-hex hash instead), tokens, frames, crops or
  embeddings.

## 8. What v4 does not do

- **No automatic SAME or DIFFERENT decision** until a calibrated, release-eligible model exists.
- **No silent reassignment** of a swapped piece to the partner's identity.
- **No change to the tracker or to the base stack:** ByteTrack, the Kalman recovery, the
  detector, V4, V5, V5.1, V6 and V6-P are untouched.
- **No change to legacy output or production mode.**
