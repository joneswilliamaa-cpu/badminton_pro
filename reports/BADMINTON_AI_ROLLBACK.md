# Badminton AI rollback

For whoever needs to undo the full functional validation round of 2026-11-12. Nothing was committed
or pushed, so `git` cannot restore the untracked files; this record can.

**Baseline:**

- HEAD `d516b481483891e650677688f77f74cbfb2548a5`;
- the `git status` before the round:
  `outputs/stroke_classification/rollback/full_validation_20261112/git_status_before.txt`.

**Backups:** byte-exact copies of every modified file are under
`outputs/stroke_classification/rollback/full_validation_20261112/before/`, at their repository
paths. Their original hashes are in `SHA256_BEFORE.txt` one level up.

**This round touched none of these:**

- videos, images, archives, datasets, labels or annotations;
- quarantine copies, checkpoints or model weights;
- rights, consent or approval records;
- production flag files;
- hash-pinned files;
- stored analyses.

## 1. Restore everything

```
sh outputs/stroke_classification/rollback/full_validation_20261112/restore.sh .
```

**What the script does:**

1. Copies each backup back and checks the original SHA-256.
2. Deletes each created file, but only if it still has the hash recorded below.
3. Stops at the first mismatch. A file edited after this record is never deleted.

The script is idempotent.

**Run records:** set `REMOVE_RUN_RECORDS=1` to also delete this round's regression run records.
They are evidence, so they are kept by default:

- `outputs/contact_stroke/regression_history/fullval_RUN_20261112T112815`

**Note:** `evaluation/results/history/` is the framework's append-only result history. The restore
removes it with the rest of `evaluation/`.

## 2. Every changed file

12 modified and 136 created.

**By hand:**

- modified: `cp -p <backup location> <path>`, then compare `sha256sum <path>` with the original;
- created: `rm <path>`.

