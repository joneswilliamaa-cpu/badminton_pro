"""
Colour vocabulary and the synonyms that are actually declared.

"DARK SHIRT" IS NOT A COLOUR
    BLACK, NAVY, dark grey and dark blue are all "dark". Mapping the word to one of them
    picks a winner the evidence never named, and the user would see a confident single
    answer built from a guess. So vague colour words resolve to AMBIGUOUS_QUERY and the
    search asks which colour was meant.

    The synonyms below are the ones where the mapping is unambiguous - "jersey", "top"
    and "shirt" are the same garment; "grey" and "gray" are the same word. Nothing here
    maps a vague term onto a specific colour.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

# The colours the pipeline can report.
COLORS = ("BLACK", "WHITE", "RED", "BLUE", "GREEN", "YELLOW", "ORANGE", "PURPLE",
          "GRAY", "BROWN", "MULTICOLOR")

# Non-colour outcomes an attribute can carry.
NON_COLOR_STATES = ("AMBIGUOUS", "UNAVAILABLE")

# Exact synonyms only: spelling variants and words for the same colour.
COLOR_SYNONYMS: Dict[str, str] = {
    "grey": "GRAY", "gray": "GRAY",
    "black": "BLACK", "white": "WHITE", "red": "RED", "blue": "BLUE",
    "green": "GREEN", "yellow": "YELLOW", "orange": "ORANGE", "purple": "PURPLE",
    "violet": "PURPLE", "brown": "BROWN",
    "multicolour": "MULTICOLOR", "multicolor": "MULTICOLOR",
    "multi-coloured": "MULTICOLOR", "multi-colored": "MULTICOLOR",
}

# Words that describe a family of colours rather than one. Deliberately NOT mapped.
VAGUE_COLOR_WORDS = ("dark", "light", "bright", "pale", "deep", "pastel", "neutral",
                     "colourful", "colorful")

# Garment words, so "black jersey" and "black top" reach the same attribute.
GARMENT_WORDS: Dict[str, str] = {
    "shirt": "shirt_color", "jersey": "shirt_color", "top": "shirt_color",
    "vest": "shirt_color", "kit": "shirt_color", "tee": "shirt_color",
    "t-shirt": "shirt_color",
    "shorts": "shorts_color", "short": "shorts_color", "bottoms": "shorts_color",
    "skirt": "shorts_color",
    "shoe": "shoe_color", "shoes": "shoe_color", "trainers": "shoe_color",
    "sneakers": "shoe_color", "footwear": "shoe_color",
}

AMBIGUOUS_QUERY = "AMBIGUOUS_QUERY"


def resolve_color(word: Optional[str]) -> Dict[str, Any]:
    """
    A colour word to a declared colour, or a refusal that says why.

    A vague word is refused rather than mapped. There is no declared mapping from "dark"
    to any single colour, and inventing one would make the search confidently wrong.
    """
    text = str(word or "").strip().lower()
    if not text:
        return {"resolved": None, "status": AMBIGUOUS_QUERY,
                "reason": "no colour was named in the question."}
    if text in VAGUE_COLOR_WORDS:
        return {"resolved": None, "status": AMBIGUOUS_QUERY, "term": text,
                "reason": (f"{text!r} describes a family of colours, not one colour. "
                           f"No declared mapping exists from {text!r} to a single "
                           f"measured colour, so the search cannot choose one."),
                "candidates": list(COLORS)}
    upper = text.upper()
    if upper in COLORS:
        return {"resolved": upper, "status": "RESOLVED", "term": text}
    if text in COLOR_SYNONYMS:
        return {"resolved": COLOR_SYNONYMS[text], "status": "RESOLVED", "term": text,
                "via_synonym": True}
    return {"resolved": None, "status": "UNKNOWN_COLOR", "term": text,
            "reason": f"{text!r} is not a colour this pipeline reports.",
            "candidates": list(COLORS)}


def resolve_garment(text: Optional[str]) -> Dict[str, Any]:
    """Which garment a question is about. Defaults to the shirt, and says so."""
    lowered = str(text or "").lower()
    for word, attribute in GARMENT_WORDS.items():
        if word in lowered:
            return {"attribute": attribute, "term": word, "defaulted": False}
    return {"attribute": "shirt_color", "term": None, "defaulted": True,
            "note": ("no garment was named, so the search used shirt colour. Shorts and "
                     "shoe colour can be searched by naming them.")}
