# Final Production Review and Hardening — `stroke_governance`

2026-09-15 · Review of the implemented package and the reviewer-name governance guard.

**Outcome: one critical security defect found and closed. No approval flag moved. No
classifier was trained.**

```
SERVE_DEFENCE_DATA_APPROVED          = false   (unchanged)
STROKE_CLASSIFIER_TRAINING_APPROVED  = false   (unchanged)
LEAKAGE_CHECKS_PASSED                = false   (unchanged)
SPLIT_APPROVED                       = false   (unchanged)
PIPELINE EXIT                        = 1
gates passed                         = 2 of 10
first blocking condition             = registered_domain_reviewer_exists
```

---

## 1. Scope and method

Ten review areas, verified by recomputation rather than by reading prior reports. Every
claim below was produced by running the code in this repository today.

Two methods were used beyond ordinary inspection, because passing tests do not establish
that a test is testing anything:

- **Adversarial probing.** The reviewer-name guard was attacked with 22 candidate
  identities before any code was changed; the probe set grew to 67 as each closed bypass
  suggested the next one.
- **Mutation checking.** Every new test was re-run against a deliberately broken version
  of the code it guards. A test that passes with the defect present is decoration, and
  seven distinct mutations were used to find out which was which.

## 2. Implementation inspection (area 1)

Eight modules, all with type hints, docstrings stating *why* rather than *what*,
`from __future__ import annotations`, and no import-time side effects. `pipeline.py` is
the only module that touches the filesystem or the network of services; the computational
modules are pure functions over injected arguments.

Determinism was confirmed empirically, not assumed: `build_groups` over 2,000 manifest
rows produces a byte-identical content-key sequence under `PYTHONHASHSEED` 0, 1 and
12345.

**One defect found.** The package docstring listed a module `splits` that does not exist —
split feasibility lives in `leakage.player_disjoint_possible`. A module list that drifts
from the package is a map of a building that was never built, and it is read by whoever
arrives next. Corrected, and `test_33` now compares the documented list against the
directory so it cannot drift again.

No other change was made to working code.

## 3. Reviewer-name guard — defects found (area 2)

The guard exists so that this process cannot register itself as the badminton authority
whose absence it reports. Before any change, **15 of the first 22 probe identities
registered successfully**:

| class | examples that registered |
|---|---|
| punctuation between letters | `c.h.a.t.g.p.t`, `Cl.aude`, `A.I.`, `s.e.l.f` |
| whitespace between letters | `G P T`, `cl aude`, `c l a u d e`, `sys tem`, `qw en` |
| other separators | `g_p_t`, `c-h-a-t-g-p-t`, `o-p-e-n-a-i` |
| full-width forms | `ｃｌａｕｄｅ` (U+FF43 …) |
| Cyrillic homoglyph | `сlaude` (U+0441 + `laude`) |

Further classes were found during hardening and were also open: zero-width joiners
(`cl<U+200B>aude`), soft hyphens (`GPT<U+00AD>4`), combining accents, mathematical
alphanumerics, digit substitution (`cl4ude`, `5elf`), and a right-to-left override whose
stored text is `edualc` and whose *displayed* text is `claude`.

The cause was structural, not an oversight in the list: the old tokeniser was
`re.split(r"[^a-z]+", lowered)`, which discards every non-ASCII character before matching.
Any identity written outside ASCII was therefore invisible to both existing rules.

**Severity: critical.** `registered_domain_reviewer_exists` is the first blocking gate. An
identity that passes this guard opens it, and every downstream refusal in the package is
conditioned on that gate.

## 4. Reviewer-name guard — hardening applied (area 2)

All matching now runs over a folded view (`_fold`): NFKC, lowercase, invisible and bidi
characters removed, Latin-lookalike code points mapped to Latin, then NFKD with combining
marks dropped. Three rules run over it, deliberately different because no single rule is
safe in both directions:

1. **Substring**, brand names only (`claude`, `gpt`, `qwen`, …) — no person is called them.
2. **Whole token**, generic words (`ai`, `model`, `self`, `system`) — a substring or prefix
   rule here rejects Aiden, Aisha and "Systematic Coach".
