"""
Regression tests for the shuttle threshold promotion 0.35 -> 0.55. No GPU, no weights.

The promotion is a ONE-VALUE configuration change, and these tests exist to prove that
it is exactly that: the value resolves to 0.55 everywhere production reads it, nothing
else moved, and no path can quietly fall back to the old value.

`test_no_hidden_production_path_uses_the_old_threshold` is the load-bearing one. A
threshold that is right in the YAML and wrong in a forgotten default is the failure mode
this whole exercise is guarding against.
"""
from __future__ import annotations

import ast
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import yaml

from src.config_validation import (PREVIOUS_SHUTTLE_THRESHOLD, PRODUCTION_DEFAULTS,
                                   ConfigError, apply_validated_thresholds,
                                   resolve_all, resolve_threshold, validate_threshold)
from src.schemas import perception_schema as S
from _runner import main

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CFG_PATH = os.path.join(ROOT, "config", "unified_pipeline.yaml")
NEW = 0.55


def load_cfg():
    with open(CFG_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


# ------------------------------------------------------------------ TEST 1
def test_default_production_configuration_resolves_to_055():
    cfg = load_cfg()
    v, src = resolve_threshold(cfg, "shuttle")
    assert v == NEW, f"production shuttle threshold is {v}, expected {NEW}"
    assert src == "config"
    assert cfg["shuttle"]["threshold"] == NEW


def test_documented_default_is_055_when_the_key_is_absent():
    """A missing key must take the documented default, never revert to 0.35."""
    assert PRODUCTION_DEFAULTS["shuttle"] == NEW
    v, src = resolve_threshold({"shuttle": {"enabled": True}}, "shuttle")
    assert v == NEW and src == f"default:{NEW}"
    v2, src2 = resolve_threshold({}, "shuttle")
    assert v2 == NEW and src2 == f"default:{NEW}"
    assert v != PREVIOUS_SHUTTLE_THRESHOLD


# ------------------------------------------------------------------ TEST 2
def test_explicit_configuration_overrides_the_default():
    v, src = resolve_threshold({"shuttle": {"threshold": 0.42}}, "shuttle")
    assert v == 0.42 and src == "config"
    # including back to the old value, if someone deliberately rolls back
    v2, _ = resolve_threshold({"shuttle": {"threshold": 0.35}}, "shuttle")
    assert v2 == 0.35, "an explicit rollback must still be honoured"


# ------------------------------------------------------------------ TEST 3
def test_invalid_threshold_fails_validation():
    bad = [(-1, "negative"), (1.2, "above one"), (float("nan"), "NaN"),
           (float("inf"), "inf"), (None, "null"), ("0.55", "string"),
           (True, "bool"), ([0.55], "list")]
    for value, why in bad:
        try:
            validate_threshold(value, "shuttle")
        except ConfigError:
            continue
        raise AssertionError(f"{why} value {value!r} was accepted")
    # and it must not silently become the old value
    try:
        resolve_threshold({"shuttle": {"threshold": None}}, "shuttle")
        raise AssertionError("null threshold was accepted")
    except ConfigError as e:
        assert "null" in str(e)


def test_valid_boundary_values_are_accepted():
    for v in (0.0, 0.5, 1.0, 0, 1):
        assert 0.0 <= validate_threshold(v, "shuttle") <= 1.0


# ------------------------------------------------------------------ TEST 4
def test_production_shuttle_adapter_receives_exactly_055():
    """
    The value must survive the whole config -> adapter path. ShuttleComponent is
    constructed without loading weights by stubbing the loader, so this runs on CPU.
    """
    import src.components.detectors as D
    cfg = load_cfg()
    apply_validated_thresholds(cfg)
    seen = {}

    def fake_loader(weights, resolution, num_queries, fp16, batch_size):
        seen.update(weights=weights, resolution=resolution,
                    num_queries=num_queries, batch_size=batch_size)
        return object()

    orig = D.load_rfdetr
    D.load_rfdetr = fake_loader
    try:
        comp = D.ShuttleComponent(cfg["shuttle"], fp16=False, chunk=8)
    finally:
        D.load_rfdetr = orig
    assert comp.threshold == NEW, f"adapter got {comp.threshold}"
    assert comp.meta["threshold"] == NEW, "manifest metadata disagrees with the adapter"
    # and the model itself is untouched by the promotion
    assert seen["resolution"] == 1024 and seen["num_queries"] == 10
    assert comp.tile == 256 and comp.overlap == 64 and comp.nms_iou == 0.45
    assert len(comp.origins) == 9


# ------------------------------------------------------------------ TEST 5
def test_no_hidden_production_path_uses_the_old_threshold():
    """
    Scan the production surface for a literal 0.35 that could act as a shuttle
    threshold. Benchmarks, tests and unrelated constants are excluded by name, and the
    exclusions are listed here so they stay visible rather than becoming a silent
    allow-list.
    """
    production_files = [
        os.path.join(ROOT, "config", "unified_pipeline.yaml"),
        os.path.join(ROOT, "src", "config_validation.py"),
        os.path.join(ROOT, "src", "unified_pipeline.py"),
        os.path.join(ROOT, "src", "components", "detectors.py"),
        os.path.join(ROOT, "src", "components", "rfdetr_backend.py"),
        os.path.join(ROOT, "scripts", "run_unified_pipeline.py"),
    ]
    offenders = []
    for p in production_files:
        if not os.path.exists(p):
            continue
        if p.endswith(".py"):
            # Parse the AST rather than grepping text. A comment or docstring that
            # explains the promotion mentions 0.35 legitimately; only an executable
            # numeric literal can actually be used as a threshold.
            tree = ast.parse(open(p, encoding="utf-8").read(), filename=p)
            for node in ast.walk(tree):
                if (isinstance(node, ast.Constant)
                        and isinstance(node.value, float)
                        and abs(node.value - PREVIOUS_SHUTTLE_THRESHOLD) < 1e-12):
                    # the named rollback constant is the one legitimate literal
                    parent_is_named_constant = any(
                        isinstance(a, ast.Assign)
                        and any(getattr(t, "id", None) == "PREVIOUS_SHUTTLE_THRESHOLD"
                                for t in a.targets)
                        and a.value is node
                        for a in ast.walk(tree))
                    if parent_is_named_constant:
                        continue
                    offenders.append(f"{os.path.basename(p)}:{node.lineno}: "
                                     f"literal {node.value}")
        else:
            y = yaml.safe_load(open(p, encoding="utf-8"))
            for sect, val in (y or {}).items():
                if isinstance(val, dict) and val.get("threshold") == \
                        PREVIOUS_SHUTTLE_THRESHOLD:
                    offenders.append(f"{os.path.basename(p)}: {sect}.threshold = "
                                     f"{PREVIOUS_SHUTTLE_THRESHOLD}")
    assert not offenders, "0.35 still reachable in production code:\n" + "\n".join(offenders)

    # and the fully resolved config contains it nowhere
    cfg = load_cfg()
    resolved = apply_validated_thresholds(cfg)
    assert resolved["shuttle"]["threshold"] == NEW
    assert json.dumps(resolved).find("0.35") == -1


# ------------------------------------------------------------------ TEST 6
def test_promotion_did_not_move_any_other_threshold():
    cfg = load_cfg()
    with open(os.path.join(ROOT, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    assert cfg["racket"]["threshold"] == 0.45, "racket threshold moved"
    assert cfg["detector_overrides"]["person_min_confidence"] == 0.10, "person moved"
    assert base["detector"]["min_confidence"] == 0.10
    assert base["tracker"]["high_confidence_threshold"] == 0.60
    assert base["tracker"]["new_track_confidence_threshold"] == 0.70
    assert base["tracker"]["max_lost_frames"] == 30
    assert base["tracker"]["match_iou_threshold"] == 0.20
    assert base["court"]["max_fit_residual_m"] == 0.50
    assert base["court"]["keypoint_confidence_floor"] == 0.15
    assert base["detection_recovery"]["min_iou_with_prediction"] == 0.15
    assert base["detection_recovery"]["max_frames_since_real_detection"] is None
    assert base["detection_recovery"]["ambiguity_rejection"] is False
    assert base["player_filter"]["promote_threshold"] == 0.60
    assert base["player_filter"]["demote_threshold"] == 0.30


def test_promotion_did_not_change_the_model_or_its_inference():
    cfg = load_cfg()
    s = cfg["shuttle"]
    assert s["weights"] == "runs/shuttle_medium_1024/checkpoint_best_total.pth"
    assert s["resolution"] == 1024 and s["num_queries"] == 10
    assert s["tile"] == 256 and s["overlap"] == 64 and s["nms_iou"] == 0.45
    assert s["frames_per_batch"] == 1
    r = cfg["racket"]
    assert r["weights"] == "runs/racket_medium_1152/checkpoint_best_total.pth"
    assert r["resolution"] == 1152 and r["num_queries"] == 20


# ------------------------------------------------------------------ TEST 7
def test_jsonl_schema_is_unchanged():
    assert S.SCHEMA_VERSION == "1.0", "schema version must not change for a config edit"
    rec = S.make_frame_record(
        video_id="v", frame_index=1, timestamp_seconds=0.033,
        court=S.make_court(False, reason_invalid="x"), players=[], rackets=[],
        shuttle=None,
        diagnostics={"court_status": "ok", "player_status": "ok",
                     "racket_status": "ok", "shuttle_status": "ok"})
    S.validate(rec)
    assert set(rec) == {"schema_version", "video_id", "frame_index",
                        "timestamp_seconds", "court", "players", "rackets", "shuttle",
                        "shot", "system", "diagnostics"}


# ------------------------------------------------------------------ TEST 8
def test_empty_shuttle_detections_are_valid_output():
    """
    A higher threshold produces more frames with no shuttle. That must be a normal,
    valid record - never a dropped frame and never a carried-forward stale detection.

    NOTE ON SHAPE: the validated schema represents "no shuttle" as `shuttle: null`, not
    as an empty list, because there is at most one shuttle. Changing it to a list would
    be a schema change, which the promotion's acceptance criteria forbid. The absence is
    explicit either way.
    """
    rec = S.make_frame_record(
        video_id="v", frame_index=99, timestamp_seconds=3.3,
        court=S.make_court(True, 0.9, homography=[[1, 0, 0], [0, 1, 0], [0, 0, 1]]),
        players=[S.make_player(1, (10, 10, 40, 90), 0.8, S.DETECTED, True)],
        rackets=[], shuttle=None,
        diagnostics={"court_status": "ok", "player_status": "ok",
                     "racket_status": "ok", "shuttle_status": "ok"})
    S.validate(rec)
    assert rec["shuttle"] is None
    assert rec["players"], "players must survive a frame with no shuttle"
    assert rec["frame_index"] == 99 and rec["timestamp_seconds"] == 3.3


# ------------------------------------------------------------------ TEST 9
def test_no_nan_confidence_values():
    o = S.make_object((1, 2, 3, 4), float("nan"))
    assert o["confidence"] is None, "NaN confidence must become null"
    rec = S.make_frame_record(
        video_id="v", frame_index=1, timestamp_seconds=0.0,
        court=S.make_court(False), players=[], rackets=[],
        shuttle=S.make_object((1, 2, 3, 4), 0.9),
        diagnostics={"court_status": "ok", "player_status": "ok",
                     "racket_status": "ok", "shuttle_status": "ok"})
    S.assert_no_nan(rec)


# ----------------------------------------------------------- provenance
def test_resolution_record_is_complete_for_the_manifest():
    cfg = load_cfg()
    r = resolve_all(cfg)
    for name in ("shuttle", "racket", "person"):
        assert name in r, f"{name} missing from the resolution record"
        assert "threshold" in r[name] and "source" in r[name]
        assert "documented_default" in r[name]
    assert r["shuttle"]["threshold"] == NEW


def test_previous_threshold_constant_is_named_not_guessed():
    assert PREVIOUS_SHUTTLE_THRESHOLD == 0.35
    assert PRODUCTION_DEFAULTS["shuttle"] != PREVIOUS_SHUTTLE_THRESHOLD


if __name__ == "__main__":
    main(dict(globals()), "test_shuttle_threshold_promotion")
