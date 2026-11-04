# Contact model compatibility analysis

**For:** engineers and the project owner.

**Finding, on development data and on held-out windows read before:**

- **The court is the main cause of the served contact model's live shortfall.** Neither the shuttle source nor pose is.
- **On the same frames**, replacing production's court with the annotated court raises recall from **0.59 to 0.89**. Swapping RF-DETR for TrackNet shuttle adds about **5 points**, and swapping live pose for annotation pose adds about **0**.
- **Production's court path is at fault.** It takes the first valid-flagged homography, never validated. It disagrees in orientation with the annotated court on **24 %** of held-out windows.
- **An isolated per-shot court policy** recovers most of the gap on those windows: 0.876, against 0.888 with the annotated court.

**None of this is a performance claim.** The data was read before, or is development data; the court policy was designed after seeing these windows; and the windows are short spans, not whole videos. **It is a diagnosis, plus a candidate fix for the pre-registered evaluation.**

**Scripts:**

- `contact_model_compatibility.py`
- `contact_evidence_decomposition.py`
- `contact_court_policy_diagnostics.py`

**Outputs:** `outputs/contact_stroke/compatibility/`.

**Data:**

- the BFMD singles windows (Phase 5E live perception) of the detector's **held-out** videos: 2 validation, 1 test, 1 "unseen". 367–374 windows, about 3,127 human contacts, read by earlier studies;
- the BFMD doubles **DEVELOPMENT** rallies: 21 new plus 5 DEV, 188 contacts;
- consumed final-test units read: **0**.

**Methods:**

- **Warm-up exclusion:** contacts within 60 frames of a window's cold start are excluded.
- **Scoring:** event matching at ±5 frames, inside exhaustive rally intervals.

## 1. TrackNet vs RF-DETR, frame by frame (121,489 frames)

| measure | TrackNet (training evidence) | RF-DETR (served evidence) |
|---|---|---|
| frames with a shuttle | **0.829** | 0.693 |
| shuttle within ±2 frames of a human contact | **0.9997** (3,148 / 3,149) | 0.943 (2,969 / 3,149) |
| frame-to-frame jitter (2nd difference, median / p90) | 3.2 / 17.0 px | 2.5 / 26.7 px |

**Where both have a shuttle** (78,044 frames):

- position difference median **7.4 px**, p90 149 px (a minority of frames where the two sources track different objects);
- **temporal displacement:** for 65,426 RF-DETR detections the best-matching TrackNet point is in the **same** frame; 2,294 sit 1 frame off and about 790 sit 2–3 frames off;
- **15,697 (22 %) RF-DETR detections have no TrackNet point** within 12 px and ±3 frames: candidate false shuttles, or TrackNet misses;
- **duplicates:** none possible. RF-DETR keeps the best single detection per frame (`keep_best_only`), as TrackNet does.

## 2. Which evidence explains the shortfall: an 8-arm decomposition

**Same windows, same frames, the served detector unchanged.** Each evidence source is either live (production) or annotation (training):

| court | shuttle | pose | recall [95 %] | precision | false contacts / min |
|---|---|---|---|---|---|
| live | RF-DETR | ViTPose | **0.588** [0.571, 0.605] | 0.758 | 11.7 |
| live | RF-DETR | annotation | 0.591 | 0.764 | 11.4 |
| live | TrackNet | ViTPose | 0.634 | 0.764 | 12.2 |
| live | TrackNet | annotation | 0.635 | 0.769 | 11.9 |
| **annotation** | RF-DETR | ViTPose | **0.891** [0.879, 0.901] | **0.906** | **5.7** |
| annotation | RF-DETR | annotation | 0.891 | 0.923 | 4.6 |
| annotation | TrackNet | ViTPose | 0.948 | 0.933 | 4.3 |
| annotation | TrackNet | annotation | **0.948** [0.939, 0.955] | **0.950** | 3.1 |

**What each source contributes:**

- **Court, live to annotation: about +30 points of recall and +15 of precision.** False contacts per minute halve.
- **Shuttle, RF-DETR to TrackNet: about +5 points of recall** with the live court, and about +6 with the annotated court.
- **Pose, live to annotation: within ±1 point.**
- **The bottom row is the model's training evidence.** It reproduces its documented annotation-evidence quality (recall 0.931, precision 0.948 on the unseen video).

**So the training–inference mismatch the brief identified is real but secondary.** The dominant mismatch is the court frame the features are projected through.

## 3. Why the live court fails

