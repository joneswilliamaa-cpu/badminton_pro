"""
Dataset adapters: one per corpus, converting native annotations into a common
`CanonicalStrokeExample` WITHOUT merging raw data and WITHOUT applying unapproved mappings.

THE RULE THAT MAKES MULTI-DATASET TRAINING SAFE
    An adapter never decides what a label means. It reads the mapping registry
    (`config/stroke_taxonomy_mapping.json`) and attaches the mapping's STATUS to every
    example. `training_eligible` is then a pure function of that status plus media plus
    licence — never of the adapter author's opinion.

    So adding a corpus cannot smuggle in a taxonomy decision: the worst a new adapter can
    do is emit examples that the eligibility filter refuses.

WHAT AN ADAPTER MUST NOT DO
    * merge two corpora
    * translate a label
    * promote CANDIDATE to APPROVED
    * claim media it has not checked
"""
from __future__ import annotations

import io
import json
import os
import sys
from typing import Any, Dict, Iterator, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

ADAPTER_VERSION = "dataset_adapter/1"

MAPPING_PATH = os.path.join(ROOT, "config", "stroke_taxonomy_mapping.json")

# Only these two mapping states may produce a training example.
TRAINABLE_MAPPING_STATES = ("DIRECT", "APPROVED")

# Licence states. Only APPROVED may enter production training.
LICENSE_APPROVED = "APPROVED"
LICENSE_RESTRICTED = "RESTRICTED"
LICENSE_UNKNOWN = "UNKNOWN"
LICENSE_BLOCKED = "BLOCKED"


def load_mappings() -> Dict[str, Dict[str, Dict[str, Any]]]:
    """dataset -> source_label -> mapping row."""
    with io.open(MAPPING_PATH, encoding="utf-8") as handle:
        doc = json.load(handle)
    out: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for row in doc["mappings"]:
        out.setdefault(row["source_dataset"], {})[row["source_label"]] = row
    return out


class CanonicalStrokeExample(dict):
    """One training candidate, carrying everything needed to accept or refuse it."""

    @property
    def training_eligible(self) -> bool:
        return bool(
            self.get("mapping_status") in TRAINABLE_MAPPING_STATES
            and self.get("media_available")
            and self.get("temporal_window_constructible")
            and self.get("license_status") == LICENSE_APPROVED
            and self.get("canonical_candidate"))

    def refusal_reasons(self) -> List[str]:
        reasons = []
        if self.get("mapping_status") not in TRAINABLE_MAPPING_STATES:
            reasons.append("mapping_status=%s" % self.get("mapping_status"))
        if not self.get("media_available"):
            reasons.append("no media")
        if not self.get("temporal_window_constructible"):
            reasons.append("no temporal window")
        if self.get("license_status") != LICENSE_APPROVED:
            reasons.append("license=%s" % self.get("license_status"))
        if not self.get("canonical_candidate"):
            reasons.append("no canonical target")
        return reasons


class DatasetAdapter:
    """Base class. A subclass supplies `examples()` and its licence status."""

    dataset_name = "UNSET"
    dataset_version = "UNSET"
    license_status = LICENSE_UNKNOWN
    license_evidence = "not established"

    def __init__(self):
        self.mappings = load_mappings().get(self.dataset_name, {})

    def _mapping_for(self, source_label: str) -> Dict[str, Any]:
        row = self.mappings.get(source_label)
        if row is None:
            # An unmapped label is NOT an error; it is simply not trainable. Raising here
            # would make adding a corpus a taxonomy negotiation.
            return {"target_label": None, "mapping_status": "UNMAPPED",
                    "evidence": "no mapping row exists for this label"}
        return row

    def build(self, **fields) -> CanonicalStrokeExample:
        mapping = self._mapping_for(fields["source_label"])
        target = mapping.get("target_label")
        # A target naming several classes (the ambiguous serve) is not a target.
        if target and "|" in str(target):
            target = None
        return CanonicalStrokeExample({
            "adapter_version": ADAPTER_VERSION,
            "dataset_name": self.dataset_name,
            "dataset_version": self.dataset_version,
            "license_status": self.license_status,
            "license_evidence": self.license_evidence,
            "canonical_candidate": target,
            "mapping_status": mapping.get("mapping_status"),
            "mapping_evidence": mapping.get("evidence"),
            "provenance_status": fields.pop("provenance_status", "GROUND_TRUTH"),
            **fields,
        })

    def examples(self) -> Iterator[CanonicalStrokeExample]:
        raise NotImplementedError

    def summary(self) -> Dict[str, Any]:
        eligible = 0
        total = 0
        by_status: Dict[str, int] = {}
        by_class: Dict[str, int] = {}
        for example in self.examples():
            total += 1
            status = str(example.get("mapping_status"))
            by_status[status] = by_status.get(status, 0) + 1
            if example.training_eligible:
                eligible += 1
                key = example["canonical_candidate"]
                by_class[key] = by_class.get(key, 0) + 1
        return {"dataset": self.dataset_name, "total": total,
                "training_eligible": eligible, "by_mapping_status": by_status,
                "eligible_by_class": by_class,
                "license_status": self.license_status}


