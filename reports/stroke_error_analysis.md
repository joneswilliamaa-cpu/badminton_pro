# Stroke error analysis

**Status: NOT_ESTABLISHED.**

No error analysis exists because no 9-class model was trained. The release gate stopped at
its hard requirement (section 4): `high_serve` and `low_serve` have **zero instances in
every corpus** in this repository, so there is nothing to train and nothing whose errors
could be analysed.

This file is not a placeholder for numbers that will be filled in casually. It records what
the analysis must cover when a compliant model exists, and what is already known about the
confusions from the *rejected* checkpoint — clearly separated, because the second is not
evidence about the first.

---

## What must be analysed when a compliant model exists

Per section 14, each of these needs its own section with a confusion count, not a single
overall accuracy:

- most common confusions overall
- **serve subtype confusion** — `high_serve` / `low_serve` / `flick_serve` against each
  other. This is the one that matters most, because these three classes are the entire
  reason the current checkpoint is rejected, and because the two new ones will have the
  least training support.
- smash / drop confusion
- clear / lift confusion
- drive / net_shot confusion
- false positives, false negatives
- low-confidence cases, and how many fall below the production threshold

**Errors must not be relabelled to improve the numbers.** If the model confuses two
classes, the confusion is the finding.

## What is already known, from the REJECTED checkpoint

This is context, **not** evidence about a 9-class model. The rejected checkpoint
(`BFMD_offline_tcn.pt`, 12 classes) reports validation accuracy 0.6786 and macro-F1 0.6002
on 1,758 held-out BFMD samples. Its confusions are between a *different* set of classes and
tell you nothing about `high_serve` versus `low_serve`, which it cannot produce at all.

One observation that will carry over, because it is a property of the corpus rather than of
the model: on real footage the rejected checkpoint's most frequent output is `block` — a
class outside the production taxonomy, with 919 training instances, more than `clear` (606).
Whatever replaces it will be trained on a corpus where the approved nine are **not** the
most common events in the footage, and its error profile will reflect that.

## Why this is not reported as a pass with caveats

Section 25 requires `NOT_ESTABLISHED` rather than an estimate. An error analysis assembled
from the rejected checkpoint, or from the seven trainable classes, would describe a model
nobody is proposing to ship, under a heading that implies it describes the production
model. That is the specific confusion this gate exists to prevent.