| Path | Change | Original SHA-256 | Backup location | New SHA-256 | Reason |
| --- | --- | --- | --- | --- | --- |
| `player_tracking/court_mapper.py` | modified | `2a9ab4d7ea663332d951ea0b8e16bf199731aff9e68540111f28672e8f95919c` | `outputs/stroke_classification/rollback/full_validation_20261112/before/player_tracking/court_mapper.py` | `4296e469366c4861c94c043c3acf5d48de5700ae6757859bfb0b7681a7ee4af9` | D1: publish the validated court homography |
| `court_dataset_full.py` | modified | `f99b484fa483d64d0c5af725d6e74f178b7d6a0548654077ca02a4e43d62c6a3` | `outputs/stroke_classification/rollback/full_validation_20261112/before/court_dataset_full.py` | `9dd0d2137473e97a7d5ec8f12398e5fd6d4245d050e06005ca4cf5191c2b9616` | D1: court_fit() returns the validated homography; court_fit_residual unchanged |
| `src/scoreboard/ocr.py` | modified | `538cd935930ec6c8463ab96f3194a95bdbac9d7ebb8b2c50c34ba532034742cb` | `outputs/stroke_classification/rollback/full_validation_20261112/before/src/scoreboard/ocr.py` | `7ee6b5d5a77901d413812eb29d037cfad8f658263c1ca2a58d97bed89b2a4b20` | D2: a glyph touching the crop edge is noted, never read |
| `streamlit_app/dashboard/views/ai_coach.py` | modified | `1816772517e4de86b36cece18b9f5bd81463381ecad623b1be1ed30019409a9e` | `outputs/stroke_classification/rollback/full_validation_20261112/before/streamlit_app/dashboard/views/ai_coach.py` | `8f83558668411c1da52435b6cd3c9fef406e60ef61af0296511158be72a4e0aa` | D3: escape the question and sentences |
| `streamlit_app/dashboard/pillars/coach_dashboard.py` | modified | `eeb8adc66b3aaba735b429210b83e991904fb0d305e0db2d4e9a8191cc893bf5` | `outputs/stroke_classification/rollback/full_validation_20261112/before/streamlit_app/dashboard/pillars/coach_dashboard.py` | `a9f2de53063a4a77f5112978f30c8108858092b20d611f43788e78c4d88540be` | D3: escape the question and sentences |
| `config/runtime_model_registry.json` | modified | `ba5ad94b4ef2d1ccbbf00dfb44803fcb062732459bc484bd26b55944b8d5270f` | `outputs/stroke_classification/rollback/full_validation_20261112/before/config/runtime_model_registry.json` | `18c575319e5efd76e6d249e73d2a2ee0fa02ded164656d120076facc347e42ab` | D4: person detector loader text corrected (no status changed) |
| `reports/RUNTIME_MODEL_INVENTORY.md` | modified | `62d3bc26dda1b92b9e02fc8e748ac8ac2601f909f8608eeae768629100fb6db5` | `outputs/stroke_classification/rollback/full_validation_20261112/before/reports/RUNTIME_MODEL_INVENTORY.md` | `29aefc57987a9e51b9e3cc9d971681fc2fd097ec6a2fafc53c4343a2a74838c8` | D4: person detector loader text corrected |
| `scripts/contact_stroke_tests.py` | modified | `0da72b59f9510f44c3b4c5773b0363891daa8a5d113f180d5ecf50e4601c80a0` | `outputs/stroke_classification/rollback/full_validation_20261112/before/scripts/contact_stroke_tests.py` | `d2f8836447629e48c284a59841ebfdfabb4a3c64b6650cb4471aa49cea3922f6` | five new test modules in the regression runner (file also holds earlier user changes, kept) |
| `packaging/PACKAGING_MANIFEST.json` | modified | `bc5e12eff2ed918c5471922633e711cf241ce9dd16cd74f4c63d759ade479db9` | `outputs/stroke_classification/rollback/full_validation_20261112/before/packaging/PACKAGING_MANIFEST.json` | `bed9499edd4a335c69f60c25842c8af2b2df4c29624900c15ccf941704280c47` | regenerated: five packaged files changed |
| `outputs/contact_stroke/regression_history/INDEX.json` | modified | `61f76dd556db8322729875cc8f2a8a3a73c167b19cd885cf247e52334598085e` | `outputs/stroke_classification/rollback/full_validation_20261112/before/outputs/contact_stroke/regression_history/INDEX.json` | `d367b86b163bc8ea67cfef34911c68bfe9e9076d7a9b342034003c27ac8842f4` | run records of this round appended |
| `outputs/contact_stroke/regression_history/CURRENT_RUN` | modified | `c53e0cee392b5335676e216f8f5d96ab1929e5786cc48c213e49a118ba5e78a5` | `outputs/stroke_classification/rollback/full_validation_20261112/before/outputs/contact_stroke/regression_history/CURRENT_RUN` | `edc448d01e2c09ec1f9311998c370427265506365e6e13bb33d03d0ff39663a5` | points at this round's final run when VALID_PASS |
| `outputs/contact_stroke/test_results.json` | modified | `9fe4c709d2ae7b8bdd8815dfade0df49e2031449d608340751cf28bbc83d9129` | `outputs/stroke_classification/rollback/full_validation_20261112/before/outputs/contact_stroke/test_results.json` | `3db4ff3566af1c21ef2eb8b4992045b72e130b9298589970c7f32f9c3e9ed86d` | written by this round's final regression run |
| `tests/test_evaluation_framework.py` | created | none | none | `07b2ebe0b9747302b948eadf909c652a393fb493c97fbb7724011ae3f92dd10b` | this round |
| `tests/test_full_validation_pipeline.py` | created | none | none | `b1677d3a1b7081d6ca882dbe60c3b06f433d6ba6165e485f61f75f19cc15cfe8` | this round |
| `tests/test_court_published_homography.py` | created | none | none | `92cba81dcf86dfaa1fdc2fdebc95c562421c48329080491bf2ee7e55f9f5655a` | this round |
| `tests/test_scoreboard_edge_glyph.py` | created | none | none | `92d47d83310fecd6f879973bd7a64dcd3979102e8dd613eb4e9597f14d964033` | this round |
| `tests/test_chat_html_escaping.py` | created | none | none | `f22622974b9416305eda319c3cc26bd81cb20fb4dd5613ffe5b7e99e62563d14` | this round |
| `outputs/pose_accuracy/eval_fullval_20261112.json` | created | none | none | `8e6b4af510d759f2a6cf1b821d05147dbb08656dca16ad7cf12224bb8d42fe38` | this round |
| `reports/FULL_PIPELINE_ARCHITECTURE_AUDIT.md` | created | none | none | `7f95f7a845ed5f1feff053a704ec039015411e6c02221f6cc459e0755d335a9a` | this round |
| `reports/MODEL_EXECUTION_DEPENDENCY_GRAPH.md` | created | none | none | `3650f1d5965de4cf7e9e8a9f012fd91842b5f30c7e83e4a1e1adb97c04954000` | this round |
| `reports/MODEL_EVALUATION_REPORT.md` | created | none | none | `493015d803e5fd18dc0c09e056fd138e2c7ed39a1658cbf88c1e88a1b3adeef0` | this round |
| `reports/PLAYER_TRACKING_EVALUATION.md` | created | none | none | `c1ba9c01e3477b2b99806123907e517fa0b7f261187c749d8cec0fe005b3dea7` | this round |
| `reports/SHUTTLE_TRAJECTORY_EVALUATION.md` | created | none | none | `8348606d265fee34aa5365042b23b25789944a56d382ebdc5c9a1657ae48a223` | this round |
| `reports/STROKE_CLASSIFICATION_EVALUATION.md` | created | none | none | `099357baf6e5bc41a138457eef2eff53574c9c529f51665ec421bb0d7048263a` | this round |
| `reports/COURT_GEOMETRY_EVALUATION.md` | created | none | none | `969f9fbc9e4857f83b9d28ef17c6b6c0a3d975f013febe56aee8c40aff86d4bd` | this round |
| `reports/RALLY_SEGMENTATION_EVALUATION.md` | created | none | none | `272a9e558c565c867217d06b328c7e43b9b2c4438fcd6f4c9965d60584cfffb8` | this round |
| `reports/SCOREBOARD_OCR_EVALUATION.md` | created | none | none | `464fe84dd26e620a132b754234ba71ab30b41498f981a079c33d63438039b85c` | this round |
| `reports/MOVEMENT_ANALYTICS_EVALUATION.md` | created | none | none | `ece3421f26b8b0f052585456955452938e8aad8e5e9d85ea80e1df0b00960e9a` | this round |
| `reports/END_TO_END_PIPELINE_EVALUATION.md` | created | none | none | `c69affb5dedf475e81cec5ac5a41426db9bf79586fb0b6fa0ee5073650df26c9` | this round |
| `reports/DASHBOARD_VALIDATION_REPORT.md` | created | none | none | `8b4d95c023b3437117da972425e6b658144fb3b1f81e6dbf47198d1f428ae2e3` | this round |
| `reports/AI_COACH_EVALUATION.md` | created | none | none | `436dcf37eab96189787747edef35c3a483950e431976662168ca297d154b0e2c` | this round |
| `reports/PERFORMANCE_BENCHMARK_REPORT.md` | created | none | none | `db131a82c39085d6b46ca816fd08bbb9a35778c7b6b331afb034d4fd6943aa57` | this round |
| `reports/SECURITY_AND_RELIABILITY_REPORT.md` | created | none | none | `ca761f9c08e10c047df70dc38f958d14863c7bcad123043fd663182d3d899507` | this round |
| `reports/DEFECT_REMEDIATION_REPORT.md` | created | none | none | `1aadd4179ca8bb25fc75820f31bf741fdda42e1b7834030a28cb1679dc1ed3b8` | this round |
| `reports/FULL_REGRESSION_REPORT.md` | created | none | none | `5ac47185e84b01aa842746bd5f56b327fc77ce37e31220d269ba719159bf5606` | this round |
| `reports/BADMINTON_AI_FINAL_EVALUATION.md` | created | none | none | `5a7552a50a23b650d7f65ecb6072444ecb8309f8f85a63e8addcd6cf59ba40a9` | this round |
| `evaluation/README.md` | created | none | none | `d4c5faf336083f51fa2a89d44699d30fa347d4fc6a9163ee0a1fab15c54d5c0f` | benchmark framework |
| `evaluation/__init__.py` | created | none | none | `6ae3d3c870c242fd6e0d61ce27b040955e8e8a8732140470bce0008082ae9501` | benchmark framework |
| `evaluation/core.py` | created | none | none | `9dd00970f2e100dc6189b942f17ad7d921ce384e1d51c03b6334713d7ebfece1` | benchmark framework |
| `evaluation/benchmarks/__init__.py` | created | none | none | `9ee93e94dcb1971a9addbc04767b4876ade15ecc9df91560a6729ffa71a12898` | benchmark framework |
| `evaluation/benchmarks/ai_coach.py` | created | none | none | `1e5d2036628ec731060a04a3f7b63a9b3db22b02064651a248575d7355d0a16f` | benchmark framework |
| `evaluation/benchmarks/contact_detection.py` | created | none | none | `022b54320c63c3fbf28715644b637e88329836554e2561fc5724e964888dd623` | benchmark framework |
| `evaluation/benchmarks/court_keypoints.py` | created | none | none | `8e5fd296843448dfb0d63c848fee34b80182f8f3506675c275ad3bd50d04d1d6` | benchmark framework |
| `evaluation/benchmarks/dashboard_views.py` | created | none | none | `270fee208b854d8f39e60d37cec92e5d550fce1f0823ee495011604b4ecf54a1` | benchmark framework |
| `evaluation/benchmarks/detector_coverage.py` | created | none | none | `dc22810fb1f6b1763b84d24a2a9fbfb9eae1dad5c5d5312a69417c1062c7d19f` | benchmark framework |
| `evaluation/benchmarks/movement_analytics.py` | created | none | none | `389c95d572dccba8838d1885bce3776d07b37f032378d5e4a71156badc94b0d5` | benchmark framework |
| `evaluation/benchmarks/player_tracking.py` | created | none | none | `5525b3960b16fba87ce049985e8a6a3ee2c0e726782de41eaeb6d40ad9df7a3f` | benchmark framework |
| `evaluation/benchmarks/pose_estimation.py` | created | none | none | `ae65293eb79eeb9ed2c5254d1664a8ff1400c98ff2d7a7257a269e96d7dfbb6f` | benchmark framework |
| `evaluation/benchmarks/rally_segmentation.py` | created | none | none | `05faa8b2ff908230d6bf3bd7ff9fcafd06d1115063591f7ffbe7a10355b00040` | benchmark framework |
| `evaluation/benchmarks/scoreboard_ocr.py` | created | none | none | `3c753a8bcb97cd223e01d28694af38161ad1efe3bc2b9603a8e9b78297e73e77` | benchmark framework |
| `evaluation/benchmarks/stroke_classification.py` | created | none | none | `36e9812b8cd892d3357e594c0cf3be7a869271ef2283f54f69faf181b30b1258` | benchmark framework |
| `evaluation/config/acceptance_thresholds.yaml` | created | none | none | `8ee12a8e9bd4f7ea06967e73f21790d3317c9a923bd72751aa32ad810d1f5fea` | benchmark framework |
| `evaluation/config/benchmark_config.yaml` | created | none | none | `ece0fa8fa610495b6c5c33d9a7ec69a70e817c030e1e0e9306ffbbe355db099f` | benchmark framework |
| `evaluation/datasets/evaluation_manifest.json` | created | none | none | `aaab831eb8d026238aaadf33181f07489f97d156a4d69a58aa08ea3393fafb64` | benchmark framework |
| `evaluation/datasets/ground_truth_schema.json` | created | none | none | `4bd4f8e2b23953f1ef02e7f0053f89ce20c76845c908645265dc7e2a4af9f071` | benchmark framework |
| `evaluation/metrics/__init__.py` | created | none | none | `4e2a99d6c8d73faaac8380797ee58d5d22d63b8b444aa5a9a63cd254371ec537` | benchmark framework |
| `evaluation/metrics/classification_metrics.py` | created | none | none | `1977929bd9a150a5420e524cf1c0940fbd6baafb4d5d668fc577ba6533b93f76` | benchmark framework |
| `evaluation/metrics/detection_metrics.py` | created | none | none | `881a9065fcb0bad6b3ecd53bd522471c1bfbdd7499b5e5555dd5af63af9ea663` | benchmark framework |
| `evaluation/metrics/geometry_metrics.py` | created | none | none | `9467a59fdd28b2b10694ced25a0669720fed87f3b0f1768f32356394b6689528` | benchmark framework |
| `evaluation/metrics/performance_metrics.py` | created | none | none | `3c56b682c24684645577998f7321b62e1e2cf14b9c2e40da55b72af1178b2aae` | benchmark framework |
| `evaluation/metrics/temporal_metrics.py` | created | none | none | `96c76e0024f75aea5d7116bfa79f423c7f40217c872a5cd463f4691dd81de1c5` | benchmark framework |
| `evaluation/metrics/tracking_metrics.py` | created | none | none | `8b3d7eb5229d76452206f609082bb985250351e668df5bf55925e07530dcf055` | benchmark framework |
| `evaluation/reports/__init__.py` | created | none | none | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | benchmark framework |
| `evaluation/reports/benchmark_summary.py` | created | none | none | `20d2fbbb718fcc7d05ef062e070aa7f99c884b53ee53b6f9cf20159f2d7d402c` | benchmark framework |
| `evaluation/results/coach_benchmarks.json` | created | none | none | `48631b77f58c3af47d6dbdf48cac23313e81d13f6f86b74089b46ec0f7a63341` | benchmark framework |
| `evaluation/results/evaluation_manifest.json` | created | none | none | `2e283adc4cf9f35455c006a4b210631f0f49e038ac18335a0d759d5dd0c764cf` | benchmark framework |
| `evaluation/results/model_benchmarks.json` | created | none | none | `2ecfb561f341df4f89edb47143e6e132c4f0d51ef365c42056c31ae2aa36064f` | benchmark framework |
| `evaluation/results/performance_benchmarks.json` | created | none | none | `fd1f04c6b906716babb76364caa1cc5d4f0378f5c1537020d8c920fa18ec478c` | benchmark framework |
| `evaluation/results/pipeline_benchmarks.json` | created | none | none | `b78b357222eb813b7a93e64cfe00f077fa7fa4b637a81a8e6284ee02dd88b635` | benchmark framework |
| `evaluation/results/superseded.json` | created | none | none | `ff0692f02138902e2f1289368e09be92579006e06e5b0825ed3dc34b1de743eb` | benchmark framework |
| `evaluation/results/tracking_benchmarks.json` | created | none | none | `5fea23878228e2b8b851f673df49c5b218638326b2a1bd2ab74f9c390354e1ae` | benchmark framework |
| `evaluation/results/history/ai_coach-20261112T042955Z-394e75.json` | created | none | none | `2ec36bf079cfc0eefa51508e5f9821d8dee797fa82e369b9603d5249ba387460` | benchmark framework |
| `evaluation/results/history/ai_coach-20261112T053559Z-b0abb7.json` | created | none | none | `498e285c974f1001b6b49a5ab9373f6fba8e78ed678315cab3a1a50d6b588876` | benchmark framework |
| `evaluation/results/history/contact_detection-20261112T035817Z-3d637c.json` | created | none | none | `d86baf85fb6faeacd7bd158d0147c224481254b68225ebd400e738f3075cb738` | benchmark framework |
| `evaluation/results/history/contact_detection-20261112T040008Z-ad08e9.json` | created | none | none | `b923327da7c6dacb679c32b470051a188ab7d5dac4c50e301f8de835fc7d1404` | benchmark framework |
| `evaluation/results/history/court_geometry_invariant-20261112T035241Z-0e2c67.json` | created | none | none | `e583cba535e54f960c70d13e4ec906477d66a6e7bdbcd16af1d421e50512890f` | benchmark framework |
| `evaluation/results/history/court_geometry_invariant-20261112T035338Z-1c9cf5.json` | created | none | none | `d667a7925bfd801431414986c58e8e037f23f352b6b195517e2a8a22701a2f93` | benchmark framework |
| `evaluation/results/history/court_geometry_invariant-20261112T052652Z-3cb57a.json` | created | none | none | `49b5b879cc417564dbd10d0b1f9e8fd2f71ae1eccbed32cd6806f3250cd88e32` | benchmark framework |
| `evaluation/results/history/court_keypoints-20261112T035313Z-284106.json` | created | none | none | `ee8bfe889dfabe3f183e7599bdfb2aaee3a8b5cd16521572634def30d5ae8161` | benchmark framework |
| `evaluation/results/history/court_keypoints-20261112T035409Z-b67ff2.json` | created | none | none | `7bf1bde8b3b08e1e905d62faec38a2355fbb9ac7e81beb1bb960a084e4ac6d40` | benchmark framework |
| `evaluation/results/history/court_keypoints-20261112T052723Z-18962b.json` | created | none | none | `da949eaef1f52e701fc3f8a6f53f21c9ff8eea8b63e0572e768bdc7efe5590f0` | benchmark framework |
| `evaluation/results/history/dashboard_views-20261112T053825Z-deab54.json` | created | none | none | `fb26b48ad08c510b4947a4c7bed7906e183e73da4df899d750c9c3cc9c5c6a3f` | benchmark framework |
| `evaluation/results/history/dashboard_views-20261112T054509Z-a0014e.json` | created | none | none | `dedfa411334c7254bba748bde2fb5ebaf712bb477313ee76e68c2a9ad8348361` | benchmark framework |
| `evaluation/results/history/movement_analytics-20261112T042126Z-64be4d.json` | created | none | none | `1a03a8303eb6cb1c8ca1ddc9ad8f80d0c86de74c6e2a3bdb02186a63bba0bf1b` | benchmark framework |
| `evaluation/results/history/movement_analytics-20261112T042151Z-d6b501.json` | created | none | none | `8118383d74b2d6eb8376f56b366a5db2b422cd972b4565ef5e066ac6e8f595f7` | benchmark framework |
| `evaluation/results/history/person_detection-20261112T052652Z-d638b5.json` | created | none | none | `2f8155fe89950b8015a167a7c83df57d018d3f45d19970910cdc9b74a3e84d75` | benchmark framework |
| `evaluation/results/history/pipeline_end_to_end-20261112T054000Z-f530fd.json` | created | none | none | `fe8b94c3655262c1353ea49f9cb248f7f82969c9ae0550e702b6305d2154dc7d` | benchmark framework |
| `evaluation/results/history/pipeline_performance-20261112T043753Z-30a585.json` | created | none | none | `d905b6c5a1380a0a510ec98b32ffd9bc5a5ab61bdb46e82d8d3990ed307ea094` | benchmark framework |
| `evaluation/results/history/pipeline_performance-20261112T044741Z-1678ea.json` | created | none | none | `7af58523be02f544b0b6785cd11353fdbdfddf684d34a44dc54ec1d39d59ef4a` | benchmark framework |
| `evaluation/results/history/pipeline_performance-20261112T044951Z-4efc6c.json` | created | none | none | `d7af2bfbc9dfef0163b67b204220594b63b25c2debe71bbb73a1c2c2950c1f56` | benchmark framework |
| `evaluation/results/history/pipeline_performance-20261112T050009Z-48b095.json` | created | none | none | `b1c1daf5df5240fc0f84e4d2af57df052a4d59973a8fc25c6cac609c8e31f481` | benchmark framework |
| `evaluation/results/history/pipeline_performance-20261112T050936Z-3f6398.json` | created | none | none | `0898362864420127d2013dbe4e63eec91f315e3d606f8d329fe15f8653a06971` | benchmark framework |
| `evaluation/results/history/pipeline_performance-20261112T051140Z-7adcda.json` | created | none | none | `0e99e6ff2d1847cd6bc3a2e970ba3dd588240bfc20f1f2776a5934508164673b` | benchmark framework |
| `evaluation/results/history/pipeline_performance-20261112T052124Z-f88bc9.json` | created | none | none | `1ea6399648f9172d33904adc203fe1dfa939a5c998b6eea07b8976292000da82` | benchmark framework |
| `evaluation/results/history/pipeline_performance-20261112T052317Z-a0f708.json` | created | none | none | `caba5949f6de04cffd582f22556625ab7fbb6347ff26b8f442ba4d4deb833a5c` | benchmark framework |
| `evaluation/results/history/pipeline_performance-20261112T052518Z-5d754d.json` | created | none | none | `cd16e3a36c4dcdc0804842537c119b4ff1e1dfbb1de85b9380868d3f450a15de` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035642Z-3b9454.json` | created | none | none | `92b1438b61693dd48b0483932310ad7549f8eb7d6a0d29523c5106e9a791283e` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035642Z-4ac4a4.json` | created | none | none | `7bd22959951b6fb0f595e4d4614362ea6b705476ea8299f6629f4dc09d7b05a0` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035642Z-92d3fe.json` | created | none | none | `3975baf1ec9f9d36cfad8f3fb444404c24d7d4c8be7747822f192992e60909d0` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035642Z-a6e7a3.json` | created | none | none | `92ce53567d40152310cf963706e1e485229d8ea986bb47efe7ac4f66d0acabfb` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035642Z-f09157.json` | created | none | none | `ec0f6f72813acf579779f8c66861d706c32adaddafb6015f538dc852b445978f` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035643Z-01c284.json` | created | none | none | `06bacaa8f88eef99f1e2dcddbf171cc4e135ead21e5e103052336277c698ad59` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035643Z-21a34b.json` | created | none | none | `4a719d3a07a1ff2aca48391729d14fac3f702969b1b140402bc1a4bc88267940` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035643Z-29b590.json` | created | none | none | `00d7d61616247ba04a7f40e3a2212d7388bf8257cf6dcd8d8c46ce1b3213a55a` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035643Z-31db7e.json` | created | none | none | `e56d3bc3fc36a3af27c0b10267c73838bcaae509eb43273fa03d498be0c27e12` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035643Z-87474e.json` | created | none | none | `bb23f708b7cd469de5feb5ade96233f826b7b5e4f56ff86b8753fdcb3c27bc2e` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035644Z-d7d804.json` | created | none | none | `182fcca8983098bc6d2f721518a2c1f7951fda43594e4daf82cb61b605ab0a72` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035644Z-e89cae.json` | created | none | none | `e6ad98e686ebff8a16294dd660a4578ba0029004d1758bf07ce6d1026a6c636d` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035657Z-123391.json` | created | none | none | `aa7f6247545cb56b5b366310db56e56dd52ab1c04cb03125aa36c93c60c18ccf` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035657Z-b7a9a8.json` | created | none | none | `88f3f8163a1dbfa5a6f9fb534e425d3b167a3278cbd53219a4187e6c054c1087` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035657Z-c9052c.json` | created | none | none | `69f2d16a279209dd8e46b9dfad0c5dfe363f6d902eb18716e0931138c1f8387c` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035657Z-f997f3.json` | created | none | none | `3b7619b8051c77deeccea0c4b553ed4ff87f2311dcba33ff2fc1b84b2bc72cfc` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035657Z-fb7b1c.json` | created | none | none | `5d0d06cbbe63f45bdafbfb0721e28574d65d1be9cb03477256103c5d50ff45f1` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035658Z-01b138.json` | created | none | none | `96b28fee0b55b7ddf9e3ea7a82b2d8652626a5128de8959c65e1c5c9d7c535f7` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035658Z-873b2a.json` | created | none | none | `5afa03324860d13c4d967b962020c37ba646a912fe03625a5ec3ecc2b93f3b5d` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035658Z-ad7056.json` | created | none | none | `cb3703925c634faef220a5fd0a29fac37bb6c1b16d2711eabe261d9023dd2b88` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035658Z-c43c83.json` | created | none | none | `d349ff5d3a80616db6e8bd356ac3817cd7977bf38b739ce6cb12614f2c087ad9` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035658Z-cb6f12.json` | created | none | none | `0a4671a0b85a28a4e9eb0277ab36d42e468f415b45d3750b7ae141c1befb762a` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035659Z-66d72b.json` | created | none | none | `65d72b329a71e5a00a0c12057209bc023302db90b7e7e234ecc0f8686dbc9d7d` | benchmark framework |
| `evaluation/results/history/player_tracking-20261112T035659Z-8bb6ec.json` | created | none | none | `ba0406c5b929f637f33634670615fa058d7e1f55ee1f97add19c58a49abb418d` | benchmark framework |
| `evaluation/results/history/pose_estimation-20261112T052652Z-17253e.json` | created | none | none | `c55c69d7609cdf2084fda2e169671533a30131c0163f446d4e835c389d6dff63` | benchmark framework |
| `evaluation/results/history/racket_detection-20261112T040058Z-e09bdb.json` | created | none | none | `d6837e16022b51398498d0f75030c89d6f0f828f21f5e1d690d9ad08bb868872` | benchmark framework |
| `evaluation/results/history/rally_segmentation-20261112T040200Z-80315f.json` | created | none | none | `5ff11bf5c36ca23389a61af036410225e4f010def309adc86c12296f048fedc0` | benchmark framework |
| `evaluation/results/history/scoreboard_ocr-20261112T040549Z-e91606.json` | created | none | none | `ffdc282d394b3445a7b06d9de6d5c623df8a58d8cf7c3a4845eb0ffa5a66ab60` | benchmark framework |
| `evaluation/results/history/scoreboard_ocr-20261112T041008Z-94104d.json` | created | none | none | `716c091c90d5ab9c33eecf632080868e373a2fd424535c99804492d19e0cc246` | benchmark framework |
| `evaluation/results/history/scoreboard_ocr-20261112T041518Z-20511d.json` | created | none | none | `b7666bbc21ddf6cad5b0b1397b9950b400ad64052da517f5f55aba8bf3fda4bc` | benchmark framework |
| `evaluation/results/history/scoreboard_ocr-20261112T042024Z-536e24.json` | created | none | none | `d93763015270e14174acd67feb9a3ccbc413ef40d27c1fd13173378f57a2b118` | benchmark framework |
| `evaluation/results/history/scoreboard_ocr-20261112T053216Z-38592a.json` | created | none | none | `09a956cf0f7c61ae384d5ecbe4d50bd4fcd322d848ecaf70d6555ecdaa342ee7` | benchmark framework |
| `evaluation/results/history/shuttle_detection-20261112T040058Z-12e2e3.json` | created | none | none | `51a4ae1dfd6aafaeb88e29782e294ff03a6dd0769483a8cac572c87287e0cbae` | benchmark framework |
| `evaluation/results/history/stroke_classification-20261112T040058Z-e003f0.json` | created | none | none | `bcad415c6d8301d7c782716bd955827d6d232bb9a14c638d41207a0b3e92b8b2` | benchmark framework |
| `evaluation/results/logs/ai_coach_run.log` | created | none | none | `7886939192c33495de8d174f39e8107131d5717cb30f857b22d29c269b3efaf2` | benchmark framework |
| `evaluation/results/logs/coach_dashboard_suite.log` | created | none | none | `53d3a943c26ed345a99bc1d51afeab76477df9bffb333d41e6b5d1cfb5638e6c` | benchmark framework |
| `evaluation/results/logs/dashboard_final.log` | created | none | none | `2c4e45d4f9181ee43159e5b8676a52960301ba6b99047f1977ef3fde4e707783` | benchmark framework |
| `evaluation/results/logs/final_benchmarks.log` | created | none | none | `8a3397b6d1fbe6a2737ed8890a45f0ab4eaf2a88576c9457db3eaab28ccabb4b` | benchmark framework |
| `evaluation/results/logs/pipeline_performance.log` | created | none | none | `36d879e15749ee9db4e50d13adbec31326a3ad5f4734add7159c057da83864ea` | benchmark framework |
| `evaluation/results/logs/pipeline_performance_final.log` | created | none | none | `c90a896d93748df803420d763a17ebc7149118d0a59aed6725d4d8c941357ca7` | benchmark framework |
| `evaluation/results/logs/player_tracking_run2.log` | created | none | none | `c6b8cb460180e981c98ae55efb339554b6c6e22aa76d960eb1c2741cc440e797` | benchmark framework |
| `evaluation/results/logs/pose_eval_fullval_20261112.log` | created | none | none | `594ce700a7830ab92b9d7e4361a427ed98df69d5e0572af31b5d8eb878b95960` | benchmark framework |
| `evaluation/runners/__init__.py` | created | none | none | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | benchmark framework |
| `evaluation/runners/run_model_benchmarks.py` | created | none | none | `2f22d0e04561377893362a30da34a35d9ad9f64f26a7babe47b5d64a9a9e7d00` | benchmark framework |
| `evaluation/runners/run_pipeline_benchmark.py` | created | none | none | `30e7b1fda9e2cc42b22d5bf66081588922e4c7fb457e24089bd2193dbec23e4e` | benchmark framework |
| `evaluation/schemas/benchmark_result.schema.json` | created | none | none | `8990f1c7f6911eb0922f181f7673e4c2a683357f3502440d995ba77170b899dd` | benchmark framework |
| `evaluation/synthetic/__init__.py` | created | none | none | `3c1eebff63374da49c5a3371533d5085350d61f0f746f350ad8f4ff7cdb262c2` | benchmark framework |
| `evaluation/synthetic/analysis.py` | created | none | none | `34746dc8a836e27acf182a891eeba67f4edb310c2d0fec41e3abb8c7797f9c6c` | benchmark framework |
| `evaluation/synthetic/court_scene.py` | created | none | none | `124a623143476127ab5a8365e81ee1376183fd9a10b8e2848bc9f415ce877a3b` | benchmark framework |
| `evaluation/synthetic/players.py` | created | none | none | `1121e36cf4714e6ae39544b4e36262cc2c7059b80015abdf4cf727fd5da17315` | benchmark framework |
| `evaluation/synthetic/video.py` | created | none | none | `d9ac6f1629aa74d7c7a26ff45972d88eadded3fc2a48d15a7c0e0ad2ae07b90b` | benchmark framework |
| `reports/BADMINTON_AI_ROLLBACK.md` | created | none | none | (this file) | remove by hand |

**Notes:**

- `scripts/contact_stroke_tests.py` held uncommitted user changes before this round (and last
  round's runner entry). Its backup keeps them.
- `.dockerignore` was regenerated and came out byte-identical, so it is not listed.
- Memory files outside the repository are not covered.

## 3. Rollback drill

**ROLLBACK_VERIFIED.** On a scratch copy of the 147 affected files (their current state), `restore.sh` exited 0: 12 of 12 modified files restored and verified against their original SHA-256, 135 of 135 created files removed. A second copy with one created file edited afterwards stopped with HASH MISMATCH and deleted nothing: yes. Output: `rollback: restored 12 files, removed 135 created files`.
