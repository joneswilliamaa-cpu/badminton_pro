# Player Identity V6: production readiness

**Status: `NOT_READY_FOR_PRODUCTION`.**

Production stays `legacy`. V6 ships as an opt-in candidate with both of its new evidence
sources OFF, which makes `mode: v6` byte-identical to V5.1 until an owner approves a model.

Source: `scripts/player_identity_v6_readiness.py` →
`outputs/player_identity_benchmark/V6_READINESS.json` (and a copy at
`PRODUCTION_READINESS.json`), evaluated 2026-10-07T18:41:32.

| | count |
|---|---|
| PASS | 10 |
| FAIL | 3 |
| BLOCKED | 9 |
| NOT_EVALUATED | 12 |
| **mandatory gates** | **34** |

The rule is recorded in the artefact and was not relaxed to reach a verdict:
`PRODUCTION_READY only if all 34 mandatory gates are PASS; BLOCKED and NOT_EVALUATED are not
PASS; nothing is relaxed to reach it`.

---

## 1. The three things that decide this

**No arm is admissible.** The ablation (`PLAYER_IDENTITY_V6_BENCHMARK.md`) returned
`NO_ADMISSIBLE_ARM`: the embedding arm changes nothing, and the jersey arms buy the first
material camera-cut recovery since V5 at the price of 2 wrong same-team links. So V6 was never
frozen, the final test was never scored, and the 12 gates that can only be measured on a scored
final test are `NOT_EVALUATED` rather than guessed at.

**No human ground truth exists.** One active reviewer, none holding
`player_identity_annotation`. Gates 01–05 are BLOCKED by a fact about the project, not by
anything in the code. Every number in every V6 report is measured against **model-made** labels
and is labelled as such.

**Neither new model is approved.** Both the embedding and the OCR provider sit at
`LICENCE_VERIFIED_NOT_APPROVED` with `approved_by: null`. Approval is the owner's decision, so
gates 06–07 are BLOCKED. This is why the shipped configuration has them off.

None of this is a defect in V6. It is V6 reporting honestly that the evidence needed to promote
it does not exist yet.

---

## 2. Gate by gate

### Human verification — gates 01–05, BLOCKED

| gate | criterion | evidence |
|---|---|---|
| 01 | two distinct ACTIVE reviewers labelled the packets independently | 1 active reviewer; 0 with identity scope |
| 02 | both hold `player_identity_annotation` in `config/reviewer_registry.json` | 0 scoped reviewers |
| 03 | every A/B disagreement has a recorded resolution | nothing frozen to disagree about |
| 04 | `FROZEN_HUMAN_VERIFIED_V2.json` pins every label file | file does not exist |
| 05 | the frozen ground truth's sha256 is recorded | `null` |

These cannot be satisfied from inside the repository. They need a second scoped human.

### Model approval — gates 06–07, BLOCKED

| gate | provider | registry status | shipped |
|---|---|---|---|
| 06 | `person_detector_dinov2_backbone` | `LICENCE_VERIFIED_NOT_APPROVED`, `approved_by: null` | `reid.enabled: false` |
| 07 | `qwen3_vl_8b_ollama` | `LICENCE_VERIFIED_NOT_APPROVED`, `approved_by: null` | `jersey.enabled: false` |

Both licences were verified locally (Apache-2.0 in each case; see
`PLAYER_IDENTITY_V6_REID.md` and `PLAYER_IDENTITY_V6_JERSEY.md`). Verifying a licence is not
approving a model, and the registry keeps the two apart. Nothing was downloaded.

### Identity quality — gate 08, FAIL

The one FAIL that is about identity quality rather than bookkeeping.

- The permanent F-V5-1 tests pass: `test_player_identity_v6.py` 25 passed, 0 failed.
- The candidate does **not** meet "0 WRONG same-team cut links and 0 cut false merges on both
  development clips": on `heldout_compilation_560` it has **2 wrong same-team links and 1 cut
  false merge**.

Root cause is traced in `PLAYER_IDENTITY_V6_FAILURE_ANALYSIS.md` (F-V6-1): an impure chain.
Track 33 is one player for frames 20373–20768 and another for 20770–20945; V4 does not split
it, so the chain contains two men. The jersey read is *correct for the half it was taken from*
and is then applied to the whole chain.

**This was not fixed, deliberately.** The defect is in within-shot tracking, upstream of every
piece of evidence V6 adds. Adding a jersey rule that happens to clear these two links on these
two development clips would fit the gate, not the problem. Cross-team merges remain 0 on every
arm and every clip.

### Final-test measurements — gates 09–15, 18–21, 34, NOT_EVALUATED

Twelve gates (same-kit false merges, cross-team false merges, cut recovery, coverage, IDF1,
precision, recall, player count, background false players, switches, fragmentation, and
no-tuning-after-final-test) require a scored human-labelled final test. `v4_test_compilation_900`
is untouched; no identity output of it exists for any version. Each carries the supporting
development numbers in its evidence block so the reader can see what *is* known, clearly
separated from what the gate actually asks for.

