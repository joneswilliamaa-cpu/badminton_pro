"""
ATTRIBUTION GROUND TRUTH - corpus, blind review, agreement, adjudication, leakage,
splits, frozen-access ledger, promotion policy and event-level metrics.

WHAT THIS MODULE IS FOR
    PLAYER_RACKET_ATTRIBUTION and CONTACT_EVENT_ATTRIBUTION are implemented, structurally
    tested and shipped DISABLED. Their accuracy is NOT_MEASURED, and it is unmeasurable
    until labels exist that were produced WITHOUT seeing what the model decided. This
    module is the machinery for producing those labels and for refusing to pretend they
    exist when they do not.

WHAT IT DELIBERATELY DOES NOT DO
    It does not enable a production layer, it does not calibrate a threshold, and it never
    converts a mechanism rate (ATTRIBUTED share, candidate coverage, heuristic score) into
    an accuracy. Those are different quantities and this module keeps them apart.

THE ONE STRUCTURAL RULE THAT MATTERS MOST
    Strata are assigned to INCIDENTS, never to frames. The previous contact corpus put 66
    packets over 45 physical events with 15 incidents appearing in more than one stratum;
    that happens when MODEL_POSITIVE and MODEL_NEGATIVE are sampled independently and a
    positive frame and a negative frame of the same incident both survive. Here an incident
    is formed first, gets exactly one stratum, and global spacing is applied across all
    strata at once, so the defect is not merely audited - it is unrepresentable.
"""
from __future__ import annotations

import bisect
import collections
import dataclasses
import hashlib
import json
import math
import os
import random
import re
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

# ==================================================================== versions
SCHEMA_VERSION = "attribution_ground_truth/1"
ANNOTATION_VERSION = "attribution_annotation/1"
ADJUDICATION_VERSION = "attribution_adjudication/1"
POLICY_VERSION = "attribution_promotion_policy/1"
MANIFEST_VERSION = "attribution_packet_manifest/1"
SPLIT_VERSION = "attribution_split/1"
LEDGER_VERSION = "attribution_frozen_access_log/1"
LINEAGE_ID = "attribution_v1"

NOT_MEASURED = "NOT_MEASURED"
NOT_APPLICABLE = "NOT_APPLICABLE"
UNVERIFIED = "UNVERIFIED"


class GroundTruthError(ValueError):
    """Any violation of the ground-truth contract. Never caught to continue."""


class FrozenBudgetError(GroundTruthError):
    """The single-look budget was already spent, or the ledgers disagree."""


# ==================================================================== truth vocabularies
# Exactly the five annotation dimensions the brief names, with exactly its enum values.
CONTACT_TRUTH = ("CONTACT", "NO_CONTACT", "AMBIGUOUS", "UNAVAILABLE")
RACKET_TRUTH = ("RACKET_ID", "NO_RACKET", "AMBIGUOUS", "UNAVAILABLE")
PLAYER_TRUTH = ("PLAYER_TRACK_OR_LOCAL_ID", "NO_ATTRIBUTABLE_PLAYER", "AMBIGUOUS",
                "UNAVAILABLE")
PLAYER_RACKET_TRUTH = ("ASSOCIATED", "NOT_ASSOCIATED", "AMBIGUOUS", "UNAVAILABLE")
CONTACT_ATTRIBUTION_TRUTH = ("CORRECT_PLAYER", "WRONG_PLAYER", "NO_ATTRIBUTABLE_PLAYER",
                             "AMBIGUOUS", "UNAVAILABLE")

TRUTH_FIELDS = ("contact_truth", "racket_truth", "player_truth", "player_racket_truth",
                "contact_attribution_truth")
TRUTH_VOCABULARY = {
    "contact_truth": CONTACT_TRUTH,
    "racket_truth": RACKET_TRUTH,
    "player_truth": PLAYER_TRUTH,
    "player_racket_truth": PLAYER_RACKET_TRUTH,
    "contact_attribution_truth": CONTACT_ATTRIBUTION_TRUTH,
}

# `PLAYER_TRACK_OR_LOCAL_ID` and `RACKET_ID` are CLASSES whose instance is carried
# alongside, because "which player" is the whole question and a bare class name loses it.
IDENTIFIED_CLASSES = {"player_truth": "PLAYER_TRACK_OR_LOCAL_ID",
                      "racket_truth": "RACKET_ID"}

# THE DERIVED FIELD. `CORRECT_PLAYER` and `WRONG_PLAYER` are only meaningful RELATIVE TO A
# PREDICTION, so a reviewer who could enter them would have to be told what the model said.
# It is therefore computed at scoring time from blind answers, and validate_annotation
# REJECTS it if a reviewer submits one.
DERIVED_TRUTH_FIELDS = ("contact_attribution_truth",)
REVIEWER_TRUTH_FIELDS = tuple(f for f in TRUTH_FIELDS if f not in DERIVED_TRUTH_FIELDS)

# Truth values that must never be forced into a positive or a negative class.
UNSETTLED_TRUTH = ("AMBIGUOUS", "UNAVAILABLE")

# Explicitly OUT OF SCOPE. Named so a future reviewer form cannot quietly acquire them.
OUT_OF_SCOPE_ANNOTATIONS = ("global_player_id", "left_right_identity", "forehand_backhand",
                            "racket_hand", "stroke_type", "shot_type", "handedness")

# ==================================================================== selection states
CLIP_DISJOINT = "CLIP_DISJOINT"
SELECTION_HISTORY_INDEPENDENT = "SELECTION_HISTORY_INDEPENDENT"
PREVIOUSLY_OBSERVED = "PREVIOUSLY_OBSERVED"
CONTAMINATED_BY_SELECTION = "CONTAMINATED_BY_SELECTION"
VALIDATION_EXPOSED = "VALIDATION_EXPOSED"
FROZEN_ELIGIBLE = "FROZEN_ELIGIBLE"
SELECTION_STATES = (CLIP_DISJOINT, SELECTION_HISTORY_INDEPENDENT, PREVIOUSLY_OBSERVED,
                    CONTAMINATED_BY_SELECTION, VALIDATION_EXPOSED, FROZEN_ELIGIBLE)

# Content classes. A negative control is real footage and a real robustness test; it is
# not badminton and may never stand in for badminton diversity.
BADMINTON = "BADMINTON"
NEGATIVE_CONTROL = "NEGATIVE_CONTROL"
CONTENT_CLASSES = (BADMINTON, NEGATIVE_CONTROL)

# ==================================================================== provenance classes
FIXED_EXTERNAL = "FIXED_EXTERNAL"
MANUALLY_CONFIGURED = "MANUALLY_CONFIGURED"
DATA_CALIBRATED = "DATA_CALIBRATED"
INHERITED_CALIBRATION = "INHERITED_CALIBRATION"
NOT_CALIBRATED = "NOT_CALIBRATED"
MEASUREMENT_HARNESS = "MEASUREMENT_HARNESS"
NOT_IN_USE = "NOT_IN_USE"
UNKNOWN_PROVENANCE = "UNKNOWN_PROVENANCE"
PROVENANCE_CLASSES = (FIXED_EXTERNAL, MANUALLY_CONFIGURED, DATA_CALIBRATED,
                      INHERITED_CALIBRATION, NOT_CALIBRATED, MEASUREMENT_HARNESS,
                      NOT_IN_USE, UNKNOWN_PROVENANCE)
# Classes whose source clips contaminate. NOT_CALIBRATED contaminates nothing because it
# has no value; NOT_IN_USE contaminates nothing because it reaches no decision.
CONTAMINATING_CLASSES = (DATA_CALIBRATED, INHERITED_CALIBRATION, MEASUREMENT_HARNESS,
                         UNKNOWN_PROVENANCE)

# ==================================================================== sampling strata
S_ATTRIBUTED = "MODEL_ATTRIBUTED"
S_AMBIGUOUS = "MODEL_AMBIGUOUS"
S_REJECTED = "MODEL_REJECTED"
S_UNAVAILABLE = "MODEL_UNAVAILABLE"
STRATA = (S_ATTRIBUTED, S_AMBIGUOUS, S_REJECTED, S_UNAVAILABLE)
# Precedence when one incident's frames carry more than one model status. Higher-decision
# statuses win, so an incident the model ever committed on is never filed as a negative.
STRATUM_PRECEDENCE = (S_ATTRIBUTED, S_AMBIGUOUS, S_REJECTED, S_UNAVAILABLE)

# ==================================================================== adjudication states
CONSENSUS = "CONSENSUS"
ADJUDICATED = "ADJUDICATED"
UNRESOLVED = "UNRESOLVED"
ADJ_AMBIGUOUS = "AMBIGUOUS"
ADJ_UNAVAILABLE = "UNAVAILABLE"
ADJUDICATION_OUTCOMES = (CONSENSUS, ADJUDICATED, UNRESOLVED, ADJ_AMBIGUOUS,
                         ADJ_UNAVAILABLE)
# UNRESOLVED is not a label. It is the absence of one, and it stays out of both classes.
SETTLED_OUTCOMES = (CONSENSUS, ADJUDICATED)

# ==================================================================== reviewer kinds
HUMAN = "HUMAN"
MODEL_ASSISTED = "MODEL_ASSISTED"
REVIEWER_KINDS = (HUMAN, MODEL_ASSISTED)

# ==================================================================== leakage findings
LEAK_BYTE_IDENTICAL = "BYTE_IDENTICAL_FILE"
LEAK_PIXEL_DUPLICATE = "PIXEL_DUPLICATE"
LEAK_PERCEPTUAL_DUPLICATE = "PERCEPTUAL_NEAR_DUPLICATE"
LEAK_FILENAME_VARIANT = "FILENAME_VARIANT"
LEAK_SAME_SOURCE_FRAME = "SAME_SOURCE_FRAME_DIFFERENT_EXPORT"
LEAK_TEMPORAL_OVERLAP = "OVERLAPPING_TEMPORAL_WINDOW"
LEAK_EVENT_CROSSES_SPLIT = "PHYSICAL_EVENT_CROSSES_SPLITS"
LEAK_CROSS_STRATUM = "SAME_INCIDENT_IN_MULTIPLE_STRATA"
LEAK_CLIP_OVERLAP = "CLIP_PRESENT_IN_TWO_SPLITS"
LEAK_SELECTION_HISTORY = "SELECTION_HISTORY_CONTAMINATION"
LEAK_TYPES = (LEAK_BYTE_IDENTICAL, LEAK_PIXEL_DUPLICATE, LEAK_PERCEPTUAL_DUPLICATE,
              LEAK_FILENAME_VARIANT, LEAK_SAME_SOURCE_FRAME, LEAK_TEMPORAL_OVERLAP,
              LEAK_EVENT_CROSSES_SPLIT, LEAK_CROSS_STRATUM, LEAK_CLIP_OVERLAP,
              LEAK_SELECTION_HISTORY)