**Orientation agreement** between each court and the annotated one, measured as the correlation of court y over the same image points (players' foot positions):

| court | windows | median correlation | windows with **negative** correlation (flipped or degenerate) |
|---|---|---|---|
| production first-valid | 367 | 0.9999 | **23.7 %** |
| per-shot consensus (§4) | 366 | 1.0 | **0.8 %** |

**Traced on one development doubles rally** (`CONTACT_TRACKER_WARMUP_EVALUATION.md` §3):

- the first valid-flagged court came from the camera shot **before** a cut, a replay;
- its quad was degenerate: (674,453) (670,444) (825,768) (651,407);
- with it, the detector found **1** contact; with the scored shot's court it found **4**.

**Candidate courts the per-shot policy rejected** on the singles windows (every third valid frame examined):

| reason | count |
|---|---|
| too small | 288 |
| mirrored | 284 |
| non-convex | 233 |
| **flipped** (far baseline below the near one) | 184 |
| perspective-inverted | 67 |
| non-finite | 2 |

Production would have used any of these if it happened to be first.

## 4. The candidate fix, isolated: `court_policy.shot_consensus`

**What the policy does** (`src/contact_events/court_policy.py`, `court_policy/1`):

- takes candidate quads only from the camera shot being scored;
- rejects non-finite, non-convex, too-small (< 5 % of the frame), flipped, mirrored and perspective-inverted quads;
- takes the coordinate-wise median of the survivors;
- **declines** (no court) rather than guessing.

The thresholds were declared once and **not tuned**. But the rule set was **designed after** the decomposition revealed flipped courts on these same windows, so the singles numbers below are in-sample for the design.

| data | court | recall [95 %] | precision | false contacts / min | declined |
|---|---|---|---|---|---|
| singles held-out windows (374) | production first-valid | 0.584 [0.567, 0.601] | 0.758 | 11.6 | 7 |
| | **shot consensus** | **0.876** [0.864, 0.887] | **0.877** | **7.7** | 8 |
| | annotated (reference) | 0.888 [0.877, 0.899] | 0.907 | 5.7 | 0 |
| doubles development (26 rallies, 188 contacts) | production first-valid | 0.617 (116/188) [0.546, 0.684] | 0.795 | 10.6 | 0 |
| | **shot consensus** | **0.718** (135/188) [0.650, 0.778] | 0.813 | 10.9 | 0 |

**On doubles, 6 of 26 rallies change; the rest are identical.** The largest changes:

- one rally goes from 0 of 9 contacts to 6 of 9;
- another from 1 of 12 to 9 of 12.

**Read this as:** the failure is real and large, and a principled court rule addresses most of it **on this data**. Its effect on new footage, on whole videos and on non-broadcast camera set-ups is **unknown** until the pre-registered evaluation. It is not enabled anywhere: the trial path uses it and records `court_policy` in every result.

## 5. Contact-score distributions

**Detector score at human contacts** (max within ±5 frames) vs **non-contact frames** (≥ 15 frames from any labelled event), production evidence:

| data | at contacts p10 / p50 / p90 | at non-contact frames p50 / p90 | frame AUROC | non-contact frames ≥ 0.80 |
|---|---|---|---|---|
| singles held-out windows, live court | 0.009 / 0.958 / 1.000 | 0.0003 / 0.086 | 0.903 | — |
| same, TrackNet shuttle | 0.013 / 0.991 / 1.000 | 0.0003 / 0.074 | 0.906 | — |
| doubles development rallies, live court | 0.075 / 0.903 / 0.994 | 0.0 / 0.177 | 0.954 | 0.6 % |

**The scores are bimodal.** Most contacts score near 1, and the misses score near 0; there is little near the 0.80 threshold. A threshold change would move few events. The misses are evidence failures, chiefly the court, not borderline calls.

## 6. Cuts, tracker initialisation, and evidence availability

**Camera cuts and tracker initialisation:**

- Contacts with a camera cut in the window are found **26 %** of the time, against 69 % without (singles, 386 contacts; `SHUTTLE_CONTACT_COVERAGE_DIAGNOSTICS.md`).
- Within 30–59 frames of a cold start, recall is 0.52, against about 0.70 after 60 frames.
- The warm-up sweep shows that **what crosses a cut is the court choice**, more than the tracker state (`CONTACT_TRACKER_WARMUP_EVALUATION.md`).

**Racket, wrist and pose evidence at contacts:**

- **a racket box in the frame** within ±1 frame of the contact on 97–100 % of contacts (singles 0.987, new doubles 1.0, DEV doubles 0.969);
- **a measurable racket–shuttle geometry**, which also needs a shuttle at the contact, on 87 % of singles and 74 % of new-doubles contacts;
- **a visible wrist** on 99–100 % of contacts;
- **in the v2 builder dry run**, the racket-to-shuttle distance is missing on about 50 % of window frames. Those frames lack either the racket or the shuttle.

**Evidence availability is therefore not what separates detected from missed contacts. The court is** (§2).

## 7. What changes in the plan

**The court policy becomes experiment E0** in `CONTACT_INFERENCE_HARDENING_DESIGN.md`:

- production court vs shot-consensus court, everything else unchanged;
- evaluated **first**, under plan v1, on new consented footage.

**The other experiments** (E1 training on live evidence, E2 to E5) are re-ordered behind it. With the court fixed, the remaining live gap on these windows is 0.876 against 0.948: about 5–6 points attributable to the shuttle source, which E1 targets.
