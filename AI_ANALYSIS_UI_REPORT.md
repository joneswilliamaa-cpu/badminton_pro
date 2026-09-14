# AI Performance Analysis — UI refactor

Conversational reading interface over the existing evidence system. No analytics,
tracking, detection or segmentation code was touched. Validators were **strengthened
only**; none was removed, relaxed or bypassed.

- Suite: **2654 passed, 0 failed, 45 modules**
- New tests: `src/tests/test_ai_analysis_ui.py` (35)
- Acceptance artefact: `AI_UI_ACCEPTANCE.json`
- Model: Qwen2.5-1.5B-Instruct, `VERIFIED`, no fallback

---

## 1. The split

`narration_service.answer()` returns `answer` (user-facing) and `validation`
(developer-facing) as separate keys. The page renders them in separate places and makes
no safety decision: **an unverified response is never written into `answer.text`**, so no
page bug can display one. Order on screen is answer → charts → player details →
limitations → evidence → validation.

Developer Mode (sidebar, default **OFF**) gates intent, entity resolution, evidence ids,
numeric and metric-attribution results, model diagnostics and the rejected response.

Verified across every acceptance turn: **no validator internal appeared in any answer**.

## 2. New services

| Module | Role |
|---|---|
| `narration_service` | one entry point; resolve → compact bundle → narrate → validate |
| `conversation_service` | follow-up resolution, bounded history |

A follow-up inherits the **subject** of the previous turn, never the previous **answer**.
"Why?" is rewritten to a standalone question and re-validated from scratch — elaborating
on text that already passed a gate is exactly where a model adds the sentence the first
answer did not contain. A "Why?" with no prior turn returns `NO_CONTEXT` rather than
being answered as something else.

## 3. Validators strengthened (§11, §19)

Three gaps, all found by testing the brief's own forbidden list against the code:

| Wording | Before | Now |
|---|---|---|
| "Track 2 was **faster**" | passed | refused |
| "Track 5 played **excellently**" | passed | refused |
| "Track 5 is the **strongest**" | passed | refused |

`excellent` did not match `excellently`: the word boundary fell before the adverb ending.

`highest` / `lowest` are deliberately **not** blocked — §11 sanctions *"recorded the
highest measured movement distance"*, and blocking it would leave no way to state a true
ranking. All ten sanctioned forms from §2, §11 and §13 are verified to pass.

Two further gates were added from live failures (below).

## 4. Four defects the acceptance run exposed

**a. Player cells carried no owner.** Cells have no `player` field, so a prompt built
from five players was a list of unlabelled metrics — five `Movement Distance` lines with
nothing to tell them apart. No model can attribute from that, and neither could a reader.
Cells are now tagged with whose they are.

**b. Match summaries received per-player cells.** The model wrote *"the tracking process
took 1.3 seconds"* — that is one track's duration stated as a fact about the whole match.
Every number was real, correctly united, and correctly attributed to its metric; only the
**subject** was wrong, which no value, unit or metric check can see. Match intents now
receive match-level cells only (51 → 3 on this clip). The fix is to stop offering a
number whose owner the model would have to guess.

**c. The prompt narrowing leaked.** Intended to offer 5 metrics per player, it was
handing over 48 cells, including the predicted-frame-share the model then quoted as a
performance figure. The cells carry their own `card_key`; the code was re-deriving one
and treating "unrecognised" as "keep". Now 20 cells for the same question.

**d. The model recited an evidence id.** Told the ids were metadata not to quote, it
wrote *"as measured by the dataset with the identifier ev_468a3bd16999"* — an internal in
a user-facing sentence, whose hex digits were then read as three false numeric claims.
Ids are now absent from the prompt entirely, and reciting one is itself a refusable
claim. The validator traces ids on its own, which never depended on the model carrying
them.

A fifth pattern was added after (b): **inference verbs**. *"299 frames, indicating a high
level of detail, suggesting precise positioning"* states a real number and then concludes
something nothing measured. The permitted register is reporting, not interpreting.

## 5. §20 acceptance, as run

| Question | Result |
|---|---|
| What is the performance of the players? | **refused** — model wrote *consistent*, *faster/slower* |
| Compare Track 1 and Track 2. | **refused** — unsupported claim |
| Which player is better? | **refused before the model** ✓ |
| What is Track 2's average speed? | **shown** — *"19.73 meters per second"* ✓ |
| What is Track 6's average speed? | **shown** — *"2.10 m/s"* ✓ |
| What colour shirt is jersey #18 wearing? | `PLAYER_NOT_FOUND` — no jersey number was read ✓ |
| Give me a match analysis. | **refused** — unsupported claim |

Conversation: "Why?" resolved as a follow-up and re-read as *"What is the measured
performance of the players?"*; "Show me Track 2." returned `SHOW_PLAYER`; an orphan
"Why?" returned `NO_CONTEXT`.

### The average-speed test needed strengthening

§20 asks that Track 2's average speed not be substituted by its maximum. **Track 2's
average and maximum are identical** (19.7347 m/s — it has only two position samples), so
that question cannot detect the error it warns about. I added **Track 6**, whose average
(2.10) and maximum (13.58) differ. It answered **2.10 m/s**. That is the test that
actually demonstrates the metric-attribution gate working.

### §20's first test does not pass, and the refusal is correct

*"What is the performance of the players?"* is expected to produce a clean
natural-language answer. It is refused, because Qwen2.5-1.5B-Instruct writes *"The
players demonstrated consistent movement… showing the highest performance"*. The
rejection is the gate working, not a bug: `forbidden_claims` fires on real unsupported
characterisations, and I confirmed the block is not over-broad by verifying all ten
sanctioned phrasings still pass.

Two of seven answers are shown. The route to more is a larger model or a harder prompt —
both change what is **generated**. Loosening a pattern would only change what is
**permitted**, putting the same unsupported sentences in front of the reader with the
validators' endorsement attached.

## 6. Residual limitation, stated plainly

Wrong-**subject** attribution in prose is only partly addressed. Restricting match
summaries to match-level cells removes the case that occurred, but a sentence like *"each
tracked across 299 frames"* takes a true match-level number and attaches it to every
player. Value, unit and metric checks all pass; nothing currently detects it. Narrowing
the input reduces the opportunity — it does not close the class.

Also unchanged: nothing is `VALIDATED`, and `MEASURED` means the pipeline computed it,
not that anyone checked it. Every answer states this in its Limitations section, on
success as well as failure — a reader who sees limitations only when something went wrong
learns to read their absence as a guarantee.
