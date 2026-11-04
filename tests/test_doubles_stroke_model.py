"""
The doubles stroke classifier's gate, split and hitter-only inference, and the taxonomy validation.

Nothing here touches footage. Test 12 takes a few gradient steps on random tensors in a temporary
folder to prove the loop and checkpoint round trip work; those weights are deleted with the folder.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact_events import hitter_attribution as HA                    # noqa: E402
from src.contact_events import production_layers as PL                     # noqa: E402
from src.contact_events import synthetic_rally as SR                       # noqa: E402
from src.doubles_stroke import dataset as DS                               # noqa: E402
from src.doubles_stroke import features as DF                              # noqa: E402
from src.doubles_stroke import inference as DI                             # noqa: E402
from src.doubles_stroke import training as TR                              # noqa: E402
from src.eval import doubles_taxonomy_validation as TV                     # noqa: E402

LABELS = ["smash", "clear", "drop", "drive", "net_shot", "lift", "serve"]
GEOM = {"width": 1280, "height": 720, "status": "VALID", "source": "SYNTHETIC_DECLARED"}


def _event(i, match, label="smash", **kw):
    return {"event_id": "e%d" % i, "match_id": match,
            "video_sha256": hashlib.sha256(match.encode()).hexdigest(),
            "contact_frame": 50 + i, "hitter_track_id_at_contact": 1 + i % 4, "stroke_label": label,
            "training_eligible": True, "synthetic": False, "annotator_id": "a", "reviewer_id": "b",
            "origin": "MANUAL", "source_refs": [], **kw}


def _world(matches=("m1", "m2", "m3", "m4", "m5")):
    return [_event(i * 10 + j, m, LABELS[j % 7]) for i, m in enumerate(matches) for j in range(7)]


def _pass():
    return {"check": "project_readiness", "status": TR.PASS, "reason": None}


def _taxonomy(d, **kw):
    p = os.path.join(d, "tax.json")
    json.dump({"status": "APPROVED", "owner_approval_reference": "ref", "labels": LABELS, **kw},
              open(p, "w"))
    return p


def _export(d, records):
    os.makedirs(d, exist_ok=True)
    json.dump({"schema": DS.EXPORT_SCHEMA}, open(os.path.join(d, "export_manifest.json"), "w"))
    with open(os.path.join(d, "records.jsonl"), "w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    return d


def _ctx(doubles=True, contacts=((12, 2), (36, 1), (60, 2))):
    world = SR.rally(contacts=contacts, doubles=doubles)
    events = [{"frame": k["frame"], "side": k["side"]} for k in world["contacts"]]
    result = {"contact": {"events": events}, "rally": {"rallies": []},
              "discipline": {"state": "DOUBLES" if doubles else "SINGLES"}}
    return PL.Context(world["records"], SR.analysis(world), result, None, GEOM), world


# ==================================================================== 1-4 screening
def test_01_a_good_event_is_an_example_and_every_defect_is_counted():
    good = _event(1, "m1")
    assert DS.screen_record(good, LABELS) == []
    for change, reason in (({"synthetic": True}, "SYNTHETIC"),
                           ({"training_eligible": False}, "EXPORT_MARKS_IT_INELIGIBLE"),
                           ({"contact_frame": None}, "NO_CONTACT_FRAME"),
                           ({"hitter_track_id_at_contact": None}, "NO_HITTER_TRACK_AT_CONTACT"),
                           ({"stroke_label": "block"}, "LABEL_OUTSIDE_THE_APPROVED_TAXONOMY"),
                           ({"match_id": ""}, "NO_MATCH_ID"), ({"video_sha256": ""}, "NO_VIDEO_SHA256"),
                           ({"reviewer_id": "a"}, "NOT_INDEPENDENTLY_REVIEWED"),
                           ({"reviewer_id": None}, "NOT_INDEPENDENTLY_REVIEWED")):
        assert reason in DS.screen_record({**good, **change}, LABELS), reason
    examples, reasons = DS.screen([good, {**good, "synthetic": True}], LABELS)
    assert len(examples) == 1 and reasons == {"SYNTHETIC": 1}


def test_02_a_bfmd_generic_hit_is_never_a_stroke_label():
    for change in ({"origin": "BFMD_REFERENCE"}, {"source_refs": ["bfmd:hit:123"]},
                   {"source_refs": [{"dataset": "BFMD"}]}):
        assert "REFERENCE_DATASET_LABEL_IS_NOT_GROUND_TRUTH" in \
            DS.screen_record({**_event(1, "m"), **change}, LABELS), change


def test_03_a_wrong_schema_is_refused_whole():
    d = tempfile.mkdtemp()
    try:
        json.dump({"schema": "other/1"}, open(os.path.join(d, "export_manifest.json"), "w"))
        open(os.path.join(d, "records.jsonl"), "w").close()
        try:
            DS.load_export(d)
            raise AssertionError("loaded another schema")
        except ValueError:
            pass
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ==================================================================== 4-7 split isolation
def test_04_no_match_or_video_crosses_a_partition():
    events = _world()
    split = DS.split_by_match(events)
    assert DS.verify_split(events, split) == []
    for key in ("match_id", "video_sha256"):
        seen = {}
        for e in events:
            seen.setdefault(e[key], set()).add(split[e["event_id"]])
        assert all(len(v) == 1 for v in seen.values()), key
    assert set(split.values()) == set(DS.PARTITIONS)
    assert DS.split_by_match(events) == split, "deterministic"


def test_05_matches_sharing_a_video_or_a_player_stay_together():
    same_video = _world(("m1", "m2", "m3", "m4"))
    sha = same_video[0]["video_sha256"]
    for e in same_video:
        if e["match_id"] == "m2":
            e["video_sha256"] = sha
    groups = DS.independent_groups(same_video)
    assert groups["m1"] == groups["m2"] and groups["m3"] != groups["m1"]
    split = DS.split_by_match(same_video)
    parts = {split[e["event_id"]] for e in same_video if e["match_id"] in ("m1", "m2")}
    assert len(parts) == 1
    linked = _world(("m1", "m2", "m3", "m4"))
    for e in linked:
        if e["match_id"] in ("m1", "m3"):
            e["player_ids"] = ["p7"]
    split = DS.split_by_match(linked)
    assert len({split[e["event_id"]] for e in linked if e["match_id"] in ("m1", "m3")}) == 1


def test_06_too_few_independent_matches_are_refused():
    try:
        DS.split_by_match(_world(("m1", "m2")))
        raise AssertionError("split two matches into three partitions")
    except DS.SplitRefused:
        pass


def test_07_verify_split_catches_a_leak_it_did_not_make():
    events = _world()
    split = DS.split_by_match(events)
    leak = dict(split)
    first = next(e for e in events if e["match_id"] == "m1")
    other = next(p for p in DS.PARTITIONS if p != split[first["event_id"]])
    leak[first["event_id"]] = other
    bad = DS.verify_split(events, leak)
    assert "MATCH_ID_IN_TWO_PARTITIONS" in bad and "VIDEO_SHA256_IN_TWO_PARTITIONS" in bad


# ==================================================================== 8-12 the gate
def test_08_today_the_gate_refuses_and_reads_nothing():
    calls = []
    out = TR.run(None, lambda g: calls.append(g), readiness=lambda: TR._check(
        "project_readiness", False, "THE_PROJECT_READINESS_CHECK_REFUSES:exit_3"))
    assert out["refused"] is True and out["trained"] is False and not calls
    assert "NO_ANNOTATION_EXPORT" in out["failing"]
    assert "NO_OWNER_AUTHORISATION_RECORD" in out["failing"]
    assert "NO_APPROVED_DOUBLES_TAXONOMY" in out["failing"]


def test_09_the_live_project_check_still_answers_blocked():
    answer = TR.project_readiness()
    assert answer["status"] == TR.BLOCKED and "exit_3" in answer["reason"]
    assert not os.path.exists(TR.TAXONOMY_PATH), "no approved taxonomy has appeared"
    assert not os.path.exists(TR.AUTHORISATION_PATH)


def test_10_a_draft_or_an_unsigned_taxonomy_is_not_an_approval():
    d = tempfile.mkdtemp()
    try:
        p = _taxonomy(d, status="DRAFT_NOT_APPROVED")
        assert TR.approved_taxonomy(p)["status"] == TR.BLOCKED
        p = _taxonomy(d, owner_approval_reference="")
        assert TR.approved_taxonomy(p)["status"] == TR.BLOCKED
        assert TR.approved_taxonomy(_taxonomy(d))["status"] == TR.PASS
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _ready_kw(d, sha=None):
    auth = os.path.join(d, "auth.json")
    json.dump({"authorised_by": "owner", "dataset_sha256": sha}, open(auth, "w"))
    return {"taxonomy_path": _taxonomy(d), "authorisation_path": auth, "readiness": _pass,
            "check_video": lambda s, use: True, "has_perception": lambda s: True}


def test_11_each_check_alone_can_stop_a_world_that_otherwise_passes():
    d = tempfile.mkdtemp()
    try:
        export = _export(os.path.join(d, "x"), _world())
        probe = TR.training_gate(export, **_ready_kw(d))
        sha = probe["dataset"]["dataset_sha256"]
        kw = _ready_kw(d, sha)
        assert TR.training_gate(export, **kw)["verdict"] == TR.READY, "the gate CAN pass"
        for change, reason in (
                ({"check_video": lambda s, use: use != "evaluation"},
                 "VIDEO_NOT_CLEARED_FOR_ITS_PARTITION"),
                ({"check_video": lambda s, use: use != "training"},
                 "VIDEO_NOT_CLEARED_FOR_ITS_PARTITION"),
                ({"has_perception": lambda s: False}, "NO_PERCEPTION_RECORDS_FOR_VIDEO"),
                ({"readiness": lambda: TR._check("project_readiness", False, "NO")}, "NO")):
            out = TR.training_gate(export, **{**kw, **change})
            assert out["verdict"] == TR.REFUSED and reason in out["failing"], reason
        wrong = _ready_kw(d, "0" * 64)
        assert "AUTHORISATION_DOES_NOT_NAME_THIS_DATASET" in \
            TR.training_gate(export, **wrong)["failing"]
        ineligible = _export(os.path.join(d, "y"), [dict(e, training_eligible=False) for e in _world()])
        assert "NO_EXAMPLE_SURVIVES_SCREENING" in TR.training_gate(ineligible, **kw)["failing"]
        few = _export(os.path.join(d, "z"), _world(("m1", "m2")))
        out = TR.training_gate(few, **kw)
        assert any(str(r).startswith("SPLIT_REFUSED") for r in out["failing"])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_12_the_loop_and_checkpoint_round_trip_work_on_random_tensors_in_a_temp_folder():
    import numpy as np
    import torch
    d = tempfile.mkdtemp()
    try:
        rng = np.random.default_rng(0)
        data = {k: rng.normal(size=(14, 31, DF.N_FEATURES)).astype("float32")
                for k in ("X_train", "X_val", "X_test")}
        for k in ("y_train", "y_val", "y_test"):
            data[k] = np.arange(14) % 2
        labels = ["smash", "clear"]
        trained = TR.fit(data, labels, epochs=1, batch_size=7)
        gate = {"labels": labels, "dataset": {"dataset_sha256": "x"}, "quarantined": {}, "checks": []}
        saved = TR.save_run(trained, gate, {"note": "random tensors"}, runs_dir=d, run_id="r")
        assert os.path.isfile(os.path.join(saved["folder"], "run.json"))
        record = json.load(open(os.path.join(saved["folder"], "run.json")))
        assert record["status"] == "TRAINED_NOT_APPROVED" and record["checkpoint"]["sha256"]
        try:
            TR.save_run(trained, gate, {}, runs_dir=d, run_id="r")
            raise AssertionError("overwrote a run")
        except FileExistsError:
            pass
        status = {"status": DI.M_READY, "checkpoint": os.path.join(saved["folder"], "checkpoint.pt"),
                  "classes": labels}
        scores = DI.load_model(status)(torch.zeros(31, DF.N_FEATURES))
        assert len(scores) == 2 and abs(sum(scores) - 1.0) < 1e-5
        assert record["model"]["n_features"] == DF.N_FEATURES and \
            record["model"]["feature_schema"] == DF.FEATURE_SCHEMA
        assert not os.path.isdir(TR.RUNS_DIR) or d.startswith(tempfile.gettempdir())
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ==================================================================== 13-18 whose stroke
def test_13_with_no_approved_model_every_contact_says_why():
    ctx, _ = _ctx()
    att = HA.layer(ctx)
    block = DI.layer(ctx, att)
    assert block["model_status"]["status"] == DI.M_NOT_TRAINED
    assert not os.path.exists(DI.CONFIG_PATH), "no owner-approved model has appeared"
    assert block["metrics"]["stroke_accuracy"] == "NOT_MEASURED"
    assert block["records"] and all(r["stroke"] == DI.UNKNOWN for r in block["records"])
    named = [r for r in block["records"] if r["hitter_track_id"] is not None]
    assert named and all(r["status"] == DI.S_NO_MODEL for r in named)


def test_14_an_unknown_hitter_gets_no_stroke_even_with_a_model():
    ctx, _ = _ctx()
    calls = []
    rec = {"frame": 36, "attribution": "UNKNOWN", "track_id": None,
           "abstention_reason": "SIDE_UNRESOLVED"}
    out = DI.classify_one(rec, ctx, (1280, 720), {"status": DI.M_READY, "classes": LABELS},
                          lambda w: calls.append(w) or [1.0] + [0.0] * 6)
    assert not calls and out["status"] == DI.S_HITTER_UNKNOWN and out["stroke"] == DI.UNKNOWN
    assert out["reasons"] == ["SIDE_UNRESOLVED"]


def test_15_the_window_reads_the_attributed_track_not_its_partner():
    """Doubles, same side: the two partners give different windows, and the one the model receives
    is the named track's, whichever partner stands further back."""
    ctx, _ = _ctx()
    att = HA.layer(ctx)
    rec = next(r for r in att["records"] if r["attribution"] == "TRACK")
    run = ctx.run_for(rec["frame"])
    court = ctx.court_for(run)
    side_tracks = [t for t in (1, 2, 3, 4) if SR.side_of_track(t) == rec["side"]]
    assert len(side_tracks) == 2 and rec["track_id"] in side_tracks
    partner = next(t for t in side_tracks if t != rec["track_id"])
    mine = DF.build(ctx, court, (1280, 720), rec["frame"], rec["track_id"], rec["side"])
    theirs = DF.build(ctx, court, (1280, 720), rec["frame"], partner, rec["side"])
    assert mine["features"] is not None and theirs["features"] is not None
    assert mine["features"].tolist() != theirs["features"].tolist()
    singles = DI.hitter_window(ctx, court, (1280, 720), rec["frame"], rec["track_id"], rec["side"])
    assert mine["features"][:, :len(DF.HITTER_NAMES)].tolist() == \
        singles["built"]["features"][:, DF.HITTER_INDEX].tolist(), "the hitter block is the track's"
    received = []

    def predict(w):
        received.append(w)
        return [1.0] + [0.0] * 6

    out = DI.classify_one(rec, ctx, (1280, 720), {"status": DI.M_READY, "classes": LABELS,
                                                  "confidence_threshold": 0.5}, predict)
    assert out["status"] == DI.S_CLASSIFIED and out["stroke"] == "smash"
    assert out["hitter_track_id"] == rec["track_id"]
    assert received[0].tolist() == mine["features"].tolist()


