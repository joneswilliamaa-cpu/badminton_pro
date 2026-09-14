"""
INDEPENDENT ATTRIBUTION EVALUATION CORPUS - footage registry, independence audit,
content-role validation, policy lock, dual-log frozen guard and the decision engine.

WHY THIS MODULE EXISTS
    Every badminton clip already in this repository is selection-contaminated for the
    attribution lineage: `tau_player_heights = 0.6` resolves back through the
    racket-association grid search to all seven of them. Repartitioning contaminated clips
    does not create evidence, so the only way forward is footage the pipeline has never
    touched - and the only way that footage stays usable is if its provenance is recorded
    BEFORE anything analytical looks at it.

THE ORDER IS THE WHOLE POINT
    register -> audit -> mine -> annotate -> adjudicate -> split -> lock -> open once.
    A registration written after the first analytical use is not a registration; it is a
    claim about the past. `PRE_REGISTRATION_VIOLATION` exists so that claim is refused
    rather than believed.
"""
from __future__ import annotations

import collections
import dataclasses
import hashlib
import json
import math
import os
import re
import time
from typing import Dict, List, Optional, Sequence, Set, Tuple

from src.eval.attribution_ground_truth import (                          # noqa: F401
    NOT_MEASURED, GroundTruthError, canonical_digest, digest_file, read_json,
    write_json, non_finite, wilson_interval, clip_bootstrap)

REGISTRY_VERSION = "attribution_footage_registry/1"
AUDIT_VERSION = "attribution_footage_audit/1"
LOCK_VERSION = "attribution_policy_lock/1"
LEDGER_VERSION = "attribution_frozen_ledger/2"
DECISION_VERSION = "attribution_decision_engine/1"


class FootageError(GroundTruthError):
    """A violation of the footage-provenance contract."""


class FrozenIntegrityFailure(FootageError):
    """The two access logs disagree, or a locked input moved."""


# ==================================================================== STEP 1 vocabulary
UNSEEN = "UNSEEN"
FROZEN_CANDIDATE = "FROZEN_CANDIDATE"
PREVIOUSLY_OBSERVED = "PREVIOUSLY_OBSERVED"
CONTAMINATED = "CONTAMINATED"
UNKNOWN = "UNKNOWN"
FIRST_OBSERVATION_STATUSES = (UNSEEN, FROZEN_CANDIDATE, PREVIOUSLY_OBSERVED, CONTAMINATED,
                              UNKNOWN)

PRE_REGISTRATION_VIOLATION = "PRE_REGISTRATION_VIOLATION"

# ==================================================================== STEP 2 vocabulary
CLEAN = "CLEAN"
CONTENT_DUPLICATE = "CONTENT_DUPLICATE"
NEAR_DUPLICATE = "NEAR_DUPLICATE"
SELECTION_CONTAMINATED = "SELECTION_CONTAMINATED"
UNVERIFIED = "UNVERIFIED"
REFUSED = "REFUSED"
AUDIT_STATUSES = (CLEAN, CONTENT_DUPLICATE, NEAR_DUPLICATE, SELECTION_CONTAMINATED,
                  PREVIOUSLY_OBSERVED, UNVERIFIED, REFUSED)
# Statuses that disqualify a clip as frozen evidence outright. PREVIOUSLY_OBSERVED is
# NOT here: it is disclosed separately, and only policy may promote it to a bar.
DISQUALIFYING_AUDIT_STATUSES = (CONTENT_DUPLICATE, NEAR_DUPLICATE, SELECTION_CONTAMINATED,
                                REFUSED)

# Independence has two axes and they are not the same axis.
CLIP_DISJOINT = "CLIP_DISJOINT"
SELECTION_HISTORY_INDEPENDENT = "SELECTION_HISTORY_INDEPENDENT"

# ==================================================================== STEP 3 vocabulary
BADMINTON_MATCH = "BADMINTON_MATCH"
BADMINTON_TRAINING = "BADMINTON_TRAINING"
BADMINTON_DRILL = "BADMINTON_DRILL"
BADMINTON_BROADCAST = "BADMINTON_BROADCAST"
NEGATIVE_CONTROL = "NEGATIVE_CONTROL"
NON_BADMINTON = "NON_BADMINTON"
INVALID = "INVALID"
CONTENT_ROLES = (BADMINTON_MATCH, BADMINTON_TRAINING, BADMINTON_DRILL,
                 BADMINTON_BROADCAST, NEGATIVE_CONTROL, NON_BADMINTON, UNKNOWN, INVALID)
BADMINTON_ROLES = (BADMINTON_MATCH, BADMINTON_TRAINING, BADMINTON_DRILL,
                   BADMINTON_BROADCAST)

# ==================================================================== STEP 6 vocabulary
# PLAYER-RACKET label. `NO_ASSOCIATION` and `UNAVAILABLE` are deliberately distinct:
# the first says the reviewer looked and there is no pair, the second says the reviewer
# could not look. Collapsing them would make the unavailable rate unmeasurable.
PR_SAME_PLAYER = "SAME_PLAYER"
PR_DIFFERENT_PLAYER = "DIFFERENT_PLAYER"
PR_NO_ASSOCIATION = "NO_ASSOCIATION"
PR_AMBIGUOUS = "AMBIGUOUS"
PR_UNAVAILABLE = "UNAVAILABLE"
PLAYER_RACKET_LABELS = (PR_SAME_PLAYER, PR_DIFFERENT_PLAYER, PR_NO_ASSOCIATION,
                        PR_AMBIGUOUS, PR_UNAVAILABLE)

CE_PLAYER_A = "PLAYER_A"
CE_PLAYER_B = "PLAYER_B"
CE_OTHER_PLAYER = "OTHER_PLAYER"
CE_NO_PLAYER = "NO_PLAYER_ATTRIBUTABLE"
CE_AMBIGUOUS = "AMBIGUOUS"
CE_NO_CONTACT = "NO_CONTACT"
CONTACT_EVENT_LABELS = (CE_PLAYER_A, CE_PLAYER_B, CE_OTHER_PLAYER, CE_NO_PLAYER,
                        CE_AMBIGUOUS, CE_NO_CONTACT)

# Labels that carry no decision and must never be forced into a class.
UNSETTLED_PR = (PR_AMBIGUOUS, PR_UNAVAILABLE)
UNSETTLED_CE = (CE_AMBIGUOUS,)

INDEPENDENT_HUMAN = "INDEPENDENT_HUMAN"
MODEL_ASSISTED = "MODEL_ASSISTED"
ADJUDICATOR = "ADJUDICATOR"
REVIEWER_TYPES = (INDEPENDENT_HUMAN, MODEL_ASSISTED, ADJUDICATOR)

# ==================================================================== STEP 5 blindness
# THE PRISTINE ALLOWED-INFORMATION SPECIFICATION. A reviewer packet may contain these keys
# and nothing else. Whitelisted rather than blacklisted, because a blacklist has to be
# updated every time the pipeline gains a field and the failure mode of forgetting is
# silent.
ALLOWED_PACKET_FIELDS = (
    "packet_id", "event_id", "video_id", "frame_start", "frame_peak", "frame_end",
    "player_letters", "racket_numbers", "subject_racket_number", "images",
    "questions", "instructions", "label_vocabulary", "packet_digest", "render_digest",
    "blindness_status", "schema_version")

