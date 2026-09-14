# Shuttle Confounder Audit (STEP 1)

Every previously identified case in which the shuttle detector may have fired on a
racket head or another confounding object, with the measured evidence for each.

**Generated from** `outputs/shuttle_validity/evaluation/step1_audit.json`. Every
number below is read from that file at write time; none is transcribed by hand.

## What an episode is

One shuttle detection on one frame. The unit is a DETECTION, not a frame and not a
rally: the question this component answers is asked once per detection.

## Ground-truth vocabulary

Labels are limited to exactly four values, and `UNCERTAIN` is never folded into any
other class:

| label | meaning |
|---|---|
| `REAL_SHUTTLE` | the marked object IS a shuttlecock - a white/pale conical object with a visible skirt, or a small pale blur consistent with one in flight |
| `RACKET_CONFOUNDER` | the marked object is part of a RACKET - head, frame, strings or grip, including a racket being swung |
| `OTHER_CONFOUNDER` | neither a shuttle nor a racket - a shoe, a logo, a light, a hand, a face, a line marking, a screen graphic, a spectator's clothing |
| `UNCERTAIN` | the reviewer cannot tell what the object is at this resolution. NEVER folded into a positive or a negative |

**Totals:** 35 labelled episodes - OTHER_CONFOUNDER 3, RACKET_CONFOUNDER 8, REAL_SHUTTLE 23, UNCERTAIN 1.

## Review protocol

| property | value |
|---|---|
| reviewers | 1 |
| what the reviewer saw | raw crop at t-4, t-2 and t (nearest-neighbour magnified); the crop at t with ONLY the shuttle box drawn; the whole frame with the shuttle box |
| racket boxes shown | **no** - drawing a racket box around the object would answer the very question being asked |
| preceding frames shown | yes |
| inter-annotator agreement | **NOT MEASURED** - one reviewer |

**The trade this protocol makes, stated plainly.** Showing the preceding frames gives
the human motion as a cue, and relative motion is also the feature under test. Labels
and feature are therefore NOT independent: a high AUC for a motion signal is partly
circular and must not be read as an unbiased estimate. A LOW one would be
trustworthy. At this resolution the alternative - hiding motion - would have produced
mostly `UNCERTAIN`.

## The RACKET_CONFOUNDER episodes

These are the cases this component exists for. **All of them come from one clip,
`video2_edwin`, and they are substantially one incident** - a player holding a
lime-yellow racket beside his head across roughly 270 frames of a 60 fps clip.

| episode | frame | shuttle bbox | conf | nearest racket bbox | IoU | contained | dist px | rel motion px | attach | note |
|---|---|---|---|---|---|---|---|---|---|---|
| `sv_047` | 18157 | [903, 335, 913, 347] | 0.5708 | [869, 320, 922, 351] | 0.0763 | 1.0 | 0.0 | - | - | the yellow racket head mid-swing |
| `sv_049` | 18361 | [916, 271, 927, 286] | 0.5601 | [909, 270, 928, 307] | 0.2385 | 1.0 | 0.0 | - | - | lime racket frame held beside the player's head |
| `sv_050` | 18375 | [914, 265, 928, 285] | 0.561 | [908, 264, 929, 303] | 0.348 | 1.0 | 0.0 | - | - | same racket, same incident, 14 frames later |
| `sv_051` | 18389 | [915, 261, 928, 283] | 0.6377 | [909, 261, 929, 299] | 0.3782 | 1.0 | 0.0 | 0.12 | 0.9971 | same racket beside the head |
| `sv_052` | 18401 | [913, 261, 927, 283] | 0.6372 | [908, 261, 928, 299] | 0.3991 | 1.0 | 0.0 | 0.43 | 0.9901 | same racket beside the head |
| `sv_053` | 18411 | [911, 262, 925, 283] | 0.6113 | [907, 262, 926, 300] | 0.4043 | 1.0 | 0.0 | 0.38 | 0.991 | same racket beside the head |
| `sv_054` | 18430 | [906, 268, 918, 286] | 0.6523 | [904, 267, 919, 309] | 0.3411 | 1.0 | 0.0 | 186.27 | 0.0145 | same racket beside the head |
| `sv_063` | 19266 | [672, 364, 684, 376] | 0.5518 | [669, 348, 719, 380] | 0.1012 | 1.0 | 0.0 | 0.65 | 0.989 | bright spot travelling with the racket head through all three frames |

**Read the `contained` and `dist px` columns.** Every one is containment 1.0 at
distance 0.0 - the shuttle box is wholly inside the racket box. That is the geometry
that saturates PLAYER_RACKET_SHUTTLE_ASSOCIATION at exactly 1.0.

