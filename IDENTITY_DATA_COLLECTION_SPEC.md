# IDENTITY DATA COLLECTION SPECIFICATION

Two datasets are specified here, and they must not be mixed. They answer different
questions, and conflating them is the specific error STEP 15 warns about.

| | dataset A — continuation episodes | dataset B — MOT frame-level |
|---|---|---|
| question | *"Are the old track and the new track the same physical player?"* | *"Which physical player is in this box on this frame?"* |
| unit | one candidate pair of tracks | one box on one frame |
| answers | SAME_PLAYER / DIFFERENT_PLAYER / UNCERTAIN | a persistent player id |
| feeds | the identity continuity model | IDF1 / MOTA / HOTA / ID switches |
| existing | 56 episodes (frozen) | **none — this is why MOT metrics are NOT_MEASURED** |

**Do not label "was this an ID switch?" in dataset A.** That is a question about what the
tracker did. Dataset A asks only whether two tracks are the same person; an episode where
the tracker behaved badly and an episode where it behaved well are both valid episodes and
get the same label if the answer is the same.

---

## Why more data is needed

The frozen 56-episode set is enough to diagnose, and it was: it exposed a structural
defect in the temporal model and supported a court-gated replacement that lifted
SAME_PLAYER recall from 0.00 to 1.00 on a held-out video. It is **not** enough to support
a production global-identity claim, for three measurable reasons:

1. **Only two of five videos contain a single SAME_PLAYER episode.** video1 contributes 15
   DIFFERENT and 0 SAME; video3 and video5 contribute nothing at all. A three-way
   train/validation/test split is arithmetically impossible.
2. **The frozen test has 5 positives.** One episode moves SAME_PLAYER recall by 20
   percentage points. The Wilson interval on the observed 5/5 is [0.566, 1.000].
3. **There are ZERO cross-shot episodes.** The candidate generator required both tracks to
   share a shot id, so nothing in the corpus speaks to identity across a camera cut — the
   exact regime `global_player_id` would live in.

---

## Dataset A — target: 100–200 additional continuation episodes

### Required stratification

Each cell needs enough episodes to support a per-stratum rate, so the target is **at least
8 SAME and 8 DIFFERENT per cell**, and cells that cannot reach that must be reported as
under-powered rather than quietly pooled.

| dimension | strata | why it matters here |
|---|---|---|
| court side | near / far | far-court boxes are half the height; every normalised feature behaves differently |
| uniform | similar / different between the two players | the appearance experiment cannot currently separate these — no per-player uniform annotation exists |
| gap | short (≤ 30 frames) / long (31–75) | the tracker's survival window is 30; the identity window measured out to 75 |
| transition | continuous shot / hard cut / graphic wipe / dissolve | **the gap in the current corpus.** At least 40 of the new episodes must be cross-shot |
| cause | fragmentation / occlusion / player left frame / camera zoom | the old taxonomy conflated *why a track ended* with *whether it is the same person* |
| venue | ≥ 6 distinct venues | court colour, lighting and camera position all shift |
| lighting | day / night / indoor artificial | the one unseen night clip in this project behaves differently from every other |
| format | singles / doubles | continuity is a doubles-and-clutter problem: clean singles feeds produced zero episodes |

### Required per-episode fields

```
episode_id, video_id, segment_id
old_track_id, new_track_id
old_track_end_frame, new_track_start_frame, gap_frames
shot_id_old, shot_id_new, transition_in_gap
final_label            SAME_PLAYER | DIFFERENT_PLAYER | UNCERTAIN
secondary_evidence     [] free-text tags, e.g. different_appearance
review_pass_1, review_pass_2, passes_agreed
uniform_similarity     SIMILAR | DIFFERENT | UNKNOWN     ← NEW, currently missing
court_side_old/new     NEAR | FAR | UNKNOWN              ← NEW, from validated geometry
```

`uniform_similarity` and `court_side` are new because their absence blocked two strata in
the appearance experiment, which had to report them as NOT_MEASURED.

### Review protocol

Double review at least 30% of episodes, record both passes independently, and publish the
disagreement rate. The current set double-reviewed 18 of 56 with 3 disagreements — that
rate (16.7%) is the honest measure of how hard the question is, and it should be tracked
rather than assumed to improve.

**UNCERTAIN is a real answer.** 10 of 56 are UNCERTAIN and they are excluded from
precision and recall rather than forced into a class. Keep that.

### Video-level requirement for global identity

To evaluate `global_player_id` at all, the collection must include **at least 10
independent videos, each containing at least 5 cross-shot continuation episodes**, so that
a leave-one-video-out evaluation has more than two usable folds. Below that, cross-shot
performance cannot be separated from one video's idiosyncrasies.

---

## Dataset B — MOT frame-level ground truth

This does not exist, which is why every MOT metric in the report is **NOT_MEASURED**.
IDF1, MOTA and HOTA are frame-level identity metrics and cannot be derived from
continuation episodes: an episode says two tracks are the same person, not who is in every
box on every frame.

### Annotation template

Standard MOTChallenge format, one row per box per frame:

```
frame, player_id, bbox_left, bbox_top, bbox_width, bbox_height, conf, x, y, z
```

with a project-specific sidecar carrying what MOTChallenge has no column for:

```jsonc
{
  "video_id": "...",
  "fps": 30.0,
  "resolution": [1920, 1080],
  "shot_boundaries": [ ... ],          // frame indices
  "dissolves": [ ... ],
  "players": {                          // the identity key, stable across the whole video
    "1": {"role": "player", "court_side_at_start": "NEAR", "uniform": "red"},
    "2": {"role": "player", "court_side_at_start": "FAR",  "uniform": "blue"},
    "3": {"role": "official", "note": "umpire chair"}
  },
  "occluded_frames": {"1": [ ... ]},    // annotator-marked, so occlusion is measurable
  "out_of_frame": {"2": [ ... ]}
}
```

### Scope

- **4 videos × 2 minutes at 30 fps = 14,400 annotated frames.** Chosen to cover singles and
  doubles, day and night, and at least 20 shot boundaries in total.
- Every on-court player annotated in every frame they are visible, including through
  occlusion — a box that is annotated only when the detector finds it measures the
  detector, not the tracker.
- Officials and spectators annotated with `role` so the player filter can be scored
  separately rather than contaminating IDF1.

### What it would then make measurable

IDF1 · ID Precision · ID Recall · MOTA · HOTA (if the tooling is added) · ID switches ·
fragmentation — all of which are currently reported as NOT_MEASURED, and none of which the
identity layer's promotion rests on.

---

## Sampling rules

- **Deterministic and seeded.** The current corpus was sampled by strata with a fixed seed;
  keep that so the set is reproducible.
- **Never sample by model score.** Selecting episodes the model finds interesting produces
  a set the model is already good at. Sample by the strata above and by nothing else.
- **Exclude nothing after seeing a label.** The exclusion counts
  (`GAP_OUTSIDE_WINDOW: 2485`, `DIFFERENT_SHOT: 47`) were applied by the generator before
  any label existed; that ordering is what makes them honest, and the `DIFFERENT_SHOT`
  exclusion is precisely what must be dropped for the cross-shot collection.
