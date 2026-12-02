# Overview showed 5 players on a four-player doubles match (2026-11-05)

Analysis: **`upload_fbc41c248c`**, the WhatsApp clip `WhatsApp Video 2026-08-31 at 17.07.07 (1).mp4`. It was re-analysed on 2026-11-05 at 00:56 through the local path: 1,281 frames, 42.7 s, identity layer match mode `doubles`.

## The counts

| What | Count | Source |
|---|---|---|
| Raw ByteTrack tracker ids | **11** | ids 1, 2, 3, 5, 6, 9, 11, 13, 16, 17, 18 (`player_identity_summary.raw_tracks`) |
| Identity-layer identities / participants | 8 / **5** | P1 [1], P2 [2], P3 [3], P4 [5], P6 [13, 17]; non-participants P5 [11], P7 [16], P8 [18] |
| Canonical players (doubles slots) | **4** | D1 near: 2 → 11 → 16 · D2 near: 1 · D3 far: 3 · D4 far: 5 → 18 |
| Detections | 5,609 | per-frame player records |
| Not assigned to a player | **630** | court invalid 561, third in half 61, out of court 8 |

**The fifth player is a false positive.** P6 (trackers 13 and 17) stands still at about (6.4 m, 0.1 m), just outside the right sideline at the far baseline: most likely a line judge or official. Trackers 6 and 9 earlier in the clip sit at the same spot. It is not a duplicate. The identity layer counted this person as a participant and flagged `PLAYER_IDENTITY_ANOMALY`. The slot layer rejects them as the third body in the far half on every frame.

The second near player is split across trackers 2, 11 and 16. The identity layer counts that player once (P2) and marks 11 and 16 as non-participants. The slot layer keeps the three trackers in one slot.

The court fit is valid on only 196 of 1,281 frames: a residual of about 2.6 m against the 0.5 m limit. That is why 561 detections have no court position. The slot layer keeps a slot holder through those frames (HELD_BLIND) and admits nobody new.

## Exact source of the discrepancy

1. **Where it's computed.** Overview's "Players detected" was `len(analysis["players"])` in `streamlit_app/dashboard/views/overview.py` (`_video_facts`). It counted the identity layer's **participants** (5), not raw ByteTrack ids, detections or slots.
2. **Why the slots weren't used.** The four-slot view was applied only when an analysis was *loaded from disk* (`pipeline_service.load_analysis`). A **fresh run's result** went straight into `st.session_state["analysis"]` from the analysis script's `@@RESULT@@` record (`AnalysisRun._finish`, via `overview.py`, `shots.py` and the Video Analysis page) without the view. So right after an analysis, every page counted 5. After a reload, Players showed 4 while nothing else changed.
3. **Two more counts disagreed.**
   - Reports' "Players" and Performance's "Players detected" counted **distinct attributed contact hitters**. On doubles those are court halves (PLAYER_01 is the far half), a different quantity under the same name.
   - The Court page keyed any detection without a canonical player as `track_<id>`, so a rejected person could still appear there.
4. **Nothing was stale or cached.** The stored analysis was read correctly; it simply wasn't normalised.

## The fix

**One source of truth, `doubles_slot_service.player_counts(analysis)`:**
- Canonical players, as built by `doubles_slot_service.view()`: four doubles slots (D1–D4), or two singles slots (S1 near, S2 far).
- Beside them, as diagnostics: raw tracker ids, identity-layer participants and identities, detections, and rejected detections by reason.
- Nothing is hardcoded. The count is the number of slots that held a player. If a slot never fills, the count is lower and reported `PLAYER_COUNT_UNCERTAIN`.

**The view at the dashboard's entry, idempotent and in memory.** Stored analyses are never rewritten.
- `dashboard/app.py` normalises the session analysis and writes it back, whatever put it there: a fresh run, a load, or an older session.
- `dashboard/state.context` applies it too, so every page's context is canonical.
- `player_performance_service.all_bundles` applies it, so any caller (Reports, the coach, comparison) gets the canonical bundles.
- `pipeline_service.AnalysisRun._finish` returns the viewed result.
- `list_analyses` shows the canonical count in the analysis picker.
- `player_identity_service.resolution_for_session` (frame annotation) already used it.
- **`load_analysis` returns the stored file unchanged again.** On 11-04 it applied the view, which broke the project rule that loading returns exactly what the run wrote. The entry points above now do that job.