class BFMDAdapter(DatasetAdapter):
    """
    BFMD: the only corpus here with both labels and media.

    Licence is RESTRICTED, not APPROVED: the package declares BWF TV video copyright and
    ships no licence for the annotation layer. That is recorded rather than worked around,
    and it means `training_eligible` is False for every BFMD example until the licence
    question is answered - which is a real production blocker, not a formality.
    """

    dataset_name = "BFMD"
    dataset_version = "BFMD_data/readme_sha256:fa7b351e"
    license_status = LICENSE_RESTRICTED
    license_evidence = ("package README declares BWF TV video copyright and 'do not "
                        "redistribute'; no licence is declared for the annotations")

    HITS = os.path.join(ROOT, "dataset", "BFMD_data", "annotations", "hit_inferred")
    VIDEOS = os.path.join(ROOT, "dataset", "BFMD_data", "videos")
    PRE, POST = 15, 15

    def __init__(self):
        super().__init__()
        self._videos = {}
        if os.path.isdir(self.VIDEOS):
            for folder, _dirs, files in os.walk(self.VIDEOS):
                for name in files:
                    if name.lower().endswith(".mp4"):
                        self._videos[name[:-4]] = os.path.relpath(
                            os.path.join(folder, name), ROOT)

    def examples(self) -> Iterator[CanonicalStrokeExample]:
        if not os.path.isdir(self.HITS):
            return
        for name in sorted(os.listdir(self.HITS)):
            if not name.endswith(".json"):
                continue
            match = name[:-5]
            video = self._videos.get(match)
            with io.open(os.path.join(self.HITS, name), encoding="utf-8") as handle:
                data = json.load(handle)
            for index, hit in enumerate(data.get("hits") or []):
                frame = hit.get("frame")
                yield self.build(
                    source_id="bfmd:%s" % match,
                    match_id=match,
                    event_id="bfmd:%s:hit_%05d" % (match, index),
                    source_label=str(hit.get("shot_type", "")).strip(),
                    media_location=video,
                    media_available=bool(video),
                    contact_frame=frame,
                    temporal_window=(None if frame is None else
                                     {"start": frame - self.PRE,
                                      "end": frame + self.POST}),
                    temporal_window_constructible=bool(
                        video and frame is not None and frame - self.PRE >= 0),
                    player_information={"player": hit.get("player"),
                                        "side": hit.get("side")},
                    court_information={"source": "BFMD annotations/court"},
                    provenance_status="GROUND_TRUTH",
                )


class ShuttleSet22Adapter(DatasetAdapter):
    """
    ShuttleSet22 (CoachAI-Challenge-IJCAI2023): strong annotations, no media.

    Licence is APPROVED (MIT, verified) - and every example is still refused, because
    `media_available` is False. That combination is worth keeping visible: it shows the
    eligibility filter is doing independent work rather than collapsing into one check.
    """

    dataset_name = "ShuttleSet22"
    dataset_version = "CoachAI-Projects@45517f7d4cb9"
    license_status = LICENSE_APPROVED
    license_evidence = ("MIT, Copyright (c) 2022 Wei-Yao Wang; /LICENSE at repo root, "
                        "HTTP 200, recorded in reports/dataset_audit/"
                        "shuttleset22_license_review.md")

    SET_ROOT = os.path.join(ROOT, "data", "shuttleset22", "set")

    def examples(self) -> Iterator[CanonicalStrokeExample]:
        import csv
        if not os.path.isdir(self.SET_ROOT):
            return
        for match in sorted(os.listdir(self.SET_ROOT)):
            folder = os.path.join(self.SET_ROOT, match)
            if not os.path.isdir(folder):
                continue
            for name in sorted(os.listdir(folder)):
                if not name.endswith(".csv"):
                    continue
                with io.open(os.path.join(folder, name), encoding="utf-8",
                             errors="replace", newline="") as handle:
                    for index, row in enumerate(csv.DictReader(handle)):
                        frame = row.get("frame_num")
                        yield self.build(
                            source_id="shuttleset22:%s" % match,
                            match_id=match,
                            event_id="shuttleset22:%s:%s:%05d" % (match, name, index),
                            source_label=str(row.get("type", "")).strip(),
                            media_location=None,
                            # the decisive field: no video ships with this corpus
                            media_available=False,
                            contact_frame=int(frame) if frame else None,
                            temporal_window=None,
                            temporal_window_constructible=False,
                            player_information={"player": row.get("player")},
                            court_information={"source": "homography.csv"},
                            provenance_status="GROUND_TRUTH",
                        )


ADAPTERS = {"BFMD": BFMDAdapter, "ShuttleSet22": ShuttleSet22Adapter}


def eligible_examples(dataset: str) -> List[CanonicalStrokeExample]:
    """Every training-eligible example from one adapter. Never merges corpora."""
    adapter = ADAPTERS[dataset]()
    return [e for e in adapter.examples() if e.training_eligible]
