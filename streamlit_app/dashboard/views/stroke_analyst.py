"""
The analyst workspace over classifier output.

WHAT THIS PAGE WILL NOT DO
    It has no control that promotes the model. Promotion is a human governance decision
    recorded outside the dashboard, and a button here that flipped a status would make
    the release gate a UI affordance.

    It never merges B-10 and B-5. They were evaluated on different test populations, so
    a blended number would describe nothing, and B-5 is labelled PROVISIONAL_COMPARISON
    wherever it appears.

    It never draws a label for an unsupported serve. ShuttleSet22 records no contact
    coordinate for any serve, so there is no vector and no prediction - an overlay that
    wrote anything there would be inventing one.

WHY FILTERING NEVER DELETES
    Confidence filtering changes what is displayed and nothing else. Every export and
    every count is taken from the full record set, so a reader cannot mistake a filtered
    view for the run.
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
from streamlit_app.services import stroke_review_service as RV             # noqa: E402

OFFICIAL_RUN = SC.OFFICIAL_RUN
STATE = "stroke_analyst_session"


def _banner(state):
    """Shown at the top of every tab. Never collapsed, never dismissible."""
    st.error(
        "**RESEARCH ONLY — NOT FOR PRODUCTION USE**\n\n"
        "- Research status: `%s`\n- Shippability: `%s`\n- Production ready: `%s`"
        % (state["research_status"], state["shippability"],
           state["production_ready"]))


def _load_records(limit):
    """Held-out records from the official run. Not live video."""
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
                "set_file": row.get("set_file"),
                "ball_round": row.get("ball_round"),
                # The corpus's own rally reference. Never emitted as "rally_id":
                # `src/eval/rally_corpus` scans this repository for that quoted key and
                # would read a dashboard export as project rally ground truth.
                "source_rally_key": row.get("source_rally_key"),
            })
            if len(records) >= limit:
                break
    return records


def _session():
    return st.session_state.get(STATE)


def _thresholds_control():
    st.sidebar.subheader("Confidence thresholds")
    defaults = RV.DEFAULT_THRESHOLDS
    high = st.sidebar.slider("High at or above", 0.0, 1.0,
                             float(defaults["high"]), 0.05)
    medium = st.sidebar.slider("Medium at or above", 0.0, 1.0,
                               float(defaults["medium"]), 0.05)
    review = st.sidebar.slider("Review required below", 0.0, 1.0,
                               float(defaults["review_below"]), 0.05)
    if not high >= medium >= review:
        st.sidebar.warning(
            "Thresholds overlap, so the bands would not be ordered. Showing the "
            "project defaults instead.")
        return dict(defaults)
    return {"high": high, "medium": medium, "review_below": review}


# ------------------------------------------------------------------ tabs
def _tab_predictions(records, thresholds):
    st.subheader("Predictions by confidence")
    counts = RV.category_counts(records)
    columns = st.columns(5)
    for column, category in zip(columns, RV.CATEGORIES):
        column.metric(category.replace("_", " ").title(),
                      counts["counts"][category],
                      "%.1f%%" % counts["percentages"][category])
    st.caption(
        "Bands come from the thresholds in the sidebar. `NOT_APPLICABLE` is a record "
        "with no confidence at all — an unsupported serve — not a low-confidence one.")

    chosen = st.multiselect("Show categories", list(RV.CATEGORIES),
                            default=list(RV.CATEGORIES))
    review_only = st.checkbox("Only records needing review", value=False)
    if not chosen:
        st.caption("No category is selected, so nothing is shown.")
        shown = []
    else:
        shown = RV.filter_records(records, chosen, review_only)
    st.info(
        "Showing **%d of %d** records. Filtering changes this table only — nothing is "
        "deleted, and every export and count below uses all %d."
        % (len(shown), len(records), len(records)))
    st.dataframe(RV.timeline_rows(shown), width="stretch")


def _tab_corrections(records):
    st.subheader("Manual correction")
    st.caption(
        "A correction is stored beside the predictions, never over them. The original "
        "prediction file is written once and cannot be rewritten.")
    try:
        labels = RV.approved_labels()
    except Exception:                                                # noqa: BLE001
        st.warning("The approved class map could not be read, so no correction can be "
                   "offered — a free-text label could introduce a class the project "
                   "has never defined.")
        return

    reviewer = st.text_input("Reviewer name", key="analyst_reviewer")
    candidates = RV.filter_records(records, None, review_only=True) or records
    options = {("#%d  frame %s  %s (%.2f)" if r.get("confidence") is not None
                else "#%d  frame %s  %s (%s)")
               % (r["record_index"], r.get("frame_num"),
                  r.get("stroke_label") or "UNCLASSIFIED",
                  r["confidence"] if r.get("confidence") is not None else "n/a"):
               r for r in candidates[:300]}
    if not options:
        st.caption("Nothing to correct.")
        return
    key = st.selectbox("Record", list(options))
    target = options[key]

    if target.get("is_serve"):
        st.warning(
            "This record is an unsupported serve. It carries `%s` because the corpus "
            "records no contact coordinate for any serve — there is no prediction to "
            "correct, and supplying a label here would be inventing one."
            % SC.UNREPRESENTABLE_SERVE)
        return

    corrected = st.selectbox("Corrected stroke", labels,
                             index=labels.index(target["stroke_label"])
                             if target.get("stroke_label") in labels else 0)
    status = st.selectbox("Review status", list(RV.REVIEW_STATUSES),
                          index=RV.REVIEW_STATUSES.index("CORRECTED"))
    note = st.text_area("Note", "")

    if st.button("Save correction"):
        session = _session()
        try:
            correction = RV.build_correction(
                target, corrected_by=reviewer, corrected_label=corrected,
                review_status=status, note=note, valid_labels=labels)
        except RV.ReviewError as error:
            st.error(str(error))
            return
        paths = RV.append_corrections([correction], session["session_id"])
        session["corrections"].append(correction)
        st.success("Saved to `%s`. The original prediction is unchanged."
                   % RV._display_path(paths["json"]))

    session = _session()
    if session and session["corrections"]:
        st.subheader("Corrections this session")
        st.dataframe(session["corrections"], width="stretch")


def _tab_rallies(records):
    st.subheader("Rallies")
    grouped = _grouped(records)
    if grouped["boundary_status"] == RV.RALLY_ANNOTATED:
        st.success(
            "Boundaries come from the **source corpus annotation** (%s). Strokes are "
            "grouped by match, set file and the corpus rally key — the key restarts at "
            "1 in every set, so all three are needed." % grouped["boundary_basis"])
    else:
        st.warning(
            "No rally annotation is present on these records, so boundaries were "
            "inferred from the **production** `%s`, read from the pipeline config "
            "rather than chosen here. On a non-contiguous sample of strokes this "
            "over-segments: a held-out partition is not continuous video."
            % grouped["boundary_basis"])
    st.error(
        "**%s.** %s" % (grouped["validation"], grouped["validation_note"]))

    analytics = RV.rally_analytics(grouped)
    columns = st.columns(4)
    columns[0].metric("Rallies", analytics.get("total_rallies", 0))
    columns[1].metric("Average strokes", analytics.get("average_rally_length", "n/a"))
    columns[2].metric("Longest",
                      (analytics.get("longest_rally") or {}).get("stroke_count", "n/a"))
    columns[3].metric("Average duration (s)",
                      analytics.get("average_rally_duration", "n/a"))
    st.dataframe([{k: v for k, v in rally.items() if k != "strokes"}
                  for rally in grouped["rallies"]], width="stretch")


def _grouped(records):
    try:
        return RV.group_rallies(records)
    except RV.ReviewError as error:
        st.error(str(error))
        return {"rallies": [], "rally_count": 0, "boundary_basis": "unavailable",
                "boundary_status": RV.RALLY_CANDIDATE, "validation": RV.NOT_VALIDATED,
                "validation_note": str(error), "fps": 30.0}


def _tab_analytics(records):
    st.subheader("Match analytics")
    st.warning("**RESEARCH ANALYTICS — NOT PRODUCTION-CERTIFIED PERFORMANCE.**")
    analytics = RV.stroke_analytics(records)
    columns = st.columns(4)
    columns[0].metric("Records", analytics["total_records"])
    columns[1].metric("Classified", analytics["total_strokes_classified"])
    columns[2].metric("Unsupported serves", analytics["unsupported_serves"])
    columns[3].metric("Average confidence",
                      analytics["average_confidence"]
                      if analytics["average_confidence"] is not None else "n/a")
    if analytics["stroke_distribution"]:
        st.bar_chart(analytics["stroke_distribution"])
    st.subheader("By player")
    st.dataframe([{"player": player, **counts}
                  for player, counts in analytics["strokes_by_player"].items()],
                 width="stretch")
    st.info("**Attacking / defensive counts are not shown.** " +
            analytics["tactical_grouping_note"].split(" - ", 1)[-1])


def _tab_timeline(records):
    st.subheader("Timeline")
    rows = RV.timeline_rows(records)
    if not rows:
        st.caption("Nothing classified yet.")
        return
    st.dataframe(rows, width="stretch")
    st.caption("Select a stroke to inspect the exact vector the model scored.")
    index = st.selectbox(
        "Stroke", [r["record_index"] for r in rows],
        format_func=lambda i: "#%d  frame %s" % (
            i, next(r["frame_num"] for r in rows if r["record_index"] == i)))
    session = _session()
    record = session["records"][index]
    source = session["inputs"][index]
    left, right = st.columns(2)
    left.write({"stroke_label": record.get("stroke_label"),
                "confidence": record.get("confidence"),
                "confidence_category": record.get("confidence_category"),
                "warning": record.get("warning"),
                "is_serve": record.get("is_serve"),
                "player_id": record.get("player_id"),
                "frame_num": record.get("frame_num")})
    right.write(source.get("features") or
                {"features": "none — this record had no vector to score"})

    st.subheader("Overlay")
    plan = RV.overlay_plan(session["records"], int(record.get("frame_num") or 0))
    if plan:
        st.write(plan)
    else:
        st.caption(
            "Nothing would be drawn on this frame. An unsupported serve gets no "
            "label — there is no prediction behind it to draw.")
    st.info(
        "**No video is rendered.** ShuttleSet22 distributes annotations only; this "
        "repository contains no match footage for these records, so there are no "
        "frames to draw on. The overlay above is what `draw_overlay` would place on a "
        "frame if one were supplied.")


def _tab_comparison():
    st.subheader("Model comparison")
    view = RV.comparison_view()
    if not view["available"]:
        st.warning(view["reason"])
        return
    left, right = st.columns(2)
    with left:
        st.success("**B-10 — APPROVED OFFICIAL**")
        st.write({"strategy": view["official"].get("strategy"),
                  "model": view["official"].get("selected_model"),
                  "run": view["official"].get("run_id"),
                  **view["official"]["metrics"]})
    with right:
        st.warning("**B-5 — %s**" % view["comparison"]["status"])
        st.write({"strategy": view["comparison"].get("strategy"),
                  "model": view["comparison"].get("selected_model"),
                  "run": view["comparison"].get("run_id"),
                  "as_run": view["comparison"]["metrics_as_run"],
                  "paired_to_B10_population":
                      view["comparison"]["metrics_paired"]})
    st.error(view["separation_rule"])
    st.caption("Promotion: `b5_promoted=%s`, `official_strategy_unchanged=%s`. %s"
               % (view["promotion"].get("b5_promoted"),
                  view["promotion"].get("official_strategy_unchanged"),
                  view["promotion"].get("note", "")))


def _tab_quality(records):
    st.subheader("Data quality")
    quality = RV.data_quality(records)
    st.caption(quality["rule"])
    reported = {code: count for code, count in quality["metrics"].items() if count}
    if not reported:
        st.success("No warning code fired on these %d records."
                   % quality["total_records"])
    else:
        st.dataframe([{"code": code, "records": count,
                       "share": "%.1f%%" % (100.0 * count / quality["total_records"])}
                      for code, count in sorted(reported.items(),
                                                key=lambda kv: -kv[1])],
                     width="stretch")
    code = st.selectbox("Inspect affected records", ["—"] + sorted(reported))
    if code != "—":
        indices = set(quality["affected_record_indices"].get(code) or [])
        st.dataframe(RV.timeline_rows(
            [r for r in records if r.get("record_index") in indices]),
            width="stretch")


def _tab_export(records):
    st.subheader("Analyst report")
    session = _session()
    grouped = _grouped(records)
    report = RV.analyst_report(records, grouped, SC.model_status(),
                              session["session_id"], session.get("video_name"),
                              session["corrections"])
    st.error("**Report disclaimer**\n\n" +
             "\n".join("- " + line for line in report["disclaimer"].splitlines()))
    st.download_button(
        "Download analyst report (JSON)",
        json.dumps(report, indent=1, ensure_ascii=False, default=str),
        file_name="%s_analyst_report.json" % session["session_id"],
        mime="application/json")
    st.download_button(
        "Download predictions (CSV)",
        RV._csv_text(records, ["record_index", "frame_num", "player_id",
                               "stroke_label", "confidence", "confidence_category",
                               "is_serve", "warning", "feature_strategy"]),
        file_name="%s_predictions.csv" % session["session_id"], mime="text/csv")
    if session["corrections"]:
        st.download_button(
            "Download corrections (CSV)",
            RV._csv_text(session["corrections"],
                         ["record_index", "original_prediction",
                          "corrected_prediction", "review_status", "correction_note",
                          "corrected_by", "corrected_at"]),
            file_name="%s_corrections.csv" % session["session_id"], mime="text/csv")
    st.caption(
        "Exports carry the research-only status, so a downstream reader cannot lose "
        "it. Predictions and corrections download as separate files and are never "
        "merged into one table.")


def _tab_audit(records):
    st.subheader("Audit log")
    session = _session()
    entry = RV.audit_record(session["session_id"], session.get("video_name"), records,
                            SC.model_status(), session["started_at"],
                            corrections=len(session["corrections"]),
                            exports=session["exports"])
    st.write(entry)
    if st.button("Write audit entry"):
        path = RV.write_audit(entry)
        st.success("Appended to `%s`. Audit entries are stored apart from predictions "
                   "and are never overwritten." % RV._display_path(path))


def _tab_governance(state):
    st.subheader("Governance")
    for blocker in state["blockers"]:
        st.warning("**Blocker — %s**\n\n%s" % (blocker["id"], blocker["detail"]))
    st.info(
        "**There is no promotion control on this page.** Moving this model to "
        "production is a human governance decision recorded outside the dashboard. A "
        "button here that changed the status would make the release gate a UI "
        "affordance, and `model_release_status.evaluate()` cannot return "
        "PRODUCTION_READY in any case.")
    st.write({"permitted_display": list(RELEASE.PERMITTED_DISPLAY),
              "forbidden_display": list(RELEASE.FORBIDDEN_DISPLAY)})


# ------------------------------------------------------------------ entry point
def render(ctx=None):
    st.title("Stroke analyst workspace")
    state = RELEASE.evaluate()
    _banner(state)

    thresholds = _thresholds_control()
    st.sidebar.subheader("Sample")
    limit = st.sidebar.slider("Records", 50, 2000, 400, step=50)

    if st.sidebar.button("Load and classify"):
        inputs = _load_records(limit)
        if not inputs:
            st.warning("The official run's test partition is missing, so there is "
                       "nothing in the model's domain to classify.")
            return
        result = SC.classify(inputs)
        if result.get("error"):
            st.error("Classifier unavailable: %s" % result["error"])
            return
        joined = RV.carry_context(result["predictions"], inputs)
        st.session_state[STATE] = {
            "session_id": RV.new_session_id(),
            "started_at": RV._now(),
            "records": RV.annotate(joined, thresholds),
            "inputs": inputs,
            "corrections": [],
            "exports": [],
            "video_name": None,
        }

    session = _session()
    if not session:
        st.caption("Nothing has been classified yet. Use **Load and classify** in the "
                   "sidebar.")
        return

    # Re-band on the live thresholds without re-running the model: the prediction and
    # its confidence are fixed, only the band around them is a display choice.
    session["records"] = RV.annotate(session["records"], thresholds)
    records = session["records"]
    st.caption("Session `%s` — %d records from the held-out test partition of the "
               "official B-10 run. This is not live video."
               % (session["session_id"], len(records)))

    tabs = st.tabs(["Predictions", "Corrections", "Rallies", "Analytics", "Timeline",
                    "Comparison", "Data quality", "Export", "Audit", "Governance"])
    with tabs[0]:
        _tab_predictions(records, thresholds)
    with tabs[1]:
        _tab_corrections(records)
    with tabs[2]:
        _tab_rallies(records)
    with tabs[3]:
        _tab_analytics(records)
    with tabs[4]:
        _tab_timeline(records)
    with tabs[5]:
        _tab_comparison()
    with tabs[6]:
        _tab_quality(records)
    with tabs[7]:
        _tab_export(records)
    with tabs[8]:
        _tab_audit(records)
    with tabs[9]:
        _tab_governance(state)
