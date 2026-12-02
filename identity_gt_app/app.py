"""
Identity ground-truth review: the blind primary-review screen, the adjudication screen and a
read-only admin status view. Run with `python scripts/run_identity_gt_app.py` (port 8534,
127.0.0.1).

Deliberately OUTSIDE streamlit_app/: any app there also serves streamlit_app/pages/ (the coach
dashboard, which shows identity output), so a reviewer could reach model predictions by URL.
This directory has no pages/ and the single page is registered with a hidden st.navigation.

The screen decides nothing. Every call goes to IdentityGTService with the caller's token, and
the service derives who the caller is. The token lives only in this browser session's server-side
state: never in the URL, never in a cache. Query parameters are ignored entirely.
"""
from __future__ import annotations

import hashlib
import html as _html
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import streamlit as st                                                     # noqa: E402

from src.identity_gt import schema as S                                    # noqa: E402
from src.identity_gt.service import (ADJUDICATOR_INSTRUCTIONS, INSTRUCTIONS,  # noqa: E402
                                     IdentityGTService)

st.set_page_config(page_title="Identity ground truth", layout="wide")

TOKEN_KEY = "igt_token"
ROLE_TITLES = {S.PRIMARY_A: "Primary reviewer", S.PRIMARY_B: "Primary reviewer",
               S.ADJUDICATOR: "Adjudicator", S.ADMIN: "Administrator"}


@st.cache_resource
def service() -> IdentityGTService:
    """One service per server process. It holds no per-reviewer state outside its
    principal-scoped caches."""
    return IdentityGTService()


def _colour(label: str) -> str:
    if label == S.UNKNOWN:
        return "#9e9e9e"
    if label == S.OFF_COURT:
        return "#5d4037"
    if label == S.TRANSITION:
        return "#ffb300"
    if not label:
        return "#eeeeee"
    h = int(hashlib.sha256(label.encode()).hexdigest()[:6], 16)
    return "#%02x%02x%02x" % (60 + (h >> 16) % 150, 60 + (h >> 8) % 150, 60 + h % 150)


def timeline(segments, start: int, end: int) -> None:
    """The reviewer's OWN identity segments as a proportional bar."""
    span = max(1, end - start + 1)
    cells = []
    for s in segments:
        w = 100.0 * (s["frame_end"] - s["frame_start"] + 1) / span
        lab = s.get("semantic_identity") or "?"
        cells.append(f'<div title="{_html.escape(str(lab), quote=True)} '
                     f'{int(s["frame_start"])}-{int(s["frame_end"])}" '
                     f'style="width:{w:.3f}%;background:{_colour(s.get("semantic_identity"))};'
                     f'height:22px;display:inline-block;color:#fff;font-size:11px;'
                     f'overflow:hidden;white-space:nowrap;text-align:center;'
                     f'line-height:22px">{_html.escape(str(lab), quote=True)}</div>')
    st.markdown('<div style="width:100%;border:1px solid #bbb;line-height:0">'
                + "".join(cells) + "</div>", unsafe_allow_html=True)
    st.caption(f"frames {start}–{end}")


def show_frame(svc, tok, item_id, frame, kind="crop", caption=""):
    try:
        out = svc.frame_image(tok, item_id, frame, kind=kind)
    except S.IdentityGTError as exc:
        st.warning(f"frame {frame}: {exc}")
        return
    st.image(out["png"], caption=caption or f"frame {frame} · {out['timestamp_s']:.2f} s",
             width="stretch")
    if out["bbox"] is None:
        st.caption("no tracker box at this frame")
    if out["matches_manifest"] is False:
        st.warning("This frame does not match the frozen manifest's image hash. Tell the "
                   "administrator before answering.")


# ---------------------------------------------------------------------------- sign in
def sign_in(svc) -> None:
    st.title("Identity ground truth")
    st.write("Sign in with the access token your administrator gave you. The token "
             "identifies you; nothing on this page lets you choose who you are.")
    with st.form("igt_login", clear_on_submit=True):
        tok = st.text_input("Access token", type="password")
        go = st.form_submit_button("Sign in")
    if go:
        try:
            svc.whoami(tok)
        except S.IdentityGTError:
            st.error("Sign-in failed: the token is not valid, has expired or was revoked.")
            return
        st.session_state.clear()
        st.session_state[TOKEN_KEY] = tok
        st.rerun()


def sign_out() -> None:
    st.session_state.clear()
    st.rerun()