def test_16_a_predicted_row_is_a_missing_frame_not_a_pose():
    ctx, _ = _ctx()
    att = HA.layer(ctx)
    rec = next(r for r in att["records"] if r["attribution"] == "TRACK")
    court = ctx.court_for(ctx.run_for(rec["frame"]))
    before = DI.hitter_window(ctx, court, (1280, 720), rec["frame"], rec["track_id"], rec["side"])
    near = rec["frame"] + 3
    for row in ctx.by_frame[near]["players"]:
        if row.get("local_track_id") == rec["track_id"]:
            row["provenance"] = "predicted"
    after = DI.hitter_window(ctx, court, (1280, 720), rec["frame"], rec["track_id"], rec["side"])
    assert after["measured_pose_frames"] == before["measured_pose_frames"] - 1


def test_17_low_confidence_and_a_bad_model_output_are_unknown_never_a_fallback():
    ctx, _ = _ctx()
    rec = next(r for r in HA.layer(ctx)["records"] if r["attribution"] == "TRACK")
    status = {"status": DI.M_READY, "classes": LABELS, "confidence_threshold": 0.9}
    low = DI.classify_one(rec, ctx, (1280, 720), status, lambda w: [0.5, 0.5, 0, 0, 0, 0, 0])
    assert low["status"] == DI.S_LOW and low["stroke"] == DI.UNKNOWN and low["confidence"] == 0.5
    short = DI.classify_one(rec, ctx, (1280, 720), status, lambda w: [1.0])
    assert short["status"] == DI.S_FAILED and short["stroke"] == DI.UNKNOWN

    def boom(_):
        raise RuntimeError("x")

    failed = DI.classify_one(rec, ctx, (1280, 720), status, boom)
    assert failed["status"] == DI.S_FAILED and failed["reasons"] == ["RuntimeError"]


