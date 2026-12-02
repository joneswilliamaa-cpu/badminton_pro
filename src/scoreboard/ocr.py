"""
One frame's scoreboard reading (`scoreboard_ocr/1`): calibration, glyphs, templates, digits.

    load_calibration(path) / validate_calibration(doc)   the scoreboard's rows, per video
    row_crop(frame, calibration, row)                    the crop the reader sees (also for the Lab)
    font_templates()                                     digit templates rendered from fonts
    harvest_templates(samples, calibration, templates)   templates from frames the owner labelled
    read_frame(frame, calibration, templates)            the reading, with its confidence

CALIBRATION (`scoreboard_calibration/1`). Each scoreboard row (normally one per player or pair) is
a box [x, y, w, h] in the pixels of `frame_size`; frames of another size are scaled to it. A row
holds the score cells left to right: completed games first, the current game last. `polarity`
says whether the digits are lighter than their cells (`light_on_dark`), darker (`dark_on_light`)
or should be decided per crop (`auto`).

THE DIGITS. A row crop is scaled to a fixed height, thresholded (Otsu, in the calibrated polarity)
and split into connected components of digit size; components closer than a gap belong to one
number. Each glyph is compared with every template by zero-mean normalised correlation. A digit
carries its best score and its MARGIN over the best other digit. A reading is:
    READ        every digit scores >= ACCEPT_SCORE with margin >= MIN_MARGIN, and the rows agree
                in their number of cells
    UNCERTAIN   it parses, but some digit is below one of those bounds: never accepted silently
    UNREADABLE  no digits, rows disagree, a number outside 0..MAX_POINTS, or a row outside the frame
These bounds are this module's own (declared here); no model threshold of the project is involved.
"""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import cv2
import numpy as np

CAL_SCHEMA = "scoreboard_calibration/1"
TEMPLATE_SCHEMA = "scoreboard_templates/1"
READ, UNCERTAIN, UNREADABLE = "READ", "UNCERTAIN", "UNREADABLE"
POLARITIES = ("light_on_dark", "dark_on_light", "auto")

ROW_HEIGHT = 40               # every row crop is scaled to this height before glyphs are found
GLYPH_SHAPE = (24, 16)        # (h, w) every glyph and template is normalised to
ACCEPT_SCORE = 0.70           # minimum correlation for a digit
MIN_MARGIN = 0.06             # minimum lead of the best digit over the best other digit
SPLIT_ACCEPT_SCORE = 0.80     # a digit cut from touching digits is held to stricter bounds
SPLIT_MIN_MARGIN = 0.12
MAX_POINTS = 30               # a badminton game never passes 30
MAX_DIGITS = 2
GAP_RATIO = 0.45              # a gap wider than this x the median glyph height starts a new cell


# ---------------------------------------------------------------------- calibration
def validate_calibration(doc: Any) -> List[str]:
    errors = []
    if not isinstance(doc, dict) or doc.get("schema") != CAL_SCHEMA:
        return ["SCHEMA:%s expected" % CAL_SCHEMA]
    rows = doc.get("rows")
    if not isinstance(rows, dict) or len(rows) < 2:
        errors.append("ROWS:at least two rows (one per side)")
    else:
        for name, box in rows.items():
            if not (isinstance(box, (list, tuple)) and len(box) == 4
                    and all(isinstance(v, (int, float)) for v in box)
                    and box[2] > 0 and box[3] > 0 and box[0] >= 0 and box[1] >= 0):
                errors.append("ROW_BOX:%s must be [x, y, w, h] with w, h > 0" % name)
    size = doc.get("frame_size")
    if not (isinstance(size, (list, tuple)) and len(size) == 2 and all(
            isinstance(v, int) and v > 0 for v in size)):
        errors.append("FRAME_SIZE:[width, height] of the frames the boxes were drawn on")
    if doc.get("polarity", "light_on_dark") not in POLARITIES:
        errors.append("POLARITY:one of %s" % (POLARITIES,))
    if not isinstance(doc.get("max_cells", 4), int) or doc.get("max_cells", 4) < 1:
        errors.append("MAX_CELLS:a positive integer")
    ends = doc.get("initial_ends")
    if ends is not None:
        if not (isinstance(ends, dict) and isinstance(rows, dict) and set(ends) == set(rows)
                and sorted(ends.values()) == ["far", "near"]):
            errors.append("INITIAL_ENDS:{row: 'near'|'far'} for both rows, one each")
    return errors


def load_calibration(path: str) -> Dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    errors = validate_calibration(doc)
    if errors:
        raise ValueError("invalid scoreboard calibration: %s" % "; ".join(errors))
    return doc