# ---------------------------------------------------------------------- primary review
def _segments_state(item_id, my_answer, item):
    key = f"igt_segs::{item_id}"
    if key not in st.session_state:
        if my_answer:
            st.session_state[key] = [
                {k: s[k] for k in ("frame_start", "frame_end", "semantic_identity",
                                   "uncertainty", "note")} for s in my_answer]
        else:
            st.session_state[key] = [{"frame_start": item["frame_start"],
                                      "frame_end": item["frame_end"],
                                      "semantic_identity": None,
                                      "uncertainty": S.CONFIDENT, "note": ""}]
    return key


def primary(svc, tok, me) -> None:
    wi = svc.work_items(tok)
    locked = wi["assignment_status"] == S.A_LOCKED
    st.sidebar.metric("Answered", f"{wi['answered']} / {wi['total']}")
    st.sidebar.progress(wi["answered"] / max(1, wi["total"]))
    st.sidebar.caption(f"Your review: {wi['assignment_status']}")
    with st.expander("Instructions", expanded=wi["answered"] == 0):
        st.markdown(INSTRUCTIONS)
    if wi["assignment_status"] == S.A_ASSIGNED and not locked:
        if st.button("Start my review"):
            svc.start(tok)
            st.rerun()
        return

    items = wi["items"]
    ids = [i["item_id"] for i in items]
    if st.session_state.get("igt_item") not in ids:
        st.session_state["igt_item"] = next((i["item_id"] for i in items if not i["answered"]),
                                            ids[0])
    labels = {i["item_id"]: f"{'✓' if i['answered'] else '○'}  {i['track_segment_id']} · "
                            f"{i['time_start_s']:.1f}–{i['time_end_s']:.1f} s"
              for i in items}
    item_id = st.sidebar.selectbox("Item", ids, key="igt_item", format_func=labels.get)
    d = svc.work_item(tok, item_id)
    it = d["item"]

    st.subheader(f"Tracker segment {it['track_segment_id']} (track {it['track_id']})")
    st.caption(f"Frames {it['frame_start']}–{it['frame_end']} · "
               f"{it['time_start_s']:.2f}–{it['time_end_s']:.2f} s · "
               f"{it['observation_count']} frames with a box"
               + (" · begins right after a camera cut" if it["starts_after_cut"] else ""))

    st.markdown("**Representative frames** (the highlighted box is the person to identify)")
    reps = it["representative_frames"]
    cols = st.columns(min(6, max(1, len(reps))))
    for k, r in enumerate(reps):
        with cols[k % len(cols)]:
            show_frame(svc, tok, item_id, r["frame"], "crop",
                       f"{' + '.join(r['reasons'])} · frame {r['frame']} · "
                       f"{r['timestamp_s']:.2f} s")

    st.markdown("**Look through the segment**")
    lo, hi = it["context_frames"]
    fkey = f"igt_frame::{item_id}"
    if fkey not in st.session_state:
        st.session_state[fkey] = it["frame_start"]
    c1, c2 = st.columns([3, 1])
    with c1:
        frame = st.slider("Frame", lo, hi, key=fkey)
        show_frame(svc, tok, item_id, frame, "full")
    with c2:
        show_frame(svc, tok, item_id, frame, "crop")
        rem = svc.player_reminders(tok)
        if rem:
            st.markdown("**Your players so far**")
            for lab, r in rem.items():
                show_frame(svc, tok, r["item_id"], r["frame"], "crop", lab)

    if locked:
        st.info("Your review is locked. Your answers are final.")
        timeline(d["my_answer"], it["frame_start"], it["frame_end"])
        _export(svc, tok)
        return

    st.markdown("**Your answer**")
    key = _segments_state(item_id, d["my_answer"], it)
    segs = st.session_state[key]
    timeline(segs, it["frame_start"], it["frame_end"])
    vocab = d["vocabulary"]
    for k, s in enumerate(segs):
        r = st.columns([2, 3, 2, 3, 1])
        r[0].markdown(f"frames **{s['frame_start']}–{s['frame_end']}**")
        s["semantic_identity"] = r[1].selectbox(
            "Who is it?", vocab, key=f"{key}::lab::{k}",
            index=vocab.index(s["semantic_identity"]) if s["semantic_identity"] in vocab
            else None, placeholder="choose", label_visibility="collapsed")
        s["uncertainty"] = r[2].radio(
            "Certainty", list(S.UNCERTAINTY), key=f"{key}::unc::{k}", horizontal=True,
            index=list(S.UNCERTAINTY).index(s["uncertainty"]), label_visibility="collapsed")
        s["note"] = r[3].text_input("Note", value=s.get("note") or "", key=f"{key}::note::{k}",
                                    max_chars=S.MAX_NOTE_CHARS, placeholder="note (optional)",
                                    label_visibility="collapsed")
        if k > 0 and r[4].button("merge ↑", key=f"{key}::merge::{k}",
                                 help="remove the boundary above this row"):
            segs[k - 1]["frame_end"] = s["frame_end"]
            del segs[k]
            _reset_rows(key)
            st.rerun()

    b1, b2 = st.columns(2)
    with b1:
        at = st.number_input("Person changes at frame", min_value=it["frame_start"] + 1,
                             max_value=it["frame_end"], value=min(max(
                                 st.session_state[fkey], it["frame_start"] + 1),
                                 it["frame_end"]), key=f"{key}::split_at")
        if st.button("Add identity boundary here", key=f"{key}::split"):
            for k, s in enumerate(segs):
                if s["frame_start"] < at <= s["frame_end"]:
                    segs.insert(k + 1, dict(s, frame_start=int(at)))
                    s["frame_end"] = int(at) - 1
                    break
            _reset_rows(key)
            st.rerun()
    with b2:
        ready = all(s["semantic_identity"] for s in segs)
        if st.button("Save answer", type="primary", disabled=not ready, key=f"{key}::save"):
            try:
                out = svc.submit(tok, item_id, [
                    {k: s[k] for k in ("frame_start", "frame_end", "semantic_identity",
                                       "uncertainty", "note")} for s in segs])
                st.success(f"Saved (revision {out['revision']}).")
                del st.session_state[key]
                _reset_rows(key)
                st.rerun()
            except S.IdentityGTError as exc:
                st.error(str(exc))
        if not ready:
            st.caption("Choose a label for every row to save.")

    with st.expander(f"My earlier saves of this item ({len(d['my_history'])} rows)"):
        for r in d["my_history"]:
            st.write(f"revision {r['revision']} · {r['frame_start']}–{r['frame_end']} · "
                     f"{r['semantic_identity']} · {r['uncertainty']} · {r['submitted_at']}")

    st.divider()
    st.markdown("**Lock review**")
    if wi["answered"] < wi["total"]:
        st.caption(f"{wi['total'] - wi['answered']} item(s) still need an answer before you "
                   f"can lock (UNKNOWN is an answer).")
    else:
        sure = st.checkbox("I have finished. I understand that after locking I cannot change "
                           "any answer.", key="igt_lock_confirm")
        if st.button("LOCK REVIEW", disabled=not sure):
            try:
                svc.lock(tok, confirm=True)
                st.success("Your review is locked.")
                st.rerun()
            except S.IdentityGTError as exc:
                st.error(str(exc))
    _export(svc, tok)


