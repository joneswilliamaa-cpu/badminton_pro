"""
PLAYER_IDENTITY_APPEARANCE tests.

Mostly refusals. The dangerous failures of an appearance subsystem all look the same from
outside: a confident attribute that nothing observed. A missing jersey number is
recoverable; a wrong one attached to the wrong track is not.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import glob
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from src.components import jersey_color_detector as JC                   # noqa: E402
from src.components import jersey_number_detector as JN                  # noqa: E402
from src.components import player_appearance_embedding as AE             # noqa: E402
from src.components import player_crop_service as PC                     # noqa: E402
from src.components import player_identity_appearance as PIA             # noqa: E402
from src.components import player_identity_evidence as EV                # noqa: E402
from src.components import player_identity_llm as PL                     # noqa: E402
from src.components import player_identity_registry as PR                # noqa: E402
from src.components import shoe_color_detector as SHC                    # noqa: E402
from src.components import shorts_color_detector as SC                   # noqa: E402
from src.config_validation import ConfigError                            # noqa: E402
from src.config_validation import (                                      # noqa: E402
    resolve_player_identity_appearance_config as RESOLVE)
from src.eval import player_identity_evaluation as PIE                   # noqa: E402


def _refuses(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except Exception:
        return True
    return False


def _solid(h, w, bgr):
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[:, :] = bgr
    return img


def _noisy(h, w, bgr, seed=0):
    """Solid colour with deterministic texture, so blur variance is not zero."""
    rng = np.random.default_rng(seed)
    img = _solid(h, w, bgr).astype(np.int16)
    img += rng.integers(-18, 19, size=img.shape, dtype=np.int16)
    return np.clip(img, 0, 255).astype(np.uint8)


def _pose(x1, y1, x2, y2, conf=0.9):
    """A plausible upright pose inside a box, in the dict form the pipeline emits."""
    w, h = x2 - x1, y2 - y1
    pts = [{"x": x1 + w / 2, "y": y1 + 0.05 * h, "confidence": conf}] * 5
    pts += [{"x": x1 + 0.25 * w, "y": y1 + 0.22 * h, "confidence": conf},
            {"x": x1 + 0.75 * w, "y": y1 + 0.22 * h, "confidence": conf}]
    pts += [{"x": x1, "y": y1, "confidence": 0.1}] * 4
    pts += [{"x": x1 + 0.30 * w, "y": y1 + 0.52 * h, "confidence": conf},
            {"x": x1 + 0.70 * w, "y": y1 + 0.52 * h, "confidence": conf},
            {"x": x1 + 0.30 * w, "y": y1 + 0.75 * h, "confidence": conf},
            {"x": x1 + 0.70 * w, "y": y1 + 0.75 * h, "confidence": conf},
            {"x": x1 + 0.30 * w, "y": y1 + 0.96 * h, "confidence": conf},
            {"x": x1 + 0.70 * w, "y": y1 + 0.96 * h, "confidence": conf}]
    return {"keypoints": pts[:17], "status": "MEASURED"}


# Files in this directory that are reports ABOUT runs, not runs. Selecting by "last
# alphabetically" picked verification.json and the tests then asserted against a document
# with no records - a helper that silently loads the wrong file makes every test using it
# meaningless.
_NOT_RUNS = ("verification.json", "negative_control.json")


def _real_run():
    """The most recent actual identity run, or None. Never a report about one."""
    files = [p for p in sorted(glob.glob(os.path.join(
        ROOT, "outputs", "player_identity", "*.json")))
        if os.path.basename(p) not in _NOT_RUNS]
    for path in reversed(files):
        try:
            with io.open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and "records" in doc:
            return doc
    return None


# ==================================================== 1. schema and evidence
def test_01_validated_cannot_be_constructed_by_an_extractor():
    """Consistency is evidence about the extractor, not about the world."""
    assert _refuses(EV.attribute, "shirt_color", "BLACK", EV.VALIDATED, 0.99,
                    "v:1", [0, 10], "m", "v1")


def test_02_a_non_value_bearing_status_carries_no_value():
    for status in (EV.UNAVAILABLE, EV.AMBIGUOUS, EV.REJECTED, EV.NOT_MEASURED,
                   EV.NOT_VALIDATED):
        assert _refuses(EV.attribute, "shoe_color", "BLACK", status, 0.9,
                        "v:1", [0, 1], "m", "v1"), status


def test_03_unavailable_is_not_zero_and_not_empty_string():
    a = EV.unavailable("jersey_number", "v:1", "not legible", "ocr", "v1")
    assert a["value"] is None
    assert a["value"] not in (0, -1, "", "unknown")


def test_04_a_measured_attribute_must_carry_a_value():
    assert _refuses(EV.attribute, "shirt_color", None, EV.MEASURED, 0.9,
                    "v:1", [0, 1], "m", "v1")


def test_05_every_attribute_carries_the_required_fields():
    a = EV.attribute("shirt_color", "BLACK", EV.MEASURED, 0.9, "vid:1", [0, 10],
                     "HSV", "v1")
    for f in EV.REQUIRED_FIELDS:
        assert f in a, f
    assert EV.check(a) == []


def test_06_no_evidence_id_means_it_cannot_be_published():
    a = EV.attribute("shirt_color", "BLACK", EV.MEASURED, 0.9, "vid:1", [0, 10],
                     "HSV", "v1")
    del a["evidence_id"]
    assert any("evidence_id" in p for p in EV.check(a))


def test_07_a_colour_outside_the_vocabulary_is_rejected():
    a = EV.attribute("shirt_color", "TEAL", EV.MEASURED, 0.9, "vid:1", [0, 1],
                     "HSV", "v1")
    assert any("vocabulary" in p for p in EV.check(a))


def test_08_an_unscoped_track_id_is_refused():
    """An unscoped id lets one video's appearance attach to another video's player."""
    assert _refuses(EV.attribute, "shirt_color", "BLACK", EV.MEASURED, 0.9,
                    "track_1", [0, 1], "m", "v1")


def test_09_confidence_never_upgrades_a_status():
    assert _refuses(EV.assert_no_upgrade, EV.MEASURED, EV.VALIDATED)
    assert _refuses(EV.assert_no_upgrade, EV.AMBIGUOUS, EV.MEASURED)
    EV.assert_no_upgrade(EV.MEASURED, EV.UNAVAILABLE)


def test_10_propagation_takes_the_weakest_input():
    assert EV.propagate([EV.MEASURED, EV.AMBIGUOUS], EV.MEASURED) == EV.AMBIGUOUS
    assert EV.propagate([EV.MEASURED, EV.MEASURED], EV.MEASURED) == EV.MEASURED


def test_11_validation_requires_independent_human_ground_truth():
    a = EV.attribute("jersey_number", 18, EV.MEASURED, 0.95, "v:1", [0, 9], "ocr", "v1")
    out = EV.validate_against_ground_truth(
        a, {"reviewers": ["r1"], "protocol_version": "p", "adjudication": "none"},
        policy_locked=True, matches=True)
    assert out["status"] == EV.NOT_VALIDATED
    assert any("2 independent reviewers" in p for p in out["validation_refused"])


def test_12_ground_truth_derived_from_the_extractor_is_refused():
    a = EV.attribute("jersey_number", 18, EV.MEASURED, 0.95, "v:1", [0, 9], "ocr", "v1")
    out = EV.validate_against_ground_truth(
        a, {"reviewers": ["r1", "r2"], "protocol_version": "p",
            "adjudication": "done", "source": "easyocr predictions"},
        policy_locked=True, matches=True)
    assert out["status"] == EV.NOT_VALIDATED
    assert any("model artefact" in p for p in out["validation_refused"])


# ==================================================== 2. configuration
def test_13_the_component_defaults_to_disabled():
    cfg = RESOLVE({})
    assert cfg["enabled"] is False
    assert cfg["mode"] == "experimental" and cfg["action"] == "observe"


def test_14_production_mode_is_refused_with_its_requirements():
    try:
        RESOLVE({"player_identity_appearance": {"enabled": True, "mode": "production"}})
    except ConfigError as exc:
        assert "ground truth" in str(exc)
        return
    raise AssertionError("production mode was accepted")


def test_15_every_bypass_key_is_refused_by_name():
    for key in PIA.REFUSED_CONFIG_KEYS:
        assert _refuses(RESOLVE,
                        {"player_identity_appearance": {key: True}}), key


def test_16_an_emitting_action_is_refused():
    for action in PIA.REFUSED_ACTIONS:
        assert _refuses(RESOLVE,
                        {"player_identity_appearance": {"action": action}}), action


def test_17_an_unknown_key_is_an_error_not_ignored():
    assert _refuses(RESOLVE, {"player_identity_appearance": {"typo": 1}})


def test_18_cross_video_is_off_by_default():
    assert RESOLVE({})["allow_cross_video"] is False


# ==================================================== 3. crops and quality
def test_19_an_unusable_crop_is_never_read():
    """A 14px blur still yields a histogram and an OCR guess. Both are meaningless."""
    frame = _solid(200, 200, (30, 30, 30))
    rec = PC.make_crops(frame, [10, 10, 22, 30], None, "vid", 1, 1, 0.0, 0.9)
    assert rec["crop_quality"] == PC.UNUSABLE
    assert PC.usable(rec) is False


def test_20_a_good_crop_is_graded_good():
    frame = _noisy(400, 400, (40, 40, 40), seed=1)
    rec = PC.make_crops(frame, [50, 50, 150, 350], None, "vid", 1, 1, 0.0, 0.9)
    assert rec["crop_quality"] in (PC.GOOD, PC.DEGRADED)
    assert PC.usable(rec) is True


def test_21_crops_are_deterministic():
    frame = _noisy(400, 400, (40, 60, 80), seed=2)
    a = PC.make_crops(frame, [50, 50, 150, 350], None, "vid", 1, 1, 0.0, 0.9)
    b = PC.make_crops(frame, [50, 50, 150, 350], None, "vid", 1, 1, 0.0, 0.9)
    assert a["crops"]["full"]["crop_digest"] == b["crops"]["full"]["crop_digest"]


def test_22_every_crop_carries_provenance():
    frame = _noisy(400, 400, (40, 60, 80), seed=3)
    rec = PC.make_crops(frame, [50, 50, 150, 350], None, "vid", 1, 7, 1.25, 0.8)
    for f in ("video_id", "track_id", "frame_index", "timestamp", "bounding_box",
              "crop_quality", "visibility", "occlusion_status"):
        assert f in rec, f
    assert rec["crops"]["full"]["crop_digest"]
    assert rec["source_frame_unmodified"] is True


def test_23_the_source_frame_is_never_modified():
    frame = _noisy(300, 300, (10, 200, 10), seed=4)
    before = frame.copy()
    PC.make_crops(frame, [20, 20, 120, 280], None, "vid", 1, 1, 0.0, 0.9)
    assert np.array_equal(frame, before)


def test_24_pose_regions_are_labelled_differently_from_the_fallback():
    """A reader must be able to tell an anatomical region from a guessed rectangle."""
    frame = _noisy(400, 400, (40, 40, 40), seed=5)
    with_pose = PC.make_crops(frame, [50, 50, 150, 350], _pose(50, 50, 150, 350),
                              "vid", 1, 1, 0.0, 0.9)
    without = PC.make_crops(frame, [50, 50, 150, 350], None, "vid", 1, 1, 0.0, 0.9)
    assert with_pose["region_methods"]["torso"] == "POSE_SHOULDERS_TO_HIPS"
    assert without["region_methods"]["torso"] == "BOX_FRACTION_FALLBACK"


def test_25_a_shoe_region_exists_only_with_ankle_keypoints():
    frame = _noisy(400, 400, (40, 40, 40), seed=6)
    without = PC.make_crops(frame, [50, 50, 150, 350], None, "vid", 1, 1, 0.0, 0.9)
    assert without["region_methods"]["shoes"] == "UNAVAILABLE_NO_ANKLE_KEYPOINTS"


def test_26_a_degenerate_box_is_refused():
    frame = _solid(200, 200, (30, 30, 30))
    rec = PC.make_crops(frame, [50, 50, 50, 50], None, "vid", 1, 1, 0.0, 0.9)
    assert rec["available"] is False


# ==================================================== 4. colour
def test_27_a_solid_colour_is_measured():
    out = JC.detect(_noisy(120, 80, (200, 30, 30), seed=7))     # BGR blue
    assert out["status"] == "MEASURED" and out["value"] == "BLUE"


def test_28_a_two_tone_garment_is_multicolor_not_a_coin_toss():
    img = np.zeros((120, 80, 3), dtype=np.uint8)
    img[:60] = (200, 30, 30)      # blue
    img[60:] = (30, 200, 30)      # green
    out = JC.detect(img)
    assert out["value"] == "MULTICOLOR"
    assert "coin toss" in out.get("reason", "")


def test_29_a_tiny_region_is_unavailable():
    out = JC.detect(_solid(4, 4, (200, 30, 30)))
    assert out["status"] == "UNAVAILABLE" and out["value"] is None


def test_30_no_pixels_is_unavailable_not_black():
    assert JC.detect(None)["status"] == "UNAVAILABLE"
    assert JC.detect(np.zeros((0, 0, 3), dtype=np.uint8))["value"] is None


def test_31_colour_aggregation_needs_several_observations():
    one = [{"status": "MEASURED", "value": "BLUE", "confidence": 0.9}]
    out = JC.aggregate(one, min_observations=3)
    assert out["status"] == "AMBIGUOUS" and out["value"] is None


def test_32_disagreeing_colours_stay_ambiguous():
    obs = [{"status": "MEASURED", "value": v, "confidence": 0.8}
           for v in ("BLUE", "GREEN", "BLUE", "RED", "GREEN")]
    out = JC.aggregate(obs)
    assert out["status"] == "AMBIGUOUS"
    assert set(out["candidates"]) >= {"BLUE", "GREEN"}


def test_33_agreement_raises_confidence_never_status():
    obs = [{"status": "MEASURED", "value": "BLUE", "confidence": 0.8} for _ in range(20)]
    out = JC.aggregate(obs)
    assert out["status"] == "MEASURED"          # never VALIDATED
    assert "status" in out["status_note"] and "stable" in out["status_note"]


def test_34_the_shoe_detector_is_stricter_than_the_shirt_detector():
    assert SHC.MIN_OBSERVATIONS > SC.MIN_OBSERVATIONS
    assert SHC.AGREEMENT > SC.AGREEMENT


def test_35_shoe_colour_is_refused_from_a_non_pose_region():
    """The bottom of a box is court at least as often as it is shoe."""
    out = SHC.detect(_noisy(60, 60, (30, 30, 30), seed=8), "BOX_FRACTION_FALLBACK")
    assert out["status"] == "UNAVAILABLE"
    assert "ankle-derived" in out["reason"]


# ==================================================== 5. jersey number
def test_36_a_number_is_never_produced_from_one_frame():
    one = [{"status": "OBSERVED", "value": 18, "confidence": 0.95}]
    out = JN.aggregate(one)
    assert out["status"] == "AMBIGUOUS" and out["value"] is None
    assert "one frame" in out["reason"]


def test_37_agreeing_observations_produce_a_measured_number():
    obs = [{"status": "OBSERVED", "value": 18, "confidence": c}
           for c in (0.42, 0.71, 0.83, 0.9)]
    out = JN.aggregate(obs)
    assert out["status"] == "MEASURED" and out["value"] == 18


def test_38_disagreeing_numbers_are_not_resolved_by_majority():
    """18, 16, 18 has a majority. Taking it hides that a different number was read."""
    obs = [{"status": "OBSERVED", "value": v, "confidence": 0.8}
           for v in (18, 16, 18)]
    out = JN.aggregate(obs, min_observations=3, agreement=0.70)
    assert out["status"] == "AMBIGUOUS" and out["value"] is None
    assert set(out["candidates"]) == {16, 18}


def test_39_multi_digit_numbers_are_supported():
    obs = [{"status": "OBSERVED", "value": 88, "confidence": 0.9} for _ in range(4)]
    assert JN.aggregate(obs)["value"] == 88


def test_40_no_observation_is_unavailable_with_the_domain_reason():
    out = JN.aggregate([{"status": "UNAVAILABLE", "value": None,
                         "reason": "no digits found"}])
    assert out["status"] == "UNAVAILABLE"
    assert "unnumbered" in out["domain_note"]


def test_41_a_tiny_crop_is_not_sent_to_ocr():
    out = JN.detect(_solid(10, 10, (255, 255, 255)))
    assert out["status"] == "UNAVAILABLE" and "too small" in out["reason"]


def test_42_a_measured_number_is_not_validated():
    obs = [{"status": "OBSERVED", "value": 7, "confidence": 0.9} for _ in range(5)]
    out = JN.aggregate(obs)
    assert out["status"] == "MEASURED"
    assert "VALIDATED" in out["status_note"] and "human label" in out["status_note"]


# ==================================================== 6. embedding
def test_43_the_embedding_declares_it_is_not_a_learned_reid_model():
    e = AE.embed(_noisy(200, 100, (50, 80, 120), seed=9))
    assert e["embedding_kind"] == "COLOR_HISTOGRAM_NOT_LEARNED_REID"
    assert "not a learned" in e["kind_note"]


def test_44_the_embedding_is_deterministic():
    img = _noisy(200, 100, (50, 80, 120), seed=10)
    assert AE.embed(img)["embedding_digest"] == AE.embed(img)["embedding_digest"]


def test_45_the_embedding_is_versioned_and_digested():
    e = AE.embed(_noisy(200, 100, (50, 80, 120), seed=11))
    for f in ("embedding_version", "embedding_dimension", "model_digest",
              "embedding_digest"):
        assert e[f], f
    assert e["embedding_dimension"] == AE.DIMENSION


def test_46_prohibited_uses_travel_with_the_vector():
    e = AE.embed(_noisy(200, 100, (50, 80, 120), seed=12))
    assert "biometric identification" in e["prohibited_uses"]
    assert "identity proof" in e["prohibited_uses"]


def test_47_an_empty_crop_gives_no_vector_rather_than_a_zero_vector():
    """A zero vector is a point in the space and would be 'similar' to other zeros."""
    e = AE.embed(None)
    assert e["vector"] is None and e["status"] == "UNAVAILABLE"


def test_48_embedding_aggregation_is_bounded():
    obs = [AE.embed(_noisy(120, 60, (40 + i, 60, 90), seed=i)) for i in range(80)]
    out = AE.aggregate(obs, max_retained=32)
    assert out["used"] <= 32 and out["observations"] == 80
    assert "memory leak" in out["bounded_note"]


# ==================================================== 7. registry and identity
def test_49_no_number_means_no_identity():
    reg = PR.PlayerIdentityRegistry("vid")
    e = reg.assign(1, EV.unavailable("jersey_number", "vid:1", "no digits", "ocr", "v1"))
    assert e["identity_status"] == PR.UNAVAILABLE
    assert e["player_label"] is None


def test_50_a_measured_number_resolves_an_identity():
    reg = PR.PlayerIdentityRegistry("vid")
    a = EV.attribute("jersey_number", 18, EV.MEASURED, 0.9, "vid:1", [0, 9], "ocr", "v1")
    e = reg.assign(1, a)
    assert e["identity_status"] == PR.RESOLVED and e["player_label"] == "player_18"


def test_51_two_tracks_with_one_number_is_a_conflict_not_a_tie_break():
    reg = PR.PlayerIdentityRegistry("vid")
    for t in (1, 2):
        reg.assign(t, EV.attribute("jersey_number", 18, EV.MEASURED, 0.9,
                                   f"vid:{t}", [0, 9], "ocr", "v1"))
    kinds = {c["kind"] for c in reg.conflicts}
    assert PR.CONFLICT_DUPLICATE_NUMBER in kinds
    assert all(reg.entries[k]["identity_status"] == PR.CONFLICTED
               for k in reg.entries)


def test_52_a_track_changing_number_is_a_temporal_conflict():
    reg = PR.PlayerIdentityRegistry("vid")
    reg.assign(1, EV.attribute("jersey_number", 18, EV.MEASURED, 0.9, "vid:1",
                               [0, 9], "ocr", "v1"))
    reg.assign(1, EV.attribute("jersey_number", 7, EV.MEASURED, 0.9, "vid:1",
                               [10, 19], "ocr", "v1"))
    assert PR.CONFLICT_TEMPORAL_CHANGE in {c["kind"] for c in reg.conflicts}
    assert reg.entries["vid:1"]["identity_status"] == PR.CONFLICTED


def test_53_a_conflict_is_never_silently_overwritten():
    reg = PR.PlayerIdentityRegistry("vid")
    reg.assign(1, EV.attribute("jersey_number", 18, EV.MEASURED, 0.9, "vid:1",
                               [0, 9], "ocr", "v1"))
    reg.assign(1, EV.attribute("jersey_number", 7, EV.MEASURED, 0.9, "vid:1",
                               [10, 19], "ocr", "v1"))
    ops = [h["op"] for h in reg.history]
    assert ops.count("ASSIGN") == 2, "both assignments must survive in the history"


def test_54_a_number_nobody_wore_is_not_found_not_ambiguous():
    reg = PR.PlayerIdentityRegistry("vid")
    assert reg.by_jersey(99)["status"] == "PLAYER_NOT_FOUND"


def test_55_cross_video_association_is_refused_by_default():
    reg = PR.PlayerIdentityRegistry("vidA")
    out = reg.resolve_cross_video("vidA:1", "vidB:1", authorised=True)
    assert out["status"] == "REFUSED_CROSS_VIDEO"
    assert "same kit" in out["reason"]


def test_56_a_scoped_id_cannot_collide_across_videos():
    assert EV.scoped_track("a", 1) != EV.scoped_track("b", 1)
    assert _refuses(EV.split_scoped, "track_1")


def test_57_a_record_refuses_foreign_track_evidence():
    """Cross-track evidence is how one player's appearance ends up on another."""
    foreign = EV.attribute("shirt_color", "BLACK", EV.MEASURED, 0.9, "vid:9",
                           [0, 1], "HSV", "v1")
    assert _refuses(EV.record, "vid", 1, {"shirt_color": foreign}, PR.RESOLVED)