# Every value a reviewer may legitimately choose. These words MUST survive the scan: a form
# that cannot print `UNAVAILABLE` cannot offer it, and several of them are also model
# statuses. Excised longest-first before the ban list is applied.
REVIEWER_LABEL_VOCABULARY = tuple(sorted(
    set(PLAYER_RACKET_LABELS) | set(CONTACT_EVENT_LABELS), key=len, reverse=True))

# Tokens that are model output and nothing else. None of them is a reviewer label, so
# seeing one in rendered material can only mean the model's opinion travelled with it.
FORBIDDEN_RENDER_TOKENS = (
    "ATTRIBUTED", "REJECTED", "NOT_EVALUATED", "CONTACT_EVENT_CANDIDATE",
    "attribution_status", "attribution_score", "association_score", "raw_score",
    "geometric_score", "confidence", "candidate_rank", "runner_up", "threshold",
    "tau_player_heights", "ambiguity_margin", "min_consecutive_support",
    "attribution_threshold", "acceptance_threshold", "evidence_level", "reason_codes",
    "sampling_stratum", "DEVELOPMENT", "VALIDATION", "FROZEN", "expected_answer",
    "selected_candidate", "predicted_player", "provenance_distance")


def check_blindness(packet: dict, rendered_text: str = "") -> dict:
    """
    Compare a packet AND its rendered material against the allowed-information spec.

    Two independent checks, because they fail differently:
      1. field whitelist  - a key the spec does not name is a channel nobody approved
      2. token scan       - a value or caption that names a model quantity

    The token scan excises the reviewer's own label vocabulary first, longest-first, so
    `NO_PLAYER_ATTRIBUTABLE` cannot leave `ATTRIBUT-` behind and trip the ban on
    `ATTRIBUTED`. A naive substring search rejects the very form it protects.
    """
    extra = sorted(set(packet) - set(ALLOWED_PACKET_FIELDS))
    blob = json.dumps(packet, sort_keys=True) + "\n" + str(rendered_text)
    for allowed in REVIEWER_LABEL_VOCABULARY:
        blob = blob.replace(allowed, "")
    hits = sorted({t for t in FORBIDDEN_RENDER_TOKENS if t in blob})
    return {"undeclared_fields": extra, "forbidden_tokens": hits,
            "blindness_status": "BLIND" if not extra and not hits else "LEAKED",
            "spec": list(ALLOWED_PACKET_FIELDS),
            "vocabulary_excised_first": list(REVIEWER_LABEL_VOCABULARY)}


def assert_blind_packet(packet: dict, rendered_text: str = "") -> dict:
    r = check_blindness(packet, rendered_text)
    if r["blindness_status"] != "BLIND":
        raise FootageError(
            f"packet {packet.get('packet_id')} leaks: fields={r['undeclared_fields']} "
            f"tokens={r['forbidden_tokens']}")
    return r


# ==================================================================== STEP 16 taxonomy
ERROR_FAMILIES = (
    "WRONG_PLAYER", "WRONG_RACKET", "FALSE_RACKET_DETECTION", "RACKET_CONFOUNDER",
    "MULTIPLE_PLAYERS", "MULTIPLE_RACKETS", "OCCLUSION", "PREDICTED_TRACK",
    "TRACK_FRAGMENTATION", "STALE_OWNERSHIP", "RECOVERED_PLAYER_POLICY",
    "POSE_UNAVAILABLE", "SHUTTLE_FALSE_POSITIVE", "CONTACT_EVENT_ERROR",
    "AMBIGUOUS_EVIDENCE", "UNAVAILABLE_EVIDENCE", "OTHER")

# ==================================================================== STEP 11 vocabulary
SPLIT_VALID = "VALID"
REFUSED_INSUFFICIENT_CLIP_DIVERSITY = "REFUSED_INSUFFICIENT_CLIP_DIVERSITY"
REFUSED_SELECTION_CONTAMINATION = "REFUSED_SELECTION_CONTAMINATION"
REFUSED_INSUFFICIENT_EVENTS = "REFUSED_INSUFFICIENT_EVENTS"
REFUSED_REVIEWER_EVIDENCE = "REFUSED_REVIEWER_EVIDENCE"
REFUSED_CONTENT_OVERLAP = "REFUSED_CONTENT_OVERLAP"
REFUSED_PROVENANCE_VIOLATION = "REFUSED_PROVENANCE_VIOLATION"
SPLIT_STATES = (SPLIT_VALID, REFUSED_INSUFFICIENT_CLIP_DIVERSITY,
                REFUSED_SELECTION_CONTAMINATION, REFUSED_INSUFFICIENT_EVENTS,
                REFUSED_REVIEWER_EVIDENCE, REFUSED_CONTENT_OVERLAP,
                REFUSED_PROVENANCE_VIOLATION)

# ==================================================================== STEP 17 vocabulary
PROMOTED = "PROMOTED"
NOT_PROMOTED = "NOT_PROMOTED"
DECISION_REFUSED = "REFUSED"
DECISIONS = (PROMOTED, NOT_PROMOTED, DECISION_REFUSED)

REFUSED_INSUFFICIENT_INDEPENDENT_EVIDENCE = "REFUSED_INSUFFICIENT_INDEPENDENT_EVIDENCE"

# ==================================================================== STEP 13 dimensions
POLICY_DIMENSIONS = (
    "PLAYER_RACKET_PRECISION", "PLAYER_RACKET_RECALL", "PLAYER_RACKET_F1",
    "CONTACT_EVENT_ATTRIBUTION_ACCURACY", "WRONG_PLAYER_RATE", "FALSE_ATTRIBUTION_RATE",
    "DECISION_COVERAGE", "AMBIGUITY_RATE", "CROSS_CLIP_GENERALIZATION",
    "SAMPLE_ADEQUACY", "FROZEN_INTEGRITY")
DIMENSION_FIELDS = ("definition", "unit", "numerator", "denominator", "positive_class",
                    "negative_class", "ambiguous_handling", "unavailable_handling",
                    "threshold", "threshold_authority", "parameter_source")
APPROVED_AUTHORITIES = ("APPROVED_PRODUCT_REQUIREMENT", "DOCUMENTED_EVALUATION_STANDARD",
                        "EXPLICITLY_APPROVED_POLICY")
NOT_APPROVED = "NOT_APPROVED"


def now_local() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ==================================================================== STEP 1 registry
REGISTRY_FIELDS = (
    "video_id", "source_id", "source_type", "capture_date_if_known", "venue_if_known",
    "resolution", "fps", "duration", "sha256", "file_size", "registration_timestamp",
    "registered_before_inspection", "first_observation_status", "selection_history_status",
    "validation_history_status", "frozen_history_status", "previously_observed",
    "badminton_content_status", "content_role", "provenance_digest")


@dataclasses.dataclass(frozen=True)
class FootageRecord:
    video_id: str
    source_id: str
    source_type: str
    capture_date_if_known: Optional[str]
    venue_if_known: Optional[str]
    resolution: str
    fps: Optional[float]
    duration: Optional[float]
    sha256: str
    file_size: int
    registration_timestamp: str
    registered_before_inspection: bool
    first_observation_status: str
    selection_history_status: str
    validation_history_status: str
    frozen_history_status: str
    previously_observed: bool
    badminton_content_status: str
    content_role: str
    provenance_digest: str
    path: str = ""

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


