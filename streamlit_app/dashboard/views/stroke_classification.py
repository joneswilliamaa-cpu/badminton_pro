"""
The stroke-classification page.

WHAT THIS PAGE MAY AND MAY NOT SAY
    Every claim it makes is gated by `model_release_status`, which reads the audits
    rather than this page's opinion. It cannot render a production-ready badge, a
    complete-rally claim, or a serve prediction, because `assert_displayable` refuses
    those elements while the serve gap stands.

WHY THERE IS NO "CLASSIFY THIS VIDEO" BUTTON
    The classifier was fitted on ShuttleSet22's human annotations. Nine of its ten
    features have almost no distributional overlap with what this project's video
    pipeline measures under the same names - court fractions against metres, bearings in
    (-180, 180] against [0, 360). A button that fed pipeline output to this model would
    return confident labels that mean nothing, and nothing would error.

    So the page classifies records that are already in the model's domain, and refuses
    the rest by name.
"""
from __future__ import annotations

import io
import json
import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.governance import model_release_status as RELEASE                 # noqa: E402
from streamlit_app.services import stroke_classification_service as SC     # noqa: E402

OFFICIAL_RUN = os.path.join(ROOT, "artifacts", "shuttleset22",
                            "20260916T045933Z")


def _status_panel(state):
    """The banner. Shown before any result, never after and never collapsed."""
    st.error(
        "**RESEARCH ONLY — NOT FOR PRODUCTION USE**\n\n"
        "- Research status: `%s`\n"
        "- Shippability: `%s`\n"
        "- Production ready: `%s`"
        % (state["research_status"], state["shippability"],
           state["production_ready"]))
    for blocker in state["blockers"]:
        st.warning("**Blocker — %s**\n\n%s" % (blocker["id"], blocker["detail"]))
    st.caption(
        "Production promotion is a human governance decision. No evaluation on this "
        "page can grant it, and this page cannot display a production-ready badge.")


def _load_sample_records(limit):
    """
    Records from the official run's test partition.

    These are the only vectors on hand that are already in the model's domain. The page
    is explicit that they are a held-out evaluation sample, not live video.
    """
    path = os.path.join(OFFICIAL_RUN, "dataset", "test.jsonl")
    if not os.path.exists(path):
        return []
    records = []
    with io.open(path, encoding="utf-8") as handle:
        handle.readline()
        for line in handle:
            row = json.loads(line)
            records.append({
                "features": row.get("features"),
                "frame_num": row.get("frame_num"),
                "player_id": row.get("player_name"),
                "source_label": row.get("training_label"),
                "match_id": row.get("match_id"),
            })
            if len(records) >= limit:
                break
    return records


def render(ctx=None):
    st.title("Research classifier validation")
    st.caption(
        "A research and testing page \u2014 not the video workflow. Upload a match "
        "on the **Shots** page. What happens here is held-out sample testing and "
        "model-domain validation, run on the annotations the model was evaluated "
        "on and never on live pipeline output.")

    state = RELEASE.evaluate()
    _status_panel(state)

    scope = st.columns(2)
    scope[0].success(
        "**B-10 \u2014 official strategy.** The approved feature strategy, and the "
        "checkpoint this page loads.")
    scope[1].warning(
        "**B-5 \u2014 PROVISIONAL_COMPARISON.** A comparison run. It is not approved, "
        "it is never merged with B-10, and it cannot promote a strategy.")

    status = SC.model_status()
    st.subheader("Model")
    left, middle, right = st.columns(3)
    left.metric("Feature strategy", status.get("feature_strategy") or "unavailable")
    middle.metric("Model", status.get("selected_model") or "unavailable")
    right.metric("Unseen-player macro-F1", status.get("test_macro_f1") or "n/a")
    st.caption("Trained on %s" % status["trained_on"])

    st.info(
        "**Why there is no upload-and-classify control.** This classifier was fitted on "
        "ShuttleSet22's human stroke annotations. Nine of its ten features have almost "
        "no distributional overlap with what this project's video pipeline measures "
        "under the same names — normalised court fractions against metres, bearings in "
        "(-180, 180] against [0, 360). Feeding pipeline output to it would return "
        "confident labels that mean nothing. Vectors outside the trained domain are "
        "refused by name instead.")

    if RELEASE.may_display("model_validation_status", state):
        comparison = os.path.join(ROOT, "reports",
                                  "step9_b5_vs_b10_comparison.json")
        if os.path.exists(comparison):
            with io.open(comparison, encoding="utf-8") as handle:
                st.caption("Comparison status: `%s`"
                           % json.load(handle).get("final_status"))

    st.subheader("Held-out sample testing")
    limit = st.slider("records", 10, 500, 100, step=10)
    if not st.button("Run classifier"):
        st.caption("Nothing has been classified yet.")
        return

    records = _load_sample_records(limit)
    if not records:
        st.warning(
            "No evaluation records are available. The official run's test partition is "
            "missing, so there is nothing in the model's domain to classify.")
        return

    try:
        result = SC.classify(records)
    except Exception:                                                # noqa: BLE001
        # The technical detail goes to the log; the user gets something actionable.
        import logging
        logging.getLogger("dashboard").exception("classification failed")
        st.error(
            "Classification could not run. The model or its checkpoint could not be "
            "loaded — check that the official run directory is present and complete. "
            "Details are in the application log.")
        return

    if result.get("error"):
        st.error("Classifier unavailable: %s" % result["error"])
        return

    summary = result["summary"]
    st.subheader("Summary")
    columns = st.columns(5)
    columns[0].metric("Records", summary["total_records"])
    columns[1].metric("Classified", summary["classified_strokes"])
    columns[2].metric("Unsupported serves", summary["unsupported_serves"])
    columns[3].metric("Average confidence",
                      summary["average_confidence"] if summary["average_confidence"]
                      is not None else "n/a")
    columns[4].metric("Low confidence", summary["low_confidence_predictions"])
    st.caption(summary["note"])

    if summary["rejected_non_serves"]:
        st.warning("%d non-serve records were refused: %s"
                   % (summary["rejected_non_serves"],
                      summary["rejection_reasons"]))

    if RELEASE.may_display("per_class_metrics", state) and \
            summary["predicted_distribution"]:
        st.subheader("Predicted distribution")
        st.bar_chart(summary["predicted_distribution"])

    st.subheader("Timeline")
    rows = SC.to_csv_rows(result["predictions"])
    st.dataframe(rows, width="stretch")
    st.caption(
        "A serve carries `%s` with a null confidence. It is not a prediction and no "
        "overlay is drawn for it." % SC.UNREPRESENTABLE_SERVE)

    st.subheader("Export")
    import csv as _csv
    buffer = io.StringIO()
    writer = _csv.DictWriter(buffer, fieldnames=list(rows[0]) if rows else [])
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    st.download_button("Download CSV", buffer.getvalue(),
                       file_name="stroke_classification.csv", mime="text/csv")
    st.download_button(
        "Download JSON",
        json.dumps(SC.export_payload(result), indent=1, ensure_ascii=False,
                   default=str),
        file_name="stroke_classification.json", mime="application/json")
    st.caption(
        "Both exports carry the research-only status and the known limitations, so a "
        "downstream reader cannot lose them.")
