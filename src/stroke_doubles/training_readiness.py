"""
Four-player stroke training readiness (`four_player_training_readiness/1`): the checks between
"some annotations exist" and "a supervised stroke classifier may be trained". NOTHING HERE
TRAINS, and nothing here turns a field into a label it does not encode.

    screen(events, taxonomy)      a candidate event becomes a supervised example only with a
                                  human-observed hit, an individual hitter and a stroke label in
                                  the declared target taxonomy; everything else is quarantined
                                  with its reasons, and the reasons are counted
    independent_groups(units)     matches that share a player or the same video bytes belong
                                  together (doubles_datasets' union-find)
    plan_split(units, seed, ...)  whole groups to TRAIN / DEV / HELDOUT (the project's names for
                                  train / validation / test), deterministically; refused below
                                  three independent groups
    verify_split(...)             no group, video or event on two sides; examples follow the match
    checkpoint_record / verify_checkpoint
                                  a checkpoint is identified by its bytes and declared schema; it
                                  is hashed, never opened as a model
    manifest_readiness(...)       what the project's OWN labelled-data manifest supplies: sessions
                                  whose rights are in order for their partition's use, events with
                                  a contact frame, a drawn hitter box and a stroke label, and the
                                  manifest's partitions checked for leakage
    gates(...)                    the eight gates a supervised baseline needs, each on evidence
    decision(...)                 TRAINING_BLOCKED with every reason, or prerequisites met -
                                  which still needs the owner's approval. It never says "train".

A CANDIDATE EVENT
    event_id, source, match_id, rally_id
    frame, frame_scope      MATCH, or CLIP with `frame_offset_verified: true`; a clip-local frame
                            without a verified offset is never treated as a match frame
    fps
    hit       {provenance: OBSERVED (a human annotation) | PREDICTED,
               timing_uncertainty_frames,
               contact_frame_validated: false when the frame is not a contact frame (for
               example a dataset's "shot start")}
    hitter    {kind: PERSON_BOX (a box an annotator drew) | TRACK_VERIFIED (a dataset identity
               mapped to a runtime track by a recorded, verified mapping) | SIDE | SLOT |
               TRACK_RULE (the attribution rule's output) | DATASET_IDENTITY_UNMAPPED (a
               per-match letter with no video to map it) | UNSURE | NOT_VISIBLE,
               provenance: HUMAN | RULE | MODEL}
    stroke    {status: LABELLED | UNSURE | NOT_A_STROKE, label, taxonomy}

THE TARGET TAXONOMY IS AN INPUT (owner-approved); none is defined in this module. A label from
another taxonomy is accepted only through a mapping that carries a verification reference.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence

VERSION = "four_player_training_readiness/1"
PARTITIONS = ("TRAIN", "DEV", "HELDOUT")
MIN_INDEPENDENT_GROUPS = len(PARTITIONS)        # one per partition: a logical minimum, no target
HITTER_OK = ("PERSON_BOX", "TRACK_VERIFIED")
HITTER_REFUSALS = {"SIDE": "HITTER_IS_A_SIDE_NOT_A_PERSON",
                   "SLOT": "HITTER_IS_A_SLOT_NOT_AN_IDENTITY",
                   "TRACK_RULE": "HITTER_IS_A_RULE_OUTPUT_NOT_GROUND_TRUTH",
                   "DATASET_IDENTITY_UNMAPPED": "HITTER_IDENTITY_NOT_MAPPED_TO_A_TRACK",
                   "UNSURE": "HITTER_UNSURE", "NOT_VISIBLE": "HITTER_NOT_VISIBLE"}
SAFE_LOAD_POLICIES = ("WEIGHTS_ONLY", "SAFETENSORS")
BLOCKED, PREREQUISITES_MET = "TRAINING_BLOCKED", "PREREQUISITES_MET_OWNER_APPROVAL_REQUIRED"


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False)


def sha_of(obj) -> str:
    return hashlib.sha256(_canon(obj).encode("ascii")).hexdigest()


# ------------------------------------------------------------------ taxonomy
def taxonomy_problems(taxonomy: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(taxonomy, dict):
        return ["NO_TARGET_TAXONOMY"]
    out = []
    labels = taxonomy.get("labels")
    if not taxonomy.get("id") or not isinstance(labels, list) or not labels or \
            len(set(labels)) != len(labels) or not all(isinstance(x, str) and x for x in labels):
        out.append("TARGET_TAXONOMY_INVALID")
    if not taxonomy.get("owner_approval_reference"):
        out.append("TARGET_TAXONOMY_NOT_OWNER_APPROVED")
    for src, m in sorted((taxonomy.get("mappings") or {}).items()):
        if not isinstance(m, dict) or not isinstance(m.get("labels"), dict):
            out.append("MAPPING_INVALID:%s" % src)
            continue
        bad = sorted(str(v) for v in m["labels"].values()
                     if v is not None and v not in (labels or []))
        if bad:
            out.append("MAPPING_TARGET_NOT_IN_TAXONOMY:%s:%s" % (src, ",".join(bad)))
    return out


def _target_label(stroke: Dict[str, Any], taxonomy: Dict[str, Any]):
    """(label in the target taxonomy or None, reason or None). Never guesses a mapping."""
    lab, src = stroke.get("label"), stroke.get("taxonomy")
    if not isinstance(lab, str) or not lab:
        return None, "STROKE_LABEL_MISSING"
    if src == taxonomy.get("id"):
        return (lab, None) if lab in taxonomy["labels"] else (None,
                                                              "STROKE_NOT_IN_TARGET_TAXONOMY")
    m = (taxonomy.get("mappings") or {}).get(src)
    if not isinstance(m, dict):
        return None, "STROKE_TAXONOMY_HAS_NO_MAPPING"
    if not m.get("verified_by"):
        return None, "STROKE_MAPPING_NOT_VERIFIED"
    if lab not in m["labels"]:
        return None, "STROKE_LABEL_NOT_IN_MAPPING"
    if m["labels"][lab] is None:
        return None, "STROKE_LABEL_HAS_NO_TARGET_CLASS"
    return m["labels"][lab], None


# ------------------------------------------------------------------ screening
def screen_event(ev: Any, taxonomy: Dict[str, Any]) -> Dict[str, Any]:
    """Every reason one candidate cannot be a supervised example; [] when it can."""
    if not isinstance(ev, dict):
        return {"reasons": ["EVENT_NOT_AN_OBJECT"], "label": None}
    r: List[str] = []
    for k in ("event_id", "source", "match_id"):
        if not ev.get(k):
            r.append("MISSING:%s" % k)
    f = ev.get("frame")
    if not _int(f) or f < 0:
        r.append("FRAME_INVALID")
    fps = ev.get("fps")
    fps_ok = isinstance(fps, (int, float)) and not isinstance(fps, bool) and \
        math.isfinite(fps) and fps > 0
    if not fps_ok:
        r.append("FPS_INVALID")
    scope = ev.get("frame_scope")
    if scope not in ("MATCH", "CLIP"):
        r.append("FRAME_SCOPE_UNDECLARED")
    elif scope == "CLIP" and ev.get("frame_offset_verified") is not True:
        r.append("CLIP_LOCAL_FRAME_WITHOUT_VERIFIED_OFFSET")
    hit = ev.get("hit") if isinstance(ev.get("hit"), dict) else {}
    if hit.get("provenance") != "OBSERVED":
        r.append("HIT_IS_NOT_A_HUMAN_OBSERVATION:%s" % hit.get("provenance"))
    if hit.get("contact_frame_validated") is False:
        r.append("HIT_FRAME_IS_NOT_A_VALIDATED_CONTACT_FRAME")
    u = hit.get("timing_uncertainty_frames")
    if u is not None:
        if not _int(u) or u < 0:
            r.append("HIT_TIMING_UNCERTAINTY_INVALID")
        elif fps_ok:
            from src.contact_events.evaluation import tolerance_frames
            if u > tolerance_frames(float(fps)):
                r.append("HIT_TIMING_UNCERTAINTY_EXCEEDS_PROJECT_TOLERANCE")
    h = ev.get("hitter") if isinstance(ev.get("hitter"), dict) else {}
    kind = h.get("kind")
    if kind in HITTER_REFUSALS:
        r.append(HITTER_REFUSALS[kind])
    elif kind not in HITTER_OK:
        r.append("HITTER_MISSING_OR_UNKNOWN_KIND:%s" % kind)
    else:
        if h.get("provenance") != "HUMAN":
            r.append("HITTER_IS_NOT_HUMAN_GROUND_TRUTH:%s" % h.get("provenance"))
        if kind == "TRACK_VERIFIED" and not h.get("mapping_reference"):
            r.append("HITTER_MAPPING_NOT_RECORDED")
    s = ev.get("stroke") if isinstance(ev.get("stroke"), dict) else {}
    label = None
    st = s.get("status")
    if st == "UNSURE":
        r.append("STROKE_LABEL_AMBIGUOUS")
    elif st == "NOT_A_STROKE":
        r.append("NOT_A_STROKE")
    elif st != "LABELLED":
        r.append("STROKE_LABEL_MISSING")
    else:
        label, why = _target_label(s, taxonomy)
        if why:
            r.append(why)
    return {"reasons": r, "label": label if not r else None}


def screen(events: Iterable[Any], taxonomy: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Accepted supervised examples and the quarantine, with counts per reason. Two candidates
    of one match within the project's event tolerance are the same hit seen twice: the later one
    is quarantined (the pipeline's own duplicate policy)."""
    tp = taxonomy_problems(taxonomy)
    events = list(events or [])
    if tp:
        return {"version": VERSION, "status": "NO_USABLE_TARGET_TAXONOMY", "problems": tp,
                "candidates": len(events), "accepted": [], "quarantined": [],
                "exclusion_counts": {"NO_USABLE_TARGET_TAXONOMY": len(events)}}
    accepted, quarantined, counts = [], [], {}
    last_kept: Dict[Any, int] = {}
    order = sorted(range(len(events)),
                   key=lambda i: (str((events[i] or {}).get("match_id")) if isinstance(
                       events[i], dict) else "", (events[i] or {}).get("frame") if isinstance(
                       events[i], dict) and _int(events[i].get("frame")) else -1, i))
    for i in order:
        ev = events[i]
        res = screen_event(ev, taxonomy)
        reasons = list(res["reasons"])
        if not reasons:
            from src.contact_events.evaluation import tolerance_frames
            tol = tolerance_frames(float(ev["fps"]))
            prev = last_kept.get(ev["match_id"])
            if prev is not None and ev["frame"] - prev <= tol:
                reasons.append("DUPLICATE_WITHIN_EVENT_TOLERANCE_OF_FRAME_%d" % prev)
        if reasons:
            quarantined.append({"event_id": ev.get("event_id") if isinstance(ev, dict) else None,
                                "reasons": reasons})
            for x in reasons:
                key = x.split(":")[0] if not x.startswith("DUPLICATE_WITHIN") else \
                    "DUPLICATE_WITHIN_EVENT_TOLERANCE"
                counts[key] = counts.get(key, 0) + 1
            continue
        last_kept[ev["match_id"]] = ev["frame"]
        accepted.append({"event_id": ev["event_id"], "source": ev["source"],
                         "match_id": ev["match_id"], "rally_id": ev.get("rally_id"),
                         "frame": ev["frame"], "fps": ev["fps"], "stroke_class": res["label"],
                         "hitter_kind": ev["hitter"]["kind"],
                         "label_provenance": {"hit": "OBSERVED", "hitter": "HUMAN",
                                              "stroke_source_taxonomy": ev["stroke"].get(
                                                  "taxonomy")}})
    return {"version": VERSION, "status": "SCREENED", "problems": [],
            "candidates": len(events), "accepted": accepted, "quarantined": quarantined,
            "exclusion_counts": dict(sorted(counts.items()))}


