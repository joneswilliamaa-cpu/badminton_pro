"""
ZERO-SHOT / FEW-SHOT VLM TRACK - EXPERIMENTAL AND ISOLATED.

Nothing in the production inference path (inference.py, registry.py) imports this module, and a
test enforces that. A VLM may support research, annotation assistance and difficult-example
review; it is never the production classifier. Proposing it for production would need its own
gate (deterministic model version, availability, privacy, latency, cost, reproducibility,
calibration, exact-label compliance, offline fallback).

Only a LOCAL model is called (Ollama on localhost). No external API is contacted.

The parser accepts exactly one frozen label and nothing else:
    exact label (case, '_'/'-' separators and surrounding punctuation normalised) -> VALID
    one label inside other words ("probably a smash")                           -> REVIEW_REQUIRED
    two or more different labels                                                -> REJECTED_MULTIPLE
    no label                                                                    -> REJECTED_UNKNOWN
"""
from __future__ import annotations

import base64
import json
import re
import time
import urllib.request
from typing import Dict, List, Optional, Sequence

import numpy as np

LABELS = ("Smash", "Drop", "Clear", "Drive", "Lift", "Net Shot", "High Serve", "Flick Serve",
          "Low Serve")
PROMPT_VERSION_ZERO = "VLM_STRICT_ZERO_SHOT/1"
PROMPT_VERSION_FEW = "VLM_STRICT_FEW_SHOT/1"
OFFSETS = (-12, -6, -2, 0, 3, 9)
TILE = (384, 216)
TILES = {"standard": (384, 216), "small": (192, 108)}


def input_representation(tile=TILE) -> str:
    return ("one 3x2 grid image of 6 broadcast frames at contact offsets %s (30 fps), each "
            "tile %dx%d px, labelled with its offset" % (list(OFFSETS), tile[0], tile[1]))


INPUT_REPRESENTATION = input_representation(TILE)
OLLAMA = "http://localhost:11434"
VALID, REVIEW, MULTIPLE, UNKNOWN = ("VALID", "REVIEW_REQUIRED", "REJECTED_MULTIPLE",
                                    "REJECTED_UNKNOWN")


