"""
Is the proposed stroke taxonomy supported by independently labelled doubles footage?
(`doubles_taxonomy_validation/1`)

It reads rows the caller supplies, one per event, each with two blind labels and the adjudicated
one, and reports what the labels show. It approves nothing: the verdict can only be
VALIDATION_SUPPORTED_NEEDS_OWNER_APPROVAL, which is the owner's input, never an approval. No rows
means NOT_VALIDATED_NO_DATA: a mapping file existing proves nothing about the footage.

    rows  {"event_id", "match_id", "label_a", "label_b", "label": adjudicated}
          UNKNOWN or None in a label means the annotator found no class fits.

REPORTS
    per_class / per_match        how many adjudicated events each class and each match holds
    insufficient_classes         classes below the minimum events, or seen in too few matches
    imbalance_ratio              largest class count over smallest; null when a class is empty
    agreement                    raw agreement and Cohen's kappa between the blind passes
    ambiguous_pairs              the class pairs the annotators split on, most frequent first
    unknown_share                how often no class fitted: a taxonomy can be wrong by omission
"""
from __future__ import annotations

import collections
from typing import Any, Dict, List, Optional, Sequence

VERSION = "doubles_taxonomy_validation/1"
NO_DATA = "NOT_VALIDATED_NO_DATA"
INSUFFICIENT = "NOT_VALIDATED_INSUFFICIENT_LABELS"
SUPPORTED = "VALIDATION_SUPPORTED_NEEDS_OWNER_APPROVAL"
UNKNOWN = "UNKNOWN"


def _norm(label: Any) -> str:
    return UNKNOWN if label in (None, "", UNKNOWN) else str(label)


def kappa(pairs: Sequence[Sequence[str]]) -> Optional[float]:
    """Cohen's kappa; null with no pairs or when chance agreement is total (no variation)."""
    n = len(pairs)
    if not n:
        return None
    observed = sum(1 for a, b in pairs if a == b) / float(n)
    ca = collections.Counter(a for a, _ in pairs)
    cb = collections.Counter(b for _, b in pairs)
    expected = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / float(n * n)
    if expected >= 1.0:
        return None
    return round((observed - expected) / (1.0 - expected), 4)


def validate(rows: Sequence[Dict[str, Any]], classes: Sequence[str], *, min_events_per_class: int,
             min_matches_per_class: int, min_kappa: Optional[float] = None) -> Dict[str, Any]:
    """The report. A label outside the declared classes raises: it means the wrong taxonomy."""
    base = {"version": VERSION, "classes": list(classes), "events": len(rows),
            "min_events_per_class": min_events_per_class,
            "min_matches_per_class": min_matches_per_class, "approves_nothing": True}
    if not rows:
        return {**base, "verdict": NO_DATA, "per_class": {c: 0 for c in classes}, "per_match": {},
                "insufficient_classes": list(classes), "imbalance_ratio": None,
                "agreement": {"raw": None, "kappa": None}, "ambiguous_pairs": [],
                "unknown_share": None}
    known = set(classes) | {UNKNOWN}
    per_class = {c: 0 for c in classes}
    per_match: Dict[str, Dict[str, int]] = {}
    matches_of: Dict[str, set] = {c: set() for c in classes}
    pairs, unknown = [], 0
    split = collections.Counter()
    for r in rows:
        a, b, final = _norm(r.get("label_a")), _norm(r.get("label_b")), _norm(r.get("label"))
        for value in (a, b, final):
            if value not in known:
                raise ValueError("a label outside the declared classes: %s" % value)
        pairs.append((a, b))
        if a != b:
            split[tuple(sorted((a, b)))] += 1
        if final == UNKNOWN:
            unknown += 1
            continue
        per_class[final] += 1
        matches_of[final].add(str(r["match_id"]))
        row = per_match.setdefault(str(r["match_id"]), {c: 0 for c in classes})
        row[final] += 1
    short = [c for c in classes if per_class[c] < min_events_per_class
             or len(matches_of[c]) < min_matches_per_class]
    counts = [per_class[c] for c in classes]
    k = kappa(pairs)
    weak = min_kappa is not None and (k is None or k < min_kappa)
    return {**base,
            "verdict": INSUFFICIENT if short or weak else SUPPORTED,
            "per_class": per_class, "per_match": per_match,
            "matches_per_class": {c: len(matches_of[c]) for c in classes},
            "insufficient_classes": short,
            "imbalance_ratio": round(max(counts) / float(min(counts)), 3) if min(counts) else None,
            "agreement": {"raw": round(sum(1 for a, b in pairs if a == b) / float(len(pairs)), 4),
                          "kappa": k, "below_minimum": bool(weak)},
            "ambiguous_pairs": [{"between": list(p), "events": n} for p, n in split.most_common()],
            "unknown_share": round(unknown / float(len(rows)), 4)}


def mapping_problems(mapping: Dict[str, Any], targets: Optional[List[str]] = None) -> List[str]:
    """Structural faults in a mapping: an unsupported class must stay UNKNOWN, an exact or
    approximate one must name a target, and every row must say why."""
    allowed = set(targets if targets is not None else mapping.get("targets") or [])
    bad = []
    for key in ("canonical_10", "bst_merged_12", "other_labels"):
        for row in mapping.get(key) or []:
            source = row.get("source")
            if row.get("match") not in ("EXACT", "APPROXIMATE", "UNSUPPORTED"):
                bad.append("NO_MATCH_KIND:%s" % source)
            elif row["match"] == "UNSUPPORTED" and row.get("target") != UNKNOWN:
                bad.append("UNSUPPORTED_MAPPED_TO_A_CLASS:%s" % source)
            elif row["match"] != "UNSUPPORTED" and row.get("target") not in allowed:
                bad.append("TARGET_NOT_DECLARED:%s" % source)
            if not row.get("rationale"):
                bad.append("NO_RATIONALE:%s" % source)
    return bad
