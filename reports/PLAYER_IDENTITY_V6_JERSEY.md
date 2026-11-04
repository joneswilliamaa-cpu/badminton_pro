# Player Identity V6: jersey text (OCR) evaluation

Status: **no jersey-text provider is approved. V6 ships with `v6.jersey.enabled: false`.**

- The best candidate (Qwen3-VL-8B through a local Ollama server) reads the printed name on
  58% of back-facing crops. At the per-chain consensus V6 uses, it is right on 22 of 24
  measured units.
- It is **LICENCE_VERIFIED_NOT_APPROVED** and enters the ablation only as a benchmark
  candidate.

Source: `scripts/player_identity_v6_jersey_benchmark.py` →
`outputs/player_identity_benchmark/v6_jersey_benchmark.json`. It was run **before** OCR
entered V6 (brief section 28). Labels are model-made; the final test was never read.

## 1. Candidates

| provider | what | licence / provenance | weights verified | status |
|---|---|---|---|---|
| `qwen3_vl_8b_ollama` | Qwen3-VL-8B-**Thinking**, Q4_K_M GGUF, via Ollama 0.34.4 on localhost (no data leaves the machine) | Apache-2.0 (licence layer of the Ollama manifest); training data undisclosed by the publisher (provenance risk noted) | manifest blob `ed12a467…c55` and renderer `qwen3-vl-thinking` checked on every start | LICENCE_VERIFIED_NOT_APPROVED |
| `easyocr_en` | EasyOCR 1.7.2 (CRAFT + english_g2) | Apache-2.0 / MIT | `craft_mlt_25k.pth` `4a5efbfb…`, `english_g2.pth` `e2272681…`; `download_enabled=False` | LICENCE_VERIFIED_NOT_APPROVED |

Nothing was downloaded or pulled for V6. Both models were already on disk.

### Inference mode of the VLM (a finding)

The installed model is the *Thinking* variant. It **ignores `think: false`**, and on hard
crops it reasons past any token cap without answering. In the first run, 15 of 72 reads came
back empty at a 512-token cap, and still empty at 2,048 tokens: about 35 s wasted per crop.

The provider now sends a raw prompt in the model's own chat format, with the reasoning block
pre-filled empty:

- `[img-0]` gives exactly the chat endpoint's token count: 1,086 = 1,086 with the image, and
  11 = 11 without it.
- The model then answers directly in about 20 tokens: **1.83 s per read**.
- Without the image, the same prompt answers "not readable", so the read comes from the image.
- A truncated or empty answer is NOT_DETECTED, never a partial name (test v17).

On the 42 crops read both ways:

- the direct mode returned the same name on 33;
- every reasoning-mode CORRECT read stayed CORRECT (3 of 3);
- of the 15 reasoning-mode empties, the direct mode left 7 as no read, labelled 7
  UNVERIFIABLE and made 1 MISREAD.

## 2. Protocol

- **Crops:** the shirt region (top 8–55% of the box) of labelled keyframes on the 6 labelled
  clips. Per person-scene unit (a person between two cuts, which is what V6 reads per chain):
  the 3 best keyframes (BACK-facing first, then height, then sharpness), plus 2 random ones so
  hard conditions are measured too. That gives **112 units, 554 crops**.
- **Truth:** the printed names in the labels:

  | clip | printed names |
  |---|---|
  | compilation | NAVEEN, VISHWANATHAN, SHETTY |
  | dev | NAVEEN, SHETTY |
  | Ashith | PONNAPPA |
  | video5 | LIND (Lin Dan) |
  | Tokyo | CHENL |

- **Verdict per read**, with name similarity ≥ 0.70 counting as a match:

  | verdict | meaning |
  |---|---|
  | CORRECT | matches the person's own printed name |
  | MISREAD | other text |
  | **FALSE_RECOGNITION** | names another labelled player of the clip: the dangerous case |
  | UNVERIFIABLE | the person has no recorded printed name |
  | NO_READ | nothing readable |

## 3. Per crop

| condition | n | VLM read | VLM correct | VLM misread | VLM false-recog. | EasyOCR read | EasyOCR correct | EasyOCR misread | EasyOCR false-recog. |
|---|---|---|---|---|---|---|---|---|---|
| all | 554 | 0.363 | 0.206 | 0.121 | 0.013 | 0.350 | 0.083 | 0.204 | 0.002 |
| **BACK-facing** | 325 | **0.582** | **0.332** | 0.191 | 0.018 | 0.474 | 0.141 | 0.271 | 0.003 |
| FRONT-facing | 185 | 0.022 | 0.000 | 0.016 | 0.005 | 0.141 | 0.000 | 0.097 | 0.000 |
| facing unknown | 44 | 0.182 | 0.136 | 0.045 | 0.000 | 0.318 | 0.000 | 0.159 | 0.000 |
| small (h < 200 px) | 226 | 0.031 | 0.009 | 0.018 | 0.000 | 0.088 | 0.000 | 0.049 | 0.000 |
| low-res (h < 150 px) | 59 | 0.000 | 0.000 | 0.000 | 0.000 | 0.102 | 0.000 | 0.017 | 0.000 |
| occluded (coverage > 0.05) | 155 | 0.439 | 0.284 | 0.110 | 0.032 | 0.394 | 0.103 | 0.239 | 0.006 |
| post-cut (≤ 30 frames) | 52 | 0.269 | 0.250 | 0.019 | 0.000 | 0.308 | 0.115 | 0.135 | 0.000 |

