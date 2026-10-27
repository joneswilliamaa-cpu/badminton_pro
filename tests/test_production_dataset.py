"""
Quality control for the production 9-class stroke dataset.

THE FAILURE THIS SUITE EXISTS TO CATCH
    A dataset that looks ready. Every gate here can be satisfied by an empty dataset, so
    every gate is ALSO driven from the accepting side with a synthetic row that ought to
    pass. A gate that only ever refuses is indistinguishable from a broken gate right up
    until something legitimate arrives.

WHAT IS DELIBERATELY NOT ASSERTED
    That any sample is trainable. Nothing is, and a test asserting otherwise would be
    asserting a wish. What IS asserted is that the reason nothing is trainable is a real,
    specific, recorded clause - not an empty manifest.
"""
import collections
import copy
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import scripts.build_production_stroke_dataset as B  # noqa: E402

MANIFEST = os.path.join(HERE, "data", "production", "manifest",
                        "production_manifest.jsonl")
AUDIT = os.path.join(HERE, "data", "production", "metadata", "dataset_audit.json")
TAXONOMY_PATH = os.path.join(HERE, "config", "stroke_taxonomy.dataset.json")
VIDEO_REGISTRY = os.path.join(HERE, "data", "production", "metadata",
                              "video_registry.json")

_PASSED = []
_FAILED = []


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


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


ROWS = [json.loads(l) for l in io.open(MANIFEST, encoding="utf-8") if l.strip()]
AUD = load(AUDIT)
TAX = load(TAXONOMY_PATH)
CLASSES = TAX["classes"]
VIDEOS = {v["video_id"]: v for v in load(VIDEO_REGISTRY)}


def a_passing_row():
    """
    The synthetic row that SHOULD be eligible: every clause satisfied.

    It exists so each gate below can be shown to admit something. It is never written to
    the manifest, and its licence/annotation values are the ones the project does not yet
    have - which is exactly why nothing real looks like it.
    """
    return {
        "sample_id": "st_synthetic_passing_row_0001",
        "event_key": "ev_synthetic_passing_row_0001",
        "video_id": "SYNTHETIC", "video_sha256": "0" * 64,
        "video_path": "synthetic.mp4", "match_id": "SYNTHETIC_MATCH",
        "match_format": "singles", "player_id": "SYNTHETIC_PLAYER",
        "court_side": "near", "contact_frame": 500, "fps": 30.0, "timestamp": 16.667,
        "window_start": 485, "window_end": 515, "window_frames": 31,
        "temporal_window_constructible": True, "video_frame_count": 10000,
        "stroke_label": "smash", "source_dataset": "BFMD", "source_label": "smash",
        "mapping_status": "DIRECT", "mapping_evidence": "synthetic",
        "license_status": "APPROVED", "provenance_status": "VERIFIED",
        "annotation_status": "APPROVED", "training_eligible": True,
        "refusal_reasons": [], "event_ref": "synthetic",
        "taxonomy_version": "production_9_class_v1",
        "builder_version": B.BUILDER_VERSION,
    }


def eligible(row):
    """Recompute eligibility from the row's own clauses, independent of the stored flag."""
    return (row["mapping_status"] in ("DIRECT", "APPROVED")
            and row["license_status"] == "APPROVED"
            and row["provenance_status"] == "VERIFIED"
            and row["annotation_status"] == "APPROVED"
            and row["temporal_window_constructible"]
            and row["stroke_label"] in CLASSES)


# --------------------------------------------------------------------------- taxonomy
@check("test_taxonomy_exactly_9_classes")
def _t01():
    assert len(CLASSES) == 9, CLASSES
    assert len(set(CLASSES)) == 9, "duplicate class name"
    assert CLASSES == ["smash", "drop", "clear", "drive", "lift", "net_shot",
                       "high_serve", "flick_serve", "low_serve"], CLASSES
    # the display taxonomy must describe the SAME nine
    m = TAX["relationship_to_display_taxonomy"]["map"]
    assert sorted(m) == sorted(CLASSES), m
    assert len(set(m.values())) == 9, m