class FootageRegistry:
    """
    Append-only, digest-chained. Each entry carries the digest of the one before it, so a
    silent rewrite of any earlier row breaks every later link and `verify_chain` says so.

    An UPDATE is an APPEND. `amend` writes a new row referencing the old one; the old row
    is never edited, because a provenance record that can be edited is a claim, not a
    record.
    """

    def __init__(self, path: str) -> None:
        self.path = path
        doc = read_json(path) or {}
        self.entries: List[dict] = list(doc.get("entries", []))

    # ---------------------------------------------------------------- chaining
    @staticmethod
    def _entry_digest(payload: dict, prev: str) -> str:
        return canonical_digest({"prev": prev, "payload": payload})

    def head(self) -> str:
        return self.entries[-1]["entry_digest"] if self.entries else "GENESIS"

    def verify_chain(self) -> dict:
        prev = "GENESIS"
        broken: List[str] = []
        for e in self.entries:
            expect = self._entry_digest(e["payload"], prev)
            if e.get("prev_digest") != prev or e.get("entry_digest") != expect:
                broken.append(e["payload"].get("video_id", "?"))
            prev = e.get("entry_digest", prev)
        return {"entries": len(self.entries), "broken_links": broken,
                "chain_intact": not broken, "head": self.head()}

    def _append(self, action: str, payload: dict, note: str) -> dict:
        prev = self.head()
        entry = {"action": action, "payload": payload, "note": note,
                 "recorded_at_local_time": now_local(), "prev_digest": prev,
                 "entry_digest": self._entry_digest(payload, prev)}
        self.entries.append(entry)
        return entry

    # ---------------------------------------------------------------- registration
    def registered_ids(self) -> Set[str]:
        return {e["payload"]["video_id"] for e in self.entries}

    def current(self) -> Dict[str, dict]:
        """Latest payload per video_id. History stays in `entries`."""
        out: Dict[str, dict] = {}
        for e in self.entries:
            out[e["payload"]["video_id"]] = e["payload"]
        return out

    def register(self, record: FootageRecord, analytical_use: Sequence[str] = (),
                 note: str = "") -> dict:
        """
        Register one video. Refuses a video that has already been used analytically.

        `analytical_use` is the list of prior analytical uses discovered by the auditor -
        appearances in a selection manifest, an evaluation output, a capture, a split. A
        non-empty list means registration is happening AFTER the first analytical use, so
        the record is stamped `PRE_REGISTRATION_VIOLATION` and is refused as frozen
        evidence. It is still registered: a refused clip that is not recorded is a clip
        somebody can register again tomorrow with a cleaner story.
        """
        if record.video_id in self.registered_ids():
            raise FootageError(
                f"{record.video_id} is already registered. Provenance is append-only; use "
                f"amend() to add a later observation rather than re-registering.")
        payload = record.to_dict()
        if analytical_use:
            payload["registered_before_inspection"] = False
            payload["first_observation_status"] = CONTAMINATED
            payload["pre_registration_violation"] = True
            payload["prior_analytical_use"] = list(analytical_use)
        else:
            payload["pre_registration_violation"] = False
            payload["prior_analytical_use"] = []
        return self._append("REGISTER", payload, note)

    def amend(self, video_id: str, changes: dict, reason: str) -> dict:
        cur = self.current().get(video_id)
        if cur is None:
            raise FootageError(f"{video_id} is not registered; nothing to amend")
        forbidden = {"registered_before_inspection", "registration_timestamp", "sha256",
                     "pre_registration_violation"}
        bad = forbidden & set(changes)
        if bad:
            raise FootageError(
                f"cannot amend {sorted(bad)}: those fields record WHEN and WHAT was first "
                f"seen, and a later amendment is exactly the retroactive claim this "
                f"registry exists to refuse")
        payload = {**cur, **changes}
        return self._append("AMEND", payload, reason)

    def to_dict(self) -> dict:
        cur = self.current()
        return {
            "registry_version": REGISTRY_VERSION,
            "append_only": True,
            "digest_chained": True,
            "chain": self.verify_chain(),
            "videos": cur,
            "video_count": len(cur),
            "entries": self.entries,
            "rule": "registration must precede the first analytical use. A row with "
                    "pre_registration_violation is refused as frozen evidence and is kept "
                    "anyway, because an unrecorded refusal can be re-registered tomorrow "
                    "with a cleaner story.",
        }

    def save(self) -> str:
        return write_json(self.path, self.to_dict())