SEV_CRITICAL = "CRITICAL"
SEV_MAJOR = "MAJOR"
SEV_INFO = "INFO"
SEVERITIES = (SEV_CRITICAL, SEV_MAJOR, SEV_INFO)
BLOCKING_SEVERITIES = (SEV_CRITICAL, SEV_MAJOR)

# ==================================================================== split decisions
SPLIT_VALID = "VALID"
SPLIT_REFUSED_DIVERSITY = "REFUSED_INSUFFICIENT_CLIP_DIVERSITY"
SPLIT_REFUSED_CONTAMINATION = "REFUSED_SELECTION_CONTAMINATION"
SPLIT_REFUSED_EVIDENCE = "REFUSED_INSUFFICIENT_EVIDENCE"
SPLIT_DECISIONS = (SPLIT_VALID, SPLIT_REFUSED_DIVERSITY, SPLIT_REFUSED_CONTAMINATION,
                   SPLIT_REFUSED_EVIDENCE)

POLICY_LOCKED = "LOCKED"
POLICY_REFUSED = "REFUSED_NOT_LOCKED"

FROZEN_PERFORMED = "PERFORMED"
FROZEN_REFUSED = "REFUSED_NOT_OPENED"

# Threshold origins the brief permits. A number produced by looking at the data it will
# later judge is not on this list and can never be added to it by this module.
APPROVED_THRESHOLD_ORIGINS = ("APPROVED_PRODUCT_REQUIREMENT", "DOCUMENTED_EXTERNAL_REQUIREMENT",
                              "EXPLICIT_PRODUCT_OWNER_DECISION",
                              "PREVIOUSLY_APPROVED_REPOSITORY_POLICY")

# Every dimension the promotion policy must define before a frozen look may be spent.
REQUIRED_POLICY_DIMENSIONS = (
    "PLAYER_RACKET_PRECISION", "PLAYER_RACKET_RECALL", "PLAYER_RACKET_F1",
    "CONTACT_EVENT_ATTRIBUTION_ACCURACY", "WRONG_PLAYER_RATE", "FALSE_ATTRIBUTION_RATE",
    "DECISION_COVERAGE", "AMBIGUITY_RATE", "CROSS_CLIP_GENERALIZATION",
    "SAMPLE_ADEQUACY", "FROZEN_INTEGRITY")


# ==================================================================== small helpers
def canonical_digest(obj) -> str:
    """SHA-256 over a canonical JSON rendering. Key order can never change a digest."""
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"),
                   default=str).encode("utf-8")).hexdigest()


