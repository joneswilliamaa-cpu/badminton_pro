"""
Hitter and landing evidence: a panel under the Contact & Stroke page, shown only when the dashboard is
routed to the flagged analysis and the layers were requested for this result. On the default route it
returns before reading anything, so the page is exactly what it was.

It presents; `trajectory_evidence_service` holds the content and the result comes from the page's own
cached accessor, so nothing is computed twice and the two cannot disagree.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import contact_analysis_router as CAR          # noqa: E402
from streamlit_app.services import trajectory_evidence_service as TES      # noqa: E402
from streamlit_app.dashboard.views import contact_stroke as CS             # noqa: E402


def _reasons(values) -> str:
    return ", ".join(values) if values else "—"


def _layer_states(ev) -> None:
    """A refusal or a failure is printed, never hidden behind an empty table."""
    for name, layer in ev["layers"].items():
        title = name.replace("_", " ")
        if layer["state"] == "OK":
            continue
        detail = _reasons(layer["reasons"]) if layer["reasons"] else (layer["message"] or "")
        if layer["state"] in ("REFUSED_NOT_CLEARED",):
            st.warning("**%s did not run on this video.** The rights records do not clear it: %s"
                       % (title.capitalize(), detail))
        else:
            st.error("**%s could not be completed (%s).** %s"
                     % (title.capitalize(), layer["state"], detail))


def _scope(ev) -> bool:
    """The evaluation scope's banner. False when the scope does not enable these outputs."""
    scope = ev.get("scope")
    if not scope:
        return True
    features = scope.get("features") or {}
    on = [n.replace("_", " ") for n, f in features.items()
          if f.get("decision") == "ENABLED_FOR_EVALUATION"]
    st.info("**Evaluation scope '%s'.** Switched on for evaluation only: %s. Production is unchanged "
            "(%s). Videos are checked for %s use. Nothing here has been evaluated on real footage."
            % (scope.get("label"), ", ".join(on) or "nothing", scope.get("production_state"),
               scope.get("rights_use")))
    outputs = features.get("dashboard_outputs") or {}
    if outputs.get("decision") != "ENABLED_FOR_EVALUATION":
        st.caption("Dashboard outputs are not enabled in this evaluation scope (%s)."
                   % _reasons(outputs.get("reasons")))
        return False
    return True


def _court(ev) -> None:
    court = ev["court"]
    if court["shots_with_court"] is None and court["shots_without_court"] is None:
        return
    st.caption("Court validation: %s camera shot(s) with a validated court, %s without. Frame size: "
               "%s. A contact or landing in a shot without one gets no answer."
               % (court["shots_with_court"], court["shots_without_court"], ev["frame_geometry"]))
    if not ev.get("scope"):
        return                  # the court's detail is part of the evaluation scope's outputs
    if ev.get("court_shots"):
        st.dataframe([{
            "Camera shot": s["shot_id"], "Frames": "%s–%s" % (s["first_frame"], s["last_frame"]),
            "Court": "validated consensus" if s["status"] == "COURT_AVAILABLE" else "none",
            "Why none": _reasons(s.get("reasons")),
            "Candidates accepted": "%s of %s" % (s.get("accepted"), s.get("valid_flagged")),
            "Rejected": _reasons(["%s ×%s" % kv for kv in (s.get("rejected") or {}).items()]),
            # text, so the column has one type
            "Support share": str(s["support_share"]) if s.get("support_share") is not None else "—",
            "Flags": _reasons(s.get("quality_flags")),
        } for s in ev["court_shots"]], width="stretch", hide_index=True)
    consensus = (ev["scope"].get("features") or {}).get("court_consensus") or {}
    blocked = (" Court consensus for contact detection is BLOCKED: %s."
               % _reasons(consensus.get("reasons")) if consensus.get("decision") == "BLOCKED"
               else "")
    st.caption("The hitter and landing layers use each camera shot's validated consensus court "
               "above. The contacts were found with %s; that court is not replaced.%s"
               % ("court policy " + ev["contact_court_policy"] if ev.get("contact_court_policy")
                  else "the production first-valid court", blocked))


def _contacts(rows) -> None:
    st.markdown("<div class='bd-sub-head'>Who hit each contact</div>", unsafe_allow_html=True)
    st.dataframe([{
        "Frame": r["frame"], "Hitter": r["hitter"], "Side": r["side"] or "—",
        "Stable player": r.get("hitter_stable_player_id") or "—",
        "Hitter strength": r["hitter_confidence"] if r["hitter_confidence"] is not None else "—",
        "Why no hitter": _reasons(r["hitter_reasons"]),
        "Stroke": r["stroke"],
        "Stroke conf.": r["stroke_confidence"] if r["stroke_confidence"] is not None else "—",
        "Stroke note": r["stroke_reason"] or "—",
        "Stroke model": r.get("stroke_model_version") or "—",
        "Court validated": "yes" if r["court_validated"] else "no",
        "Court orientation": r.get("court_orientation") or "—",
        "Players on this court": r.get("court_placement") or "—",
        "Evidence used": _reasons(r.get("evidence")),
    } for r in rows], width="stretch", hide_index=True)
    st.caption("Unverified estimates. Hitter strength is uncalibrated evidence strength, and stroke "
               "confidence an uncalibrated model score: neither is a probability. A track number is "
               "not a person; a stable player id is the identity layer's, shown only when it has "
               "one.")


