# JVC model compatibility audit

**Date:** 2026-10-26. **Final status: `JVC_INCOMPATIBLE_OR_UNRESOLVED`**:

- JVC needs inputs the project does not produce (RGB clips and 33-joint MediaPipe pose);
- it publishes no model code;
- it declares no licence;
- its rights are also unresolved (trained on BWF broadcast footage with no rights grant).

This audit is read-only. **JVC was not tested locally:** its weights were not fetched, loaded or run. Only the model card, `config.json` and the Hub's file listing were read. No project code was changed, and no real checkpoint or video was used.

Baseline verified: `CURRENT_RUN` = `s2audit22_RUN_20261026T095250` (VALID_PASS, 73 modules, 3,261 passed, 4 pre-existing failures).

## 1. What JVC is (evidence)

**Source:** <https://huggingface.co/navneethdg/JVC> at commit `564159a000a5bbd85f83b7aecf0e7398c9c8ff17`, created and last modified 2026-10-09. It is public, not gated, `library_name: pytorch`.

| file | size | sha256 |
|---|---|---|
| `README.md` | 3,422 B | `82046b0e9d840edd58a695782d3c6d620fed403954ec2d7ae9ed53ae619f5261` (fetched) |
| `config.json` | 2,637 B | `ec24cdb80b222552e50818874a5a48d9b052a5bc89142da44ac69d7b03d85dd9` (fetched) |
| `jvc.pth` | 140,877,126 B | `5f9d4d062baf3a77dcce835f919ce072d59aad294d624e728d37fe84625cf2d8` (LFS hash from the Hub; **not fetched**) |
| `.gitattributes` | 1,519 B | — |

**Paper:** "JVC: Joint Vision Cross-Attention for Fine-Grained Badminton Stroke Recognition", Dhamotharan & Han, ECCV 2026 Workshop (OpenReview `XJEhcXfwEe`).

| property | value (from the card and `config.json`) |
|---|---|
| architecture | R(2+1)D-18 Conv3D on RGB, plus a four-stream SkateFormer on MediaPipe joints (joint, bone, joint-motion, bone-motion). Joint tokens cross-attend to visual patches (2 layers), followed by 4 divided space–time blocks (embed 128) and contact-weighted pooling into multitask heads. |
| inputs | **both** `frames` (batch, 16, 3, 224, 224), ImageNet-normalised RGB, **and** `pose` (batch, 16, 33, 3) "in the same layout as the training MediaPipe cache" |
| temporal sampling | 16 frames, `span_linspace` over the **hit span** |
| shuttle features | off |
| outputs | logits, not probabilities: `stroke_type` (9), `technique` (3), `placement` (10), `position` (10), `intent` (10), `quality` (7) |
| `stroke_type` classes, in logit order | Serve, Clear, Smash, Drop, Drive, Net_Shot, Lob, Defensive_Shot, Other |
| metric | **validation** `stroke_type` accuracy 80.61 % (epoch 18) on FineBadminton-20K, video-level 80/20 split, seed 42; marked unverified on the card. **No test-set result.** |
| parameter count, latency, memory | not published; not measurable without loading the weights |
| checkpoint format | a `.pth` with "constructor metadata beside the weights". Whether it loads with `weights_only=True` is **unknown** until it is fetched. |
| model code | **not in the repository**: only the README, config and weights. The model class must come from elsewhere. None is linked except a hosted demo (isocourt.fit). |

## 2. Licence and authorisation checklist

| question | evidence | status |
|---|---|---|
| licence of the weights | no `license` field in the card metadata; no LICENSE file | **NOT DECLARED** |
| licence of the code | no code published | **NOT APPLICABLE / ABSENT** |
| training data | FineBadminton-20K. The project's audit found Apache-2.0 only on the authors' **code** repository: the dataset repository has **no licence file**, part of the annotations are machine-generated, and the **videos are BWF broadcasts with no rights grant**, which the project records as LICENSE_BLOCKED. The dataset now lives at `iLearn-Lab/Finebadminton-20K`. | **UNRESOLVED** |
| commercial use | not addressed | **UNRESOLVED** (presumed not permitted) |
| local research, evaluation, fine-tuning, redistribution | not addressed | **UNRESOLVED** for each |
| public and ungated | yes | **not** a permission |

**What would resolve it:**

1. A licence from the model authors covering the weights and the intended uses.
2. A determination of whether a model trained on BWF broadcast footage can be used at all. This is the same open question as the BFMD checkpoint (`reports/BFMD_CHECKPOINT_RESEARCH_USE_REVIEW.md`).
3. A registered reviewer's record through the project's rights-review mechanism.