def fingerprint(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _scaled_box(frame: np.ndarray, calibration: Dict[str, Any], row: str) -> Tuple[int, ...]:
    x, y, w, h = calibration["rows"][row]
    fw, fh = calibration["frame_size"]
    sx, sy = frame.shape[1] / float(fw), frame.shape[0] / float(fh)
    return (int(round(x * sx)), int(round(y * sy)), int(round(w * sx)), int(round(h * sy)))


def outline(frame: np.ndarray, calibration: Dict[str, Any]) -> np.ndarray:
    """A copy of the frame with each calibrated row outlined (for the AI Lab)."""
    shown = frame.copy()
    for row in calibration["rows"]:
        x, y, w, h = _scaled_box(frame, calibration, row)
        cv2.rectangle(shown, (x, y), (x + w, y + h), (0, 255, 255), 2)
    return shown


def row_crop(frame: np.ndarray, calibration: Dict[str, Any], row: str) -> Optional[np.ndarray]:
    """The pixels of one row, or None when the box leaves the frame."""
    x, y, w, h = _scaled_box(frame, calibration, row)
    if x < 0 or y < 0 or x + w > frame.shape[1] or y + h > frame.shape[0] or w < 4 or h < 4:
        return None
    return frame[y:y + h, x:x + w]


# --------------------------------------------------------------------------- glyphs
MIN_STROKE_CONTRAST = 40      # a digit stroke stands this far (0-255) above its cell


def _strokes(gray: np.ndarray, light: bool) -> np.ndarray:
    """Thin strokes brighter (light) or darker than their surroundings: a morphological top-hat
    removes plates, cells and background wider than a digit, whatever their colour."""
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (int(ROW_HEIGHT * 0.7) | 1,) * 2)
    return cv2.morphologyEx(gray, cv2.MORPH_TOPHAT if light else cv2.MORPH_BLACKHAT, k)


