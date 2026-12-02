# Round 006: dependency upgrade plan

For the project owner and the engineer who maintains the locks. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, D2 and D4.

## 1. What happened

| Step | Result |
| --- | --- |
| Owner approved P10 (pillow 13.0.0, certifi 2026.10.18, urllib3 2.8.0), **conditional on compatibility tests** | recorded |
| Compatibility check before applying | **failed**: `pip check` reported `streamlit 1.62.0 has requirement pillow<13` |
| PyPI checked (public metadata) | pillow 12.3.0 is the last 12.x release; streamlit 1.67.0 allows `pillow<14`; urllib3 2.8.0 is the latest; certifi 2026.10.23 is the latest (2026.10.18 already fixes its advisory) |
| Owner asked again with the numbers | chose **P10b: pillow 12.3.0** + certifi 2026.10.18 + urllib3 2.8.0 |
| P10b compatibility | `pip check` clean; functional probe all PASS; 12 focused modules identical under both library sets (`ROUND006_COMPATIBILITY_RESULTS.md`) |
| P10b applied | `requirements/runtime.lock.txt`, three lines; diff in `reports/round006_owner_patches/P10b.diff` |

No package was downgraded. The project's own `.venv313` was not modified. The image installs
the lock, while local development keeps the old versions until the development lock is moved.

## 2. Next steps (each needs a decision)

| # | Step | Why |
| --- | --- | --- |
| 1 | Move `development.lock.txt` and `inference.lock.txt` to the same three versions, and update `.venv313` | keeps local tests on the shipped versions |
| 2 | Plan Streamlit 1.67 + pillow 13 (R27) | removes the remaining 43 advisories; needs a full regression and a visual check of every page |
| 3 | Hash-pin the lock (`--require-hashes`) | supply-chain integrity; the lock has no hashes today |
| 4 | Scan inside the built image (`pip check`, OSV / Trivy, OS packages) | PENDING_DOCKER |
