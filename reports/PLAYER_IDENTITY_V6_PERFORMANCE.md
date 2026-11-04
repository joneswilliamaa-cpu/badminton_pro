# Player Identity V6: performance

Source: `scripts/player_identity_hardening_performance.py --v6` →
`outputs/player_identity_benchmark/v6_performance.json` (measured 2026-10-07T08:56), 15 runs
over 3 clips × 5 identity modes (`legacy`, `candidate` = V4, `v5_1`, `v6`, `v6_eval_full`).
Host: RTX 3060, the same machine - and the same measuring script - every earlier phase was
measured on, which is why V4's and V5.1's numbers here are comparable with V3's and V4's.

**Headline: the SHIPPED V6 configuration costs nothing. The BENCHMARKED candidate arm costs
33× the identity latency and 1 GB of RAM, and fails the V5.1 performance budget (gate 30).**

Those are two different configurations and the distinction is the whole report:

| | providers | what it is |
|---|---|---|
| `v6` | `reid.enabled: false`, `jersey.enabled: false` | what `--identity-mode v6` runs today. Behaviourally identical to V5.1 |
| `v6_eval_full` | both on, via `v6.evaluation_only` | the arm the ablation measured (arm D). Refused by config validation outside the benchmark scripts |

---

## 1. Measured, all modes, all clips

`id ms/f` is the identity pass alone; `post ms/f` includes the validated-analytics pass;
`fps` is end to end including perception.

| clip | mode | id ms/f | post ms/f | end-to-end fps | peak RSS MB | torch loaded | extra VRAM |
|---|---|---|---|---|---|---|---|
| `upload_85833c4c32` (3,600 f, doubles, 11 cuts) | legacy | 2.084 | 2.281 | 1.3524 | 157.0 | no | 0 |
| | candidate (V4) | 2.195 | 2.394 | 1.3521 | 174.0 | no | 0 |
| | v5_1 | 2.222 | 2.422 | 1.3521 | 174.7 | no | 0 |
| | **v6 (shipped)** | **2.221** | **2.428** | **1.3521** | **174.4** | **no** | **0** |
| | v6_eval_full | **73.795** | 73.985 | **1.2328** | **1199.0** | yes | 0 |
| `upload_acde4ff912` (300 f, doubles, no cuts) | legacy | 2.956 | 3.150 | 2.2702 | 123.6 | no | 0 |
| | candidate | 3.057 | 3.242 | 2.2698 | 125.8 | no | 0 |
| | v5_1 | 3.886 | 4.078 | 2.2655 | 125.3 | no | 0 |
| | **v6 (shipped)** | **3.852** | 4.047 | 2.2656 | 125.3 | no | 0 |
| | v6_eval_full | 24.107 | 24.338 | 2.1660 | 1145.8 | yes | 0 |
| `upload_0e46ae10d1` (300 f, singles) | legacy | 3.678 | 3.829 | 2.1160 | 121.2 | no | 0 |
| | candidate | 3.735 | 3.882 | 2.1157 | 122.4 | no | 0 |
| | v5_1 | 3.734 | 3.886 | 2.1157 | 122.5 | no | 0 |
| | **v6 (shipped)** | **3.736** | 3.877 | 2.1158 | 122.6 | no | 0 |
| | v6_eval_full | 25.009 | 25.201 | 2.0244 | 1143.6 | yes | 0 |

### The shipped configuration against V5.1

| clip | V5.1 id ms/f | V6 id ms/f | Δ | V5.1 fps | V6 fps | V5.1 RSS | V6 RSS |
|---|---|---|---|---|---|---|---|
| `upload_85833c4c32` | 2.222 | 2.221 | **−0.001** | 1.3521 | 1.3521 | 174.7 | 174.4 |
| `upload_acde4ff912` | 3.886 | 3.852 | **−0.034** | 2.2655 | 2.2656 | 125.3 | 125.3 |
| `upload_0e46ae10d1` | 3.734 | 3.736 | **+0.002** | 2.1157 | 2.1158 | 122.5 | 122.6 |

Every difference is inside run-to-run noise, which is the expected result: with both providers
off, V6's resolver inherits V5.1's decision path unchanged, and the V6 code adds branches that
are not taken. `torch` is never imported, CUDA is never initialised and no VRAM is allocated —
the same properties V5.1 carries, and the reason identity has never needed a GPU.

The V5.1 reference figures from `PLAYER_IDENTITY_V5_1_PERFORMANCE.md` (2.186 ms/frame identity,
1.352 FPS, ~173 MB RSS, no GPU) reproduce here.

---

## 2. What the benchmarked arm actually spends

`upload_85833c4c32`, `v6_eval_full`, 3,600 frames. Identity wall ≈ 266 s against ≈ 8 s for V5.1.

