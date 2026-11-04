# Contact detection: production rollout, observability and rollback

**For:** the project owner, and whoever operates the coach dashboard.

**Date:** 2026-10-11.

**Today:**

- **Live state:** `LEGACY_ALL_OFF`.
- **Release state:** `INTEGRATED_DISABLED` (`scripts/contact_release_gates.py`). All software gates pass, including a valid full regression: `r4_RERUN_20261011T053502`, 55 / 55 modules, 0 new failures (`CONTACT_PRODUCTION_READINESS_AUDIT.md` §7). The independent dataset is the next blocker.
- **What changed in production:** nothing. No flag, route, service or process.

**This document is the plan, and a record of what was tested.** It extends `PRODUCTION_ROLLOUT_AND_ROLLBACK.md` (round 3), which still holds for the cache key, the fallback reasons and the human-review design. It adds:

- the release-gate state machine;
- the observability fields;
- a six-stage rollout, one component at a time;
- a gap: the best-evaluated arm is not what the dashboard would display.

## 1. Release states and gates (`src/contact_events/release_gates.py`)

**Command:** `python -X utf8 scripts/contact_release_gates.py` → `outputs/contact_stroke/production_readiness/release_gates.json`.

The state is derived from recorded evidence only, in this order:

| state | when |
|---|---|
| `IMPLEMENTATION_INCOMPLETE` | a software gate fails: the regression suites, runtime verification or rollback drill |
| `INTEGRATED_DISABLED` | the software passes; the independent dataset is not `READY` |
| `READY_FOR_INDEPENDENT_EVALUATION` | the dataset check is `READY`; no independent result yet |
| `VALIDATION_FAILED` | an independent, rights-cleared result exists and the arm failed the authorised criteria |
| `PRODUCTION_READY_PENDING_APPROVAL` | it passed, singles and doubles are documented, there is no open CRITICAL defect; activation is not approved |
| `PRODUCTION_ENABLED` | your recorded activation approval as well |

**Tested:** `tests/test_contact_production_pipeline.py` test 13 walks every transition with temporary evidence files.

**The gates that fail today:**

- the acceptance criteria are not authorised;
- there is no rights-cleared independent dataset;
- the independent evaluation was not run;
- there are open CRITICAL defects D1, D2 and D4;
- there is no activation approval.

## 2. The components, their switches and dependencies

| # | component | switch | depends on | what a coach would see |
|---|---|---|---|---|
| 1 | flagged route | `route` in `config/contact_dashboard_integration.json` | — | nothing while every flag is off: proven identical to legacy, including on a fresh upload |
| 2 | per-shot court | `court_policy: shot_consensus` | 1 | different contacts, strokes and rallies: arm B |
| 3 | court / identity alignment | `config/court_identity_alignment.json` `enabled` | 1, 2 | which persistent player a contact is attributed to |
| 4 | shuttle trajectory | `shuttle_trajectory` | 1 | an added block (observed / predicted / rejected points) |
| 5 | temporal contact events | `temporal_contact` | 1 | an added block: CONFIRMED / CANDIDATE / REJECTED / UNVERIFIABLE events. **It does not change the contact list (defect D6)** |
| 6 | doubles attribution | `doubles_attribution` | 1, 2, 3 | an added block: hitter or UNKNOWN |
| — | diagnostics | `contact_diagnostics` | 1 | operator only, never coach-facing |

**Defect D6 (MAJOR): the evaluated arm is not the displayed one.** The development harness scored arm G on the event detector's CONFIRMED events. With every flag on, though, the dashboard's contact list stays the served per-run events (arm B).

**Shipping G's behaviour therefore needs a new display switch:** contact source = CONFIRMED events, with CANDIDATE and UNVERIFIABLE labelled as such.

- It does not exist.
- It needs your approval, because it changes the protected view or the router's output contract.
- **It must be evaluated as arm G.** Until then, enabling component 5 adds information but does not change the false-contact rate a coach sees.

## 3. Observability (§11), every field privacy-safe

**Where the signals come from:**

- **Per flagged result:** `contact_monitoring/1`, also logged as one JSON line (`event: contact_monitoring`, logger `contact_analysis_router`).
- **Per process:** the route decision (`event: contact_route_decision`).
- **What the legacy route emits:** nothing new. It is unchanged.

| brief item | field | verified on |
|---|---|---|
| processed videos | one monitoring line per analysis; `video` = `vid_` + a sha256 prefix | sandboxed fresh upload |
| failed videos / layers | `failed_layers`; `frame_geometry_status` `UNAVAILABLE` with `frame_geometry_reasons` (`VIDEO_NOT_AVAILABLE`, `VIDEO_NOT_DECODABLE`) | runtime verification probes |
| decode and timestamp failures | `frame_geometry_reasons`; `timeline.{source, mapping, timing_class, gaps, flags}`; `timebase.timestamp_gaps` | VFR regression test (FineBadminton 0025) |
| camera cuts | `camera_shots` | new this round |
| court rejections | `court_abstentions` by reason; `frames_suppressed_no_court` | flipped-court probe |
| shuttle coverage and discontinuities | `shuttle.{observed_share, trajectory_breaks, fragments}` | fresh upload |
| candidate and confirmed counts | `candidate_outcomes`; `contact_events.counts`; `duplicates_merged` | fresh upload |
| abstention and unknown rates | `contact_events.abstention_share`; `attribution.{unknown, unknown_share, unknown_reasons}` | production pipeline test 15 |
| latency | `timing.processing_s`, `frames` | fresh upload. It sits under `timing` so it never makes two identical analyses compare different (a defect found and fixed this round) |
| fingerprints and flags | `flags_fingerprint`, `analysis_path`, `court_policy_effective`, `court_policy_fallback`, `court_identity_consistency` | all |