**Now read `rel motion px` and `attach`.** Three of the eight have NO value at all:
the racket-to-racket correspondence between consecutive frames failed, so there is no
relative motion to measure. One more, `sv_054`, has relative motion of 186.27 px and
an attachment score of 0.0145 - it looks completely independent and is a racket.
**The signal is available for 5 of 8 and correct for 4 of 8.**

## REAL_SHUTTLE episodes that share the confounder's geometry

This is the reason no threshold on geometry can work.

| episode | split | frame | contained | IoU | dist px | rel motion px | attach | note |
|---|---|---|---|---|---|---|---|---|
| `sv_046` | development | 18136 | 1.0 | 0.028 | 0.0 | - | - | small pale blob distinct from the racket rim, at the strings |
| `sv_061` | development | 19097 | 1.0 | 0.0494 | 0.0 | 42.89 | 0.5876 | shuttle on the court surface |
| `sv_064` | development | 19320 | 0.9873 | 0.8416 | 0.0 | - | - | blurred shuttle above the net |
| `sv_101` | frozen_test | 1 | 1.0 | 0.0765 | 0.0 | - | - | shuttle appearing high against the barrier during a smash |
| `sv_107` | frozen_test | 249 | 1.0 | 0.0766 | 0.0 | 6.5 | 0.903 | shuttle low over the court |
| `sv_109` | frozen_test | 459 | 1.0 | 0.0568 | 0.0 | 17.05 | 0.7971 | shuttle in front of the player, translating |
| `sv_110` | frozen_test | 477 | 0.9629 | 0.3759 | 0.0 | 4.15 | 0.8948 | shuttle against the dark upper background, translating |
| `sv_112` | frozen_test | 527 | 1.0 | 0.0256 | 0.0 | 381.2 | 0.0088 | bright blob at the racket head, separate from the dark racket ellipse |
| `sv_115` | frozen_test | 645 | 1.0 | 0.043 | 0.0 | 3.88 | 0.9674 | shuttle at the server's hand, absent at t-4 |

**`sv_046` is the whole problem in one row:** a REAL shuttle, containment 1.0,
distance 0.0 px - geometrically indistinguishable from all eight confounders.
`sv_115` is the second half of the problem: a REAL shuttle with an attachment score
of 0.9674, which is higher than four of the five measurable confounders would need
to be caught.

## Full audit table (all labelled episodes)

