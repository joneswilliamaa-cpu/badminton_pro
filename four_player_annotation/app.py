"""
Four-player stroke annotation - the Streamlit UI. Launch from the repository root:

    .venv313\\Scripts\\streamlit.exe run four_player_annotation/app.py --server.port 8535

Every rule lives in annotation.py / rights.py / export.py; this file only displays and calls
them. It loads no model and imports no stroke-classification code.
"""
from __future__ import annotations

import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import streamlit as st                                                    # noqa: E402

from four_player_annotation import ai_outputs as AO                       # noqa: E402
from four_player_annotation import annotation as AN                       # noqa: E402
from four_player_annotation import authorization as AZ                    # noqa: E402
from four_player_annotation import blind as BL                            # noqa: E402
from four_player_annotation import demo as D                              # noqa: E402
from four_player_annotation import export as EX                           # noqa: E402
from four_player_annotation import guidance as GD                         # noqa: E402
from four_player_annotation import navigation as NV                       # noqa: E402
from four_player_annotation import overlays as OV                         # noqa: E402
from four_player_annotation import references as RF                       # noqa: E402
from four_player_annotation import rights as R                            # noqa: E402
from four_player_annotation import schema as SC                           # noqa: E402
from four_player_annotation import settings as S                          # noqa: E402
from four_player_annotation import store as ST                            # noqa: E402
from four_player_annotation import summary as SM                          # noqa: E402
from four_player_annotation import taxonomy as TX                         # noqa: E402
from four_player_annotation import video as V                             # noqa: E402

REAL_MODE, DEMO_MODE = "Project data (rights-gated)", "Synthetic demo — practice only"
PRACTICE_BANNER = "SYNTHETIC DEMO — PRACTICE ONLY"
OTHER_FILE = "Other file..."
OFFSETS = (-6, -3, 0, 3, 6)
PLAY_SECONDS = (0.5, 1.0, 2.0, 5.0)
PLAY_SPEEDS = (0.25, 0.5, 1.0)


# ------------------------------------------------------------------ cached resources
@st.cache_resource(show_spinner=False)
def _store(path: str, mode: str) -> ST.Store:
    return ST.Store(path, mode)


@st.cache_resource(show_spinner=False)
def _reference_index(demo_sha: str) -> RF.ReferenceIndex:
    """The datasets on disk as references (label files and project records only; no video is
    read), plus, in practice mode, the demo's synthetic example references."""
    extra = D.synthetic_references({"sha256": demo_sha}) if demo_sha else ()
    return RF.ReferenceIndex.load(extra=extra)


@st.cache_resource(show_spinner=False)
def _video(path: str, sha: str, _gate) -> V.Video:
    return V.Video(path, _gate, S.load()["frame_cache_size"])


@st.cache_resource(show_spinner=False)
def _analysis(jsonl: str, summary, mtime: int) -> AO.Analysis:
    return AO.Analysis(jsonl, summary)


@st.cache_resource(show_spinner="Building the synthetic demo world (outside the repository)...")
def _demo_world():
    return D.build()


def _err(exc: Exception) -> None:
    st.error("%s: %s" % (type(exc).__name__, exc))


# ------------------------------------------------------------------ the environment
def _environment(mode: str):
    cfg = S.load()
    tax = TX.load(cfg["draft_taxonomy_path"], cfg["owner_taxonomy_path"])
    if mode == DEMO_MODE:
        w = _demo_world()
        return {"cfg": cfg, "tax": tax, "gate": D.gate_for(w),
                "store_args": (w["store_path"], ST.SYNTHETIC), "export_root": w["export_root"],
                "videos": [{"label": "synthetic_demo.mp4 (SYNTHETIC)", "path": w["video_path"]}],
                "analyses": AO.find_analyses(w["analysis_dir"]), "synthetic": True}
    gate = R.RightsGate(None, cfg["owner_candidates_path"], cfg["uploads_dir"])
    analyses = AO.find_analyses(cfg["analysis_dir"]) if os.path.isdir(cfg["analysis_dir"]) \
        else []
    videos, seen = [], set()
    for a in analyses:
        if a["video_exists"] and os.path.abspath(a["video_path"]) not in seen:
            seen.add(os.path.abspath(a["video_path"]))
            videos.append({"label": "video of analysis %s" % a["session"],
                           "path": a["video_path"]})
    if os.path.isdir(cfg["uploads_dir"]):
        for n in sorted(os.listdir(cfg["uploads_dir"])):
            p = os.path.join(cfg["uploads_dir"], n)
            if os.path.isfile(p) and n.lower().endswith((".mp4", ".mov", ".avi", ".mkv",
                                                         ".m4v")) and \
                    os.path.abspath(p) not in seen:
                seen.add(os.path.abspath(p))
                videos.append({"label": "upload %s" % n[:24], "path": p})
    return {"cfg": cfg, "tax": tax, "gate": gate,
            "store_args": (cfg["store_path"], ST.REAL), "export_root": cfg["export_root"],
            "videos": videos, "analyses": analyses, "synthetic": False}


