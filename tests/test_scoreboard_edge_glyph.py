"""
Regression test: a glyph clipped by the calibrated row crop is never READ (defect D2).

Defect (BADMINTON-FULL-VALIDATION-001): when the scoreboard graphic sits a few pixels away from
its calibration (camera shake, an animated graphic), the left edge of the row crop catches a
sliver of the light name plate. src/scoreboard/ocr.py segmented that stripe as a digit-height
component and classified it as "1" (score 0.70-0.75, comfortable margin): the board "3" was READ
as "1 3", a confidently wrong reading that invented whole games downstream
(evaluation/benchmarks/scoreboard_ocr.py: 49 confidently wrong reads under camera shift).
A glyph touching the crop's left or right edge is cut or is not a glyph; the reading must say so
(UNCERTAIN), never return a number.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.scoreboard import ocr as OCR                                    # noqa: E402
from src.scoreboard import synthetic as SY                               # noqa: E402

TRUTHS = [((3,), (5,)), ((21, 7), (19, 11)), ((11,), (9,)), ((0,), (0,)), ((14, 20), (21, 18))]


def _reading(truth, dx=0, dy=0):
    _img, cal = SY.frame((0,), (0,))
    img, _ = SY.frame(truth[0], truth[1], origin=(60 + dx, 40 + dy), seed=1)
    return OCR.read_frame(img, cal, OCR.font_templates())


def _value(r):
    return (tuple(r["rows"]["top"]["numbers"]), tuple(r["rows"]["bot"]["numbers"]))


def test_01_a_shifted_board_is_never_read_as_a_wrong_score():
    wrong = []
    for truth in TRUTHS:
        for dx in range(-8, 9, 2):
            for dy in range(-4, 5, 2):
                r = _reading(truth, dx, dy)
                if r["state"] == OCR.READ and _value(r) != truth:
                    wrong.append((truth, dx, dy, _value(r)))
    assert not wrong, wrong[:5]


def test_02_an_aligned_board_is_still_read_correctly():
    for truth in TRUTHS:
        r = _reading(truth)
        assert r["state"] == OCR.READ, (truth, r["reasons"])
        assert _value(r) == truth


def test_03_the_clipped_glyph_is_named_in_the_reasons():
    reasons = set()
    for truth in TRUTHS:
        r = _reading(truth, dx=4, dy=-2)
        if r["state"] != OCR.READ:
            reasons.update(r["reasons"])
    assert any(x.startswith("GLYPH_AT_CROP_EDGE") for x in reasons), reasons
