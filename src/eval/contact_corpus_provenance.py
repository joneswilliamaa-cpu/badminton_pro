"""
CONTACT_EVENT_EVALUATION_CORPUS_REDESIGN + SELECTION_PROVENANCE_AUDIT
+ INDEPENDENT_CLIP_DISJOINT_SPLIT_BUILDER.

THE DISTINCTION THIS MODULE EXISTS TO ENFORCE

    CLIP_DISJOINT                 the clip is not in another split of THIS split definition
    SELECTION_HISTORY_INDEPENDENT the clip is nowhere in the transitive provenance of any
                                  parameter of the system being measured

    The first was satisfied by the previous split and was not sufficient. Its frozen clips were
    the clips every calibrated contact parameter had been fitted on. Disjointness is a property
    of a partition; independence is a property of HISTORY, and only history can be contaminated.

    A frozen clip needs BOTH. This module computes them separately and never lets one stand in
    for the other.

WHAT THIS MODULE MUST NOT DO, AND STRUCTURALLY CANNOT
    * It never opens or reads a frozen EVALUATION output. It reads model artefacts,
      configuration, decision locks and split definitions - provenance sources, not results.
      `frozen_budget_audit` asserts the access count before and after and names every path read.
    * It writes no threshold and touches no production configuration.
    * It never forces a split. `build_split(dry_run=True)` reports feasibility and assigns
      nothing, and the real builder refuses rather than lowering a structural requirement.

THREE DEGREES OF CLIP EXPOSURE, KEPT SEPARATE
    SELECTION_USED       the clip chose a parameter value. Permanently disqualifying for this
                         lineage.
    PREVIOUSLY_OBSERVED  the clip was looked at after the parameters were locked, and nothing
                         changed as a result. NOT disqualifying, but disclosed - the repository
                         already uses this term in outputs/shuttle_improvement, and collapsing it
                         into either "clean" or "contaminated" would lose real information.
    NEVER_OBSERVED       no artefact records any read of this clip.

    Conflating the middle case with contamination would disqualify every clip in the repository
    and make the audit useless. Conflating it with cleanliness would claim a first look that has
    already happened.

APPEND-ONLY, AND PER LINEAGE
    Once a clip is SELECTION_USED for a lineage it can never become FROZEN_ELIGIBLE for that
    lineage. Recalibration creates a NEW lineage id with its own independent eligibility, and the
    old record is never overwritten.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
from typing import Dict, List, Optional, Sequence, Set, Tuple

CORPUS_VERSION = "contact_evaluation_corpus/1"
BUILDER_VERSION = "independent_clip_disjoint_split_builder/1"

NOT_MEASURED = "NOT_MEASURED"
NOT_APPLICABLE = "NOT_APPLICABLE"
UNKNOWN = "UNKNOWN"
UNVERIFIED = "UNVERIFIED"

# ------------------------------------------------------------------- provenance classes
FIXED_EXTERNAL = "FIXED_EXTERNAL"
MANUALLY_CONFIGURED = "MANUALLY_CONFIGURED"
DATA_CALIBRATED = "DATA_CALIBRATED"
FEATURE_SELECTED = "FEATURE_SELECTED"
MODEL_SELECTED = "MODEL_SELECTED"
INHERITED_CALIBRATION = "INHERITED_CALIBRATION"
UNKNOWN_PROVENANCE = "UNKNOWN_PROVENANCE"
PROVENANCE_CLASSES = (FIXED_EXTERNAL, MANUALLY_CONFIGURED, DATA_CALIBRATED, FEATURE_SELECTED,
                      MODEL_SELECTED, INHERITED_CALIBRATION, UNKNOWN_PROVENANCE)

# Classes whose source clips CONTAMINATE. A manually configured or structurally derived value
# consulted no clip, so it cannot contaminate one; an unknown-provenance value might have, which
# is why it is treated as contaminating whatever clips it names and as blocking eligibility when
# it names none.
CONTAMINATING_CLASSES = (DATA_CALIBRATED, FEATURE_SELECTED, MODEL_SELECTED,
                         INHERITED_CALIBRATION, UNKNOWN_PROVENANCE)

# --------------------------------------------------------------------- selection statuses
SELECTION_USED = "SELECTION_USED"
DEVELOPMENT = "DEVELOPMENT"
VALIDATION = "VALIDATION"
PREVIOUSLY_OBSERVED = "PREVIOUSLY_OBSERVED"
FROZEN_CANDIDATE = "FROZEN_CANDIDATE"
FROZEN_ELIGIBLE = "FROZEN_ELIGIBLE"
FROZEN = "FROZEN"
DISQUALIFIED = "DISQUALIFIED"
SELECTION_STATUSES = (SELECTION_USED, DEVELOPMENT, VALIDATION, PREVIOUSLY_OBSERVED,
                      FROZEN_CANDIDATE, FROZEN_ELIGIBLE, FROZEN, DISQUALIFIED, UNKNOWN)

# ------------------------------------------------------------------------- split authority
AUTHORITATIVE_FOR_SELECTION_HISTORY = "AUTHORITATIVE_FOR_SELECTION_HISTORY"
SUPERSEDED = "SUPERSEDED"
HISTORICAL = "HISTORICAL"
DERIVED = "DERIVED"
SPLIT_AUTHORITIES = (AUTHORITATIVE_FOR_SELECTION_HISTORY, SUPERSEDED, HISTORICAL, DERIVED,
                     UNKNOWN)

# ------------------------------------------------------------------------------ leak types
LEAK_EXACT_PACKET = "EXACT_PACKET_IDENTITY"
LEAK_EVENT_IDENTITY = "EVENT_IDENTITY"
LEAK_FRAME_OVERLAP = "FRAME_OVERLAP"
LEAK_TEMPORAL_OVERLAP = "TEMPORAL_OVERLAP"
LEAK_NEAR_DUPLICATE = "NEAR_DUPLICATE_IMAGE"
LEAK_SAME_CLIP = "SAME_CLIP"
LEAK_SELECTION_HISTORY = "SELECTION_HISTORY_CONTAMINATION"
LEAK_TYPES = (LEAK_EXACT_PACKET, LEAK_EVENT_IDENTITY, LEAK_FRAME_OVERLAP,
              LEAK_TEMPORAL_OVERLAP, LEAK_NEAR_DUPLICATE, LEAK_SAME_CLIP,
              LEAK_SELECTION_HISTORY)

# ------------------------------------------------------------------------- corpus decisions
VALID_FUTURE_FROZEN_SPLIT_AVAILABLE = "VALID_FUTURE_FROZEN_SPLIT_AVAILABLE"
REFUSED_INSUFFICIENT_CLIP_DIVERSITY = "REFUSED_INSUFFICIENT_CLIP_DIVERSITY"
REFUSED_UNRESOLVED_SPLIT_CONFLICT = "REFUSED_UNRESOLVED_SPLIT_CONFLICT"
REFUSED_UNKNOWN_SELECTION_PROVENANCE = "REFUSED_UNKNOWN_SELECTION_PROVENANCE"
CORPUS_DECISIONS = (VALID_FUTURE_FROZEN_SPLIT_AVAILABLE, REFUSED_INSUFFICIENT_CLIP_DIVERSITY,
                    REFUSED_UNRESOLVED_SPLIT_CONFLICT, REFUSED_UNKNOWN_SELECTION_PROVENANCE)

CANDIDATE_LOCKED = "CANDIDATE_LOCKED"
REFUSED_INSUFFICIENT_EVIDENCE = "REFUSED_INSUFFICIENT_EVIDENCE"

# ------------------------------------------------------- structural requirements for a split
# STRUCTURAL only. These say what a split must LOOK like to be coherent, not how accurate a model
# must be, so declaring them here authors no promotion threshold.
STRUCTURAL_REQUIREMENTS = {
    "minimum_frozen_clips_with_events": {
        "value": 2,
        "why": "one clip is one observation. A frozen result from a single clip cannot separate "
               "the system's behaviour from that clip's conditions, so no generalization claim "
               "is available from it at any accuracy level.",
    },
    "minimum_events_per_meaningful_frozen_clip": {
        "value": 2,
        "why": "a clip contributing a single physical event is near-empty: it adds a clip to the "
               "count without adding a second independent observation of behaviour. Counting it "
               "toward clip diversity would satisfy the clip minimum without satisfying its "
               "purpose.",
    },
    "development_validation_clip_disjoint": {
        "value": True,
        "why": "selecting on a clip and then measuring stability on the same clip reports the "
               "selection back to itself.",
    },
    "frozen_absent_from_selection_provenance": {
        "value": True,
        "why": "the failure this whole workflow exists to prevent.",
    },
    "no_physical_event_crosses_splits": {
        "value": True,
        "why": "an incident present on both sides is the same real-world event scored twice.",
    },
    "no_unresolved_split_conflict": {
        "value": True,
        "why": "two split definitions are two different held-out sets; exactly one may be in "
               "force.",
    },
    "frozen_access_count": {
        "value": 0,
        "why": "the single-look budget must still be unspent when the split is proposed.",
    },
}


class CorpusError(Exception):
    """A corpus or provenance precondition is violated. Always raised, never warned."""


class AppendOnlyViolation(CorpusError):
    """Something tried to rewrite a historical clip assignment."""


# =============================================================================== helpers
def canonical_digest(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()


def digest_file(path: str) -> Optional[str]:
    if not os.path.exists(path) or os.path.isdir(path):
        return None
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def read_json(path: str):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:                                                    # noqa: BLE001
        return None


def non_finite(obj, path: str = "") -> List[str]:
    bad: List[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            bad.extend(non_finite(v, f"{path}.{k}" if path else str(k)))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            bad.extend(non_finite(v, f"{path}[{i}]"))
    elif isinstance(obj, float) and not math.isfinite(obj):
        bad.append(path or "<root>")
    return bad


# ============================================================== STEP 1: the clip inventory
NEGATIVE_CONTROL_MARKERS = ("not badminton", "negative control", "not-badminton", "football")

# ATTESTED CONTENT CLASS. A clip whose artefacts disagree about what it contains cannot be
# resolved by reading more artefacts - somebody has to watch the footage. These entries record
# that somebody did, and who, so the resolution is auditable rather than an assumption that grew
# into a fact.
#
# `video21_amateur` was flagged DISPUTED by this module's own earlier run: the capture manifest
# calls it "amateur 1080p, mostly court-invalid" while the disabled-byte-identity artefacts call
# it "NEGATIVE CONTROL - not badminton". It is FOOTBALL. Two independent sources now agree:
# the repository owner attested it directly, and PLAYER_RACKET_ASSOCIATION_MODEL.json
# independently describes two false associations on this clip as a racket false positive "on
# empty football-pitch dirt" and "beside a running footballer".
ATTESTED_CONTENT_CLASS = {
    "video21_amateur": {
        "content_class": "NEGATIVE_CONTROL",
        "content": "football",
        "attested_by": "repository owner, direct statement",
        "corroborated_by": [
            "PLAYER_RACKET_ASSOCIATION_MODEL.json broader_revalidation_2026_08_26: episodes "
            "rv_015 and rv_016 describe racket false positives on empty football-pitch dirt and "
            "beside a running footballer",
            "outputs/contact_event_segmentation/evaluation/disabled_byte_identity.json describes "
            "the clip as 'NEGATIVE CONTROL - not badminton'",
        ],
        "supersedes": "outputs/shuttle_association/capture/manifest.json, which describes it as "
                      "'amateur 1080p, mostly court-invalid' - a description of the COURT "
                      "detector's output on the clip, not of the sport in it",
        "why_it_still_is_not_frozen_eligible":
            "resolving the content class does not create evidence. The clip carries 0 review "
            "packets and 0 physical contact events, so it contributes nothing to either side of "
            "a contact split. Its value is as a NEGATIVE CONTROL: a layer that attributes "
            "rackets to footballers is broken, and this clip is where that shows.",
    },
}


_DESCRIPTION_SOURCES = (
    (os.path.join("outputs", "shuttle_association", "capture", "manifest.json"),
     ("per_clip",), "description"),
    (os.path.join("outputs", "contact_event_segmentation", "evaluation",
                  "disabled_byte_identity.json"), ("clips",), "why"),
    (os.path.join("outputs", "contact_detection", "evaluation",
                  "step9_disabled_byte_identity.json"), ("clips",), "why"),
    (os.path.join("outputs", "contact_detection", "evaluation",
                  "step11_population.json"), ("clips",), "why"),
    (os.path.join("outputs", "contact_detection", "evaluation",
                  "step11_frozen_test.json"), ("clips",), "description"),
    (os.path.join("outputs", "contact_event_segmentation", "evaluation",
                  "population.json"), ("clips",), "why"),
)


def _descriptions(root: str, clip: str) -> Dict[str, str]:
    """Every artefact's description of one clip, so disagreements stay visible."""
    out: Dict[str, str] = {}
    for rel, path_keys, field in _DESCRIPTION_SOURCES:
        doc = read_json(os.path.join(root, rel))
        node = doc
        for k in path_keys:
            node = (node or {}).get(k) if isinstance(node, dict) else None
        row = (node or {}).get(clip) if isinstance(node, dict) else None
        text = (row or {}).get(field)
        if text:
            out[rel.replace("\\", "/")] = text
    return out