| component | seconds | share of the added cost |
|---|---|---|
| jersey OCR (125 reads over 23 chains) | **234.1** | **92.4%** |
| keyframe crops + embeddings (776 requested, 775 kept, 1 rejected for blur) | 19.0 | 7.5% |
| — of which decode | 5.4 | |
| — of which embedding inference | 12.2 | |
| V5.1 base identity | ~8 | |

**The dominant cost is the modality that resolved nothing on this clip.** 125 OCR reads across
23 chains produced `resolved_by_jersey: 0` and `conflicts: 0`, because neither founding name was
readable here (`PLAYER_IDENTITY_V6_JERSEY.md` §5). 234 seconds bought no identity.

On `upload_0e46ae10d1` (singles) the same mode made **0 OCR reads** — there is no same-kit
conflict to resolve — and the added cost is entirely the 85 keyframe embeddings (decode 0.464 s,
inference 1.351 s, total 1.988 s). The OCR path is correctly demand-driven: it runs only where a
same-kit decision needs it, which is the design in brief section 10.

### Memory and VRAM

| | shipped v6 | v6_eval_full |
|---|---|---|
| peak RSS | 174.4 MB | **1,199.0 MB** (+1,024 MB) |
| torch imported | no | yes |
| `torch_peak_vram_mb` | — | **0.0** — the embedding ran on CPU |
| Ollama VRAM before / after | — | 5,525.4 / 5,525.4 MB |

Two things worth stating precisely:

- The embedding used **no VRAM**: it was executed on CPU, which is why it costs 12.2 s for 775
  crops (15.7 ms each) rather than the 11.4 ms/crop the standalone benchmark measured.
- The 5.5 GB of VRAM for the VLM belongs to the **Ollama server process**, not to the pipeline.
  It is unchanged before and after, because the model was already resident. A deployment that
  did not already run Ollama would pay that 5.5 GB, and it is not accounted anywhere in this
  pipeline's own budget. That is a deployment fact, not a measurement of this process.

---

## 3. Gate 30: the budget, and why the candidate fails it

The budget is V5.1's, unchanged: **identity ms/frame ≤ 2 × V4, and end-to-end FPS drop ≤ 1%.**

| configuration | id ms/f vs V4 | within 2×? | FPS drop | within 1%? | gate 30 |
|---|---|---|---|---|---|
| `v6` shipped | 2.221 / 2.195 = **1.01×** | yes | 0.00% | yes | would PASS |
| `v6_eval_full` (arm D, the candidate) | 73.795 / 2.195 = **33.6×** | **no** | **8.8%** | **no** | **FAIL** |

`V6_READINESS.json` records gate 30 as **FAIL** because the gate is evaluated against the
**candidate arm**, and the candidate arm is D — both providers on. Reporting the shipped
configuration's 1.01× instead would be scoring a configuration that does not contain the
evidence V6 exists to add.

Per-clip FPS drop for the candidate: 8.83% (`upload_85833c4c32`), 4.39% (`upload_acde4ff912`),
4.33% (`upload_0e46ae10d1`).

---

## 4. What would bring the candidate inside the budget

Not proposed as work, recorded as the measured options:

1. **Cap OCR by value, not by budget.** OCR produced 0 resolutions on the clip where it cost
   234 s. A pre-check that refuses to read a chain whose founding name is already AMBIGUOUS
   after *k* reads would remove most of that cost. `jersey.founding_max_reads: 12` currently
   pushes in the opposite direction, and it was raised on development evidence to break a
   bootstrap deadlock (`PLAYER_IDENTITY_V6_BENCHMARK.md` §5.2).
2. **Run the embedding on GPU.** 15.7 ms/crop on CPU against 11.4 ms/crop measured standalone;
   VRAM was 0, so the device was never used. This is a small share of the total (7.5%).
3. **Amortise OCR across the video rather than per analysis.** The reads are cached by crop
   hash already; a second analysis of the same footage pays almost nothing.

None of these is worth doing while gate 08 fails: the candidate is not admissible on accuracy
grounds, so making it faster would not change its status.

---

## 5. Limits of this measurement

- **Three clips, one host.** 3,600 + 300 + 300 frames on an RTX 3060.
- **The perception baseline is a prior run**, not re-measured here: `BEFORE` is
  2,653.81 s / 1.357 FPS for the dev clip. Identity is measured as a post-pass over stored
  records, which is how it runs.
- **OCR latency is a property of the local Ollama deployment** (`qwen3-vl:8b`, Q4, 3–19 s per
  crop depending on the reasoning budget it consumes). Another host, quantisation or server
  would produce a different number, and no claim is made beyond this one.
- **No GPU identity path was measured**, because none is implemented: identity has never
  required one and the shipped configuration still does not.
