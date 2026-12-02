# Production dependency audit

For the release engineer and the licence reviewer. Audit date: 2026-11-11.

## 1. Result

| | Before | After |
| --- | --- | --- |
| Lock installed in the image | `requirements/runtime.lock.txt`, a full `pip freeze` of 176 packages, including pytest, mlflow, wandb, clearml, tensorboard, roboflow and yt-dlp | `requirements/runtime.lock.txt`: **46 pinned packages**, application only |
| Model inference (torch, transformers, rfdetr, easyocr …) | in the image | **not in the image**, because no model is PACKAGE_APPROVED; kept in `inference.lock.txt` (95 packages) |
| Development environment | (was the runtime lock) | preserved byte for byte, with a corrected header, as `development.lock.txt` (176) |

**Clean installation: PASS.**

- **Environment:** a new venv on CPython 3.13.14 with no other packages. `pip install -r
  requirements/runtime.lock.txt` installed exactly the 46 pins at their locked versions.
- **Extra package:** one, `colorama`, a Windows-only dependency of click that the Linux image does
  not need.
- **`pip check`:** no broken requirements.
- **Not installed:** torch and transformers.

**The application works on that environment.** The test used the staged image tree (exactly the
packaging manifest's files), run in `commercial_production` mode with the runtime guard:

- 346 of 352 packaged modules import;
- all 25 dashboard views render with 0 exceptions;
- the About page reports that inference is unavailable.

The six modules that do not import are the torch model modules (`src/contact/{detect,evaluate,model}`
and `src/stroke/{model,stroke_inference,train}`). The services import them lazily, inside error
handling, so the features they serve show as unavailable.

**Limit of the test:** it ran on Windows. The image's Linux install (`pip install --no-deps` plus
`pip check` in the Dockerfile) is **PENDING_DOCKER**.

## 2. Environment facts

| Item | Value |
| --- | --- |
| Python | CPython 3.13.14 (the project's `.venv313`); image base `python:3.13.14-slim-bookworm@sha256:67a1e1f2…387e8`, digest looked up on Docker Hub 2026-11-11 |
| PyTorch | 2.13.0+cu126, torchvision 0.28.0+cu126 (inference group only) |
| CUDA | 12.6 wheels from `https://download.pytorch.org/whl/cu126`; the application image needs no CUDA |
| Other ML | transformers 5.14.1, rfdetr 1.9.1, easyocr 1.7.2, safetensors 0.8.0, huggingface-hub 1.26.1, accelerate 1.14.0 (inference group) |
| Platform markers | evaluated for Linux x86_64 when the locks were generated (`requirements/*.lock.txt` headers) |
| Major-version changes | none: every pin equals the version installed in `.venv313`, on which the full regression runs |

## 3. Structure

```
requirements/
  runtime.in / runtime.lock.txt        46   image: application only
  inference.in / inference.lock.txt    95   runtime + model inference (for approved models only)
  training.in / training.lock.txt      98   + scikit-learn, joblib, pandas, matplotlib (research)
  development.in / development.lock.txt 176  the full freeze: tests, experiment tracking, data tools
```

**How the locks are generated:**

- Each lock is the transitive `Requires-Dist` closure of its roots, read from the installed
  metadata, with markers evaluated for the image target.
- The generator is in this round's scratchpad.
- Re-generate after an environment change, then run `scripts/check_release_readiness.py
  dependency-lock`.

## 4. How the runtime set was derived

1. **Static closure.** The image's Python is the import closure of its entry points: 358 files. Its
   third-party top-level imports are av, cv2, easyocr, joblib, markdown, numpy, plotly, reportlab,
   rfdetr, safetensors, scipy, sklearn, streamlit, torch, torchvision, transformers, xgboost and
   yaml.
2. **Import-time requirement.** Every packaged module was imported with the ML and media stack
   made unimportable. Only the model modules need torch at import time. The views need `cv2` at
   import time: court map, film room, patterns, points, AI lab, the scoreboard reader and the
   match visuals.
3. **The runtime roots:**
   - streamlit, numpy, opencv-python-headless, plotly, reportlab, Markdown, PyYAML;
   - scipy (identity post-pass and evaluation helpers);
   - av (timeline timestamps; imported lazily).
4. **Kept out:**
   - torch, torchvision, transformers, safetensors, rfdetr and easyocr (lazy model loaders; no
     approved model);
   - scikit-learn, joblib and xgboost (the ShuttleSet22 research classifier and the training
     service).

   When their pages are used without these packages, they report the model as unavailable.

**`scripts/check_release_readiness.py dependency-lock` enforces this.** It fails if any of the
following holds:

- a line is unpinned;
- an inference package is in the runtime lock while no model is approved;
- a development, training or data-collection package is in the runtime lock;
- an import-time dependency of the packaged code is missing;
- the Dockerfile installs anything else, or its CPython patch release differs.

Test 19 shows each failure.

## 5. Licences of the runtime set

From `config/third_party_components.json` (installed environment, scanned 2026-11-10):

| Licence | Packages |
| --- | --- |
| Permissive | 16 BSD-family, 18 MIT, 10 Apache-2.0, and typing-extensions (PSF-2.0) |
| Weak copyleft | 1 MPL-2.0 (certifi): file-level obligations only |

The SBOM (`scripts/check_release_readiness.py sbom`, CycloneDX 1.5) records every runtime package
with its declared licence, plus the base image by digest. In this run it listed 46 libraries, none
without a recorded licence.

**NEEDS_LEGAL_REVIEW: bundled FFmpeg.**

- Both `av` (`avcodec-62…`) and `opencv-python-headless` (`opencv_videoio_ffmpeg…`) ship FFmpeg
  native libraries inside their wheels.
- FFmpeg builds are LGPL, or GPL when GPL components are enabled.
- The Python packages themselves are BSD-3 and Apache-2.0.
- Distributing the image therefore distributes those FFmpeg binaries. Their exact licence and
  obligations (notice, source offer, relinking) have not been reviewed.
- The SBOM does not list FFmpeg separately.