def _norm(s: str) -> str:
    s = s.lower().replace("_", " ").replace("-", " ")
    s = re.sub(r"[^a-z ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


_NORM_LABELS = {_norm(l): l for l in LABELS}


def parse_label(text: Optional[str]) -> Dict:
    """Strict parse of a model reply into one frozen label."""
    raw = text or ""
    n = _norm(raw)
    if n in _NORM_LABELS:
        return {"status": VALID, "label": _NORM_LABELS[n], "raw": raw}
    found = []
    for nl, lab in _NORM_LABELS.items():
        for m in re.finditer(r"\b%s\b" % re.escape(nl), n):
            found.append((m.start(), m.end(), lab))
    # a label inside a longer label (e.g. none here, but keep longest matches only)
    found = [f for f in found if not any(g != f and g[0] <= f[0] and f[1] <= g[1]
                                         for g in found)]
    labs = sorted({f[2] for f in found})
    if len(labs) > 1:
        return {"status": MULTIPLE, "label": None, "raw": raw, "labels_found": labs}
    if len(labs) == 1:
        return {"status": REVIEW, "label": None, "raw": raw, "candidate": labs[0],
                "why": "label embedded in free-form text - not normalisable unambiguously"}
    return {"status": UNKNOWN, "label": None, "raw": raw}


def zero_shot_prompt(side: str) -> str:
    where = {"top": "far (top-of-image)", "bottom": "near (bottom-of-image)"}.get(side, "")
    return ("You are classifying ONE badminton stroke. The image shows 6 frames from a "
            "broadcast video in time order, labelled t-12, t-6, t-2, t+0, t+3, t+9 (frame "
            "offsets at 30 frames per second; the racket hits the shuttle at t+0). The stroke "
            "is played by the player on the %s side of the court.\n"
            "Classify the stroke as exactly one of these labels:\n%s\n"
            "Reply with the label only: one label, written exactly as above, no other words."
            % (where or "highlighted", ", ".join(LABELS)))


def few_shot_prompt(examples: Sequence[str], side: str) -> str:
    where = {"top": "far (top-of-image)", "bottom": "near (bottom-of-image)"}.get(side, "")
    lines = ["You are classifying ONE badminton stroke. Each image shows 6 broadcast frames in "
             "time order labelled t-12, t-6, t-2, t+0, t+3, t+9 (the racket hits the shuttle "
             "at t+0).", "The first %d images are labelled examples:" % len(examples)]
    lines += ["Image %d: %s" % (i + 1, lab) for i, lab in enumerate(examples)]
    lines += ["Image %d is the QUERY. Its stroke is played by the player on the %s side of the "
              "court." % (len(examples) + 1, where or "highlighted"),
              "Classify the QUERY as exactly one of these labels:", ", ".join(LABELS),
              "Reply with the label only: one label, written exactly as above, no other words."]
    return "\n".join(lines)


PROMPT_VERSION_SHEET = "VLM_STRICT_FEW_SHOT_SHEET/1"


def support_sheet(images: List[bytes], labels: Sequence[str], width: int = 1152) -> bytes:
    """
    The labelled TRAIN examples composed into ONE 3x3 image (each cell = one example's 6-frame
    grid with its label in a banner). Used because each image costs ~1,000 prompt tokens whatever
    its size, so 10 separate images overflow the local model's context.
    """
    import cv2
    cw = width // 3
    cells = []
    for b, lab in zip(images, labels):
        g = cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR)
        h = int(g.shape[0] * cw / g.shape[1])
        g = cv2.resize(g, (cw, h), interpolation=cv2.INTER_AREA)
        banner = np.zeros((28, cw, 3), np.uint8)
        cv2.putText(banner, lab, (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 1)
        cells.append(np.vstack([banner, g]))
    while len(cells) % 3:
        cells.append(np.zeros_like(cells[0]))
    rows = [np.hstack(cells[i:i + 3]) for i in range(0, len(cells), 3)]
    ok, buf = cv2.imencode(".jpg", np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return buf.tobytes()


def few_shot_sheet_prompt(labels: Sequence[str], side: str) -> str:
    where = {"top": "far (top-of-image)", "bottom": "near (bottom-of-image)"}.get(side, "")
    return ("You are classifying ONE badminton stroke.\n"
            "Image 1 is a sheet of %d labelled EXAMPLE strokes, one per label, each shown as 6 "
            "broadcast frames in time order (t-12, t-6, t-2, t+0, t+3, t+9; the racket hits the "
            "shuttle at t+0) with its label written above it: %s.\n"
            "Image 2 is the QUERY stroke in the same format. Its stroke is played by the player on "
            "the %s side of the court.\n"
            "Classify the QUERY as exactly one of these labels:\n%s\n"
            "Reply with the label only: one label, written exactly as above, no other words."
            % (len(labels), ", ".join(labels), where or "highlighted", ", ".join(LABELS)))


def grid_jpeg(video_path: str, contact: int, tile=TILE) -> bytes:
    """6 frames around the contact -> one labelled 3x2 grid (JPEG bytes). Read-only on the video."""
    import cv2
    cap = cv2.VideoCapture(video_path)
    first = contact + min(OFFSETS)
    cap.set(cv2.CAP_PROP_POS_FRAMES, first)
    frames = {}
    for f in range(first, contact + max(OFFSETS) + 1):
        ok, img = cap.read()
        if not ok:
            break
        if f - contact in OFFSETS:
            frames[f - contact] = img
    cap.release()
    if len(frames) != len(OFFSETS):
        raise RuntimeError("could not read frames %s of %s" % (sorted(set(OFFSETS) -
                                                                     set(frames)), video_path))
    tiles = []
    for o in OFFSETS:
        t = cv2.resize(frames[o], tuple(tile), interpolation=cv2.INTER_AREA)
        sc = tile[0] / 384.0
        cv2.rectangle(t, (0, 0), (int(78 * sc), int(26 * sc)), (0, 0, 0), -1)
        cv2.putText(t, "t%+d" % o, (int(4 * sc), int(19 * sc)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6 * sc, (255, 255, 255), 1)
        tiles.append(t)
    grid = np.vstack([np.hstack(tiles[:3]), np.hstack(tiles[3:])])
    ok, buf = cv2.imencode(".jpg", grid, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return buf.tobytes()


def available(model: str) -> Dict:
    try:
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=5) as r:
            tags = json.load(r)
    except Exception as e:                                           # noqa: BLE001
        return {"available": False, "why": "local Ollama server not reachable: %s" % e}
    m = [x for x in tags.get("models", []) if x["name"] == model]
    if not m:
        return {"available": False, "why": "model %s not present locally" % model}
    return {"available": True, "name": model, "digest": m[0]["digest"],
            "details": m[0].get("details"), "endpoint": OLLAMA + " (local)"}


# The local qwen3-vl:8b template ignores think=false (and the /no_think switch) on Ollama 0.34.4:
# it always reasons first, so a 16-token budget ends inside the reasoning with an empty answer.
# The model therefore runs WITH reasoning and a bounded budget; only the final answer
# ("content") is ever parsed - the reasoning text is recorded by length, never interpreted.
REASONING_MODE = "thinking enabled (think=false is ignored by this model template)"
TOKEN_BUDGET = 2048


def classify(model: str, prompt: str, images: List[bytes], seed: int = 1,
             timeout: int = 900, num_ctx: Optional[int] = None) -> Dict:
    opts = {"temperature": 0, "seed": seed, "num_predict": TOKEN_BUDGET}
    if num_ctx:
        opts["num_ctx"] = int(num_ctx)
    body = {"model": model, "stream": False, "think": True, "keep_alive": "15m",
            "options": opts,
            "messages": [{"role": "user", "content": prompt,
                          "images": [base64.b64encode(b).decode() for b in images]}]}
    req = urllib.request.Request(OLLAMA + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        resp = json.load(r)
    msg = resp.get("message") or {}
    return {"text": msg.get("content", ""),
            "reasoning_chars": len(msg.get("thinking") or ""),
            "done_reason": resp.get("done_reason"),
            "latency_s": round(time.perf_counter() - t0, 2),
            "prompt_tokens": resp.get("prompt_eval_count"),
            "output_tokens": resp.get("eval_count"),
            "server_total_s": (resp.get("total_duration") or 0) / 1e9}
