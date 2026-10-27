"""
The independent contact-annotation workflow (`contact_annotation_workflow/1`): two blind passes,
their agreement, an adjudication queue for every disagreement, the adjudicated reference, and the
frozen hashes an evaluation manifest needs. It CREATES NO LABEL: it checks and combines labels
that people made.

LABEL (`contact_reference_label/1`), one per event a person marked
    video_sha256, annotator (a reviewer id from config/reviewer_registry.json), pass (1 / 2),
    protocol_version, and the event:
      kind            CONTACT | UNOBSERVABLE_CONTACT (a hit happened but cannot be placed, e.g.
                      off-frame or across a cut) | NOT_SURE
      t_s             presentation time in seconds (timeline.py) - NEVER a frame index alone
      frame_index     the decoded frame the annotator saw (kept separate from t_s)
      uncertainty_s   the annotator's own +- bound on t_s
      visibility      VISIBLE | PARTIAL | OCCLUDED | OUT_OF_FRAME
      camera_cut_near true when a cut lies within the contact's evidence window
      missing_evidence list (SHUTTLE_NOT_VISIBLE, RACKET_NOT_VISIBLE, HITTER_NOT_VISIBLE, ...)
      hitter          contact_hitter_label/1 body: kind PERSON_BOX / UNSURE / NOT_VISIBLE, box, side

AGREEMENT (`agreement`) - frozen rules
    pass-1 and pass-2 events are matched one-to-one, greedily by smallest time difference, within
    the plan's tolerance (166.7 ms). Matched pairs agree on TIME when |dt| <= tolerance / 2, on
    HITTER when both drew boxes with IoU >= 0.5 (or both said the same non-box kind).

ADJUDICATION (`adjudication_queue`, `apply_adjudication`)
    every unmatched event, every time or hitter disagreement, and every UNOBSERVABLE / NOT_SURE
    goes to a THIRD person, who must not be either annotator. A fully agreeing pair is accepted
    without adjudication (its time = the mean of the two), and that is recorded per label.

FREEZE (`freeze`): sha256 of each pass file and of the reference, for the evaluation manifest.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional, Sequence

WORKFLOW_VERSION = "contact_annotation_workflow/1"
LABEL_SCHEMA = "contact_reference_label/1"
KINDS = ("CONTACT", "UNOBSERVABLE_CONTACT", "NOT_SURE")
VISIBILITY = ("VISIBLE", "PARTIAL", "OCCLUDED", "OUT_OF_FRAME")
TOLERANCE_S = 5.0 / 30.0
HITTER_IOU = 0.5


def validate_label(label: Dict[str, Any]) -> List[str]:
    e = []
    if label.get("schema") != LABEL_SCHEMA:
        e.append("SCHEMA")
    for k in ("video_sha256", "annotator", "protocol_version"):
        if not label.get(k):
            e.append(f"MISSING:{k}")
    if label.get("pass") not in (1, 2):
        e.append("PASS")
    ev = label.get("event") or {}
    if ev.get("kind") not in KINDS:
        e.append("KIND")
    if ev.get("kind") == "CONTACT":
        if not isinstance(ev.get("t_s"), (int, float)) or ev["t_s"] < 0:
            e.append("TIME")
        if not isinstance(ev.get("frame_index"), int) or isinstance(ev.get("frame_index"), bool):
            e.append("FRAME_INDEX")
        if not isinstance(ev.get("uncertainty_s"), (int, float)) or ev["uncertainty_s"] < 0:
            e.append("UNCERTAINTY")
    if ev.get("visibility") not in VISIBILITY:
        e.append("VISIBILITY")
    if not isinstance(ev.get("camera_cut_near"), bool):
        e.append("CAMERA_CUT_NEAR")
    if not isinstance(ev.get("missing_evidence", []), list):
        e.append("MISSING_EVIDENCE")
    return e


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / u if u > 0 else 0.0


def _hitter_agree(a: Dict[str, Any], b: Dict[str, Any]) -> Optional[bool]:
    ha, hb = (a.get("event") or {}).get("hitter"), (b.get("event") or {}).get("hitter")
    if not ha or not hb:
        return None
    if ha.get("kind") == "PERSON_BOX" and hb.get("kind") == "PERSON_BOX":
        return _iou(ha["box"], hb["box"]) >= HITTER_IOU
    return ha.get("kind") == hb.get("kind")


def agreement(pass1: Sequence[Dict[str, Any]], pass2: Sequence[Dict[str, Any]],
              tol_s: float = TOLERANCE_S) -> Dict[str, Any]:
    """One-to-one matching of the two passes' CONTACT events, and how far they agree."""
    a = [x for x in pass1 if (x.get("event") or {}).get("kind") == "CONTACT"]
    b = [x for x in pass2 if (x.get("event") or {}).get("kind") == "CONTACT"]
    pairs = sorted((abs(x["event"]["t_s"] - y["event"]["t_s"]), i, j)
                   for i, x in enumerate(a) for j, y in enumerate(b)
                   if abs(x["event"]["t_s"] - y["event"]["t_s"]) <= tol_s)
    ua, ub, matched = set(), set(), []
    for d, i, j in pairs:
        if i in ua or j in ub:
            continue
        ua.add(i)
        ub.add(j)
        matched.append({"a": i, "b": j, "dt_s": round(a[i]["event"]["t_s"] -
                                                      b[j]["event"]["t_s"], 6),
                        "time_agrees": d <= tol_s / 2.0,
                        "hitter_agrees": _hitter_agree(a[i], b[j])})
    n = len(matched)
    f1 = (2.0 * n / (len(a) + len(b))) if (a or b) else None
    hitter = [m["hitter_agrees"] for m in matched if m["hitter_agrees"] is not None]
    return {"workflow_version": WORKFLOW_VERSION, "tolerance_s": tol_s,
            "pass1_contacts": len(a), "pass2_contacts": len(b), "matched": n,
            "event_agreement_f1": None if f1 is None else round(f1, 4),
            "mean_abs_dt_s": (round(sum(abs(m["dt_s"]) for m in matched) / n, 6) if n else None),
            "hitter_agreement": (round(sum(hitter) / len(hitter), 4) if hitter else None),
            "pairs": matched, "unmatched_pass1": sorted(set(range(len(a))) - ua),
            "unmatched_pass2": sorted(set(range(len(b))) - ub),
            "_a": a, "_b": b}


