# Production stroke dataset — engineering report

Taxonomy `production_9_class_v1`. Built from data the project already held; nothing was
collected, and nothing was discarded.

> ## Serve collection attempt, 2026-09-24 — `DATA_BLOCKED`
>
> A collection run for the two missing classes was attempted and **refused at the rights
> gate**: `config/footage_rights_declaration.json` is EMPTY, 23 candidate videos were surveyed
> and 0 declared. 0 candidates collected, 0 annotated, no training started.
>
> **A premise correction came out of it.** The task assumed seven classes were already covered
> and only `high_serve` / `low_serve` were missing. Those seven counts are **exactly the BFMD
> counts**, all `LICENSE_BLOCKED`. The real gap is **9 classes with zero approved samples, not
> 2** — `high_serve` and `low_serve` are simply the only two with no *source* at all.
>
> **Feasibility measured, not assumed:** of 2.12 h of video on hand, ~0.54 h is plausibly
> first-party. At one serve per rally that is **~65–135 serve events against a 1,000 minimum —
> roughly 3–13%**. The available footage is short by about an order of magnitude, whatever the
> rights answer.
>
> Built and ready to run: the rights gate, the collection protocol,
> `scripts/collect_serve_candidates.py`, `scripts/integrate_serve_annotations.py`, and
> `tests/test_serve_collection.py` (20 passing). Detail:
> `reports/serve_collection_report.md`.

## 1. What was built

| artefact | path |
|---|---|
| dataset-layer taxonomy | `config/stroke_taxonomy.dataset.json` |
| manifest builder | `scripts/build_production_stroke_dataset.py` |
| auditor / splitter | `scripts/audit_production_stroke_dataset.py` |
| report generator | `scripts/report_production_stroke_dataset.py` |
| production manifest | `data/production/manifest/production_manifest.jsonl` (75,799 rows) |
| splits | `data/production/manifest/{train,val,test}.jsonl` |
| video registry | `data/production/metadata/video_registry.json` (19 videos, SHA256 + fps) |
| audit record | `data/production/metadata/dataset_audit.json` |
| QC suite | `tests/test_production_dataset.py` (20 tests) |

No video was copied. Clips are referenced by `(video_path, video_sha256, window_start,
window_end)`; `data/production/clips/<class>/` exists as the export target and is empty.

## 2. The data that was found

The repository already contained a substantial prior dataset build
(`badminton_dataset/unified/`, 2026-09-17) with 65,564 stroke rows across three corpora.
That build was reused rather than repeated — its stroke table is the source for the
ShuttleSet22 and S2 rows here.

Three findings changed the picture materially:

**(a) A fourth stroke-bearing source was uncatalogued.** The Roboflow
`Badminton-Pose-Estimation-Keypoints` export carries `Smash`, `Lift`, `NetShot` and
`Service` labels — 4,785 annotations. Single-frame bounding boxes from an unrelated corpus
with undocumented stroke definitions, so every mapping is `CANDIDATE_ONLY`, but it is real
stroke-adjacent data and is now recorded rather than filed under "detection".

**(b) 7 doubles videos carry 5,450 annotated contacts and no stroke types.** The
`hits_doubles/` layer is Label Studio timeline data — `hit`, `bounce`, `replay`,
`net_hit` — with no shot type at all. The prior unified build excluded them entirely. They
are the largest block of media the project holds where contacts are already located and
only the stroke class is missing.

**(c) The 11,317 extracted frames cannot produce temporal windows.** They were sampled
one-per-contact (`sampling_mode: at-contacts`), not contiguously. No 31-frame run exists
among them. Windows must be decoded from source video — which is present, at 30 fps.

`data/stroke_production/` — the directory whose name suggests it holds the production
dataset — contained one split file and nothing else.

## 3. Mapping decisions

`SOURCE → RAW LABEL → CANONICAL → MAPPING STATUS → ELIGIBILITY`, with the status recorded
per row alongside the evidence for it.

| status | rows | meaning |
|---|---|---|
| `DIRECT` | 8,791 | the source label **is** the canonical identifier |
| `CANDIDATE_ONLY` | 37,700 | a translation or cross-corpus gloss, never a decision |
| `REVIEW_REQUIRED` | 1,460 | an undifferentiated serve; subtype not recoverable |
| `NOT_IN_TAXONOMY` | 4,079 | a real class that is not one of the nine |
| `UNMAPPED` | 23,769 | no mapping row exists, including all 5,450 doubles contacts |

`DIRECT` is claimed **only** where the source string equals the canonical identifier, and
a test enforces that. Every cross-language equivalence is `CANDIDATE_ONLY`:

- `發長球` (long serve) → `high_serve` — **not** applied
- `發短球` (short serve) → `low_serve` — **not** applied
- `serve` → any subtype — **not** applied