def _reset_rows(key):
    for k in [k for k in st.session_state if k.startswith(key + "::")]:
        del st.session_state[k]


def _export(svc, tok):
    data = svc.export_mine(tok)
    st.download_button("Download my answers (JSON)", json.dumps(data, indent=1),
                       file_name="my_identity_answers.json", mime="application/json")


# ----------------------------------------------------------------------- adjudication
def adjudicator(svc, tok, me) -> None:
    with st.expander("Instructions", expanded=True):
        st.markdown(ADJUDICATOR_INSTRUCTIONS)
    if not me.get("adjudication_available"):
        st.info("Nothing to adjudicate yet. Disagreements appear here only after both "
                "primary reviews are locked and the administrator starts adjudication.")
        return
    dd = svc.disagreements(tok)
    st.sidebar.metric("Decided", f"{dd['decided']} / {dd['total']}")
    if not dd["disagreements"]:
        st.success("The two reviews agree everywhere: there is nothing to decide.")
        return
    ds = dd["disagreements"]
    ids = [d["disagreement_id"] for d in ds]
    by = {d["disagreement_id"]: d for d in ds}
    did = st.sidebar.selectbox(
        "Disagreement", ids, key="igt_dis",
        format_func=lambda i: (f"{'✓' if by[i]['decision'] else '○'} #{by[i]['ordinal']} "
                               f"{by[i]['type']} · {by[i]['track_segment_id']} "
                               f"{by[i]['frame_start']}–{by[i]['frame_end']}"))
    d = by[did]
    st.subheader(f"{d['type']} · {d['track_segment_id']} · frames "
                 f"{d['frame_start']}–{d['frame_end']} ({d['observation_count']} with a box)")
    c = st.columns(2)
    c[0].markdown(f"**Reviewer A:** `{d['reviewer_a']['label']}` "
                  f"({', '.join(d['reviewer_a']['uncertainty'])})")
    if d["reviewer_a"]["note"]:
        c[0].caption(f"note: {d['reviewer_a']['note']}")
    c[1].markdown(f"**Reviewer B:** `{d['reviewer_b']['label']}` "
                  f"({', '.join(d['reviewer_b']['uncertainty'])}); in A's naming: "
                  f"`{d['reviewer_b']['label_in_reviewer_a_naming']}`")
    if d["reviewer_b"]["note"]:
        c[1].caption(f"note: {d['reviewer_b']['note']}")
    cols = st.columns(max(1, len(d["frames"])))
    for k, f in enumerate(d["frames"]):
        with cols[k]:
            show_frame(svc, tok, d["item_id"], f["frame"], "crop")
    it = d["item"]
    fkey = f"igt_adj_frame::{did}"
    if fkey not in st.session_state:
        st.session_state[fkey] = d["frame_start"]
    frame = st.slider("Frame", it["context_frames"][0], it["context_frames"][1], key=fkey)
    show_frame(svc, tok, d["item_id"], frame, "full")
    if d["decision"]:
        st.info(f"Current decision (v{d['decision']['adjudication_version']}): "
                f"{d['decision']['final_identity']} / {d['decision']['final_uncertainty']} — "
                f"{d['decision']['rationale']}")
    if dd["session_status"] != S.ADJUDICATION:
        st.caption("This session is frozen; decisions are final.")
        return
    same = [x["disagreement_id"] for x in ds
            if x["type"] == d["type"] and x["reviewer_a"]["label"] == d["reviewer_a"]["label"]
            and x["reviewer_b"]["label"] == d["reviewer_b"]["label"] and not x["decision"]]
    with st.form(f"igt_decide::{did}"):
        vocab = dd["vocabulary"]
        final = st.selectbox("Final identity (Reviewer A's naming)", vocab, index=None,
                             placeholder="choose")
        unc = st.radio("Certainty", list(S.UNCERTAINTY), horizontal=True)
        why = st.text_area("Rationale (required)")
        many = st.checkbox(f"Apply to all {len(same)} undecided disagreements of this type "
                           f"with the same A and B labels", value=False) if len(same) > 1 \
            else False
        go = st.form_submit_button("Record decision")
    if go:
        if not final:
            st.error("Choose the final identity.")
            return
        try:
            svc.adjudicate_many(tok, same if many else [did], final, unc, why)
            st.success("Decision recorded. The reviewers' answers are unchanged.")
            st.rerun()
        except S.IdentityGTError as exc:
            st.error(str(exc))


