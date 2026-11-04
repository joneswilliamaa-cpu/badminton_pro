# Player Identity V6: failure analysis

V6 is NOT_READY_FOR_PRODUCTION. Every failure below is measured on model-made labels. Where my
own inspection of a crop disagrees with a label, that is stated as the assistant's inspection,
not a human verification. No label was changed.

## F-V6-1: an impure chain turns one correct jersey read into two wrong teammate links

The reason DG1 and DG3 fail for every jersey arm.

| | |
|---|---|
| clip | `heldout_compilation_560` (development), shot 15, frames 20590–20948 |
| what the labels say | track 33 = NAVEEN for frames 20373–20768, VISHWANATHAN for 20770–20945: a tracker ID swap inside one shot |
| what V4 did | kept track 33 as one identity within the shot, so chain C15.P63 contains both men; the chain-majority label is NAVEEN |
| what the jersey read | the best keyframes (BACK first) come from the VISHWANATHAN half, and the consensus is "YSWANATHAN" (support 2). The crop at frame 20858 visibly reads "VISWANATHAN": **the read is correct for the frames it read** |
| what V6 did | the chain's name matched P1's (VISWANATHAN) and mismatched the teammate's, so the whole chain was CONFIRMED to P1 (resolution JERSEY) |
| cascade | V5.1's exclusion rule then gave the batch's other same-kit chain, C15.P62 (track 23, labelled VISHWANATHAN), the remaining identity P2: `CROSS_CUT_CONFIRMED_BY_EXCLUSION` |
| result | 2 WRONG same-team links (founder judge), 1 same-team merge, 1 cut false merge |

**Cause.** The jersey turns a *chain-level* conclusion into identity, and a chain is only as
good as V4's within-shot tracking. Consensus guards against a bad *read*, not against a chain
that is two people. The exclusion rule assumes pure chains too.

**What would address it (not done; recorded for the next iteration):**

- Read a chain's keyframes **stratified over its time span** and require the name to hold in
  every part that has a reading. Here the NAVEEN half was front-facing (no reading), so this
  alone would not have caught it.
- **Do not let an exclusion follow a jersey-decided anchor** unless the anchor chain's jersey
  covers its whole span.
- Split chains at V4's own kinematic and appearance swap evidence before cross-cut assignment.
  This is V4's problem, made visible by V6.

None was implemented. After two development rounds on the same two clips, a third rule fitted
to this one incident would fit the gate, not the problem.

## F-V6-2: bootstrap deadlock (round 1; fixed by a development amendment)

- **Before the fix.** A player's printed name is learned only from trusted chains (founding,
  new player, own-evidence confirmation), so that a teammate's name cannot contaminate a
  player. With 4 reads, the compilation's founding chains gave AMBIGUOUS ("KAVEEN", "SILVA").
  No player had a name, so 23 chains with a MEASURED name had nothing to compare against.
  236 OCR reads changed nothing: 0 of 68 re-identified, identical to V5.1.
- **Fix.** `founding_max_reads: 12`. The founding chain's name anchors every later decision,
  so it reads up to 3× the ordinary budget (test v25; the test fails with a budget of 4).
- **Effect.** NAVEEN's founding chain reaches MEASURED. VISHWANATHAN's stays AMBIGUOUS even at
  16 reads: the direct-mode VLM invents names on those crops (SILVA, SUNIL, SINGH,
  LAKSHMAN…).
- **Still open.** The other team's two founding chains have no readable name at all
  (front-facing or too few back views). Their chains cannot be helped by the jersey, which
  is why compilation coverage stops at 0.43.

## F-V6-3: the embedding is not identity evidence

- Arm B equals V5.1 on every clip.
- In the standalone benchmark the best same-kit AUC is 0.686 (ResNet-50) and the detector
  backbone reaches 0.669. TAR at 1% FAR is 7%.
- None of the local models is trained for re-identification, and none was downloaded
  (`PLAYER_IDENTITY_V6_REID.md`).

## F-V6-4: the direct-answer VLM hallucinates names

The thinking variant had to be run with its reasoning pre-filled empty (it ignores
`think: false` and reasons past any cap). In that mode it sometimes invents plausible names
for unreadable shirts: SINGH, SUNIL, SIRAJ, SARAVANAN on Indian players, and SCHMIDT and LUIZ
elsewhere. It also invents shirt numbers. Consensus contains this:

- only 1 of 112 benchmark units produced a MEASURED wrong-person name, and that is the
  label-error unit of F-V6-6;
- single invented reads fall into AMBIGUOUS;
- numbers are never scored.

It still costs reads, and it is why one founding name never becomes MEASURED.

## F-V6-5: nothing validates the jersey path independently

- The validation clip (`heldout_ashith_1000`) needs no OCR: there is no unresolved same-kit
  conflict, and every arm makes 0 reads.
- The label-free validation segment does exercise it (arm C: unconfirmed 0.818 → 0.665), but
  that measures confidence, not correctness.
- So the jersey mechanism's correctness rests on two development clips and model-made labels.

## F-V6-6: the model-made labels are wrong where the jersey is right

Two places where the printed name contradicts the label:

- `upload_85833c4c32`, `PARTNER_BLUEKIT`, scene 11: all 5 crops read "SHETTY", and the crop
  shows "SHETTY" on the back.
- Track 33 above, inside the labels' own swap.

The first makes the development calibration rule unsatisfiable (a threshold-independent false
recognition). Status: `RULE_UNSATISFIABLE_DECLARED_VALUES_KEPT`, with the declared 0.70 / 0.45
kept. Both are queued for human review. Until two human reviewers exist, no metric here can
say who is right.

## F-ANN-1: the external-validation annotation store is single-reviewer

Found during the live reliability check (`v6_annotation_live_check.json`):

- the store keeps the latest record per event across reviewers;
- any authorised reviewer can withdraw an event;
- the app shows everyone's labels as "Your labels so far".

A second reviewer would see the first reviewer's per-class counts and could overwrite them.
Not fixed: `annotation.py` and `common.py` are the frozen contract. That tool cannot provide
independent second review.

## Blockers outside V6's code (unchanged since V4)

- **Human ground truth.** One registered reviewer, without the `player_identity_annotation`
  scope. Gates 1–5 and every accuracy gate (9–15, 18–21) are BLOCKED or NOT_EVALUATED.
- **Owner approval** of any jersey or embedding provider (gates 6–7).