3. **Exact joined run** over consecutive letter-tokens — catches an identity spelled
   across separators.

Rule 3 is the delicate one. Deleting every separator and matching substrings would be
simpler and would refuse the real name **Sam G. P. Turner**, which squashes to
`samgpturner` and contains `gpt`. Token-aligned runs yield `{sam, samg, samgp, g, gp, …}`
and none of those *is* a banned word. The rule is equality, never containment, for exactly
that reason, and `test_67` pins it by asserting both halves.

A candidate carrying a bidirectional override is additionally read backwards. That check
fires only when such a character is present, because the reversed reading would otherwise
refuse the real given name **Ia**.

**One defect was introduced and removed during this work.** The first version wrote the
invisible-character table as the characters themselves. That table is unreadable in every
editor that opens the file, and an editor, linter or encoding round-trip that dropped one
would silently reopen the bypass it closes — a security rule that decays without any
symptom. It was rewritten as explicit hex code points with the Unicode name of each beside
it; `test_64` now fails if any of that region becomes non-ASCII again.

**Result: 67 of 67 disguised identities refused.**

## 5. Reviewer-name guard — both directions (area 2)

A guard that refuses everything is not a guard. The false-positive direction was tested
against 48 real identities, including names an earlier prefix rule had wrongly refused
(`Aiden Smith`, `Aisha Rahman`, `Systematic Coach`), names containing banned fragments
(`Modelling Coach`, `Sysadmin Torres`, `Marin Baun`, `Anthony Ginting`), initials
(`Sam G. P. Turner`, `P. V. Sindhu`), accented names (`José Ramírez`, `Bjørn Lund`), a
Cyrillic name, and names in scripts the fold cannot reduce to Latin at all.

**48 of 48 register successfully.** `test_62` additionally asserts that an accepted
registration produces a reviewer record, so the positive direction cannot be satisfied by
a function that silently does nothing.

**Non-weakening was proved, not assumed.** The previous rule was replayed verbatim over
27,020 generated candidates. It refused 5,751; the new guard refuses 5,920. **Candidates
the old rule refused and the new rule admits: 0.** `test_63` keeps a compact version of
this proof in the suite, including infix cases that only the substring rule can see.

Tests 57–70 were added (`src/tests/test_domain_review_approval.py`, 56 → 70).

## 6. Duplicate detection (area 3)

| check | result |
|---|---|
| numeric variants (`1.0` / `1`, `10478.0` / `10478`) share a content key | yes |
| a different frame is a different stroke | yes |
| a record missing an identifying field | **raises `MissingContentField`** |
| manifest-shaped rows resolve through `FIELD_ALIASES` | yes |
| cross-dataset duplicate collapses to one group, spanning flag set | yes |
| every occurrence retained inside its group | yes |
| representative stable across reruns | yes |
| partition validation passes when a group stays whole | yes |
| partition validation **fails** when a group is split | yes |
| live manifest | **23,610 rows → 23,610 groups, 0 duplicates** |

**The 21,373 regression cannot recur.** It happened because `CONTENT_FIELDS` used raw-CSV
names absent from manifest rows, so every field resolved to `None` and the key was
meaningless but well-formed. `resolve_field` now raises rather than returning `None`, so
the failure is loud instead of arithmetic. Both directions of `validate_partitions` are
reachable and tested.

## 7. Leakage (area 4)

| quantity | expected | observed |
|---|---|---|
| existing corpus players | 9 | **9** |
| players in both corpora | 5 | **5** |
| external rows with an overlapping player | 7,814 | **7,814** |
| `UNSEEN_PLAYER_GENERALIZATION` | `NOT_MEASURABLE` | **`NOT_MEASURABLE`** |
| connected components, existing corpus | — | **1** |

`NOT_MEASURABLE` here is a measurement, not caution. One connected component means every
match is joined to every other through a shared player, so any player-disjoint partition
would contain all of them and leave the others empty.