# ------------------------------------------------------------------ the page
def main() -> None:
    ss = st.session_state
    ss.setdefault("frame", 0)
    ss.setdefault("gates", {})

    with st.sidebar:
        st.header("Session")
        mode = st.radio("Data", (REAL_MODE, DEMO_MODE), key="mode",
                        help="Practice on the generated demo video while real footage is not "
                             "cleared. The demo opens ONLY its own synthetic video, keeps its "
                             "records in a separate demo-only store outside the repository, "
                             "and is never training data. Choosing it changes no rights record.")
        if mode == DEMO_MODE:
            st.error("**%s**" % PRACTICE_BANNER)
        actor = st.text_input("Your reviewer id (pseudonymous)", key="actor").strip()
        st.caption("A typed id is only a claim: what it may do is decided by the project's "
                   "permission ledger. In the demo: ann1 / ann2 annotate, adj1 reviews.")
        st.divider()
        st.slider("Frame step (frames)", 1, 30, 5, key="step")
        show_ai = st.toggle("Show AI outputs", value=True, key="show_ai",
                            help="Off = blind mode: no AI overlays or suggestions. Each event "
                                 "records whether AI outputs were visible while it was edited.")
        st.checkbox("Boxes and track ids", value=True, key="ov_boxes", disabled=not show_ai)
        st.checkbox("Pose", value=True, key="ov_pose", disabled=not show_ai)
        st.checkbox("Shuttle", value=True, key="ov_shuttle", disabled=not show_ai)

    st.title("Four-player stroke annotation")
    try:
        env = _environment(mode)
    except Exception as exc:                                          # noqa: BLE001
        _err(exc)
        return
    tax = env["tax"]
    if env["synthetic"]:
        st.warning("### %s\nGenerated footage (no real person), invented reviewers and a "
                   "temporary rights record that clears this one demo video only. Practice "
                   "records go to a separate demo-only store (`%s`), are marked synthetic, and "
                   "are never annotation data or training data. The demo's AI contact "
                   "candidates are synthetic examples, not ground truth."
                   % (PRACTICE_BANNER, env["store_args"][0]))
    if tax["status"] != TX.APPROVED:
        st.info("Taxonomy **%s** (%s) is a DRAFT, not owner-approved (%s). Labels can be "
                "recorded for interface use, but every export is training-ineligible."
                % (tax["id"], tax["version"], ", ".join(tax["not_approved_because"])))

    # ---- video and rights
    st.subheader("1. Video and rights")
    if not env["videos"]:
        st.warning("No video found among the stored analyses or uploads. Use 'Other file'.")
    # the demo offers its own video only: no other file can be opened in practice mode
    labels = [v["label"] for v in env["videos"]] + ([] if env["synthetic"] else [OTHER_FILE])
    choice = st.selectbox("Video", labels, key="video_choice")
    if choice == OTHER_FILE:
        path = st.text_input("Path to a video file", key="other_path").strip()
    else:
        path = env["videos"][labels.index(choice)]["path"]
    if not path or not os.path.isfile(path):
        st.info("Choose a video file.")
        return
    gkey = (mode, os.path.abspath(path))
    clicked = st.button("Check rights for this video", key="check_rights")
    if clicked or gkey in ss["gates"]:
        try:
            # an explicit check re-reads every byte; a page update uses the cached hash, which
            # is recomputed whenever the file's size or modification time changes
            sha = R.fingerprint(path, fresh=clicked)
            gate = env["gate"].check(sha, path, R.ANNOTATION_USES)
            ss["gates"][gkey] = True
        except Exception as exc:                                      # noqa: BLE001
            _err(exc)
            return
    else:
        st.caption("Checking reads the whole file to compute its sha256 - the key every rights "
                   "record uses. No frame is decoded before the gate passes.")
        return
    st.write("Fingerprint (sha256 of the file's bytes): `%s`  ·  video ref `%s`"
             % (sha, SC.video_ref(sha)))
    st.caption("Evaluated at %s from the records on disk, for: %s. The gate runs again on every "
               "page update and before every action, so a withdrawn, expired or invalidated "
               "authorization takes effect at once. Pressing the button also re-reads the "
               "file's bytes." % (time.strftime("%H:%M:%S"), ", ".join(gate["uses"])))
    if gate["verdict"] != R.PASS:
        st.error("Annotation of this video is REFUSED by the project's rights gate (%s). No "
                 "frame has been decoded. Nothing on this page can record an approval: the "
                 "people named in the checklist below record them, through the project's own "
                 "procedures." % gate["verdict"])
        _authorization_panel(gate, path)
        if not env["synthetic"]:
            st.info("To practise annotating while this video is not cleared, choose **%s** "
                    "under *Data* in the sidebar. It opens only the generated demo video and "
                    "changes nothing about this video's rights." % DEMO_MODE)
        return
    roles = env["gate"].roles(actor, gate)
    st.success("Rights gate: PASS for annotation. (Training is a separate question, checked "
               "at export.)")
    if st.toggle("Show the authorization checklist", value=False, key="show_authz"):
        _authorization_panel(gate, path)
    rc1, rc2 = st.columns(2)
    rc1.write("**%s** may annotate: %s" % (actor or "(no id)", "yes" if roles["annotate"]
                                           else "no - " + ", ".join(roles["why_not_annotate"])))
    rc2.write("**%s** may review: %s" % (actor or "(no id)", "yes" if roles["review"]
                                         else "no - " + ", ".join(roles["why_not_review"])))

    try:
        video = _video(path, sha, gate)
    except Exception as exc:                                          # noqa: BLE001
        _err(exc)
        return
    meta = video.meta
    st.write("Frames **%s** · fps **%s** · duration **%s s** · %s×%s · timing %s"
             % (meta["frame_count"], meta["fps"], meta["duration_s"], meta["width"],
                meta["height"], meta["timing_class"]))

    # ---- AI outputs
    an = None
    matches = [a for a in env["analyses"] if a["video_path"] and
               os.path.abspath(a["video_path"]) == os.path.abspath(path)]
    opts = ["(none)"] + [a["session"] for a in env["analyses"]]
    default = opts.index(matches[0]["session"]) if matches else 0
    pick = st.selectbox("AI outputs (read-only)", opts, index=default, key="analysis_pick")
    if pick != "(none)":
        a = next(x for x in env["analyses"] if x["session"] == pick)
        try:
            an = _analysis(a["jsonl"], a["summary"], int(os.stat(a["jsonl"]).st_mtime_ns))
            al = an.alignment(video, sha)
            (st.success if al["status"] == "ALIGNED" else st.warning)(
                "AI outputs: %s (%s). %s" % (al["status"], al["binding"],
                                             "; ".join(al["reasons"]) or "frames line up"))
            if an.problems:
                st.warning("AI records with problems (left out, not repaired): %s"
                           % dict(an.problems))
        except Exception as exc:                                      # noqa: BLE001
            _err(exc)
            an = None
    else:
        st.info("No AI outputs selected: create events by hand, frame by frame.")

    # the store is opened (and, the first time, created) only once a video has passed the gate
    store = _store(*env["store_args"])
    env["store"] = store
    ctx = AN.VideoContext(sha256=sha, path=path, gate=gate, frame_count=video.frame_count,
                          fps=meta["fps"], time_of=video.time_of)
    try:
        gdn = GD.load(tax)                  # draft labelling guidance (None for another taxonomy)
    except (OSError, ValueError) as exc:
        _err(exc)
        return
    svc = AN.AnnotationService(store, tax, env["gate"], actor,
                               env["cfg"]["duplicate_tolerance_frames_at_30fps"], guidance=gdn)
    tabs = st.tabs(["Annotate", "Review", "Blind two-pass", "Review summary", "Export",
                    "History"])
    with tabs[0]:
        _guidance_panel(gdn)
        _annotate_tab(ss, video, an, store, ctx, svc, tax, show_ai, roles)
    with tabs[1]:
        _review_tab(ss, video, an, store, ctx, svc, roles)
    with tabs[2]:
        _blind_tab(video, an, store, ctx, env, tax, gdn, actor, roles, show_ai)
    with tabs[3]:
        _summary_tab(store, tax, ctx)
    with tabs[4]:
        _export_tab(env, store, tax, actor, sha, path)
    with tabs[5]:
        _history_tab(ss, store)


# ------------------------------------------------------------------ authorization
def _authorization_panel(gate, path: str) -> None:
    """The read-only checklist (authorization.py): what exists, what is missing, and who must
    supply or approve it. Nothing on it records, approves or submits anything."""
    try:
        size = os.path.getsize(path)
    except OSError:
        size = None
    st.markdown("#### Source and fingerprint")
    st.dataframe([{"fact": k, "value": "" if v is None else str(v)}
                  for k, v in AZ.source_facts(gate, size).items()],
                 width="stretch", hide_index=True)
    st.markdown("#### Authorization checklist")
    st.caption("Read-only. Every status comes from the project's records through the rights "
               "gate. APPROVED appears only where the gate itself passed the check; nothing on "
               "this page can record, approve or submit anything.")
    rows = AZ.checklist(gate)
    st.dataframe([{"requirement": r["item"], "gate": r["gate_status"],
                   "state": r["state"] or "-", "what is missing": r["missing"],
                   "who must supply or approve it": r["role"], "gate reason": r["reason"]}
                  for r in rows],
                 width="stretch", hide_index=True)
    open_items = [r for r in rows if r["gate_status"] not in (R.PASS, R.NA)]
    if open_items:
        with st.expander("How each open item is recorded - the project's existing procedures "
                         "(%d)" % len(open_items)):
            for r in open_items:
                st.markdown("**%s** - %s\n\n- Who: %s\n- Record: `%s`\n- How: %s"
                            % (r["item"], r["state"] or r["gate_status"], r["role"],
                               r["record"], r["how"]))
                if r["command"]:
                    st.code(r["command"], language="bash")
            st.caption("Each command is run on the project host, with --confirm, by the person "
                       "named; it refuses anyone the permission ledger does not authorise. "
                       "This app runs none of them: it has no login, so a typed id here is "
                       "only a claim and can never approve anything.")
    st.caption("Storage location and retention: no project record holds them yet (the rights "
               "declaration has no such fields), so they cannot be confirmed here. Adding them "
               "is an owner decision.")


# ------------------------------------------------------------------ blind two-pass
def _reading_inputs(k: str, r, tax):
    """The reading widgets (inside a form). Returns (reading, error or None)."""
    hu, su = r.get("hitter_uncertainty") or {}, r.get("stroke_uncertainty") or {}
    hitter = st.radio("Hitter (match-local slot, chosen by you)", SC.HITTER_VALUES,
                      index=SC.HITTER_VALUES.index(r["hitter"]), horizontal=True,
                      key=k + "hitter")
    h_opts = ["(none)"] + list(SC.HITTER_UNCERTAINTY_REASONS)
    h_reason = st.selectbox("Why the hitter is not identified (required for UNKNOWN)", h_opts,
                            index=h_opts.index(hu["reason"]) if hu else 0, key=k + "h_reason")
    h_cands = st.multiselect("Possible hitters (evidence only, never the hitter)", SC.SLOTS,
                             default=hu.get("candidates", []), key=k + "h_cands")
    h_note = st.text_input("Hitter evidence note", hu.get("note", ""), key=k + "h_note")
    sst = st.radio("Stroke", SC.STROKE_STATUSES,
                   index=SC.STROKE_STATUSES.index(r["stroke_status"]), horizontal=True,
                   key=k + "sstat")
    lab = st.selectbox("Stroke label (%s)" % tax["status"], tax["labels"],
                       index=tax["labels"].index(r["stroke_label"])
                       if r["stroke_label"] in tax["labels"] else None,
                       placeholder="choose a label", key=k + "label")
    s_opts = ["(none)"] + list(SC.STROKE_UNCERTAINTY_REASONS)
    s_reason = st.selectbox("Why the stroke is not labelled, or why it needs taxonomy review",
                            s_opts, index=s_opts.index(su["reason"]) if su else 0,
                            key=k + "s_reason")
    s_cands = st.multiselect("Draft labels it might be (evidence only, never a label)",
                             tax["labels"], default=[c for c in su.get("candidates", [])
                                                     if c in tax["labels"]], key=k + "s_cands")
    s_note = st.text_input("Stroke evidence note", su.get("note", ""), key=k + "s_note")
    note = st.text_area("Note", r.get("note", ""), key=k + "note")
    h_reason = None if h_reason == "(none)" else h_reason
    s_reason = None if s_reason == "(none)" else s_reason
    err = None
    if (not h_reason and (h_cands or h_note.strip())) or \
            (not s_reason and (s_cands or s_note.strip())):
        err = ("Choose a reason for the hitter or stroke evidence you entered (or clear it). "
               "Nothing was saved.")
    return ({"hitter": hitter,
             "hitter_uncertainty": SC.uncertainty(h_reason, h_cands, h_note.strip()),
             "stroke_status": sst, "stroke_label": lab if sst == SC.LABELLED else None,
             "stroke_uncertainty": SC.uncertainty(s_reason, s_cands, s_note.strip()),
             "note": note}, err)


