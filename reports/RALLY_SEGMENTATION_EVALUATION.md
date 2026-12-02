# Rally segmentation and match events evaluation

For engineers and the project owner. Date: 2026-11-12.

**Result labels:**

- rally segmentation: **SYNTHETIC_ONLY**;
- real rally accuracy: **NOT_EVALUATED_NO_ELIGIBLE_DATA**;
- rally winner: **NOT_IMPLEMENTED**.

## 1. What the user sees, and where it comes from

The dashboard's rally block (`contact_stroke_service._rally_block`) uses one of two sources:

1. **Preferred:** rallies the pipeline's own rally layer published into the frame records. That
   layer is experimental and contact-anchored on the rule-based contact candidates. Its own
   docstring records that it found 12 of 45 contacts on its validation clip.
2. **Fallback:** `src/rally` over the contact TCN's events, used when the pipeline published none.

Which source served a page is recorded in `rally.source`. The generated records here carry no
pipeline rallies, so path 2 was measured. Path 1 applies to real analyses whenever their rally
layer published rallies, and it was **not measured**. Its contacts come from the rule-based
pipeline layer, and generated video does not give that layer meaningful input: rendered players are
detected at confidence below the tracker's new-track threshold.

## 2. Results

**Setup:**

- 20 generated rallies, 92 contacts, separated by 6 s of dead time with no shuttle.
- Ground-truth rally: first contact (serve) to the landing frame, both placed by the generator.
- Matching at temporal IoU of at least 0.5.

Record: `evaluation/results/history/rally_segmentation-20261112T040200Z-80315f.json`.

| Metric | Value |
| --- | --- |
| Rallies: truth / predicted | 20 / 20 |
| Precision / recall / F1 | 1.00 / 1.00 / 1.00 |
| Mean temporal IoU | 0.911 |
| Mean start error | 1.05 frames |
| Mean end error | 10.0 frames (≈0.33 s) |
| Shot count | **0 of 20 rallies exact**; mean error −1.8 shots |
| Contacts detected | 56 of 92 |
| Events in time order, overlapping rallies | yes, 0 |
| Rally winner | NOT_IMPLEMENTED (`winner_predicted` is always None; no layer observes a point outcome) |
| Processing | 7.0 s for 7,027 frames (≈1 ms per frame, contact + stroke + rally) |

**Rally boundaries are robust** on clean dead time. The shot count is not: every rally
under-counts because the contact detector misses about 40% of contacts (see
`SHUTTLE_TRAJECTORY_EVALUATION.md`). Rally recall is therefore capped by contact recall on any
footage with shorter gaps between rallies.

**Kalman predictions play no part:**

- the rally layer reads detector-provenance shuttle points only;
- player predictions are marked `predicted` in every record;
- the end-to-end check (`tests/test_full_validation_pipeline.py` test 03) confirms predictions
  carry no detector confidence and no pose.

## 3. Not evaluated

| Item | Why |
| --- | --- |
| Real rally boundaries, event F1, temporal IoU | no cleared annotated footage. Fine-Badminton rally annotations exist but are RESTRICTED_BROADCAST, and their presence is why the pre-existing failure `test_rally_segmentation::test_48` remains |
| Realistic between-rally footage | walking, replays and crowd shots are not represented in the generated stream |
| Match sequence reconstruction | needs point outcomes, which no layer produces. Scoreboard score changes are a separate signal (`SCOREBOARD_OCR_EVALUATION.md`) and are not proof of a rally's winner |

**Data requirement:** at least 100 rallies with annotated start, end and contacts on cleared
footage.
