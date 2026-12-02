# Production readiness 003: rollback

For whoever needs to undo BADMINTON-PRODUCTION-READINESS-003 (2026-11-15 to 2026-11-17).
Nothing was committed or pushed, so `git` cannot restore the untracked files; this record can.

**Baseline:**

- branch `main`, HEAD `d516b481483891e650677688f77f74cbfb2548a5`;
- `git status` (short, and with every untracked file listed), branch, HEAD and the full
  unstaged diff as the round found them:
  `outputs/stroke_classification/rollback/production_readiness_003_20261115/`
  (`git_status_before.txt`, `git_status_uall_before.txt`, `branch_before.txt`,
  `head_before.txt`, `unstaged_before.diff`; the staged diff was empty);
- the SHA-256 of every file in `config/` at the start: `config_hashes_at_start.txt`.

**Backups:** a byte-exact copy of every file this round modified is under `before/` in that
folder, at its repository path, taken **before** the first edit. The original hashes are in
`SHA256_BEFORE.txt`; all 41 backups were re-checked against it when this record was
written. Every change, with its reason and its tests, is in `CHANGES.jsonl`.

**Unlike the previous round, no backup was reconstructed.** Two files created in this round
were briefly captured as "backups" by the patch helper when they were edited a second time;
those two copies were removed, because a file that did not exist before the round has nothing
to be restored to. The sweep in section 3 confirms that every file changed since the round
began is either backed up or new.

**This round touched none of these:**

- videos, images, archives, datasets, labels or annotations;
- quarantine copies, checkpoints or model weights;
- consent, rights, reviewer, provenance, licensing or approval records;
- production flag files and the runtime model registry;
- hash-pinned files;
- stored analyses;
- git history.

## 1. Restore everything

```
sh outputs/stroke_classification/rollback/production_readiness_003_20261115/restore.sh .
```

**What the script does:**

1. Copies each backup back and checks the original SHA-256.
2. Deletes each created file, but only if it still has the hash recorded here.
3. Stops at the first mismatch. A file edited after this record is never deleted.

It restores the tree to its state at the start of **this** round. The previous round's work
stays; undo that with its own record (`PRODUCTION_HARDENING_ROLLBACK.md`) afterwards if wanted.

**Run records:** set `REMOVE_RUN_RECORDS=1` to also delete this round's regression run
records. They are evidence, so they are kept by default:

- `outputs/contact_stroke/regression_history/readiness003_RUN_20261115T171220`
- `outputs/contact_stroke/regression_history/readiness003b_RUN_20261116T192547`
- `outputs/contact_stroke/regression_history/readiness003c_RUN_20261116T212520`

**After restoring**, `.dockerignore` and `packaging/PACKAGING_MANIFEST.json` are back to the
bytes they had when this round began.

## 2. Drill

**ROLLBACK_VERIFIED.** On a scratch copy of the 80 affected files in their current state, `restore.sh` exited 0: 41 of 41 modified files restored and verified against their original SHA-256, 39 of 39 created files removed. A second copy with one created file edited afterwards stopped with HASH MISMATCH and deleted nothing: yes.

The drill ran on a scratch copy. The live tree was not rolled back.

## 3. Provenance limits carried over from the previous round

These were disclosed last round. Their state when this round began, and what this round did:

| Item | State at the start of this round | This round |
| --- | --- | --- |
| Three backups in the previous round's rollback folder were reconstructed, not captured before editing (`packaging/PACKAGING_MANIFEST.json`, `evaluation/benchmarks/ai_coach.py`: both hash-proven; `.dockerignore`: not hash-proven) | unchanged | not touched. No byte-exact claim is made for the previous round's `.dockerignore` backup |
| `.dockerignore` | generated; 18,102 bytes | backed up **before** regeneration this time (hash in `SHA256_BEFORE.txt`), then regenerated twice |
| `packaging/PACKAGING_MANIFEST.json` | 73,992 bytes | backed up before regeneration, then regenerated |
| `outputs/access/audit.jsonl` | 62 lines (test denials from the previous round) | **unchanged: still 62 lines.** A copy is in `outputs_snapshot/` |
| `outputs/player_names.json` | `{}` | **unchanged: `{}`**, same SHA-256 before and after every test run of this round. A copy is in `outputs_snapshot/`. Whether it was empty before the previous round still cannot be proved |
| 22 of 23 owner files byte-identical; `scripts/contact_stroke_tests.py` had 11 test modules appended | verified at the start: the 11 entries are lines 119 to 129 of the backup | see section 4 |