Latency: VLM 1.83 s per read (GPU, about 6 GB VRAM held by Ollama); EasyOCR 0.02 s.

- **The name is on the back.** Front-facing crops carry no readable name for either provider.
  This is why V6 orders keyframes BACK first (facing from the shoulders) and why the keyframe
  floor is 150 px.
- **Below 200 px nothing is read correctly.** Far-court players in broadcast footage are
  usually that small.
- **Numbers are not identity.**
  - The VLM reported 27 numbers and EasyOCR 21, on kit that is essentially unnumbered.
  - On the one unit inspected (§5), five crops of the same shirt gave 10, 9, 2, 10, 2.
  - Numbers are recorded but **never scored** (test v21).
- **EasyOCR fails on curved shirt text.** Its misreads outnumber its correct reads 2.5 to 1,
  and its confidence does not separate the two (at confidence ≥ 0.9: 18 correct, 23 misread).

## 4. Per unit: what V6 actually uses

`jersey_consensus` over the 3 best keyframes of a unit (≥ 2 agreeing reads, ≥ 66% agreement):

| provider | MEASURED correct | MEASURED false-recog. | MEASURED misread | AMBIGUOUS | NOT_DETECTED / LOW_QUALITY |
|---|---|---|---|---|---|
| **Qwen3-VL** | **22** | **1** | 1 | 30 | 58 |
| EasyOCR | 10 | 0 | 3 (+ 2 unverifiable) | 40 | 57 |

Per clip (VLM, correct / measured): dev 2/3, compilation 18/18, Ashith 1/2, video5 1/1,
3 tracking-style clips 0/0.

Consensus does its job: the direct-mode VLM sometimes *invents plausible names* (SINGH,
SUNIL, SIRAJ, SARAVANAN…), and single invented reads fall into AMBIGUOUS. **A usable name
exists for about one unit in five**, mostly the compilation's near-court back views.

## 5. The one false recognition is a label problem

`upload_85833c4c32 | PARTNER_BLUEKIT | scene 11`: all its best crops read "SHETTY" (SHETTY,
SHETTY, SHITTY; 5 of 5 crops). I inspected the crops myself: the shirt **visibly reads
"SHETTY"**, so the box labelled as Shetty's partner in that scene is Shetty himself. This is
the assistant's inspection, **not a registered reviewer's**, and the label has **not** been
changed. The unit is queued for human review. Consequences:

- every metric on that clip (identity, ReID same-kit AUC, the founder judge) counts this
  scene against whichever system names Shetty correctly;
- the development calibration rule cannot be satisfied (below).

## 6. Matcher fix (development amendment)

The first judging pass scored "INDIA" as a CORRECT read of "LIND" (Lin Dan, a regression
clip). The longest-block term of `name_similarity` let a 3-letter run "IND" count as 75% of
the name. Two principled changes, not fitted to any metric:

- **(a)** the block term counts only from **4 letters**: partial and run-on reads still match
  (KSWANATHAN/VISHWANATHAN 0.82, LINDCHINA/LIND 1.0);
- **(b)** a read that is **only a country or sponsor word** (INDIA, CHINA, YONEX, LINING… a
  declared list) carries no name.

Cached reads are normalised again on the way out, so old reads follow the new rules (test
v24). The defect was seen in output that includes validation and regression units; this is
disclosed here. Effect: VLM unit-level correct went from 23 to 22 (the INDIA→LIND "correct"
is gone); false recognitions unchanged. The first-pass output is kept as
`v6_jersey_benchmark_matcher_v1.json`.

## 7. Calibration (development only)

`scripts/player_identity_v6_calibrate.py` → `v6_dev_selection.json`:

- The rule: the smallest `match_similarity` in {0.60 … 0.90} with **0 development false
  recognitions**.
- The status is **`RULE_UNSATISFIABLE_DECLARED_VALUES_KEPT`**. The §5 unit is a false
  recognition at every threshold (similarity 1.0 to Shetty's name), so no bar removes it.
- The rule was not relaxed and the label was not edited. The configuration keeps its a-priori
  values: `match_similarity` 0.70, `cluster_similarity` 0.70, `mismatch_similarity` 0.45.
- Reported, not fitted: at 0.70 the **validation** units have 3 measured, 0 false
  recognitions, 2 correct. The third, PONNAPPA read as "PDHARAPAN", sits at 0.471 own-name
  similarity: above the mismatch bar, so it is AMBIGUOUS, **not** evidence against the right
  player.

## 8. Consequences for V6

1. OCR runs only where it can matter: lazily, for chains of a batch with same-kit candidates,
   on at most 4 keyframes per chain (BACK first), with no read at all without such a batch
   (tests v09, v22, v23).
2. One read is never identity. A name enters the score only as a MEASURED consensus, and a
   name belonging to a teammate becomes an IDENTITY_CONFLICT, never an assignment.
3. An unreadable or missing name is never evidence against a player.
4. Production stays `jersey.enabled: false`. Enabling it requires all of:
   - the owner's approval in `config/player_identity_jersey.yaml` (`approved_by`,
     `approved_at`), checked by config validation;
   - the verified model digest and renderer;
   - an ablation result that passes the development gates (`PLAYER_IDENTITY_V6_BENCHMARK.md`).