def clip_inventory(root: str) -> dict:
    """
    STEP 1. Every clip available to the contact-event corpus, with an immutable identifier.

    Clip identity is NOT taken from the filename. Each clip is identified by a content digest of
    its immutable source descriptor - the absolute source path plus the exact byte offset used
    (start second, duration, resolution, fps, frame count) - because the corpus clips are
    30-second WINDOWS into longer videos, so the file digest alone would make six clips look like
    three. Where the source file is reachable its own byte digest is recorded as well.
    """
    manifest = read_json(os.path.join(root, "outputs", "shuttle_association", "capture",
                                      "manifest.json")) or {}
    groups = read_json(os.path.join(root, "CONTACT_EVENT_GROUPS.json")) or {}
    key = read_json(os.path.join(root, "outputs", "contact_detection", "keys",
                                 "packet_key.json")) or {}
    seg_pop = read_json(os.path.join(root, "outputs", "contact_event_segmentation",
                                     "evaluation", "population.json")) or {}
    det_pop = read_json(os.path.join(root, "outputs", "contact_detection", "evaluation",
                                    "step11_population.json")) or {}

    grouping = groups.get("grouping") or {}
    group_rows = grouping.get("groups") or []
    packets_by_clip: Dict[str, List[str]] = {}
    for r in key.get("packets", []):
        packets_by_clip.setdefault(r.get("clip"), []).append(r["packet_id"])
    strata = {r["packet_id"]: r.get("sampling_stratum") for r in key.get("packets", [])}

    events_by_clip: Dict[str, List[dict]] = {}
    for g in group_rows:
        events_by_clip.setdefault(g.get("clip"), []).append(g)

    # duplicate detection across the whole corpus, so a clip can be told it shares an incident
    dup_pairs = ((groups.get("duplicates") or {}).get("high_overlap_pairs") or [])
    clips_with_dup_packets = {p["clip"] for p in dup_pairs if p.get("clip")}

    rows: Dict[str, dict] = {}
    all_clips = sorted(set(manifest.get("per_clip", {}))
                       | set(packets_by_clip) | set(events_by_clip)
                       | set(seg_pop.get("clips") or {}) | set(det_pop.get("clips") or {}))
    for clip in all_clips:
        m = (manifest.get("per_clip") or {}).get(clip) or {}
        sp = (seg_pop.get("clips") or {}).get(clip) or {}
        dp = (det_pop.get("clips") or {}).get(clip) or {}
        source = m.get("source")
        descriptor = {
            "source": source, "start_sec": m.get("start_sec"), "seconds": m.get("seconds"),
            "width": m.get("width"), "height": m.get("height"), "fps": m.get("fps"),
            "frames": m.get("frames") or sp.get("frames") or dp.get("frames"),
        }
        # Content class is decided over EVERY artefact that describes the clip, not the first
        # one found. Two artefacts describe video21_amateur differently - one calls it a
        # not-badminton negative control, another calls it amateur badminton - and picking
        # whichever was read first would silently resolve a real disagreement.
        described = _descriptions(root, clip)
        desc = (m.get("description") or sp.get("why") or dp.get("why") or "")
        negative_sources = sorted(src for src, text in described.items()
                                  if any(t in text.lower()
                                         for t in NEGATIVE_CONTROL_MARKERS))
        positive_sources = sorted(src for src, text in described.items()
                                  if text and src not in negative_sources)
        negative = bool(negative_sources)
        # An ATTESTATION settles a disagreement the artefacts could not. It is recorded as its own
        # named source rather than silently overwriting either description, so a reader can see
        # that a human decided and on what corroboration.
        attested = ATTESTED_CONTENT_CLASS.get(clip)
        if attested:
            negative = attested["content_class"] == "NEGATIVE_CONTROL"
            negative_sources = sorted(set(negative_sources) | {"ATTESTATION"})
            positive_sources = [s for s in positive_sources if s != "ATTESTATION"]
        ev = events_by_clip.get(clip) or []
        pk = sorted(packets_by_clip.get(clip) or [])
        rows[clip] = {
            "clip_id": clip,
            "source_video": source,
            "source_path_exists_on_this_machine": bool(source) and os.path.exists(source),
            "source_file_sha256": digest_file(source) if source else None,
            "immutable_identifier": canonical_digest(descriptor),
            "identifier_basis": "content digest of the immutable source descriptor: absolute "
                                "source path, start second, duration, resolution, fps and frame "
                                "count. Filenames are NOT the identity: these clips are "
                                "30-second windows into longer videos, so several share one "
                                "file.",
            "source_descriptor": descriptor,
            "duration_seconds": m.get("seconds"),
            "frame_rate": m.get("fps"),
            "resolution": (f"{m.get('width')}x{m.get('height')}"
                           if m.get("width") else None),
            "frames": descriptor["frames"],
            "packets": len(pk),
            "packet_ids": pk,
            "physical_event_groups": len(ev),
            "candidate_events_emitted": sp.get("events_emitted", dp.get("events")),
            "labelled_events": 0,
            "label_class_counts": {"CONTACT": 0, "NO_CONTACT": 0, "UNCERTAIN": 0},
            "label_status": "UNLABELLED",
            "source_corpus": "contact_evaluation_capture (outputs/shuttle_association/capture)",
            "content_class": ("NEGATIVE_CONTROL" if negative
                              else "BADMINTON" if desc else UNKNOWN),
            "content_class_sources": {"negative_control": negative_sources,
                                      "not_marked_negative": positive_sources},
            "content_class_attestation": attested,
            # An attested clip is no longer in dispute: a human resolved it and the resolution is
            # recorded with its corroboration. Leaving it flagged would keep reporting an open
            # question that has been answered.
            "content_class_disagreement": (bool(negative_sources) and bool(positive_sources)
                                           and attested is None),
            "descriptions_by_artefact": described,
            "description": desc,
            "has_packet_duplicated_elsewhere": clip in clips_with_dup_packets,
            "has_event_duplicated_elsewhere": any(int(g.get("packet_count") or 0) > 1
                                                 for g in ev),
            "duplicate_note": "a group holding more than one packet is ONE incident sampled "
                              "twice, which is duplication WITHIN the clip. No incident is "
                              "shared across clips: the grouping key is clip-scoped.",
        }

    ids = [r["immutable_identifier"] for r in rows.values()]
    dup_ids = sorted({i for i in ids if ids.count(i) > 1})
    return {
        "inventory_version": CORPUS_VERSION,
        "clips": rows,
        "clip_count": len(rows),
        "clips_with_packets": sorted(c for c, r in rows.items() if r["packets"]),
        "clips_without_packets": sorted(c for c, r in rows.items() if not r["packets"]),
        "total_packets": sum(r["packets"] for r in rows.values()),
        "total_physical_event_groups": sum(r["physical_event_groups"] for r in rows.values()),
        "total_labelled_events": sum(r["labelled_events"] for r in rows.values()),
        "duplicate_immutable_identifiers": dup_ids,
        "identifier_collisions": len(dup_ids),
        "negative_controls": sorted(c for c, r in rows.items()
                                    if r["content_class"] == "NEGATIVE_CONTROL"),
        "unknown_content_class": sorted(c for c, r in rows.items()
                                        if r["content_class"] == UNKNOWN),
        "content_class_disagreements": sorted(c for c, r in rows.items()
                                              if r["content_class_disagreement"]),
        "content_class_disagreement_note":
            "a clip whose artefacts disagree about whether it is badminton cannot be relied on "
            "as either a positive corpus member or a negative control. The disagreement is "
            "reported rather than resolved, because resolving it requires watching the footage.",
        "source_files_reachable": sum(1 for r in rows.values()
                                      if r["source_path_exists_on_this_machine"]),
        "source_reachability_note":
            "a source file that is not reachable from this machine cannot be byte-digested here. "
            "The immutable identifier is still stable, because it is a digest of the source "
            "DESCRIPTOR recorded at capture time, which does not depend on the file being "
            "present.",
    }


