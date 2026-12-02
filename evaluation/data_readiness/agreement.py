"""
Agreement between two independent annotators, one function per annotation type.

Every function compares annotator A with annotator B and returns the measure, the items they
disagree on, and how many items could be compared at all. Nothing here merges two
annotations: a disagreement is returned for a person to adjudicate
(docs/data_collection/ANNOTATION_ADJUDICATION_WORKFLOW.md).

A label of UNKNOWN is a valid answer. Two UNKNOWNs agree; UNKNOWN against a class disagrees.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

UNKNOWN = "UNKNOWN"


def iou(a: Sequence[float], b: Sequence[float]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def box_agreement(a: Dict[Any, Sequence[float]], b: Dict[Any, Sequence[float]],
                  min_iou: float = 0.7) -> Dict[str, Any]:
    """Boxes keyed by (frame, object id). A key only one annotator has is a disagreement."""
    keys = sorted(set(a) | set(b), key=str)
    values, disagreements = [], []
    for key in keys:
        if key not in a or key not in b:
            disagreements.append({"item": key, "reason": "ONLY_ONE_ANNOTATOR"})
            continue
        value = iou(a[key], b[key])
        values.append(value)
        if value < min_iou:
            disagreements.append({"item": key, "reason": "LOW_IOU", "iou": round(value, 4)})
    return {"metric": "box_iou", "items": len(keys), "compared": len(values),
            "mean_iou": round(sum(values) / len(values), 4) if values else None,
            "agreement_rate": round(1 - len(disagreements) / len(keys), 4) if keys else None,
            "min_iou": min_iou, "disagreements": disagreements}


def keypoint_agreement(a: Dict[Any, Tuple[float, float]], b: Dict[Any, Tuple[float, float]],
                       scale: Dict[Any, float], max_normalised: float = 0.1) -> Dict[str, Any]:
    """
    Keypoints keyed by (frame, person, joint). Distance is divided by `scale[key]`
    (for example the person's box height), so near and far players are judged alike.
    """
    keys = sorted(set(a) | set(b), key=str)
    values, disagreements = [], []
    for key in keys:
        if key not in a or key not in b:
            disagreements.append({"item": key, "reason": "ONLY_ONE_ANNOTATOR"})
            continue
        size = scale.get(key)
        if not size or size <= 0:
            disagreements.append({"item": key, "reason": "NO_SCALE"})
            continue
        value = math.hypot(a[key][0] - b[key][0], a[key][1] - b[key][1]) / size
        values.append(value)
        if value > max_normalised:
            disagreements.append({"item": key, "reason": "FAR_APART",
                                  "normalised_distance": round(value, 4)})
    return {"metric": "keypoint_normalised_distance", "items": len(keys),
            "compared": len(values),
            "mean_normalised_distance": round(sum(values) / len(values), 4) if values else None,
            "agreement_rate": round(1 - len(disagreements) / len(keys), 4) if keys else None,
            "disagreements": disagreements}


def identity_agreement(a: Dict[Any, str], b: Dict[Any, str]) -> Dict[str, Any]:
    """
    Identity labels keyed by (frame, box). The two annotators may NAME players differently,
    so labels are compared up to the best one-to-one renaming, then frame by frame.
    """
    keys = sorted(set(a) & set(b), key=str)
    pairs: Dict[Tuple[str, str], int] = {}
    for key in keys:
        pairs[(a[key], b[key])] = pairs.get((a[key], b[key]), 0) + 1
    mapping, used = {}, set()
    for (la, lb), _count in sorted(pairs.items(), key=lambda kv: -kv[1]):
        if la not in mapping and lb not in used:
            mapping[la] = lb
            used.add(lb)
    disagreements = [{"item": key, "a": a[key], "b": b[key]} for key in keys
                     if mapping.get(a[key]) != b[key]]
    only_one = len(set(a) ^ set(b))
    total = len(keys) + only_one
    return {"metric": "identity_agreement", "items": total, "compared": len(keys),
            "label_mapping": mapping, "only_one_annotator": only_one,
            "agreement_rate": round((len(keys) - len(disagreements)) / total, 4)
            if total else None,
            "disagreements": disagreements}


def event_timing_agreement(a: Sequence[float], b: Sequence[float],
                           tolerance: float) -> Dict[str, Any]:
    """Event times (frames or seconds). Greedy nearest matching inside `tolerance`."""
    remaining = sorted(b)
    differences, unmatched_a = [], []
    for time_a in sorted(a):
        best = min(remaining, key=lambda t: abs(t - time_a), default=None)
        if best is not None and abs(best - time_a) <= tolerance:
            differences.append(best - time_a)
            remaining.remove(best)
        else:
            unmatched_a.append(time_a)
    matched = len(differences)
    total = matched + len(unmatched_a) + len(remaining)
    return {"metric": "event_timing", "tolerance": tolerance, "matched": matched,
            "only_annotator_a": unmatched_a, "only_annotator_b": list(remaining),
            "mean_absolute_difference": round(sum(abs(d) for d in differences) / matched, 4)
            if matched else None,
            "agreement_rate": round(matched / total, 4) if total else None}


def label_agreement(a: Dict[Any, str], b: Dict[Any, str]) -> Dict[str, Any]:
    """Class labels keyed by event id. Reports raw agreement and Cohen's kappa."""
    keys = sorted(set(a) & set(b), key=str)
    if not keys:
        return {"metric": "label_agreement", "compared": 0, "agreement_rate": None,
                "cohens_kappa": None, "disagreements": [],
                "only_one_annotator": len(set(a) ^ set(b))}
    observed = sum(1 for key in keys if a[key] == b[key]) / len(keys)
    classes = sorted({a[k] for k in keys} | {b[k] for k in keys})
    expected = sum((sum(1 for k in keys if a[k] == c) / len(keys))
                   * (sum(1 for k in keys if b[k] == c) / len(keys)) for c in classes)
    kappa = None if expected >= 1.0 else (observed - expected) / (1 - expected)
    return {"metric": "label_agreement", "compared": len(keys),
            "agreement_rate": round(observed, 4),
            "cohens_kappa": round(kappa, 4) if kappa is not None else None,
            "kappa_note": None if kappa is not None else
            "undefined: both annotators used one class throughout",
            "unknown_by_a": sum(1 for k in keys if a[k] == UNKNOWN),
            "unknown_by_b": sum(1 for k in keys if b[k] == UNKNOWN),
            "only_one_annotator": len(set(a) ^ set(b)),
            "disagreements": [{"item": k, "a": a[k], "b": b[k]} for k in keys if a[k] != b[k]]}


def rally_boundary_agreement(a: Sequence[Tuple[float, float]], b: Sequence[Tuple[float, float]],
                             min_tiou: float = 0.5) -> Dict[str, Any]:
    """Rally (start, end) pairs. Matched one-to-one by temporal IoU."""
    def tiou(x, y):
        inter = max(0.0, min(x[1], y[1]) - max(x[0], y[0]))
        union = max(x[1], y[1]) - min(x[0], y[0])
        return inter / union if union > 0 else 0.0
    remaining = list(b)
    values, unmatched_a = [], []
    for rally in a:
        best = max(remaining, key=lambda r: tiou(rally, r), default=None)
        if best is not None and tiou(rally, best) >= min_tiou:
            values.append({"tiou": tiou(rally, best), "start_difference": best[0] - rally[0],
                           "end_difference": best[1] - rally[1]})
            remaining.remove(best)
        else:
            unmatched_a.append(rally)
    total = len(values) + len(unmatched_a) + len(remaining)
    return {"metric": "rally_boundary", "matched": len(values),
            "only_annotator_a": unmatched_a, "only_annotator_b": remaining,
            "mean_tiou": round(sum(v["tiou"] for v in values) / len(values), 4)
            if values else None,
            "mean_absolute_start_difference":
                round(sum(abs(v["start_difference"]) for v in values) / len(values), 4)
                if values else None,
            "mean_absolute_end_difference":
                round(sum(abs(v["end_difference"]) for v in values) / len(values), 4)
                if values else None,
            "agreement_rate": round(len(values) / total, 4) if total else None}
