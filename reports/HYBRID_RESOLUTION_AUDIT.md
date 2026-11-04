# Hybrid identity resolution: repository audit and root cause

**Scope.** This is the first deliverable of the evidence-based resolution work (policy v4). The
companion reports are:

- `HYBRID_RESOLUTION_DESIGN.md`
- `HYBRID_RESOLUTION_IMPLEMENTATION_PLAN.md`
- `HYBRID_RESOLUTION_ABLATION.md`
- `HYBRID_RESOLUTION_HUMAN_EVALUATION.md`
- `HYBRID_RESOLUTION_PERFORMANCE.md`
- `HYBRID_RESOLUTION_RELEASE_GATES.md`
- `HYBRID_RESOLUTION_OPERATIONS.md`
- `HYBRID_RESOLUTION_READINESS_DECISION.md`

**Every label used here is MODEL-MADE.** It is development evidence, never human ground truth.

## 1. State before any change (recorded, then verified)

`outputs/hybrid_identity/resolution/baseline_manifest.json`:

| item | value |
|---|---|
| git HEAD | `bb4363a` (474 working-tree entries modified or untracked) |
| hybrid package in git | **no**: `src/identity/hybrid/` is untracked. It is backed up byte for byte in `artifacts/hybrid_identity_backups/policy_v3_ed655152/` |
| code fingerprint | `ed655152fc633eae…` (resolver `hybrid_resolver/2`, policy v3) |
| shipped configuration | `enabled: false`, `rollout: "off"`; production `player_identity.mode: legacy` |
| hashed files | 50 (package, configs, scripts, tests, reports, outputs) |
| concurrent sessions | one peer session, idle; no output changed since the last run |

**Were the three earlier reports true of this code?** Yes.

- `scripts/hybrid_identity_segment_regression.py` was re-run on the unchanged code and compared
  with the reported record.
- The code fingerprint is identical, and there are **0 differences** in any metric, case verdict,
  affected-segment summary or v2-equivalence check (only timings differ).
- So `HYBRID_IDENTITY_SAME_TEAM_FAILURE_ANALYSIS.md`, `_SEGMENT_FIX.md` and
  `_SEGMENT_REGRESSION.md` describe the code as it stood.

## 2. What evidence actually exists

The brief's ten candidate sources, as found in this repository:

| # | source | status here | measured how |
|---|---|---|---|
| 1 | appearance embeddings | shirt (`o.app`) and shorts / shins / shoes (`o.low`) crops, on ~16 % of observations | cosine |
| 1 | person ReID | **no ReID-trained checkpoint exists**. The only candidate is the person detector's DINOv2 backbone: a *general* appearance embedding, `LICENCE_VERIFIED_NOT_APPROVED`, so benchmark only (`config/player_identity_reid.yaml`). Earlier best same-kit AUC 0.686 (V6) | benchmark runs only |
| 2 | jersey numbers | Qwen3-VL-8B (not approved; benchmark only; invents names in direct mode) and EasyOCR (failed V6 feasibility on curved fabric) (`config/player_identity_jersey.yaml`) | not used |
| 3 | body shape / clothing | **body size** relative to the shot's perspective, and **torso length**: new, label-free (per-shot fit of box height on foot row). Scale-free limb proportions (`pose_vec`) already existed | −\|log ratio\|; −mean \|Δ\| |
| 4 | pose / motion continuity | limb proportions (near chance in earlier work: memory `pose-quality-gate`) | as above |
| 5 | trajectory continuity | **new**: constant-velocity extrapolation across the crossing | −distance error |
| 6 | court position / movement | court side by the identity layer's own rule. Same-half rule (policy v3); opposite halves cannot swap invisibly | sides |
| 7 | occlusion / visibility | windows skip 6 frames next to the crossing; V4 already drops crops under overlap | sample counts per window |
| 8 | tracker association costs | **not available**: ByteTrack's costs are not stored in the frame records | — |
| 9 | temporal multi-frame evidence | windows of up to 45 frames per side, bounded by neighbouring crossings, jumps, cuts and segment edges | — |
| 10 | confirmed anchors | user statements (append-only, hash-chained, bound to frames) | — |

## 3. Root cause: why the blanket crossing rule cannot tell a swap from a teammate crossing

**Policy v3 never looks at evidence.** Its rule is: split at every crossing V4 left unverified
between two people on the same half.

- **V4's verdict "no measurable evidence"** came from its own short windows. They are clipped at
  the neighbouring crossing and lose crops under box overlap, so dense teammate crossings leave
  no crop on one side.
- **With wider two-sided windows the evidence exists.** `crossings.build_events` places windows
  before the first and after the last crossing of a cluster:
  - on the development clip's case-1 swap (`X12-16@161-203`), seven channels are measured and
    six lean SWAP: shirt −0.145, shorts −0.197, shins −0.213, shoes −0.174, size −0.205, and pose
    −0.003 (essentially zero). Torso is the exception, at +0.074;
  - on the 32 model-labelled continuations, channels point the right way 70–88 % of the time
    (`scripts/hybrid_crossing_evidence_signs.py`):