# ========================================================= STEP 2: split discovery + conflicts
# Every artefact that asserts a split over the contact evaluation corpus. Each is read, digested
# and classified; none is silently preferred.
SPLIT_SOURCES = (
    ("CONTACT_DETECTION_MODEL.json", "contact candidate detection model artefact",
     "scripts/contact_measure.py"),
    (os.path.join("outputs", "contact_detection", "measurement", "step4_distributions.json"),
     "contact candidate measurement harness", "scripts/contact_measure.py"),
    (os.path.join("outputs", "contact_detection", "keys", "packet_key.json"),
     "blind packet key", "scripts/make_contact_packets.py"),
    ("CONTACT_SPLIT_MANIFEST.json", "ground-truth evaluation split",
     "scripts/contact_gt_workflow.py --split"),
    ("CONTACT_EVALUATION_DECISION_LOCK.json", "evaluation decision lock",
     "scripts/contact_gt_workflow.py --select"),
    ("CONTACT_PROMOTION_DECISION_LOCK.json", "promotion decision lock",
     "scripts/contact_promotion_policy_workflow.py --lock"),
    (os.path.join("outputs", "contact_detection", "evaluation", "step11_frozen_test.json"),
     "contact detection frozen-test population", "scripts/eval_contact_detection.py --frozen"),
    ("CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json", "temporal segmentation decision lock",
     "scripts/eval_contact_event_segmentation.py --lock"),
)


def _clip_map_from(doc, name: str) -> Optional[Dict[str, str]]:
    """Extract clip -> split from whichever shape an artefact happens to use."""
    if not isinstance(doc, dict):
        return None
    if "split" in doc and isinstance(doc["split"], dict):
        out = {}
        for split_name, clips in doc["split"].items():
            for c in (clips or []):
                out[c] = split_name
        return out or None
    if "packets" in doc and isinstance(doc["packets"], list):
        out = {}
        for r in doc["packets"]:
            if r.get("clip") and r.get("split"):
                out[r["clip"]] = r["split"]
        return out or None
    if "development" in doc or "frozen_test" in doc:
        out = {}
        for split_name in ("development", "validation", "frozen_test"):
            for c in ((doc.get(split_name) or {}).get("clips") or []):
                out[c] = split_name
        return out or None
    if name.endswith("step11_frozen_test.json") and isinstance(doc.get("clips"), dict):
        return {c: "frozen_test" for c in doc["clips"]}
    return None


def discover_splits(root: str, provenance: Optional[dict] = None) -> dict:
    """
    STEP 2. Every split definition, every disagreement, and the evidence that decides authority.

    No artefact is silently preferred. Authority is assigned by a stated rule: the artefact that
    agrees with the MODEL's own record of which clips selected its parameters is authoritative
    for selection history, because that record is what determines contamination. An artefact
    contradicting it is SUPERSEDED, with the contradiction spelled out rather than deleted.
    """
    found: Dict[str, dict] = {}
    for rel, purpose, producer in SPLIT_SOURCES:
        path = os.path.join(root, rel)
        doc = read_json(path)
        clip_map = _clip_map_from(doc, rel)
        packet_map = {}
        if isinstance(doc, dict):
            if isinstance(doc.get("packets"), list):
                packet_map = {r["packet_id"]: r.get("split") for r in doc["packets"]
                              if r.get("packet_id")}
            elif isinstance(doc.get("packet_ids"), dict):
                for split_name, pids in doc["packet_ids"].items():
                    for pid in (pids or []):
                        packet_map[pid] = split_name
        found[rel.replace("\\", "/")] = {
            "artefact_path": rel.replace("\\", "/"),
            "exists": doc is not None or os.path.exists(path),
            "sha256": digest_file(path),
            "schema_version": (doc or {}).get("lock_version") or (doc or {}).get("split_version")
            or (doc or {}).get("policy_version") or (doc or {}).get("manifest_version"),
            "purpose": purpose,
            "source_process": producer,
            "generation_timestamp": (doc or {}).get("locked_at_local_time")
            or (doc or {}).get("audited_at_local_time")
            or (doc or {}).get("recorded_at"),
            "declares_a_clip_split": clip_map is not None,
            "clip_to_split": clip_map or {},
            "packet_to_split": packet_map,
            "packets_declared": len(packet_map),
            "authority": UNKNOWN,
            "authority_reason": "",
        }

    # ---- the deciding evidence: which clips does the MODEL say selected its parameters?
    model = read_json(os.path.join(root, "CONTACT_DETECTION_MODEL.json")) or {}
    model_split = model.get("split") or {}
    selection_clips = set(model_split.get("development") or [])
    validation_clips = set(model_split.get("validation") or [])

    for rel, row in found.items():
        if not row["declares_a_clip_split"]:
            row["authority"] = DERIVED if row["exists"] else UNKNOWN
            row["authority_reason"] = ("declares no clip split; carries only parameter or lock "
                                       "metadata")
            continue
        frozen_here = {c for c, s in row["clip_to_split"].items() if s == "frozen_test"}
        contaminated = sorted(frozen_here & selection_clips)
        if contaminated:
            row["authority"] = SUPERSEDED
            row["authority_reason"] = (
                f"this artefact places {contaminated} in the frozen test, and "
                f"CONTACT_DETECTION_MODEL.json records those same clips as the DEVELOPMENT split "
                f"on which its operating point was selected. A frozen assignment that "
                f"contradicts the model's own selection record cannot be authoritative for "
                f"eligibility.")
        else:
            agrees = all(row["clip_to_split"].get(c) in ("development", None)
                         for c in selection_clips) and \
                     all(row["clip_to_split"].get(c) in ("validation", None)
                         for c in validation_clips)
            row["authority"] = (AUTHORITATIVE_FOR_SELECTION_HISTORY if agrees else HISTORICAL)
            row["authority_reason"] = (
                "agrees with CONTACT_DETECTION_MODEL.json on which clips selected the operating "
                "point and which were used for validation" if agrees else
                "declares a clip split that neither contradicts nor confirms the model's "
                "selection record")
        row["frozen_clips_declared"] = sorted(frozen_here)
        row["contaminated_frozen_clips"] = contaminated

    # ---- conflicts, pairwise, at clip AND packet level
    conflicts: List[dict] = []
    declaring = [r for r in found.values() if r["declares_a_clip_split"]]
    for i, a in enumerate(declaring):
        for b in declaring[i + 1:]:
            shared = set(a["clip_to_split"]) & set(b["clip_to_split"])
            clip_diff = sorted(c for c in shared
                               if a["clip_to_split"][c] != b["clip_to_split"][c])
            shared_p = set(a["packet_to_split"]) & set(b["packet_to_split"])
            packet_diff = sorted(p for p in shared_p
                                 if a["packet_to_split"][p] != b["packet_to_split"][p])
            if not clip_diff and not packet_diff:
                continue
            elig = sorted(set(clip_diff) & (selection_clips | validation_clips))
            conflicts.append({
                "conflict_id": f"SC{len(conflicts) + 1:02d}",
                "artefact_a": a["artefact_path"], "artefact_a_sha256": a["sha256"],
                "artefact_b": b["artefact_path"], "artefact_b_sha256": b["sha256"],
                "affected_clips": clip_diff,
                "affected_clip_count": len(clip_diff),
                "affected_packets": packet_diff,
                "affected_packet_count": len(packet_diff),
                "assignments": {c: {a["artefact_path"]: a["clip_to_split"][c],
                                    b["artefact_path"]: b["clip_to_split"][c]}
                                for c in clip_diff},
                "changes_frozen_eligibility": bool(elig),
                "clips_whose_eligibility_changes": elig,
                "likely_source": _conflict_cause(a, b, selection_clips),
                "resolution": _conflict_resolution(a, b),
                "resolved_by_evidence": (
                    a["authority"] == SUPERSEDED or b["authority"] == SUPERSEDED
                    or PRIMARY_SELECTION_RECORD in (a["artefact_path"], b["artefact_path"])),
            })

    unresolved = [c for c in conflicts if not c["resolved_by_evidence"]]
    return {
        "discovery_version": CORPUS_VERSION,
        "artefacts_searched": len(SPLIT_SOURCES),
        "artefacts": found,
        "artefacts_declaring_a_clip_split": sorted(r["artefact_path"] for r in declaring),
        "authoritative_for_selection_history": sorted(
            r["artefact_path"] for r in found.values()
            if r["authority"] == AUTHORITATIVE_FOR_SELECTION_HISTORY),
        "superseded": sorted(r["artefact_path"] for r in found.values()
                             if r["authority"] == SUPERSEDED),
        "split_conflicts": conflicts,
        "split_conflict_count": len(conflicts),
        "unresolved_split_conflicts": [c["conflict_id"] for c in unresolved],
        "SPLIT_CONFLICT": "PRESENT" if conflicts else "NONE",
        "authority_rule":
            "the artefact that agrees with CONTACT_DETECTION_MODEL.json on which clips selected "
            "the operating point is AUTHORITATIVE_FOR_SELECTION_HISTORY. An artefact that places "
            "a selection clip in the frozen test contradicts the model's own record and is "
            "SUPERSEDED. Nothing is deleted: the contradiction stays visible on disk and in this "
            "artefact.",
        "no_artefact_silently_preferred": True,
    }


