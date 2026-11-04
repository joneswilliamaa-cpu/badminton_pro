# Hybrid identity: multi-cue evaluation

**For:** engineers, reviewers and the project owner.

**Read this first: what these numbers are.**

- **Labels:** every label is MODEL-MADE. The `annotator` field of each file in `outputs/player_identity_benchmark/ground_truth/` names claude-opus-5-5, not a human.
- **Footage:** every clip is DEVELOPMENT footage.
- **User:** the "user" in the assisted arm is SIMULATED.
- **Providers:** both jersey providers are LICENCE_VERIFIED_NOT_APPROVED and ran with purpose `benchmark` only.

So this is **engineering evidence. It is not human-validated and it is never release evidence.**

**No threshold was selected here.** The cue rules are the defaults in `src/identity/hybrid/config.py`, written before any of these runs. The declared final-test clip was never read.

**Result.**

- **No improvement and no harm.** On all six development clips, no cue changed a single identity decision, in any arm. Text was never measurable on all four sides of a crossing: 0 of 130.
- **No false merge was introduced** anywhere.
- **The useful signals** are diagnostic: 7 camera-cut links, all consistent with the labels, that the resolver had not made; and conflict detection firing on real misreads.
- **What it does not do:** it does not fix R20 or R21 on this footage.

**Update (release round, 2026-10-09):** nothing in this report changed status.

- **No human-labelled evaluation exists.** The human-ground-truth evaluation pipeline (`HYBRID_IDENTITY_GROUND_TRUTH_WORKFLOW.md`) is built and tested in sandboxes, but no real human data exists to run it on.
- **The cut-link figure is not evidence of correctness.** The 7 cut-link "agreements" in §5 are agreements with model-made development labels. They are **not** counted as correct links anywhere in the release gates.
- **The failures are reproduced.** R01, R20 and R21 are reproduced with video sha256, frames and segments in `outputs/hybrid_identity/gate_failures/gate_failures.json`. R01 is a false split across camera cuts of a player with no printed name, not a merge.
- **Two of the six clips share a source.** `heldout_compilation_560` and `upload_85833c4c32` are two non-overlapping frame ranges of one video file, so the six clips are five independent sources.

## 1. Commands and artifacts

```
python scripts/hybrid_multicue_baseline.py                         # outputs/hybrid_identity/multicue/baseline.json
python scripts/hybrid_multicue_eval.py extract  --provider easyocr  # cue indexes: outputs/hybrid_identity/multicue/index/
python scripts/hybrid_multicue_eval.py extract  --provider qwen
python scripts/hybrid_multicue_eval.py evaluate --provider easyocr  # evaluation_easyocr.json
python scripts/hybrid_multicue_eval.py evaluate --provider qwen     # evaluation_qwen.json
python scripts/hybrid_multicue_diagnose.py --clip <clip> --provider qwen   # diagnostics/ (dashboard page)
python src/tests/test_hybrid_multi_cue.py                          # 16 tests
```

**Two read plans** were measured, both with the same rules:

- **v1:** reads spread over each track segment (`*_v1_segment_plan.json`, `index_v1_segment_plan/`).
- **v2:** v1 plus up to 4 reads in a 150-frame window before and after every crossing (current `evaluation_*.json`).

## 2. Arms

**Identical everywhere** [MEASURED, model-made labels]:

| clip | tracking only IDF1 / IDP / coverage | arms 2–6 (number, name, shoes, number + name, all cues) | 6r all cues, production rule | 7 all cues + 3 simulated answers |
|---|---|---|---|---|
| upload_85833c4c32 | 0.177 / 0.763 / 0.131 | identical (0 proposals applied) | identical (`decisions_sha256` equal) | 0.173 / 0.623 / 0.161, 3 questions |
| heldout_compilation_560 | 0.032 / 1.000 / 0.016 | identical | identical | 0.072 / 1.000 / 0.037, 3 questions |
| heldout_ashith_1000 | 0.157 / 1.000 / 0.085 | identical | identical | 0.954 / 1.000 / 0.913, 3 questions |
| video5_s0 | 0.897 / 1.000 / 0.813 | identical | identical | 0.897 / 1.000 / 0.813, 1 question |
| upload_acde4ff912 | 0.705 / 1.000 / 0.544 | identical | identical | 0.705 / 1.000 / 0.544, 2 questions |
| upload_0e46ae10d1 | 0.759 / 1.000 / 0.612 | identical | identical | 0.995 / 1.000 / 0.990, 2 questions |

- **False merges:** 0, same-team 0, in every arm of every clip, for both providers and both plans.
- **Arm 7's gains are the existing question mechanism** (policy v4). They are the same with or without cues: no cue proposal existed for the questions to build on.
- **Arm 4 (shoes only) equals arm 1 by design.** Shoes never propose.

## 3. Why the cues abstained

Totals over the six clips (130 crossings, 543 identity segments):

