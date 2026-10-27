"""
Blind hitter-box annotation and adjudication - its own Streamlit page. Launch from the root:

    .venv313\\Scripts\\streamlit.exe run four_player_annotation/hitter_truth_app.py --server.port 8536

A separate entry point from app.py ON PURPOSE: this page imports hitter_truth.py (the data-access
layer that enforces blindness), the rights gate, the settings and the synthetic demo - never the
AI outputs, overlays, tracker records, references, stroke code or any attribution rule. Nothing
model-derived is loaded, so nothing can be shown. Every rule lives in hitter_truth.py.
"""
from __future__ import annotations

import base64
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import streamlit as st                                                    # noqa: E402

from four_player_annotation import demo as D                              # noqa: E402
from four_player_annotation import hitter_truth as H                      # noqa: E402
from four_player_annotation import rights as R                            # noqa: E402
from four_player_annotation import settings as S                          # noqa: E402
from four_player_annotation import store as ST                            # noqa: E402

GT_MODE, PRACTICE_MODE = "Ground truth (project data, rights-gated)", \
    "Synthetic demo - practice only"
PRACTICE_BANNER = "SYNTHETIC DEMO - PRACTICE ONLY - NEVER GROUND TRUTH"
OTHER_FILE = "Other file..."
BOX_KEYS = ("ht_x1", "ht_y1", "ht_x2", "ht_y2")
FORM_KEYS = ("ht_outcome", "ht_slot", "ht_cc", "ht_hc", "ht_reasons", "ht_note", "ht_confirm",
             "ht_attach")
OUTCOME_TEXT = {H.PERSON_BOX: "I can see the hitter: box drawn",
                H.UNSURE: "UNSURE who hit it",
                H.NOT_VISIBLE: "Hitter not visible"}
ADJ_KEYS = ("ht_adj_outcome", "ht_adj_choose", "ht_adj_own", "ht_adj_final",
            "ht_adj_rationale")
# Every input a person fills in, with its empty value. A reset WRITES these values, and Streamlit
# then empties the widget in the browser too. Merely removing a key would leave the browser's
# last value on screen, and the browser sends it back on the next interaction.
DEFAULTS = {"ht_frame": 0, "ht_x1": None, "ht_y1": None, "ht_x2": None, "ht_y2": None,
            "ht_outcome": None, "ht_slot": None, "ht_cc": None, "ht_hc": None,
            "ht_reasons": [], "ht_note": "", "ht_confirm": False, "ht_attach": False,
            "ht_submit_ok": False, "ht_item": None, "ht_adj_outcome": None,
            "ht_adj_choose": "none", "ht_adj_own": False, "ht_adj_rationale": "",
            **{"ht_leg_%s" % s: "" for s in H.SLOTS}}
DRAG_KEYS = ("ht_drag_box", "ht_box_frame", "ht_drag_note", "ht_last_drag")
# the only session keys that survive a change of identity, mode or video
KEEP = ("ht_mode", "ht_actor", "ht_video_choice", "ht_other_path", "ht_checked", "ht_scope",
        "ht_gen")
COLOURS = {"mine": "#00e676", "draft": "#ffea00", "A": "#40c4ff", "B": "#ff9100",
           "final": "#ff4081"}


# ------------------------------------------------------------------ cached resources
@st.cache_resource(show_spinner="Building the synthetic demo world (outside the repository)...")
def _demo_world():
    return D.build()


@st.cache_resource(show_spinner=False)
def _store(path: str, mode: str) -> ST.Store:
    return ST.Store(path, mode)


@st.cache_resource(show_spinner=False)
def _video(path: str, sha: str, purpose: str, _gate):
    # reached only after the gate passed for these exact bytes; open_video re-checks anyway
    return H.open_video(path, _gate, purpose)[0]


