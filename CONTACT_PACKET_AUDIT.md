# CONTACT_PACKET_AUDIT

STEP 1 of the Ground-Truth Contact Evaluation workflow.

Produced by `scripts/contact_gt_workflow.py --audit`.
Machine-readable artefact: `CONTACT_PACKET_MANIFEST.json`.

Evidence states used throughout: **MEASURED** (computed from the artefacts in this
repository), **MANUALLY_ANNOTATED** (a human wrote it down), **NOT_MEASURED** (no
measurement exists), **UNKNOWN** (cannot be determined from available evidence).

---

## 1. Verdict

| Question | Answer | Evidence |
|---|---|---|
| Do the 66 packets exist and parse? | Yes | MEASURED |
| Are packet ids unique? | Yes, 66 unique ids, 0 duplicates | MEASURED |
| Are any two packets byte-identical? | No, 0 exact-duplicate content digests | MEASURED |
| Do packets leak the model's answer to a reviewer? | No, after sanitisation. 0 reviewer-visible leaks | MEASURED |
| Do packets already contain labels? | No, 0 labels present | MEASURED |
| Can a reviewer tell a model-positive from a model-negative by inspecting the packet? | No property found that separates them | MEASURED |
| Were the original packets modified? | No, `originals_modified: false` | MEASURED |

---

## 2. Corpus shape (MEASURED)

- Packets: **66**
- Unique packet ids: **66**
- Clips: **6** — `night_portrait`, `video1_kff`, `video2_edwin`, `video3_usopen`,
  `video4_allindia`, `video5_lindan`
- Packets per clip: `video5_lindan` 16, `video2_edwin` 16, `video1_kff` 16,
  `video4_allindia` 16, `video3_usopen` 1, `night_portrait` 1
- Sanitised reviewer packets written: **66** to
  `outputs/contact_ground_truth/reviewer_packets/`
- Labels present in the corpus: **0**

Two clips contribute a single packet each. Four clips contribute 16 each. This is not a
balanced corpus, and it is the reason the split in STEP 7 could only place 2 clips in the
frozen test.

---

## 3. Leakage of the model's answer into the reviewer's view

A reviewer who can see what the model decided is not blind, and their label is worthless
as ground truth. `G.FORBIDDEN_PACKET_KEYS` enumerates the keys that would carry the
model's decision; `G.find_leaks` walks the packet recursively (including nested
structures) and reports every occurrence.

**Result: 0 reviewer-visible leaks across all 66 sanitised packets** (MEASURED, and
re-asserted by `test_27_the_real_packet_corpus_is_leak_free_after_sanitisation`).

`reviewer_view()` rebuilds the artefact field by field rather than filtering the original.
The difference matters: a filter has to know about every field that might appear, so a
field added upstream next month leaks by default. A rebuild omits it by default.

### 3.1 The exemption table, and why it is not a loophole

The first leak scan reported false positives. Seven keys were exempted:

| Exempted key | Why it is not a leak |
|---|---|
| `reviewer_confidence` | A field the **reviewer writes**. Empty in the packet. |
| `evidence_visibility`, `evidence_visibility_options` | The reviewer's own report of what they could see, plus its vocabulary. |
| `label_definitions`, `labels_allowed` | The question and the permitted answers. A reviewer who cannot see the options cannot answer. |
| `shuttle_state` | Whether the shuttle was *detected* on a frame. Needed to read the motion; carries no contact decision. |
| `adjudication_status` | Workflow bookkeeping, empty pre-annotation. |

The rejected alternative was a substring scan over the serialised packet. It produced 66
false hits on `reviewer_confidence` and would have **missed** a nested `evidence.score`,
so it was both noisier and weaker than the recursive key walk.

`shuttle_state` is the one exemption with a defensible objection: it is derived from the
detector. It is exempted because the state vocabulary (`DETECTED` / `NO_DETECTION`) is
present in both strata (see 4) and describes detector *availability*, not the contact
decision. This is recorded so a reviewer of this audit can disagree with it explicitly.

---

## 4. Stratum asymmetry probe (MEASURED)

Leak-key absence is necessary but not sufficient. If model-positive packets differ
*structurally* from model-negatives — different frame counts, different available fields —
a reviewer learns the stratum without ever seeing a leak key. Four reviewer-visible
properties were probed:

| Property | MODEL_POSITIVE values | MODEL_NEGATIVE_NEAR_RACKET values | Separates? | Severity |
|---|---|---|---|---|
| `frame_count` | {19, 25} | {25} | **No** | NONE |
| `centre_shuttle_detected` | {true} | {true} | **No** | NONE |
| `shuttle_states_present` | {[DETECTED], [DETECTED, NO_DETECTION]} | {[DETECTED], [DETECTED, NO_DETECTION]} | **No** | NONE |
| `context_frames_each_side` | {12} | {12} | **No** | NONE |

No probed property has disjoint value sets across strata, so none separates them.

**One outlier, disclosed:** exactly one MODEL_POSITIVE packet has 19 frames instead of 25,
because its event sits close enough to a clip boundary that the context window was
truncated. A reviewer who noticed a 19-frame packet would know it is model-positive —
but there is only one such packet, and 25-frame packets exist in both strata, so the
signal is a single-item edge case rather than a systematic channel. It is recorded rather
than silently patched, because padding it would have altered a reviewer-facing artefact
to make an audit look cleaner.

---

## 5. `event_id` is deliberately absent (MEASURED)

`event_id_available_in_packet: false`.

An `event_id` is derived from the model's own peak frame. Publishing it would let a
reviewer join a packet back to the model output before labelling. Event identity is
therefore reconstructed **independently** in STEP 6 from clip and frame chronology, never
read from the model.

---

## 6. Immutability

Every packet's `content_digest` and `reviewer_view_digest` are recorded in
`CONTACT_PACKET_MANIFEST.json` using `G.canonical_digest` (sorted keys, so the digest is
content-stable and not format-stable — a reformat does not break verification, a content
change does).

Originals were never written to. The sanitised views are new files in a separate
directory.

---

## 7. What this audit does NOT establish

- It does **not** establish that any label is correct. There are no labels.
- It does **not** establish that the packets are 66 independent samples. They are not —
  see `CONTACT_LEAKAGE_AUDIT.md`, which reduces them to 45 physical events.
- It does **not** establish contact precision or recall. Those remain **NOT_MEASURED**.
