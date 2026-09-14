"""
GROUND-TRUTH CONTACT EVALUATION: annotation schema, blind reviewer workflow, adjudication,
event grouping, leakage audit and clip-disjoint splits.

THE QUESTION THIS WORKFLOW EXISTS TO ANSWER
    "When the system emits a shuttle-racket contact event, is it actually a real contact?"

    That question is currently UNANSWERABLE in this repository, and this module does not
    answer it. It builds the machinery that could, and it refuses to produce a number until
    real labels exist. `CONTACT_PRECISION`, `CONTACT_RECALL` and `CONTACT_F1` stay
    NOT_MEASURED, and nothing here may present an unmeasured metric as zero.

WHY THE MACHINERY IS THE DELIVERABLE
    Labels require independent human reviewers. An automated process labelling packets it
    generated is not a reviewer - it is the model marking its own homework - and this
    repository has already recorded one disclosure of exactly that
    (`small_shuttle_visibility_labels.py`: "this is NOT an independent human annotator").
    So the honest deliverable is a leakage-controlled, blind, multi-reviewer system that is
    verifiably correct BEFORE any label is collected, plus an explicit
    MULTI_REVIEWER_AGREEMENT = NOT_MEASURED.

THE FINDING THAT SHAPES EVERYTHING BELOW
    The 66 existing packets are NOT 66 independent samples. Their generator applied its
    minimum-spacing thinning WITHIN each sampling stratum separately and never across
    strata, so model-positive and model-negative packets can land 1 frame apart on the same
    clip. Measured: 21 packet pairs within 13 frames, 66 packets collapsing to 45 event
    groups, and 15 of those groups containing BOTH strata - the same physical incident
    counted as a model hit and a model miss at once.

    Every count this module reports is therefore reported at BOTH packet level and event
    level, and the event level is the one that may be used for any statistic.
"""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import math
import os
import random
from typing import Dict, List, Optional, Sequence, Set, Tuple

# --------------------------------------------------------------------------- vocabulary
CONTACT = "CONTACT"
NO_CONTACT = "NO_CONTACT"
UNCERTAIN = "UNCERTAIN"
LABELS = (CONTACT, NO_CONTACT, UNCERTAIN)

# Definitions are part of the schema, not of the prose around it: a reviewer and an auditor
# must be able to read the same words from the same place.
LABEL_DEFINITIONS = {
    CONTACT: "There is sufficient visual evidence that the shuttle makes physical contact "
             "with the racket during the event window.",
    NO_CONTACT: "There is sufficient visual evidence that no shuttle-racket contact occurs "
                "during the event window.",
    UNCERTAIN: "The available visual evidence is insufficient to reliably determine CONTACT "
               "or NO_CONTACT.",
}
# UNCERTAIN is a first-class outcome and is NEVER coerced into a binary label. A workflow that
# forced it would manufacture agreement and hide exactly the cases the detector cannot support.
BINARY_LABELS = (CONTACT, NO_CONTACT)

EVIDENCE_VISIBILITY = ("SHUTTLE_AND_RACKET_VISIBLE", "SHUTTLE_ONLY", "RACKET_ONLY",
                       "NEITHER_CLEARLY_VISIBLE", "OCCLUDED", "MOTION_BLURRED")

ANNOTATION_VERSION = "contact_ground_truth/1"
ADJUDICATION_VERSION = "contact_adjudication/1"
MANIFEST_VERSION = "contact_packet_manifest/1"
SPLIT_VERSION = "contact_split/1"

ROUND_1 = "annotation_round_1"
ROUND_2 = "annotation_round_2"
ROUNDS = (ROUND_1, ROUND_2)

# Keys a REVIEWER-FACING packet may never contain, at any nesting depth. Checked as KEYS and
# as key SUBSTRINGS, because the leak that matters is a field the reviewer can read - not the
# word "evidence" appearing in the instructions.
FORBIDDEN_PACKET_KEYS = (
    "status", "score", "confidence", "threshold", "predicted_label", "prediction",
    "candidate_rank", "rank", "sampling_stratum", "stratum", "event_id", "event_key",
    "evidence", "evidence_raw", "evidence_provenance", "reasons", "policy_version",
    "proximity", "direction_change", "speed_change", "containment", "temporal_support",
    "relative_motion", "gap_over_racket_diagonal", "member_frames", "latency_frames",
    "peak_frame", "support_count", "contact_event", "contact_candidate",
)
# Keys that are permitted although their NAME resembles a forbidden one. Each is listed with
# the reason it is safe, so the exemption is auditable rather than a hole.
PERMITTED_EXCEPTIONS = {
    "shuttle_state": "a DETECTOR state (DETECTED / NO_DETECTION), not a model verdict. A "
                     "reviewer must be able to tell 'the shuttle was not detected here' from "
                     "'the shuttle was here', or the motion is unreadable.",
    "evidence_visibility": "a field the REVIEWER fills in, not one they read.",
    "evidence_visibility_options": "the vocabulary offered for the field above.",
    "reviewer_confidence": "the REVIEWER's own confidence, which they write. It is not the "
                           "model's confidence, and no statistic in this workflow reads it as "
                           "a decision - it is recorded alongside the label so a reviewer's "
                           "own uncertainty stays visible without becoming a second label.",
    "label_definitions": "the label vocabulary's definitions, shown to the reviewer.",
    "adjudication_status": "workflow bookkeeping; it is NOT_REVIEWED on every unreviewed "
                           "packet and carries no model information.",
    "labels_allowed": "the label vocabulary offered to the reviewer.",
}