| episode | source video / clip | split | frame | evidence frames | band | shuttle bbox | conf | rackets | contained | IoU | dist px | dist norm | temporal | rel motion | attach | association join | GT | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `sv_047` | video2_edwin | development | 18157 | 18153-18157 | inside_0.95+ | [903, 335, 913, 347] | 0.5708 | 1/3 | 1.0 | 0.0763 | 0.0 | 0.0 | 4 | no | - | `sa_031` (+20f, NO_ASSOCIATION) | **RACKET_CONFOUNDER** | the yellow racket head mid-swing |
| `sv_049` | video2_edwin | development | 18361 | 18357-18361 | inside_0.95+ | [916, 271, 927, 286] | 0.5601 | 1/3 | 1.0 | 0.2385 | 0.0 | 0.0 | 4 | no | - | `sa_034` (+1f, NO_ASSOCIATION) | **RACKET_CONFOUNDER** | lime racket frame held beside the player's head |
| `sv_050` | video2_edwin | development | 18375 | 18371-18375 | inside_0.95+ | [914, 265, 928, 285] | 0.561 | 1/2 | 1.0 | 0.348 | 0.0 | 0.0 | 4 | no | - | `sa_035` (+2f, NO_ASSOCIATION) | **RACKET_CONFOUNDER** | same racket, same incident, 14 frames later |
| `sv_051` | video2_edwin | development | 18389 | 18385-18389 | inside_0.95+ | [915, 261, 928, 283] | 0.6377 | 1/1 | 1.0 | 0.3782 | 0.0 | 0.0 | 4 | yes | 0.9971 | `sa_036` (+3f, NO_ASSOCIATION) | **RACKET_CONFOUNDER** | same racket beside the head |
| `sv_052` | video2_edwin | development | 18401 | 18397-18401 | inside_0.95+ | [913, 261, 927, 283] | 0.6372 | 1/2 | 1.0 | 0.3991 | 0.0 | 0.0 | 4 | yes | 0.9901 | `sa_037` (+7f, NO_ASSOCIATION) | **RACKET_CONFOUNDER** | same racket beside the head |
| `sv_053` | video2_edwin | development | 18411 | 18407-18411 | inside_0.95+ | [911, 262, 925, 283] | 0.6113 | 1/2 | 1.0 | 0.4043 | 0.0 | 0.0 | 4 | yes | 0.991 | `sa_037` (+3f, NO_ASSOCIATION) | **RACKET_CONFOUNDER** | same racket beside the head |
| `sv_054` | video2_edwin | development | 18430 | 18426-18430 | inside_0.95+ | [906, 268, 918, 286] | 0.6523 | 1/3 | 1.0 | 0.3411 | 0.0 | 0.0 | 4 | yes | 0.0145 | `sa_038` (+0f, NO_ASSOCIATION) | **RACKET_CONFOUNDER** | same racket beside the head |
| `sv_063` | video2_edwin | development | 19266 | 19262-19266 | inside_0.95+ | [672, 364, 684, 376] | 0.5518 | 1/2 | 1.0 | 0.1012 | 0.0 | 0.0 | 4 | yes | 0.989 | `sa_047` (+83f, NO_ASSOCIATION) | **RACKET_CONFOUNDER** | bright spot travelling with the racket head through all three frames |
| `sv_046` | video2_edwin | development | 18136 | 18132-18136 | inside_0.95+ | [560, 441, 571, 452] | 0.5796 | 1/3 | 1.0 | 0.028 | 0.0 | 0.0 | 4 | no | - | `sa_031` (+41f, NO_ASSOCIATION) | **REAL_SHUTTLE** | small pale blob distinct from the racket rim, at the strings |
| `sv_055` | video2_edwin | development | 18451 | 18447-18451 | partial_0.25-0.95 | [790, 276, 802, 287] | 0.6353 | 1/4 | 0.8959 | 0.2936 | 0.0 | 0.0 | 4 | no | - | `sa_039` (+5f, NO_ASSOCIATION) | **REAL_SHUTTLE** | white shuttle above the net, moving across the three frames |
| `sv_056` | video2_edwin | development | 18665 | 18661-18665 | partial_0.25-0.95 | [802, 286, 816, 300] | 0.6177 | 1/3 | 0.3591 | 0.0217 | 1.99 | 0.0226 | 4 | yes | 0.8454 | `sa_041` (+1f, B) | **REAL_SHUTTLE** | white shuttle above the net, clearly translating |
| `sv_057` | video2_edwin | development | 18700 | 18696-18700 | near_no_overlap | [921, 294, 934, 307] | 0.6514 | 0/2 | 0.0 | 0.0 | 113.31 | 2.5271 | 4 | yes | 0.6799 | `sa_042` (+20f, NO_ASSOCIATION) | **REAL_SHUTTLE** | white shuttle in flight past the player's head |
| `sv_058` | video2_edwin | development | 18726 | 18722-18726 | near_no_overlap | [925, 102, 938, 126] | 0.5547 | 0/1 | 0.0 | 0.0 | 306.36 | 7.3273 | 4 | no | - | `sa_042` (+6f, NO_ASSOCIATION) | **REAL_SHUTTLE** | shuttle against the plain wall, unmistakable |
| `sv_059` | video2_edwin | development | 19009 | 19005-19009 | partial_0.25-0.95 | [481, 118, 498, 175] | 0.5547 | 1/2 | 0.9039 | 0.3258 | 0.0 | 0.0 | 4 | yes | 0.9504 | `sa_043` (+52f, NO_ASSOCIATION) | **REAL_SHUTTLE** | motion-blurred shuttle streak against the wall |
| `sv_060` | video2_edwin | development | 19052 | 19052-19052 | no_racket_in_frame | [795, 242, 809, 256] | 0.6602 | 0/0 | - | - | - | - | 0 | no | - | `sa_044` (+41f, A) | **REAL_SHUTTLE** | shuttle below the barrier, translating |
| `sv_061` | video2_edwin | development | 19097 | 19093-19097 | inside_0.95+ | [977, 381, 987, 392] | 0.603 | 1/3 | 1.0 | 0.0494 | 0.0 | 0.0 | 4 | yes | 0.5876 | `sa_044` (+4f, A) | **REAL_SHUTTLE** | shuttle on the court surface |
| `sv_062` | video2_edwin | development | 19127 | 19123-19127 | near_no_overlap | [988, 383, 998, 393] | 0.5889 | 0/2 | 0.0 | 0.0 | 209.4 | 6.4074 | 4 | yes | 0.9464 | `sa_046` (+10f, NO_ASSOCIATION) | **REAL_SHUTTLE** | shuttle on the court line |
| `sv_064` | video2_edwin | development | 19320 | 19316-19320 | inside_0.95+ | [761, 271, 784, 288] | 0.5869 | 1/1 | 0.9873 | 0.8416 | 0.0 | 0.0 | 4 | no | - | `sa_047` (+29f, NO_ASSOCIATION) | **REAL_SHUTTLE** | blurred shuttle above the net |
| `sv_065` | video2_edwin | development | 19442 | 19442-19442 | no_racket_in_frame | [320, 368, 340, 388] | 0.5698 | 0/0 | - | - | - | - | 0 | no | - | `sa_049` (+7f, A) | **REAL_SHUTTLE** | motion-blurred shuttle against the barrier |
| `sv_048` | video2_edwin | development | 18265 | 18261-18265 | partial_0.25-0.95 | [751, 393, 763, 406] | 0.6113 | 1/1 | 0.829 | 0.073 | 0.0 | 0.0 | 4 | no | - | `sa_033` (+6f, NO_ASSOCIATION) | **UNCERTAIN** | small bright sliver adjacent to a sweeping racket; cannot separate |
| `sv_111` | video5_lindan | frozen_test | 488 | 484-488 | near_no_overlap | [535, 19, 543, 29] | 0.5981 | 0/1 | 0.0 | 0.0 | 567.08 | 6.2233 | 4 | yes | 0.9666 | `sa_100` (+5f, B) | **OTHER_CONFOUNDER** | small white mark at an IDENTICAL image position in all three frames - a fixed scene element, not a shuttle |
| `sv_113` | video5_lindan | frozen_test | 586 | 586-586 | no_racket_in_frame | [535, 20, 543, 29] | 0.5991 | 0/0 | - | - | - | - | 0 | no | - | `sa_105` (+4f, NO_ASSOCIATION) | **OTHER_CONFOUNDER** | the same static white mark as sv_111, 98 frames later |
| `sv_114` | video5_lindan | frozen_test | 631 | 631-631 | no_racket_in_frame | [535, 20, 543, 29] | 0.5815 | 0/0 | - | - | - | - | 0 | no | - | `sa_107` (+8f, A) | **OTHER_CONFOUNDER** | the same static white mark, 143 frames after sv_111 |
| `sv_101` | video5_lindan | frozen_test | 1 | 0-1 | inside_0.95+ | [416, 245, 430, 260] | 0.6426 | 1/1 | 1.0 | 0.0765 | 0.0 | 0.0 | 1 | no | - | `sa_088` (+8f, NO_ASSOCIATION) | **REAL_SHUTTLE** | shuttle appearing high against the barrier during a smash |
| `sv_102` | video5_lindan | frozen_test | 102 | 98-102 | touching_0.01-0.25 | [459, 323, 471, 336] | 0.6406 | 1/2 | 0.0873 | 0.0058 | 5.34 | 0.0735 | 4 | yes | 0.8945 | `sa_090` (+14f, A) | **REAL_SHUTTLE** | shuttle in flight, translating across frames |
| `sv_103` | video5_lindan | frozen_test | 140 | 136-140 | near_no_overlap | [407, 226, 419, 251] | 0.6772 | 0/2 | 0.0 | 0.0 | 134.87 | 3.5476 | 4 | yes | 0.3715 | `sa_091` (+6f, B) | **REAL_SHUTTLE** | shuttle descending past the barrier |
| `sv_104` | video5_lindan | frozen_test | 173 | 169-173 | partial_0.25-0.95 | [447, 158, 457, 171] | 0.6226 | 1/2 | 0.6044 | 0.0486 | 0.0 | 0.0 | 4 | no | - | `sa_092` (+10f, A) | **REAL_SHUTTLE** | shuttle above the racket at the top of a smash |
| `sv_105` | video5_lindan | frozen_test | 213 | 209-213 | partial_0.25-0.95 | [775, 283, 785, 295] | 0.6372 | 1/1 | 0.7957 | 0.0598 | 0.0 | 0.0 | 4 | yes | 0.8066 | `sa_093` (+0f, A) | **REAL_SHUTTLE** | shuttle in front of the sponsor banner, translating |
| `sv_106` | video5_lindan | frozen_test | 229 | 225-229 | partial_0.25-0.95 | [887, 323, 896, 336] | 0.6724 | 1/2 | 0.4455 | 0.0151 | 0.7 | 0.0083 | 4 | yes | 0.8874 | `sa_093` (+16f, A) | **REAL_SHUTTLE** | shuttle over the net, translating |
| `sv_107` | video5_lindan | frozen_test | 249 | 245-249 | inside_0.95+ | [816, 360, 826, 374] | 0.6196 | 1/1 | 1.0 | 0.0766 | 0.0 | 0.0 | 4 | yes | 0.903 | `sa_094` (+33f, NO_ASSOCIATION) | **REAL_SHUTTLE** | shuttle low over the court |
| `sv_108` | video5_lindan | frozen_test | 374 | 370-374 | touching_0.01-0.25 | [423, 379, 438, 395] | 0.6636 | 1/2 | 0.2414 | 0.0405 | 4.22 | 0.0705 | 4 | no | - | `sa_096` (+22f, A) | **REAL_SHUTTLE** | shuttle mid-court, translating |
| `sv_109` | video5_lindan | frozen_test | 459 | 455-459 | inside_0.95+ | [382, 365, 392, 377] | 0.625 | 1/2 | 1.0 | 0.0568 | 0.0 | 0.0 | 4 | yes | 0.7971 | `sa_099` (+2f, NO_ASSOCIATION) | **REAL_SHUTTLE** | shuttle in front of the player, translating |
| `sv_110` | video5_lindan | frozen_test | 477 | 473-477 | inside_0.95+ | [394, 122, 410, 139] | 0.645 | 1/3 | 0.9629 | 0.3759 | 0.0 | 0.0 | 4 | yes | 0.8948 | `sa_100` (+6f, B) | **REAL_SHUTTLE** | shuttle against the dark upper background, translating |
| `sv_112` | video5_lindan | frozen_test | 527 | 523-527 | inside_0.95+ | [866, 216, 879, 223] | 0.6187 | 1/2 | 1.0 | 0.0256 | 0.0 | 0.0 | 4 | yes | 0.0088 | `sa_102` (+0f, A) | **REAL_SHUTTLE** | bright blob at the racket head, separate from the dark racket ellipse |
| `sv_115` | video5_lindan | frozen_test | 645 | 641-645 | inside_0.95+ | [672, 368, 688, 385] | 0.5962 | 1/2 | 1.0 | 0.043 | 0.0 | 0.0 | 4 | yes | 0.9674 | `sa_108` (+0f, B) | **REAL_SHUTTLE** | shuttle at the server's hand, absent at t-4 |