**Every page reads it:**
- **Overview:** "Players detected" comes from `player_counts`, with two lines beneath it: "Players: 4 of 4 canonical doubles player slots…" and "Raw tracking: 11 raw tracker ids · 5 identity-layer participants · 630 detections not assigned to a player (…)".
- **Reports and Performance:** `players_detected` is the canonical count when slots exist. The old quantity is kept as `players_with_attributed_contacts`, and Reports adds `players_source`. Analyses without a match mode keep their old value and meaning.
- **Court (`match_visuals_service.court`):** a detection the loader annotated with no canonical player is not drawn as a player.
- **Players, Coach, Compare and Performance:** already read `ctx`, which is now always canonical. Patterns and Film Room label contacts by court half and name no players.

**Singles.** `src/doubles_slots` now takes a layout:
- singles uses one slot per half (S1 near, S2 far), with the same persistence, re-ID, blind-frame and duplicate rules;
- a second in-court person in a half is rejected `SECOND_IN_HALF`;
- roles (front/back) exist only in doubles;
- singles documents are cached as `outputs/doubles_slots/<id>.singles.json`;
- an analysis with no match mode (made before the identity layer) is left exactly as stored.

**Labels.** The slots now use the dashboard's default "Player N" (an ordering, never a claim about a person): Player 1–2 the near pair, Player 3–4 the far pair, Player 1/2 in singles. The side is its own column in the slot table. On 11-04 they were "Near 1" … "Far 2". The project's display rule (`test_player_display_names::test_41`) is that a default label is "Player N".

## The court-count warning

> "93.5% of frames have two or more players on both halves; 0% have exactly one on each."

This is the **expected doubles metric**, not a counting bug, and the measurement is unchanged.
- **Where it comes from.** `contact_stroke_service.discipline()` (fingerprint-frozen; not edited) uses the per-shot court and the pose feet. It calls the match DOUBLES when at least 25% of resolvable frames hold 2+ in-court players on both halves.
- **Reproduced exactly:** 1,196 of 1,279 resolvable frames (93.5%) are doubles-shaped and 0 are singles-shaped. A four-player match should give 0% one-per-half, and the DOUBLES verdict is correct.
- **What else it shows:**
  - The measure's in-court margin is generous (25% of court width and 30% of length beyond the lines). It therefore also counts the official in the far-right corner: 35.7% of frames have **three** in-court people in the far half.
  - About 6% of frames read as 1 + 3 or 1 + 2: half-assignment wobble from the per-shot court.
  - So it is a format signal, not a player count. It does not change the verdict, and it is not what Overview counts.

## Pages verified on `upload_fbc41c248c`

Streamlit AppTest, with the raw stored result in the session exactly as a fresh run leaves it:

| Page | Players shown |
|---|---|
| Overview | **4**, with the raw diagnostics line beneath |
| Players | four cards, D1–D4 |
| Court | four heat maps: Player 1–4 |
| Reports | **4** |
| Coach, Compare, Performance | the same four; no P-number, no `track_` key |
| Patterns, Film Room | no error; they name contacts by half, not players |

Every stored analysis with a match mode now shows its canonical count:

| Analysis | Mode | Stored | Canonical | Raw ids | Identity participants |
|---|---|---|---|---|---|
| upload_fbc41c248c | doubles | 5 | 4 | 11 | 5 |
| upload_7c6a4df767 | doubles | 8 | 4 | 24 | 8 |
| upload_85833c4c32 | doubles | 8 | 4 | 24 | 8 |
| upload_acde4ff912 | doubles | 4 | 4 | 6 | 4 |
| upload_d2b85d71d6 | doubles | 4 | 4 | 4 | 4 |
| upload_0fa84e5a3b | singles | 7 | 2 | 31 | 7 |
| upload_e71385c3da | singles | 3 | 2 | 19 | 3 |
| upload_0e46ae10d1 | singles | 2 | 2 | 8 | 2 |
| upload_84103b506e | singles | 2 | 2 | 8 | 2 |

Eight older analyses have no match mode and keep their stored count.

## Tests

`tests/test_doubles_slots.py` now has **24 tests, all passing**. New or rewritten this round:
- **18:** every stored doubles and singles analysis shows its canonical count. No frame has more than the expected players or more than a half's capacity; raw diagnostics stay reachable; no stored file is written.
- **19:** the screenshot analysis, pinned while its records are the 1,281-frame run:
  - 4 canonical, 11 raw, 5 identity participants, rejected detections counted;
  - the corner person's trackers 6, 9, 13 and 17 hold no slot;
  - Court shows only D1–D4.
