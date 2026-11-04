# Player identity: production migration

**Migration status: NOT APPROVED, NOT PERFORMED.** Production remains `legacy`.

This document exists because the brief's section 43 requires it *before* any migration can be
considered, and because a migration must be explicit. Nothing here has been executed.

---

## 1. Versions

| | |
|---|---|
| current production | **`legacy`** (BASELINE v1) — `config/player_identity.yaml: mode: legacy` |
| candidate | **`v6_production`** (V6-P), benchmark arm **P1** = purity gates + jersey text |
| fallback | **`legacy`** — one configuration value away, always |
| intermediate versions, all opt-in and all untouched by this phase | `candidate` (V4), `v3_rejected`, `v5`, `v5_1`, `v6` |

### The exact candidate configuration

```yaml
player_identity:
  mode: v6_production          # NOT set in production; production stays legacy
  v6:
    enabled: true
    jersey:
      enabled: true            # requires owner approval - currently false
      provider: qwen3_vl_8b_ollama
    reid:
      enabled: false           # measured as harmful: see below
      provider: none
  v6_production:
    enabled: true
    purity:
      enabled: true
      window_frames: 45
      min_samples_per_side: 2
      stride: 3
      suspect_similarity: 0.80
      impure_similarity: 0.70
      min_votes: 2
      min_measured_channels: 2
      persistence: 2
      split: false
      min_segment_observations: 6
    privileges:
      purity_gates_gallery: false    # measured harmful - F-PROD-2
      purity_gates_naming: true
      purity_gates_exclusion: true
    jersey:
      stratify_keyframes: true
      strata: 3
      conflict_stop: true
      conflict_min_reads: 3
      skip_when_resolved: true
```

**The shipped configuration differs from the candidate in one place:** `v6.jersey.enabled` is
`false`, because no model is approved. With it false, `mode: v6_production` is V5.1's behaviour
plus two dormant gates — which is why it is safe to have the mode available while nothing is
approved.

**The identity embedding is explicitly not part of the candidate.** It was measured: it scores
*worse* (compilation IDF1 0.436 vs 0.454) and it is the only configuration that breaks the
performance budget (1.70–6.05× V4, FPS drop to 3.4%, ~1 GB RSS, `torch` loaded).

---

## 2. Benchmark comparison

`heldout_compilation_560` — the clip that broke V5 and V6:

| | IDF1 | precision | coverage | same-team merges | wrong same-team links | cut false merges | re-id | OCR reads |
|---|---|---|---|---|---|---|---|---|
| **legacy (production today)** | 0.118 | 0.517 | 0.128 | 1 | – | 0 | 0/68 | – |
| V5 | 0.550 | 0.763 | 0.563 | 4 | 8 | 11 | 22/68 | – |
| V5.1 | 0.121 | 1.000 | 0.064 | 0 | 0 | 0 | 0/68 | – |
| V6 shipped | 0.121 | 1.000 | 0.064 | 0 | 0 | 0 | 0/68 | 0 |
| V6 full (F-V6-1) | 0.571 | 0.947 | 0.432 | 1 | **2** | **1** | 21/68 | 258 |
| **candidate (P1)** | **0.454** | **0.989** | **0.298** | **0** | **0** | **0** | **14/68** | **167** |

Validation `heldout_ashith_1000`: identical to V5.1 — IDF1 0.9967, 6/6 recovered, 0 merges.
Regression clips: identical to V5.1 on every metric, 0 OCR reads.
Cross-team merges: **0** everywhere, every version.

Against production (`legacy`) the candidate is a large improvement on every clip. Against V5.1
it adds real cut recovery at higher precision. Against V6 it removes the wrong links.

---

## 3. Known limitations

1. **Gate PG10 fails**, so no arm is admissible: the pre-declared "material recovery" needed
   the label-free development segment's unconfirmed share to fall by 0.05 and it fell by 0.041.
   The coverage half passes by +0.234 against +0.10 required.
2. **1 false split and 1 extra fragmentation** on the compilation against V5.1's zero — the
   price of making 14 cross-cut links where V5.1 made none. Gates 11 and 12 fail on a strict
   "≤ V5.1" criterion.
3. **No human validation exists.** Every number is against model-made labels, and two jersey
   reads contradict those labels.
4. **No approved model.** The candidate's coverage comes entirely from the jersey path, and the
   jersey provider is `LICENCE_VERIFIED_NOT_APPROVED`.
5. **Purity recall is 0.50 / 0.36**, and one of F-V6-1's two swaps is invisible to appearance.
   F-V6-1 is *contained*, not cured: the chain is still not split.
6. **Purity precision is low** (0.26 / 0.19, and 0.0 on a clip with no labelled changes). It is
   affordable only because a false positive costs withheld naming rights, not a cut track.
7. **The OCR cost figure is a lower bound**: in the production code path the purity gate
   refused every chain, so 0 reads were made on the performance clips. A clip with many
   readable back-facing chains would spend real seconds. There is no per-video OCR time
   ceiling yet.
8. **54 of 68 returning appearances on the compilation are still unrecovered**, mostly because
   one team's founding chains have no readable printed name at all.

---

## 4. Rollback procedure

**One configuration value.**

```yaml
player_identity:
  mode: legacy
```

Then re-resolve. Guarantees:

- A resolution is a **separate document** from the analysis, so reverting the mode and
  re-resolving restores the previous behaviour without re-running perception (which costs
  ~44 min for a 120 s clip).
- **No downstream datum depends exclusively on the candidate.** Every `track_map` row and
  every event keeps its raw `track_id`; aggregate player records keep `track_ids`; the debug
  overlay prints the tracker id next to the player id. Asserted by tests `p41` and `p42`.
- `purity` appears on a `track_map` row **only** in mode `v6_production` (test `p21`), so a
  legacy or V5.1 document is byte-identical to what it was before this phase — proven across
  **119 comparisons** in `production_reproduction.json`.
- Two intermediate fallbacks exist without a code change:
  `v6_production.enabled: false` → V6 exactly; `v6.enabled: false` → V5.1 exactly. Tests `p19`
  and `p20`.

Rollback needs no data migration, no re-annotation and no model change.

---

## 5. Hashes

Recorded in full in `outputs/player_identity_benchmark/PRODUCTION_READINESS.json` under
`hashes`: the ten identity source files, the configuration, the shipped configuration digest,
the ReID and OCR registries, the reviewer registry, the benchmark script and its results, the
purity benchmark, the attribution run, the performance record, the reproduction record and the
test module.

**`ground_truth: null`** — no human ground truth exists. That single null is the reason this
migration cannot be approved on evidence, whatever the other numbers say.

---

## 6. Approval — what an owner would have to decide

Migration is explicit and requires, in order:

1. **An annotation store that can produce independent second review** (F-ANN-1 makes the
   current one incapable of it), then two reviewers scoped
   `player_identity_annotation`, blind annotation, recorded disagreement resolution, and a
   frozen `FROZEN_HUMAN_PLAYER_IDENTITY.json` with its sha256.
2. **Approval of the jersey provider** for identity use, recorded in
   `config/player_identity_jersey.yaml` with `approved_by` and `approved_at`.
3. **A decision on gate PG10** — either accept a candidate that improves safety without meeting
   the pre-declared recovery threshold, or keep developing until it does. **It must be an
   explicit decision; the gate is not to be relaxed to produce one.**
4. **Freezing** the candidate, code, config and model, then scoring the final test
   `v4_test_compilation_900` **once**.
5. **Only then** changing `mode:` in `config/player_identity.yaml`, with this document updated
   to record who approved it and when.

Until step 5, production is `legacy`.
