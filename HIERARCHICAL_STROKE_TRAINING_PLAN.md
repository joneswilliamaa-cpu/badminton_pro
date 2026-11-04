# Hierarchical stroke — training plan

**Not executed. No model trained.**

## Order, and why

**1. Non-serve stroke classifier first.** It is the largest, best-covered and most
independent piece: 8,706 examples, six classes, all present in all 12 matches, needing no
serve evidence whatsoever. It also validates the feature pipeline end to end on the new
schema before any harder question is asked of it.

**2. Stroke family classifier second.** Same features, binary target, 1:11.3 imbalance to
handle. Running it after the non-serve model means any feature-pipeline defect has already
been found.

**3. Serve subtype classifier last.** It is blocked on annotation regardless, and it is the
only model whose errors cannot be caught by the others.

Both 1 and 2 are **blocked on licence today**, not on data.

## Inputs

Keep the existing 31-frame window as the production interface: 15 before contact, contact,
15 after; 104 features per frame; `stroke_temporal_features/1`.

Two input modes to evaluate, benchmarked on the target hardware rather than argued about:

- **MODE A** — structured temporal features (the existing 104-dim domain). The default,
  because it is what the live pipeline already produces.
- **MODE B** — pose/skeleton temporal features.
- **MODE C** — RGB temporal, optional. Costs the most VRAM and is the least comparable to
  the current pipeline.

Selection must use measured accuracy, macro F1, latency, VRAM, throughput and model size —
not theoretical performance.

## Splitting

MATCH level, always. TRAIN / VALIDATION / TEST / UNSEEN, zero match overlap on all pairs.

**Player overlap must be reported alongside every result.** With Shi Yu Qi in 7 of 12
matches, no split is player-disjoint, and the write-up must say so rather than let a reader
assume otherwise.

## Balancing

Establish the raw distribution first; nothing is rebalanced by default. If balancing is
applied, record the strategy in the training manifest. **Never balance validation or test.**

## Checkpoint selection

Validation only. The test split is opened exactly once, after training is frozen.

## What must be recorded per model

Checkpoint + SHA256, dataset version and hash, class mapping, training seed, training
config hash, environment (python/torch/CUDA/GPU/git commit), training and validation
metrics, licence status.