def test_18_only_the_approved_bytes_load():
    d = tempfile.mkdtemp()
    try:
        ck = os.path.join(d, "c.pt")
        open(ck, "wb").write(b"not the approved bytes")
        cfg = os.path.join(d, "m.json")
        tax = _taxonomy(d)
        base = {"checkpoint": ck, "checkpoint_sha256": "0" * 64, "classes": LABELS,
                "approved_by": "owner", "confidence_threshold": 0.5}
        json.dump(base, open(cfg, "w"))
        assert DI.model_status(cfg, taxonomy_path=tax)["status"] == DI.M_NOT_THE_BYTES
        json.dump({**base, "checkpoint_sha256": DI._sha256(ck)}, open(cfg, "w"))
        assert DI.model_status(cfg, taxonomy_path=tax)["status"] == DI.M_READY
        assert DI.model_status(cfg)["status"] == DI.M_NO_TAXONOMY, "no approved taxonomy today"
        json.dump({**base, "approved_by": "", "checkpoint_sha256": DI._sha256(ck)}, open(cfg, "w"))
        assert DI.model_status(cfg, taxonomy_path=tax)["status"] == DI.M_BAD_CONFIG
        ctx, _ = _ctx()
        json.dump({**base, "checkpoint_sha256": DI._sha256(ck)}, open(cfg, "w"))
        block = DI.layer(ctx, HA.layer(ctx), DI.model_status(cfg, taxonomy_path=tax))
        assert block["model_status"]["status"] == DI.M_LOAD_FAILED, "garbage is not loaded"
        assert all(r["stroke"] == DI.UNKNOWN for r in block["records"])
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ==================================================================== 19-23 taxonomy
def _rows(n=40, matches=3):
    return [{"event_id": "%s%d" % (c, i), "match_id": "m%d" % (i % matches), "label_a": c,
             "label_b": c, "label": c} for c in LABELS for i in range(n)]


def test_19_no_labels_means_not_validated():
    r = TV.validate([], LABELS, min_events_per_class=30, min_matches_per_class=3)
    assert r["verdict"] == TV.NO_DATA and r["insufficient_classes"] == LABELS
    assert r["agreement"]["kappa"] is None and r["imbalance_ratio"] is None


def test_20_a_supported_taxonomy_is_still_only_the_owners_input():
    r = TV.validate(_rows(), LABELS, min_events_per_class=30, min_matches_per_class=3, min_kappa=0.6)
    assert r["verdict"] == TV.SUPPORTED and r["approves_nothing"] is True
    assert r["agreement"]["kappa"] == 1.0 and r["imbalance_ratio"] == 1.0


