"""
🙋 Help us identify you - the hybrid identity layer's one-question-at-a-time screen.

    "Which player are you?"   "Is this you?"   "Are these all you?"
    (policy v4, about any player) "Is this the same player in all of these pictures?"
                                  "Did these two players swap places here?"

It asks only when the system is not confident, never more than the per-video budget, and never
the same thing twice. The user never sees a score, a candidate, a model or a tracker id: only
pictures of a person, a plain question, and plain labels (High confidence / Confirmed by you /
Needs your help / Unknown). Off unless config/hybrid_identity.yaml says rollout: hybrid; the
production identity and analytics are never changed by this screen.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.identity.hybrid import config as HC                               # noqa: E402
from src.identity.hybrid import questions as Q                             # noqa: E402
from src.identity.hybrid import service as HSV                             # noqa: E402
from streamlit_app.services import hybrid_identity_service as HIS          # noqa: E402
from streamlit_app.services import identity_review_service as IRS          # noqa: E402

TOKEN_KEY = "hid_token"
BUTTONS = {Q.YES: "Yes, this is me", Q.NOT_ME: "Not me", Q.NOT_SURE: "I'm not sure"}
GROUP_BUTTONS = {Q.YES: "Yes, these are all me", Q.NOT_ME: "None of them is me",
                 Q.NOT_SURE: "I'm not sure"}
VERDICT_BUTTONS = {Q.SAME_THROUGHOUT: "Yes, the same player throughout",
                   Q.NOT_THE_SAME: "No, it is not always the same player",
                   Q.NO_SWAP: "No, they did not swap", Q.SWAPPED: "Yes, they swapped",
                   Q.NOT_SURE: "I can't tell"}
MORE_KEY = "hid_more"


def _show(imgs):
    shown = [im for im in imgs if im is not None]
    if not shown:
        st.caption("No picture available for this moment.")
        return
    cols = st.columns(len(shown))
    for c, im in zip(cols, shown):
        c.image(im, width="stretch")


def _verdict_question(svc, tok, vid, q) -> None:
    """A CONTINUITY or CROSSING question with its review card (policy v4)."""
    card = svc.review_card(tok, vid, q["question_id"])
    st.caption(card["explain"])
    video = svc.video_path(vid)
    if q["kind"] == Q.CONTINUITY:
        for item in card["items"]:
            st.markdown(f"**{item['label']}** · {item['time_s'][0]:.1f}-{item['time_s'][1]:.1f} s")
            _show(IRS.crops(video, item["frames"]))
    else:
        for p in card["people"]:
            c1, c2 = st.columns(2)
            with c1:
                st.markdown(f"**{p['label']} before**")
                _show(IRS.crops(video, p["before"]["frames"]))
            with c2:
                st.markdown(f"**{p['label']} after**")
                _show(IRS.crops(video, p["after"]["frames"]))
        st.markdown(f"**The moment they crossed** · {card['time_s'][0]:.1f}-"
                    f"{card['time_s'][1]:.1f} s")
        _show(HIS.sequence_images(video, card["sequence"]))
    for choice in q["choices"]:
        meaning = (card.get("hypotheses") or {}).get(choice)
        if meaning:
            st.caption(meaning)
        if st.button(VERDICT_BUTTONS[choice], key=f"hid_{q['question_id']}_{choice}"):
            svc.answer(tok, vid, q["question_id"], choice)
            st.rerun()


def _my_structure_answers(svc, tok, vid) -> None:
    """Earlier answers about moments, each with a way to change it (appended, never erased)."""
    hyb = svc.decisions(tok, vid)
    applied = (hyb.get("verdicts") or {}).get("applied") or {}
    if not applied:
        return
    when = {e["event_id"]: e["time_s"] for e in hyb.get("crossing_events") or []}
    dec = {d["identity_segment_id"]: d for d in hyb["decisions"]}
    for u in hyb.get("verdict_units") or []:
        ts = [dec[i] for i in u["pieces"] if i in dec]
        if ts:
            when[u["target"]] = [min(d["time_start_s"] for d in ts),
                                 max(d["time_end_s"] for d in ts)]
    st.markdown("**Your answers about moments**")
    for target, a in sorted(applied.items(), key=lambda kv: (when.get(kv[0]) or [0])[0]):
        t = when.get(target) or [0, 0]
        c1, c2 = st.columns([4, 1])
        c1.write(f"{t[0]:.0f}-{t[1]:.0f} s · you said: "
                 f"{'the same player(s)' if a['same'] else 'not the same / swapped'}")
        if c2.button("Change my answer", key=f"hid_v_{target}"):
            svc.correct_verdict(tok, vid, target, not a["same"],
                                "the user changed their answer")
            st.rerun()


def _pictures(svc, tok, vid, iid, n=4):
    frames = svc.frames(tok, vid, iid, n=n)
    imgs = IRS.crops(svc.video_path(vid), frames)
    shown = [im for im in imgs if im is not None]
    if not shown:
        st.caption("No picture available for this moment.")
        return
    cols = st.columns(len(shown))
    for c, im in zip(cols, shown):
        c.image(im, width="stretch")


def render(ctx) -> None:
    if HIS.is_trial_instance():
        from streamlit_app.dashboard.views import hybrid_trial
        hybrid_trial.render(ctx)
        return
    roll, why = HIS.rollout()
    if roll == HC.OFF:
        st.info("Player identification help is off.")
        return
    if roll != HC.HYBRID:
        st.info("Player identification runs in the background for now; nothing is asked.")
        return
    analysis = ctx.get("analysis")
    if not analysis:
        st.info("Load an analysis first.")
        return
    tok = st.session_state.get(TOKEN_KEY)
    svc = HIS.service()
    if not tok:
        with st.form("hid_login", clear_on_submit=True):
            t = st.text_input("Your sign-in code", type="password")
            go = st.form_submit_button("Continue")
        if go:
            try:
                svc.authenticate(t)
                st.session_state[TOKEN_KEY] = t
                st.rerun()
            except HSV.HybridError:
                st.error("That code is not valid.")
        return
    vid = HIS.video_for(analysis)
    if vid is None:
        st.info("This analysis has no frame records to identify players from.")
        return
    try:
        with st.spinner("Looking at the players..."):
            q = svc.question(tok, vid, more=bool(st.session_state.get(MORE_KEY)))
    except HSV.Unauthorized:
        st.session_state.pop(TOKEN_KEY, None)
        st.error("Please sign in again.")
        return
    if q is not None:
        st.subheader("Help us identify you")
        st.write(q["text"])
        if q["kind"] == Q.WHICH_PLAYER:
            for o in q["options"]:
                st.markdown(f"**{o['option']}**")
                _pictures(svc, tok, vid, o["identity_segment_id"], n=3)
                if st.button(o["option"], key=f"hid_{q['question_id']}_{o['option']}"):
                    svc.answer(tok, vid, q["question_id"], o["option"])
                    st.rerun()
            c1, c2 = st.columns(2)
            if c1.button("None of these is me", key=f"hid_{q['question_id']}_none"):
                svc.answer(tok, vid, q["question_id"], Q.NONE_OF_THESE)
                st.rerun()
            if c2.button("I'm not sure", key=f"hid_{q['question_id']}_ns"):
                svc.answer(tok, vid, q["question_id"], Q.NOT_SURE)
                st.rerun()
            return
        if q["kind"] in Q.VERDICT_KINDS:
            _verdict_question(svc, tok, vid, q)
            return
        for iid in q["identity_segment_ids"]:
            _pictures(svc, tok, vid, iid, n=4 if len(q["identity_segment_ids"]) == 1 else 2)
        labels = GROUP_BUTTONS if q["kind"] == Q.SAME_PLAYER else BUTTONS
        cols = st.columns(3)
        for c, choice in zip(cols, (Q.YES, Q.NOT_ME, Q.NOT_SURE)):
            if c.button(labels[choice], key=f"hid_{q['question_id']}_{choice}"):
                svc.answer(tok, vid, q["question_id"], choice)
                st.rerun()
        return
    if HIS.configuration()["questions"].get("continue_after_budget") and \
            not st.session_state.get(MORE_KEY):
        if st.button("Keep helping - show me more moments to check", key="hid_more_btn"):
            st.session_state[MORE_KEY] = True
            st.rerun()
    _my_structure_answers(svc, tok, vid)
    view = svc.identity(tok, vid)
    if not view["known"]:
        st.info("We could not find you in this video yet. Nothing has been guessed.")
        return
    st.success("Thanks - we know which player you are in this video.")
    for item in view["your_segments"]:
        c1, c2 = st.columns([4, 1])
        c1.write(f"{item['time_start_s']:.0f}-{item['time_end_s']:.0f} s · {item['label']}")
        if c2.button("This isn't me", key=f"hid_fix_{item['identity_segment_id']}"):
            svc.correct(tok, vid, item["identity_segment_id"], False,
                        "the user said this is not them")
            st.rerun()
    if view["needs_your_help"]:
        st.caption(f"{len(view['needs_your_help'])} moment(s) are still open; we will only "
                   f"ask if it matters.")
