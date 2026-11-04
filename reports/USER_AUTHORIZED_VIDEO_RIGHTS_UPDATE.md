# User-authorized video rights update

**Date:** 2026-09-26
**Outcome:** the operator's authorization was recorded in full. **0 videos satisfy the complete
production rights gate**, so nothing was uploaded, annotated or trained.

> **Operator authorization to use a file is recorded separately from documentary evidence of
> third-party copyright, participant consent, and commercial rights.**

That separation is the whole design of this update. It is enforced in code, not just stated:
`build()` in [resolve_stroke_video_rights.py](scripts/resolve_stroke_video_rights.py) **raises
rather than writing the registry** if `final_rights_status` ever diverges from
`documentary_rights_status`, or if a use-authorized video reaches `RIGHTS_CLEARED`.

---

## The three authorized videos

| Video | SHA256 | Operator authorized | Existing rights finding | Final gate status | Roboflow eligible |
|---|---|---|---|---|---|
| `video_5_videoplayback`<br>`videoplayback (1).mp4` | `5232bc4eab7a7d09…` | **YES** — *"USE and ALLOW"* | `NEEDS_HUMAN_RIGHTS_REVIEW` | `NEEDS_HUMAN_RIGHTS_REVIEW` | **No** — 0/5 |
| `video_1_kff_singapore`<br>`KFF Singapore … BWF TV … - Trim.mp4` | `c3b748e38dc38936…` | **YES** — *"USE and ALLOW"* | **`LICENSE_BLOCKED`** | **`LICENSE_BLOCKED`** | **No** — 0/5 |
| `video_3_ashith_amrutha`<br>`s Ashith & Amrutha - ALL INDIA SENIOR RANKING TOURNAMENT.mp4` | `ace52375cd244908…` | **YES** — *"use this allow"* | `NEEDS_HUMAN_RIGHTS_REVIEW` | `NEEDS_HUMAN_RIGHTS_REVIEW` | **No** — 0/5 |

Not authorized, unchanged, listed for completeness:

| Video | SHA256 | Operator authorized | Final gate status | Roboflow eligible |
|---|---|---|---|---|
| `video_2_yonex_us_open` | `ca977719a32e772c…` | — | **`LICENSE_BLOCKED`** | No — 0/5 |
| `video_4_akshan_shetty` | `f274affa4d4f35b1…` | — | `NEEDS_HUMAN_RIGHTS_REVIEW` | No — 0/5 |

**No status changed.** `authorization_changed_the_status` is `false` for all five;
`authorization cleared any: 0`.

## Step 1 — resolved by SHA256, not by filename

Each path was digested from its actual bytes:

```
python scripts/resolve_stroke_video_rights.py --resolve "<path>"
```

| supplied path | digest | matched |
|---|---|---|
| `videoplayback (1).mp4` | `5232bc4e…b32e7` | `video_5_videoplayback` |
| `KFF Singapore … - Trim.mp4` | `c3b748e3…23c43` | `video_1_kff_singapore` |
| `s Ashith & Amrutha - ALL INDIA SENIOR RANKING TOURNAMENT.mp4` | `ace52375…72ef` | `video_3_ashith_amrutha` |

The third file is the previously audited **V3** candidate — the digest matches the existing V3
record exactly, so it is the same video, not a new one.

This byte-keyed resolution exists because it was needed. On the previous instruction a file was
supplied as `video - Trim.mp4`; its bytes were identical to the YONEX US Open BWF TV recording
already determined `LICENSE_BLOCKED`, with the provenance-bearing filename removed. The
declaration schema already said *"a re-encode is a different video"*; the converse — **a rename
is the same video** — is now recorded in `OBSERVED_FILENAMES` and covered by a test.

## Step 2 — what the authorization did and did not establish

Recorded in [footage_rights_declaration.json](config/footage_rights_declaration.json) under
`operator_use_authorizations`, keyed on each digest, with the operator's words verbatim.

For each of the three, `establishes` contains exactly one item — `operator_use_authorized` — and
`does_not_establish` holds:

