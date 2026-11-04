# Stroke classification integration — findings and changes

Written for the engineer who asked why the dashboard shows `Block` and four `Unknown`s,
and for whoever decides what to do about the taxonomy next.

**Nothing was retrained. The threshold was not moved. `Block` was not renamed. No serve
subtype was manufactured.**

---

## 1. What the dashboard actually loads

| | |
| --- | --- |
| Checkpoint | `outputs/stroke_models/BFMD_offline_tcn.pt` |
| Size / modified | 1,248,203 B / 2026-09-18 13:24 (`saved_at` 2026-09-18T07:54:58Z) |
| Architecture | TCN, `stroke_temporal_model/1`, 303,117 parameters, hidden 128, dropout 0.3 |
| Training dataset | BFMD, `classification_mode: source_specific`, seed 20260918 |
| Selected on | validation macro-F1 |
| Validation | 1,758 samples — accuracy 0.6786, macro-F1 0.6002, weighted-F1 0.6845 |
| Classes | **12** |
| Features | 104 per frame × 31 frames = **3,224** |
| Window | 31 frames (pre 15 / contact / post 15), **offline — reads frames after the contact** |
| Confidence calibrated | **No** |
| Threshold | **0.50, supplied by the dashboard — the checkpoint declares none** |

Class vocabulary, verbatim:

```
block, clear, drive, drop, flick_serve, lift, net_kill, net_shot, press, push, serve, smash
```

The old ShuttleSet22 baselines (`random_forest`, `logistic_regression`,
`hist_gradient_boosting`) exist under `artifacts/shuttleset22/` but are loaded only by
`stroke_classification_service`, which is reached only from the hidden research route.
Neither `contact_stroke_service` nor the Contact & Stroke view imports it.

## 2. `CHECKPOINT_TAXONOMY_MISMATCH`

Confirmed, and it diverges in **both** directions.

| | |
| --- | --- |
| Approved but **not producible** | High Serve, Low Serve |
| Producible but **not approved** | Block, Net Kill, Press, Push, Serve (undifferentiated) |
| Approved and producible | Smash, Drop, Clear, Drive, Lift, Net Shot, Flick Serve — 7 of 9 |

`block` is **class index 0** with **919 training instances** — more support than `clear`
(606). It is not a mislabelled `drive`; it is a class the model was trained to predict and
does predict. Mapping it onto an approved name would put a label on screen that the model
never emitted, so it is displayed as `Block` and the mismatch is reported instead.

**This cannot be fixed by a mapping.** It needs a checkpoint trained on the approved
taxonomy. That is a training decision and is out of scope here.

## 3. High Serve / Low Serve — not possible with this checkpoint

BFMD annotates one undifferentiated `serve` (833 instances) plus `flick_serve` (85). There
is no high/low distinction anywhere in the corpus, so the classifier was never shown the
difference. `serve` is displayed as **"Serve (undifferentiated)"**, and both unavailable
names are shown with the reason rather than omitted or guessed.

## 4. Why the events were `Unknown` — two different reasons, shown as one word

The screenshot is `upload_84103b506e`. `by_status` = `{UNKNOWN_LOW_CONFIDENCE: 4,
CLASSIFIED: 3}`:

| Time | Ranked first | Raw confidence | Threshold | Reason |
| --- | --- | --- | --- | --- |
| 00:03.000 | drop | 0.6551 | 0.50 | ACCEPTED |
| 00:04.033 | drive | 0.4250 | 0.50 | BELOW_CONFIDENCE_THRESHOLD |
| 00:04.567 | net_shot | 0.6742 | 0.50 | ACCEPTED |
| 00:05.633 | block | 0.3569 | 0.50 | BELOW_CONFIDENCE_THRESHOLD |
| 00:06.133 | block | 0.8349 | 0.50 | ACCEPTED |
| 00:07.300 | block | 0.4133 | 0.50 | BELOW_CONFIDENCE_THRESHOLD |
| 00:07.933 | block | 0.3879 | 0.50 | BELOW_CONFIDENCE_THRESHOLD |

**Three of the four withheld labels are `block`** — outside the approved taxonomy anyway.
Lowering the threshold on this clip would surface more Block, not more approved strokes.

But the abstention is not the only failure mode. `upload_5f3b8c2ce1` gives
`{CLASSIFIED: 6, UNKNOWN_LOW_CONFIDENCE: 2, NO_HITTER_ASSOCIATION: 1}`, and
`upload_996d06fb8b` has four contacts at confidence **0.0** — `NO_HITTER_ASSOCIATION`, no
ranking at all, the classifier never ran. The classifier emits **five** statuses and
`display_for()` mapped every non-classified one to the single word "Unknown".