# ==================================================== 8. bounded memory
def test_58_the_track_buffer_is_hard_capped():
    limits = {**PIA.DECLARED_LIMITS, "max_observations_per_track": 10,
              "max_embeddings_per_track": 4, "max_crops_retained_per_track": 2}
    buf = PIA.TrackBuffer("vid:1", limits)
    for i in range(200):
        buf.observe(i, {}, {}, {}, {}, {}, {"frame_index": i})
    s = buf.stats()
    assert s["observations"] <= 10 and s["embeddings"] <= 4
    assert s["crops_retained"] <= 2 and s["dropped"] > 0 and s["bounded"] is True


def test_59_the_component_refuses_tracks_beyond_its_cap():
    c = PIA.PlayerIdentityAppearance({"enabled": True, "limits":
                                      {**PIA.DECLARED_LIMITS, "max_tracks": 2,
                                       "sample_every_n_frames": 1}}, "vid")
    frame = _noisy(400, 400, (40, 40, 40), seed=13)
    rec = {"frame_index": 1, "timestamp_seconds": 0.0,
           "players": [{"local_track_id": t, "bbox": [50, 50, 150, 350],
                        "confidence": 0.9, "pose": None} for t in range(6)]}
    c.observe_frame(frame, rec)
    assert len(c.buffers) <= 2 and c.tracks_refused > 0