class GroundTruthError(ValueError):
    """Raised by every validator here. Never caught and defaulted away."""


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def canonical_digest(obj) -> str:
    """
    Stable content digest, independent of key order and of file formatting.

    Used as the identity of a packet and of an annotation. A digest over the serialised FILE
    would change when the indentation changed, which would make immutability unverifiable.
    """
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"),
                   default=str).encode("utf-8")).hexdigest()


# ============================================================ STEP 1: the packet audit
@dataclasses.dataclass
class PacketLeak:
    packet_id: str
    path: str
    key: str
    severity: str
    detail: str


def find_leaks(packet: dict, packet_id: str, path: str = "") -> List[PacketLeak]:
    """
    Every reviewer-visible field that could disclose a model outcome.

    Checked as KEYS at any nesting depth, with an explicit exemption table, because the thing
    that leaks is a field a reviewer can read. A substring scan over the serialised text
    reports the word "evidence" inside the reviewer instructions and misses a nested
    `evidence.score`, i.e. it is wrong in both directions.
    """
    out: List[PacketLeak] = []

    def walk(node, trail):
        if isinstance(node, dict):
            for k, v in node.items():
                here = f"{trail}.{k}" if trail else k
                if k in PERMITTED_EXCEPTIONS:
                    walk(v, here)
                    continue
                low = k.lower()
                for bad in FORBIDDEN_PACKET_KEYS:
                    if low == bad or bad in low:
                        out.append(PacketLeak(
                            packet_id, here, k, "HIGH",
                            f"reviewer-visible key {here!r} matches forbidden term {bad!r}"))
                        break
                walk(v, here)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{trail}[{i}]")

    walk(packet, path)
    return out


def reviewer_view(packet: dict) -> dict:
    """
    The SANITISED reviewer-facing artefact: geometry, time, the question, and the fields the
    reviewer fills in. Nothing else.

    A NEW artefact is produced; the original packet is never modified, so provenance survives
    and the audit can compare the two. Frame entries are rebuilt field by field rather than
    filtered, so a field added upstream later cannot leak in by default.
    """
    frames = []
    for fr in packet.get("frames") or []:
        frames.append({
            "frame_index": fr.get("frame_index"),
            "timestamp_s": fr.get("timestamp_s"),
            "offset_from_centre": fr.get("offset_from_centre"),
            "shuttle_detected": fr.get("shuttle_detected"),
            "shuttle_state": fr.get("shuttle_state"),
            "shuttle_bbox": fr.get("shuttle_bbox"),
            "racket_bboxes": fr.get("racket_bboxes"),
        })
    return {
        "reviewer_packet_version": "contact_reviewer_packet/1",
        "packet_id": packet.get("packet_id"),
        "clip": packet.get("clip"),
        "width": packet.get("width"), "height": packet.get("height"),
        "fps": packet.get("fps"),
        "coordinate_space": packet.get("coordinate_space", "SOURCE_VIDEO_PIXELS"),
        "centre_frame_index": packet.get("centre_frame_index"),
        "centre_timestamp_s": packet.get("centre_timestamp_s"),
        "context_frames_each_side": packet.get("context_frames_each_side"),
        "frames": frames,
        "question": packet.get("question"),
        "labels_allowed": list(LABELS),
        "label_definitions": dict(LABEL_DEFINITIONS),
        "evidence_visibility_options": list(EVIDENCE_VISIBILITY),
        "instructions": packet.get("instructions"),
    }


# ================================================== STEP 2: the annotation label schema
ANNOTATION_FIELDS = ("packet_id", "reviewer_id", "label", "annotated_at",
                     "annotation_version", "notes", "evidence_visibility", "valid")


def make_annotation(packet_id: str, reviewer_id: str, label: str, annotated_at: str,
                    evidence_visibility: str, notes: Optional[str] = None,
                    valid: bool = True) -> dict:
    return {
        "packet_id": str(packet_id),
        "reviewer_id": str(reviewer_id),
        "label": label,
        "annotated_at": str(annotated_at),
        "annotation_version": ANNOTATION_VERSION,
        "notes": notes,
        "evidence_visibility": evidence_visibility,
        "valid": bool(valid),
    }


