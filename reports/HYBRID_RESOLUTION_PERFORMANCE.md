# Hybrid identity resolution: latency and resources (policy v4)

**Source.** `outputs/hybrid_identity/hybrid_performance.json`, from
`python scripts/hybrid_identity_performance.py`:

- measured 2026-10-09 12:22;
- code `a4fe8d9b…`;
- each session in a fresh process, with nothing else running on the host (RTX 3060 machine).

Perception is not re-run; its wall time is the stored analysis's own. The v3 run is kept as
`hybrid_performance_before_segment_fix.json` and in `HYBRID_IDENTITY_PERFORMANCE.md`.

**Policy** (declared in `config/hybrid_identity.yaml` before any measurement; PROPOSED, the owner
approves it):

- long video (≥ 60 s): FPS drop ≤ 1 %;
- short video: ≤ 10 s added.

## 1. What the layer adds

| session | video | perception FPS (stored) | production post-pass | **hybrid adds** | ms / frame | **FPS drop** | peak RSS | torch / CUDA | policy |
|---|---|---|---|---|---|---|---|---|---|
| `upload_85833c4c32` | 120 s, 3,600 frames | 1.35 | 7.4 s | **9.53 s** (v3 9.62 s) | 2.6 | **0.36 %** | 230 MB | no / no | LONG: within |
| `upload_acde4ff912` | 10 s | 2.27 | 0.9 s | **1.37 s** | 4.6 | 1.02 % | 168 MB | no / no | SHORT: within (≤ 10 s) |
| `upload_0e46ae10d1` | 10 s | 2.12 | 1.1 s | **1.06 s** | 3.5 | 0.74 % | 169 MB | no / no | SHORT: within |

- **VRAM: 0 MB added.** The layer loads no model, never imports torch and never initialises CUDA.
- **Off** (shipped): the hook returns before reading anything, so the cost is 0.

## 2. The v4 pieces

| session | crossing events | building them | choosing a question | review card | decoding its pictures | a "same player" answer (re-resolution) | an "is this you?" answer |
|---|---|---|---|---|---|---|---|
| `upload_85833c4c32` | 22 | 0.024 s | 0.1 ms | 0.004 s (continuity) | 0.28 s (9 pictures) | 0.73 s | 2.31 s |
| `upload_acde4ff912` | 1 | 0.001 s | < 0.1 ms | 0.004 s (crossing) | 0.17 s (6 pictures) | 0.017 s | — |
| `upload_0e46ae10d1` | 2 | 0.002 s | < 0.1 ms | 0.003 s (continuity) | 0.10 s (5 pictures) | 0.017 s | 0.12 s |

- **What a person waits for per question** is the card plus its pictures plus the answer:
  about 1 s on a 2-minute video, and under 0.2 s on a 10-second one.
- **Why a structure answer is cheaper than "is this you?":** it changes which segments are
  whole, with no new anchors, so the base stack is not re-finalized.
- **In-process resolver seconds per clip and arm**, including every re-resolution of the
  simulated question loops, are in `HYBRID_RESOLUTION_ABLATION.md` §2. For example, 18
  questions on the dev clip took 30 s in total.

## 3. Optional providers

| provider | status | cost if enabled |
|---|---|---|
| calibrated crossing model | none exists (disabled) | z per event: microseconds (a weighted sum of 8 numbers) |
| person ReID | none approved | the benchmark-only DINOv2 embedding: 11.4 ms per crop, ~310 MB VRAM together with ResNet-50 (`PLAYER_IDENTITY_V6_REID.md`); same-kit AUC 0.669 |
| jersey OCR | none approved | Qwen3-VL-8B ~1.8 s per read and 6-8 GB VRAM while loaded (V6); EasyOCR failed feasibility |

**When a provider is unavailable:**

- a missing, mismatched or ineligible crossing model is refused at configuration load;
- at resolve time the resolver records INVALID and resolves every crossing as unresolved
  (test 62);
- the analysis pipeline never fails because of this layer: the shadow hook catches everything
  and logs `shadow_failed`.

## 4. Larger videos, interruption, retries

- **Scale.** Cost scales with crossings and tracker segments, not pixels. On the 2-minute dev
  clip, the largest analysed upload, crossing events cost 0.024 s. Every benchmark clip resolves
  in under 5 s in process (`ablation.json` → `resolver_seconds`).
- **Interruption.**
  - Store writes are single SQLite transactions (BEGIN IMMEDIATE … COMMIT, rolled back on any
    exception). An interrupted answer leaves no partial record and the hash chain stays valid
    (test 60).
  - The shadow record is written to a temporary file and atomically replaced, so an interrupted
    job leaves the previous record or none.
- **Retries.** The atomic replace retries up to 5 times on a Windows PermissionError (a reader
  holding the file). A failed shadow run returns `SHADOW_FAILED` and never touches production
  output.

Real time is not claimed: perception itself runs at 1.4-2.3 FPS on this host.
