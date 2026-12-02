# Production hardening rollback

For whoever needs to undo the production hardening round (BADMINTON-PRODUCTION-HARDENING-002,
2026-11-12 to 2026-11-14). Nothing was committed or pushed, so `git` cannot restore the
untracked files; this record can.

**Baseline:**

- branch `main`, HEAD `d516b481483891e650677688f77f74cbfb2548a5`;
- the `git status`, branch, HEAD and the full unstaged diff as the round found them:
  `outputs/stroke_classification/rollback/production_hardening_20261112/`
  (`git_status_before.txt`, `branch_before.txt`, `head_before.txt`, `unstaged_before.diff`;
  the staged diff was empty).

**Backups:** a byte-exact copy of every file this round modified is under
`outputs/stroke_classification/rollback/production_hardening_20261112/before/`, at its
repository path. The original hashes are in `SHA256_BEFORE.txt` one level up.

**This round touched none of these:**

- videos, images, archives, datasets, labels or annotations;
- quarantine copies, checkpoints or model weights;
- consent, rights, reviewer, provenance or approval records;
- production flag files and the runtime model registry;
- hash-pinned files;
- stored analyses;
- git history.

## 1. Restore everything

```
sh outputs/stroke_classification/rollback/production_hardening_20261112/restore.sh .
```

**What the script does:**

1. Copies each backup back and checks the original SHA-256.
2. Deletes each created file, but only if it still has the hash recorded here.
3. Stops at the first mismatch. A file edited after this record is never deleted.

The script is idempotent.

**Run records:** set `REMOVE_RUN_RECORDS=1` to also delete this round's regression run
records. They are evidence, so they are kept by default:

- `outputs/contact_stroke/regression_history/hardening_RUN_20261113T120525`
- `outputs/contact_stroke/regression_history/hardening2_RUN_20261114T142751`

**After restoring**, `.dockerignore` and `packaging/PACKAGING_MANIFEST.json` are back to their
pre-round bytes. If you then change code, regenerate both with
`scripts/validate_docker_context.py`.

## 2. Drill

**ROLLBACK_VERIFIED.** On a scratch copy of the 146 affected files in their current state, `restore.sh` exited 0: 61 of 61 modified files restored and verified against their original SHA-256, 85 of 85 created files removed. A second copy with one created file edited afterwards stopped with HASH MISMATCH and deleted nothing: yes.

## 3. Two backups that were reconstructed, and how they were proved

Two generated files were overwritten before their backup was taken. Both backups were rebuilt
and each was verified against a hash recorded **before** this round, so both are byte-exact.