def validate_annotation(ann: dict, known_packets: Set[str], known_reviewers: Set[str],
                        already_seen: Optional[Set[Tuple[str, str]]] = None) -> dict:
    """
    Reject anything that would corrupt the ground truth. Returns the annotation.

    WHAT IS REFUSED, AND WHY EACH ONE MATTERS
      invalid label            a label outside the vocabulary is not a weaker label, it is a
                               bug, and coercing it would invent an opinion
      missing packet id        an annotation of nothing
      packet outside manifest  an annotation of something the audit never saw, so its
                               provenance and its digest are unknown
      unknown reviewer         an annotation whose independence cannot be established
      duplicate (reviewer, packet)  one reviewer voting twice is not two samples
      non-finite field         NaN and Infinity are not valid JSON and not valid evidence
      notes as a decision      `notes` is optional and NEVER read by any statistic; see below
    """
    if not isinstance(ann, dict):
        raise GroundTruthError(f"annotation must be an object, got {type(ann).__name__}")
    missing = [k for k in ANNOTATION_FIELDS if k not in ann]
    if missing:
        raise GroundTruthError(f"annotation is missing field(s) {missing}")
    unknown = set(ann) - set(ANNOTATION_FIELDS)
    if unknown:
        raise GroundTruthError(f"annotation has unknown field(s) {sorted(unknown)}")

    pid = ann["packet_id"]
    if not isinstance(pid, str) or not pid:
        raise GroundTruthError(f"annotation packet_id must be a non-empty string, got {pid!r}")
    if pid not in known_packets:
        raise GroundTruthError(
            f"annotation names packet {pid!r}, which is not in the packet manifest. An "
            f"annotation of a packet the audit never saw has no provenance and no digest.")
    rid = ann["reviewer_id"]
    if not isinstance(rid, str) or not rid:
        raise GroundTruthError(f"annotation reviewer_id must be a non-empty string, got {rid!r}")
    if rid not in known_reviewers:
        raise GroundTruthError(
            f"annotation names reviewer {rid!r}, who is not in the reviewer registry. "
            f"Reviewer independence cannot be established for an unregistered reviewer.")
    if ann["label"] not in LABELS:
        raise GroundTruthError(
            f"annotation label must be one of {LABELS}, got {ann['label']!r}. UNCERTAIN "
            f"exists precisely so an unclear case is not forced into a binary label.")
    if ann["annotation_version"] != ANNOTATION_VERSION:
        raise GroundTruthError(
            f"annotation_version {ann['annotation_version']!r} != {ANNOTATION_VERSION!r}")
    if not isinstance(ann["annotated_at"], str) or not ann["annotated_at"]:
        raise GroundTruthError("annotated_at must be a non-empty string")
    if ann["evidence_visibility"] not in EVIDENCE_VISIBILITY:
        raise GroundTruthError(
            f"evidence_visibility must be one of {EVIDENCE_VISIBILITY}, got "
            f"{ann['evidence_visibility']!r}")
    if not isinstance(ann["valid"], bool):
        raise GroundTruthError("valid must be a bool")
    if ann["notes"] is not None and not isinstance(ann["notes"], str):
        raise GroundTruthError(
            "notes must be null or a string. It is FREE TEXT that no statistic reads: if a "
            "reviewer could encode a decision there it would become a hidden second label "
            "channel, and the label field would stop being the label.")
    for k, v in ann.items():
        if isinstance(v, float) and not _finite(v):
            raise GroundTruthError(f"annotation field {k!r} is non-finite ({v!r})")

    if already_seen is not None:
        pair = (rid, pid)
        if pair in already_seen:
            raise GroundTruthError(
                f"reviewer {rid!r} has already annotated packet {pid!r}. One reviewer voting "
                f"twice on one packet is not two independent samples.")
        already_seen.add(pair)
    return ann


# ================================================ STEP 3: the blind reviewer workflow
class AnnotationSession:
    """
    A reviewer's view of the corpus, and the ONLY way to submit a label.

    BLINDNESS IS STRUCTURAL, NOT PROCEDURAL. The session holds sanitised packets and offers
    no accessor of any kind for a model prediction, a candidate status, a segmentation
    status, a feature score, another reviewer's label, or an adjudication outcome. There is
    nothing to read, so there is nothing to leak - and a test asserts the surface.

    ISOLATION IS ENFORCED AT CONSTRUCTION. A session refuses to open if this reviewer has
    already submitted for this round, and a round-2 session refuses a reviewer who annotated
    round 1: the second opinion must come from a different person or it is not a second
    opinion.
    """

    def __init__(self, root: str, round_name: str, reviewer_id: str,
                 reviewer_packets: Dict[str, dict], known_reviewers: Set[str]):
        if round_name not in ROUNDS:
            raise GroundTruthError(f"round must be one of {ROUNDS}, got {round_name!r}")
        if reviewer_id not in known_reviewers:
            raise GroundTruthError(f"reviewer {reviewer_id!r} is not in the registry")
        self.root = root
        self.round = round_name
        self.reviewer_id = reviewer_id
        self._packets = {k: copy.deepcopy(v) for k, v in reviewer_packets.items()}
        self._submitted: List[dict] = []
        self._seen: Set[Tuple[str, str]] = set()
        self._known_reviewers = set(known_reviewers)

        own = annotation_path(root, round_name, reviewer_id)
        if os.path.exists(own):
            raise GroundTruthError(
                f"reviewer {reviewer_id!r} has already submitted {round_name}. Re-opening a "
                f"completed round would let a reviewer revise a label after the fact, which "
                f"is what adjudication is for.")
        if round_name == ROUND_2:
            r1 = annotation_path(root, ROUND_1, reviewer_id)
            if os.path.exists(r1):
                raise GroundTruthError(
                    f"reviewer {reviewer_id!r} already annotated {ROUND_1}. The second "
                    f"opinion must come from a DIFFERENT reviewer, or it is not independent.")

    # ------------------------------------------------------------------ the only reads
    @property
    def packet_ids(self) -> List[str]:
        return sorted(self._packets)

    def packet(self, packet_id: str) -> dict:
        """The sanitised reviewer view. A copy, so a reviewer tool cannot mutate the corpus."""
        if packet_id not in self._packets:
            raise GroundTruthError(f"packet {packet_id!r} is not in this session")
        return copy.deepcopy(self._packets[packet_id])

    # ----------------------------------------------------------------- the only write
    def submit(self, packet_id: str, label: str, annotated_at: str,
               evidence_visibility: str, notes: Optional[str] = None) -> dict:
        ann = make_annotation(packet_id, self.reviewer_id, label, annotated_at,
                              evidence_visibility, notes)
        validate_annotation(ann, set(self._packets), self._known_reviewers, self._seen)
        self._submitted.append(ann)
        return ann

    def close(self) -> str:
        """Persist this reviewer's round. Write-once: an existing file is never overwritten."""
        path = annotation_path(self.root, self.round, self.reviewer_id)
        if os.path.exists(path):
            raise GroundTruthError(f"{path} already exists; annotations are immutable")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        doc = {
            "annotation_version": ANNOTATION_VERSION,
            "round": self.round,
            "reviewer_id": self.reviewer_id,
            "annotations": self._submitted,
            "count": len(self._submitted),
            "digest": canonical_digest(self._submitted),
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1)
        return path