# ------------------------------------------------------------------------------ admin
def admin(svc, tok, me) -> None:
    st.caption("Read-only. Session management runs on the server with scripts/identity_gt.py.")
    for s in svc.sessions(tok):
        with st.expander(f"{s['session_id']} · {s['video_id']} · {s['status']}"):
            st.json({k: s[k] for k in ("benchmark_version", "dataset_version", "status",
                                       "created_at", "created_by", "frozen_at", "frozen_by",
                                       "invalidation_reason", "ground_truth")})
            st.table([{k: a[k] for k in ("reviewer_role", "reviewer_id", "status",
                                         "items_answered", "submissions", "locked_at")}
                      for a in s["assignments"]])


# ------------------------------------------------------------------------------- page
def page() -> None:
    svc = service()
    tok = st.session_state.get(TOKEN_KEY)
    if not tok:
        sign_in(svc)
        return
    try:
        me = svc.whoami(tok)
    except S.IdentityGTError as exc:
        st.session_state.clear()
        st.error(f"Signed out: {exc}")
        sign_in(svc)
        return
    st.sidebar.write(f"**{me['display_name']}**")
    st.sidebar.caption(ROLE_TITLES.get(me["role"], me["role"]))
    if st.sidebar.button("Sign out"):
        sign_out()
    try:
        if me["role"] in S.PRIMARY_ROLES:
            primary(svc, tok, me)
        elif me["role"] == S.ADJUDICATOR:
            adjudicator(svc, tok, me)
        else:
            admin(svc, tok, me)
    except S.IdentityGTError as exc:
        st.error(str(exc))


st.navigation([st.Page(page, title="Identity ground truth", default=True)],
              position="hidden").run()