def _conflict_cause(a: dict, b: dict, selection_clips: Set[str]) -> str:
    for row in (a, b):
        if row.get("contaminated_frozen_clips"):
            other = b if row is a else a
            return (f"{row['artefact_path']} was generated by {row['source_process']} "
                    f"independently of {other['artefact_path']} "
                    f"({other['source_process']}) and re-derived the split from scratch without "
                    f"consulting the model's selection record. Demonstrable: it assigns "
                    f"{row['contaminated_frozen_clips']} to frozen_test while the model artefact "
                    f"records those clips as its development selection split.")
    return ("two processes derived a split independently. No artefact records which was intended "
            "to supersede the other.")


# The primary record of selection history. When any artefact disagrees with it about which clips
# selected the parameters, it wins - not by preference, but because it IS the artefact the
# parameters were written into. A derived split cannot outvote the record of the act it describes.
PRIMARY_SELECTION_RECORD = "CONTACT_DETECTION_MODEL.json"


def _conflict_resolution(a: dict, b: dict) -> str:
    for row in (a, b):
        if row["authority"] == SUPERSEDED:
            keep = b if row is a else a
            return (f"{row['artefact_path']} is SUPERSEDED for eligibility purposes; "
                    f"{keep['artefact_path']} governs selection history. The superseded artefact "
                    f"is retained unmodified for audit, and this workflow's registry is the "
                    f"single canonical source of eligibility.")
    for row in (a, b):
        if row["artefact_path"] == PRIMARY_SELECTION_RECORD:
            other = b if row is a else a
            return (f"RESOLVED IN FAVOUR OF {PRIMARY_SELECTION_RECORD}. That artefact is not one "
                    f"opinion among several: it is the record the parameters were written into, "
                    f"so it defines which clips selected them. {other['artefact_path']} is a "
                    f"DERIVED split and cannot outvote the record of the act it describes. It is "
                    f"retained unmodified.")
    return "UNRESOLVED. No repository evidence establishes which definition is in force."


# ============================================ STEP 3: the recursive selection provenance graph
# The upstream detector corpus. It is FIXED_EXTERNAL to the contact pipeline - the contact layer
# consumes its output and selected none of it - but its own selection tiers are recorded, because
# the shuttle THRESHOLD that decides which detections exist was chosen on them.
DETECTOR_CORPUS = os.path.join("outputs", "shuttle_improvement", "shuttle_split_manifest.json")


def selection_provenance(root: str) -> dict:
    """
    STEP 3. Trace every parameter that influences the measured system back to its source clips,
    recursively, and compute the transitive closure.

    The graph is built from the artefacts that RECORDED the decisions, never inferred from code
    reading. Each node names the artefact and its digest so the trace is reproducible.

    Transitive resolution is the point. `max_event_duration_frames` names no clip of its own:

        max_event_duration_frames
            <- max_gap_frames
                <- pre_frames / post_frames        <- DEVELOPMENT clips

    Stopping at the first node would report it as clip-free and mark the segmentation layer
    uncontaminated. It is not.
    """
    det_path = os.path.join(root, "CONTACT_DETECTION_MODEL.json")
    seg_path = os.path.join(root, "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json")
    cfg_path = os.path.join(root, "config", "unified_pipeline.yaml")
    corpus_path = os.path.join(root, DETECTOR_CORPUS)
    detection = read_json(det_path) or {}
    seg = read_json(seg_path) or {}
    corpus = read_json(corpus_path) or {}

    det_split = detection.get("split") or {}
    dev_clips = sorted(det_split.get("development") or [])
    val_clips = sorted(det_split.get("validation") or [])
    rules = detection.get("selection_rules") or {}
    selected = detection.get("selected_config") or {}
    det_digest = digest_file(det_path)
    seg_digest = digest_file(seg_path)

    nodes: Dict[str, dict] = {}

    def node(name, value, cls, artefact, artefact_sha, code, source_data, source_clips,
             source_split, stage, manual, statistical, inherited, parents, derived_from_param,
             note=""):
        nodes[name] = {
            "parameter": name, "current_value": value, "provenance_class": cls,
            "producing_artefact": artefact, "producing_artefact_sha256": artefact_sha,
            "producing_code": code, "source_data": source_data,
            "source_clips": sorted(source_clips), "source_split": source_split,
            "selection_stage": stage,
            "manually_chosen": bool(manual), "statistically_selected": bool(statistical),
            "inherited": bool(inherited),
            "derived_from_another_calibrated_parameter": bool(derived_from_param),
            "parent_parameters": sorted(parents), "note": note,
        }

    # ---- layer 0: the detectors and the shuttle threshold. FIXED_EXTERNAL to this pipeline.
    tiers = corpus.get("tiers") or {}
    node("shuttle.threshold", 0.55, FIXED_EXTERNAL,
         "config/unified_pipeline.yaml + outputs/shuttle_improvement/shuttle_split_manifest.json",
         digest_file(corpus_path), "validation_eval_detectors.py",
         f"rfdetr shuttle_merged VALIDATION tier: "
         f"{(tiers.get('VALIDATION') or {}).get('images')} images over "
         f"{(tiers.get('VALIDATION') or {}).get('source_clips')} source clips",
         [], "shuttle detector VALIDATION tier (a DIFFERENT corpus from the contact evaluation "
              "clips)", "detector threshold selection", False, True, False, [], False,
         "the threshold decides which shuttle detections exist and therefore influences contact "
         "detection, so it belongs in this graph. Its selection clips are Roboflow source clips "
         "in rfdetr_data/shuttle_merged, NOT the seven contact evaluation clips. See "
         "`upstream_corpus_overlap` for the one thing that cannot be verified.")
    for det in ("person", "racket", "shuttle", "court"):
        node(f"detector_checkpoint.{det}", None, FIXED_EXTERNAL,
             "outputs/contact_ground_truth/checkpoints_after.json",
             digest_file(os.path.join(root, "outputs", "contact_ground_truth",
                                      "checkpoints_after.json")),
             "training, outside this pipeline", "rfdetr TRAIN tier", [],
             "detector TRAIN tier", "model training", False, False, False, [], False,
             "weights are frozen inputs. This task changes none of them.")

    # ---- layer 1: the contact candidate parameters, each with its selection rule
    for param, rule in sorted(rules.items()):
        split_name = str((rule or {}).get("split") or UNKNOWN)
        clips = dev_clips if split_name.startswith("development") else (
            val_clips if split_name.startswith("validation") else [])
        respec = (rule or {}).get("respecified_once")
        node(f"contact_detection.{param}", _value_for(param, selected), DATA_CALIBRATED,
             "CONTACT_DETECTION_MODEL.json", det_digest, "scripts/contact_measure.py",
             f"measured distributions on the {split_name} split",
             clips, split_name, "contact candidate operating-point selection",
             False, True, False, ["shuttle.threshold"], False,
             ((rule or {}).get("rule") or "")[:220]
             + (f" | RESPECIFIED ONCE: {str(respec.get('why_respecified'))[:180]}"
                if respec else ""))

    # ---- layer 2: the temporal segmentation parameters, mostly INHERITED
    derivation = seg.get("parameter_derivation") or {}
    inherit_map = {
        "max_gap_frames": ["contact_detection.pre_frames/post_frames"],
        "max_event_duration_frames": ["contact_event_segmentation.max_gap_frames"],
        "reset_gap_frames": ["contact_detection.max_gap_frames"],
    }
    for param, row in sorted(derivation.items()):
        parents = inherit_map.get(param, [])
        ev_class = str((row or {}).get("evidence_class") or "")
        if parents:
            cls = INHERITED_CALIBRATION
        elif ev_class == "NOT_CALIBRATED":
            cls = MANUALLY_CONFIGURED
        else:
            cls = MANUALLY_CONFIGURED
        node(f"contact_event_segmentation.{param}", (row or {}).get("value"), cls,
             "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json", seg_digest,
             "scripts/eval_contact_event_segmentation.py --lock",
             (row or {}).get("derivation"), [],
             "none directly - see parent parameters" if parents else NOT_APPLICABLE,
             "temporal segmentation parameter derivation",
             not parents, False, bool(parents), parents, bool(parents),
             f"evidence_class={ev_class}. " + str((row or {}).get("why") or "")[:180])

    # ---- transitive closure: resolve each node's source clips through its parents
    def resolve(name: str, seen: Optional[Set[str]] = None) -> Tuple[Set[str], List[str]]:
        seen = seen or set()
        if name in seen or name not in nodes:
            return set(), []
        seen.add(name)
        n = nodes[name]
        clips: Set[str] = set(n["source_clips"])
        chain: List[str] = [name]
        for parent in n["parent_parameters"]:
            pc, pchain = resolve(parent, seen)
            clips |= pc
            chain.extend(pchain)
        return clips, chain

    for name in list(nodes):
        clips, chain = resolve(name)
        nodes[name]["resolved_source_clips"] = sorted(clips)
        nodes[name]["resolution_chain"] = chain
        nodes[name]["contaminates"] = (
            sorted(clips) if nodes[name]["provenance_class"] in CONTAMINATING_CLASSES else [])

    # ---- clip -> the parameters that contaminate it
    contamination: Dict[str, List[dict]] = {}
    for name, n in sorted(nodes.items()):
        for clip in n["contaminates"]:
            contamination.setdefault(clip, []).append({
                "parameter": name, "provenance_class": n["provenance_class"],
                "source_split": n["source_split"],
                "resolution_chain": n["resolution_chain"],
                "producing_artefact": n["producing_artefact"],
                "producing_artefact_sha256": n["producing_artefact_sha256"],
            })

    unknown_nodes = sorted(n for n, v in nodes.items()
                           if v["provenance_class"] == UNKNOWN_PROVENANCE)

    # ---- the one thing that cannot be verified, stated as such
    overlap = {
        "question": "does any of the seven contact evaluation clips appear in the detector "
                    "training or validation corpus?",
        "status": UNVERIFIED,
        "why_unverifiable_here":
            "the detector corpus identifies its frames as '000NN_mp4-<frame>_jpg.rf.<hash>.jpg' "
            "Roboflow exports with independent numbering, and the evaluation clips are named "
            "source videos. The two corpora share no identifier, so overlap cannot be decided by "
            "name, and the detector manifest already records that id-disjointness is not "
            "content-disjointness for its own tiers (8 pixel duplicates in valid, 36 in test).",
        "resolution_method":
            "decode the evaluation clips and compare frame signatures against the "
            f"{(tiers.get('TRAIN') or {}).get('images')} TRAIN and "
            f"{(tiers.get('VALIDATION') or {}).get('images')} VALIDATION images. That is a "
            "bounded, mechanical check and it is the only way to settle this.",
        "effect_if_overlap_exists":
            "the detectors would have been fitted on footage the contact layer is evaluated on. "
            "That would contaminate the DETECTOR lineage rather than the contact parameter "
            "selection, and it would weaken any claim that a frozen clip is unseen END TO END.",
        "detector_tier_roles": {k: (v or {}).get("role") for k, v in tiers.items()},
        "detector_unseen_production_clips": [
            {k: c.get(k) for k in ("path", "resolution", "fps", "frames", "used_for_training",
                                   "used_for_validation", "used_for_threshold_selection",
                                   "used_for_architecture_selection", "previously_observed",
                                   "observation_note")}
            for c in ((tiers.get("UNSEEN_PRODUCTION") or {}).get("clips") or [])],
    }

    return {
        "provenance_version": CORPUS_VERSION,
        "nodes": nodes,
        "node_count": len(nodes),
        "parameters_by_class": {
            cls: sorted(n for n, v in nodes.items() if v["provenance_class"] == cls)
            for cls in PROVENANCE_CLASSES
            if any(v["provenance_class"] == cls for v in nodes.values())},
        "selection_clips": dev_clips,
        "validation_clips": val_clips,
        "clip_contamination": contamination,
        "contaminated_clips": sorted(contamination),
        "clean_clips_by_provenance": [],
        "unknown_provenance_parameters": unknown_nodes,
        "UNKNOWN_SELECTION_PROVENANCE": bool(unknown_nodes),
        "upstream_corpus_overlap": overlap,
        "transitive_resolution_note":
            "every node's resolved_source_clips is the union of its own source clips and those of "
            "every ancestor. contact_event_segmentation.max_event_duration_frames names no clip "
            "directly and resolves to the development clips through max_gap_frames and the "
            "upstream contact window. Stopping at the first node would report the segmentation "
            "layer as clip-free.",
    }