def annotation_path(root: str, round_name: str, reviewer_id: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in reviewer_id)
    return os.path.join(root, round_name, f"{safe}.json")


def load_round(root: str, round_name: str) -> Dict[str, dict]:
    """`{reviewer_id: document}` for a completed round. Empty when nobody has annotated."""
    d = os.path.join(root, round_name)
    out: Dict[str, dict] = {}
    if not os.path.isdir(d):
        return out
    for name in sorted(os.listdir(d)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(d, name), encoding="utf-8") as f:
            doc = json.load(f)
        out[doc["reviewer_id"]] = doc
    return out


# ============================================== STEP 4: inter-reviewer agreement
def cohens_kappa(a: Sequence[str], b: Sequence[str],
                 categories: Sequence[str] = LABELS) -> Optional[float]:
    """
    Cohen's kappa, or None when it is undefined.

    JUSTIFICATION FOR THE STATISTIC. Two fixed raters, one nominal three-category scale,
    every item rated by both - which is exactly Cohen's kappa's construction. Percentage
    agreement alone would be inflated by the marginal distribution: if 90% of packets are
    NO_CONTACT, two raters who always said NO_CONTACT would agree 90% of the time while
    demonstrating nothing.

    Returns None when expected agreement is 1.0, because kappa is 0/0 there. That happens
    when both raters used exactly one category, and it is a degenerate case to be REPORTED,
    not a kappa of 0 or 1.
    """
    if len(a) != len(b) or not a:
        return None
    n = len(a)
    observed = sum(1 for x, y in zip(a, b) if x == y) / n
    expected = 0.0
    for c in categories:
        expected += (sum(1 for x in a if x == c) / n) * (sum(1 for y in b if y == c) / n)
    if abs(1.0 - expected) < 1e-12:
        return None
    return (observed - expected) / (1.0 - expected)


def wilson_interval(k: int, n: int, z: float = 1.96) -> Optional[Tuple[float, float]]:
    """Wilson score interval for a proportion. None when n == 0 - never 0.0."""
    if n <= 0:
        return None
    p = k / n
    d = 1.0 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / d
    return (max(0.0, centre - half), min(1.0, centre + half))


