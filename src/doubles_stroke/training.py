"""
Training the doubles stroke classifier: the gate first, then the fit (`doubles_stroke_training/1`).

    python -X utf8 scripts/doubles_stroke_train.py --export <folder>            the gate's answer
    python -X utf8 scripts/doubles_stroke_train.py --export <folder> --train    trains if it passes

Both are refused today, exit 3.

THE GATE (`training_gate`) can only refuse. Each check is PASS or BLOCKED and any BLOCKED stops the
run before one feature, label or video is read:

    project_readiness   scripts/four_player_training_readiness.py --check says the prerequisites
                        are met (today: TRAINING_BLOCKED, exit 3)
    taxonomy_approved   config/doubles_stroke_taxonomy.json exists with status APPROVED. A draft or
                        a mapping file is not an approval
    owner_authorisation config/doubles_stroke_training_authorisation.json names this export's
                        dataset sha256 and who authorised it
    examples            the export holds events that survive dataset.screen_record
    video_rights        every video passes the project's rights gate for the use of its partition:
                        `training` on TRAIN and DEV, `evaluation` on HELDOUT
    split               at least three independent match groups, no leak (dataset.verify_split)
    perception          every video has stored perception records

THE ARRAYS (`build_arrays`), once the gate has passed
    For each example, the 31 x 122 window (`doubles_stroke_features/1`) of the ANNOTATED hitter's
    track and where the other three players stand, built by the same function inference uses
    (src/doubles_stroke/features.build), from stored perception records only. No video is opened.
    An event with no usable window, including one below the declared minimum of pose or shuttle
    evidence, is left out and counted by reason, and the partner's window never stands in. Every
    one of the four players' strokes is an example of its own. A partition left empty, or a class
    with no TRAIN example, refuses the run: no weights.

THE FIT
    src/stroke/train.train_one: the project's existing loop with the TCN backbone, class-weighted
    focal loss, and early stopping on DEV macro-F1. HELDOUT is read once, after selection, and is
    reported overall and by match, by annotated player and by camera view.

WHAT A RUN LEAVES, in a NEW folder under outputs/doubles_stroke/runs/
    checkpoint.pt      tensors and plain values only, loadable with weights_only=True: the classes,
                       the feature schema and the network's real window and width
    run.json           model config, taxonomy labels, dataset manifest (per class, per match, per
                       player), window-build counts, minimum-evidence rule, metrics, checkpoint sha256
A run never approves itself: inference needs the owner's config/doubles_stroke_model.json.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence

from src.doubles_stroke import dataset as DS

VERSION = "doubles_stroke_training/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TAXONOMY_PATH = os.path.join(ROOT, "config", "doubles_stroke_taxonomy.json")
AUTHORISATION_PATH = os.path.join(ROOT, "config", "doubles_stroke_training_authorisation.json")
RUNS_DIR = os.path.join(ROOT, "outputs", "doubles_stroke", "runs")
READY = "READY_FOR_TRAINING"
REFUSED = "REFUSED"
PASS, BLOCKED = "PASS", "BLOCKED"
USE_FOR = {"TRAIN": "training", "DEV": "training", "HELDOUT": "evaluation"}
MODEL = {"arch": "tcn", "window": 31, "n_features": 122, "window_mode": "offline", "hidden": 96,
         "dropout": 0.3, "feature_schema": "doubles_stroke_features/1"}
HELDOUT_GROUPS = ("match_id", "player", "camera_view")


def _check(name: str, ok: bool, reason: Optional[str] = None, **detail) -> Dict[str, Any]:
    return {"check": name, "status": PASS if ok else BLOCKED, "reason": None if ok else reason,
            **detail}


def project_readiness() -> Dict[str, Any]:
    """The project's own four-player readiness decision, through its command line."""
    script = os.path.join(ROOT, "scripts", "four_player_training_readiness.py")
    p = subprocess.run([sys.executable, "-X", "utf8", script, "--check"], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONUTF8="1"), timeout=900)
    return _check("project_readiness", p.returncode == 0,
                  "THE_PROJECT_READINESS_CHECK_REFUSES:exit_%d" % p.returncode)


def _load(path: str) -> Optional[Dict[str, Any]]:
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    return doc if isinstance(doc, dict) else None


def approved_taxonomy(path: Optional[str] = None) -> Dict[str, Any]:
    doc = _load(path or TAXONOMY_PATH)
    if doc is None:
        return _check("taxonomy_approved", False, "NO_APPROVED_DOUBLES_TAXONOMY")
    ok = doc.get("status") == "APPROVED" and bool(doc.get("owner_approval_reference")) \
        and isinstance(doc.get("labels"), list) and len(doc["labels"]) >= 2
    return _check("taxonomy_approved", ok, "TAXONOMY_IS_NOT_APPROVED",
                  labels=list(doc.get("labels") or []) if ok else None)


