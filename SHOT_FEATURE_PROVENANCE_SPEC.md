# SHOT FEATURE PROVENANCE SPEC

Every feature is reconstructable back to the observations it came from:

```
feature
  <- raw observation (frame boxes, timestamps)
    <- frame / event
      <- upstream layer
        <- source status
```

## The provenance block

| field | content |
|---|---|
| `contact_event` | the upstream status, event id, frame span and peak |
| `attribution` | the upstream status and track, and the note that its accuracy is NOT_MEASURED |
| `court` | `COURT_VALID` or `COURT_INVALID` at the event frame |
| `pose` | the pose status for the attributed track, and why it was used or not |
| `racket` | how many frames in the window carried a racket detection |
| `shuttle` | how many frames in the window carried a shuttle detection |
| `source_frame_range` | the exact `[lo, hi]` the window covered |
| `source_event_id` | the upstream event id |
| `source_track_id` | the attributed track, or null |
| `observed_frames` | every frame index that contributed, sorted |

## No hidden global state

The extractor is one instance per video. It holds a bounded deque of observations, a frame index derived from it, and a capped ordered map of events. It reads no module-level mutable state and writes none, so two instances cannot influence each other and a replay of the same input reproduces the same output.

## Reconstruction worked example

```
motion.pre_contact_speed = 214.7 pixels_per_second
  <- mean of consecutive |Δposition| / Δt over shuttle centres
  <- shuttle bboxes on the frames in observed_frames that precede peak_frame
  <- source_frame_range [lo, hi], source_event_id ce_1
  <- upstream: contact event segmentation (DISABLED / READY_FOR_MEASUREMENT)
  <- source status: CONTACT_EVENT_CANDIDATE
```

The metric half of that same feature, when present:

```
metric_value <- the same two endpoints projected through
                court.homography_image_to_court
  <- only when court.valid is true at the event frame
  <- absent entirely otherwise; the pixel value is unaffected
```

## What provenance deliberately does not do

It does not make the value correct. Tracing a number to its observations proves where it came from, not that the event it describes happened.
