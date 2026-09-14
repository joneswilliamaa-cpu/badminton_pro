"""
Identity and appearance questions, grounded in extracted evidence.

THE MODEL FOR THIS SUBSYSTEM IS DECLARED AS INSTRUCT
    `Qwen2.5-1.5B-Instruct`, named explicitly. That is a DIFFERENT model from the
    pipeline-wide declared base, and it is chosen here rather than substituted: a run
    whose provenance said `Qwen2.5-1.5B` while the instruct variant produced the text
    would be false. There is no fallback. An absent model gives MODEL_ABSENT; a model that
    is present but does not match gives MODEL_IDENTITY_MISMATCH.

WHAT THE MODEL MAY AND MAY NOT DO
    It explains evidence that the computer vision already extracted. It may not infer a
    visual attribute: an attribute absent from the bundle stays absent from the answer,
    because a language model asked what colour a shirt is will answer even when nothing
    looked at the shirt.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.components import player_identity_evidence as EV

LLM_VERSION = "player_identity_llm/1"

DECLARED_MODEL = "Qwen2.5-1.5B-Instruct"
REFUSED_MODELS = ("Qwen3-VL", "Qwen3-VL-8B-Instruct", "Qwen2.5-7B", "Qwen2.5-3B",
                  "Qwen2.5-1.5B", "Llama", "Mistral", "GPT", "Gemma")

INTENT_IDENTITY = "PLAYER_IDENTITY"
INTENT_APPEARANCE = "PLAYER_APPEARANCE"
INTENT_UNSUPPORTED = "UNSUPPORTED_INTENT"

# Deterministic routing. Identity is checked first: "what number is the player in black
# wearing" is an identity question that happens to mention a colour.
_INTENT_RULES: Tuple[Tuple[str, str], ...] = (
    (INTENT_IDENTITY,
     r"\bjersey\s*(?:number|no\.?)\b|\bshirt\s*number\b|\bnumber\s*\d+\b|"
     r"\bwho is (?:wearing|number)\b|\bwhat number\b|\bwhich player is\b"),
    (INTENT_APPEARANCE,
     r"\bcolou?r\b|\bwearing\b|\bshirt\b|\bjersey\b|\bshorts\b|\bshoes?\b|"
     r"\bkit\b|\bappearance\b|\bwhat do(?:es)? .* look like\b"),
)
_INTENT_RE = tuple((n, re.compile(p, re.I)) for n, p in _INTENT_RULES)

# Topics no evidence here supports. Refused before anything is assembled, because a
# question about a brand answered from a colour histogram is a fabrication with a citation.
_UNSUPPORTED_TOPICS: Tuple[Tuple[str, str], ...] = (
    ("BRAND", r"\bbrand\b|\bnike\b|\badidas\b|\byonex\b|\bmanufacturer\b|\bsponsor\b"),
    ("PERSONAL", r"\bnationality\b|\bcountry\b|\bage\b|\bname of the player\b|"
                 r"\bwho is this person\b|\breal name\b|\bgender\b|\bethnic"),
    ("PHYSIOLOGY", r"\btired\b|\bfatigue|\bstamina\b|\binjur|\bfit(?:ness)?\b"),
    ("QUALITY", r"\bbetter\b|\bworse\b|\bmore skil|\bbest player\b|\bstronger\b"),
    ("EMOTION", r"\bconfident\b|\bnervous\b|\bfrustrat|\bangry\b|\bmood\b"),
)
_UNSUPPORTED_RE = tuple((n, re.compile(p, re.I)) for n, p in _UNSUPPORTED_TOPICS)

_NUMBER_RE = re.compile(r"\bnumber\s*(\d{1,3})\b|\b#(\d{1,3})\b|\bjersey\s*(\d{1,3})\b",
                        re.I)
_COLOR_RE = re.compile("|".join(rf"\b{c.lower()}\b" for c in EV.COLOR_VOCABULARY), re.I)

UNSUPPORTED_EXPLANATION = {
    "BRAND": "no brand or sponsor is extracted; a colour histogram cannot read a logo",
    "PERSONAL": "no personal identity is extracted. Tracks carry jersey numbers at most, "
                "and a number is not a person",
    "PHYSIOLOGY": "fatigue and fitness are not observed by this pipeline",
    "QUALITY": "a judgement of who played better needs validated performance evidence",
    "EMOTION": "emotional state is not a quantity anything here measures",
}


def verify_model(probe_fn=None) -> Dict[str, Any]:
    """
    Confirm the declared instruct model, or refuse with the specific reason.

    MODEL_ABSENT and MODEL_IDENTITY_MISMATCH are different failures and stay apart: one
    means install it, the other means something else is installed under that name.
    """
    try:
        from src.llm_performance_analysis import ollama_runtime as OR
        p = (probe_fn or OR.probe)()
    except Exception as exc:                                              # noqa: BLE001
        return {"state": "MODEL_ABSENT", "declared_model": DECLARED_MODEL,
                "available": False, "substitute_used": False,
                "reason": f"the runtime could not be probed: {type(exc).__name__}"}

    if not p.get("present"):
        return {"state": "MODEL_ABSENT", "declared_model": DECLARED_MODEL,
                "available": False, "substitute_used": False,
                "reason": p.get("reason", "the declared model is not installed"),
                "no_fallback": "there is no fallback model. Generation is disabled and "
                               "the extracted evidence is reported directly."}

    identity = str(p.get("true_identity") or "")
    if identity != DECLARED_MODEL:
        return {"state": "MODEL_IDENTITY_MISMATCH", "declared_model": DECLARED_MODEL,
                "found": identity, "available": False, "substitute_used": False,
                "reason": (f"the runtime serves {identity!r}, not {DECLARED_MODEL!r}. "
                           f"A model present under the expected name is not the expected "
                           f"model, and substituting it would make every statement about "
                           f"the declared model false."),
                "digest": p.get("ollama_digest")}
    return {"state": "VERIFIED", "declared_model": DECLARED_MODEL, "available": True,
            "substitute_used": False, "refused_models": list(REFUSED_MODELS),
            "digest": p.get("ollama_digest"), "quantization": p.get("quantization"),
            "parameter_size": p.get("parameter_size")}


def classify(question: str) -> Dict[str, Any]:
    """Deterministic intent. Unsupported topics win even when a supported form matches."""
    q = str(question or "")
    unsupported = [n for n, rx in _UNSUPPORTED_RE if rx.search(q)]
    if unsupported:
        return {"intent": INTENT_UNSUPPORTED, "unsupported_topics": sorted(unsupported),
                "reason": "; ".join(UNSUPPORTED_EXPLANATION.get(t, t)
                                    for t in sorted(unsupported))}
    for name, rx in _INTENT_RE:
        if rx.search(q):
            return {"intent": name, "unsupported_topics": [],
                    "matched": rx.pattern[:48], "reason": "matched a declared rule"}
    return {"intent": INTENT_UNSUPPORTED, "unsupported_topics": [],
            "reason": "not an identity or appearance question"}


def resolve_entity(question: str, registry, records: Sequence[dict]) -> Dict[str, Any]:
    """
    Map a question to one track: by jersey number, by colour, or refuse.

    PLAYER_NOT_FOUND and AMBIGUOUS_PLAYER are kept apart. A number nobody wore and a
    number two people wore are different answers, and collapsing them loses the only
    information that tells a user what to do next.
    """
    q = str(question or "")
    m = _NUMBER_RE.search(q)
    if m:
        number = int(next(g for g in m.groups() if g))
        hit = registry.by_jersey(number)
        if hit["status"] == "RESOLVED":
            return {"status": "RESOLVED", "by": "JERSEY_NUMBER", "number": number,
                    "scoped_track_id": hit["scoped_track_id"]}
        return {"status": hit["status"], "by": "JERSEY_NUMBER", "number": number,
                "reason": hit.get("reason"), "candidates": hit.get("candidates", [])}

    colours = [c.upper() for c in _COLOR_RE.findall(q)]
    if colours:
        want = colours[0]
        hits = []
        for rec in records:
            shirt = (rec.get("attributes") or {}).get("shirt_color") or {}
            if shirt.get("status") == EV.MEASURED and shirt.get("value") == want:
                hits.append(rec["scoped_track_id"])
        if not hits:
            return {"status": "PLAYER_NOT_FOUND", "by": "SHIRT_COLOR", "colour": want,
                    "reason": f"no track had a MEASURED {want} shirt"}
        if len(hits) > 1:
            return {"status": "AMBIGUOUS_PLAYER", "by": "SHIRT_COLOR", "colour": want,
                    "candidates": sorted(hits),
                    "reason": (f"{len(hits)} tracks have a {want} shirt. In a team kit "
                               f"that is expected, and colour cannot separate them.")}
        return {"status": "RESOLVED", "by": "SHIRT_COLOR", "colour": want,
                "scoped_track_id": hits[0]}

    return {"status": "AMBIGUOUS_PLAYER", "by": None,
            "reason": "the question names neither a jersey number nor a colour",
            "candidates": [r["scoped_track_id"] for r in records]}


def build_bundle(record: Dict[str, Any]) -> Dict[str, Any]:
    """
    What the model may see: value-bearing attributes only, each with its evidence id.

    An UNAVAILABLE attribute is withheld and reported by the caller instead. Handing a
    model a blank labelled "shoe colour: unavailable" invites it to fill the blank, which
    is the entire failure this bundle exists to prevent.
    """
    permitted, withheld = [], []
    for name, a in (record.get("attributes") or {}).items():
        cell = {"attribute": name, "value": a.get("value"), "status": a.get("status"),
                "confidence": a.get("confidence"),
                "evidence_id": a.get("evidence_id"),
                "source_track": a.get("source_track"),
                "source_frame_range": a.get("source_frame_range")}
        if a.get("status") in EV.VALUE_BEARING and a.get("value") is not None:
            permitted.append(cell)
        else:
            withheld.append({**cell, "candidates": a.get("candidates"),
                             "note": a.get("note")})
    return {
        "scoped_track_id": record.get("scoped_track_id"),
        "identity_status": record.get("identity_status"),
        "permitted": permitted,
        "withheld": withheld,
        "withholding_rule": ("only extracted, value-bearing attributes reach the model. "
                             "A model asked what colour a shirt is will answer even when "
                             "nothing looked at the shirt."),
        "may_infer_visual_attributes": False,
    }


def grounded_answer(record: Dict[str, Any]) -> Dict[str, Any]:
    """
    The answer computed directly from the evidence. Not model output, and never labelled as.

    It exists because the evidence is complete on its own: a shirt colour with an
    evidence id needs no narration to be useful, and making the answer depend on a
    language model would make it fail whenever the model does.
    """
    attrs = record.get("attributes") or {}
    label = str(record.get("scoped_track_id", "")).rsplit(":", 1)[-1]
    jersey = attrs.get("jersey_number") or {}
    who = (f"Player #{jersey['value']}" if jersey.get("status") == EV.MEASURED
           and jersey.get("value") is not None else f"Track {label}")

    lines, used = [], []
    for name, phrase in (("jersey_number", "wears number {v}"),
                         ("shirt_color", "has a {v} shirt"),
                         ("shorts_color", "has {v} shorts"),
                         ("shoe_color", "has {v} shoes")):
        a = attrs.get(name) or {}
        if a.get("status") in EV.VALUE_BEARING and a.get("value") is not None:
            v = str(a["value"]).lower() if name != "jersey_number" else a["value"]
            lines.append({"text": f"{who} {phrase.format(v=v)}.",
                          "attribute": name, "evidence_id": a.get("evidence_id"),
                          "status": a.get("status")})
            used.append(a.get("evidence_id"))
    unavailable = [{"attribute": n, "status": (a or {}).get("status"),
                    "candidates": (a or {}).get("candidates")}
                   for n, a in attrs.items()
                   if (a or {}).get("status") not in EV.VALUE_BEARING]
    return {
        "kind": "GROUNDED_IDENTITY_ANSWER_COMPUTED_NOT_GENERATED",
        "subject": who,
        "scoped_track_id": record.get("scoped_track_id"),
        "identity_status": record.get("identity_status"),
        "lines": lines,
        "evidence_ids": used,
        "unavailable": unavailable,
        "what_this_will_not_say": ("no brand, nationality, name, age, fitness, emotion or "
                                   "skill judgement appears here. None of them is "
                                   "extracted, and a colour histogram cannot read a "
                                   "logo."),
    }


def answer(question: str, registry, records: Sequence[dict],
           ask_fn=None) -> Dict[str, Any]:
    """
    The whole route: classify, resolve, bundle, answer, and optionally narrate.

    The grounded answer is produced first and stands on its own. Model narration is
    attempted only when a runtime is supplied, and its output never replaces the computed
    answer.
    """
    cls = classify(question)
    out: Dict[str, Any] = {"question": question, "intent": cls["intent"],
                           "llm_version": LLM_VERSION}
    if cls["intent"] == INTENT_UNSUPPORTED:
        return {**out, "status": INTENT_UNSUPPORTED,
                "unsupported_topics": cls.get("unsupported_topics", []),
                "reason": cls["reason"], "grounded": None,
                "refusal_note": ("answered from imagination this would be a fabrication "
                                 "with a citation attached")}

    ent = resolve_entity(question, registry, records)
    out["entity"] = ent
    if ent["status"] != "RESOLVED":
        return {**out, "status": ent["status"], "reason": ent.get("reason"),
                "candidates": ent.get("candidates", []), "grounded": None}

    rec = next((r for r in records
                if r.get("scoped_track_id") == ent["scoped_track_id"]), None)
    if rec is None:
        return {**out, "status": "PLAYER_NOT_FOUND",
                "reason": "the resolved track has no identity record", "grounded": None}

    bundle = build_bundle(rec)
    grounded = grounded_answer(rec)
    out.update({"status": "ANSWERED", "bundle": bundle, "grounded": grounded})

    if ask_fn is not None and bundle["permitted"]:
        try:
            out["model"] = ask_fn(question, bundle)
        except Exception as exc:                                          # noqa: BLE001
            out["model"] = {"status": "ANALYSIS_UNAVAILABLE",
                            "failure": type(exc).__name__}
    return out
