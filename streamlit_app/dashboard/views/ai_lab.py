"""
🧪 AI Lab — what each pipeline stage produced for this video, and the scoreboard OCR workspace:
calibrate the scoreboard's rows on a real frame, see the crops and the machine reading beside them,
type in the score shown to build templates from this video's own digits, run the OCR (resumable,
cached), and inspect every uncertain or unreadable reading. Data from match_visuals_service.lab
and src/scoreboard; frames are read through the pipeline's reader (and its eligibility check).

No accuracy is shown: there is no human ground truth for this footage, and the page says so.
"""
from __future__ import annotations

import json
import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.scoreboard import ocr as OCR                                      # noqa: E402
from src.scoreboard import store as SB                                     # noqa: E402
from streamlit_app.services import match_visuals_service as MV              # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES           # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402


def default_calibration(width: int, height: int) -> dict:
    return {"schema": OCR.CAL_SCHEMA, "frame_size": [int(width), int(height)],
            "rows": {"top": [int(width * 0.05), int(height * 0.05), int(width * 0.2),
                             int(height * 0.05)],
                     "bot": [int(width * 0.05), int(height * 0.105), int(width * 0.2),
                             int(height * 0.05)]},
            "polarity": "light_on_dark", "max_cells": 4}


def parse_numbers(text: str):
    """'21 18 5' -> [21, 18, 5]; None when it is not a list of scores."""
    try:
        out = [int(t) for t in text.replace(",", " ").split()]
    except ValueError:
        return None
    return out if out and all(0 <= n <= OCR.MAX_POINTS for n in out) else None


def render(ctx) -> None:
    analysis = ctx.get("analysis")
    if not analysis:
        ES.no_analysis()
        return
    doc = SB.load(analysis.get("session_id") or "")
    data = MV.lab(analysis, ctx.get("frames") or [], doc)
    pipeline, ocr = st.tabs(["Pipeline stages", "Scoreboard OCR"])
    with pipeline:
        st.dataframe(data["stages"], width="stretch", hide_index=True)
        st.caption("%d frame records; %d distinct tracker ids." % (data["frames"],
                                                                     data["distinct_tracks"]))
        if data["stage_timing_ms"]:
            st.markdown("**Time per frame (ms)**")
            st.dataframe([{"stage": k, "ms per frame": v} for k, v in
                          data["stage_timing_ms"].items()], width="stretch", hide_index=True)
        if data["component_failures"]:
            st.markdown("**Component failures**")
            st.dataframe([{"component": k, "failures": v} for k, v in
                          data["component_failures"].items()], width="stretch", hide_index=True)
        st.caption("**Accuracy:** not available. %s" % data["accuracy"]["reason"])
    with ocr:
        _ocr(analysis, doc)