def video_rights(examples: Sequence[Dict[str, Any]], split: Dict[str, str],
                 check_video: Optional[Callable[[str, str], bool]] = None) -> Dict[str, Any]:
    """Each video, for the use its partition needs, through the project's rights gate."""
    needs = sorted({(str(r["video_sha256"]), USE_FOR[split[str(r["event_id"])]]) for r in examples})
    decide = check_video or _gate_decides
    refused = [{"sha256_prefix": sha[:12], "use": use} for sha, use in needs
               if not decide(sha, use)]
    return _check("video_rights", not refused, "VIDEO_NOT_CLEARED_FOR_ITS_PARTITION",
                  refused=refused)


def _gate_decides(sha: str, use: str) -> bool:
    """The records' answer alone. This module never opens the video."""
    from streamlit_app.services import video_eligibility_service as VE
    return VE.records_clear(sha, use)


def training_gate(export_dir: Optional[str], *, taxonomy_path: Optional[str] = None,
                  authorisation_path: Optional[str] = None,
                  readiness: Optional[Callable[[], Dict[str, Any]]] = None,
                  check_video: Optional[Callable[[str, str], bool]] = None,
                  has_perception: Optional[Callable[[str], bool]] = None) -> Dict[str, Any]:
    """Every check that can be made. Nothing is trained and no video is opened here."""
    checks: List[Dict[str, Any]] = [(readiness or project_readiness)()]
    tax = approved_taxonomy(taxonomy_path)
    checks.append(tax)
    examples: List[Dict[str, Any]] = []
    quarantined: Dict[str, int] = {}
    split: Dict[str, str] = {}
    data: Optional[Dict[str, Any]] = None
    if not export_dir or not os.path.isdir(export_dir):
        checks.append(_check("examples", False, "NO_ANNOTATION_EXPORT"))
    elif tax["status"] != PASS:
        checks.append(_check("examples", False, "NEEDS_AN_APPROVED_TAXONOMY_FIRST"))
    else:
        try:
            _, records = DS.load_export(export_dir)
        except (OSError, ValueError, KeyError) as exc:
            checks.append(_check("examples", False, "EXPORT_UNREADABLE:%s" % type(exc).__name__))
        else:
            examples, quarantined = DS.screen(records, tax["labels"])
            checks.append(_check("examples", bool(examples), "NO_EXAMPLE_SURVIVES_SCREENING",
                                 examples=len(examples), quarantined=quarantined))
    if examples:
        try:
            split = DS.split_by_match(examples)
        except DS.SplitRefused as exc:
            checks.append(_check("split", False, "SPLIT_REFUSED: %s" % exc))
        else:
            leaks = DS.verify_split(examples, split)
            checks.append(_check("split", not leaks, ",".join(leaks)))
    if split:
        data = DS.manifest(examples, split, tax["labels"])
        checks.append(video_rights(examples, split, check_video))
        look = has_perception or (lambda sha: DS.perception_for(sha) is not None)
        missing = sorted({str(r["video_sha256"])[:12] for r in examples
                          if not look(str(r["video_sha256"]))})
        checks.append(_check("perception", not missing, "NO_PERCEPTION_RECORDS_FOR_VIDEO",
                             missing=missing))
    auth = _load(authorisation_path or AUTHORISATION_PATH)
    if auth is None:
        checks.append(_check("owner_authorisation", False, "NO_OWNER_AUTHORISATION_RECORD"))
    else:
        named = auth.get("dataset_sha256")
        checks.append(_check("owner_authorisation",
                             bool(auth.get("authorised_by")) and data is not None
                             and named == data["dataset_sha256"],
                             "AUTHORISATION_DOES_NOT_NAME_THIS_DATASET"))
    failing = [c["reason"] for c in checks if c["status"] != PASS]
    return {"version": VERSION, "verdict": READY if not failing else REFUSED, "failing": failing,
            "checks": checks, "examples": examples, "split": split, "dataset": data,
            "quarantined": quarantined, "labels": tax.get("labels")}


class ArraysRefused(ValueError):
    """The gate passed but the windows built from it cannot support a fit."""


ARRAY_KEYS = {"TRAIN": ("X_train", "y_train"), "DEV": ("X_val", "y_val"),
              "HELDOUT": ("X_test", "y_test")}