def test_21_short_classes_imbalance_and_too_few_matches_are_named():
    rows = [x for x in _rows() if x["label"] != "lift"] + _rows(5)[-5:]
    r = TV.validate(rows, LABELS, min_events_per_class=30, min_matches_per_class=3)
    assert r["verdict"] == TV.INSUFFICIENT, "no agreement minimum is set: the shortage alone decides"
    assert r["per_class"]["lift"] == 0 and r["insufficient_classes"][0] in LABELS
    assert "lift" in r["insufficient_classes"]
    assert r["imbalance_ratio"] is None, "an empty class: undefined, not a number"
    one_match = _rows(40, matches=1)
    r = TV.validate(one_match, LABELS, min_events_per_class=30, min_matches_per_class=3)
    assert set(r["insufficient_classes"]) == set(LABELS), "a class from one match is not enough"
    skew = _rows(40) + [{"event_id": "x%d" % i, "match_id": "m1", "label_a": "smash",
                         "label_b": "smash", "label": "smash"} for i in range(40)]
    assert TV.validate(skew, LABELS, min_events_per_class=30,
                       min_matches_per_class=3)["imbalance_ratio"] == 2.0


def test_22_label_ambiguity_is_measured():
    rows = _rows()
    for r in rows[:12]:
        r["label_b"] = "clear" if r["label_a"] != "clear" else "lift"
    out = TV.validate(rows, LABELS, min_events_per_class=30, min_matches_per_class=3, min_kappa=0.99)
    assert out["agreement"]["kappa"] < 0.99 and out["agreement"]["below_minimum"] is True
    assert out["verdict"] == TV.INSUFFICIENT
    assert out["ambiguous_pairs"][0] == {"between": ["clear", "smash"], "events": 12}
    assert TV.kappa([("a", "a"), ("a", "a")]) is None, "no variation: undefined, not perfect"
    try:
        TV.validate([{"match_id": "m", "label_a": "block", "label_b": "block", "label": "block"}],
                    LABELS, min_events_per_class=1, min_matches_per_class=1)
        raise AssertionError("a label outside the classes passed")
    except ValueError:
        pass
    unsure = TV.validate([{"match_id": "m", "label_a": None, "label_b": "UNKNOWN", "label": None}],
                         LABELS, min_events_per_class=1, min_matches_per_class=1)
    assert unsure["unknown_share"] == 1.0


def test_23_the_proposed_mapping_keeps_unsupported_classes_unknown():
    mapping = json.load(open(os.path.join(ROOT, "config", "courtside_taxonomy_mapping.proposed.json"),
                             encoding="utf-8"))
    assert TV.mapping_problems(mapping) == []
    assert mapping["status"] == "PROPOSED_NOT_APPROVED_NOT_WIRED"
    bad = {"targets": ["smash"], "other_labels": [
        {"source": "net kill", "target": "smash", "match": "UNSUPPORTED", "rationale": "x"},
        {"source": "block", "target": "clear", "match": "EXACT", "rationale": ""}]}
    problems = TV.mapping_problems(bad)
    assert "UNSUPPORTED_MAPPED_TO_A_CLASS:net kill" in problems
    assert "TARGET_NOT_DECLARED:block" in problems and "NO_RATIONALE:block" in problems
    defs = json.load(open(os.path.join(ROOT, "config", "doubles_stroke_class_definitions.proposed.json"),
                          encoding="utf-8"))
    assert defs["status"].startswith("PROPOSED") and sorted(defs["classes"]) == sorted(LABELS)
    assert all(v["definition"] for v in defs["classes"].values())
    assert defs["annotation_instructions"]
    selected = json.load(open(os.path.join(ROOT, "config", "doubles_stroke_model.proposed.json"),
                              encoding="utf-8"))
    assert selected["trained"] is False and selected["checkpoint"] is None


# ==================================================================== 24-29 the arrays
def _rally_examples(matches=("m1", "m2", "m3", "m4", "m5"), labels=LABELS):
    """Events on a generated rally's contacts, with each named hitter a real track of that rally."""
    ctx, world = _ctx(contacts=((36, 2), (60, 1), (84, 2), (108, 1), (132, 2), (156, 1), (180, 2)))
    records = [r for r in HA.layer(ctx)["records"] if r["attribution"] == "TRACK"]
    events = []
    for m in matches:
        for i, label in enumerate(labels):
            r = records[i % len(records)]
            events.append(_event(len(events), m, label, contact_frame=r["frame"],
                                 hitter_track_id_at_contact=r["track_id"]))
    return events, world


def _gate_of(events):
    split = DS.split_by_match(events)
    return {"labels": list(LABELS), "examples": events, "split": split, "dataset": DS.manifest(
        events, split, LABELS), "quarantined": {}, "checks": []}


def test_24_the_arrays_hold_the_annotated_tracks_window_in_its_partition():
    events, world = _rally_examples()
    found = (SR.analysis(world), world["records"])
    gate = _gate_of(events)
    data = TR.build_arrays(gate, perception=lambda sha: found)
    assert data["build"]["left_out"] == {}, data["build"]
    for part, (x, y) in TR.ARRAY_KEYS.items():
        want = [e for e in sorted(events, key=lambda e: e["event_id"])
                if gate["split"][e["event_id"]] == part]
        assert data[x].shape == (len(want), 31, DF.N_FEATURES) and data[x].dtype.name == "float32"
        assert data[y].dtype.name == "int64"
        assert data[y].tolist() == [LABELS.index(e["stroke_label"]) for e in want]
    ctx = TR._context(found)
    first = next(e for e in sorted(events, key=lambda e: e["event_id"])
                 if gate["split"][e["event_id"]] == "TRAIN")
    court = ctx.court_for(ctx.run_for(first["contact_frame"]))
    side = DI.side_at_contact(ctx, court, first["contact_frame"], first["hitter_track_id_at_contact"])
    assert side in ("top", "bottom")
    named = DF.build(ctx, court, ctx.frame_geometry["frame_wh"], first["contact_frame"],
                     first["hitter_track_id_at_contact"], side)["features"]
    assert data["X_train"][0].tolist() == named.astype("float32").tolist()


def test_25_a_missing_track_is_left_out_and_counted_never_replaced_by_its_partner():
    events, world = _rally_examples()
    found = (SR.analysis(world), world["records"])
    ctx = TR._context(found)
    gone = dict(events[0], hitter_track_id_at_contact=99)
    assert TR.event_window(ctx, gone) == {"features": None,
                                          "reason": "HITTER_TRACK_NOT_MEASURED_AT_CONTACT"}
    data = TR.build_arrays(_gate_of([gone] + events[1:]), perception=lambda sha: found)
    assert data["build"]["left_out"] == {"HITTER_TRACK_NOT_MEASURED_AT_CONTACT": 1}
    assert sum(data["build"]["built"].values()) == len(events) - 1