def _ocr(analysis, doc) -> None:
    sid = analysis["session_id"]
    cal = SB.load_calibration(sid)
    win = SB.window(analysis)
    t = st.number_input("Frame at (seconds into the video)", min_value=0.0,
                        value=float(win["start_s"]), step=0.5, key="lab_t")
    try:
        got = SB.frame_at(analysis["video"], t)
    except (Exception, SystemExit) as exc:                               # noqa: BLE001
        st.warning("The frame could not be read: %s" % exc)
        return
    if got is None:
        st.warning("No frame at %.1f s." % t)
        return
    index, stamp, image = got
    if cal is None:
        cal = default_calibration(image.shape[1], image.shape[0])
        st.caption("No calibration saved for this video yet: the boxes below are a starting "
                   "point. Move them onto the scoreboard's rows.")
    cal = json.loads(json.dumps(cal))
    rows = list(cal["rows"])
    cols = st.columns(len(rows))
    for col, row in zip(cols, rows):
        with col:
            st.markdown("**Row `%s`**" % row)
            box = [st.number_input(n, min_value=0, value=int(v), step=1,
                                   key="lab_%s_%s" % (row, n))
                   for n, v in zip(("x", "y", "w", "h"), cal["rows"][row])]
            cal["rows"][row] = box
            cal.setdefault("row_labels", {})[row] = st.text_input(
                "Name shown for this row", (cal.get("row_labels") or {}).get(row, row),
                key="lab_label_%s" % row)
    c1, c2, c3 = st.columns(3)
    cal["polarity"] = c1.selectbox("Digits are", OCR.POLARITIES,
                                   index=OCR.POLARITIES.index(cal.get("polarity",
                                                                      "light_on_dark")),
                                   key="lab_pol")
    cal["max_cells"] = int(c2.number_input("Most score cells per row", 1, 6,
                                           int(cal.get("max_cells", 4)), key="lab_cells"))
    ends = c3.selectbox("Row playing the NEAR end in game 1", ["not known"] + rows,
                        key="lab_ends")
    if ends == "not known":
        cal.pop("initial_ends", None)
    else:
        cal["initial_ends"] = {r: ("near" if r == ends else "far") for r in rows}
    cal["frame_size"] = [int(image.shape[1]), int(image.shape[0])]
    errors = OCR.validate_calibration(cal)
    if not errors:
        st.image(OCR.outline(image, cal), channels="BGR",
                 caption="Frame %d at %.2f s, rows outlined" % (index, stamp))
    templates = SB.templates_for(sid)
    if errors:
        st.error("; ".join(errors))
        return
    reading = OCR.read_frame(image, cal, templates)
    crops = st.columns(len(rows))
    for col, row in zip(crops, rows):
        crop = OCR.row_crop(image, cal, row)
        if crop is not None:
            col.image(crop, channels="BGR", caption="row %s: %s" % (
                row, (reading["rows"].get(row) or {}).get("numbers")))
    st.markdown("**Reading:** `%s`%s · lowest digit score %s · lowest margin %s · templates: %s"
                % (reading["state"], (" (%s)" % ", ".join(reading["reasons"]))
                   if reading["reasons"] else "", reading["confidence"], reading["min_margin"],
                   templates["source"]))
    if st.button("Save calibration", key="lab_save"):
        st.success("Saved: %s" % SB.save_calibration(sid, cal))

    st.markdown("<div class='bd-section'>Teach the reader this scoreboard's digits</div>",
                unsafe_allow_html=True)
    typed = {row: st.text_input("Score cells shown in row %s (left to right)" % row, "",
                                key="lab_type_%s" % row) for row in rows}
    if st.button("Add this frame as a labelled frame", key="lab_add"):
        parsed = {r: parse_numbers(v) for r, v in typed.items()}
        if any(v is None for v in parsed.values()):
            st.error("Enter the numbers you see in every row, e.g. `21 18 5`.")
        else:
            n = SB.add_labelled_frame(sid, stamp, parsed)
            st.success("%d labelled frames for this video." % n)
    labelled = SB.labelled_frames(sid)
    st.caption("%d labelled frames. Templates are built from them on top of the font templates."
               % len(labelled))
    if labelled and st.button("Build templates from the labelled frames", key="lab_build"):
        saved = SB.save_calibration(sid, cal)
        tpl = SB.build_templates(analysis, SB.load_calibration(sid))
        st.success("Templates built from %d rows (missing digits: %s). Calibration saved to %s."
                   % (tpl["rows_used"], tpl["missing"] or "none", saved))

    st.markdown("<div class='bd-section'>Run the scoreboard OCR</div>", unsafe_allow_html=True)
    step = st.number_input("Sample every (seconds)", 0.2, 10.0, 1.0, 0.2, key="lab_step")
    full = st.checkbox("Read the whole video, not only the analysed window", key="lab_full")
    if st.button("Run scoreboard OCR", key="lab_run", type="primary"):
        SB.save_calibration(sid, cal)
        bar = st.progress(0.0, text="reading the scoreboard…")
        try:
            doc = SB.run(analysis, SB.load_calibration(sid), SB.templates_for(sid), step_s=step,
                         full_video=full,
                         progress=lambda s: bar.progress(0.5, text="%d readings, frame %d"
                                                         % (s["readings"], s["frame"])))
        except (Exception, SystemExit) as exc:                           # noqa: BLE001
            bar.empty()
            st.error("The OCR run failed: %s" % exc)
            return
        bar.empty()
        st.success("%d readings: %s. Open the Points page for the match."
                   % (doc["readings"]["total"], {k: v for k, v in doc["readings"].items()
                                                 if k != "total"}))
    if doc:
        _inspection(doc)


def _inspection(doc) -> None:
    st.markdown("<div class='bd-section'>Last OCR run</div>", unsafe_allow_html=True)
    facts = {"readings": ", ".join("%s %s" % kv for kv in doc["readings"].items()),
             "accepted board states": len(doc["history"]),
             "settled points": len(doc["rally_winners"]),
             "flagged board changes": len(doc["flagged_events"]),
             "templates": "%s (%s)" % (doc["templates"]["source"],
                                       doc["templates"]["fingerprint"]),
             "bounds": ", ".join("%s %s" % kv for kv in doc["bounds"].items()),
             "complete": doc["complete"], "resumed from a cache": doc["resumed"]}
    st.dataframe([{"": k, "value": str(v)} for k, v in facts.items()], width="stretch",
                 hide_index=True)
    unsure = [i for i in doc.get("inspection") or [] if i["state"] != OCR.READ]
    st.markdown("**%d uncertain or unreadable samples kept for inspection** (never used for the "
                "score)" % len(unsure))
    for item in unsure[:24]:
        cols = st.columns([1, 3])
        cols[0].markdown("`%.1f s` %s<br>%s" % (item["timestamp"], SAFE.text(item["state"]),
                                                SAFE.text(", ".join(item["reasons"] or []))),
                         unsafe_allow_html=True)
        for path in (item.get("crops") or {}).values():
            if os.path.exists(path):
                cols[1].image(path)