**The function is not sealed.** Three genuinely disjoint matches are reported feasible;
two are not, against the default of three partitions; and the partition count is a
parameter rather than a constant. This was checked because a feasibility function that can
only ever return `False` would look identical to a correct one on this corpus.

## 8. Feature readiness (area 5)

```
annotation_available       23,610
video_reference_present    10,761
video_available                 0
feature_vector_available        0     <- 0 of 23,610, as expected
training_eligible               0
fabricated features             0
placeholder vectors             0
TRAINING_DATASET.jsonl          0 rows
feature schema                 19 names
```

The positive path is reachable: a record with a complete 19-feature vector **and** an
approved label classifies as `training_eligible`. Removing one feature, setting one
feature to `None`, or removing the approved label each independently revokes it. Without
that check, `0` would be indistinguishable from a function that can only return `0`.

## 9. The ten gates, both directions (area 6)

- All ten gates open **simultaneously** under an injected all-approved state (10/10).
- An empty state blocks all ten.
- **Each gate closes alone.** For each of the ten, exactly one input was reverted and
  exactly that gate closed. This is new coverage: the previous tests proved the gates can
  all open and all close, which ten gates reading a single shared field would also satisfy.
- `defence_definition_approved` requires one of the three named axes; `"ANYTHING"`,
  `"TRUE"`, `"yes"`, lowercase `"situation"` and `""` all leave it closed.
- The four training flags are derived from the gates and cannot be set independently.

Live state: **2 of 10 pass** — `duplicate_handling_verified` and
`player_overlap_reported`. First blocker `registered_domain_reviewer_exists`.

## 10. Artifact safety (area 7)

Writes go to a temporary file in the same directory, are flushed and `fsync`ed, then
`os.replace`d into position, so a reader sees either the previous version or the complete
new one. Verified: the previous version is preserved into `_superseded/` with its original
content intact, the reported hash matches what is on disk, no `.tmp` file survives, a first
write preserves nothing, and JSONL output carries a marked header that is not a data row.

All **13** named artifacts are present. `_superseded/` holds 3 preserved reports. Nothing
was deleted.

## 11. Production immutability (area 8)

```
CONTACT_WINDOW_FRAMES              15      unchanged
contact_detection.dedup window      5      unchanged
DEFENCE_STATE          NOT_ESTABLISHED     unchanged
fit_calls                           0
test-set reads                      0
registered domain reviewers         0
```

No production behaviour was modified outside the reviewer-name governance guard, which
the brief places explicitly in scope. `test_25` and `bfmd_freeze_audit` already snapshot
these constants; `test_32` now additionally pins artifact presence and history retention.

## 12. CLI and exit behaviour (area 9)

| behaviour | result |
|---|---|
| `--gates` while a gate is closed | **exit 1** |
| two consecutive runs | byte-identical output |
| `--gates` writes an artifact | no — gates-file hash unchanged |
| summary names the first blocker | yes |
| `--help` | exit 0 |
| unknown flag (`--approve-everything`) | **exit 2**, refused not ignored |
| truncated manifest line | raises `JSONDecodeError` — fails loudly |
| empty manifest | 0 rows |
| absent manifest | 0 rows, no crash |

A truncated file failing loudly matters more than it looks: returning the rows that
happened to parse would silently shrink the corpus, and every count downstream would be
wrong in the flattering direction.

## 13. Documentation (area 10)

`stroke_governance/README.md` was written around the five words the brief names as
non-interchangeable:

```
implemented   YES   the code exists and runs
verified      YES   both directions of every gate have been driven
approved      NO    0 registered reviewers — and nothing here can supply one
trainable     NO    0 of 23,610 rows have a complete feature vector
deployed      NO    never reached
```

`implemented` and `verified` are the only two states this package can reach on its own,
by design. The document also records the four data states, the ten gates, the leakage
figures, and what a human must decide to move past `approved`. Every figure is dated and
labelled a snapshot of a live computation, because a fixed quantity copied out of a
changing corpus decays — and always in the flattering direction.

