# The two Coach tests that pinned the old rally call

For the project owner and engineers. Date: 2026-11-15. Task
BADMINTON-PRODUCTION-READINESS-003, phase C2.

## 1. Decision

**Neither test was edited, deleted or weakened. Both pass.** The two Coach services now ask
the canonical rally service, through the same call the tests pin.

| Test | Result before this round | Result now |
| --- | --- | --- |
| `src/tests/test_coach_phase2.py` test 05 | pass (services on the old source) | pass, 48 of 48 in the module |
| `src/tests/test_coach_intelligence_phase.py` test 26 | pass (services on the old source) | pass, 40 of 40 in the module |

## 2. Review of each test

### `test_05_the_summary_reuses_the_existing_timeline_and_rally_services`

```python
block = code.split("def match_summary(")[1].split("\ndef ")[0]
assert "MAS.event_timeline(" in block
assert "RLY.summary(" in block
assert "match_overview(" in block
```

| Question | Answer |
| --- | --- |
| Intended behaviour | `match_summary` must **reuse** the services that own the timeline and the rallies. It must not count rallies itself |
| Old contract | `RLY` was `rally_service`, the reader of the pipeline's own rally layer |
| New contract | the owner of rally records is `canonical_rally_service`. Its `summary()` returns the same shape |
| Is the assertion obsolete? | No. "Ask the owner, do not recompute" is exactly the rule the canonical contract exists to enforce |
| Is there a compatibility requirement? | Yes: the returned keys (`available`, `total`, `measured_durations`, `longest`, ...) |

### `test_26_the_recommendation_service_reads_availability_from_the_owners`

```python
block = code.split("def available_evidence(")[1].split("\ndef ")[0]
assert "F.measurement(" in block
assert "RLY.summary(" in block
assert "STK.contact_frames(" in block
```

Docstring: "It never decides what 'available' means; the report formatter and the event
services do." Same analysis, same answer: the assertion is about delegation to an owner, and
it stays valid.

## 3. What was changed instead

In each of the two functions, one import:

```python
# before
from streamlit_app.services import rally_service as RLY
# after
from streamlit_app.services import canonical_rally_service as RLY
```

The call `RLY.summary(records)` is unchanged, so the pinned text is still there, and it now
reaches the canonical set. `canonical_rally_service.summary` was written last round to return
the shape `rally_service.summary` returns, so no adapter was needed and there is no second
source of truth.

**This is stated plainly because it could be mistaken for a trick:** the tests check a piece
of source text, and the text is unchanged while its meaning moved. The meaning moved in the
direction the tests ask for (the rally owner), and the following tests prove the behaviour,
not the text.

## 4. Tests added to prove the new source is used

`tests/test_canonical_rally_contract.py`:

| Test | What it proves |
| --- | --- |
| 08 | with a canonical set of 2 rallies published and an **empty** pipeline layer, `match_summary` reports 2. Run with `rally_service.summary`, `segments` and `rally_details` replaced by functions that raise |
| 09 | the same for `available_evidence` |
| 10 | inside each function the name `RLY` is bound to `canonical_rally_service`, and `rally_service` is not imported there |
| 13 | no file under `streamlit_app/` calls a pipeline-layer rally reader, apart from the canonical service and the pinned producer |
| 15 | on the generated analysis, both services, the pages and the table report the same 8 rallies |

## 5. What happened on the way

The first version of the wider migration broke four **other** tests in
`test_coach_intelligence_phase.py`:

| Test | Why it failed | Fix (in the services, not the tests) |
| --- | --- | --- |
| 03 | it pins the call `RLY.segments(` in `match_story`'s movement events | same approach: that function's `RLY` is now the canonical service |
| 16, 19 | a numbered-rally answer lost its contact count | when no canonical set has been published for the frames, `details` returns the pipeline layer's own per-rally count |
| 18 | a stroke name appeared in a rally answer | same fix: the pipeline layer's own wording is used in that source |

All four pass unchanged. They are the reason section 4 of
`CANONICAL_RALLY_INTEGRATION_FINAL.md` describes the pipeline-only source.

## 6. Owner note

If you would rather the tests name the new owner explicitly, the one-line change in each is
`"RLY.summary(" in block` to `"canonical_rally_service" in block`. It is not needed for
correctness and was not made.