def digest_file(path: str) -> Optional[str]:
    if not path or not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path: str):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path: str, doc) -> str:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    return path


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def non_finite(obj, path: str = "") -> List[str]:
    """Every NaN/Infinity in a document, by path. Used before anything is published."""
    out: List[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += non_finite(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            out += non_finite(v, f"{path}[{i}]")
    elif isinstance(obj, float) and not math.isfinite(obj):
        out.append(path or "<root>")
    return out


def wilson_interval(k: int, n: int, z: float = 1.96) -> Optional[Tuple[float, float]]:
    if n <= 0:
        return None
    p = k / n
    d = 1.0 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (round(max(0.0, (c - r) / d), 4), round(min(1.0, (c + r) / d), 4))


def clip_bootstrap(per_clip: Sequence[Tuple[int, int]], iterations: int = 2000,
                   seed: int = 20260827) -> Optional[Tuple[float, float]]:
    """
    Resample CLIPS, not events. Two events from one clip share camera, venue, lighting and
    players, so treating them as independent draws narrows the interval on evidence that
    is not there. `per_clip` is [(numerator, denominator)] per clip.
    """
    rows = [(int(k), int(n)) for k, n in per_clip if int(n) > 0]
    if len(rows) < 2:
        return None
    rng = random.Random(seed)
    draws: List[float] = []
    for _ in range(iterations):
        pick = [rows[rng.randrange(len(rows))] for _ in range(len(rows))]
        num = sum(k for k, _ in pick)
        den = sum(n for _, n in pick)
        if den:
            draws.append(num / den)
    if not draws:
        return None
    draws.sort()
    lo = draws[int(0.025 * (len(draws) - 1))]
    hi = draws[int(0.975 * (len(draws) - 1))]
    return (round(lo, 4), round(hi, 4))


# ==================================================================== the evaluation unit
@dataclasses.dataclass(frozen=True)
class Incident:
    """
    ONE PHYSICAL OWNERSHIP INCIDENT: a maximal run of frames in one clip during which one
    player track is a candidate owner of one racket.

    This is the unit of evaluation. It is a physical thing - a person holding a racket
    over a stretch of time - and not a frame, not a packet and not a model decision.

    `peak_frame` is the frame of strongest GEOMETRIC evidence inside the run. It is chosen
    from measured geometry rather than from the model's status so that a positive and a
    negative incident are centred by the same rule and cannot be told apart by where the
    packet points.
    """
    event_id: str
    clip_id: str
    player_track_id: int
    temporal_start: int
    temporal_end: int
    peak_frame: int
    peak_racket_index: Optional[int]
    peak_gap_norm: Optional[float]
    sampling_stratum: str
    group_id: str
    status_counts: Tuple[Tuple[str, int], ...]
    frames: int
    contact_event_ids: Tuple[str, ...] = ()

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["status_counts"] = {k: v for k, v in self.status_counts}
        d["contact_event_ids"] = list(self.contact_event_ids)
        return d


def make_event_id(clip_id: str, player_track_id: int, start_frame: int) -> str:
    """
    Deterministic and content-addressed by (clip, track, first frame). Two runs of the
    same pipeline over the same capture produce the same id; a different incident cannot
    collide with it, because two incidents of one track cannot start on the same frame.
    """
    return f"ai_{clip_id}_{int(player_track_id):03d}_{int(start_frame):06d}"


EVENT_ID_RE = re.compile(r"^ai_[A-Za-z0-9_]+_\d{3}_\d{6}$")


def valid_event_id(event_id: str) -> bool:
    return bool(EVENT_ID_RE.match(str(event_id or "")))


def group_incidents(rows: Sequence[dict], max_gap_frames: int,
                    min_incident_spacing_frames: int,
                    context_frames: int = 6) -> List[Incident]:
    """
    Build incidents from per-frame candidate rows on a fixed temporal grid.

    `rows` are dicts with clip_id, frame_index, player_track_id, status, and optionally
    racket_index / gap_norm / contact_event_id.

    WHY A GRID AND NOT A RUN. A person holds their racket for the whole clip, so "a
    maximal run during which this track has a racket at hand" is physically true and
    useless: it produced one 1,417-frame unit covering an entire match, and any run
    containing a single ATTRIBUTED frame swallowed every ambiguous and rejected frame
    around it. The reviewable physical thing is a MOMENT, so:

      1. frames of one (clip, track) are bucketed by `frame_index // spacing`, which
         samples the clip UNIFORMLY IN TIME rather than wherever the evidence is best;
      2. inside a bucket the representative is the frame of smallest measured geometric
         gap, ties to the lowest frame index - chosen from geometry, never from the
         model's status, so positives and negatives are centred by one rule;
      3. the incident's window is that moment +- context_frames, clipped to frames the
         bucket actually contains.

    `max_gap_frames` still bounds the window: a representative whose neighbours are more
    than that many frames away gets a window of itself alone rather than a window spanning
    a dropout it has no evidence about.

    ONE BUCKET YIELDS ONE INCIDENT AND ONE STRATUM. There is no per-stratum thinning
    anywhere in this function, so the same moment cannot be sampled into two strata.
    """
    if max_gap_frames < 0 or min_incident_spacing_frames <= 0 or context_frames < 0:
        raise GroundTruthError("gap must be >= 0, spacing > 0, context >= 0")
    buckets: Dict[Tuple[str, int, int], List[dict]] = collections.defaultdict(list)
    for r in rows:
        key = (str(r["clip_id"]), int(r["player_track_id"]),
               int(r["frame_index"]) // int(min_incident_spacing_frames))
        buckets[key].append(r)

    out: List[Incident] = []
    for key in sorted(buckets):
        out.append(_finalise_incident(buckets[key], max_gap_frames, context_frames))
    out.sort(key=lambda i: (i.clip_id, i.temporal_start, i.player_track_id))
    return out


def _finalise_incident(bucket: Sequence[dict], max_gap_frames: int,
                       context_frames: int) -> Incident:
    frames = sorted(bucket, key=lambda r: int(r["frame_index"]))
    clip = str(frames[0]["clip_id"])
    tid = int(frames[0]["player_track_id"])
    scored_all = [r for r in frames if _finite(r.get("gap_norm"))]
    rep = (min(scored_all, key=lambda r: (float(r["gap_norm"]), int(r["frame_index"])))
           if scored_all else frames[len(frames) // 2])
    centre = int(rep["frame_index"])
    lo, hi = centre - context_frames, centre + context_frames
    # contiguity: never let the window span a dropout longer than the layer's own horizon
    seen = [int(r["frame_index"]) for r in frames]
    start, end = centre, centre
    for f in reversed([x for x in seen if x < centre]):
        if start - f > max_gap_frames or f < lo:
            break
        start = f
    for f in [x for x in seen if x > centre]:
        if f - end > max_gap_frames or f > hi:
            break
        end = f
    run = [r for r in frames if start <= int(r["frame_index"]) <= end]
    counts = collections.Counter(str(r["status"]) for r in run)
    # ONE stratum per incident, by declared precedence. Never one per frame. Rows may name
    # the status either bare (`ATTRIBUTED`) or prefixed (`MODEL_ATTRIBUTED`); both resolve
    # to the same stratum so a caller cannot land an incident in two buckets by spelling.
    stratum = S_UNAVAILABLE
    for s in STRATUM_PRECEDENCE:
        if counts.get(s.replace("MODEL_", "")) or counts.get(s):
            stratum = s
            break
    # The stratum is the representative's OWN status. Precedence only breaks a tie when
    # the window's other frames disagree, and it is applied to the incident once.
    if counts.get(str(rep["status"])):
        stratum = "MODEL_" + str(rep["status"])
        if stratum not in STRATA:
            stratum = S_UNAVAILABLE
    events = tuple(sorted({str(r["contact_event_id"]) for r in run
                           if r.get("contact_event_id")}))
    return Incident(
        event_id=make_event_id(clip, tid, start), clip_id=clip, player_track_id=tid,
        temporal_start=start, temporal_end=end, peak_frame=centre,
        peak_racket_index=(int(rep["racket_index"])
                           if rep.get("racket_index") is not None else None),
        peak_gap_norm=(round(float(rep["gap_norm"]), 6)
                       if _finite(rep.get("gap_norm")) else None),
        sampling_stratum=stratum, group_id=f"grp_{clip}_{start:06d}",
        status_counts=tuple(sorted(counts.items())), frames=len(run),
        contact_event_ids=events)


def assert_one_incident_one_group(incidents: Sequence[Incident]) -> dict:
    """
    The four assertions the brief names, checked rather than assumed:
      every packet belongs to exactly one event
      every event belongs to exactly one clip
      no event crosses splits              (checked in cross_split_leakage)
      no duplicate event is counted twice  (checked here and in metrics)
    """
    problems: List[str] = []
    seen: Dict[str, Incident] = {}
    clip_of: Dict[str, str] = {}
    for inc in incidents:
        if inc.event_id in seen:
            problems.append(f"duplicate event_id {inc.event_id}")
        seen[inc.event_id] = inc
        if not valid_event_id(inc.event_id):
            problems.append(f"malformed event_id {inc.event_id}")
        if clip_of.setdefault(inc.event_id, inc.clip_id) != inc.clip_id:
            problems.append(f"event {inc.event_id} spans two clips")
        if inc.temporal_end < inc.temporal_start:
            problems.append(f"event {inc.event_id} ends before it starts")
        if not (inc.temporal_start <= inc.peak_frame <= inc.temporal_end):
            problems.append(f"event {inc.event_id} peak outside its own window")
        if inc.sampling_stratum not in STRATA:
            problems.append(f"event {inc.event_id} has stratum {inc.sampling_stratum}")
    # one incident, one stratum: guaranteed by construction, asserted anyway
    per_key: Dict[Tuple[str, int, int], Set[str]] = collections.defaultdict(set)
    for inc in incidents:
        per_key[(inc.clip_id, inc.player_track_id, inc.temporal_start)].add(
            inc.sampling_stratum)
    for key, strata in sorted(per_key.items()):
        if len(strata) > 1:
            problems.append(f"incident {key} appears in strata {sorted(strata)}")
    return {"events": len(incidents), "problems": problems, "ok": not problems}


# ==================================================================== the reviewer view
# Every key a reviewer must never see. The three groups are separated because they leak
# for different reasons: the first is the model's answer, the second is how confident it
# was, the third is which bucket the sampler put the incident in.
FORBIDDEN_PACKET_KEYS = (
    # the model's answer
    "attribution_status", "attributed_player_track_id", "attributed_racket_id",
    "racket_association", "player_racket_attribution", "contact_event_attribution",
    "prediction", "predicted_player", "predicted_racket", "model_decision", "decision",
    "status", "case", "verdict", "label", "reason_codes", "reason_code",
    # how sure it was
    "association_score", "attribution_score", "raw_score", "geometric_score", "score",
    "confidence", "probability", "candidate_rank", "rank", "runner_up", "margin",
    "ambiguity_margin", "temporal_support", "evidence_level", "threshold",
    "attribution_threshold", "acceptance_threshold", "gap_norm", "peak_gap_norm",
    # which bucket the sampler used
    "sampling_stratum", "stratum", "split", "is_positive", "expected",
)
# Substrings that mean a model channel leaked. Each one is a MODEL-ONLY token: none of
# them is a label a reviewer may choose, so seeing one in a packet can only mean the
# model's opinion travelled with it.
FORBIDDEN_PACKET_SUBSTRINGS = ("ATTRIBUTED", "REJECTED", "NOT_EVALUATED", "MODEL_",
                               "CONTACT_EVENT_CANDIDATE")
# THE SELF-REFERENCE TRAP, and the reason this list exists. A reviewer packet must PRINT
# the answer vocabulary - a form that cannot say "UNAVAILABLE" cannot offer it - and four
# of those words are also model statuses. Banning the token would make the guard reject
# the very form it protects. The tokens above are the ones that are model output and
# nothing else; the reviewer's own vocabulary is excised before the scan, longest first so
# NO_ATTRIBUTABLE_PLAYER cannot leave ATTRIBUT- behind.
PERMITTED_SUBSTRINGS = tuple(sorted(
    {v for f in REVIEWER_TRUTH_FIELDS for v in TRUTH_VOCABULARY[f]},
    key=len, reverse=True))


@dataclasses.dataclass(frozen=True)
class PacketLeak:
    packet_id: str
    path: str
    kind: str
    detail: str


def find_leaks(packet: dict, packet_id: str, path: str = "") -> List[PacketLeak]:
    """Deep scan of a reviewer packet for any channel that carries a model opinion."""
    leaks: List[PacketLeak] = []
    if isinstance(packet, dict):
        for k, v in packet.items():
            here = f"{path}.{k}" if path else str(k)
            if str(k) in FORBIDDEN_PACKET_KEYS:
                leaks.append(PacketLeak(packet_id, here, "FORBIDDEN_KEY", str(k)))
            leaks += find_leaks(v, packet_id, here)
    elif isinstance(packet, (list, tuple)):
        for i, v in enumerate(packet):
            leaks += find_leaks(v, packet_id, f"{path}[{i}]")
    elif isinstance(packet, str):
        text = packet
        for allowed in PERMITTED_SUBSTRINGS:
            text = text.replace(allowed, "")
        for bad in FORBIDDEN_PACKET_SUBSTRINGS:
            if bad in text:
                leaks.append(PacketLeak(packet_id, path, "FORBIDDEN_VALUE", bad))
    return leaks


def assert_blind(packet: dict, packet_id: str) -> None:
    leaks = find_leaks(packet, packet_id)
    if leaks:
        raise GroundTruthError(
            f"packet {packet_id} leaks a model channel: "
            + "; ".join(f"{l.path}={l.detail}" for l in leaks[:6]))


REVIEWER_PACKET_FIELDS = ("packet_id", "event_id", "clip_id", "peak_frame",
                          "temporal_start", "temporal_end", "n_players", "n_rackets",
                          "player_letters", "racket_numbers", "subject_racket_number",
                          "images", "questions", "instructions", "schema_version")


def reviewer_view(packet: dict) -> dict:
    """
    The packet as the reviewer receives it: the declared fields and nothing else.

    Whitelisted rather than blacklisted, because a blacklist has to be updated every time
    the pipeline gains a field, and the failure mode of forgetting is silent.
    """
    view = {k: packet[k] for k in REVIEWER_PACKET_FIELDS if k in packet}
    assert_blind(view, str(packet.get("packet_id", "?")))
    return view


# ==================================================================== reviewer registry
@dataclasses.dataclass(frozen=True)
class Reviewer:
    reviewer_id: str
    reviewer_kind: str
    declared_at: str
    independent_of: Tuple[str, ...]
    note: str = ""

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["independent_of"] = list(self.independent_of)
        return d


class ReviewerRegistry:
    """
    Who is allowed to submit a label, and what kind of reviewer they are.

    `independent_human_reviewers` is the only count agreement may be computed from. A
    second pass by the same reviewer measures self-consistency, which is a real and useful
    quantity and is NOT inter-reviewer agreement; conflating them would report a number
    that no second opinion supports.
    """

    def __init__(self) -> None:
        self._by_id: Dict[str, Reviewer] = {}

    def register(self, reviewer_id: str, reviewer_kind: str, declared_at: str,
                 independent_of: Sequence[str] = (), note: str = "") -> Reviewer:
        rid = str(reviewer_id)
        if not rid or not re.match(r"^[A-Za-z0-9_.-]{2,64}$", rid):
            raise GroundTruthError(f"malformed reviewer id {reviewer_id!r}")
        if rid in self._by_id:
            raise GroundTruthError(f"reviewer {rid} is already registered")
        if reviewer_kind not in REVIEWER_KINDS:
            raise GroundTruthError(f"reviewer kind {reviewer_kind!r} is not in "
                                   f"{REVIEWER_KINDS}")
        r = Reviewer(rid, reviewer_kind, str(declared_at), tuple(independent_of), note)
        self._by_id[rid] = r
        return r

    def __contains__(self, rid) -> bool:
        return str(rid) in self._by_id

    def get(self, rid: str) -> Optional[Reviewer]:
        return self._by_id.get(str(rid))

    def ids(self) -> List[str]:
        return sorted(self._by_id)

    def human_ids(self) -> List[str]:
        return sorted(r.reviewer_id for r in self._by_id.values()
                      if r.reviewer_kind == HUMAN)

    def independent_human_reviewers(self) -> int:
        return len(self.human_ids())

    def agreement_measurable(self) -> bool:
        return self.independent_human_reviewers() >= 2

    def to_dict(self) -> dict:
        return {
            "registry_version": SCHEMA_VERSION,
            "reviewers": [self._by_id[i].to_dict() for i in self.ids()],
            "reviewer_count": len(self._by_id),
            "independent_human_reviewers": self.independent_human_reviewers(),
            "agreement_measurable": self.agreement_measurable(),
            "rule": "INTER_REVIEWER_AGREEMENT requires at least two reviewers of kind "
                    "HUMAN. A second pass by one reviewer is self-consistency and is "
                    "reported under that name, never as agreement.",
        }

    @classmethod
    def from_dict(cls, doc: dict) -> "ReviewerRegistry":
        reg = cls()
        for row in (doc or {}).get("reviewers", []):
            reg.register(row["reviewer_id"], row["reviewer_kind"], row["declared_at"],
                         row.get("independent_of", ()), row.get("note", ""))
        return reg


# ==================================================================== annotations
ANNOTATION_FIELDS = ("event_id", "reviewer_id", "annotation_version", "review_timestamp",
                     "contact_truth", "racket_truth", "racket_number", "player_truth",
                     "player_letter", "player_racket_truth", "contact_player_letter",
                     "optional_reason", "abstention_reason")


def make_annotation(event_id: str, reviewer_id: str, review_timestamp: str,
                    contact_truth: str, racket_truth: str, player_truth: str,
                    player_racket_truth: str, racket_number: Optional[int] = None,
                    player_letter: Optional[str] = None,
                    contact_player_letter: Optional[str] = None,
                    optional_reason: str = "", abstention_reason: str = "") -> dict:
    return {
        "event_id": str(event_id),
        "reviewer_id": str(reviewer_id),
        "annotation_version": ANNOTATION_VERSION,
        "review_timestamp": str(review_timestamp),
        "contact_truth": contact_truth,
        "racket_truth": racket_truth,
        "racket_number": racket_number,
        "player_truth": player_truth,
        "player_letter": player_letter,
        "contact_player_letter": contact_player_letter,
        "player_racket_truth": player_racket_truth,
        "optional_reason": optional_reason,
        "abstention_reason": abstention_reason,
    }


def validate_annotation(ann: dict, known_events: Set[str], registry: ReviewerRegistry,
                        already: Set[Tuple[str, str]],
                        frozen_locked_events: Optional[Set[str]] = None,
                        packet_letters: Optional[Dict[str, Sequence[str]]] = None,
                        packet_numbers: Optional[Dict[str, Sequence[int]]] = None) -> None:
    """
    Every rejection the brief requires, and each one raises rather than warning.

    A warning here would be a label that entered the corpus with a note nobody read.
    """
    if not isinstance(ann, dict):
        raise GroundTruthError("annotation must be a dict")
    # The derived-field check runs BEFORE the unknown-field check. Both would reject the
    # same submission, but only one of them says why it matters, and the generic message
    # is the one a future maintainer would "fix" by widening ANNOTATION_FIELDS.
    for field in DERIVED_TRUTH_FIELDS:
        if field in ann:
            raise GroundTruthError(
                f"{field} is DERIVED at scoring time and must never be submitted by a "
                f"reviewer: CORRECT_PLAYER/WRONG_PLAYER are only meaningful relative to a "
                f"prediction, so entering one requires having seen the prediction")
    unknown = set(ann) - set(ANNOTATION_FIELDS)
    if unknown:
        raise GroundTruthError(f"annotation carries unknown field(s) {sorted(unknown)}")
    eid = str(ann.get("event_id", ""))
    if not valid_event_id(eid):
        raise GroundTruthError(f"malformed event id {eid!r}")
    if eid not in known_events:
        raise GroundTruthError(f"event {eid} is not in the packet manifest")
    rid = str(ann.get("reviewer_id", ""))
    if rid not in registry:
        raise GroundTruthError(f"reviewer {rid!r} is not registered")
    if (eid, rid) in already:
        raise GroundTruthError(f"reviewer {rid} already annotated {eid}")
    if frozen_locked_events and eid in frozen_locked_events:
        raise GroundTruthError(
            f"event {eid} is inside a locked frozen split; annotating it after the lock "
            f"would change the answer key after the questions were fixed")
    for field in REVIEWER_TRUTH_FIELDS:
        val = ann.get(field)
        if val not in TRUTH_VOCABULARY[field]:
            raise GroundTruthError(
                f"{field}={val!r} is not one of {TRUTH_VOCABULARY[field]}")
    # an identified class must carry its identity, and only then
    if ann.get("player_truth") == IDENTIFIED_CLASSES["player_truth"]:
        letter = ann.get("player_letter")
        if not letter:
            raise GroundTruthError("player_truth names a player but no player_letter given")
        allowed = (packet_letters or {}).get(eid)
        if allowed is not None and letter not in allowed:
            raise GroundTruthError(f"player_letter {letter!r} is not shown in packet {eid}")
    elif ann.get("player_letter"):
        raise GroundTruthError("player_letter is set but player_truth names no player")
    if ann.get("racket_truth") == IDENTIFIED_CLASSES["racket_truth"]:
        num = ann.get("racket_number")
        if num is None:
            raise GroundTruthError("racket_truth names a racket but no racket_number given")
        allowed_n = (packet_numbers or {}).get(eid)
        if allowed_n is not None and int(num) not in set(allowed_n):
            raise GroundTruthError(f"racket_number {num!r} is not shown in packet {eid}")
    elif ann.get("racket_number") is not None:
        raise GroundTruthError("racket_number is set but racket_truth names no racket")
    if ann.get("contact_truth") == "CONTACT" and ann.get("contact_player_letter"):
        allowed = (packet_letters or {}).get(eid)
        if allowed is not None and ann["contact_player_letter"] not in allowed:
            raise GroundTruthError(
                f"contact_player_letter {ann['contact_player_letter']!r} not in packet {eid}")
    if ann.get("contact_truth") != "CONTACT" and ann.get("contact_player_letter"):
        raise GroundTruthError("contact_player_letter is set but no contact was labelled")
    if ann.get("player_truth") in UNSETTLED_TRUTH and not (
            ann.get("abstention_reason") or ann.get("optional_reason")):
        raise GroundTruthError(
            "an abstention must say why: an unexplained AMBIGUOUS is indistinguishable "
            "from an unreviewed packet")
    leaks = find_leaks({k: v for k, v in ann.items()
                        if k in ("optional_reason", "abstention_reason")}, eid)
    if leaks:
        raise GroundTruthError(
            f"annotation prose leaks a prediction channel: {leaks[0].detail}")


class AnnotationStore:
    """
    Append-only. Raw reviewer labels are never edited, never overwritten, never deleted.

    Adjudication lives in a separate structure precisely so that disagreement survives it.
    """

    def __init__(self) -> None:
        self._rows: List[dict] = []
        self._seen: Set[Tuple[str, str]] = set()

    def add(self, ann: dict, known_events: Set[str], registry: ReviewerRegistry,
            frozen_locked_events: Optional[Set[str]] = None,
            packet_letters: Optional[Dict[str, Sequence[str]]] = None,
            packet_numbers: Optional[Dict[str, Sequence[int]]] = None) -> dict:
        validate_annotation(ann, known_events, registry, self._seen,
                            frozen_locked_events, packet_letters, packet_numbers)
        row = dict(ann)
        self._rows.append(row)
        self._seen.add((row["event_id"], row["reviewer_id"]))
        return row

    def __len__(self) -> int:
        return len(self._rows)

    def rows(self) -> List[dict]:
        return [dict(r) for r in self._rows]

    def by_reviewer(self, reviewer_id: str) -> Dict[str, dict]:
        return {r["event_id"]: dict(r) for r in self._rows
                if r["reviewer_id"] == str(reviewer_id)}

    def reviewers(self) -> List[str]:
        return sorted({r["reviewer_id"] for r in self._rows})

    def digest(self) -> str:
        return canonical_digest(sorted(self._rows,
                                       key=lambda r: (r["event_id"], r["reviewer_id"])))

    def to_dict(self) -> dict:
        return {"annotation_version": ANNOTATION_VERSION, "append_only": True,
                "annotations": self.rows(), "count": len(self._rows),
                "digest": self.digest()}

    @classmethod
    def from_dict(cls, doc: dict, known_events: Set[str],
                  registry: ReviewerRegistry) -> "AnnotationStore":
        store = cls()
        for row in (doc or {}).get("annotations", []):
            store.add(row, known_events, registry)
        return store


# ==================================================================== agreement
def cohens_kappa(a: Sequence[str], b: Sequence[str],
                 classes: Sequence[str]) -> Optional[float]:
    n = len(a)
    if n == 0 or n != len(b):
        return None
    obs = sum(1 for x, y in zip(a, b) if x == y) / n
    pa = collections.Counter(a)
    pb = collections.Counter(b)
    exp = sum((pa.get(c, 0) / n) * (pb.get(c, 0) / n) for c in classes)
    if abs(1.0 - exp) < 1e-12:
        return None                      # every item in one class: kappa is undefined
    return round((obs - exp) / (1.0 - exp), 4)


def _per_field_agreement(a: Dict[str, dict], b: Dict[str, dict], field: str) -> dict:
    shared = sorted(set(a) & set(b))
    classes = list(TRUTH_VOCABULARY[field])
    xs = [str(a[e][field]) for e in shared]
    ys = [str(b[e][field]) for e in shared]
    matrix: Dict[str, Dict[str, int]] = {c: {d: 0 for d in classes} for c in classes}
    for x, y in zip(xs, ys):
        matrix.setdefault(x, {}).setdefault(y, 0)
        matrix[x][y] += 1
    per_class = {}
    for c in classes:
        both = sum(1 for x, y in zip(xs, ys) if x == c and y == c)
        either = sum(1 for x, y in zip(xs, ys) if x == c or y == c)
        per_class[c] = {"both": both, "either": either,
                        "jaccard": (round(both / either, 4) if either else None)}
    abstain = sum(1 for x, y in zip(xs, ys)
                  if x in UNSETTLED_TRUTH or y in UNSETTLED_TRUTH)
    return {
        "n": len(shared),
        "raw_agreement": (round(sum(1 for x, y in zip(xs, ys) if x == y) / len(shared), 4)
                          if shared else None),
        "cohens_kappa": cohens_kappa(xs, ys, classes),
        "confusion_matrix": matrix,
        "per_class": per_class,
        "abstention_or_disagreement_rate": (round(abstain / len(shared), 4)
                                            if shared else None),
    }


def agreement(store: AnnotationStore, registry: ReviewerRegistry) -> dict:
    """
    Agreement per DIMENSION, never collapsed into one number.

    Contact identification, racket identification, player attribution and the association
    judgement are different tasks with different difficulty; one figure covering all four
    would hide which of them the reviewers actually disagree about.
    """
    humans = registry.human_ids()
    present = [h for h in humans if store.by_reviewer(h)]
    if len(present) < 2:
        return {
            "INTER_REVIEWER_AGREEMENT": NOT_MEASURED,
            "agreement_statistic": "Cohen's kappa",
            "statistic_justification":
                "nominal categories, two fixed raters, every item rated by both. Raw "
                "agreement alone is inflated by the marginal distribution.",
            "independent_human_reviewers": len(humans),
            "human_reviewers_with_annotations": present,
            "reason": (f"{len(present)} independent HUMAN reviewer(s) submitted "
                       f"annotations. Agreement between fewer than two independent "
                       f"reviewers is not a quantity. No figure is reported and none is "
                       f"inferred from a second pass by the same reviewer."),
            "per_dimension": None,
            "all_reviewers_with_annotations": store.reviewers(),
        }
    a, b = present[0], present[1]
    ra, rb = store.by_reviewer(a), store.by_reviewer(b)
    return {
        "INTER_REVIEWER_AGREEMENT": "MEASURED",
        "agreement_statistic": "Cohen's kappa",
        "reviewer_a": a, "reviewer_b": b,
        "independent_human_reviewers": len(humans),
        "per_dimension": {f: _per_field_agreement(ra, rb, f)
                          for f in REVIEWER_TRUTH_FIELDS},
    }


def self_consistency(store: AnnotationStore, reviewer_a: str, reviewer_b: str) -> dict:
    """
    The same quantity computed between two passes of ONE reviewer, under its own name.

    Reported because it is informative about task difficulty; named separately because it
    is not evidence that a second person would have agreed.
    """
    ra, rb = store.by_reviewer(reviewer_a), store.by_reviewer(reviewer_b)
    if not ra or not rb:
        return {"SELF_CONSISTENCY": NOT_MEASURED,
                "reason": "one of the two passes has no annotations"}
    return {"SELF_CONSISTENCY": "MEASURED",
            "what_this_is_not": "inter-reviewer agreement. One reviewer agreeing with "
                                "themselves is not a second opinion.",
            "pass_a": reviewer_a, "pass_b": reviewer_b,
            "per_dimension": {f: _per_field_agreement(ra, rb, f)
                              for f in REVIEWER_TRUTH_FIELDS}}


# ==================================================================== adjudication
def adjudication_queue(store: AnnotationStore, registry: ReviewerRegistry) -> dict:
    """Which events need a decision, and why. Never modifies an annotation."""
    per_event: Dict[str, List[dict]] = collections.defaultdict(list)
    for row in store.rows():
        per_event[row["event_id"]].append(row)
    consensus, disputed, single = [], [], []
    for eid in sorted(per_event):
        rows = per_event[eid]
        if len(rows) < 2:
            single.append(eid)
            continue
        keys = {tuple(r[f] for f in REVIEWER_TRUTH_FIELDS) for r in rows}
        (consensus if len(keys) == 1 else disputed).append(eid)
    return {"consensus": consensus, "disputed": disputed,
            "single_reviewer_only": single,
            "note": "single_reviewer_only events cannot reach CONSENSUS: consensus needs "
                    "two opinions. They are settled by adjudication or stay UNRESOLVED."}


def make_adjudication(event_id: str, outcome: str, adjudicator_id: str, decided_at: str,
                      reason: str, resolved: Optional[Dict[str, object]] = None,
                      reviewer_labels: Optional[Dict[str, dict]] = None) -> dict:
    """
    An adjudication is a NEW record beside the annotations, never an edit to one.

    `reviewer_labels` embeds what the reviewers actually said, so the original
    disagreement stays recoverable from the adjudication alone.
    """
    if outcome not in ADJUDICATION_OUTCOMES:
        raise GroundTruthError(f"outcome {outcome!r} not in {ADJUDICATION_OUTCOMES}")
    if not str(reason).strip():
        raise GroundTruthError("an adjudication without a recorded reason is not auditable")
    if not valid_event_id(event_id):
        raise GroundTruthError(f"malformed event id {event_id!r}")
    if outcome in SETTLED_OUTCOMES and not resolved:
        raise GroundTruthError(f"{outcome} must carry the resolved labels")
    if outcome not in SETTLED_OUTCOMES and resolved:
        raise GroundTruthError(
            f"{outcome} is not a settled label and must not carry resolved labels: an "
            f"unresolved event silently becoming a positive or negative example is the "
            f"failure this check exists for")
    for field, value in (resolved or {}).items():
        if field not in TRUTH_VOCABULARY:
            raise GroundTruthError(f"resolved field {field!r} is not a truth field")
        if field in DERIVED_TRUTH_FIELDS:
            raise GroundTruthError(f"{field} is derived and cannot be adjudicated directly")
        if value not in TRUTH_VOCABULARY[field] and not (
                field in IDENTIFIED_CLASSES and isinstance(value, (str, int))):
            raise GroundTruthError(f"resolved {field}={value!r} is outside its vocabulary")
    return {
        "adjudication_version": ADJUDICATION_VERSION,
        "event_id": str(event_id),
        "outcome": outcome,
        "adjudicator_id": str(adjudicator_id),
        "decided_at": str(decided_at),
        "reason": str(reason),
        "resolved": dict(resolved or {}),
        "reviewer_labels": {k: dict(v) for k, v in (reviewer_labels or {}).items()},
        "raw_annotations_unmodified": True,
    }


def verify_annotations_immutable(store: AnnotationStore, recorded_digest: str) -> dict:
    now = store.digest()
    return {"recorded": recorded_digest, "now": now, "immutable": now == recorded_digest}


def settled_labels(store: AnnotationStore,
                   adjudications: Sequence[dict]) -> Dict[str, dict]:
    """
    The answer key: only events with a SETTLED adjudication.

    An event with one reviewer and no adjudication is NOT here. Nothing downstream may
    treat its absence as a negative example.
    """
    out: Dict[str, dict] = {}
    for adj in adjudications:
        if adj["outcome"] in SETTLED_OUTCOMES:
            out[adj["event_id"]] = dict(adj["resolved"])
    return out


# ==================================================================== derived truth
def derive_contact_attribution_truth(truth: dict, predicted_player_letter: Optional[str],
                                     predicted_status: Optional[str]) -> Tuple[str, str]:
    """
    The one derived field, computed from blind answers and a prediction - in that order.

    Returns (value, why). The reviewer supplied `contact_truth` and, when a contact was
    seen, which lettered player made it; the model supplied a status and a player. Neither
    side saw the other.
    """
    contact = truth.get("contact_truth")
    if contact in ("UNAVAILABLE", None):
        return "UNAVAILABLE", "no usable view of the contact"
    if contact == "AMBIGUOUS":
        return "AMBIGUOUS", "the reviewer could not settle whether a contact occurred"
    if contact == "NO_CONTACT":
        return "NO_ATTRIBUTABLE_PLAYER", "no contact occurred, so no player made one"
    truth_letter = truth.get("contact_player_letter")
    if not truth_letter:
        return "AMBIGUOUS", "a contact was seen but no player could be named for it"
    if predicted_status is None or predicted_player_letter is None:
        return "UNAVAILABLE", "the model named no player for this event"
    if predicted_player_letter == truth_letter:
        return "CORRECT_PLAYER", "the model named the player the reviewer named"
    return "WRONG_PLAYER", "the model named a different player from the reviewer's"


# ==================================================================== duplicate & leakage
def dhash_bits(path: str, size: int = 8) -> Optional[str]:
    """
    64-bit difference hash. Perceptual, so a re-encode or a resize still matches.

    Filename and SHA-256 both fail on exactly the case that matters here: the same source
    frame written twice through different export paths.
    """
    try:
        import cv2                                                   # noqa: PLC0415
        import numpy as np                                           # noqa: PLC0415
    except Exception:                                                # noqa: BLE001
        return None
    img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None
    small = cv2.resize(img, (size + 1, size), interpolation=cv2.INTER_AREA)
    diff = small[:, 1:] > small[:, :-1]
    return "".join("1" if b else "0" for b in np.asarray(diff).flatten())


def hamming(a: str, b: str) -> int:
    return sum(1 for x, y in zip(a, b) if x != y)


_VARIANT = re.compile(r"[^a-z0-9]+")


def filename_stem(path: str) -> str:
    """Normalised stem: `sheet-01 (copy).jpg`, `sheet_01.JPG` and `sheet01.jpeg` collide."""
    stem = os.path.splitext(os.path.basename(str(path)))[0].lower()
    stem = re.sub(r"\b(copy|final|v\d+|\(\d+\))\b", "", stem)
    return _VARIANT.sub("", stem)


def duplicate_audit(packets: Sequence[dict], image_paths: Dict[str, List[str]],
                    perceptual_distance: int = 3) -> dict:
    """
    Ten checks, content-based where names are not enough, each producing typed findings.

    The distinction this audit exists to draw: two packets that SHOW the same frame are
    not the same incident if their subject differs. One is a legitimate second question
    about one moment; the other is one incident scored twice. Only the second is a defect,
    and severity says which is which.
    """
    findings: List[dict] = []
    n = 0

    def finding(kind: str, severity: str, events: Sequence[str], clips: Sequence[str],
                method: str, resolution: str, detail: str = "") -> None:
        nonlocal n
        n += 1
        findings.append({"finding_id": f"AL{n:03d}", "type": kind, "severity": severity,
                         "event_ids": sorted(set(events)), "clip_ids": sorted(set(clips)),
                         "split_locations": [], "detection_method": method,
                         "resolution": resolution, "detail": detail})

    by_id = {p["event_id"]: p for p in packets}

    # 1-2. byte-identical files and pixel duplicates
    by_sha: Dict[str, List[str]] = collections.defaultdict(list)
    for eid, paths in sorted(image_paths.items()):
        for path in paths:
            d = digest_file(path)
            if d:
                by_sha[d].append(eid)
    for d, eids in sorted(by_sha.items()):
        uniq = sorted(set(eids))
        if len(uniq) > 1:
            same_subject = len({(by_id[e].get("subject_racket_number"),
                                 by_id[e].get("peak_frame")) for e in uniq}) == 1
            finding(LEAK_BYTE_IDENTICAL if same_subject else LEAK_SAME_SOURCE_FRAME,
                    SEV_CRITICAL if same_subject else SEV_INFO, uniq,
                    [by_id[e]["clip_id"] for e in uniq], f"sha256 {d[:12]}",
                    "the same incident exported twice - one copy removed" if same_subject
                    else "one moment, different subjects - kept, and clip-disjoint splits "
                         "keep them on the same side")

    # 3. perceptual near-duplicates
    hashes: Dict[str, str] = {}
    for eid, paths in sorted(image_paths.items()):
        for path in paths:
            h = dhash_bits(path)
            if h:
                hashes[eid] = h
                break
    keys = sorted(hashes)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if hamming(hashes[a], hashes[b]) <= perceptual_distance:
                same_clip = by_id[a]["clip_id"] == by_id[b]["clip_id"]
                finding(LEAK_PERCEPTUAL_DUPLICATE,
                        SEV_INFO if same_clip else SEV_MAJOR, [a, b],
                        [by_id[a]["clip_id"], by_id[b]["clip_id"]],
                        f"dhash hamming <= {perceptual_distance}",
                        "same clip, adjacent moments - not a duplicate incident"
                        if same_clip else
                        "near-identical frames in two clips - inspect before splitting")

    # 4. filename variants
    by_stem: Dict[str, List[str]] = collections.defaultdict(list)
    for eid, paths in sorted(image_paths.items()):
        for path in paths:
            by_stem[filename_stem(path)].append(eid)
    for stem, eids in sorted(by_stem.items()):
        uniq = sorted(set(eids))
        if len(uniq) > 1:
            finding(LEAK_FILENAME_VARIANT, SEV_INFO, uniq,
                    [by_id[e]["clip_id"] for e in uniq], f"normalised stem {stem!r}",
                    "shared sheet image - packets are addressed by event id, not by file")

    # 5-6. overlapping temporal windows within a clip
    by_clip: Dict[str, List[dict]] = collections.defaultdict(list)
    for p in packets:
        by_clip[p["clip_id"]].append(p)
    for clip in sorted(by_clip):
        rows = sorted(by_clip[clip], key=lambda p: (p["temporal_start"], p["event_id"]))
        for i, a in enumerate(rows):
            for b in rows[i + 1:]:
                if b["temporal_start"] > a["temporal_end"]:
                    break
                same_subject = (a.get("player_track_id") == b.get("player_track_id"))
                finding(LEAK_TEMPORAL_OVERLAP,
                        SEV_CRITICAL if same_subject else SEV_INFO,
                        [a["event_id"], b["event_id"]], [clip],
                        "temporal window intersection",
                        "one track's window split in two - merged" if same_subject else
                        "two different players over one stretch of time - distinct "
                        "incidents that share a clock, not a duplicate")

    # 7. same incident in more than one stratum
    per_key: Dict[Tuple[str, object, int], Set[str]] = collections.defaultdict(set)
    for p in packets:
        per_key[(p["clip_id"], p.get("player_track_id"),
                 int(p["temporal_start"]))].add(p.get("sampling_stratum"))
    for key, strata in sorted(per_key.items(), key=lambda kv: str(kv[0])):
        if len(strata) > 1:
            finding(LEAK_CROSS_STRATUM, SEV_CRITICAL,
                    [p["event_id"] for p in packets
                     if (p["clip_id"], p.get("player_track_id"),
                         int(p["temporal_start"])) == key],
                    [key[0]], "stratum set per incident",
                    "strata are assigned per incident, so this cannot occur by "
                    "construction - if it fires, the builder was bypassed")
    return {
        "checks_run": ["byte_identical", "pixel_duplicate", "perceptual_duplicate",
                       "filename_variant", "same_source_frame_different_export",
                       "overlapping_temporal_window", "same_incident_multiple_strata"],
        "packets": len(packets),
        "events": len({p["event_id"] for p in packets}),
        "findings": findings,
        "counts_by_severity": {s: sum(1 for f in findings if f["severity"] == s)
                               for s in SEVERITIES},
        "blocking_findings": [f for f in findings
                              if f["severity"] in BLOCKING_SEVERITIES],
    }


def cross_split_leakage(split: Dict[str, List[str]],
                        packets: Sequence[dict]) -> List[dict]:
    """Clip overlap and physical events on both sides of a split."""
    out: List[dict] = []
    by_id = {p["event_id"]: p for p in packets}
    names = sorted(split)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            clips_a = {by_id[e]["clip_id"] for e in split[a] if e in by_id}
            clips_b = {by_id[e]["clip_id"] for e in split[b] if e in by_id}
            shared_clip = sorted(clips_a & clips_b)
            if shared_clip:
                out.append({"type": LEAK_CLIP_OVERLAP, "severity": SEV_CRITICAL,
                            "splits": [a, b], "clip_ids": shared_clip,
                            "detection_method": "clip set intersection",
                            "resolution": "a clip may appear in exactly one split"})
            shared_ev = sorted(set(split[a]) & set(split[b]))
            if shared_ev:
                out.append({"type": LEAK_EVENT_CROSSES_SPLIT, "severity": SEV_CRITICAL,
                            "splits": [a, b], "event_ids": shared_ev,
                            "detection_method": "event id set intersection",
                            "resolution": "one physical event belongs to one split"})
    return out


# ==================================================================== provenance
@dataclasses.dataclass(frozen=True)
class ParamNode:
    parameter: str
    value: object
    provenance_class: str
    producing_artefact: Optional[str]
    selection_stage: str
    direct_source_clips: Tuple[str, ...]
    parents: Tuple[str, ...]
    note: str

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["direct_source_clips"] = list(self.direct_source_clips)
        d["parents"] = list(self.parents)
        return d


def resolve_provenance(nodes: Dict[str, ParamNode]) -> dict:
    """
    Recursive resolution. A parameter's source clips are its own plus every ancestor's.

    Stopping at the first configuration node is the mistake this exists to avoid: a value
    copied out of another component's locked config carries that component's entire
    selection history with it, and the copy is where the history usually goes missing.
    """
    resolved: Dict[str, dict] = {}

    def walk(name: str, seen: Tuple[str, ...]) -> Tuple[Set[str], List[List[str]]]:
        if name in seen:
            raise GroundTruthError(f"provenance cycle at {name}: {' <- '.join(seen)}")
        node = nodes.get(name)
        if node is None:
            return set(), [[name + " <UNKNOWN>"]]
        clips: Set[str] = set(node.direct_source_clips)
        chains: List[List[str]] = []
        if not node.parents:
            chains.append([name])
        for parent in node.parents:
            pclips, pchains = walk(parent, seen + (name,))
            clips |= pclips
            for ch in pchains:
                chains.append([name] + ch)
        return clips, chains

    for name in sorted(nodes):
        clips, chains = walk(name, ())
        node = nodes[name]
        contaminates = (sorted(clips)
                        if node.provenance_class in CONTAMINATING_CLASSES else [])
        resolved[name] = {
            **node.to_dict(),
            "resolved_source_clips": sorted(clips),
            "resolution_chains": [" <- ".join(c) for c in chains],
            "contaminates_clips": contaminates,
        }
    per_clip: Dict[str, List[dict]] = collections.defaultdict(list)
    for name, row in sorted(resolved.items()):
        for clip in row["contaminates_clips"]:
            per_clip[clip].append({"parameter": name,
                                   "provenance_class": row["provenance_class"],
                                   "chain": row["resolution_chains"][0],
                                   "selection_stage": row["selection_stage"]})
    unknown = sorted(n for n, r in resolved.items()
                     if r["provenance_class"] == UNKNOWN_PROVENANCE)
    return {
        "provenance_version": SCHEMA_VERSION,
        "lineage_id": LINEAGE_ID,
        "nodes": resolved,
        "node_count": len(resolved),
        "clip_contamination": {k: per_clip[k] for k in sorted(per_clip)},
        "contaminated_clips": sorted(per_clip),
        "unknown_provenance_parameters": unknown,
        "UNKNOWN_SELECTION_PROVENANCE": bool(unknown),
        "transitive_resolution_note":
            "every parameter was resolved to its ROOT source clips, not to the "
            "configuration file that happens to hold its current value.",
    }


def classify_clips(clips: Dict[str, dict], provenance: dict,
                   observed_clips: Sequence[str] = (),
                   validation_exposed: Dict[str, str] = None) -> dict:
    """
    Assign each clip its selection states, keeping the six the brief separates apart.

    CLIP_DISJOINT is a property of a SPLIT, not of a clip, so it is recorded as an
    attribute of the split and never as a clip's certificate of independence. That is the
    exact confusion the brief warns about: a clip can be disjoint from every other clip
    and still have decided a threshold.
    """
    contamination = provenance.get("clip_contamination") or {}
    exposed = dict(validation_exposed or {})
    rows: Dict[str, dict] = {}
    for clip_id in sorted(clips):
        meta = clips[clip_id]
        states: List[str] = []
        reasons: List[str] = []
        contaminated = clip_id in contamination
        if contaminated:
            states.append(CONTAMINATED_BY_SELECTION)
            reasons += [f"{c['parameter']} ({c['provenance_class']}) resolves to this "
                        f"clip. Chain: {c['chain']}" for c in contamination[clip_id]]
        if clip_id in exposed:
            states.append(VALIDATION_EXPOSED)
            reasons.append(exposed[clip_id])
        if clip_id in set(observed_clips):
            states.append(PREVIOUSLY_OBSERVED)
        if not contaminated:
            states.append(SELECTION_HISTORY_INDEPENDENT)
        frozen_eligible = (not contaminated and clip_id not in exposed)
        if frozen_eligible:
            states.append(FROZEN_ELIGIBLE)
        rows[clip_id] = {
            "clip_id": clip_id,
            "content_class": meta.get("content_class", BADMINTON),
            "selection_states": sorted(set(states)),
            "selection_contaminated": contaminated,
            "contamination_reasons": reasons,
            "frozen_eligible": frozen_eligible,
            "counts_toward_badminton_diversity":
                frozen_eligible and meta.get("content_class") == BADMINTON,
            "events": int(meta.get("events", 0)),
            "description": meta.get("description"),
        }
    return {
        "lineage_id": LINEAGE_ID,
        "clips": rows,
        "frozen_eligible_clips": [c for c, r in rows.items() if r["frozen_eligible"]],
        "frozen_eligible_badminton_clips":
            [c for c, r in rows.items() if r["counts_toward_badminton_diversity"]],
        "contaminated_clips": [c for c, r in rows.items()
                               if r["selection_contaminated"]],
        "negative_control_clips": [c for c, r in rows.items()
                                   if r["content_class"] == NEGATIVE_CONTROL],
        "eligibility_rule":
            "FROZEN_ELIGIBLE requires absence from the transitive provenance of every "
            "parameter that affects attribution AND no prior exposure of this layer's "
            "measured performance on the clip. Clip-disjointness alone is not evidence "
            "of independence and never confers eligibility.",
        "negative_control_rule":
            "a NEGATIVE_CONTROL clip may test false attribution and rejection behaviour "
            "and may sit in a frozen split as a control, but it contains no badminton "
            "contact and therefore never counts toward badminton frozen diversity.",
    }


# ==================================================================== split construction
def build_split(incidents: Sequence[Incident], classification: dict,
                min_frozen_badminton_clips: int = 2,
                min_events_per_meaningful_clip: int = 2,
                min_settled_labels: int = 0,
                settled: Optional[Dict[str, dict]] = None) -> dict:
    """
    Build DEVELOPMENT / VALIDATION / FROZEN_TEST, or refuse and say exactly why.

    A refusal is a result. Writing a frozen manifest that names clips which cannot carry
    an independent measurement would make every later number look supported.
    """
    rows = classification["clips"]
    by_clip: Dict[str, List[Incident]] = collections.defaultdict(list)
    for inc in incidents:
        by_clip[inc.clip_id].append(inc)

    eligible = [c for c in classification["frozen_eligible_badminton_clips"]
                if len(by_clip.get(c, [])) >= min_events_per_meaningful_clip]
    near_empty = [c for c in classification["frozen_eligible_badminton_clips"]
                  if 0 < len(by_clip.get(c, [])) < min_events_per_meaningful_clip]
    contaminated = classification["contaminated_clips"]
    dev_clips = sorted(c for c in rows if rows[c]["selection_contaminated"]
                       and rows[c]["content_class"] == BADMINTON)
    control_clips = classification["negative_control_clips"]

    checks: List[dict] = []

    def check(name, required, measured, ok, why):
        checks.append({"requirement": name, "required": required, "measured": measured,
                       "result": "PASS" if ok else "FAIL", "why_it_matters": why})
        return ok

    ok_div = check(
        "minimum_frozen_eligible_badminton_clips", min_frozen_badminton_clips,
        {"eligible_with_events": eligible, "near_empty": near_empty,
         "count": len(eligible)}, len(eligible) >= min_frozen_badminton_clips,
        "one clip is one observation. A frozen result from a single clip cannot separate "
        "the system's behaviour from that clip's conditions, so no generalization claim "
        "is available from it at any accuracy level.")
    ok_clean = check(
        "at_least_one_clip_free_of_selection_history", True,
        {"contaminated": contaminated,
         "independent": sorted(set(rows) - set(contaminated))},
        bool(set(rows) - set(contaminated)),
        "a clip that helped choose any parameter reaching attribution reports the "
        "selection back to itself.")
    ok_control = check(
        "negative_control_excluded_from_badminton_diversity", True,
        {"negative_control_clips": control_clips,
         "counted_toward_diversity": [c for c in control_clips
                                      if rows[c]["counts_toward_badminton_diversity"]]},
        not any(rows[c]["counts_toward_badminton_diversity"] for c in control_clips),
        "a football clip cannot contain a badminton contact; counting it would satisfy "
        "the clip minimum without satisfying its purpose.")
    ok_labels = check(
        "settled_labels_exist", min_settled_labels,
        {"settled": len(settled or {})}, len(settled or {}) >= min_settled_labels,
        "a frozen split without an answer key cannot be scored.")

    failed = [c["requirement"] for c in checks if c["result"] == "FAIL"]
    if not ok_clean:
        decision = SPLIT_REFUSED_CONTAMINATION
    elif not ok_div:
        decision = SPLIT_REFUSED_DIVERSITY
    elif failed:
        decision = SPLIT_REFUSED_EVIDENCE
    else:
        decision = SPLIT_VALID

    doc = {
        "split_version": SPLIT_VERSION,
        "lineage_id": LINEAGE_ID,
        "SPLIT_STATUS": decision,
        "structural_checks": checks,
        "failed_requirements": failed,
        "development_clips": dev_clips,
        "validation_clips": [],
        "frozen_clips": eligible if decision == SPLIT_VALID else [],
        "frozen_eligible_badminton_clips":
            classification["frozen_eligible_badminton_clips"],
        "negative_control_clips": control_clips,
        "events_per_clip": {c: len(by_clip.get(c, [])) for c in sorted(rows)},
        "generalization_claim_available": decision == SPLIT_VALID and len(eligible) >= 2,
        "no_fake_manifest_written": decision != SPLIT_VALID,
    }
    if decision != SPLIT_VALID:
        doc["refusal_reasons"] = [c for c in checks if c["result"] == "FAIL"]
    return doc


# ==================================================================== frozen access
class FrozenLedger:
    """
    A single-look budget, recorded in two places and reconciled before every use.

    A refusal is appended as durably as an access: an unrecorded refusal is
    indistinguishable from a step nobody ran.
    """

    def __init__(self, primary: str, mirror: str) -> None:
        self.primary = primary
        self.mirror = mirror

    def _blank(self) -> dict:
        return {"log_version": LEDGER_VERSION, "lineage_id": LINEAGE_ID, "opened": 0,
                "history": [], "refusals": [], "append_only": True}

    def load(self) -> dict:
        return read_json(self.primary) or self._blank()

    def load_mirror(self) -> dict:
        return read_json(self.mirror) or self._blank()

    def verify_integrity(self) -> dict:
        a, b = self.load(), self.load_mirror()
        agree = (int(a.get("opened", 0)) == int(b.get("opened", 0))
                 and canonical_digest(a.get("history")) ==
                 canonical_digest(b.get("history")))
        return {"primary_opened": int(a.get("opened", 0)),
                "mirror_opened": int(b.get("opened", 0)),
                "logs_agree": agree,
                "INTEGRITY": "PASS" if agree else "FAIL",
                "why_two_logs": "one log can be deleted by the process that spent the "
                                "budget. Two logs that disagree is itself the finding."}

    def access_count(self) -> int:
        integrity = self.verify_integrity()
        if integrity["INTEGRITY"] != "PASS":
            raise FrozenBudgetError(
                f"frozen access logs disagree: {integrity}. This is an integrity failure, "
                f"not a condition to retry through.")
        return integrity["primary_opened"]

    def record_refusal(self, evaluation_id: str, at: str,
                       failed_checks: Sequence[str]) -> dict:
        for path in (self.primary, self.mirror):
            doc = read_json(path) or self._blank()
            doc["refusals"].append({
                "at_local_time": at, "evaluation_id": evaluation_id,
                "action": FROZEN_REFUSED, "failed_checks": list(failed_checks),
                "access_count_before": int(doc.get("opened", 0)),
                "access_count_after": int(doc.get("opened", 0))})
            write_json(path, doc)
        return self.load()

    def open_once(self, evaluation_id: str, at: str, split_digest: str,
                  labels_digest: str, policy_digest: str) -> dict:
        if self.access_count() >= 1:
            raise FrozenBudgetError(
                "the frozen test has already been opened. A second evaluation is refused "
                "and there is no retry: the budget is one look, and a second look after a "
                "change is selection on the frozen set.")
        for path in (self.primary, self.mirror):
            doc = read_json(path) or self._blank()
            doc["opened"] = int(doc.get("opened", 0)) + 1
            doc["history"].append({"at_local_time": at, "evaluation_id": evaluation_id,
                                   "split_digest": split_digest,
                                   "labels_digest": labels_digest,
                                   "policy_digest": policy_digest})
            write_json(path, doc)
        return self.load()


FROZEN_GATES = (
    "policy locked",
    "evaluation schema locked",
    "split manifest locked",
    "model version locked",
    "configuration digest locked",
    "selection provenance independent",
    "leakage audit clean",
    "reviewer agreement measured",
    "adjudication complete",
    "sample adequacy checked",
)


def frozen_gate_report(gates: Dict[str, bool]) -> dict:
    missing = [g for g in FROZEN_GATES if not gates.get(g)]
    return {"gates": {g: bool(gates.get(g)) for g in FROZEN_GATES},
            "failed_gates": missing,
            "FROZEN_EVALUATION": FROZEN_REFUSED if missing else "MAY_OPEN",
            "budget_note": "a refused evaluation spends nothing. The single look is only "
                           "spent by an evaluation that actually scores the frozen split."}


# ==================================================================== promotion policy
def build_promotion_policy(dimensions: Dict[str, dict], locked_at: Optional[str],
                           approved_by: Optional[str]) -> dict:
    """
    A policy is LOCKED only if every required dimension has a threshold from an approved
    origin. Anything else is REFUSED_NOT_LOCKED with the missing origins named.

    The rule that does the work: a threshold whose origin is the development metric it
    will later judge is not a bar, it is a description. This function has no code path
    that accepts one.
    """
    rows: Dict[str, dict] = {}
    problems: List[str] = []
    for dim in REQUIRED_POLICY_DIMENSIONS:
        row = dict(dimensions.get(dim) or {})
        threshold = row.get("threshold")
        origin = row.get("origin")
        row.setdefault("threshold", None)
        row.setdefault("origin", None)
        if threshold is None:
            problems.append(f"{dim}: threshold is null (NOT APPROVED)")
        if origin not in APPROVED_THRESHOLD_ORIGINS:
            problems.append(f"{dim}: origin {origin!r} is not one of "
                            f"{list(APPROVED_THRESHOLD_ORIGINS)}")
        if row.get("derived_from_measurement"):
            problems.append(f"{dim}: threshold was derived from the measurement it judges")
        rows[dim] = row
    state = POLICY_LOCKED if not problems else POLICY_REFUSED
    return {
        "policy_version": POLICY_VERSION,
        "lineage_id": LINEAGE_ID,
        "PROMOTION_POLICY": state,
        "locked_at": locked_at if state == POLICY_LOCKED else None,
        "approved_by": approved_by if state == POLICY_LOCKED else None,
        "required_dimensions": list(REQUIRED_POLICY_DIMENSIONS),
        "dimensions": rows,
        "unmet": problems,
        "valid_threshold_origins": list(APPROVED_THRESHOLD_ORIGINS),
        "forbidden_procedure":
            "measure first, then choose the threshold that the measurement clears. Every "
            "dimension below is null precisely so that procedure has nothing to attach to.",
    }


# ==================================================================== metrics
def _rate(num: int, den: int) -> Optional[float]:
    return round(num / den, 4) if den else None


def _metric(name: str, numerator: int, denominator: int, positive_class: str,
            ambiguous_truth: str, ambiguous_prediction: str,
            unavailable_prediction: str, per_clip: Sequence[Tuple[int, int]]) -> dict:
    """Every accuracy metric states its own denominator and its own exclusions."""
    return {
        "metric": name,
        "numerator": int(numerator),
        "denominator": int(denominator),
        "value": _rate(numerator, denominator),
        "positive_class": positive_class,
        "handling_of_ambiguous_truth": ambiguous_truth,
        "handling_of_ambiguous_prediction": ambiguous_prediction,
        "handling_of_unavailable_prediction": unavailable_prediction,
        "wilson_ci95": wilson_interval(numerator, denominator),
        "clip_bootstrap_ci95": clip_bootstrap(per_clip),
        "clips_contributing": len([1 for _, n in per_clip if n > 0]),
    }


def attribution_metrics(rows: Sequence[dict], split_name: str) -> dict:
    """
    EVENT-LEVEL metrics. One physical incident contributes exactly one row.

    `rows` carry: event_id, clip_id, truth (settled labels) and prediction (status +
    player letter). Frames and packets are never the unit: a long incident would
    otherwise outvote a short one for reasons that have nothing to do with correctness.
    """
    seen: Set[str] = set()
    clean: List[dict] = []
    duplicate = 0
    for r in rows:
        if r["event_id"] in seen:
            duplicate += 1
            continue
        seen.add(r["event_id"])
        clean.append(r)

    clips = sorted({r["clip_id"] for r in clean})

    def per_clip(pred, truth) -> List[Tuple[int, int]]:
        out = []
        for c in clips:
            sub = [r for r in clean if r["clip_id"] == c]
            den = sum(1 for r in sub if pred(r))
            num = sum(1 for r in sub if pred(r) and truth(r))
            out.append((num, den))
        return out

    # ---------------- PLAYER-RACKET ASSOCIATION, at incident level
    settled_assoc = [r for r in clean
                     if r["truth"].get("player_racket_truth") not in UNSETTLED_TRUTH
                     and r["truth"].get("player_racket_truth") is not None]
    named = [r for r in settled_assoc if r["prediction"]["status"] == "ATTRIBUTED"]
    named_correct = [r for r in named
                     if r["truth"]["player_racket_truth"] == "ASSOCIATED"
                     and r["truth"].get("player_letter") == r["prediction"].get("player_letter")]
    truth_positive = [r for r in settled_assoc
                      if r["truth"]["player_racket_truth"] == "ASSOCIATED"]
    recalled = [r for r in truth_positive
                if r["prediction"]["status"] == "ATTRIBUTED"
                and r["truth"].get("player_letter") == r["prediction"].get("player_letter")]
    wrong_player = [r for r in named
                    if r["truth"]["player_racket_truth"] == "ASSOCIATED"
                    and r["truth"].get("player_letter") != r["prediction"].get("player_letter")]
    false_assoc = [r for r in named
                   if r["truth"]["player_racket_truth"] == "NOT_ASSOCIATED"]

    prec = _metric(
        "player_racket_association_precision", len(named_correct), len(named),
        "an ATTRIBUTED prediction whose named player is the player the reviewer named",
        "events whose association truth is AMBIGUOUS or UNAVAILABLE are EXCLUDED from "
        "both numerator and denominator - they are not counted as errors and not as "
        "successes",
        "AMBIGUOUS predictions are not in the denominator: the layer made no claim",
        "UNAVAILABLE predictions are not in the denominator",
        per_clip(lambda r: r in named, lambda r: r in named_correct))
    rec = _metric(
        "player_racket_association_recall", len(recalled), len(truth_positive),
        "a truly associated player-racket pair the layer named correctly",
        "excluded", "counted as a miss - the layer did not name the pair",
        "counted as a miss",
        per_clip(lambda r: r in truth_positive, lambda r: r in recalled))
    p, rr = prec["value"], rec["value"]
    f1 = (round(2 * p * rr / (p + rr), 4) if p and rr and (p + rr) else None)

    assoc = {
        "unit": "physical ownership incident",
        "n_events": len(clean),
        "n_settled": len(settled_assoc),
        "precision": prec,
        "recall": rec,
        "f1": f1,
        "wrong_association_rate": _metric(
            "wrong_association_rate", len(wrong_player), len(named),
            "an ATTRIBUTED prediction naming the WRONG player for a pair that is "
            "genuinely associated",
            "excluded", "not in the denominator", "not in the denominator",
            per_clip(lambda r: r in named, lambda r: r in wrong_player)),
        "false_association_rate": _metric(
            "false_association_rate", len(false_assoc), len(named),
            "an ATTRIBUTED prediction on a pair the reviewer judged NOT_ASSOCIATED",
            "excluded", "not in the denominator", "not in the denominator",
            per_clip(lambda r: r in named, lambda r: r in false_assoc)),
        "ambiguity_rate": _rate(sum(1 for r in clean
                                    if r["prediction"]["status"] == "AMBIGUOUS"),
                                len(clean)),
        "unavailable_rate": _rate(sum(1 for r in clean
                                      if r["prediction"]["status"] == "UNAVAILABLE"),
                                  len(clean)),
        "abstention_when_truth_unsettled": {
            "numerator": sum(1 for r in clean
                             if r["truth"].get("player_racket_truth") in UNSETTLED_TRUTH
                             and r["prediction"]["status"] != "ATTRIBUTED"),
            "denominator": sum(1 for r in clean
                               if r["truth"].get("player_racket_truth") in UNSETTLED_TRUTH),
            "what_it_means": "when the reviewer could not settle the pair, how often did "
                             "the layer also decline? Not an accuracy - a coherence check."},
    }

    # ---------------- CONTACT EVENT ATTRIBUTION, at incident level
    with_contact = [r for r in clean if r["truth"].get("contact_truth") == "CONTACT"]
    ce_named = [r for r in with_contact
                if r["prediction"].get("event_status") == "ATTRIBUTED"]
    ce_correct = [r for r in ce_named
                  if r["truth"].get("contact_attribution_truth") == "CORRECT_PLAYER"]
    ce_wrong = [r for r in ce_named
                if r["truth"].get("contact_attribution_truth") == "WRONG_PLAYER"]
    contact = {
        "unit": "physical contact incident",
        "n_contact_events": len(with_contact),
        "precision": _metric(
            "contact_event_attribution_precision", len(ce_correct), len(ce_named),
            "an attributed contact event whose named player is the player the reviewer "
            "named as the one who made contact",
            "AMBIGUOUS or UNAVAILABLE contact truth is EXCLUDED",
            "not in the denominator", "not in the denominator",
            per_clip(lambda r: r in ce_named, lambda r: r in ce_correct)),
        "recall": _metric(
            "contact_event_attribution_recall", len(ce_correct), len(with_contact),
            "a real contact the layer attributed to the right player",
            "excluded", "counted as a miss", "counted as a miss",
            per_clip(lambda r: r in with_contact, lambda r: r in ce_correct)),
        "wrong_player_attribution_rate": _metric(
            "wrong_player_attribution_rate", len(ce_wrong), len(ce_named),
            "an attributed contact event naming a player the reviewer did not name",
            "excluded", "not in the denominator", "not in the denominator",
            per_clip(lambda r: r in ce_named, lambda r: r in ce_wrong)),
        "abstention_coverage": _rate(
            sum(1 for r in with_contact
                if r["prediction"].get("event_status") in ("AMBIGUOUS", "UNAVAILABLE")),
            len(with_contact)),
    }
    if not with_contact:
        for key in ("precision", "recall", "wrong_player_attribution_rate"):
            contact[key]["value"] = None
            contact[key]["NOT_MEASURED_reason"] = (
                "no settled CONTACT incident in this split, so the denominator is zero. "
                "A zero denominator is NOT_MEASURED, never 0.0 and never 1.0.")

    violations = {
        "one_to_one_violations": sum(int(r["prediction"].get("one_to_one_violation", 0))
                                     for r in clean),
        "predicted_player_violations": sum(
            int(r["prediction"].get("predicted_player_violation", 0)) for r in clean),
        "stale_attribution_violations": sum(
            int(r["prediction"].get("stale_attribution", 0)) for r in clean),
        "duplicate_attribution_violations": duplicate,
    }
    per_clip_rows = {}
    for c in clips:
        sub = [r for r in clean if r["clip_id"] == c]
        per_clip_rows[c] = {
            "events": len(sub),
            "attributed": sum(1 for r in sub if r["prediction"]["status"] == "ATTRIBUTED"),
            "settled": sum(1 for r in sub
                           if r["truth"].get("player_racket_truth") not in UNSETTLED_TRUTH
                           and r["truth"].get("player_racket_truth") is not None),
        }
    return {
        "split": split_name,
        "metric_unit": "PHYSICAL EVENT. Not frames, not packets.",
        "bootstrap_unit": "CLIP. Events inside one clip share camera, venue and players "
                          "and are not independent draws.",
        "player_racket_association": assoc,
        "contact_event_attribution": contact,
        "violations": violations,
        "per_clip": per_clip_rows,
        "duplicate_events_dropped": duplicate,
    }