| field | value | why |
|---|---|---|
| `rights_basis` | `NOT_ESTABLISHED_BY_THIS_AUTHORIZATION` | none of the six accepted bases is evidenced |
| `commercial_training_permitted` | `UNKNOWN` | answered *"Not sure"* on 2026-09-26 |
| `deployment_permitted` | `UNKNOWN` | not separately established |
| `derived_clip_redistribution_permitted` | `UNKNOWN` | not separately established |
| `third_party_upload_permitted` | `UNKNOWN` | answered *"Not sure"* on 2026-09-26 |
| `player_consent_obtained` | **`false`** | answered **"no"** on 2026-09-26 |

`player_consent_obtained` is `false` rather than `UNKNOWN` because the operator answered that
question directly. It was not re-asked per video, and either value blocks a gate that requires
`true`, so the distinction does not change the outcome — but recording the stronger answer as
the weaker one would misstate what the operator said.

### The KFF video specifically

Its `LICENSE_BLOCKED` finding **was not touched**, as instructed. Two independent pieces of
evidence support it: the container's embedded `BWF TV` attribution, and the project's own
`SESSION_REGISTRY.json` entry recording this digest as *"BWF TV broadcast, Singapore Open 2026
R16"*, declared by OPERATOR.

The authorization is recorded beside that finding with an `overrides_nothing` note. The reason
it cannot reach the finding is not procedural: **rights in a BWF broadcast are not the
operator's to grant.** An instruction to use is permission from the person instructing. The
finding stands unless documentary authorization from BWF or its rights agent is supplied. The
operator directed this explicitly, and the code enforces it independently.

## Step 5 — registry fields

Every record in [stroke_video_rights_registry.json](config/stroke_video_rights_registry.json)
now carries: `supplied_path`, `filename`, `sha256`, `matched_video_id`,
`previous_rights_status`, `operator_use_authorized`, `operator_statement`,
`documentary_rights_status`, `final_rights_status`, `authorization_changed_the_status`,
`evidence` and `reviewer`.

`previous_rights_status` is read from the registry **on disk before it is rewritten**, so
"previous" means the prior recorded verdict rather than a copy of the one being written.

`evidence.documentary_authorization_from_rights_holder` is `null` for all five. That is the
field which would change `final_rights_status`; `operator_use_authorized` is not.

`reviewer` is `null` for all five — the one ACTIVE reviewer is a `BADMINTON_DOMAIN_REVIEWER`
scoped to `serve_subtype_annotation`, which is not rights authority.

## Step 6 — the gate, rerun independently

```
video                    op.auth  final_rights_status        documentary
video_1_kff_singapore    YES      LICENSE_BLOCKED            LICENSE_BLOCKED
video_2_yonex_us_open    -        LICENSE_BLOCKED            LICENSE_BLOCKED
video_3_ashith_amrutha   YES      NEEDS_HUMAN_RIGHTS_REVIEW  NEEDS_HUMAN_RIGHTS_REVIEW
video_4_akshan_shetty    -        NEEDS_HUMAN_RIGHTS_REVIEW  NEEDS_HUMAN_RIGHTS_REVIEW
video_5_videoplayback    YES      NEEDS_HUMAN_RIGHTS_REVIEW  NEEDS_HUMAN_RIGHTS_REVIEW

RIGHTS_CLEARED : 0        may enter annotation : []
```

`declarations` is still `[]` and `declaration_state` is still `EMPTY`. Recording three
authorizations added **0** declaration entries, because `gate_rule` requires
`commercial_training_permitted AND deployment_permitted AND player_consent_obtained` all true
plus a `rights_basis` from the accepted list. An entry that then failed the gate would be worse
than an honest absence.

## Step 7 — Roboflow eligibility, per criterion

```
python scripts/check_roboflow_eligibility.py
```

