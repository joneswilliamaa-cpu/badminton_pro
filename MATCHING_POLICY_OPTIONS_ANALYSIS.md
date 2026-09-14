# Matching Policy Options — Comparative Analysis

Phase 25 · Step 3 · **Evaluation only. No option is implemented, chosen, or partially
applied. No production matching behaviour was changed and no tie-break was applied.**

Decision request: `DUPLICATE_CONTACT_ENGINEERING_DECISION.md`
(`ENG-001-DUPLICATE-CONTACT-OWNERSHIP`, **UNRESOLVED**, owner **UNASSIGNED**).

---

## 0. The measured situation these options address

| quantity | value |
|---|---|
| project contact events with >1 BFMD match | **711** |
| …with contradictory labels | **662** (1,334 rows) |
| …with the same label twice | **49** (99 rows) |
| total rows involved | **1,433** |
| of those, currently matched (EXACT/WITHIN_WINDOW) | **805** of 4,158 (19.4%) |
| contradictory groups holding a complete 19-feature vector | **106** |
| same-label groups holding a complete 19-feature vector | 6 |
| contradictory groups that are consecutive strokes in one rally | **662 / 662** |
| rows currently `ELIGIBLE_FOR_REVIEW` inside a collision | **0** |

All 1,433 rows are held at `INELIGIBLE_DUPLICATE`. The eligible-for-review set (759 rows)
contains none of them, so **every option below starts from the same baseline: nothing is
currently being trained on, and no option can "lose" eligible rows that are already
excluded.** What the options differ on is what becomes *recoverable*.

---

## Option A — Reject all one-to-many matches

Any project contact event claimed by more than one BFMD annotation is dropped entirely.

**Rows and events excluded:** 1,433 rows across 711 events. Of these, 805 are currently
matched correspondences (19.4% of 4,158). 112 events hold a complete 19-feature vector
(106 contradictory + 6 same-label).

**Effect on training coverage:** The eligible set stays at 759 — no change, because these
rows are already excluded. The real cost is *opportunity*: 112 complete vectors can never
be recovered under this rule, including 47 `block + smash` events. `smash` is hit hardest
— 133 complete vectors but only 68 eligible, and this option makes that permanent.

**Effect on leakage risk:** Lowest of all options. It removes the possibility of one
vector carrying two targets, and also removes same-label duplication (one vector appearing
twice with the same target, which would inflate a class and could place near-identical
rows on both sides of a split).

**Preserves one vector / one label?** **Yes, by construction.** Every surviving event has
exactly one annotation, so exactly one candidate label.

**Required approval:** Engineering only — the contact-detection / matching layer owner. No
domain review, because no label is assigned or adjudicated.

**Required tests:** that no surviving event has more than one annotation; that the 49
same-label groups are dropped *deliberately* rather than incidentally; that the rule is
deterministic; and that a collision presented to the rule is rejected rather than silently
reduced.

**Honest summary:** the safest option and the least informative. It throws away the 49
same-label groups, where there is no contradiction at all — only duplication.

---

## Option B — Reject only contradictory-label collisions

Drop the 662 contradictory groups; keep the 49 same-label groups.

**Rows excluded:** 1,334 (763 matched). Retained: 99 rows across 49 events (42 matched).

**Effect on same-label duplicates:** This is the crux. The 49 retained groups still have
**two annotations claiming one event and one feature vector**. The contradiction is gone;
the **duplication is not**. 48 of the 49 are consecutive strokes carrying the same label —
two successive net shots, for instance — so the underlying resolution mismatch is
identical, merely invisible because the labels happen to agree.

**Can same-label duplicates still create leakage?** **Yes, in two distinct ways:**

1. *Class inflation* — one feature vector contributes two rows with the same target,
   overweighting that class relative to its true frequency.
2. *Split contamination* — if the split unit is ever finer than the match, two rows sharing
   one feature vector could land on opposite sides of a train/test boundary. That is not a
   near-duplicate; it is the *identical* vector on both sides.

**Is a canonical event-ownership rule needed?** **Yes — unavoidably.** Option B does not
remove the need for one; it hides it. To retain a same-label group you must still answer
"which of these two annotations owns this event, and what happens to the other?" Option B
without an ownership rule is Option A with 99 unexplained rows.

**Preserves one vector / one label?** Only after the ownership rule is added. On its own,
no.

**Required approval:** Engineering for the rejection; the ownership rule may need domain
input if it uses stroke semantics.