That is the defect worth fixing: a reader who cannot tell "ranked 0.43" from "never ran"
will reach for the threshold to fix something the threshold does not control.

## 5. Feature compatibility — verified, with one correction

The live builder and the checkpoint agree exactly:

| | Checkpoint | Live builder |
| --- | --- | --- |
| schema_version | `stroke_temporal_features/1` | `stroke_temporal_features/1` |
| features/frame | 104 | 104 |
| pre / post frames | 15 / 15 | 15 / 15 |
| total dimensions | 3,224 | 3,224 |
| feature names & order | — | **identical** |

Groups: pose_shape 34, pose_visibility 17, player 12, joints 16, shuttle 11, interaction 7,
opponent 4, context 3. Coordinates are court-normalised (`player.court_x`,
`shuttle.court_x`) plus pose coordinates relative to the player box. Normalisation is
per-feature standardisation held in module buffers, fitted on TRAIN only (`norm.fitted` =
1.0). **The stroke model uses no racket features** — those belong to the contact detector.
FPS is taken from the analysis (30.001 here), not assumed.

**Correction to an earlier statement of mine:** I first reported that the loader never
verified the feature domain. That was wrong. `StrokeClassifier.__init__` has always
refused a checkpoint whose `feature_names` differ from the builder's in name or order. What
was genuinely unchecked was the **schema version** and the **temporal window** — two builds
can share 104 names while changing what a name means, and the window was read from the
checkpoint and used as given.

## 6. Changes made

1. **A classification contract per event** (`stroke_display_taxonomy.classification`):
   `predicted_label, confidence, accepted, reason, reason_detail, ranked_label,
   in_approved_taxonomy, threshold, checkpoint, taxonomy_version`. Reasons are `ACCEPTED`,
   `BELOW_CONFIDENCE_THRESHOLD`, `UNSUPPORTED_CLASS`, `UNKNOWN`. Attached to the stroke
   rows, the canonical unified events, and the rally sequences — so exports and reports
   carry it too.

2. **The ranked class is kept for a withheld label** so the decision is auditable, and is
   shown in a column headed "Ranked first (not a label)". It is never placed in the Stroke
   column and is counted nowhere.

3. **A reason column on all three event tables**, with an expander explaining only the
   reasons the loaded analysis actually produced. A fixed legend naming all four would
   tell a reader that a failure mode occurred when it did not.

4. **`CHECKPOINT_TAXONOMY_MISMATCH` is stated on the page**, in both directions, with the
   remedy that is *not* available spelled out.

5. **The loader now verifies schema version and temporal window** and fails closed.

6. **13 tests** (`src/tests/test_stroke_checkpoint_integration.py`), mutation-tested
   **10/10**: threshold lowered, checkpoint swapped for the ShuttleSet22 random forest,
   path drifting to the online model, Block renamed to Drive, High Serve fabricated from
   `serve`, Low Serve fabricated from `flick_serve`, a withheld ranking promoted to a
   label, the five statuses collapsed into one reason, the domain check unwired, and the
   reason column dropped.

## 7. What was deliberately not done

- **The threshold stays at 0.50.** Moving it converts abstentions into labels, which looks
  like an improvement and is not a measurement.
- **`Block` keeps its name and stays visible.** Renaming it is forbidden and hiding it
  would make the counts on screen disagree with the counts in the export.
- **No serve subtype is manufactured.**
- **No retraining.** The checkpoint is the right model for this feature domain; it is
  trained on the wrong *taxonomy*, which is a separate decision.

## 8. One test-scope judgement worth reviewing

The brief asks for a test that fails if "Block appears in production output". Taken
literally that conflicts with two other instructions in the same brief — do not rename it,
and do not let displayed counts disagree with exported counts. What the test asserts
instead is that `Block` is **never presented as an approved class** and that its presence
**forces the mismatch verdict**. If you intended Block to be suppressed from the event
tables entirely, say so and I will change it — that is a product decision, not a technical
one.

## 9. The open decision

Seven of the nine approved names are reachable; two are not, and five unapproved classes
are. Closing that needs a checkpoint trained on the approved taxonomy — which needs BFMD
labels that distinguish high from low serve, and those do not exist in the corpus today.
Until then the honest position is the one now on screen: report what the model can say,
name what it cannot, and do not dress one up as the other.
