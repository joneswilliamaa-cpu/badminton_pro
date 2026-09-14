"""
Parsing an appearance question into a colour and a garment.

The parser is deliberately narrow. It extracts a colour word and a garment word and
nothing else - it does not infer, and when it cannot find a colour it says so rather than
picking the most likely one from context.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

from streamlit_app.services.appearance_search import color_resolver as CR

# Questions that are about appearance at all.
APPEARANCE_QUESTION = re.compile(
    r"\b(?:wearing|wears|wore|dressed|shirt|jersey|top|shorts|shoes?|colou?r|"
    r"appearance|kit)\b", re.I)

_COLOR_WORDS = sorted(set(list(CR.COLOR_SYNONYMS)
                          + [c.lower() for c in CR.COLORS]
                          + list(CR.VAGUE_COLOR_WORDS)), key=len, reverse=True)
_COLOR_RE = re.compile(r"\b(" + "|".join(re.escape(w) for w in _COLOR_WORDS) + r")\b",
                       re.I)


def is_appearance_question(text: str) -> bool:
    return bool(APPEARANCE_QUESTION.search(str(text or "")))


def parse(question: str) -> Dict[str, Any]:
    """The colour and garment a question asks about, or a stated refusal."""
    text = str(question or "")
    garment = CR.resolve_garment(text)
    match = _COLOR_RE.search(text)
    if not match:
        return {"question": text, "garment": garment, "color": None,
                "status": CR.AMBIGUOUS_QUERY,
                "reason": "no colour this pipeline reports was named in the question."}
    colour = CR.resolve_color(match.group(1))
    return {"question": text, "garment": garment, "color": colour,
            "status": colour["status"],
            "reason": colour.get("reason")}
