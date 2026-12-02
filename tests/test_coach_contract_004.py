"""
Coach contract across the 13 registry families and the data conditions
(BADMINTON-PRODUCTION-READINESS-004, E4). Runs the deterministic benchmark
(evaluation/benchmarks/coach_contract_004.py) into a temporary file: the model call is stubbed,
so this checks the text every answer can fall back to. Evidence: SYNTHETIC_ONLY.
"""
from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_RUN = {}


def _result():
    if not _RUN:
        from evaluation.benchmarks import coach_contract_004 as B
        _RUN["r"] = B.run(False, os.path.join(tempfile.mkdtemp(prefix="cc004_"), "b.json"))
    return _RUN["r"]


def test_01_every_family_is_answered_under_every_condition_without_error():
    r = _result()
    assert r["families"] == 13 and r["answers_with_error"] == 0
    seen = {(row["family"], row["condition"]) for row in r["rows"]}
    for condition in ("complete", "partial", "missing", "conflicting", "uncertain_hitter",
                      "invalid_rally", "missing_court_position"):
        assert len({f for f, c in seen if c == condition}) == 13, condition


def test_02_zero_unsupported_numerical_claims():
    assert _result()["unsupported_numerical_claims"] == 0


def test_03_no_false_claim_that_unavailable_data_is_available():
    assert _result()["false_availability_claims"] == 0


def test_04_the_unsupported_families_are_refused_with_no_number():
    rows = [row for row in _result()["rows"] if row["condition"] == "unsupported"]
    assert len(rows) == 6
    for row in rows:
        assert row["status"] == "REFUSED" and row["numbers_shown"] == 0, row["family"]


def test_05_the_coach_rally_count_is_the_canonical_count():
    rally = _result()["canonical_rally"]
    assert rally["canonical_count"] is not None and rally["coach_count"] == rally["canonical_count"]


def test_06_an_invalid_rally_record_is_never_quoted():
    for row in _result()["rows"]:
        if row["condition"] == "invalid_rally":
            assert "-1.00" not in row["text"], row["family"]
    rally = next(r for r in _result()["rows"] if r["condition"] == "invalid_rally"
                 and r["family"] == "rally_statistics")
    assert "No rally has a valid duration" in rally["text"]


def test_07_an_uncertain_hitter_is_not_attributed():
    for row in _result()["rows"]:
        if row["condition"] == "uncertain_hitter" and row["family"] == "stroke_distribution":
            assert "confirmed hitter" not in row["text"] or "counted for no player" in row["text"]


def test_08_an_unknown_player_is_not_answered():
    unknown = _result()["unknown_player"]
    assert unknown["resolution"]["status"] == "UNRESOLVED" and unknown["answered"] is False


def test_09_missing_court_position_is_partial_not_unavailable_beside_coverage():
    row = next(r for r in _result()["rows"] if r["condition"] == "missing_court_position"
               and r["family"] == "court_zones")
    assert "is not available; the court coverage figure below is a separate" in row["text"]
    assert "Court position measurements are not available" not in row["text"]
