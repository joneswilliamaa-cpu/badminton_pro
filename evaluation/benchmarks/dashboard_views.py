"""
Dashboard validation: every production view, rendered by the real entry script
(streamlit_app/dashboard/app.py) under Streamlit's AppTest, in two states:

  no_analysis        nothing loaded: every view must render without an exception and must not
                     show measurements (it should show an empty state);
  synthetic_singles  the complete synthetic analysis of evaluation/synthetic/analysis.py, whose
                     facts are known: the rendered text is checked for the true per-player
                     distances, the player count and the rally count, and for exceptions/errors.

The services' storage folders are pointed at a temporary folder (no write under outputs/), and
the synthetic analysis never names a video, so no page plays or decodes one.
"""
from __future__ import annotations

import os
import re
import tempfile
import time
from typing import Dict, List

from evaluation import core as C

APP = os.path.join(C.ROOT, "streamlit_app", "dashboard", "app.py")
# the shared empty-state component's own titles (components/empty_state.py) and the overview's
# upload prompt; generic words are not used because the injected CSS and the sidebar contain them
EMPTY_HINTS = ("no analysis is loaded", "no players were detected", "is not available",
               "upload a match video", "analyse a video")


def _texts(at) -> List[str]:
    out = []
    for kind in ("markdown", "caption", "title", "header", "subheader", "info", "warning",
                 "error", "success", "text", "code", "latex"):
        try:
            out += [str(e.value) for e in getattr(at, kind)]
        except Exception:                                                  # noqa: BLE001
            pass
    try:
        out += ["%s %s %s" % (m.label, m.value, m.delta or "") for m in at.metric]
    except Exception:                                                      # noqa: BLE001
        pass
    for kind in ("dataframe", "table"):
        try:
            out += [e.value.to_string() for e in getattr(at, kind)]
        except Exception:                                                  # noqa: BLE001
            pass
    return out


def _render(key: str, analysis) -> Dict:
    from streamlit.testing.v1 import AppTest
    from streamlit_app.dashboard.components import navigation as NAV
    at = AppTest.from_file(APP, default_timeout=600)
    at.session_state[NAV.STATE_KEY] = key
    if analysis is not None:
        at.session_state["analysis"] = analysis
    t0 = time.perf_counter()
    at.run()
    secs = time.perf_counter() - t0
    texts = _texts(at)
    return {"seconds": round(secs, 2),
            "exceptions": [str(e.value)[:300] for e in at.exception],
            "errors": [str(e.value)[:200] for e in at.error],
            "text": "\n".join(texts)}


def run(cfg: Dict) -> List[Dict]:
    from evaluation.benchmarks import ai_coach as ACB
    from streamlit_app.dashboard.components import navigation as NAV
    folder = tempfile.mkdtemp(prefix="fullval_dash_")
    analysis, truth, ctx = ACB._setup(folder)
    keys = list(NAV.KEYS)
    near = "%.2f" % next(b["cells"]["movement_distance"]["value"] for b in ctx["bundles"]
                         if (b.get("name") or {}).get("track_id") == "S1")
    far = "%.2f" % next(b["cells"]["movement_distance"]["value"] for b in ctx["bundles"]
                        if (b.get("name") or {}).get("track_id") == "S2")
    t0 = time.perf_counter()
    rows = {}
    for key in keys:
        empty = _render(key, None)
        full = _render(key, analysis)
        lower = "\n".join(line for line in empty["text"].lower().splitlines()
                          if not line.lstrip().startswith(("<style", "/*", "*", "[data-", "--"))
                          and ";" not in line)
        nums_empty = [n for n in (near, far) if n in empty["text"]]
        rows[key] = {
            "no_analysis": {"seconds": empty["seconds"], "exceptions": empty["exceptions"],
                            "errors": empty["errors"],
                            "shows_empty_state": any(h in lower for h in EMPTY_HINTS),
                            "shows_measurements_without_analysis": bool(nums_empty)},
            "synthetic_singles": {"seconds": full["seconds"], "exceptions": full["exceptions"],
                                  "errors": full["errors"],
                                  "distance_near_shown": near in full["text"],
                                  "distance_far_shown": far in full["text"],
                                  "states_two_players": bool(re.search(
                                      r"\b2 (players|participants)\b", full["text"], re.I)),
                                  "states_rally_count": bool(re.search(
                                      r"\b%d rall" % truth["rallies_generated"], full["text"],
                                      re.I)),
                                  "says_no_rally_was_produced":
                                      "did not produce any rally" in full["text"],
                                  "mentions_not_validated": bool(re.search(
                                      r"not (been )?validated|not measured|no human annotation|"
                                      r"NOT_VALIDATED|has not been measured", full["text"], re.I)),
                                  "text_characters": len(full["text"])}}
    exc = sum(len(r[s]["exceptions"]) for r in rows.values() for s in r)
    errs = sum(len(r[s]["errors"]) for r in rows.values() for s in r)
    invented = [k for k, r in rows.items() if r["no_analysis"]["shows_measurements_without_analysis"]]
    rally_yes = [k for k, r in rows.items() if r["synthetic_singles"]["states_rally_count"]]
    rally_no = [k for k, r in rows.items() if r["synthetic_singles"]["says_no_rally_was_produced"]]
    rec = C.new_record("dashboard_views", model_id=None, model_sha256=None,
                       config={"views": keys, "states": ["no_analysis", "synthetic_singles"]},
                       dataset_id="synthetic:analysis/" + analysis["session_id"],
                       dataset_provenance="SYNTHETIC_GENERATED (evaluation/synthetic/analysis.py)",
                       data_kind="SYNTHETIC", ground_truth_version="analysis_synthetic/1")
    rec["metrics"] = {"views": len(keys), "renders": 2 * len(keys), "exceptions": exc,
                      "error_elements": errs,
                      "views_showing_measurements_without_analysis": invented,
                      "views_with_empty_state": sum(1 for r in rows.values()
                                                    if r["no_analysis"]["shows_empty_state"]),
                      "rally_consistency": {
                          "views_stating_the_rally_count": rally_yes,
                          "views_saying_no_rally_was_produced": rally_no,
                          "consistent": not (rally_yes and rally_no)},
                      "expected": {"distance_near": near, "distance_far": far,
                                   "true_distance_near_m": round(truth["distance_m"]["near"], 3),
                                   "true_distance_far_m": round(truth["distance_m"]["far"], 3),
                                   "rallies": truth["rallies_generated"]},
                      "by_view": rows}
    rec["processing_seconds"] = round(time.perf_counter() - t0, 2)
    rec["failure_count"] = exc
    rec["limitations"] = [
        "AppTest renders the script server-side; browser rendering, layout and video playback "
        "are not exercised",
        "one synthetic singles analysis (no video): doubles layout and video pages are checked "
        "for exceptions only",
        "a value absent from a page is recorded, not judged: not every page shows every metric"]
    rec["evidence"] = ["streamlit_app/dashboard/app.py", "evaluation/synthetic/analysis.py"]
    C.decide(rec, "SYNTHETIC_ONLY")
    return [rec]