- **20:** a finished run's result gets the canonical view (the bug itself).
- **21:** singles with an umpire and a coach present shows two players (S1, S2), with SECOND_IN_HALF rejections.
- **22:** every page reads the same canonical players, from the raw analysis or the viewed one: bundles, `player_counts`, Court, Reports and the performance summary.
- **23:** an analysis without slots keeps its old counts and meaning.
- **16 and 18:** rewritten for the new premises. Singles now gets slots, and your re-run of `upload_7c6a4df767` (now 3,570 frames, 8 stored players) replaced the version 11-04's test pinned.

**Affected dashboard, report and identity suites** (19 modules): 662 passed, 10 failed on the first run. Three of those were mine and are fixed:
- `test_player_identity_layer::test_20`: a crash in `canonical_mode` on a dict-valued match mode;
- `test_interactive_dashboard::test_64`: loading must return the stored file;
- `test_player_display_names::test_41`: default labels are "Player N".

The remaining seven fail identically with the HEAD (11-04) versions of every file changed today:
- **One predates this work:** `test_coach_dashboard::test_16`.
- **Six fail because of last night's re-analysis.** Each renders "the newest stored analysis" and assumes its players are raw tracker ids or that its video has a SHA-256 filename. `upload_fbc41c248c` was a September raw-track run until 00:56; it is now an identity-layer doubles analysis made from a Desktop path.
  - `test_coach_dashboard::test_61`
  - `test_player_display_names::test_44`, `test_46`, `test_49`
  - `test_coach_dashboard_unified::test_52`
  - `test_interactive_dashboard::test_28`

  These tests were not edited. Their fix is to point them at a fixed raw-track analysis rather than "the newest one"; that is the test owner's call.

**Full guarded regression `canonplayers_RUN_20261105T020409`: VALID_PASS, now the current record.**
- 88 of 88 modules ran: 3,571 passed, 4 failed, 0 new failures. The 4 failures are the standing baseline.
- `tests/test_doubles_slots.py` passed 24 of 24 within it.
- The restricted-video guard covered 136 processes with 0 access attempts.
- It supersedes `doubleslots_RUN_20261104T045613`.

## The running-server crash (AttributeError: no attribute `player_counts`)

**Cause.** A dashboard that was already running when `doubles_slot_service.py` changed kept the old copy of that module. Streamlit reloads a changed module only when its file is under the main script's folder (`streamlit_app/dashboard/`) or on `PYTHONPATH`. So the edited Overview page was reloaded, while the service it calls was not.

**Fix.**
- `scripts/streamlit_entry.py` (every launcher's Streamlit entry) now puts the project root on `PYTHONPATH`. Every imported project module (`src/`, `streamlit_app/services/`, …) is therefore watched and reloaded on change.
- Streamlit's default blacklist (`**/.*`, `**/site-packages`) keeps `.venv313` out.
- The two dashboards started by this session (8538 evaluation, 8540 local) were restarted through it, and both answer healthy.
- **Trade-off:** editing a project module while a server runs now reloads that module, so anything cached at module level is rebuilt.

**Tests.** `tests/test_streamlit_entry.py` has 4 tests, all passing; it is registered in the runner from the next run. They cover the reset filter, which modules are watched, and that every launcher uses the entry point.

## Files

- **Changed:**
  - `src/doubles_slots/assign.py`, `validate.py` and `run.py`: layouts, singles, the per-mode cache and the "Player N" labels.
  - `streamlit_app/services/doubles_slot_service.py`: `canonical_mode`, singles, `player_counts`, notices.
  - `streamlit_app/services/pipeline_service.py`: `_finish` view; `load_analysis` returns the stored file; the picker count.
  - `player_identity_service.py` and `player_display_service.py`: S-keys.
  - `player_performance_service.py`: `all_bundles` view.
  - `match_visuals_service.py`: Court excludes rejected detections.
  - `match_report_service.py` and `performance_summary_service.py`: the canonical count, plus `players_with_attributed_contacts`.
  - `streamlit_app/dashboard/app.py`: session normalisation.
  - `state.py`: the view in `context`.
  - `views/overview.py`: the count and the diagnostic lines.
  - `views/players.py`: the rejection legend.
  - `tests/test_doubles_slots.py`.
- **Rollback:** `outputs/stroke_classification/rollback/canonical_players_20261105/before/` holds the git-HEAD (d516b48) version of each changed file, with `SHA256SUMS_HEAD.txt`.
- **Unchanged:** models, thresholds, datasets, taxonomy, stored analyses, the identity layer, `contact_stroke_service.py`, the production flags (rollout LEGACY_ALL_OFF, release INTEGRATED_DISABLED) and TRAINING_BLOCKED.