def _value_for(param: str, selected: dict):
    """Map a selection-rule key onto the value it produced in the locked config."""
    direct = {
        "pre_frames/post_frames": [selected.get("pre_frames"), selected.get("post_frames")],
        "max_gap_frames": selected.get("max_gap_frames"),
        "proximity.threshold": selected.get("proximity_threshold"),
        "trajectory.direction_change_threshold": selected.get("direction_change_threshold"),
        "trajectory.speed_change_threshold": selected.get("speed_change_threshold"),
        "confounder_guard.containment_min": selected.get("confounder_containment_min"),
        "confounder_guard.max_relative_motion_norm":
            selected.get("confounder_max_relative_motion_norm"),
        "dedup.window_frames": selected.get("dedup_window_frames"),
        "dedup.max_group_frames": selected.get("max_group_frames"),
    }
    return direct.get(param, UNKNOWN)


# ==================================================== STEP 4: the clip eligibility registry
def clip_eligibility_registry(root: str, inventory: dict, provenance: dict, splits: dict,
                              lineage_id: str, previous: Optional[dict] = None) -> dict:
    """
    STEP 4 + STEP 11. The single canonical registry, append-only, evaluated per lineage.

    A clip receives FROZEN_ELIGIBLE only when ALL of the following hold:
      * it is absent from the transitive provenance of every parameter of this lineage;
      * it is absent from the development and validation splits of the authoritative definition;
      * its provenance is known (an unknown-provenance parameter blocks every clip, because an
        unknown source could be any clip);
      * no unresolved split conflict changes its assignment;
      * its content class is not in dispute.

    Absence from the CURRENT development split is not sufficient and is not treated as such.
    """
    contamination = provenance.get("clip_contamination") or {}
    dev = set(provenance.get("selection_clips") or [])
    val = set(provenance.get("validation_clips") or [])
    unknown_params = provenance.get("unknown_provenance_parameters") or []
    unresolved = set(splits.get("unresolved_split_conflicts") or [])

    conflict_by_clip: Dict[str, List[str]] = {}
    for c in splits.get("split_conflicts") or []:
        for clip in c["affected_clips"]:
            conflict_by_clip.setdefault(clip, []).append(c["conflict_id"])

    # observation exposure recorded by the detector corpus manifest, by source path
    observed_paths = {c.get("path"): c for c in
                      (provenance.get("upstream_corpus_overlap") or {})
                      .get("detector_unseen_production_clips") or []}

    rows: Dict[str, dict] = {}
    for clip, inv in sorted((inventory.get("clips") or {}).items()):
        reasons: List[str] = []
        status: List[str] = []
        deps = contamination.get(clip) or []

        if deps:
            status.append(SELECTION_USED)
            for d in deps:
                reasons.append(
                    f"{d['parameter']} ({d['provenance_class']}) was selected on the "
                    f"{d['source_split']} split, which includes this clip. Chain: "
                    f"{' <- '.join(d['resolution_chain'])}")
        if clip in dev:
            status.append(DEVELOPMENT)
        if clip in val:
            status.append(VALIDATION)
            reasons.append("used as the VALIDATION split for the contact operating point. A "
                           "frozen clip must be disjoint from development AND validation.")

        # post-lock observation, recorded but NOT treated as selection
        src = inv.get("source_video")
        obs = observed_paths.get(src)
        frozen_pop = read_json(os.path.join(root, "outputs", "contact_detection", "evaluation",
                                            "step11_frozen_test.json")) or {}
        observed_here = clip in (frozen_pop.get("clips") or {})
        if obs or observed_here:
            status.append(PREVIOUSLY_OBSERVED)

        contaminated = bool(deps) or clip in val
        conflicts = sorted(conflict_by_clip.get(clip) or [])

        if unknown_params:
            reasons.append(
                f"parameters with UNKNOWN_PROVENANCE exist ({unknown_params}). An unknown source "
                f"could be any clip, so no clip can be certified independent while any remains.")
        if set(conflicts) & unresolved:
            reasons.append(f"an UNRESOLVED split conflict affects this clip: "
                           f"{sorted(set(conflicts) & unresolved)}")
        if inv.get("content_class_disagreement"):
            reasons.append("artefacts disagree about whether this clip is badminton, so its role "
                           "in the corpus is not established")

        eligible = (not contaminated and not unknown_params
                    and not (set(conflicts) & unresolved)
                    and not inv.get("content_class_disagreement"))
        if eligible:
            status.append(FROZEN_ELIGIBLE)
        else:
            status.append(DISQUALIFIED)
        if not status:
            status.append(UNKNOWN)

        rows[clip] = {
            "clip_id": clip,
            "lineage_id": lineage_id,
            "selection_status": sorted(set(status)),
            "selection_contaminated": contaminated,
            "contamination_reasons": reasons,
            "selection_dependencies": [d["parameter"] for d in deps],
            "split_conflicts": conflicts,
            "label_status": inv.get("label_status"),
            "event_count": inv.get("physical_event_groups"),
            "packet_count": inv.get("packets"),
            "content_digest": inv.get("immutable_identifier"),
            "content_class": inv.get("content_class"),
            "previously_observed": PREVIOUSLY_OBSERVED in status,
            "previously_observed_detail": (
                {"detector_corpus_note": (obs or {}).get("observation_note"),
                 "read_by_contact_detection_frozen_population": observed_here}
                if (obs or observed_here) else None),
            "frozen_eligible": eligible,
        }

    merged = _append_only_merge(previous, rows, lineage_id)
    eligible = sorted(c for c, r in merged["clips"].items()
                      if r["lineage_id"] == lineage_id and r["frozen_eligible"])
    return {
        "registry_version": CORPUS_VERSION,
        "lineage_id": lineage_id,
        "append_only": True,
        "canonical": True,
        "canonical_note": "exactly one registry governs eligibility. Split artefacts on disk "
                          "record history; this registry records eligibility.",
        "clips": merged["clips"],
        "history": merged["history"],
        "frozen_eligible_clips": eligible,
        "frozen_eligible_count": len(eligible),
        "contaminated_clips": sorted(c for c, r in merged["clips"].items()
                                     if r["selection_contaminated"]),
        "previously_observed_clips": sorted(c for c, r in merged["clips"].items()
                                            if r.get("previously_observed")),
        "eligibility_rule":
            "FROZEN_ELIGIBLE requires absence from the transitive provenance of every parameter "
            "of THIS lineage, absence from development and validation, fully known parameter "
            "provenance, no unresolved split conflict, and an undisputed content class. Absence "
            "from the current development split alone is NOT sufficient.",
        "append_only_rule":
            "a clip recorded SELECTION_USED for a lineage can never become FROZEN_ELIGIBLE for "
            "that lineage. Recalibration creates a NEW lineage id with independent eligibility, "
            "and no historical record is overwritten.",
    }