def test_60_a_disabled_component_observes_nothing():
    c = PIA.PlayerIdentityAppearance({"enabled": False}, "vid")
    c.observe_frame(_noisy(200, 200, (0, 0, 0), seed=14),
                    {"frame_index": 1, "players": [{"local_track_id": 1,
                                                    "bbox": [10, 10, 90, 190]}]})
    out = c.finalize()
    assert out["enabled"] is False and out["records"] == []


# ==================================================== 9. LLM routing
def test_61_the_declared_model_is_the_instruct_variant():
    assert PL.DECLARED_MODEL == "Qwen2.5-1.5B-Instruct"


def test_62_every_other_model_is_refused_including_the_base():
    """The base model is a different model, and this subsystem declares instruct."""
    assert "Qwen2.5-1.5B" in PL.REFUSED_MODELS
    assert "Qwen3-VL" in PL.REFUSED_MODELS
    assert PL.DECLARED_MODEL not in PL.REFUSED_MODELS


def test_63_a_mismatched_model_is_distinguished_from_an_absent_one():
    absent = PL.verify_model(lambda: {"present": False, "reason": "not installed"})
    assert absent["state"] == "MODEL_ABSENT"
    wrong = PL.verify_model(lambda: {"present": True, "true_identity": "Qwen2.5-7B"})
    assert wrong["state"] == "MODEL_IDENTITY_MISMATCH"
    assert wrong["substitute_used"] is False