## 4. The owner's uncommitted files (23)

Each file's diff against HEAD now, compared with the diff captured when this round began:

| File | Diff against HEAD, compared with the start of the round | This round |
| --- | --- | --- |
| `run_coach_dashboard.py` | identical | not touched |
| `run_dashboard.py` | identical | not touched |
| `run_local_analysis.py` | identical | not touched |
| `scripts/contact_stroke_tests.py` | **changed** | edited this round (backed up) |
| `scripts/evaluation_scope.py` | identical | not touched |
| `src/doubles_slots/assign.py` | identical | not touched |
| `src/doubles_slots/run.py` | identical | not touched |
| `src/doubles_slots/validate.py` | identical | not touched |
| `streamlit_app/dashboard/app.py` | **changed** | edited this round (backed up) |
| `streamlit_app/dashboard/components/navigation.py` | identical | not touched |
| `streamlit_app/dashboard/state.py` | identical | not touched |
| `streamlit_app/dashboard/views/overview.py` | identical | not touched |
| `streamlit_app/dashboard/views/players.py` | **changed** | edited this round (backed up) |
| `streamlit_app/services/doubles_slot_service.py` | identical | not touched |
| `streamlit_app/services/event_report_service.py` | identical | not touched |
| `streamlit_app/services/match_report_service.py` | identical | not touched |
| `streamlit_app/services/match_visuals_service.py` | identical | not touched |
| `streamlit_app/services/performance_summary_service.py` | identical | not touched |
| `streamlit_app/services/pipeline_service.py` | **changed** | edited this round (backed up) |
| `streamlit_app/services/player_display_service.py` | identical | not touched |
| `streamlit_app/services/player_identity_service.py` | identical | not touched |
| `streamlit_app/services/player_performance_service.py` | identical | not touched |
| `tests/test_doubles_slots.py` | identical | not touched |

**19 are untouched. 4 were edited**, each from a byte-exact backup, each with line endings
preserved:

| File | What was changed | Lines | Before (SHA-256) | After |
| --- | --- | --- | --- | --- |
| `streamlit_app/dashboard/views/players.py` | owner patch 01: title and descriptor encoded | +1, 2 changed | `b2219542ed7f...` | `381ab2f637ff...` |
| `streamlit_app/dashboard/app.py` | owner patch 02: file name encoded in attribute and text | +1, 2 changed | `1be3c71c2da5...` | `75ad6cac4029...` |
| `streamlit_app/services/pipeline_service.py` | upload staging block replaced by the shared lifecycle (instead of owner patch 03) | 29 removed, 14 added, one block | `aac398d60855...` | `f3aa04b4c102...` |
| `scripts/contact_stroke_tests.py` | 9 test modules appended to the runner's list | +11, 1 changed | `b33e94ad4a72...` | `931bb3d9e8e5...` |

To undo only one of them, copy it back from `before/`. For the first two, the reverse of the
original patch file also applies cleanly (`git apply -R --check` passes), but `git apply`
converts these files' line endings, so use the backup.

The three original patch files in `reports/owner_patches/` were not modified.

## 5. Modified files (41)

Hashes are the first 16 hex characters; the full original hashes are in `SHA256_BEFORE.txt`.

