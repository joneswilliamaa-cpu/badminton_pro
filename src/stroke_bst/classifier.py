"""
BSTStrokeClassifier (`bst_stroke_classifier/1`): the BST (Badminton Stroke-type Transformer)
model as an ISOLATED, DISABLED, reversible stroke-classification component.

STATE TODAY: INTEGRATED_DISABLED, and pretrained inference is NOT operational.
    No checkpoint is registered. The official weights are published only as Google Drive folders
    with no checksums and no stated terms, and were trained on ShuttleSet / BadmintonDB broadcast
    footage this project has not cleared (reports/BST_STROKE_CLASSIFIER_INTEGRATION.md). Until the
    owner registers a verified checkpoint in config/bst_stroke_classifier.json, every result is
    DISABLED, MODEL_UNAVAILABLE or INSUFFICIENT_INPUT - never a class.

WHAT IT IS
    contact events (the existing detector) -> windows (segmentation.py, upstream clip rules)
    -> stored perception records (pose, bbox, court homography, shuttle)
    -> upstream preprocessing (preprocessing.py, exact ports)
    -> input checks -> BST_CG_AP (model.py, vendored) -> one result per contact event.
Nothing in the perception pipeline, the router or a dashboard imports this package; disabled
or broken, it changes no existing output.

THE VIDEO CONTEXT (validated before anything else)
    {"fps": > 0, "width": int > 0, "height": int > 0, "match_format": "SINGLES"}
    BST was trained on SINGLES only (ShuttleSet, BadmintonDB) and its frame rule needs exactly two
    players on court. DOUBLES and UNKNOWN_FORMAT are refused - unknown fails closed, as
    streamlit_app/services/match_format_service.py does.

RESULT STATUSES (one per contact event)
    DISABLED                  the switch is off (the default)
    INSUFFICIENT_INPUT        the video context, the window or the inputs fail a check
    MODEL_UNAVAILABLE         inputs pass but no verified checkpoint loads (the reason is kept)
    UNKNOWN                   valid inference whose arg-max is BST's own "unknown" class
    AMBIGUOUS                 valid inference whose top-2 margin is below an OWNER-set margin
                              (unset by default, so never emitted today)
    CANDIDATE_CLASSIFICATION  valid inference on a candidate (unvalidated) contact event
    ERROR                     an exception or a non-finite model output, contained
There is no CONFIRMED status: it would need a validation on authorised, labelled project data
that does not exist. `class_id` and `confidence` are set ONLY after real inference;
`confidence` is the softmax maximum, uncalibrated.

THE INPUT CHECKS (engineering defaults in the config - they gate, they are not validated)
    valid-frame fraction, the longest run of failed frames, the shuttle-detected fraction, and
    PLAYER ISOLATION: each slot (TOP, BOTTOM) must hold ONE tracker id across every valid frame
    of the window, and the two must differ. A track switch, a missing id or a third in-court
    person stops the event - frames of different players are never mixed in one slot.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import os
import re
import threading
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

import numpy as np

from src.stroke_bst import labels as L
from src.stroke_bst import preprocessing as PP
from src.stroke_bst import segmentation as SEG

VERSION = "bst_stroke_classifier/1"
RESULT_SCHEMA = "bst_stroke_result/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(ROOT, "config", "bst_stroke_classifier.json")
ARCHITECTURE = "BST_CG_AP"

DISABLED = "DISABLED"
INSUFFICIENT_INPUT = "INSUFFICIENT_INPUT"
MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
UNKNOWN = "UNKNOWN"
AMBIGUOUS = "AMBIGUOUS"
CANDIDATE = "CANDIDATE_CLASSIFICATION"
ERROR = "ERROR"
STATUSES = (DISABLED, INSUFFICIENT_INPUT, MODEL_UNAVAILABLE, UNKNOWN, AMBIGUOUS, CANDIDATE, ERROR)
NEVER_EMITTED = ("CONFIRMED_CLASSIFICATION",)
SINGLES = "SINGLES"

CHECKPOINT_FIELDS = ("path", "sha256", "size_bytes", "source_url", "upstream_commit",
                     "licence_evidence", "owner_approval_reference")
VARIANT_SEQ = {"middle_in_a_sec": 30, "between_2_hits_with_max_limits": 100}
DEFAULT_QUALITY = {"min_valid_frame_fraction": 0.8, "max_failed_run_seconds": 0.25,
                   "min_shuttle_frame_fraction": 0.5, "min_pose_status": "MEDIUM",
                   "ambiguous_if_top2_margin_below": None}

_MODEL_CACHE: Dict[tuple, Any] = {}
_CACHE_LOCK = threading.Lock()


# ------------------------------------------------------------------ configuration
def load_config(path: str = CONFIG_PATH) -> Dict[str, Any]:
    """Fail CLOSED: a missing, unreadable or malformed file, or any problem below, means
    disabled - with the reasons kept in `config_problems`."""
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            raise ValueError("not an object")
    except (OSError, ValueError) as exc:
        return {"enabled": False, "variant": {}, "checkpoint": None, "device": "cpu",
                "batch_size": 1, "quality": dict(DEFAULT_QUALITY),
                "config_problems": ["CONFIG_UNREADABLE:%s" % type(exc).__name__]}
    cfg = {"variant": {}, "checkpoint": None, "device": "cpu", "batch_size": 16, **raw}
    cfg["quality"] = {**DEFAULT_QUALITY, **{k: v for k, v in (raw.get("quality") or {}).items()
                                           if k in DEFAULT_QUALITY}}
    problems = []
    if not isinstance(cfg.get("enabled"), bool):
        problems.append("ENABLED_NOT_A_BOOLEAN")
    v = cfg.get("variant") or {}
    if cfg.get("enabled") is True:
        if v.get("architecture") != ARCHITECTURE:
            problems.append("ARCHITECTURE_NOT_SUPPORTED:%s" % v.get("architecture"))
        if v.get("taxonomy") not in L.TAXONOMIES:
            problems.append("TAXONOMY_UNKNOWN:%s" % v.get("taxonomy"))
        if v.get("pose_style") not in PP.POSE_STYLES:
            problems.append("POSE_STYLE_NOT_SUPPORTED:%s" % v.get("pose_style"))
        if v.get("segmentation") not in SEG.STRATEGIES:
            problems.append("SEGMENTATION_UNKNOWN:%s" % v.get("segmentation"))
        elif v.get("seq_len") != VARIANT_SEQ[v["segmentation"]]:
            problems.append("SEQ_LEN_DOES_NOT_MATCH_THE_SEGMENTATION")
    if cfg.get("device") not in ("cpu", "cuda", "auto"):
        problems.append("DEVICE_NOT_SUPPORTED:%s" % cfg.get("device"))
    b = cfg.get("batch_size")
    if not isinstance(b, int) or isinstance(b, bool) or not 1 <= b <= 256:
        problems.append("BATCH_SIZE_INVALID")
    q = cfg["quality"]
    for k in ("min_valid_frame_fraction", "min_shuttle_frame_fraction"):
        if not isinstance(q[k], (int, float)) or not 0 <= q[k] <= 1:
            problems.append("QUALITY_INVALID:%s" % k)
    if not isinstance(q["max_failed_run_seconds"], (int, float)) or q["max_failed_run_seconds"] < 0:
        problems.append("QUALITY_INVALID:max_failed_run_seconds")
    if q["min_pose_status"] not in PP.POSE_STATUS_RANK:
        problems.append("QUALITY_INVALID:min_pose_status")
    m = q["ambiguous_if_top2_margin_below"]
    if m is not None and (not isinstance(m, (int, float)) or not 0 < m < 1):
        problems.append("QUALITY_INVALID:ambiguous_if_top2_margin_below")
    if problems:
        cfg["enabled"] = False
    cfg["config_problems"] = problems
    return cfg


def validate_video(video: Dict[str, Any]) -> List[str]:
    """Reasons the video context cannot be used; empty when it can."""
    if not isinstance(video, dict):
        return ["VIDEO_CONTEXT_MISSING"]
    out = []
    fps = video.get("fps")
    if not isinstance(fps, (int, float)) or isinstance(fps, bool) or not math.isfinite(fps) \
            or fps <= 0:
        out.append("INVALID_FPS")
    for k in ("width", "height"):
        v = video.get(k)
        if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
            out.append("INVALID_FRAME_SIZE:%s" % k)
    if video.get("match_format") != SINGLES:
        out.append("MATCH_FORMAT_NOT_SINGLES:%s" % video.get("match_format"))
    return out


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _timestamp(rec: Optional[Dict[str, Any]]) -> Optional[float]:
    t = (rec or {}).get("timestamp_seconds")
    return float(t) if isinstance(t, (int, float)) and not isinstance(t, bool) else None


# ------------------------------------------------------------------ the classifier
class BSTStrokeClassifier:
    def __init__(self, config: Optional[Dict[str, Any]] = None, config_path: str = CONFIG_PATH):
        self.cfg = config if config is not None else load_config(config_path)
        self.model = None
        self.load_problem: Optional[str] = None
        self.checkpoint_sha256: Optional[str] = None
        self.device: Optional[str] = None

    # ---- checkpoint
    def validate_checkpoint(self, _keep_state: bool = False) -> Dict[str, Any]:
        """Every reason the registered checkpoint may not be used. The weights are read only with
        weights_only=True; seq_len, input width and class count are derived FROM THE TENSORS and
        compared with the declared variant; the keys must match the vendored model exactly."""
        ck, v = self.cfg.get("checkpoint"), self.cfg.get("variant") or {}
        if not isinstance(ck, dict):
            return {"ok": False, "reasons": ["NO_CHECKPOINT_REGISTERED"]}
        reasons = ["CHECKPOINT_RECORD_MISSING:%s" % k for k in CHECKPOINT_FIELDS
                   if ck.get(k) in (None, "")]
        if ck.get("sha256") and not re.fullmatch(r"[0-9a-f]{64}", str(ck["sha256"])):
            reasons.append("CHECKPOINT_SHA256_MALFORMED")
        from src.stroke_bst import model as M
        if ck.get("upstream_commit") and ck["upstream_commit"] != M.UPSTREAM_COMMIT:
            reasons.append("UPSTREAM_COMMIT_DIFFERS_FROM_THE_VENDORED_CODE")
        if reasons:
            return {"ok": False, "reasons": reasons}
        path = ck["path"] if os.path.isabs(ck["path"]) else os.path.join(ROOT, ck["path"])
        if not os.path.isfile(path):
            return {"ok": False, "reasons": ["CHECKPOINT_FILE_MISSING"]}
        if os.path.getsize(path) != ck["size_bytes"]:
            return {"ok": False, "reasons": ["CHECKPOINT_SIZE_MISMATCH"]}
        digest = _sha256(path)
        if digest != ck["sha256"]:
            return {"ok": False, "reasons": ["CHECKPOINT_SHA256_MISMATCH"], "sha256": digest}
        import torch
        try:
            state = torch.load(path, map_location="cpu", weights_only=True)
        except Exception as exc:                                      # noqa: BLE001
            return {"ok": False, "reasons": ["CHECKPOINT_NOT_A_SAFE_STATE_DICT:%s"
                                             % type(exc).__name__]}
        if not isinstance(state, dict) or not state or \
                not all(isinstance(t, torch.Tensor) for t in state.values()):
            return {"ok": False, "reasons": ["CHECKPOINT_NOT_A_STATE_DICT_OF_TENSORS"]}
        try:
            derived = {"seq_len": int(state["embedding_tem"].shape[1]) - 1,
                       "in_dim": int(state["tcn_pose.net.0.weight"].shape[1]),
                       "n_class": int(state["mlp_head.mlp.mlp.3.weight"].shape[0])}
        except (KeyError, IndexError) as exc:
            return {"ok": False, "reasons": ["NOT_A_BST_CG_AP_STATE_DICT:%s" % exc]}
        want = {"seq_len": v.get("seq_len"),
                "in_dim": PP.in_dim(v["pose_style"]) if v.get("pose_style") in PP.POSE_STYLES
                else None,
                "n_class": L.N_CLASSES.get(v.get("taxonomy"))}
        reasons = ["%s_MISMATCH:checkpoint=%s,config=%s" % (k.upper(), derived[k], want[k])
                   for k in derived if derived[k] != want[k]]
        if not reasons:
            probe = M.build(derived["in_dim"], derived["seq_len"], derived["n_class"])
            expected = probe.state_dict()
            missing = sorted(set(expected) - set(state))
            unexpected = sorted(set(state) - set(expected))
            shapes = [k for k in expected if k in state and expected[k].shape != state[k].shape]
            if missing or unexpected or shapes:
                reasons.append("STATE_DICT_DIFFERS:missing=%d,unexpected=%d,shape=%d"
                               % (len(missing), len(unexpected), len(shapes)))
            elif not all(torch.isfinite(t).all() for t in state.values()
                         if t.dtype.is_floating_point):
                reasons.append("CHECKPOINT_HAS_NON_FINITE_WEIGHTS")
        out = {"ok": not reasons, "reasons": reasons, "derived": derived, "sha256": digest}
        if _keep_state and not reasons:
            out["state"] = state
        return out

    def load_model(self) -> bool:
        """Once per process per (checkpoint, device), in eval mode. Never raises; the reason is
        kept in `load_problem`."""
        if self.model is not None:
            return True
        if not self.cfg.get("enabled"):
            self.load_problem = DISABLED
            return False
        try:
            check = self.validate_checkpoint(_keep_state=True)
            if not check["ok"]:
                self.load_problem = ",".join(check["reasons"])
                return False
            import torch
            dev = self.cfg.get("device")
            if dev == "auto":
                dev = "cuda" if torch.cuda.is_available() else "cpu"
            if dev == "cuda" and not torch.cuda.is_available():
                self.load_problem = "CUDA_REQUESTED_BUT_UNAVAILABLE"
                return False
            key = (check["sha256"], dev)
            with _CACHE_LOCK:
                if key not in _MODEL_CACHE:
                    from src.stroke_bst import model as M
                    d = check["derived"]
                    net = M.build(d["in_dim"], d["seq_len"], d["n_class"])
                    net.load_state_dict(check["state"], strict=True)
                    _MODEL_CACHE[key] = net.to(dev).eval()
                self.model = _MODEL_CACHE[key]
            self.device, self.checkpoint_sha256 = dev, check["sha256"]
            return True
        except Exception as exc:                                      # noqa: BLE001
            self.load_problem = "LOAD_FAILED:%s" % type(exc).__name__
            return False

    # ---- inputs
    def prepare_sequence(self, records_by_frame: Dict[int, Dict[str, Any]],
                         window: Dict[str, Any], video: Dict[str, Any]) -> Dict[str, Any]:
        """Window -> model tensors and the input-quality report. It refuses (tensors None) rather
        than repairs: no interpolation, no invented frame, no mixed players."""
        out = {"quality": None, "reasons": validate_video(video), "tensors": None,
               "slot_track_ids": (None, None)}
        if out["reasons"]:
            return out
        fps, q = float(video["fps"]), self.cfg["quality"]
        start, end = window.get("start"), window.get("end")
        longest = int(fps * 3 // 2) * 2 + int(fps // 2)              # upstream's widest window
        if not (isinstance(start, int) and isinstance(end, int)) or end <= start \
                or end - start > longest + 1:
            out["reasons"] = ["WINDOW_INVALID"]
            return out
        frames = [PP.frame_inputs(records_by_frame.get(f), video["width"], video["height"],
                                  min_pose_status=q["min_pose_status"])
                  for f in range(start, end)]
        n = len(frames)
        valid = [f for f in frames if f["ok"]]
        failed = collections.Counter(f["reason"] for f in frames if not f["ok"])
        shuttle_frac = (sum(f["shuttle_present"] for f in valid) / len(valid)) if valid else 0.0
        max_failed = PP.longest_run([not f["ok"] for f in frames])
        top = {f["track_ids"][0] for f in valid}
        bottom = {f["track_ids"][1] for f in valid}
        out["quality"] = {
            "frames": n, "valid_frames": len(valid),
            "valid_frame_fraction": round(len(valid) / n, 4),
            "longest_failed_run_frames": max_failed,
            "shuttle_detected_fraction": round(shuttle_frac, 4),
            "failed_frame_reasons": dict(failed),
            "court_geometry_valid": failed.get(PP.F_COURT, 0) == 0,
            "pose_valid": failed.get(PP.F_POSE, 0) == 0 and failed.get(PP.F_PLAYERS, 0) == 0,
            "shuttle_valid": bool(valid) and shuttle_frac >= q["min_shuttle_frame_fraction"],
            "track_ids": {"top": sorted(map(str, top)), "bottom": sorted(map(str, bottom))},
            "interpolated_frames": 0}
        reasons = []
        if len(valid) / n < q["min_valid_frame_fraction"]:
            reasons.append("TOO_FEW_VALID_FRAMES")
        if max_failed > int(round(fps * q["max_failed_run_seconds"])):
            reasons.append("FAILED_RUN_TOO_LONG")
        if valid and not out["quality"]["shuttle_valid"]:
            reasons.append("TOO_FEW_SHUTTLE_DETECTIONS")
        if None in top or None in bottom:
            reasons.append("TRACK_IDENTITY_UNKNOWN")
        elif len(top) > 1 or len(bottom) > 1:
            reasons.append("TRACK_CHANGED_IN_WINDOW")
        elif top and top == bottom:
            reasons.append("SAME_TRACK_IN_BOTH_SLOTS")
        if len(top) == 1 and len(bottom) == 1:
            out["slot_track_ids"] = (next(iter(top)), next(iter(bottom)))
        out["reasons"] = reasons
        if reasons:
            return out
        v = self.cfg["variant"]
        joints, pos, shuttle = PP.sequence_arrays(frames)
        joints, pos, shuttle, vlen = PP.make_seq_len_same(v["seq_len"], joints, pos, shuttle)
        out["tensors"] = {"pose": PP.pose_features(joints, v["pose_style"])[None],
                          "pos": pos.astype(np.float32)[None],
                          "shuttle": shuttle.astype(np.float32)[None],
                          "video_len": np.array([vlen], dtype=np.int64)}
        return out

    # ---- inference
    def classify_sequence(self, tensors: Sequence[Dict[str, np.ndarray]]) -> np.ndarray:
        """Logits (n, n_class) for prepared sequences, in one batch. Needs a loaded model."""
        if self.model is None:
            raise RuntimeError("model not loaded")
        import torch
        cat = {k: np.concatenate([t[k] for t in tensors]) for k in tensors[0]}
        with torch.inference_mode():
            logits = self.model(torch.from_numpy(cat["pose"]).to(self.device),
                                torch.from_numpy(cat["shuttle"]).to(self.device),
                                torch.from_numpy(cat["pos"]).to(self.device),
                                torch.from_numpy(cat["video_len"]).to(self.device))
        return logits.float().cpu().numpy()

    def predict_with_confidence(self, logits: np.ndarray) -> Dict[str, Any]:
        """One row of logits -> class, BST label and the softmax maximum. Refuses a non-finite
        row rather than turn it into a confidence."""
        logits = np.asarray(logits, dtype=np.float64)
        if logits.ndim != 1 or not np.isfinite(logits).all():
            raise ValueError("NON_FINITE_MODEL_OUTPUT")
        z = np.exp(logits - logits.max())
        p = z / z.sum()
        order = np.argsort(-p, kind="stable")
        cid = int(order[0])
        return {"class_id": cid, **L.describe(self.cfg["variant"]["taxonomy"], cid),
                "confidence": float(p[cid]),
                "top2_margin": float(p[order[0]] - p[order[1]]) if len(p) > 1 else None,
                "top3": [{"class_id": int(i), "probability": round(float(p[i]), 4)}
                         for i in order[:3]]}

    def health_check(self) -> Dict[str, Any]:
        loaded = self.load_model() if self.cfg.get("enabled") else False
        return {"version": VERSION, "enabled": bool(self.cfg.get("enabled")),
                "config_problems": list(self.cfg.get("config_problems") or []),
                "model_loaded": loaded,
                "load_problem": None if loaded else (self.load_problem or DISABLED),
                "checkpoint_sha256": self.checkpoint_sha256, "device": self.device,
                "pretrained_inference_operational": loaded,
                "status": "OPERATIONAL" if loaded else "NOT_OPERATIONAL"}

    # ---- results
    def _result(self, window, records_by_frame, status, prep=None, pred=None, reasons=()):
        v = self.cfg.get("variant") or {}
        slots = (prep or {}).get("slot_track_ids") or (None, None)
        side = (pred or {}).get("hitter_side")
        start, end = window.get("start"), window.get("end")
        rbf = records_by_frame or {}
        return {"schema": RESULT_SCHEMA, "model_id": "bst", "architecture": ARCHITECTURE,
                "taxonomy": v.get("taxonomy"), "status": status,
                "event_id": window.get("event_id"), "event_frame": window.get("frame_index"),
                "event_timestamp_seconds": (window.get("time") or {}).get("t"),
                "window": {"start_frame": start, "end_frame_exclusive": end,
                           "start_timestamp_seconds": _timestamp(rbf.get(start)),
                           "last_timestamp_seconds": _timestamp(rbf.get(end - 1))
                           if isinstance(end, int) else None,
                           "segmentation": window.get("strategy"),
                           "neighbours_used": window.get("neighbours_used")},
                "contact": {"status": window.get("contact_status"), "validated": False},
                "track_ids": {"top": slots[0], "bottom": slots[1]},
                "hitter_side": side,
                "hitter_track_id": {"TOP": slots[0], "BOTTOM": slots[1]}.get(side),
                "class_id": (pred or {}).get("class_id"),
                "stroke_label": (pred or {}).get("label"),
                "stroke_label_source": (pred or {}).get("source_label"),
                "confidence": (pred or {}).get("confidence"),
                "confidence_kind": "softmax_maximum_uncalibrated" if pred else None,
                "top2_margin": (pred or {}).get("top2_margin"),
                "top3": (pred or {}).get("top3"),
                "checkpoint_sha256": self.checkpoint_sha256 if pred else None,
                "production_taxonomy_label": None,
                "production_mapping": "NOT_MAPPED",
                "input_quality": (prep or {}).get("quality"),
                "reasons": [r for r in list(reasons) + list((prep or {}).get("reasons") or [])
                            if r]}

    def _before_model(self, records_by_frame, window, video):
        """(result, None) when the event ends before the model, else (None, prep)."""
        if not self.cfg.get("enabled"):
            return self._result(window, records_by_frame, DISABLED,
                                reasons=self.cfg.get("config_problems") or []), None
        prep = self.prepare_sequence(records_by_frame, window, video)
        if prep["tensors"] is None:
            return self._result(window, records_by_frame, INSUFFICIENT_INPUT, prep), None
        if not self.load_model():
            return self._result(window, records_by_frame, MODEL_UNAVAILABLE, prep,
                                reasons=[self.load_problem]), None
        return None, prep

    def _after_model(self, records_by_frame, window, prep, logits_row):
        try:
            pred = self.predict_with_confidence(logits_row)
        except ValueError as exc:
            return self._result(window, records_by_frame, ERROR, prep, reasons=[str(exc)])
        margin = self.cfg["quality"]["ambiguous_if_top2_margin_below"]
        status = UNKNOWN if pred["unknown"] else (
            AMBIGUOUS if margin is not None and pred["top2_margin"] is not None
            and pred["top2_margin"] < margin else CANDIDATE)
        return self._result(window, records_by_frame, status, prep, pred,
                            reasons=["CONTACT_DETECTION_NOT_VALIDATED",
                                     "MODEL_NOT_VALIDATED_ON_PROJECT_DATA"])

    def classify_event(self, records_by_frame: Dict[int, Dict[str, Any]],
                       window: Dict[str, Any], video: Dict[str, Any]) -> Dict[str, Any]:
        return self.classify_events([(records_by_frame, window)], video)[0]

    def classify_events(self, items: Sequence[Tuple[Dict[int, Dict[str, Any]], Dict[str, Any]]],
                        video: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Several events, the model run in ONE batch. An exception anywhere becomes ERROR
        results for the events concerned; it never propagates."""
        results: List[Optional[Dict[str, Any]]] = [None] * len(items)
        ready = []
        for i, (rbf, w) in enumerate(items):
            try:
                res, prep = self._before_model(rbf, w, video)
            except Exception as exc:                                  # noqa: BLE001
                res, prep = self._result(w, rbf, ERROR, reasons=[
                    "%s:%s" % (type(exc).__name__, str(exc)[:120])]), None
            if res is not None:
                results[i] = res
            else:
                ready.append((i, prep))
        if ready:
            try:
                logits = self.classify_sequence([p["tensors"] for _, p in ready])
                for (i, prep), row in zip(ready, logits):
                    results[i] = self._after_model(items[i][0], items[i][1], prep, row)
            except Exception as exc:                                  # noqa: BLE001
                for i, prep in ready:
                    results[i] = self._result(items[i][1], items[i][0], ERROR, prep, reasons=[
                        "%s:%s" % (type(exc).__name__, str(exc)[:120])])
        return results

    # ---- a whole video, streamed with bounded memory
    def stream(self, records: Iterable[Dict[str, Any]], contacts: Sequence[Dict[str, Any]],
               video: Dict[str, Any]) -> Iterator[Dict[str, Any]]:
        """One result per anchor contact (and nothing for the rest - see segmentation.plan),
        reading the records ONCE, in frame order. Only the frames a pending window still needs
        are kept, and at most `batch_size` events wait for the model: memory follows the window
        and the batch, not the video. Out-of-order and duplicate frames are dropped."""
        vreasons = validate_video(video)
        fps = float(video["fps"]) if "INVALID_FPS" not in vreasons else 30.0
        strategy = (self.cfg.get("variant") or {}).get("segmentation") or "middle_in_a_sec"
        windows = [{**w, "strategy": strategy} for w in SEG.plan(contacts, fps, strategy)["windows"]]
        pending = collections.deque(sorted(windows, key=lambda w: (w["end"], w["frame_index"])))
        batch_size = self.cfg.get("batch_size") if isinstance(self.cfg.get("batch_size"), int) \
            else 1
        buf: Dict[int, Dict[str, Any]] = {}
        queue: List[Tuple[Dict[int, Dict[str, Any]], Dict[str, Any]]] = []
        last = None
        for rec in records:
            f = rec.get("frame_index") if isinstance(rec, dict) else None
            if not isinstance(f, int) or isinstance(f, bool) or (last is not None and f <= last):
                continue
            last = f
            buf[f] = rec
            while pending and pending[0]["end"] <= f + 1:
                w = pending.popleft()
                queue.append(({k: buf[k] for k in range(w["start"], w["end"]) if k in buf}, w))
                if len(queue) >= batch_size:
                    yield from self.classify_events(queue, video)
                    queue = []
            keep_from = min((w["start"] for w in pending), default=f + 1)
            for k in [k for k in buf if k < keep_from]:
                del buf[k]
        while pending:
            w = pending.popleft()
            queue.append(({k: buf[k] for k in range(w["start"], w["end"]) if k in buf}, w))
            if len(queue) >= batch_size:
                yield from self.classify_events(queue, video)
                queue = []
        if queue:
            yield from self.classify_events(queue, video)