def _rule_strokes(rows, layer) -> None:
    """The rule-based classifier, in its own table: never presented as the trained model's."""
    st.markdown("<div class='bd-sub-head'>Rule-based stroke (explainable rules, not a trained "
                "model)</div>", unsafe_allow_html=True)
    st.dataframe([{
        "Frame": r["frame"], "Hitter": r["hitter"],
        "Stable player": r.get("hitter_stable_player_id") or "—",
        "Stroke": r["stroke"],
        # text, so the column has one type (a float beside "—" makes the table fall back)
        "Rule-based confidence": ("%.2f" % r["rule_confidence"]) if r["rule_confidence"] is not None
        else "—",
        "Rule": r["rule_id"] or "—",
        "Evidence": r.get("evidence_summary") or "—",
        "Why unknown": r["abstention_reason"] or "—",
        "Mode": r.get("classifier_mode") or "—",
    } for r in rows], width="stretch", hide_index=True)
    taxonomy = (layer or {}).get("taxonomy_status")
    st.caption("Mode RULE_BASED: declared rules over the measured evidence, not a trained model, and "
               "separate from the stroke column above. Rule-based confidence is evidence strength, "
               "not a probability. Classes: %s. Accuracy on real footage has not been measured. "
               "Version %s." % ("proposed, not approved" if taxonomy == "PROPOSED_NOT_APPROVED"
                                else (taxonomy or "not recorded").lower().replace("_", " "),
                                (layer or {}).get("classifier_version") or "not recorded"))


def _landings(rows) -> None:
    st.markdown("<div class='bd-sub-head'>Where the rally's last shuttle landed</div>",
                unsafe_allow_html=True)
    st.dataframe([{
        "Contact frame": r["frame"], "Status": r["status"],
        "Court x, y (m)": ("%s, %s" % tuple(r["court_xy_m"])) if r["court_xy_m"] else "—",
        "± (m)": r["uncertainty_m"] if r["uncertainty_m"] is not None else "—",
        "Line call": r["line_call"] or "—",
        "Why no landing": _reasons(r["reasons"]),
        "Evidence": r.get("evidence") or "—",
        "Observed points": r["observed_points"] if r.get("observed_points") is not None else "—",
    } for r in rows], width="stretch", hide_index=True)
    st.caption("Unverified estimates. The ± covers detection and how much the court moves within the "
               "shot, not a consistently misplaced court. Accuracy on real footage has not been "
               "measured.")


def _statuses(ev) -> None:
    rights = ev.get("rights") or {}
    st.caption("Processing eligibility: %s%s. Stroke model on doubles: %s."
               % (rights.get("state") or "not recorded",
                  " (%s)" % _reasons(rights.get("reasons")) if rights.get("reasons") else "",
                  ev.get("model_status") or "not run"))


def _overlay(ctx, result, ev) -> None:
    """The overlay, from this same result. Any failure or disagreement is printed, and nothing
    else is drawn in its place."""
    frames = [r["frame"] for r in ev["contacts"] if isinstance(r.get("frame"), int)]
    if not frames:
        return
    overlay = ((ev.get("scope") or {}).get("features") or {}).get("dashboard_overlay")
    if ev.get("scope") and (overlay or {}).get("decision") != "ENABLED_FOR_EVALUATION":
        st.caption("The overlay is not enabled in this evaluation scope (%s)."
                   % _reasons((overlay or {}).get("reasons") or [(overlay or {}).get("decision")
                                                                  or "NOT_REQUESTED"]))
        return
    st.markdown("<div class='bd-sub-head'>Trajectory and stroke overlay</div>",
                unsafe_allow_html=True)
    from streamlit_app.services import courtside_overlay_service as COS
    try:
        records = ctx.get("frames") or []
        view = COS.view_for(result, records, ctx.get("analysis"))
        problems = COS.consistency(ev, view)
        if problems:
            st.error("The overlay disagrees with the table above, so it is not shown: %s"
                     % _reasons(problems))
            return
        chosen = st.selectbox("Contact frame", frames, key="te_overlay_frame")
        shot = COS.annotated_frame(ctx.get("analysis"), records, view, chosen)
        if shot["image"] is not None:
            st.image(shot["image"], width="stretch")
        else:
            st.warning("The video frame is not shown: %s" % shot["reason"])
        st.image(COS.replay(view, chosen)["image"], caption="Court-space replay, from the records")
        st.caption(COS.LICENCE_NOTE)
    except Exception as exc:                                              # noqa: BLE001
        st.error("The overlay could not be drawn (%s)." % type(exc).__name__)


def render(ctx) -> None:
    if ctx.get("analysis") is None or CAR.decide()["route"] != CAR.FLAGGED:
        return
    result = CS.result_for(ctx)
    ev = TES.evidence(result)
    if not ev["present"]:
        return
    st.divider()
    st.markdown("<div class='bd-section'>Hitter and landing evidence</div>",
                unsafe_allow_html=True)
    if not _scope(ev):
        return
    _layer_states(ev)
    _statuses(ev)
    _court(ev)
    if ev["contacts"]:
        _contacts(ev["contacts"])
    if ev.get("rule_strokes"):
        _rule_strokes(ev["rule_strokes"], ev.get("rule_layer"))
    if ev["landings"]:
        _landings(ev["landings"])
    _overlay(ctx, result, ev)
    st.caption(ev["viewer_note"])