**Required tests:** no contradictory group survives; **and** a retained same-label group
yields exactly one row, never two; and the same feature fingerprint never appears in two
partitions.

**Honest summary:** looks more surgical than Option A but is not complete on its own. Its
main value is that it forces the ownership question into the open rather than answering it
by deletion.

---

## Option C — Narrow the matching window

Measured sweep, reproduced from Phase 24. **Hypothetical: computed by truncating existing
matches. No window was changed.**

| window ±N | collision groups remaining | matched rows retained | matched rows lost |
|---|---|---|---|
| **15 (current)** | **711** | **4,158** | **0** |
| 12 | 329 | 3,909 | 249 |
| 10 | 123 | 3,748 | 410 |
| 8 | 30 | 3,657 | 501 |
| 5 | 3 | 3,554 | 604 |
| 3 | 1 | 3,425 | 733 |
| **1** | **0** | **2,183** | **1,975 (47.5%)** |
| 0 | 0 | 427 | 3,731 |

> **±1 is the only window that removes every collision, and it costs 1,975 of 4,158
> matched correspondences — 47.5% of all correspondence in the corpus.**

**This is not an approved production solution.** The production window is **15 frames and
was not changed.** Three reasons it should not be adopted on this evidence:

1. **It is a global change for a local problem.** The window governs all matching, not just
   the 711 contested events. Narrowing it discards correct matches everywhere to suppress
   a defect in 10.5% of events.
2. **It would be tuning against an external corpus.** The 15-frame window is declared and
   untuned. Choosing a new value because it makes BFMD join cleanly is fitting a production
   constant to one dataset.
3. **It does not fix the cause.** Even at ±3, one collision survives — and the detector is
   still emitting one event for two strokes. The mismatch is hidden, not resolved.

**Validity note:** the sweep is exact for "would this row still match this event" (the
matcher searches outward from offset 0, so narrowing only truncates the search). It does
**not** model re-grading of ambiguous or rejected events.

**Required approval:** contact-detection layer owner, with full re-validation of matching.

---

## Option D — Temporal event-sequencing matcher

Align the BFMD stroke *sequence* to the project event *sequence* within a rally, instead of
matching each annotation independently to its nearest event.

This is the only option that addresses the **cause** — the detector and the annotation
disagree about how many strokes occurred — rather than discarding the symptom. Its benefit
is also **entirely unmeasured**, and that must not be presented as if it were a benefit.

### Design questions that must be answered before any implementation

1. **How are consecutive strokes separated?** The colliding annotations are 1–29 frames
   apart (median 14). What evidence distinguishes "two strokes" from "one stroke detected
   twice"? Shuttle direction reversal is a candidate signal; nothing currently measures it
   for this purpose.
2. **How is event duration represented?** A project event has `start_frame`, `peak_frame`
   and `end_frame`. Sequence alignment needs a declared notion of which of these defines
   event identity and ordering — currently only `peak_frame` is used for matching.
3. **How are multiple BFMD annotations associated?** Strictly one-to-one, or may one event
   legitimately own two annotations under some declared rule?
4. **How are ties handled deterministically?** If two alignments score equally, the tie
   must resolve the same way every run. A tie-break rule is exactly what is currently
   forbidden and unapproved — designing one is part of this option, not a prerequisite
   satisfied elsewhere.
5. **How are missed detections represented?** BFMD has 11,301 annotations; only 4,158
   currently match. An alignment must express "this stroke has no detected event" as a
   first-class state, never by shifting the alignment to fill the gap.
6. **How is frame uncertainty handled?** The emitting frame trails the peak by +5 to +10
   frames (Phase 22). Alignment must model that offset explicitly rather than absorbing it
   into a tolerance.
7. **How is the method validated independently?** It cannot be validated on the labels it
   is meant to enable — that is circular. An independent validation set, or a
   reviewer-adjudicated subset, is required *before* adoption.

**Leakage risk:** real. If the alignment is fitted or tuned using the stroke labels, the
matcher learns the target it is meant to supply.

**Required approval:** contact-detection layer owner to build; domain review still required
before any label is approved.

**Required tests:** determinism; one-to-one guarantee; correct behaviour when the two
sequence lengths differ; explicit missed-detection state; proof the alignment does not read
labels.

---

## Option E — Human adjudication

A qualified reviewer decides, per contested event, which stroke it is — or that it is
unusable.