**What never appears:** a path, a file name, a raw video id, a player name, or per-frame data (production pipeline test 15; flagged integration test 07; the upload check found no path in its outputs).

**Delivery:** the signals are log lines today. Collecting them into an alert channel is an operator decision, and nothing is sent anywhere.

## 4. Staged rollout: one component at a time

**Each stage needs:**

- the release gates for that component;
- your recorded authorisation (`outputs/contact_stroke/production_change_authorisations.json`);
- a rollback rehearsal before it starts.

**The order follows the dependencies** and the development evidence: the court first, because it was the only recall gain.

| stage | what | entry criteria | watch | exit / rollback trigger |
|---|---|---|---|---|
| 1. shadow | flagged route + all components in a **separate** process (an env-override instance, never 8502's coach-facing one) on new rights-cleared footage | owner approval for the shadow instance | every §3 field against legacy, per video | any `failed_layers`; any `frame_geometry_status` other than `VALID`; an abstention share above what the evaluation measured |
| 2. independent evaluation | `final` once, all arms | dataset `READY`, criteria and consumption authorised | — | an arm fails → `VALIDATION_FAILED`, and that component stops here |
| 3. court (components 1 + 2) | coach dashboard on `shot_consensus` | B passed; D1 closed by it | false contacts per minute against B's upper bound; court abstentions; fallbacks | two consecutive analyses above the bound, or any fallback storm → §5 |
| 4. alignment (3) | the aligned bridge | identity evaluation passed (reviewers exist) | `court_identity_consistency`; alignment abstentions | any `POLICY_MISMATCH` while applied → §5 |
| 5. events (4 + 5 + the D6 display switch) | CONFIRMED events shown, CANDIDATE / UNVERIFIABLE labelled | G passed, **including ≤ 2 false contacts per minute (D4)**; D6 built and evaluated | `contact_events.abstention_share`; observed share | abstention above the evaluated upper bound → §5 |
| 6. attribution (6) | hitter or UNKNOWN, with human review | attribution evaluated with hitter labels; the review workflow exists | `unknown_share`, reviewer overrides | UNKNOWN share or overrides above the evaluated rate → §5 |

**`PRODUCTION_ENABLED`** is set only when every enabled component has passed its stage and the activation approval is recorded.

## 5. Rollback: procedure and what was tested

**The procedure is unchanged from round 3** (`PRODUCTION_ROLLOUT_AND_ROLLBACK.md` §7). In outline:

1. **Restore the three files to their defaults,** or delete them. Missing or invalid means off.
2. **Unset the three environment overrides.**
3. **Restart only the confirmed coach-dashboard process.**
4. **Verify:**
   - `contact_rollout_gate.py` → `LEGACY_ALL_OFF`;
   - `contact_stroke_baseline.py verify` → exit 0;
   - `tests/test_production_readiness.py` test 06.

**To remove the wiring:** restore `outputs/contact_stroke/rollback/views_contact_stroke.pre_wiring.py` (sha256 `6d01f8bf…`).

**Tested this round:**

| test | what it proves | result |
|---|---|---|
| production readiness test 06 (the drill) | everything on, then the shipped files re-read: the output equals the legacy result taken before; route legacy; gate `LEGACY_ALL_OFF` | pass |
| runtime verification (fresh processes, real dashboard script) | default, missing, malformed and flagged-off configurations render legacy; invalid video, decoder error and flipped courts abstain; caches never cross | **10 / 10** |
| sandboxed upload-to-output (`scripts/upload_path_verification.py`) | the dashboard's own upload → analysis subprocess → stored analysis → rendered page. Legacy equals the service; flagged-off equals legacy; every flagged layer runs; the operator's folders are unchanged | **9 / 9** |
| flagged integration test 08 | a video's flagged result does not depend on what ran before it | pass, after the latency fix |

**What a rollback never touches:**

- stored analyses, identity data, the data-usage registry, plan v1;
- the consumed final-test record, the frozen service, the stroke fingerprint, the external-validation manifest.

## 6. Human review for uncertain hitters

**The design is unchanged** (round 3, §6): every UNKNOWN goes to a blind reviewer, who draws the hitter box. The answer is stored as a correction and never overwrites the model.

**The latest development figure:** G's doubles events got a track **8.8 %** of the time (10 / 113). So in doubles, review is the normal path, not the exception.

**The workflow does not exist**, and stage 6 cannot start without it.

## 7. Follow-up work outside this round's authority

1. **The D6 display switch** (§2).
2. **8502:** an owner-approved restart without `HYBRID_IDENTITY_CONFIG`, to return the coach dashboard to the production configuration and load the current code (D5).
3. **Perception and the shot court:** whether the tracker and identity post-pass should use the per-shot court (`COURT_GEOMETRY_AND_IDENTITY_ALIGNMENT.md` §3).
4. **The contact annotation tool and the review workflow** (`CONTACT_GROUND_TRUTH_AND_DATA_GOVERNANCE.md`).
