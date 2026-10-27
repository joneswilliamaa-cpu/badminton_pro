"""
Training and evaluation readiness diagnostic for the nine-class stroke model. READ-ONLY except
for the one report it writes; it never trains, never evaluates and never edits a configuration.

    python scripts/stroke_readiness_diagnostic.py [--write]
        -> outputs/stroke_classification/readiness_diagnostic.json (with --write)

It answers, from the files:
    1  what the LIVE training config points at, and whether that data may be used
    2  what the PROPOSED config would point at, and whether it exists
    3  what the pre-training gate says if the proposal were applied (evaluated on a temporary
       copy - the live config is not touched)
    4  that guarded training refuses before loading anything (no weights)
    5  that the held-out evaluation refuses, and why
    6  the exact evidence still missing
No player name, local path or e-mail is written: match names are counted, never listed.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)
OUT = os.path.join(ROOT, "outputs", "stroke_classification", "readiness_diagnostic.json")
NINE = ["smash", "drop", "clear", "drive", "lift", "net_shot", "high_serve", "flick_serve",
        "low_serve"]


def legacy_split() -> dict:
    import yaml
    with open(os.path.join(ROOT, "config", "stroke_training.production.yaml"),
              encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    rel = (cfg.get("data") or {}).get("split_manifest")
    path = os.path.join(ROOT, rel) if rel else None
    out = {"live_config_points_at": rel, "exists": bool(path and os.path.exists(path))}
    if not out["exists"]:
        return out
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    cc = d.get("class_coverage") or {}
    out.update({
        "split_version": d.get("split_version"),
        "source": "BFMD singles hit annotations (" + str(d.get("source_identity", ""))[:40]
                  + "...)",
        "matches_per_split": {k: len(v.get("matches") or []) for k, v in
                              (d.get("per_split") or {}).items()},
        "class_counts_train_val_test": {c: (None if c not in cc else
                                            [cc[c].get("train_count"), cc[c].get("val_count"),
                                             cc[c].get("test_count")]) for c in NINE},
        "classes_with_zero_examples": [c for c in NINE if c not in cc or not any(
            cc[c].get(k) for k in ("train_count", "val_count", "test_count"))],
        "usable_for_nine_class_production_training": False,
        "why_not": ["BFMD footage is BWF broadcast material: research-only and LICENSE_BLOCKED "
                    "for production (reports/bfmd_rights_assessment.md; the per-video data "
                    "gate FAILs every BFMD video for training)",
                    "high_serve and low_serve have no example in any split",
                    "no two-pass, blind, adjudicated labelling and no approved contract "
                    "produced these labels"]})
    return out


def proposed_config() -> dict:
    import yaml
    from src.stroke_temporal import training_gate as TG
    prop = os.path.join(ROOT, "outputs", "stroke_classification", "proposals",
                        "stroke_training.production.proposed.yaml")
    with open(prop, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    rel = (cfg.get("data") or {}).get("split_manifest")
    target = os.path.join(ROOT, rel) if rel else None
    out = {"proposal": os.path.relpath(prop, ROOT).replace("\\", "/"),
           "points_at": rel, "target_exists": bool(target and os.path.exists(target)),
           "applied_to_the_live_config": False}
    # evaluate the gate against a TEMPORARY copy of the proposal (the live config is untouched)
    with tempfile.TemporaryDirectory() as d:
        tmp = os.path.join(d, "proposed.yaml")
        shutil.copyfile(prop, tmp)
        rep = TG.evaluate({"training_config": tmp})
    st = {c["check"]: c for c in rep["checks"]}
    out["gate_if_applied"] = {"verdict": rep["verdict"],
                              "training_config": st["training_config"]["status"],
                              "dataset_manifest": st["dataset_manifest"].get("reason"),
                              "still_failing": rep["failing"]}
    return out


def legacy_freeze() -> dict:
    """The legacy dataset freeze: is it current, what moved, and which sessions changed
    partition. Regenerates the split HERE, never inside the training service."""
    import glob
    from streamlit_app.services import pipeline_service as PS
    from streamlit_app.services import stroke_model_training_service as MT
    from streamlit_app.services import stroke_training_set_service as TS
    c = MT.manifest_consistency()
    analyses = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        try:
            analyses[os.path.basename(path)[:-5]] = PS.frame_records(os.path.basename(path)[:-5])
        except Exception:                                            # noqa: BLE001
            continue
    changes = MT.split_changes(TS.published().get("split") or {}, TS.split_manifest(analyses))
    return {"consistent": c["consistent"], "stored_digest": c["stored_digest"],
            "recomputed_digest": c["recomputed_digest"],
            "differing_fields": c.get("differing_fields"), "split_changes": changes,
            "training_gate_first_blocker": MT.training_gate().get("first_blocker"),
            "split_method": "ORDERED_MODULO_5_OVER_SORTED_PARTITION_KEYS"}


def guarded_training() -> dict:
    from src.stroke_temporal import training_entry as TE
    called = []
    out = TE.guarded_training(lambda prov: called.append(prov))
    return {"refused": out["refused"], "train_fn_called": bool(called),
            "failing": out["failing"], "weights_written": False,
            "note": out.get("note")}


def evaluation() -> dict:
    import stroke_evaluation_harness as SEH
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = SEH.cmd_final()
    doc = json.loads(buf.getvalue())
    return {"exit": rc, "status": doc["status"], "reasons": doc["reasons"]}


def missing_evidence(gov, crit) -> list:
    out = []
    if gov["holders"]["STROKE_CONTRACT_APPROVE"] == 0:
        out.append("an approving authority registered by the owner and granted "
                   "STROKE_CONTRACT_APPROVE / STROKE_REQUIREMENTS_APPROVE")
    if gov["holders"]["DATASET_RIGHTS_REVIEW"] == 0:
        out.append("a DATASET_RIGHTS_REVIEW holder")
    if not gov["annotation_workflow_staffed"]:
        out.append("two annotators (pass 1, pass 2) and a separate adjudicator, registered and "
                   "granted")
    out += ["an approval record of the annotation contract",
            "first-party footage with a rights declaration, participant consent and a "
            "RIGHTS_CLEARED decision per video (0 today)",
            "an approval record of the data-minimums policy",
            "the owner's acceptance values: %s" % ", ".join(crit["owner_decisions_missing"])
            if crit["owner_decisions_missing"] else "",
            "a held-out freeze approval, recorded before any held-out label",
            "two blind passes plus adjudication on every listed contact, meeting 500 / 60 / 150 "
            "per class and 10 held-out sessions",
            "a training dataset manifest built by build_manifest and its approval record",
            "the live training config repointed at that manifest (the proposal), by the owner",
            "a nine-class checkpoint trained through guarded_training, then an evaluation "
            "manifest and an authorisation to consume the held-out set"]
    return [x for x in out if x]


def build() -> dict:
    from src.stroke_temporal import acceptance_criteria as ACR
    from src.stroke_temporal import data_readiness as DR
    from src.stroke_temporal import governance as GV
    from src.stroke_temporal import heldout_freeze as HF
    from src.stroke_temporal import training_gate as TG
    import stroke_data_readiness as SDR
    gov = GV.Governance().status()
    with open(TG.PATHS["requirements"], encoding="utf-8") as fh:
        pol = json.load(fh)
    crit = ACR.state(requirements=pol, freeze=HF.status())
    data = DR.validate_set(SDR.inventory())
    return {"schema": "stroke_readiness_diagnostic/1",
            "verdict": "NOT_READY_FOR_TRAINING_OR_EVALUATION",
            "legacy_training_config": legacy_split(),
            "legacy_dataset_freeze": legacy_freeze(),
            "proposed_training_config": proposed_config(),
            "per_video_data_gate": {"candidates": data["candidates"],
                                    "verdicts": data["verdicts"], "status": data["status"]},
            "governance": {k: gov[k] for k in ("status", "blockers", "holders")},
            "acceptance_criteria": {k: crit.get(k) for k in ("state", "criteria_version",
                                                             "owner_decisions_missing")},
            "guarded_training": guarded_training(),
            "heldout_evaluation": evaluation(),
            "missing_evidence": missing_evidence(gov, crit),
            "stop": "training and evaluation were NOT attempted: prerequisites are missing"}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    doc = build()
    print(json.dumps(doc, indent=1))
    if "--write" in argv:
        with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
