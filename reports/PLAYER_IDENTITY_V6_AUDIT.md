# Player identity V6 - audit

Written before any V6 code change (brief section 4).

## 1. State at the start of V6

| item | state |
|---|---|
| production | `legacy` (v1); `config/player_identity.yaml: mode: legacy` |
| V4 / V5 | frozen opt-in candidates, NOT_READY |
| V5.1 | `v5_1`, candidate, NOT frozen: no arm passed its development / validation gates. PRODUCTION_READINESS.json = V5.1 record, NOT_READY (14 PASS, 7 BLOCKED, 9 NOT_EVALUATED) |
| reviewer registry | 1 active reviewer, 0 with `player_identity_annotation` |
| human identity ground truth | none |
| final test `v4_test_compilation_900` | perception only; no identity output of any version exists |
| annotation app (8533) | supervised, with a decoder lock, journal and checkpoint (V5.1 work) |

## 2. The identity pipeline, traced

| stage | code | output |
|---|---|---|
| person detection | `src/components/rfdetr_backend.py` (RF-DETR Medium, `runs/person_medium_768/checkpoint_best_total.pth`) | boxes per frame |
| tracking | ByteTrack in the unified pipeline | `local_track_id` per box (+ pose, court position) in the frame records |
| ingest | `PlayerIdentityManager.update` (`src/identity/player_identity.py`) | `Obs` per (track, frame) |
| video pass | `player_identity_io.add_appearance` -> `embed_video` (one sequential decode) | shirt HSV embedding (`o.app`), lower body (`o.low`), pixel scene cuts; V5.1 partial crops (`o.partial`) |
| tracklets, purity, stitching | `build_tracklets`, `stitch` (V4 logic inside a shot) | tracklets with classes, states, intervals |
| camera cuts | `player_identity_v5.camera_cut_events` | CAMERA_CUT events (confidence NOT_VALIDATED) |
| cross-cut candidates | `CrossCutResolver.chains` / `CrossCutResolverV51.run` | V4 chains per scene, birth batches |
| evidence per (chain, player) | `CrossCutResolver._score`: shirt, lower body, pose, gallery, court half, history; ReID UNAVAILABLE; body shape UNAVAILABLE | component scores, MEASURED / MISSING / UNAVAILABLE |
| global assignment | `assign` (Hungarian + new-player column; V5.1 switch cost) | chain -> player |
| acceptance | V5 bars + V5.1 checks (inertia, own preference, windows, same-kit margin, exclusion) | CONFIRMED / UNCERTAIN / CONFLICT / PENDING |
| gallery | `PlayerIdentityGallery` (per-chain mean embeddings), V5.1 protected writes | per-player samples |
| write-back | `apply` -> `track_map` (`player_id`, `canonical_state`, `cross_cut`, intervals) | the resolution document |
| downstream | `src/components/player_identity.py` (`persistent_player_records`, `identity_certainty`), `player_identity_service.owner_key` (strokes / rallies), dashboard views, `ai_coach/coach_context._identity_status` | everything keyed by `player_id`; uncertain intervals counted and stated |

## 3. Why V5.1 could not be selected (the gap V6 must fill)

From PLAYER_IDENTITY_V5_1_FAILURE_ANALYSIS.md and SAME_KIT.md (development data, model-made
labels):

| evidence | same-kit teammates across a cut |
|---|---|
| shirt / shorts HSV | saturates (teammate AUC 0.56) |
| shins / shoes HSV | sometimes discriminating; inverted in scenes 10 and 17 (a wrong link at a 0.30 margin with clean galleries) |
| pose proportions | chance |
| court position continuity | chance (51%) |
| tracker continuity | 55% for teammates on the compilation (20 of 53 hand-offs to the teammate) |

The result was one of two outcomes: zero teammate swaps, or same-kit cut recovery, never both.

**V6 needs evidence that names the person: a learned identity embedding, or the name on the
shirt.**

## 4. New-evidence inventory (local, nothing downloaded)

### 4.1 Person ReID

- **No ReID-trained checkpoint exists locally.** `config/reid_models.json` is empty. The V5
  inventory of 42 local model files found ImageNet classifiers, pose and detector models, and
  (V)LMs.
- ImageNet ResNet18/50 features were measured at teammate AUC 0.59 / 0.57 in the hardening phase.
- **One local appearance-embedding candidate.** The DINOv2 (windowed, small, patch 16) backbone
  inside the project's own person detector (`runs/person_medium_768/checkpoint_best_total.pth`).
  - It runs on a 256x128 crop and returns four 384-d maps.
  - It was fine-tuned for person DETECTION, not identity. It is a candidate for the standalone
    ReID benchmark only.
  - Provenance: the project's own training run.
  - Licences: RF-DETR Apache-2.0; DINOv2 weights Apache-2.0 (upstream).