def _context(found):
    """The shared layers' context over stored records. The file is withheld, so nothing can open it
    and frame times are the records' own."""
    from src.contact_events import production_layers as PL
    from streamlit_app.services import video_eligibility_service as VE
    return PL.Context(found[1], VE.without_video(found[0]), {})


def event_window(ctx, event: Dict[str, Any]) -> Dict[str, Any]:
    """One example's features, or the reason it has none: the inference window, unchanged."""
    from src.doubles_stroke import features as DF
    from src.doubles_stroke import inference as DI
    frame, track = int(event["contact_frame"]), int(event["hitter_track_id_at_contact"])
    court = ctx.court_for(ctx.run_for(frame))
    if court is None:
        return {"features": None, "reason": DI.S_NO_COURT}
    wh = (ctx.frame_geometry or {}).get("frame_wh")
    if not wh:
        return {"features": None, "reason": DI.S_NO_FRAME_SIZE}
    side = DI.side_at_contact(ctx, court, frame, track)
    if side is None:
        return {"features": None, "reason": DF.R_NO_HITTER_ROW}
    built = DF.build(ctx, court, wh, frame, track, side)
    return {"features": built["features"], "reason": built["reason"]}


def _tags(event: Dict[str, Any]) -> Dict[str, Any]:
    """What a HELDOUT row is grouped by: its match, its annotated player, its camera view."""
    return {"event_id": str(event["event_id"]), "match_id": str(event["match_id"]),
            "player": event.get("hitter") or "NOT_RECORDED",
            "camera_view": event.get("camera_view") or "NOT_RECORDED"}


def build_arrays(gate: Dict[str, Any], perception: Optional[Callable[[str], Any]] = None
                 ) -> Dict[str, Any]:
    """The fit's arrays, by partition, from the gate's examples. Refuses rather than fit on less."""
    import numpy as np
    look = perception or DS.perception_for
    index = {c: i for i, c in enumerate(gate["labels"])}
    rows: Dict[str, List[Any]] = {p: [] for p in DS.PARTITIONS}
    refused: Dict[str, int] = {}
    contexts: Dict[str, Any] = {}
    for event in sorted(gate["examples"], key=lambda e: str(e["event_id"])):
        sha = str(event["video_sha256"])
        if sha not in contexts:
            found = look(sha)
            contexts[sha] = None if found is None else _context(found)
        made = {"features": None, "reason": "NO_PERCEPTION_RECORDS_FOR_VIDEO"} \
            if contexts[sha] is None else event_window(contexts[sha], event)
        if made["features"] is None:
            refused[made["reason"]] = refused.get(made["reason"], 0) + 1
        else:
            rows[gate["split"][str(event["event_id"])]].append(
                (made["features"], index[event["stroke_label"]], _tags(event)))
    report = {"built": {p: len(v) for p, v in rows.items()}, "left_out": dict(sorted(refused.items())),
              "train_per_class": {c: sum(1 for r in rows["TRAIN"] if r[1] == i)
                                  for c, i in index.items()},
              "per_partition_per_player": {p: _count(r[2]["player"] for r in v)
                                           for p, v in rows.items()},
              "per_partition_per_match": {p: _count(r[2]["match_id"] for r in v)
                                          for p, v in rows.items()}}
    problems = ["PARTITION_HAS_NO_WINDOW:%s" % p for p in DS.PARTITIONS if not rows[p]]
    problems += ["CLASS_HAS_NO_TRAINING_WINDOW:%s" % c
                 for c, n in report["train_per_class"].items() if not n]
    if problems:
        raise ArraysRefused(", ".join(problems))
    data: Dict[str, Any] = {"build": report, "heldout_tags": [r[2] for r in rows["HELDOUT"]]}
    for p, (x, y) in ARRAY_KEYS.items():
        data[x] = np.stack([r[0] for r in rows[p]]).astype("float32")
        data[y] = np.array([r[1] for r in rows[p]], dtype="int64")
    return data


def _count(values) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for v in values:
        out[str(v)] = out.get(str(v), 0) + 1
    return dict(sorted(out.items()))


class _Taxonomy:
    """What train_one needs to know about the classes."""

    def __init__(self, labels: Sequence[str]):
        self.labels = list(labels)
        self.dataset = "doubles_first_party"

    def __len__(self) -> int:
        return len(self.labels)

    def label(self, i: int) -> str:
        return self.labels[i]