def test_64_identity_and_appearance_are_separate_intents():
    assert PL.classify("What jersey number does player 2 have?")["intent"] == \
        PL.INTENT_IDENTITY
    assert PL.classify("What colour shirt is the player wearing?")["intent"] == \
        PL.INTENT_APPEARANCE


def test_65_unsupported_topics_are_refused_with_a_reason():
    for q, topic in (("What brand is player 18 wearing?", "BRAND"),
                     ("What is the player's nationality?", "PERSONAL"),
                     ("Is the player tired?", "PHYSIOLOGY"),
                     ("Who is the more skilled player?", "QUALITY")):
        c = PL.classify(q)
        assert c["intent"] == PL.INTENT_UNSUPPORTED, q
        assert topic in c["unsupported_topics"], q
        assert len(c["reason"]) > 20


def test_66_only_value_bearing_attributes_reach_the_model():
    rec = EV.record("vid", 1, {
        "shirt_color": EV.attribute("shirt_color", "BLACK", EV.MEASURED, 0.9,
                                    "vid:1", [0, 9], "HSV", "v1"),
        "shoe_color": EV.unavailable("shoe_color", "vid:1", "not visible", "HSV", "v1"),
    }, PR.RESOLVED)
    b = PL.build_bundle(rec)
    assert [c["attribute"] for c in b["permitted"]] == ["shirt_color"]
    assert [c["attribute"] for c in b["withheld"]] == ["shoe_color"]
    assert b["may_infer_visual_attributes"] is False