| File | Before | After | What changed |
| --- | --- | --- | --- |
| `.dockerignore` | `590cef4443a17c1b` | `5f11bc2aaa8a0ef0` | regenerated by the validator |
| `docs/data_collection/ANNOTATION_ADJUDICATION_WORKFLOW.md` | `ab8524d15e99fa23` | `09719dc7aff00338` | section added |
| `docs/data_collection/DATASET_SPLIT_POLICY.md` | `ba0b9436581d9c0f` | `b44b28bd489726b3` | section added |
| `evaluation/concurrency/upload_collision.py` | `b0a84ec18419401e` | `ff0c4dfc3210f773` | describes both entries after the single-user fix |
| `evaluation/data_readiness/readiness_gates.py` | `59aad85969c62b22` | `36672cf701581f17` | same-match and label-reuse leakage; split keeps a match together |
| `evaluation/results/upload_collision.json` | `5a9ca6be81d0d796` | `4277ac7f4d1be5ad` | benchmark record |
| `evaluation/security/html_sink_review.json` | `2a8d6489752275e7` | `5223db377f2ee3bc` | owner-held entries for the fixed sinks removed |
| `outputs/contact_stroke/regression_history/CURRENT_RUN` | `ecfc221745bc3b57` | `4e1e8c02093632d8` | regression run index |
| `outputs/contact_stroke/regression_history/INDEX.json` | `5240bbc7323e8d45` | `c2e9dff8a5562f62` | regression run index |
| `outputs/contact_stroke/test_results.json` | `3c70f632b32f6459` | `6c3fe169ed45a7dd` | this round |
| `packaging/PACKAGING_MANIFEST.json` | `40513270437babb4` | `4d5b8c411d526d98` | regenerated by the validator |
| `reports/OWNER_PATCH_REQUIRED.md` | `80e9803a8314519f` | `32deb78ec15a700d` | report |
| `reports/owner_patches/README.json` | `0dd2eb757f257e5e` | `4683b87ea8fe1f62` | outcome of each patch recorded |
| `scripts/contact_stroke_tests.py` | `b33e94ad4a72876a` | `931bb3d9e8e5e004` | nine new test modules appended to the regression runner list |
| `streamlit_app/dashboard/app.py` | `1be3c71c2da53c9e` | `75ad6cac40292343` | owner patch 02 applied by string replacement: sidebar file name encoded |
| `streamlit_app/dashboard/components/insight_card.py` | `db0a202e4884daf8` | `5a7c18d7ee5abfd9` | this round |
| `streamlit_app/dashboard/components/player_card.py` | `94635339234e7c9e` | `5ae682462c7e23ab` | select_card(): display name, descriptor and value encoded (fourth injection point) |
| `streamlit_app/dashboard/pillars/coach_dashboard.py` | `1f691e3a09373412` | `933a33bd297184ab` | this round |
| `streamlit_app/dashboard/pillars/plain_language.py` | `bfb6506d024194d0` | `e708703582a7d357` | measurement() carries the movement reliability label |
| `streamlit_app/dashboard/pillars/player_analytics.py` | `1edc17d3226192da` | `ba2ba0b0557b4a6c` | stat_row(): values encoded; experimental label under distance and speed |
| `streamlit_app/dashboard/secure_app.py` | `875cd7e5c569bc4f` | `249d172fc335a5ef` | OIDC claims passed to the identity check; messages for the new refusal codes |
| `streamlit_app/dashboard/views/contact_stroke.py` | `56d1657bef4a2a72` | `c182524d5c695627` | hitter evidence applied in result_for; Hitter evidence section, table column and JSON export |
| `streamlit_app/dashboard/views/identity_review.py` | `bbc229180ce878d8` | `05dfbaf841ede0d4` | doubles identity certainty section |
| `streamlit_app/dashboard/views/players.py` | `b2219542ed7fb8c1` | `381ab2f637ff0e34` | owner patch 01 applied by string replacement: title and descriptor encoded |
| `streamlit_app/dashboard/views/rallies.py` | `790b1a8c6aacd7cc` | `965c34b39323c0e5` | winner refusal from the canonical rally service |
| `streamlit_app/security/guard.py` | `f5c92c5fa8aef68a` | `2443ff33d36b8bba` | name store, scoreboard store and download gate; shared upload lifecycle |
| `streamlit_app/security/identity.py` | `8abf7efe0d1ebc6f` | `993d779bd51fa6cd` | OIDC issuer, audience, expiry and role-claim checks |
| `streamlit_app/security/upload_staging.py` | `92bb45d8e0afd558` | `2f6e1dd0cdf4ccfd` | store_isolated(): the one upload path for both entries |
| `streamlit_app/services/ai_coach/capabilities.py` | `40b6e7c2651eea3d` | `d6145c4d1d1eb2c9` | loads the JSON registry; apply_registry() |
| `streamlit_app/services/ai_coach/coach_service.py` | `5d593e4864ce1ade` | `4e41dea8fe84314b` | the registry step before defaulting to a movement answer |
| `streamlit_app/services/ai_coach/limitations.py` | `89ede02e04db4940` | `03d65b691954780b` | experimental-movement limitation first |
| `streamlit_app/services/canonical_rally_service.py` | `07c8fa57a8a1876b` | `e61d3997628b5b9b` | rally contract v2: schema version, hitter refs, segments, participation, winner, pipeline-only details |
| `streamlit_app/services/coach_intelligence.py` | `3a2ce04d969d35ff` | `8145ea15d7401ba9` | match_summary reads the canonical rally set |
| `streamlit_app/services/coach_question_router.py` | `b989ecafbce70d1a` | `6ec625d539fe92f5` | canonical rally details and winner refusal; capability registry step |
| `streamlit_app/services/coach_recommendations.py` | `f75492bc61b471be` | `3208ad88f47354a5` | available_evidence reads the canonical rally set |
| `streamlit_app/services/coach_suggestions.py` | `adeac5910b4058ca` | `f486b7ed222aa719` | suggestions refuse exactly what the router refuses |
| `streamlit_app/services/match_story.py` | `cf47d9130a528bf0` | `5f96124fb6d019ce` | rally windows from the canonical set |
| `streamlit_app/services/pipeline_service.py` | `aac398d6085558f4` | `f3aa04b4c1022bae` | single-user upload staging replaced by the shared isolated lifecycle (instead of owner patch 03) |
| `streamlit_app/services/player_journey.py` | `8712fe7be8a60587` | `6b6279beb1765d3a` | rally windows and participation from the canonical set |
| `streamlit_app/services/rally_service.py` | `fc531b8deb25c004` | `4e1ced3b9304c820` | participation() accepts the canonical rally windows |
| `tests/test_canonical_rallies.py` | `d5f425204525cd2b` | `36e70711674b4a7b` | new or updated test module |