## 3. Compatibility matrix: JVC vs the existing checkpoint vs the project pipeline

| aspect | JVC | existing checkpoint (`BFMD_offline_tcn.pt`) | what the project produces today |
|---|---|---|---|
| input type | RGB clip **and** 3-D pose | pose-derived features of **one hitter** + shuttle + court context (104 per frame) | perception records: player boxes, tracks, shuttle, court. Pose is a **17-keypoint COCO** top-down 2-D pose and **ships disabled**. |
| temporal window | 16 frames spread over the hit span | 31 consecutive frames (15 before, contact, 15 after) at 30 fps | contact candidates, not verified contacts |
| pose format | **MediaPipe 33 joints, (x, y, z)**, four streams | COCO-17 2-D keypoints relative to the box, visibility, joints in court coordinates | COCO-17 2-D |
| shuttle | not used | used | detected and tracked |
| classes | 9: Serve, Clear, Smash, Drop, Drive, Net_Shot, Lob, Defensive_Shot, Other | 12 BFMD labels: block, clear, drive, drop, flick_serve, lift, net_kill, net_shot, press, push, serve, smash | draft target: smash, clear, drop, drive, net_shot, lift, serve |
| output | logits (6 heads) | softmax over 12 | — |
| loading | needs unpublished model code; `weights_only` unknown | loads with `weights_only=True` (verified); hash-first safe loader in place | — |
| training data | FineBadminton-20K (singles, BWF broadcast) | BFMD (BWF broadcast) | — |
| evidence | validation accuracy only | validation macro-F1 0.60 only | — |
| licence | none declared | `UNRESOLVED` in the manifest | — |
| fits the four-player feature pipeline | **no** (§4) | yes, through the single-hitter adapter (disabled; opponent group masked, which is out of distribution) | — |

## 4. Can JVC's 33-joint pose come from the project's pose?

**No, not without loss or invention:**

- **Missing joints.** MediaPipe's 33 joints include points COCO-17 does not have: the inner and outer eyes, mouth corners, pinky, index and thumb landmarks on both hands, heels and foot indices. Those 16 joints cannot be derived from 17 COCO keypoints; filling them would fabricate input.
- **Missing depth.** JVC's third coordinate is MediaPipe's relative depth `z`. The project's pose is 2-D, so `z` would have to be invented.
- **Different normalisation.** MediaPipe landmarks are normalised to the image; the project's are box-relative. The exact layout of the "training MediaPipe cache" is not published.
- **The pose step is disabled.** Producing MediaPipe pose would mean running MediaPipe on video crops, a new model, which needs video.

The RGB stream needs 16 RGB frames of each hit. The project holds no rights-cleared doubles video, and it is unclear without the code whether JVC expects full frames or hitter crops.

**Adapter required, if ever:**

- MediaPipe pose estimation on authorised video;
- the training-time crop and normalisation, reproduced from the authors' code;
- 16-frame span sampling around a **verified** hit span.

None of these exists, and two depend on unpublished code.

## 5. Proposed shared classifier interface (design only; not implemented)

A small interface is justified for comparing candidates later. It is not implemented now, because no candidate can run yet.

```text
classify(sequence: ValidatedSequence) -> StrokeResult

ValidatedSequence     produced upstream; never built from unverified inputs
  representation      e.g. "hitter_pose_shuttle/104x31" or "rgb16+mp33"
  data, frame_times, contact_frame_status ("VERIFIED" | "UNVERIFIED")
  quality             per-frame pose / shuttle presence, court validity
StrokeResult
  label | None        None = abstained
  scores              per class, with their semantics stated ("softmax, uncalibrated" | "logits")
  class_order         explicit; checked against the model's own
  model_id, model_version, checkpoint_sha256
  quality_diagnostics, abstention_reason
  latency_ms          only if measured
```

**Hitter attribution stays a separate stage** (P1–P4 from the existing identity logic). The classifier receives one hitter's sequence and never assigns or renames an identity. A track id is never treated as a person.

Each candidate wraps its own representation behind this contract. **No feature concatenation or head reuse across models:** their inputs mean different things even where the shapes could be made to match.

## 6. The three candidates

