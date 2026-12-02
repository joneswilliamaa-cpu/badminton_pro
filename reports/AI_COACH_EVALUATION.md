# AI Coach evaluation

For engineers and the project owner. Date: 2026-11-12. Result label: **SYNTHETIC_ONLY** (one
synthetic singles analysis; the coach and the model are the real ones).

## 1. What the coach is

| Question | Answer (verified) |
| --- | --- |
| Configured model | Qwen2.5-1.5B-Instruct, Q4_K_M, served by Ollama (`qwen2.5:1.5b`). The coach checks the declared identity and digest (`65ec0654…`) before use and refuses any other model; there is no fallback model |
| Service | `streamlit_app/services/ai_coach/coach_service.py`, called by the AI Coach view (`views/ai_coach.py:_answer`) and the coach pillar |
| Data passed in | the dashboard context (per-player measurement bundles, labels, positions), the comparison/comparability blocks, and the cached contact/stroke/rally result (`contact_stroke.result_for`) |
| Video frames | **no**: no pixel reaches the model |
| Player statistics | yes |
| Stroke and rally events | yes: answered by a deterministic events mode (`event_facts.py`) that reuses the dashboard's own counts |
| Stored analyses | yes: the loaded analysis |
| Can it invent facts? | the facts are computed before the model is called. The model may only rephrase them, and a validator rejects any rewrite that adds, drops or changes a number, unit, entity or metric attribution; the deterministic text is then shown |

## 2. Evaluation

**Setup:**

- The eight questions of the brief, three repeats each (24 answers).
- The analysis: `evaluation/synthetic/analysis.py`, 2,669 frames, 8 rallies, known per-player
  distances. It went through the real persistent-identity post-pass and slot view.

**Scoring:**

- Every number in every answer was traced back to the analysis record.
- Where the generator knows the truth, the answer was checked against it.

Record: `ai_coach-20261112T053559Z-b0abb7`. A first run with two over-strict checks is superseded.

| Metric | Value |
| --- | --- |
| Numbers in answers | 318 |
| **Unsupported numeric claims** | **0** (acceptance invariant: MET) |
| Answers with any unsupported number (hallucination rate) | 0 of 24 |
| Factual accuracy on the four answerable questions | 4 of 4 |
| Response consistency across repeats | 8 of 8 questions identical |
| Model text actually shown to the user | **0 of 24** |
| Model rewrites rejected by the validator | 15 (all movement answers) |
| Latency | median 11.4 s, max 12.5 s; deterministic event answers 4.1 s |

### By question

| Question | Mode | What the coach said | Verdict |
| --- | --- | --- | --- |
| Which player covered more distance? | movement (rewrite rejected) | lists both players' distances (151.27 m, 153.17 m) and speeds; **does not say who covered more** | numbers correct, question not directly answered |
| How many rallies were recorded? | events | "8 rallies were segmented. The longest ran 6.43 s …", plus a statement that accuracy is not measured | correct (record 8 = generator 8) |
| Which player performed more smashes? | events | "PLAYER_01 0, PLAYER_02 0. The two are level on smashes" | consistent with the record (0 smashes classified) |
| What were the longest rallies? | events | the longest rally, 6.43 s, with its time span and 4 strokes | correct |
| Which court zones had the most activity? | not recognised | says it did not recognise the question, then gives movement measurements | honest refusal; capability gap |
| What patterns are visible in the match? | not recognised | the same | capability gap |
| Which player needs improvement? | not recognised | the same; makes no evaluative claim | correct refusal of an unsupported judgement |
| What evidence supports the recommendation? | not recognised | the same | capability gap |

## 3. Findings

1. **The coach does not invent numbers.** 0 of 318 numbers were untraceable, and refusals are
   explicit.
2. **The language model contributes nothing a user sees.**
   - Every rewrite it was offered was rejected by the validator: the first rejection seen
     (`ADDED_NUMBER "100"`, `DROPPED_NUMBER`) is typical.
   - It costs about 7 s per movement answer.
   - Earlier rounds measured the same register problem with this 1.5B model
     (`qwen-narration-gates`).
   - The useful levers are a larger model or a tighter prompt. The validator should not be
     loosened.
3. **Comparison questions get a list, not an answer.** "Which player covered more distance?"
   returns both distances and leaves the comparison to the reader.
4. **Two numberings in one conversation.** Movement answers say "Player 1 / Player 2" (canonical
   slots: S1 near, S2 far). Event answers say "PLAYER_01 / PLAYER_02", which are court halves:
   PLAYER_01 is the **far** half. So "Player 1" and "PLAYER_01" are different people here, and
   nothing in the answer says so (O15).
5. **Half of the brief's questions are outside the coach's recognised modes:** zones, patterns,
   improvement, evidence.

## 4. Not evaluated

| Item | Why |
| --- | --- |
| Answers about real matches | no eligible analysis |
| Doubles conversations | not run |
| Multi-turn context | not run |
| The narration model (`cond.llm-narration`) | not loaded by the production configuration |