## 6. Created files (40, including this one)

| File | SHA-256 (first 16) | What |
| --- | --- | --- |
| `config/coach_capability_registry.json` | `114803d053a39083` | new: 13 coach question families |
| `deploy/secure/oauth2_proxy.env.example` | `a586af84cd603c55` | new: provider settings template, placeholders only |
| `docs/data_collection/recording_checklist_doubles.md` | `0053e8bb852e477c` | new: printable recording checklist |
| `docs/data_collection/recording_checklist_singles.md` | `e7fde2d96b190e9e` | new: printable recording checklist |
| `docs/data_collection/templates/consent_record.template.json` | `09404055bead3b5e` | new: template, grants nothing |
| `docs/data_collection/templates/dataset_manifest.template.json` | `efb7d831fa875e1e` | new: template, grants nothing |
| `evaluation/data_readiness/annotation_workflow.py` | `51b1541bcabc1f67` | new: two-annotator, comparison, adjudication and ground-truth records |
| `evaluation/results/auth_configuration_check.json` | `a26a512001c5e77c` | benchmark record |
| `evaluation/results/history/ai_coach-20261116T134714Z-3a8ccd.json` | `d196edb12f2a26aa` | benchmark record |
| `evaluation/results/stored_name_probe.json` | `cfc39c0652fab7b3` | benchmark record |
| `evaluation/security/stored_name_probe.py` | `e4bced9839856de2` | new: per-page probe for a stored name in an HTML sink |
| `reports/AI_COACH_CONTRACT_AND_CAPABILITY_FINAL.md` | `fdbd91d8779b8f69` | report |
| `reports/AUTHORIZATION_AND_TENANT_ISOLATION_FINAL.md` | `52648f6eb93b18ef` | report |
| `reports/BADMINTON_PRODUCTION_READINESS_003_FINAL.md` | `fa94c8178c063a4b` | report |
| `reports/CANONICAL_RALLY_INTEGRATION_FINAL.md` | `2dbad14c325883ef` | report |
| `reports/COACH_RALLY_TEST_MIGRATION.md` | `8998c356ef7b0897` | report |
| `reports/DOUBLES_IDENTITY_PIPELINE_INTEGRATION.md` | `1e66f5a4f08cb865` | report |
| `reports/FINAL_XSS_REMEDIATION.md` | `ff2723287ff15363` | report |
| `reports/FIRST_PARTY_DATA_LEGAL_REVIEW_PACK.md` | `e76d212bdcdeb1bf` | report |
| `reports/FIRST_PARTY_DATA_OPERATIONAL_READINESS.md` | `5e29b8baa3dbac0a` | report |
| `reports/HITTER_ATTRIBUTION_PIPELINE_INTEGRATION.md` | `e7be9fcee70572af` | report |
| `reports/MOVEMENT_METRICS_FINAL_STATUS.md` | `5baaecbc1bedae3e` | report |
| `reports/PRODUCTION_READINESS_003_EXECUTIVE_SUMMARY.md` | `86ba3108ea4abff9` | report |
| `reports/REAL_AUTH_PROVIDER_INTEGRATION.md` | `1996e766fa0398d2` | report |
| `reports/UPLOAD_ISOLATION_FINAL.md` | `d669a4bf662695fa` | report |
| `scripts/check_auth_configuration.py` | `3e9d04de0611fa4a` | new: sign-in configuration check that never prints secrets |
| `streamlit_app/services/ai_coach/canonical_context.py` | `5d50fd8b83d02819` | new: the coach canonical context and player resolution |
| `streamlit_app/services/doubles_identity_evidence_service.py` | `ba82cfea398651e9` | new: doubles identity certainty over the stored slot assignment (O2) |
| `streamlit_app/services/hitter_evidence_service.py` | `3ff13ae05d95ff8a` | new: hitter evidence on the real result (O1) |
| `streamlit_app/services/movement_reliability.py` | `a6d6bb2d5232f89e` | new: movement distance and speed declared experimental (O4) |
| `tests/test_annotation_workflow.py` | `6db67801010ec8d0` | new or updated test module |
| `tests/test_auth_provider.py` | `d0cd46d3be801c17` | new or updated test module |
| `tests/test_authorization_final.py` | `2ac53d1fa2b4e599` | new or updated test module |
| `tests/test_canonical_rally_contract.py` | `027e39dfa71fd2bf` | new or updated test module |
| `tests/test_coach_contract.py` | `1acfb6b6ac3f65d7` | new or updated test module |
| `tests/test_doubles_identity_integration.py` | `113d10306e114bb6` | new or updated test module |
| `tests/test_final_xss.py` | `6514cafd4b82665c` | new or updated test module |
| `tests/test_hitter_pipeline_integration.py` | `acce6bec5b9e1cb3` | new or updated test module |
| `tests/test_upload_single_user.py` | `a3e9f16664a063f6` | new or updated test module |
| `reports/PRODUCTION_READINESS_003_ROLLBACK.md` | (this file) | remove by hand |

