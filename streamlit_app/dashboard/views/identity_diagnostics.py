"""
🔎 Identity diagnostics - an ENGINEERING page (not in the navigation; `?section=identity_diagnostics`).

Why were two track segments linked, and why did the system abstain? It shows the multi-cue
diagnostic records written by scripts/hybrid_multicue_diagnose.py: per identity decision its
status, candidate, jersey-number / printed-name / shoe evidence, supporting and contradicting
cues, evidence frames and reason codes; per crossing the cue proposal and why it was or was not
used; cut-link proposals and identities whose pieces carry two different texts. It only READS
those files - no OCR, no video decode, no identity change. Read names are personal data: this
page is for engineers investigating a decision.
"""
from __future__ import annotations

import glob
import json
import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

DIAG_DIR = os.path.join(ROOT, "outputs", "hybrid_identity", "multicue", "diagnostics")


def mask(text) -> str:
    """Read names and numbers are personal data: the page shows a stable token, never the
    text (the engineering files keep it, for the people allowed to read them)."""
    if text in (None, "", "-"):
        return "-"
    import hashlib
    s = str(text)
    if ":" in s:                                     # a fusion key "player_name:SHETTY"
        kind, _, val = s.partition(":")
        return f"{kind}#{hashlib.sha256(val.encode()).hexdigest()[:6]}"
    return "text#" + hashlib.sha256(s.encode()).hexdigest()[:6]


def _files():
    return sorted(glob.glob(os.path.join(DIAG_DIR, "*.json")))


def _cue(entries):
    if not entries:
        return "-"
    e = entries[0]
    v = mask(e.get("value")) if e.get("value") else None
    return f"{e.get('state')}" + (f": {v}" if v else "") + \
        (f" ({e.get('views')} views)" if e.get("views") else "")


def render(ctx) -> None:
    st.caption("Engineering diagnostics: why identity decisions were made or withheld. "
               "Read-only. Read names and numbers are shown only as tokens.")
    files = _files()
    if not files:
        st.info("No diagnostics yet. Run python scripts/hybrid_multicue_diagnose.py "
                "--clip <clip> --provider <qwen|easyocr>.")
        return
    pick = st.selectbox("Diagnostics file", files, format_func=os.path.basename,
                        key="idiag_file")
    try:
        doc = json.load(open(pick, encoding="utf-8"))
    except (OSError, ValueError) as exc:
        st.error(f"Unreadable diagnostics file: {exc}")
        return
    mc = doc.get("multi_cue") or {}
    st.markdown(f"**{doc.get('clip')}** · provider `{doc.get('provider')}` · "
                f"resolver `{doc.get('resolver_version')}` · {doc.get('note')}")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Decisions", len(mc.get("diagnostics") or []))
    c2.metric("Crossings", len(mc.get("events") or {}))
    c3.metric("Cue proposals applied", len(mc.get("applied") or []))
    c4.metric("Possible false merges", len(mc.get("identity_checks") or []))
    st.caption(f"Status {mc.get('status')} · applied to crossings: "
               f"{mc.get('applied_to_crossings')} ({mc.get('apply_why')}) · roster: "
               f"{mc.get('roster') or 'none'}")
    st.subheader("Crossings")
    rows = []
    for eid, e in sorted((mc.get("events") or {}).items()):
        rows.append({"event": eid, "proposal": e.get("proposal") or "-",
                     "status": e.get("status"), "decidable": e.get("decidable"),
                     "reasons": ", ".join(e.get("reasons") or []),
                     "evidence frames": len(e.get("evidence_frames") or [])})
    st.dataframe(rows, hide_index=True, width="stretch")
    if mc.get("identity_checks"):
        st.subheader("Identities whose pieces carry different texts")
        st.dataframe([dict(c, keys=[mask(k) for k in c.get("keys") or []])
                      for c in mc["identity_checks"]], hide_index=True, width="stretch")
    if mc.get("cut_links"):
        st.subheader("Links proposed across camera cuts (not applied)")
        st.dataframe([dict(c, key=mask(c.get("key"))) for c in mc["cut_links"]],
                     hide_index=True, width="stretch")
    if mc.get("user_cue_conflicts"):
        st.subheader("Where a person's answer overrode the cues (for review)")
        st.dataframe(mc["user_cue_conflicts"], hide_index=True, width="stretch")
    st.subheader("Decisions")
    only = st.checkbox("Only decisions without an identity", key="idiag_only")
    drows = []
    for d in mc.get("diagnostics") or []:
        if only and d.get("decision_status") != "UNRESOLVED":
            continue
        drows.append({"segment": d["identity_segment_id"], "frames": str(d.get("frames")),
                      "status": d.get("decision_status"),
                      "candidate": d.get("candidate_player_id") or "-",
                      "number": _cue(d.get("jersey_number")),
                      "name": _cue(d.get("player_name")),
                      "shoes": _cue(d.get("shoes")),
                      "supporting": len(d.get("supporting_cues") or []),
                      "contradicting": len(d.get("contradicting_cues") or []),
                      "reasons": ", ".join(d.get("reason_codes") or [])})
    st.dataframe(drows, hide_index=True, width="stretch")
    seg = st.selectbox("Full record", [r["segment"] for r in drows] or ["-"],
                       key="idiag_seg")
    rec = next((d for d in mc.get("diagnostics") or [] if d["identity_segment_id"] == seg),
               None)
    if rec:
        st.markdown(f"**{rec['identity_segment_id']}** · track segment "
                    f"{rec.get('track_segment_id')} · frames {rec.get('frames')} · "
                    f"{rec.get('decision_status')} ({rec.get('decision_source')}) · "
                    f"candidate {rec.get('candidate_player_id') or '-'}")
        st.caption(f"resolver {rec.get('resolver_version')} · roster "
                   f"{rec.get('roster_version') or 'none'} · {rec.get('calibration_status')}")
        cue_rows = []
        for cue in ("jersey_number", "player_name", "shoes"):
            for e in rec.get(cue) or []:
                cue_rows.append({"cue": cue, "piece": str(e.get("frames")),
                                 "state": e.get("state"), "value": mask(e.get("value")),
                                 "views": e.get("views"),
                                 "roster": e.get("roster_status") or "-"})
        st.dataframe(cue_rows, hide_index=True, width="stretch")
        for title, key in (("Supporting", "supporting_cues"),
                           ("Contradicting", "contradicting_cues")):
            items = rec.get(key) or []
            st.markdown(f"**{title} cues:** " + ("; ".join(
                f"{i.get('cue')} {mask(i.get('key')) if i.get('key') else i.get('check') or ''}"
                .strip()
                for i in items) or "none"))
        st.markdown("**Reason codes:** " + ", ".join(rec.get("reason_codes") or []))
        st.caption("Evidence frames: " + (", ".join(str(f) for f in
                                                    rec.get("evidence_frames") or []) or
                                          "none"))
