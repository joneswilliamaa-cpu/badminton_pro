# Contact analysis: production rollout and rollback

**For:** the project owner and whoever operates the coach dashboard.

**Date:** 2026-10-11.

**Today:**

- **State:** the live state is `LEGACY_ALL_OFF` (`python scripts/contact_rollout_gate.py` → exit 0, no violations).
- **Gate:** every feature is `BLOCK` for production. None has an owner authorisation, and none of the evaluated ones has an independent evaluation.
- **This document is a plan.** Nothing in it has been enabled.

## 1. The switches, their dependencies and their evidence (`src/contact_events/rollout.py`)

| feature | switch (file) | requires on | evidence before production | what it changes |
|---|---|---|---|---|
| `dashboard_route_flagged` | `route` (`config/contact_dashboard_integration.json`) | — | authorisation | nothing while every flag is off (the flagged entry returns the legacy analysis) |
| `court_policy_shot_consensus` | `court_policy` (`config/contact_production_flags.json`) | route | authorisation + **E0 evaluation** | `contact`, `stroke`, `rally`, `events` |
| `court_identity_alignment` | `enabled` (`config/court_identity_alignment.json`) | route, court policy | authorisation + **identity evaluation** | which persistent player a contact is attributed to |
| `shuttle_trajectory` | flags file | route | authorisation | adds a block |
| `temporal_contact` | flags file | route | authorisation (no model exists; outcomes only) | adds blocks |
| `doubles_attribution` | flags file | route, court policy, alignment | authorisation + **attribution evaluation with hitter labels** + **a human-review workflow for UNKNOWN hitters** | adds a block |
| `contact_diagnostics` | flags file | route | authorisation; operator / trial only | adds a block |

**How the gate decides:**

- It reads the configuration and the recorded evidence, and writes nothing.
- An evaluation counts only if its file says `dataset_independent: true` and the arm's `acceptance.passed` is true.
- An authorisation counts only as an `APPLIED` entry naming the feature in `outputs/contact_stroke/production_change_authorisations.json`.

**Proven in production-readiness test 05:**

- The dependencies are checked on their own: for example, attribution without alignment is `DEPENDENCY_OFF`.
- A non-independent evaluation is never counted.

## 2. Fallback to legacy (runtime, already in place and tested)

**Every doubt routes to the unchanged legacy analysis:**

- a missing or malformed integration file;
- a malformed or incompatible flags file;
- an unimportable entry point.

The reason codes are `INTEGRATION_CONFIG_INVALID`, `EXPERIMENTAL_CONFIG_INVALID`, `EXPERIMENTAL_CONFIG_INCOMPATIBLE` and `FLAGGED_ENTRY_UNAVAILABLE`.

**Inside the flagged route, failures stay contained:**

- **The per-shot court fails:** the legacy court runs instead (`court_policy_fallback`).
- **A layer fails:** that block reads `LAYER_FAILED` and the rest is unaffected.
- **The video can't be read for its frame size:** the per-shot courts abstain and nothing is guessed.

**Verified in fresh processes** (`scripts/runtime_verification.py`; `PRODUCTION_READINESS_AUDIT.md` §3):

- the real dashboard script renders the legacy output in every configuration scenario;
- invalid video, decoder error and flipped courts all abstain safely.

## 3. Caches

**Two cached functions, two caches:**

- `_analysis` (legacy, unchanged);
- `_flagged_analysis` (flagged).

**The flagged key** is a sha256 over:

- route and router version;
- video identity: the session and the dashboard's content key;
- every flag and its fingerprint;
- the court-policy id and the rule, plan and geometry versions;
- the alignment configuration and versions;
- both checkpoints' sha256 and the model versions;
- the contract and layer versions;
- a labels digest.

**No path or name enters it.** Failed results are never cached. Both config files are read once per process, so a restart applies a change and empties both caches. Details: `DASHBOARD_CACHE_AND_COURT_CONSISTENCY.md`.

## 4. Structured, privacy-safe diagnostics

**Route decision** (logger `contact_analysis_router`, INFO): one JSON line per process per distinct outcome, carrying:

- `event: contact_route_decision`;
- route and reason;
- integration status;
- flags fingerprint.

There are no paths and no names (test 07).

**Per flagged result** (`contact_monitoring/1`, also logged as `event: contact_monitoring`), counts only:

- the video as a sha256 prefix;
- analysis path and flags fingerprint;
- contacts, and contact state;
- court-policy effective and fallback;
- court abstentions by reason, and frames suppressed;
- frame-size status;
- timebase source and timestamp gaps;
- candidate outcomes;
- attribution attributed / unknown by reason, and `needs_human_review`;
- identity-alignment outcome and court/identity consistency;
- failed layers.

**It is labelled `is_signal_not_accuracy`.**

**Trial outputs** (`scripts/doubles_contact_trial_run.py`) pass `check_private`: no path, no source name, no `stable_player_id`.

