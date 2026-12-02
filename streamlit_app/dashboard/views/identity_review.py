"""
🧩 Identity review - when the AI is not sure who a player is, it asks; a person answers once.

    "We couldn't confidently identify this player."

The screen shows one uncertain track segment at a time with a handful of representative frames
(beginning, middle, end, best view, back of the shirt, first frame after a camera cut), the
reference frames of every player it could be, and three kinds of answer: one of the players,
a new player, or not a player. The answer is recorded append-only and becomes an ANCHOR:
compatible segments follow it automatically, and everything else stays uncertain.

Three kinds of identity are always told apart: AI inferred, AI uncertain, User confirmed.

It works on a WORKING COPY resolved with the persistent identity manager. The production
analysis and the configured identity mode are not changed by anything on this screen.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import identity_review_service as IRS         # noqa: E402

ROLE_NAMES = {"beginning": "start", "middle": "middle", "end": "end",
              "highest_quality": "clearest view", "clearest_pose": "clearest pose",
              "clearest_jersey": "back of the shirt", "post_camera_cut": "after the cut",
              "strongest_evidence": "most typical"}


@st.cache_data(show_spinner=False, max_entries=64)
def _crops(video, frames_key):
    frames = [{"frame": f, "bbox": list(b)} for f, b in frames_key]
    return IRS.crops(video, frames)


def _show_frames(video, frames, cols=4):
    if not frames:
        st.caption("No representative frame available.")
        return
    imgs = _crops(video, tuple((f["frame"], tuple(f["bbox"])) for f in frames))
    columns = st.columns(min(cols, len(frames)))
    for i, (f, img) in enumerate(zip(frames, imgs)):
        with columns[i % len(columns)]:
            cap = f"frame {f['frame']} · " + ", ".join(ROLE_NAMES.get(r, r)
                                                       for r in f.get("roles") or [])
            if img is None:
                st.caption(f"{cap} (unavailable)")
            else:
                st.image(img, caption=cap, width="stretch")


def _doubles_certainty(ctx) -> None:
    """Doubles only: which of the four players are still known to be the same person."""
    from streamlit_app.services import doubles_identity_evidence_service as DIE
    evaluation = DIE.evaluate(ctx.get("analysis"), ctx.get("frames"))
    if evaluation["state"] == DIE.NOT_APPLICABLE:
        return
    st.subheader("Doubles identity certainty")
    if not evaluation["available"]:
        st.info(evaluation["message"])
        return
    if evaluation["any_uncertain"]:
        st.warning("The identity of %d of the four players is uncertain for part of this "
                   "video: partners overlapped or one hid the other, and nothing measured "
                   "says which is which afterwards. Their identities were not swapped or "
                   "re-guessed." % len(evaluation["uncertain_players"]))
    else:
        st.success("No partner overlap or hand-over put any of the four identities in doubt.")
    st.dataframe(DIE.rows_for_table(evaluation), width="stretch", hide_index=True)
    st.caption("Experimental. A flag means the two partners could have been confused from "
               "that frame, not that they were. %s Checked on generated scenes only."
               % evaluation["recovery_rule"])


def render(ctx) -> None:
    analysis = ctx.get("analysis")
    st.caption("When the AI cannot tell who a player is, it asks instead of guessing. Your "
               "answer is kept as an anchor; nothing you have not confirmed is shown as "
               "certain.")
    if not analysis:
        st.info("No analysis is loaded. Load or run an analysis first.")
        return
    _doubles_certainty(ctx)
    from streamlit_app.dashboard.components import identity_warnings as IW
    IW.show(ctx, detail=True)
    doc = IRS.review_resolution(analysis)
    if doc is None:
        st.info("Assisted identity has not been run for this video yet. It resolves the "
                "players again with the persistent identity manager on a working copy - "
                "the production analysis is not changed, and perception is not re-run.")
        if st.button("Run assisted identity", key="idr_run"):
            with st.spinner("Resolving player identity..."):
                IRS.run(analysis)
            st.rerun()
        return
    s = IRS.status_summary(doc)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("AI inferred", s["ai_inferred"], help="segments the system identified itself")
    c2.metric("AI uncertain", s["ai_uncertain"], help="segments it will not guess")
    c3.metric("User confirmed", s["user_confirmed"], help="segments a person answered for")
    c4.metric("Not a player", s["not_a_player"])
    rv = IRS.review(doc)
    items = rv.get("items") or []
    if not items:
        st.success("Nothing to review: every player segment long enough to matter is either "
                   "identified or already answered.")
    else:
        st.subheader("We couldn't confidently identify this player.")
        labels = [f"Track {it['track_id']} · {it['duration_s']:.1f} s · frames "
                  f"{it['start_frame']}-{it['end_frame']} · "
                  f"{(it['reasons'] or ['UNCERTAIN'])[0]}" for it in items]
        pick = st.selectbox(f"Uncertain segments ({rv.get('pending_segments')} pending, "
                            f"longest first)", list(range(len(items))),
                            format_func=lambda i: labels[i], key="idr_item")
        it = items[pick]
        _show_frames(doc.get("video"), it["representative_frames"])
        if it.get("suggestions"):
            st.caption("The system's best guesses (not decisions): " + ", ".join(
                f"{s_['player_id']} ({s_['identity_score']})" for s_ in it["suggestions"]))
        with st.expander("Who could it be? Reference frames of each player", expanded=False):
            for o in rv.get("player_options") or []:
                st.markdown(f"**{o['label']}**")
                _show_frames(doc.get("video"), o.get("reference_frames") or [], cols=3)
        options = IRS.choices(doc)
        choice = st.radio("This player is", options, index=None, key="idr_choice",
                          horizontal=True)
        who = st.text_input("Confirmed by", value="user", key="idr_who")
        if st.button("Confirm", key="idr_confirm", disabled=choice is None or not who.strip()):
            IRS.confirm(doc, it["track_segment_id"], choice, who.strip(),
                        [f["frame"] for f in it["representative_frames"]])
            with st.spinner("Applying your answer..."):
                IRS.run(analysis)
            st.rerun()
    recorded = IRS.answers(doc)
    if recorded:
        with st.expander(f"Your answers ({len(recorded)})", expanded=False):
            for r in recorded:
                target = (r.get("target_player_label") or
                          {"NEW_PLAYER": "a new player", "IGNORE": "not a player",
                           "REVOKE": "withdrawn"}.get(r["decision"], r["decision"]))
                st.markdown(f"- `{r['track_segment_id']}` → **{target}** · "
                            f"{r['confirmed_by']} · {r['confirmed_at']} · *{r['status']}*")
    st.caption("Identity here is NOT validated against human-verified ground truth. Answers "
               "apply to this video only; nothing is linked across videos without your "
               "confirmation.")
