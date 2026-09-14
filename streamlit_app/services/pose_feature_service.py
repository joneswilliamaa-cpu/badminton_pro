"""
Phase 13 - what the EXISTING keypoint dataset and pose model give the stroke pipeline.

This module audits and plans. It trains nothing, labels nothing, and approves nothing.

THREE THINGS THIS MODULE REFUSES TO DO, AND WHY
    1. It never maps a keypoint-dataset class onto a target stroke. The corpus annotates
       its own task with its own seven words; four of the seven target strokes have no
       counterpart in it at all, and the three that share a spelling were defined by a
       different annotator for a different purpose. A shared spelling is not a shared
       definition, so `label_mapping()` reports NO_AUTHORITATIVE_MAPPING and stops.
    2. It never widens the production stroke feature schema. That schema is versioned and
       frozen; pose features get their OWN version, and the combined representation gets a
       third version naming both parents. Appending to the production schema in place
       would silently invalidate every artefact that cites it by name.
    3. It never overrides the pose quality gate. `pose_quality` already decided, on
       measured evidence, which pose-derived feature families are trustworthy at each
       quality level. A feature this module would like to have does not become computable
       because this module wants it.

WHY SO MANY INTERESTING FEATURES ARE RESTRICTED
    The gate restricts six families at EVERY quality level, and three of them are exactly
    the ones a stroke classifier would most want: wrist trajectory, racket-hand identity,
    and forehand/backhand. The reason is measured, not cautious: 11.4% of validated poses
    have the whole person's left and right sides exchanged, and pose confidence cannot
    see it happening (mean confidence of mirrored persons 0.8834 against 0.8951 for the
    rest). A "racket arm" feature built on that is a coin flip wearing a measurement's
    clothes, and it would be wrong in a way that correlates with nothing observable.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.components import pose_quality as PQ                        # noqa: E402
from streamlit_app.services import player_display_service as PDS     # noqa: E402
from streamlit_app.services import shot_event_service as SE          # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS  # noqa: E402

SERVICE_VERSION = "pose_feature_service/1"

# ==================================================================== schema versions
# The pose layer is versioned SEPARATELY from production. Phase 7 §7 of the brief is the
# rule; the reason is that `stroke_feature_schema/1` is cited by name in the freeze
# manifest, the split manifest and every dataset artefact, and a schema that gains
# members without gaining a version makes all of those quietly ambiguous.
POSE_FEATURE_SCHEMA_VERSION = "pose_feature_schema/1"
COMBINED_REPRESENTATION_VERSION = "experimental_stroke_pose_representation/1"

# The base schema version and width are READ from the production service at call time.
# Neither is written down here: a copy is a second source of truth that can drift.
BASE_SCHEMA_SOURCE = "stroke_training_set_service.feature_schema(), read at call time"

# ==================================================================== evidence states
AVAILABLE = "AVAILABLE"
PARTIAL = "PARTIAL"
UNAVAILABLE = "UNAVAILABLE"
NOT_VALIDATED = "NOT_VALIDATED"
NOT_APPLICABLE = "NOT_APPLICABLE"
COVERAGE_STATES = (AVAILABLE, PARTIAL, UNAVAILABLE, NOT_VALIDATED, NOT_APPLICABLE)

# A state is never a number, and a number is never invented to stand in for a state.
NO_ZERO_FALLBACK = (
    "An unavailable quantity is reported with its state, never with 0. Zero is a "
    "measurement that happens to be small; UNAVAILABLE is the absence of one, and a "
    "reader who cannot tell them apart will average them together.")

# ==================================================================== computability
COMPUTABLE = "COMPUTABLE"
RESTRICTED_BY_POSE_GATE = "RESTRICTED_BY_POSE_GATE"
COMPUTABILITY_STATES = (COMPUTABLE, RESTRICTED_BY_POSE_GATE)

# ==================================================================== target taxonomy
# Read from the project's own declaration, never retyped. `_declared_targets` falls back
# to the literal seven only if the file is unreadable, and says so in the payload.
TARGET_STROKES = ("CLEAR", "DROP", "SMASH", "DRIVE", "LIFT", "NET_SHOT", "DEFENCE")
DEFINITION_PATH = os.path.join(ROOT, "STROKE_DEFINITION_APPROVAL.json")

# ==================================================================== dataset location
DATASET_NAME = "Badminton-Pose-Estimation-Keypoints"
DATASET_DIR = "Badminton-Pose-Estimation-Keypoints.v1-badminton-pose.coco"
RAW_ROOT = os.path.join(ROOT, "dataset", DATASET_DIR)
CLEAN_ROOT = os.path.join(ROOT, "dataset_clean", DATASET_DIR)

# ==================================================================== model provenance
CONFIG_PATH = os.path.join(ROOT, "config", "unified_pipeline.yaml")

# The one place a keypoint-dataset class name appears. It is held as DATA about another
# annotator's task - deliberately not as a label vocabulary this project publishes, so it
# can never be mistaken for a stroke taxonomy or picked up as one.
KEYPOINT_CORPUS_ANNOTATION_CLASSES = (
    "BackHand", "ForeHand", "Lift", "NetShot", "ReadyPosition", "Service", "Smash")

NO_AUTHORITATIVE_MAPPING = "NO_AUTHORITATIVE_MAPPING"
MAPPING_REFUSED = (
    "No approved mapping exists from this corpus's annotation classes to the project's "
    "stroke taxonomy, so none is applied. A shared spelling is not a shared definition: "
    "the corpus labels a POSTURE visible in one still frame, while a stroke label "
    "describes where the shuttle was sent, which no single frame can show.")


# ==================================================================== small helpers
def _read_json(path: str) -> Optional[dict]:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:                                            # noqa: BLE001
        return None


def _sha256(path: str, chunk: int = 1 << 20) -> Optional[str]:
    """Digest of a file on disk, or None when there is no file to digest."""
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(chunk), b""):
                h.update(block)
        return h.hexdigest()
    except Exception:                                            # noqa: BLE001
        return None


def declared_targets() -> Dict[str, Any]:
    """The seven target strokes, read from the project's own declaration."""
    doc = _read_json(DEFINITION_PATH)
    rows = (doc or {}).get("labels") or []
    labels = tuple(r.get("label") for r in rows if r.get("label"))
    if labels:
        return {"labels": labels, "source": "STROKE_DEFINITION_APPROVAL.json",
                "approval_status": {r["label"]: r.get("approval_status") for r in rows}}
    return {"labels": TARGET_STROKES, "source": "module constant (declaration unreadable)",
            "approval_status": {name: None for name in TARGET_STROKES}}


