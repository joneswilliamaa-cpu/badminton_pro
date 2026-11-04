# Proposal: re-freeze the court-side validation evaluator

**Status: PROPOSED — not implemented.** It needs the project owner's explicit written approval. Nothing in this document has been applied. The freeze manifest and all 15 frozen files are unchanged (manifest sha256 `a1533a3a9cfb046527a23c86dbf98f7693d176e9b528a1682a8612aeb5cfe1e6`, `verify_freeze() == []`).

Date: 2026-10-25. Frozen file concerned: `src/stroke_doubles/court_side_validation.py` (category `evaluator`, sha256 `100cb2825b1ad81b…`).

## 1. Why a change to a frozen file is needed

The evaluator's `status()` reads a file of the four-player annotation app (lines 774–779):

```python
app_schema = os.path.join(root, "four_player_annotation", "schema.py")
if os.path.isfile(app_schema) and "PERSON_BOX" not in open(app_schema, encoding="utf-8").read():
    blockers.append({"blocker": "NO_TOOL_RECORDS_A_BLIND_HITTER_BOX_FOR_DOUBLES", ...})
```

This runtime dependency is **not necessary**, and it is harmful:

| problem | detail |
|---|---|
| only a status message | It feeds `status()` alone. `eligibility()` and `evaluate()` never use it. |
| stale | The blind hitter-box tool now exists (`hitter_truth.py`, 2026-10-24), but it does not live in `schema.py`. So `status` still reports the tool as missing. |
| fails the wrong way | If the app folder is deleted or moved, `os.path.isfile` is false and the blocker silently disappears: status looks better when the tool is gone. |
| brittle | A comment containing the word `PERSON_BOX` in `schema.py` would also remove the blocker. |
| redundant | What matters is the ground-truth document, and that is already checked directly: `gt_problems` validates the format, the box, the slot and the origin. `NO_ELIGIBLE_GROUND_TRUTH` already reports its absence. |
| couples components | It is the one runtime reference to the annotation app among the seven that keep app test 15 failing. |

## 2. Tier 1 (minimal, recommended): remove the dependency

**Diff to the frozen file** — delete the six lines; nothing replaces them:

```diff
     if crit.get("status") != "APPROVED":
         blockers.append({"blocker": "ACCEPTANCE_CRITERIA_NOT_APPROVED",
                          "detail": "status %s; owner values unset" % crit.get("status")})
-    app_schema = os.path.join(root, "four_player_annotation", "schema.py")
-    if os.path.isfile(app_schema) and "PERSON_BOX" not in open(app_schema,
-                                                               encoding="utf-8").read():
-        blockers.append({"blocker": "NO_TOOL_RECORDS_A_BLIND_HITTER_BOX_FOR_DOUBLES",
-                         "detail": "the four-player annotation app records a hitter SLOT (A-D) "
-                                   "and, only while AI output is shown, a tracker id; the "
-                                   "protocol needs a box the annotator draws blind"})
     return {"version": VERSION, "status": NOT_EVALUATED,
```

**The test that must change with it** (not frozen): `tests/test_court_side_validation.py`, test 8, lists `NO_TOOL_RECORDS_A_BLIND_HITTER_BOX_FOR_DOUBLES` among the blockers it expects. Remove that one name from the list; the other four expected blockers stay.

**What does not change:**
- the `PROTOCOL` definition, so `protocol.json` and its sha256 are identical;
- both rules and their configurations;
- the acceptance criteria;
- every other frozen file.

Only the evaluator's hash in the manifest changes, and with it the manifest's own sha256. Registrations in the proposed evaluation-registration ledger bind the **protocol** hash, so they are unaffected.

## 3. Tier 2 (optional; decide separately, preferably in the same re-freeze)

These connect the evaluator to the proposed authoritative registration (`src/stroke_temporal/evaluation_registration.py`). They are larger changes, and they make the evaluator depend on that module.

| id | today | proposed |
|---|---|---|
| R1 | `gt_problems` accepts `partition: HELDOUT` as written in the ground-truth document itself | additionally require `Registrar().status(video_sha256)["partition"] == "HELDOUT"` for every session |
| R2 | `status()` counts reviewer-registry `scope` entries (`contact_annotation`, `contact_adjudication`), which the governance module says grant nothing | count effective ledger permissions (`STROKE_ANNOTATE_PASS_1/_2`, `STROKE_ADJUDICATE`); in `eligibility()`, require the document's three annotators to be the registration's reviewers |
| R4 | `usage_problems` reads only the data-usage registry | use `Registrar().prior_use()`, which also checks the content index and refuses on any disagreement between the two |

If Tier 2 is not taken now, it should be taken before any final read. A later re-freeze is impossible once a final read has happened.

## 4. Procedure (only after written approval)

1. **Record the approval** (who, when, reference) and confirm the preconditions:
   - no final read has happened (`outputs/court_side_attribution/validation/final_access_log.jsonl` absent or empty);
   - `verify_freeze() == []` before the change.
2. **Back up** the evaluator, `tests/test_court_side_validation.py`, `freeze_manifest.json` and its `.sha256` into a new rollback folder.
3. **Apply** the Tier 1 diff (and any approved Tier 2 change) and the test edit.
4. **Re-freeze:** run `python scripts/court_side_validation.py freeze`. It refuses after a final read, and it rewrites `acceptance_criteria.json` only when that file is absent.
5. **Verify:** `verify_freeze() == []`, the protocol sha256 is unchanged (Tier 1), and the 14 other frozen files are byte-identical.
6. **Test:**
   - `tests/test_court_side_validation.py`, `tests/test_court_side_attribution.py`, `tests/test_four_player_stroke_research.py`;
   - `tests/test_evaluation_registration.py`;
   - the annotation app suite.
7. **Regression:** a full run only after the owner settles the regression-suite issue described in `reports/EVALUATION_REGISTRATION_AND_FREEZE_REVIEW.md` (two tests fingerprint rights-blocked uploads).
8. **Report** the new manifest sha256.

## 5. What Tier 1 alone does and does not achieve

- **It removes the only runtime coupling** between the frozen evaluator and the annotation app.
- **It does not by itself make app test 15 pass.** Six test and configuration references remain. Removing them without weakening the test is the decoupling package in `reports/EVALUATION_REGISTRATION_AND_FREEZE_REVIEW.md` §4: a shared draft taxonomy, and scan roots that enumerate the repository. That package also needs owner approval, because it relocates a taxonomy record.
- **It evaluates nothing, and C1–C5 / D1–D4 stay unset.**

## 6. Rollback

Restore the backed-up evaluator, test, manifest and sidecar from step 2. `verify_freeze()` then returns `[]` against the original manifest.