def test_26_a_predicted_hitter_row_at_the_contact_has_no_side_and_no_window():
    events, world = _rally_examples()
    records = json.loads(json.dumps(world["records"]))
    frame, track = events[0]["contact_frame"], events[0]["hitter_track_id_at_contact"]
    for rec in records:
        if rec.get("frame_index") == frame:
            for row in rec["players"]:
                if row.get("local_track_id") == track:
                    row["provenance"] = "predicted"
    ctx = TR._context((SR.analysis(world), records))
    assert TR.event_window(ctx, events[0])["reason"] == "HITTER_TRACK_NOT_MEASURED_AT_CONTACT"


def test_27_an_empty_partition_or_an_untrained_class_refuses_with_no_weights():
    events, world = _rally_examples()
    found = (SR.analysis(world), world["records"])
    gate = _gate_of(events)
    held = next(e["video_sha256"] for e in events if gate["split"][e["event_id"]] == "HELDOUT")
    try:
        TR.build_arrays(gate, perception=lambda sha: None if sha == held else found)
        raise AssertionError("fit without a HELDOUT window")
    except TR.ArraysRefused as exc:
        assert "PARTITION_HAS_NO_WINDOW:HELDOUT" in str(exc)
    no_lift = [e for e in events if not (gate["split"][e["event_id"]] == "TRAIN"
                                         and e["stroke_label"] == "lift")]
    short = dict(gate, examples=no_lift)
    try:
        TR.build_arrays(short, perception=lambda sha: found)
        raise AssertionError("fit a class with no training window")
    except TR.ArraysRefused as exc:
        assert "CLASS_HAS_NO_TRAINING_WINDOW:lift" in str(exc)


def test_28_the_arrays_never_open_a_video():
    from src.contact_events import timeline as TL
    events, world = _rally_examples()
    analysis = dict(SR.analysis(world), video="E:/nowhere/never_opened.mp4")
    real = TL.build
    given = []
    TL.build = lambda frames, video, **k: given.append(video) or real(frames, video, **k)
    try:
        TR.build_arrays(_gate_of(events), perception=lambda sha: (analysis, world["records"]))
    finally:
        TL.build = real
    assert given and set(given) == {None}, "the file reaches the timeline, which would read it"


def test_29_a_whole_run_on_generated_records_in_a_temp_folder_stays_unapproved():
    """Generated records and random-start weights, deleted with the folder: the pipeline's plumbing,
    never a measurement of a stroke classifier."""
    events, world = _rally_examples()
    found = (SR.analysis(world), world["records"])
    d = tempfile.mkdtemp()
    try:
        export = _export(os.path.join(d, "x"), events)
        probe = TR.training_gate(export, **_ready_kw(d))
        kw = _ready_kw(d, probe["dataset"]["dataset_sha256"])
        out = TR.run(export, lambda g: TR.build_arrays(g, perception=lambda sha: found), epochs=1,
                     runs_dir=os.path.join(d, "runs"), **kw)
        assert out["trained"] is True and out["record"]["status"] == "TRAINED_NOT_APPROVED"
        assert out["record"]["window_build"]["left_out"] == {}
        assert out["record"]["metrics"]["heldout"]["stroke"], "HELDOUT was read after selection"
        assert DI.model_status(os.path.join(d, "absent.json"), os.path.join(d, "runs"))["status"] \
            == DI.M_NOT_APPROVED, "a run does not approve itself"
        refused = TR.run(export, lambda g: (_ for _ in ()).throw(TR.ArraysRefused("NO")), epochs=1,
                         runs_dir=os.path.join(d, "other"), **kw)
        assert refused["trained"] is False and refused["failing"] == ["NO"]
        assert not os.path.exists(os.path.join(d, "other"))
    finally:
        shutil.rmtree(d, ignore_errors=True)
    assert not os.path.isdir(TR.RUNS_DIR), "nothing reached the project's runs folder"


def test_30_the_command_refuses_today_even_when_told_to_train():
    import subprocess
    p = subprocess.run([sys.executable, "-X", "utf8",
                        os.path.join(ROOT, "scripts", "doubles_stroke_train.py"), "--train"],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       env=dict(os.environ, PYTHONUTF8="1"), timeout=900)
    assert p.returncode == 3, p.stdout + p.stderr
    doc = json.loads(p.stdout)
    assert doc["verdict"] == TR.REFUSED and doc["training_started"] is False
    assert not os.path.isdir(TR.RUNS_DIR)


# ==================================================================== 31-41 the four-player adaptation
FOUR = ((36, 1), (60, 2), (84, 3), (108, 4))


def _ctx_kw(contacts=FOUR, **kw):
    world = SR.rally(contacts=contacts, doubles=True, **kw)
    events = [{"frame": k["frame"], "side": k["side"]} for k in world["contacts"]]
    result = {"contact": {"events": events}, "rally": {"rallies": []},
              "discipline": {"state": "DOUBLES"}}
    return PL.Context(world["records"], SR.analysis(world), result, None, GEOM), world


def _named(frame, track, **kw):
    return {"event_id": "c%d" % frame, "frame": frame, "attribution": "TRACK", "track_id": track,
            "side": SR.side_of_track(track), "confidence": 0.7, **kw}


READY = {"status": DI.M_READY, "classes": LABELS, "confidence_threshold": 0.5, "sha256": "ab" * 32}


def _recorder(received):
    def predict(w):
        received.append(w)
        return [1.0] + [0.0] * 6
    return predict


def test_31_each_of_the_four_players_is_classified_from_its_own_window():
    ctx, _ = _ctx_kw()
    court = ctx.court_for(ctx.run_for(36))
    windows = []
    for frame, track in FOUR:
        received = []
        out = DI.classify_one(_named(frame, track), ctx, (1280, 720), READY, _recorder(received))
        assert out["status"] == DI.S_CLASSIFIED and out["hitter_track_id"] == track, out
        built = DF.build(ctx, court, (1280, 720), frame, track, SR.side_of_track(track))
        assert received[0].shape == (31, DF.N_FEATURES)
        assert received[0].tolist() == built["features"].tolist()
        roles = out["evidence"]["roles"]
        same = [t for t in (1, 2, 3, 4) if t != track and SR.side_of_track(t) == SR.side_of_track(track)]
        across = sorted(t for t in (1, 2, 3, 4) if SR.side_of_track(t) != SR.side_of_track(track))
        assert roles["partner"] == same[0], "the partner is the other track on the hitter's half"
        assert sorted([roles["opponent_front"], roles["opponent_rear"]]) == across
        assert out["evidence"]["role_reasons"] == []
        windows.append(received[0].tolist())
    assert all(windows[i] != windows[j] for i in range(4) for j in range(i + 1, 4))
    col = DF.FEATURE_NAMES.index("partner.present")
    assert all(w[15][col] == 1.0 for w in windows), "the partner is present at the contact"
    assert DF.N_FEATURES == 122 and not any(n.startswith("opponent.") for n in DF.FEATURE_NAMES), \
        "the single-opponent columns are replaced, not kept beside the doubles block"


