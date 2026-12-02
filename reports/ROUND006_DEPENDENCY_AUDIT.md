# Round 006: dependency audit

For the project owner and whoever maintains the dependency locks. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, D1.

**Status: PARTIAL.**
- The runtime lock went from 60 published advisories to 43. Patch P10b, owner-approved, is
  applied.
- The remaining 43 are all in pillow, and are fixed only by pillow 13, which the pinned
  Streamlit 1.62.0 does not allow.
- Zero vulnerabilities is **not** claimed.

## 1. What was inspected

| Item | Finding |
| --- | --- |
| Runtime lock `requirements/runtime.lock.txt` (installed in the image) | 46 exact pins, no hashes. Rescanned fresh this round with OSV (`pip-audit` 2.10.1) |
| Development and inference locks | pin the same certifi / pillow / urllib3 versions. **Not changed** (the image does not install them; the local `.venv313` was not modified) |
| Transitive constraints on the three packages | read from every installed distribution's metadata: **streamlit 1.62.0 requires `pillow<13,>=7.1.0`**; reportlab `pillow>=9.0.0`; requests `urllib3<3,>=1.26`, `certifi>=2023.5.7`; torchvision, scikit-image, matplotlib, supervision, ImageIO, pi_heif all accept 12.3.0 and 13 |
| Python | 3.13.14 (all three packages publish 3.13 wheels) |
| Torch / CUDA | torch 2.13.0+cu126, torchvision 0.28.0: no constraint on certifi / urllib3; pillow `>=5.3.0` |
| OpenCV | 4.10.0.84 headless: no pillow dependency; the OpenCV ↔ pillow numpy round-trip was tested |
| Image processing in the product | no user-uploaded images (uploads are videos only). Pillow is reached through Streamlit image rendering and reportlab PDFs of application-generated charts |
| Container dependencies (OS packages) | not scannable without the image (PENDING_DOCKER) |

## 2. Advisories (alias-merged distinct advisories, OSV, fresh this round)

| Lock | certifi | pillow | urllib3 | Total |
| --- | --- | --- | --- | --- |
| At round start (2026.7.22 / 12.2.0 / 2.7.0) | 1 | 56 | 3 | **60** |
| P10 as first approved (pillow 13.0.0) | 0 | 0 | 0 | 0, **but violates streamlit's pillow<13** |
| **P10b, applied** (2026.10.18 / 12.3.0 / 2.8.0) | 0 | 43 | 0 | **43** |

Details: `ROUND006_DEPENDENCY_SCAN.json`. Every remaining pillow advisory lists 13.0.0 as its
first fixed version.

## 3. Remaining risk and mitigation

- **Risk:** pillow image-decoding defects (crashes, memory issues) on crafted images.
- **Exposure:** limited. The product never opens a user-supplied image file; pillow handles
  images the application itself generates.
- **Removing the risk** needs Streamlit 1.67.0, which allows pillow below 14, together with
  pillow 13. That is a framework upgrade touching every dashboard page and AppTest-based test.
  It is a separate decision (R27), not taken.
