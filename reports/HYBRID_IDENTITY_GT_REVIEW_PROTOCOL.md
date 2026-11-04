# Player identity ground truth: review protocol and adjudication workflow

**For:** the two annotators, the adjudicator and the GT admin who will label the trial clips.

**Status:** ready to use. Nobody is registered yet. Labelling starts only after the project owner:

- registers the four of you;
- confirms that this footage may be shown to you (`HYBRID_IDENTITY_OWNER_ACTION_CHECKLIST.md`, items O2 and O3).

## 1. Who does what: four different people

| role | registry scope | does | never |
|---|---|---|---|
| Annotator A | `player_identity_annotation` | labels every segment of an assigned video, then locks the review | sees B's labels, model output, the trial answers; holds another role in the same session |
| Annotator B | `player_identity_annotation` | the same, independently | the same |
| Adjudicator | `player_identity_adjudication` | after both reviews lock, decides each disagreement with a written reason | labels as A or B in the same session; uses a model label as a decision |
| GT admin | `player_identity_gt_admin` | freezes the queue, opens sessions, assigns roles, issues tokens, freezes and exports the result | annotates or adjudicates anything |

**The system enforces this:**

- one person cannot hold two of A, B and adjudicator in a session;
- nobody with the admin scope can be assigned a reviewer role;
- nobody reviewing an unfinished session can get an admin token.

This was rehearsed end to end with test principals: 28 of 28 checks passed (`outputs/hybrid_identity_trial/gt_workflow_rehearsal.json`).

Nobody on the team may take part in the real-user trial for the same clips.

## 2. The queue

**What it is.** Benchmark version `identity-gt-trial-1`:

- **pinned file:** `outputs/hybrid_identity_trial/gt_queue/identity-gt-trial-1.manifest.json`, sha256 `f2f71821e4060709e4d2039b12335b10fd47a873db6c30bc7dec0e4d2a1e2bd9`;
- **one row per segment:** `queue.csv`.

It was built from tracker output only: no identity, model or trial field (the manifest is checked for that). It was validated in a sandbox (`gt_queue/validation.json`): every segment is listed, every video opens with a matching hash, and every segment's first frame decodes.

| video | segments to label | player labels offered |
|---|---|---|
| heldout_compilation_560 | 85 | 8 (highlights: several matches) |
| heldout_ashith_1000 | 29 | 4 (one doubles match) |
| upload_85833c4c32 | 26 | 8 (highlights) |
| upload_0e46ae10d1 | 10 | 2 (singles) |
| upload_acde4ff912 | 4 | 4 (doubles) |
| **total** | **154** | |

**Coverage of the trial items.** These segments cover every picture of 18 of the 19 trial items. Item i18 (clip `video5_s0`) has no frame records in this format and stays without truth.

**Effort** has not been measured. A timed run on the 10-segment pilot (`identity-gt-pilot-2`) before the real queue is recommended.

## 3. How to label (annotators)

1. **Sign in** to the identity GT app (`python scripts/run_identity_gt_app.py`, port 8534) with the token the admin gave you. The token works only for your assignment.
2. **For each segment**, watch its frames and partition its whole frame range into one or more identity segments. Each identity segment carries:
   - a label:
     - `PLAYER_1` … `PLAYER_n`: your own name for a person, kept consistent for the whole video. Your PLAYER_1 need not be the other annotator's PLAYER_1; the names are matched later and never silently;
     - `UNKNOWN`: a person you cannot identify. Use it whenever you are not sure who it is;
     - `OFF_COURT`: not a player, for example an umpire, a spectator or a line judge;
     - `TRANSITION`: the few frames where the box moves from one person to another;
   - an uncertainty: `CONFIDENT` or `UNSURE`.
3. **If the box changes person** inside a segment, split the segment at that frame. The tracker is never "corrected"; you only describe who is in the box.
4. **Work only from the pictures.** Do not look up player names, the hybrid dashboard, the trial, reports or any model output for these clips. Do not discuss your labels with the other annotator.
5. **When every segment is answered**, lock your review. A locked review cannot be changed.

## 4. Adjudication (adjudicator)

Disagreements open only after both reviews are locked. The system lists every disagreement, with both labels and the frames:

| type | meaning | typical decision |
|---|---|---|
| SAME_PERSON_DIFFERENT_LABEL | same person, different names | confirm the person |
| DIFFERENT_PERSON | they named different people | decide who it is, from the frames |
| UNKNOWN_VS_PLAYER / OFF_COURT_VS_PLAYER | one identified, one did not | identify only if the frames show it; otherwise UNKNOWN / OFF_COURT |
| TRANSITION_BOUNDARY / TEMPORAL_BOUNDARY | the switch frame differs (more than 0.5 s apart) | choose the frame |
| INSUFFICIENT_EVIDENCE / OTHER | — | decide or leave UNKNOWN |

**Rules:**

- Every decision has a written reason.
- **A disagreement is never settled by a model label, a trial answer or a majority of guesses.** What the frames cannot settle stays UNKNOWN.

## 5. Admin sequence

```
python scripts/hybrid_gt_team.py check                      # four different people registered?
python scripts/identity_gt.py issue-admin-token --reviewer-id <admin> --operator <name>
python scripts/hybrid_trial_gt_manifest.py freeze           # the pinned queue -> GT store (sha verified)
python scripts/identity_gt.py init-session --benchmark-version identity-gt-trial-1 --video-id <clip>
python scripts/identity_gt.py assign --session <id> --role PRIMARY_A   --reviewer-id <A>
python scripts/identity_gt.py assign --session <id> --role PRIMARY_B   --reviewer-id <B>
python scripts/identity_gt.py assign --session <id> --role ADJUDICATOR --reviewer-id <adjudicator>
#   (tokens are printed once; hand each to its person privately)
python scripts/identity_gt.py agreement --session <id>          # after both locks
python scripts/identity_gt.py start-adjudication --session <id>
python scripts/identity_gt.py freeze --session <id> --gt-version <v>   # after every decision
python scripts/identity_gt.py verify --session <id>
python scripts/hybrid_trial_item_truth.py --gt <frozen dir> --hash <hash> [...]   # trial-item truth
```

Admin tokens are read from `IDENTITY_GT_TOKEN` or `--token-file`, never from the command line.

## 6. Quality checks before anything is used

- Both reviews locked, and agreement reported per session.
- Every disagreement decided.
- The freeze reproduces its hash.
- Trial-item truth derived only from frozen sessions. Undetermined items are excluded from accuracy, not guessed.

Gates R11 and R12 read the GT system's own readiness, which needs exactly this.
