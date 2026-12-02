"""
Two independent annotators, a comparison, and a human adjudicator: the record keeping.

WHAT THIS IS
    A library that stores and checks the annotation records of one recording. It is the
    operational form of docs/data_collection/ANNOTATION_ADJUDICATION_WORKFLOW.md:

        1. assign      a task names the recording, two different annotators and a different
                       adjudicator. It is refused unless the caller supplies the recording's
                       rights decision for annotation (this module reads it; it never
                       decides rights and never creates a rights or consent record).
        2. annotate    each annotator writes into their OWN file. While both are still
                       working, neither can read the other's labels: `peer_labels` refuses.
        3. submit      a submitted record is sealed with its hash and cannot be changed.
        4. compare     once BOTH are sealed: per-layer agreement (evaluation/data_readiness/
                       agreement.py) and a list of disagreements, each classified.
        5. adjudicate  a person who is neither annotator decides each disagreement and says
                       why. Conflicting labels are NEVER merged automatically, and "cannot
                       be determined" is an allowed decision.
        6. finalise    only when no disagreement is open: one ground-truth version, with the
                       hashes of everything it was made from.

WHAT IT IS NOT
    Not a labelling screen: it has no user interface and draws nothing. Wiring it into the
    annotation applications is a separate step (reports/
    FIRST_PARTY_DATA_OPERATIONAL_READINESS.md). It has only ever been run on generated
    labels; no footage has been annotated with it.

LABELS
    A stroke label must be a class of the approved taxonomy
    (config/stroke_taxonomy.production.json) or UNKNOWN. No class is added here. An annotator
    who is unsure records UNCERTAIN or UNKNOWN; nothing forces a choice.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any, Dict, List, Optional, Sequence

from evaluation.data_readiness import agreement as AGREE

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCHEMA = "annotation_workflow/1"
TAXONOMY_PATH = os.path.join(ROOT, "config", "stroke_taxonomy.production.json")

LAYERS = ("player_boxes", "player_identities", "racket_boxes", "shuttle_points",
          "court_keypoints", "pose_keypoints", "contacts", "strokes", "rally_boundaries",
          "rally_winners")
UNKNOWN, UNCERTAIN, NOT_VISIBLE = "UNKNOWN", "UNCERTAIN", "NOT_VISIBLE"
WINNER_NOT_KNOWN = "NOT_INDEPENDENTLY_KNOWN"

ASSIGNED, IN_PROGRESS, SUBMITTED = "ASSIGNED", "IN_PROGRESS", "SUBMITTED"
COMPARED, ADJUDICATED, FINAL = "COMPARED", "ADJUDICATED", "FINAL"

# disagreement classes
MISSING_IN_ONE, LABEL_CONFLICT, TIMING_CONFLICT = "MISSING_IN_ONE", "LABEL_CONFLICT", \
    "TIMING_CONFLICT"
GEOMETRY_CONFLICT, IDENTITY_CONFLICT, UNCERTAIN_BY_ANNOTATOR = "GEOMETRY_CONFLICT", \
    "IDENTITY_CONFLICT", "UNCERTAIN_BY_ANNOTATOR"
DECISIONS = ("ACCEPT_A", "ACCEPT_B", "REPLACE", "CANNOT_BE_DETERMINED", "REMOVE")

BOX_IOU_FLOOR = 0.5
KEYPOINT_TOLERANCE_PX = 10.0
CONTACT_TOLERANCE_SECONDS = 0.10
RALLY_TOLERANCE_SECONDS = 0.50


class WorkflowError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__("%s: %s" % (code, detail))
        self.code, self.detail = code, detail


def stroke_classes() -> List[str]:
    with open(TAXONOMY_PATH, encoding="utf-8") as handle:
        return [c["name"] for c in json.load(handle)["classes"]]


def _digest(document: Any) -> str:
    return hashlib.sha256(json.dumps(document, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def _write(path: str, document: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(document, handle, indent=1, sort_keys=True, ensure_ascii=False)
    os.replace(temporary, path)


def _read(path: str) -> Dict[str, Any]:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


class Task:
    """One recording's annotation task, in its own folder under `root`."""

    def __init__(self, root: str, task_id: str):
        if not task_id or any(c in task_id for c in "/\\.") or task_id != task_id.strip():
            raise WorkflowError("TASK_ID_INVALID", task_id)
        self.root, self.task_id = os.path.abspath(root), task_id
        self.folder = os.path.join(self.root, task_id)

    # ---------------------------------------------------------------- paths
    def _path(self, name: str) -> str:
        return os.path.join(self.folder, name)

    def _annotation_path(self, annotator: str) -> str:
        task = self.task()
        if annotator not in task["annotators"]:
            raise WorkflowError("NOT_AN_ASSIGNED_ANNOTATOR", annotator)
        slot = "a" if task["annotators"][0] == annotator else "b"
        return self._path("annotation_%s.json" % slot)

    def task(self) -> Dict[str, Any]:
        if not os.path.isfile(self._path("task.json")):
            raise WorkflowError("TASK_NOT_FOUND", self.task_id)
        return _read(self._path("task.json"))

    def _log(self, actor: str, action: str, detail: Optional[Dict[str, Any]] = None) -> None:
        path = self._path("audit.jsonl")
        previous = "0" * 64
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as handle:
                lines = [line for line in handle if line.strip()]
            if lines:
                previous = json.loads(lines[-1])["entry_hash"]
        entry = {"at": round(time.time(), 3), "actor": actor, "action": action,
                 "detail": detail or {}, "previous_hash": previous}
        entry["entry_hash"] = _digest(entry)
        os.makedirs(self.folder, exist_ok=True)
        with open(path, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")

    def audit(self) -> List[Dict[str, Any]]:
        path = self._path("audit.jsonl")
        if not os.path.isfile(path):
            return []
        with open(path, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

    def audit_intact(self) -> bool:
        previous = "0" * 64
        for entry in self.audit():
            body = {k: v for k, v in entry.items() if k != "entry_hash"}
            if entry["previous_hash"] != previous or _digest(body) != entry["entry_hash"]:
                return False
            previous = entry["entry_hash"]
        return True

    # ---------------------------------------------------------------- 1. assign
    def assign(self, recording: Dict[str, Any], annotator_a: str, annotator_b: str,
               adjudicator: str, layers: Sequence[str], assigned_by: str,
               rights_decision: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        `recording`: {"recording_id", "sha256", "session_id", "fps"}.
        `rights_decision`: the reviewer's recorded decision for this recording, as read from
        the project's rights records by the caller: {"status": "ANNOTATION_AUTHORIZED",
        "record_reference": "...", "reviewer": "..."}. Without it the task is refused.
        """
        if os.path.exists(self.folder):
            raise WorkflowError("TASK_EXISTS", self.task_id)
        people = [annotator_a, annotator_b, adjudicator]
        if not all(p and str(p).strip() for p in people) or len(set(people)) != 3:
            raise WorkflowError("THREE_DIFFERENT_PEOPLE_REQUIRED",
                                "two annotators and an adjudicator who is neither")
        unknown = [layer for layer in layers if layer not in LAYERS]
        if unknown or not layers:
            raise WorkflowError("UNKNOWN_LAYER", ", ".join(unknown) or "no layer")
        digest = str(recording.get("sha256") or "")
        if len(digest) != 64 or not recording.get("recording_id") \
                or not recording.get("session_id"):
            raise WorkflowError("RECORDING_NOT_IDENTIFIED",
                                "recording_id, session_id and a SHA-256 are required")
        decision = rights_decision or {}
        if decision.get("status") != "ANNOTATION_AUTHORIZED" \
                or not decision.get("record_reference") or not decision.get("reviewer"):
            raise WorkflowError("ANNOTATION_NOT_AUTHORIZED",
                                "no recorded rights decision authorises annotation of this "
                                "recording")
        if decision.get("template") or str(decision.get("record_reference")).endswith(
                ".template.json"):
            raise WorkflowError("ANNOTATION_NOT_AUTHORIZED", "a template is not a decision")
        document = {
            "schema": SCHEMA, "task_id": self.task_id, "state": ASSIGNED,
            "recording": {"recording_id": recording["recording_id"], "sha256": digest,
                          "session_id": recording["session_id"],
                          "fps": recording.get("fps")},
            "annotators": [annotator_a, annotator_b], "adjudicator": adjudicator,
            "layers": list(layers), "assigned_by": assigned_by,
            "assigned_at": round(time.time(), 3),
            "rights_decision": {"status": decision["status"],
                                "record_reference": decision["record_reference"],
                                "reviewer": decision["reviewer"]},
            "stroke_taxonomy_version": _read(TAXONOMY_PATH)["taxonomy_version"],
            "data_kind": recording.get("data_kind", "REAL")}
        _write(self._path("task.json"), document)
        self._log(assigned_by, "ASSIGNED", {"annotators": [annotator_a, annotator_b],
                                            "adjudicator": adjudicator})
        return document

    # ---------------------------------------------------------------- 2. annotate
    def _validate(self, layer: str, items: Sequence[Dict[str, Any]]) -> None:
        if layer not in self.task()["layers"]:
            raise WorkflowError("LAYER_NOT_IN_TASK", layer)
        classes = set(stroke_classes())
        for item in items:
            if "key" not in item:
                raise WorkflowError("ITEM_WITHOUT_KEY", layer)
            if layer == "strokes":
                label = item.get("label")
                if label not in classes and label not in (UNKNOWN, UNCERTAIN):
                    raise WorkflowError("LABEL_NOT_IN_TAXONOMY", str(label))
            if layer == "rally_winners" and item.get("winner") in (None, ""):
                raise WorkflowError("WINNER_MUST_BE_STATED_OR_NOT_KNOWN",
                                    "use %s when the outcome is not independently known"
                                    % WINNER_NOT_KNOWN)

    def save(self, annotator: str, layer: str, items: Sequence[Dict[str, Any]]) -> None:
        """Replace this annotator's items for one layer. Refused after submission."""
        path = self._annotation_path(annotator)
        record = _read(path) if os.path.isfile(path) else {
            "schema": SCHEMA, "task_id": self.task_id, "annotator": annotator,
            "state": IN_PROGRESS, "layers": {}, "started_at": round(time.time(), 3)}
        if record["state"] == SUBMITTED:
            raise WorkflowError("ALREADY_SUBMITTED", "a submitted annotation cannot be changed")
        self._validate(layer, items)
        record["layers"][layer] = [dict(item) for item in items]
        _write(path, record)
        self._log(annotator, "SAVED", {"layer": layer, "items": len(items)})

    def own_labels(self, annotator: str) -> Dict[str, Any]:
        path = self._annotation_path(annotator)
        return _read(path) if os.path.isfile(path) else {"layers": {}, "state": ASSIGNED}

    def peer_labels(self, annotator: str) -> Dict[str, Any]:
        """The OTHER annotator's labels. Refused until both have submitted."""
        task = self.task()
        if annotator not in task["annotators"]:
            raise WorkflowError("NOT_AN_ASSIGNED_ANNOTATOR", annotator)
        states = [self.own_labels(a).get("state") for a in task["annotators"]]
        if states != [SUBMITTED, SUBMITTED]:
            self._log(annotator, "PEER_LABELS_REFUSED")
            raise WorkflowError("PEER_LABELS_HIDDEN",
                                "the other annotator's labels are hidden until both submit")
        other = [a for a in task["annotators"] if a != annotator][0]
        return self.own_labels(other)

    # ---------------------------------------------------------------- 3. submit
    def submit(self, annotator: str) -> str:
        path = self._annotation_path(annotator)
        if not os.path.isfile(path):
            raise WorkflowError("NOTHING_TO_SUBMIT", annotator)
        record = _read(path)
        if record["state"] == SUBMITTED:
            raise WorkflowError("ALREADY_SUBMITTED", annotator)
        missing = [layer for layer in self.task()["layers"] if layer not in record["layers"]]
        if missing:
            raise WorkflowError("LAYERS_NOT_ANNOTATED", ", ".join(missing))
        record["state"], record["submitted_at"] = SUBMITTED, round(time.time(), 3)
        record["content_sha256"] = _digest(record["layers"])
        _write(path, record)
        self._log(annotator, "SUBMITTED", {"content_sha256": record["content_sha256"]})
        return record["content_sha256"]

    def _sealed(self) -> List[Dict[str, Any]]:
        records = [self.own_labels(a) for a in self.task()["annotators"]]
        if [r.get("state") for r in records] != [SUBMITTED, SUBMITTED]:
            raise WorkflowError("BOTH_ANNOTATIONS_MUST_BE_SUBMITTED")
        for record in records:
            if _digest(record["layers"]) != record["content_sha256"]:
                raise WorkflowError("SUBMITTED_ANNOTATION_WAS_CHANGED", record["annotator"])
        return records

    # ---------------------------------------------------------------- 4. compare
    def compare(self, actor: str) -> Dict[str, Any]:
        a, b = self._sealed()
        fps = float(self.task()["recording"].get("fps") or 30.0)
        agreement: Dict[str, Any] = {}
        disagreements: List[Dict[str, Any]] = []

        def add(layer, key, kind, value_a, value_b, measure=None):
            disagreements.append({"id": "d%04d" % (len(disagreements) + 1), "layer": layer,
                                  "key": key, "kind": kind, "a": value_a, "b": value_b,
                                  "measure": measure, "status": "OPEN"})

        for layer in self.task()["layers"]:
            ia = {str(i["key"]): i for i in a["layers"][layer]}
            ib = {str(i["key"]): i for i in b["layers"][layer]}
            keys = sorted(set(ia) | set(ib))
            for key in keys:
                if key not in ia or key not in ib:
                    add(layer, key, MISSING_IN_ONE, ia.get(key), ib.get(key))
            shared = [k for k in keys if k in ia and k in ib]
            for key in shared:
                x, y = ia[key], ib[key]
                if UNCERTAIN in (x.get("label"), y.get("label"), x.get("state"),
                                 y.get("state")):
                    add(layer, key, UNCERTAIN_BY_ANNOTATOR, x, y)
                    continue
                if layer in ("player_boxes", "racket_boxes"):
                    overlap = AGREE.iou(x["box"], y["box"])
                    if overlap < BOX_IOU_FLOOR:
                        add(layer, key, GEOMETRY_CONFLICT, x, y, round(overlap, 4))
                elif layer in ("shuttle_points", "court_keypoints", "pose_keypoints"):
                    px, py = x.get("point"), y.get("point")
                    if (px is None) != (py is None):
                        add(layer, key, MISSING_IN_ONE, x, y)
                    elif px is not None:
                        error = ((px[0] - py[0]) ** 2 + (px[1] - py[1]) ** 2) ** 0.5
                        if error > KEYPOINT_TOLERANCE_PX:
                            add(layer, key, GEOMETRY_CONFLICT, x, y, round(error, 2))
                elif layer == "player_identities":
                    if x.get("identity") != y.get("identity"):
                        add(layer, key, IDENTITY_CONFLICT, x, y)
                elif layer == "contacts":
                    gap = abs(float(x["time_seconds"]) - float(y["time_seconds"]))
                    if gap > CONTACT_TOLERANCE_SECONDS:
                        add(layer, key, TIMING_CONFLICT, x, y, round(gap, 3))
                    elif x.get("hitter") != y.get("hitter"):
                        add(layer, key, IDENTITY_CONFLICT, x, y)
                elif layer == "strokes":
                    if x.get("label") != y.get("label"):
                        add(layer, key, LABEL_CONFLICT, x, y)
                elif layer == "rally_boundaries":
                    gap = max(abs(float(x["start_seconds"]) - float(y["start_seconds"])),
                              abs(float(x["end_seconds"]) - float(y["end_seconds"])))
                    if gap > RALLY_TOLERANCE_SECONDS:
                        add(layer, key, TIMING_CONFLICT, x, y, round(gap, 3))
                elif layer == "rally_winners":
                    if x.get("winner") != y.get("winner"):
                        add(layer, key, LABEL_CONFLICT, x, y)
            agreement[layer] = self._agreement(layer, ia, ib, fps)
        report = {"schema": SCHEMA, "task_id": self.task_id, "state": COMPARED,
                  "compared_at": round(time.time(), 3),
                  "inputs": {"a": a["content_sha256"], "b": b["content_sha256"]},
                  "agreement": agreement, "disagreements": disagreements,
                  "open": len(disagreements), "automatic_merges": 0,
                  "tolerances": {"box_iou_floor": BOX_IOU_FLOOR,
                                 "keypoint_px": KEYPOINT_TOLERANCE_PX,
                                 "contact_seconds": CONTACT_TOLERANCE_SECONDS,
                                 "rally_seconds": RALLY_TOLERANCE_SECONDS}}
        _write(self._path("comparison.json"), report)
        self._log(actor, "COMPARED", {"open": len(disagreements)})
        return report

    @staticmethod
    def _agreement(layer, ia, ib, fps) -> Dict[str, Any]:
        if layer in ("player_boxes", "racket_boxes"):
            return AGREE.box_agreement({k: v["box"] for k, v in ia.items()},
                                       {k: v["box"] for k, v in ib.items()})
        if layer in ("shuttle_points", "court_keypoints", "pose_keypoints"):
            pa = {k: tuple(v["point"]) for k, v in ia.items() if v.get("point")}
            pb = {k: tuple(v["point"]) for k, v in ib.items() if v.get("point")}
            # normalised by a 100 px reference, so the 0.1 limit is the 10 px tolerance
            scale = {k: KEYPOINT_TOLERANCE_PX * 10.0 for k in set(pa) | set(pb)}
            return AGREE.keypoint_agreement(pa, pb, scale)
        if layer == "player_identities":
            return AGREE.identity_agreement({k: v.get("identity") for k, v in ia.items()},
                                            {k: v.get("identity") for k, v in ib.items()})
        if layer == "contacts":
            return AGREE.event_timing_agreement(
                sorted(float(v["time_seconds"]) for v in ia.values()),
                sorted(float(v["time_seconds"]) for v in ib.values()),
                CONTACT_TOLERANCE_SECONDS)
        if layer == "strokes":
            return AGREE.label_agreement({k: v.get("label") for k, v in ia.items()},
                                         {k: v.get("label") for k, v in ib.items()})
        if layer == "rally_boundaries":
            return AGREE.rally_boundary_agreement(
                sorted((float(v["start_seconds"]), float(v["end_seconds"]))
                       for v in ia.values()),
                sorted((float(v["start_seconds"]), float(v["end_seconds"]))
                       for v in ib.values()))
        return AGREE.label_agreement({k: str(v.get("winner")) for k, v in ia.items()},
                                     {k: str(v.get("winner")) for k, v in ib.items()})

    # ---------------------------------------------------------------- 5. adjudicate
    def adjudicate(self, actor: str, disagreement_id: str, decision: str, reason: str,
                   value: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        task = self.task()
        if actor != task["adjudicator"]:
            raise WorkflowError("ONLY_THE_ADJUDICATOR_DECIDES",
                                "an annotator cannot adjudicate their own disagreement")
        if decision not in DECISIONS:
            raise WorkflowError("UNKNOWN_DECISION", decision)
        if not str(reason or "").strip():
            raise WorkflowError("REASON_REQUIRED", "every decision records why")
        if not os.path.isfile(self._path("comparison.json")):
            raise WorkflowError("NOT_COMPARED")
        report = _read(self._path("comparison.json"))
        item = next((d for d in report["disagreements"] if d["id"] == disagreement_id), None)
        if item is None:
            raise WorkflowError("UNKNOWN_DISAGREEMENT", disagreement_id)
        if item["status"] != "OPEN":
            raise WorkflowError("ALREADY_DECIDED", disagreement_id)
        if decision == "REPLACE":
            if not value:
                raise WorkflowError("REPLACEMENT_VALUE_REQUIRED")
            self._validate(item["layer"], [dict(value, key=item["key"])])
        if decision == "ACCEPT_A" and item["a"] is None or \
                decision == "ACCEPT_B" and item["b"] is None:
            raise WorkflowError("NOTHING_TO_ACCEPT", "that annotator recorded no item here")
        item.update(status="DECIDED", decision=decision, reason=reason.strip(),
                    decided_by=actor, decided_at=round(time.time(), 3),
                    value=dict(value, key=item["key"]) if decision == "REPLACE" else None)
        report["open"] = sum(1 for d in report["disagreements"] if d["status"] == "OPEN")
        if report["open"] == 0:
            report["state"] = ADJUDICATED
        _write(self._path("comparison.json"), report)
        self._log(actor, "ADJUDICATED", {"id": disagreement_id, "decision": decision})
        return item

    # ---------------------------------------------------------------- 6. finalise
    def finalise(self, actor: str, version: str) -> Dict[str, Any]:
        task = self.task()
        if actor != task["adjudicator"]:
            raise WorkflowError("ONLY_THE_ADJUDICATOR_DECIDES")
        if os.path.isfile(self._path("ground_truth.json")):
            raise WorkflowError("ALREADY_FINAL", "issue a new task for a new version")
        a, b = self._sealed()
        if not os.path.isfile(self._path("comparison.json")):
            raise WorkflowError("NOT_COMPARED")
        report = _read(self._path("comparison.json"))
        if report["inputs"] != {"a": a["content_sha256"], "b": b["content_sha256"]}:
            raise WorkflowError("COMPARISON_IS_STALE")
        if report["open"]:
            raise WorkflowError("UNRESOLVED_DISAGREEMENTS", str(report["open"]))
        decided = {(d["layer"], d["key"]): d for d in report["disagreements"]}
        layers: Dict[str, List[Dict[str, Any]]] = {}
        undetermined = 0
        for layer in task["layers"]:
            ia = {str(i["key"]): i for i in a["layers"][layer]}
            ib = {str(i["key"]): i for i in b["layers"][layer]}
            rows = []
            for key in sorted(set(ia) | set(ib)):
                decision = decided.get((layer, key))
                if decision is None:
                    # both annotators recorded it and it was within tolerance: A's record is
                    # kept as written, marked as agreed. Nothing is averaged.
                    rows.append(dict(ia[key], source="AGREED"))
                    continue
                choice = decision["decision"]
                if choice == "ACCEPT_A":
                    rows.append(dict(decision["a"], source="ADJUDICATED_A"))
                elif choice == "ACCEPT_B":
                    rows.append(dict(decision["b"], source="ADJUDICATED_B"))
                elif choice == "REPLACE":
                    rows.append(dict(decision["value"], source="ADJUDICATED_REPLACED"))
                elif choice == "CANNOT_BE_DETERMINED":
                    rows.append({"key": key, "state": "UNDETERMINED",
                                 "source": "ADJUDICATED_UNDETERMINED"})
                    undetermined += 1
                # REMOVE: the item is left out
            layers[layer] = rows
        truth = {
            "schema": SCHEMA, "task_id": self.task_id, "state": FINAL,
            "ground_truth_version": version, "finalised_by": actor,
            "finalised_at": round(time.time(), 3), "layers": layers,
            "undetermined_items": undetermined,
            "provenance": {
                "recording": task["recording"], "annotators": task["annotators"],
                "adjudicator": task["adjudicator"], "independent": True,
                "annotation_sha256": {"a": a["content_sha256"], "b": b["content_sha256"]},
                "comparison_sha256": _digest(report),
                "agreement": report["agreement"],
                "disagreements": len(report["disagreements"]), "automatic_merges": 0,
                "stroke_taxonomy_version": task["stroke_taxonomy_version"],
                "rights_decision": task["rights_decision"],
                "data_kind": task["data_kind"]}}
        truth["content_sha256"] = _digest(truth["layers"])
        _write(self._path("ground_truth.json"), truth)
        self._log(actor, "FINALISED", {"version": version,
                                       "content_sha256": truth["content_sha256"]})
        return truth

    # ---------------------------------------------------------------- for the dataset gates
    def annotation_block(self) -> Dict[str, Any]:
        """The `annotation` block evaluation/data_readiness/readiness_gates.evaluate reads."""
        task = self.task()
        report = _read(self._path("comparison.json")) \
            if os.path.isfile(self._path("comparison.json")) else None
        truth = _read(self._path("ground_truth.json")) \
            if os.path.isfile(self._path("ground_truth.json")) else None
        flat = {}
        for layer, measured in ((report or {}).get("agreement") or {}).items():
            name = {"strokes": "label_agreement", "contacts": "event_timing",
                    "player_boxes": "box_iou", "player_identities": "identity_agreement",
                    "rally_boundaries": "rally_boundary"}.get(layer)
            if name:
                flat[name] = measured.get("agreement_rate")
        return {"annotators": task["annotators"], "independent": True,
                "adjudicator": task["adjudicator"],
                "open_disagreements": report["open"] if report else None,
                "ground_truth_version": truth["ground_truth_version"] if truth else None,
                "agreement": flat}
