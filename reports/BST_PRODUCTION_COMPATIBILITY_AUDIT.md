# BST production compatibility audit (four-player doubles)

**Date:** 2026-10-26.

| | |
|---|---|
| **Decision** | **NO-GO** for four-player integration |
| **Status** | `AUDIT_COMPLETE` (integration `BLOCKED`) |

This round was read-only. No file other than this report changed, nothing was installed, no weights were fetched, no model ran, nothing was trained, no restricted data was touched, and production behaviour did not change.

## 1. State inspected

| item | finding |
|---|---|
| upstream repository | <https://github.com/Va6lue/BST-Badminton-Stroke-type-Transformer>. HEAD **`c93acfa736ed784ba7bea4ec9d360001dea9b728`** (2026-10-15), checked with `git ls-remote`; GitHub reports licence **MIT**. |
| vendored copy | `src/stroke_bst/` (`BST_CG_AP`), pinned to upstream **`fb9b310`**. The only difference from HEAD is one README badge line (verified 2026-10-21; HEAD unchanged since). Licence copy: `src/stroke_bst/LICENSE_BST.txt`. |
| project integration | `config/bst_stroke_classifier.json`: `INTEGRATED_DISABLED`, `enabled: false`, `checkpoint: null`. Earlier report: `reports/BST_STROKE_CLASSIFIER_INTEGRATION.md`. Tests: `tests/test_bst_stroke_classifier.py`, 36/36 in the current regression. |
| regression record | `CURRENT_RUN` = `s2audit22_RUN_20261026T095250` (VALID_PASS, 73 modules, 3,261 passed, 4 pre-existing failures) |
| release states | TRAINING_BLOCKED, INTEGRATED_DISABLED, LEGACY_ALL_OFF (unchanged) |

## 2. Checkpoints and dependencies

| question | evidence | status |
|---|---|---|
| are the weights available? | README "Weights" links three **Google Drive folders**: ShuttleSet, BadmintonDB, TenniSet. Not in the repository. | listed, **not verifiable** |
| hashes | none published | **NO CHECKSUM** |
| terms for the weights | MIT covers the repository's contents; the Drive files are outside it, and no terms are stated for them | **UNRESOLVED** |
| training data | ShuttleSet and BadmintonDB: BWF broadcast **singles**. The project records BWF broadcast video as LICENSE_BLOCKED. | **UNRESOLVED / BLOCKED** |
| format and loading | `.pt` state dicts. The project's adapter loads with `weights_only=True`, derives sequence length, input width and class count **from the tensors**, and requires a checkpoint record (path, sha256, size, source URL, upstream commit, licence evidence) before loading. | safe path exists; no checkpoint registered |
| dependencies | upstream pins Python 3.11 and PyTorch 2.4. The vendored model runs on the project's PyTorch; nothing new to install. | OK |
| runtime and memory | not measurable without weights | not measured |

## 3. Feature-schema compatibility matrix

| aspect | BST (`BST_CG_AP`, vendored source) | existing classifier (`BFMD_offline_tcn.pt`) | four-player pipeline |
|---|---|---|---|
| players per frame | **exactly two**: the frame rule needs two in-court players with a pose | **one** hitter, plus a 4-feature opponent group | four players, with stable match-local identities |
| pose | COCO-17 joints relative to the player's box, optionally with bones (`JnB_bone`); upstream used MMPose | COCO-17 relative to the box, visibility, joints in court coordinates | COCO-17 2-D top-down pose (ships disabled) |
| position | ankle midpoint → court homography → `(x/6.10, y/13.40)` (ShuttleSet's doubles-court frame; equivalent to the project's frame) | court position of the hitter (and opponent group) | per-shot court geometry |
| shuttle | position normalised by video width and height; missing → zeros under BST's own rule | shuttle presence, position and interaction features | detected and tracked shuttle |
| window | 30, 72 or 100 frames depending on the variant; segmentation such as "between two hits"; sequences padded or truncated to length | 31 frames centred on the contact (offline) | contact candidates (unverified) |
| classes | court-half-prefixed (Top/Bottom): 25 or 35 (ShuttleSet) or 18 (BadmintonDB) | 12 BFMD labels | draft 7 |
| output | logits → softmax | softmax | — |
| doubles opponents | **not representable.** The second player stream is a single opponent; in doubles two players stand on each side. | opponent group masked by the adapter (out of distribution) | — |

**Semantic conclusion.** Matching COCO-17 joint order and the shared court frame do **not** make BST compatible. It requires exactly two players per frame and labels each stroke by **court half**. Feeding it a doubles frame means choosing two of four players. Every choice either drops a partner or mislabels the second stream's meaning. The adapter therefore refuses doubles (`MATCH_FORMAT_NOT_SINGLES`), which is correct.

## 4. Hitter attribution is entangled in BST's labels

BST's classes are `Top_<stroke>` and `Bottom_<stroke>`. The model decides **which half hit** as part of the stroke label. In singles that identifies the player. In doubles each half holds two partners, so the half cannot identify P1–P4.

The required pipeline keeps attribution separate:

> detection → tracking → four-player identity → contact and hitter attribution → stroke classification

