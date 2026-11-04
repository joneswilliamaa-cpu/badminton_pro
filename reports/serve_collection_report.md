# Serve collection report — high_serve / low_serve

**Status: `DATA_BLOCKED`** — `RIGHTS_GATE_BLOCKED`. No video was ingested, nothing was
annotated, no training was started.

---

## The premise needs correcting first

The brief opens by saying seven classes are already covered and only `high_serve` and
`low_serve` are missing. Those seven counts — smash 1,354 / drop 905 / clear 606 / drive 868 /
lift 2,098 / net_shot 2,875 / flick_serve 85 — are **exactly the BFMD per-class counts**. I
recomputed them from the manifest; every class matched the brief's number to the digit, and
every matching row carries `source_dataset: BFMD` and `license_status: LICENSE_BLOCKED`.

Across all 75,799 manifest rows, `annotation_status: APPROVED` appears **0 times** and
`training_eligible` is true **0 times**.

So there is a direct contradiction inside the brief: §2 says *"Do not use BFMD footage"*, while
the opening says not to recollect seven classes that **are** BFMD footage. Both cannot hold.

**The real gap is 9 classes with zero approved samples, not 2.** `high_serve` and `low_serve`
are the only two with no *source* at all; the other seven have a source that is licence-blocked.

I did not recollect the seven, did not use BFMD, and did not reopen the BFMD determination.

## What was collected

| metric | value |
|---|---|
| videos used | **0** |
| matches / players / sessions / cameras used | 0 / 0 / 0 / 0 |
| high_serve candidates → approved | 0 → **0** |
| low_serve candidates → approved | 0 → **0** |
| rejected / uncertain / review_required | 0 / 0 / 0 |
| duplicates | 0 |
| missing or corrupt windows | 0 |

Every figure is zero **because collection did not run**, not because it ran and found nothing.
That distinction is recorded so a later reader cannot mistake an unexecuted gate for an empty
result.

## Why collection could not run

`config/footage_rights_declaration.json` is **EMPTY**: 0 declarations, 23 candidates surveyed,
0 declared. The pipeline refused every video and collected nothing.

**I did not write a declaration.** Ownership and consent are facts only the person who
obtained the footage knows. Writing one on the user's behalf would fabricate precisely the
human judgement the gate exists to require — the failure mode the BFMD and drill-corpus
assessments were built to prevent.

And the collection step itself is not something I can perform: recording badminton needs a
camera, a court, players, and their written consent.

## Candidate footage survey — 23 videos, 2.12 h

| bucket | count | hours |
|---|---|---|
| broadcast-flagged (BWF TV, FIFA, tournament) | 5 | 1.01 |
| this project's own pipeline outputs | 4 | — |
| **remaining candidates** | **14** | **1.08** |
| remaining **at the required 30 fps** | 10 | **0.56** |

Per-candidate assessment:

- **`1. Ardor 04-07-2026.MP4` (+3 trims) — 31.4 min, 4K, 59.94 fps. Strongest candidate.**
  ~75 Mbps at 3840×2160 is consistent with an unprocessed camera original, and no broadcast or
  download marker is present. But it is 60 fps, not the required 30, so it needs a
  deterministic downsample before ingest.
- **`s Ashith & Amrutha — ALL INDIA SENIOR RANKING TOURNAMENT` (×3) — 27 min. Flagged as
  third-party.** The filename names players at a national ranking tournament; this is event
  coverage. My automated broadcast filter missed it — the pattern matched "Championship" but
  not "TOURNAMENT". Recorded as a filter gap rather than left as a silent pass.
- **`21_ Video.mp4` + `21_ Video.webm` — suspected download.** A matched `.webm`/`.mp4` pair
  with a Lavf muxer marker is the signature of a yt-dlp fetch-and-merge — the same pattern as
  the BFMD acquisition.
- **`21_7_2026 … - Screen - Video Project 1.webm` — screen recording**, per its own filename.
- **WhatsApp clips (×3) — 40 s total at 478×850**, below the protocol's 1280×720 minimum.
- **`Pixel 6 Night video test … .mp4` — 10.7 s.** A device test, not a collection session.

**Plausibly first-party total: ~0.54 h** (Ardor + WhatsApp + Pixel test). All undeclared, the
largest at the wrong frame rate, two below the resolution minimum.

## Feasibility against the 500–1,000 per class target

A serve happens **once per rally**, which makes it the rarest event in any badminton footage —
every other class occurs many times per rally. That is what makes this target expensive.

| | |
|---|---|
| plausible first-party footage | **0.54 h** |
| rallies per hour of play | ~120–250 |
| estimated serve events available | **~65–135 total** |
| minimum target | 1,000 (500 × 2 classes) |
| **share of minimum target** | **~3–13%** |

