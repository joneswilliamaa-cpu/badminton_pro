# Dataset attribution: the four Roboflow Universe datasets

The machine-readable record is `config/dataset_attributions.json`; the About page, the PDF
reports and NOTICE all read it. This page explains it for a person. If the two ever differ,
the JSON is the record and this page is out of date.

All four are CC BY 4.0 ([licence](https://creativecommons.org/licenses/by/4.0/),
[legal code](https://creativecommons.org/licenses/by/4.0/legalcode)). CC BY 4.0 requires,
whenever the material or an adaptation is shared: credit to the creator, a link to the
licence, and an indication of changes. It does not license trademarks or patents, and the
licence can only be as good as the uploader's own rights in the images.

## Summary

| Dataset | Creator / publisher | Version | Licence status | Third-party content | Used for |
| --- | --- | --- | --- | --- | --- |
| badminton | Roboflow workspace `my-workspace-ix0sm` | v1 (2024-10-18), exported 2025-12-15 | NEEDS_REVIEW | NEEDS_REVIEW | player, racket and shuttle detector training |
| Shuttle | Roboflow workspace `badminton-rojkf` | v2 (2023-11-07), exported 2023-12-04 | NEEDS_REVIEW | NEEDS_REVIEW | shuttle detector training |
| shuttle | Roboflow workspace `messi-z90nu` | v1 (2026-08-20), exported 2026-08-20 | NEEDS_REVIEW | **BLOCKED** | court keypoint model training |
| Badminton-Pose-Estimation-Keypoints | "Badminton movement and Pose Estimation" | v1, exported 2026-04-28 | VERIFIED | NEEDS_REVIEW | pose evaluation and research |

**Why three are NEEDS_REVIEW although each export says CC BY 4.0.** The export on disk
states CC BY 4.0 in two places (`README.dataset.txt` and the COCO `licenses` block). The
rule in the JSON is that VERIFIED also needs the live dataset page to still say so. A Roboflow
Universe search on 2026-11-10 found only the pose dataset. The other three pages were not
read, so whether they are still public and still CC BY 4.0 is unknown. A licence applies to
the copy you received, so the exports stay usable under CC BY 4.0. The NEEDS_REVIEW is about
confirming the record, not about losing the licence.

**Why the court dataset's content is BLOCKED.** `shuttle.v1i` is made of frames from five
named clips. Two of the file names contain `BWF-TV` (YONEX US Open 2026 and KFF Singapore
Badminton Open 2026). Others name an all-India ranking tournament, a Kerala state ranking
event and a Lin Dan vs Lee Chong Wei highlights video. An uploader cannot grant CC BY 4.0
rights in broadcast footage they did not own. So the dataset licence does not settle whether
the court model trained on it can be used commercially. That needs a rights decision.

**The other three hold frames whose source is not recorded.** These are numbered clips like
`00054_mp4`, and named-player clips like `Chen-Long-Back-View`. Their status stays
NEEDS_REVIEW until someone establishes where the frames came from.

## Attribution text (use exactly this wording)

1. "badminton" (v1, 2024-10-18) by Roboflow Universe workspace my-workspace-ix0sm,
   https://universe.roboflow.com/my-workspace-ix0sm/badminton-crsqf, licensed under CC BY 4.0
   (https://creativecommons.org/licenses/by/4.0/). Modified by this project: annotations
   cleaned, splits regrouped by clip, racket frames filtered, converted for RF-DETR training.
2. "Shuttle" (v2, 2023-11-07) by Roboflow Universe workspace badminton-rojkf,
   https://universe.roboflow.com/badminton-rojkf/shuttle-4sodm, licensed under CC BY 4.0
   (https://creativecommons.org/licenses/by/4.0/). Modified by this project: de-augmented,
   merged with another set's shuttle labels, converted for RF-DETR training.
3. "shuttle" (v1, 2026-08-20) by Roboflow Universe workspace messi-z90nu,
   https://universe.roboflow.com/messi-z90nu/shuttle-a3n01, licensed under CC BY 4.0
   (https://creativecommons.org/licenses/by/4.0/). Modified by this project: edge-clamped
   keypoints removed, splits regrouped by source clip.
4. "Badminton-Pose-Estimation-Keypoints" (v1) by Badminton movement and Pose Estimation,
   Roboflow Universe,
   https://universe.roboflow.com/badminton-movement-and-pose-estimation/badminton-pose-estimation-keypoints,
   licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Modified by this
   project: keypoint order canonicalised, degenerate annotations removed, splits regrouped.

The creator credit is the Roboflow workspace. Each export says only "Provided by a Roboflow
user", so no person's name is known and none is invented. If a creator asks to be credited
differently, or not at all, CC BY 4.0 section 3(a)(3) requires that request to be honoured.

## Modifications in detail

- **badminton:** schema cleaned (placeholder category dropped, ids re-indexed, zero-size
  boxes removed) by `remediate.py` into `dataset_clean/` (originals untouched); splits
  regrouped by source clip; rackets filtered to fully labelled frames (`build_racket.py`);
  converted for RF-DETR (`build_rfdetr.py`, `build_shuttle.py`).
- **Shuttle:** de-augmented from 10,750 files to one copy per source frame and merged with
  the shuttle labels of `badminton` (`build_shuttle.py`).
- **shuttle:** out-of-frame corners clamped to the image border dropped at load time;
  random-frame splits replaced by leave-one-clip-out folds (`court_dataset_full.py`).
- **Badminton-Pose-Estimation-Keypoints:** keypoints remapped to one canonical joint order,
  `num_keypoints` added, degenerate annotations dropped, splits regrouped (`remediate.py`).

## Are trained models "adaptations"?

The player, racket, shuttle and court models were trained on these datasets. Whether trained
weights are an "Adapted Material" under CC BY 4.0 is unsettled. This project attributes the
datasets wherever the models are used or shipped (About page, every PDF, NOTICE), which
satisfies the requirement if it applies. It is listed for legal review in
`reports/LICENSING_AUDIT.md`.

## Other datasets (not Roboflow; not cleared)

BFMD (no licence, BWF TV video; it trains the served contact and stroke models): BLOCKED.
Fine-Badminton (Zenodo says CC BY 4.0, but its shipped LICENSE file says CC BY-NC 4.0):
BLOCKED for commercial use. S2 Doubles (no licence): BLOCKED. ShuttleSet (MIT for the
repository; the footage is broadcast video): NEEDS_REVIEW. Drill corpus (CC BY 4.0, mostly
YouTube-derived): NEEDS_REVIEW. Details are in `config/third_party_components.json`.