def test_67_every_grounded_line_cites_an_evidence_id():
    rec = EV.record("vid", 1, {
        "jersey_number": EV.attribute("jersey_number", 18, EV.MEASURED, 0.9,
                                      "vid:1", [0, 9], "ocr", "v1"),
        "shirt_color": EV.attribute("shirt_color", "BLACK", EV.MEASURED, 0.9,
                                    "vid:1", [0, 9], "HSV", "v1"),
    }, PR.RESOLVED)
    g = PL.grounded_answer(rec)
    assert g["lines"] and all(l["evidence_id"] for l in g["lines"])
    assert "Player #18" in g["subject"]


def test_68_an_unavailable_attribute_never_appears_in_the_answer():
    rec = EV.record("vid", 1, {
        "shoe_color": EV.unavailable("shoe_color", "vid:1", "not visible", "HSV", "v1"),
    }, PR.UNAVAILABLE)
    g = PL.grounded_answer(rec)
    assert not any("shoe" in l["text"].lower() for l in g["lines"])
    assert any(u["attribute"] == "shoe_color" for u in g["unavailable"])


def test_69_a_number_nobody_wore_returns_player_not_found():
    reg = PR.PlayerIdentityRegistry("vid")
    out = PL.answer("Who is wearing jersey number 18?", reg, [])
    assert out["status"] == "PLAYER_NOT_FOUND"


