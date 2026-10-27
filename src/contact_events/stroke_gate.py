"""
Stroke recognition: taxonomy integrity, the six-class experiment's definition, split isolation,
and the gate that keeps stroke training and evaluation closed until contact quality is
established.

THE GATE
    The brief orders stroke work AFTER contact-event quality is established. "Established" is
    read from the project's own written bar (CONTACT_GROUND_TRUTH_FINAL.json
    `acceptance_criteria`, PROPOSED), not invented here:
      - contact labels independently reviewed (>= 2 reviewers, adjudicated)
      - labels usable beyond research (rights)
      - a frozen-test result whose interval lower bounds clear precision >= 0.80 and
        recall >= 0.70
    Until all hold, `gate()` returns BLOCKED with the reasons, and the stroke evaluation script
    trains nothing and scores nothing.

TWO TAXONOMIES, NEVER SILENTLY BRIDGED
    NINE   the frozen production taxonomy, config/stroke_taxonomy.production.json
           (stroke-9-class-v1): smash drop clear drive lift net_shot high_serve flick_serve
           low_serve. Not changed here.
    SIX    the proposed experiment: smash drop clear drive net_kill serve, with serve subtypes
           where a source supports them. Lift and Net Shot are NOT in it and are never mapped
           to Clear or Net Kill; a sample carrying them is excluded from the six-class
           experiment with a reason, not relabelled.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NINE_PATH = os.path.join(ROOT, "config", "stroke_taxonomy.production.json")
NINE_EXPECTED = ("smash", "drop", "clear", "drive", "lift", "net_shot", "high_serve",
                 "flick_serve", "low_serve")
SIX = ("smash", "drop", "clear", "drive", "net_kill", "serve")
SERVE_SUBTYPES = ("high_serve", "flick_serve", "low_serve")
# label -> six-class target. Identity for shared names; serve subtypes collapse to `serve`
# and KEEP their subtype. Everything else is refused, by name, with the reason.
SIX_FROM = {"smash": "smash", "drop": "drop", "clear": "clear", "drive": "drive",
            "net_kill": "net_kill", "serve": "serve", "high_serve": "serve",
            "flick_serve": "serve", "low_serve": "serve"}
PROHIBITED = {("lift", "clear"): "a lift is an underarm defensive lift, not an overhead clear",
              ("net_shot", "net_kill"): "a net shot is a soft net reply, not a net kill"}
NOT_IN_SIX = {"lift": "not a six-class experiment class; excluded, never mapped to clear",
              "net_shot": "not a six-class experiment class; excluded, never mapped to "
                          "net_kill"}


class TaxonomyError(ValueError):
    pass


def nine_class(path: str = NINE_PATH) -> List[str]:
    d = json.load(open(path, encoding="utf-8"))
    names = [c["name"] for c in sorted(d["classes"], key=lambda c: c["id"])]
    if tuple(names) != NINE_EXPECTED:
        raise TaxonomyError(f"the frozen nine-class taxonomy changed: {names}")
    if [c["id"] for c in sorted(d["classes"], key=lambda c: c["id"])] != list(range(9)):
        raise TaxonomyError("nine-class ids are not 0..8")
    return names


def to_six(label: Optional[str]) -> Tuple[Optional[str], Optional[str], str]:
    """(six-class label, serve subtype, reason). Never maps a prohibited pair."""
    low = (label or "").strip().lower()
    if low in SIX_FROM:
        sub = low if low in SERVE_SUBTYPES else None
        return SIX_FROM[low], sub, "IDENTITY" if SIX_FROM[low] == low else "SERVE_SUBTYPE_KEPT"
    if low in NOT_IN_SIX:
        return None, None, "EXCLUDED: " + NOT_IN_SIX[low]
    return None, None, f"EXCLUDED: {label!r} is not a six-class source label"


def assert_no_prohibited_mapping(mapping: Dict[str, str]) -> None:
    for (src, dst), why in PROHIBITED.items():
        if mapping.get(src) == dst:
            raise TaxonomyError(f"prohibited mapping {src} -> {dst}: {why}")


def split_isolation(samples: Iterable[Dict[str, Any]],
                    keys: Sequence[str] = ("player", "match", "video")) -> Dict[str, Any]:
    """Which player / match / video values appear in more than one split."""
    seen: Dict[str, Dict[str, set]] = {k: {} for k in keys}
    for s in samples:
        split = s.get("split")
        for k in keys:
            vals = s.get(k)
            for v in (vals if isinstance(vals, (list, tuple, set)) else [vals]):
                if v is None:
                    continue
                seen[k].setdefault(v, set()).add(split)
    leaks = {k: sorted(v for v, sp in seen[k].items() if len(sp) > 1) for k in keys}
    return {"leaks": leaks, "isolated": {k: not leaks[k] for k in keys}}


def gate(contact: Dict[str, Any]) -> Dict[str, Any]:
    """
    `contact`: {"review_levels": set of review levels on the evaluation labels,
                "usages": set of rights usages, "final_test": result or None,
                "acceptance": CONTACT_GROUND_TRUTH_FINAL acceptance_criteria}.
    """
    blockers = []
    levels = set(contact.get("review_levels") or [])
    if not levels or levels - {"DOUBLE_INDEPENDENT", "ADJUDICATED"}:
        blockers.append("contact labels are not independently reviewed (found: %s)"
                        % (sorted(levels) or "none"))
    usages = set(contact.get("usages") or [])
    if not usages or usages != {"PRODUCTION_ELIGIBLE"}:
        blockers.append("contact labels are usable for research only (found: %s)"
                        % (sorted(usages) or "none"))
    acc = contact.get("acceptance") or {}
    ft = contact.get("final_test")
    if not ft:
        blockers.append("no frozen-test contact result")
    else:
        p_lo = ((ft.get("precision") or {}).get("ci95") or [None])[0]
        r_lo = ((ft.get("recall") or {}).get("ci95") or [None])[0]
        p_min = (acc.get("event_level_precision") or {}).get("minimum")
        r_min = (acc.get("event_level_recall") or {}).get("minimum")
        if p_lo is None or p_min is None or p_lo < p_min:
            blockers.append(f"precision lower bound {p_lo} vs required {p_min}")
        if r_lo is None or r_min is None or r_lo < r_min:
            blockers.append(f"recall lower bound {r_lo} vs required {r_min}")
    return {"stroke_evaluation_allowed": not blockers,
            "status": "OPEN" if not blockers else "BLOCKED", "blockers": blockers}