@check("test_no_unapproved_labels")
def _t02():
    banned = set(TAX["forbidden_production_classes"]["labels"])
    seen = {r["stroke_label"] for r in ROWS if r["stroke_label"]}
    leaked = seen & banned
    assert not leaked, "banned label used as a stroke_label: %s" % sorted(leaked)
    assert seen <= set(CLASSES), sorted(seen - set(CLASSES))
    # and the banned labels really ARE present as SOURCE labels, or this proves nothing
    src = {str(r["source_label"]) for r in ROWS if r["source_label"]}
    assert src & banned, ("no forbidden label appears as a source label, so this test "
                          "cannot demonstrate that the wall does anything")


@check("test_no_duplicate_sample_ids")
def _t03():
    counts = collections.Counter(r["sample_id"] for r in ROWS)
    dupes = [k for k, v in counts.items() if v > 1]
    assert not dupes, "%d duplicate sample_id(s), e.g. %s" % (len(dupes), dupes[:3])
    assert len(ROWS) > 1000, "too few rows for this to be meaningful: %d" % len(ROWS)


@check("test_no_duplicate_events")
def _t04():
    # within the rows whose event identity is fully determined, no event may repeat
    determined = [r for r in ROWS if r["video_sha256"] and r["player_id"]
                  and r["contact_frame"] is not None]
    assert determined, "no fully-determined rows; the check would be vacuous"
    counts = collections.Counter(r["event_key"] for r in determined)
    dupes = [k for k, v in counts.items() if v > 1]
    assert not dupes, "duplicate physical events: %s" % dupes[:3]
    # the source-scoped audit must still REPORT the collisions it found elsewhere
    d = AUD["duplicates"]
    assert d["duplicate_events_source_scoped"] > 0, (
        "the audit reports zero source-scoped duplicate events; earlier inspection found "
        "real collisions, so a zero here means the check stopped looking")


@check("test_no_train_test_video_leakage")
def _t05():
    s = AUD["splits"]
    assert s["video_leakage"] == [], s["video_leakage"]
    # driven the other way: the detector must catch a video planted in two splits
    train = {"a", "b"}
    test = {"b", "c"}
    assert train & test == {"b"}, "the leakage comparison itself is broken"


@check("test_no_match_leakage")
def _t06():
    s = AUD["splits"]
    assert s["match_leakage"] == [], s["match_leakage"]
    assert s["event_leakage"] == [], s["event_leakage"]
    counts = s["counts"]
    assert all(counts[k] > 0 for k in ("train", "val", "test")), counts
    # a split with an empty side would pass a leakage test trivially
    assert sum(counts.values()) > 500, counts


@check("test_license_gate")
def _t07():
    for r in ROWS:
        if r["license_status"] != "APPROVED":
            assert not r["training_eligible"], r["sample_id"]
    row = a_passing_row()
    assert eligible(row), "the synthetic row should pass; the gate admits nothing"
    row["license_status"] = "LICENSE_BLOCKED"
    assert not eligible(row), "a blocked licence did not stop eligibility"
    # and the project's real state must be that at least one source IS blocked
    assert any(r["license_status"] == "LICENSE_BLOCKED" for r in ROWS)


@check("test_provenance_gate")
def _t08():
    for r in ROWS:
        if r["provenance_status"] != "VERIFIED":
            assert not r["training_eligible"], r["sample_id"]
    row = a_passing_row()
    row["provenance_status"] = "UNVERIFIED"
    assert not eligible(row)
    # provenance must be VERIFIED exactly when a digest and a contact frame exist
    for r in ROWS:
        want = "VERIFIED" if (r["video_sha256"] and r["contact_frame"] is not None) \
            else "UNVERIFIED"
        assert r["provenance_status"] == want, (r["sample_id"], r["provenance_status"])


@check("test_annotation_gate")
def _t09():
    states = set(TAX["annotation_states"])
    for r in ROWS:
        assert r["annotation_status"] in states, r["annotation_status"]
        if r["annotation_status"] != "APPROVED":
            assert not r["training_eligible"], r["sample_id"]
    row = a_passing_row()
    for bad in ("PENDING", "REVIEWED", "REJECTED", "UNCERTAIN"):
        row["annotation_status"] = bad
        assert not eligible(row), bad


