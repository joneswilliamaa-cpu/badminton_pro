"""
The source stroke label registries. Three taxonomies, kept apart on purpose.

WHY THERE IS NO UNIFIED LABEL HERE
    `APPROVED_STROKE_LABEL_MAPPINGS.json` records `approved_mappings: 0` of 12 and
    `reviewer_registry_state: "EMPTY"`. A unified class list would therefore be an
    approval nobody gave. This module refuses to produce one, and `assert_no_unification`
    is the guard that keeps a later convenience from quietly introducing it.

    Note that `平球`, `挑球`, `殺球`, `切球`, `發短球`, `長球`, `放小球`, `擋小球`,
    `小平球`, `後場抽平球`, `防守回挑` and `防守回抽` occur in BOTH Han-script corpora.
    Lexical identity across two annotation teams is a fact about orthography. Whether the
    two teams meant the same stroke is the open question, so ShuttleSet22 and S2 remain
    separate taxonomies even where their strings match.

WHY THE INDEX ORDER IS LEXICOGRAPHIC AND NOT BY FREQUENCY
    A frequency ordering renumbers every class when one sample is added, and a checkpoint
    trained under the old numbering then predicts the wrong names. Sorting by the source
    string keeps `class_index` stable as counts change.

WHAT IS MEASURED VS DECLARED
    The label strings and their counts are MEASURED from
    `badminton_dataset/unified/annotations/strokes/stroke_annotations.jsonl`. The
    trainability verdict per dataset is MEASURED from the presence of a contact frame and
    per-frame evidence. Nothing about stroke SEMANTICS is asserted anywhere.
"""
from __future__ import annotations

import collections
import io
import json
import os
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STROKE_ANNOTATIONS = os.path.join(ROOT, "badminton_dataset", "unified", "annotations",
                                  "strokes", "stroke_annotations.jsonl")
APPROVED_MAPPINGS = os.path.join(ROOT, "APPROVED_STROKE_LABEL_MAPPINGS.json")

REGISTRY_VERSION = "stroke_source_label_registry/1"

BFMD = "BFMD"
SHUTTLESET22 = "ShuttleSet22"
S2 = "S2"
SOURCE_DATASETS = (BFMD, SHUTTLESET22, S2)

# ---------------------------------------------------------------- trainability
TRAINABLE = "TRAINABLE"
BLOCKED_NO_CONTACT_FRAME = "BLOCKED_NO_CONTACT_FRAME_NO_PER_FRAME_EVIDENCE"

# MEASURED, not assumed. Recorded here so a reader does not have to rerun the audit to
# learn why two of three corpora are not trained under the temporal specification.
#   BFMD          11,301 / 11,301 strokes carry a contact_frame; pose, per-frame shuttle,
#                 player bbox, court geometry and the source video are all present.
#   ShuttleSet22       0 / 52,356 carry a contact_frame; no video, no pose, no per-frame
#                 shuttle track. A temporal window would have to be invented.
#   S2                 0 /  1,907 carry a contact_frame; no video, no pose.
TEMPORAL_TRAINABILITY = {
    BFMD: {
        "state": TRAINABLE,
        "contact_frames": "11301 of 11301",
        "per_frame_pose": True,
        "per_frame_shuttle": True,
        "video_on_disk": True,
        "racket_annotation": False,
        "note": "the only corpus that supports the temporal window specification",
    },
    SHUTTLESET22: {
        "state": BLOCKED_NO_CONTACT_FRAME,
        "contact_frames": "0 of 52356",
        "per_frame_pose": False,
        "per_frame_shuttle": False,
        "video_on_disk": False,
        "racket_annotation": False,
        "note": ("frame_num is the stroke's frame, which the source does not label as a "
                 "contact instant. No imagery exists, so no window can be built without "
                 "fabricating one. The existing tabular arm remains this corpus's model."),
    },
    S2: {
        "state": BLOCKED_NO_CONTACT_FRAME,
        "contact_frames": "0 of 1907",
        "per_frame_pose": False,
        "per_frame_shuttle": False,
        "video_on_disk": False,
        "racket_annotation": False,
        "note": ("start_frame/end_frame bound a window; the source marks no contact "
                 "instant. 1,907 strokes over 3 videos also cannot support a "
                 "video-disjoint three-way split."),
    },
}


class LabelRegistryError(ValueError):
    """A taxonomy invariant was violated. Never downgraded to a warning."""