def test_70_a_shared_colour_returns_ambiguous_player():
    recs = []
    reg = PR.PlayerIdentityRegistry("vid")
    for t in (1, 2):
        rec = EV.record("vid", t, {
            "shirt_color": EV.attribute("shirt_color", "BLACK", EV.MEASURED, 0.9,
                                        f"vid:{t}", [0, 9], "HSV", "v1")},
            PR.UNAVAILABLE)
        recs.append(rec)
    out = PL.answer("Which player is wearing black?", reg, recs)
    assert out["status"] == "AMBIGUOUS_PLAYER"
    assert "same kit" in out["reason"] or "cannot separate" in out["reason"]


# ==================================================== 10. evaluation
def test_71_evaluation_refuses_without_human_annotation():
    out = PIE.evaluate([], [], [], policy_locked=False)
    assert out["state"] == PIE.REFUSED
    assert out["accuracy"] == "NOT_MEASURED"
    assert any("annotations" in b for b in out["blockers"])


def test_72_an_annotation_naming_the_extractor_is_rejected():
    bad = {"video_id": "v", "track_id": "v:1", "frame_range": [0, 9],
           "attribute": "shirt_color", "label": "BLACK", "reviewer_id": "r1",
           "protocol_version": PIE.PROTOCOL_VERSION, "annotated_at": "t",
           "confidence": 1.0, "source": "easyocr prediction"}
    assert any("model artefact" in p for p in PIE.check_annotation(bad))


