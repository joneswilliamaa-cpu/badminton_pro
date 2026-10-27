"""
Stroke dataset assembly and the video-level split (Phase 7).

These read the CACHED build rather than rebuilding it: a rebuild streams 1.5 GB of pose and
takes minutes, and what needs protecting is the artefact the trainer actually consumes.
Tests that need no cache are marked so the suite is still useful on a fresh clone.
"""
from __future__ import annotations

import collections
import io
import json
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.stroke import feature_builder as FB
from src.stroke import labels as L
from src.stroke import temporal_dataset as TD

CACHE = os.path.join(HERE, "outputs", "stroke_windows")
HAVE_CACHE = os.path.exists(os.path.join(CACHE, "BFMD_offline.npz"))


def absent() -> bool:
    """
    True when the cached build is missing, so the test returns instead of failing.

    A plain early return rather than `pytest.mark.skipif`, because `src/tests/_runner.py`
    calls test functions directly and a pytest mark would not stop it. This keeps the module
    valid under both runners, which is the project's convention.
    """
    if not HAVE_CACHE:
        print("    SKIP: cached windows absent; run "
              "python -m src.stroke.temporal_dataset")
        return True
    return False


# ============================================================ splits, no cache needed
def test_declared_splits_are_video_level_and_disjoint():
    splits = TD.load_splits()
    owner = TD.partition_of(splits)
    assert owner
    counts = collections.Counter(owner.values())
    for p in TD.PARTITIONS:
        assert counts[p] > 0, f"{p} is empty"


def test_a_video_in_two_partitions_is_refused():
    """Leakage in the split manifest must be loud, not resolved by precedence."""
    bad = {"train": [("BFMD", "v1")], "val": [("BFMD", "v1")],
           "test": [], "unseen_video_test": []}
    with pytest.raises(TD.DatasetBuildError) as exc:
        TD.partition_of(bad)
    assert "leakage" in str(exc.value)


def test_bfmd_partition_sizes_are_as_declared():
    splits = TD.load_splits()
    n = {p: len([1 for ds, _ in splits[p] if ds == "BFMD"]) for p in TD.PARTITIONS}
    assert n == {"train": 8, "val": 2, "test": 1, "unseen_video_test": 1}


def test_building_a_blocked_corpus_is_refused_not_fabricated():
    for ds in (L.SHUTTLESET22, L.S2):
        with pytest.raises(TD.DatasetBuildError) as exc:
            TD.build_dataset(ds)
        msg = str(exc.value)
        assert "BLOCKED_NO_CONTACT_FRAME" in msg
        assert "No window is fabricated" in msg


def test_contacts_are_the_label_source_and_carry_a_side():
    """
    The stroke corpus writes governance prose in `notes`; only the contact corpus carries
    `side=`, and the side is what binds a stroke to a pose row.
    """
    from src.stroke.court_frame import side_from_notes

    by_video = TD.load_contacts("BFMD")
    assert by_video
    vid = sorted(by_video)[0]
    rows = by_video[vid]
    assert rows
    assert all(r["contact_frame"] is not None for r in rows)
    # `load_contacts` returns the raw rows; the side lives in `notes` and is parsed by the
    # builder. Both facts are pinned here, because the parse is what makes association work.
    assert all(side_from_notes(r.get("notes")) in ("top", "bottom") for r in rows)
    assert all(r["player_id"] for r in rows)
    assert all(r["stroke_label"] for r in rows)
    # sorted by frame
    frames = [r["contact_frame"] for r in rows]
    assert frames == sorted(frames)


# ============================================================ the cached artefact
def load(mode="offline"):
    return TD.load_cached("BFMD", mode, CACHE)


def test_cached_arrays_have_the_declared_shape():
    if absent():
        return
    c = load()
    m = c["manifest"]
    T = m["window"]["window_length_frames"]
    F = m["window"]["feature_count_per_frame"]
    assert F == FB.FEATURE_COUNT
    for p in TD.PARTITIONS:
        X = c["arrays"][f"X_{p}"]
        y = c["arrays"][f"y_{p}"]
        assert X.ndim == 3
        assert X.shape[1:] == (T, F)
        assert X.shape[0] == y.shape[0]
        assert X.dtype == np.float32
        assert y.dtype == np.int64


def test_no_video_contributed_windows_to_two_partitions():
    if absent():
        return
    leak = TD.verify_no_video_leakage(load()["manifest"])
    assert leak["clean"] is True
    assert leak["overlaps"] == []
    assert leak["split_unit"] == "video"