These are the conversions the brief prohibits, and they are prohibited in code: a test
asserts no row carrying a serve-subtype label with a differing source label may hold a
trainable mapping status.

`block`, `net_kill`, `press` and `push` (1,677 BFMD events) are `NOT_IN_TAXONOMY`. They are
preserved in the manifest with `stroke_label: null` — excluded from production, not
deleted, and never folded into a neighbouring class.

## 4. Sample identity and duplicates

Two identities, because two different questions are being asked:

- `event_key` = SHA256(`video_sha256 | match_id | player_id | contact_frame |
  taxonomy_version`) — the identity of a **physical stroke**. Deliberately not unique.
- `sample_id` = SHA256(`event_key | source_dataset | event_ref`) — the identity of a
  **manifest row**. Unique by construction.

Collapsing them would have let a corpus with no frame numbers silently overwrite itself:
the first build did exactly that, hashing all 4,785 Roboflow rows to one id because video,
match, player and frame are all null there.

Results: 0 duplicate `sample_id`; 0 duplicate fully-determined events; 37 source-scoped
duplicate groups (75 rows) in ShuttleSet22, of which 6 carry conflicting labels — in every
case a real type colliding with 未知球種 ("unknown stroke type") at the same frame.

6,024 overlapping 31-frame windows were found and **kept**. Consecutive badminton contacts
are genuinely close together; an overlap is normally two real strokes sharing context, and
match-independent splitting keeps them on the same side of any boundary.

## 5. Splits and leakage

Match-disjoint over the 12 BFMD singles matches, 8 / 2 / 2:

| split | samples | matches |
|---|---|---|
| train | 5,966 | 8 |
| val | 1,159 | 2 |
| test | 1,666 | 2 |

Video leakage 0, match leakage 0, event leakage 0.

**Player-independent splitting is not possible and was not faked.** The 9 players form one
connected component through shared matches, so 5 players appear across splits. This is
recorded in the audit and in the split metadata. Any metric from these splits measures
generalisation to new *matches*, not new *players*.

## 6. The real gap

| class | existing (any source) | with media | approved | genuinely missing |
|---|---|---|---|---|
| smash | 6,005 | 1,354 | 0 | — |
| drop | 4,847 | 905 | 0 | — |
| clear | 5,606 | 606 | 0 | — |
| drive | 1,662 | 868 | 0 | — |
| lift | 11,507 | 2,098 | 0 | — |
| net_shot | 12,696 | 2,875 | 0 | — |
| high_serve | 1,029 | **0** | 0 | **all of it** |
| flick_serve | 85 | 85 | 0 | — (smallest class) |
| low_serve | 3,054 | **0** | 0 | **all of it** |

The gap is **not** 12,000 new samples. Seven of nine classes have media-backed samples
already. The genuine shortfalls are exactly two classes, and both are reachable by
**annotating footage the project already holds** — the 833 undifferentiated BFMD serves —
rather than by collecting anything.

A per-class target is **`PROJECT_POLICY_REQUIRED`**: no evidence in this repository
establishes how many samples a class needs, so the "needed" column is left unquantified
rather than invented.

## 7. Why nothing is eligible

`training_eligible` is a six-clause conjunction; each clause is independently load-bearing
and a test proves it by breaking one at a time. The clauses fail on different rows — see
`reports/PRODUCTION_DATASET_READINESS.md` §3 — which is why the total is 0 rather than
merely low.

The decisive one is licence. BFMD is the **only** source with usable media, and its terms
are non-commercial-research-only with no redistribution. All 16,751 windowed samples sit
behind that single finding.

## 8. Quality control

`tests/test_production_dataset.py` — **20 passed, 0 failed**, covering all 14 required
checks plus 6 more.

The suite was mutation-tested: 8 deliberate defects were planted in a scratch copy of the
manifest (duplicate id, banned label promoted to a stroke class, `serve → high_serve`
conversion, eligibility flag set while PENDING, window running past end of video, 21-frame
window passed off as 31, off-taxonomy rows deleted, forged provenance). **8 of 8 were
caught**; the manifest was restored and the suite returned to green.

Every gate is also driven from the accepting side using a synthetic row that satisfies all
six clauses — a gate that only ever refuses is indistinguishable from a broken one until
something legitimate arrives.

## 9. What was deliberately not done

- No model was trained, and no training was configured.
- No perception component was rebuilt; contact locations come from existing annotations.
- No second contact-detection system was written.
- No ambiguous label was resolved. `UNCERTAIN` stays `UNCERTAIN`.
- No original annotation file was written to. The builder reads them and writes only its
  own manifest; a test asserts this.
- No rejected or off-taxonomy data was deleted.