# ==================================================================== 1. the dataset
def dataset_audit(root: Optional[str] = None) -> Dict[str, Any]:
    """
    What the keypoint corpus IS, recomputed from the corpus rather than from its README.

    Delegates the heavy verification to `src.eval.pose_dataset.audit`, which already
    re-derives the keypoint order, recounts every split and decides near-duplicates by
    pixel comparison. Re-implementing that here would produce a second answer to a
    question that already has one.
    """
    from src.eval import pose_dataset as PD

    use = root or PD.ROOT
    audit = PD.audit(use, check_images=False)
    raw = _raw_declaration()

    return {
        "service_version": SERVICE_VERSION,
        "dataset_name": DATASET_NAME,
        "dataset_version": raw.get("version"),
        "dataset_paths": {
            "as_downloaded": os.path.relpath(RAW_ROOT, ROOT),
            "remediated": os.path.relpath(CLEAN_ROOT, ROOT),
            "the_one_the_code_uses": os.path.relpath(use, ROOT),
        },
        "source": raw.get("source"),
        "license": raw.get("license"),
        "exported": raw.get("exported"),
        "annotation_format": "COCO keypoints (person keypoints, one category per class)",
        "annotations_are": "IMAGE_LEVEL",
        "annotations_are_note": (
            "Each annotation is one person in one still frame. The corpus carries no "
            "frame ordering, no timestamps and no clip-internal index, so it supports no "
            "temporal feature at all. The frames came from video, but the export did not "
            "preserve time."),
        "keypoint_count": audit["keypoint_order"].get("order") and
                          len(audit["keypoint_order"]["order"]),
        "keypoint_names": tuple(audit["keypoint_order"].get("order") or ()),
        "keypoint_order_matches_coco17": audit["keypoint_order"].get(
            "matches_canonical_coco17"),
        "annotation_classes": KEYPOINT_CORPUS_ANNOTATION_CLASSES,
        "annotation_classes_are_not_stroke_labels": MAPPING_REFUSED,
        "totals": audit["totals"],
        "per_split": audit["per_split"],
        "split_separation": audit["split_separation"],
        "visibility_flags": audit["visibility_flags"],
        "exact_duplicates": audit["exact_duplicates"],
        "near_duplicates": {k: v for k, v in audit["near_duplicates"].items()
                            if k != "pairs"},
        "annotation_problems": audit["annotation_problems"],
        "usable_for_evaluation": audit["usable_for_evaluation"],
        "blocking": audit["blocking"],
        "raw_export_defects": _raw_defects(),
    }


def _raw_declaration() -> Dict[str, Any]:
    """Provenance as the export itself states it."""
    train = _read_json(os.path.join(RAW_ROOT, "train", "_annotations.coco.json")) or {}
    info = train.get("info") or {}
    lic = (train.get("licenses") or [{}])[0]
    readme = ""
    try:
        with open(os.path.join(RAW_ROOT, "README.dataset.txt"), encoding="utf-8") as fh:
            readme = fh.read()
    except Exception:                                            # noqa: BLE001
        pass
    url = ""
    for line in readme.splitlines():
        if line.startswith("http"):
            url = line.strip()
            break
    return {
        "version": str(info.get("version") or "") or None,
        "exported": info.get("date_created"),
        "source": url or info.get("url"),
        "license": lic.get("name"),
        "license_url": lic.get("url"),
        "declared_description": info.get("description"),
    }


def _raw_defects() -> Dict[str, Any]:
    """
    The two defects in the AS-DOWNLOADED export, and the state of each in the copy the
    code actually reads. Both are recomputed here rather than recalled.
    """
    orders, per_class = set(), {}
    for split in ("train", "valid", "test"):
        doc = _read_json(os.path.join(RAW_ROOT, split, "_annotations.coco.json")) or {}
        for cat in doc.get("categories") or []:
            if cat.get("keypoints"):
                orders.add(tuple(cat["keypoints"]))
                per_class[cat["name"]] = tuple(cat["keypoints"])
    disagreeing = []
    if per_class:
        width = len(next(iter(per_class.values())))
        disagreeing = [i for i in range(width)
                       if len({v[i] for v in per_class.values()}) > 1]

    clean_orders = set()
    for split in ("train", "valid", "test"):
        doc = _read_json(os.path.join(CLEAN_ROOT, split, "_annotations.coco.json")) or {}
        for cat in doc.get("categories") or []:
            if cat.get("keypoints"):
                clean_orders.add(tuple(cat["keypoints"]))

    return {
        "per_class_keypoint_permutation": {
            "distinct_orders_in_raw_export": len(orders),
            "classes": len(per_class),
            "indices_where_classes_disagree": disagreeing,
            "shared_name_set": len({frozenset(v) for v in per_class.values()}) == 1,
            "why_it_matters": (
                "Every class permutes the same seventeen names differently, so index 0 "
                "is a shoulder for one class and an eye for another. A loader that "
                "assumes one fixed COCO order silently scrambles joints - and because "
                "the permutation is a FUNCTION OF THE CLASS, a model could read the "
                "class off the joint order instead of off the posture."),
            "distinct_orders_in_remediated_copy": len(clean_orders),
            "state_in_the_copy_the_code_reads": (
                "REPAIRED" if len(clean_orders) == 1 else "STILL PRESENT"),
        },
        "split_leakage": {
            "why_it_matters": (
                "The frames are consecutive video frames, so two frames of one rally are "
                "nearly the same picture. Splitting them at random puts a near-copy of "
                "almost every test frame into training."),
            "measured_in_raw_export": _clip_span(RAW_ROOT),
            "measured_in_remediated_copy": _clip_span(CLEAN_ROOT),
        },
    }