**The footage in this environment cannot meet the target even if every rights question
resolved favourably.** It is short by roughly an order of magnitude.

To close it from match play: roughly **4–8 further hours** for 1,000 serves, **8–16 hours** for
2,000. Far cheaper: **drilled serve sessions** — a dedicated drill yields a serve every few
seconds instead of once per rally, and it is the only practical route to a balanced
`high_serve` count.

**Skew warning:** `low_serve` dominates doubles and much of singles play. Filming more matches
will not fix a `high_serve` shortfall; high serves must be drilled deliberately.

## Gates

| gate | verdict |
|---|---|
| rights_gate | `NOT_MEASURED` |
| provenance_gate | `NOT_MEASURED` |
| annotation_gate | `NOT_MEASURED` |
| taxonomy_gate | `NOT_MEASURED` |
| duplicate_gate | `NOT_MEASURED` |
| temporal_window_gate | `NOT_MEASURED` |
| split_leakage_gate | `NOT_MEASURED` |
| **nine_class_coverage_gate** | **`FAIL`** |

Seven gates report `NOT_MEASURED`, **not** `PASS`. `all(... for r in [])` returns true, so a
naive implementation would have shown seven green gates over a dataset containing nothing —
which is indistinguishable from seven working gates. `NOT_MEASURED` never counts toward
`all_gates_pass`.

`player_independent_split_supported = false`. Reported false, not claimed otherwise: with zero
approved samples there is no player graph to partition.

## Nine-class check

| class | approved samples |
|---|---|
| smash, drop, clear, drive, lift, net_shot | 0 each |
| high_serve, flick_serve, low_serve | 0 each |

**FAIL** — all nine at zero. No unsupported class entered the manifest.

## The equation

```
  existing approved data :   0
+ new high_serve data    :   0
+ new low_serve data     :   0
= final production set   :   0
```

## What was built, and is ready to run

| artefact | what it does |
|---|---|
| `config/footage_rights_declaration.json` | the gate — empty; schema plus accepted and explicitly-refused rights bases |
| `config/serve_collection_protocol.json` | recording spec, diversity requirements, consent requirement, labelling rules |
| `scripts/collect_serve_candidates.py` | gated ingest; **reuses** the existing contact detector; emits `CONTACT_REVIEW_REQUIRED` rather than guessing a contact frame; never assigns a serve subtype |
| `scripts/integrate_serve_annotations.py` | merges `APPROVED` decisions into `production_9class_v1`, rebuilds match-disjoint splits, reports the eight gates tri-state |
| `tests/test_serve_collection.py` | **20 tests, 20 passing** — every gate driven in both directions |

The tests matter here more than usual: both gates currently refuse 100% of input, which is the
state in which a broken gate is invisible. So each refusal test has a partner that feeds the
gate a synthetic input that *ought* to pass and asserts it does. Those synthetic declarations
and decisions are built in memory and never written to `config/` or `data/`.

One test worth noting: a duplicate physical serve **fails** the duplicate gate rather than
being silently de-duplicated. A reviewer deciding the same event twice is a defect in the
review feed, and quietly keeping one of the two would hide it.

## What must happen next, in order

| # | action | who | unblocks |
|---|---|---|---|
| 1 | Declare rights for any footage you own — fill `config/footage_rights_declaration.json` | **you** | lets the pipeline ingest anything at all |
| 2 | Record dedicated serve sessions: ≥8 players, ≥4 sessions, ≥2 camera positions, **30 fps**, both service courts, flight visible for 15 frames after contact | **you** | the only route to 500–1,000 per class |
| 3 | Obtain written player consent for commercial use | **you** | CC BY-style copyright does not convey likeness rights |
| 4 | Run `scripts/collect_serve_candidates.py` | agent | 31-frame candidates with full provenance |
| 5 | Review candidates in Roboflow — label-blind, from the temporal sequence | reviewer | `high_serve` / `low_serve` decisions |
| 6 | Run `scripts/integrate_serve_annotations.py` | agent | `production_9class_v1` |
| 7 | **Separately**: resolve the seven non-serve classes, whose only source is licence-blocked | you + counsel | the other 7 of 9 classes |

Step 7 is not optional and is not downstream of the serve work. Even a perfect serve
collection leaves seven classes empty.

## Nothing was altered

Taxonomy unchanged at 9 classes. Reviewer registry, BFMD policy, checkpoints and every source
dataset untouched. The existing manifest was not overwritten. **No split files were written** —
empty `train`/`val`/`test` files would read as a shipped dataset that happens to be empty. No
training was started.