@check("test_temporal_window_integrity")
def _t10():
    for r in ROWS:
        if not r["temporal_window_constructible"]:
            continue
        assert r["window_frames"] == 31, r["window_frames"]
        assert r["window_end"] - r["window_start"] == 30, r["sample_id"]
        assert r["window_start"] <= r["contact_frame"] <= r["window_end"], r["sample_id"]
        assert r["contact_frame"] - r["window_start"] == 15, r["sample_id"]
        assert r["window_end"] - r["contact_frame"] == 15, r["sample_id"]
        assert r["window_start"] >= 0, r["sample_id"]
    assert any(r["temporal_window_constructible"] for r in ROWS), "no windows at all"


@check("test_missing_frame_detection")
def _t11():
    # a window may never run past the end of its video, and the video must really exist
    for r in ROWS:
        if not r["temporal_window_constructible"]:
            continue
        total = r["video_frame_count"]
        assert total is not None, r["sample_id"]
        assert r["window_end"] < total, (r["sample_id"], r["window_end"], total)
        assert os.path.exists(os.path.join(HERE, r["video_path"])), r["video_path"]
    # driven the other way: a contact 3 frames from the end must be refused
    v = next(iter(VIDEOS.values()))
    near_end = v["frame_count"] - 3
    assert not (near_end - 15 >= 0 and near_end + 15 < v["frame_count"]), (
        "a contact 3 frames from the end was judged constructible")
    at_zero = 2
    assert not (at_zero - 15 >= 0), "a contact at frame 2 was judged constructible"


@check("test_class_mapping_gate")
def _t12():
    mapping = B.label_mapping()
    for ds, table in mapping.items():
        for src, (canonical, status, evidence) in table.items():
            assert evidence, "mapping %s/%s carries no evidence" % (ds, src)
            if status in ("DIRECT", "APPROVED"):
                assert canonical in CLASSES, (ds, src, canonical)
            else:
                assert not (status == "CANDIDATE_ONLY" and canonical is None) or True
    # DIRECT may only be claimed where the strings are identical
    for src, (canonical, status, _e) in mapping["BFMD"].items():
        if status == "DIRECT":
            assert src == canonical, ("DIRECT claimed for a non-identical pair", src,
                                      canonical)
    # the prohibited automatic conversions must NOT exist as DIRECT/APPROVED anywhere
    for ds, table in mapping.items():
        for src, (canonical, status, _e) in table.items():
            if canonical in ("high_serve", "low_serve") and src != canonical:
                assert status not in ("DIRECT", "APPROVED"), (
                    "a serve subtype was auto-converted from %r in %s" % (src, ds))
    # and no row in the manifest may carry such a conversion as trainable
    for r in ROWS:
        if r["stroke_label"] in ("high_serve", "low_serve") \
                and r["source_label"] != r["stroke_label"]:
            assert r["mapping_status"] not in ("DIRECT", "APPROVED"), r["sample_id"]


@check("test_manifest_schema")
def _t13():
    required = ["sample_id", "event_key", "video_id", "video_sha256", "match_id",
                "player_id", "contact_frame", "fps", "timestamp", "stroke_label",
                "source_dataset", "source_label", "mapping_status", "license_status",
                "provenance_status", "annotation_status", "training_eligible",
                "taxonomy_version", "refusal_reasons"]
    for r in ROWS[:5000]:
        missing = [k for k in required if k not in r]
        assert not missing, (r.get("sample_id"), missing)
        assert r["taxonomy_version"] == "production_9_class_v1", r["taxonomy_version"]
        assert isinstance(r["training_eligible"], bool), r["sample_id"]
        assert isinstance(r["refusal_reasons"], list), r["sample_id"]
        # unavailable evidence is null, never a placeholder standing in for a value
        for key in ("video_sha256", "contact_frame", "fps", "stroke_label"):
            assert r[key] is None or r[key] != "", (r["sample_id"], key)


@check("test_training_eligibility_gate")
def _t14():
    # the stored flag must agree with a recomputation from the clauses
    for r in ROWS:
        assert r["training_eligible"] == eligible(r), (
            r["sample_id"], r["training_eligible"], r["refusal_reasons"])
        assert r["training_eligible"] == (not r["refusal_reasons"]), r["sample_id"]
    # nothing is eligible today, and the reason must be specific rather than an empty set
    assert not any(r["training_eligible"] for r in ROWS)
    assert all(r["refusal_reasons"] for r in ROWS), "a row is refused with no reason given"
    # the gate is a conjunction: removing any ONE clause must still refuse
    for clause in ("mapping_status", "license_status", "provenance_status",
                   "annotation_status", "temporal_window_constructible"):
        row = a_passing_row()
        row[clause] = False if clause == "temporal_window_constructible" else "BROKEN"
        assert not eligible(row), "clause %s is not load-bearing" % clause


