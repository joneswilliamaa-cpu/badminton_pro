"""
👤 Player Identity — jersey number, colours, crops and identity state.

Every attribute carries its own status. A shoe colour that could not be seen shows
UNAVAILABLE, never a colour; a jersey number read on one frame shows AMBIGUOUS with its
candidates, never the candidate.

Nothing here is VALIDATED, and nothing can be: no human has annotated a jersey number or a
shirt colour in this repository, so the strongest any attribute reaches is MEASURED.
"""
from __future__ import annotations

import glob
import json
import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.components import player_identity_evidence as PIEV               # noqa: E402
from src.components import player_identity_llm as PL                      # noqa: E402
from src.components import player_identity_registry as PR                 # noqa: E402
from src.eval import player_identity_evaluation as PIE                    # noqa: E402
from streamlit_app.services import evidence_service as EV                 # noqa: E402
from streamlit_app.services import session_service as SS                  # noqa: E402
from streamlit_app.ui import components as C                              # noqa: E402
from streamlit_app.ui import status_badges as SB                          # noqa: E402
from streamlit_app.ui import tables as TB                                 # noqa: E402

st.set_page_config(page_title="Player Identity", page_icon="👤", layout="wide")
C.inject_css()
SS.init(st.session_state)

st.title("👤 Player Identity")

C.banner("<b>Observed appearance, not identification.</b> "
         "<span class='muted'>This subsystem reads what is visible on a track: a number "
         "if the kit carries one, garment colours, a crop and a colour descriptor. "
         "Nothing here identifies a person, and no attribute has been checked against a "
         "human label, so the strongest any of them reaches is MEASURED.</span>")


@st.cache_data(ttl=600, show_spinner=False)
def _runs():
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, "outputs", "player_identity",
                                           "*.json"))):
        if os.path.basename(p) in ("verification.json", "negative_control.json"):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                out.append((os.path.basename(p), json.load(f)))
        except (OSError, ValueError):
            continue
    return out


runs = _runs()
if not runs:
    C.banner("No identity run has been produced yet. "
             "<span class='muted'>The component is <b>disabled by default</b>; it must be "
             "enabled explicitly for a run, and production mode is refused outright."
             "</span>", "-info")
    st.stop()

name = st.selectbox("Analysis", [n for n, _ in runs], key="pi_run")
out = dict(runs)[name]
records = out.get("records") or []

m = st.columns(5)
m[0].metric("Tracks", EV.render_value(len(records), "MEASURED"))
m[1].metric("Frames sampled", EV.render_value(out.get("frames_sampled"), "MEASURED"))
m[2].metric("Validated attributes", "0")
m[3].markdown("**Mode**<br>" + SB.badge(out.get("mode", "experimental").upper()
                                        if out.get("mode") != "experimental"
                                        else "NOT_VALIDATED"), unsafe_allow_html=True)
model = PL.verify_model()
m[4].markdown("**LLM**<br>" + SB.badge("READY" if model.get("available")
                                       else model.get("state", "MODEL_ABSENT")),
              unsafe_allow_html=True)
st.caption(f"Declared model `{PL.DECLARED_MODEL}`. There is no fallback: an absent model "
           f"gives MODEL_ABSENT and a mismatched one gives MODEL_IDENTITY_MISMATCH.")

ocr = out.get("ocr_backend") or {}
if not ocr.get("available"):
    C.banner("<b>No OCR backend.</b> <span class='muted'>Every jersey number is "
             "UNAVAILABLE. Numbers are not guessed from pixel heuristics.</span>", "-bad")

# ==================================================================== per track
st.subheader("Tracks")
for rec in records:
    label = str(rec.get("scoped_track_id", "")).rsplit(":", 1)[-1]
    attrs = rec.get("attributes") or {}
    jersey = attrs.get("jersey_number") or {}
    title = (f"Player #{jersey['value']}"
             if jersey.get("status") == PIEV.MEASURED and jersey.get("value") is not None
             else f"Track {label}")

    st.markdown(f"### {title} &nbsp;{SB.badge(rec.get('identity_status'))}",
                unsafe_allow_html=True)

    cols = st.columns(4)
    for col, key, human in zip(cols,
                               ("jersey_number", "shirt_color", "shorts_color",
                                "shoe_color"),
                               ("Jersey Number", "Shirt", "Shorts", "Shoes")):
        a = attrs.get(key) or {}
        col.metric(human, EV.render_value(a.get("value"), a.get("status")))
        col.markdown(SB.badge(a.get("status")), unsafe_allow_html=True)
        if a.get("candidates"):
            col.caption(f"candidates: {a['candidates']}")

    rows = []
    for key, a in attrs.items():
        rows.append([
            key,
            f'<span class="cell">{EV.render_value(a.get("value"), a.get("status"))}</span>',
            SB.badge(a.get("status")),
            f'<span class="cell">{EV.render_value(a.get("confidence"), "MEASURED" if a.get("confidence") is not None else "UNAVAILABLE")}</span>',
            f'<span class="muted">{a.get("source_frame_range")}</span>',
            f'<span class="muted">{a.get("evidence_id", "")}</span>',
            f'<span class="muted">{a.get("extraction_method", "")}</span>'])
    with st.expander(f"Evidence for {title}"):
        TB.html_table(["Attribute", "Value", "Status", "Confidence", "Frames",
                       "Evidence ID", "Method"], rows)
        for key, a in attrs.items():
            if a.get("note") and a.get("status") != PIEV.MEASURED:
                st.caption(f"**{key}** — {a['note']}")

        ap = rec.get("appearance") or {}
        st.markdown("**Appearance descriptor** "
                    + SB.badge(ap.get("status", "UNAVAILABLE")), unsafe_allow_html=True)
        TB.html_table(["Property", "Value"],
                      [["Kind", f"<b>{ap.get('embedding_kind')}</b>"],
                       ["Dimension", str(ap.get("embedding_dimension"))],
                       ["Vectors used", str(ap.get("used"))],
                       ["Internal consistency", str(ap.get("internal_consistency"))],
                       ["Digest", f"<span class='muted'>{ap.get('embedding_digest')}</span>"]])
        st.caption("A colour-structure descriptor, not a learned re-identification model. "
                   "Two players in the same team kit will score highly, which is the "
                   "limit of what colour can tell you. Prohibited uses: "
                   + ", ".join(ap.get("prohibited_uses") or []) + ".")

        crops = rec.get("crops") or []
        if crops:
            st.markdown("**Evidence crops**")
            TB.html_table(["Frame", "Box", "Quality", "Crop digest"],
                          [[str(c.get("frame_index")), str(c.get("bounding_box")),
                            SB.badge(c.get("quality")),
                            f"<span class='muted'>{c.get('crop_digest')}</span>"]
                           for c in crops])
            st.caption("The exact frames the evidence came from. Crops are "
                       "content-addressed, so a referenced crop can be found again and "
                       "verified.")

        b = rec.get("buffer") or {}
        st.caption(f"Buffer: {b.get('observations')} observations, "
                   f"{b.get('dropped')} dropped at the cap, "
                   f"{b.get('unusable_crops')} unusable crops, bounded="
                   f"{b.get('bounded')}.")