def adjudication_queue(pass1, pass2, tol_s: float = TOLERANCE_S) -> Dict[str, Any]:
    """Everything a third person must decide, and the pairs accepted without them."""
    ag = agreement(pass1, pass2, tol_s)
    a, b = ag.pop("_a"), ag.pop("_b")
    items, accepted = [], []
    for m in ag["pairs"]:
        x, y = a[m["a"]], b[m["b"]]
        why = []
        if not m["time_agrees"]:
            why.append("TIME_DISAGREEMENT")
        if m["hitter_agrees"] is False:
            why.append("HITTER_DISAGREEMENT")
        if x["event"].get("visibility") != y["event"].get("visibility"):
            why.append("VISIBILITY_DISAGREEMENT")
        if why:
            items.append({"reason": why, "pass1": x, "pass2": y})
        else:
            accepted.append({"t_s": round((x["event"]["t_s"] + y["event"]["t_s"]) / 2.0, 6),
                             "from": [x.get("label_id"), y.get("label_id")],
                             "resolution": "AGREED_BY_BOTH_ANNOTATORS",
                             "hitter": x["event"].get("hitter")})
    for i in ag["unmatched_pass1"]:
        items.append({"reason": ["ONLY_IN_PASS_1"], "pass1": a[i], "pass2": None})
    for j in ag["unmatched_pass2"]:
        items.append({"reason": ["ONLY_IN_PASS_2"], "pass1": None, "pass2": b[j]})
    for lab in list(pass1) + list(pass2):
        if (lab.get("event") or {}).get("kind") in ("UNOBSERVABLE_CONTACT", "NOT_SURE"):
            items.append({"reason": [lab["event"]["kind"]],
                          "pass1": lab if lab.get("pass") == 1 else None,
                          "pass2": lab if lab.get("pass") == 2 else None})
    return {"agreement": ag, "queue": items, "accepted_without_adjudication": accepted}


def apply_adjudication(queue: Dict[str, Any], decisions: Sequence[Dict[str, Any]],
                       adjudicator: str, annotators: Sequence[str]) -> Dict[str, Any]:
    """The reference: agreed pairs plus the adjudicator's decisions, one per queue item."""
    if adjudicator in annotators:
        raise ValueError("the adjudicator must not be one of the annotators")
    if len(decisions) != len(queue["queue"]):
        raise ValueError("every queue item needs exactly one adjudication decision")
    ref = list(queue["accepted_without_adjudication"])
    for item, d in zip(queue["queue"], decisions):
        if d.get("decision") not in ("CONTACT", "NO_CONTACT", "UNOBSERVABLE"):
            raise ValueError("decision must be CONTACT, NO_CONTACT or UNOBSERVABLE")
        if d["decision"] == "CONTACT":
            if not isinstance(d.get("t_s"), (int, float)):
                raise ValueError("a CONTACT decision needs t_s")
            ref.append({"t_s": d["t_s"], "hitter": d.get("hitter"),
                        "resolution": "ADJUDICATED", "adjudicator": adjudicator,
                        "queue_reason": item["reason"]})
        elif d["decision"] == "UNOBSERVABLE":
            ref.append({"t_s": d.get("t_s"), "unobservable": True,
                        "resolution": "ADJUDICATED_UNOBSERVABLE", "adjudicator": adjudicator,
                        "queue_reason": item["reason"]})
    ref.sort(key=lambda r: (r.get("t_s") is None, r.get("t_s") or 0.0))
    return {"workflow_version": WORKFLOW_VERSION, "adjudicator": adjudicator,
            "annotators": list(annotators), "reference": ref,
            "contacts": sum(1 for r in ref if not r.get("unobservable")),
            "unobservable": sum(1 for r in ref if r.get("unobservable"))}


def freeze(pass1, pass2, reference) -> Dict[str, Any]:
    """Content hashes for the manifest's annotation block."""
    def h(o):
        return hashlib.sha256(json.dumps(o, sort_keys=True, default=str).encode()).hexdigest()
    return {"pass_files_sha256": {"1": h(list(pass1)), "2": h(list(pass2))},
            "adjudicated_sha256": h(reference), "workflow_version": WORKFLOW_VERSION}