# ------------------------------------------------------------------ candidates from adapters
def candidates_from_hit_adapter(result: Dict[str, Any], fps: float) -> List[Dict[str, Any]]:
    """four_player_hit_event/1 records as candidates, AS THEY ARE: a predicted hit with the
    source's timing uncertainty, a rule's hitter (or only a side hint, or nothing), no stroke.
    They are listed so the screening can refuse them explicitly; nothing is promoted."""
    out = []
    for w in result.get("events") or []:
        e = w["event"]
        if e.get("hitter_attribution_status") == "candidate":
            hitter = {"kind": "TRACK_RULE", "provenance": "RULE"}
        elif (w.get("side_hint") or {}).get("value") is not None:
            hitter = {"kind": "SIDE", "provenance": "MODEL"}
        else:
            hitter = {"kind": None, "provenance": None}
        sp = w.get("source_prediction") or {}
        out.append({"event_id": e.get("event_id"), "source": result.get("source"),
                    "match_id": e.get("match_ref"), "rally_id": e.get("rally_id"),
                    "frame": e.get("frame_index"), "frame_scope": "MATCH", "fps": fps,
                    "hit": {"provenance": w.get("hit_provenance"),
                            "timing_uncertainty_frames": sp.get("timing_uncertainty_frames")},
                    "hitter": hitter,
                    "stroke": {"status": "LABELLED" if e.get("stroke_label") else None,
                               "label": e.get("stroke_label"), "taxonomy": e.get("taxonomy")}})
    return out