def _environment(mode: str):
    cfg = S.load()
    if mode == PRACTICE_MODE:
        w = _demo_world()
        return {"purpose": H.PRACTICE, "gate": D.gate_for(w),
                "store": (H.store_path_for(cfg["store_path"], H.PRACTICE, w["base"]),
                          ST.SYNTHETIC),
                "videos": [{"label": "synthetic_demo.mp4 (SYNTHETIC)",
                            "path": w["video_path"]}], "synthetic": True}
    videos = []
    if os.path.isdir(cfg["uploads_dir"]):
        for n in sorted(os.listdir(cfg["uploads_dir"])):
            p = os.path.join(cfg["uploads_dir"], n)
            if os.path.isfile(p) and n.lower().endswith((".mp4", ".mov", ".avi", ".mkv",
                                                         ".m4v")):
                videos.append({"label": "upload %s" % n[:24], "path": p})
    return {"purpose": H.GROUND_TRUTH,
            "gate": R.RightsGate(None, cfg["owner_candidates_path"], cfg["uploads_dir"]),
            "store": (H.store_path_for(cfg["store_path"], H.GROUND_TRUTH), ST.REAL),
            "videos": videos, "synthetic": False}


def _refused(exc: Exception) -> None:
    st.error("Refused - %s" % exc if isinstance(exc, H.HitterRefused) else
             "%s: %s" % (type(exc).__name__, exc))