## 5. Monitoring plan: what to watch once anything is enabled

**These are review signals, not accuracy.** Accuracy comes only from the independent evaluation.

| signal | source | review trigger (declared; to be confirmed after the evaluation) |
|---|---|---|
| false contacts | `contacts` per scored minute vs the evaluation's FP/min | above the evaluated upper bound for two consecutive analyses → human review of those analyses |
| missed contacts | `CONTACT_UNCERTAIN` and `NO_CONTACT_BELOW_THRESHOLD` counts; rallies with no contact | a rally with shuttle evidence but no contact → review queue |
| timestamp errors | `timebase.timestamp_gaps`; timing class | any VFR / gapped video on the index-over-fps path → flag, show presentation-time warning |
| court-policy abstentions | `court_abstentions`, `frames_suppressed_no_court` | share of frames suppressed above the evaluation's rate → review; `FRAME_SIZE_UNREADABLE` → operator alert |
| attribution errors | attribution `unknown` by reason; alignment abstentions | every UNKNOWN and every `MARGIN_NARROW` hitter goes to human review (§6); reviewer overrides are logged as corrections |
| fallbacks / failures | `court_policy_fallback`, `failed_layers` | any occurrence → operator alert; repeated → roll back (§7) |

**Delivery.** These are structured log lines today. Collecting them into a dashboard or alert channel is an operator decision, and nothing is sent anywhere.

## 6. Human review for uncertain hitter attribution

**Doubles attribution names a track only when the evidence is unambiguous.** Everything else is UNKNOWN, with reasons. On the development doubles it named a track for about 7 % of contacts.

**For production:**

1. **Queue for review:** every UNKNOWN and every `MARGIN_NARROW` contact (`needs_human_review` in monitoring).
2. **Blind review:** the reviewer sees the contact frame and its neighbours, and picks the hitter by drawing a box, the same act as the `contact_hitter_label/1` annotation. The model's guess is not shown.
3. **Storage:** the answer is stored as a correction with reviewer id and time. It never overwrites the model's output and never enters training without the training gate.
4. **Coach display:** coach-facing numbers count only reviewed or `MARGIN_CLEAR` attributions, and say how many were reviewed.

**This workflow does not exist yet**, and the gate blocks `doubles_attribution` until it does.

## 7. Rollback: the procedure, tested

### 7.1 Switch everything off (seconds, no code change)

1. Restore the defaults:
   - `config/contact_dashboard_integration.json` → `"route": "legacy"` (or delete the file);
   - `config/contact_production_flags.json` → `court_policy: production_first_valid`, the four booleans `false` (or delete);
   - `config/court_identity_alignment.json` → `"enabled": false` (or delete).
   A missing default file means off, and an invalid file means off.
2. Unset `CONTACT_DASHBOARD_INTEGRATION`, `CONTACT_PRODUCTION_FLAGS` and `COURT_IDENTITY_ALIGNMENT` in the dashboard's environment, if set.
3. Restart **only the coach dashboard process you have confirmed** is this project's. Never kill by port alone.
4. Verify:
   - `python scripts/contact_rollout_gate.py` → `LEGACY_ALL_OFF`, exit 0;
   - `python scripts/contact_stroke_baseline.py verify` → exit 0;
   - `python tests/test_production_readiness.py` → test 06 passes.

### 7.2 Remove the wiring (minutes)

1. Copy `outputs/contact_stroke/rollback/views_contact_stroke.pre_wiring.py` over `streamlit_app/dashboard/views/contact_stroke.py`. Its sha256 is `6d01f8bf…`, the recorded baseline.
2. Mark the view's authorisation `REVERTED_NOT_APPLIED`.
3. Restart, then run `verify`, which should exit 0 with no changed file.

### 7.3 The drill (production-readiness test 06, passing)

In one process, through the real coach view:

1. **Enable:** route flagged, every flag on, alignment on. The result carries the flags, alignment `applied: true` and monitoring.
2. **Roll back:** re-read the shipped files.
3. **Check:** the result is **identical to the legacy result taken before**; no experimental key; route legacy; flags default; alignment off; gate state `LEGACY_ALL_OFF`.

### 7.4 What a rollback never touches

- **Never touched:**
  - stored analyses;
  - identity data and resolutions;
  - the data-usage registry and plan v1;
  - the consumed final-test record;
  - the frozen service;
  - the stroke fingerprint and the external-validation manifest.
- **Never deleted:** trial and dry-run outputs.

## 8. Suggested stages (each needs its own authorisation)

1. **Shadow:** flagged route in a separate trial process, never the coach-facing one. Compare monitoring signals with legacy on new footage.
2. **Independent evaluation:** arms A / B (+ alignment, attribution where labels allow) on the frozen held-out set (`CONTACT_EVALUATION_READINESS.md`).
3. **Limited production:** only features the gate ALLOWS, behind the human-review workflow for attribution.
4. **Production:** after a monitoring period with no rollback trigger.