def _blind_tab(video, an, store, ctx, env, tax, gdn, actor, roles, show_ai) -> None:
    st.caption("Two independent passes on the same sample, then adjudication. " +
               BL.AGREEMENT_NOTE + " Blindness is enforced for the identity the permission "
               "ledger recognises; the app has no login, so a typed id is still a claim.")
    bsvc = BL.BlindReviewService(store, tax, env["gate"], actor, guidance=gdn)
    if roles["review"]:
        _blind_adjudicator(bsvc, store, ctx, video, an, tax, show_ai)
        return
    try:
        n = bsvc.pass_of(ctx)
    except BL.BlindRefused as exc:
        st.info("You are neither a pass annotator nor the adjudicator of this video: %s" % exc)
        return
    _blind_annotator(bsvc, ctx, video, an, tax, n, show_ai)


def _blind_annotator(bsvc, ctx, video, an, tax, n, show_ai) -> None:
    st.markdown("**You annotate pass %d.** You see only your own readings: the other pass and "
                "any adjudication are never shown to you." % n)
    samples = bsvc.samples(ctx)
    if not samples:
        st.caption("No blind sample for this video yet (the adjudicator creates one).")
        return
    sid = st.selectbox("Blind sample", [s["sample_id"] for s in samples], key="bl_ann_sample")
    items = bsvc.my_pass(ctx, sid)["items"]
    names = ["%s · frame %d · %s" % (it["item_id"], it["contact_frame"],
                                      (it["own_record"] or {}).get("status", "NOT STARTED"))
             for it in items]
    pick = st.selectbox("Item", list(range(len(items))), format_func=lambda i: names[i],
                        key="bl_ann_item")
    it = items[pick]
    st.image(_image(video, an, it["contact_frame"], show_ai, None, contact=True)[0],
             caption="contact frame %d" % it["contact_frame"], width="stretch")
    own = it["own_record"]
    if own and own.get("status") == "TAKEN_BY_ANOTHER_ANNOTATOR":
        st.warning("Another annotator holds pass %d for this item." % n)
        return
    if own and own["status"] == BL.SUBMITTED:
        st.success("Your pass %d for this item is submitted (final)." % n)
        st.json(own["reading"])
        return
    r = (own or {}).get("reading") or BL.empty_reading()
    rev = (own or {}).get("_revision")
    k = "bp_%s_%s_%s_" % (sid, it["item_id"], rev)
    with st.form(k + "form"):
        reading, err = _reading_inputs(k, r, tax)
        conf = st.checkbox("I confirm the hitter and the stroke shown above", key=k + "conf")
        c1, c2 = st.columns(2)
        save = c1.form_submit_button("Save draft", key=k + "save")
        sub = c2.form_submit_button("Submit pass %d (final)" % n, key=k + "submit")
    if save or sub:
        if err:
            st.error(err)
            return
        try:
            bsvc.save_pass(ctx, sid, it["item_id"], reading, expected_revision=rev, submit=sub,
                           confirm=conf, ai_shown=show_ai)
            st.rerun()
        except (BL.BlindRefused, ST.StoreError) as exc:
            _err(exc)


def _blind_adjudicator(bsvc, store, ctx, video, an, tax, show_ai) -> None:
    st.markdown("**You coordinate and adjudicate this video's blind review.** Readings appear "
                "only once both passes of an item are submitted; outcomes never change them.")
    taken = BL.events_in_samples(store, ctx.sha256)
    free = {e["event_id"]: e for e in store.events(ctx.sha256)
            if e["status"] != SC.REJECTED and e["hitter"] == SC.HITTER_UNRESOLVED and
            e["stroke_status"] == SC.UNRESOLVED and not e.get("hitter_uncertainty") and
            not e.get("stroke_uncertainty") and e["event_id"] not in taken}
    with st.expander("Create a blind sample (unlabelled contacts only)"):
        chosen = st.multiselect("Contacts for the sample", list(free),
                                format_func=lambda i: "frame %d · %s" % (
                                    free[i]["contact_frame"], i), key="bl_new_sample")
        if st.button("Create sample", key="bl_create", disabled=not chosen):
            try:
                bsvc.create_sample(ctx, chosen)
                st.rerun()
            except (BL.BlindRefused, ST.StoreError) as exc:
                _err(exc)
    samples = bsvc.samples(ctx)
    if samples:
        sid = st.selectbox("Blind sample", [s["sample_id"] for s in samples],
                           key="bl_adj_sample")
        rows = bsvc.compare(ctx, sid)["items"]
        names = ["%s · frame %d · passes submitted %s · %s" % (
            r["item_id"], r["contact_frame"], r["passes_submitted"] or "none",
            (r["adjudication"] or {}).get("outcome", "not adjudicated")) for r in rows]
        pick = st.selectbox("Item", list(range(len(rows))), format_func=lambda i: names[i],
                            key="bl_adj_item")
        _blind_adjudicate_item(bsvc, ctx, video, an, tax, sid, rows[pick], show_ai)
    else:
        st.caption("No blind sample for this video yet.")
    _blind_summary_view(bsvc.summary(ctx))


def _blind_adjudicate_item(bsvc, ctx, video, an, tax, sid, row, show_ai) -> None:
    missing = [n for n in BL.PASSES if n not in row["passes_submitted"]]
    if missing:
        st.info("Waiting for pass %s. Readings are shown only when both passes are submitted."
                % " and ".join(str(n) for n in missing))
        return
    st.image(_image(video, an, row["contact_frame"], show_ai, None, contact=True)[0],
             caption="contact frame %d" % row["contact_frame"], width="stretch")
    c1, c2 = st.columns(2)
    for col, n in ((c1, 1), (c2, 2)):
        p = row["pass_%d" % n]
        col.markdown("**Pass %d** (%s)" % (n, p["annotator_id"]))
        col.json(p["reading"])
    st.write("Hitter agrees: **%s** · stroke agrees: **%s** (agreement is not correctness)"
             % (row["hitter_agrees"], row["stroke_agrees"]))
    adj = row["adjudication"]
    if adj:
        st.json({k: adj[k] for k in ("outcome", "rationale", "final_reading", "reviewer_id",
                                     "adjudicated_at")})
    k = "adj_%s_%s_%s_" % (sid, row["item_id"], (adj or {}).get("_revision"))
    with st.form(k + "form"):
        outcome = st.radio("Outcome", BL.OUTCOMES, key=k + "outcome")
        rationale = st.text_area("Rationale (required)", key=k + "rationale")
        st.caption("For RESOLVED only: your adjudicated reading. Both passes stay as submitted.")
        reading, err = _reading_inputs(k + "fr_", BL.empty_reading(), tax)
        go = st.form_submit_button("Record adjudication", key=k + "go")
    if go:
        if outcome == "RESOLVED" and err:
            st.error(err)
            return
        try:
            bsvc.adjudicate(ctx, sid, row["item_id"], outcome, rationale,
                            final_reading=reading if outcome == "RESOLVED" else None,
                            expected_revision=(adj or {}).get("_revision"))
            st.rerun()
        except (BL.BlindRefused, ST.StoreError) as exc:
            _err(exc)


