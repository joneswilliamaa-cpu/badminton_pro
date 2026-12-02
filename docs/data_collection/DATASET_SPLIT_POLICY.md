# Dataset split policy

For anyone who builds a training, validation or test set from first-party footage. It says how
to split so that a test result means something, and what counts as leakage.

**Status:** a policy, with the split and leakage code and tests in place
(`evaluation/data_readiness/readiness_gates.py`: `split`, `leakage`). No first-party dataset
exists yet to apply it to.

## 1. The unit is the session

A **session** is one continuous recording occasion: one venue, one day, one camera set-up, one
group of players. Whole sessions go into one partition. Never split by frame, by clip, by
rally or by match within a session.

Why: frames from one session share the court, the lighting, the camera angle, the players and
their kit. A model that has seen the session in training recognises all of that in the test
frames. Earlier audits in this project found exactly this: a public set whose test split
shared 92% of its source videos with training, and a readiness check that separated two data
sources at AUC about 1.0 on venue alone.

## 2. Rules

| Rule | Meaning |
| --- | --- |
| Session-level split | every video of a session is in the same partition |
| Participant-level tie | two sessions that share a player go in the same partition, so no person is on both sides |
| No near-duplicates across partitions | two recordings of the same match from different cameras, or a re-encode, count as the same session |
| Augmented copies stay with their source | a crop, flip, speed change or re-encode of a training video is training data, whatever it is called |
| The test set is never used for tuning | no threshold, hyper-parameter, model choice or early-stopping decision may look at test results. Use the validation partition |
| Evaluation data is never training data | a video in validation or test must never be used to fit weights, even if its consent would allow training |
| One read of the test set per claim | a reported result is the first evaluation of that model on that test version. Re-running after changes is a new claim and is recorded as such |
| Splits are deterministic and recorded | the same sessions and seed always give the same split; the split file is versioned with the dataset |

`readiness_gates.split` implements the first two and the last. `readiness_gates.leakage`
checks all of them and names each violation; a split with any violation fails the readiness
gate.

## 3. How many independent sessions

A result measured on a handful of sessions says how the model does on those sessions. To
claim it generalises, the test partition needs enough **independent** sessions (different
days, venues, players).

| Independent sessions in the dataset | Benchmark scope |
| --- | --- |
| fewer than 5 | **LIMITED**. Report the result with that word, name the sessions' count, and make no generalisation claim |
| 5 or more | ADEQUATE for a first result; still state the count |

Five is a declared floor for the label, not a statistical guarantee. Whether a specific claim
has enough sessions depends on how variable the sessions are, and should be judged from the
spread of per-session results once they exist. Report per-session results, not only the mean.

The per-task sizes (rallies, shuttle frames, contacts, strokes per class) are in
`evaluation/config/acceptance_thresholds.yaml`. They are counts within the test partition and
are in addition to the session count.

## 4. Proportions

Default: 60% of session groups for training, 20% validation, 20% test, assigned by a hash of
the group and a seed, so nobody chooses which session is "the test one". With few sessions,
prefer filling the test partition first: a small trustworthy test set is worth more than a
large training set evaluated on nothing.

Do not move a session between partitions after any result has been seen. If the split must
change (a withdrawal, a newly found shared player), make a new split version and re-run
everything on it.

## 5. What counts as leakage

| Kind | Example | Check |
| --- | --- | --- |
| Same video in two partitions | the file is listed twice under two names | `SAME_VIDEO_IN_TWO_PARTITIONS` (by SHA-256) |
| Same session split | frames 0 to 9,000 train, the rest test | prevented by session-level assignment |
| Same participant on both sides | a player appears in a training session and a test session | `SAME_PARTICIPANT_IN_TWO_PARTITIONS` |
| Near-duplicate | a second camera's view of a test match is in training | `NEAR_DUPLICATE_CROSSES_PARTITIONS` (the groups are recorded per video) |
| Augmented copy | a flipped copy of a training video is in test | `AUGMENTED_COPY_CROSSES_PARTITIONS` (by `derived_from`) |
| Test-set tuning | the decision threshold was chosen on the test partition | `TEST_SET_USED_FOR_TUNING` |
| Evaluation data in training | a validation video was added to a training run | `EVALUATION_VIDEO_USED_FOR_TRAINING` |
| Unassigned session | a session with no partition, used ad hoc | `SESSION_UNASSIGNED` |
| Pixel overlap between datasets | a public dataset contains frames of your footage | outside the code: check sources by hash before combining datasets |

The participant rule can be relaxed only by a recorded owner decision, for a stated purpose
(for example, a deliberate "same players, new day" test). The result must then say so.

## 6. Permissions still apply

The split does not grant a use. A session in the training partition needs
`TRAINING_AUTHORIZED`; one in validation or test needs `EVALUATION_AUTHORIZED`
(`CONSENT_AND_RIGHTS_WORKFLOW.md`). `readiness_gates.evaluate` checks both the permission and
the split, and fails if either is missing.

## 7. What to record with every dataset version

- the dataset version and the split version;
- the seed and the proportions;
- for each session: its partition, its video hashes, its participant ids;
- the leakage report (it must be clean);
- the number of independent sessions and the resulting scope (LIMITED or ADEQUATE);
- the ground-truth version (`ANNOTATION_ADJUDICATION_WORKFLOW.md`).

## 8. Checks added on 2026-11-15

`readiness_gates.leakage` now also reports:

| Problem | Meaning | Field it reads |
| --- | --- | --- |
| `SAME_MATCH_IN_TWO_PARTITIONS` | one real match, recorded as two sessions or two files, is on both sides | `match_uid`: an id for the real match that is the same in every file of it. (`match_id` is only the match's number inside its session.) |
| `EVALUATION_LABELS_REUSED_IN_TRAINING` | one set of labels is in the training partition and in another | `label_set_id` |

`readiness_gates.split` keeps sessions that share a `match_uid` together, as it already does
for sessions that share a participant. Both fields are optional; a manifest that leaves them
out is not checked for these two problems, so fill them in.
