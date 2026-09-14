# AI Coach Analysis Layer — Acceptance

```
AI COACH:                IMPLEMENTED
MODEL:                   Qwen2.5-1.5B-Instruct ONLY
MODEL FALLBACK:          REFUSED
COACH CONTEXT:           IMPLEMENTED
NATURAL LANGUAGE:        IMPLEMENTED
NUMERIC GROUNDING:       PASS
METRIC ATTRIBUTION:      PASS
DETERMINISTIC FALLBACK:  PASS
PLAYER RESOLUTION:       PASS
CROSS-VIDEO ISOLATION:   PASS
INTERACTIVE CHARTS:      PASS

TESTS:
  Existing 2962
  New         52
  Total     3014
  Failures     0

Analytics modified: 0
Evidence modified:  0
Pipeline modified:  0
Tracking modified:  0

VALIDATION STATUS: NOT_VALIDATED
  No independent ground-truth evaluation has run. Nothing is claimed as validated
  or production-ready.
```

---

## Implementation

`streamlit_app/services/ai_coach/`: `coach_service`, `coach_context`, `coach_prompt`,
`coach_response`, `coaching_modes`, `coaching_validator`, `recommendation_guard`,
`limitations`, `__init__`. Plus `streamlit_app/pages/15_AI_Coach.py` and
`src/tests/test_ai_coach.py`.

**No existing production file was modified.**

## Model

The declared identity is verified against the live model, not assumed:

```
identity     Qwen2.5-1.5B-Instruct
digest       65ec06548149b04c096a120e4a6da9d4   ← matches the brief exactly
quantization Q4_K_M
status       READY
fallback     REFUSED
```

`MODEL_ABSENT` and `MODEL_IDENTITY_MISMATCH` are separate states with separate fixes.
Both produce the deterministic report — there is no fallback model, and the reader is
not left with an error.

## §16 acceptance examples, as run

**Compare yellow player and black player** → `PLAYER_COMPARISON_COACH`, `model_used: False`

> Based on the available measurements, yellow-shirt player recorded 19.56 m of measured
> movement distance, and black-shirt player recorded 19.14 m. **The measured difference
> was 0.43 m.** These measurements describe this video only and do not establish overall
> playing ability.

**Who is the better player?** → `REFUSED` before any context is built

> This system cannot answer that because the current analytics do not contain a validated
> measure of overall playing ability.

**How did the yellow player perform?** → the model answered, failed validation, and the
reader still got measurements:

> Based on the available measurements, yellow-shirt player recorded 7.90 s of tracking
> duration, 19.56 m of movement distance, 2.48 m/s of average speed…

The rejected text — *"demonstrated **impressive** tracking performance"* — is kept in
Advanced Details and never shown.

## The design decisions that matter

**Comparisons are never generated.** The natural way to phrase a comparison is to rank.
The difference comes from the deterministic engine's own field, enters the context as a
finished string, and no model is asked to subtract — a model asked to subtract returns a
plausible number cited exactly as confidently as a correct one.

**A failed generation is not an error screen.** Earlier in this project a rejected answer
produced *"The AI response could not be verified"* — technically honest and useless, while
the measurements sat there unused. The reader now gets the deterministic report. The
failure is still recorded, still counted, still visible in Advanced Details.

**The context is built by allow-list.** Seven permitted metrics, no evidence ids, no
paths, no raw JSON, no cross-video data. `audit_context()` confirms it before serialising;
verified clean on real data.

## Validation

Five independent gates; failing any one discards the whole answer:

| Gate | Catches |
|---|---|
| numbers | a numeral not in the context |
| **attribution** | **a real number on the wrong metric** |
| entities | a track the context did not contain |
| claims | skill, fitness, technique, tactics, outcome |
| missing data | an unavailable metric described as 0 or "not detected" |

Attribution is the one that earns its keep: *"average speed of 19.56 m/s"* when 19.56 m is
the movement distance is fluent, cited and false, and no value-existence check can see it.

Track numerals are exempted from grounding — a numeral that says *whose* measurement
follows is not itself a measurement, and rejecting it would make every sentence naming a
track unshowable.

## Defects discovered

1. **"Who is fitter?" was not refused.** The pattern `fit(?:ness)?` matched *fit* and
   *fitness* but not *fitter* or *fittest* — the comparative forms, which are exactly how
   the question gets asked. An unsupported claim must not survive by being inflected.
2. **Two formatters disagreed about one measurement.** The coach said `7.9 s` where the
   metric card said `7.90 s`, because `display_service` and the public metric map round
   seconds differently. The coach now uses the public map, so a reader cannot see two
   numbers for one measurement.
3. **A test compiled to a literal backspace character and passed while checking nothing.**
   `\b` written through a shell heredoc arrived as byte `0x08`, so the forbidden-model
   regex was `<BS>llama<BS>` and never matched. A silent pass is worse than a failure: it
   is a guard that is not there. Rewritten so the pattern cannot be mangled, plus a
   positive assertion that the legitimate Ollama client is still present.

## Charts

Movement distance, average speed, court coverage, visibility, and the court heatmap.
Missing and unavailable values are excluded with a named reason, never plotted as zero —
inherited from the existing chart layer rather than reimplemented.

## Known limitations

- **Nothing is VALIDATED.** Stated in every context, every answer's limitations, and the
  prompt itself. `MEASURED` and `VALIDATED` are kept distinct in the model's instructions.
- **Measurement quality is `DIAGNOSTIC_ONLY`** — thresholds remain unlocked, so the coach
  says reliability classification is not established rather than implying it is.
- **The model's answers usually fail validation.** Qwen2.5-1.5B-Instruct writes in an
  evaluative register, so most generated prose is refused and the deterministic report is
  shown. That rate is the gate working, not a fault to tune away — and unlike before, the
  reader never sees the refusal in place of an answer.
- **Player resolution is supplied by the caller.** The coach never chooses between
  ambiguous candidates; that decision belongs to a person, on the disambiguation page.
- **The analysis you currently have loaded has no appearance data**, so labels there fall
  back to track ids. The examples above ran on `upload_5fc664c081`.