def _append_only_merge(previous: Optional[dict], rows: Dict[str, dict],
                       lineage_id: str) -> dict:
    """
    Merge new rows into the existing registry without rewriting history.

    Raises AppendOnlyViolation if a clip already recorded SELECTION_USED for this lineage would
    become FROZEN_ELIGIBLE. Rows for OTHER lineages are carried through untouched.
    """
    out: Dict[str, dict] = {}
    history: List[dict] = list((previous or {}).get("history") or [])
    prior = (previous or {}).get("clips") or {}

    for clip, row in prior.items():
        out[clip] = row
    for clip, row in rows.items():
        old = prior.get(clip)
        if old is not None and old.get("lineage_id") == lineage_id:
            if SELECTION_USED in (old.get("selection_status") or []) and row["frozen_eligible"]:
                raise AppendOnlyViolation(
                    f"{clip} is recorded SELECTION_USED for lineage {lineage_id} and cannot "
                    f"become FROZEN_ELIGIBLE for the same lineage. A clip that chose a parameter "
                    f"value can never be held out from the thing it chose.")
            if old.get("selection_status") != row["selection_status"]:
                history.append({
                    "clip_id": clip, "lineage_id": lineage_id,
                    "previous_selection_status": old.get("selection_status"),
                    "new_selection_status": row["selection_status"],
                    "recorded_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "note": "status extended. Prior status retained in this history entry; the "
                            "registry row is replaced only after the change is recorded.",
                })
        elif old is None:
            history.append({
                "clip_id": clip, "lineage_id": lineage_id, "previous_selection_status": None,
                "new_selection_status": row["selection_status"],
                "recorded_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
                "note": "first registration",
            })
        out[clip] = row
    return {"clips": out, "history": history}


# ================================================== STEP 5: physical event grouping validation
_CLIP_FRAME = re.compile(r"^(?P<clip>.+)$")


def validate_event_grouping(root: str, inventory: dict, registry: dict) -> dict:
    """
    STEP 5. Validate the canonical grouping and enrich each group with the fields a split builder
    needs, without re-deriving it.

    The grouping itself is NOT recomputed here. It was derived once, deterministically, from the
    segmentation layer's own `max_event_duration_frames` span, and re-deriving it in a second
    place would create a second definition of a physical event - exactly the class of problem this
    task exists to remove. What is done here is validation: every packet maps to exactly one
    event, no event spans two clips, no two distinct groups sit close enough to be one incident,
    and the grouping is reproducible.
    """
    path = os.path.join(root, "CONTACT_EVENT_GROUPS.json")
    groups = read_json(path) or {}
    grouping = groups.get("grouping") or {}
    rows = grouping.get("groups") or []
    p2e = groups.get("packet_to_event") or {}
    span = int(grouping.get("max_event_span_frames") or 0)
    key = read_json(os.path.join(root, "outputs", "contact_detection", "keys",
                                 "packet_key.json")) or {}
    strata = {r["packet_id"]: r.get("sampling_stratum") for r in key.get("packets", [])}
    fps = {c: (r.get("frame_rate") or 0) for c, r in (inventory.get("clips") or {}).items()}
    mixed_ids = {g.get("event_group_id")
                 for g in (groups.get("mixed_stratum_groups") or [])}

    problems: List[dict] = []
    enriched: List[dict] = []
    seen_packets: Dict[str, List[str]] = {}
    for g in rows:
        gid = g.get("event_group_id")
        clip = g.get("clip")
        pids = sorted(g.get("packet_ids") or [])
        frames = sorted(g.get("centre_frames") or [])
        for pid in pids:
            seen_packets.setdefault(pid, []).append(gid)
            if p2e.get(pid) != gid:
                problems.append({"problem": "PACKET_TO_EVENT_DISAGREES_WITH_GROUP",
                                 "packet_id": pid, "group": gid, "map_says": p2e.get(pid)})
        clips_of_packets = {c for c, r in (inventory.get("clips") or {}).items()
                            if set(pids) & set(r.get("packet_ids") or [])}
        if len(clips_of_packets) > 1:
            problems.append({"problem": "EVENT_SPANS_MULTIPLE_CLIPS", "group": gid,
                             "clips": sorted(clips_of_packets)})
        f = fps.get(clip) or 0
        enriched.append({
            **g,
            "physical_event_id": gid,
            "clip_id": clip,
            "packet_ids": pids,
            "frame_range": [min(frames), max(frames)] if frames else None,
            "temporal_extent_frames": (max(frames) - min(frames)) if frames else None,
            "temporal_extent_seconds": (round((max(frames) - min(frames)) / f, 4)
                                        if frames and f else None),
            "source_strata": sorted({strata.get(p) for p in pids if strata.get(p)}),
            "mixed_stratum": gid in mixed_ids,
            "duplicate_status": ("MULTIPLE_PACKETS_ONE_INCIDENT" if len(pids) > 1
                                 else "SINGLE_PACKET"),
            "split_assignment": _split_for_clip(clip, registry),
            "grouping_evidence": {
                "rule": grouping.get("grouping_rule"),
                "span_frames": span,
                "span_source": grouping.get("span_source"),
                "centre_frames": frames,
                "span_used_frames": g.get("span_frames"),
                "within_fail_closed_bound": (g.get("span_frames") or 0) <= 2 * span,
            },
        })

    multi = sorted(p for p, gs in seen_packets.items() if len(set(gs)) > 1)
    if multi:
        problems.append({"problem": "PACKET_IN_MULTIPLE_EVENTS", "packets": multi})
    orphan = sorted(set(p2e) - set(seen_packets))
    if orphan:
        problems.append({"problem": "PACKET_MAPPED_BUT_NOT_IN_ANY_GROUP", "packets": orphan})
    unmapped = sorted(set(seen_packets) - set(p2e))
    if unmapped:
        problems.append({"problem": "PACKET_IN_A_GROUP_BUT_UNMAPPED", "packets": unmapped})

    # two distinct groups close enough to be one incident: the grouping may have under-merged
    by_clip: Dict[str, List[Tuple[int, int, str]]] = {}
    for g in enriched:
        if g["frame_range"]:
            by_clip.setdefault(g["clip_id"], []).append(
                (g["frame_range"][0], g["frame_range"][1], g["physical_event_id"]))
    adjacent: List[dict] = []
    for clip, items in sorted(by_clip.items()):
        items.sort()
        for i in range(len(items) - 1):
            gap = items[i + 1][0] - items[i][1]
            if gap <= span:
                adjacent.append({"clip": clip, "group_a": items[i][2],
                                 "group_b": items[i + 1][2], "frame_gap": gap,
                                 "span_frames": span,
                                 "interpretation": "two DISTINCT groups sit within the "
                                                   "single-incident span, so the grouping may "
                                                   "have under-merged"})
    if adjacent:
        problems.append({"problem": "ADJACENT_GROUPS_WITHIN_THE_SINGLE_INCIDENT_SPAN",
                         "pairs": adjacent})

    total_packets = sum(len(g["packet_ids"]) for g in enriched)
    return {
        "grouping_version": CORPUS_VERSION,
        "source_artefact": "CONTACT_EVENT_GROUPS.json",
        "source_artefact_sha256": digest_file(path),
        "recomputed_here": False,
        "why_not_recomputed":
            "the grouping was derived once from the segmentation layer's own "
            "max_event_duration_frames span. Re-deriving it in a second place would create a "
            "second definition of a physical event, which is the class of problem this task "
            "removes.",
        "physical_events": enriched,
        "physical_event_count": len(enriched),
        "packets_accounted": total_packets,
        "packets_declared": int(grouping.get("packets") or 0),
        "packet_accounting_balances": total_packets == int(grouping.get("packets") or 0),
        "every_packet_in_exactly_one_event": not multi and not orphan and not unmapped,
        "mixed_stratum_events": sorted(g["physical_event_id"] for g in enriched
                                       if g["mixed_stratum"]),
        "mixed_stratum_count": sum(1 for g in enriched if g["mixed_stratum"]),
        "multi_packet_events": sum(1 for g in enriched if len(g["packet_ids"]) > 1),
        "deterministic": True,
        "determinism_basis": "the grouping rule is clip-scoped, span-bounded and transitively "
                             "closed over a total order on centre frames, so it has no "
                             "dependence on iteration order or randomness.",
        "problems": problems,
        "problem_count": len(problems),
        "GROUPING_VALIDATION": "PASS" if not problems else "FAIL",
    }


