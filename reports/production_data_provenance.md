# Production data and model provenance

Written for whoever signs off on shipping this system, and for whoever packages it.

Every licence below was read from the artefact on disk. Where no licence text exists, the
row says so rather than inferring one from the platform it came from.

---

## 1. Training datasets

| Dataset | Source | Licence | Commercial use | Redistribute data | Attribution | Status |
| --- | --- | --- | --- | --- | --- | --- |
| `Badminton-Pose-Estimation-Keypoints.v1` | Roboflow Universe (`badminton-movement-and-pose-estimation`) | **CC BY 4.0** (stated in `README.dataset.txt`) | Yes | Yes | **Required** | VERIFIED |
| `Shuttle.v2i.coco` | Roboflow Universe (`badminton-rojkf/shuttle-4sodm`) | **CC BY 4.0** | Yes | Yes | **Required** | VERIFIED |
| `shuttle.v1i.coco` | Roboflow Universe (`messi-z90nu/shuttle-a3n01`) | **CC BY 4.0** | Yes | Yes | **Required** | VERIFIED |
| `badminton.v1i.coco` | Roboflow Universe (`my-workspace-ix0sm/badminton-crsqf`) | **CC BY 4.0** | Yes | Yes | **Required** | VERIFIED |
| `BFMD_data` | BWF TV broadcasts via YouTube, annotated third-party package | **NO LICENCE FILE PRESENT** | **UNKNOWN** | **NO — see §3** | Unknown | **NOT VERIFIED** |
| `ShuttleSet22` (`data/shuttleset22`, `artifacts/shuttleset22`) | ShuttleSet / research corpus | **NO LICENCE FILE PRESENT** | **UNKNOWN** | **UNKNOWN** | Unknown | **NOT VERIFIED** — research only, not in the production flow |

**Attribution is required for all four Roboflow datasets and is not currently emitted
anywhere in the product.** CC BY 4.0 obliges attribution on distribution of the data and
of adaptations. Whether trained weights count as an adaptation is a legal question this
audit does not answer; the safe course is to attribute.

## 2. Models

| Model | Artefact | Weights shippable? | Licence basis |
| --- | --- | --- | --- |
| Player RF-DETR | `runs/person_medium_768/checkpoint_best_total.pth` | Trained in-house on CC BY 4.0 data — **likely yes, attribution advised** | dataset licence |
| Racket RF-DETR | `runs/racket_medium_1152/checkpoint_best_total.pth` | same | dataset licence |
| Shuttle RF-DETR | `runs/shuttle_medium_1024/checkpoint_best_total.pth` | same | dataset licence |
| Court model | `outputs/court_full/production_all_clips/model/best.pt` | same | dataset licence |
| Pose | `usyd-community/vitpose-base-simple` @ `a93ac0c6…` | **NOT VERIFIED** — licence not checked offline | upstream hub repo |
| Contact detector | `outputs/contact_models/contact_offline_h15_tcn_E_full.pt` | **UNCERTAIN — trained on BFMD** | see §3 |
| Stroke classifier | `outputs/stroke_models/BFMD_offline_tcn.pt` | **UNCERTAIN — trained on BFMD** | see §3 |
| Tracking | no checkpoint (algorithm + thresholds) | Yes | n/a |
| Rally detector | no checkpoint (deterministic rules) | Yes | n/a |

The RF-DETR *architecture* licence was not audited here — only the data the weights were
fitted on. That is a separate check and is listed as an open item.

## 3. The BFMD video restriction

**12.4 GB of BWF TV broadcast video is physically present in the working tree.**

```
dataset/BFMD_data/videos            12 files   8.2 GB
dataset/BFMD_data/videos_doubles     7 files   4.2 GB
```

The package's own README describes these as symlinks; **they are real files.** They are
BWF World Tour broadcasts obtained from YouTube (`Badminton_video_list.csv` lists the
channel as BWF TV). Broadcast footage of this kind is not redistributable.

**What protects the repository today:**

- `.gitignore` excludes `dataset/` (line 21) and `*.mp4` (line 23), with a comment naming
  the reason ("Broadcast match footage").
- `git ls-files dataset/` returns **0 tracked files** — verified, not assumed.

**What does not protect a production package:** there is no packaging mechanism in this
repository at all — no `Dockerfile`, no `.dockerignore`, no `MANIFEST.in`, no `setup.py`,
no `pyproject.toml`. Any future packaging step that copies the working tree (a tarball, a
`COPY . .` in a Dockerfile) would include 12.4 GB of restricted broadcast video, because
`.gitignore` does not govern those tools.

**This is recorded as a production blocker.** Not because the current state redistributes
anything, but because nothing in the repository prevents the next packaging step from
doing so, and the material is sitting in the tree.

## 4. What the trained weights inherit

The contact detector and stroke classifier were fitted on BFMD — annotations derived from
copyrighted broadcast footage. Whether model weights derived from such footage may be
shipped commercially is **not resolved by anything in this repository**, and this audit
does not claim it either way. It is the single largest unresolved legal question in the
system and needs a decision from someone who can make it.

Note the asymmetry: the four *detector* models were trained on CC BY 4.0 Roboflow data and
are on much firmer ground than the two *event* models.

## 5. Not claimed

- No dataset here is claimed commercially redistributable except the four CC BY 4.0
  Roboflow sets, and those carry an attribution obligation that the product does not yet
  discharge.
- BFMD is **not** claimed redistributable in any form.
- The pose model's licence is **not** claimed; it was not verified offline.
- ShuttleSet22 remains research-only and is reachable in this product **only** through the
  two hidden research routes, never through the production navigation.