# ==================================================================== registry
st.divider()
st.subheader("Identity registry")
reg = out.get("registry") or {}
r = st.columns(4)
r[0].metric("Tracks", EV.render_value(reg.get("tracks"), "MEASURED"))
r[1].metric("Conflicts", EV.render_value(reg.get("conflict_count"), "MEASURED"))
r[2].metric("Validated identities", "0")
r[3].markdown("**Cross-video**<br>"
              + SB.badge("REFUSED" if not reg.get("cross_video_allowed") else "ENABLED"),
              unsafe_allow_html=True)
TB.html_table(["Identity state", "Tracks"],
              [[SB.badge(k), f'<span class="cell">{v}</span>']
               for k, v in (reg.get("identity_states") or {}).items()])
if reg.get("conflicts"):
    st.markdown("**Conflicts**")
    for c in reg["conflicts"]:
        C.banner(f"<b>{c.get('kind')}</b><br>{c.get('meaning')}", "-bad")
st.caption(reg.get("reading_rule", ""))

# ==================================================================== ask
st.divider()
st.subheader("Ask about identity or appearance")
st.caption("Supported: jersey number, shirt/shorts/shoe colour, which player is wearing a "
           "colour. Refused: brand, nationality, name, fitness, emotion, skill.")
q = st.text_input("Question", "Which player is wearing black?", key="pi_q")
if st.button("Ask", key="pi_ask"):
    registry = PR.PlayerIdentityRegistry(out.get("video_id", "video"))
    for rec in records:
        registry.assign(rec["track_id"], rec["attributes"]["jersey_number"],
                        (rec["attributes"]["jersey_number"] or {}).get(
                            "source_frame_range"))
    ans = PL.answer(q, registry, records)
    st.markdown(f"**Intent** {SB.badge(ans.get('intent'))} &nbsp; "
                f"**Status** {SB.badge(ans.get('status'))}", unsafe_allow_html=True)
    if ans.get("reason"):
        st.caption(ans["reason"])
    g = ans.get("grounded")
    if g:
        st.markdown("**Grounded answer** " + SB.badge("MEASURED")
                    + " <span class='muted'>computed from evidence, not generated</span>",
                    unsafe_allow_html=True)
        for line in g["lines"]:
            st.markdown(f"- {line['text']} "
                        f"<span class='muted'>`{line['evidence_id']}`</span>",
                        unsafe_allow_html=True)
        if g.get("unavailable"):
            st.caption("Not stated because it was not observed: "
                       + ", ".join(f"`{u['attribute']}` ({u['status']})"
                                   for u in g["unavailable"]))
        st.caption(g["what_this_will_not_say"])
    if ans.get("candidates"):
        st.caption(f"candidates: {ans['candidates']}")

# ==================================================================== validation
st.divider()
st.subheader("Validation state")
ev = PIE.evaluate(records, [], [], policy_locked=False)
v = st.columns(3)
v[0].markdown("**Evaluation**<br>" + SB.badge(ev["state"]), unsafe_allow_html=True)
v[1].metric("Human annotations", "0")
v[2].markdown("**Promotion**<br>" + SB.badge(ev["promotion_state"]),
              unsafe_allow_html=True)
for b in ev["blockers"]:
    st.markdown(f"- {b}")
st.caption(ev["not_measured_is_not_failure"] + " " +
           ev["corpus"]["why_this_cannot_be_synthesised"])

with st.expander("What the extractor emitted, by status"):
    TB.html_table(["Attribute", "Distribution"],
                  [[k, ", ".join(f"{SB.badge(s)} {n}" for s, n in v.items())]
                   for k, v in ev["extractor_output_distribution"].items()])
    st.caption(ev["distribution_note"])