| channel | measured / 32 continuations | favour CONTINUE | favour SWAP |
|---|---|---|---|
| appearance | 18 | 14 | 4 |
| shorts | 14 | 12 | 2 |
| shins | 16 | 12 | 4 |
| shoes | 16 | 11 | 5 |
| pose (proportions) | 27 | 17 | 10 |
| **size** | 26 | **21** | 3 |
| torso | 24 | 19 | 5 |
| **motion** | 15 | **13** | 2 |
| DINOv2 (benchmark only) | 8 | 4 | 4 |

So the failure is not a missing signal. It is that **nothing calibrates when the signal is
strong enough to trust**: how often would "looks like the same person" be wrong at a real swap?

## 4. Why that calibration cannot be done with this footage

**The design is pre-registered** (`outputs/hybrid_identity/resolution/PREREGISTRATION.json`,
written before any calibration):

- The crossing statistic is antisymmetric: exchanging the after-windows negates it.
- So a **label-free** sample of true continuations is enough: two teammates visible at once are
  two people, and each track's own continuity away from any encounter is the truth.
- Its mirror image is a guaranteed swap.
- **The threshold rule:** false SAME on the mirrored sample ≤ 0.5 %, with a one-sided 95 %
  bound ≤ 2 %, fitted on some source videos and checked on the others.

**Result** (`crossing_calibration.json`): **13 label-free anchors in all footage.**

- No fold could produce a threshold, so evidence resolution stays **disabled**, as
  pre-registered.
- The anchor-truth check passed: 0 of 24 labelled anchor tracks change person.

**Why so few** (`scripts/hybrid_crossing_anchor_funnel.py`). Candidate frames are sampled every
5th co-visible frame:

| clip | co-visible | inside one tracker segment each | no encounter in the windows | same half | opposite halves |
|---|---|---|---|---|---|
| `upload_85833c4c32` | 3,232 | 2,235 | 580 | 248 | 332 |
| `heldout_compilation_560` | 5,035 | 2,608 | 269 | 155 | 114 |
| `v4_dev_compilation_120` | 4,233 | 2,667 | 207 | 104 | 103 |
| `heldout_ashith_1000` | 2,166 | 1,577 | 186 | 117 | 69 |
| `v4_val_ashith_140` | 2,914 | 1,494 | 197 | 81 | 116 |
| `upload_acde4ff912` | 356 | 221 | 129 | 57 | 72 |

- **Teammates are almost always "in an encounter"** (V4 groups proximity).
- **Independent anchors are few.** An independent anchor needs about 100 encounter-free
  frames, so even with every margin removed the dataset holds roughly 40, against the ~150 per
  fit fold the bound needs.
- **The unit that generalizes is a teammate pair, not a frame.** False-SAME risk is driven by
  how alike two particular teammates are, and the footage holds fewer than ten distinct pairs,
  in two source groups. No resampling can bound the rate for an unseen pair.
- **The anchor design was not relaxed after this result**
  (`PREREGISTRATION_AMENDMENTS.json`).

**Conclusion:**

- **Automatic evidence-based crossing resolution is blocked on footage:** many more matches with
  distinct teammate pairs, or blind human crossing labels.
- **A threshold is not the missing piece.** Thresholds chosen without that footage would be
  chosen to pass.
- **The evidence is still used**, to rank questions and explain them, never to decide
  (`HYBRID_RESOLUTION_DESIGN.md`).

## 5. Root cause of the remaining automatic-precision failure (H1 / R01)

- **Where it fails:** H1 fails only on the development clip (identity precision 0.763).
- **What the errors are:** after policy v3, **every automatic observation there is the right
  person**. The shortfall is BEARD split over two automatic identities, P7 and P8.
- **Why the split:** a camera cut that the cross-cut stage did not re-link. T35.0 founded a new
  player, P8, after the cut.
- **Why it is not fixable here:** this is the known V5 / V5.1 same-kit cross-cut limit
  (memories `identity-v5-1-same-kit`, `identity-v5-cross-cut`). Teammate colour AUCs are
  0.56–0.69, and court continuity across cuts is chance.
- **What would fix it:** a discriminating signal (an approved ReID or jersey provider, neither
  of which exists) or a person's answer. **H1 is not changed**; it stays FAIL until one exists.

## 6. The clean-clip regression, located

| clip | v2 IDF1 | v3 IDF1 | why v3 loses it |
|---|---|---|---|
| `heldout_ashith_1000` (validation) | 0.954 | 0.157 | 29 same-half teammate crossings without a swap. Every one splits two long tracker segments |
| `upload_acde4ff912` | 1.000 | 0.705 | one crossing near the end of the clip, sides unmeasured: split |
| `upload_0e46ae10d1` | 0.995 | 0.759 | crossings with unknown side: split |
| `heldout_compilation_560` | 0.064 | 0.032 | same, on an already sparse clip |

Because automatic resolution cannot be calibrated (§4), the evidence-supported way to recover
this coverage is **one answer that verifies many crossings at once**. That is the policy v4
continuity question (`HYBRID_RESOLUTION_DESIGN.md` §5).
