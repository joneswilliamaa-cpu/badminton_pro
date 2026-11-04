# Final Security Review and Production Sign-Off — `stroke_governance`

2026-09-15 · Reviewer-name governance guard, gate integrity, and fail-closed verification.

**Verdict: security-hardened and verified for fail-closed governance. Training and domain
approval remain blocked. Not production-deployed.**

```
SERVE_DEFENCE_DATA_APPROVED         = false
STROKE_CLASSIFIER_TRAINING_APPROVED = false
LEAKAGE_CHECKS_PASSED               = false
SPLIT_APPROVED                      = false
registered_domain_reviewer_exists   = false
PIPELINE_EXIT                       = 1
gates_passed                        = 2/10
reviewers                           = 0
FIT_CALLS                           = 0
```

---

## 1. Critical defect summary

The reviewer-name guard could be bypassed by a disguised identity. It is the control that
stops this process — or any AI-named identity — registering as the badminton domain
authority. **15 of the first 22 probe identities registered successfully** before any
change, including `c.h.a.t.g.p.t`, `G P T`, `cl aude`, `ｃｌａｕｄｅ` and `сlaude`.

Severity is high because `registered_domain_reviewer_exists` is the **first blocking
gate**. A forbidden identity that registers opens it, and every downstream refusal in the
package is conditioned on that gate. The failure would also be silent: a registered
reviewer looks exactly like a legitimate one in every artifact the pipeline writes.

## 2. Root cause

```python
re.split(r"[^a-z]+", normalized_name)
```

The character class `[^a-z]` treats **every** non-ASCII-lowercase character as a
separator, so the tokeniser discarded the entire non-ASCII plane before matching. Two
consequences, one intended and one not:

- Full-width, Cyrillic, Greek, accented and zero-width spellings became invisible to the
  token rule — they were split away rather than compared.
- The substring rule ran over the raw lowercased string, so it too never saw a
  homoglyph-substituted brand.

This was structural, not a gap in the banned-word list. Adding entries to the list could
never have fixed it.

## 3. Security fix details

Matching now runs over a folded view produced by `_fold()`:

1. **NFKC** — collapses full-width, mathematical-alphanumeric and other compatibility forms.
2. **Lowercase.**
3. **Invisible-character removal** — 9 codepoints (soft hyphen, ZWSP, ZWNJ, ZWJ, LRM, RLM,
   word joiner, BOM, Mongolian vowel separator).
4. **Bidirectional-control removal** — 9 codepoints (embeddings, overrides, isolates),
   merged into the same 18-entry translation table.
5. **Homoglyph mapping** — 45 source codepoints folding onto 24 target letters, drawn from
   Cyrillic, Greek and Latin extensions.
6. **NFKD + combining-mark removal** — folds accents to their base letters.

Three matching rules then run over that view, deliberately different because no single
rule is safe in both directions:

| rule | scope | why not the others |
|---|---|---|
| substring | brand names (`claude`, `gpt`, `qwen`, `gemini`, `copilot`, `anthropic`, `openai`, `chatbot`, `llm`) | no person is called these, so they match inside a word |
| whole token | generic words (`ai`, `model`, `self`, `system`, `assistant`, `automated`, `pipeline`) | substring or prefix here rejects Aiden, Aisha, "Systematic Coach" |
| exact joined run | every banned word | catches identities spelled across separators, which rules 1–2 never see contiguously |

A candidate carrying a bidirectional override is **additionally read backwards**, because
such a character makes the displayed name differ from the stored one (`U+202E` + `edualc`
displays as `claude`). That check fires only when an override is present — the reversed
reading would otherwise refuse the real given name **Ia**.

Deterministic: no randomness, no dict-ordering dependence, no I/O. `_MAX_TOKENS = 64`
bounds the quadratic rule, and runs longer than the longest banned word (9 characters)
are never built. Digit/symbol substitution is a separate 10-entry table applied only to
the exact-run rule.

## 4. Unicode and homoglyph coverage

All 13 required disguise classes were probed. **67 of 67 refused.**