def test_73_the_protocol_is_written_before_annotation():
    p = PIE.protocol()
    assert p["written_before_annotation"] is True
    assert p["blind_annotation"]["required"] is True
    assert p["reviewers"]["minimum_independent"] == 2


def test_74_the_protocol_separates_no_number_from_illegible():
    """Collapsing them makes an unnumbered sport look like a hard one."""
    j = PIE.protocol()["jersey_number"]
    assert "NO_NUMBER_VISIBLE" in j["label_space"]
    assert "ILLEGIBLE" in j["label_space"]
    assert "distinct" in j["illegible_rule"]


def test_75_tracker_ids_are_not_ground_truth_labels():
    assert "model output" in PIE.protocol()["identity_mapping"][
        "tracker_ids_are_not_labels"]


def test_76_not_measured_is_not_a_failure():
    out = PIE.evaluate([], [], [])
    assert "not a score of zero" in out["not_measured_is_not_failure"]


# ==================================================== 11. the real run
def test_77_a_real_run_produced_records_with_statuses():
    out = _real_run()
    if not out:
        return
    assert out["records"]
    for rec in out["records"]:
        for name, a in rec["attributes"].items():
            assert EV.check(a) == [], (name, EV.check(a))


def test_78_a_real_run_validated_nothing():
    out = _real_run()
    if not out:
        return
    assert out["validated_attributes"] == 0
    assert out["accuracy"] == "NOT_MEASURED"
    for rec in out["records"]:
        for a in rec["attributes"].values():
            assert a["status"] != EV.VALIDATED


def test_79_a_real_run_kept_its_buffers_bounded():
    out = _real_run()
    if not out:
        return
    assert PIA.stats_are_bounded(out, PIA.DECLARED_LIMITS)


def test_80_a_real_run_scoped_every_track_id():
    out = _real_run()
    if not out:
        return
    for rec in out["records"]:
        assert ":" in rec["scoped_track_id"]
        for a in rec["attributes"].values():
            assert a["source_track"] == rec["scoped_track_id"]


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "player_identity_appearance")
