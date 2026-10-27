"""
The repository's top-level CODE folders, discovered - for the isolation scans of
tests/test_court_side_attribution.py, tests/test_court_side_validation.py and
tests/test_four_player_stroke_research.py.

Those scans used to list their folders by name, the annotation app's among them, and each such
name was a reference to the app from outside it (the app's own isolation test counts them).
Discovery scans every top-level folder that may hold code - each one today and any added later -
and names none. A folder is left out only for a reason written below; everything else, hidden
folders apart (.git, .venv*, tool caches), is scanned.
"""
from __future__ import annotations

import os
from typing import List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

NOT_CODE = {
    "tests": "test files name modules in their own allow-lists (never covered by these scans)",
    "outputs": "generated results, rollback backups and frozen baselines",
    "artifacts": "backups and snapshots of earlier code, not live code",
    "runs": "training-run output",
    "models": "model weights",
    "data": "raw media",
    "dataset": "third-party dataset files",
    "badminton_dataset": "third-party datasets and their preparation scripts",
    "dataset_clean": "dataset copies",
    "rfdetr_data": "detector training data",
    "external_datasets": "third-party datasets",
    "validation_external": "external validation media",
    "_superseded": "retired material kept for the record",
    "docs": "documents",
    "reports": "documents",
    "__pycache__": "bytecode",
}


def code_tops(root: str = ROOT) -> List[str]:
    """Every top-level folder that may hold code: not hidden and not in NOT_CODE."""
    return sorted(n for n in os.listdir(root)
                  if os.path.isdir(os.path.join(root, n)) and not n.startswith(".")
                  and n not in NOT_CODE)


def check_coverage(tops: List[str]) -> None:
    """The scans' original folders stay covered (the app's included, without naming it)."""
    for must in ("src", "streamlit_app", "scripts", "player_tracking", "config"):
        assert must in tops, must
    extra = [t for t in tops if t not in ("src", "streamlit_app", "scripts", "player_tracking",
                                          "config")]
    assert extra, "no code folder beyond the five named ones was discovered"
