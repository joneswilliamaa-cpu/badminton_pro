"""
Runtime stroke inference over live perception records.

THE OUTPUT CONTRACT (Phase 9)
    {
      "video_id": "", "contact_frame": 0, "player_id": "",
      "source_dataset": "", "stroke_label": "", "confidence": 0.0,
      "model_version": "", "classification_mode": "source_specific"
    }

    `stroke_label` is a label from ONE source taxonomy and `source_dataset` names which.
    There is no unified label and no code path that produces one: with 0 approved mappings
    a merged label would be an approval nobody gave.

WHY THE SAME WINDOW BUILDER IS USED AS IN TRAINING
    `feature_builder.WindowBuilder` is imported here, not reimplemented. The previous
    stroke arm failed partly because its training features and its inference features were
    computed by different code in different units, and 9 of 10 features ended up with
    almost no domain overlap. One builder, one feature order, one normaliser carried inside
    the checkpoint.

WHAT IS REFUSED RATHER THAN GUESSED
    - a checkpoint whose `window_mode` does not match the requested mode
    - a checkpoint from a different `source_dataset`
    - a contact whose hitter cannot be associated to a pose row
    - a window that would run off the start of the video
    Each returns a record with `stroke_label: null` and a `status` naming the refusal.
    `confidence` is null in that case, never 0.0 - a zero would read as a measurement.

CONFIDENCE IS NOT CALIBRATED
    It is a softmax maximum. Measured on the test partition, correct predictions average
    0.799 and incorrect ones 0.616, so it ranks usefully - but it is not a probability of
    being right, and `confidence_calibrated: false` says so on every record.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import io
import json
import math
import os
import sys
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import torch                                                            # noqa: E402

from src.stroke import feature_builder as FB                            # noqa: E402
from src.stroke import labels as L                                      # noqa: E402
from src.stroke import model as M                                       # noqa: E402
from src.stroke.court_frame import CourtFrame, load_court_frame         # noqa: E402

INFERENCE_VERSION = "stroke_inference/1"

# Statuses. A record always carries one, so a consumer never has to infer why a label is
# absent.
S_CLASSIFIED = "CLASSIFIED"
S_UNKNOWN_LOW_CONFIDENCE = "UNKNOWN_LOW_CONFIDENCE"
S_NO_HITTER_ASSOCIATION = "NO_HITTER_ASSOCIATION"
S_WINDOW_UNAVAILABLE = "WINDOW_UNAVAILABLE"
S_NO_POSE_EVIDENCE = "NO_POSE_EVIDENCE"
STATUSES = (S_CLASSIFIED, S_UNKNOWN_LOW_CONFIDENCE, S_NO_HITTER_ASSOCIATION,
            S_WINDOW_UNAVAILABLE, S_NO_POSE_EVIDENCE)


class StrokeInferenceError(RuntimeError):
    """A precondition for serving this checkpoint is violated."""


def _verify_feature_domain(payload: Dict[str, Any], checkpoint: str) -> None:
    """
    The checkpoint's feature domain must be the one THIS builder produces.

    `StrokeClassifier.__init__` already refuses a checkpoint whose `feature_names` differ
    from the builder's, in name or in order, so that part is defence in depth and fails
    earlier here with a more specific message. What was NOT checked anywhere, and is the
    reason this function exists:

        schema_version   two builds can produce the same 104 names while changing what a
                         name MEANS - a court-normalised coordinate becoming a
                         pixel one, say. The version is the only thing that records it.
        pre/post frames  the window was taken from the checkpoint and used as given, so a
                         checkpoint fitted on a different temporal span was served
                         happily. The window is part of the feature domain.

    Fails closed: a model that cannot be served correctly is not served.
    """
    schema = payload.get("feature_schema") or {}
    names = list(payload.get("feature_names") or schema.get("feature_names") or [])
    live = list(FB.FEATURE_NAMES)

    version = schema.get("schema_version")
    if version and version != FB.SCHEMA_VERSION:
        raise StrokeInferenceError(
            f"{checkpoint} was fitted on feature schema {version!r} but this build "
            f"produces {FB.SCHEMA_VERSION!r}. The feature domains are not "
            f"interchangeable.")

    if names and names != live:
        extra = [n for n in names if n not in set(live)][:5]
        absent = [n for n in live if n not in set(names)][:5]
        moved = next((i for i, (a, b) in enumerate(zip(names, live)) if a != b), None)
        raise StrokeInferenceError(
            f"{checkpoint} feature names do not match this build's feature builder. "
            f"in checkpoint only: {extra or 'none'}; in builder only: {absent or 'none'}; "
            f"first position differing: {moved}. Matching tensor widths do not make two "
            f"feature sets the same domain.")

    for key, live_value in (("pre_frames", FB.DEFAULT_PRE),
                            ("post_frames", FB.DEFAULT_POST)):
        stored = schema.get(key)
        if stored is not None and int(stored) != int(live_value):
            raise StrokeInferenceError(
                f"{checkpoint} was fitted with {key}={stored} but this build uses "
                f"{live_value}. The temporal window is part of the feature domain.")

    stored_count = payload.get("features_per_frame")
    if stored_count is not None and int(stored_count) != FB.FEATURE_COUNT:
        raise StrokeInferenceError(
            f"{checkpoint} expects {stored_count} features per frame; this build "
            f"produces {FB.FEATURE_COUNT}.")


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


# ============================================================ perception adapters
def perception_pose_to_evidence(player: dict) -> Optional[dict]:
    """
    One live player record -> the pose shape the feature builder reads.

    Runtime keypoints are `{"x", "y", "confidence"}` dicts in source video pixels; the
    training corpus stored `keypoints_pixels` plus `visibility`. Converting here, in one
    place, is what keeps the two paths on the same feature definition.
    """
    if not isinstance(player, dict):
        return None
    bbox = player.get("bbox")
    if not (isinstance(bbox, (list, tuple)) and len(bbox) == 4):
        return None
    pose = player.get("pose")
    kps: Optional[List[List[float]]] = None
    vis: Optional[List[float]] = None
    if isinstance(pose, dict) and isinstance(pose.get("keypoints"), list):
        raw = pose["keypoints"]
        if len(raw) == len(FB.KEYPOINT_NAMES):
            kps, vis = [], []
            for k in raw:
                if isinstance(k, dict):
                    kps.append([float(k.get("x", 0.0)), float(k.get("y", 0.0))])
                    vis.append(float(k.get("confidence", 0.0)))
                elif isinstance(k, (list, tuple)) and len(k) >= 2:
                    kps.append([float(k[0]), float(k[1])])
                    vis.append(float(k[2]) if len(k) > 2 else 1.0)
                else:
                    kps.append([0.0, 0.0])
                    vis.append(0.0)
    return {
        "bbox": [float(v) for v in bbox],
        "keypoints_pixels": kps,
        "visibility": vis,
        "player_index_in_frame": player.get("local_track_id"),
        "local_track_id": player.get("local_track_id"),
    }


def perception_to_evidence(records: Iterable[dict]
                           ) -> Tuple[Dict[int, List[dict]], Dict[int, dict],
                                      Dict[int, bool]]:
    """
    A run of live perception records -> (poses_by_frame, shuttle_by_frame, court_valid).

    Reads only fields the working perception layers already publish: `players[].bbox`,
    `players[].pose.keypoints`, `shuttle.bbox`, `court.valid`, `frame_index`. It writes
    nothing back and modifies no record.
    """
    poses: Dict[int, List[dict]] = collections.defaultdict(list)
    shuttle: Dict[int, dict] = {}
    court_valid: Dict[int, bool] = {}
    for rec in records:
        if not isinstance(rec, dict):
            continue
        fi = rec.get("frame_index")
        if not isinstance(fi, int):
            continue
        for p in rec.get("players") or []:
            ev = perception_pose_to_evidence(p)
            if ev is not None:
                poses[fi].append(ev)
        s = rec.get("shuttle")
        if isinstance(s, dict) and isinstance(s.get("bbox"), (list, tuple)) \
                and len(s["bbox"]) == 4:
            x0, y0, x1, y1 = (float(v) for v in s["bbox"])
            shuttle[fi] = {"x": (x0 + x1) / 2.0, "y": (y0 + y1) / 2.0, "frame_id": fi}
        court_valid[fi] = bool((rec.get("court") or {}).get("valid"))
    return dict(poses), shuttle, court_valid


def court_frame_from_perception(video_id: str, records: Sequence[dict]
                               ) -> Optional[CourtFrame]:
    """
    Build a CourtFrame from the pipeline's own court detection, if it published corners.

    Returns None rather than a fallback quad when no valid court was published. A guessed
    court silently relocates every normalised coordinate, so the caller must decide.
    """
    for rec in records:
        c = (rec or {}).get("court") or {}
        if not c.get("valid"):
            continue
        kp = c.get("keypoints_image")
        if isinstance(kp, list) and len(kp) >= 4:
            quad = [list(map(float, kp[i][:2])) for i in range(4)]
            return CourtFrame(video_id, quad, net=None)
    return None


# ============================================================ the classifier
class StrokeClassifier:
    """
    One loaded source-specific checkpoint, ready to classify contacts.

    Stateless per call and safe to reuse across videos: the only per-video object is the
    `CourtFrame`, which is passed in.
    """

    def __init__(self, net: M.TemporalStrokeModel, taxonomy: L.SourceTaxonomy,
                 payload: Dict[str, Any], device: torch.device,
                 confidence_threshold: Optional[float] = None):
        self.net = net
        self.taxonomy = taxonomy
        self.payload = payload
        self.device = device
        self.confidence_threshold = confidence_threshold
        self.source_dataset = payload["source_dataset"]
        self.window_mode = payload["window_mode"]
        self.model_version = (f"{payload.get('model_version', M.MODEL_VERSION)}"
                              f":{payload['architecture']}"
                              f":{payload['source_dataset']}"
                              f":{payload['window_mode']}")
        schema = payload["feature_schema"]
        self.pre = int(schema.get("pre_frames", FB.DEFAULT_PRE))
        self.post = int(schema.get("post_frames", FB.DEFAULT_POST))
        if list(payload.get("feature_names") or []) != list(FB.FEATURE_NAMES):
            raise StrokeInferenceError(
                "the checkpoint's feature order does not match this build's "
                "FEATURE_NAMES. Serving it would feed each weight a different feature "
                "than it was trained on.")
        self.stats = collections.Counter()

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, checkpoint: str, device: Optional[str] = None,
             expect_mode: Optional[str] = None,
             expect_dataset: Optional[str] = None,
             confidence_threshold: Optional[float] = None) -> "StrokeClassifier":
        if not os.path.exists(checkpoint):
            raise StrokeInferenceError(f"no checkpoint at {checkpoint}")
        dev = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        payload = torch.load(checkpoint, map_location=dev, weights_only=False)
        if expect_mode and payload["window_mode"] != expect_mode:
            raise StrokeInferenceError(
                f"checkpoint window mode is {payload['window_mode']!r} but {expect_mode!r} "
                f"was requested. An offline model reads frames after the contact and "
                f"cannot be served causally.")
        if expect_dataset and payload["source_dataset"] != expect_dataset:
            raise StrokeInferenceError(
                f"checkpoint source dataset is {payload['source_dataset']!r} but "
                f"{expect_dataset!r} was requested. Source taxonomies are not "
                f"interchangeable.")
        _verify_feature_domain(payload, checkpoint)
        taxonomy = L.taxonomy_from_dict(payload["taxonomy"])
        net = M.build_model(payload["architecture"], payload["n_classes"],
                            payload["window_frames"], payload["features_per_frame"],
                            payload["source_dataset"], payload["window_mode"],
                            payload.get("hidden", 128), payload.get("dropout", 0.3))
        net.load_state_dict(payload["state_dict"])
        net.to(dev).eval()
        return cls(net, taxonomy, payload, dev, confidence_threshold)

    # ------------------------------------------------------------------ one contact
    def _record(self, video_id: str, contact_frame: int, player_id: Optional[str],
                status: str, label: Optional[str] = None,
                confidence: Optional[float] = None, **extra) -> Dict[str, Any]:
        rec = {
            "video_id": str(video_id),
            "contact_frame": int(contact_frame),
            "player_id": player_id,
            "source_dataset": self.source_dataset,
            "stroke_label": label,
            "confidence": None if confidence is None else round(float(confidence), 6),
            "model_version": self.model_version,
            "classification_mode": "source_specific",
            # ---- honesty fields, additive to the required contract
            "status": status,
            "inference_version": INFERENCE_VERSION,
            "window_mode": self.window_mode,
            "uses_future_frames": self.window_mode == FB.MODE_OFFLINE,
            "source_taxonomy_size": len(self.taxonomy),
            "unified_label": None,
            "unified_label_note": ("0 of 12 source label mappings are approved, so no "
                                   "cross-dataset label exists"),
            "confidence_calibrated": False,
        }
        rec.update(extra)
        self.stats[status] += 1
        return rec

    def classify_contact(self, video_id: str, contact_frame: int, side: Optional[str],
                         court: CourtFrame, poses_by_frame: Dict[int, Sequence[dict]],
                         shuttle_by_frame: Dict[int, dict],
                         court_valid_by_frame: Optional[Dict[int, bool]] = None,
                         player_id: Optional[str] = None, fps: float = 30.0,
                         top_k: int = 3) -> Dict[str, Any]:
        """Classify one contact event. Never raises on ordinary bad evidence."""
        builder = FB.WindowBuilder(court, fps=fps, mode=self.window_mode,
                                   pre=self.pre, post=self.post,
                                   online_pre=self.pre)
        frames = builder.frames_for(int(contact_frame))
        if frames[0] < 0:
            return self._record(video_id, contact_frame, player_id,
                                S_WINDOW_UNAVAILABLE,
                                reason="window extends before frame zero")
        built = builder.build(int(contact_frame), side, poses_by_frame,
                              shuttle_by_frame, court_valid_by_frame)
        if built["features"] is None:
            return self._record(video_id, contact_frame, player_id,
                                S_NO_HITTER_ASSOCIATION,
                                reason=built["reject_reason"],
                                association=built["association"])
        if built["pose_frames"] == 0:
            return self._record(video_id, contact_frame, player_id, S_NO_POSE_EVIDENCE,
                                reason="no pose row inside the window")

        x = torch.from_numpy(built["features"][None, ...]).to(self.device)
        with torch.no_grad():
            probs = torch.softmax(self.net(x), dim=1)[0].cpu().numpy()
        order = np.argsort(-probs)
        best = int(order[0])
        conf = float(probs[best])
        label = self.taxonomy.label(best)
        status = S_CLASSIFIED
        if self.confidence_threshold is not None and conf < self.confidence_threshold:
            # Declining is a real answer. The label is withheld but the ranking is kept so
            # a downstream consumer can see what was nearly said.
            status = S_UNKNOWN_LOW_CONFIDENCE
        return self._record(
            video_id, contact_frame, player_id, status,
            label=label if status == S_CLASSIFIED else None,
            confidence=conf,
            top_k=[{"stroke_label": self.taxonomy.label(int(i)),
                    "confidence": round(float(probs[int(i)]), 6)}
                   for i in order[:max(1, top_k)]],
            association=built["association"],
            evidence={"pose_frames": built["pose_frames"],
                      "shuttle_frames": built["shuttle_frames"],
                      "window_frames": built["window_frames"],
                      "court_side": side},
            confidence_threshold=self.confidence_threshold)

    # ------------------------------------------------------------------ many contacts
    def classify_perception_run(self, video_id: str, records: Sequence[dict],
                               contacts: Sequence[dict], court: CourtFrame,
                               fps: float = 30.0) -> List[Dict[str, Any]]:
        """
        Classify every contact in one video's perception run.

        `contacts` entries need `contact_frame` and, where known, `side` and `player_id`.
        When `side` is absent the association falls back to nothing - it returns
        NO_HITTER_ASSOCIATION rather than picking a player.
        """
        poses, shuttle, valid = perception_to_evidence(records)
        out = []
        for c in contacts:
            cf = c.get("contact_frame", c.get("frame_index"))
            if cf is None:
                continue
            out.append(self.classify_contact(
                video_id, int(cf), c.get("side"), court, poses, shuttle, valid,
                c.get("player_id"), fps))
        return out

    def describe(self) -> Dict[str, Any]:
        d = dict(self.net.describe())
        d.update({
            "inference_version": INFERENCE_VERSION,
            "model_version": self.model_version,
            "classification_mode": "source_specific",
            "source_dataset": self.source_dataset,
            "source_labels": list(self.taxonomy.labels),
            "confidence_threshold": self.confidence_threshold,
            "confidence_calibrated": False,
            "emits_unified_label": False,
        })
        return d

    def stats_dict(self) -> Dict[str, Any]:
        total = sum(self.stats.values())
        return {"records": total, "by_status": dict(self.stats.most_common()),
                "classified_fraction":
                    round(self.stats.get(S_CLASSIFIED, 0) / max(1, total), 6)}


# ============================================================ CLI
def _load_annotation_contacts(video_id: str) -> List[dict]:
    """Contacts from the annotation corpus, for reproducing a run without the detector."""
    from src.stroke.court_frame import side_from_notes
    path = os.path.join(ROOT, "badminton_dataset", "unified", "annotations", "contacts",
                        "contact_annotations.jsonl")
    out = []
    needle = f'"video_id": "{video_id}"'
    with io.open(path, encoding="utf-8") as fh:
        for line in fh:
            if needle not in line:
                continue
            r = json.loads(line)
            if r.get("video_id") != video_id or r.get("contact_frame") is None:
                continue
            out.append({"contact_frame": int(r["contact_frame"]),
                        "side": side_from_notes(r.get("notes")),
                        "player_id": r.get("player_id"),
                        "ground_truth_label": r.get("stroke_label"),
                        "timestamp_ms": r.get("timestamp_ms")})
    out.sort(key=lambda d: d["contact_frame"])
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--checkpoint", required=True)
    ap.add_argument("--video-id", required=True)
    ap.add_argument("--mode", default=None, choices=list(FB.WINDOW_MODES))
    ap.add_argument("--confidence-threshold", type=float, default=None)
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)

    clf = StrokeClassifier.load(a.checkpoint, expect_mode=a.mode,
                                confidence_threshold=a.confidence_threshold)
    court = load_court_frame(a.video_id)
    contacts = _load_annotation_contacts(a.video_id)

    # Evidence from the annotation corpus, via the same indexers the trainer used.
    from src.stroke import temporal_dataset as TD
    need = set()
    for c in contacts:
        need.update(range(c["contact_frame"] - clf.pre - 2,
                          c["contact_frame"] + clf.post + 3))
    poses = TD.index_pose(a.video_id, need)
    shuttle = TD.index_shuttle(a.video_id, need)

    records = []
    for c in contacts:
        records.append(clf.classify_contact(
            a.video_id, c["contact_frame"], c["side"], court, poses, shuttle, None,
            c["player_id"]))
        records[-1]["ground_truth_source_label"] = c["ground_truth_label"]

    sys.stdout.reconfigure(encoding="utf-8")
    payload = {
        "inference_version": INFERENCE_VERSION,
        "generated_at": _now(),
        "model": clf.describe(),
        "video_id": a.video_id,
        "contacts": len(contacts),
        "stats": clf.stats_dict(),
        "records": records,
    }
    if a.out:
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        with io.open(a.out, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=1, ensure_ascii=False)
    print(json.dumps({
        "model": clf.describe(),
        "video_id": a.video_id,
        "contacts": len(contacts),
        "stats": clf.stats_dict(),
        "sample_records": [
            {k: r[k] for k in ("video_id", "contact_frame", "player_id",
                               "source_dataset", "stroke_label", "confidence",
                               "model_version", "classification_mode", "status")}
            for r in records[:max(0, a.limit)]],
        "written": a.out,
    }, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