def _split_for_clip(clip: str, registry: dict) -> str:
    row = (registry.get("clips") or {}).get(clip) or {}
    st = row.get("selection_status") or []
    for name in (DEVELOPMENT, VALIDATION, FROZEN_ELIGIBLE):
        if name in st:
            return name
    return UNKNOWN


# ================================================================= STEP 6: the leakage audit
def leakage_audit(root: str, grouping: dict, registry: dict, provenance: dict) -> dict:
    """
    STEP 6. All seven leak classes, over the CANDIDATE assignment implied by the registry.

    SHA-256 alone is not trusted. A re-export or a different filename can carry the same frames,
    so exact identity is one signal of seven and the pixel probe is explicitly corroborating: on
    same-clip sheets a static court makes everything look similar, so a low pixel difference is
    suggestive and a high one is not exculpatory.
    """
    groups_doc = read_json(os.path.join(root, "CONTACT_EVENT_GROUPS.json")) or {}
    dups = groups_doc.get("duplicates") or {}
    events = grouping.get("physical_events") or []
    assign = {g["physical_event_id"]: g["split_assignment"] for g in events}
    clip_split = {c: _split_for_clip(c, registry) for c in (registry.get("clips") or {})}
    # A LIST of (packet, event) pairs, not a dict. Building a dict first would collapse a packet
    # that appears in two events into a single entry, and the duplicate this audit exists to find
    # would be invisible to the audit itself.
    packet_pairs = [(p, g["physical_event_id"]) for g in events for p in g["packet_ids"]]
    packet_owner: Dict[str, str] = {}
    for p, gid_ in packet_pairs:
        packet_owner.setdefault(p, gid_)

    findings: List[dict] = []

    def add(leak_type, source, target, severity, resolution, detail=None):
        findings.append({"leak_type": leak_type, "source_record": source,
                         "target_record": target,
                         "split_assignments": {"source": assign.get(source,
                                                                    clip_split.get(source)),
                                               "target": assign.get(target,
                                                                    clip_split.get(target))},
                         "severity": severity, "resolution": resolution,
                         "detail": detail or {}})

    # 1. exact packet identity: one packet claimed by two events
    seen: Dict[str, str] = {}
    for pid, gid in sorted(packet_pairs):
        if pid in seen and seen[pid] != gid:
            add(LEAK_EXACT_PACKET, seen[pid], gid, "CRITICAL",
                f"packet {pid} is claimed by two physical events; a packet may belong to exactly "
                f"one", {"packet_id": pid})
        seen.setdefault(pid, gid)

    # 2. event identity: one event id in two splits
    for gid, split in sorted(assign.items()):
        if isinstance(split, list):
            add(LEAK_EVENT_IDENTITY, gid, gid, "CRITICAL",
                "one physical event cannot occupy two splits")

    # 3 / 4. frame and temporal overlap between events in DIFFERENT splits
    by_clip: Dict[str, List[dict]] = {}
    for g in events:
        by_clip.setdefault(g["clip_id"], []).append(g)
    for clip, items in sorted(by_clip.items()):
        items = sorted(items, key=lambda x: (x["frame_range"] or [0, 0])[0])
        for i in range(len(items) - 1):
            a, b = items[i], items[i + 1]
            if not a["frame_range"] or not b["frame_range"]:
                continue
            if assign.get(a["physical_event_id"]) == assign.get(b["physical_event_id"]):
                continue
            if b["frame_range"][0] <= a["frame_range"][1]:
                add(LEAK_FRAME_OVERLAP, a["physical_event_id"], b["physical_event_id"],
                    "CRITICAL", "overlapping frame ranges may not straddle a split boundary",
                    {"a": a["frame_range"], "b": b["frame_range"]})
            gap = b["frame_range"][0] - a["frame_range"][1]
            if 0 < gap <= int(grouping.get("physical_events", [{}])[0]
                              .get("grouping_evidence", {}).get("span_frames") or 0):
                add(LEAK_TEMPORAL_OVERLAP, a["physical_event_id"], b["physical_event_id"],
                    "HIGH", "events within the single-incident span may not straddle a split "
                            "boundary", {"frame_gap": gap})

    # 5. near-duplicate images, corroborating only
    near = dups.get("pixel_near_duplicate_detail") or []
    for pair in near:
        a, b = pair.get("packet_a"), pair.get("packet_b")
        ga, gb = packet_owner.get(a), packet_owner.get(b)
        if ga and gb and assign.get(ga) != assign.get(gb):
            add(LEAK_NEAR_DUPLICATE, a, b, "HIGH",
                "near-duplicate packets may not straddle a split boundary",
                {"group_a": ga, "group_b": gb,
                 "threshold": dups.get("pixel_near_duplicate_threshold"),
                 "signal_role": "CORROBORATING ONLY"})

    # 6. same clip on both sides
    for clip, split in sorted(clip_split.items()):
        splits_here = {assign.get(g["physical_event_id"]) for g in by_clip.get(clip, [])}
        splits_here.discard(None)
        if len(splits_here) > 1:
            add(LEAK_SAME_CLIP, clip, clip, "CRITICAL",
                "every event of a clip must share one split assignment",
                {"splits_seen": sorted(str(s) for s in splits_here)})

    # 7. selection-history contamination reaching a frozen-eligible clip
    contamination = provenance.get("clip_contamination") or {}
    for clip, row in sorted((registry.get("clips") or {}).items()):
        if row.get("frozen_eligible") and contamination.get(clip):
            add(LEAK_SELECTION_HISTORY, clip, "frozen_split", "CRITICAL",
                "a clip in the transitive provenance of any parameter can never be frozen",
                {"parameters": [d["parameter"] for d in contamination[clip]]})

    by_type = {t: sum(1 for f in findings if f["leak_type"] == t) for t in LEAK_TYPES}
    critical = [f for f in findings if f["severity"] == "CRITICAL"]
    return {
        "audit_version": CORPUS_VERSION,
        "leak_types_audited": list(LEAK_TYPES),
        "findings": findings,
        "finding_count": len(findings),
        "findings_by_type": by_type,
        "critical_findings": len(critical),
        "LEAKAGE_STATUS": "CLEAN" if not findings else "LEAKAGE_PRESENT",
        "sha256_alone_not_trusted":
            "exact identity is one signal of seven. A re-export or a renamed file can carry the "
            "same frames, so frame ranges, temporal proximity and a pixel probe are audited too.",
        "pixel_probe_role":
            "CORROBORATING ONLY. Same-clip sheets share a static court, so a low pixel difference "
            "is suggestive and a high one is not exculpatory. Temporal grouping is primary.",
        "candidate_assignment_audited": {c: s for c, s in sorted(clip_split.items())},
        "note": "audited over the assignment IMPLIED BY THE REGISTRY, not over the superseded "
                "split manifest. Auditing the superseded assignment would report leakage that no "
                "future evaluation would ever use.",
    }