def _blind_summary_view(sm) -> None:
    st.markdown("**Agreement summary** (%s; %s)" % (sm["scope"], sm["population"]))
    if sm["scope"] == BL.PRACTICE_SCOPE:
        st.warning("%s: practice counts, not evidence of class frequency, real-world agreement "
                   "or model performance." % PRACTICE_BANNER)
    st.caption(sm["agreement_note"])

    def row(name, m):
        if isinstance(m, dict) and "denominator" in m:
            return {"metric": name, "value": str(m["value"]),
                    "numerator": "" if m["numerator"] is None else str(m["numerator"]),
                    "denominator": str(m["denominator"])}
        return {"metric": name, "value": str(m), "numerator": "", "denominator": ""}

    rows = [row("events assigned to both passes", sm["events_assigned_to_both_passes"]),
            row("both passes submitted", sm["events_with_both_passes_submitted"]),
            row("stroke label matching", sm["stroke_label_agreement"]["matching"]),
            row("stroke label differing", sm["stroke_label_agreement"]["differing"]),
            row("hitter matching", sm["hitter_identity_agreement"]["matching"]),
            row("hitter differing", sm["hitter_identity_agreement"]["differing"])]
    rows += [row("agreement on %s (both / either chose it)" % lab, m)
             for lab, m in sm["per_class_stroke_agreement"].items()]
    for p, d in sm["unknown_among_submitted"].items():
        rows += [row("%s: stroke UNKNOWN" % p, d["stroke"]), row("%s: hitter UNKNOWN" % p,
                                                                d["hitter"])]
    rows += [row("%s: unsubmitted drafts" % p, m) for p, m in sm["unresolved_drafts"].items()]
    rows += [row("definition unclear", sm["definition_unclear"]),
             row("awaiting adjudication (disagreeing)", sm["awaiting_adjudication"]["disagreeing"]),
             row("awaiting adjudication (all)", sm["awaiting_adjudication"]["all"]),
             row("finalized evaluation labels", sm["finalized_evaluation_labels"])]
    st.dataframe(rows, width="stretch", hide_index=True)
    st.markdown("**Excluded from evaluation**: %s" % sm["excluded_from_evaluation"])


def _guidance_panel(gdn) -> None:
    if gdn is None:
        st.caption("No draft labelling guidance applies to this taxonomy.")
        return
    with st.expander("Draft labelling guidance (%s): provisional, NOT approved definitions"
                     % gdn["ref"]):
        st.caption(gdn["note"])
        st.markdown("\n".join("- **%s**: %s" % (k, v) for k, v in gdn["labels"].items()))
        st.markdown("**Rules**\n" + "\n".join("- %s" % r for r in gdn["general_rules"]))
        st.markdown("**Push / rush (%s)**: %s" % (gdn["push_rush"].get("status"),
                                                  gdn["push_rush"]["rule"]))
        if gdn["overlaps_for_review"]:
            st.markdown("**Overlaps the owner will review**\n" + "\n".join(
                "- %s: %s" % (" vs ".join(o["between"]), o["question"])
                for o in gdn["overlaps_for_review"]))


def _clamp(ss, n: int) -> None:
    ss["frame"] = max(0, min(n - 1, int(ss.get("frame", 0))))


def _goto(frame: int) -> None:
    st.session_state["frame"] = int(frame)


def _position() -> int:
    """The current frame, for a callback. A click that interrupts a playback reaches a run in
    which the browser still holds the pre-playback frame, so the frame reached wins."""
    ss = st.session_state
    return int(ss["play_pos"] if ss.get("play_pos") is not None else ss.get("frame", 0))


def _move(delta: int, n: int) -> None:
    st.session_state["frame"] = max(0, min(n - 1, _position() + delta))


def _from_timeline() -> None:
    st.session_state["frame"] = int(st.session_state["timeline"])


def _request_play(start: int, count: int, speed: float, fps) -> None:
    """Callback: the next run plays `count` frames from `start` before any widget exists."""
    st.session_state["play_request"] = {"start": int(start), "count": int(count),
                                        "delay": 1.0 / ((fps or 30.0) * float(speed))}


def _pause() -> None:
    st.session_state["frame"] = _position()


def _play(ss, video, an, show_ai, slot_map, holder, n: int) -> None:
    """Plays a requested stretch into `holder`, one frame at a time. Pause keeps the frame
    reached; a playback that runs to its end leaves the position on its last frame."""
    req = ss.pop("play_request", None)
    if not req:
        return
    for g in NV.play_frames(req["start"], n, req["count"]):
        ss["frame"] = ss["play_pos"] = g
        holder.image(_image(video, an, g, show_ai, slot_map)[0], width="stretch",
                     caption="Playing · frame %d · %s" % (g, NV.fmt_time(video.time_of(g))))
        time.sleep(req["delay"])
    ss.pop("play_pos", None)


def _goto_candidate(rows, direction: int) -> None:
    ss = st.session_state
    g = NV.step_candidate(rows, _position(), direction)
    if g is not None:
        ss["frame"] = g
        ss["cand_sel"] = next(r["source_ref"] for r in rows if r["frame"] == g)


def _candidate_selected(rows) -> None:
    ss = st.session_state
    r = next((r for r in rows if r["source_ref"] == ss.get("cand_sel")), None)
    if r is not None:
        ss["frame"] = r["frame"]


def _image(video, an, frame: int, show_ai: bool, slot_map, contact: bool = False):
    img = video.frame(frame)
    rec = an.record(frame) if (an is not None and show_ai) else None
    if show_ai and rec is not None:
        img = OV.draw(img, rec, boxes=st.session_state.get("ov_boxes", True),
                      pose=st.session_state.get("ov_pose", True),
                      shuttle=st.session_state.get("ov_shuttle", True),
                      slot_of_track=AN.slot_of_track(slot_map, frame), contact_marker=contact)
    elif contact:
        img = OV.draw(img, None, contact_marker=True)
    return OV.to_rgb(img), rec


def _annotate_tab(ss, video, an, store, ctx, svc, tax, show_ai, roles):
    n = video.frame_count
    _clamp(ss, n)
    ss.pop("play_pos", None)         # the callbacks have already used it (they run first)
    step = int(ss.get("step", 5))
    slot_map = (store.setting(ctx.sha256, "slot_map") or {}).get("value")
    # candidates come from the AI outputs, so blind mode (AI outputs off) shows none
    cands = []
    if an is not None and show_ai:
        cands = list(an.candidates)
        if ss.get("cand_heuristic"):
            cands += NV.shuttle_turn_candidates(an)
    events = store.events(ctx.sha256)
    rows = NV.candidate_rows(cands, events, video.time_of, svc._tolerance(ctx))
    left, right = st.columns([3, 2])
    with left:
        holder = st.empty()
        _play(ss, video, an, show_ai, slot_map, holder, n)
        f = int(ss["frame"])
        img, rec = _image(video, an, f, show_ai, slot_map)
        holder.image(img, width="stretch")
        st.write("Frame **%d** of %d · time **%s** of %s (container timestamps)"
                 % (f, n - 1, NV.fmt_time(video.time_of(f)), NV.fmt_time(video.time_of(n - 1))))
        st.image(NV.timeline_image(n, f, [r["frame"] for r in rows],
                                   [e["contact_frame"] for e in events]), width="stretch")
        st.caption("Timeline: orange = candidate moment (UNCONFIRMED) · blue = event · "
                   "red = this frame")
        ss["timeline"] = f
        st.slider("Timeline (drag to scrub)", 0, n - 1, key="timeline", on_change=_from_timeline)
        p = st.columns(3)
        p[0].number_input("Frame", 0, n - 1, key="frame")
        secs = p[1].selectbox("Play length (s)", PLAY_SECONDS, index=1, key="play_len")
        speed = p[2].selectbox("Play speed", PLAY_SPEEDS, index=2, key="play_speed",
                               format_func=lambda s: "%gx" % s)
        count = max(1, int(round(secs * (ctx.fps or 30.0))))
        c = st.columns(6)
        c[0].button("⏮ -%d" % step, key="back_n", on_click=_move, args=(-step, n))
        c[1].button("◀ -1", key="back_1", on_click=_move, args=(-1, n))
        c[2].button("▶ Play", key="play", on_click=_request_play,
                    args=(f + 1, count, speed, ctx.fps), disabled=f >= n - 1)
        c[3].button("⏸ Pause", key="pause", on_click=_pause)
        c[4].button("+1 ▶", key="fwd_1", on_click=_move, args=(1, n))
        c[5].button("+%d ⏭" % step, key="fwd_n", on_click=_move, args=(step, n))
        st.caption("Play shows the next %d frames from here at about %gx (the browser may draw "
                   "them more slowly) and stops on the last one. Pause stops on the frame "
                   "reached; the step and candidate buttons also continue from it."
                   % (count, speed))
        if show_ai and an is not None:
            if rec is None:
                st.caption("No AI record for this frame.")
            else:
                miss = []
                if not rec["players"]:
                    miss.append("no players")
                miss += ["T%s: no pose" % p["track_id"] for p in rec["players"]
                         if not p["keypoints"]]
                if rec["shuttle"] is None:
                    miss.append("no shuttle detection")
                st.caption("Missing at this frame: " + (", ".join(miss) or "nothing"))
            warns = an.window_warnings(f - 15, f + 15)
            if warns:
                with st.expander("Warnings for frames %d-%d (%d)" % (max(0, f - 15),
                                                                      min(n - 1, f + 15),
                                                                      len(warns))):
                    st.write(warns)
        with st.expander("Frames around this one"):
            cols = st.columns(len(OFFSETS))
            for col, d in zip(cols, OFFSETS):
                g = f + d
                if 0 <= g < n:
                    col.image(_image(video, an, g, show_ai, slot_map, contact=(d == 0))[0],
                              caption="%+d (%d)" % (d, g), width="stretch")
        # Off by default: st.video reads the WHOLE file into memory on every page update (an
        # expander runs its body even when collapsed), which on a match video makes every
        # frame step re-read hundreds of megabytes.
        if st.toggle("Show the native player (play / pause / seek)", value=False,
                     key="native_player"):
            st.video(ctx.path, start_time=int(video.time_of(f)))
            st.caption("The native player cannot show overlays or report its position; use "
                       "the frame controls above to annotate. While it is shown, every page "
                       "update reads the whole video file: turn it off to step frames.")
        _candidate_panel(ss, video, an, ctx, svc, show_ai, roles, cands, rows, slot_map, n)
        _reference_panel(ss, video, an, ctx, svc, tax, show_ai, roles, slot_map, n,
                         _reference_index(ctx.sha256 if svc.synthetic else ""))
    with right:
        _events_panel(ss, store, ctx, svc, tax, an, show_ai, roles, f)
        _slot_panel(store, ctx, svc, an, f)