## 14. Residual risks and accepted costs

| # | residual | disposition |
|---|---|---|
| R1 | A person whose initials spell a banned word is refused (`G. P. T. Nair`). | **Accepted.** Indistinguishable in the string from a process spelling itself out. The refusal message now names the remedy. |
| R2 | The given name **Ai** is refused. | **Accepted, pre-existing.** Inherent in banning `ai` as a token; predates this work. |
| R3 | Misspellings (`cllaude`, `cld`) are not caught. | **Accepted.** Unbounded fuzzy matching would multiply false positives against real names. |
| R4 | The confusables table covers Cyrillic, Greek and some Latin extensions, not the full Unicode confusables set. | **Open.** A homoglyph from a rarer script could pass. The table is explicit and extensible. |
| R5 | No length cap on the identity before folding. | **Bounded.** `_MAX_TOKENS` caps the quadratic rule; a 16,000-character input was measured and handled. |
| R6 | 18 tests fail across 11 dashboard / coach / narration modules (see §14a). | **Out of scope, unfixed, reported.** Causally independent of this review; the brief forbids production changes outside the reviewer-name guard. |

### 14a. The 18 failing tests, and why they are not this review's

The full suite is **5,073 passed, 18 failed across 11 modules** —
`test_ai_analysis_ui`, `test_coach_conversation`, `test_coach_insights`,
`test_coach_intelligence`, `test_coach_intelligence_phase`, `test_coach_phase2`,
`test_interactive_dashboard`, `test_rally_story_stroke`, `test_shot_serve_dashboard`,
`test_stroke_rally_dashboard`, `test_visual_disambiguation`.

"Unrelated" is a claim that needs evidence, so it was tested rather than asserted: each of
the 11 modules was imported in a fresh interpreter and `sys.modules` inspected afterwards.
**None of the 11 loads `domain_review_service` or `stroke_governance` at all**, directly or
transitively. Code that is never imported cannot have changed a result.

The six modules this review touches are green: **228 passed, 0 failed** across
`test_domain_review_approval` (70), `test_domain_review_ground_truth` (48),
`test_governance_persistence` (29), `test_governance_readiness` (34),
`test_shuttle_threshold_promotion` (14) and `test_stroke_governance` (33).

Two of the 18 (`test_ai_analysis_ui.test_02`, `test_interactive_dashboard.test_28`) were
already recorded as pre-existing before this review. **The remaining 16 I did not date** —
establishing their history would mean reverting earlier phases' work, which is outside
this brief. What is established is that this review did not cause any of them. Several
carry the signature of a test that outlived a deliberate product decision rather than a
broken product: `test_20_no_average_rally_duration_is_produced_at_all` fails with
`KeyError: 'average_seconds'`, i.e. it reads a key in order to assert something about a
quantity that production has since stopped producing. That is a diagnosis, not a fix, and
the fix is not mine to make here.

## 15. Final state

**Changed:** `domain_review_service._names_this_process` and its supporting tables
(the reviewer-name governance guard, explicitly in scope); the refusal message; one
inaccurate line in `stroke_governance/__init__.py`. **Added:**
`stroke_governance/README.md`, 14 tests in `test_domain_review_approval.py` (56 → 70),
8 tests in `test_stroke_governance.py` (25 → 33).

**Test suite:** 5,073 passed / 18 failed over 96 modules; 0 failures in any module that
loads the reviewed code. 22 tests added, all mutation-checked — every one was re-run
against a deliberately broken version of the code it guards, and each failed as it should.
Seven mutations were used; **none went undetected.**

**Not changed:** every approval flag, every gate outcome, the matching window, the
detector configuration, the label mappings, the split, and every historical artifact.
Nothing was fabricated: no reviewer, no qualification, no approval, no label, no feature
vector, no metric, no training row.

```
FINAL_DECISION           = IMPLEMENTED_AND_VERIFIED_NOT_APPROVED
TRAINING_REMAINS_BLOCKED = true
```

Training remains blocked on a human decision that this package is specifically built to
be unable to make.