def approved_mapping_state(path: Optional[str] = None) -> Dict[str, Any]:
    """
    Read the mapping approval state. Reports; decides nothing.

    Returns `approved: 0` when the file is absent rather than assuming approval, because
    a missing approval record is not an approval.

    The path defaults LATE - at call time, not at import - so the approval record this
    function consults is always the current one. A default bound at definition time cannot
    be redirected, which would make the approval gate untestable and would silently keep
    reading a stale path if the constant ever moved.
    """
    path = path or APPROVED_MAPPINGS
    if not os.path.exists(path):
        return {"file_present": False, "approved_mappings": 0, "total_source_labels": 0,
                "unification_permitted": False,
                "why": "no mapping approval record exists, so no mapping is approved"}
    with io.open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    approved = int(doc.get("approved_mappings") or 0)
    rows = doc.get("mappings") or []
    row_approved = sum(1 for r in rows if r.get("mapping_approved"))
    return {
        "file_present": True,
        "approved_mappings": approved,
        "rows_marked_approved": row_approved,
        "total_source_labels": int(doc.get("total_source_labels") or len(rows)),
        "reviewer_registry_state": doc.get("reviewer_registry_state"),
        "unification_permitted": approved > 0 and row_approved > 0,
        "why": doc.get("consequence"),
    }


def assert_no_unification() -> Dict[str, Any]:
    """
    Confirm MODE A is still the correct mode, and say so in a form a report can quote.

    Raises only if a mapping has been approved WITHOUT this package being updated to
    handle it - that is the case where silently continuing would start mixing taxonomies.
    """
    state = approved_mapping_state()
    if state["unification_permitted"]:
        raise LabelRegistryError(
            "APPROVED_STROKE_LABEL_MAPPINGS.json now records approved mappings "
            f"({state['approved_mappings']}). MODE A is no longer automatically correct, "
            "and this package has no approved unified taxonomy implemented. Resolve the "
            "mode deliberately rather than letting source labels merge by default.")
    return {
        "classification_mode": "source_specific",
        "mode_reason": "MODE_A_ZERO_APPROVED_MAPPINGS",
        "approved_mappings": state["approved_mappings"],
        "total_source_labels": state["total_source_labels"],
        "unified_taxonomy_used": False,
    }


class SourceTaxonomy:
    """
    One dataset's label vocabulary and its stable label <-> index map.

    Immutable after construction. `dataset` is carried on the object so a checkpoint can
    never be applied to the wrong corpus without the mismatch being visible.
    """

    __slots__ = ("dataset", "labels", "counts", "label_to_index", "index_to_label",
                 "script", "registry_version")

    def __init__(self, dataset: str, counts: Dict[str, int], script: str = ""):
        if dataset not in SOURCE_DATASETS:
            raise LabelRegistryError(f"unknown source dataset {dataset!r}")
        if not counts:
            raise LabelRegistryError(
                f"{dataset} has no labels; an empty taxonomy is never silently accepted")
        self.dataset = dataset
        # Lexicographic on the SOURCE string. See the module docstring.
        self.labels = tuple(sorted(counts))
        self.counts = {k: int(counts[k]) for k in self.labels}
        self.label_to_index = {lab: i for i, lab in enumerate(self.labels)}
        self.index_to_label = {i: lab for lab, i in self.label_to_index.items()}
        self.script = script
        self.registry_version = REGISTRY_VERSION

    def __len__(self) -> int:
        return len(self.labels)

    def index(self, label: str) -> int:
        if label not in self.label_to_index:
            raise LabelRegistryError(
                f"{label!r} is not a {self.dataset} source label. This taxonomy is "
                f"{self.dataset}-only and labels are never borrowed across corpora.")
        return self.label_to_index[label]

    def label(self, index: int) -> str:
        if index not in self.index_to_label:
            raise LabelRegistryError(
                f"class index {index} is outside the {self.dataset} taxonomy "
                f"(0..{len(self.labels) - 1})")
        return self.index_to_label[index]

    def class_weights(self, kind: str = "inverse_frequency") -> List[float]:
        """
        Per-class loss weights from the TRAIN-side counts handed to this taxonomy.

        `inverse_frequency` normalised to mean 1.0, so the loss scale is comparable to an
        unweighted run. This reweights errors; it does not resample, synthesise or
        duplicate anything.
        """
        if kind != "inverse_frequency":
            raise LabelRegistryError(f"unsupported weighting {kind!r}")
        total = sum(self.counts.values())
        n = len(self.labels)
        raw = [total / (n * max(1, self.counts[lab])) for lab in self.labels]
        mean = sum(raw) / len(raw)
        return [w / mean for w in raw]

    def to_dict(self) -> Dict[str, Any]:
        maj = max(self.counts.values())
        mino = min(self.counts.values())
        return {
            "registry_version": self.registry_version,
            "source_dataset": self.dataset,
            "script": self.script,
            "class_count": len(self.labels),
            "ordering": "lexicographic by the source label string",
            "classes": [{"class_index": i, "source_label": lab,
                         "count": self.counts[lab]}
                        for i, lab in enumerate(self.labels)],
            "label_to_index": dict(self.label_to_index),
            "total_strokes": sum(self.counts.values()),
            "majority_count": maj,
            "minority_count": mino,
            "imbalance_ratio": round(maj / max(1, mino), 3),
            "unified_label_emitted": False,
        }