def _candidate_panel(ss, video, an, ctx, svc, show_ai, roles, cands, rows, slot_map, n):
    """Candidate contact moments for a person to inspect. Showing them creates nothing; only
    the button below creates an event, and that event names no hitter and no stroke."""
    st.markdown("#### Candidate contact moments - UNCONFIRMED")
    if an is None or not show_ai:
        st.caption("No candidates: they come from the stored AI outputs, which are %s."
                   % ("not selected" if an is None else "hidden (blind mode)"))
        return
    flash = ss.pop("cand_flash", None)
    if flash:
        st.success(flash)
    st.caption("Moments the software proposes for you to inspect. A candidate is not a "
               "contact, names no hitter and no stroke, and creates nothing by itself.%s"
               % (" The demo's candidates are synthetic examples, not ground truth."
                  if svc.synthetic else ""))
    st.toggle("Also propose shuttle direction changes (heuristic, UNVALIDATED)", value=False,
              key="cand_heuristic",
              help="A simple rule over the stored AI shuttle track; no model is run. Its "
                   "precision and recall have never been measured: expect missed contacts "
                   "and moments that are not contacts.")
    if not rows:
        st.caption("No candidate moments for this video.")
        return
    st.dataframe([{"frame": r["frame"], "time": NV.fmt_time(r["time_s"]), "source": r["source"],
                   "status": r["status"], "event": r["event_id"] or "",
                   "event status": r["event_status"] or ""} for r in rows],
                 width="stretch", hide_index=True, height=180)
    b1, b2 = st.columns(2)
    b1.button("◀ Previous candidate", key="cand_prev", on_click=_goto_candidate,
              args=(rows, -1))
    b2.button("Next candidate ▶", key="cand_next", on_click=_goto_candidate, args=(rows, 1))
    by = {r["source_ref"]: r for r in rows}
    if ss.get("cand_sel") not in by:
        ss["cand_sel"] = None
    sel = st.selectbox("Candidate to inspect", [None] + list(by), key="cand_sel",
                       on_change=_candidate_selected, args=(rows,),
                       format_func=lambda s: "(choose a candidate)" if s is None else
                       "frame %d · %s · %s · %s" % (by[s]["frame"], NV.fmt_time(by[s]["time_s"]),
                                                    by[s]["source"], by[s]["status"]))
    if sel is None:
        return
    r = by[sel]
    cf = r["frame"]
    i1, i2 = st.columns(2)
    radius = i1.selectbox("Frames each side", (3, 6, 9), index=1, key="cand_radius")
    every = i2.selectbox("Show every n-th frame", (1, 2, 3), index=1, key="cand_every")
    st.caption("Frames before and after candidate frame %d (%s). Look for whether there is a "
               "contact at all, and on which frame." % (cf, NV.fmt_time(r["time_s"])))
    frames = NV.neighbours(cf, n, radius, every)
    for i in range(0, len(frames), 7):
        for col, g in zip(st.columns(7), frames[i:i + 7]):
            col.image(_image(video, an, g, show_ai, slot_map)[0], width="stretch",
                      caption="%s%+d · f%d · %s" % ("candidate " if g == cf else "", g - cf, g,
                                                    NV.fmt_time(video.time_of(g))))
    st.button("▶ Play around it at 0.25x", key="cand_play", on_click=_request_play,
              args=(max(0, cf - radius), 2 * radius + 1, 0.25, ctx.fps))
    st.caption("Nothing is created until you choose. An event made from a candidate starts as "
               "a DRAFT with hitter and stroke UNRESOLVED: you choose both, or record UNKNOWN "
               "with a reason, in the event editor. If the contact is on another frame, change "
               "the contact frame there, or step to it and use 'Create event at frame'.")
    if r["status"] == NV.IMPORTED:
        st.info("Already an event: %s (%s)." % (r["event_id"], r["event_status"]))
        return
    if r["status"] == NV.NEAR_EVENT:
        st.warning("Event %s (%s) is already within the duplicate tolerance of this candidate."
                   % (r["event_id"], r["event_status"]))
    if st.button("Create a draft event from this candidate (frame %d)" % cf, key="cand_create",
                 disabled=not roles["annotate"]):
        cand = next(c for c in cands if c["source_ref"] == sel)
        try:
            res = svc.import_ai_candidates(ctx, [cand], int(ss.get("new_rally", 1)),
                                           ai_shown=True,
                                           analysis_ref=os.path.basename(an.jsonl_path))
        except (AN.ActionRefused, ST.StoreError) as exc:
            _err(exc)
            return
        if not res["created"]:
            st.warning("Nothing created: %s" % res["skipped"])
            return
        ss["event_sel"] = res["created"][0]
        ss["cand_flash"] = ("Created draft event %s at frame %d. Hitter and stroke are "
                            "UNRESOLVED until you choose them." % (res["created"][0], cf))
        st.rerun()


REF_WORDS = {AN.REF_ACCEPT: "Accept", AN.REF_CORRECT: "Correct", AN.REF_REJECT: "Reject",
             AN.REF_UNKNOWN: "Unknown", AN.REF_UNRESOLVED: "Unresolved"}


def _ref_selected(sugs) -> None:
    ss = st.session_state
    s = next((x for x in sugs if x["source_record_id"] == ss.get("ref_sel")), None)
    if s is not None:
        ss["frame"] = s["frame"]


