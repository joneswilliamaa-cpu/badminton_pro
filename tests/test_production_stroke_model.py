"""
The production stroke-model release contract.

WHAT THESE TESTS ARE FOR
    The gate currently FAILS: high_serve and low_serve have zero instances in every corpus
    here, so no compliant checkpoint exists. That makes these tests unusual - most of them
    assert that the system correctly REFUSES, and they must keep asserting that until a
    real 9-class model arrives, at which point the same tests flip to asserting it is
    served correctly.

    So each test is written to be correct in both worlds. `test_05` does not assert "the
    runtime serves 12 classes" (which would have to be rewritten on release); it asserts
    "the runtime serves exactly what the checkpoint contains, and if that is not the
    production taxonomy then the mismatch is reported". That is true before and after.

THE FAILURE THIS GUARDS AGAINST
    A 7-class model shipped as 9 classes. Seven of the nine are trainable today, so the
    tempting move is to train on those and call the taxonomy satisfied. test_02 and
    test_08 make that impossible to do quietly.
"""
import io
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

_PASSED = []
_FAILED = []

PRODUCTION_CLASSES = ("smash", "drop", "clear", "drive", "lift", "net_shot",
                      "high_serve", "flick_serve", "low_serve")
FORBIDDEN = ("block", "net_kill", "press", "push", "serve")