BST would need its half prefix discarded, and attribution taken only from the existing attribution stage. Even then, its input still encodes a two-player scene.

## 5. Source-to-target mapping proposal (court-half prefix removed)

| source label (ShuttleSet terms; BadmintonDB in brackets) | proposed target | confidence |
|---|---|---|
| 殺球 smash; 點扣 (35-class only) [Smash] | smash | DIRECT; 點扣 VARIANT |
| 長球 clear [Clear] | clear | DIRECT |
| 切球 drop; 過渡切球 (35) [Dropshot] | drop | DIRECT; 過渡切球 VARIANT |
| 平球 drive; 後場抽平球 (35); 防守回抽 (35) [Drive] | drive | DIRECT; variants VARIANT |
| 挑球 lift; 防守回挑 (35) [Net-Lift] | lift | DIRECT; variants VARIANT |
| 放小球 net drop; 勾球 cross-court net shot [Net-Shot] | net_shot | VARIANT for 放小球 and 勾球; DIRECT for Net-Shot |
| 發短球 short serve; 發長球 long serve [Serve] | serve | DIRECT; short/long lost |
| 推球 push; 撲球 rush | — | **UNRESOLVED** (push/rush is an open taxonomy question) |
| 擋小球 block [Block] | — | **UNRESOLVED** |
| [Net-Kill] | — | **UNRESOLVED** (a kill at the net; neither smash nor net_shot by definition) |
| 未知球種 unknown | — | **UNRESOLVED** |

**Serve versus return of serve.** BST's serve classes are serve strokes. The return of serve carries its own stroke label, as in ShuttleSet.

**No target metrics may be computed.** The target taxonomy is a draft, and every row above needs approval.

## 6. Evaluation overlap and readiness

- **BST's published results** use ShuttleSet split by match 30/5/5 (best macro-F1 0.81 in the paper) and BadmintonDB split 8:1:1 per class. The latter leaks matches across splits. Both are **singles broadcast** results, and **not** evidence about doubles.
- **The project's 41 local ShuttleSet videos** come from the dataset BST trained on. Any evaluation on them would overlap its training data.
- **`EVALUATION_BLOCKED`:** no eligible doubles evaluation set exists (see `reports/S2_DOUBLES_AUDIT_AND_ELIGIBILITY_20261026.md` and `reports/JVC_MODEL_COMPATIBILITY_AUDIT.md`).

## 7. Event output contract (proposal; no schema change made)

The existing doubles events already carry match, frame, timestamp and attribution status. A versioned extension for any experimental classifier (`stroke_event/2`, additive, so existing consumers are unaffected) would add:

| field | meaning |
|---|---|
| `player_id` | P1–P4 from the existing identity stage, or `null` |
| `hitter_attribution_status` | from the attribution stage; never from the classifier |
| `stroke_label` | target label, or `null` with an `abstention_reason` |
| `confidence` | with its semantics stated (uncalibrated softmax) |
| `model_id`, `checkpoint_sha256`, `feature_schema_version`, `taxonomy_version` | provenance |
| `abstention_reason` | for example `HITTER_UNCERTAIN`, `CONTACT_INVALID`, `WINDOW_INCOMPLETE`, `IDENTITY_UNSTABLE`, `MATCH_FORMAT_NOT_SINGLES`, `MODEL_NOT_PERMITTED` |
| `training_eligibility` | from the eligibility manifest; never asserted by the classifier |

Migration would be additive fields under a new schema version, with old consumers reading `stroke_event/1` fields unchanged. **Not implemented:** no classifier is permitted to run.

## 8. Stages

| stage | result |
|---|---|
| A: read-only audit | done (this report) |
| B: isolated adapter | **already exists** (`src/stroke_bst/`): disabled, safe loading, hash-checked checkpoint record, fail-closed, doubles refused. **No new adapter is justified:** a doubles adapter would have to fake BST's two-player input. |
| C: evaluation readiness | **blocked**: no permitted weights, no approved taxonomy, no eligible doubles evaluation set, no independent match groups |
| D: production proposal | **not justified** |

## 9. Final status record

| question | answer |
|---|---|
| status | **`AUDIT_COMPLETE`**; integration **`BLOCKED`** |
| compatible with the current four-player feature pipeline? | **no**: two-player input and court-half labels |
| weights available and permitted? | listed on Google Drive; **no checksum, no terms; not permitted** for the intended use |
| evaluation possible? | **no** (`EVALUATION_BLOCKED`) |
| files changed? | only this report (new) |
| inference or training? | **none** |
| restricted data access attempted? | **none** |
| production behaviour changed? | **no** |

## 10. What would change the decision

1. **A hitter-only BST variant,** retrained with a one-player stream. That is a new model, which needs eligible doubles data.
2. **Published weights** with checksums and explicit terms.
3. **A rights determination** for models trained on BWF broadcasts.
4. **An eligible doubles evaluation set** with an approved taxonomy and at least 3 independent match groups.

The earlier JVC finding stands: JVC needs RGB clips and MediaPipe 33-joint pose, has no published code and declares no licence.

**Rollback:** delete this report. Nothing else changed, so no regression was needed, and `s2audit22_RUN_20261026T095250` remains valid.