def test_32_the_attribution_reaches_the_classifier_unchanged_and_a_wrong_one_is_not_corrected():
    ctx, _ = _ctx_kw()
    att = HA.layer(ctx)
    block = DI.layer(ctx, att, READY, _recorder([]))
    assert len(block["records"]) == len(att["records"])
    for a, s in zip(att["records"], block["records"]):
        assert (s["frame"], s["hitter_track_id"], s["hitter_attribution_status"],
                s["hitter_attribution_confidence"]) == (a["frame"], a["track_id"], a["attribution"],
                                                        a["confidence"])
        assert (s["status"] == DI.S_CLASSIFIED) == (a["attribution"] == "TRACK")
    # a wrong attribution (the partner) is read as the partner's stroke and says so
    court = ctx.court_for(ctx.run_for(60))
    received = []
    wrong = DI.classify_one(_named(60, 4), ctx, (1280, 720), READY, _recorder(received))
    assert wrong["hitter_track_id"] == 4 and wrong["evidence"]["roles"]["partner"] == 2
    assert received[0].tolist() == DF.build(ctx, court, (1280, 720), 60, 4, "bottom")[
        "features"].tolist()
    # and the evaluation never scores it as the true hitter's stroke
    from scripts import doubles_evaluation as EV
    truth = [{"event_id": "a", "match_id": "m", "hitter": "B", "stroke": "smash", "frame": 60},
             {"event_id": "b", "match_id": "m", "hitter": "B", "stroke": "drop", "frame": 84}]
    pred = [{"event_id": "a", "hitter": "D", "stroke": "smash"},
            {"event_id": "b", "hitter": "B", "stroke": "drop"}]
    doc = EV.score(truth, pred, LABELS)
    assert doc["stroke_on_wrong_hitter"]["named"] == 1
    assert doc["stroke_on_wrong_hitter"]["label_equal_to_the_true_hitters"] == 1
    assert doc["stroke_given_correct_hitter"]["contacts"] == 1
    assert doc["stroke_given_correct_hitter"]["accuracy_overall"] == 1.0
    assert doc["hitter"]["wrong"] == 1
    assert set(doc["by_group"]["stroke"]["player"]) == {"B"}


def test_33_an_unknown_hitter_abstains_and_every_record_names_its_model():
    ctx, _ = _ctx_kw()
    calls = []
    out = DI.classify_one({"event_id": "x", "frame": 60, "attribution": "UNKNOWN", "track_id": None,
                           "abstention_reason": "SIDE_UNRESOLVED"}, ctx, (1280, 720), READY,
                          _recorder(calls))
    assert not calls and out["abstention_reason"] == "SIDE_UNRESOLVED"
    assert out["hitter_stable_player_id"] is None and out["stroke"] == DI.UNKNOWN
    assert out["model_version"] == "%s+%s+checkpoint:%s" % (DI.VERSION, DF.FEATURE_SCHEMA,
                                                            "ab" * 6)
    none = DI.layer(ctx, HA.layer(ctx))
    assert none["model_version"].endswith("no_model:" + DI.M_NOT_TRAINED)
    for rec in none["records"]:
        assert rec["stroke"] == DI.UNKNOWN and rec["abstention_reason"] and rec["confidence"] is None
    named = DI.classify_one(_named(60, 2), ctx, (1280, 720), READY, _recorder([]))
    assert named["abstention_reason"] is None and named["status"] == DI.S_CLASSIFIED


def test_34_an_unsupported_class_never_becomes_a_class():
    d = tempfile.mkdtemp()
    try:
        tax = _taxonomy(d)
        ck = os.path.join(d, "c.pt")
        open(ck, "wb").write(b"x")
        cfg = os.path.join(d, "m.json")
        base = {"checkpoint": ck, "checkpoint_sha256": DI._sha256(ck), "approved_by": "owner",
                "confidence_threshold": 0.5}
        for classes in (LABELS[:-1] + ["block"], list(reversed(LABELS)), LABELS[:-1]):
            json.dump({**base, "classes": classes}, open(cfg, "w"))
            assert DI.model_status(cfg, taxonomy_path=tax)["status"] == DI.M_CLASSES, classes
        json.dump({**base, "classes": LABELS}, open(cfg, "w"))
        assert DI.model_status(cfg, taxonomy_path=tax)["status"] == DI.M_READY
    finally:
        shutil.rmtree(d, ignore_errors=True)
    assert DS.screen_record(_event(1, "m", "block"), LABELS) == ["LABEL_OUTSIDE_THE_APPROVED_TAXONOMY"]
    from scripts import doubles_evaluation as EV
    truth = [{"event_id": "a", "match_id": "m", "hitter": "A", "stroke": "block", "frame": 1},
             {"event_id": "b", "match_id": "m", "hitter": "A", "stroke": "UNKNOWN", "frame": 2},
             {"event_id": "c", "match_id": "m", "hitter": "A", "stroke": "smash", "frame": 3}]
    pred = [{"event_id": "a", "hitter": "A", "stroke": "drive"},
            {"event_id": "b", "hitter": "A", "stroke": None},
            {"event_id": "c", "hitter": "A", "stroke": "smash"}]
    doc = EV.score(truth, pred, LABELS)
    assert doc["stroke"]["contacts"] == 1, "only the in-taxonomy truth is scored as a class"
    assert doc["stroke_truth_outside_taxonomy"] == {"events": 2, "named_by_model": 1,
                                                    "true_labels": ["UNKNOWN", "block"]}


def test_35_missing_pose_or_shuttle_gives_no_window_and_no_call():
    calls = []
    ctx, _ = _ctx_kw(no_pose_tracks=(2,))
    out = DI.classify_one(_named(60, 2), ctx, (1280, 720), READY, _recorder(calls))
    assert out["status"] == DI.S_WINDOW and out["abstention_reason"].startswith("HITTER_NOT_ASSOCIATED")
    ctx, _ = _ctx_kw()
    for g in range(45, 76):
        if g in (60, 61, 62):
            continue
        for row in ctx.by_frame[g]["players"]:
            if row.get("local_track_id") == 2:
                row["pose"] = None
    out = DI.classify_one(_named(60, 2), ctx, (1280, 720), READY, _recorder(calls))
    assert out["abstention_reason"] == DF.R_FEW_POSE and out["evidence"]["measured_pose_frames"] == 3
    ctx, _ = _ctx_kw(shuttle_gaps=((44, 76),))
    out = DI.classify_one(_named(60, 2), ctx, (1280, 720), READY, _recorder(calls))
    assert out["abstention_reason"] == DF.R_FEW_SHUTTLE and out["evidence"]["observed_shuttle_frames"] == 0
    assert not calls, "the model never saw a window below the minimum evidence"
    # a missing partner is masked, not a refusal and not a guess
    ctx, _ = _ctx_kw(absent={4: (40, 80)})
    received = []
    out = DI.classify_one(_named(60, 2), ctx, (1280, 720), READY, _recorder(received))
    assert out["status"] == DI.S_CLASSIFIED and "partner" not in out["evidence"]["roles"]
    assert out["evidence"]["role_reasons"] == [DF.R_NO_PARTNER]
    cols = [i for i, n in enumerate(DF.FEATURE_NAMES) if n.startswith("partner.")]
    assert all(received[0][t][i] == 0.0 for t in range(31) for i in cols)


