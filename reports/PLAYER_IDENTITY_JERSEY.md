# Player identity: jersey identity evidence

The printed name on the back of a shirt is the only evidence in this system that names a
person. It is supporting evidence, never standalone truth, and under the production candidate
it is also gated on track purity.

Sources: `v6_jersey_benchmark.json`, `production_selection.json`,
`production_performance.json`, `production_attribution.json`,
`config/player_identity_jersey.yaml`, `src/identity/player_identity_v6_evidence.py`,
`src/identity/player_identity_production.py`.

All labels are **model-made**.

---

## 1. Provider

| | |
|---|---|
| model | `qwen3-vl:8b` (Qwen3-VL-8B-Instruct, Q4, 6.1 GB) via local Ollama 0.34.4 |
| registered name | `qwen3_vl_8b_ollama` |
| blob sha256 | `ed12a4674d727a74ac4816c906094ea9d3119fbea46ca93288c3ce4ffbe38c55` |
| licence | **Apache-2.0** (verified in the Ollama manifest licence layer and the HF snapshot README); Ollama runtime MIT |
| approval | **`LICENCE_VERIFIED_NOT_APPROVED`**, `approved_by: null` |
| provenance risk | training data not disclosed |
| latency | 3–19 s per crop on the RTX 3060 |

**EasyOCR was tried and failed**: on 11 crops from the compilation it never read
VISHWANATHAN, produced "Maveen" once at confidence 0.03, and garbage elsewhere. Curved text on
fabric is outside what a scene-text recogniser handles. Its weights were already on disk and
nothing was downloaded for it.

Gate 24 stays BLOCKED until an owner approves. The shipped configuration therefore has
`v6.jersey.enabled: false`.

---

## 2. Evidence semantics (brief section 17)

States: `MEASURED`, `NOT_VISIBLE`, `NOT_DETECTED`, `LOW_QUALITY`, `AMBIGUOUS`, `UNAVAILABLE`.

- **An OCR failure is never a mismatch.** No crop → `NOT_VISIBLE`; crops but no text →
  `NOT_DETECTED`; an unreachable server → `UNAVAILABLE`. None of these carries weight, and none
  is evidence against a player. Asserted by test `p31`.
- **One read is never identity.** A chain's name is a consensus: names are clustered by fuzzy
  similarity, and the best cluster becomes evidence only with enough reads *and* enough
  agreement. Otherwise `AMBIGUOUS`, which is never used.
- **Numbers are read and reported, never scored.** Badminton kit is mostly unnumbered.
- **A player's name is learned only from trusted chains** — founding, new-player, and
  own-evidence confirmations — so a teammate's name cannot contaminate a player. Two
  disagreeing names make the player's name `AMBIGUOUS`.

---

## 3. What the model reads

It reads names. On the compilation it produced NAVEEN and VISHWANATHAN (as "KSWANATHAN",
"PISANATH", "YSWANATHAN"), correctly answered "not readable" for small far-court crops, and
produced **0 wrong-player names** across 112 benchmark units — the single `MEASURED`
wrong-person name is the label-error case below.

Two known failure modes, both contained rather than fixed:

- **It invents plausible names on unreadable shirts** (SILVA, SUNIL, SINGH, LAKSHMAN, SCHMIDT,
  LUIZ). Consensus contains this: single invented reads fall into `AMBIGUOUS`. It still costs
  reads, and it is why one founding name on the compilation never reaches `MEASURED`.
- **The labels are wrong where the jersey is right.** On `upload_85833c4c32` scene 11 all five
  crops read "SHETTY" and the crop visibly shows "SHETTY", contradicting the model-made label.
  That makes the development calibration rule unsatisfiable
  (`RULE_UNSATISFIABLE_DECLARED_VALUES_KEPT`, declared 0.70/0.45 kept). Queued for human
  review; until two scoped reviewers exist, no metric here can say who is right.

---

## 4. The production changes

### 4.1 The purity gate comes before the read

This is F-V6-1's fix. V6 read a chain's best back-facing keyframes, got **"YSWANATHAN" —
correct for the frames it read** — and applied it to a chain that contained two men.

Under the candidate, `jersey_of()` asks the purity analyzer first. A chain whose purity is not
positively established contributes no name **in either direction**: it may not name a player,
and its own read may not be compared against a player's name. That second half matters —
comparing the read was the step that actually bound F-V6-1's chain to the wrong man.

No OCR is attempted on such a chain, so the gate also removes its cost.

### 4.2 Stratified keyframes

V6 ordered keyframes BACK-facing first, then by height, then sharpness, and took the first
*budget* of them. On F-V6-1's chain every one came from the second half — the half belonging to
the other man. The candidate spreads reads over `strata` (3) equal bands of the chain's own time
span, round-robin by quality within each band, so a name derived from one part of a chain can be
contradicted by another part instead of standing for the whole.

### 4.3 Cost rules (brief sections 18–21)

| rule | behaviour |
|---|---|
| `skip_when_resolved` | if every chain in the batch is already confidently assigned without the jersey, no read happens at all — a read could not change the assignment |
| `conflict_stop` / `conflict_min_reads: 3` | reads that keep disagreeing stop and the chain is recorded `OCR_CONFLICT`, instead of spending the whole budget. V6 measured a founding chain still `AMBIGUOUS` after 12 and even 16 reads at 3–19 s each |
| early stop | unanimous consensus at `min_reads` stops immediately (already V6 behaviour) |
| cache | by crop content hash; the benchmark and performance harnesses bypass it on purpose, because a cached read measures the cache and not the cost |

---

## 5. Measured effect

| clip | V6_D reads | **candidate (P1) reads** | change | outcome |
|---|---|---|---|---|
| `heldout_compilation_560` | 258 | **167** | **−35%** | 0 wrong same-team links (V6_D: 2), 0 merges (1), precision 0.989 (0.947) |
| `upload_85833c4c32` | 125 | **56** | **−55%** | identical metrics to V5.1 |
| `heldout_ashith_1000` (validation) | 0 | 0 | — | no same-kit conflict to resolve |
| regression clips | 0 | 0 | — | demand-driven path confirmed |

In the **production** code path (shipped crop configuration, 150 px minimum) the gate refused
every candidate chain on all three performance clips: 15 chains considered across 14 same-kit
batches, **0 reads, 0.0 s**, against V6's 234.1 s on the same clip. That is a lower bound, not
a general claim — the benchmark's more permissive crop configuration does trigger reads, and
those are the 167 / 56 above.

**The jersey path is what delivers the candidate's coverage**: on the compilation it takes
cut recovery from V5.1's 0/68 to 14/68 and coverage from 0.064 to 0.298, with zero merges and
zero wrong links. Arm P0 (purity gates, no jersey) equals V5.1 exactly.

---

## 6. What is not established

- **No independent validation of the jersey path.** The validation clip needs no OCR, so the
  mechanism's correctness still rests on two development clips and model-made labels.
- **`resolved_by_jersey` is still 0** in the production code path, because the chains that would
  have been resolved are the ones whose purity is not established. The candidate's coverage
  gain in the benchmark comes from the jersey evidence reaching the chains that *are* pure.
- **The name is readable only for back-facing, near-court players.** On the compilation one
  team's two founding chains have no readable name at all, which is the ceiling on coverage.
- **Nothing is approved.** `v6.jersey.enabled: false` ships, and every number above comes from
  a benchmark-only configuration.
