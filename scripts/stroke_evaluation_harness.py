"""
Nine-class stroke evaluation: freeze the protocol, record the baseline's own stored numbers,
and the independent run - which REFUSES until its prerequisites are recorded.

    python scripts/stroke_evaluation_harness.py freeze     # write the protocol once; refuse change
    python scripts/stroke_evaluation_harness.py baseline   # the served model's RECORDED
                                                           # validation numbers (development)
    python scripts/stroke_evaluation_harness.py final      # exit 2 until: readiness READY, a
                                                           # frozen evaluation manifest, and the
                                                           # owner's authorisation
Outputs: outputs/stroke_classification/{evaluation_protocol,baseline_recorded}.json
Nothing here trains, calibrates, chooses a threshold or reads a consumed final-test unit.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "outputs", "stroke_classification")
PROTOCOL = os.path.join(OUT, "evaluation_protocol.json")
MANIFEST = os.path.join(OUT, "evaluation_manifest.json")
# Authorisation to consume the held-out set ONCE: a governed approval (hash-chained, by a
# STROKE_REQUIREMENTS_APPROVE holder) of the exact evaluation manifest. Until 2026-10-12 this was
# a plain JSON file with `approved_by` / `approved_at`, which anyone could write.
AUTH = os.path.join(ROOT, "config", "stroke_evaluation_authorisation.approvals.jsonl")
SERVED = os.path.join(ROOT, "outputs", "stroke_models", "BFMD_offline_tcn.pt")


def cmd_freeze() -> int:
    from src.stroke_temporal import evaluation as EV
    doc = EV.protocol()
    if os.path.exists(PROTOCOL):
        old = json.load(open(PROTOCOL, encoding="utf-8"))
        if old["protocol_sha256"] != doc["protocol_sha256"]:
            print("refused: a different protocol is already frozen (%s)"
                  % old["protocol_sha256"][:16])
            return 2
        print("protocol already frozen:", old["protocol_sha256"][:16])
        return 0
    doc["frozen_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    os.makedirs(OUT, exist_ok=True)
    with open(PROTOCOL, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print("frozen:", doc["protocol_sha256"][:16])
    return 0


def cmd_baseline() -> int:
    """The served checkpoint's OWN recorded validation (BFMD, 12-class space, development). Read
    with weights_only=True; nothing is re-run."""
    import hashlib
    import torch
    from src.stroke_temporal import evaluation as EV
    payload = torch.load(SERVED, map_location="cpu", weights_only=True)
    val = payload.get("validation") or {}
    tax = payload.get("taxonomy") or {}
    entries = (tax.get("labels") or tax.get("classes") or []) if isinstance(tax, dict) else tax
    idx = {t["class_index"]: t["source_label"] for t in entries if isinstance(t, dict)}
    per = {idx.get(p.get("class_index")): {k: p.get(k) for k in (
        "support", "precision", "recall", "f1")} for p in val.get("per_class") or []}
    doc = {"kind": "RECORDED_AT_TRAINING_TIME - development, BFMD validation split, 12-class "
                   "space; not independent, not nine-class, never a release metric",
           "checkpoint_sha256": hashlib.sha256(open(SERVED, "rb").read()).hexdigest()[:16],
           "selected_on": payload.get("selected_on"),
           "test_read_during_training": payload.get("test_read_during_training"),
           "validation_samples": val.get("samples"),
           "accuracy_12_class": val.get("accuracy"), "macro_f1_12_class": val.get("macro_f1"),
           "shared_name_classes": {c: per.get(c) for c in EV.BASELINE_SAME_NAME},
           "cannot_emit": ["high_serve", "low_serve"],
           "outside_taxonomy_classes": sorted(c for c in per if c not in EV.BASELINE_SAME_NAME)}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "baseline_recorded.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(doc, fh, indent=1, default=str)
    print(json.dumps(doc, indent=1, default=str))
    return 0


# The acceptance criteria count only once FROZEN with the data minimums, before any held-out
# label (src/stroke_temporal/heldout_freeze.py). FREEZE_PATHS overrides the freeze's paths
# (tests use temporary folders).
CRITERIA = os.path.join(ROOT, "config", "stroke_acceptance_criteria.proposed.json")
FREEZE_PATHS = None


def _freeze_paths() -> dict:
    from src.stroke_temporal import heldout_freeze as HF
    return {**HF.PATHS, "acceptance_criteria": CRITERIA, **(FREEZE_PATHS or {})}


def _freeze_and_auth():
    """(freeze status, authorisation status) - both governed approval records."""
    import hashlib
    from src.stroke_temporal import governance as GV
    from src.stroke_temporal import heldout_freeze as HF
    fp = _freeze_paths()
    gov = GV.Governance(fp["reviewers"], fp["ledger"])
    fst = HF.status(fp, gov)
    try:
        raw = open(MANIFEST, "rb").read()
        version = json.loads(raw.decode("utf-8")).get("manifest_version")
    except (OSError, ValueError):
        return fst, {"status": "NOT_APPROVED", "reasons": ["NO_EVALUATION_MANIFEST"]}
    ast = GV.ApprovalLog(AUTH, GV.REQUIREMENTS_APPROVE, gov).status(
        version, hashlib.sha256(raw).hexdigest())
    return fst, ast


def _sha_file(path):
    import hashlib
    if not path or not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def provenance() -> dict:
    """Every hash a final result must carry: method, feature contract, checkpoint, dataset."""
    import hashlib
    from src.stroke import feature_builder as FB
    from src.stroke_temporal import runtime_config as RC
    proto = json.load(open(PROTOCOL, encoding="utf-8")) if os.path.exists(PROTOCOL) else {}
    cfg = RC.load(RC.DEFAULT_PATH)
    ck = RC.checkpoint_path(cfg) if cfg.values.get("checkpoint") else None
    return {"evaluation_method_sha256": proto.get("protocol_sha256"),
            "feature_contract": {"schema_version": FB.SCHEMA_VERSION,
                                 "feature_names_sha256": hashlib.sha256(
                                     json.dumps(list(FB.FEATURE_NAMES)).encode()).hexdigest(),
                                 "window_frames": 31, "features_per_frame": FB.FEATURE_COUNT},
            "class_mapping_sha256": proto.get("class_mapping_sha256"),
            "checkpoint_sha256": _sha_file(ck),
            "evaluation_manifest_sha256": _sha_file(MANIFEST),
            "acceptance_criteria_sha256": _sha_file(CRITERIA),
            "heldout_freeze_entry_sha256": _freeze_and_auth()[0].get("entry_sha256"),
            "authorisation_log_sha256": _sha_file(AUTH)}


def cmd_final() -> int:
    """Refuses unless EVERY mandatory requirement is evidenced; lists every missing one."""
    reasons = []
    if not os.path.exists(PROTOCOL):
        reasons.append("NO_FROZEN_PROTOCOL")
    from src.stroke_temporal import inference as INF
    from src.stroke_temporal import runtime_config as RC
    cfg = RC.load(RC.DEFAULT_PATH)
    ck = RC.checkpoint_path(cfg) if cfg.values.get("checkpoint") else None
    if not ck:
        reasons.append("NO_CANDIDATE_NINE_CLASS_CHECKPOINT")
    else:
        try:
            INF.StrokeInference(ck)
        except (INF.CheckpointRefused, ValueError) as exc:
            reasons.append("CANDIDATE_CHECKPOINT_REFUSED:%s" % str(exc)[:80])
    if not os.path.exists(MANIFEST):
        reasons.append("NO_FROZEN_NINE_CLASS_EVALUATION_MANIFEST")
        reasons.append("NO_AUTHORISED_EVALUATION_DATA")
        reasons.append("NO_GROUND_TRUTH_LABELS")
    else:
        from src.stroke_temporal import data_readiness as DR
        man = json.load(open(MANIFEST, encoding="utf-8"))
        cands = [dict(c, intended_uses=["evaluation"]) for c in man.get("candidates") or []]
        if DR.validate_set(cands)["status"] != "READY":
            reasons.append("EVALUATION_DATA_NOT_AUTHORISED (scripts/stroke_data_readiness.py)")
        if any(c.get("partition") != "HELDOUT" for c in cands) or not cands:
            reasons.append("EVALUATION_MANIFEST_NOT_ALL_HELDOUT")
        if not man.get("ground_truth_store_sha256"):
            reasons.append("NO_GROUND_TRUTH_LABELS")
    fst, ast = _freeze_and_auth()
    # strict validation of the criteria themselves, frozen or not: an owner value unset,
    # malformed or out of range, a missing definition, or a contradiction with the minimums
    from src.stroke_temporal import acceptance_criteria as ACR
    try:
        with open(_freeze_paths()["requirements"], encoding="utf-8") as fh:
            policy = json.load(fh)
    except (OSError, ValueError):
        policy = None
    problems = ACR.validate(ACR.load(CRITERIA), policy)
    if problems:
        reasons.append("ACCEPTANCE_CRITERIA_INVALID:%s" % ",".join(problems))
    if fst["status"] != "APPROVED":
        reasons.append("NO_APPROVED_ACCEPTANCE_CRITERIA")
        reasons.append("NO_HELDOUT_FREEZE:%s" % ",".join(fst.get("reasons") or [fst["status"]]))
    elif os.path.exists(MANIFEST):
        from src.stroke_temporal import annotation_store as AS
        from src.stroke_temporal import heldout_freeze as HF
        man = json.load(open(MANIFEST, encoding="utf-8"))
        store_path = man.get("annotation_store")
        if store_path and os.path.exists(store_path):
            store = AS.Store(store_path, sandbox=bool(man.get("sandbox")))
            if HF.labels_before_freeze(store, man.get("candidates") or [],
                                       fst.get("approved_at")):
                reasons.append("HELDOUT_LABELLED_BEFORE_FREEZE")
    if ast["status"] != "APPROVED":
        reasons.append("NO_OWNER_AUTHORISATION_TO_CONSUME_THE_HELD_OUT_SET")
    if reasons:
        print(json.dumps({"status": "BLOCKED", "reasons": reasons,
                          "provenance": provenance()}, indent=1))
        return 2
    raise SystemExit("the held-out run is wired only when a frozen dataset exists")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "final"
    return {"freeze": cmd_freeze, "baseline": cmd_baseline, "final": cmd_final}[cmd]()


if __name__ == "__main__":
    raise SystemExit(main())