def check(name):
    def wrap(fn):
        try:
            fn()
            _PASSED.append(name)
        except AssertionError as exc:
            _FAILED.append(f"  FAIL  {name}: {exc}")
        except Exception as exc:                                  # noqa: BLE001
            _FAILED.append(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
        return fn
    return wrap


def _json(rel):
    path = os.path.join(HERE, rel)
    if not os.path.exists(path):
        return None
    with io.open(path, encoding="utf-8") as handle:
        return json.load(handle)


# ------------------------------------------------------------ 1-2 taxonomy
@check("test_01_the_production_taxonomy_is_exactly_nine_named_classes")
def _t01():
    config = _json(os.path.join("config", "stroke_taxonomy.production.json"))
    assert config, "config/stroke_taxonomy.production.json is missing"
    assert config["class_count"] == 9, config["class_count"]
    names = [entry["name"] for entry in config["classes"]]
    assert names == list(PRODUCTION_CLASSES), names
    assert len(set(names)) == 9, "a class name is duplicated"
    ids = [entry["id"] for entry in config["classes"]]
    assert ids == list(range(9)), ids


@check("test_02_no_off_taxonomy_class_is_in_the_production_taxonomy")
def _t02():
    config = _json(os.path.join("config", "stroke_taxonomy.production.json"))
    names = {entry["name"] for entry in config["classes"]}
    for banned in FORBIDDEN:
        assert banned not in names, banned
    # and the config states the prohibition rather than leaving it implied
    assert config.get("mapping_prohibition"), "the mapping prohibition must be recorded"
    assert config.get("derivation_prohibition"), (
        "the serve-derivation prohibition must be recorded")


# ------------------------------------------------------------ 3-4 hashes
@check("test_03_the_legacy_checkpoint_is_recorded_and_rejected")
def _t03():
    legacy = _json(os.path.join("artifacts", "legacy_stroke_checkpoint_manifest.json"))
    assert legacy, "artifacts/legacy_stroke_checkpoint_manifest.json is missing"
    assert legacy["production_status"] == "REJECTED", legacy["production_status"]
    assert legacy["rejection_reason"], "a rejection must carry its reason"
    assert len(legacy["checkpoint_sha256"]) == 64, legacy["checkpoint_sha256"]

    # the hash must still match the file on disk, or the record is stale
    import hashlib
    path = os.path.join(HERE, legacy["checkpoint_path"])
    if os.path.exists(path):
        digest = hashlib.sha256()
        with io.open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
        assert digest.hexdigest() == legacy["checkpoint_sha256"], (
            "the legacy manifest hash no longer matches the file it describes")


@check("test_04_the_production_manifest_records_a_taxonomy_and_config_hash")
def _t04():
    manifest = _json("production_model_manifest.json")
    assert manifest, "production_model_manifest.json is missing"
    assert len(manifest["taxonomy_hash"]) == 64, manifest["taxonomy_hash"]
    assert len(manifest["training_config_hash"]) == 64
    assert manifest["class_count"] == 9
    assert manifest["classes"] == list(PRODUCTION_CLASSES)


# ------------------------------------------------------------ 5 runtime agreement
@check("test_05_the_runtime_serves_exactly_the_checkpoints_classes")
def _t05():
    """
    True before and after a compliant release: the runtime must never report a class list
    the checkpoint does not contain, whatever that list is.
    """
    import torch
    from streamlit_app.services import contact_stroke_service as CSS
    payload = torch.load(CSS.STROKE_CHECKPOINT, map_location="cpu", weights_only=True)
    on_disk = [c["source_label"] for c in (payload["taxonomy"]["classes"])]
    bundle = CSS.load_models()
    live = list(bundle.stroke_labels or [])
    assert sorted(live) == sorted(on_disk), (live, on_disk)
    assert len(live) == payload["n_classes"]


@check("test_06_a_non_compliant_checkpoint_is_reported_not_presented_as_compliant")
def _t06():
    """
    While the served checkpoint is not the production taxonomy, the dashboard must say so.
    When a compliant one arrives this test asserts the opposite verdict instead - the
    point is that the verdict always matches the checkpoint.
    """
    from streamlit_app.services import contact_stroke_service as CSS
    from streamlit_app.services import stroke_display_taxonomy as TAX
    bundle = CSS.load_models()
    live = list(bundle.stroke_labels or [])
    coverage = TAX.coverage(live)
    compliant = sorted(live) == sorted(PRODUCTION_CLASSES)
    if compliant:
        assert coverage["verdict"] == TAX.TAXONOMY_MATCH, coverage["verdict"]
    else:
        assert coverage["verdict"] == TAX.TAXONOMY_MISMATCH, (
            "the served checkpoint is not the production taxonomy and the dashboard is "
            "not reporting a mismatch")
        assert coverage["mismatch_detail"], "a mismatch must say what it is"


# ------------------------------------------------------------ 7-8 dataset and splits
@check("test_07_split_integrity_is_established_at_match_level")
def _t07():
    splits = _json(os.path.join("reports", "stroke_split_integrity.json"))
    assert splits, "run scripts/create_stroke_splits.py first"
    assert splits["split_unit"] == "MATCH", splits["split_unit"]
    assert splits["SPLIT_INTEGRITY"] == "ESTABLISHED", splits["SPLIT_INTEGRITY"]
    for pair, shared in splits["overlaps"].items():
        assert not shared, (pair, shared)
    # every split must actually hold something
    for split in ("train", "val", "test"):
        assert splits["per_split"][split]["match_count"] > 0, split


@check("test_08_serve_subtypes_must_exist_before_a_nine_class_release")
def _t08():
    """
    THE HARD STOP. Seven of the nine classes are trainable today, so a 7-class model
    wearing a 9-class label is the easiest wrong thing to ship. This test fails while the
    subtypes are absent AND fails if a manifest ever claims PASS while they are absent.
    """
    audit = _json(os.path.join("reports", "stroke_dataset_audit.json"))
    assert audit, "run scripts/audit_stroke_dataset.py first"
    verdicts = audit["serve_subtype_verdicts"]
    manifest = _json("production_model_manifest.json")

    trainable = {k: v["trainable"] for k, v in verdicts.items()}
    if all(trainable.values()):
        # the world after the corpus gains the labels: a release may proceed
        assert manifest["production_status"] in ("PASS", "BLOCKED"), manifest
    else:
        absent = [k for k, v in trainable.items() if not v]
        assert manifest["production_status"] != "PASS", (
            "the manifest claims PASS while %s cannot be trained" % absent)
        assert manifest["production_status_reason"] == (
            "serve_subtypes_not_present_in_ground_truth"), manifest
        # and the reason must be true, not merely present
        for name in absent:
            assert verdicts[name]["instances"] == 0 or not verdicts[name]["trainable"], (
                name, verdicts[name])


# ------------------------------------------------------------ 9-10 unknown + threshold
@check("test_09_low_confidence_is_reported_as_unknown_with_a_reason")
def _t09():
    from streamlit_app.services import stroke_display_taxonomy as TAX
    out = TAX.classification(
        {"status": "UNKNOWN_LOW_CONFIDENCE", "stroke_label": None, "confidence": 0.41,
         "top_k": [{"stroke_label": "drive", "confidence": 0.41}]}, 0.5, "cp")
    assert out["predicted_label"] == TAX.UNKNOWN_DISPLAY, out
    assert out["accepted"] is False
    assert out["reason"] == TAX.R_BELOW_THRESHOLD
    assert out["reason_detail"], "a rejection must carry a reason"
    # the candidate is informational and must never become the label
    assert out["ranked_label"] == "Drive"
    assert out["predicted_label"] != out["ranked_label"]


@check("test_10_the_confidence_threshold_is_declared_not_incidental")
def _t10():
    from streamlit_app.services import contact_stroke_service as CSS
    assert isinstance(CSS.DEFAULT_STROKE_THRESHOLD, float)
    assert 0.0 < CSS.DEFAULT_STROKE_THRESHOLD < 1.0
    bundle = CSS.load_models()
    assert bundle.stroke.confidence_threshold == CSS.DEFAULT_STROKE_THRESHOLD, (
        "the runtime is not applying the declared threshold")


# ------------------------------------------------------------ 11-13 consistency
@check("test_11_no_export_names_a_class_outside_the_served_checkpoint")
def _t11():
    """Exports may only contain labels the served model can actually emit."""
    from streamlit_app.services import contact_stroke_service as CSS
    from streamlit_app.services import match_report_service as MR
    from streamlit_app.services import pipeline_service as PS
    from streamlit_app.services import stroke_display_taxonomy as TAX
    bundle = CSS.load_models()
    emittable = {TAX.display_for(label) for label in (bundle.stroke_labels or [])}
    emittable.add(TAX.UNKNOWN_DISPLAY)

    for row in PS.list_analyses():
        analysis = PS.load_analysis(row["session_id"])
        frames = PS.frame_records(row["session_id"]) if analysis else []
        if not frames:
            continue
        result = CSS.analyse(bundle, frames, analysis, {})
        if not result.get("events"):
            continue
        for event in result["events"]:
            assert event["stroke"] in emittable, (event["stroke"], sorted(emittable))
        for line in MR.csv_text(result).strip().splitlines()[1:]:
            cells = line.split(",")
            assert cells[7] in emittable or cells[7] == "", cells[7]
        return  # one populated analysis is enough for this contract


@check("test_12_the_ai_coach_names_no_class_the_model_cannot_emit")
def _t12():
    from streamlit_app.services import contact_stroke_service as CSS
    from streamlit_app.services import pipeline_service as PS
    from streamlit_app.services.ai_coach import event_facts as EF
    bundle = CSS.load_models()
    for row in PS.list_analyses():
        analysis = PS.load_analysis(row["session_id"])
        frames = PS.frame_records(row["session_id"]) if analysis else []
        if not frames:
            continue
        result = CSS.analyse(bundle, frames, analysis, {})
        if not result.get("events"):
            continue
        facts = EF.build("How many strokes were detected?", result)["facts"]

        # A substring ban here was WRONG, and wrong in an instructive way: it matched the
        # sentence "High Serve and Low Serve are not classes this model separates, so
        # they have no count here rather than a count of zero" - the sentence whose whole
        # job is to deny the class. Naming an unavailable class while saying it is
        # unavailable is exactly the behaviour the taxonomy work added on purpose.
        #
        # The real contract: an unsupported class must never appear as a COUNTED label.
        unsupported = ("High Serve", "Low Serve")
        for fact in facts:
            text = fact["text"]
            if text.startswith("The labelled strokes are:"):
                for absent in unsupported:
                    assert absent not in text, (
                        "an unsupported class appears in the counted distribution: %s"
                        % text)
            elif any(name in text for name in unsupported):
                # mentioned anywhere else, it must be accompanied by the denial
                assert ("not classes this model separates" in text
                        or "cannot be produced" in text
                        or "no count" in text), (
                    "an unsupported class is named without stating it is "
                    "unavailable: %s" % text)
        return


@check("test_13_the_dashboard_reports_the_mismatch_rather_than_hiding_it")
def _t13():
    path = os.path.join(HERE, "streamlit_app", "dashboard", "views",
                        "contact_stroke.py")
    with io.open(path, encoding="utf-8") as handle:
        source = handle.read()
    assert "TAXONOMY_MISMATCH" in source, (
        "the Contact & Stroke page must surface the taxonomy verdict")


# ------------------------------------------------------------ 14-15 gate + legacy
@check("test_14_the_legacy_checkpoint_is_not_silently_treated_as_production")
def _t14():
    manifest = _json("production_model_manifest.json")
    assert manifest["production_status"] != "PASS", manifest["production_status"]
    served = manifest["currently_served_checkpoint"]
    assert served["production_status"] == "REJECTED", served
    assert manifest["runtime_loads_from_manifest"] is False, (
        "manifest-driven loading must not be claimed before a candidate passes")
    # the manifest must not pretend a candidate exists
    assert manifest["checkpoint_sha256"] is None, manifest["checkpoint_sha256"]
    assert manifest["model_version"] is None


@check("test_15_the_release_gate_refuses_and_reports_why")
def _t15():
    """The gate is driven, not read: it must actually exit non-zero."""
    script = os.path.join(HERE, "scripts", "validate_stroke_checkpoint.py")
    proc = subprocess.run([sys.executable, script], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=HERE,
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    from streamlit_app.services import contact_stroke_service as CSS
    bundle = CSS.load_models()
    compliant = sorted(bundle.stroke_labels or []) == sorted(PRODUCTION_CLASSES)
    if compliant:
        assert proc.returncode == 0, proc.stdout[-400:]
    else:
        assert proc.returncode != 0, (
            "the validator accepted a checkpoint that is not the production taxonomy")

    for report in ("reports/stroke_test_metrics.json",
                   "reports/stroke_unseen_match_metrics.json"):
        block = _json(report)
        assert block, report
        if not compliant:
            assert block["status"] == "NOT_ESTABLISHED", (report, block["status"])
            assert block.get("reason"), report


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