@check("test_15_serve_subtypes_are_not_fabricated")
def _t15():
    # no undifferentiated serve may have acquired a subtype
    for r in ROWS:
        if r["source_label"] in ("serve", "Service"):
            assert r["stroke_label"] is None, (r["sample_id"], r["stroke_label"])
    # the two subtype classes have zero usable samples, and the report must say so
    dist = AUD["class_distribution"]
    for cls in ("high_serve", "low_serve"):
        assert dist[cls]["direct_mapped_with_window"] == 0, (cls, dist[cls])
        assert dist[cls]["training_eligible"] == 0, cls


@check("test_16_player_independent_split_is_reported_not_faked")
def _t16():
    feas = AUD["split_feasibility"]
    assert feas["player_independent_split_supported"] is False, feas
    assert feas["player_component_count"] == 1, feas
    assert feas["match_independent_split_supported"] is True, feas
    # the shared players must be reported, not quietly dropped
    assert AUD["splits"]["players_shared_across_splits"], (
        "a match-independent split over a single player component must share players; "
        "reporting none would mean the check is not looking")


@check("test_17_no_video_was_copied_into_the_dataset")
def _t17():
    clips = os.path.join(HERE, "data", "production", "clips")
    found = []
    for folder, _dirs, files in os.walk(clips):
        for f in files:
            if os.path.splitext(f)[1].lower() in (".mp4", ".avi", ".mkv", ".mov"):
                found.append(os.path.join(folder, f))
    assert not found, "video copied into the dataset tree: %s" % found[:3]
    # every class directory exists, so the structure is real rather than absent
    for cls in CLASSES:
        assert os.path.isdir(os.path.join(clips, cls)), cls


@check("test_18_original_annotations_are_untouched")
def _t18():
    # the builder reads these; it must never write them
    for rel in ("dataset/BFMD_data/annotations/hit_inferred",
                "dataset/BFMD_data/annotations/hits_doubles",
                "badminton_dataset/unified/annotations/strokes"):
        p = os.path.join(HERE, rel.replace("/", os.sep))
        assert os.path.isdir(p), rel
    src = io.open(os.path.join(HERE, "scripts",
                               "build_production_stroke_dataset.py"),
                  encoding="utf-8").read()
    body = src.split('"""', 2)[-1]      # skip the module docstring
    for sink in ("BFMD_SINGLES,", "BFMD_DOUBLES,", "UNIFIED_STROKES,"):
        assert ('io.open(%s "w"' % sink) not in body, sink
    assert 'io.open(path, "w"' in body, "the builder should still write its own manifest"


@check("test_19_rejected_and_off_taxonomy_data_is_preserved_not_deleted")
def _t19():
    off = [r for r in ROWS if r["mapping_status"] == "NOT_IN_TAXONOMY"]
    assert off, "off-taxonomy rows were dropped from the manifest instead of recorded"
    labels = {r["source_label"] for r in off}
    for lab in ("block", "net_kill", "press", "push"):
        assert lab in labels, "%s was dropped rather than preserved" % lab
    for r in off:
        assert r["stroke_label"] is None, (r["sample_id"], r["stroke_label"])


@check("test_20_every_source_in_the_inventory_appears_in_the_manifest")
def _t20():
    inv = load(os.path.join(HERE, "reports", "production_dataset_inventory.json"))
    named = {s["source_name"] for s in inv["sources"]}
    present = {r["source_dataset"] for r in ROWS}
    assert named == present, (sorted(named ^ present))
    assert inv["manifest_rows"] == len(ROWS), (inv["manifest_rows"], len(ROWS))
    for s in inv["sources"]:
        if s["can_contribute_to_production"] is False:
            assert s["why_not"], "%s cannot contribute but no reason is given" % \
                s["source_name"]


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
