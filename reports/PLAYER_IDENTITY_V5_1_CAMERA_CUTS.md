# Player identity V5.1 - camera cuts

## 1. Detection (unchanged from V5)

V5.1 uses V5's camera-cut events unchanged: frame, timestamp, confidence, previous / new shot,
reason, sources and pixel signal. Cut locations were never edited to tune the resolver.

**New: weak boundaries are flagged, not compensated (brief section 23).** A boundary below
`v5.camera_cut.confidence_threshold` (0.5) carries `detection_status:
CAMERA_CUT_DETECTION_UNCERTAIN`. It still separates scenes, as in V5. Every other event is
`NOT_VALIDATED`: no labelled cut ground truth exists.

| clip | cuts | CAMERA_CUT_DETECTION_UNCERTAIN | confidence range |
|---|---|---|---|
| upload_85833c4c32 (dev) | 11 | 2 | 0.48-0.95 |
| heldout_compilation_560 (dev) | 19 | 0 | 0.69-0.95 |
| heldout_ashith_1000 (validation) | 4 | 2 | 0.48-0.95 |
| video5_s0 | 4 | 1 | 0.48-0.95 |
| upload_acde4ff912 | 0 | - | - |
| upload_0e46ae10d1 (Tokyo) | 2 | 2 | 0.48-0.49 (a gradual transition, start and end) |
| v4_dev_compilation_120 (label-free) | 12 | - | - |
| v4_val_ashith_140 (label-free) | 13 | - | - |
| v4_test_compilation_900 (final) | **not run** | | |

## 2. The tracker across a cut

The tracker carried the same person across a labelled cut at 52 of 72 crossings
(`v5_1_cut_continuity.json`):

| clip | same person | handed to the teammate | handed to an opponent |
|---|---|---|---|
| heldout_compilation_560 | 33 | 20 | 0 |
| all other clips | 19 | 0 | 0 |

That is why V5.1's identity inertia makes a weak switch IDENTITY_CONFLICT, never a silent
retention.

## 3. Cross-cut identity: before (V4, V5) and after (V5.1)

A returning event is a labelled player with an id before a cut and >= 15 labelled observations in
the scene the cut opens.

| clip | arm | returning | re-identified | failed | cut false merges | cut false splits | cut identity accuracy | uncertainty rate after the first cut | confirmed-identity coverage |
|---|---|---|---|---|---|---|---|---|---|
| development | V4 | 10 | 2 | 8 | 0 | 1 | 0.137 | 0.510 | 0.370 |
| | V5 | 10 | 2 | 8 | 0 | 1 | 0.137 | 0.501 | 0.333 |
| | **V5.1** | 10 | 2 | 8 | 0 | 1 | 0.137 | 0.506 | 0.331 |
| compilation (F-V5-1) | V4 | 68 | 0 | 68 | 0 | 5 | 0.000 | 0.932 | 0.105 |
| | V5 | 68 | 22 | 46 | **11** | 0 | 0.305 | 0.467 | 0.184 |
| | **V5.1** | 68 | **0** | 68 | **0** | 0 | 0.000 | **1.000** | 0.053 |
| validation (Ashith) | V4 | 6 | 3 | 3 | 0 | 0 | 0.509 | 0.492 | 0.438 |
| | V5 | 6 | 6 | 0 | 0 | 0 | 1.000 | 0.001 | 0.637 |
| | **V5.1** | 6 | **6** | 0 | 0 | 0 | 1.000 | 0.001 | 0.637 |
| video5 (singles) | V4 | 6 | 3 | 3 | 0 | 2 | 0.501 | 0.128 | 0.807 |
| | V5 / **V5.1** | 6 | 4 | 2 | 0 | 1 | 0.789 | 0.129 | 0.646 |
| Tokyo (singles) | all | 2 | 2 | 0 | 0 | 0 | 1.000 | 0.041 | 0.726 (V4) / 0.639 |

**Unconfirmed share on the new footage** (the brief's "85-93%" figure):

| clip | legacy | V4 | V5 | V5.1 |
|---|---|---|---|---|
| new development segment (compilation, same kits) | 93.0% | 91.9% | 83.8% | **96.9%** |
| new validation segment (Ashith footage) | 85.1% | 88.6% | 57.4% | **81.8%** |

## 4. Reading

- **Where players are distinguishable, V5.1 keeps V5's cut recovery exactly.**
  - Validation: 6/6.
  - video5: 4/6.
  - Tokyo: 2/2.
- **Where the returning players are same-kit teammates on a compilation, V5.1 recovers nothing.**
  - It refuses every teammate decision its evidence cannot support: 0 cut false merges instead of
    11.
  - Every returning player stays uncertain (uncertainty rate 1.0 after the first cut), and
    confirmed coverage falls below V4's.
  - On the new compilation segment the unconfirmed share is worse than V4's (96.9% vs 91.9%). V4
    keeps a few of v1's appearance links across cuts; V5.1 re-decides them and refuses the
    same-kit ones.
- **The new validation segment still improves on V4** (81.8% vs 88.6%), far less than V5's 57.4%.
- **The brief's target is not met.** It asked to reduce the 85-93% unconfirmed share "without
  sacrificing zero cross-team merges". V5.1 keeps zero cross-team merges and removes the
  same-team ones. It cannot reduce the unconfirmed share on same-kit footage with the evidence
  available.