def agreement(round_1: Dict[str, dict], round_2: Dict[str, dict],
              packet_to_event: Optional[Dict[str, str]] = None) -> dict:
    """
    Packet-level AND event-level agreement, or an explicit NOT_MEASURED.

    EVENT LEVEL IS NOT OPTIONAL HERE. The packet set contains 21 pairs within 13 frames on
    the same clip, so packets are demonstrably NOT independent: two packets of one incident
    that a reviewer labels the same way are one opinion counted twice. Event-level agreement
    takes one item per physical event and is the only figure that may be quoted.
    """
    reviewers_1, reviewers_2 = sorted(round_1), sorted(round_2)
    out = {
        "agreement_statistic": "Cohen's kappa",
        "statistic_justification":
            "two fixed raters, one nominal three-category scale, every item rated by both. "
            "Percentage agreement alone is inflated by the marginal distribution.",
        "reviewers_round_1": reviewers_1,
        "reviewers_round_2": reviewers_2,
        "independent_reviewer_count": len(set(reviewers_1) | set(reviewers_2)),
    }
    if not reviewers_1 or not reviewers_2:
        out.update({
            "MULTI_REVIEWER_AGREEMENT": "NOT_MEASURED",
            "reason": (f"round 1 has {len(reviewers_1)} reviewer(s) and round 2 has "
                       f"{len(reviewers_2)}. Agreement between fewer than two independent "
                       f"reviewers is not a quantity. No agreement figure is reported, and "
                       f"none is inferred."),
            "packet_level": None, "event_level": None,
        })
        return out

    a_id, b_id = reviewers_1[0], reviewers_2[0]
    if a_id == b_id:
        out.update({"MULTI_REVIEWER_AGREEMENT": "NOT_MEASURED",
                    "reason": f"both rounds were annotated by {a_id!r}; a reviewer cannot "
                              f"be their own second opinion.",
                    "packet_level": None, "event_level": None})
        return out

    a_map = {x["packet_id"]: x for x in round_1[a_id]["annotations"] if x["valid"]}
    b_map = {x["packet_id"]: x for x in round_2[b_id]["annotations"] if x["valid"]}
    common = sorted(set(a_map) & set(b_map))
    out["packet_level"] = _agreement_block(
        [a_map[p]["label"] for p in common], [b_map[p]["label"] for p in common], common)

    if packet_to_event:
        # ONE ITEM PER EVENT. Where several packets of one event were labelled, the event is
        # included only when both reviewers were internally consistent across them - an
        # internally inconsistent reviewer is a finding, not an input to kappa.
        ev_a: Dict[str, Set[str]] = {}
        ev_b: Dict[str, Set[str]] = {}
        for p in common:
            e = packet_to_event.get(p)
            if e is None:
                continue
            ev_a.setdefault(e, set()).add(a_map[p]["label"])
            ev_b.setdefault(e, set()).add(b_map[p]["label"])
        events = sorted(e for e in ev_a if len(ev_a[e]) == 1 and len(ev_b.get(e, ())) == 1)
        inconsistent = sorted(e for e in ev_a
                              if len(ev_a[e]) > 1 or len(ev_b.get(e, {None})) > 1)
        block = _agreement_block([next(iter(ev_a[e])) for e in events],
                                 [next(iter(ev_b[e])) for e in events], events)
        block["events_with_internally_inconsistent_labels"] = inconsistent
        out["event_level"] = block
    out["MULTI_REVIEWER_AGREEMENT"] = "MEASURED"
    return out


def _agreement_block(a: List[str], b: List[str], items: List[str]) -> dict:
    n = len(a)
    exact = sum(1 for x, y in zip(a, b) if x == y)
    per_label = {}
    for c in LABELS:
        both = sum(1 for x, y in zip(a, b) if x == c and y == c)
        either = sum(1 for x, y in zip(a, b) if c in (x, y))
        per_label[c] = {
            "both_reviewers": both, "either_reviewer": either,
            # Jaccard, not "accuracy": with three categories a per-label agreement rate
            # computed against everything else would be dominated by the majority label.
            "jaccard": (None if either == 0 else round(both / either, 4)),
        }
    k = cohens_kappa(a, b)
    ci = wilson_interval(exact, n)
    return {
        "n_items": n,
        "exact_agreement": exact,
        "exact_agreement_rate": (None if n == 0 else round(exact / n, 4)),
        "exact_agreement_wilson_95ci": (None if ci is None
                                        else [round(ci[0], 4), round(ci[1], 4)]),
        "disagreements": n - exact,
        "disagreement_items": [i for i, x, y in zip(items, a, b) if x != y],
        "per_label": per_label,
        "cohens_kappa": (None if k is None else round(k, 4)),
        "cohens_kappa_undefined_reason": (
            None if k is not None else
            "expected agreement is 1.0, which makes kappa 0/0. Both raters used a single "
            "category. Reported as undefined rather than as 0 or 1."),
        "sample_size_caveat": (
            None if n >= 60 else
            f"n = {n} is small. The interval, not the point estimate, is the honest headline; "
            f"no claim of 'high agreement' may be made from a point estimate at this n."),
    }


# =================================================== STEP 5: disagreement / adjudication
def adjudication_queue(round_1: Dict[str, dict], round_2: Dict[str, dict]) -> dict:
    """
    Exactly the packets that need a third opinion: reviewers disagreed, or an annotation was
    marked invalid, or one reviewer covered a packet the other did not.

    Everything else is settled and must NOT enter adjudication - re-opening an agreed packet
    would let the adjudicator quietly become a third vote on the whole corpus.
    """
    if not round_1 or not round_2:
        return {"queue": [], "reason": "adjudication requires two completed rounds",
                "ADJUDICATION": "NOT_APPLICABLE"}
    a_id, b_id = sorted(round_1)[0], sorted(round_2)[0]
    a = {x["packet_id"]: x for x in round_1[a_id]["annotations"]}
    b = {x["packet_id"]: x for x in round_2[b_id]["annotations"]}
    queue = []
    for pid in sorted(set(a) | set(b)):
        xa, xb = a.get(pid), b.get(pid)
        reason = None
        if xa is None or xb is None:
            reason = "COVERED_BY_ONLY_ONE_REVIEWER"
        elif not xa["valid"] or not xb["valid"]:
            reason = "AN_ANNOTATION_WAS_MARKED_INVALID"
        elif xa["label"] != xb["label"]:
            reason = "REVIEWERS_DISAGREED"
        if reason:
            queue.append({"packet_id": pid,
                          "reviewer_a_label": (xa or {}).get("label"),
                          "reviewer_b_label": (xb or {}).get("label"),
                          "queue_reason": reason})
    return {"queue": queue, "queued": len(queue),
            "reviewer_a": a_id, "reviewer_b": b_id,
            "ADJUDICATION": "PENDING" if queue else "NOT_REQUIRED"}