| | Qwen3-VL v1 | Qwen3-VL v2 | EasyOCR v2 |
|---|---|---|---|
| crossings with text on 0 / 1 / 2 / 3 / 4 sides | 118 / 8 / 4 / 0 / 0 | 106 / 20 / 4 / 0 / 0 | 125 / 4 / 1 / 0 / 0 |
| identity segments with a measured printed name | 24 / 543 | 28 / 543 | 13 / 543 |
| identity segments with measured shoes | 135 / 543 | 135 / 543 | 135 / 543 |
| crossing outcomes | 130 × TEXT_NOT_ON_ALL_SIDES | 128 × TEXT_NOT_ON_ALL_SIDES, 2 × CONFLICTING_TEXT_ON_A_SIDE | 130 × TEXT_NOT_ON_ALL_SIDES |

A crossing needs a name on both players, before and after it, from at least two independent views each.

**[INFERRED]** Why that never happened here:

- **Names:** printed names are on the back, and nothing below about 200 px tall is read reliably. V6 measured 0 % correct on 185 front-facing crops and under 1 % on players under 200 px, so far-court and front-facing players practically never qualify.
- **Pieces:** the pieces between crossings are short.

Densifying reads around crossings (v2) raised the 1-side cases from 8 to 20, but never reached 3 or 4 sides. **This is a property of the footage and the cue, not a threshold.** Lowering `min_views` to 1 is refused by validation, because one view (however many adjacent frames) is never a consensus.

## 4. OCR of printed names against the names recorded in the labels

The labels' evidence text records printed names (for example "NAVEEN printed on the back"). These are model-made labels, development footage only.

| provider (plan v2) | CORRECT | MISREAD | FALSE_RECOGNITION | UNVERIFIABLE | correct of verifiable |
|---|---|---|---|---|---|
| Qwen3-VL-8B | 265 | 152 | **0** | 108 | 0.64 |
| EasyOCR | 88 | 290 | 0 | 167 | 0.23 |

- **UNVERIFIABLE:** the labelled person has no recorded printed name, or the frame is unlabelled.
- **FALSE_RECOGNITION** would be the dangerous case: the read names another labelled player of the clip. **None was observed in 417 verifiable reads.** That bounds the rate at about 0.72 % (95 %, rule of three), against model-made labels on development footage. **This is not "error-free"**: the sample is small, the labels are not human, and misreads were frequent.
- Human-labelled text validation is built (`scripts/hybrid_ocr_provider_validation.py`). It refuses to run until a provider is approved and adjudicated human text truth exists; today it records NOT_EVALUATED for both providers.
- **Misreads** are frequent, which is why one view never decides and contradictions block.
- **Jersey numbers:** not scored. The labels record none, and V6 found the kit essentially unnumbered: the number reads it got were inconsistent. The number cue stays in the code for numbered kit; on this footage it is unmeasured.

## 5. Camera cuts and possible false merges

| | result |
|---|---|
| cut-link proposals (Qwen v2) | **7, all on heldout_compilation_560**: the same distinct printed name before and after a cut |
| agreement with the labels | 7 / 7 the same labelled person |
| already linked by the resolver | 0 / 7: each would recover a cross-cut link the resolver left split |
| applied | 0: links are reported only, by design |
| POSSIBLE_FALSE_MERGE flags | 0, consistent with 0 scored false merges |

**[INFERRED]** This is the one place where text could plausibly help (camera-cut recovery, the R01 failure mode). It needs:

- human-labelled data;
- an approved provider;
- a decision rule validated on independent footage before it may act.

## 6. Latency and memory

One host: an RTX 3060 (12 GB) with 24 CPU threads.

| stage | cost [MEASURED] |
|---|---|
| keyframe decode | 1.6–2.0 s per 120–180 s clip (frames between keyframes are grabbed, not decoded) |
| shoes | about 1.2 ms per shoe keyframe (1,234 keyframes in 1.5 s) |
| Qwen3-VL read | about 1.9 s per uncached call (v1: 451 s for 233 calls; 833 s for 438) |
| EasyOCR read | about 0.022 s per call (5.5 s for 253) |
| text keyframes per clip (v2) | 24 – 721 |
| process RSS after extraction | 1.0–1.15 GB (the whole evaluation process) |

**[INFERRED]** A cold Qwen pass costs 4–14 minutes on a 2–3 minute clip, so it could only run as a post-pass on the clips that need it. The read cache (keyed by crop content) made re-runs 2–5× cheaper.

## 7. Not measured, and why

- **Identity precision, recall and false-merge rate on human ground truth:** no human labels exist (`HYBRID_IDENTITY_HUMAN_GROUND_TRUTH.md`).
- **Calibration and confidence reliability:** no calibration was fitted, so there is nothing to calibrate against.
- **Breakdowns by lighting, visibility, occlusion and similar kit:** too few decided cues to break down. The scenario breakdowns of the scorer are in the JSON, unchanged from tracking only.
- **User correction rate and real question burden:** no real participant (`HYBRID_IDENTITY_REAL_USER_TRIAL.md`).
- **A final evaluation:** no independent final set (`HYBRID_IDENTITY_FINAL_SPLIT_AUDIT.md`).