def _reference_panel(ss, video, an, ctx, svc, tax, show_ai, roles, slot_map, n, index):
    """Dataset references (references.py). Only references aligned with these exact bytes are
    offered; a person looks at the frames and decides. Nothing is applied by itself."""
    st.markdown("#### Reference Suggestions")
    if not show_ai:
        st.caption("Hidden in blind mode (AI outputs off): a reference is a suggestion too.")
        return
    flash = ss.pop("ref_flash", None)
    if flash:
        st.success(flash)
    st.caption("References from the datasets already on disk. One is offered here only when it "
               "is bound to these exact bytes and its frame lies inside this video; each names "
               "its source, record and how it was matched. Nothing is applied until you look "
               "at the frames and decide, the reference's own label is kept apart from yours, "
               "and a reference never grants access to a video or makes anything training data."
               "%s" % (" The demo's references are synthetic examples, not ground truth."
                       if svc.synthetic else ""))
    st.dataframe([{"dataset": r["dataset"], "references": r["events"],
                   "aligned with this video": r["aligned"], "with a hitter": r["with_hitter"],
                   "with a stroke": r["with_stroke"],
                   "not aligned, because": ", ".join("%s %d" % kv for kv in
                                                     sorted(r["unaligned"].items()))}
                  for r in index.unaligned_summary(ctx.sha256, n)],
                 width="stretch", hide_index=True)
    st.caption("References that are not aligned are only counted: none of their labels is "
               "shown against, or applied to, this video.")
    sugs = index.suggestions(ctx.sha256, n, tax["labels"])
    if not sugs:
        st.caption("No reference is aligned with this video.")
        return
    decided = {r["source_record_id"]: r for r in svc.store.records(AN.REF_KIND, ctx.sha256)}

    def decision_word(s):
        prev = decided.get(s["source_record_id"])
        if not prev:
            return ""
        word = prev["decision"]
        if prev.get("event_id") and not svc.linked_event_active(prev):
            word += " (event deleted or rejected)"
        if AN.reference_changed(prev, s):
            word += " (reference changed since)"
        return word

    st.dataframe([{"record": s["source_record_id"], "dataset": s["source_dataset"],
                   "frame": s["frame"], "time": NV.fmt_time(video.time_of(s["frame"])),
                   "reference hitter": s["hitter_slot"] or "none",
                   "reference stroke": s["stroke_source_label"] or "none",
                   "draft candidate": s["stroke_candidate"] or "-",
                   "stroke mapping": s["stroke_mapping"], "matched by": s["alignment"]["method"],
                   "your decision": decision_word(s)}
                  for s in sugs], width="stretch", hide_index=True)
    by = {s["source_record_id"]: s for s in sugs}
    if ss.get("ref_sel") not in by:
        ss["ref_sel"] = None
    sel = st.selectbox("Reference to check", [None] + list(by), key="ref_sel",
                       on_change=_ref_selected, args=(sugs,),
                       format_func=lambda r: "(choose a reference)" if r is None else
                       "%s · frame %d · %s" % (r, by[r]["frame"], by[r]["source_dataset"]))
    if sel is None:
        return
    s = by[sel]
    st.caption("Matched by %s (%s). Frame meaning: %s." % (
        s["alignment"]["method"], s["alignment"]["evidence"], s["frame_semantics"]))
    st.caption("Uncertainty: " + "; ".join(s["uncertainty"]))
    st.caption("Frames around reference frame %d: check the contact, the hitter and the stroke "
               "yourself." % s["frame"])
    frames = NV.neighbours(s["frame"], n, 6, 2)
    for i in range(0, len(frames), 7):
        for col, g in zip(st.columns(7), frames[i:i + 7]):
            col.image(_image(video, an, g, show_ai, slot_map)[0], width="stretch",
                      caption="%s%+d · f%d · %s" % ("reference " if g == s["frame"] else "",
                                                    g - s["frame"], g,
                                                    NV.fmt_time(video.time_of(g))))
    prev = decided.get(sel)
    if AN.reference_changed(prev, s):
        st.warning("This reference has changed since it was decided (%s); the decision record "
                   "keeps the version it was made on." % prev["decision"])
    if svc.linked_event_active(prev):
        st.info("Decided %s: draft event %s. Change it in the event editor." % (
            prev["decision"], prev["event_id"]))
        return
    if prev and prev.get("event_id"):
        st.caption("The event from the %s decision (%s) was deleted or rejected: you may decide "
                   "again; the history keeps both." % (prev["decision"], prev["event_id"]))
    elif prev:
        st.caption("Current decision: %s. You may change it; the history keeps both."
                   % prev["decision"])
    k = "refd_%s_" % sel
    labels = [None] + list(tax["labels"])
    with st.form(k + "form"):
        dec = st.radio("Your decision", AN.REF_DECISIONS, index=None, horizontal=True,
                       key=k + "decision", format_func=lambda d: REF_WORDS[d])
        st.caption("Accept keeps the reference's frame, hitter and draft candidate as shown. "
                   "Correct records your values below instead. Both create a DRAFT event that "
                   "you still confirm and submit. Reject, Unknown and Unresolved create nothing.")
        c1, c2, c3 = st.columns(3)
        cf = c1.number_input("Contact frame (if correcting)", 0, n - 1, int(s["frame"]),
                             key=k + "frame")
        ch = c2.selectbox("Hitter (if correcting)", SC.HITTER_VALUES,
                          index=SC.HITTER_VALUES.index(s["hitter_slot"] or SC.HITTER_UNRESOLVED),
                          key=k + "hitter")
        cs = c3.selectbox("Stroke (if correcting)", labels,
                          index=labels.index(s["stroke_candidate"]),
                          format_func=lambda x: "(unresolved)" if x is None else x,
                          key=k + "stroke")
        ver = st.checkbox("I looked at the frames around this reference and verified what I "
                          "accept", key=k + "verified")
        note = st.text_input("Note (needed to reject or mark unknown)", key=k + "note")
        go = st.form_submit_button("Record my decision", key=k + "go",
                                   disabled=not roles["annotate"])
    if go:
        if dec is None:
            st.error("Choose a decision. Nothing was recorded.")
            return
        corrected = None if dec != AN.REF_CORRECT else {
            "contact_frame": int(cf), "hitter": ch,
            "stroke_status": SC.LABELLED if cs else SC.UNRESOLVED, "stroke_label": cs}
        try:
            r = svc.decide_reference(ctx, index, sel, dec, verified=ver, note=note,
                                     corrected=corrected, rally_number=int(ss.get("new_rally", 1)))
        except (AN.ActionRefused, ST.StoreError) as exc:
            _err(exc)
            return
        if r["event_id"]:
            ss["event_sel"] = r["event_id"]
        ss["ref_flash"] = "Recorded %s for %s%s." % (
            REF_WORDS[dec], sel, "; draft event %s created" % r["event_id"] if r["event_id"]
            else "")
        st.rerun()


def _events_panel(ss, store, ctx, svc, tax, an, show_ai, roles, f):
    st.subheader("Practice events (synthetic)" if svc.synthetic else "Events")
    if svc.synthetic:
        st.caption("%s: these records are practice, kept in the demo-only store, marked "
                   "synthetic, and never real annotations." % PRACTICE_BANNER)
    rally = st.number_input("Rally number for new events", 1, 999, 1, key="new_rally")
    b1, b2 = st.columns(2)
    if b1.button("Create event at frame %d" % f, key="create", disabled=not roles["annotate"]):
        try:
            e = svc.create_manual(ctx, f, int(rally), ai_shown=show_ai)
            ss["event_sel"] = e["event_id"]
            if e["near_duplicate_of"]:
                st.warning("Created; another event is within the duplicate tolerance: %s"
                           % e["near_duplicate_of"])
        except (AN.ActionRefused, ST.StoreError) as exc:
            _err(exc)
    if an is not None and show_ai:
        what = ("synthetic example AI candidates (not ground truth)" if svc.synthetic
                else "AI candidates as drafts")
        if b2.button("Import %d %s" % (len(an.candidates), what), key="import_ai",
                     disabled=not roles["annotate"] or not an.candidates):
            try:
                r = svc.import_ai_candidates(ctx, an.candidates, int(rally), ai_shown=True,
                                             analysis_ref=os.path.basename(an.jsonl_path))
                st.info("Created %d draft events; skipped %d %s" % (
                    len(r["created"]), len(r["skipped"]), r["skipped"][:5]))
            except (AN.ActionRefused, ST.StoreError) as exc:
                _err(exc)
        st.caption("AI candidates are unverified suggestions: they become DRAFT events with no "
                   "hitter and no stroke.")
    events = store.events(ctx.sha256)
    if not events:
        st.caption("No events yet for this video.")
        return
    st.dataframe([{"frame": e["contact_frame"], "status": e["status"], "hitter": e["hitter"],
                   "stroke": e["stroke_label"] or e["stroke_status"],
                   "taxonomy review": (e.get("stroke_uncertainty") or {}).get("reason")
                   if (e.get("stroke_uncertainty") or {}).get("reason")
                   in SC.TAXONOMY_REVIEW_REASONS else "",
                   "rally": e["rally_number"], "origin": e["origin"], "id": e["event_id"]}
                  for e in events],
                 width="stretch", hide_index=True, height=220)
    ids = [e["event_id"] for e in events]
    if ss.get("event_sel") not in ids:
        ss["event_sel"] = ids[0]
    by = {e["event_id"]: e for e in events}
    sel = st.selectbox("Selected event", ids, key="event_sel",
                       format_func=lambda i: "frame %d · %s · %s" % (
                           by[i]["contact_frame"], by[i]["status"], i))
    e = by[sel]
    st.button("Go to its frame (%d)" % e["contact_frame"], key="goto", on_click=_goto,
              args=(e["contact_frame"],))
    _editor(ss, e, ctx, svc, tax, an, show_ai, roles)


