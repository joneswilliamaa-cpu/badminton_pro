# BST and LSTM: compatibility with the four-player adapter

**Report version:** 1 (2026-10-14, round 10). Companion to `EXTERNAL_STROKE_MODEL_AUDIT.md`, which holds the file-level evidence.

**Result: the BST transformer cannot be given a doubles hitter without inventing a second player. The LSTM could be, in shape, but its input scale cannot be established and its weights may not be run.**

- **BST needs two complete players in every frame.** The round-9 adapter supplies one: the hitter. Filling the second with a partner, an opponent or zeros is exactly what the adapter exists to refuse.
- **The LSTM needs one player's pose and nothing else.** That is the only external model whose input the adapter could supply without an opponent or a second player. It stays unusable for other reasons.
- **Neither has a verified accuracy figure, so they cannot be ranked on performance.**

**No model was run. Every entry below comes from reading code.**

**The comparison column is the project's own served classifier,** the one the round-9 adapter (`src/stroke_doubles/four_player_stroke_adapter.py`) was built around.

## 1. What each model expects

| | served classifier (project) | BST transformer (external) | LSTM (external) | frame classifier (external) |
|---|---|---|---|---|
| input tensors | one: `(N, 31, 104)` | four: pose `(N, 100, 2, 72)`, shuttle `(N, 100, 2)`, positions `(N, 100, 2, 2)`, length `(N)` | one: `(N, T, 26)` | one image: `(N, 128, 128, 1)` |
| window | 31 frames centred on the contact | 100 frames between two hits | 41 frames stated; variable in code | one frame |
| frame rate | 30 per second, fixed | not fixed; long clips are subsampled | not stated | none |
| players in the input | the hitter, plus 4 features of one opponent | **two, both complete**, far player first | **one** | one, as pixels |
| pose | COCO-17, relative to the player's box, with visibility | COCO-17 relative to the box corner, divided by the box diagonal; 19 bones added | 13 of COCO-17; × 15, cut to whole numbers | none |
| shuttle | required (11 features); may be missing per frame | required | not used | not used |
| court | required (court coordinates) | required (player positions) | not used | not used |
| missing data | a presence flag per group; values 0 | zeros, no flag | zeros; an all-zero frame is skipped | none |
| classes | 12 (BFMD) | 35, or 6 | 6 | 4 |
| weights | in the project; licence unresolved | **none in the repository** | in the repository; **no licence** | in the repository; no licence |
| published figure | validation macro-F1 0.600 on two singles videos | accuracy 60.1% on 35 classes (README) | none ("Good") | 93%, 91% and 84% in three places |
| figure verified | recorded by this project; not a test result | no | no | no |

## 2. What the round-9 adapter can supply, against what each needs

**The adapter builds its input from one tracker id: the hitter's own measured rows, frame by frame.** It also has the observed shuttle and the camera shot's court.

| needed by the model | the adapter has it? | BST | LSTM |
|---|---|---|---|
| the hitter's 17 keypoints per frame | yes | needed | needed (13 of them) |
| the hitter's box | yes | needed | not needed |
| the hitter's court position | yes, when the shot has a validated court | needed | not needed |
| observed shuttle positions | yes | needed | not needed |
| **a second complete player** | **no: doubles has three others, and none is "the" second player** | **needed in every frame** | not needed |
| 100 frames between two hits | no: the adapter's window is 31 frames around one contact; it does not hold the neighbouring hits | needed | not needed |
| the hitter's court side as part of the class | — | the 35-class variant predicts the side; the 6-class variant is "bottom court" only | not needed |
| the scale the weights were trained on | — | known from code | **not established** |

### 2.1 BST: the second player

**This is the round-9 opponent question again, and much larger.** The served classifier gives one opponent 4 of 104 features. BST gives the second player half of the pose input, one of its three internal streams, and a share of the final decision.

| way to fill the second player | verdict |
|---|---|
| the partner | another player's pose in the model's input; forbidden |
| one of the two opponents | an invented choice between two people |
| the two largest boxes, as the external pipeline does | truncates four players to two; forbidden |
| zeros | not a form the model was trained on: its own preprocessing zeroes **both** players or neither |

**None is acceptable, so BST has no valid doubles input.** This does not depend on weights or permission.

**The 6-class "bottom court" variant adds a second problem.** A hitter on the far half would have to be flipped to look like a near player. That is a fabricated input.

### 2.2 LSTM: the shape fits, the scale is unknown

**What fits:**

- one player, so the hitter's own track is the whole input;
- no opponent, no partner, no shuttle and no court in the input, so nothing has to be masked;
- 13 keypoints that are a subset of the project's 17, in the same order.

**What does not:**

| issue | why it blocks |
|---|---|
| **permission** | no licence covers the weights; the training footage is broadcast matches |
| **input scale** | training divides by the data's largest value and prediction does not; one path feeds pixels, another feeds box-relative values. The adapter cannot build an input it can call correct |
| **gaps** | the external pipeline drops frames with no keypoints, closing the gap in time. The adapter keeps a missing frame as a missing frame. The two are different inputs |
| **window** | "41 frames" in the README, variable in code; the weights' own expectation is not established |
| **classes** | six broad groups in which serves and plain drops sit inside `net`; not mappable to the project's nine |

**So the LSTM's representation is unvalidated in the sense the adapter already enforces:** an event would be rejected, not classified.

## 3. BST against LSTM

| | BST transformer | LSTM |
|---|---|---|
| information used | two players, shuttle, court positions | one player's pose |
| fits a single-hitter view | **no** | **yes, in shape** |
| weights obtainable from the repository | no | yes |
| permission to run them | no (and none to assess) | no |
| input reproducible from the code | yes | **no** |
| classes | 35 or 6 | 6 |
| already in this project | yes: the same network is vendored in `src/stroke_bst` | no |
| dependencies missing here | MMPose stack, TrackNet weights, two small packages | TensorFlow, Keras, Ultralytics |
| verified accuracy | none | none |

**On performance, nothing can be said.** BST's README figure is for 35 classes on an unstated split; the LSTM has no figure. They are not comparable to each other or to the project's own number.

**On fit, they are opposites.** BST is the richer model and is structurally two-player. The LSTM is the poorer model and is structurally single-player.

## 4. What the comparison shows for the project's own design

**The opponent problem that stopped round 9 comes from the model's input, not from doubles itself.** A model whose input is the hitter alone (pose, with or without the shuttle) has nothing to mask in doubles.

**That is the design the project's earlier feasibility report already recommended:** a hitter-centred classifier trained through the governed path (`DOUBLES_STROKE_TRAINING_FEASIBILITY.md`). The LSTM is an example of the shape. It is not a source of weights.

**This is an observation about architecture. It is not a proposal to train:** training stays `TRAINING_BLOCKED`, 0 of 8 gates.
