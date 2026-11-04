# Hybrid persistent player identity: user confirmation

> "I'm not confident enough. I'll ask you once."

## Status: no real user has answered anything

**Every number below comes from a SIMULATED user** answering from model-made labels (arm E). It
shows what the mechanism asks and what each answer buys, never how real people answer. Arm F
(real users) is NOT MEASURED, and readiness gate R07 fails until a real-user trial is recorded
with a sign-off.

## 1. What the user sees

```
┌─────────────────────────────────────┐        ┌──────────────────────────────┐
│ Help us identify you                │        │ Help us identify you         │
│ Which player are you?               │        │ Is this you?                 │
│  Player A  [pictures]  [Player A]   │        │   [4 pictures of one person] │
│  Player B  [pictures]  [Player B]   │        │ [Yes, this is me] [Not me]   │
│  ...                                │        │ [I'm not sure]               │
│ [None of these is me] [I'm not sure]│        └──────────────────────────────┘
└─────────────────────────────────────┘
```

- **"Are these all you?"** shows pictures from each segment, with the buttons "Yes, these are
  all me" / "None of them is me" / "I'm not sure".
- **Afterwards:** "Thanks - we know which player you are in this video", each of their moments
  with a plain label, and a "This isn't me" button.
- **Never shown:** a score, a candidate, ReID, purity, IDF1, an embedding, a tracker id or a
  player id. Test 28 scans every user-facing payload for them.

## 2. When a question is asked

- **Only when the user's identity in this video is not settled, and only about them.** The user
  is never asked to label other players.
- **Order:**
  1. "Which player are you?" (first appearances). After "not sure", ask once more with each
     player's longest verified-pure segment.
  2. After "none of these" (or both attempts not sure): "Is this you?" about the uncertain
     segment that settles the most unresolved observations, skipping players the user ruled
     out.
  3. Once the user is known: "Is this you?" about uncertain segments that could be them. Their
     player must be among the segment's scored candidates, and the segment must not overlap
     the user's own segments in time.
  4. Several such segments of one within-shot chain, with no overlap: "Are these all you?",
     asked once.
  5. A profile from earlier videos that resembles a player here: "Is this you?" about that
     player (never a silent link on colour).
- **Never asked again:** an answered segment; a skipped one unless its evidence changed; a
  which-player attempt whose options were all answered; anything beyond 3 questions per video.
  A correction opens a new round.

## 3. Confirmation budget (brief section 19): simulated, shipped budget of 3

Over 6 labelled clips (8.75 minutes):

| metric | value |
|---|---|
| confirmations requested | 11 (1.83 per video; 1.26 per minute) |
| answered with an identity (yes / a player chosen) | 8 (73 %) |
| rejected (not me / none of these) | 2 |
| skipped (not sure) | 1 |
| questions before the user's identity was stable | **1** on the 5 clips where the user was found |
| user not found within budget | 1 clip (`upload_85833c4c32`: found at question 5 when unbounded) |
| unresolved identity share after answers (all players, labelled observations) | 0.00-0.19 on the clean clips; 0.78 and 0.90 on the two hard compilations |
| corrections | 1, in the correction experiment (a deliberately wrong first answer) |

Per clip: 1 question on each regression clip, 2 on the validation match, 3 on each development
compilation.

## 4. What an answer becomes

| answer | stored | effect |
|---|---|---|
| a player in "Which player are you?" | statement "me" on that player's segment, plus a HIGH-trust anchor and gallery entry | the user's REFERENCE; that player's confident segments become the user's |
| Yes (Is this you?) | statement "me", plus an anchor | a whole segment becomes a persistent anchor against the reference and propagates through the existing within-shot and same-kit-exclusion paths. A part of a tracker segment stays local |
| Not me | statement "not me" | a REJECT against the reference (when one exists); never USER_CONFIRMED |
| None of these is me | "not me" on every option shown | those players are no longer asked about |
| Not sure | a skip with the evidence it was asked on | not asked again unless that evidence changes |
| This isn't me (correction) | a CORRECTION statement naming the old identity, the corrected identity, the reason, the segment, the user and the version | invalidates the contradicted anchor and the gallery entries made from it; re-resolves; reports what changed |

Every statement is append-only, hash-chained per user, and never overwritten.

## 5. What the simulated answers bought, and what they cost

- **Gains:**
  - compilation 0.03 → 0.10 coverage with 3 answers, and 0.26 with 20, at precision 1.00;
  - validation 0.91 → 0.96;
  - the user's own coverage 0.99-1.00 on four of six clips after 1-2 answers.
- **Costs:** 0 observations made wrong by an answer and 0 wrong identities after confirmation,
  on every clip and both budgets.
- **Limits:**
  - when the user has no confident automatic segment, 3 questions were not enough (development
    clip: the user was found at question 5);
  - the one colour-based cross-video proposal was the wrong person and spent a question.

## 6. What a real-user trial needs (gate R07)

1. Set `enabled: true`, `rollout: hybrid` on a non-production instance, and issue sign-in codes
   (`scripts/hybrid_identity.py issue-user-token`).
2. Real players identify themselves in their own videos on `?section=whoami`.
3. Record the trial in `outputs/hybrid_identity/real_user_trials.json`: the users, the videos,
   the answers' statement ids, and who signed it off.
4. Score it against frozen human ground truth (`IDENTITY_GT_*`), which does not exist yet.
