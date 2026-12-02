"""
Shared UI pieces: banners, error rendering, stage flow, evidence panels.

ERRORS ARE SENTENCES, NOT STACK TRACES.
    `error_box()` renders a known failure code as a sentence a user can act on, and hides
    the technical detail behind an expander. A traceback on the page tells a normal user
    nothing and tells an attacker about the filesystem.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                # noqa: E402
from streamlit_app.services import pipeline_service as PS                # noqa: E402
from streamlit_app.ui import status_badges as SB                         # noqa: E402
from streamlit_app.ui import tables as TB                                # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

CSS = """
<style>
 .banner{border-left:4px solid #9a6700;background:#fff8e6;padding:11px 15px;
         border-radius:4px;margin:8px 0 14px}
 .banner-bad{border-left:4px solid #cf222e;background:#fff0ef;padding:11px 15px;
             border-radius:4px;margin:8px 0 14px}
 .banner-ok{border-left:4px solid #1a7f37;background:#eefbf1;padding:11px 15px;
            border-radius:4px;margin:8px 0 14px}
 .banner-info{border-left:4px solid #0969da;background:#eef6ff;padding:11px 15px;
              border-radius:4px;margin:8px 0 14px}
 @media (prefers-color-scheme: dark){
   .banner{background:#2b2200}.banner-bad{background:#2d1214}
   .banner-ok{background:#0c2a15}.banner-info{background:#0b1f33}
   .muted,.note{color:#8b949e}}
 .flow-row{display:flex;gap:13px;align-items:flex-start}
 .flow-rail{width:24px;display:flex;flex-direction:column;align-items:center;flex:none}
 .flow-dot{width:21px;height:21px;border-radius:50%;color:#fff;display:flex;
           align-items:center;justify-content:center;font-size:.7rem;font-weight:700;
           flex:none}
 .flow-rail:after{content:"";flex:1;width:2px;background:rgba(128,128,128,.26);
                  min-height:12px}
 .flow-row:last-child .flow-rail:after{background:transparent}
 .flow-body{padding-bottom:13px;flex:1;min-width:0}
 .flow-detail{margin-top:4px;font-size:.82rem;font-variant-numeric:tabular-nums;
              background:rgba(128,128,128,.09);padding:5px 9px;border-radius:5px}
 .kv{display:inline-block;margin-right:13px;white-space:nowrap}
 .kv b{font-weight:600}
 .card{border:1px solid rgba(128,128,128,.26);border-radius:8px;padding:11px 14px;
       margin-bottom:9px}
</style>
"""


def inject_css() -> None:
    st.markdown(SB.CSS + TB.CSS + CSS, unsafe_allow_html=True)


def banner(text: str, kind: str = "") -> None:
    st.markdown(f'<div class="banner{SAFE.css(kind)}">{SAFE.fragment(text)}</div>',
                unsafe_allow_html=True)


def not_validated_notice() -> None:
    banner("<b>Running is not the same as validated.</b> "
           "<span class='muted'>Every downstream component here executes. None of their "
           "output has been compared to a human label, because no human label exists in "
           "this repository. Movement and tracking are MEASURED; contact, shot and rally "
           "figures are NOT_VALIDATED.</span>")


def error_box(code: str, detail: str = "", log: Optional[Sequence[str]] = None) -> None:
    """A failure a user can read, with the technical detail folded away."""
    message = PS.ERROR_MESSAGES.get(code, "The operation could not be completed.")
    st.markdown(f'<div class="banner-bad">{SB.badge(code)} &nbsp;{SAFE.text(message)}</div>',
                unsafe_allow_html=True)
    if detail or log:
        with st.expander("Technical diagnostics"):
            if detail:
                st.code(str(detail)[:2000])
            if log:
                st.code("\n".join(list(log)[-25:])[:4000])


def require(condition: bool, code: str, detail: str = "") -> bool:
    """Render an error and return False, so a page can stop cleanly."""
    if condition:
        return True
    error_box(code, detail)
    return False


# ============================================================ the stage flow
_MARKS = {"done": ("#1a7f37", "✓"), "running": ("#0969da", "●"),
          "waiting": ("#8b949e", "○"), "skipped": ("#57606a", "–"),
          "empty": ("#9a6700", "!")}


def stage_flow(stages: Dict[str, Any], upload_detail: str = "",
               validation_detail: str = "", llm_state: str = "waiting") -> None:
    """
    The pipeline as a vertical flow.

    One pass, not fifteen. The pipeline traverses the video once and runs every stage on
    each frame; this list reports what each stage produced. A stage-shaped progress bar
    would imply fifteen traversals and misdescribe both the cost and the failure modes.
    """
    html = ""
    for i, (key, label, evidence) in enumerate(PS.STAGES, start=1):
        if key == "upload":
            state, detail = ("done" if upload_detail else "waiting"), upload_detail
        elif key == "video_validation":
            state, detail = ("done" if validation_detail else "waiting"), validation_detail
        elif key == "llm":
            state, detail = llm_state, ""
        else:
            s = stages.get(key)
            if s is None:
                state, detail = "waiting", ""
            elif s.get("reached"):
                state, detail = "done", _counts(s)
            else:
                state = "empty"
                detail = (_counts(s) or "") + (
                    '<div class="muted">this stage ran and produced nothing on this '
                    'footage. That is an outcome, not a failure.</div>')
        colour, glyph = _MARKS.get(state, _MARKS["waiting"])
        html += (f'<div class="flow-row"><div class="flow-rail">'
                 f'<span class="flow-dot" style="background:{SAFE.attr(colour)}">{SAFE.text(glyph)}</span>'
                 f'</div><div class="flow-body">'
                 f'<div><b>{i}. {SAFE.text(label)}</b> &nbsp;{SB.badge(evidence)}</div>'
                 f'{f"<div class=flow-detail>{SAFE.fragment(detail)}</div>" if detail else ""}'
                 f'</div></div>')
    st.markdown(html, unsafe_allow_html=True)


def _counts(stage: Dict[str, Any]) -> str:
    bits = "".join(f'<span class="kv">{k.replace("_", " ")} <b>{v}</b></span>'
                   for k, v in (stage.get("counts") or {}).items())
    if stage.get("note"):
        bits += f'<div class="muted" style="margin-top:4px">{stage["note"]}</div>'
    return bits


# ============================================================ evidence panel
def evidence_panel(cells: Sequence[Dict[str, Any]], title: str = "Evidence",
                   expanded: bool = False) -> None:
    """Every metric with its status, source and id, grouped by status and never merged."""
    bundle = EV.bundle(cells)
    with st.expander(f"{title} — {len(cells)} metrics", expanded=expanded):
        TB.status_counts(bundle["counts"])
        for status, group in sorted(bundle["by_status"].items(),
                                    key=lambda kv: -len(kv[1])):
            st.markdown(f"{SB.badge(status)} &nbsp;<span class='muted'>"
                        f"{SAFE.text(SB.meaning(status))}</span>", unsafe_allow_html=True)
            TB.evidence_table(group)
        st.caption(bundle["sections_never_flattened"])


def quality_flags(flags: Sequence[Dict[str, Any]]) -> None:
    """Data-quality warnings, shown rather than filtered."""
    if not flags:
        return
    st.subheader("Data quality")
    for f in flags:
        kind = "-bad" if f.get("severity") == "HIGH" else ""
        who = f" · {f['player']}" if f.get("player") else ""
        banner(f"<b>{f.get('severity')} · {f.get('flag')}</b>{who}<br>"
               f"{f.get('detail')}.<br>"
               f"<span class='muted'>{f.get('meaning')}</span>", kind)


def no_analysis_notice() -> None:
    banner("No analysis yet. <span class='muted'>Open <b>Video Analysis</b>, upload a "
           "video and press <b>Start analysis</b>. Every page below reads from that "
           "one run.</span>", "-info")


def throughput_note(analysis: Dict[str, Any], source_fps: Optional[float]) -> None:
    measured = analysis.get("fps_end_to_end")
    st.caption(f"Processing {EV.render_value(measured, 'MEASURED', 'FPS')} · source "
               f"{EV.render_value(source_fps, 'MEASURED', 'FPS')}. "
               f"No real-time claim is made: this runs at roughly a tenth of source rate, "
               f"and the shuttle detector alone costs about 203 ms per frame.")