| class | representative vector | result |
|---|---|---|
| ASCII disguise | `chatgpt`, `gpt4`, `claude_3` | refused |
| punctuation-separated | `c.h.a.t.g.p.t`, `Cl.aude`, `A.I.` | refused |
| whitespace-separated | `G P T`, `cl aude`, `c h a t g p t` | refused |
| repeated separators | `c...h...a...t...g...p...t`, `c   l   a   u   d   e` | refused |
| mixed casing | `ChatGPT`, `CHATGPT`, `C L A U D E` | refused |
| full-width | `ｃｌａｕｄｅ` (U+FF43 …) | refused |
| homoglyph substitution | `сlaude` (U+0441), `gрt` (U+0440), `οpenai` (U+03BF) | refused |
| invisible characters | `GPT<U+00AD>4` | refused |
| zero-width | `cl<U+200B>aude`, `c<U+200D>laude` | refused |
| bidirectional controls | `<U+202E>edualc`, `<U+202B>claude<U+202C>` | refused |
| combining marks | `cla<U+0301>ude` | refused |
| normalization variants | `<U+1D49E><U+1D4C1>…` (math script), `<U+1D406><U+1D40F><U+1D413>` (math bold) | refused |
| letter-token / separator insertion | `g_p_t`, `o-p-e-n-a-i`, `sys tem`, `qw en` | refused |

Digit and symbol substitution was also closed (`cl4ude`, `cl4ud3`, `5elf`, `m0del`,
`c1aude`, `g p 7`), applied only to the exact-run rule so that ordinary names containing
digits are unaffected.

Mixed-script identities fold to one reading (`test_73`), and names genuinely written in a
script the table cannot reduce to Latin — Chinese, Korean, Cyrillic — are left alone and
still register.

## 5. False-positive analysis

**48 of 48 legitimate identities accepted**, including every name required by the brief:

```
Aiden Smith        accepted      (an earlier prefix rule refused this)
Aisha Rahman       accepted      (an earlier prefix rule refused this)
Systematic Coach   accepted      (an earlier prefix rule refused this)
Sam G. P. Turner   accepted
```

`Sam G. P. Turner` is the load-bearing case. Deleting separators and matching substrings —
the obvious simpler fix — turns it into `samgpturner`, which **contains** `gpt`.
Token-aligned joined runs produce `{sam, samg, samgp, g, gp, gpturner, …}` and none of
those **is** `gpt`. The rule is equality, never containment, and `test_67` asserts both
halves so the distinction cannot be lost.

Also accepted: `Modelling Coach`, `Sysadmin Torres`, `Selfridge Court`, `Automation Park`,
`Aileen Osman`, `Marin Baun`, `Anthony Ginting`, `P. V. Sindhu`, `J. R. Smith`,
`José Ramírez`, `Bjørn Lund`, `Анна Popova`, `王懿律`, `안세영`, `Ia Beridze`.

### The two documented caveats, unchanged

```
G. P. T. Nair   REFUSED   initials are indistinguishable from a spelled-out identity
Ai              REFUSED   'ai' is banned as a whole token; predates this work
```

Both are **policy, not defect**, and neither was silently removed. `test_72` asserts
`G. P. T. Nair` is still refused, so a future change that quietly relaxes the policy fails
a test rather than passing unnoticed.

The refusal message states the remedy without exposing the rules:

> `'gpt' may not be registered as a reviewer. This process cannot be the authority whose
> absence it reports. If you are a person whose name or initials happen to spell this,
> register with a fuller form of your name; the check reads the letters, not the
> punctuation between them.`

`test_75` asserts the remedy is present **and** that the message leaks none of
`_fold`, `_joined_runs`, `_CONFUSABLES`, `_INVISIBLE`, `NFKC`, `NFKD`, `codepoint`, `0x`,
`regex`, `re.split` or `homoglyph` — a refusal that explains the matching rules is a map
of how to get past them.

## 6. Non-weakening comparison

The previous rule was replayed verbatim over an identical, seeded corpus of 27,020
candidates (banned words with every affix and separator, real names, and 20,000 random
strings):

```
old rule refused                      = 5,751
new rule refused                      = 5,920
newly refused by the hardening        =   169
old-rule refusals admitted by new rule =     0     <- the number that matters
SUPERSET_HOLDS = True
```

`test_63` keeps this proof **in the suite**, not only in a scratch script: it rebuilds a
seeded 4,000+ candidate corpus, computes `old_refused` and `new_refused`, and asserts
`old_refused ⊆ new_refused`. It fails with the offending identities named if
`old_refused ∩ new_accepted` ever becomes non-empty. Mutation M09 confirms it fires.

## 7. Mutation-testing results

Twelve deliberately broken variants, each breaking one property. The **whole** 75-test
module was run against each, so a mutant killed by an older test still counts as killed.

```
mutants introduced = 12
mutants detected   = 12
mutants surviving  =  0
```