def make_adjudication(packet_id: str, reviewer_a_label: Optional[str],
                      reviewer_b_label: Optional[str], final_label: str,
                      adjudication_reason: str, adjudicator_id: str) -> dict:
    if final_label not in LABELS:
        raise GroundTruthError(f"final_label must be one of {LABELS}, got {final_label!r}")
    if not adjudication_reason:
        raise GroundTruthError("adjudication_reason is mandatory - an unexplained override of "
                              "two independent reviewers is not adjudication")
    if not adjudicator_id:
        raise GroundTruthError("adjudicator_id is mandatory")
    return {
        "packet_id": str(packet_id),
        "reviewer_a_label": reviewer_a_label,
        "reviewer_b_label": reviewer_b_label,
        "final_label": final_label,
        "adjudication_reason": str(adjudication_reason),
        "adjudicator_id": str(adjudicator_id),
        "version": ADJUDICATION_VERSION,
    }


def verify_annotations_immutable(root: str, recorded: Dict[str, str]) -> dict:
    """
    Confirm no reviewer file changed since its digest was recorded.

    Adjudication writes to a SEPARATE store; the original labels are the audit trail and must
    still hash to what they hashed to before. Without this, "the originals were not
    overwritten" is a claim rather than a check.
    """
    out = {"checked": 0, "changed": [], "missing": []}
    for round_name in ROUNDS:
        for rid, doc in load_round(root, round_name).items():
            key = f"{round_name}/{rid}"
            out["checked"] += 1
            got = canonical_digest(doc["annotations"])
            if key not in recorded:
                out["missing"].append(key)
            elif recorded[key] != got:
                out["changed"].append(key)
    out["immutable"] = not out["changed"]
    return out


# ============================== STEP 6: event grouping, duplicates and leakage audit
def group_events(packets: Dict[str, dict], max_event_span_frames: int,
                 fail_closed: bool = True) -> dict:
    """
    Group packets that represent the SAME physical contact incident.

    THE RULE, and why each part of it is there:
      same clip                two clips cannot share an incident.
      centre frames within `max_event_span_frames`, TRANSITIVELY CLOSED
                               the span is taken from the segmentation layer's own
                               `max_event_duration_frames`, i.e. the widest span that layer
                               will accept as ONE incident. Using its own bound means the
                               grouping cannot disagree with the thing being evaluated.

    WHY THIS IS NOT OPTIONAL. Measured on the existing corpus: 21 packet pairs within 13
    frames, many 1 frame apart, so 66 packets are 45 events. Treating them as 66 independent
    samples would inflate every count and every confidence interval, and 15 groups contain
    packets from BOTH sampling strata - the same incident as a model hit and a model miss.

    FAIL CLOSED. A group whose span exceeds twice the bound is AMBIGUOUS: the chain of
    pairwise links may have walked across two incidents. It is reported and, with
    `fail_closed`, raises rather than being silently accepted.
    """
    by_clip: Dict[str, List[Tuple[int, str]]] = {}
    for pid, p in packets.items():
        clip = p.get("clip")
        centre = p.get("centre_frame_index")
        if clip is None or not isinstance(centre, int):
            raise GroundTruthError(
                f"packet {pid!r} has clip={clip!r} centre_frame_index={centre!r}; grouping "
                f"cannot proceed on a packet whose clip or frame identity is unparseable")
        by_clip.setdefault(clip, []).append((centre, pid))

    groups: List[dict] = []
    ambiguous: List[dict] = []
    for clip in sorted(by_clip):
        rows = sorted(by_clip[clip])
        cur = [rows[0]]
        for nxt in rows[1:]:
            if nxt[0] - cur[-1][0] <= int(max_event_span_frames):
                cur.append(nxt)
            else:
                groups.append(_finalise_group(clip, cur, max_event_span_frames, ambiguous))
                cur = [nxt]
        groups.append(_finalise_group(clip, cur, max_event_span_frames, ambiguous))

    if ambiguous and fail_closed:
        raise GroundTruthError(
            f"{len(ambiguous)} event group(s) are AMBIGUOUS: the transitive chain spans more "
            f"than twice the single-incident bound, so it may have walked across two "
            f"incidents. Grouping fails closed rather than guessing. Groups: "
            f"{[g['event_group_id'] for g in ambiguous]}")

    packet_to_event = {pid: g["event_group_id"] for g in groups for pid in g["packet_ids"]}
    return {
        "grouping_rule": (f"same clip AND centre frames within {max_event_span_frames} "
                          f"frames, transitively closed"),
        "max_event_span_frames": int(max_event_span_frames),
        "span_source": "the segmentation layer's own max_event_duration_frames - its widest "
                       "accepted span for ONE incident, so the grouping cannot disagree with "
                       "the thing being evaluated",
        "packets": len(packets),
        "event_groups": len(groups),
        "groups": groups,
        "ambiguous_groups": ambiguous,
        "packet_to_event": packet_to_event,
        "group_size_distribution": _sizes([len(g["packet_ids"]) for g in groups]),
        "effective_sample_size_note":
            f"{len(packets)} packets represent {len(groups)} physical events. Any statistic "
            f"computed over packets would over-count by {len(packets) - len(groups)}.",
    }


