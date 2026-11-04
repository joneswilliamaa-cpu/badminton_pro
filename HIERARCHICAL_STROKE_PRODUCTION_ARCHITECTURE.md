# Hierarchical stroke recognition — production architecture

Design and audit. **No model trained.** Production checkpoint, reviewer registry,
annotation policy and approved mappings all untouched.

# FINAL STATUS: `LICENSE_BLOCKED`

---

## The result that matters, and a correction to my own first reading

The redesign **does** work as intended. Splitting the flat 9-class problem into
family → subtype means two of the three models need **no serve-subtype evidence at all**,
and BFMD already has enough labelled data for both:

| Model | Classes | Examples | Matches | Needs serve subtypes? |
| --- | --- | --- | --- | --- |
| **Stroke family** | SERVE / NON_SERVE | 918 / 10,383 | 12 | **No** |
| **Non-serve stroke** | Smash, Drop, Clear, Drive, Lift, Net Shot | **8,706** | 12 (all six classes in **all 12**) | **No** |
| **Serve subtype** | High / Flick / Low Serve | **0 approved** | — | yes — still blocked |

My first conclusion from those numbers was "two models are trainable today." **That was
wrong**, and the adapter layer I built to test it is what proved it wrong.

**BFMD has 8,791 DIRECT-mapped examples with complete media and constructible 31-frame
windows — and the eligibility filter refuses every one, on `license=RESTRICTED`.**

BFMD ships no annotation licence and declares BWF TV video copyright with "do not
redistribute". Phase 13 of this brief forbids putting UNKNOWN/RESTRICTED-licence data into
production training. So the binding constraint is not data and not media. It is the
licence, and it blocks **all three** models, not just the serve one.

That is why the status is `LICENSE_BLOCKED` rather than `DATA_BLOCKED`.

## Architecture

```
VIDEO → PERCEPTION → CONTACT DETECTION → 31-frame window
                              ↓
                   STROKE FAMILY CLASSIFIER
                     ↓                  ↓
                  SERVE             NON_SERVE
                     ↓                  ↓
           SERVE SUBTYPE MODEL   NON-SERVE STROKE MODEL
           High / Flick / Low    Smash Drop Clear Drive Lift NetShot
                     ↓                  ↓
                  CANONICAL 9-CLASS EVENT LAYER
                              ↓
                  ANALYTICS → AI COACH → DASHBOARD
```

Each stage may decline. `UNCERTAIN_FAMILY`, `UNCERTAIN_SERVE_SUBTYPE` and
`UNCERTAIN_NON_SERVE` are distinct representable outcomes, so a reader can tell "could not
tell serve from rally" from "knew it was a serve, could not tell which".

## What was built

| Component | Path | Purpose |
| --- | --- | --- |
| Canonical event schema | `src/stroke/canonical_event.py` | the wall: refuses legacy labels, enforces family/class consistency, carries uncertainty |
| Dataset adapters | `src/stroke/dataset_adapters.py` | one per corpus; never merges, never translates, never promotes a mapping |
| Mapping governance | `config/stroke_taxonomy_mapping.json` | DIRECT / CANDIDATE / APPROVED / REJECTED / AMBIGUOUS, with evidence and approver |
| Hierarchical manifest | `production_hierarchical_model_manifest.json` | three models, all `checkpoint: null`, all `metrics: NOT_ESTABLISHED` |
| Data mapping | `reports/hierarchical_data_mapping.json` | per-model evidence, player overlap, licence gate |
| Tests | `tests/test_hierarchical_stroke.py` | **20/20** |

### The design property worth keeping

`training_eligible` is a **conjunction of four independent gates** — mapping status, media,
temporal window, licence — and the two corpora demonstrate the independence in opposite
directions:

- **BFMD**: mapping DIRECT ✓, media ✓, window ✓, licence ✗ → refused
- **ShuttleSet22**: licence APPROVED (MIT) ✓, mapping CANDIDATE ✗, media ✗ → refused

Neither is refused by "the gate". Each is refused by a *different* gate, which is what
stops the filter collapsing into one check wearing four names.

## The generalization caveat this audit uncovered

**Match-level splitting does not give player independence here, and must not be claimed
to.**

BFMD's 12 matches contain **9 distinct players**, 6 of whom appear in more than one match.
**Shi Yu Qi appears in 7 of the 12.** Every feasible split shares players between train and
test, so a model could learn a player rather than a stroke and the held-out score would not
reveal it.

Match-level generalization is what this corpus can support. Player-independent
generalization is not, and no split of these 12 matches will change that.

## Legacy labels

`block` (919), `net_kill` (93), `press` (155), `push` (510) are mapped **REJECTED** with
`target_label: null` — not renamed, not merged, not hidden. They remain valid `NON_SERVE`
evidence for the *family* question, which is the one place they are useful, and they can
never reach the canonical event layer: `canonical_event()` raises on them.

`serve` (833) is **AMBIGUOUS** — resolvable only by human review.

## Status justification

`LICENSE_BLOCKED`, not:

- ~~ARCHITECTURE_BLOCKED~~ — the architecture is designed, implemented and tested
- ~~MEDIA_BLOCKED~~ — BFMD media is complete: 12/12 videos, 918/918 windows
- ~~MAPPING_BLOCKED~~ — the six non-serve classes are DIRECT; only serve mappings are open
- ~~DATA_BLOCKED~~ — true for the serve model alone, not for the other two
- ~~READY_FOR_TRAINING~~ — no licence basis for production training on the only usable corpus