def candidates_from_manifest(manifest: Dict[str, Any],
                             fps_by_session: Optional[Dict[str, float]] = None
                             ) -> Dict[str, Any]:
    """Events of a VALID doubles_stroke_evaluation_manifest/1 as candidates. An invalid manifest
    yields its problems and no candidates. The manifest holds no frame rate: `fps_by_session`
    is declared by the caller from the video container, and a session without one is refused
    at screening (FPS_INVALID), never assumed to be 30."""
    fps_by_session = fps_by_session or {}
    from src.stroke_doubles import evaluation_manifest as EM
    problems = EM.validate(manifest)
    if problems:
        return {"problems": problems, "candidates": []}
    tax = manifest["classifier_taxonomy"]["id"]
    out = []
    for s in manifest["sessions"]:
        excluded = [tuple(x["frames"]) for x in s.get("exclusions") or []]
        for ev in s.get("events") or []:
            if any(a <= ev["frame"] <= b for a, b in excluded):
                continue
            h = ev.get("hitter") or {}
            out.append({"event_id": "%s:%d" % (s["session_id"], ev["frame"]),
                        "source": s.get("dataset"), "match_id": s["session_id"],
                        "match_format": s.get("match_format"),
                        "rally_id": ev.get("rally_id"), "frame": ev["frame"],
                        "frame_scope": "MATCH", "fps": fps_by_session.get(s["session_id"]),
                        "hit": {"provenance": "OBSERVED",
                                "timing_uncertainty_frames": ev.get("uncertainty_frames")},
                        "hitter": {"kind": h.get("kind"), "provenance": "HUMAN"},
                        "stroke": {"status": ev.get("stroke_status"), "label": ev.get("stroke"),
                                   "taxonomy": tax}})
    return {"problems": [], "candidates": out}


