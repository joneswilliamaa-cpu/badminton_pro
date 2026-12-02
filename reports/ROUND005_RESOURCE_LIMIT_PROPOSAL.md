# Round 005: resource limit proposal

For the project owner, who decides the values (decision 15a), and whoever operates the host.
Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, E2.

**No limit has been activated.** This document separates what was **measured**
(`ROUND005_PERFORMANCE_BASELINE.md`) from what is **proposed**. Patch P05 makes compose refuse
to start until you set the CPU and memory values, and chooses none itself. Limits that change
what users can do (video length, concurrency, upload size) need your approval before activation.

## 1. Measured inputs

| Quantity | Measured | Source |
| --- | --- | --- |
| GPU memory per analysis | about 2.4 GB above idle; 4.8 GB for two | perf baseline |
| RAM per analysis (process tree) | about 2.5 GB; 5.0 GB for two | perf baseline |
| CPU per analysis | about 13 cores busy on average, peak 16 to 19 | perf baseline |
| Speed | 0.11× real time; concurrency adds no throughput on one GPU | perf baseline |
| Disk per second of analysed video | about 0.4 MB of records | perf baseline |
| Upload bytes | the video itself (2 GB maximum today) | config |
| Dashboard process without analysis | not measured separately (no deployment) | — |

## 2. Proposed limits (for decision)

| Limit | Current | Proposed options | Basis | Affects users? |
| --- | --- | --- | --- | --- |
| CPU limit (app container) | none | 8 or 12 CPUs | per-analysis mean of about 13 cores; a lower cap slows analysis proportionally but protects other users' pages | indirectly (speed) |
| RAM limit (app container) | none | 6 GB (one analysis + dashboard), or 10 GB (two) | 2.5 GB per analysis + dashboard headroom | no, if set above measured |
| GPU memory policy | none | one analysis per GPU at a time (queue the rest) | concurrency doubles memory but adds no throughput | yes: waiting |
| Upload size | 2 GB (nginx, Streamlit, staging agree) | keep 2 GB, or lower to match the duration limit | a 2 GB file may hold hours of video | yes |
| Video-duration limit | none; effectively about 6.5 min, because the analysis timeout is 3,600 s at 0.11× real time | choose explicitly: e.g. 5, 10 or 20 min with the timeout raised to match (duration ÷ 0.1 plus 20%) | measured speed | **yes** |
| Per-user concurrency | unlimited (one run per video) | 1 running analysis per user | GPU-bound | yes |
| Per-tenant concurrency | unlimited | 1 or 2 per tenant | GPU-bound | yes |
| Processing timeout | 3,600 s | tie to the duration limit (above) | measured speed | yes |
| Temporary storage quota | `/tmp` tmpfs, unbounded | size the tmpfs (for example 1 GB); uploads are staged on the volume, not in `/tmp` | uploads stream to staging | no |
| Persistent storage quota | unbounded volumes | per-tenant quota in GB, set from expected videos per month × average size + 0.4 MB/s of records | measured record size | yes |
| Queue size | no queue exists | a bounded queue (for example 10 jobs) if per-GPU serialisation is adopted | needs new code | yes |
| Maximum workers | one process, threads per run | 1 analysis worker per GPU | measured | — |

## 3. What is needed to activate

1. Choose values (decision 15a) and write them, with your name and date, to
   `config/production_resource_limits.json` (fields `limits`, `approved_by`, `approved_on`). The
   release gate reads that file.
2. Apply P05 and set `APP_CPU_LIMIT` and `APP_MEMORY_LIMIT` in the deployment environment.
3. Duration, concurrency and queue limits need code that does not exist yet (a job queue and a
   duration check before Run). These are proposals, not prepared patches.
4. Re-measure on the production host, with Docker and a real GPU in the container.