| mutant | killed by |
|---|---|
| M01 no Unicode normalization | 57, 65 |
| M02 no homoglyph mapping | 57, 65, 73 |
| M03 no invisible-character removal | 65 |
| M04 ASCII-only tokenization (the original defect) | 57, 73 |
| M05 prefix matching only | 57, 58, 59, 60, 61, 62 +8 |
| M06 substring matching only | 57–62 +5 |
| M07 no joined-run matching | 57, 58, 59, 60, 66, 68 +5 |
| M08 weakened whole-token matching | 57, 59, 68 |
| M09 delete one forbidden brand | 63, 69, 71 |
| M10 change one codepoint mapping | 57, 73 |
| M11 allow `chatgpt` (explicit backdoor) | 69, 71 |
| M12 allow non-ASCII identities | 57, 68, 73 |

**One honest observation.** M03 is killed by a single test. That is not a coverage gap so
much as a design fact: because the joined-run rule treats an invisible character as a
separator, `cl<U+200B>aude` is still caught by rule 3 even with the invisible table
emptied. The table is therefore **defence in depth** rather than the sole barrier, and its
removal shows up only in `test_65`, which asserts the fold reaches ASCII. Worth knowing
before anyone decides the table is redundant — it is redundant *only while rule 3 stays as
broad as it is today*.

## 8. Reviewer-registration security results

Every check drives the **public** `register_reviewer` path, not the private helper, so the
result is what a caller actually experiences.

```
disguised identities refused          67 / 67
legitimate identities accepted        48 / 48
forbidden brands refused              9 / 9   (each, plus 13 composites)
FORBIDDEN_AUTHORITIES refused        11 / 11  (imported, never re-typed)
registered reviewers after testing     0
```

`test_62` additionally asserts an accepted registration **produces a reviewer record**, so
the positive direction cannot be satisfied by a function that silently does nothing.
`test_70` asserts the forbidden list is still imported from
`threshold_authority.FORBIDDEN_AUTHORITIES` rather than restated, so the new tables cannot
become a second, divergent copy.

## 9. Gate-integrity results

```
all ten gates open simultaneously   yes (10/10 under injected evidence)
each gate closes on its OWN evidence yes (10/10, and closes ALONE)
empty state                          blocks all ten
live state                           2/10 passed
first blocker                        registered_domain_reviewer_exists
PIPELINE EXIT                        1
```

"Closes alone" is the check that matters and it is new: for each of the ten, exactly one
input was reverted and exactly that gate closed. Ten gates reading one shared Boolean
would satisfy "all open" and "all closed" and fail only this. Mutation testing confirms it
— wiring `player_overlap_reported` to the reviewer count is caught by `test_26`.

Missing evidence never counts as approval: every gate defaults false, and
`defence_definition_approved` additionally requires one of the three **named** axes, so
`"ANYTHING"`, `"TRUE"`, `"yes"`, lowercase `"situation"` and `""` all leave it closed.

The four training flags are derived from the gates by `training_flags()` and cannot be set
independently. A reviewer-name bypass was the only path from an unauthorised identity to
an open first gate, and it is closed.

## 10. Duplicate-detection results

```
23,610 rows -> 23,610 duplicate groups, 0 duplicate strokes
duplicate groups spanning partitions = 0
21,373 (the previous defective result) does not recur
```

The regression is fixed at its cause. `CONTENT_FIELDS` previously used raw-CSV names
(`match`, `rally`, `type`) that manifest rows do not carry (`match_id`, `rally_id`,
`source_label`), so every field resolved to `None` and produced a key that was well-formed
and meaningless. Now:

- `FIELD_ALIASES` resolves each identifying field under either spelling;
- `resolve_field` **raises `MissingContentField`** rather than returning `None`, so an
  unresolvable record fails loudly instead of hashing;
- numeric canonicalisation makes `1.0` / `1` and `10478.0` / `10478` one stroke;
- nothing is deleted — every occurrence is retained inside its group and a representative
  is chosen for training rather than substituted for the evidence;
- the representative is deterministic across reruns, and content keys are byte-identical
  under `PYTHONHASHSEED` 0, 1 and 12345.

`validate_partitions` is driven in **both** directions: it passes when a group stays whole
and fails when a group is split.

## 11. Leakage-analysis results

```
SERVE        =  6,081
DEFENCE      =  1,678
NEEDS_REVIEW = 15,851
TOTAL        = 23,610      (6,081 + 1,678 + 15,851 = 23,610, reconciles)

防守回挑 = 871
防守回抽 = 807

existing-corpus players                    = 9
overlapping players                        = 5
external rows involving overlapping players = 7,814
connected components                        = 1
UNSEEN_PLAYER_GENERALIZATION = NOT_MEASURABLE
```