## 7. Side effects outside the backed-up set

| File | What happened |
| --- | --- |
| `outputs/uploads/staging/user_local_operator/` | upload metadata records left by the existing test `test_streamlit_dashboard` test 76, which now goes through the shared upload lifecycle. One record per run of that test. Not removed by the script |
| `outputs/contact_stroke/test_results.json`, `production_verify.json`, `production_readiness/evaluation_dataset_check.json`, `outputs/stroke_classification/training_readiness.json` | rewritten by every regression run, as in earlier rounds |
| `outputs/doubles_slots/*.json` | derived caches, refreshed when tests render the dashboard |
| `outputs/contact_stroke/regression_history/INDEX.json`, `CURRENT_RUN` | backed up; this round's runs appended |
| `evaluation/results/` aggregates and history | backed up where they existed; new benchmark records are listed in section 6 |

## 8. Undoing parts

| To undo | Do this |
| --- | --- |
| Only the hitter evidence layer | restore `streamlit_app/dashboard/views/contact_stroke.py` and `canonical_rally_service.py` from `before/`. The service file can stay |
| Only the doubles certainty section | restore `streamlit_app/dashboard/views/identity_review.py` |
| Only the coach rally migration | restore `coach_intelligence.py`, `coach_recommendations.py`, `coach_question_router.py`, `match_story.py`, `player_journey.py`, `views/rallies.py`, `rally_service.py`, `canonical_rally_service.py` |
| Only the capability registry | restore `ai_coach/capabilities.py`, `ai_coach/coach_service.py`, `coach_question_router.py`; delete `config/coach_capability_registry.json` |
| Only the movement label | restore `ai_coach/limitations.py`, `pillars/plain_language.py`, `pillars/player_analytics.py` |
| Only the extended guard | restore `streamlit_app/security/guard.py`, `identity.py`, `upload_staging.py`, `dashboard/secure_app.py` |
| The single-user upload change | restore `streamlit_app/services/pipeline_service.py` (uploads then collide again when simultaneous) |
| The two injection fixes | restore `views/players.py`, `dashboard/app.py`, `components/player_card.py` (the injection points return) |
| After any of these | regenerate `.dockerignore` and the manifest with `scripts/validate_docker_context.py` |