def scan_source_labels(path: str = STROKE_ANNOTATIONS) -> Dict[str, Dict[str, Any]]:
    """
    Measure each dataset's label vocabulary from the annotation corpus.

    Streams the file: it is 36 MB and there is no reason to hold it in memory.
    """
    if not os.path.exists(path):
        raise LabelRegistryError(f"stroke annotations not found at {path}")
    counts: Dict[str, collections.Counter] = collections.defaultdict(
        collections.Counter)
    scripts: Dict[str, collections.Counter] = collections.defaultdict(
        collections.Counter)
    videos: Dict[str, set] = collections.defaultdict(set)
    with_contact: Dict[str, int] = collections.Counter()
    total: Dict[str, int] = collections.Counter()
    with io.open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            ds = r.get("dataset")
            lab = r.get("stroke_label")
            if not ds or not lab:
                continue
            counts[ds][lab] += 1
            scripts[ds][r.get("stroke_label_script") or "unknown"] += 1
            videos[ds].add(r.get("video_id"))
            total[ds] += 1
            if r.get("contact_frame") is not None:
                with_contact[ds] += 1
    out = {}
    for ds in counts:
        out[ds] = {
            "counts": dict(counts[ds]),
            "script": scripts[ds].most_common(1)[0][0] if scripts[ds] else "",
            "videos": len(videos[ds]),
            "strokes": total[ds],
            "with_contact_frame": with_contact[ds],
            "without_contact_frame": total[ds] - with_contact[ds],
        }
    return out


def build_taxonomy(dataset: str, path: str = STROKE_ANNOTATIONS) -> SourceTaxonomy:
    """One dataset's taxonomy, measured from the corpus."""
    scan = scan_source_labels(path)
    if dataset not in scan:
        raise LabelRegistryError(
            f"{dataset!r} has no strokes in {path}. Datasets present: {sorted(scan)}")
    return SourceTaxonomy(dataset, scan[dataset]["counts"], scan[dataset]["script"])


def build_all_taxonomies(path: str = STROKE_ANNOTATIONS
                         ) -> Dict[str, SourceTaxonomy]:
    scan = scan_source_labels(path)
    return {ds: SourceTaxonomy(ds, v["counts"], v["script"]) for ds, v in scan.items()}


def taxonomy_from_dict(doc: Dict[str, Any]) -> SourceTaxonomy:
    """
    Rebuild a taxonomy from a checkpoint's stored dict.

    Used at inference so the served class order is the TRAINED class order, never a
    freshly scanned one - a rescan after the corpus changed would silently renumber.
    """
    counts = {c["source_label"]: int(c.get("count") or 0) for c in doc["classes"]}
    tax = SourceTaxonomy(doc["source_dataset"], counts, doc.get("script", ""))
    stored = {k: int(v) for k, v in (doc.get("label_to_index") or {}).items()}
    if stored and stored != tax.label_to_index:
        raise LabelRegistryError(
            f"stored label_to_index for {doc['source_dataset']} disagrees with the "
            f"lexicographic reconstruction. Refusing to serve a checkpoint whose class "
            f"indices would be reinterpreted.")
    return tax


def trainability_report(path: str = STROKE_ANNOTATIONS) -> Dict[str, Any]:
    """Per-dataset: what is here, and whether the temporal task is trainable on it."""
    scan = scan_source_labels(path)
    out = {"registry_version": REGISTRY_VERSION,
           "mode": assert_no_unification(),
           "datasets": {}}
    for ds in SOURCE_DATASETS:
        if ds not in scan:
            out["datasets"][ds] = {"present": False}
            continue
        tax = SourceTaxonomy(ds, scan[ds]["counts"], scan[ds]["script"])
        entry = dict(TEMPORAL_TRAINABILITY.get(ds, {}))
        entry.update({
            "present": True,
            "strokes": scan[ds]["strokes"],
            "videos": scan[ds]["videos"],
            "with_contact_frame": scan[ds]["with_contact_frame"],
            "without_contact_frame": scan[ds]["without_contact_frame"],
            "taxonomy": tax.to_dict(),
        })
        out["datasets"][ds] = entry
    return out


def shared_label_strings() -> Dict[str, List[str]]:
    """
    Label strings that appear in more than one corpus, reported and NOT acted on.

    Published so the report can state plainly that the overlap was noticed and
    deliberately not treated as an identity.
    """
    scan = scan_source_labels()
    seen: Dict[str, List[str]] = collections.defaultdict(list)
    for ds, v in scan.items():
        for lab in v["counts"]:
            seen[lab].append(ds)
    return {lab: sorted(ds) for lab, ds in sorted(seen.items()) if len(ds) > 1}