`NOT_EVALUATED` is not a soft PASS. It counts against readiness.

### Downstream behaviour — gates 16, 17, 22–27, PASS

| gate | what was checked |
|---|---|
| 16 | singles clips: `video5_s0` 0.8618 vs V5.1 0.8618; `upload_0e46ae10d1` 0.9949 vs 0.9949 |
| 17 | doubles clips: all ≥ V5.1 − 0.02; `heldout_compilation_560` 0.5714 vs 0.121 |
| 22 | kinematic validity: hardening 24/0, V4 29/0, V5.1 24/0, V6 25/0 |
| 23 | stroke ownership keyed by persistent `player_id` (layer test_17, V6 v15) |
| 24 | rally ownership likewise (layer test_18) |
| 25 | dashboard shows persistent identity, never raw track ids — verified by a headless render of a real v6 resolution |
| 26 | the AI Coach states identity certainty **and** that identity is not human-validated |
| 27 | annotation reliability tests, the external-validation suite, and a live sandboxed crash/restart check with the real store untouched |

Gate 22's caveat is kept in the artefact rather than dropped: a speed below the human sprint
record is not the same thing as athletically validated.

Gate 26 deserves one note. The coach reports uncertainty correctly — for example
`PERSISTENT_PLAYER_IDENTITY_PARTLY_UNCERTAIN: ... for 28% of its tracked time the identity is
uncertain ... the identity itself is NOT validated against human-verified ground truth`.
Reporting uncertainty correctly does not make the identities validated. That is still gates
01–05.

### Repository regressions — gate 29, FAIL

Source: `scripts/player_identity_v6_test_suite.py --timeout 2400 --workers 1` →
`outputs/player_identity_benchmark/v6_tests.json`. 129 modules, each invoked **as a script**
(`python src/tests/test_x.py`) exactly as `scripts/run_tests.py` and the V5.1 baseline do, one
at a time in a fresh interpreter. Wall time 13,251 s. 5,802 passed, 30 failed; 108 ok, 19
FAILED, 2 TIMEOUT.

Across all 129 modules there are exactly four differences from the V5.1 baseline:

| module | V5.1 | V6 run | reading |
|---|---|---|---|
| `test_player_identity_v6.py` | absent | ok 25/0 | V6's own tests |
| `test_coach_dashboard_unified.py` | FAILED 51/1 | **ok 52/0** | the baseline's test_48 failure was a parallel-run artefact |
| `test_player_display_names.py` | FAILED 61/1 | **ok 62/0** | same shared display-name store |
| `test_bfmd_contact_recall.py` | absent | TIMEOUT (2400 s) | **the FAIL** |

**Nothing regressed.** The gate fails on one module, and it is worth being precise about what
that module is: `test_bfmd_contact_recall.py` did not exist when the V5.1 baseline was taken, so
it cannot have failed then, so every outcome it has is "new" by the gate's definition. It
exceeded the 2,400 s budget in the suite run and again when re-run alone
(`passes_alone: false`), and it was already recorded as `TIMEOUT` at the same budget in
`targeted_tests.json` by the contact-detection workstream, before V6's suite ever ran. It is
not reachable from any V6 code path.

That is an argument about attribution, not an exemption. The gate is left FAIL. Narrowing it to
"modules that existed at V5.1" would be editing a gate to fit a result, and the reader can see
the attribution here and judge it.

Two further notes on how this artefact was produced, because both affected the numbers:

- **The first attempt used pytest and was discarded.** Invoking these modules through pytest is
  not the same measurement: `_runner.py` runs the tests during collection and then `sys.exit()`
  aborts it, so pytest reports 0/0 with rc 5 for a module the script runner reports as 49/1 with
  rc 0 (`test_bfmd_audit.py`, measured both ways). Scored against a script-run baseline that
  would have invented a repository-wide regression.
- **A child-process encoding bug was fabricating two failures.** `test_bfmd_bridge.py` and
  `test_bfmd_dataset.py` report a BFMD filename containing a fullwidth exclamation mark
  (U+FF01). With stdout on a pipe, Windows Python encodes as cp1252, so each module raised
  `UnicodeEncodeError` inside its own `print` and died before printing its summary — read as "no
  summary" instead of the 45/2 and 34/4 they have reported since V4. Setting
  `PYTHONIOENCODING=utf-8` in the child, as every other subprocess in this repository does,
  restores both to their baseline values. `scripts/run_tests.py` had fixed only the parent half
  of this problem.

### Performance — gate 30, FAIL

Full detail in `PLAYER_IDENTITY_V6_PERFORMANCE.md`. The criterion is V5.1's, unchanged:
identity ≤ 2× V4 ms/frame and end-to-end FPS drop ≤ 1%.

| clip | V4 | V6 shipped | V6 candidate (arm D) | FPS drop | peak RSS |
|---|---|---|---|---|---|
| `upload_85833c4c32` | 2.195 ms/f | 2.221 | **73.795** (33.6×) | 9.2% | 1199.0 MB |
| `upload_0e46ae10d1` | 3.735 | 3.736 | 25.009 | 5.1% | 1143.6 MB |
| `upload_acde4ff912` | 3.057 | 3.852 | 24.107 | 5.3% | 1145.8 MB |

