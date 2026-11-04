# Contact Recall — Root-Cause Audit (ENG-002)

Phase 28 · `audit_id: CONTACT_RECALL/1` · **READ-ONLY. No production code, configuration,
detector or matcher was changed.**

---

## 1. The recall gap is not one problem — it is two, and only one is recall

| population | count | is this a recall failure? |
|---|---|---|
| Matched to a `CANDIDATE` event | **4,158** | — |
| **No event within ±15 frames** | **3,614** | **yes — this is ENG-002** |
| Event exists, graded `AMBIGUOUS` | **2,355** | **no** — produced, deliberately not promoted |
| Event exists, status not a candidate | **955** | **no** — same |
| Inside the 12 failed rallies (no coverage) | 219 | no — never processed |
| **total** | **11,301** | |

**3,310 annotations already have an event.** It was detected and then graded as not usable.
Calling that a recall failure would be wrong, and "improving recall" by promoting those
events would mean overruling the only layer entitled to grade a contact.

So the true ENG-002 population is **3,614 annotations (32.0%)**, not ~7,100.

---

## 2. Where contact events are created

| stage | file | role |
|---|---|---|
| Frame-level observation | `src/components/contact_detection.py` | proximity ≤ 0.08 within ±1 frame, then a ≥35° direction change or ≥0.45 speed-change score |
| Dedup grouping | same | one record per 5-frame group — with a documented defect: adjacent incidents merge and the group's best-ranked status hides the others |
| Temporal segmentation | `src/components/contact_event_segmentation.py` | accumulates observations; closes on a >3-frame gap, a 20-frame duration cap, a 64-observation cap, or a racket-identity change |
| Emission | same | an event is emitted **only on close**, so the emitting frame trails the peak by +5…+10 frames (mode +7) |
| Grading | `streamlit_app/services/shot_event_service.py` | `CANDIDATE` / `AMBIGUOUS` / `REJECTED`; positive + rejected evidence → `AMBIGUOUS`, never `CANDIDATE` |
| Matching | `bfmd_dataset_service.contact_bridge` | each annotation independently takes its nearest event within ±15 frames |

Effective runtime values were read from `build_production_config` applied to
`config/unified_pipeline.yaml` — **not** from the base YAML alone.

**Event frame vs peak frame:** `start_frame`, `peak_frame` and `end_frame` are all
published and differ. Matching uses the **peak** frame, so the emission lag does not
displace a match. **Determinism:** the matcher scans outward from offset 0 and takes the
first event found — deterministic given a fixed event ordering, but an exact distance tie
resolves by iteration order (see §5).

**Missing, rejected and unavailable are distinguishable**, and that distinction is
load-bearing: `PROJECT_EVENT_UNAVAILABLE` (frame never processed), `UNMATCHED` with no
event (nothing within the window), `UNMATCHED` with an event (present but not a candidate),
`AMBIGUOUS` (graded so), and matched.

---

## 3. What the evidence looks like at a missed contact

Bounded diagnostic sample: 50 no-event annotations against 18 matched, selected
deterministically by stride across matches.

| measure | no event | matched |
|---|---|---|
| shuttle present **at** the annotation frame | **52%** | 78% |
| shuttle present within ±3 frames | **92%** | 100% |
| median shuttle observations within ±3 | 5 | 7 |
| court valid at the frame | 90% | 100% |
| players detected | 100% | 100% |
| rackets detected | 84% | 89% |
| any event within ±30 frames | **62%** | 100% |
| any event within ±60 frames | 94% | 100% |
| **median distance to the nearest event of any status** | **27 frames** | **1 frame** |

**The inputs are largely present and no event was produced.** The shuttle is observed near
almost every missed contact, the court is valid, players and rackets are detected — and
the nearest event is a median of 27 frames away. These are not contacts whose evidence was
missing; they are contacts the detector did not fire on.

The one real difference is shuttle observation density (52% vs 78% at the exact frame).
That is an association, not a mechanism, and it is far too small to account for a 32%
corpus-wide no-event rate on its own.

---

## 4. No-event rate by source label

| source label | no event | of total | rate |
|---|---|---|---|
| `flick_serve` | 48 | 85 | **56.5%** |
| `clear` | 321 | 606 | **53.0%** |
| `lift` | 856 | 2,098 | 40.8% |
| `drop` | 339 | 905 | 37.5% |
| `smash` | 480 | 1,354 | 35.5% |
| `serve` | 286 | 833 | 34.3% |
| `drive` | 265 | 868 | 30.5% |
| `push` | 149 | 510 | 29.2% |
| `net_kill` | 23 | 93 | 24.7% |
| `press` | 34 | 155 | 21.9% |
| `net_shot` | 617 | 2,875 | 21.5% |
| `block` | 196 | 919 | **21.3%** |

**This is not the same statistic as Phase 27's "smash missed 76%".** That was a
*conditional* rate inside collision pairs; this is the *marginal* rate over all
annotations. Both are correct and they answer different questions — conflating them would
overstate the smash problem by a factor of two.

The pattern still holds directionally: strokes travelling far from the net (`flick_serve`,
`clear`, `lift`) fare worst; near-net strokes (`block`, `net_shot`) fare best.

**This observation must never become a detector rule.** Keying event creation on a stroke
label is exactly the label-dependent selection the phase forbids.

---

## 5. Can anything suppress an event?

| mechanism | present? | can it explain the gap? |
|---|---|---|
| cooldown / minimum event separation | **no such parameter exists** | no |
| duplicate-event suppression | yes, on already-emitted peak frames | no — missed contacts are a median 27 frames from any event |
| temporal smoothing | **no smoothing stage exists** | no |
| frame sampling | 30 fps | no — shuttle observed within ±3 frames for 92% |
| segmentation boundaries | close on >3-frame gap | no — events average 3.18 frames; a missed contact 27 frames away is not inside one |
| emission delay | +5…+10 frames | no — matching uses the peak frame |
| player attribution | runs **after** segmentation | no — cannot prevent event creation |
| court/geometry gates | gate court **features**, not event creation | no |

**A determinism caveat found during this audit.** Reproducing the production policy offline
gave 713 collision groups against the production 711 (663 vs 662 contradictory, 760 vs 759
eligible). The cause is exact distance **ties**: production takes the first event found
scanning outward, so ties resolve by iteration order, while the reproduction sorts by
`(|Δ|, event_id)`. The difference is confined to tied annotations — which is precisely
what strategy S4 refuses. **This is reported, not corrected, and no production count is
restated because of it.**

---

## 6. What would settle ENG-002, and why this phase cannot

The two hypotheses that could still explain the 3,614 — **H2 (detector threshold too
strict)** and **H8 (shuttle evidence too weak)** — are both **unsettleable from published
records**:

- The per-frame `contact_candidate` node publishes one record per dedup *group*, not per
  frame, so a **sub-threshold observation is never exposed**.
- No per-frame score series is published, so a response curve cannot be inspected.
- `shuttle.valid` was false on every sampled frame, so validity could not be used.

Settling it requires **instrumenting the detector to emit sub-threshold observations** —
a production change this phase forbids. That is the concrete next step, and it is a
measurement change, not a behaviour change.

```
ENG_002_DETECTOR_RECALL = UNRESOLVED
```

Not "no cause found" — a cause *cannot be distinguished* with the evidence the pipeline
currently publishes. Lowering a threshold to raise recall would be untestable in the
meantime: with no contact ground truth anywhere in the repository, the false-positive cost
of doing so is **unmeasurable**, not merely unmeasured.