def test_36_a_saved_checkpoint_loads_and_classifies_through_the_layer_and_a_wrong_one_does_not():
    import numpy as np
    import torch
    labels = ["smash", "clear"]
    d = tempfile.mkdtemp()
    try:
        rng = np.random.default_rng(1)
        data = {k: rng.normal(size=(10, 31, DF.N_FEATURES)).astype("float32")
                for k in ("X_train", "X_val", "X_test")}
        for k in ("y_train", "y_val", "y_test"):
            data[k] = np.arange(10) % 2
        trained = TR.fit(data, labels, epochs=1, batch_size=5)
        gate = {"labels": labels, "dataset": {"dataset_sha256": "x"}, "quarantined": {}, "checks": []}
        saved = TR.save_run(trained, gate, {"note": "random tensors"}, runs_dir=d, run_id="r")
        tax = _taxonomy(d, labels=labels)
        cfg = os.path.join(d, "m.json")
        json.dump({"checkpoint": os.path.join(saved["folder"], "checkpoint.pt"),
                   "checkpoint_sha256": saved["sha256"], "classes": labels, "approved_by": "owner",
                   "confidence_threshold": 0.0}, open(cfg, "w"))
        status = DI.model_status(cfg, taxonomy_path=tax)
        assert status["status"] == DI.M_READY
        ctx, _ = _ctx_kw()
        block = DI.layer(ctx, HA.layer(ctx), status)
        assert block["model_status"]["status"] == DI.M_READY
        assert block["model_version"].endswith("checkpoint:" + saved["sha256"][:12])
        attributed = [r for r in block["records"] if r["hitter_attribution_status"] == "TRACK"]
        assert attributed and all(r["status"] == DI.S_CLASSIFIED and r["stroke"] in labels
                                  and 0.0 <= r["confidence"] <= 1.0 for r in attributed)
        # bytes that are not this taxonomy's model, or not on this feature schema, are refused
        for bad, reason in (({"classes": ["clear", "smash"]}, "CHECKPOINT_CLASSES_DIFFER"),
                            ({"feature_schema": "stroke_temporal_features/1"}, "CHECKPOINT_NOT_TRAINED_ON")):
            payload = torch.load(os.path.join(saved["folder"], "checkpoint.pt"), weights_only=True)
            path = os.path.join(d, "bad.pt")
            torch.save({**payload, **bad}, path)
            json.dump({"checkpoint": path, "checkpoint_sha256": DI._sha256(path), "classes": labels,
                       "approved_by": "owner", "confidence_threshold": 0.0}, open(cfg, "w"))
            refused = DI.layer(ctx, HA.layer(ctx), DI.model_status(cfg, taxonomy_path=tax))
            assert refused["model_status"]["status"] == DI.M_LOAD_FAILED
            assert refused["model_status"]["reason"].startswith(reason)
            assert all(r["stroke"] == DI.UNKNOWN for r in refused["records"])
        # a network fitted on other arrays records its own width, and is refused for that
        narrow = {k: (v[:, :, :104] if k.startswith("X_") else v) for k, v in data.items()}
        other = TR.save_run(TR.fit(narrow, labels, epochs=1, batch_size=5), gate, {}, runs_dir=d,
                            run_id="narrow")
        assert other["record"]["model"]["n_features"] == 104
        path = os.path.join(other["folder"], "checkpoint.pt")
        json.dump({"checkpoint": path, "checkpoint_sha256": other["sha256"], "classes": labels,
                   "approved_by": "owner", "confidence_threshold": 0.0}, open(cfg, "w"))
        refused = DI.layer(ctx, HA.layer(ctx), DI.model_status(cfg, taxonomy_path=tax))
        assert refused["model_status"]["reason"].startswith("CHECKPOINT_NOT_TRAINED_ON")
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_37_the_counts_cover_every_player_class_and_match():
    events, world = _rally_examples()
    slot = {1: "A", 2: "B", 3: "C", 4: "D"}
    for e in events:
        e["hitter"] = slot[e["hitter_track_id_at_contact"]]
    found = (SR.analysis(world), world["records"])
    gate = _gate_of(events)
    per_player = gate["dataset"]["per_player_per_class"]
    assert sum(sum(v.values()) for v in per_player.values()) == len(events)
    assert set(per_player) == {slot[e["hitter_track_id_at_contact"]] for e in events}
    data = TR.build_arrays(gate, perception=lambda sha: found)
    build = data["build"]
    for part in DS.PARTITIONS:
        assert sum(build["per_partition_per_player"][part].values()) == build["built"][part]
        assert sum(build["per_partition_per_match"][part].values()) == build["built"][part]
    assert len(data["heldout_tags"]) == len(data["y_test"])
    assert {t["match_id"] for t in data["heldout_tags"]} == {
        e["match_id"] for e in events if gate["split"][e["event_id"]] == "HELDOUT"}
    assert all(t["camera_view"] == "NOT_RECORDED" for t in data["heldout_tags"]), \
        "the export has no camera view, and none is invented"


def test_38_classification_reads_records_never_the_video():
    import cv2
    opened = []
    real = cv2.VideoCapture
    cv2.VideoCapture = lambda *a, **k: opened.append(a) or real(*a, **k)
    try:
        ctx, _ = _ctx_kw()
        DI.layer(ctx, HA.layer(ctx), READY, _recorder([]))
        events, world = _rally_examples()
        TR.build_arrays(_gate_of(events), perception=lambda sha: (SR.analysis(world), world["records"]))
    finally:
        cv2.VideoCapture = real
    assert opened == []