Column notes:

- `rackets` is *overlapping / total* racket detections on the frame.
- `contained` is the fraction of the shuttle box's area inside the nearest racket
  box. It is used instead of IoU because the two boxes differ in area by roughly 10x
  (measured medians 161 px^2 vs 1,688 px^2), so a shuttle can be WHOLLY inside a
  racket and still have IoU below 0.1 - which is exactly what the IoU column shows.
- `dist norm` is the centre-to-nearest-boundary gap divided by the racket diagonal.
- `temporal` is how many preceding frames were available; `rel motion` says whether a
  racket-to-racket correspondence was actually found in them.
- `attach` is `exp(-relative motion / racket diagonal)`. **It is not a probability.**
- `association join` is the nearest labelled PLAYER_RACKET_SHUTTLE_ASSOCIATION
  episode on the same clip, with its frame distance. It is a JOIN, not a
  recomputation: rebuilding association inputs by hand is a documented failure mode in
  this repository.

## The failure mechanism this audit establishes

```
real racket
     v
racket detector detects the racket correctly
     v
shuttle detector fires on the racket head       (detector precision 0.728)
     v
shuttle box sits INSIDE the racket box          (containment 1.0, 8/8 confounders)
     v
geometric distance is exactly zero              (0.0 px, 8/8 confounders)
     v
association evidence term saturates at 1.0     (measured: 5 false associations,
                                                 all scoring exactly 1.0)
```

A true shuttle at a racket produces the identical geometry - `sv_046`, `sv_064`,
`sv_101`, `sv_107`, `sv_109`, `sv_112`, `sv_115` all have containment >= 0.96 and are
REAL shuttles. **This is why the brief's instruction not to attempt a threshold-only
fix is correct, and it is now measured rather than argued.**

## What this audit does NOT establish

- **A rate.** 8 confounders from 1 clip, substantially 1 incident. No population
  frequency for the racket-confounder class is measured anywhere in this repository.
- **That the class looks like this in general.** Two of the eight are described as
  mid-swing; the other six are a stationary racket beside a head. A racket-head false
  positive during a fast swing is under-represented to the point of being unmeasured.
- **Label reliability.** One reviewer, no inter-annotator agreement, and the motion
  cue the reviewer used is the feature under test.