| video | rights basis | training | deployment | consent | 3rd-party upload | eligible |
|---|---|---|---|---|---|---|
| `video_1_kff_singapore` | ✗ | ✗ | ✗ | ✗ | ✗ | **No** |
| `video_2_yonex_us_open` | ✗ | ✗ | ✗ | ✗ | ✗ | **No** |
| `video_3_ashith_amrutha` | ✗ | ✗ | ✗ | ✗ | ✗ | **No** |
| `video_4_akshan_shetty` | ✗ | ✗ | ✗ | ✗ | ✗ | **No** |
| `video_5_videoplayback` | ✗ | ✗ | ✗ | ✗ | ✗ | **No** |

**0 of 5 criteria satisfied by any video. 0 videos eligible.**

**That 0 is a real refusal, not a checker that always refuses.** The accepting path is
exercised: injecting a complete hypothetical declaration for V3 takes it to **5/5 eligible**
while the other four stay at 0, and withholding any *single* criterion drops it back to
ineligible. All of that runs on an in-memory declaration — the file on disk is never written by
the test, and a final assertion confirms it is still empty.

### Connector status

**`STATUS = BLOCKED_BY_CONNECTOR_AUTHORIZATION`** — the Roboflow connector is unauthorized in
this session and cannot be authorized non-interactively. It needs authorizing via claude.ai
connector settings, or `claude mcp` / `/mcp` in an interactive session.

This is recorded as instructed, but it is **not the operative blocker**: 0 videos are eligible,
so an authorized connector would upload nothing. The upload path is closed at two independent
points.

## Step 8 — tests

| suite | result |
|---|---|
| `tests/test_footage_rights_gate.py` | **93 passed, 0 failed** |
| `tests/test_roboflow_annotation_batch.py` | **24 passed, 0 failed** |
| `tests/test_manual_annotation.py` | **20 passed, 0 failed** |
| `tests/test_production_dataset.py` | **20 passed, 0 failed** |
| `tests/test_temporal_stroke_classifier.py` | **35 passed, 0 failed** |
| `tests/test_serve_annotation_gate.py` | **20 passed, 0 failed** |
| **total** | **212 passed, 0 failed** |

### Why the count changed from the 160 baseline

**No test was weakened, and no test was changed to accommodate these files.** The delta is
entirely additive: `test_footage_rights_gate.py` grew from 41 to 93 checks. The other five
suites are byte-for-byte unchanged in behaviour and count — 24 + 20 + 20 + 35 + 20 = 119, and
119 + 41 = 160, 119 + 93 = 212.

The 52 new checks cover exactly what this update introduced:

- the authorization is recorded for all three videos, and changes no status
- each authorized video's `final_rights_status` equals its `documentary_rights_status`
- the authorized BWF broadcast is still `LICENSE_BLOCKED` and still `PROHIBITED` for redistribution
- each authorization `establishes` only `operator_use_authorized`; consent and commercial rights
  are never invented
- **`build()` raises** when a use-authorized video is made `RIGHTS_CLEARED` — mutation-tested
  two ways, both caught
- Roboflow eligibility refuses at 0/5 **and** accepts at 5/5 on a hypothetical, with each of the
  five criteria individually sufficient to refuse

## Stop condition

**No video satisfies the complete production rights gate, so this stops here.**

Nothing was uploaded to Roboflow. Nothing was annotated. No training was started. No frame was
decoded from any of the three files. The frozen nine-class taxonomy
(`production_9_class_v1`) was not altered.

### What would change this

`video_3_ashith_amrutha` is the closest candidate: nothing establishes it as third-party, which
is why it is `NEEDS_HUMAN_RIGHTS_REVIEW` rather than blocked, and the hypothetical shows it
reaching 5/5 the moment a complete declaration exists. What it needs is five answers the
authorization did not supply — who owns the recording, whether commercial training is
permitted, whether commercial deployment is permitted, whether derived clips may go to a
third-party annotation service, and whether the identifiable players consented in writing.

The consent answer currently on file is **"no"**, and that one is not a property of any
particular file — likeness rights are not conveyed by a copyright licence, so consent is
required for footage the project records itself exactly as much as for footage it obtains.
`config/serve_collection_protocol.json` already requires it in writing.
