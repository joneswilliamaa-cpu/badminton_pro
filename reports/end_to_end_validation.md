# End-to-end validation — the analysis under test

Written for engineers picking up this validation. It records which stored analysis was
chosen, what it actually contains, and what it does not contain, so that every number in
`final_end_to_end_validation.md` can be traced back to one artefact.

No analysis was created for this exercise. Nothing was re-run, no model was retrained, and
no contact, stroke or rally was authored by hand.

## The analysis

| Field | Value |
| --- | --- |
| Analysis ID | `upload_5f3b8c2ce1` |
| Video path | `E:\badmitnton\outputs\uploads\c3b748e38dc38936826b72f159feb1db.mp4` |
| Video size | 328.77 MB |
| Resolution | 1920 × 1080 |
| Frame rate | 30.001 fps |
| Video duration | 1313.27 s (21 min 53 s) |
| Frames in the stored analysis | 810 |
| Footage actually analysed | ~27.0 s (810 frames at 30.001 fps) |
| Match format | **DOUBLES** (doubles-shaped frame share 0.442) |
| Players (contact attribution) | 2 court HALVES — `PLAYER_01`, `PLAYER_02`, each covering two people |
| Player tracks (movement analytics) | 13 local tracks |
| Contacts | 9 |
| Strokes with a label | 6 (3 further contacts carry no label) |
| Rallies | 4 |
| Court geometry | present in 810 / 810 frames, mean confidence 0.894, fit residual 0.027 m |

### Read the frame count before reading anything else

The video is 21 minutes long. **The stored analysis covers only the first ~27 seconds of
it.** Every count in this report and in the final report describes those 810 frames, not
the match. A reader who takes "9 contacts" as a statement about a 21-minute game will be
wrong by two orders of magnitude, and nothing in the dashboard says otherwise, because the
dashboard reports what the analysis contains.

## Why this analysis and not another

The selection walked every stored analysis and kept the first that produced contacts when
run through the real models. `upload_5f3b8c2ce1` is the only stored analysis that carries
all six things this validation needs at once:

| Requirement | Present | Evidence |
| --- | --- | --- |
| Detected contacts | yes | 9, spanning 00:04.033 – 00:26.733 |
| Classified strokes | yes | 6 labelled: Block ×4, Smash ×2 |
| Rally events | yes | 4, stroke counts 1 / 1 / 0 / 7 |
| Player tracks | yes | 13 local tracks with movement bundles |
| Court information | yes | homography present on every frame |
| Movement information | yes | distance, speed, coverage, visibility per track |

## What this analysis is not

These are properties of the artefact, not faults introduced by the validation. They are
listed because several of them change how a number on the dashboard should be read.

- **No human annotation.** There is no ground truth for this video, so the accuracy of its
  contacts, strokes and rallies is not measurable and no accuracy figure is reported
  anywhere for it. The validation figures that exist in this repository (contact recall,
  stroke accuracy, rally F1) were measured on other corpora and describe those corpora.
- **`PLAYER_01` and `PLAYER_02` are court halves, not people.** They come from the measured
  side of the net and they swap when the players change ends. No layer in this pipeline
  establishes who anyone is: `global_player_id` is null and identity scope is
  `LOCAL_TRACK`.
- **Two different player numberings exist.** Contact attribution uses `PLAYER_01` /
  `PLAYER_02` (court halves). Movement analytics uses local track indices rendered as
  "Player 1" … "Player 13". They are not the same identifiers and one cannot be mapped to
  the other.
- **No annotated render.** `annotated_video` is null, so pages that offer playback fall back
  to the uploaded file.
- **One rally has a stroke count of 0.** The longest rally (11.63 s) contains no labelled
  stroke. This is what the segmenter produced; it has not been adjusted.
- **A peak court speed of 414.53 m/s appears in the movement bundles.** It is physically
  impossible and is a measurement artefact of the movement layer, which this work did not
  change. It is reported here rather than hidden, and is listed again under known
  limitations in the final report.

## Reproducing the selection

```
.venv313\Scripts\python.exe src\tests\test_end_to_end_consistency.py
```

The module prints the analysis it selected and the counts it validated against before it
prints its results. If no stored analysis produces contacts, it says so and asserts
nothing, rather than inventing a populated result to stay green.
