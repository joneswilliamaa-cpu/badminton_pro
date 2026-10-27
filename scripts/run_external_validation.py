"""
BLIND inference of the frozen model on the LOCKED external events.

    .venv313/Scripts/python.exe scripts/run_external_validation.py

Refuses (STOP, exit 2) unless:
    * the frozen model manifest verifies (checkpoint, contracts, inference code, live pipeline
      fingerprint all identical);
    * reports/EXTERNAL_VALIDATION_LOCK.json exists and is locked, and every locked hash still
      matches (videos, label-free inference input, model, fingerprint). The ground-truth
      file is NOT opened by this process at all - its lock hash is checked by the evaluation
      step, after inference.
Reads ONLY the label-free inference input (validation_external/locked/inference_events.jsonl).
Writes outputs/external_validation/predictions_blind.jsonl (no ground truth in it). Resumable.
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from src.external_validation import common as K, manifest as MF          # noqa: E402
from src.external_validation import annotation as A, runner as RU        # noqa: E402
from src.external_validation import videos as V                          # noqa: E402

BLIND = os.path.join(K.OUT_DIR, "predictions_blind.jsonl")


class LockError(RuntimeError):
    pass


def lock_intact(lock_path: str, flag_path: str) -> bool:
    """The flag written by the lock stage holds the lock file's own sha256."""
    if not os.path.exists(flag_path) or not os.path.exists(lock_path):
        return False
    flag = json.load(open(flag_path, encoding="utf-8"))
    return flag.get("lock_sha256") == K.sha256_file(lock_path)


def verify_lock(manifest, fp) -> dict:
    if not os.path.exists(K.LOCK):
        raise LockError("no %s - nothing is locked" % K.rel(K.LOCK))
    lock = json.load(open(K.LOCK, encoding="utf-8"))
    if not lock.get("locked"):
        raise LockError("the validation set is not locked: %s" % lock.get("reason", ""))
    if not lock_intact(K.LOCK, A.LOCK_FLAG()):
        raise LockError("the lock flag is missing, or the lock file was edited after the lock "
                        "stage wrote it - invalidate and re-lock")
    inv = {r["id"]: r for r in json.load(open(K.INVENTORY, encoding="utf-8"))["videos"]
           if r.get("id")}
    bad = []
    for vid, v in lock["video_hashes"].items():
        if V.identity(inv[vid]["abs_path"])["sha256"] != v["sha256"]:
            bad.append("video %s changed" % vid)
    if K.sha256_file(A.INFERENCE_EVENTS) != lock["inference_events_sha256"]:
        bad.append("inference input changed after the lock")
    if manifest["checkpoint_sha256"] != lock["model"]["checkpoint_sha256"]:
        bad.append("model checkpoint differs from the locked one")
    if fp["fingerprint"] != lock["pipeline_fingerprint"]:
        bad.append("pipeline fingerprint differs from the locked one")
    if bad:
        raise LockError("lock verification FAILED - STOP: " + "; ".join(bad))
    return lock


def main():
    from src.stroke_multimodal import fingerprint as FP
    fp = FP.compute()
    try:
        m = MF.load()
        MF.verify(m, fp)
        verify_lock(m, fp)
    except (MF.FrozenModelError, LockError) as e:
        print("STOP: %s" % e, file=sys.stderr)
        return 2
    events = A.read_inference_events()
    inv = {r["id"]: r for r in json.load(open(K.INVENTORY, encoding="utf-8"))["videos"]
           if r.get("id")}
    from src.stroke_alternatives import registry as REG
    predictor = REG.load(os.path.join(K.ROOT, m["artifact_dir"]), allow_experimental=True,
                         current_fingerprint=fp)
    from run_unified_pipeline import load_configs
    from src.unified_pipeline import UnifiedPerceptionPipeline
    cfg, base, _, _ = load_configs(os.path.join(ROOT, "config", "unified_pipeline.yaml"))
    pipe = UnifiedPerceptionPipeline(cfg, base)
    done = {r["event_id"] for r in K.jl(BLIND)}
    os.makedirs(K.OUT_DIR, exist_ok=True)
    for i, ev in enumerate(events):
        if ev.event_id in done:
            continue
        rec = RU.infer(ev, inv[ev.validation_video_id]["held_at"], predictor, pipe,
                       m["checkpoint_sha256"], fp["fingerprint"])
        rec["inferred_at"] = K.now()
        fps = inv[ev.validation_video_id].get("fps")
        rec["timestamp_s"] = round(ev.contact_frame / fps, 3) if fps else None
        rec["model_id"] = m["model_version"]
        rec["model_label"] = K.LABEL
        with open(BLIND, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, default=str) + "\n")
        print("[%d/%d] %s %s %s" % (i + 1, len(events), ev.event_id, rec["status"],
                                    rec.get("predicted_class") or rec.get("rejection_reason")),
              flush=True)
    print("blind predictions:", K.rel(BLIND))
    return 0


if __name__ == "__main__":
    sys.exit(main())
