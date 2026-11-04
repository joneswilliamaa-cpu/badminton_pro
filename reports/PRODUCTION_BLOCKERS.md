# Production blockers

Unresolved blockers only. Everything verified as working is in
`PRODUCTION_READINESS_REPORT.md`; nothing here is a style preference or a nice-to-have.

Ordered by what would do the most damage if shipped as-is.

---

## BLOCKER 1 — Stroke taxonomy does not match the approved taxonomy

**Severity: HIGH. Cannot be fixed by presentation.**

The production checkpoint (`outputs/stroke_models/BFMD_offline_tcn.pt`) emits 12 classes.
The approved taxonomy has 9. They disagree in **both** directions:

- **High Serve and Low Serve cannot be produced at all.** BFMD annotates one
  undifferentiated `serve` (833 instances), so the model was never shown the distinction.
- **Five emitted classes are not approved:** `Block`, `Net Kill`, `Press`, `Push`,
  `Serve (undifferentiated)`. `block` is class index 0 with **919 training instances** —
  more support than `clear` (606) — and is the most frequent label on real footage.

The dashboard now reports `CHECKPOINT_TAXONOMY_MISMATCH` in both directions and never
presents an unapproved class as approved, so **nothing is misrepresented**. But 2 of 9
approved names are unreachable and the most common real output is off-list.

**What would close it:** a checkpoint trained on the approved taxonomy. That requires BFMD
labels distinguishing high from low serve, which do not exist in the corpus today. This is
a data decision, not an engineering one.

**What must NOT close it:** renaming `Block`, or splitting `serve` on shuttle height.

## BLOCKER 2 — BFMD licence unresolved, and 12.4 GB of broadcast video is in the tree

**Severity: HIGH. Legal, not technical.**

`dataset/BFMD_data/videos` (8.2 GB, 12 files) and `videos_doubles` (4.2 GB, 7 files) are
**real files, not symlinks** as the package README claims. They are BWF TV World Tour
broadcasts. There is no licence file anywhere in the package.

Two distinct questions, both open:

1. **The raw video.** Protected today only by `.gitignore` (`dataset/`, `*.mp4`) — verified:
   `git ls-files dataset/` returns 0 files. But there is **no packaging mechanism at all**
   in this repository (no `Dockerfile`, `.dockerignore`, `MANIFEST.in`, `setup.py`,
   `pyproject.toml`), so the first packaging step that copies the working tree will include
   all 12.4 GB. `.gitignore` does not govern `tar`, `COPY`, or an installer.
2. **The trained weights.** The contact detector and stroke classifier were fitted on BFMD.
   Whether weights derived from copyrighted broadcast footage may be shipped commercially
   is unresolved and this audit does not claim it either way.

Note the asymmetry: the four *detector* models were trained on CC BY 4.0 Roboflow data and
are on far firmer ground than the two *event* models.

**What would close it:** a licence determination for BFMD-derived weights, and a packaging
manifest that excludes `dataset/` explicitly rather than relying on `.gitignore`.

## BLOCKER 3 — Throughput is ~13× slower than real time

**Severity: MEDIUM-HIGH for any interactive use.**

Measured from 12 real pipeline runs on the target hardware (RTX 3060, 12.9 GB VRAM):

- end-to-end **2.0–2.9 fps**
- **median 0.078 seconds of video per second of wall clock**

Practically: **10 seconds of footage ≈ 2 minutes** of processing; a 10-minute video ≈ **2
hours**. Peak VRAM 2,116 MB, comfortably inside 12.9 GB — the constraint is time, not
memory.

The brief asked for 60 s / 5 min / 10 min long-video tests. **These were not run**: at the
measured rate they are ~13 min, ~64 min and ~129 min of GPU time respectively, and the
longest stored analysis is 810 frames (27 s). So **memory growth, VRAM growth, file-handle
growth and timestamp drift over a long video are NOT ESTABLISHED.**

**What would close it:** run one 10-minute video end to end with resource sampling.

## BLOCKER 4 — No accuracy figure exists for any uploaded video

**Severity: MEDIUM. Correctly presented, but a real capability limit.**

No stored analysis has human annotation, so contact recall, stroke accuracy and rally F1
are **not measurable** for any video a user uploads. The repository's validation figures
(0.844 / 0.688 / 0.800) were measured on other corpora and describe those corpora.

The system handles this correctly — verified: 0 validation-metric leaks across 24 coach
answers, and the render matrix found none on any page. But a coach asking "how accurate is
this?" gets, correctly, "not measured for this video".

**What would close it:** a human-annotated evaluation set drawn from production-like
footage. The blocker is **0 human reviewers**, not tooling.

## BLOCKER 5 — Person-level attribution does not exist on doubles

**Severity: MEDIUM. Correctly presented as a limitation.**

`PLAYER_01` / `PLAYER_02` are **court halves** derived from the measured side of the net,
and they swap at a change of ends. On doubles two people share each half. There is no
validated person-level association: `global_player_id` is null and identity scope is
`LOCAL_TRACK`.

Handled correctly — per-half labelling, the required warning on all five pages, coach
refusal of person-level questions on doubles, `aggregation_level: COURT_HALF` in every
export. But **doubles cannot answer a per-person question at all**, and 4 of 12 stored
analyses are doubles.

## BLOCKER 6 — Reproducibility established only for the event layer

**Severity: LOW-MEDIUM.**

The event layer is bit-identical across runs (contacts, timestamps, labels, confidences,
rally boundaries — all 7 fields). **Perception reproducibility is NOT ESTABLISHED**: it was
not re-run, cuDNN determinism is not pinned anywhere in the config, and
`torch.use_deterministic_algorithms` is not set.

---

## Not blockers, but recorded

- **Peak VRAM is identical (2,116.4 MB) across all 12 runs** regardless of frame count.
  That is suspicious for a per-run measurement and may be a recorded constant. The number
  should not be quoted as a measured peak until confirmed.
- **`nul.mp4` survives filename sanitisation.** Win32 reserves device names even with an
  extension. No traversal or execution risk.
- **`video['display_name']` is a bare subscript** on session state in `shots.py`. All three
  producers set the key, so no user can reach it — a latent fragility, not a defect.
- **CC BY 4.0 attribution for the four Roboflow datasets is not emitted anywhere** in the
  product. The licence requires it on distribution.
- **RF-DETR architecture licence was not audited** — only the data its weights were fitted
  on.
- **Pose model licence not verified** (`usyd-community/vitpose-base-simple`, pinned at
  revision `a93ac0c6…`); it was not checked offline.