| File | What happened | How the backup was proved |
| --- | --- | --- |
| `packaging/PACKAGING_MANIFEST.json` | a patch script failed on a quoting error before it ran; the validator that followed in the same command regenerated the manifest. The file carries a generation timestamp, so it cannot simply be regenerated | rebuilt from the pre-round file list (the current list, with each changed file's size and hash taken from its backup and the one new file removed), then the timestamp and excluded-file count were searched until the SHA-256 equalled the one last round's rollback record had stored: `bed9499edd4a335c69f60c25842c8af2b2df4c29624900c15ccf941704280c47`. It matched at `2026-11-12T04:54:32+00:00` |
| `evaluation/benchmarks/ai_coach.py` | edited directly before its backup | rebuilt by removing this round's insertions; its SHA-256 equals the one last round's rollback record had stored: `1e5d2036628ec731060a04a3f7b63a9b3db22b02064651a248575d7355d0a16f` |

`.dockerignore` was regenerated in the same failed command. Its pre-round content is the
regenerated file minus the one line this round's new module added; no earlier hash of it was
recorded, so that backup is a reconstruction of a generated file, not a proven copy. The
validator regenerates it deterministically from the code.

## 4. The owner's uncommitted files

Each tracked file that was already modified when the round began, compared with the diff
captured at the start:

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
| `streamlit_app/dashboard/app.py` | identical | not touched |
| `streamlit_app/dashboard/components/navigation.py` | identical | not touched |
| `streamlit_app/dashboard/state.py` | identical | not touched |
| `streamlit_app/dashboard/views/overview.py` | identical | not touched |
| `streamlit_app/dashboard/views/players.py` | identical | not touched |
| `streamlit_app/services/doubles_slot_service.py` | identical | not touched |
| `streamlit_app/services/event_report_service.py` | identical | not touched |
| `streamlit_app/services/match_report_service.py` | identical | not touched |
| `streamlit_app/services/match_visuals_service.py` | identical | not touched |
| `streamlit_app/services/performance_summary_service.py` | identical | not touched |
| `streamlit_app/services/pipeline_service.py` | identical | not touched |
| `streamlit_app/services/player_display_service.py` | identical | not touched |
| `streamlit_app/services/player_identity_service.py` | identical | not touched |
| `streamlit_app/services/player_performance_service.py` | identical | not touched |
| `tests/test_doubles_slots.py` | identical | not touched |

Files marked "edited this round" are restored by the script like any other. To undo only
those and keep everything else, copy them back from `before/` by hand.

## 5. Modified files (61)

Hashes are the first 16 hex characters; the full original hashes are in `SHA256_BEFORE.txt`.

| File | Before | After | What changed |
| --- | --- | --- | --- |
| `.dockerignore` | `97c5826a5eaf5eca` | `590cef4443a17c1b` | regenerated by the validator (runtime source closure) |
| `Dockerfile` | `4320775653c9b0c2` | `b698a28c51382121` | container starts the gated entry; XSRF on, error details and development mode off |
| `config/docker_packaging_allowlist.json` | `7914c32f65900582` | `cb4299b6dc4a8ae8` | secure_app.py added as entry point and required file; its fixed runpy load recorded |
| `evaluation/benchmarks/ai_coach.py` | `1e5d2036628ec731` | `4db5984b8dbcf678` | tracer follows a stated difference to its two stored values |
| `evaluation/results/coach_benchmarks.json` | `48631b77f58c3af4` | `a6cd95c4a57d209c` | benchmark result or regenerated aggregate |
| `evaluation/results/evaluation_manifest.json` | `2e283adc4cf9f354` | `65b7697f0a94ad9a` | benchmark result or regenerated aggregate |
| `evaluation/results/model_benchmarks.json` | `2ecfb561f341df4f` | `6cbec2c78eeee1bc` | benchmark result or regenerated aggregate |
| `evaluation/results/performance_benchmarks.json` | `fd1f04c6b906716b` | `9fda9d2228ef4c56` | benchmark result or regenerated aggregate |
| `evaluation/results/pipeline_benchmarks.json` | `b78b357222eb813b` | `6ff15f4f1b9c29ea` | benchmark result or regenerated aggregate |
| `evaluation/results/superseded.json` | `ff0692f02138902e` | `6b96f12189faf006` | two superseded records added |
| `evaluation/results/tracking_benchmarks.json` | `5fea23878228e2b8` | `ea703cdc1a83a839` | benchmark result or regenerated aggregate |
| `identity_gt_app/app.py` | `97b16cbf9ae6ffee` | `0208ae2eeb922975` | O10: reviewer-supplied identity labels encoded |
| `outputs/contact_stroke/regression_history/CURRENT_RUN` | `edc448d01e2c09ec` | `ecfc221745bc3b57` | points at this round's final run when VALID_PASS |
| `outputs/contact_stroke/regression_history/INDEX.json` | `d367b86b163bc8ea` | `5240bbc7323e8d45` | this round's run record appended |
| `outputs/contact_stroke/test_results.json` | `3db4ff3566af1c21` | `92115be743d8fb51` | written by this round's regression run |
| `packaging/PACKAGING_MANIFEST.json` | `bed9499edd4a335c` | `40513270437babb4` | regenerated by the validator |
| `reports/FULL_REGRESSION_REPORT.md` | `5ac47185e84b01aa` | `049a27134e0d7c93` | rewritten for this round (last round's version is in before/) |
| `scripts/contact_stroke_tests.py` | `d2f8836447629e48` | `b33e94ad4a72876a` | eleven new test modules appended to the regression runner list (file also holds owner changes, kept) |
| `streamlit_app/dashboard/components/capability_panel.py` | `79f764a50d9f7528` | `4d3408e93c9f03ee` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/components/comparison_card.py` | `aea97b5a40ac744b` | `1da34c4475917d34` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/components/empty_state.py` | `06bdb0aabee2ed05` | `e4eaac07068fc7fc` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/components/insight_card.py` | `d33b07bf53fd8f64` | `db0a202e4884daf8` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/components/metric_card.py` | `1b47f0ef8df189b5` | `3c3405eded3d91da` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/components/player_card.py` | `c5abae6440a4f4e6` | `94635339234e7c9e` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/components/quality_badge.py` | `73595570fd2fb91e` | `bebe70cfbf1ac6e3` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/pillars/coach_dashboard.py` | `a9f2de53063a4a77` | `1f691e3a09373412` | O10 encoding (incl. the live coach question); O18 canonical rally summary |
| `streamlit_app/dashboard/pillars/coach_insights.py` | `f2a7ae5ee7426c73` | `aba425e7a4c32e65` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/pillars/match_analytics.py` | `5de2b70bc2f7dae4` | `f55283bded165ba6` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/pillars/pillar_layout.py` | `2ed0808dba05254b` | `7a7f54b311d0bdfd` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/pillars/player_analytics.py` | `fc611c917d579e91` | `1edc17d3226192da` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/views/ai_coach.py` | `8f83558668411c1d` | `7e4a279d5f2b319c` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/views/ai_lab.py` | `0d908499216db843` | `46fb57114b3c7021` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/views/comparison.py` | `2e8fbf982602dc34` | `5099f0d82fce8853` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/views/contact_stroke.py` | `5c7bc1c70ae82166` | `56d1657bef4a2a72` | O18: the result accessor publishes the canonical rally set |
| `streamlit_app/dashboard/views/film_room.py` | `6a8634ae70991107` | `a96846c85b509f56` | O18: reads the canonical rally set |
| `streamlit_app/dashboard/views/journey.py` | `c41e7804e844819f` | `c7533c7151075c85` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/views/performance.py` | `3fe58e8bdb75b8c3` | `ff86e816951cdba5` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/views/points.py` | `caa2a3431b9f5bf8` | `093cdc3690d3ffbc` | O18: reads the canonical rally set |
| `streamlit_app/dashboard/views/rallies.py` | `9bc460434578c0e9` | `790b1a8c6aacd7cc` | O18: reads the canonical rally set |
| `streamlit_app/dashboard/views/reports.py` | `28eb3f00480794cb` | `bf6f4e88fa7cec05` | O18: reads the canonical rally set |
| `streamlit_app/dashboard/views/shots.py` | `67ea83f8a1c19b50` | `73be38f4fe6b3f57` | O10 encoding; O18 canonical rally set |
| `streamlit_app/dashboard/views/story.py` | `652f21e1580cd2a5` | `5bd944632112c9e8` | O10: values encoded where they are written into HTML |
| `streamlit_app/dashboard/views/training.py` | `2972c6e5f8e10ebc` | `9d9fca9bd9eb23fc` | O10: values encoded where they are written into HTML |
| `streamlit_app/pages/03_👥_Players.py` | `9b8e3393be950f0f` | `a0bea505bc04ea1b` | O10: values encoded where they are written into HTML |
| `streamlit_app/pages/04_📊_Movement_Analysis.py` | `89b7ffcbddb59eb0` | `a90576ea859e09ae` | O10: values encoded where they are written into HTML |
| `streamlit_app/pages/07_🤖_AI_Coach.py` | `72a4686892eff956` | `065553321edd185f` | O10: values encoded where they are written into HTML |
| `streamlit_app/pages/08_👤_Player_Identity.py` | `d81d12af0b205d2f` | `c8664a623666d35a` | O10: values encoded where they are written into HTML |
| `streamlit_app/services/ai_coach/coaching_modes.py` | `c370e3e442e72d02` | `ee6f76f3cd75f690` | coach routing: which-player comparison, court zones, outcome refusals |
| `streamlit_app/services/coach_question_router.py` | `fa6365709d3847d4` | `b989ecafbce70d1a` | O18: reads the canonical rally summary |
| `streamlit_app/services/match_story.py` | `7b9590574425d515` | `cf47d9130a528bf0` | O18: reads the canonical rally summary |
| `streamlit_app/services/video_analysis_service.py` | `0143d80eecaa9c34` | `253ba813af7b7723` | O18: rally table reads the canonical set; total no longer forced to 0 |
| `streamlit_app/ui/components.py` | `4a11810b5ce686b5` | `812039b85ffeb58f` | O10: values encoded where they are written into HTML |
| `streamlit_app/ui/dashboard_shell.py` | `b0f275a7232ff69f` | `edabb0079d8c6583` | O10: values encoded where they are written into HTML |
| `streamlit_app/ui/evidence_panel.py` | `c271b66692c5ae80` | `a042db212985f6d9` | O10: values encoded where they are written into HTML |
| `streamlit_app/ui/player_cards.py` | `5b7e8831f4210813` | `db50f5827d394760` | O10: values encoded where they are written into HTML |
| `streamlit_app/ui/player_charts.py` | `ac494510ecff2d4c` | `d881a84a7d9240ab` | O10: values encoded where they are written into HTML |
| `streamlit_app/ui/player_view.py` | `9419d398c4e28919` | `b99f5202526de4d9` | O10: values encoded where they are written into HTML |
| `streamlit_app/ui/report_view.py` | `d12bf8ec92c19bca` | `efc6011fae5ef19e` | O10: values encoded where they are written into HTML |
| `streamlit_app/ui/status_badges.py` | `52c322ee213a93a9` | `7bec4906b9860689` | O10: values encoded where they are written into HTML |
| `streamlit_app/ui/tables.py` | `d1ee1a6e91a8d424` | `620d0cc426f911d9` | O10: values encoded where they are written into HTML |
| `tests/test_full_validation_pipeline.py` | `b1677d3a1b7081d6` | `9a3728ce67612dcd` | benchmark mode records resources held after each run |

## 6. Created files (86, including this one)

| File | SHA-256 (first 16) | What |
| --- | --- | --- |
| `deploy/secure/README.md` | `c61a415c271eb225` | new: proxy deployment configuration (not run) |
| `deploy/secure/access_roles.example.json` | `7989140671cd21d3` | new: proxy deployment configuration (not run) |
| `deploy/secure/docker-compose.yml` | `673fdf15f08fb521` | new: proxy deployment configuration (not run) |
| `deploy/secure/nginx.conf.template` | `c3deb8344f515518` | new: proxy deployment configuration (not run) |
| `docs/data_collection/ANNOTATION_ADJUDICATION_WORKFLOW.md` | `ab8524d15e99fa23` | new: first-party data collection documents |
| `docs/data_collection/ANNOTATION_GUIDELINES.md` | `22a150dbbdc7cf7e` | new: first-party data collection documents |
| `docs/data_collection/CONSENT_AND_RIGHTS_WORKFLOW.md` | `c669dcbef96fc22f` | new: first-party data collection documents |
| `docs/data_collection/DATASET_SPLIT_POLICY.md` | `ba0b9436581d9c0f` | new: first-party data collection documents |
| `docs/data_collection/FIRST_PARTY_RECORDING_GUIDE.md` | `4869b907d1e20f58` | new: first-party data collection documents |
| `evaluation/attribution/__init__.py` | `e3b0c44298fc1c14` | new: benchmark or readiness code |
| `evaluation/attribution/side_evidence_benchmark.py` | `5e92555c72cbb3cf` | new: benchmark or readiness code |
| `evaluation/concurrency/__init__.py` | `e3b0c44298fc1c14` | new: benchmark or readiness code |
| `evaluation/concurrency/upload_collision.py` | `b0a84ec18419401e` | new: benchmark or readiness code |
| `evaluation/data_readiness/__init__.py` | `e3b0c44298fc1c14` | new: benchmark or readiness code |
| `evaluation/data_readiness/agreement.py` | `145f4fdcde1b9a64` | new: benchmark or readiness code |
| `evaluation/data_readiness/readiness_gates.py` | `59aad85969c62b22` | new: benchmark or readiness code |
| `evaluation/doubles/__init__.py` | `e3b0c44298fc1c14` | new: benchmark or readiness code |
| `evaluation/doubles/slot_certainty_benchmark.py` | `94aea39be84ba61c` | new: benchmark or readiness code |
| `evaluation/movement/__init__.py` | `e3b0c44298fc1c14` | new: benchmark or readiness code |
| `evaluation/movement/smoothing_benchmark.py` | `f690932bf3ff8c33` | new: benchmark or readiness code |
| `evaluation/performance/__init__.py` | `e3b0c44298fc1c14` | new: benchmark or readiness code |
| `evaluation/performance/shuttle_profile.py` | `283dcc3a18ea7101` | new: benchmark or readiness code |
| `evaluation/results/doubles_slot_certainty.json` | `94c3f9a6fa4453f3` | benchmark result or regenerated aggregate |
| `evaluation/results/history/ai_coach-20261112T180648Z-50ff8e.json` | `9a01c594b434e229` | new benchmark record |
| `evaluation/results/history/ai_coach-20261112T182338Z-e180fd.json` | `635fdce4d0f501a5` | new benchmark record |
| `evaluation/results/history/dashboard_views-20261112T142941Z-530aac.json` | `629ebbe7f4e6d175` | new benchmark record |
| `evaluation/results/history/dashboard_views-20261113T063448Z-8ac6a6.json` | `8bf569dbd8c681fe` | new benchmark record |
| `evaluation/results/html_sink_audit.json` | `c460af76d510b636` | benchmark result or regenerated aggregate |
| `evaluation/results/memory_stability_raw.json` | `22a32436b04bf7aa` | benchmark result or regenerated aggregate |
| `evaluation/results/movement_smoothing.json` | `8ebc268406a29bf8` | benchmark result or regenerated aggregate |
| `evaluation/results/shuttle_profile.json` | `d71f5666171fcc94` | benchmark result or regenerated aggregate |
| `evaluation/results/side_evidence.json` | `ffda599dd60d0de7` | benchmark result or regenerated aggregate |
| `evaluation/results/upload_collision.json` | `5a9ca6be81d0d796` | benchmark result or regenerated aggregate |
| `evaluation/security/__init__.py` | `e3b0c44298fc1c14` | new: static HTML sink audit and its review record |
| `evaluation/security/html_sink_audit.py` | `9f453ec3de35fd1f` | new: static HTML sink audit and its review record |
| `evaluation/security/html_sink_review.json` | `2a8d6489752275e7` | new: static HTML sink audit and its review record |
| `outputs/access/audit.jsonl` | `4b83917ce208ce65` | this round |
| `reports/AI_COACH_REMEDIATION.md` | `af1a970b97697b6f` | new report |
| `reports/AUTHENTICATION_AND_AUTHORIZATION_AUDIT.md` | `d9a9887ed3057e1b` | new report |
| `reports/BADMINTON_PRODUCTION_HARDENING_FINAL.md` | `c6f88732c92e9115` | new report |
| `reports/CANONICAL_RALLY_DATA_REMEDIATION.md` | `a8da2a8799a41956` | new report |
| `reports/DOUBLES_IDENTITY_REMEDIATION.md` | `7d8b18bd1fa4625d` | new report |
| `reports/FIRST_PARTY_DATA_READINESS.md` | `d77beaea62c77c1d` | new report |
| `reports/HITTER_ATTRIBUTION_REMEDIATION.md` | `084e36561b3b630b` | new report |
| `reports/MOVEMENT_METRICS_REMEDIATION.md` | `54fb4b95f50b0442` | new report |
| `reports/OWNER_PATCH_REQUIRED.md` | `80e9803a8314519f` | new report |
| `reports/PERFORMANCE_OPTIMIZATION_REPORT.md` | `05ee1cbe40ef3be7` | new report |
| `reports/PIPELINE_PROFILING_REPORT.md` | `a6a615c45b572844` | new report |
| `reports/PLAYER_IDENTITY_NAMING.md` | `2bcd84ef8c920b36` | new report |
| `reports/PRODUCTION_HARDENING_EXECUTIVE_SUMMARY.md` | `e1804a7828857a35` | new report |
| `reports/SECURE_DEPLOYMENT_ARCHITECTURE.md` | `9d7faeba59dd1770` | new report |
| `reports/SECURITY_TEST_REPORT.md` | `1076eb5457dc38cf` | new report |
| `reports/SECURITY_XSS_REMEDIATION.md` | `433d9b3cf5abdaa8` | new report |
| `reports/STROKE_AND_SCOREBOARD_REMEDIATION.md` | `e9ae10e811d02fba` | new report |
| `reports/TENANT_ISOLATION_REPORT.md` | `5a94d7bc4de8346e` | new report |
| `reports/UPLOAD_ISOLATION_AND_CONCURRENCY.md` | `b8d6b0ddc67df067` | new report |
| `reports/owner_patches/01_players_title_escape.patch` | `8217a9a14fb78ed4` | new: ready patches for owner-held files |
| `reports/owner_patches/02_app_sidebar_filename_escape.patch` | `8737f9436b965e12` | new: ready patches for owner-held files |
| `reports/owner_patches/03_pipeline_service_isolated_upload.patch` | `b89ad77aec8e211f` | new: ready patches for owner-held files |
| `reports/owner_patches/README.json` | `0dd2eb757f257e5e` | new: ready patches for owner-held files |
| `src/components/movement_smoothing.py` | `d4ed374312300fdb` | new: measurement-aware movement estimation (O4), not wired |
| `src/contact/side_evidence.py` | `a81193b3e60bca8e` | new: evidence-aware hitter attribution (O1), not wired |
| `src/doubles_slots/certainty.py` | `aaeebdfde6436747` | new: doubles slot certainty (O2), not wired |
| `streamlit_app/dashboard/secure_app.py` | `875cd7e5c569bc4f` | new: gated multi-user entry |
| `streamlit_app/security/__init__.py` | `e3b0c44298fc1c14` | new: identity, roles, ownership registry, upload staging, guard |
| `streamlit_app/security/guard.py` | `f5c92c5fa8aef68a` | new: identity, roles, ownership registry, upload staging, guard |
| `streamlit_app/security/identity.py` | `8abf7efe0d1ebc6f` | new: identity, roles, ownership registry, upload staging, guard |
| `streamlit_app/security/ownership.py` | `c743278729b0aa6e` | new: identity, roles, ownership registry, upload staging, guard |
| `streamlit_app/security/policy.py` | `7dfdbda74206a74c` | new: identity, roles, ownership registry, upload staging, guard |
| `streamlit_app/security/upload_staging.py` | `92bb45d8e0afd558` | new: identity, roles, ownership registry, upload staging, guard |
| `streamlit_app/services/ai_coach/capabilities.py` | `40b6e7c2651eea3d` | new: coach capability registry |
| `streamlit_app/services/canonical_rally_service.py` | `07c8fa57a8a1876b` | new: one rally record set (O18) |
| `streamlit_app/services/output_safety.py` | `876a120bb42cfc9a` | new: output encoder (O10) |
| `streamlit_app/services/player_naming.py` | `7a69512f45ddaeef` | new: canonical player references (O15) |
| `tests/test_access_control.py` | `3f60a10b29a8570d` | new test module |
| `tests/test_canonical_rallies.py` | `d5f425204525cd2b` | new test module |
| `tests/test_coach_capabilities.py` | `ac6138f28d27d1f2` | new test module |
| `tests/test_data_readiness.py` | `d2fc0adead926e3c` | new test module |
| `tests/test_doubles_slot_certainty.py` | `9f848858c7a7f76a` | new test module |
| `tests/test_movement_smoothing.py` | `6f996d66433d1df3` | new test module |
| `tests/test_output_safety.py` | `5cabfe0ba7263092` | new test module |
| `tests/test_player_naming.py` | `27a5f37d0fb3a49a` | new test module |
| `tests/test_secure_deployment.py` | `d9f0f71f0041ca61` | new test module |
| `tests/test_side_evidence.py` | `f53b2d5622b09c96` | new test module |
| `tests/test_upload_isolation.py` | `bd76f32d7238edeb` | new test module |
| `reports/PRODUCTION_HARDENING_ROLLBACK.md` | (this file) | remove by hand |

## 7. Undoing parts

| To undo | Do this |
| --- | --- |
| Only the dashboard encoding changes | restore the `streamlit_app/dashboard/components`, `pillars`, `views` and `streamlit_app/ui`, `pages` files from `before/`. Keep `output_safety.py`; nothing else depends on its absence |
| Only the canonical rally change | restore `views/contact_stroke.py`, `rallies.py`, `shots.py`, `film_room.py`, `points.py`, `reports.py`, `services/video_analysis_service.py`, `coach_question_router.py`, `match_story.py`, `pillars/coach_dashboard.py` from `before/` (`coach_intelligence.py` and `coach_recommendations.py` were already reverted during the round and have no backup: they equal their pre-round content) |
| Only the container entry change | restore `Dockerfile` and `config/docker_packaging_allowlist.json` from `before/`, then regenerate `.dockerignore` and the manifest |
| The coach routing change | restore `services/ai_coach/coaching_modes.py` |
| The regression runner list | restore `scripts/contact_stroke_tests.py` |

The security package, the new analytics modules and the evaluation code are new files that
nothing existing imports except through the files above; they can stay or go with the full
script.