def _finalise_group(clip: str, rows: List[Tuple[int, str]], bound: int,
                    ambiguous: List[dict]) -> dict:
    centres = [c for c, _ in rows]
    pids = [p for _, p in rows]
    span = max(centres) - min(centres)
    g = {
        "event_group_id": f"eg_{clip}_{min(centres):08d}",
        "clip": clip,
        "packet_ids": sorted(pids),
        "centre_frames": centres,
        "span_frames": span,
        "packet_count": len(pids),
        "ambiguous": span > 2 * int(bound),
    }
    if g["ambiguous"]:
        ambiguous.append(g)
    return g


def _sizes(values) -> dict:
    out: Dict[str, int] = {}
    for v in values:
        out[str(v)] = out.get(str(v), 0) + 1
    return dict(sorted(out.items(), key=lambda kv: int(kv[0])))


def duplicate_audit(packets: Dict[str, dict],
                    image_signatures: Optional[Dict[str, "object"]] = None,
                    near_duplicate_threshold: float = 0.02) -> dict:
    """
    Exact, content-level and pixel-level duplicate detection.

    THREE INDEPENDENT SIGNALS, because the brief is right that no single one is sufficient:
      exact digest        catches byte-identical packets. Necessary and far from sufficient:
                          two packets 1 frame apart are not byte-identical and are still the
                          same evidence.
      content overlap     the fraction of source FRAMES two packets share. Two 25-frame
                          windows 1 frame apart share 24/25 = 0.96 of their evidence.
      pixel similarity    mean absolute difference between the rendered reviewer sheets.
                          CORROBORATING ONLY, never primary: same-clip sheets share a static
                          court and will always look similar, so a low difference is
                          suggestive and a high one is not exculpatory.
    """
    ids = sorted(packets)
    digests = {p: canonical_digest(packets[p]) for p in ids}
    by_digest: Dict[str, List[str]] = {}
    for p, d in digests.items():
        by_digest.setdefault(d, []).append(p)
    exact = [sorted(v) for v in by_digest.values() if len(v) > 1]

    frames = {p: {fr["frame_index"] for fr in (packets[p].get("frames") or [])}
              for p in ids}
    overlaps = []
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if packets[a].get("clip") != packets[b].get("clip"):
                continue
            inter = frames[a] & frames[b]
            union = frames[a] | frames[b]
            if not union:
                continue
            j = len(inter) / len(union)
            if j > 0.0:
                overlaps.append({
                    "packet_a": a, "packet_b": b, "clip": packets[a].get("clip"),
                    "shared_frames": len(inter),
                    "frame_jaccard": round(j, 4),
                    "centre_distance_frames": abs(
                        packets[a]["centre_frame_index"] - packets[b]["centre_frame_index"]),
                })
    overlaps.sort(key=lambda r: -r["frame_jaccard"])

    pixel = []
    if image_signatures:
        import numpy as np
        for i, a in enumerate(ids):
            if a not in image_signatures:
                continue
            for b in ids[i + 1:]:
                if b not in image_signatures:
                    continue
                if packets[a].get("clip") != packets[b].get("clip"):
                    continue
                d = float(np.abs(np.asarray(image_signatures[a], dtype=float)
                                 - np.asarray(image_signatures[b], dtype=float)).mean())
                if d <= near_duplicate_threshold:
                    pixel.append({"packet_a": a, "packet_b": b,
                                  "mean_abs_difference": round(d, 5),
                                  "centre_distance_frames": abs(
                                      packets[a]["centre_frame_index"]
                                      - packets[b]["centre_frame_index"])})
        pixel.sort(key=lambda r: r["mean_abs_difference"])

    return {
        "exact_duplicate_groups": exact,
        "exact_duplicates": sum(len(g) - 1 for g in exact),
        "content_overlap_pairs": len(overlaps),
        "high_overlap_pairs": [r for r in overlaps if r["frame_jaccard"] >= 0.5],
        "content_overlap_detail": overlaps[:60],
        "pixel_near_duplicate_threshold": near_duplicate_threshold,
        "pixel_near_duplicate_pairs": len(pixel),
        "pixel_near_duplicate_detail": pixel[:60],
        "pixel_signal_role": "CORROBORATING ONLY - same-clip sheets share a static court, so "
                             "a low difference is suggestive and a high one is not "
                             "exculpatory. Temporal grouping is primary.",
    }


