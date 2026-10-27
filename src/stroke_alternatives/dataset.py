"""
The ONE dataset/split interface every benchmarked model uses.

The corpus is the canonical multimodal corpus (src/stroke_multimodal/training.Corpus - loaded once,
contract-checked). The split is either
    EXPERIMENTAL  stroke_multimodal.training.experimental_split - the exact split the neural
                  models were trained on (video-grouped; BFMD keeps its own partition, other
                  videos are hashed by id; nothing is ever moved into unseen_video_test), or
    PRODUCTION    a frozen grouped split file, accepted only after gates.assert_production_ready().
Either way it is persisted as split.json with a content hash, and every model run records it.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import sys
from typing import Dict, Optional

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, training as TR, gates as GT  # noqa: E402

PARTS = TR.PARTS
SPLIT_GENERATOR = "src/stroke_multimodal/training.py::experimental_split"
EXPERIMENTAL_SPLIT_VERSION = "EXPERIMENTAL/1"
GROUPING_RULE = ("video: one canonical video id is in exactly one partition; BFMD videos keep "
                 "badminton_dataset/unified/splits; every other video -> sha1(video id) mod 100: "
                 "<70 train, <85 val, else test; unseen_video_test = BFMD's own unseen partition "
                 "only; match leakage is checked and must be 0")


def split_hash(videos: Dict) -> str:
    """Content hash of the partition -> sorted video ids map (the split's identity)."""
    canon = {p: sorted(videos.get(p, [])) for p in PARTS}
    return hashlib.sha256(json.dumps(canon, sort_keys=True).encode()).hexdigest()


class Data:
    """Corpus + split + partition indices, built once and shared by every model."""

    def __init__(self, corpus_path: str, mode: str = C.MODE_EXPERIMENTAL,
                 split_path: Optional[str] = None):
        if mode not in C.MODES:
            raise ValueError("mode must be one of %s" % (C.MODES,))
        # gates FIRST: nothing is loaded for PRODUCTION until they pass
        self.gate = GT.assert_production_ready() if mode == C.MODE_PRODUCTION else GT.status()
        if mode == C.MODE_PRODUCTION and not split_path:
            raise RuntimeError("PRODUCTION needs the frozen grouped production split file")
        self.mode = mode
        self.corpus = TR.Corpus(corpus_path)
        self.split = TR.frozen_split(self.corpus, split_path) if split_path \
            else TR.experimental_split(self.corpus)
        if mode != C.MODE_PRODUCTION and self.split["is_production_split"]:
            raise RuntimeError("a frozen production split may only be used in PRODUCTION mode")
        if self.split["video_leakage"] or self.split["match_leakage"]:
            raise RuntimeError("split leakage: %d videos, %d matches" % (
                len(self.split["video_leakage"]), len(self.split["match_leakage"])))
        P = np.array(self.split["partition"])
        self.idx = {p: np.where(P == p)[0] for p in PARTS}
        self.y = self.corpus.y
        self.split_hash = split_hash(self.split["videos"])
        self.split_path = split_path

    @property
    def dataset_fingerprint(self) -> str:
        return self.corpus.sha256

    def split_doc(self) -> Dict:
        rows = self.corpus.rows
        P = self.split["partition"]
        matches = {p: sorted({r["match"] for r, q in zip(rows, P) if q == p}) for p in PARTS}
        return {"split_version": EXPERIMENTAL_SPLIT_VERSION if not
                self.split["is_production_split"] else self.split["name"],
                "name": self.split["name"],
                "is_production_split": self.split["is_production_split"],
                "dataset_fingerprint": self.dataset_fingerprint,
                "split_hash": self.split_hash,
                "video_ids": self.split["videos"], "match_ids": matches,
                "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "generator": SPLIT_GENERATOR if not self.split_path else C.relpath(
                    self.split_path),
                "generator_sha256": C.sha256_file(os.path.join(
                    ROOT, "src", "stroke_multimodal", "training.py")),
                "seed": None,
                "seed_note": "no random number generator: assignment is a pure function of the "
                             "video id (sha1) and BFMD's published partition",
                "grouping_rule": GROUPING_RULE,
                "video_leakage": self.split["video_leakage"],
                "match_leakage": self.split["match_leakage"],
                "player_overlap": self.split["player_overlap"],
                "class_counts": self.split["class_counts"]}

    def write_split(self, path: str) -> Dict:
        doc = self.split_doc()
        if os.path.exists(path):
            old = json.load(open(path, encoding="utf-8"))
            if old.get("split_hash") != doc["split_hash"]:
                raise RuntimeError("%s holds a different split (%s); splits are never "
                                   "overwritten" % (path, old.get("split_hash", "")[:12]))
            return old
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1)
        return doc

    def sample(self, i: int):
        """Row i as a canonical StrokeSample (the inference-time input of every model)."""
        from src.stroke_multimodal.input_adapter import StrokeSample
        a = self.corpus.arrays
        arr = {k: (a[k][i].astype(bool) if k.endswith("mask") else a[k][i].astype(np.float32))
               for k in TR.ARRAYS}
        r = self.corpus.rows[i]
        return StrokeSample(sample_id=self.corpus.keys[i], video_id=r["video"],
                            match_id=r["match"], player_id=r.get("hitter"), contact_frame=0,
                            class_id=int(self.y[i]), evidence=dict(self.corpus.evidence[i]),
                            **arr)

    def check_run_split(self, run_split_json: str) -> bool:
        """A neural run's split.json must be this split, video for video."""
        with open(run_split_json, encoding="utf-8") as fh:
            other = json.load(fh)
        return split_hash(other["videos"]) == self.split_hash