**The gate is scored against arm D, not against the shipped configuration.** The shipped
configuration is within noise of V5.1 (2.221 vs 2.222 ms/f; torch never imported; 0 VRAM), and
scoring that would have been scoring a configuration containing none of the evidence V6 exists
to add. Both numbers are reported; the gate takes the honest one.

Where the cost goes on the worst clip: jersey OCR 234.1 s (92.4% of it) for 125 reads across 23
chains, with **`resolved_by_jersey: 0`** — on that clip the OCR cost bought nothing. Crops and
embeddings are 19.0 s. On the singles clip OCR made 0 reads, which confirms the demand-driven
path works: the cost appears only where a same-kit conflict asks for it.

### Provenance — gates 31–33

**Gate 31, PASS.** Every earlier mode and every V5.1 arm A–F reproduces its stored result
exactly (`v6_reproduction.json`, `reproduction_all_identical: true`). The shared files V6
touched carry documented amendments — 15 in `V3_PREREGISTRATION.json`, 12 in V4's, 8 in V5's —
each with the old hash, the new hash, what changed, why, and the evidence.
`scripts/player_identity_v6_amend.py` refuses to run unless reproduction is all-identical
first, so an amendment cannot be used to paper over a behaviour change. Pinned stroke files
verified by `test_player_identity_layer.py` 31/0. Running the full 129-module suite did not
move any frozen artefact: this gate was re-evaluated after it and still passes.

**Gate 32, BLOCKED.** Every hash is recorded except one, and the missing one is the point:

| | sha256 |
|---|---|
| `src/identity/player_identity_v6.py` | `2b20e78b6a3b5613f98b30b1fb84e37d69522a30b4414be4a6f353f5522266f1` |
| `src/identity/player_identity_v6_evidence.py` | `e0a1d77357615882a2ebeea761b0141af8e1dbc7b3c869d1b91d8cc926ffb853` |
| `src/identity/player_identity_v6_crops.py` | `24352e44be9ffc06e2a867495359b7c0ffd95fd497528f5dd54246eb543ef1d4` |
| `src/identity/player_identity_v5_1.py` | `2fd7d962e658ea0bcb0b894a9ecefa28a8e327756aa3bf912ba46eda18ff3af3` |
| `src/identity/player_identity_v5.py` | `490f36a4a4b2d42ebac74a3ba102e287c9d63065518477f6d97bd47500020b66` |
| `src/identity/player_identity.py` | `7f7602734af27a8588e6952efde068791bd4266df5b1959bb829724e6cdb44c1` |
| `src/identity/player_identity_io.py` | `09b6061889b342f51a4cbd40d1d06c3df8f14c0e3e9c34276854ee51115c8576` |
| `src/config_validation.py` | `5440190b2736258129a7ef9218c38a578c7455a62fb1b08823f5e4a652773745` |
| config | `a5fc068784f06273bc7d0a04c83b5496d7ba26887ada74d8f1a94a9bd3a244a3` |
| config digest, V6 as shipped | `b20792e9bf8eb743` |
| ReID registry / checkpoint | `9dc3786d72acacab…` / `3da646f94f979b8d…` |
| OCR registry / model blob | `a9235917a272ad0f…` / `ed12a4674d727a74…` |
| benchmark script / results | `810b32fc5f36567e…` / `3224193079bb7d0d…` |
| calibration | `f9b6fcf1d4110f1b…` |
| reviewer registry | `07ca8dfd819edacc…` |
| **ground truth** | **`null` — no human ground truth exists** |

**Gate 33, BLOCKED.** `v6_results_final.json` was never written, because V6 was never frozen,
because no arm is admissible. `final_test_identity_outputs: []`. The final test was correctly
never scored — and gate 34 therefore cannot be shown either, which is the right answer rather
than a convenient one.

---

## 3. What would change this verdict

In the order the gates block each other:

1. **A second scoped reviewer and a frozen human ground truth** (gates 01–05). Everything
   measured so far rests on model-made labels; two of the jersey reads show those labels are
   themselves imperfect.
2. **Owner approval of a model** (06–07), or an explicit decision that V6 ships without one — in
   which case V6 is V5.1 and there is nothing to promote.
3. **The impure-chain defect** (08). It is a within-shot tracking problem. Fixing it where it
   lives would also remove the only reason the jersey arms fail DG1/DG3.
4. **The OCR cost** (30). 234 s bought 0 resolutions on the development clip. A pre-check that
   refuses to keep reading a chain whose founding name is still ambiguous would remove most of
   it; `jersey.founding_max_reads: 12` currently pushes the other way, and it was raised on
   development evidence to break a bootstrap deadlock.
5. **`test_bfmd_contact_recall.py`** (29), which belongs to the contact-detection workstream and
   needs a budget that lets it finish.

Until then: production is `legacy`, V6 is a candidate, and `mode: v6` as shipped is V5.1.
