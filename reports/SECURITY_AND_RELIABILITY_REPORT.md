# Security and reliability report

For the project owner and whoever deploys the dashboard. Date: 2026-11-12.

**Basis:**

- code review of the current tree;
- the end-to-end checks in `tests/test_full_validation_pipeline.py` (8 of 8 pass);
- new regression tests for every fixed defect.

**Severity scale** (the brief's):

| Grade | Meaning |
| --- | --- |
| P0 | data integrity, security or incorrect output |
| P1 | broken major feature or unreliable analysis |
| P2 | accuracy or performance |
| P3 | UI, usability or maintainability |
| P4 | documentation |

## 1. Summary

| Area | Finding | Severity | State |
| --- | --- | --- | --- |
| HTML injection in the coach chat | the user's question and the coach's sentences went into `st.markdown(unsafe_allow_html=True)` unescaped; Streamlit does not sanitise that path | P2 (security) | **FIXED** (D3), regression test |
| HTML injection elsewhere | 54 dashboard files render HTML with `unsafe_allow_html=True`; none escapes. Interpolated values include player display names the owner types and stores | P2 (security) | **OPEN**: the label sources (`player_display_service.py`, `navigation.py`, `overview.py`, `players.py`) carry uncommitted user changes and were not edited |
| Concurrent uploads | `pipeline_service.store_upload_stream` stages every upload at `.incoming_<pid><ext>`. Streamlit sessions are threads of one process, so two simultaneous uploads write the same file | P2 (data integrity) | **OPEN**: file carries uncommitted user changes |
| Authentication, user isolation | none. The local launchers bind 127.0.0.1; the Docker image binds 0.0.0.0:8502 | P2 (deployment) | **OPEN**: an owner decision before any shared deployment |
| Video gate | the owner's policy (`config/video_analysis_policy.json`, 2026-11-03) makes analysis UNRESTRICTED: any existing file may be analysed, and each answer says it is not product-cleared. Under RECORDS the same file is refused before it is opened (test 08) | (owner decision) | reported; not changed |
| VideoCapture lifecycle | `unified_pipeline.run()` releases the reader only on the normal path (no try/finally). Measured: after an exception escapes the frame loop, the source is released once the error is handled (test 06) | P3 | **OPEN**: `src/unified_pipeline.py` is hash-pinned |
| GPU memory | after a run and `del` of the pipeline, allocated CUDA memory returns to within 64 MB of the baseline (test 06) | — | verified |
| Failure recovery | a truncated video fails cleanly and the next run in the same process completes (test 07). Component exceptions are counted as FAILED, never turned into empty detections | — | verified |
| Subprocess | the analysis subprocess has a 3,600 s timeout and is terminated on stop | — | reviewed |
| Upload validation | size cap, extension allow-list, digest-based file names, resolved-path containment check | — | reviewed |
| Silent CPU fallback | `device: auto` drops to the CPU without warning; the dashboard's runtime estimate assumes the GPU's 3.1 fps | P3 | **OPEN** |
| Model guard | in `commercial_production` every unapproved weight file is refused by SHA-256; no fallback model | — | unchanged (release-readiness round) |
| Sensitive logging | no credentials are logged by the reviewed paths. Analysis JSON stores the absolute local video path (operator file names, e.g. a desktop path) | P3 (privacy) | **OPEN**: stored analyses were not modified |

## 2. Details

### 2.1 Unsanitised HTML (D3 fixed; the rest open)

**Evidence that Streamlit does not sanitise this path:** in Streamlit 1.62.0, `st.markdown`
renders through `rehype-raw` with `allowDangerousHtml: true`, and its bundle imports no DOMPurify.
Only `st.html` (Html.*.js) does.

**What renders:** React does not attach string event handlers, so an `onerror=` payload is
unlikely to execute. Arbitrary markup does render: iframes, overlays that spoof the interface, and
`javascript:` links.

**Proof:** `tests/test_chat_html_escaping.py` rendered `<img onerror>` and `<iframe>` through both
chat renderers before the fix and found them verbatim in the page.

**Fix (D3):** `html.escape` on the question and on every sentence in
`streamlit_app/dashboard/views/ai_coach.py:_render_turn` and
`streamlit_app/dashboard/pillars/coach_dashboard.py:_chat_history`.

**Remaining:** escaping display names where they are produced (`player_display_service`), and
using `st.html` or escaping in the shared components. Those files hold the owner's uncommitted
work.

### 2.2 Concurrency in uploads

`.incoming_{os.getpid()}{ext}` is unique per process, not per upload.

**Failure mode:** two simultaneous uploads in one dashboard process (two browser tabs or two
users) both write that file. The result is either a corrupt stored video or the wrong digest.

**Fix to apply in `pipeline_service.py`:** use `tempfile.mkstemp(dir=UPLOAD_DIR)`.

### 2.3 Reliability measured end to end (generated video)

| Check | Result |
| --- | --- |
| one record per decoded frame, contiguous source indices, timestamp = index / fps (0.1 ms rounding) | pass |
| 25 fps source timed at 25 fps | pass |
| stage contracts on every record (court positions only on valid courts; Kalman predictions carry no confidence and no pose) | pass |
| records file reloads identically | pass |
| annotated video: one frame per record, decodable | pass |
| source file deletable after a run and after a failed run; GPU memory back to baseline | pass |
| corrupt input fails cleanly; next run succeeds | pass |
| gate: owner policy answer; refused before open under RECORDS | pass |

Not run:

- background-job recovery after a dashboard restart;
- long-video soak;
- multiple sequential analyses beyond three repeats per configuration.