def cross_split_leakage(split: Dict[str, List[str]], packet_to_event: Dict[str, str],
                        packets: Dict[str, dict]) -> dict:
    """
    Any event, or any clip, appearing in more than one split. Must be empty.
    """
    where_event: Dict[str, Set[str]] = {}
    where_clip: Dict[str, Set[str]] = {}
    for name, pids in split.items():
        for pid in pids:
            e = packet_to_event.get(pid)
            if e is not None:
                where_event.setdefault(e, set()).add(name)
            c = packets[pid].get("clip")
            if c is not None:
                where_clip.setdefault(c, set()).add(name)
    ev = sorted(e for e, s in where_event.items() if len(s) > 1)
    cl = sorted(c for c, s in where_clip.items() if len(s) > 1)
    return {"events_in_multiple_splits": ev, "clips_in_multiple_splits": cl,
            "event_leakage": len(ev), "clip_leakage": len(cl),
            "leakage_free": not ev and not cl}


# ================================================ STEP 7: the clip-disjoint split builder
def build_split(packets: Dict[str, dict], packet_to_event: Dict[str, str],
                labels: Optional[Dict[str, str]] = None,
                seed: int = 20260826,
                test_fraction: float = 0.34) -> dict:
    """
    Deterministic, reproducible, CLIP-DISJOINT split.

    THE HIERARCHY, and the level actually used:
        SOURCE VIDEO -> CLIP -> CONTACT EVENT -> PACKETS
    Splitting happens at the CLIP level, the highest reliable grouping available here: each
    capture clip comes from a distinct source video, so clip disjointness is also source
    disjointness. Splitting at event level would put two events from one clip on both sides
    and let the same court, lighting, players and detector failure modes appear in
    development and test.

    NO STRATIFICATION. Class balance is REPORTED, never enforced: moving a clip to balance
    labels is exactly how clip disjointness gets broken, and the brief forbids stratifying in
    a way that breaks it. Determinism comes from sorting clips and shuffling with a fixed
    seed.
    """
    clips: Dict[str, List[str]] = {}
    for pid, p in packets.items():
        clips.setdefault(p["clip"], []).append(pid)
    order = sorted(clips)
    rng = random.Random(seed)
    rng.shuffle(order)

    n_events = len({packet_to_event[p] for p in packets if p in packet_to_event})
    target = max(1, int(round(n_events * test_fraction)))
    test_clips: List[str] = []
    taken = 0
    for clip in order:
        if taken >= target:
            break
        test_clips.append(clip)
        taken += len({packet_to_event[p] for p in clips[clip] if p in packet_to_event})
    dev_clips = [c for c in order if c not in test_clips]

    split = {
        "development": sorted(p for c in dev_clips for p in clips[c]),
        "frozen_test": sorted(p for c in test_clips for p in clips[c]),
    }
    leak = cross_split_leakage(split, packet_to_event, packets)

    def block(name, clip_list):
        pids = split[name]
        evs = {packet_to_event[p] for p in pids if p in packet_to_event}
        lab = [labels[p] for p in pids if labels and p in labels] if labels else []
        return {
            "clips": sorted(clip_list), "clip_count": len(clip_list),
            "packets": len(pids), "events": len(evs),
            "label_distribution": ({c: lab.count(c) for c in LABELS} if lab
                                   else {c: None for c in LABELS}),
            "labelled_packets": len(lab),
            "uncertain_share": (None if not lab
                                else round(lab.count(UNCERTAIN) / len(lab), 4)),
        }

    dev, test = block("development", dev_clips), block("frozen_test", test_clips)
    feasible, reason = _frozen_feasibility(dev, test, labels)
    return {
        "split_version": SPLIT_VERSION,
        "seed": seed,
        "split_level": "CLIP (each capture clip is a distinct source video, so clip "
                       "disjointness is also source disjointness)",
        "stratified": False,
        "stratification_note": "class balance is REPORTED, never enforced - moving a clip to "
                               "balance labels is how clip disjointness gets broken",
        "development": dev, "frozen_test": test,
        "packet_ids": split,
        "leakage": leak,
        "clip_disjoint": (not set(dev["clips"]) & set(test["clips"])) and leak["leakage_free"],
        "FROZEN_TEST_FEASIBILITY": feasible,
        "feasibility_reason": reason,
    }


def _frozen_feasibility(dev: dict, test: dict, labels) -> Tuple[str, str]:
    """
    Whether a statistically meaningful frozen test exists. A split can be structurally valid
    and still be useless, and saying so is the point.
    """
    if not labels:
        return ("INSUFFICIENT",
                "there are ZERO ground-truth labels, so no frozen test can measure anything. "
                "A structurally valid split over unlabelled packets is not a test set.")
    n = test["events"]
    lab = test["labelled_packets"]
    if lab == 0:
        return "INSUFFICIENT", "the frozen split contains no labelled packets."
    contacts = (test["label_distribution"] or {}).get(CONTACT) or 0
    if test["clip_count"] < 2:
        return ("INSUFFICIENT",
                f"the frozen split contains {test['clip_count']} clip, so clip-level "
                f"generalisation and clip-level confidence intervals are not estimable.")
    if contacts < 20 or n < 30:
        return ("INSUFFICIENT",
                f"the frozen split has {contacts} CONTACT label(s) across {n} event(s). A "
                f"precision or recall point estimate at this size has an interval far too "
                f"wide to support promotion.")
    return "SUFFICIENT", f"{n} events across {test['clip_count']} clips, {contacts} CONTACT."