# ==================================================================== STEP 2 audit
def sample_frame_signatures(path: str, n: int = 8) -> Optional[dict]:
    """
    Deterministic frame sampling: n frames at fixed fractional positions.

    Two signatures per frame - an exact pixel digest of a downscaled grayscale frame, and
    a 64-bit difference hash. The first catches a re-export that is pixel-identical after
    scaling; the second catches a re-encode that is not.
    """
    try:
        import cv2                                                       # noqa: PLC0415
        import numpy as np                                               # noqa: PLC0415
    except Exception:                                                    # noqa: BLE001
        return None
    cap = cv2.VideoCapture(path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if total <= 0:
        cap.release()
        return None
    pixel, perceptual = [], []
    for i in range(n):
        idx = min(total - 1, int(round(total * (i + 0.5) / n)))
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok:
            continue
        g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        small = cv2.resize(g, (32, 32), interpolation=cv2.INTER_AREA)
        pixel.append(hashlib.sha256(np.ascontiguousarray(small).tobytes()).hexdigest()[:32])
        d = cv2.resize(g, (9, 8), interpolation=cv2.INTER_AREA)
        diff = d[:, 1:] > d[:, :-1]
        perceptual.append("".join("1" if b else "0"
                                  for b in np.asarray(diff).flatten()))
    cap.release()
    if not pixel:
        return None
    # A coarse BACKGROUND signature: per-bit majority vote across the sampled frames. Two
    # clips cut from one recording session share a court, a camera and a wall, so their
    # backgrounds agree even when the action does not - and a per-bit majority cancels the
    # moving players, which is exactly the part that differs.
    background = "".join(
        "1" if sum(h[i] == "1" for h in perceptual) * 2 > len(perceptual) else "0"
        for i in range(len(perceptual[0])))
    return {"frames_sampled": len(pixel), "total_frames": total,
            "pixel": pixel, "perceptual": perceptual, "background": background}


def hamming(a: str, b: str) -> int:
    return sum(1 for x, y in zip(a, b) if x != y)


def perceptual_distance(sig_a: dict, sig_b: dict) -> Optional[float]:
    """Mean best-match Hamming distance between two clips' sampled frames."""
    A, B = (sig_a or {}).get("perceptual"), (sig_b or {}).get("perceptual")
    if not A or not B:
        return None
    return round(sum(min(hamming(a, b) for b in B) for a in A) / len(A), 3)


def longest_common_run(sig_a: dict, sig_b: dict, tol: int = 4) -> int:
    """
    Longest run of consecutive sampled frames that match within `tol` bits.

    A shared subsequence is how reused footage shows up when the file is not a duplicate:
    two different exports of one rally overlap in the middle and diverge at the ends.
    """
    A, B = (sig_a or {}).get("perceptual") or [], (sig_b or {}).get("perceptual") or []
    best = 0
    for i in range(len(A)):
        for j in range(len(B)):
            k = 0
            while (i + k < len(A) and j + k < len(B)
                   and hamming(A[i + k], B[j + k]) <= tol):
                k += 1
            best = max(best, k)
    return best


_NORM = re.compile(r"[^a-z0-9]+")


def normalised_name(path: str) -> str:
    stem = os.path.splitext(os.path.basename(str(path)))[0].lower()
    stem = re.sub(r"\b(copy|final|trim|v\d+)\b", "", stem)
    stem = re.sub(r"\(\s*\d+\s*\)", "", stem)
    return _NORM.sub("", stem)


def audit_footage(new: Dict[str, dict], existing: Dict[str, dict],
                  contaminated_clip_ids: Set[str],
                  near_duplicate_bits: int = 8,
                  overlap_run: int = 3) -> dict:
    """
    Audit each new clip against every existing clip, on four independent axes.

    `new` and `existing` map clip id -> {sha256, path, signatures, ...}.

    Filename similarity is computed and REPORTED but never decides a status on its own: a
    renamed re-export and an unrelated clip with a similar name are indistinguishable by
    name, and only content can tell them apart.
    """
    findings: List[dict] = []
    statuses: Dict[str, List[str]] = collections.defaultdict(list)
    n = 0

    def add(kind, severity, new_id, other_id, method, detail, resolution):
        nonlocal n
        n += 1
        findings.append({"finding_id": f"FL{n:04d}", "type": kind, "severity": severity,
                         "new_clip": new_id, "compared_with": other_id,
                         "detection_method": method, "detail": detail,
                         "resolution": resolution})

    by_sha = collections.defaultdict(list)
    for cid, row in existing.items():
        if row.get("sha256"):
            by_sha[row["sha256"]].append(cid)

    for cid, row in sorted(new.items()):
        # A. byte identity
        for other in by_sha.get(row.get("sha256"), []):
            statuses[cid].append(CONTENT_DUPLICATE)
            add("BYTE_IDENTICAL", "CRITICAL", cid, other, "sha256",
                row["sha256"][:16], "refused as frozen evidence: it is the same file")
        # B. filename similarity - reported, never decisive
        for other, orow in sorted(existing.items()):
            if normalised_name(row.get("path", cid)) == normalised_name(
                    orow.get("path", other)):
                add("FILENAME_SIMILARITY", "INFO", cid, other, "normalised stem",
                    normalised_name(row.get("path", cid)),
                    "reported only. A name is not content and decides nothing here.")
        sig = row.get("signatures")
        for other, orow in sorted(existing.items()):
            osig = orow.get("signatures")
            if not sig or not osig:
                continue
            # C. pixel duplicate on deterministically sampled frames
            shared = set(sig.get("pixel", [])) & set(osig.get("pixel", []))
            if shared:
                statuses[cid].append(CONTENT_DUPLICATE)
                add("PIXEL_DUPLICATE", "CRITICAL", cid, other,
                    "sha256 of 32x32 grayscale sampled frames",
                    f"{len(shared)} identical sampled frames",
                    "refused as frozen evidence: the same frames appear in both")
            # D. perceptual similarity
            d = perceptual_distance(sig, osig)
            if d is not None and d <= near_duplicate_bits:
                statuses[cid].append(NEAR_DUPLICATE)
                add("PERCEPTUAL_NEAR_DUPLICATE", "CRITICAL", cid, other,
                    f"mean best-match dhash Hamming <= {near_duplicate_bits}", f"{d} bits",
                    "refused as frozen evidence: re-encoded or rescaled same content")
            # E. temporal overlap
            run = longest_common_run(sig, osig)
            if run >= overlap_run:
                statuses[cid].append(NEAR_DUPLICATE)
                add("TEMPORAL_OVERLAP", "CRITICAL", cid, other,
                    "longest consecutive sampled-frame run within 4 bits",
                    f"{run} consecutive frames",
                    "refused as frozen evidence: a shared subsequence is reused footage")
        # F. selection history
        if cid in contaminated_clip_ids:
            statuses[cid].append(SELECTION_CONTAMINATED)
            add("SELECTION_HISTORY", "CRITICAL", cid, "attribution lineage",
                "transitive parameter provenance", "clip is in the provenance of a "
                "parameter that reaches attribution", "refused as frozen evidence")
        if row.get("previously_observed"):
            statuses[cid].append(PREVIOUSLY_OBSERVED)
        if row.get("pre_registration_violation"):
            statuses[cid].append(REFUSED)
            add(PRE_REGISTRATION_VIOLATION, "CRITICAL", cid, "-",
                "registry timestamp vs first analytical use",
                "registered after analytical inspection", "refused as frozen evidence")
        if not sig:
            statuses[cid].append(UNVERIFIED)

    rows = {}
    for cid in sorted(new):
        s = sorted(set(statuses.get(cid, []))) or [CLEAN]
        disq = [x for x in s if x in DISQUALIFYING_AUDIT_STATUSES]
        rows[cid] = {
            "clip_id": cid,
            "audit_statuses": s,
            "frozen_eligible": not disq,
            "disqualifying": disq,
            # The two axes, kept apart on purpose.
            CLIP_DISJOINT: cid not in existing,
            SELECTION_HISTORY_INDEPENDENT: cid not in contaminated_clip_ids
            and not any(x in s for x in (CONTENT_DUPLICATE, NEAR_DUPLICATE,
                                         SELECTION_CONTAMINATED)),
            "previously_observed_disclosed": PREVIOUSLY_OBSERVED in s,
        }
    return {
        "audit_version": AUDIT_VERSION,
        "new_clips": len(new),
        "existing_clips": len(existing),
        "checks": ["byte_identity", "filename_similarity_reported_only",
                   "pixel_duplicate_sampled_frames", "perceptual_similarity",
                   "temporal_subsequence_overlap", "selection_history_graph"],
        "clips": rows,
        "findings": findings,
        "finding_counts": dict(sorted(collections.Counter(
            f["type"] for f in findings).items())),
        "frozen_eligible_clips": sorted(c for c, r in rows.items() if r["frozen_eligible"]),
        "axes_note":
            "CLIP_DISJOINT and SELECTION_HISTORY_INDEPENDENT are reported separately "
            "because they are different properties. A clip can be disjoint from every "
            "other clip and still have decided a threshold.",
    }


# ==================================================================== source sessions
def group_sessions(signatures: Dict[str, dict], bits: int = 16) -> dict:
    """
    Group clips that came out of the SAME RECORDING SESSION.

    848 files cut from a handful of recordings are not 848 independent clips. Two clips
    sharing a court, a camera position and a lighting rig share every nuisance variable a
    held-out set is supposed to vary, so the split unit has to be the session, not the
    file. Grouping is by background agreement between sampled frames, transitively closed.
    """
    ids = sorted(i for i in signatures if (signatures[i] or {}).get("background"))
    parent = {i: i for i in ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    # Single 64-bit background hash per clip, so this is O(n^2) cheap comparisons rather
    # than O(n^2 * frames^2) - at 848 clips the latter does not finish.
    bg = {i: signatures[i]["background"] for i in ids}
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if hamming(bg[a], bg[b]) <= bits:
                union(a, b)
    groups = collections.defaultdict(list)
    for i in ids:
        groups[find(i)].append(i)
    ordered = sorted(groups.values(), key=lambda g: (-len(g), g[0]))
    return {
        "session_count": len(ordered),
        "sessions": {f"session_{k + 1:03d}": sorted(v) for k, v in enumerate(ordered)},
        "clip_to_session": {c: f"session_{k + 1:03d}"
                            for k, v in enumerate(ordered) for c in v},
        "grouping_rule": f"mean best-match dhash Hamming <= {bits} between sampled "
                         f"frames, transitively closed",
        "why": "clips cut from one recording share court, camera and lighting - every "
               "nuisance variable a held-out set exists to vary. The split unit is the "
               "session, never the file.",
    }


# ==================================================================== STEP 3 content
def validate_content_role(clip_id: str, declared_role: str, evidence: dict) -> dict:
    """
    A declared role is a claim; this records what supports it.

    `evidence` carries whatever the pipeline actually observed - court validity, player
    counts, racket detections. A clip with no court and no rackets is not evidence of
    badminton whatever the folder was called.
    """
    if declared_role not in CONTENT_ROLES:
        raise FootageError(f"content role {declared_role!r} not in {CONTENT_ROLES}")
    court = float(evidence.get("court_valid_rate") or 0.0)
    rackets = int(evidence.get("racket_detections") or 0)
    players = float(evidence.get("mean_players_per_frame") or 0.0)
    supported = declared_role in BADMINTON_ROLES and (rackets > 0 and players >= 1.0)
    status = ("SUPPORTED" if supported else
              "UNSUPPORTED" if declared_role in BADMINTON_ROLES else "NOT_BADMINTON")
    return {
        "clip_id": clip_id,
        "declared_role": declared_role,
        "badminton_content_status": status,
        "counts_toward_badminton_diversity": bool(
            declared_role in BADMINTON_ROLES and supported),
        "evidence": {"court_valid_rate": round(court, 4), "racket_detections": rackets,
                     "mean_players_per_frame": round(players, 3)},
        "rule": "a NEGATIVE_CONTROL or NON_BADMINTON clip may be retained for robustness "
                "testing and NEVER counts toward badminton clip diversity, frozen "
                "diversity, or positive attribution event diversity.",
    }


# ==================================================================== STEP 7 reviewers
ANNOTATION_FIELDS = ("event_id", "reviewer_id", "reviewer_type", "timestamp",
                     "annotation_version", "packet_digest", "player_racket_label",
                     "player_letter", "contact_event_label", "contact_player_letter",
                     "abstention_reason")
ANNOTATION_VERSION = "attribution_independent_annotation/1"


class ReviewerRoster:
    """
    Who may submit a label, and whether they count toward independent agreement.

    IDENTITY, not id, is what has to be unique. `person_key` is a stable identifier for
    the human behind the account; two reviewer ids sharing one is the same person reviewing
    twice, which is self-consistency wearing a second name.
    """

    def __init__(self) -> None:
        self._rows: Dict[str, dict] = {}

    def register(self, reviewer_id: str, reviewer_type: str, person_key: str,
                 declared_at: str, note: str = "") -> dict:
        rid = str(reviewer_id)
        if not re.match(r"^[A-Za-z0-9_.-]{2,64}$", rid):
            raise FootageError(f"malformed reviewer id {reviewer_id!r}")
        if rid in self._rows:
            raise FootageError(f"reviewer {rid} is already registered")
        if reviewer_type not in REVIEWER_TYPES:
            raise FootageError(f"reviewer_type {reviewer_type!r} not in {REVIEWER_TYPES}")
        clash = [r for r in self._rows.values() if r["person_key"] == str(person_key)]
        if clash:
            raise FootageError(
                f"person_key {person_key!r} is already registered as "
                f"{clash[0]['reviewer_id']}. One person under two reviewer ids is a second "
                f"pass, not a second opinion, and counting it as agreement would report a "
                f"number nobody independently produced.")
        row = {"reviewer_id": rid, "reviewer_type": reviewer_type,
               "person_key": str(person_key), "declared_at": str(declared_at),
               "note": note}
        self._rows[rid] = row
        return row

    def __contains__(self, rid) -> bool:
        return str(rid) in self._rows

    def get(self, rid: str) -> Optional[dict]:
        return self._rows.get(str(rid))

    def independent_human_ids(self) -> List[str]:
        return sorted(r["reviewer_id"] for r in self._rows.values()
                      if r["reviewer_type"] == INDEPENDENT_HUMAN)

    def independent_human_reviewers(self) -> int:
        return len(self.independent_human_ids())

    def to_dict(self) -> dict:
        return {"registry_version": REGISTRY_VERSION,
                "reviewers": [self._rows[k] for k in sorted(self._rows)],
                "reviewer_count": len(self._rows),
                "independent_human_reviewers": self.independent_human_reviewers(),
                "by_type": dict(sorted(collections.Counter(
                    r["reviewer_type"] for r in self._rows.values()).items())),
                "rule": "only INDEPENDENT_HUMAN reviewers count toward independent "
                        "agreement. MODEL_ASSISTED annotations are retained and are never "
                        "silently counted as independent human evidence.",
                "identity_rule": "person_key is unique across reviewer ids. Two ids for "
                                 "one person is a second pass, not a second opinion."}

    @classmethod
    def from_dict(cls, doc: dict) -> "ReviewerRoster":
        r = cls()
        for row in (doc or {}).get("reviewers", []):
            r.register(row["reviewer_id"], row["reviewer_type"], row["person_key"],
                       row["declared_at"], row.get("note", ""))
        return r


def validate_label(ann: dict, known_events: Set[str], roster: ReviewerRoster,
                   already: Set[Tuple[str, str]],
                   packet_digests: Optional[Dict[str, str]] = None,
                   packet_letters: Optional[Dict[str, Sequence[str]]] = None) -> None:
    unknown = set(ann) - set(ANNOTATION_FIELDS)
    if unknown:
        raise FootageError(f"annotation carries unknown field(s) {sorted(unknown)}")
    eid = str(ann.get("event_id", ""))
    if eid not in known_events:
        raise FootageError(f"event {eid!r} is not in the packet manifest")
    rid = str(ann.get("reviewer_id", ""))
    if rid not in roster:
        raise FootageError(f"reviewer {rid!r} is not registered")
    if roster.get(rid)["reviewer_type"] != ann.get("reviewer_type"):
        raise FootageError(
            f"{rid} is registered as {roster.get(rid)['reviewer_type']} but the "
            f"annotation claims {ann.get('reviewer_type')!r}")
    if (eid, rid) in already:
        raise FootageError(f"{rid} already annotated {eid}")
    if ann.get("player_racket_label") not in PLAYER_RACKET_LABELS:
        raise FootageError(f"player_racket_label {ann.get('player_racket_label')!r} "
                           f"not in {PLAYER_RACKET_LABELS}")
    if ann.get("contact_event_label") not in CONTACT_EVENT_LABELS:
        raise FootageError(f"contact_event_label {ann.get('contact_event_label')!r} "
                           f"not in {CONTACT_EVENT_LABELS}")
    if packet_digests is not None and ann.get("packet_digest") != packet_digests.get(eid):
        raise FootageError(
            f"packet_digest for {eid} does not match the packet the reviewer was shown; "
            f"the label describes different material from the one on file")
    needs_letter = ann.get("player_racket_label") in (PR_SAME_PLAYER, PR_DIFFERENT_PLAYER)
    if needs_letter and not ann.get("player_letter"):
        raise FootageError("a named player label carries no player_letter")
    if not needs_letter and ann.get("player_letter"):
        raise FootageError("player_letter is set but the label names no player")
    allowed = (packet_letters or {}).get(eid)
    for key in ("player_letter", "contact_player_letter"):
        v = ann.get(key)
        if v and allowed is not None and v not in allowed:
            raise FootageError(f"{key}={v!r} is not shown in packet {eid}")
    unsettled = (ann.get("player_racket_label") in UNSETTLED_PR
                 or ann.get("contact_event_label") in UNSETTLED_CE)
    if unsettled and not str(ann.get("abstention_reason") or "").strip():
        raise FootageError("an abstention must say why: an unexplained AMBIGUOUS is "
                           "indistinguishable from an unreviewed packet")


# ==================================================================== STEP 8 agreement
def _agreement_block(a: List[str], b: List[str], classes: Sequence[str]) -> dict:
    n = len(a)
    if n == 0:
        return {"n": 0, "raw_agreement": None, "statistic": NOT_MEASURED,
                "reason": "no shared events"}
    matrix = {c: {d: 0 for d in classes} for c in classes}
    for x, y in zip(a, b):
        matrix.setdefault(x, {}).setdefault(y, 0)
        matrix[x][y] += 1
    obs = sum(1 for x, y in zip(a, b) if x == y) / n
    pa, pb = collections.Counter(a), collections.Counter(b)
    exp = sum((pa.get(c, 0) / n) * (pb.get(c, 0) / n) for c in classes)
    # Chance correction is only meaningful when chance agreement is not itself ~1. With a
    # single dominant class kappa is undefined or wildly unstable, and quoting it would be
    # more misleading than quoting nothing.
    if abs(1.0 - exp) < 1e-9:
        stat, value, why = NOT_MEASURED, None, (
            "every item falls in one class, so expected agreement is 1 and no "
            "chance-corrected statistic is defined")
    elif exp > 0.9:
        stat, value, why = NOT_MEASURED, None, (
            f"expected agreement by chance is {exp:.3f}; kappa is unstable at this "
            f"prevalence and would misrepresent the evidence")
    else:
        stat, value, why = "cohens_kappa", round((obs - exp) / (1.0 - exp), 4), ""
    per_class = {}
    for c in classes:
        both = sum(1 for x, y in zip(a, b) if x == c and y == c)
        either = sum(1 for x, y in zip(a, b) if x == c or y == c)
        per_class[c] = {"both": both, "either": either,
                        "jaccard": round(both / either, 4) if either else None}
    return {"n": n, "raw_agreement": round(obs, 4), "expected_by_chance": round(exp, 4),
            "statistic": stat, "value": value, "statistic_note": why,
            "confusion_matrix": matrix, "per_class": per_class}


def agreement(labels: Sequence[dict], roster: ReviewerRoster) -> dict:
    """
    Event-level agreement between the first two INDEPENDENT_HUMAN reviewers.

    Packets are never bootstrapped and frames are never counted: several packets from one
    incident are one opinion about one thing.
    """
    humans = roster.independent_human_ids()
    present = [h for h in humans
               if any(l["reviewer_id"] == h for l in labels)]
    base = {"agreement_version": AUDIT_VERSION,
            "independent_human_reviewers": len(humans),
            "independent_humans_with_labels": present,
            "unit": "PHYSICAL EVENT",
            "unit_note": "agreement is computed once per event. Packets and frames from "
                         "one incident are one opinion, not several."}
    if len(present) < 2:
        return {**base, "INTER_REVIEWER_AGREEMENT": NOT_MEASURED,
                "structural_reason":
                    f"{len(present)} independent human reviewer(s) submitted labels. "
                    f"Agreement between fewer than two independent reviewers is not a "
                    f"quantity, and a second pass by one reviewer is self-consistency "
                    f"under another name.",
                "per_dimension": None}
    A, B = present[0], present[1]
    ra = {l["event_id"]: l for l in labels if l["reviewer_id"] == A}
    rb = {l["event_id"]: l for l in labels if l["reviewer_id"] == B}
    shared = sorted(set(ra) & set(rb))
    out = {}
    for field, classes in (("player_racket_label", PLAYER_RACKET_LABELS),
                           ("contact_event_label", CONTACT_EVENT_LABELS)):
        out[field] = _agreement_block([ra[e][field] for e in shared],
                                      [rb[e][field] for e in shared], classes)
    unsettled = sum(1 for e in shared
                    if ra[e]["player_racket_label"] in UNSETTLED_PR
                    or rb[e]["player_racket_label"] in UNSETTLED_PR)
    return {**base, "INTER_REVIEWER_AGREEMENT": "MEASURED",
            "reviewer_a": A, "reviewer_b": B, "shared_events": len(shared),
            "per_dimension": out,
            "ambiguous_or_unavailable_rate": (round(unsettled / len(shared), 4)
                                              if shared else None)}


# ==================================================================== STEP 9 adjudication
ADJ_CONSENSUS = "CONSENSUS"
ADJ_ADJUDICATED = "ADJUDICATED"
ADJ_AMBIGUOUS = "AMBIGUOUS"
ADJ_UNRESOLVED = "UNRESOLVED"
ADJUDICATION_OUTCOMES = (ADJ_CONSENSUS, ADJ_ADJUDICATED, ADJ_AMBIGUOUS, ADJ_UNRESOLVED)
SETTLED_OUTCOMES = (ADJ_CONSENSUS, ADJ_ADJUDICATED)


def adjudicate(labels: Sequence[dict], roster: ReviewerRoster,
               adjudicator_id: str) -> dict:
    """
    Never overwrites a reviewer label. Emits a parallel record per event.

    An event that no two reviewers settled is UNRESOLVED and carries no final label, so
    nothing downstream can read its absence as a negative.
    """
    by_event: Dict[str, List[dict]] = collections.defaultdict(list)
    for l in labels:
        by_event[l["event_id"]].append(l)
    rows = []
    for eid in sorted(by_event):
        anns = by_event[eid]
        humans = [a for a in anns if a["reviewer_type"] == INDEPENDENT_HUMAN]
        keys = {(a["player_racket_label"], a.get("player_letter"),
                 a["contact_event_label"]) for a in humans}
        unsettled = any(a["player_racket_label"] in UNSETTLED_PR
                        or a["contact_event_label"] in UNSETTLED_CE for a in humans)
        if len(humans) >= 2 and len(keys) == 1 and not unsettled:
            outcome, final = ADJ_CONSENSUS, dict(humans[0])
        elif len(humans) >= 2 and unsettled:
            outcome, final = ADJ_AMBIGUOUS, None
        elif len(humans) >= 2:
            outcome, final = ADJ_UNRESOLVED, None
        else:
            outcome, final = ADJ_UNRESOLVED, None
        rows.append({
            "event_id": eid, "outcome": outcome,
            "adjudicator": adjudicator_id,
            "reason": {
                ADJ_CONSENSUS: "two or more independent humans gave identical settled "
                               "labels",
                ADJ_AMBIGUOUS: "at least one independent human abstained; the abstention "
                               "is preserved rather than forced into an identity",
                ADJ_UNRESOLVED: (
                    "fewer than two independent human reviewers, or they disagree and no "
                    "independent adjudicator has ruled. The event enters neither class."),
            }[outcome],
            "reviewer_labels": [dict(a) for a in anns],
            "independent_human_labels": len(humans),
            "final_label": ({"player_racket_label": final["player_racket_label"],
                             "player_letter": final.get("player_letter"),
                             "contact_event_label": final["contact_event_label"],
                             "contact_player_letter": final.get("contact_player_letter")}
                            if final else None),
            "raw_labels_unmodified": True,
        })
    counts = collections.Counter(r["outcome"] for r in rows)
    return {"adjudication_version": ANNOTATION_VERSION,
            "adjudicator": adjudicator_id,
            "events": len(rows), "outcome_counts": dict(sorted(counts.items())),
            "settled": sum(counts.get(o, 0) for o in SETTLED_OUTCOMES),
            "adjudications": rows,
            "rule": "reviewer labels are immutable and are embedded here, so the original "
                    "disagreement stays recoverable from the adjudication alone. "
                    "UNRESOLVED and AMBIGUOUS events are excluded from every accuracy "
                    "numerator AND denominator.",
            "labels_digest": canonical_digest(sorted(
                labels, key=lambda l: (l["event_id"], l["reviewer_id"])))}


# ==================================================================== STEP 12 adequacy
def sample_adequacy(events_per_clip: Dict[str, int], positives_per_clip: Dict[str, int],
                    multi_player_events: int, ambiguity_events: int,
                    thresholds: Dict[str, Optional[int]]) -> dict:
    """
    Structural adequacy. Every threshold arrives from outside; none is derived here.

    A null threshold is not a pass and not a fail - it is an unanswered question, and it
    makes the whole check `NOT_APPROVED` so promotion refuses rather than proceeds.
    """
    clips = sorted(events_per_clip)
    meaningful = [c for c in clips
                  if events_per_clip[c] >= (thresholds.get("min_events_per_clip") or 1)]
    total_pos = sum(positives_per_clip.values())
    dominance = (max(positives_per_clip.values()) / total_pos) if total_pos else None
    checks = [
        ("minimum_meaningful_frozen_clips", thresholds.get("min_meaningful_clips"),
         len(meaningful)),
        ("minimum_events_per_meaningful_clip", thresholds.get("min_events_per_clip"),
         min(events_per_clip.values()) if events_per_clip else 0),
        ("no_single_clip_dominates_positives", thresholds.get("max_positive_share"),
         dominance),
        ("multi_player_events", thresholds.get("min_multi_player_events"),
         multi_player_events),
        ("ambiguity_events", thresholds.get("min_ambiguity_events"), ambiguity_events),
    ]
    rows, unapproved, failed = [], [], []
    for name, threshold, measured in checks:
        if threshold is None:
            state, authority = NOT_MEASURED, NOT_APPROVED
            unapproved.append(name)
        else:
            ok = (measured is not None
                  and (measured <= threshold if name == "no_single_clip_dominates_positives"
                       else measured >= threshold))
            state, authority = ("PASS" if ok else "FAIL"), "APPROVED"
            if not ok:
                failed.append(name)
        rows.append({"check": name, "threshold": threshold, "measured": measured,
                     "result": state, "threshold_authority": authority})
    return {"checks": rows, "unapproved_thresholds": unapproved,
            "failed": failed,
            "SAMPLE_ADEQUACY": ("NOT_APPROVED" if unapproved else
                                "FAIL" if failed else "PASS"),
            "rule": "thresholds must come from an approved product requirement, a "
                    "documented evaluation standard, or an explicitly approved policy. A "
                    "threshold derived from the measured result would guarantee a pass."}


# ==================================================================== STEP 13 policy lock
def build_policy(dimensions: Dict[str, dict], lineage: dict,
                 approved_by: Optional[str], locked_at: Optional[str]) -> dict:
    """
    Lock the promotion policy, or refuse and name every missing authority.

    The lock binds the policy to the code, config, checkpoints, split and schema it was
    written against, so a later change to any of them invalidates the frozen run. There is
    no override flag in this function and no parameter that could become one.
    """
    rows, problems = {}, []
    for dim in POLICY_DIMENSIONS:
        row = dict(dimensions.get(dim) or {})
        for f in DIMENSION_FIELDS:
            row.setdefault(f, None)
        if row["threshold"] is None:
            problems.append(f"{dim}: threshold is null")
        if row["threshold_authority"] not in APPROVED_AUTHORITIES:
            problems.append(f"{dim}: threshold_authority "
                            f"{row['threshold_authority']!r} is not approved")
        for f in ("definition", "unit", "numerator", "denominator", "positive_class",
                  "ambiguous_handling", "unavailable_handling"):
            if not row.get(f):
                problems.append(f"{dim}: {f} is undefined")
        rows[dim] = row
    state = "LOCKED" if not problems else "REFUSED_NOT_LOCKED"
    doc = {
        "policy_version": LOCK_VERSION,
        "PROMOTION_POLICY": state,
        "locked_at": locked_at if state == "LOCKED" else None,
        "approved_by": approved_by if state == "LOCKED" else None,
        "required_dimensions": list(POLICY_DIMENSIONS),
        "dimensions": rows,
        "unmet": problems,
        "valid_threshold_authorities": list(APPROVED_AUTHORITIES),
        "lineage": dict(lineage),
        "no_override_flag": "there is no parameter to this function that bypasses a "
                            "missing authority, and none may be added.",
        "invalidation_rule":
            "any change to attribution parameters, thresholds, checkpoints, evaluation "
            "definitions, split membership or the annotation schema invalidates a frozen "
            "run made under this lock.",
    }
    doc["policy_digest"] = canonical_digest(
        {k: doc[k] for k in ("dimensions", "required_dimensions", "lineage")})
    return doc


def verify_lock(policy: dict, lineage_now: dict) -> dict:
    """
    Compare every locked input against the world as it is now.

    NO LOCK IS NOT A BROKEN LOCK. Without this distinction an unlocked policy reports
    every input as "moved", which reads as `checkpoint hashes changed` when nothing has
    changed at all - a false alarm that would send somebody hunting a mutation that never
    happened. The two states are reported separately and only the second is a mutation.
    """
    state = policy.get("PROMOTION_POLICY")
    locked = policy.get("lineage") or {}
    if state != "LOCKED":
        return {"locked_lineage": locked, "current_lineage": lineage_now,
                "moved_inputs": [], "lock_intact": False,
                "lock_state": "NO_LOCK_TO_VERIFY",
                "policy_state": state,
                "why": "the policy is not locked, so there is nothing to compare against. "
                       "This is NOT evidence that any input moved - it is the absence of a "
                       "baseline. Nothing may be inferred from it about the config or the "
                       "checkpoints."}
    moved = sorted(k for k in set(locked) | set(lineage_now)
                   if locked.get(k) != lineage_now.get(k))
    return {"locked_lineage": locked, "current_lineage": lineage_now,
            "moved_inputs": moved, "lock_intact": not moved,
            "lock_state": "INTACT" if not moved else "INPUTS_MOVED",
            "policy_state": state,
            "why": "a frozen result describes the system it was produced by. If any "
                   "locked input moved, the result no longer describes anything that "
                   "exists."}


# ==================================================================== STEP 14 guard
class DualFrozenLedger:
    """
    Single-look budget across two independent logs.

    The effective count is **max(log_A, log_B)**, never an average and never the minimum:
    if one log says the budget was spent, it was spent, and the other log being cleaner is
    the suspicious half. Any disagreement is a FROZEN_INTEGRITY_FAILURE in its own right.
    """

    def __init__(self, log_a: str, log_b: str) -> None:
        self.a, self.b = log_a, log_b

    @staticmethod
    def _blank() -> dict:
        return {"log_version": LEDGER_VERSION, "opened": 0, "history": [], "refusals": [],
                "append_only": True}

    def _load(self, p: str) -> dict:
        return read_json(p) or self._blank()

    def integrity(self) -> dict:
        A, B = self._load(self.a), self._load(self.b)
        oa, ob = int(A.get("opened", 0)), int(B.get("opened", 0))
        agree = (oa == ob
                 and canonical_digest(A.get("history")) == canonical_digest(B.get("history")))
        return {"log_a_opened": oa, "log_b_opened": ob,
                "effective_access_count": max(oa, ob),
                "logs_agree": agree,
                "FROZEN_INTEGRITY": "PASS" if agree else "FROZEN_INTEGRITY_FAILURE",
                "rule": "effective count is max(log_A, log_B). If one log records a look, "
                        "the look happened."}

    def access_count(self) -> int:
        return self.integrity()["effective_access_count"]

    def record_refusal(self, evaluation_id: str, failed: Sequence[str]) -> dict:
        for p in (self.a, self.b):
            d = self._load(p)
            d["refusals"].append({"at_local_time": now_local(),
                                  "evaluation_id": evaluation_id, "action": "REFUSED",
                                  "failed_checks": list(failed),
                                  "access_count_before": int(d.get("opened", 0)),
                                  "access_count_after": int(d.get("opened", 0))})
            write_json(p, d)
        return self.integrity()

    def open_once(self, evaluation_id: str, digests: dict) -> dict:
        info = self.integrity()
        if info["FROZEN_INTEGRITY"] != "PASS":
            raise FrozenIntegrityFailure(
                f"the two access logs disagree ({info['log_a_opened']} vs "
                f"{info['log_b_opened']}). That is the finding, not a condition to retry "
                f"through.")
        if info["effective_access_count"] >= 1:
            raise FrozenIntegrityFailure(
                "the frozen evaluation has already been opened. There is no retry, no "
                "force and no reset: a second look after seeing the first is selection on "
                "the frozen set.")
        for p in (self.a, self.b):
            d = self._load(p)
            d["opened"] = int(d.get("opened", 0)) + 1
            d["history"].append({"at_local_time": now_local(),
                                 "evaluation_id": evaluation_id, "digests": dict(digests)})
            write_json(p, d)
        return self.integrity()


FROZEN_PRECONDITIONS = (
    "split is valid",
    "policy is locked",
    "provenance audit passes",
    "reviewer requirements pass",
    "leakage audit passes",
    "config digest unchanged",
    "checkpoint hashes unchanged",
    "frozen clips free of selection history",
    "frozen access budget unspent",
)


def frozen_preconditions(state: Dict[str, bool]) -> dict:
    failed = [k for k in FROZEN_PRECONDITIONS if not state.get(k)]
    return {"preconditions": {k: bool(state.get(k)) for k in FROZEN_PRECONDITIONS},
            "failed": failed,
            "may_open": not failed,
            "note": "a refused evaluation consumes nothing. The budget is spent only by "
                    "an evaluation that actually scores the frozen split."}


# ==================================================================== STEP 17 decision
def decide(gates: dict, metrics: Optional[dict], policy: dict,
           adequacy: dict, integrity: dict) -> dict:
    """
    Deterministic. Reads locked evidence, tunes nothing, and returns one of three states.

    REFUSED       evaluation could not validly occur
    NOT_PROMOTED  it occurred and failed the locked criteria
    PROMOTED      it occurred and cleared every one of them
    """
    blocking = [k for k, v in gates.items() if not v]
    if blocking:
        return {"decision_version": DECISION_VERSION, "DECISION": DECISION_REFUSED,
                "reason": REFUSED_INSUFFICIENT_INDEPENDENT_EVIDENCE,
                "failed_gates": blocking, "criteria": [],
                "why": "evaluation could not validly occur, so there is no result to "
                       "promote or reject."}
    if policy.get("PROMOTION_POLICY") != "LOCKED":
        return {"decision_version": DECISION_VERSION, "DECISION": DECISION_REFUSED,
                "reason": "PROMOTION_POLICY_NOT_LOCKED", "failed_gates": ["policy lock"],
                "criteria": []}
    if integrity.get("FROZEN_INTEGRITY") != "PASS":
        return {"decision_version": DECISION_VERSION, "DECISION": DECISION_REFUSED,
                "reason": "FROZEN_INTEGRITY_FAILURE", "failed_gates": ["frozen integrity"],
                "criteria": []}
    if adequacy.get("SAMPLE_ADEQUACY") == "NOT_APPROVED":
        return {"decision_version": DECISION_VERSION, "DECISION": DECISION_REFUSED,
                "reason": "SAMPLE_ADEQUACY_THRESHOLDS_NOT_APPROVED",
                "failed_gates": ["sample adequacy authority"], "criteria": []}
    criteria = []
    for dim, row in sorted((policy.get("dimensions") or {}).items()):
        measured = (metrics or {}).get(dim)
        threshold = row.get("threshold")
        if measured is None:
            criteria.append({"dimension": dim, "measured": None, "threshold": threshold,
                             "result": NOT_MEASURED})
            continue
        # Rate dimensions where LOWER is better. Naming them explicitly rather than
        # inferring from the dimension's name: getting this wrong would silently promote a
        # system for being maximally wrong.
        higher_is_better = dim not in ("WRONG_PLAYER_RATE", "AMBIGUITY_RATE",
                                       "FALSE_ATTRIBUTION_RATE")
        ok = measured >= threshold if higher_is_better else measured <= threshold
        criteria.append({"dimension": dim, "measured": measured, "threshold": threshold,
                         "direction": "min" if higher_is_better else "max",
                         "result": "PASS" if ok else "FAIL"})
    unmeasured = [c["dimension"] for c in criteria if c["result"] == NOT_MEASURED]
    failed = [c["dimension"] for c in criteria if c["result"] == "FAIL"]
    if unmeasured:
        return {"decision_version": DECISION_VERSION, "DECISION": DECISION_REFUSED,
                "reason": "REQUIRED_DIMENSION_NOT_MEASURED",
                "failed_gates": unmeasured, "criteria": criteria}
    if failed:
        return {"decision_version": DECISION_VERSION, "DECISION": NOT_PROMOTED,
                "reason": "LOCKED_CRITERIA_NOT_MET", "failed_gates": failed,
                "criteria": criteria}
    if adequacy.get("SAMPLE_ADEQUACY") != "PASS":
        return {"decision_version": DECISION_VERSION, "DECISION": NOT_PROMOTED,
                "reason": "SAMPLE_ADEQUACY_FAILED",
                "failed_gates": adequacy.get("failed", []), "criteria": criteria}
    return {"decision_version": DECISION_VERSION, "DECISION": PROMOTED,
            "reason": "every locked criterion met on a valid frozen evaluation",
            "failed_gates": [], "criteria": criteria}
