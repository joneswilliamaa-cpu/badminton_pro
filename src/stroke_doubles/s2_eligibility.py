"""
S² eligibility manifest and match-level split plan (`s2_eligibility/1`, 2026-10-26).

Pure functions over the S² events the project's adapter already produces. This module reads no
dataset file itself, fetches nothing, never maps a label inside an event (events keep their source
labels verbatim) and grants nothing: rights and video states are INPUTS from the project's records.

PRIMARY STATUS (exactly one per record, by this precedence; every other issue is kept as a flag)
  EXCLUDED                   the rally is flagged by the source as having a video problem
  INVALID_ANNOTATION         missing/negative/zero-length/inverted interval, hitter not A-D, or no
                             source label
  RIGHTS_UNRESOLVED          the annotation or the video rights are not cleared for training
  VIDEO_MISSING              no video of the match is held
  LABEL_MAPPING_UNRESOLVED   the source label has no APPROVED target (a PROPOSED mapping counts as
                             unresolved until the owner approves it)
  CONTACT_TIMING_UNVERIFIED  S² frames are shot start/end, not verified contact frames
  ELIGIBLE_CANDIDATE         none of the above (a candidate only: training still needs the gate)
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence

VERSION = "s2_eligibility/1"
PRECEDENCE = ("EXCLUDED", "INVALID_ANNOTATION", "RIGHTS_UNRESOLVED", "VIDEO_MISSING",
              "LABEL_MAPPING_UNRESOLVED", "CONTACT_TIMING_UNVERIFIED")
ELIGIBLE = "ELIGIBLE_CANDIDATE"
STATUSES = PRECEDENCE + (ELIGIBLE,)
HITTERS = ("A", "B", "C", "D")
CLEARED = "CLEARED_FOR_TRAINING"
BLOCKED_SPLIT = "TRAINING_BLOCKED_INSUFFICIENT_INDEPENDENT_MATCHES"
SPLIT_OK = "SPLIT_REQUIREMENTS_MET"


def event_id(e: Dict[str, Any]) -> str:
    return "%s:s%s:f%s" % (e.get("match_ref"), e.get("set"), e.get("frame_index"))


def mapping_index(mapping_doc: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """source label -> entry. A mapping is APPROVED only when the document itself is approved
    and the entry has a target; otherwise every entry is unresolved for eligibility."""
    approved_doc = mapping_doc.get("status") == "APPROVED"
    out = {}
    for ent in mapping_doc.get("entries") or []:
        lab = ent.get("source_label")
        if not lab or lab in out:
            raise ValueError("mapping entries must name each source label exactly once: %r" % lab)
        target = ent.get("proposed_target")
        out[lab] = {"proposed_target": target, "confidence": ent.get("confidence"),
                    "approved": bool(approved_doc and target and ent.get("confidence") != "UNRESOLVED")}
    return out


def record_issues(e: Dict[str, Any], mapping: Dict[str, Dict[str, Any]],
                  rights: Dict[str, str], video_held: Dict[str, bool]) -> List[str]:
    """Every issue of one event, in precedence order (duplicates impossible)."""
    issues = []
    if "RALLY_VIDEO_PROBLEM_FLAG" in (e.get("uncertainty_flags") or []):
        issues.append("EXCLUDED")
    sf, ef = e.get("frame_index"), e.get("end_frame")
    bad = (not isinstance(sf, int) or not isinstance(ef, int) or sf < 0 or ef < 0 or ef <= sf
           or e.get("dataset_player") not in HITTERS or not e.get("stroke_source_label"))
    if bad:
        issues.append("INVALID_ANNOTATION")
    if rights.get("annotations") != CLEARED or rights.get("video") != CLEARED:
        issues.append("RIGHTS_UNRESOLVED")
    if not video_held.get(e.get("match_ref"), False):
        issues.append("VIDEO_MISSING")
    m = mapping.get(e.get("stroke_source_label") or "")
    if not m or not m["approved"]:
        issues.append("LABEL_MAPPING_UNRESOLVED")
    if not e.get("contact_verified"):
        issues.append("CONTACT_TIMING_UNVERIFIED")
    return issues


def build_manifest(events: Sequence[Dict[str, Any]], mapping_doc: Dict[str, Any],
                   rights: Dict[str, str], video_held: Dict[str, bool],
                   source: Dict[str, Any]) -> Dict[str, Any]:
    mapping = mapping_index(mapping_doc)
    ids = [event_id(e) for e in events]
    dup = sorted(i for i, c in collections.Counter(ids).items() if c > 1)
    if dup:
        raise ValueError("duplicate event ids: %s" % dup[:5])
    records = []
    for e, i in zip(events, ids):
        issues = record_issues(e, mapping, rights, video_held)
        primary = issues[0] if issues else ELIGIBLE
        m = mapping.get(e.get("stroke_source_label") or "") or {}
        records.append({
            "event_id": i, "match_ref": e.get("match_ref"), "set": e.get("set"),
            "rally_index": e.get("rally_index"), "hitter": e.get("dataset_player"),
            "team": e.get("team"), "frame_interval": [e.get("frame_index"), e.get("end_frame")],
            "frame_semantics": e.get("frame_semantics"),
            "source_label": e.get("stroke_source_label"), "source_gloss": e.get("stroke_gloss"),
            "shot_kind": e.get("shot_kind"),
            "proposed_target": m.get("proposed_target"),
            "mapping_confidence": m.get("confidence") or "NO_MAPPING_ENTRY",
            "primary_status": primary, "secondary_flags": issues[1:],
            "rationale": issues or ["all checks passed (candidate only)"]})
    by_status = collections.Counter(r["primary_status"] for r in records)
    body = {"schema": VERSION, "source": dict(source), "rights_input": dict(rights),
            "video_held_input": dict(video_held),
            "mapping": {"schema": mapping_doc.get("schema"), "status": mapping_doc.get("status")},
            "precedence": list(PRECEDENCE) + [ELIGIBLE],
            "counts": {"records": len(records),
                       "by_primary_status": {s: by_status.get(s, 0) for s in STATUSES},
                       "flag_occurrences": dict(collections.Counter(
                           f for r in records for f in r["rationale"] if f in PRECEDENCE))},
            "records": records}
    body["content_sha256"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    return body


def write_manifest(doc: Dict[str, Any], path: str) -> str:
    """Write once: an existing manifest is never overwritten."""
    if os.path.exists(path):
        raise FileExistsError("manifest exists and is never overwritten: %s" % path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "x", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False, sort_keys=True)
    return path


def split_plan(manifest: Dict[str, Any], groups: Sequence[Sequence[str]], *,
               min_independent_matches: int = 3, min_events_per_class: int = 30,
               count_statuses: Iterable[str] = (ELIGIBLE,)) -> Dict[str, Any]:
    """A match-level split plan over INDEPENDENT groups (matches sharing a player form one group).
    Counts only records whose primary status is in `count_statuses` (default: eligible only).
    Never splits a group; blocked when there are fewer independent groups than required."""
    count_statuses = set(count_statuses)
    group_of = {}
    for gi, g in enumerate(groups):
        for m in g:
            if m in group_of:
                raise ValueError("match %s is in two groups" % m)
            group_of[m] = gi
    recs = [r for r in manifest["records"] if r["primary_status"] in count_statuses]
    missing = sorted({r["match_ref"] for r in manifest["records"]} - set(group_of))
    if missing:
        raise ValueError("matches without a group: %s" % missing)
    per_group = collections.defaultdict(collections.Counter)
    for r in recs:
        per_group[group_of[r["match_ref"]]][r["proposed_target"] or "UNMAPPED:" +
                                            str(r["source_label"])] += 1
    totals = collections.Counter()
    for c in per_group.values():
        totals.update(c)
    reasons = []
    if len(groups) < min_independent_matches:
        reasons.append("ONLY_%d_INDEPENDENT_GROUPS_OF_%d_REQUIRED" % (len(groups),
                                                                      min_independent_matches))
    small = sorted(k for k, n in totals.items() if n < min_events_per_class)
    if not recs:
        reasons.append("NO_RECORDS_IN_COUNTED_STATUSES")
    return {"version": VERSION, "status": BLOCKED_SPLIT if reasons else SPLIT_OK,
            "reasons": reasons, "counted_statuses": sorted(count_statuses),
            "independent_groups": [list(g) for g in groups],
            "events_per_group": {"|".join(groups[g]): sum(c.values())
                                 for g, c in sorted(per_group.items())},
            "class_counts_per_group": {"|".join(groups[g]): dict(sorted(c.items()))
                                       for g, c in sorted(per_group.items())},
            "classes_below_minimum": small,
            "note": ("a split assigns whole independent groups; with fewer than %d groups no "
                     "train/validation/test split is independent" % min_independent_matches)}