def _editor(ss, e, ctx, svc, tax, an, show_ai, roles):
    eid, rev = e["event_id"], e["_revision"]
    k = "ed_%s_%d_" % (eid, rev)
    st.caption("Status **%s** · origin %s · annotator %s · reviewer %s (%s)" % (
        e["status"], e["origin"], e["annotator_id"], e["reviewer_id"] or "-",
        e["review_status"]))
    if e["origin"] == SC.AI_PROPOSED and show_ai:
        st.caption("AI evidence: %s" % e["source_refs"])
    if e["near_duplicate_of"]:
        st.warning("Within the duplicate tolerance of %s" % e["near_duplicate_of"])
    disabled = not roles["annotate"]
    with st.form(k + "form"):
        c1, c2 = st.columns(2)
        rally = c1.number_input("Rally number", 1, 999, int(e["rally_number"]), key=k + "rally")
        frame = c2.number_input("Contact frame", 0, ctx.frame_count - 1, int(e["contact_frame"]),
                                key=k + "frame")
        iv = e["contact_interval"] or [int(e["contact_frame"])] * 2
        use_iv = st.checkbox("Contact is uncertain: record a frame interval",
                             value=e["contact_interval"] is not None, key=k + "use_iv")
        i1, i2 = st.columns(2)
        lo = i1.number_input("Interval first frame", 0, ctx.frame_count - 1, int(iv[0]),
                             key=k + "lo")
        hi = i2.number_input("Interval last frame", 0, ctx.frame_count - 1, int(iv[1]),
                             key=k + "hi")
        hitter = st.radio("Hitter (match-local slot, chosen by you)", SC.HITTER_VALUES,
                          index=SC.HITTER_VALUES.index(e["hitter"]), horizontal=True,
                          key=k + "hitter")
        tracks = ["(none)"] + [str(t) for t in (an.track_ids() if an is not None and show_ai
                                                else [])]
        cur = str(e["hitter_track_id_at_contact"]) if e["hitter_track_id_at_contact"] \
            is not None else "(none)"
        trk = st.selectbox("Tracker id you saw for the hitter at contact (evidence only)",
                           tracks, index=tracks.index(cur) if cur in tracks else 0,
                           key=k + "track")
        # hitter uncertainty is recorded apart from stroke uncertainty; a guessed slot is never
        # the hitter, so possible slots go in as candidates (evidence for the reviewer)
        hu = e.get("hitter_uncertainty") or {}
        h_opts = ["(none)"] + list(SC.HITTER_UNCERTAINTY_REASONS)
        h_reason = st.selectbox("Why the hitter is not identified (required for UNKNOWN)",
                                h_opts, index=h_opts.index(hu["reason"]) if hu else 0,
                                key=k + "h_reason")
        h_cands = st.multiselect("Possible hitters (evidence only, never the hitter)", SC.SLOTS,
                                 default=hu.get("candidates", []), key=k + "h_cands")
        h_note = st.text_input("Hitter evidence note", hu.get("note", ""), key=k + "h_note")
        sst = st.radio("Stroke", SC.STROKE_STATUSES,
                       index=SC.STROKE_STATUSES.index(e["stroke_status"]), horizontal=True,
                       key=k + "sstat")
        # no label is pre-selected: a label nobody chose must never be saved by default
        lab = st.selectbox("Stroke label (%s)" % tax["status"], tax["labels"],
                           index=tax["labels"].index(e["stroke_label"])
                           if e["stroke_label"] in tax["labels"] else None,
                           placeholder="choose a label", key=k + "label")
        su = e.get("stroke_uncertainty") or {}
        s_opts = ["(none)"] + list(SC.STROKE_UNCERTAINTY_REASONS)
        s_reason = st.selectbox(
            "Why the stroke is not labelled, or why it needs taxonomy review", s_opts,
            index=s_opts.index(su["reason"]) if su else 0, key=k + "s_reason",
            help="Required for UNKNOWN. POSSIBLE_PUSH_RUSH for a push / rush (never labelled as "
                 "drive, net_shot or anything else); BETWEEN_CANDIDATES names two draft labels; "
                 "NOT_A_CANDIDATE_LABEL needs a note; DEFINITION_UNCLEAR keeps a chosen label "
                 "and sends the example to the owner's taxonomy review.")
        s_cands = st.multiselect("Draft labels it might be (evidence only, never a label)",
                                 tax["labels"],
                                 default=[c for c in su.get("candidates", [])
                                          if c in tax["labels"]], key=k + "s_cands")
        s_note = st.text_input("Stroke evidence note", su.get("note", ""), key=k + "s_note")
        vis = st.selectbox("Contact visibility", SC.VISIBILITY,
                           index=SC.VISIBILITY.index(e["contact_visibility"]), key=k + "vis")
        qual = st.selectbox("Contact quality", SC.QUALITY,
                            index=SC.QUALITY.index(e["contact_quality"]), key=k + "qual")
        notes = st.text_area("Annotator notes", e["annotator_notes"], key=k + "notes")
        # The confirmations live INSIDE the form, so what a person confirms is exactly what
        # the form shows: the values are saved first, then submitted. (A submit button outside
        # the form would submit the last SAVED values while the screen showed unsaved ones.)
        st.markdown("**Submit for review**")
        ch = st.checkbox("I confirm the hitter shown above", key=k + "conf_h",
                         disabled=disabled)
        cs = st.checkbox("I confirm the stroke shown above", key=k + "conf_s",
                         disabled=disabled)
        b1, b2 = st.columns(2)
        saved = b1.form_submit_button("Save changes", disabled=disabled, key=k + "save")
        submitted = b2.form_submit_button("Save and submit for review", disabled=disabled,
                                          key=k + "save_submit")
    if saved or submitted:
        h_reason = None if h_reason == "(none)" else h_reason
        s_reason = None if s_reason == "(none)" else s_reason
        if (not h_reason and (h_cands or h_note.strip())) or \
                (not s_reason and (s_cands or s_note.strip())):
            # evidence without a reason would be dropped silently; refuse instead
            st.error("Choose a reason for the hitter or stroke evidence you entered (or clear "
                     "it). Nothing was saved.")
            return
        shown = {"rally_number": int(rally), "contact_frame": int(frame),
                 "contact_interval": [int(lo), int(hi)] if use_iv else None,
                 "hitter": hitter,
                 "hitter_track_id_at_contact": None if trk == "(none)" else int(trk),
                 "hitter_uncertainty": SC.uncertainty(h_reason, h_cands, h_note.strip()),
                 "stroke_status": sst, "stroke_label": lab if sst == SC.LABELLED else None,
                 "stroke_uncertainty": SC.uncertainty(s_reason, s_cands, s_note.strip()),
                 "contact_visibility": vis, "contact_quality": qual, "annotator_notes": notes}
        changes = {f: v for f, v in shown.items() if v != e.get(f)}
        try:
            cur = e
            if changes:
                cur = svc.edit(ctx, eid, changes, rev, ai_shown=show_ai)
            if submitted:
                svc.submit(ctx, eid, cur["_revision"], confirm_hitter=ch, confirm_stroke=cs,
                           ai_shown=show_ai)
            st.rerun()
        except (AN.ActionRefused, ST.StoreError) as exc:
            _err(exc)
    note = st.text_input("Note or reason (needed to flag, reject or delete)", key=k + "note")
    a1, a2, a3 = st.columns(3)
    for col, label, fn in ((a1, "Flag: needs review", svc.flag_needs_review),
                           (a2, "Reject candidate", svc.reject_candidate),
                           (a3, "Delete", svc.delete)):
        if col.button(label, key=k + label, disabled=disabled):
            try:
                fn(ctx, eid, rev, note)
                st.rerun()
            except (AN.ActionRefused, ST.StoreError) as exc:
                _err(exc)