**Licence reality for ReID.**

- Public person-ReID weights are almost all trained on Market-1501 / MSMT17 / DukeMTMC.
- Those datasets are released for non-commercial research. DukeMTMC was withdrawn.
- A legally usable ReID checkpoint for a product therefore needs checking dataset by dataset.
- Nothing will be downloaded without the owner's approval (brief section 7).

### 4.2 Jersey text (name / number)

| candidate | where | licence (verified locally) | feasibility probe (11 crops, compilation clip) |
|---|---|---|---|
| EasyOCR 1.7.2 (CRAFT detector + english_g2 recogniser) | `.venv313`; weights already on disk (`%USERPROFILE%/.EasyOCR/model`, 2026-08-29), `download_enabled=False` | package Apache-2.0; CRAFT weights from Clova AI's CRAFT repo (MIT); english_g2 from EasyOCR (Apache-2.0) | **fails**: VISHWANATHAN never read; "Maveen" once at confidence 0.03; garbage elsewhere (curved text on fabric) |
| Qwen3-VL-8B-Instruct via local Ollama 0.34.4 (`qwen3-vl:8b`, Q4, 6.1 GB, blob `sha256:ed12a4674d72...`) | Ollama server on 127.0.0.1:11434 | **Apache-2.0**: the licence layer inside the Ollama manifest, and the HF snapshot README (`license: apache-2.0`); Ollama runtime MIT. Training data not disclosed (provenance risk noted) | **reads names**: NAVEEN x3 (one as "RAVEN"), VISHWANATHAN x2 (as "KSWANATHAN", "PISANATH"); small far crops correctly "not readable"; **0 wrong-player names**; 4 of 11 answers empty (reasoning used the 1,024-token budget); 3-19 s per crop on the RTX 3060 |

**What the probe means.**

- The broadcast footage prints player NAMES on the back of the shirt (the label protocol itself
  identified players by them).
- The near-side players show their backs to the main camera, so their names are visible in many
  frames.
- Far-side players face the camera and are about 130 px tall, so no name is readable there.
- Badminton kit is mostly unnumbered, so number recognition is expected to be mostly NOT_VISIBLE.

## 5. Design consequences (to be built and benchmarked)

**OCR placement.**

- OCR can never run on every frame: 3-19 s per crop against perception's 0.74 s per frame.
- It must be tracklet-level and keyframe-based (brief section 10):
  - the video pass stores a few high-quality upper-body crops per track (size, sharpness,
    visibility, back-facing pose);
  - the resolver reads them lazily, only for the chains whose decision needs it (same-kit
    conflicts) and for those players' gallery chains;
  - results are cached on disk by crop hash.

**Reads and evidence.**

- Partial reads ("KSWANATHAN") need fuzzy name matching and a multi-read consensus. One read is
  never identity (brief section 11).
- Players' gallery names are learned only from confirmed, uncontradicted chains (brief section
  13).
- OCR failure, an empty answer or a back that is not visible is NOT_VISIBLE / NOT_DETECTED, never
  evidence against.

**ReID.** It enters V6 only if the standalone benchmark shows it separates same-kit teammates
better than the colour channels, and only with the owner's approval.

**V5.1 is preserved and extended,** not rewritten: V6 is a subclass of `CrossCutResolverV51`,
as V5.1 is of V5.

## 6. Data roles (unchanged from V5.1)

| role | clips |
|---|---|
| development | `upload_85833c4c32`, `heldout_compilation_560` (no V6 number on it is held-out evidence) |
| validation | `heldout_ashith_1000` |
| regression | `video5_s0`, `upload_acde4ff912`, `upload_0e46ae10d1` |
| label-free | the new development and validation segments |
| final test | `v4_test_compilation_900`, untouched |

The labels are model-made. Their `persons` names match the printed names (NAVEEN, VISHWANATHAN,
SHETTY), so an OCR read can be checked against the labelled person.

## 7. Governance for V6

- **Model approval is the owner's decision.**
  - Both new evidence sources can be BENCHMARKED locally.
  - Neither is approved for identity: the registry status will be
    `LICENCE_VERIFIED_NOT_APPROVED`.
  - Gates 6 and 7 stay BLOCKED until the owner approves (or N/A if a source is not used).
- **Human ground truth:** BLOCKED as before (1 reviewer, 0 scoped).
- **Frozen files:** the same list as V5.1. `player_identity_v5.py`, `person_reid.py` and the V5 /
  V5.1 resolvers are not edited. Shared files get documented amendments with reproduction
  evidence.
- **New runtime dependency:** an Ollama server (an HTTP call to localhost) for VLM OCR. It must be
  explicit in the configuration, health-checked, and degrade to OCR UNAVAILABLE when the server
  is down.