One connected component means every match is joined to every other through a shared
player, so a player-disjoint split over the existing corpus is **arithmetically
impossible**, not merely unapproved. `NOT_MEASURABLE` is a measurement.

The feasibility function is not sealed: three genuinely disjoint matches are reported
feasible, two are not against the default of three partitions, and the partition count is
a parameter. **No unseen-player generalization is claimed, and training is not approved.**

## 12. Feature-readiness results

```
annotation_available       23,610
video_reference_present    10,761
video_available                 0
feature_vector_available        0     <- 0 of 23,610
training_eligible               0
fabricated features             0
placeholder vectors             0
TRAINING_DATASET.jsonl          0 rows
feature schema                 19 names
```

Rows without a vector are **flagged and retained**, never zero-filled, never
placeholder-filled, never discarded. The 12,849 rows with no video reference at all are
retained with a `MISSING_VIDEO_REFERENCE` flag — ShuttleSet22's `match.csv` has no `url`
column, and that is a reported limitation rather than grounds to drop the annotation.

The positive path is reachable: a record with a complete 19-feature vector **and** an
approved label classifies `training_eligible`. Removing one feature, setting one feature
to `None`, or removing the approved label each independently revokes it — so `0` is a
measurement, not a function that can only return `0`.

## 13. Full-suite test results

**Modules this review touches — re-run after every change, final state:**

```
test_domain_review_approval.py      75 passed   0 failed   (was 56)
test_stroke_governance.py           33 passed   0 failed   (was 25)
test_domain_review_ground_truth.py  48 passed   0 failed
test_governance_persistence.py      29 passed   0 failed
test_governance_readiness.py        34 passed   0 failed
test_shuttle_threshold_promotion.py 14 passed   0 failed
                                   ---------
                                   233 passed   0 failed
```

**27 tests added** across the two modules, all mutation-checked.

**Whole suite (96 modules):** a full re-run was in flight when this document was written.
The previous complete run, taken after the guard hardening and before the 5 tests added in
this pass, was **5,073 passed / 18 failed over 96 modules**, with every failure in the
dashboard / coach / narration modules analysed in §14 and none in a module that loads the
reviewed code. The figure to trust is whichever run is dated latest; this section is
updated in place rather than appended to, so a stale number cannot survive here.


## 14. Unrelated-failure dependency analysis

Eighteen tests fail in eleven modules: `test_ai_analysis_ui`, `test_coach_conversation`,
`test_coach_insights`, `test_coach_intelligence`, `test_coach_intelligence_phase`,
`test_coach_phase2`, `test_interactive_dashboard`, `test_rally_story_stroke`,
`test_shot_serve_dashboard`, `test_stroke_rally_dashboard`, `test_visual_disambiguation`.

Non-causality was **tested, not asserted**. Each module was imported in a fresh
interpreter and `sys.modules` inspected afterwards:

```
direct references to domain_review_service / stroke_governance   0 / 11 modules
transitively loaded after import                                 0 / 11 modules
```

Code that is never imported cannot have changed a result.

**What is NOT established:** only 2 of these failures
(`test_ai_analysis_ui.test_02`, `test_interactive_dashboard.test_28`) were previously
dated as pre-existing. **The history of the remaining 16 is not established**, and dating
them would require reverting earlier phases' work, which is outside this scope. They are
therefore reported as *causally independent of this review* — not as "pre-existing".

Some carry the signature of a test that outlived a deliberate product decision rather than
a broken product: `test_20_no_average_rally_duration_is_produced_at_all` fails with
`KeyError: 'average_seconds'`, i.e. it reads a key in order to assert something about a
quantity production has since stopped emitting. **That is a diagnosis, not a fix.** None of
these modules was modified.

## 15. Files modified

| file | change | kind |
|---|---|---|
| `streamlit_app/services/domain_review_service.py` | `_names_this_process` rewritten; `_fold`, `_joined_runs`, `_INVISIBLE`, `_BIDI_OVERRIDES`, `_CONFUSABLE_GROUPS`, `_LEET`, `_MAX_TOKENS` added; `import unicodedata`; refusal message extended with the remedy | **production security change** |
| `stroke_governance/__init__.py` | docstring only — removed a `splits` module that does not exist | documentation |
| `src/tests/test_domain_review_approval.py` | 56 → 75 tests | tests |
| `src/tests/test_stroke_governance.py` | 25 → 33 tests | tests |