**Reviewer inputs:** the video segment spanning the event; the project event frame; the 2–3
BFMD annotation frames and their labels; the rally context; and the frame deltas. The
reviewer should *not* see any model output or any automated preference.

**Blind-review requirements:** the reviewer must not be shown a suggested answer, a
proximity ranking, or which annotation the matcher would have picked. Presenting a default
converts adjudication into confirmation. If two reviewers are used, they must not see each
other's decision before recording their own.

**Adjudication outcomes:** the event is stroke X; the event is stroke Y; the event is
neither; the event is unusable (occluded, ambiguous, or genuinely two contacts). "Unusable"
must be a first-class outcome — an adjudication protocol with no refusal option produces a
forced answer.

**Disagreement handling:** governed by the inter-rater policy, which is **not approved** and
has no declared agreement statistic or threshold. That policy must be approved **before**
adjudication begins, not after the disagreement rate is known.

**Audit trail:** every adjudication recorded append-only with reviewer identity, role,
qualification basis, rationale, timestamp, protocol version and taxonomy version. A
decision without provenance does not count.

**Approval requirements:** a registered badminton domain reviewer. **Currently zero are
registered**, so this option cannot start today.

**Scale:** 662 contested events, 106 of them with complete 19-feature vectors. Adjudicating
only the 106 recovers the highest-value subset at roughly one sixth of the effort — but
that is a scoping observation, not a recommendation, and a subset chosen by feature
completeness is not a random sample of the contested population.

---

## Option F — Multi-label targets

Permit an event to carry `block + smash` as a combined target.

**Not currently compatible, and must not be implemented without a new target
representation and model specification.** Four reasons:

1. **The training design is one vector / one label.** The feature matrix pairs one
   19-feature vector with one target. A multi-label target is a different problem —
   multi-label classification with per-label thresholds and its own metrics — not a
   configuration change.
2. **The taxonomy does not contain the combinations.** `shot_taxonomy/1` declares 18
   labels; `block + smash` is not among them, and the active label set is **locked** to
   `SHOT_CANDIDATE`. Adding a combination is a taxonomy change requiring domain approval,
   and there are 47 distinct combinations observed.
3. **It encodes the wrong thing.** A target meaning "these strokes occurred near this
   event" is partly the temporal information the model should be inferring from features.
   Training on it risks the model learning annotation adjacency rather than stroke
   mechanics — leakage in the most literal sense.
4. **The evaluation policy does not cover it.** The twenty thresholds are unset, and they
   are specified for single-label metrics. Multi-label accuracy, precision and recall are
   different quantities; approving them is separate work.

**What would be required first:** a written multi-label target representation; a model
specification for it; taxonomy approval for every combination admitted; a multi-label
evaluation policy with thresholds set in advance; and domain approval that a combined
target is meaningful badminton rather than an artefact of the matching window.

---

## Comparison

| | A: reject all | B: reject contradictory | C: narrow window | D: sequencing matcher | E: adjudication | F: multi-label |
|---|---|---|---|---|---|---|
| rows excluded | 1,433 | 1,334 | 410–1,975 | unknown | 0 until decided | 0 |
| changes matching behaviour | no | no | **yes** | **yes (replaces)** | no | no |
| needs new validation | minimal | yes | extensive | **most** | protocol | extensive |
| can create leakage | no | **yes** (same-label) | no | yes if label-fitted | no if blind | **yes** |
| one vector / one label | **yes** | only with ownership rule | only at ±1 | yes | yes | **no** |
| implementation risk | low | medium | **high** | high | low (cost is reviewer time) | high |
| domain review needed | no | maybe | no | before labels | **yes, mandatory** | **yes, mandatory** |
| addresses the cause | no | no | no | **yes** | per-event only | no |

**No option is chosen here.** A, B and C are engineering-only and could be decided
immediately by the matching-layer owner. D is the only structural fix and the only one
whose value is unmeasured. E and F cannot begin at all until a badminton domain reviewer is
registered — and none is.

Option 7 from the Phase 24 decision request — an explicit **ownership model** for project
contact events — is not a competing alternative. It is the *contract* that A, B, D and E
would each be a way of satisfying, and the absence of that contract is the actual gap.

---

```
PRODUCTION_MATCHING_CHANGED = false
TIE_BREAKS_APPLIED = 0
OPTION_SELECTED = NONE
ENGINEERING_DECISION_REQUIRED = true
```
