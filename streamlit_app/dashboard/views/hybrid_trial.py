"""
The real-user trial screen (NON-PRODUCTION trial instances only; reports/HYBRID_IDENTITY_REAL_USER_TRIAL.md).

Reached at `?section=whoami` when the process runs the trial configuration
(HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml). Flow: study code -> participant
information and consent -> neutral instructions -> the frozen items in this participant's random
order (pictures pinned by sha256) -> optional "how sure are you" -> change any earlier answer ->
finish or stop at any time. Every action is an append-only record in the trial store
(src/identity/hybrid/trial.py). Nothing here names a model outcome, a category, a score or a
tracker id, and nothing here can reach production identity data.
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
from src.identity.hybrid import resolver as R                              # noqa: E402
from src.identity.hybrid import service as HSV                             # noqa: E402
from src.identity.hybrid import trial as TR                                # noqa: E402
from streamlit_app.services import hybrid_identity_service as HIS          # noqa: E402

TOKEN, SID, STARTED = "trial_token", "trial_sid", "trial_started"
CONFIDENCE = {"Not sure": 1, "Fairly sure": 2, "Very sure": 3}
# the same explanations the production review card gives (service.review_card), without its
# remark about the system, which would hint at a model outcome
EXPLAIN = {Q.CONTINUITY: "Each group of pictures is one moment of the same tracked box. Answer "
                         "whether it is the same person in every moment.",
           Q.CROSSING: "The two players crossed here. The boxes numbered 1 and 2 in the short "
                       "sequence mark Player 1 and Player 2."}
MEANING = {Q.NO_SWAP: "Nobody swapped: Player 1 after is Player 1 before, and the same for "
                      "Player 2.",
           Q.SWAPPED: "They swapped: Player 1 after is the person who was Player 2 before, and "
                      "the other way round."}
INSTRUCTIONS = """
**How this works**

- Each question shows pictures from a badminton video and asks either *"Is this the same player
  in all of these pictures?"* or *"Did these two players swap places here?"*.
- Answer from what you see in the pictures. If they do not let you tell, choose **I can't tell** -
  that is a useful answer, not a failure.
- You can say how sure you are (optional), change an earlier answer at any time, and stop at any
  time.