def _foreground(crop: np.ndarray, polarity: str) -> np.ndarray:
    gray = crop if crop.ndim == 2 else cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    scale = ROW_HEIGHT / float(gray.shape[0])
    gray = cv2.resize(gray, (max(8, int(round(gray.shape[1] * scale))), ROW_HEIGHT),
                      interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    options = {"light_on_dark": [True], "dark_on_light": [False], "auto": [True, False]}[polarity]
    best, best_peak = np.zeros_like(gray, np.uint8), -1.0
    for light in options:
        th = _strokes(gray, light)
        peak = float(np.percentile(th, 99.5))
        if peak <= best_peak:
            continue
        best_peak = peak
        if peak < MIN_STROKE_CONTRAST:
            best = np.zeros_like(gray, np.uint8)
            continue
        otsu, _ = cv2.threshold(th, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        best = (th > max(otsu, 0.35 * peak)).astype(np.uint8)
    return best


def _split(mask: np.ndarray, parts: int) -> List[Tuple[int, np.ndarray]]:
    """Cut touching digits at the emptiest columns near the even divisions."""
    w = mask.shape[1]
    cols = mask.sum(axis=0)
    cuts = []
    for p in range(1, parts):
        centre = int(round(p * w / parts))
        lo, hi = max(1, centre - w // (3 * parts)), min(w - 1, centre + w // (3 * parts) + 1)
        cuts.append(lo + int(np.argmin(cols[lo:hi])) if hi > lo else centre)
    edges = [0] + cuts + [w]
    return [(edges[i], mask[:, edges[i]:edges[i + 1]]) for i in range(parts)]


def glyphs(crop: np.ndarray, polarity: str = "light_on_dark",
           notes: Optional[List[str]] = None) -> List[Tuple[int, np.ndarray, bool]]:
    """Digit-sized components, left to right, as (x, mask, split) at ROW_HEIGHT scale. A component
    of digit height that is too wide is split (touching digits; `split` True, and read_frame holds
    such digits to stricter bounds); one of digit height that cannot be a digit is noted
    ODD_GLYPH. Nothing of digit height is dropped silently."""
    notes = notes if notes is not None else []
    mask = _foreground(crop, polarity)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out = []
    width = mask.shape[1]
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if not (0.40 * ROW_HEIGHT <= h <= 0.98 * ROW_HEIGHT):
            continue                                   # not digit height: plate edge, noise
        if x == 0 or x + w >= width:
            # Touching the crop's left or right edge: a digit cut by a shifted calibration, or
            # a sliver of the name plate the crop caught. Read as a digit it produced confident
            # phantom cells ("3" read as "1 3"); it is noted, so the reading is UNCERTAIN.
            notes.append("GLYPH_AT_CROP_EDGE")
            continue
        m = (lab[y:y + h, x:x + w] == i).astype(np.uint8)
        if w < 2 or area < 12:
            continue                                   # a hairline
        if w > 0.95 * h:
            parts = int(round(w / (0.62 * h)))
            if 2 <= parts <= MAX_DIGITS:
                out.extend((int(x) + dx, sm, True) for dx, sm in _split(m, parts))
            else:
                notes.append("ODD_GLYPH")
            continue
        if area < 0.08 * w * h:
            notes.append("ODD_GLYPH")
            continue
        out.append((int(x), m, False))
    out.sort(key=lambda t: t[0])
    return out


def group_numbers(found: Sequence[Tuple]) -> List[List[Tuple]]:
    if not found:
        return []
    med_h = float(np.median([g[1].shape[0] for g in found]))
    gap = max(3.0, GAP_RATIO * med_h)
    groups = [[found[0]]]
    for g in found[1:]:
        prev = groups[-1][-1]
        if g[0] - (prev[0] + prev[1].shape[1]) > gap:
            groups.append([g])
        else:
            groups[-1].append(g)
    return groups


def normalise(mask: np.ndarray) -> np.ndarray:
    """A glyph scaled to the template height, aspect kept, centred in GLYPH_SHAPE."""
    gh, gw = GLYPH_SHAPE
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        return np.zeros(GLYPH_SHAPE, np.float32)
    m = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.float32)
    scale = gh / float(m.shape[0])
    w = max(1, min(gw, int(round(m.shape[1] * scale))))
    m = cv2.resize(m, (w, gh), interpolation=cv2.INTER_AREA)
    out = np.zeros(GLYPH_SHAPE, np.float32)
    x0 = (gw - w) // 2
    out[:, x0:x0 + w] = m
    return out


# ------------------------------------------------------------------------ templates
FONTS = (cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_DUPLEX, cv2.FONT_HERSHEY_COMPLEX,
         cv2.FONT_HERSHEY_TRIPLEX)


def _render_digit(ch: str, font: int, thickness: int) -> np.ndarray:
    img = np.zeros((120, 100), np.uint8)
    cv2.putText(img, ch, (15, 95), font, 2.6, 255, thickness, cv2.LINE_AA)
    return img


def font_templates(fonts: Iterable[int] = FONTS, thicknesses: Iterable[int] = (3, 5, 7)
                   ) -> Dict[str, Any]:
    """Templates rendered from fonts: a starting point for a scoreboard nobody has labelled. A
    real scoreboard's own font is better; see harvest_templates."""
    digits: Dict[str, List[np.ndarray]] = {str(d): [] for d in range(10)}
    for font in fonts:
        for t in thicknesses:
            for d in range(10):
                g = glyphs(_render_digit(str(d), font, t), "light_on_dark")
                if len(g) == 1 and not g[0][2]:
                    digits[str(d)].append(normalise(g[0][1]))
    return _templates(digits, "fonts")


def _templates(digits: Dict[str, List[np.ndarray]], source: str) -> Dict[str, Any]:
    arrays = {k: np.stack(v) for k, v in digits.items() if v}
    fp = hashlib.sha256(b"".join(arrays[k].tobytes() for k in sorted(arrays))).hexdigest()[:16]
    return {"schema": TEMPLATE_SCHEMA, "source": source, "digits": arrays, "fingerprint": fp,
            "missing": sorted(set(str(d) for d in range(10)) - set(arrays))}


def harvest_templates(samples: Iterable[Tuple[np.ndarray, Dict[str, List[int]]]],
                      calibration: Dict[str, Any], base: Optional[Dict[str, Any]] = None
                      ) -> Dict[str, Any]:
    """Templates from frames whose score the owner has entered: each row whose glyph groups have
    exactly the expected digit counts gives one example per digit. `base` templates are kept."""
    digits: Dict[str, List[np.ndarray]] = {str(d): [] for d in range(10)}
    if base:
        for k, arr in base["digits"].items():
            digits[k].extend(list(arr))
    used = 0
    for frame, labels in samples:
        for row, numbers in labels.items():
            crop = row_crop(frame, calibration, row)
            if crop is None:
                continue
            groups = group_numbers(glyphs(crop, calibration.get("polarity", "light_on_dark")))
            want = [str(int(n)) for n in numbers]
            if len(groups) != len(want) or any(len(g) != len(w) for g, w in zip(groups, want)):
                continue
            for g, w in zip(groups, want):
                for glyph, ch in zip(g, w):
                    digits[ch].append(normalise(glyph[1]))
            used += 1
    out = _templates(digits, "harvested" if not base else "harvested+%s" % base["source"])
    out["rows_used"] = used
    return out


def save_templates(templates: Dict[str, Any], path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    np.savez(path, **{"d" + k: v for k, v in templates["digits"].items()},
             _meta=np.array(json.dumps({"schema": templates["schema"],
                                        "source": templates["source"]})))


def load_templates(path: str) -> Dict[str, Any]:
    z = np.load(path, allow_pickle=False)
    meta = json.loads(str(z["_meta"]))
    digits = {k[1:]: z[k] for k in z.files if k.startswith("d")}
    out = _templates({k: list(v) for k, v in digits.items()}, meta.get("source", "file"))
    return out


# -------------------------------------------------------------------------- reading
def classify(mask: np.ndarray, templates: Dict[str, Any]) -> Dict[str, Any]:
    v = normalise(mask).ravel()
    v = v - v.mean()
    nv = float(np.linalg.norm(v))
    if nv == 0:
        return {"digit": None, "score": 0.0, "margin": 0.0}
    best = {}
    for ch, arr in templates["digits"].items():
        t = arr.reshape(len(arr), -1)
        t = t - t.mean(axis=1, keepdims=True)
        c = (t @ v) / (np.linalg.norm(t, axis=1) * nv + 1e-9)
        best[ch] = float(c.max())
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    top, second = ranked[0], (ranked[1] if len(ranked) > 1 else (None, -1.0))
    return {"digit": top[0], "score": round(top[1], 4), "margin": round(top[1] - second[1], 4)}


def read_frame(frame: np.ndarray, calibration: Dict[str, Any], templates: Dict[str, Any]
               ) -> Dict[str, Any]:
    """The reading of one frame. Never raises on a bad frame: it says why it cannot read."""
    polarity = calibration.get("polarity", "light_on_dark")
    rows, reasons, uncertain = {}, [], []
    scores, margins = [], []
    for row in calibration["rows"]:
        crop = row_crop(frame, calibration, row)
        if crop is None:
            return _unreadable(["ROW_OUT_OF_FRAME:%s" % row])
        notes: List[str] = []
        groups = group_numbers(glyphs(crop, polarity, notes))
        uncertain.extend("%s:%s" % (n, row) for n in notes)
        if not groups:
            return _unreadable(["NO_DIGITS:%s" % row])
        numbers, digits = [], []
        for g in groups:
            if len(g) > MAX_DIGITS:
                return _unreadable(["TOO_MANY_DIGITS:%s" % row])
            calls = []
            for _, m, split in g:
                c = classify(m, templates)
                c["split"] = bool(split)
                calls.append(c)
            if any(c["digit"] is None for c in calls):
                return _unreadable(["EMPTY_GLYPH:%s" % row])
            n = int("".join(c["digit"] for c in calls))
            numbers.append(n)
            digits.append(calls)
            for c in calls:
                scores.append(c["score"])
                margins.append(c["margin"])
                accept, margin = ((SPLIT_ACCEPT_SCORE, SPLIT_MIN_MARGIN) if c["split"]
                                  else (ACCEPT_SCORE, MIN_MARGIN))
                if c["score"] < accept:
                    uncertain.append(("SPLIT_GLYPH_LOW_SCORE:%s" if c["split"]
                                      else "LOW_DIGIT_SCORE:%s") % row)
                if c["margin"] < margin:
                    uncertain.append(("SPLIT_GLYPH_LOW_MARGIN:%s" if c["split"]
                                      else "LOW_MARGIN:%s") % row)
        if any(n > MAX_POINTS for n in numbers):
            # a misread digit can produce an impossible score: that is uncertainty, not a score
            uncertain.append("NUMBER_OUT_OF_RANGE:%s" % row)
        rows[row] = {"numbers": numbers, "digits": digits}
    cells = {len(r["numbers"]) for r in rows.values()}
    if len(cells) != 1:
        return _unreadable(["CELL_COUNT_MISMATCH"], rows)
    n_cells = cells.pop()
    if n_cells > calibration.get("max_cells", 4):
        return _unreadable(["TOO_MANY_CELLS"], rows)
    reasons = sorted(set(uncertain))
    return {"state": UNCERTAIN if reasons else READ, "reasons": reasons, "rows": rows,
            "cells": n_cells, "confidence": round(min(scores), 4),
            "min_margin": round(min(margins), 4)}


def _unreadable(reasons: List[str], rows: Optional[dict] = None) -> Dict[str, Any]:
    return {"state": UNREADABLE, "reasons": reasons, "rows": rows or {}, "cells": None,
            "confidence": None, "min_margin": None}