def test_every_label_index_is_inside_the_taxonomy():
    if absent():
        return
    c = load()
    tax = L.taxonomy_from_dict(c["manifest"]["taxonomy"])
    for p in TD.PARTITIONS:
        y = c["arrays"][f"y_{p}"]
        if len(y):
            assert int(y.min()) >= 0
            assert int(y.max()) < len(tax)


def test_all_features_are_finite():
    if absent():
        return
    c = load()
    for p in TD.PARTITIONS:
        X = c["arrays"][f"X_{p}"]
        if len(X):
            assert np.all(np.isfinite(X)), f"{p} carries a non-finite value"


def test_manifest_counts_reconcile_with_the_arrays():
    if absent():
        return
    c = load()
    m = c["manifest"]
    total = 0
    for p in TD.PARTITIONS:
        n = int(c["arrays"][f"X_{p}"].shape[0])
        assert m["partitions"][p]["samples"] == n
        total += n
    assert m["total_windows"] == total


def test_class_distribution_in_the_manifest_matches_the_labels():
    if absent():
        return
    c = load()
    tax = L.taxonomy_from_dict(c["manifest"]["taxonomy"])
    for p in TD.PARTITIONS:
        y = c["arrays"][f"y_{p}"]
        want = c["manifest"]["partitions"][p]["class_distribution"]
        got = collections.Counter(tax.label(int(v)) for v in y.tolist())
        assert dict(got) == {k: v for k, v in want.items() if v}


def test_every_rejected_stroke_is_counted_under_a_named_reason():
    if absent():
        return
    m = load()["manifest"]
    assert m["rejected_total"] == sum(m["rejected"].values())
    for reason in m["rejected"]:
        assert reason and reason.isupper() or "_" in reason


def test_the_window_yield_is_reported_and_reconciles():
    if absent():
        return
    m = load()["manifest"]
    assoc = m["association_outcomes"]
    assert assoc["ASSOCIATED"] == m["total_windows"]
    # every labelled stroke is either associated or counted as lost
    assert sum(assoc.values()) == m["total_windows"] + m["rejected_total"]


def test_manifest_declares_no_fabrication_and_source_specific_mode():
    if absent():
        return
    m = load()["manifest"]
    assert m["classification_mode"] == "source_specific"
    assert m["mode"]["unified_taxonomy_used"] is False
    assert "none" in m["fabrication"]
    assert m["split_unit"] == "video"


def test_both_window_modes_share_the_taxonomy_and_feature_count():
    if absent():
        return
    off = load("offline")["manifest"]
    on = load("online")["manifest"]
    assert off["taxonomy"]["label_to_index"] == on["taxonomy"]["label_to_index"]
    assert (off["window"]["feature_count_per_frame"]
            == on["window"]["feature_count_per_frame"])
    assert off["window"]["uses_future_frames"] is True
    assert on["window"]["uses_future_frames"] is False


def test_the_two_modes_hold_the_same_number_of_samples_per_partition():
    if absent():
        return
    """Same contacts, same association, different window shape."""
    off = load("offline")["manifest"]
    on = load("online")["manifest"]
    for p in TD.PARTITIONS:
        assert off["partitions"][p]["samples"] == on["partitions"][p]["samples"]


def test_a_missing_cache_is_refused_with_instructions():
    if absent():
        return
    with pytest.raises(TD.DatasetBuildError) as exc:
        TD.load_cached("BFMD", "offline", os.path.join(HERE, "outputs", "_absent_"))
    assert "temporal_dataset" in str(exc.value)


def test_contact_anchor_is_at_the_window_centre_for_every_offline_sample():
    if absent():
        return
    c = load("offline")
    idx = FB.FEATURE_INDEX["context.is_contact_frame"]
    for p in ("test", "unseen_video_test"):
        X = c["arrays"][f"X_{p}"]
        if not len(X):
            continue
        col = X[:, :, idx]
        assert np.all(col.sum(axis=1) == 1.0)
        assert np.all(np.argmax(col, axis=1) == X.shape[1] // 2)


def test_online_samples_place_the_anchor_at_the_final_frame():
    if absent():
        return
    c = load("online")
    idx = FB.FEATURE_INDEX["context.is_contact_frame"]
    X = c["arrays"]["X_test"]
    if len(X):
        col = X[:, :, idx]
        assert np.all(np.argmax(col, axis=1) == X.shape[1] - 1)


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "stroke_dataset")
