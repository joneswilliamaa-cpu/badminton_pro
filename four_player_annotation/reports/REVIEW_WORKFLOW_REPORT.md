# Correctness-first stroke labelling review workflow

**Version:** 1 (2026-10-21). **Scope: annotation quality and taxonomy review only.**

- No model was trained or loaded, and no taxonomy was approved.
- No production configuration, flag, protected file, rights, consent, permission or approval record changed.
- `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are unchanged.

## 1. What changed and why (all inside `four_player_annotation/`)

| file | change | why |
|---|---|---|
| `schema.py` | record `four_player_stroke_annotation/2`: separate `hitter_uncertainty` and `stroke_uncertainty` ({reason, candidates, note}), plus `guidance_version`. New rules: (1) a recorded hitter uncertainty forbids a slot, so a guessed slot is never the hitter; (2) a stroke uncertainty forbids a label, except `DEFINITION_UNCLEAR`; (3) a submitted UNKNOWN needs its reason; (4) candidates must be slots or draft labels; (5) status words (unknown, unresolved, out, out_of_scope, …) are never a class, whatever a taxonomy says | keep hitter and stroke uncertainty apart; never force a class; record why |
| `annotation.py` | uncertainty edits are substantive (they clear confirmations); new events record the guidance version; submit refuses an UNKNOWN without its reason; review may carry a reviewer's **reading** (RETURN / REJECT only), checked like a label and kept in the audit history. It never replaces the annotator's reading | disagreements become evidence, not overrides |
| `guidance.py` + `config/labeling_guidance.draft.json` (new) | the seven candidates' provisional descriptions (exactly as given), general rules, the push/rush rule, and the overlaps for review. Only ever a draft; applies only to the taxonomy it names; must describe exactly its labels | consistent labelling without approving definitions |
| `summary.py` (new) | review summary: review states, label counts (recorded / reviewed), UNKNOWN vs UNRESOLVED, hitter reasons, taxonomy-review flags, disagreements. Resolves nothing; marks synthetic stores `SYNTHETIC_PRACTICE_NOT_EVIDENCE` | evidence for the owner's six-vs-seven decision |
| `export.py` | export `/2`: the three new fields exported; a taxonomy-review flag adds `TAXONOMY_REVIEW_PENDING:<reason>` to a record's ineligibility reasons | flagged examples can never look training-ready |
| `app.py` | draft-guidance panel; separate hitter and stroke "why" fields with candidates as evidence only; evidence typed without a reason is refused; a taxonomy-review column; the reviewer's reading inputs; a **Review summary** tab | the workflow in the UI |
| `tests/test_four_player_annotation.py` | tests 22–26; tests 8, 9 and 21 updated (an UNKNOWN now needs a reason; "unknown" fails as `NOT_A_STROKE_CLASS`) | the brief's required proofs |
| `tests/mutation_check.py` | 23 new mutants (79 in all) | each new safeguard must have a test that fails without it |
| `README.md` | workflow, guidance, uncertainty rules, reviewer reading, summary, tests | — |

**Not changed:**
- `config/taxonomy.draft.json` (the seven-label draft; same bytes);
- `config/stroke_taxonomy.production.json` (protected);
- `rights.py`, `demo.py`, `store.py`, `video.py`;
- the demo authorisation;
- practice-mode isolation.

**Schema version 2 and existing records.** No version-1 record exists on disk: the real store and the practice store are both absent [V]. A version-1 record would be refused, never reinterpreted.

## 2. The workflow

1. **Inspect** the frames around the contact: ±1 / ±N steps, the frame strip, and overlays if wanted.
2. **Choose a draft label only when the evidence supports it.** The guidance panel shows the provisional descriptions and rules. No label is pre-selected.
3. **Record the hitter separately:** A–D, or UNKNOWN with why (and the possible slots as evidence).
4. **If the stroke cannot be labelled:** UNKNOWN with why. Push/rush is `POSSIBLE_PUSH_RUSH`; two-way ambiguity is `BETWEEN_CANDIDATES`; a stroke outside the seven is `NOT_A_CANDIDATE_LABEL`; a chosen label with an unclear definition gets `DEFINITION_UNCLEAR`.
5. **Confirm both and submit.** Uncertain events go to review exactly as recorded.
6. **The assigned adjudicator reviews:** approve, return (with notes and optionally their own reading), or reject. A reviewer never reviews their own event.
7. **The Review summary** gives the owner frequencies, flags and disagreements. Nothing is resolved automatically.

## 3. Tests and checks

| check | result |
|---|---|
| `python -X utf8 four_player_annotation/tests/test_four_player_annotation.py` | **26 passed, 0 failed, 0 skipped** (21 before this change; tests 22-26 added; tests 8, 9, 21 updated) |
| `python -X utf8 -m pytest -q -p no:cacheprovider four_player_annotation/tests/test_four_player_annotation.py` | **26 passed in 19.02 s** |
| `python -X utf8 four_player_annotation/tests/mutation_check.py` | **79 of 79 mutants detected** (23 new: schema rules, submit reasons, reviewer reading, guidance, summary, export flag, UI); the unmodified copy passed 26 of 26; nothing left behind |
| live launch, port 8535, redirected config and demo folder | health 200, bound to 127.0.0.1; stopped; port freed |
| record hashes (27: rights, consent, permission, approval logs, taxonomies, checkpoints, flag configs, owner documents) | **0 changed** |
| protected files (`dashboard_wiring_protection.py compare review_workflow_before review_workflow_after`) | **59 compared, 0 changed**; live fingerprint identical |
| baseline (`stroke_readiness_baseline.py`) | 13 sections identical; flags `LEGACY_ALL_OFF`, 0 rollout flags on, stroke classification `enabled: false` |
| release / training | `INTEGRATED_DISABLED`; `TRAINING_BLOCKED`, `training_started: false` |
| rights gates | demo and real verdicts identical (demo PASS for annotation only; 9 real videos refused); demo world unchanged |
| git status (all files) | new: `guidance.py`, `summary.py`, `config/labeling_guidance.draft.json`, `reports/FOUR_PLAYER_TAXONOMY_REVIEW_DRAFT.md` (plus this report) |
| full regression | **not run**: only files inside `four_player_annotation/` and a Markdown report changed; no regression module imports the app (test 15) |

How the brief's required proofs are covered: seven draft candidates without touching the production taxonomy (22, 21); unknown / unresolved never become classes (23, 8); push/rush never mapped (23, 26); hitter and stroke separate (24, 26); uncertain events go to review unforced (25, 26); synthetic exports training-ineligible (20, 23); blocked real footage refused before decoding (20, 17, 11); rights and permission gates unchanged (11, 21, record hashes); no training, rollout or legacy flag enabled (15, baseline).

## 4. Rollback

Copy the seven backups in `outputs/stroke_classification/rollback/review_workflow_20261021/before/` over their files; each is byte-identical to the pre-edit file, sha256 recorded. Then delete the new files:
- `four_player_annotation/guidance.py`;
- `four_player_annotation/summary.py`;
- `four_player_annotation/config/labeling_guidance.draft.json`;
- this report;
- `reports/FOUR_PLAYER_TAXONOMY_REVIEW_DRAFT.md`.

Nothing outside `four_player_annotation/` and `reports/` was edited.


## Note (2026-10-25): the draft taxonomy moved

`config/taxonomy.draft.json` (in this app) is now the shared project file `config/doubles_stroke_taxonomy.draft.json` (in the repository's `config/`). Its bytes are unchanged (sha256 `cc8bb896db03bffa…`) and it is still `DRAFT_NOT_APPROVED`.
