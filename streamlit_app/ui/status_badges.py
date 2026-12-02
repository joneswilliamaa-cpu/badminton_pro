"""
The visual status system.

RUNTIME AND EVIDENCE ARE NEVER MERGED.
    `runtime_evidence()` renders two badges side by side and there is deliberately no
    function that combines them into one. The whole point of the pair is that "this
    component is running" and "somebody checked its output" are different claims, and the
    merged badge always drifts towards the flattering one.
"""
from __future__ import annotations

import os
import sys
from typing import Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

CSS = """
<style>
 .sbadge{display:inline-flex;align-items:center;gap:5px;padding:2px 9px;border-radius:11px;
         color:#fff;font-size:.72rem;font-weight:600;letter-spacing:.02em;
         line-height:1.5;
         /* A status must never be cut mid-word. "UNAVAILABL" is not a word anyone can
            look up, and a reader cannot tell whether it was UNAVAILABLE or something
            else. Wrapping is ugly; a truncated status is wrong. */
         white-space:normal;word-break:normal;overflow-wrap:anywhere;max-width:100%}
 .sbadge.dim{opacity:.92}
 .pair{display:inline-flex;gap:6px;flex-wrap:wrap}
 .pair .lbl{color:#57606a;font-size:.7rem;align-self:center}
 .cell{font-variant-numeric:tabular-nums}
 .muted{color:#57606a;font-size:.85rem}
 .note{color:#57606a;font-size:.78rem;font-style:italic}
</style>
"""


def badge(status: Optional[str], with_glyph: bool = True) -> str:
    """One status as a coloured pill. The WORD is always present; the glyph is decoration."""
    glyph, colour, _meaning = EV.status_meta(status)
    text = (status or "NOT_MEASURED").upper()
    inner = f"{glyph} {text}" if with_glyph else text
    return (f'<span class="sbadge" style="background:{SAFE.attr(colour)}">'
            f'{SAFE.text(inner)}</span>')


def runtime_evidence(runtime: Optional[str], evidence: Optional[str]) -> str:
    """
    The pair, labelled. Two independent questions, two badges, never one.

    A component can be ENABLED and NOT_VALIDATED at the same time, and that combination
    is the normal state of everything downstream in this system.
    """
    return ('<span class="pair"><span class="lbl">runtime</span>'
            f'{badge(runtime)}<span class="lbl">evidence</span>{badge(evidence)}</span>')


def meaning(status: Optional[str]) -> str:
    return EV.status_meta(status)[2]


def legend_rows():
    """Every status with its meaning, for the page that explains the vocabulary."""
    return [(badge(k), EV.status_meta(k)[2]) for k in EV.STATUS_VOCABULARY]


def dot(state: str) -> str:
    """A small status dot for the landing page: ONLINE / ENABLED / warnings."""
    colours = {"ONLINE": "#1a7f37", "ENABLED": "#1a7f37", "READY": "#1a7f37",
               "NOT_VALIDATED": "#9a6700", "MODEL_ABSENT": "#24292f",
               "REFUSED": "#cf222e", "BLOCKED": "#cf222e"}
    c = colours.get(str(state).upper(), "#57606a")
    return (f'<span style="display:inline-flex;align-items:center;gap:6px">'
            f'<span style="width:9px;height:9px;border-radius:50%;background:{c};'
            f'display:inline-block"></span><b>{SAFE.text(state)}</b></span>')