def fit(data: Dict[str, Any], labels: Sequence[str], *, epochs: int = 60, batch_size: int = 32,
        device: str = "cpu", verbose: bool = False) -> Dict[str, Any]:
    """The project's own loop over arrays already built. Selection reads DEV, never HELDOUT."""
    import torch
    from src.stroke import train as T
    return T.train_one(MODEL["arch"], data, _Taxonomy(labels), MODEL["window_mode"],
                       torch.device(device), epochs=epochs, batch_size=batch_size,
                       hidden=MODEL["hidden"], dropout=MODEL["dropout"], verbose=verbose)


def save_run(trained: Dict[str, Any], gate: Dict[str, Any], metrics: Dict[str, Any],
             runs_dir: Optional[str] = None, run_id: Optional[str] = None,
             window_build: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """A NEW folder: the checkpoint and everything needed to judge it. An existing one is refused."""
    import torch
    from src.doubles_stroke import features as DF
    run_id = run_id or "run_" + datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
    folder = os.path.join(runs_dir or RUNS_DIR, run_id)
    os.makedirs(folder, exist_ok=False)
    path = os.path.join(folder, "checkpoint.pt")
    net = trained["model"]
    # the network's own shape, never the constant: a model fitted on other arrays says so
    model = {**MODEL, "window": int(net.window), "n_features": int(net.n_features)}
    state = {k: v.detach().cpu() for k, v in net.state_dict().items()}
    torch.save({**model, "state_dict": state, "classes": list(gate["labels"])}, path)
    with open(path, "rb") as fh:
        sha = hashlib.sha256(fh.read()).hexdigest()
    record = {"version": VERSION, "run_id": run_id, "model": model,
              "checkpoint": {"file": "checkpoint.pt", "sha256": sha, "format":
                             "torch.save of tensors and plain values (weights_only=True)"},
              "taxonomy_labels": list(gate["labels"]), "min_evidence": dict(DF.MIN_EVIDENCE),
              "dataset": gate["dataset"], "label_mapping": {c: c for c in gate["labels"]},
              "quarantined": gate["quarantined"], "window_build": window_build,
              "gate": gate["checks"], "metrics": metrics,
              "best_epoch": trained.get("best_epoch"), "parameters": trained.get("parameters"),
              "status": "TRAINED_NOT_APPROVED"}
    with open(os.path.join(folder, "run.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(record, fh, indent=1, default=str)
    return {"folder": folder, "sha256": sha, "record": record}


def run(export_dir: Optional[str], arrays: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]]
        = None, *, epochs: int = 60, device: str = "cpu", runs_dir: Optional[str] = None,
        **gate_kw) -> Dict[str, Any]:
    """Gate, then arrays, then fit, then save. A refusal has read no feature, label or video."""
    gate = training_gate(export_dir, **gate_kw)
    if gate["verdict"] != READY:
        return {"version": VERSION, "trained": False, "refused": True,
                "failing": gate["failing"], "checks": gate["checks"],
                "note": "refused before any data was loaded; no weights were created"}
    from src.eval import trajectory_scoring as TS
    try:
        data = (arrays or build_arrays)(gate)
    except ArraysRefused as exc:
        return {"version": VERSION, "trained": False, "refused": True, "failing": [str(exc)],
                "checks": gate["checks"], "note": "refused after the gate; no weights were created"}
    trained = fit(data, gate["labels"], epochs=epochs, device=device)
    held = _heldout_rows(trained["model"], data, gate["labels"])
    labels = gate["labels"]
    metrics = {"validation": trained["validation"],
               "heldout": TS.report(
                   TS.EVIDENCE_REAL, stroke=TS.stroke_metrics(held, labels),
                   by_group=TS.grouped(held, HELDOUT_GROUPS,
                                       lambda r: TS.stroke_metrics(r, labels)),
                   note="stroke given the ANNOTATED hitter; hitter attribution is scored by "
                        "scripts/doubles_evaluation.py on the same matches")}
    saved = save_run(trained, gate, metrics, runs_dir=runs_dir, window_build=data.get("build"))
    return {"version": VERSION, "trained": True, "refused": False, **saved}


def _heldout_rows(net, data: Dict[str, Any], labels: Sequence[str]) -> List[Dict[str, Any]]:
    """HELDOUT, read once, after the model is chosen."""
    import torch
    net.eval()
    with torch.no_grad():
        pred = net(torch.as_tensor(data["X_test"], dtype=torch.float32)).argmax(1).tolist()
    tags = data.get("heldout_tags") or [{} for _ in pred]
    return [{"truth": labels[int(t)], "pred": labels[int(p)], **tag}
            for t, p, tag in zip(data["y_test"], pred, tags)]