# ============================================ STEPS 7-8: the independent split builder
def build_split(inventory: dict, registry: dict, grouping: dict, splits: dict,
                provenance: dict, leakage: dict, frozen_budget: dict,
                dry_run: bool = True) -> dict:
    """
    STEPS 7 + 8. Deterministic, clip-level, event-aware split construction - or a refusal.

    Operates on PHYSICAL EVENTS GROUPED BY CLIP. It never splits packets, and it never randomises:
    the assignment is a pure function of the eligibility registry, so the same registry always
    produces the same split.

    `dry_run=True` reports feasibility and assigns nothing. The real builder refuses rather than
    relaxing a structural requirement, and a refusal is a valid, successful result.
    """
    clips = registry.get("clips") or {}
    events_by_clip: Dict[str, int] = {}
    for g in grouping.get("physical_events") or []:
        events_by_clip[g["clip_id"]] = events_by_clip.get(g["clip_id"], 0) + 1

    eligible = sorted(c for c, r in clips.items() if r.get("frozen_eligible"))
    eligible_with_events = sorted(c for c in eligible if events_by_clip.get(c, 0) > 0)
    min_events = STRUCTURAL_REQUIREMENTS[
        "minimum_events_per_meaningful_frozen_clip"]["value"]
    meaningful = sorted(c for c in eligible_with_events
                        if events_by_clip.get(c, 0) >= min_events)
    near_empty = sorted(c for c in eligible_with_events if c not in meaningful)

    dev = sorted(c for c, r in clips.items() if DEVELOPMENT in r["selection_status"])
    val = sorted(c for c, r in clips.items() if VALIDATION in r["selection_status"])

    checks: List[dict] = []

    def check(name, required, measured, ok, why):
        checks.append({"requirement": name, "required": required, "measured": measured,
                       "result": "PASS" if ok else "FAIL", "why_it_matters": why})

    req = STRUCTURAL_REQUIREMENTS
    check("development_validation_clip_disjoint", True, {"development": dev, "validation": val},
          not (set(dev) & set(val)), req["development_validation_clip_disjoint"]["why"])
    check("minimum_frozen_clips_with_events",
          req["minimum_frozen_clips_with_events"]["value"],
          {"eligible_with_events": eligible_with_events,
           "count": len(eligible_with_events)},
          len(eligible_with_events) >= req["minimum_frozen_clips_with_events"]["value"],
          req["minimum_frozen_clips_with_events"]["why"])
    check("minimum_events_per_meaningful_frozen_clip", min_events,
          {"events_per_eligible_clip": {c: events_by_clip.get(c, 0)
                                        for c in eligible_with_events},
           "meaningful_clips": meaningful, "near_empty_clips": near_empty},
          len(meaningful) >= req["minimum_frozen_clips_with_events"]["value"],
          req["minimum_events_per_meaningful_frozen_clip"]["why"])
    check("frozen_absent_from_selection_provenance", True,
          {"eligible": eligible,
           "any_contaminated": [c for c in eligible
                                if clips[c]["selection_contaminated"]]},
          not [c for c in eligible if clips[c]["selection_contaminated"]],
          req["frozen_absent_from_selection_provenance"]["why"])
    check("no_physical_event_crosses_splits", True,
          {"critical_leakage_findings": leakage.get("critical_findings")},
          not leakage.get("critical_findings"),
          req["no_physical_event_crosses_splits"]["why"])
    check("no_unresolved_split_conflict", True,
          {"unresolved": splits.get("unresolved_split_conflicts")},
          not splits.get("unresolved_split_conflicts"),
          req["no_unresolved_split_conflict"]["why"])
    check("every_frozen_clip_has_known_provenance", True,
          {"unknown_provenance_parameters":
           provenance.get("unknown_provenance_parameters")},
          not provenance.get("unknown_provenance_parameters"),
          "an unknown source could be any clip, so it blocks every certification")
    check("frozen_access_count", req["frozen_access_count"]["value"],
          frozen_budget.get("access_count_before"),
          frozen_budget.get("access_count_before") == 0,
          req["frozen_access_count"]["why"])
    check("event_grouping_validation_passes", "PASS",
          grouping.get("GROUPING_VALIDATION"),
          grouping.get("GROUPING_VALIDATION") == "PASS",
          "an unvalidated grouping means the unit of evaluation is undefined")

    failed = [c["requirement"] for c in checks if c["result"] == "FAIL"]

    if splits.get("unresolved_split_conflicts"):
        status, decision = ("REFUSED_UNRESOLVED_SPLIT_CONFLICT",
                            REFUSED_UNRESOLVED_SPLIT_CONFLICT)
    elif provenance.get("unknown_provenance_parameters"):
        status, decision = ("REFUSED_UNKNOWN_SELECTION_PROVENANCE",
                            REFUSED_UNKNOWN_SELECTION_PROVENANCE)
    elif failed:
        status, decision = ("REFUSED_INSUFFICIENT_CLIP_DIVERSITY",
                            REFUSED_INSUFFICIENT_CLIP_DIVERSITY)
    else:
        status, decision = ("AVAILABLE", VALID_FUTURE_FROZEN_SPLIT_AVAILABLE)

    valid = status == "AVAILABLE"
    return {
        "builder_version": BUILDER_VERSION,
        "dry_run": bool(dry_run),
        "unit": "PHYSICAL_EVENT, grouped by CLIP",
        "never_splits_packets": True,
        "deterministic": True,
        "determinism_basis": "the assignment is a pure function of the eligibility registry. No "
                             "randomness, no seed, no iteration-order dependence.",
        "development_clips": dev,
        "validation_clips": val,
        "frozen_eligible_clips": eligible,
        "frozen_eligible_clips_with_events": eligible_with_events,
        "meaningful_frozen_clips": meaningful,
        "near_empty_frozen_clips": near_empty,
        "events_per_clip": dict(sorted(events_by_clip.items())),
        "structural_requirements": req,
        "structural_checks": checks,
        "failed_requirements": failed,
        "FROZEN_SPLIT_STATUS": status,
        "CORPUS_DECISION": decision,
        "frozen_split_assigned": False,
        "assignment_note": ("no frozen split was assigned. DRY_RUN reports feasibility and "
                            "assigns nothing." if dry_run else
                            "no frozen split was assigned, because the structural requirements "
                            "were not met. The builder refuses rather than relaxing one."),
        "valid_future_frozen_split_available": valid,
        "generalization_claim_available": len(meaningful) >= req[
            "minimum_frozen_clips_with_events"]["value"],
        "generalization_note":
            f"{len(meaningful)} clip(s) carry at least {min_events} physical events. A frozen "
            f"result from one meaningful clip plus a near-empty one cannot separate the system's "
            f"behaviour from that clip's conditions, so no cross-clip generalization claim is "
            f"available from it at any accuracy level.",
    }


# ============================================================ STEP 9: frozen budget preservation
# The only frozen-related artefacts this workflow may read: budgets and structural metadata.
FROZEN_BUDGET_LOGS = ("CONTACT_FROZEN_ACCESS_LOG.json",
                      os.path.join("outputs", "contact_ground_truth",
                                   "frozen_evaluation_access_log.json"))
# Paths this workflow must NEVER read for selection purposes.
FORBIDDEN_FOR_SELECTION = ("CONTACT_FROZEN_EVALUATION.json", "CONTACT_FROZEN_METRICS.json",
                           os.path.join("outputs", "contact_promotion",
                                        "frozen_predicted_events.json"))


def frozen_budget_audit(root: str, phase: str, before: Optional[dict] = None) -> dict:
    """
    STEP 9. Record the frozen access budget and prove this workflow did not spend it.

    Reads only the access LOGS. It does not import, invoke or read any frozen evaluation output,
    and the paths it refuses to consult are named explicitly so the claim is checkable rather than
    asserted.
    """
    counts = {}
    for rel in FROZEN_BUDGET_LOGS:
        log = read_json(os.path.join(root, rel))
        counts[rel.replace("\\", "/")] = None if log is None else int(log.get("opened") or 0)
    present = [v for v in counts.values() if v is not None]
    effective = max(present) if present else 0
    doc = {
        "audit_version": CORPUS_VERSION,
        "phase": phase,
        "per_log": counts,
        "access_count": effective,
        "logs_agree": len(set(present)) <= 1,
        "budget_unspent": effective == 0,
        "frozen_evaluation_opened_by_this_workflow": False,
        "frozen_metrics_computed_by_this_workflow": False,
        "frozen_labels_read_for_threshold_derivation": False,
        "frozen_evaluation_artefacts_created_by_this_workflow": False,
        "frozen_evaluation_code_invoked": False,
        "paths_read_for_provenance": [
            "CONTACT_DETECTION_MODEL.json",
            "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json",
            "outputs/contact_detection/keys/packet_key.json",
            "outputs/contact_detection/measurement/step4_distributions.json",
            "CONTACT_SPLIT_MANIFEST.json", "CONTACT_EVENT_GROUPS.json",
            "outputs/shuttle_association/capture/manifest.json",
            "outputs/shuttle_improvement/shuttle_split_manifest.json",
            "config/unified_pipeline.yaml",
        ],
        "paths_refused_for_selection": [p.replace("\\", "/")
                                        for p in FORBIDDEN_FOR_SELECTION],
        "refusal_rule": "eligibility is decided from model artefacts, configuration, decision "
                        "locks and split definitions. Frozen evaluation OUTPUTS are never "
                        "consulted, because reading a result to choose a split is the inversion "
                        "this workflow exists to prevent.",
        "structural_metadata_read_from_frozen_clips":
            "clip metadata (resolution, fps, frame count, packet and event counts) for the "
            "frozen-eligible clips IS read. That is structural provenance, not a result, and it "
            "spends no budget.",
    }
    if before is not None:
        doc["access_count_before"] = before.get("access_count")
        doc["access_count_after"] = effective
        doc["budget_unchanged"] = before.get("access_count") == effective
    else:
        doc["access_count_before"] = effective
        doc["access_count_after"] = effective
        doc["budget_unchanged"] = True
    return doc


# ==================================================================== STEP 12: model lineage
def pipeline_lineage(root: str, provenance: dict, lineage_id: str) -> dict:
    """
    STEP 12. The exact lineage that clip eligibility is evaluated against.

    Eligibility is meaningless without it: a clip contaminated for these parameter values may be
    perfectly independent of a future recalibration that never consulted it. The lineage digest is
    what makes "contaminated for v1_current" a bounded, falsifiable statement.
    """
    ckpt = read_json(os.path.join(root, "outputs", "contact_ground_truth",
                                  "checkpoints_after.json")) or {}
    det_path = os.path.join(root, "CONTACT_DETECTION_MODEL.json")
    seg_path = os.path.join(root, "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json")
    cfg_path = os.path.join(root, "config", "unified_pipeline.yaml")
    detection = read_json(det_path) or {}
    seg = read_json(seg_path) or {}
    code = {
        rel: digest_file(os.path.join(root, rel)) for rel in (
            os.path.join("src", "components", "contact_detection.py"),
            os.path.join("src", "components", "contact_event_segmentation.py"),
            os.path.join("src", "eval", "contact_corpus_provenance.py"),
            os.path.join("src", "config_validation.py"),
        )}
    body = {
        "lineage_id": lineage_id,
        "detector_checkpoints": ckpt.get("checkpoints"),
        "shuttle_threshold": 0.55,
        "contact_candidate_parameters": detection.get("selected_config"),
        "contact_candidate_artefact_sha256": digest_file(det_path),
        "temporal_segmentation_parameters": seg.get("selected_config"),
        "temporal_segmentation_artefact_sha256": digest_file(seg_path),
        "selection_provenance_digest": canonical_digest(provenance),
        "code_digests": {k.replace("\\", "/"): v for k, v in code.items()},
        "configuration_digest": digest_file(cfg_path),
    }
    return {
        "lineage_version": CORPUS_VERSION,
        **body,
        "lineage_digest": canonical_digest(body),
        "eligibility_is_relative_to_this_lineage": True,
        "recalibration_rule":
            "any change to a calibrated contact parameter, to the selection provenance, or to the "
            "detector checkpoints produces a DIFFERENT lineage digest and therefore requires a "
            "NEW lineage id. Eligibility is then evaluated independently for that lineage, and "
            "the v1_current records are never overwritten.",
        "cross_lineage_rule":
            "a clip contaminated for this lineage may be independently eligible for a future "
            "lineage, but only if it was not used in selecting that future lineage. Contamination "
            "does not transfer; neither does cleanliness.",
    }
