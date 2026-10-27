"""
Source stroke label registry (Phase 2).

WHAT THESE TESTS PROTECT
    That the three source taxonomies stay separate while 0 label mappings are approved, and
    that a future convenience cannot merge them silently. The most important test here is
    the one that FAILS if someone approves a mapping without updating the package.
"""
from __future__ import annotations

import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.stroke import labels as L


# ============================================================ mode
def test_mode_is_source_specific_while_zero_mappings_are_approved():
    state = L.approved_mapping_state()
    assert state["approved_mappings"] == 0
    assert state["unification_permitted"] is False
    mode = L.assert_no_unification()
    assert mode["classification_mode"] == "source_specific"
    assert mode["mode_reason"] == "MODE_A_ZERO_APPROVED_MAPPINGS"
    assert mode["unified_taxonomy_used"] is False


def test_assert_no_unification_raises_if_a_mapping_is_ever_approved():
    """
    The tripwire. If someone approves a mapping, MODE A stops being automatically correct
    and this package has no approved unified taxonomy - so it must refuse rather than
    quietly start mixing BFMD `smash` with ShuttleSet22 `殺球`.

    Written without pytest fixtures so `src/tests/_runner.py` can call it too; the module
    attribute is restored in a finally block rather than by monkeypatch.
    """
    import json
    import tempfile

    original = L.APPROVED_MAPPINGS
    with tempfile.TemporaryDirectory() as d:
        fake = os.path.join(d, "APPROVED.json")
        with open(fake, "w", encoding="utf-8") as fh:
            json.dump({"approved_mappings": 1, "total_source_labels": 12,
                       "mappings": [{"bfmd_source_label": "smash",
                                     "proposed_project_label": "SMASH",
                                     "mapping_approved": True}]}, fh)
        try:
            L.APPROVED_MAPPINGS = fake
            raised = False
            try:
                L.assert_no_unification()
            except L.LabelRegistryError as exc:
                raised = True
                assert "no longer automatically correct" in str(exc)
            assert raised, "an approved mapping must refuse, not proceed"
        finally:
            L.APPROVED_MAPPINGS = original
    # the guard must be back on the real file
    assert L.approved_mapping_state()["approved_mappings"] == 0


def test_missing_approval_file_is_not_an_approval():
    import tempfile

    original = L.APPROVED_MAPPINGS
    with tempfile.TemporaryDirectory() as d:
        try:
            L.APPROVED_MAPPINGS = os.path.join(d, "absent.json")
            state = L.approved_mapping_state()
            assert state["file_present"] is False
            assert state["approved_mappings"] == 0
            assert state["unification_permitted"] is False
        finally:
            L.APPROVED_MAPPINGS = original


# ============================================================ taxonomies
def test_three_source_taxonomies_exist_and_are_disjoint_objects():
    taxes = L.build_all_taxonomies()
    assert set(taxes) == {L.BFMD, L.SHUTTLESET22, L.S2}
    for ds, tax in taxes.items():
        assert tax.dataset == ds
        assert len(tax) == len(tax.labels) == len(tax.label_to_index)


def test_bfmd_taxonomy_has_the_twelve_measured_source_labels():
    tax = L.build_taxonomy(L.BFMD)
    assert len(tax) == 12
    assert set(tax.labels) == {
        "block", "clear", "drive", "drop", "flick_serve", "lift", "net_kill",
        "net_shot", "press", "push", "serve", "smash"}
    assert tax.script == "latin"


def test_index_order_is_lexicographic_not_frequency():
    """
    A frequency ordering renumbers every class when one sample is added, and a checkpoint
    trained under the old numbering then predicts the right index under the wrong name.
    """
    tax = L.build_taxonomy(L.BFMD)
    assert list(tax.labels) == sorted(tax.labels)
    # net_shot is by far the most frequent and must NOT be index 0
    assert tax.index("net_shot") != 0
    assert tax.index("block") == 0


def test_a_label_from_another_corpus_is_refused():
    tax = L.build_taxonomy(L.BFMD)
    with pytest.raises(L.LabelRegistryError) as exc:
        tax.index("殺球")
    assert "BFMD-only" in str(exc.value)
    assert "never borrowed across corpora" in str(exc.value)


