# Player Identity V6: architecture

`player_identity.mode: v6` is **opt-in and candidate-only. Production stays `legacy`.**
V6 is V5.1 plus two new kinds of evidence across camera cuts:

- **jersey text**: the name or number printed on the shirt;
- **an identity embedding**: the ReID slot.

Both are supporting evidence, never ground truth, and **both ship OFF**: no provider is
approved by the owner. With both off, V6 reproduces V5.1 exactly. Test v01 checks this on the
F-V5-1 worlds, and test v20 runs the entire V5.1 suite in mode v6.

## 1. Why V6 exists

V5.1 (`PLAYER_IDENTITY_V5_1_FAILURE_ANALYSIS.md`) showed that colour, lower body, pose, court
position and tracker inertia cannot tell same-kit teammates apart after a camera cut. Every
setting traded teammate swaps against same-kit cut recovery, and none achieved both. The only
signals that *name* a person are the printed name on the back of the shirt and an embedding
trained to separate people. V6 adds both, under the governance described below.

## 2. Components

| file | role |
|---|---|
| `src/identity/player_identity_v6.py` | `CrossCutResolverV6(CrossCutResolverV51)`: jersey and embedding evidence inside V5.1's acceptance; `resolve_cross_cut` (with `v6.enabled: false` it is V5.1) |
| `src/identity/player_identity_v6_evidence.py` | providers and governance: `PersonReIDProviderV6` / `DetectorBackboneEmbedding` / `DisabledReIDV6`, `JerseyIdentityProvider` / `OllamaVLMJersey` / `EasyOCRJersey` / `DisabledJersey`, registry loading and `usable(entry, purpose)`, `normalize_name`, `name_similarity`, `jersey_consensus` |
| `src/identity/player_identity_v6_crops.py` | the keyframe pass: per raw track, real detections every `stride_frames` that are tall enough, unoccluded and sharp; it stores the shirt-region JPEG (`upper`), the whole box (`body`), quality and facing |
| `src/identity/player_identity.py` | `MODE_V6`, `DEFAULTS["v6"]`, `_check_v6`; `Obs.facing` (BACK/FRONT from the shoulders), `Obs.v6_reid`; `fork()` carries the crops |
| `src/identity/player_identity_io.py` | `add_identity_crops()`: the keyframe pass runs only for a v6 resolution with a source enabled, and an unapproved embedding model never embeds a production crop (test v19) |
| `config/player_identity_reid.yaml`, `config/player_identity_jersey.yaml` | the registries: provenance, licence, hashes, approval |
| `src/config_validation.py` | refuses `v6.evaluation_only`; refuses an enabled source whose provider is not APPROVED (with `approved_by` and `approved_at`) |

V5.1 is **preserved unchanged**. `player_identity_v5_1.py` and `player_identity_v5.py` are
not edited: V6 subclasses them. `v6_reproduction.json` shows every earlier mode, including
every V5.1 ablation arm, reproducing its stored resolutions exactly (72 comparisons).

## 3. Governance (brief sections 7–8)

```
registry entry -> usable(entry, purpose)
  APPROVED with approved_by + approved_at        -> usable for identity
  LICENCE_VERIFIED_NOT_APPROVED                  -> usable only with purpose "benchmark"
  anything else / missing / unreadable registry  -> UNAVAILABLE (with the reason)
```

- Weights are verified before use:
  - the embedding checkpoint by sha256;
  - the Ollama model by its manifest blob digest **and** its renderer (`qwen3-vl-thinking`;
    the raw prompt template is valid only for that renderer).
- Nothing is downloaded or pulled. EasyOCR runs with `download_enabled=False`.
- `v6.evaluation_only: true` lets the benchmark scripts measure candidates. Configuration
  validation refuses it, so it can never reach a pipeline run (test v02).
- The on-disk OCR cache belongs to the benchmark. A production read (purpose `identity`) is
  never written there.

## 4. Evidence flow