| candidate | state | what must happen first |
|---|---|---|
| **A. existing checkpoint** | baseline; adapter built, disabled; safe loader; pre-registered ablation and analysis implemented | the research-use decision; an eligible singles set for the ablation; eligible doubles data for the real comparison |
| **B. JVC transfer learning** | **not feasible now** | (1) a licence; (2) the model code; (3) authorised video for both input streams; (4) MediaPipe pose; (5) eligible doubles labels. **Plan if cleared:** freeze both encoders and the cross-attention; train only a new `stroke_type` head, then optionally the last space–time block; small learning rate (for example 1e-4, head only); early stopping on validation macro-F1; select on validation matches only; record checkpoint provenance (base sha256 `5f9d4d06…`, code revision, data manifest hash, seed). |
| **C. few-shot baseline** | design only | eligible labelled support examples. **Design:** use the existing 104-feature hitter windows (the representation the project can actually produce), with a fixed encoder, the frozen existing TCN's penultimate layer (only once its use is cleared), or plain standardised window statistics. Class prototypes are the mean embedding of each class's support examples, drawn from **training matches only**, with at least k per class, stratified by match. Prediction is the nearest prototype by cosine similarity, and the model **abstains** when the best similarity falls below a threshold chosen on validation matches or the top two are within a margin. Classes without support are never predicted. This is few-shot, **not zero-shot**, and it still needs authorised data and an independent test. |

## 7. Datasets

| source | local files | video or features | vocabulary | hitter id | contact precision | independent groups | rights |
|---|---|---|---|---|---|---|---|
| FineBadminton-20K (JVC's training data) | 70 annotation files | 29 of 70 videos | 9 stroke types (JVC's); FB's `drive` agrees with ShuttleSet about 40 % of the time | none (singles; `hitter` is a court half) | hit **spans**, not contacts | singles matches | dataset no licence; video BWF → **LICENSE_BLOCKED** |
| BFMD | 7 doubles exports (and the singles corpus) | 7 doubles videos (LICENSE_BLOCKED) | 12 labels in one doubles match; `serve` includes the return | **none** | Label Studio hit frames (±1 unknown) | 6 of 7 doubles matches have consumed final-test units | **LICENSE_BLOCKED** |
| ShuttleSet / ShuttleSet22 | 208 annotation files | 41 videos fetched by yt-dlp (+1 incomplete) | ShuttleSet stroke types | singles | shot-level frames | singles matches | video **LICENSE_BLOCKED** |
| S² | 217 CSVs | **no video** | 15 labels (push/rush, block unresolved) | A–D per match | shot start/end, contact unverified | **2** | **UNRESOLVED** (no licence; BWF video) |

**Compatibility with the seven draft classes:**

- **JVC.** `Lob` ≈ lift and `Net_Shot` ≈ net_shot (by name; definitions unverified). `Serve` is a single class. `Defensive_Shot` and `Other` have no draft equivalent; they stay **unresolved**, never folded into a draft class. There is no push, block or net kill.
- **Others:** as in their audits. Push/rush, block, the return of serve and the fine-grained variants stay unresolved.

## 8. Evaluation plan (not executed)

| element | plan |
|---|---|
| events and splits | the **same** eligible doubles events and the same match-level splits for all three candidates; at least 3 independent groups; train, validation and test never share a match |
| metrics | macro-F1, per-class precision, recall and F1, confusion matrices, per-match results, intervals from a bootstrap over whole matches (`src/eval/ablation_analysis.py` for the paired comparisons), latency and memory, input-quality failure rate |
| hitter attribution | reported separately |
| thresholds | the registered values are unchanged: the opponent-masking ablation's 0.05 / 0.10 limits and its minimum sample (3 matches, 30 events per reported class, BLOCK policy) |
| limitation | with today's data no independent test exists; that is reported, never papered over |

## 9. Blockers and the evidence that resolves each

| # | blocker | evidence needed |
|---|---|---|
| 1 | JVC has no licence | a written licence from the authors covering weights and intended use |
| 2 | JVC was trained on BWF broadcast video | a rights determination on using a model trained on such footage |
| 3 | JVC publishes no model code | the authors' implementation (with its own licence) |
| 4 | the project cannot produce JVC's inputs | authorised video, plus MediaPipe 33-joint pose on it, plus span sampling around verified hits |
| 5 | no eligible doubles labels | rights-cleared footage with blind two-pass annotation and adjudication, and an approved taxonomy |
| 6 | existing checkpoint's research use unresolved | the decision recorded through the route in the BFMD review package |
| 7 | too few independent matches | at least 3 independent groups, and more for a credible test |

## 10. Changes and rollback

**No project file was changed.** Only this report was added. Rollback: delete `reports/JVC_MODEL_COMPATIBILITY_AUDIT.md`.

No regression was run, because no code changed. The previous regression contract (`s2audit22_RUN_20261026T095250`) remains valid.

Unchanged: the adapter (disabled), TRAINING_BLOCKED, INTEGRATED_DISABLED, frozen and fingerprinted files, Option B (not applied), and all rights records.