"""


def _sign_out(msg=None):
    for k in (TOKEN, SID, STARTED):
        st.session_state.pop(k, None)
    if msg:
        st.info(msg)


def _row(images):
    if not images:
        st.caption("No picture available.")
        return
    cols = st.columns(len(images))
    for c, im in zip(cols, images):
        c.image(os.path.join(ROOT, im["path"]), width="stretch")


def _item(ts, tok, sid, it):
    st.subheader(f"Question {it['position']} of {it['of']}")
    st.write(f"**{it['question']}**")
    st.caption(EXPLAIN[it["kind"]])
    if it["kind"] == Q.CONTINUITY:
        groups = {}
        for im in it["images"]:
            groups.setdefault(im["label"], []).append(im)
        for lab, ims in groups.items():
            st.markdown(f"**{lab}** · {ims[0]['time_s']:.1f} s")
            _row(ims)
    else:
        for n in (1, 2):
            c1, c2 = st.columns(2)
            with c1:
                st.markdown(f"**Player {n} before**")
                _row([im for im in it["images"] if im["label"] == f"Player {n} before"])
            with c2:
                st.markdown(f"**Player {n} after**")
                _row([im for im in it["images"] if im["label"] == f"Player {n} after"])
        st.markdown("**The moment they crossed**")
        _row(it.get("sequence") or [])
    conf = None
    if HIS.configuration()["trial"].get("ask_confidence"):
        pick = st.radio("How sure are you? (optional)", list(CONFIDENCE), index=None,
                        horizontal=True, key=f"tconf_{sid}_{it['item_id']}")
        conf = CONFIDENCE.get(pick)
    for ch in it["choices"]:
        if MEANING.get(ch["choice"]):
            st.caption(MEANING[ch["choice"]])
        if st.button(ch["label"], key=f"tans_{sid}_{it['item_id']}_{ch['choice']}"):
            ts.answer(tok, sid, it["item_id"], ch["choice"], conf)
            st.rerun()


def _changes(ts, tok, sid):
    done = [a for a in ts.answered_items(tok, sid) if a["choice"] in TR.LABELS[
        a["item"]["kind"]]]
    if not done:
        return
    with st.expander(f"Change an earlier answer ({len(done)} answered)"):
        for a in done:
            labels = {c["choice"]: c["label"] for c in a["item"]["choices"]}
            st.markdown(f"{a['question']} - you said **{a['label']}**")
            imgs = a["item"]["images"][:4]
            _row(imgs)
            other = [c for c in labels if c != a["choice"]]
            pick = st.selectbox("New answer", other, format_func=labels.get,
                                key=f"tchg_sel_{sid}_{a['item_id']}")
            if st.button("Change my answer", key=f"tchg_{sid}_{a['item_id']}"):
                ts.change_answer(tok, sid, a["item_id"], pick)
                st.rerun()
            st.divider()


def render(ctx) -> None:
    try:
        ts = HIS.trial_service()
    except (TR.TrialError, HC.HybridConfigError) as exc:
        st.warning(f"The study is not available: {exc}")
        return
    st.caption(f"Player identity study (non-production) · build {TR.TRIAL_VERSION} · "
               f"items {ts.manifest_sha256[:8]} · resolver {R.RESOLVER_VERSION} · "
               f"code {HC.code_fingerprint()[:8]}")
    tok = st.session_state.get(TOKEN)
    if not tok:
        st.subheader("Player identity study")
        with st.form("trial_login", clear_on_submit=True):
            t = st.text_input("Your study code", type="password")
            go = st.form_submit_button("Continue")
        if go:
            try:
                ts._participant(t)
                st.session_state[TOKEN] = t
                st.rerun()
            except (HSV.HybridError, TR.TrialError):
                st.error("That code is not valid for this study.")
        return
    try:
        p = ts._participant(tok)
    except (HSV.HybridError, TR.TrialError):
        _sign_out("Please sign in again.")
        return
    if not ts.has_consented(p["participant_id"]):
        txt = ts.cfg["trial"]["consent_text"]
        with open(TR._abs(txt), encoding="utf-8") as fh:
            st.markdown(fh.read())
        c1, c2 = st.columns(2)
        if c1.button("I agree", key="trial_agree"):
            ts.consent(tok, True)
            st.rerun()
        if c2.button("I do not agree", key="trial_disagree"):
            ts.consent(tok, False)
            _sign_out("Thank you. Nothing will be asked and nothing more is recorded.")
        return
    sid = st.session_state.get(SID) or ts.current_session(tok)
    if not sid:
        st.markdown(INSTRUCTIONS)
        if st.button("Start", key="trial_start"):
            try:
                st.session_state[SID] = ts.start_session(tok)
                st.rerun()
            except TR.TrialRefused as exc:
                st.error(f"The study cannot start yet: {exc}")
        return
    st.session_state[SID] = sid
    try:
        it = ts.next_item(tok, sid)
    except TR.TrialRefused as exc:
        st.session_state.pop(SID, None)
        st.info(f"This session has ended ({exc}). Thank you.")
        return
    if it is None:
        st.success("That was the last question. You can still change an answer below.")
        _changes(ts, tok, sid)
        if st.button("Finish", key="trial_finish"):
            ts.finish(tok, sid)
            _sign_out("Thank you for taking part.")
        return
    _item(ts, tok, sid, it)
    st.divider()
    _changes(ts, tok, sid)
    if st.button("Stop here", key="trial_stop"):
        ts.finish(tok, sid, stopped_early=True)
        _sign_out("Thank you - your answers so far are kept.")