```
keyframes (stride 10, h >= 150 px, occlusion <= 0.10, sharpness >= 60; BACK-facing first)
  |-- upper (shirt) JPEG -> jersey provider -> read {state, name, number}
  |                         lazy: only chains of a batch with a same-kit candidate pair
  |                         <= 4 reads per chain, stop early at a unanimous consensus
  |                         -> jersey_consensus(reads) = ONE piece of evidence per chain
  |                            NOT_VISIBLE | NOT_DETECTED | LOW_QUALITY | AMBIGUOUS | MEASURED
  |                            (fuzzy clusters; >= 2 reads AND >= 66% agreement)
  `-- body JPEG -> embedding provider -> obs.v6_reid -> V5's `reid` component (one weight)
```

- **A player's printed name** (`name_of`) is learned only from trusted chains: its founding
  chain, new-player chains, and own-evidence confirmations. It is never learned from an
  exclusion, a recovery or an uncertain chain. If two different names appear on one player,
  that name evidence is `AMBIGUOUS` and unusable: a possible contamination is not evidence.
- **Jersey component** (chain vs player):
  - similarity ≥ `match_similarity` → MEASURED 1.0;
  - similarity ≤ `mismatch_similarity` → MEASURED 0.0;
  - in between → AMBIGUOUS;
  - no read → the state passes through.

  Only MEASURED values enter the score.
- **Numbers** are read, voted and reported in the chain record, but **never scored**.
  Badminton kit is mostly unnumbered, and the benchmark shows the VLM inventing numbers
  (`PLAYER_IDENTITY_V6_JERSEY.md`). Test v21 checks that a right or wrong number never changes
  identity.

## 5. Decisions (brief sections 16–23)

1. V5.1 assigns the post-cut batch globally (one-to-one, pending-if-resembles-known).
2. **If the batch has a same-kit candidate pair and a jersey provider is available**, it is
   assigned again with the jersey component in each score. Weights are dynamic: the weighted
   mean runs over MEASURED components only, so a missing read weighs nothing and is never
   evidence against a player (tests v07, v12).
3. **Jersey priority over the cross-team guard** applies only in a narrow case: a candidate
   the guard removed with shirt similarity ≥ the encoder's no-resemblance floor stays
   comparable **only** when the chain's printed name matches that candidate.
4. **Acceptance** (`_evaluate`), for a chain whose assigned player has competing same-kit
   teammates:

   | jersey evidence | result |
   |---|---|
   | the chain's name matches a **teammate** and not the assigned player | `IDENTITY_CONFLICT_JERSEY_NAMES_A_TEAMMATE` (no assignment; test v06) |
   | the name matches the assigned player and no teammate, **or** mismatches every teammate | V5.1's identity inertia and own-preference checks (the scores now include the jersey), then CONFIRMED with resolution `JERSEY` / `JERSEY_EXCLUDES_TEAMMATES` |
   | no usable consensus | V5.1's own rule unchanged (F-V5-1 protection holds: test v03) |

5. Gallery protection is V5.1's: only confirmed chains update a gallery, never exclusions,
   pending chains or the first 15 frames after a cut.
6. **"Similarity > threshold → identity" is never implemented**, for the embedding or for
   OCR. A single read is never identity.

## 6. Outputs

- The per-chain record `v51.jersey` holds: the chain name, its state, support, number, the
  assigned player's component, and each teammate's component.
- `doc["v5"]["v6"]` holds:
  - provider info, availability, OCR reads, chains read, batches with jersey, resolutions by
    jersey, conflicts, player-name conflicts, OCR latency;
  - the embedding status and rejected crops;
  - player names (only those already read for a decision: reporting never triggers OCR);
  - `evaluation_only`.

The downstream contract is unchanged (test v15). Event identity is still
`{track_id, player_id, player_identity_confidence, identity_state}`. Stroke and rally
ownership, the dashboard, the coach and speed validation read `player_id` exactly as before
(tests v15, v20).

## 7. Commands

```
python scripts/analyse_video.py ... --identity-mode v6           # opt-in; sources off as shipped
python scripts/player_identity_v6_reid_benchmark.py              # standalone embedding benchmark
python scripts/player_identity_v6_jersey_benchmark.py            # standalone OCR benchmark
python scripts/player_identity_v6_calibrate.py                   # jersey thresholds, development only
python scripts/player_identity_v6_benchmark.py --stage select    # ablation A-E + earlier modes
python scripts/player_identity_v6_readiness.py                   # the 34 gates
```