def test_39_the_panel_and_overlay_show_status_model_version_and_stable_id():
    from streamlit_app.services import trajectory_evidence_service as TES
    ctx, _ = _ctx_kw()
    for g in ctx.by_frame:
        for row in ctx.by_frame[g].get("players") or []:
            if row.get("local_track_id") == 2:
                row["identity"] = {"stable_player_id": "PLAYER_2", "identity_status": "MATCHED"}
    att = HA.layer(ctx)
    stroke = DI.layer(ctx, att, READY, _recorder([]))
    result = {"trajectory_layers": {}, "side_first_attribution": att, "hitter_stroke": stroke,
              "discipline": {"state": "DOUBLES"}}
    rows = TES.evidence(result)["contacts"]
    by_frame = {r["frame"]: r for r in rows}
    assert by_frame[60]["hitter_stable_player_id"] == "PLAYER_2"
    assert by_frame[60]["stroke"] == "smash" and by_frame[60]["stroke_status"] == DI.S_CLASSIFIED
    assert by_frame[60]["stroke_model_version"] == stroke["model_version"]
    other = [r for r in rows if r["frame"] != 60 and r["stroke_status"] == DI.S_CLASSIFIED]
    assert other and all(r["hitter_stable_player_id"] is None for r in other)
    unknown = [r for r in rows if r["stroke_status"] == DI.S_HITTER_UNKNOWN]
    assert all(r["stroke"] == TES.UNKNOWN and r["stroke_reason"] for r in unknown)
    singles = TES.evidence(dict(result, discipline={"state": "SINGLES"}))["contacts"]
    assert all(r["stroke_model_version"] is None and r["stroke_status"] is None for r in singles)


def test_40_with_the_layers_off_no_stroke_is_computed_or_shown():
    from src.contact_events import trajectory_layers as TRL
    from streamlit_app.services import trajectory_evidence_service as TES
    world = SR.rally(contacts=FOUR, doubles=True)
    result = {"contact": {"events": [{"frame": k["frame"], "side": k["side"]}
                                     for k in world["contacts"]]},
              "rally": {"rallies": []}, "discipline": {"state": "DOUBLES"}}
    before = json.dumps(result, sort_keys=True)
    off = TRL.Switch(TRL.DEFAULTS, "<test>", TRL.STATUS_NO_FILE)
    TRL.attach(result, world["records"], SR.analysis(world), off, frame_geometry=GEOM)
    assert json.dumps(result, sort_keys=True) == before, "nothing is added with every layer off"
    assert TES.evidence(result) == {"schema": TES.SCHEMA, "present": False}
    assert TRL.load().any_enabled is False, "the project's own switch is off"
    on = TRL.Switch({**TRL.DEFAULTS, "side_first_attribution": True}, "<test>", TRL.STATUS_LOADED)
    TRL.attach(result, world["records"], SR.analysis(world), on, frame_geometry=GEOM)
    block = result["hitter_stroke"]
    assert block["model_status"]["status"] == DI.M_NOT_TRAINED, "no approved model today"
    assert all(r["stroke"] == DI.UNKNOWN for r in block["records"])


def test_41_the_stable_id_is_the_identity_layers_and_never_made_from_a_track():
    ctx, _ = _ctx_kw()
    assert DI.stable_id_at(ctx, 60, 2) == {"id": None, "reason": "IDENTITY_LAYER_NOT_IN_THIS_RESULT"}
    assert DI.stable_id_at(ctx, 60, 99)["reason"] == "HITTER_TRACK_NOT_IN_THE_CONTACT_FRAME"
    row = next(r for r in ctx.by_frame[60]["players"] if r.get("local_track_id") == 2)
    row["identity"] = {"stable_player_id": None, "identity_status": "UNRESOLVED"}
    assert DI.stable_id_at(ctx, 60, 2) == {"id": None,
                                           "reason": "NO_STABLE_ID_FOR_THIS_TRACK:UNRESOLVED"}
    row["identity"] = {"stable_player_id": "P7", "identity_status": "MATCHED"}
    assert DI.stable_id_at(ctx, 60, 2) == {"id": "P7", "reason": None}


def test_42_roles_come_from_measured_rows_by_depth_and_are_never_guessed():
    feet = {1: (1.6, 3.4), 3: (4.5, 6.0), 2: (1.6, 10.0), 4: (4.5, 10.0)}
    ctx, _ = _ctx_kw(feet_m=feet)
    court = DF.sized_court(ctx.court_for(ctx.run_for(60)), (1280, 720))
    placed = DF.roles_at_contact(ctx, court, 60, 2)
    assert placed["roles"] == {"partner": 4, "opponent_front": 3, "opponent_rear": 1}, placed
    # the role columns hold that track's place, relative to the hitter
    built = DF.build(ctx, ctx.court_for(ctx.run_for(60)), (1280, 720), 60, 2, "bottom")
    rows = DF.measured_rows(ctx, 60)
    h, p = DF.court_xy(rows[2], court), DF.court_xy(rows[4], court)
    at = {n: built["features"][15][i] for i, n in enumerate(DF.FEATURE_NAMES)}
    assert abs(at["partner.court_x"] - p[0]) < 1e-5 and abs(at["partner.court_y"] - p[1]) < 1e-5
    assert abs(at["partner.dx_to_hitter"] - (p[0] - h[0])) < 1e-5
    assert at["opponent_front.present"] == 1.0 and at["opponent_rear.present"] == 1.0
    # a second track on the hitter's half, or a third on the other: that role stays empty
    extra = dict(next(r for r in ctx.by_frame[60]["players"] if r.get("local_track_id") == 4),
                 local_track_id=9)
    ctx.by_frame[60]["players"].append(extra)
    assert DF.roles_at_contact(ctx, court, 60, 2)["reasons"] == [DF.R_PARTNER_AMBIGUOUS]
    assert "partner" not in DF.roles_at_contact(ctx, court, 60, 2)["roles"]
    ctx.by_frame[60]["players"].remove(extra)
    third = dict(next(r for r in ctx.by_frame[60]["players"] if r.get("local_track_id") == 1),
                 local_track_id=8)
    ctx.by_frame[60]["players"].append(third)
    placed = DF.roles_at_contact(ctx, court, 60, 2)
    assert placed["reasons"] == [DF.R_OPPONENTS_AMBIGUOUS] and set(placed["roles"]) == {"partner"}
    ctx.by_frame[60]["players"].remove(third)
    # a predicted row is not a measured place
    for row in ctx.by_frame[60]["players"]:
        if row.get("local_track_id") == 4:
            row["provenance"] = "predicted"
    assert DF.roles_at_contact(ctx, court, 60, 2)["reasons"] == [DF.R_NO_PARTNER]


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]


def main() -> int:
    failed = 0
    for t in TESTS:
        try:
            t()
            print("  PASS", t.__name__)
        except Exception as exc:                                          # noqa: BLE001
            failed += 1
            print("  FAIL %s: %s: %s" % (t.__name__, type(exc).__name__, str(exc)[:400]))
    print("\n%d passed, %d failed" % (len(TESTS) - failed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