def _clip_span(base: str) -> Dict[str, Any]:
    """
    How many source clips have frames in more than one split.

    BOTH copies are grouped by the SAME authority - the remediated copy's `groups.json`,
    which maps all 4,157 filenames and is the only record of which frames came from which
    video. The raw export ships no grouping of its own, and `clip_of`'s filename fallback
    keeps the frame number, so each frame becomes its own "clip" and the leak measures as
    17% instead of 85%. Comparing two copies under two different groupings would compare
    nothing.
    """
    from src.eval import pose_dataset as PD

    doc = _read_json(os.path.join(CLEAN_ROOT, "groups.json")) or {}
    groups = doc.get("group_of_image") or {}
    where: Dict[str, set] = {}
    for split in ("train", "valid", "test"):
        d = _read_json(os.path.join(base, split, "_annotations.coco.json")) or {}
        for im in d.get("images") or []:
            clip = PD.clip_of(im["file_name"], groups)
            where.setdefault(clip, set()).add(split)
    spanning = sum(1 for v in where.values() if len(v) > 1)
    return {"source_clips": len(where), "clips_spanning_more_than_one_split": spanning,
            "share": round(spanning / len(where), 4) if where else None}


# ==================================================================== 2. the model
def checkpoint_provenance(config_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Whether a keypoint model exists, and on what evidence.

    The distinction this function exists to preserve: a model being PRESENT and a model
    being OURS are different facts. This project trained detectors for person, racket and
    shuttle; it did not train a pose model. The pose weights are a third-party checkpoint
    pinned by revision, and the digest below is recomputed from the file on disk and
    compared against the pin rather than copied from it.
    """
    cfg = _pose_config(config_path)
    repo = cfg.get("model")
    revision = cfg.get("revision")
    declared = cfg.get("declared_sha256")

    path = _weights_path(repo, revision)
    actual = _sha256(path) if path else None

    trained_here = _project_training_runs()

    return {
        "service_version": SERVICE_VERSION,
        "existing_keypoint_model": bool(path and actual),
        "model_is_project_trained": False,
        "model_origin": "THIRD_PARTY_PRETRAINED",
        "checkpoint_path": os.path.relpath(path, ROOT) if path and path.startswith(ROOT)
                           else path,
        "model_architecture": "ViTPose (VitPoseForPoseEstimation), base-simple variant",
        "model_repo": repo,
        "revision": revision,
        "training_dataset": "MS COCO keypoints, upstream. NOT this badminton corpus.",
        "training_dataset_evidence": (
            "No training run in this repository targets the keypoint corpus. The five "
            "runs under runs/ are single-class object detectors."),
        "project_training_runs": trained_here,
        "dataset_version": _raw_declaration().get("version"),
        "keypoint_schema": {
            "format": "COCO17",
            "count": 17,
            "source": "the processor/model declaration, read at load time",
        },
        "checkpoint_digest": actual,
        "declared_digest": declared,
        "digest_matches_pin": (actual is not None and declared is not None
                               and actual == declared),
        "enabled_in_production": cfg.get("enabled"),
        "quality_gate_enabled": cfg.get("quality_gate_enabled"),
        "what_this_model_does_not_do": (
            "It locates seventeen joints. It does not classify a stroke, and its output "
            "is never a label."),
    }


def _pose_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    """
    The pose block of the pipeline config, parsed without a YAML dependency.

    The repository declares no dependency manifest, so this reads the few scalars it
    needs by hand rather than importing a parser that may not be installed.
    """
    path = config_path or CONFIG_PATH
    out: Dict[str, Any] = {"model": None, "revision": None, "enabled": None,
                           "declared_sha256": None, "quality_gate_enabled": None}
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.readlines()
    except Exception:                                            # noqa: BLE001
        return out

    inside = False
    indent_of_block = None
    for i, raw in enumerate(lines):
        stripped = raw.strip()
        if raw.startswith("pose:"):
            inside, indent_of_block = True, 0
            continue
        if inside and raw and not raw[0].isspace() and not stripped.startswith("#"):
            break                                                # left the pose block
        if not inside:
            continue
        if stripped.startswith("#"):
            # the pinned digest lives in a comment beside the revision
            token = stripped.lstrip("# ").strip()
            if len(token) == 64 and all(c in "0123456789abcdef" for c in token):
                out["declared_sha256"] = token
            continue
        for key in ("model", "revision"):
            if stripped.startswith(f"{key}:") and out[key] is None:
                out[key] = stripped.split(":", 1)[1].strip() or None
        if stripped.startswith("enabled:") and out["enabled"] is None:
            out["enabled"] = stripped.split(":", 1)[1].strip() == "true"
        elif stripped.startswith("enabled:") and out["quality_gate_enabled"] is None:
            out["quality_gate_enabled"] = stripped.split(":", 1)[1].strip() == "true"
    # the second `enabled:` inside the block belongs to quality_gate
    seen = [ln.strip() for ln in lines if ln.strip().startswith("enabled:")]
    if len(seen) >= 2 and out["quality_gate_enabled"] is None:
        out["quality_gate_enabled"] = seen[1].split(":", 1)[1].strip() == "true"
    return out


def _weights_path(repo: Optional[str], revision: Optional[str]) -> Optional[str]:
    """Where the pinned checkpoint actually sits, or None if it is not on this machine."""
    if not repo:
        return None
    home = os.path.expanduser("~")
    folder = "models--" + repo.replace("/", "--")
    base = os.path.join(home, ".cache", "huggingface", "hub", folder, "snapshots")
    if not os.path.isdir(base):
        return None
    candidates = [revision] if revision else []
    try:
        candidates += sorted(os.listdir(base))
    except Exception:                                            # noqa: BLE001
        return None
    for snap in candidates:
        if not snap:
            continue
        p = os.path.join(base, snap, "model.safetensors")
        if os.path.exists(p):
            return p
    return None


def _project_training_runs() -> List[Dict[str, Any]]:
    """Every training run this repository actually performed, and on what classes."""
    out = []
    runs = os.path.join(ROOT, "runs")
    if not os.path.isdir(runs):
        return out
    for name in sorted(os.listdir(runs)):
        cfg = _read_json(os.path.join(runs, name, "training_config.json"))
        if cfg is None:
            continue
        out.append({"run": name,
                    "class_names": cfg.get("class_names"),
                    "num_classes": cfg.get("num_classes"),
                    "is_a_keypoint_model": False})
    return out


# ==================================================================== 3. keypoint schema
def keypoint_schema(root: Optional[str] = None) -> Dict[str, Any]:
    """
    The keypoint schema DETECTED from both sides, and whether they agree.

    Two independent declarations exist - the corpus's category block and the model's
    processor metadata - and they use different spellings ("left-wrist" against
    "left_wrist"). This compares them after normalising the separator only. Nothing here
    assumes COCO-17; if either side declared something else, the mismatch would surface
    as `orders_agree: false` rather than being absorbed.
    """
    from src.eval import pose_dataset as PD

    use = root or PD.ROOT
    corpus_order: Tuple[str, ...] = ()
    distinct = set()
    for split in PD.SPLITS:
        doc = _read_json(os.path.join(use, split, "_annotations.coco.json")) or {}
        for cat in doc.get("categories") or []:
            if cat.get("keypoints"):
                distinct.add(tuple(cat["keypoints"]))
                corpus_order = corpus_order or tuple(cat["keypoints"])

    model_order = tuple(_model_keypoint_names())
    norm = lambda seq: tuple(n.replace("-", "_") for n in seq)    # noqa: E731

    return {
        "service_version": SERVICE_VERSION,
        "detected_not_assumed": (
            "Both orders are read from their own declarations at call time. Neither is "
            "written down in this module."),
        "corpus_order": corpus_order,
        "corpus_distinct_orders": len(distinct),
        "corpus_keypoint_count": len(corpus_order),
        "model_order": model_order,
        "model_keypoint_count": len(model_order),
        "orders_agree": bool(corpus_order) and norm(corpus_order) == norm(model_order),
        "spelling_differs": corpus_order != model_order,
        "spelling_note": (
            "The corpus hyphenates and the component underscores. The two vocabularies "
            "meet in exactly one place, pose_dataset.to_component_names, so a rename on "
            "either side fails loudly instead of silently permuting joints."),
    }


def _model_keypoint_names() -> Sequence[str]:
    """The model's own keypoint names, without loading the weights."""
    try:
        from src.components.pose_estimator import COCO17_KEYPOINT_NAMES
        return tuple(COCO17_KEYPOINT_NAMES)
    except Exception:                                            # noqa: BLE001
        return ()


# ==================================================================== 4. players
def player_association(analyses: Optional[Dict[str, Sequence[dict]]] = None
                       ) -> Dict[str, Any]:
    """
    How a pose reaches Player 1 / Player 2, and which component owns that answer.

    There is nothing to associate. A pose is published INSIDE the player record it was
    measured from - `players[].pose` - so it inherits that record's track identity by
    construction. No matching, no nearest-box heuristic, no second resolver.

    The display name for that track comes from `player_display_service`, which is the
    project's central resolver. This module deliberately exposes no naming function of
    its own: a second resolver would be a second answer to "who is this", and the two
    would disagree the first time someone renamed a player.
    """
    analyses = analyses if analyses is not None else {}
    posed = tracks = 0
    with_pose = 0
    per_analysis = []
    for name, recs in sorted(analyses.items()):
        seen, posed_here = set(), 0
        for frame in (recs or []):
            for player in (frame.get("players") or []):
                tid = player.get(TRACK_FIELD)
                if tid is not None:
                    seen.add(str(tid))
                pose = player.get("pose")
                if isinstance(pose, dict) and pose.get("keypoints"):
                    posed_here += 1
        tracks += len(seen)
        posed += posed_here
        if seen:
            with_pose += 1
        per_analysis.append({"analysis": name, "tracks": len(seen),
                             "posed_player_records": posed_here})

    return {
        "service_version": SERVICE_VERSION,
        "association_mechanism": "STRUCTURAL_CONTAINMENT",
        "association_detail": (
            f"A pose is a field of the player record (players[].pose) and is keyed by "
            f"that record's {TRACK_FIELD}. Association is therefore not computed and "
            f"cannot be wrong."),
        "track_field": TRACK_FIELD,
        "central_resolver": PDS.SERVICE_VERSION,
        "central_resolver_functions": ("resolve", "resolve_all", "display_map"),
        "this_module_defines_no_resolver": True,
        "can_be_associated": True,
        "analyses": per_analysis,
        "tracks_total": tracks,
        "posed_player_records": posed,
        "identity_scope": "WITHIN_ONE_VIDEO",
        "identity_scope_note": (
            "global_player_id is null throughout and stable_player_id is not populated in "
            "these analyses, so a track is identified within one video and not across "
            "videos. Pose inherits exactly that scope - it does not extend it."),
        "never_display": (
            "Track identifiers are internal. Every user-facing surface must name a "
            "player through the central resolver."),
    }


# The player record's track field. Named once; every reader uses this constant, because
# an earlier draft of this audit guessed `track_id` and measured zero pose alignment
# across 6,882 posed records - a wrong answer that looked like a real finding.
TRACK_FIELD = "local_track_id"


# ==================================================================== 5. alignment
def contact_alignment(analyses: Optional[Dict[str, Sequence[dict]]] = None,
                      window: int = 5) -> Dict[str, Any]:
    """
    Whether a pose exists at each canonical contact event, and over what window.

    Deterministic: the canonical events come from `shot_event_service` unchanged, the
    output is ordered by (analysis, event_id), and nothing here is sampled or timed.
    Calling this twice on the same records produces the same payload.

    `window` is a CANDIDATE half-width, reported rather than endorsed. No evidence in
    this repository says five frames is the right span for a stroke, and this function
    does not pretend otherwise.
    """
    analyses = analyses if analyses is not None else {}
    rows: List[Dict[str, Any]] = []
    counts = {"events": 0, "attributed": 0, "pose_at_contact": 0,
              "full_window": 0, "no_attributed_player": 0,
              "player_absent_at_contact": 0, "keypoints_withheld": 0}
    contact_states: Dict[str, int] = {}
    attribution_states: Dict[str, int] = {}
    quality_at_contact: Dict[str, int] = {}

    for name in sorted(analyses):
        recs = analyses[name] or []
        byframe: Dict[Any, Dict[str, Any]] = {}
        for frame in recs:
            byframe[frame.get("frame_index")] = {
                str(p.get(TRACK_FIELD)): p.get("pose")
                for p in (frame.get("players") or [])}

        for event in sorted(SE.shot_events(recs), key=lambda e: str(e.get("event_id"))):
            counts["events"] += 1
            cs = event.get("contact_status")
            contact_states[cs] = contact_states.get(cs, 0) + 1
            a_s = event.get("attribution_status")
            attribution_states[a_s] = attribution_states.get(a_s, 0) + 1

            tid = event.get("track_id")
            peak = event.get("peak_frame")
            row = {"analysis": name, "event_id": event.get("event_id"),
                   "contact_status": cs, "attribution_status": a_s,
                   "peak_frame": peak, "track": None,
                   "pose_available": UNAVAILABLE,
                   "player_pose_available": UNAVAILABLE,
                   "contact_frame_alignment": UNAVAILABLE,
                   "temporal_window_available": UNAVAILABLE,
                   "usable_pose_sequence": UNAVAILABLE,
                   "window_frames_with_keypoints": None,
                   "window_frames_requested": 2 * window + 1,
                   "missing_joint_rate": None,
                   "pose_quality_at_contact": None}

            if tid is None:
                counts["no_attributed_player"] += 1
                row["contact_frame_alignment"] = NOT_APPLICABLE
                row["temporal_window_available"] = NOT_APPLICABLE
                row["usable_pose_sequence"] = NOT_APPLICABLE
                row["why"] = ("No player is attributed to this contact event, so there "
                              "is no one whose pose could be read.")
                rows.append(row)
                continue

            counts["attributed"] += 1
            key = str(tid)
            row["track"] = key
            at = (byframe.get(peak) or {}).get(key)
            if not isinstance(at, dict):
                counts["player_absent_at_contact"] += 1
                row["why"] = "The attributed track has no record on the contact frame."
            else:
                row["pose_available"] = AVAILABLE
                row["pose_quality_at_contact"] = at.get("status")
                quality_at_contact[at.get("status")] = quality_at_contact.get(
                    at.get("status"), 0) + 1
                if at.get("keypoints"):
                    counts["pose_at_contact"] += 1
                    row["player_pose_available"] = AVAILABLE
                    row["contact_frame_alignment"] = AVAILABLE
                else:
                    counts["keypoints_withheld"] += 1
                    row["player_pose_available"] = PARTIAL
                    row["contact_frame_alignment"] = PARTIAL
                    row["why"] = ("The gate graded this pose LOW and withheld its "
                                  "keypoints. A status without coordinates is a "
                                  "statement, not a measurement.")

            have = 0
            for f in range(peak - window, peak + window + 1):
                pz = (byframe.get(f) or {}).get(key)
                if isinstance(pz, dict) and pz.get("keypoints"):
                    have += 1
            row["window_frames_with_keypoints"] = have
            span = 2 * window + 1
            if have == span:
                counts["full_window"] += 1
                row["temporal_window_available"] = AVAILABLE
            elif have:
                row["temporal_window_available"] = PARTIAL
            row["usable_pose_sequence"] = (
                AVAILABLE if (have == span and row["contact_frame_alignment"] == AVAILABLE)
                else PARTIAL if have else UNAVAILABLE)

            # Missing-joint rate. The model emits all seventeen every time, so this is
            # ZERO ONLY WHEN A POSE WAS ACTUALLY READ, and None otherwise. It is never
            # zero because nothing was looked at.
            if isinstance(at, dict) and at.get("keypoints"):
                kp = at["keypoints"]
                row["missing_joint_rate"] = round(
                    sum(1 for k in kp if k is None) / len(kp), 4) if kp else None
            rows.append(row)

    return {
        "service_version": SERVICE_VERSION,
        "window_half_width_frames": window,
        "window_is_a_candidate": (
            "No measurement in this repository establishes the correct pre/post-contact "
            "span for a stroke. This half-width is reported, not endorsed."),
        "canonical_events_were_not_modified": True,
        "counts": counts,
        "contact_status_counts": contact_states,
        "attribution_status_counts": attribution_states,
        "pose_quality_at_contact": quality_at_contact,
        "binding_constraint": _binding(counts),
        "rows": rows,
    }


def _binding(counts: Dict[str, int]) -> str:
    """Which layer actually limits pose-backed events - stated, not guessed."""
    if counts["events"] == 0:
        return "NO_CANONICAL_CONTACT_EVENTS"
    if counts["attributed"] == 0:
        return "ATTRIBUTION: no contact event has an attributed player"
    if counts["pose_at_contact"] < counts["attributed"]:
        return "POSE: some attributed events have no usable pose at the contact frame"
    return ("ATTRIBUTION: every attributed event has a usable pose, so the limit on "
            "pose-backed events is how many events get an attributed player at all")


# ==================================================================== 6. features
def _f(name, definition, joints, window, missing, normalization, validity,
       family, computability):
    return {
        "feature_name": name,
        "definition": definition,
        "input_keypoints": tuple(joints),
        "temporal_window": window,
        "missing_data_behavior": missing,
        "normalization": normalization,
        "validity_condition": validity,
        "pose_gate_family": family,
        "computability": computability,
    }


_NONE_NEVER_ZERO = ("Returns None together with its state. Never 0 - a zero here would "
                    "read as a measured absence of motion.")
_BOXNORM = "divided by max(box_width, box_height), the same quantity the PCK uses"
_HIGH_ONLY = "pose status HIGH (this family is restricted at MEDIUM and below)"
_HIGH_OR_MEDIUM = "pose status HIGH or MEDIUM"


def candidate_features() -> Dict[str, Any]:
    """
    Candidate deterministic pose features, each tagged with the gate family it needs.

    THE CATALOGUE IS NOT A PROPOSAL THAT THESE FEATURES WORK. Whether any of them
    separates a clear from a drop is unmeasured and unmeasurable here, because no
    labelled project stroke exists to measure against. `computability` says only whether
    the quantity can be honestly computed from the keypoints available - a far weaker
    claim, and the only one the evidence supports.
    """
    features = [
        # ---------------------------------------------------- torso / body orientation
        _f("pose.torso_inclination_contact",
           "Angle between the shoulder-midpoint-to-hip-midpoint vector and image "
           "vertical, at the contact frame. Large when the player is leaning or lunging.",
           ("left-shoulder", "right-shoulder", "left-hip", "right-hip"),
           "contact frame only", _NONE_NEVER_ZERO,
           "an angle in degrees; scale-free already", _HIGH_ONLY,
           PQ.F_POSTURE, COMPUTABLE),
        _f("pose.trunk_rotation_magnitude_contact",
           "Unsigned angle between the shoulder axis and the hip axis - how far the "
           "upper body is turned relative to the pelvis. MAGNITUDE ONLY: the sign would "
           "say which way, and which way requires left/right identity.",
           ("left-shoulder", "right-shoulder", "left-hip", "right-hip"),
           "contact frame only", _NONE_NEVER_ZERO,
           "an angle in degrees", _HIGH_ONLY, PQ.F_POSTURE, COMPUTABLE),
        _f("pose.torso_inclination_delta_pre",
           "Change in torso inclination across the pre-contact window - the wind-up.",
           ("left-shoulder", "right-shoulder", "left-hip", "right-hip"),
           "pre-contact window", _NONE_NEVER_ZERO,
           "degrees per frame", _HIGH_ONLY + " on EVERY frame of the window",
           PQ.F_POSTURE, COMPUTABLE),
        _f("pose.torso_inclination_delta_post",
           "Change in torso inclination across the post-contact window - the follow "
           "through, as far as the trunk shows it.",
           ("left-shoulder", "right-shoulder", "left-hip", "right-hip"),
           "post-contact window", _NONE_NEVER_ZERO,
           "degrees per frame", _HIGH_ONLY + " on EVERY frame of the window",
           PQ.F_POSTURE, COMPUTABLE),

        # ---------------------------------------------------- movement / centre of mass
        _f("pose.body_centre_speed_pre",
           "Displacement of the hip midpoint per frame over the pre-contact window.",
           ("left-hip", "right-hip"), "pre-contact window", _NONE_NEVER_ZERO,
           _BOXNORM + ", per frame", _HIGH_OR_MEDIUM,
           PQ.F_MOVEMENT, COMPUTABLE),
        _f("pose.body_centre_speed_post",
           "Displacement of the hip midpoint per frame over the post-contact window.",
           ("left-hip", "right-hip"), "post-contact window", _NONE_NEVER_ZERO,
           _BOXNORM + ", per frame", _HIGH_OR_MEDIUM,
           PQ.F_MOVEMENT, COMPUTABLE),
        _f("pose.body_centre_acceleration",
           "Post-contact speed minus pre-contact speed. Positive when the player is "
           "still accelerating through the shot.",
           ("left-hip", "right-hip"), "both windows", _NONE_NEVER_ZERO,
           _BOXNORM + ", per frame squared",
           "both windows must satisfy " + _HIGH_OR_MEDIUM,
           PQ.F_MOVEMENT, COMPUTABLE),
        _f("pose.body_centre_vertical_delta",
           "Signed vertical displacement of the hip midpoint across the whole window. "
           "Image-vertical, not court-vertical; a jump and a camera tilt look alike.",
           ("left-hip", "right-hip"), "full window", _NONE_NEVER_ZERO,
           _BOXNORM, _HIGH_OR_MEDIUM, PQ.F_MOVEMENT, COMPUTABLE),

        # ---------------------------------------------------- lower body / footwork
        _f("pose.stance_width_contact",
           "Distance between the two ankles at the contact frame.",
           ("left-ankle", "right-ankle"), "contact frame only", _NONE_NEVER_ZERO,
           _BOXNORM, _HIGH_OR_MEDIUM, PQ.F_LOWER_BODY, COMPUTABLE),
        _f("pose.knee_flexion_min_contact",
           "The smaller of the two knee angles at contact - how deep the deeper knee is "
           "bent. Side-agnostic by taking the minimum, so a left/right exchange cannot "
           "change the value.",
           ("left-hip", "left-knee", "left-ankle",
            "right-hip", "right-knee", "right-ankle"),
           "contact frame only", _NONE_NEVER_ZERO, "an angle in degrees",
           _HIGH_OR_MEDIUM, PQ.F_LOWER_BODY, COMPUTABLE),
        _f("pose.vertical_extension_contact",
           "Hip midpoint to ankle midpoint along image-vertical: how extended the legs "
           "are. Near its maximum in a jump, small in a deep lunge.",
           ("left-hip", "right-hip", "left-ankle", "right-ankle"),
           "contact frame only", _NONE_NEVER_ZERO, _BOXNORM,
           _HIGH_OR_MEDIUM, PQ.F_LOWER_BODY, COMPUTABLE),
        _f("pose.footwork_envelope_area",
           "Area of the axis-aligned box enclosing both ankles across the window - how "
           "much ground the feet covered.",
           ("left-ankle", "right-ankle"), "full window", _NONE_NEVER_ZERO,
           "divided by max(box_width, box_height) squared",
           _HIGH_ONLY + " on EVERY frame of the window",
           PQ.F_FOOTWORK_ENVELOPE, COMPUTABLE),
        _f("pose.ankle_path_length",
           "Summed frame-to-frame movement of both ankles across the window. Separates "
           "a player who shuffled from one who stood and swung.",
           ("left-ankle", "right-ankle"), "full window", _NONE_NEVER_ZERO,
           _BOXNORM, _HIGH_ONLY + " on EVERY frame of the window",
           PQ.F_FINE_FOOTWORK, COMPUTABLE),

        # ---------------------------------------------------- the restricted families
        _f("pose.racket_arm_elbow_angle_contact",
           "Elbow angle of the racket-holding arm at contact. WOULD BE the single most "
           "informative pose feature for stroke type, and cannot be computed: naming one "
           "arm the racket arm requires racket-hand identity.",
           ("shoulder", "elbow", "wrist", "on the racket side"),
           "contact frame only",
           "Not computed at all. No fallback arm is chosen - picking the right arm by "
           "convention would be wrong for every left-handed player and silently so.",
           _BOXNORM, "never satisfied at any pose quality",
           PQ.F_RACKET_HAND, RESTRICTED_BY_POSE_GATE),
        _f("pose.wrist_speed_pre",
           "Wrist displacement per frame before contact - the racket-head proxy.",
           ("left-wrist", "right-wrist"), "pre-contact window",
           "Not computed at all.", _BOXNORM + ", per frame",
           "never satisfied: wrist_trajectory is restricted at every quality level",
           PQ.F_WRIST, RESTRICTED_BY_POSE_GATE),
        _f("pose.wrist_path_curvature",
           "Curvature of the wrist path through contact.",
           ("left-wrist", "right-wrist"), "full window",
           "Not computed at all.", _BOXNORM,
           "never satisfied: wrist_trajectory is restricted at every quality level",
           PQ.F_WRIST, RESTRICTED_BY_POSE_GATE),
        _f("pose.arm_extension_ratio_contact",
           "Shoulder-to-wrist distance over shoulder-to-elbow distance: how straight the "
           "hitting arm is. Depends on the wrist, so it inherits the wrist restriction.",
           ("shoulder", "elbow", "wrist"), "contact frame only",
           "Not computed at all.", "ratio; scale-free",
           "never satisfied while wrist_trajectory is restricted",
           PQ.F_WRIST, RESTRICTED_BY_POSE_GATE),
        _f("pose.stroke_side",
           "Whether the stroke was played on the forehand or backhand side.",
           ("left-shoulder", "right-shoulder", "left-wrist", "right-wrist"),
           "contact frame only",
           "Not computed at all.", "categorical",
           "never satisfied: this is the restricted family itself",
           PQ.F_FOREHAND_BACKHAND, RESTRICTED_BY_POSE_GATE),
        _f("pose.contact_frame_refinement",
           "Adjusting the contact frame to the pose's moment of peak wrist extension.",
           ("left-wrist", "right-wrist"), "full window",
           "Not computed at all.", NOT_APPLICABLE,
           "never satisfied, and it would also mutate a canonical contact event",
           PQ.F_SHUTTLE_CONTACT, RESTRICTED_BY_POSE_GATE),
    ]

    computable = [f for f in features if f["computability"] == COMPUTABLE]
    restricted = [f for f in features if f["computability"] == RESTRICTED_BY_POSE_GATE]
    return {
        "service_version": SERVICE_VERSION,
        "pose_feature_schema_version": POSE_FEATURE_SCHEMA_VERSION,
        "features": features,
        "feature_count": len(features),
        "computable_count": len(computable),
        "restricted_count": len(restricted),
        "computable": tuple(f["feature_name"] for f in computable),
        "restricted": tuple(f["feature_name"] for f in restricted),
        "restricted_families": PQ.ALWAYS_RESTRICTED,
        "gate_authority": (
            "src.components.pose_quality decides which families are reliable at which "
            "status. This catalogue reads that decision; it does not take one."),
        "temporal_source": (
            "Every temporal feature is computed from the PROJECT's analysis frames, "
            "which are ordered and timestamped. The keypoint corpus supplies none of "
            "them: it is still images with no time."),
        "no_feature_is_claimed_to_separate_strokes": (
            "Computability is not discriminative power. Nothing here has been measured "
            "against a labelled stroke, because no labelled project stroke exists."),
    }


# ==================================================================== 7. the schemas
def combined_representation() -> Dict[str, Any]:
    """
    BASE + POSE as a separately versioned experimental representation.

    The production schema is read, reported and left exactly as it is. The combined
    version names both parents so an artefact citing it can never be mistaken for one
    built on production features alone.
    """
    base = TS.feature_schema()
    pose = candidate_features()
    return {
        "service_version": SERVICE_VERSION,
        "base_stroke_features": {
            "version": base["feature_schema_version"],
            "count": base["feature_count"],
            "names": tuple(base["feature_names"]),
            "count_source": base["count_source"],
            "unchanged_by_this_phase": True,
        },
        "pose_features": {
            "version": POSE_FEATURE_SCHEMA_VERSION,
            "catalogue_count": pose["feature_count"],
            "computable_count": pose["computable_count"],
            "names": pose["computable"],
        },
        "combined": {
            "version": COMBINED_REPRESENTATION_VERSION,
            "parents": (base["feature_schema_version"], POSE_FEATURE_SCHEMA_VERSION),
            "status": "EXPERIMENTAL",
            "is_not_production": (
                "No production surface reads this version. It exists so that pose work "
                "can proceed without touching a frozen schema."),
        },
        "why_separate": (
            "stroke_feature_schema/1 is cited by name in the freeze manifest, the split "
            "manifest and every dataset artefact. A schema that gains members without "
            "gaining a version makes every one of those citations ambiguous after the "
            "fact."),
        "missing_value_semantics": base["missing_value_semantics"],
    }


# ==================================================================== 8. label mapping
def label_mapping() -> Dict[str, Any]:
    """
    Whether the corpus's annotation classes may become target stroke labels. They may not.

    The four target strokes with no counterpart at all matter more than the three that
    share a spelling: a mapping that silently covered three of seven classes would leave
    a classifier unable to express the other four, and the gap would show up as confident
    wrong answers rather than as missing ones.
    """
    targets = declared_targets()
    corpus = set(n.upper().replace(" ", "") for n in KEYPOINT_CORPUS_ANNOTATION_CLASSES)

    rows = []
    for label in targets["labels"]:
        flat = label.replace("_", "")
        spelling = flat in corpus
        rows.append({
            "target_stroke": label,
            "a_corpus_class_shares_this_spelling": spelling,
            "authoritative_mapping": NO_AUTHORITATIVE_MAPPING,
            "usable_as_a_label": False,
        })

    unmatched = [r["target_stroke"] for r in rows
                 if not r["a_corpus_class_shares_this_spelling"]]
    return {
        "service_version": SERVICE_VERSION,
        "mapping_exists": False,
        "mapping_state": NO_AUTHORITATIVE_MAPPING,
        "reason": MAPPING_REFUSED,
        "rows": rows,
        "targets_with_no_corpus_counterpart": tuple(unmatched),
        "corpus_classes_with_no_target_counterpart": tuple(
            sorted(n for n in KEYPOINT_CORPUS_ANNOTATION_CLASSES
                   if n.upper() not in {t.replace("_", "") for t in targets["labels"]})),
        "why_a_shared_spelling_is_not_a_mapping": (
            "Two of the corpus classes name the SIDE a shot was played on rather than "
            "the shot, and that is orthogonal to stroke type - a shot on either side can "
            "be any of the seven. Two more name a stance and a serve, which the target "
            "taxonomy does not contain. And a still frame cannot show where the shuttle "
            "went, which is what the target labels are about."),
        "approval_path": (
            "A mapping would have to be proposed, defined and approved by a registered "
            "badminton domain reviewer through the existing governance path. This module "
            "cannot create one and does not propose a provisional one."),
    }


# ==================================================================== 9. coverage
def coverage_report(analyses: Optional[Dict[str, Sequence[dict]]] = None,
                    window: int = 5) -> Dict[str, Any]:
    """
    Per target stroke: what pose gives us, and what is still missing.

    Every row is identical, and that is the finding. Pose availability is a property of
    the FOOTAGE and the event, not of the stroke - and since no event carries a stroke
    label, nothing can yet be reported per stroke. Reporting a plausible-looking spread
    across the seven would imply a per-stroke measurement that does not exist.
    """
    align = contact_alignment(analyses, window=window)
    targets = declared_targets()
    counts = align["counts"]

    pose_state = (AVAILABLE if counts["pose_at_contact"] else
                  PARTIAL if counts["attributed"] else UNAVAILABLE)
    temporal_state = (AVAILABLE if counts["full_window"] else
                      PARTIAL if counts["attributed"] else UNAVAILABLE)
    contact_state = AVAILABLE if counts["events"] else UNAVAILABLE
    player_state = AVAILABLE if counts["attributed"] else UNAVAILABLE

    rows = []
    for label in targets["labels"]:
        rows.append({
            "TARGET_STROKE": label,
            "POSE_FEATURES_AVAILABLE": pose_state,
            "TEMPORAL_FEATURES_AVAILABLE": temporal_state,
            "CONTACT_ALIGNMENT_AVAILABLE": contact_state,
            "PLAYER_ALIGNMENT_AVAILABLE": player_state,
            "CURRENT_LABEL_SOURCE": "NONE",
            "GROUND_TRUTH_AVAILABLE": UNAVAILABLE,
            "definition_approval_status": targets["approval_status"].get(label),
            "pose_backed_events_for_this_stroke": NOT_VALIDATED,
        })

    return {
        "service_version": SERVICE_VERSION,
        "states": COVERAGE_STATES,
        "no_zero_fallback": NO_ZERO_FALLBACK,
        "rows": rows,
        "rows_are_identical_because": (
            "Pose availability is a property of the footage and of the contact event, "
            "not of the stroke. No event carries a stroke label, so nothing can be "
            "reported per stroke yet, and a varied-looking table would imply a "
            "measurement nobody made."),
        "evidence": {
            "canonical_contact_events": counts["events"],
            "events_with_an_attributed_player": counts["attributed"],
            "events_with_usable_pose_at_contact": counts["pose_at_contact"],
            "events_with_a_full_window": counts["full_window"],
            "window_half_width": window,
            "binding_constraint": align["binding_constraint"],
        },
        "current_label_source_note": (
            "NONE is the literal state. The classifier is untrained, the corpus classes "
            "are refused as labels, and no human annotation exists."),
    }


# ==================================================================== 10. readiness
POSE_MODEL_READY = "POSE_MODEL_READY"
STROKE_CLASSIFIER_TRAINING_READY = "STROKE_CLASSIFIER_TRAINING_READY"


def readiness(analyses: Optional[Dict[str, Sequence[dict]]] = None,
              window: int = 5,
              gate: Optional[Dict[str, Any]] = None,
              mapping: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    The two questions the brief insists on separating, answered separately.

    They are different questions with different answers, and collapsing them is the
    mistake this function exists to prevent: a working pose model reads as progress
    toward a stroke classifier, and it is not. Pose supplies a richer DESCRIPTION of each
    event. The classifier is blocked on LABELS, which no amount of pose can produce.

    `gate` and `mapping` default to live state and exist so the OPEN direction can be
    verified too. A gate that has only ever been observed shut is a gate nobody has
    watched open, and three times in this project such a gate turned out to be sealed -
    unable to pass even once a human supplied everything it asked for.
    """
    prov = checkpoint_provenance()
    align = contact_alignment(analyses, window=window)
    mapping = mapping if mapping is not None else label_mapping()
    counts = align["counts"]

    pose_checks = [
        ("A checkpoint exists on this machine", bool(prov["checkpoint_path"])),
        ("Its digest matches the pinned revision", bool(prov["digest_matches_pin"])),
        ("It is enabled in the production pipeline", bool(prov["enabled_in_production"])),
        ("The quality gate is on", bool(prov["quality_gate_enabled"])),
        ("Pose reaches attributed contact events",
         counts["pose_at_contact"] > 0),
    ]
    pose_ready = all(ok for _, ok in pose_checks)

    # The governance half is not re-derived here. Phase 12's freeze gate is already the
    # authority on it, and a second implementation would be a second answer - one that
    # could drift, and that nobody would notice had drifted until they disagreed.
    gates = _governance_gates(gate)
    training_checks = [
        ("An authoritative label mapping exists", mapping["mapping_exists"]),
        ("Human stroke annotations exist", gates.get(_G_HUMAN) == "PASS"),
        ("Stroke definitions are approved", gates.get(_G_DEFINITIONS) == "PASS"),
        ("Ground truth is approved", gates.get(_G_GROUND_TRUTH) == "PASS"),
        ("An evaluation policy is approved", gates.get(_G_EVALUATION) == "PASS"),
    ]
    training_ready = all(ok for _, ok in training_checks)

    return {
        "service_version": SERVICE_VERSION,
        POSE_MODEL_READY: pose_ready,
        STROKE_CLASSIFIER_TRAINING_READY: training_ready,
        "pose_model_checks": [{"check": c, "passed": ok} for c, ok in pose_checks],
        "training_checks": [{"check": c, "passed": ok} for c, ok in training_checks],
        "the_two_are_not_the_same": (
            "A pose model that works is not progress toward a stroke classifier. Pose "
            "describes each event more richly; the classifier is blocked on LABELS, and "
            "no quantity of description becomes a label."),
        "governance_untouched": True,
        "governance_note": (
            "This phase read the governance gates and changed none of them. The values "
            "below are reported from the existing services."),
        "keypoint_dataset_can_train_the_seven_classes": False,
        "keypoint_dataset_verdict": (
            "No. The corpus annotates its own seven-class task on single frames with no "
            "approved mapping to the target taxonomy, four target strokes have no "
            "counterpart in it at all, and it carries no time - so it cannot supply the "
            "temporal evidence a stroke label depends on. It is a POSE-ACCURACY corpus, "
            "and it is already used as one."),
    }


# The four governance gate names this module reads. Imported from the freeze service so
# a rename there breaks this import loudly, instead of turning every lookup into a silent
# miss that reads as "not approved" - which is what a bare string would do.
from streamlit_app.services.final_dataset_freeze import (        # noqa: E402
    G_DEFINITIONS as _G_DEFINITIONS,
    G_EVALUATION as _G_EVALUATION,
    G_GROUND_TRUTH as _G_GROUND_TRUTH,
    G_HUMAN as _G_HUMAN,
)


def _governance_gates(gate: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """
    Gate name -> status, from Phase 12's freeze gate.

    Deliberately NOT wrapped in a try/except. If the freeze service cannot be evaluated
    that is a fault to surface, not a reason to report every gate as unapproved: an
    exception swallowed here would look exactly like a correctly blocked project, and
    this exact shape - a gate that reads False because a call failed rather than because
    an approval is missing - has already cost this repository three phases.
    """
    from streamlit_app.services import final_dataset_freeze as FF

    payload = gate if gate is not None else FF.freeze_gate()
    return {row["gate"]: row["status"] for row in payload["gates"]}
