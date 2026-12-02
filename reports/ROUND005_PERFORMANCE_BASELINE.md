# Round 005: performance baseline

For the project owner, who must set production limits, and whoever sizes the production host.
Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, E1.

**Status: PARTIAL.** The figures were measured on this development machine with generated
synthetic clips. They are not a production capacity figure. The assumptions are in §4.

## 1. Setup

| Item | Value |
| --- | --- |
| Host | Windows 11 Pro; Intel Core i7-13700K; 64 GB RAM; NVIDIA GeForce RTX 3060 12 GB (driver 610.88). The RTX 3060 was present and used |
| Software | Python 3.13.14 (`.venv313`), the product's own command `scripts/analyse_video.py`, default `config/unified_pipeline.yaml` (person, racket, shuttle and court models on CUDA, fp16) |
| Inputs | generated clips, 20 s at 30 fps, 1280×720 and 1920×1080: a court-coloured background, two moving blocks and a moving dot. **No person and no footage** |
| Isolation | run from a scratch copy of the code, so analysis records were written there and never into the live store (36 records before and after); restricted-video guard on (0 events) |
| Sampling | `nvidia-smi` every 0.5 s (GPU utilisation, memory); `psutil` over the analysis process tree every 0.5 s (CPU, RSS) |
| Record | scratch `perf_baseline.json` (the session's working folder) |

## 2. Measured values

| Run | Wall time | Speed vs. real time | Frames/s | GPU util mean / p95 | GPU memory peak (above idle 669 MB) | CPU mean / peak (% of one core) | RAM peak (process tree) | Disk written |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 720p, first run (cold) | 181.6 s | 0.110× | 3.30 | 81% / 100% | 3,099 MB (+2,430) | 1,311% / 1,632% | 2,519 MB | 7.85 MB |
| 720p, second run | 181.3 s | 0.110× | 3.31 | 82% / 100% | 3,098 MB (+2,429) | 1,314% / 1,635% | 2,473 MB | (same record) |
| 1080p | 182.8 s | 0.109× | 3.28 | 79% / 100% | 3,084 MB (+2,415) | 1,307% / 1,632% | 2,596 MB | 7.86 MB |
| Two 720p at once | 184.8 s and 348.7 s | 0.115× combined | 3.44 combined | 84% / 100% | 5,486 MB (+4,817) | 1,361% / 1,931% | 4,955 MB | 7.85 MB |

| Other measurement | Value |
| --- | --- |
| Pipeline's own report (720p) | 3.39 frames/s end to end; peak VRAM 2,116 MB (allocator) |
| Time per frame, by stage (720p) | shuttle detection **207 ms**; racket 32 ms; court 18 ms; person 15 ms; court preprocessing 7 ms; everything after detection under 1 ms. Total 281 ms/frame |
| Upload, 4.3 MB file, local disk, streamed into staging | 0.036 s (114 MB/s). This excludes the network |
| Queue wait | not applicable: there is no queue; an analysis starts when the user presses Run |

## 3. What the numbers say

- **One analysis takes about 9× the video's length** (0.11× real time). A 60-minute match needs
  about 9 hours, so the existing 3,600 s analysis timeout stops anything longer than about 6.5
  minutes of video.
- **Resolution barely matters.** The detectors resize their input, so 1080p cost the same as
  720p.
- **The GPU is the limit**, and shuttle detection uses about three quarters of it. Two
  analyses at once gave no extra throughput: they shared the GPU unevenly, and the second
  finished at 349 s. GPU memory and RAM roughly doubled.
- **Per analysis:** about 2.4 GB of GPU memory, 2.5 GB of RAM, and about 13 CPU cores busy at
  the mean. Results take about 0.4 MB per second of video on disk.

## 4. Assumptions and limits (do not extrapolate without them)

- Synthetic clips contain no people, so tracking, pose, contact and stroke stages did almost
  nothing. Real play adds their cost; measured round-003 figures put the system at about 0.08×
  real time. Detection dominates either way.
- One machine, one GPU model, Windows, no container. A Linux container on a different GPU will
  differ.
- The production image currently ships **no model weights** (none is PACKAGE_APPROVED), so a
  production container today cannot run this analysis at all. These figures describe the
  pipeline as it would run once models are approved and packaged.
- No network upload time was measured, because there was no deployment.