`domain_review_service._names_this_process` is the **only shipped production file
modified**, and it is reviewed separately in §1–§8 above precisely because it is a
production security change, even though the governance requirements already cover it.

No other production module, configuration file, detector parameter, label mapping, split,
or approval record was touched.

## 16. Files generated

```
stroke_governance/README.md                    the five-state vocabulary and package map
STROKE_GOVERNANCE_PRODUCTION_REVIEW.md         the 15-item production review
STROKE_GOVERNANCE_SECURITY_SIGNOFF.md          this document
```

No artifact was deleted. `_superseded/` retains 3 preserved reports.

## 17. Remaining caveats

| # | caveat | disposition |
|---|---|---|
| C1 | `G. P. T. Nair` is refused — initials are indistinguishable in the string from a spelled-out identity. | **Policy, documented, test-pinned.** Message names the remedy. Not to be relaxed without the project owner's decision. |
| C2 | The given name `Ai` is refused. | **Pre-existing policy**, inherent in banning `ai` as a token. Unchanged. |
| C3 | Misspellings (`cllaude`, `cld`) are not caught. | **Accepted.** Unbounded fuzzy matching would multiply false positives against real names. |
| C4 | The homoglyph table covers Cyrillic, Greek and some Latin extensions — not the full Unicode confusables set. | **Open.** A homoglyph from a rarer script could pass. The table is explicit, hex-encoded and extensible. |
| C5 | Invisible-character removal is defence in depth; only `test_65` detects its removal (see §7). | **Documented.** It is the sole barrier only if rule 3 is ever narrowed. |
| C6 | No length cap on the identity before folding. | **Bounded.** `_MAX_TOKENS` caps the quadratic rule; a 16,000-character input was measured and handled. |
| C7 | 18 unrelated test failures; 16 undated. | **Out of scope, unfixed, reported** (§14). |

## 18. Production-immutability confirmation

```
window (CONTACT_WINDOW_FRAMES)  = 15                unchanged
contact_detection dedup window  = 5                 unchanged
DEFENCE                         = NOT_ESTABLISHED   unchanged
FIT_CALLS                       = 0
test-set reads                  = 0
tie-breaks applied              = 0                 (policy: NONE_DECLARED; ties reported, not broken)
evaluation policy               = NOT_APPROVED, authority None
ENG-001                         untouched  (owner UNASSIGNED, no decision)
ENG-002                         untouched  (owner UNASSIGNED, no decision)
ENG-003                         untouched  (owner UNASSIGNED, no decision)
open_count                      = 3
```

`PENDING_ENGINEERING_DECISIONS.json` was last written 26 hours before this review and was
not opened for writing by it. `config/unified_pipeline.yaml` (429 h) and
`bfmd_dataset_service.py` (43 h) are likewise untouched.

## 19. Explicit confirmation that no training occurred

**No classifier was trained.** `FIT_CALLS = 0` and test-set reads `= 0`, asserted by
`test_25` and by `bfmd_freeze_audit`. `TRAINING_DATASET.jsonl` contains **0 rows** and its
header records `row_count: 0`. `training_gate().training_permitted` is `false`. No
`.fit()`, `.train()` or equivalent was called at any point in this review, and the
pipeline refuses to generate a training dataset while any gate is closed.

## 20. Explicit confirmation that no approval flags were changed

**No approval flag was moved, and none could have been:** all four are derived from the
gates by `training_flags()` and cannot be set independently.

```
SERVE_DEFENCE_DATA_APPROVED          = false   (unchanged)
STROKE_CLASSIFIER_TRAINING_APPROVED  = false   (unchanged)
LEAKAGE_CHECKS_PASSED                = false   (unchanged)
SPLIT_APPROVED                       = false   (unchanged)
registered_domain_reviewer_exists    = false   (unchanged)
```

Content verified directly, not inferred: `SPLIT_APPROVAL_RECORD.json` holds
`SPLIT_APPROVED: false` with `selected_option: null`; `TAXONOMY_APPROVAL_RECORD.json`
holds `null` for the A_SERVE and B_DEFENCE decisions and for every defensive and related
label decision. **0 reviewers are registered.** No reviewer, qualification, approval,
label, feature vector, metric or training row was fabricated.

---

## Sign-off

**Security-hardened and verified for fail-closed governance, with training and domain
approval still blocked.**

The package is `implemented` and `verified`. It is **not** `approved`, **not** `trainable`,
and **not** `deployed`. `approved` requires an authorised human domain reviewer, and no
evidence this package generates can substitute for that — which is the property the
reviewer-name guard exists to protect, and the reason its bypass was the most serious
finding in this review.
