# Round 006: resource policy proposal

For the project owner, who sets the values (decision 15a), and the operator. Date: 2026-11-20.
Task BADMINTON-PRODUCTION-READINESS-006, F1.

**Status: PENDING_OWNER_ACTION.**
- Compose now **requires** CPU and memory limits (P05b, approved).
- **No value has been chosen.** Measured requirements and proposed operating limits are kept
  separate below.

## 1. Measured (this machine; synthetic clips; `ROUND006_PERFORMANCE_REVALIDATION.md`)

| Quantity | Measured |
| --- | --- |
| GPU memory per analysis | 2.4 GB above idle; 4.8 GB for two at once |
| RAM per analysis (process tree) | 2.5 GB; 5.0 GB for two |
| CPU per analysis | 3 to 13 cores busy on average, depending on host state (306% to 1,310%) |
| Speed | 0.10× to 0.11× real time; no gain from two at once |
| Disk per second of video analysed | about 0.4 MB of records |
| PDF report | 0.17 s, about 12 KB |

## 2. Proposed operating limits (options, for decision)

| Limit | Proposal | Basis | Affects users |
| --- | --- | --- | --- |
| `APP_CPU_LIMIT` | 8 or 12 | analysis uses 3 to 13 cores; a lower cap slows it, not breaks it | speed |
| `APP_MEMORY_LIMIT` | 6g (one analysis + dashboard) or 10g (two) | 2.5 GB per analysis + headroom | no, if set above measured |
| GPU memory | one analysis per GPU at a time | concurrency doubles memory, adds no throughput | waiting |
| Maximum upload size | keep 2 GB, or lower to match the duration limit | already enforced at nginx, Streamlit and staging | yes |
| Maximum video duration | 5, 10 or 20 min, with the timeout set to duration ÷ 0.09 + 20% | at 0.10×, the 3,600 s timeout stops beyond ~6 min | **yes** |
| Per-user concurrency | 1 running analysis | GPU-bound | yes |
| Per-tenant concurrency | 1 or 2 | GPU-bound | yes |
| Queue length | 10 jobs | needs a queue (R23) | yes |
| Workers | 1 analysis worker per GPU | measured | — |
| Processing timeout | tied to the duration limit | measured | yes |
| Temporary storage | tmpfs `/tmp` sized (e.g. 1 GB); staging is on the data volume | uploads stream to staging | no |
| Persistent storage | per-tenant quota (R25) = expected videos × size + 0.4 MB/s of records | measured record size | yes |

Duration, concurrency, queue and quota limits need code that does not exist yet. They are
proposals, not prepared patches.

## 3. To activate

1. Choose values.
2. Set `APP_CPU_LIMIT` and `APP_MEMORY_LIMIT` in the deployment environment.
3. Write `config/production_resource_limits.json` (`limits`, `approved_by`, `approved_on`).
4. Re-measure on the production host.
