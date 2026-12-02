# Round 006: dependency compatibility results

For the project owner and the engineer who maintains the locks. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, D3.

**Status: PASS for P10b on the checks below. NOT_VALIDATED in a built image (PENDING_DOCKER).**

## 1. Environment

An isolated interpreter in the session's scratch folder:
- certifi 2026.10.18, urllib3 2.8.0 and pillow 12.3.0 (after first trying 13.0.0) installed on
  their own;
- every other package taken from the project's `.venv313`, layered beneath them;
- Python 3.13.14, torch 2.13.0+cu126 (CUDA available), OpenCV 4.10.0, Streamlit 1.62.0,
  reportlab 5.0.1, numpy 2.4.4.

**The project environment was not modified.**

## 2. Results

| Check | pillow 13.0.0 (P10) | pillow 12.3.0 (P10b) |
| --- | --- | --- |
| `pip check` | **FAIL**: streamlit 1.62.0 requires pillow<13 | **PASS**: no broken requirements |
| Image save/load: PNG, JPEG, WEBP, BMP, GIF, TIFF | — (not pursued) | PASS |
| EXIF orientation (`exif_transpose`) | — | PASS |
| Resize (LANCZOS), thumbnail, convert L / RGBA | — | PASS |
| OpenCV ↔ pillow ↔ numpy round-trip (pixel-exact), `cv2.imencode` → pillow | — | PASS |
| reportlab PDF with an embedded pillow image | — | PASS |
| Product match-report PDF (`match_report_service.pdf_bytes`) | — | PASS |
| HTTPS request verified with certifi's CA bundle via urllib3 | — | PASS |

The same probe passed with the old versions (pillow 12.2.0), for comparison.

### 12 focused modules, run under both library sets on the same tree

Passed / failed:

| Module | Old libraries | P10b libraries |
| --- | --- | --- |
| `tests/test_stroke_report_diagnostics.py` | 14 / 0 | 14 / 0 |
| `tests/test_contact_attribution.py` | 15 / 4\* | 15 / 4\* |
| `tests/test_output_safety.py` | 16 / 0 | 16 / 0 |
| `tests/test_final_xss.py` | 13 / 0 | 13 / 0 |
| `tests/test_scoreboard_ocr.py` | 15 / 0 | 15 / 0 |
| `tests/test_scoreboard_edge_glyph.py` | 3 / 0 | 3 / 0 |
| `tests/test_dashboard_flagged_integration.py` | 11 / 1\* | 11 / 1\* |
| `tests/test_secure_deployment.py` | 14 / 0 | 14 / 0 |
| `tests/test_auth_provider.py` | 16 / 0 | 16 / 0 |
| `src/tests/test_stroke_rally_dashboard.py` | 58 / 0 | 58 / 0 |
| `src/tests/test_report_format.py` | 42 / 0 | 42 / 0 |
| `src/tests/test_deterministic_reports.py` | 43 / 0 | 43 / 0 |

**Differences between the two library sets: none.**

\* These failures came from the approved behaviour patches, not the libraries, and appear
identically under both:
- `test_contact_attribution` 02, 04, 13, 19: P03 and P09.
- `test_dashboard_flagged_integration` 04: P04, then withdrawn.

They were resolved afterwards:
- the tests were updated to the approved behaviour;
- P04 was reverted;
- a code follow-up made `legacy_player_id` read `decoder_player_id`.

The full regression (`ROUND006_ANALYTICS_TEST_RESULTS.json`) is the final evidence.

## 3. Limits

- The full regression runs with the project environment (old library versions). The upgraded
  versions were exercised by the probe and the 12 modules above, not the whole suite.
- The image build that installs the new lock has not happened (PENDING_DOCKER).
