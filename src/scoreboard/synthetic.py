"""
GENERATED scoreboard footage with known scores, for tests and the demo. No real video is involved.

    frame(cells_top, cells_bot, **style)  -> (BGR frame, calibration)
    match(points, seed)                   -> a rule-valid point sequence for a best-of-three match
    match_frames(points, ...)             -> the frames a camera would show, with the true score

The scoreboard: two rows (top, bot), each a name plate and dark score cells with light digits,
completed games first and the current game last, drawn at a configurable place, font, size, noise,
blur and compression. `match_frames` reproduces what makes broadcast OCR hard: the graphic updates
some frames after a rally ends, disappears during replays, and single frames are corrupted.
"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from src.scoreboard import ocr as OCR


def frame(cells_top: Sequence[int], cells_bot: Sequence[int], *, size=(1280, 720),
          origin=(60, 40), font=cv2.FONT_HERSHEY_DUPLEX, digit_scale=1.0, thickness=2,
          noise=4.0, blur=0, jpeg=None, visible=True, background=(40, 110, 40),
          seed: int = 0, corrupt: Optional[str] = None) -> Tuple[np.ndarray, Dict[str, Any]]:
    """One frame and the calibration that describes its scoreboard. `corrupt`: 'smear' damages
    one digit of the bot row (a single-frame glitch); 'cover' hides the bot row's last cell."""
    rng = np.random.default_rng(seed)
    w, h = size
    img = np.empty((h, w, 3), np.uint8)
    img[:] = background
    cv2.rectangle(img, (240, 160), (1040, 680), (255, 255, 255), 3)      # a court
    row_h, name_w, cell_w = int(34 * digit_scale), int(170 * digit_scale), int(46 * digit_scale)
    x0, y0 = origin
    n = max(len(cells_top), len(cells_bot))
    boxes = {}
    for r, (row, cells) in enumerate((("top", cells_top), ("bot", cells_bot))):
        y = y0 + r * (row_h + 4)
        if visible:
            cv2.rectangle(img, (x0, y), (x0 + name_w, y + row_h), (205, 205, 205), -1)
            cv2.putText(img, "PLAYER " + ("A" if r == 0 else "B"), (x0 + 8, y + int(row_h * 0.7)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6 * digit_scale, (40, 40, 40), 1, cv2.LINE_AA)
        cx = x0 + name_w + 4
        for c, value in enumerate(cells):
            if visible:
                cv2.rectangle(img, (cx, y), (cx + cell_w, y + row_h), (30, 30, 30), -1)
                if not (corrupt == "cover" and row == "bot" and c == len(cells) - 1):
                    text = str(int(value))
                    (tw, th), _ = cv2.getTextSize(text, font, 0.85 * digit_scale, thickness)
                    cv2.putText(img, text, (cx + (cell_w - tw) // 2, y + (row_h + th) // 2),
                                font, 0.85 * digit_scale, (245, 245, 245), thickness, cv2.LINE_AA)
            cx += cell_w + int(6 * digit_scale)
        # the box covers the most cells the board can show, so one calibration holds all match
        boxes[row] = [x0 + name_w + 2, y - 1, 4 * (cell_w + int(6 * digit_scale)) + 2, row_h + 2]
    if visible and corrupt == "smear":
        bx, by, bw, bh = boxes["bot"]
        cx = bx + (n - 1) * (cell_w + int(6 * digit_scale)) + 2
        cv2.line(img, (cx + 8, by + 6), (cx + cell_w - 8, by + bh - 6), (245, 245, 245), 3)
    if noise:
        img = np.clip(img.astype(np.float32) + rng.normal(0, noise, img.shape), 0, 255
                      ).astype(np.uint8)
    if blur:
        img = cv2.GaussianBlur(img, (blur | 1, blur | 1), 0)
    if jpeg:
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, int(jpeg)])
        img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    cal = {"schema": OCR.CAL_SCHEMA, "rows": boxes, "frame_size": [w, h],
           "polarity": "light_on_dark", "max_cells": 4, "note": "generated scoreboard"}
    return img, cal


def game_over(a: int, b: int) -> bool:
    return (max(a, b) >= 21 and abs(a - b) >= 2) or max(a, b) == 30


def match(seed: int = 0, p_top: float = 0.5, sets_to_win: int = 2) -> List[Dict[str, Any]]:
    """A rule-valid point sequence: [{set_no, winner ('top'|'bot'), top, bot, completed}] where
    top/bot is the score AFTER the point and `completed` the finished games so far."""
    rng = random.Random(seed)
    games, out = [], []
    won = {"top": 0, "bot": 0}
    while max(won.values()) < sets_to_win:
        a = b = 0
        while not game_over(a, b):
            if rng.random() < p_top:
                a += 1
                w = "top"
            else:
                b += 1
                w = "bot"
            out.append({"set_no": len(games) + 1, "winner": w, "top": a, "bot": b,
                        "completed": list(games)})
        games.append((a, b))
        won["top" if a > b else "bot"] += 1
    return out


def match_frames(points: Sequence[Dict[str, Any]], *, frames_per_rally: int = 12,
                 update_lag: int = 3, replay_every: int = 7, glitch_every: int = 11,
                 **style) -> List[Dict[str, Any]]:
    """Frames over a match: before point i the board shows the score before it; it changes
    `update_lag` frames after the rally ends; every `replay_every`-th rally has a replay (board
    hidden), every `glitch_every`-th has one corrupted frame. Each item carries its frame, the
    true board shown (None while hidden), the rally index and whether it is a rally end frame."""
    items: List[Dict[str, Any]] = []
    shown: Tuple[Tuple[int, ...], Tuple[int, ...]] = ((0,), (0,))
    idx = 0
    for i, p in enumerate(points):
        for k in range(frames_per_rally):
            visible = not (replay_every and i % replay_every == replay_every - 1
                           and k < frames_per_rally // 3)
            if k == update_lag:
                done = p["completed"]
                if p["top"] == 0 and p["bot"] == 0:
                    continue
                shown = (tuple([g[0] for g in done] + [p["top"]]),
                         tuple([g[1] for g in done] + [p["bot"]]))
            corrupt = "smear" if (glitch_every and i % glitch_every == glitch_every - 1
                                  and k == frames_per_rally - 2) else None
            img, cal = frame(shown[0], shown[1], visible=visible, corrupt=corrupt, seed=idx,
                             **style)
            items.append({"index": idx, "image": img, "calibration": cal, "rally": i,
                          "truth": shown if visible else None, "corrupt": corrupt,
                          "rally_end": k == 0})
            idx += 1
        # a finished game leaves the board showing the final score until the next point
    return items
