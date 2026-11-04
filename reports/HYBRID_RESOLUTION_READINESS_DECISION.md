# Hybrid identity resolution: production-readiness decision

## Decision: NOT READY FOR PRODUCTION

**What stays as it is:**

- production identity stays `player_identity.mode: legacy`;
- the hybrid layer stays `enabled: false`;
- no identity from this layer may feed player statistics, rankings or personalized coaching.

**The release gates:** 15 of 23 pass, 5 are BLOCKED on people or footage that do not exist, and
3 FAIL (`HYBRID_RESOLUTION_RELEASE_GATES.md`).

## 1. The evidence for that decision

| question | answer | evidence |
|---|---|---|
| Are identities accurate on clean footage, automatically? | **No.** Validation automatic coverage is 0.085 (policy v2: 0.913) | R20, `ablation.json` |
| Can user confirmation recover them? | **In simulation, yes, on 4 of 5 clean clips within 3 answers** (validation 0.913, `0e46` 0.990). Not on `upload_acde4ff912` (an end-of-clip crossing the simulated user cannot judge) | R21, `ablation.json` |
| Are genuine swaps handled safely? | **Yes, on the development clip.** Both known merges are unresolved instead of merged, the case-1 swap is localized by a "swapped" answer, and there are 0 same-team merges on every clip | R04, R23, `ablation.json` |
| Any increase in false merges, wrong identities or gallery poisoning? | **No.** 0 / 0 / 0 in every v4 arm | RL1, RL3, RL7 |
| Independently verified? | **No.** All labels are model-made and the user is simulated. No blind human ground truth exists, and no real user has answered | R07, R11-R13 (BLOCKED) |
| Evidence-based automatic resolution? | **Built, but cannot be calibrated:** 13 label-free anchors in all footage and fewer than ten teammate pairs. Disabled by its own pre-registered rule | R19 (BLOCKED), `crossing_calibration.json` |
| Reproducible rollback? | **Yes:** one line restores everything; rules off equals policy v2 decision for decision on 8 clips; production was never switched | R16, R22 |
| Do the candidate artifacts match what was tested? | **Yes.** Code `a4fe8d9b…` for the ablation, benchmark, performance, tests and readiness; pre-registration `60103212…`; manifest `MANIFEST.json` | the records' fingerprints |

## 2. What changed in this work (policy v4)

- **Crossings are first-class, auditable events** with two-sided evidence, hypotheses, outcomes
  and provenance.
- **New structure questions about any player:**
  - "Is this the same player in all of these pictures?" — one answer settles every crossing of
    a track;
  - "Did these two players swap places here?" — with review cards and plain-language meanings,
    "can't tell", corrections, and a soft budget.
- **Answers bind to exactly what was shown** and are never re-targeted.
- **A pre-registered, label-free calibration**, with held-out folds by source video, that is
  allowed to switch on automatic resolution only when its safety bound is met. Today it cannot
  be met.
- **Telemetry without personal data**, atomic shadow writes, and failure-injection tests.

## 3. What the owner can do next (none of it was done on the owner's behalf)

1. **Real-user trial (R07).**
   - Run `rollout: hybrid` on a non-production instance and issue sign-in codes.
   - Players answer in their own videos; record the trial with a sign-off.
   - This is the only way to learn whether real people answer the continuity and crossing cards
     correctly (R21's `upload_acde4ff912` card in particular).
2. **Blind ground truth (R11-R13).**
   - Register two annotators and an adjudicator with the identity scopes.
   - Re-generate the manifest with identity-piece units, so a swap inside a tracker segment can
     be annotated.
   - Declare match groups or add new final footage (the current final clip shares its source
     video with the development clip).
3. **Calibration footage (R19).** More doubles matches with distinct teammate pairs. Then
   re-run the unchanged `scripts/hybrid_crossing_calibration.py`.
4. **Provider decisions.** Whether to approve any ReID or jersey provider (licence and
   provenance). Only that could move R01 and same-kit cross-cut identity.
5. **Approve or change the PROPOSED performance policy** (R14 / R15 pass against it).

No production rollout is justified by passing tests or by the absence of the two known merges.