def test_out_of_range_class_index_is_refused():
    tax = L.build_taxonomy(L.BFMD)
    with pytest.raises(L.LabelRegistryError):
        tax.label(len(tax))
    with pytest.raises(L.LabelRegistryError):
        tax.label(-1)


def test_empty_taxonomy_is_refused():
    with pytest.raises(L.LabelRegistryError):
        L.SourceTaxonomy(L.BFMD, {})


def test_unknown_dataset_is_refused():
    with pytest.raises(L.LabelRegistryError):
        L.SourceTaxonomy("NotACorpus", {"a": 1})


# ============================================================ round trip
def test_taxonomy_survives_a_checkpoint_round_trip():
    tax = L.build_taxonomy(L.BFMD)
    rebuilt = L.taxonomy_from_dict(tax.to_dict())
    assert rebuilt.labels == tax.labels
    assert rebuilt.label_to_index == tax.label_to_index
    assert rebuilt.dataset == tax.dataset


def test_a_stored_index_map_that_disagrees_is_refused():
    """
    Serving a checkpoint whose class indices would be reinterpreted is worse than failing:
    every prediction would carry the wrong name.
    """
    tax = L.build_taxonomy(L.BFMD)
    doc = tax.to_dict()
    doc["label_to_index"] = {lab: (i + 1) % len(tax)
                             for lab, i in tax.label_to_index.items()}
    with pytest.raises(L.LabelRegistryError) as exc:
        L.taxonomy_from_dict(doc)
    assert "class indices would be reinterpreted" in str(exc.value)


def test_to_dict_never_claims_a_unified_label():
    for tax in L.build_all_taxonomies().values():
        assert tax.to_dict()["unified_label_emitted"] is False


# ============================================================ imbalance
def test_class_weights_are_inverse_frequency_and_mean_one():
    tax = L.build_taxonomy(L.BFMD)
    w = tax.class_weights()
    assert len(w) == len(tax)
    assert abs(sum(w) / len(w) - 1.0) < 1e-6
    # the rarest class must be weighted above the most common one
    rare = tax.index(min(tax.counts, key=lambda k: tax.counts[k]))
    common = tax.index(max(tax.counts, key=lambda k: tax.counts[k]))
    assert w[rare] > w[common]


def test_unsupported_weighting_is_refused():
    tax = L.build_taxonomy(L.BFMD)
    with pytest.raises(L.LabelRegistryError):
        tax.class_weights("something_invented")


# ============================================================ trainability
def test_only_bfmd_is_trainable_under_the_temporal_specification():
    rep = L.trainability_report()
    assert rep["datasets"][L.BFMD]["state"] == L.TRAINABLE
    assert rep["datasets"][L.SHUTTLESET22]["state"] == L.BLOCKED_NO_CONTACT_FRAME
    assert rep["datasets"][L.S2]["state"] == L.BLOCKED_NO_CONTACT_FRAME


def test_blocked_corpora_have_zero_contact_frames_measured():
    rep = L.trainability_report()
    assert rep["datasets"][L.SHUTTLESET22]["with_contact_frame"] == 0
    assert rep["datasets"][L.S2]["with_contact_frame"] == 0
    # and BFMD has one on every stroke
    bfmd = rep["datasets"][L.BFMD]
    assert bfmd["without_contact_frame"] == 0
    assert bfmd["with_contact_frame"] == bfmd["strokes"]


def test_no_corpus_claims_racket_annotation():
    """BFMD's racket family is absent, and the registry must not imply otherwise."""
    for ds, entry in L.TEMPORAL_TRAINABILITY.items():
        assert entry["racket_annotation"] is False


# ============================================================ the overlap is reported
def test_shared_han_label_strings_are_reported_and_not_merged():
    shared = L.shared_label_strings()
    # measured: these strings appear in both Han-script corpora
    for lab in ("平球", "挑球", "殺球", "切球"):
        assert lab in shared
        assert set(shared[lab]) == {L.S2, L.SHUTTLESET22}
    # reporting them must not have merged them
    s22 = L.build_taxonomy(L.SHUTTLESET22)
    s2 = L.build_taxonomy(L.S2)
    assert s22.dataset != s2.dataset
    assert len(s22) != len(s2)


def test_no_bfmd_label_is_shared_with_a_han_corpus():
    shared = L.shared_label_strings()
    assert not any(L.BFMD in v for v in shared.values())


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "stroke_labels")