def _slot_panel(store, ctx, svc, an, f):
    with st.expander("Track → slot map (A-D) and teams"):
        st.caption("Slots are match-local. Map a tracker id to a slot over the frames where you "
                   "saw that person. This only labels boxes on screen; it never fills a hitter.")
        import pandas as pd
        cur = (store.setting(ctx.sha256, "slot_map") or {}).get("value") or []
        df = pd.DataFrame(cur or [{"slot": "A", "track_id": 0, "first_frame": 0,
                                   "last_frame": ctx.frame_count - 1}],
                          columns=["slot", "track_id", "first_frame", "last_frame"])
        rows = st.data_editor(df, num_rows="dynamic", key="slot_editor",
                              width="stretch").to_dict("records")
        if st.button("Save slot map", key="save_slots"):
            try:
                svc.set_slot_map(ctx, [{"slot": r.get("slot"), "track_id": _toint(r.get(
                    "track_id")), "first_frame": _toint(r.get("first_frame")),
                    "last_frame": _toint(r.get("last_frame"))} for r in rows
                    if r.get("slot")])
                st.success("Saved.")
            except (AN.ActionRefused, ST.StoreError) as exc:
                _err(exc)
        teams = (store.setting(ctx.sha256, "team_map") or {}).get("value") or {}
        t1 = st.multiselect("Team T1 (two slots)", SC.SLOTS, default=teams.get("T1", []),
                            key="team_t1")
        if st.button("Save teams (T2 = the other two)", key="save_teams"):
            try:
                svc.set_team_map(ctx, {"T1": sorted(t1), "T2": sorted(set(SC.SLOTS) - set(t1))})
                st.success("Saved.")
            except (AN.ActionRefused, ST.StoreError) as exc:
                _err(exc)


def _toint(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _review_tab(ss, video, an, store, ctx, svc, roles):
    queue = [e for e in store.events(ctx.sha256) if e["status"] in (SC.PENDING,
                                                                    SC.NEEDS_REVIEW)]
    if not roles["review"]:
        st.info("You may not review on this video: %s" % ", ".join(roles["why_not_review"]))
    if not queue:
        st.caption("Nothing is waiting for review.")
        return
    by = {e["event_id"]: e for e in queue}
    sel = st.selectbox("Waiting for review", list(by), key="review_sel",
                       format_func=lambda i: "frame %d · %s · hitter %s · %s" % (
                           by[i]["contact_frame"], by[i]["status"], by[i]["hitter"],
                           by[i]["stroke_label"] or by[i]["stroke_status"]))
    e = by[sel]
    slot_map = (store.setting(ctx.sha256, "slot_map") or {}).get("value")
    img = _image(video, an, e["contact_frame"], st.session_state.get("show_ai", True),
                 slot_map, contact=True)[0]
    st.image(img, caption="contact frame %d" % e["contact_frame"], width="stretch")
    st.json({k: e.get(k) for k in ("hitter", "hitter_uncertainty", "hitter_track_id_at_contact",
                                   "stroke_status", "stroke_label", "stroke_uncertainty",
                                   "contact_interval", "contact_visibility", "contact_quality",
                                   "annotator_id", "annotator_notes", "guidance_version",
                                   "ai_suggestions_shown", "source_refs")})
    decision = st.radio("Decision", ("APPROVE", "RETURN", "REJECT"), horizontal=True,
                        key="review_decision")
    notes = st.text_area("Reviewer notes (needed to return or reject)", key="review_notes")
    # a reviewer who reads it differently says so; the reading is kept as a disagreement for
    # the owner and never replaces the annotator's label
    r1, r2 = st.columns(2)
    sugg_h = r1.selectbox("Your reading of the hitter, if different (with RETURN / REJECT)",
                          ["(same)"] + list(SC.HITTER_VALUES), key="review_sugg_hitter")
    sugg_s = r2.selectbox("Your reading of the stroke, if different (with RETURN / REJECT)",
                          ["(same)"] + list(svc.taxonomy["labels"]) + [SC.UNKNOWN],
                          key="review_sugg_stroke")
    sugg = {}
    if sugg_h != "(same)":
        sugg["hitter"] = sugg_h
    if sugg_s == SC.UNKNOWN:
        sugg["stroke_status"] = SC.UNKNOWN
    elif sugg_s != "(same)":
        sugg.update(stroke_status=SC.LABELLED, stroke_label=sugg_s)
    if st.button("Record decision", key="review_go", disabled=not roles["review"]):
        try:
            svc.review(ctx, e["event_id"], e["_revision"], decision, notes,
                       suggestion=sugg or None)
            st.rerun()
        except (AN.ActionRefused, ST.StoreError) as exc:
            _err(exc)


def _summary_tab(store, tax, ctx) -> None:
    sm = SM.review_summary(store, tax, ctx.sha256)
    if sm["evidence_status"] == SM.PRACTICE:
        st.warning("%s: these counts come from practice records and are not evidence for the "
                   "taxonomy decision." % PRACTICE_BANNER)
    st.caption(sm["note"] + " Taxonomy %s (%s), %s." % (
        sm["taxonomy"]["id"], sm["taxonomy"]["version"], sm["taxonomy"]["status"]))
    c1, c2, c3 = st.columns(3)
    c1.metric("Draft", sm["by_review_state"]["draft"])
    c2.metric("Needs review", sm["by_review_state"]["needs_review"])
    c3.metric("Reviewed", sm["by_review_state"]["reviewed"])
    st.markdown("**Stroke labels** (all non-rejected events / reviewed)")
    st.dataframe([{"label": k, "recorded": v, "reviewed": sm["stroke_labels_reviewed"][k]}
                  for k, v in sm["stroke_labels"].items()] +
                 [{"label": "(not labelled) " + k, "recorded": v, "reviewed": None}
                  for k, v in sm["stroke_not_labelled"].items()],
                 width="stretch", hide_index=True)
    st.markdown("**Hitters**: %s; why not identified: %s" % (
        sm["hitters"], sm["hitter_uncertainty_reasons"] or "none recorded"))
    tr = sm["taxonomy_review"]
    st.markdown("**Taxonomy review**: %d flagged; by reason %s; between candidates %s; "
                "possible push/rush resembles %s" % (
                    tr["flagged"], tr["by_reason"], tr["between_candidates"] or "none",
                    tr["possible_push_rush_resembles"] or "none"))
    st.markdown("**Disagreements** (a reviewer's different reading; nothing is resolved "
                "automatically): %d" % len(sm["disagreements"]))
    if sm["disagreements"]:
        st.dataframe(sm["disagreements"], width="stretch", hide_index=True)


def _export_tab(env, store, tax, actor, sha, path):
    if env["synthetic"]:
        st.warning("%s: a practice export is written to a `practice_export_...` folder under "
                   "the demo folder, marked synthetic, and every record in it is "
                   "training-ineligible." % PRACTICE_BANNER)
    st.write("Exports go to a NEW folder under `%s`. Nothing existing is overwritten."
             % env["export_root"])
    if st.button("Export records (JSONL + CSV)", key="export_go"):
        try:
            out = EX.export(store, tax, env["gate"], env["export_root"], actor=actor or "unknown",
                            video_paths={sha: path})
            st.success("Exported %s: %s" % (out["export_id"], out["manifest"]["counts"]))
            st.caption("training_ready: %s" % out["manifest"]["training_ready"])
        except (EX.ExportRefused, ST.StoreError) as exc:
            _err(exc)
    if st.button("Request a TRAINING-READY export", key="export_training"):
        try:
            out = EX.export(store, tax, env["gate"], env["export_root"], actor=actor or "unknown",
                            training_ready=True, video_paths={sha: path})
            st.success("Training-ready export written: %s" % out["export_id"])
        except (EX.ExportRefused, ST.StoreError) as exc:
            _err(exc)


def _history_tab(ss, store):
    probs = store.verify_chain()
    (st.success if not probs else st.error)(
        "Audit history chain: %s" % ("intact" if not probs else probs[:5]))
    scope = st.radio("Show", ("Selected event", "Whole store (latest 50)"), horizontal=True,
                     key="hist_scope")
    eid = ss.get("event_sel") if scope == "Selected event" else None
    # blind pass and adjudication details never appear here: this tab is open to everyone who
    # may open the video, including the other pass annotator
    rows = BL.redact_history(store.history(eid) if eid else store.history()[-50:])
    st.caption("History of %s" % (eid or "the store (latest 50)"))
    st.dataframe([{"seq": r["seq"], "at": r["at"], "actor": r["actor"], "action": r["action"],
                   "detail": str(r["detail"])[:300]} for r in rows],
                 width="stretch", hide_index=True)


# A single hidden page: the app never discovers or shows any other page.
st.set_page_config(page_title="Four-player stroke annotation", layout="wide")
if hasattr(st, "navigation"):
    st.navigation([st.Page(main, title="Four-player stroke annotation")],
                  position="hidden").run()
else:
    main()