# ------------------------------------------------------------------ splits
def independent_groups(units: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """`units`: [{match_id, players: [pseudonymous keys] | None, video_sha256 | None, events}].
    Matches sharing a player key or the same video bytes form one group."""
    from src.stroke_doubles.doubles_datasets import _groups
    ids = [u.get("match_id") for u in units]
    if not all(ids) or len(set(ids)) != len(ids):
        return {"ok": False, "problems": ["MATCH_IDS_MISSING_OR_DUPLICATE"], "groups": []}
    members = {}
    for u in units:
        keys = ["player:%s" % p for p in (u.get("players") or [])]
        if u.get("video_sha256"):
            keys.append("video:%s" % u["video_sha256"])
        if u.get("group"):                       # a group somebody DECLARED (e.g. in a manifest)
            keys.append("group:%s" % u["group"])
        members[u["match_id"]] = keys
    unknown = sorted(u["match_id"] for u in units if not u.get("players"))
    return {"ok": True, "problems": [], "groups": _groups(members),
            "player_overlap": "ASSESSED" if not unknown else
            "UNKNOWN_FOR_%d_OF_%d_MATCHES: no player identity metadata" % (len(unknown),
                                                                        len(units)),
            "matches_without_player_identity": unknown}


def plan_split(units: Sequence[Dict[str, Any]], seed: int,
               fractions: Dict[str, float]) -> Dict[str, Any]:
    """Whole independent groups to TRAIN / DEV / HELDOUT, in an order fixed by `seed`.
    `fractions` is declared by the caller (no default). Refused below three groups."""
    if not _int(seed):
        return {"ok": False, "problems": ["SEED_NOT_AN_INTEGER"]}
    if set(fractions or {}) != set(PARTITIONS) or \
            any(not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0
                for v in fractions.values()) or abs(sum(fractions.values()) - 1.0) > 1e-9:
        return {"ok": False, "problems": ["FRACTIONS_MUST_COVER_TRAIN_DEV_HELDOUT_AND_SUM_TO_1"]}
    g = independent_groups(units)
    if not g["ok"]:
        return {"ok": False, "problems": g["problems"]}
    groups = g["groups"]
    if len(groups) < MIN_INDEPENDENT_GROUPS:
        return {"ok": False, "groups": groups, "player_overlap": g["player_overlap"],
                "problems": ["TOO_FEW_INDEPENDENT_GROUPS:%d_OF_%d" % (len(groups),
                                                                     MIN_INDEPENDENT_GROUPS)]}
    ordered = sorted(groups, key=lambda m: hashlib.sha256(
        ("%d|%s" % (seed, "+".join(m))).encode("utf-8")).hexdigest())
    # one group to every partition, then the rest by the declared fractions (largest remainder)
    rest = len(ordered) - len(PARTITIONS)
    share = {p: fractions[p] * rest for p in PARTITIONS}
    quota = {p: 1 + int(math.floor(share[p])) for p in PARTITIONS}
    left = len(ordered) - sum(quota.values())
    for p in sorted(PARTITIONS, key=lambda q: (-(share[q] - math.floor(share[q])),
                                              PARTITIONS.index(q)))[:left]:
        quota[p] += 1
    assignment, i = {}, 0
    for p in ("HELDOUT", "DEV", "TRAIN"):               # the test set is fixed first
        for members in ordered[i:i + quota[p]]:
            for m in members:
                assignment[m] = p
        i += quota[p]
    return {"ok": True, "problems": [], "seed": seed, "fractions": dict(fractions),
            "groups": groups, "player_overlap": g["player_overlap"],
            "assignment": dict(sorted(assignment.items()))}


def verify_split(units: Sequence[Dict[str, Any]], assignment: Dict[str, str],
                 examples: Sequence[Dict[str, Any]] = ()) -> List[str]:
    """Every way a split leaks; [] when it does not. Checked against the units again, so a
    hand-edited assignment is caught too."""
    out = []
    g = independent_groups(units)
    if not g["ok"]:
        return g["problems"]
    for u in units:
        if assignment.get(u["match_id"]) not in PARTITIONS:
            out.append("MATCH_NOT_ASSIGNED:%s" % u["match_id"])
    for members in g["groups"]:
        parts = {assignment.get(m) for m in members}
        if len(parts) > 1:
            out.append("GROUP_ON_SEVERAL_SIDES:%s" % "+".join(members))
    by_video: Dict[str, set] = {}
    for u in units:
        if u.get("video_sha256"):
            by_video.setdefault(u["video_sha256"], set()).add(assignment.get(u["match_id"]))
    out += ["SAME_VIDEO_ON_SEVERAL_SIDES:%s" % v[:12] for v, p in sorted(by_video.items())
            if len(p) > 1]
    seen: Dict[tuple, str] = {}
    known = {u["match_id"] for u in units}
    for ex in examples:
        m = ex.get("match_id")
        if m not in known:
            out.append("EXAMPLE_OF_AN_UNDECLARED_MATCH:%s" % ex.get("event_id"))
            continue
        part = ex.get("partition", assignment.get(m))
        if part != assignment.get(m):
            out.append("EXAMPLE_NOT_WITH_ITS_MATCH:%s" % ex.get("event_id"))
        key = (m, ex.get("frame"))
        if key in seen and seen[key] != part:
            out.append("SAME_EVENT_ON_SEVERAL_SIDES:%s" % ex.get("event_id"))
        seen.setdefault(key, part)
    return sorted(set(out))


def manifest_leakage(manifest: Dict[str, Any]) -> List[str]:
    """Leakage in a doubles_stroke_evaluation_manifest/1 as its author partitioned it: a declared
    group on several sides, and - which the manifest's own validator does not check - the SAME
    VIDEO BYTES in two partitions. The manifest carries no cross-session player identity, so
    player overlap beyond the declared groups stays unknown."""
    sessions = [s for s in (manifest.get("sessions") or []) if isinstance(s, dict)]
    units = [{"match_id": s.get("session_id"), "players": None, "group": s.get("group"),
              "video_sha256": s.get("video_sha256"), "events": len(s.get("events") or [])}
             for s in sessions]
    return verify_split(units, {s.get("session_id"): s.get("partition") for s in sessions})


def split_manifest(units: Sequence[Dict[str, Any]], plan: Dict[str, Any],
                   examples: Sequence[Dict[str, Any]],
                   source_hashes: Dict[str, str]) -> Dict[str, Any]:
    """The deterministic record of one split: seed, sources, composition and class counts per
    partition. The same inputs give the same `content_sha256`."""
    if not plan.get("ok"):
        raise ValueError("no split to record: %s" % ", ".join(plan.get("problems") or []))
    problems = verify_split(units, plan["assignment"], examples)
    if problems:
        raise ValueError("the split leaks: %s" % ", ".join(problems))
    comp = {p: {"matches": 0, "groups": 0, "examples": 0, "classes": {}} for p in PARTITIONS}
    for members in plan["groups"]:
        comp[plan["assignment"][members[0]]]["groups"] += 1
    for u in units:
        comp[plan["assignment"][u["match_id"]]]["matches"] += 1
    for ex in examples:
        c = comp[plan["assignment"][ex["match_id"]]]
        c["examples"] += 1
        c["classes"][ex["stroke_class"]] = c["classes"].get(ex["stroke_class"], 0) + 1
    for c in comp.values():
        c["classes"] = dict(sorted(c["classes"].items()))
    doc = {"version": VERSION, "kind": "split_manifest", "seed": plan["seed"],
           "fractions": plan["fractions"], "unit": "MATCH (grouped by shared player or video)",
           "assignment": plan["assignment"], "groups": plan["groups"],
           "player_overlap": plan["player_overlap"], "composition": comp,
           "source_hashes": dict(sorted(source_hashes.items()))}
    doc["content_sha256"] = sha_of(doc)
    return doc


# ------------------------------------------------------------------ the project's labelled data
# The use a session's partition implies. A DEV session both steers training and is scored.
USES_OF_PARTITION = {"TRAIN": ("training",), "DEV": ("training", "evaluation"),
                     "HELDOUT": ("evaluation",)}
GATES = ("RIGHTS_CLEARED_DOUBLES_FOOTAGE", "CONTACT_TIMESTAMPS", "INDIVIDUAL_HITTER_IDENTITIES",
         "STROKE_LABELS", "ANNOTATIONS_VALID", "MATCH_DISJOINT_SPLIT", "OWNER_TAXONOMY",
         "ACCEPTANCE_CRITERIA")


def manifest_fps(session: Dict[str, Any]) -> Optional[float]:
    """The frame rate a session's OWN events state (frame / timestamp_s). The manifest has no
    frame-rate field and none is assumed: None when no event has a positive frame and time, or
    when any event is more than one frame away from what the others imply."""
    pairs = []
    for ev in session.get("events") or []:
        f, t = ev.get("frame"), ev.get("timestamp_s")
        if _int(f) and f > 0 and isinstance(t, (int, float)) and not isinstance(t, bool) \
                and math.isfinite(t) and t > 0:
            pairs.append((f, float(t)))
    if not pairs:
        return None
    f, t = max(pairs, key=lambda p: (p[1], p[0]))        # the latest event: least rounding effect
    fps = f / t
    if any(abs(fr - fps * ts) > 1.0 for fr, ts in pairs):
        return None
    return round(fps, 3)


def manifest_rights(manifest: Dict[str, Any], reviews) -> List[str]:
    """Every session needs a CURRENT RIGHTS_CLEARED decision in the footage-rights review log
    (`reviews`, a RightsReviews) for these exact bytes and this exact declaration, permitting
    the use its partition implies (USES_OF_PARTITION), and the manifest must cite that decision.
    As evaluation_manifest.rights_check, which covers `evaluation` only."""
    out = []
    for i, s in enumerate(manifest.get("sessions") or []):
        where = "sessions[%d]" % i
        perm = s.get("permissions") or {}
        cur = reviews.current(str(s.get("video_sha256") or ""), perm.get("declaration_sha256"))
        if cur.get("state") != "DECIDED":
            out.append("%s:RIGHTS_NOT_DECIDED:%s" % (where, cur.get("reason") or cur.get("state")))
            continue
        if cur.get("decision") != "RIGHTS_CLEARED":
            out.append("%s:RIGHTS_NOT_CLEARED:%s" % (where, cur.get("decision")))
            continue
        for use in USES_OF_PARTITION.get(s.get("partition"), ("training", "evaluation")):
            if use not in (cur.get("permitted_uses") or []):
                out.append("%s:%s_USE_NOT_PERMITTED" % (where, use.upper()))
        ref = str(perm.get("rights_decision_ref") or "")
        if not ref or not str(cur.get("entry_sha256") or "").startswith(ref):
            out.append("%s:RIGHTS_REFERENCE_DOES_NOT_NAME_THE_CURRENT_DECISION" % where)
    return out


def manifest_readiness(manifest: Optional[Dict[str, Any]], reviews,
                       taxonomy: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """What the project's own doubles_stroke_evaluation_manifest/1 supplies for four-player
    stroke training: sessions whose rights are in order, events with a contact frame, a drawn
    hitter box and a stroke label, the screened examples, and the manifest's OWN partitions
    checked for leakage. `manifest` None = no manifest exists."""
    if manifest is None:
        return {"present": False}
    from src.stroke_doubles import evaluation_manifest as EM
    problems = EM.validate(manifest)
    if problems:
        return {"present": True, "valid": False, "problems": problems[:40],
                "problem_count": len(problems)}
    sessions = manifest["sessions"]
    rights = manifest_rights(manifest, reviews)
    in_order = [not any(x.startswith("sessions[%d]:" % i) for x in rights)
                for i in range(len(sessions))]
    doubles = {s["session_id"] for s in sessions if s["match_format"] == "DOUBLES"}
    usable = {s["session_id"] for s, ok in zip(sessions, in_order)
              if ok and s["match_format"] == "DOUBLES"}
    mt = manifest["classifier_taxonomy"]
    tax = taxonomy_problems(taxonomy)
    if not tax and (mt.get("id") != taxonomy["id"] or
                    list(mt.get("labels") or []) != list(taxonomy["labels"])):
        tax = ["MANIFEST_TAXONOMY_IS_NOT_THE_OWNER_TAXONOMY"]
    fps = {s["session_id"]: manifest_fps(s) for s in sessions}
    cands = [c for c in candidates_from_manifest(manifest, fps)["candidates"]
             if c["match_id"] in doubles]
    mine = [c for c in cands if c["match_id"] in usable]
    labelled = [c for c in mine if c["stroke"]["status"] == "LABELLED"]
    boxed = [c for c in mine if c["hitter"]["kind"] == "PERSON_BOX"]
    scr = screen(mine, None if tax else taxonomy)
    part_of = {s["session_id"]: s["partition"] for s in sessions}
    group_of = {s["session_id"]: s["group"] for s in sessions}
    comp = {p: {"doubles_sessions": 0, "groups": set(), "examples": 0, "classes": {}}
            for p in PARTITIONS}
    for sid in usable:
        comp[part_of[sid]]["doubles_sessions"] += 1
        comp[part_of[sid]]["groups"].add(group_of[sid])
    for ex in scr["accepted"]:
        c = comp[part_of[ex["match_id"]]]
        c["examples"] += 1
        c["classes"][ex["stroke_class"]] = c["classes"].get(ex["stroke_class"], 0) + 1
    for c in comp.values():
        c["groups"] = len(c["groups"])
        c["classes"] = dict(sorted(c["classes"].items()))
    split = manifest_leakage(manifest) + ["NO_FOUR_PLAYER_EXAMPLES_IN_%s" % p
                                          for p in PARTITIONS if comp[p]["examples"] == 0]
    return {"present": True, "valid": True, "sessions": len(sessions),
            "doubles_sessions": len(doubles), "doubles_sessions_rights_in_order": len(usable),
            "rights_problems": rights,
            "events": {"doubles_candidates": len(cands), "in_rights_cleared_sessions": len(mine),
                       "with_contact_frame": sum(1 for c in mine if _int(c["frame"])),
                       "with_hitter_box": len(boxed), "with_stroke_label": len(labelled),
                       "with_hitter_box_and_stroke_label": sum(
                           1 for c in boxed if c["stroke"]["status"] == "LABELLED")},
            "sessions_without_a_stated_frame_rate": sorted(
                sid for sid in usable if fps[sid] is None),
            "taxonomy_problems": tax,
            "screening": {"status": scr["status"], "candidates": scr["candidates"],
                          "accepted": len(scr["accepted"]),
                          "exclusion_counts": scr["exclusion_counts"]},
            "composition": comp, "split_problems": split,
            "player_overlap": "UNKNOWN_BEYOND_THE_DECLARED_GROUPS: the manifest carries no "
                              "cross-session player identity"}


def gates(m: Dict[str, Any], taxonomy: Optional[Dict[str, Any]], acceptance_state: str,
          acceptance_missing: Sequence[str]) -> List[Dict[str, Any]]:
    """The eight gates a supervised four-player baseline needs, each passed or failed on
    evidence. `m` is manifest_readiness()'s result. Six of them need the project's manifest: with
    none, or an invalid one, they fail together and say so."""
    def g(name, passed, evidence):
        return {"gate": name, "passed": bool(passed), "evidence": evidence}
    tax = taxonomy_problems(taxonomy)
    if not m.get("present") or not m.get("valid"):
        why = {"reason": "PROJECT_MANIFEST_INVALID", "problems": m.get("problems"),
               "problem_count": m.get("problem_count")} if m.get("present") else \
            {"reason": "NO_PROJECT_MANIFEST"}
        out = [g(name, False, why) for name in GATES[:6]]
    else:
        ev, scr = m["events"], m["screening"]
        tax = m["taxonomy_problems"]
        out = [
            g(GATES[0], m["doubles_sessions"] > 0 and not m["rights_problems"],
              {"doubles_sessions": m["doubles_sessions"],
               "rights_in_order": m["doubles_sessions_rights_in_order"],
               "rights_problems": m["rights_problems"][:20]}),
            g(GATES[1], ev["with_contact_frame"] > 0,
              {"events_with_a_contact_frame": ev["with_contact_frame"]}),
            g(GATES[2], ev["with_hitter_box"] > 0,
              {"events_with_a_drawn_hitter_box": ev["with_hitter_box"],
               "of": ev["in_rights_cleared_sessions"]}),
            g(GATES[3], ev["with_stroke_label"] > 0,
              {"events_with_a_stroke_label": ev["with_stroke_label"],
               "of": ev["in_rights_cleared_sessions"]}),
            g(GATES[4], scr["status"] == "SCREENED" and scr["accepted"] > 0,
              {"candidates": scr["candidates"], "accepted": scr["accepted"],
               "exclusion_counts": scr["exclusion_counts"]}),
            g(GATES[5], not m["split_problems"],
              {"problems": m["split_problems"], "composition": m["composition"],
               "player_overlap": m["player_overlap"]})]
    out.append(g(GATES[6], not tax, {"problems": tax}))
    out.append(g(GATES[7], acceptance_state == "VALID",
                 {"state": acceptance_state, "owner_values_missing": len(acceptance_missing)}))
    return out


# ------------------------------------------------------------------ checkpoints
def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def checkpoint_record(path: str, *, io_schema: str, taxonomy: Dict[str, Any],
                      split_manifest_sha256: str, config_sha256: str,
                      load_policy: str) -> Dict[str, Any]:
    """What identifies a trained checkpoint. The file is read as bytes only."""
    return {"version": VERSION, "kind": "checkpoint_record",
            "sha256": file_sha256(path), "bytes": os.path.getsize(path),
            "io_schema": io_schema, "taxonomy_id": taxonomy.get("id"),
            "labels_sha256": sha_of(list(taxonomy.get("labels") or [])),
            "split_manifest_sha256": split_manifest_sha256, "config_sha256": config_sha256,
            "load_policy": load_policy}


def verify_checkpoint(path: str, record: Dict[str, Any], taxonomy: Dict[str, Any],
                      io_schema: Optional[str] = None) -> List[str]:
    """Integrity and schema compatibility, without opening the file as a model."""
    if io_schema is None:
        from src.stroke_doubles.shared_interface import VERSION as io_schema  # noqa: N811
    need = ("sha256", "bytes", "io_schema", "taxonomy_id", "labels_sha256",
            "split_manifest_sha256", "config_sha256", "load_policy")
    if not isinstance(record, dict) or any(not record.get(k) for k in need):
        return ["CHECKPOINT_RECORD_INCOMPLETE"]
    out = []
    if not os.path.isfile(path):
        return ["CHECKPOINT_FILE_MISSING"]
    if os.path.getsize(path) != record["bytes"]:
        out.append("CHECKPOINT_SIZE_MISMATCH")
    if file_sha256(path) != record["sha256"]:
        out.append("CHECKPOINT_SHA256_MISMATCH")
    if record["io_schema"] != io_schema:
        out.append("IO_SCHEMA_INCOMPATIBLE:%s!=%s" % (record["io_schema"], io_schema))
    if record["taxonomy_id"] != taxonomy.get("id") or \
            record["labels_sha256"] != sha_of(list(taxonomy.get("labels") or [])):
        out.append("TAXONOMY_INCOMPATIBLE")
    if record["load_policy"] not in SAFE_LOAD_POLICIES:
        out.append("UNSAFE_LOAD_POLICY:%s" % record["load_policy"])
    return out


# ------------------------------------------------------------------ rights and the decision
def rights_evidence(ledger_path: str) -> Dict[str, Any]:
    """How many footage-rights decisions exist that name `training`. A non-zero count is NOT
    clearance - each video is checked with RightsReviews.current - but zero is a blocker."""
    if not os.path.isfile(ledger_path):
        return {"ledger_present": False, "decisions": 0, "cleared_naming_training": 0}
    decisions = cleared = 0
    with open(ledger_path, encoding="utf-8") as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict) and e.get("decision"):
                decisions += 1
                cleared += int(e.get("decision") == "RIGHTS_CLEARED" and
                               "training" in (e.get("permitted_uses") or []))
    return {"ledger_present": True, "decisions": decisions, "cleared_naming_training": cleared}


def decision(*, eligibility: Dict[str, Any], screening: Dict[str, Any],
             split: Optional[Dict[str, Any]], acceptance_state: str,
             acceptance_missing: Sequence[str], taxonomy: Optional[Dict[str, Any]],
             rights: Dict[str, Any]) -> Dict[str, Any]:
    """The training decision from evidence only. `eligibility`: {source: {tasks: {...}}}."""
    blockers = []

    def block(code, evidence):
        blockers.append({"code": code, "evidence": evidence})
    eligible = sorted(s for s, v in eligibility.items()
                      if v["tasks"]["stroke_training"]["status"]
                      == "ELIGIBLE_FOR_STROKE_TRAINING")
    if not eligible:
        block("NO_SOURCE_ELIGIBLE_FOR_STROKE_TRAINING",
              {s: v["tasks"]["stroke_training"]["status"] for s, v in
               sorted(eligibility.items())})
    tp = taxonomy_problems(taxonomy)
    if tp:
        block("TARGET_TAXONOMY_NOT_USABLE", tp)
    acc = screening.get("accepted")              # the examples, or only their count
    n = acc if _int(acc) else len(acc or [])
    if n == 0:
        block("NO_SUPERVISED_EXAMPLES", {"candidates": screening.get("candidates", 0),
                                         "exclusion_counts": screening.get("exclusion_counts")})
    if split is None or not split.get("ok"):
        block("NO_VALID_MATCH_LEVEL_SPLIT", (split or {}).get("problems") or ["NO_SPLIT_PLANNED"])
    if acceptance_state != "VALID":
        block("ACCEPTANCE_CRITERIA_NOT_SET", {"state": acceptance_state,
                                              "owner_values_missing": len(acceptance_missing)})
    if not rights.get("cleared_naming_training"):
        block("NO_RIGHTS_DECISION_PERMITTING_TRAINING", rights)
    return {"version": VERSION, "kind": "training_decision",
            "status": BLOCKED if blockers else PREREQUISITES_MET,
            "training_started": False, "supervised_examples": n,
            "sources_eligible_for_stroke_training": eligible, "blockers": blockers,
            "note": "PREREQUISITES_MET is not an instruction to train: training needs the "
                    "project owner's recorded approval"}