def _fmt_t(s: float) -> str:
    return "%d:%06.3f" % (int(s // 60), s - 60 * int(s // 60))


# ------------------------------------------------------------------ the frame and its boxes
def _figure(rgb, w: int, h: int, shapes):
    """The frame as a background image in source-pixel coordinates (x right, y down, origin at
    the top-left corner) with an invisible point grid so a box drag reports its corners."""
    import plotly.graph_objects as go
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="PNG")
    uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    step = max(4, int(round(max(w, h) / 120.0)))
    xs = [x for _ in range(0, h + 1, step) for x in range(0, w + 1, step)]
    ys = [y for y in range(0, h + 1, step) for _ in range(0, w + 1, step)]
    fig = go.Figure(go.Scatter(x=xs, y=ys, mode="markers", hoverinfo="none",
                               marker={"size": 3, "opacity": 0},
                               selected={"marker": {"opacity": 0}},
                               unselected={"marker": {"opacity": 0}}, showlegend=False))
    fig.add_layout_image(source=uri, xref="x", yref="y", x=0, y=0, sizex=w, sizey=h,
                         xanchor="left", yanchor="top", sizing="stretch", layer="below")
    fig.update_xaxes(range=[0, w], showgrid=False, zeroline=False, constrain="domain")
    fig.update_yaxes(range=[h, 0], showgrid=False, zeroline=False, scaleanchor="x",
                     scaleratio=1, constrain="domain")
    fig.update_layout(dragmode="select", margin={"l": 0, "r": 0, "t": 0, "b": 0},
                      height=min(720, max(320, int(h * 900 / max(w, 1)))), shapes=shapes,
                      plot_bgcolor="black", selectdirection="any")
    return fig


def _rect(box, colour: str, label: str, dash: str = "solid"):
    x1, y1, x2, y2 = box
    return [{"type": "rect", "x0": x1, "y0": y1, "x1": x2, "y1": y2,
             "line": {"color": colour, "width": 2, "dash": dash},
             "label": {"text": label, "textposition": "top left",
                       "font": {"color": colour, "size": 12}}}]


def _clear(*keys) -> None:
    """Empty each input (its DEFAULTS value, written) and drop page-only scratch values."""
    ss = st.session_state
    for k in keys:
        if k in DEFAULTS:
            ss[k] = list(DEFAULTS[k]) if isinstance(DEFAULTS[k], list) else DEFAULTS[k]
        else:
            ss.pop(k, None)


def _new_chart() -> None:
    """The frame chart gets a new identity: the browser's old drag selection goes with it."""
    st.session_state["ht_gen"] = int(st.session_state.get("ht_gen", 0)) + 1


def _typed_box():
    v = [st.session_state.get(k) for k in BOX_KEYS]
    return [int(x) for x in v] if all(x is not None for x in v) else None


def _take_drag(event, w: int, h: int) -> None:
    """A new drag fills the four box fields. A drag that runs past the frame edge is cut at the
    edge and the page says so; nothing else changes what the person drew."""
    ss = st.session_state
    sel = (event or {}).get("selection") or {}
    boxes = sel.get("box") or []
    if not boxes:
        return
    b = boxes[-1]
    xs, ys = list(b.get("x") or []), list(b.get("y") or [])
    if len(xs) < 2 or len(ys) < 2:
        return
    sig = tuple(round(float(v), 2) for v in xs + ys)
    if sig == ss.get("ht_last_drag"):
        return
    ss["ht_last_drag"] = sig
    box, was_cut = H.box_from_drag(xs, ys, w, h)
    for k, v in zip(BOX_KEYS, box):
        ss[k] = v
    ss["ht_drag_box"] = box
    ss["ht_box_frame"] = ss["ht_frame"]
    ss["ht_drag_note"] = "cut at the frame edge" if was_cut else ""


def _frame_view(video, own_boxes, extra_shapes=()):
    """Frame navigation, the frame, and the box drag. Returns the frame index."""
    ss = st.session_state
    n, w, h = video.frame_count, video.meta["width"], video.meta["height"]
    ss["ht_frame"] = max(0, min(n - 1, int(ss.get("ht_frame", 0))))

    def move(d):
        ss["ht_frame"] = max(0, min(n - 1, int(ss["ht_frame"]) + d))
    cols = st.columns(6)
    for c, d in zip(cols, (-10, -1, 1, 10)):
        c.button("%+d" % d, key="ht_step_%d" % d, on_click=move, args=(d,))
    if n > 1:
        st.slider("Frame (0-based, container order)", 0, n - 1, key="ht_frame")
    f = int(ss["ht_frame"])
    if ss.get("ht_box_frame") is not None and ss["ht_box_frame"] != f:
        # a box belongs to the frame it was drawn on; a new chart, so coming back to that frame
        # does not bring the abandoned drag back
        _clear(*BOX_KEYS, *DRAG_KEYS)
        _new_chart()
    st.markdown("**Frame %d of %d · t = %s (%.6f s, the frame's own timestamp)**"
                % (f, n - 1, _fmt_t(video.time_of(f)), video.time_of(f)))
    shapes = []
    for b, colour, label in own_boxes(f):
        shapes += _rect(b, colour, label)
    shapes += list(extra_shapes)
    cur = _typed_box()
    if cur:
        shapes += _rect(cur, COLOURS["draft"], "your box", dash="dash")
    rgb = video.frame(f)[:, :, ::-1].copy()
    event = st.plotly_chart(_figure(rgb, w, h, shapes),
                            key="ht_plot_%d_%d" % (int(ss.get("ht_gen", 0)), f),
                            on_select="rerun", selection_mode=("box",),
                            config={"displaylogo": False, "scrollZoom": False,
                                    "modeBarButtonsToRemove": ["lasso2d", "autoScale2d"]})
    _take_drag(event, w, h)
    st.caption("Drag a rectangle on the frame around the player who hits the shuttle, or type "
               "the corners below. Coordinates are source-frame pixels [x1, y1, x2, y2], origin "
               "at the top-left corner, x to the right, y down (frame %d x %d)." % (w, h))
    bc = st.columns(4)
    for c, k, lab, mx in zip(bc, BOX_KEYS, ("x1", "y1", "x2", "y2"), (w, h, w, h)):
        c.number_input(lab, min_value=0, max_value=mx, step=1, key=k, value=None)
    cur = _typed_box()
    if cur:
        if ss.get("ht_box_frame") is None:
            ss["ht_box_frame"] = f
        probs = H.box_problems(cur, w, h)
        src = "drag" if cur == ss.get("ht_drag_box") else "typed"
        st.caption("Box %s (%s%s)%s" % (cur, src, ", " + ss["ht_drag_note"]
                                         if src == "drag" and ss.get("ht_drag_note") else "",
                                         " - " + ", ".join(probs) if probs else ""))
    return f


def _box_source():
    cur = _typed_box()
    return None if cur is None else ("HUMAN_DRAG" if cur == st.session_state.get(
        "ht_drag_box") else "HUMAN_TYPED")


def _reading_form(video, legend, form_key: str, submit_label: str):
    """The person's reading of the contact at the current frame. Returns the reading or None.
    Nothing is prefilled except, on a correction, the person's OWN earlier values."""
    ss = st.session_state
    slots = list(H.SLOTS) + [H.SLOT_UNKNOWN]
    desc = (legend or {}).get("slots") or {}
    with st.form(form_key, clear_on_submit=False):
        st.radio("Hitter", H.HITTER_OUTCOMES, key="ht_outcome", index=None,
                 format_func=lambda o: OUTCOME_TEXT[o], horizontal=True)
        st.selectbox("Player slot (this match's legend)", slots, key="ht_slot",
                     index=None,
                     format_func=lambda s: "%s - %s" % (s, desc.get(s, "")) if s in desc else
                     ("UNKNOWN / uncertain identity" if s == H.SLOT_UNKNOWN else s))
        c1, c2 = st.columns(2)
        c1.radio("Contact certainty", H.CERTAINTIES, key="ht_cc", index=None,
                 horizontal=True)
        c2.radio("Hitter certainty", H.CERTAINTIES, key="ht_hc", index=None,
                 horizontal=True)
        st.multiselect("Uncertainty reasons", H.REASONS, key="ht_reasons",
                       format_func=lambda r: H.REASON_TEXT[r])
        st.text_area("Note", key="ht_note", max_chars=H.MAX_NOTE)
        st.checkbox("UNSURE only: attach the box I drew (the person I think it may be)",
                    key="ht_attach")
        st.checkbox("I confirm the box covers the intended player at THIS contact frame",
                    key="ht_confirm")
        if not st.form_submit_button(submit_label, type="primary"):
            return None
    outcome = ss.get("ht_outcome")
    box = _typed_box()
    if outcome == H.NOT_VISIBLE or (outcome == H.UNSURE and not ss.get("ht_attach")):
        box = None
    return {"frame_index": int(ss["ht_frame"]), "hitter_outcome": outcome, "box": box,
            "box_source": _box_source() if box else None,
            "box_confirmed": bool(ss.get("ht_confirm")) if box else False,
            "player_slot": ss.get("ht_slot"), "contact_certainty": ss.get("ht_cc"),
            "hitter_certainty": ss.get("ht_hc"),
            "uncertainty_reasons": list(ss.get("ht_reasons") or []),
            "note": ss.get("ht_note") or ""}


def _reset_inputs() -> None:
    _clear(*BOX_KEYS, *FORM_KEYS, *DRAG_KEYS, "ht_edit")
    _new_chart()


def _load_own(rec) -> None:
    """On-click: load the person's OWN record into the inputs to correct it."""
    ss = st.session_state
    r = rec["reading"]
    _reset_inputs()
    ss["ht_edit"] = rec["annotation_id"]
    ss["ht_frame"] = r["frame_index"]
    if r["box"]:
        for k, v in zip(BOX_KEYS, r["box"]):
            ss[k] = v
        ss["ht_box_frame"] = r["frame_index"]
        if r["box_source"] == "HUMAN_DRAG":
            ss["ht_drag_box"] = list(r["box"])
    ss.update({"ht_outcome": r["hitter_outcome"], "ht_slot": r["player_slot"],
               "ht_cc": r["contact_certainty"], "ht_hc": r["hitter_certainty"],
               "ht_reasons": list(r["uncertainty_reasons"]), "ht_note": r["note"],
               "ht_attach": bool(r["box"]) and r["hitter_outcome"] == H.UNSURE,
               "ht_confirm": False})


# ------------------------------------------------------------------ the roles' views
def _legend_panel(svc, video, role):
    try:
        legend = svc.legend(video)
    except Exception as exc:                                          # noqa: BLE001
        _refused(exc)
        return None
    if legend:
        st.markdown("**Player slots for this match** (set by %s, %s)"
                    % (legend["set_by"], legend["set_at"]))
        st.table([{"slot": k, "who": v} for k, v in legend["slots"].items()])
    else:
        st.info("The match's player slots P1-P4 are not described yet. The adjudicator "
                "describes them (e.g. 'far court, left, red shirt') before any pass starts, so "
                "both passes use the same slots for the whole match.")
    if role == H.ADJUDICATOR and not legend:
        with st.form("ht_legend_form"):
            vals = {s: st.text_input("%s - who is this?" % s, key="ht_leg_%s" % s,
                                     max_chars=H.MAX_LEGEND) for s in H.SLOTS}
            st.caption("Describe people by court position and kit - never by name.")
            if st.form_submit_button("Set the slot legend"):
                try:
                    svc.set_legend(video, vals)
                    st.rerun()
                except Exception as exc:                              # noqa: BLE001
                    _refused(exc)
    return legend


def _pass_view(svc, video, role, legend):
    ss = st.session_state
    try:
        mine = svc.my_pass(video)
    except Exception as exc:                                          # noqa: BLE001
        _refused(exc)
        return
    st.subheader("Pass %s - %s" % (role, mine["status"]))
    st.caption("You see only your own pass. The other pass, any AI output, tracker id, "
               "dataset reference or attribution result is not loaded on this page.")
    own = [a for a in mine["annotations"] if a["status"] != H.WITHDRAWN]

    def own_boxes(f):
        return [(a["reading"]["box"], COLOURS["mine"], "yours: %s" % a["reading"]["player_slot"])
                for a in own if a["reading"]["frame_index"] == f and a["reading"]["box"]]
    left, right = st.columns([3, 2])
    with left:
        _frame_view(video, own_boxes)
    with right:
        editing = ss.get("ht_edit")
        if mine["status"] == H.SUBMITTED:
            st.success("This pass is submitted and final.")
        else:
            st.markdown("**%s**" % ("Correcting your annotation %s" % editing if editing else
                                    "New contact at this frame"))
            r = _reading_form(video, legend, "ht_reading_form",
                              "Save correction" if editing else "Save contact at this frame")
            if r is not None:
                try:
                    cur = next((a for a in own if a["annotation_id"] == editing), None)
                    svc.save_annotation(video, annotation_id=editing,
                                        expected_revision=cur["_revision"] if cur else None,
                                        timestamp_s=video.time_of(r["frame_index"]), **r)
                    ss["ht_flash"] = "Saved (frame %d)." % r["frame_index"]
                    ss["ht_reset"] = True
                    st.rerun()
                except Exception as exc:                              # noqa: BLE001
                    _refused(exc)
            if editing and st.button("Cancel correction", key="ht_cancel"):
                ss["ht_reset"] = True
                st.rerun()
    st.markdown("**Your contacts**")
    if not mine["annotations"]:
        st.caption("None yet.")
    for a in sorted(mine["annotations"], key=lambda a: a["reading"]["frame_index"]):
        r = a["reading"]
        c = st.columns([5, 1, 1])
        c[0].write("frame %d · %s · %s · slot %s · contact %s / hitter %s · %s%s · rev %d"
                   % (r["frame_index"], _fmt_t(a["timestamp_s"]), r["hitter_outcome"],
                      r["player_slot"], r["contact_certainty"], r["hitter_certainty"],
                      a["status"], (" · " + ", ".join(r["uncertainty_reasons"]))
                      if r["uncertainty_reasons"] else "", a["_revision"]))
        if a["status"] == H.DRAFT:
            c[1].button("Correct", key="ht_fix_%s" % a["annotation_id"], on_click=_load_own,
                        args=(a,))
            if c[2].button("Withdraw", key="ht_wd_%s" % a["annotation_id"]):
                ss["ht_withdraw"] = a["annotation_id"]
    if ss.get("ht_withdraw"):
        with st.form("ht_withdraw_form"):
            note = st.text_input("Why withdraw %s? (kept in the history)" % ss["ht_withdraw"])
            if st.form_submit_button("Withdraw"):
                try:
                    svc.withdraw_annotation(video, ss.pop("ht_withdraw"), note)
                    st.rerun()
                except Exception as exc:                              # noqa: BLE001
                    _refused(exc)
    if mine["status"] != H.SUBMITTED and own:
        st.divider()
        ok = st.checkbox("My pass is complete: every contact in this video is marked",
                         key="ht_submit_ok")
        if st.button("Submit pass %s (final)" % role, key="ht_submit", disabled=not ok):
            try:
                svc.submit_pass(video, ok)
                st.rerun()
            except Exception as exc:                                  # noqa: BLE001
                _refused(exc)


def _show_pass(label: str, rec, legend):
    if rec is None:
        st.markdown("**Pass %s:** no contact here" % label)
        return
    r = rec["reading"]
    desc = ((legend or {}).get("slots") or {}).get(r["player_slot"], "")
    st.markdown("**Pass %s** (%s): frame %d (%s) · %s · slot %s %s · box %s · contact %s / "
                "hitter %s · reasons: %s · note: %s"
                % (label, rec["annotator_id"], r["frame_index"], _fmt_t(rec["timestamp_s"]),
                   r["hitter_outcome"], r["player_slot"], ("(%s)" % desc) if desc else "",
                   r["box"], r["contact_certainty"], r["hitter_certainty"],
                   ", ".join(r["uncertainty_reasons"]) or "none", r["note"] or "-"))


def _adjudicator_view(svc, video, legend):
    ss = st.session_state
    try:
        cmp_ = svc.comparison(video)
    except H.HitterRefused as exc:
        st.info("Comparison not available yet - %s" % exc)
        return
    done = {a["item_key"]: a for a in svc.adjudications(video)}
    items = cmp_["items"]
    st.subheader("Adjudication - %d items, %d decided" % (len(items), len(done)))
    st.caption("Both passes are shown with the video; no model output is loaded. Nothing is "
               "resolved automatically: each item needs your decision and a rationale.")
    keys = [it["item_key"] for it in items]

    def fmt(k):
        it = items[keys.index(k)]
        return "frame %d · %s%s" % (it["frame_index"], ", ".join(it["disagreements"]) or
                                    "passes agree", " · %s" % done[k]["outcome"]
                                    if k in done else "")

    def go(k):
        ss["ht_frame"] = items[keys.index(k)]["frame_index"]
    k = st.selectbox("Item", keys, key="ht_item", format_func=fmt, index=None)
    if ss.get("ht_item_seen") != k:      # another item starts from an empty decision
        _clear(*ADJ_KEYS, *BOX_KEYS, *FORM_KEYS, *DRAG_KEYS)
        _new_chart()
        ss["ht_item_seen"] = k
    if k is None:
        return
    it = items[keys.index(k)]
    st.button("Go to this item's frame", key="ht_go", on_click=go, args=(k,))
    shapes = []
    for label, rec in (("A", it["pass_a"]), ("B", it["pass_b"])):
        if rec and rec["reading"]["box"]:
            shapes += _rect(rec["reading"]["box"], COLOURS[label], "pass %s (frame %d)" % (
                label, rec["reading"]["frame_index"]))
    if k in done and (done[k].get("final_reading") or {}).get("box"):
        shapes += _rect(done[k]["final_reading"]["box"], COLOURS["final"], "final")
    left, right = st.columns([3, 2])
    with left:
        _frame_view(video, lambda f: [], shapes)
    with right:
        _show_pass("A", it["pass_a"], legend)
        _show_pass("B", it["pass_b"], legend)
        st.markdown("**Disagreements:** %s · frame difference %s · box IoU %s"
                    % (", ".join(it["disagreements"]) or "none", it["frame_difference"],
                       it["box_iou"]))
        if k in done:
            d = done[k]
            st.info("Decided: %s by %s at %s - %s" % (d["outcome"], d["adjudicator_id"],
                                                      d["adjudicated_at"], d["rationale"]))
        outcome = st.radio("Decision", H.ADJ_OUTCOMES, key="ht_adj_outcome",
                           index=None)
        choose = st.radio("Whose reading stands (agreement, or a resolution by choice)",
                          ("none", "A", "B"), key="ht_adj_choose", horizontal=True)
        own = st.checkbox("RESOLVED with my own reading at the current frame (form below)",
                          key="ht_adj_own")
        final = None
        if own:
            final = _reading_form(video, legend, "ht_adj_form", "Use this as my reading")
            if final is None:
                final = ss.get("ht_adj_final")
            else:
                ss["ht_adj_final"] = final
            if final:
                st.caption("Your reading: frame %d, %s, slot %s, box %s"
                           % (final["frame_index"], final["hitter_outcome"],
                              final["player_slot"], final["box"]))
        rationale = st.text_area("Rationale (required)", key="ht_adj_rationale",
                                 max_chars=H.MAX_RATIONALE)
        if st.button("Record decision", key="ht_adj_go", type="primary"):
            try:
                svc.adjudicate(video, k, outcome, rationale,
                               choose=None if choose == "none" else choose,
                               final=final if own else None,
                               expected_revision=done[k]["_revision"] if k in done else None)
                ss["ht_item_seen"] = None       # the next run starts from an empty decision
                ss["ht_reset"] = True
                st.rerun()
            except Exception as exc:                                  # noqa: BLE001
                _refused(exc)


def _document_panel(svc, video, role, synthetic: bool):
    try:
        ready = svc.readiness(video)
    except Exception as exc:                                          # noqa: BLE001
        _refused(exc)
        return
    st.subheader("Evaluation readiness: %s" % ready["status"])
    st.caption("These labels are NOT evaluation data. This page cannot register anything for "
               "evaluation; that is the frozen protocol's own procedure, after every approval "
               "listed here exists.")
    for r in ready["reasons"]:
        st.write("- %s" % r)
    if role != H.ADJUDICATOR:
        return
    try:
        doc = svc.ground_truth_document(video)
    except H.HitterRefused as exc:
        st.caption("Ground-truth document: not available - %s" % exc)
        return
    st.download_button("Download the adjudicated labels (%s, evaluation_ready = false)"
                       % ("PRACTICE ONLY" if synthetic else "NOT READY"),
                       json.dumps(doc, indent=1, sort_keys=True).encode("utf-8"),
                       file_name="hitter_ground_truth_%s_NOT_READY.json"
                       % ("practice" if synthetic else video.sha256[:12]),
                       mime="application/json", key="ht_download")


def _history_panel(svc, video):
    try:
        rows = svc.history(video)
    except Exception as exc:                                          # noqa: BLE001
        _refused(exc)
        return
    st.caption("Append-only history you may see (a correction keeps the earlier values).")
    st.dataframe([{"seq": r["seq"], "at": r["at"], "actor": r["actor"], "action": r["action"],
                   "detail": json.dumps(r["detail"], sort_keys=True)[:400]}
                  for r in rows[-200:]], width="stretch", hide_index=True)


# ------------------------------------------------------------------ the page
def main() -> None:
    ss = st.session_state
    if ss.pop("ht_reset", False):
        _reset_inputs()
    with st.sidebar:
        st.header("Session")
        mode = st.radio("Data", (GT_MODE, PRACTICE_MODE), key="ht_mode", index=1)
        if mode == PRACTICE_MODE:
            st.error("**%s**" % PRACTICE_BANNER)
        actor = st.text_input("Your reviewer id (pseudonymous)", key="ht_actor").strip()
        st.caption("A typed id is NOT authenticated: it is a claim the project's permission "
                   "ledger authorizes. Every record says so, and no record can become "
                   "evaluation data while that is true. Demo: ann1 = pass A, ann2 = pass B, "
                   "adj1 = adjudicator.")
    # another identity, mode or video in the same browser session starts from empty inputs:
    # one person's unsaved box, form values or selection never reach the next person
    scope = (actor, mode, ss.get("ht_video_choice"), ss.get("ht_other_path"))
    if ss.get("ht_scope") != scope:
        _clear(*[k for k in list(ss.keys()) if str(k).startswith("ht_") and k not in KEEP],
               *DEFAULTS)
        _new_chart()
        ss["ht_scope"] = scope
    st.title("Blind hitter-box annotation")
    try:
        env = _environment(mode)
    except Exception as exc:                                          # noqa: BLE001
        _refused(exc)
        return
    if env["synthetic"]:
        st.warning("### %s\nGenerated footage, invented reviewers, and the demo's own rights "
                   "record (it clears this one synthetic video for annotation only). Practice "
                   "records go to `%s`, are marked PRACTICE_ONLY and can never become ground "
                   "truth." % (PRACTICE_BANNER, env["store"][0]))
    if ss.get("ht_flash"):
        st.success(ss.pop("ht_flash"))

    st.subheader("1. Video and rights")
    labels = [v["label"] for v in env["videos"]] + ([] if env["synthetic"] else [OTHER_FILE])
    choice = st.selectbox("Video", labels, key="ht_video_choice",
                          index=None)
    if choice is None:
        st.info("Choose a video.")
        return
    path = st.text_input("Path to a video file", key="ht_other_path").strip() \
        if choice == OTHER_FILE else env["videos"][labels.index(choice)]["path"]
    if not path or not os.path.isfile(path):
        st.info("Choose a video file.")
        return
    gkey = "%s|%s" % (env["purpose"], os.path.abspath(path))
    clicked = st.button("Check rights for this video", key="ht_check")
    if clicked:
        ss["ht_checked"] = gkey
    if ss.get("ht_checked") != gkey:
        st.caption("Checking reads the whole file to compute its sha256 and asks the project's "
                   "rights gate about these exact bytes for: %s. No frame is decoded before "
                   "the gate passes." % ", ".join(H.GT_USES if env["purpose"] == H.GROUND_TRUTH
                                                  else H.PRACTICE_USES))
        return
    try:
        # the button re-reads every byte; a page update uses the hash cached per size and
        # mtime (every save re-reads the bytes in hitter_truth before it writes)
        sha = R.fingerprint(path, fresh=clicked)
        g = env["gate"].check(sha, path, H.GT_USES if env["purpose"] == H.GROUND_TRUTH
                              else H.PRACTICE_USES)
        why = H.purpose_refusal(g, env["purpose"])
        if why:
            st.error("REFUSED before decoding: %s. No frame or metadata of this video has been "
                     "read. Nothing on this page can record an approval." % why)
            return
        video = _video(path, sha, env["purpose"], env["gate"])
    except Exception as exc:                                          # noqa: BLE001
        _refused(exc)
        return
    st.write("sha256 `%s` · cleared for: %s" % (sha, ", ".join(g["uses"])))
    if not actor:
        st.info("Enter your reviewer id.")
        return
    svc = H.HitterTruthService(_store(*env["store"]), env["gate"], actor, env["purpose"])
    try:
        role = svc.role(video)
    except Exception as exc:                                          # noqa: BLE001
        _refused(exc)
        return
    st.markdown("**You: %s** (%s)" % ({"A": "pass A annotator", "B": "pass B annotator",
                                         H.ADJUDICATOR: "adjudicator"}[role],
                                        H.IDENTITY_ASSURANCE))
    st.subheader("2. Player slots")
    legend = _legend_panel(svc, video, role)
    st.subheader("3. %s" % ("Annotate" if role in (H.PASS_A, H.PASS_B) else "Adjudicate"))
    if role in (H.PASS_A, H.PASS_B):
        if legend:
            _pass_view(svc, video, role, legend)
    else:
        _adjudicator_view(svc, video, legend)
    st.subheader("4. Readiness and history")
    _document_panel(svc, video, role, env["synthetic"])
    with st.expander("History"):
        _history_panel(svc, video)


# A single hidden page: the app never discovers or shows any other page.
st.set_page_config(page_title="Blind hitter-box annotation", layout="wide")
if hasattr(st, "navigation"):
    st.navigation([st.Page(main, title="Blind hitter-box annotation")],
                  position="hidden").run()
else:
    main()
