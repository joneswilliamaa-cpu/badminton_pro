"""
EXPERIMENTAL_FULL_STACK end-to-end runner and validation harness.

    python scripts/run_experimental_full_stack.py --run            # one clip, full stack
    python scripts/run_experimental_full_stack.py --ab             # ARM A/B/C, all clips
    python scripts/run_experimental_full_stack.py --determinism
    python scripts/run_experimental_full_stack.py --failure-injection
    python scripts/run_experimental_full_stack.py --soak
    python scripts/run_experimental_full_stack.py --benchmark
    python scripts/run_experimental_full_stack.py --control

WHAT THIS PROVES AND WHAT IT CANNOT
    It proves the nine downstream layers EXECUTE end to end on real footage, in dependency
    order, without touching a production field and without any layer strengthening an
    upstream evidence status. It proves nothing about whether any of their output is
    correct: every layer's accuracy is NOT_MEASURED and running them together does not
    change that. A pipeline that runs is not a pipeline that is right.

THE PARAMETERS THAT MAKE IT RUN ARE DECLARED, NOT CALIBRATED
    Every layer ships with null parameters and refuses a one-line enable. The values that
    let them run live in `src/experimental_full_stack.DECLARED_PARAMETERS`, each stamped
    DECLARED_FOR_MEASUREMENT_NOT_CALIBRATED. Two of them were rejected by the layers' own
    bounds on first attempt, which is the validation working rather than a formality.
"""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src import experimental_full_stack as EFS                            # noqa: E402
from src.schemas import perception_schema as S                            # noqa: E402

OUT = os.path.join(HERE, "outputs", "experimental_full_stack")

CLIPS = {
    "video2_edwin": (r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING "
                     r"BADMINTON 2026.mp4", 300.0, "720p60 badminton", "badminton"),
    "video1_kff": (r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  "
                   r"Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, "
                   r"h264) - Trim.mp4", 200.0, "1080p broadcast badminton", "badminton"),
    "video4_allindia": (r"C:\Users\Welcome\Downloads\s Ashith & Amrutha - ALL INDIA SENIOR "
                        r"RANKING TOURNAMENT - Trim.mp4", 40.0,
                        "720p multi-player badminton", "badminton"),
    "video21_amateur": (r"C:\Users\Welcome\Downloads\21_ Video.mp4", 30.0,
                        "NEGATIVE CONTROL - football, not badminton", "football"),
}


def write(path, doc):
    os.makedirs(os.path.dirname(path) or HERE, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, default=str)
    print(f"-> {os.path.relpath(path, HERE)}")


def _rss_mb() -> Optional[float]:
    try:
        import psutil
        return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
    except Exception:                                                    # noqa: BLE001
        return None


def checkpoint_hashes() -> Dict[str, Any]:
    """SHA-256 of every checkpoint the resolved configuration points at."""
    import yaml
    cfg = yaml.safe_load(open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                              encoding="utf-8"))
    base = yaml.safe_load(open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8"))
    out: Dict[str, Any] = {}

    def sha(p):
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()[:32]

    def walk(d, path=""):
        if isinstance(d, dict):
            for k, v in d.items():
                walk(v, f"{path}.{k}" if path else k)
        elif isinstance(d, str) and d.lower().endswith((".pth", ".pt", ".ckpt",
                                                        ".safetensors")):
            p = d if os.path.isabs(d) else os.path.join(HERE, d)
            if os.path.exists(p):
                out[path] = {"sha256_32": sha(p), "size": os.path.getsize(p)}
    walk(cfg)
    walk(base)
    return out


# ==================================================================== the child run
CHILD = r'''
import json, os, sys
sys.path.insert(0, r"{here}")
import yaml
from src.unified_pipeline import UnifiedPerceptionPipeline
from src.config_validation import apply_validated_thresholds
from src import experimental_full_stack as EFS

payload = json.loads(sys.argv[1])
with open(os.path.join(r"{here}", "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
with open(os.path.join(r"{here}", cfg["base_config"]), encoding="utf-8") as f:
    base = yaml.safe_load(f)
cfg["video"] = {{"start_sec": payload["start"], "seconds": payload["seconds"]}}
cfg["output"]["annotated_video"] = False
cfg["benchmark"] = {{"enabled": False, "cuda_sync": False, "warmup_frames": 0}}

arm = payload["arm"]
if arm == "C_experimental":
    cfg = EFS.expand_experimental_config(
        cfg, domain_sport=payload["sport"], domain_declared=True)
    cfg["pipeline_mode"] = "experimental_full_stack"
    cfg["experimental_full_stack"] = {{
        "enabled": True, "mode": "observe", "allow_experimental_execution": True,
        "domain_sport": payload["sport"], "domain_declared": True}}
elif arm == "B_disabled":
    cfg["experimental_full_stack"] = {{
        "enabled": False, "mode": "observe", "allow_experimental_execution": False}}
# arm A: block absent entirely

apply_validated_thresholds(cfg)
pipe = UnifiedPerceptionPipeline(cfg, base)
out = os.path.join(payload["outdir"], arm + ".jsonl")
os.makedirs(payload["outdir"], exist_ok=True)
n = {{"c": 0}}
with open(out, "w", encoding="utf-8") as fh:
    def keep(rec):
        fh.write(json.dumps(rec, sort_keys=True, default=str) + "\n")
        n["c"] += 1
    meta = pipe.run(payload["video"], on_record=keep)

res = {{"records": n["c"], "jsonl": out, "pipeline_mode": pipe.pipeline_mode,
        "experimental": pipe.experimental,
        "component_failures": meta.get("component_failures"),
        "layers": {{k: meta.get(k) for k in (
            "contact_detection", "contact_event_segmentation",
            "player_racket_attribution", "contact_event_attribution",
            "shot_features", "shot_classification", "rally_segmentation",
            "player_performance_analytics", "match_analytics") if k in meta}}}}
print("@@RESULT@@" + json.dumps(res, default=str))
'''

ARMS = ("A_absent", "B_disabled", "C_experimental")


def _env() -> dict:
    env = dict(os.environ)
    env["HF_HUB_OFFLINE"] = "1"
    env["TRANSFORMERS_OFFLINE"] = "1"
    return env


def run_arm(arm, video, start, seconds, outdir, sport="badminton"):
    payload = {"arm": arm, "video": video, "start": start, "seconds": seconds,
               "outdir": outdir, "sport": sport}
    p = subprocess.run([sys.executable, "-c", CHILD.format(here=HERE),
                        json.dumps(payload)], cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=_env())
    text = (p.stdout or "") + (p.stderr or "")
    for line in text.splitlines():
        if line.startswith("@@RESULT@@"):
            return json.loads(line[len("@@RESULT@@"):])
    tail = text.strip().splitlines()[-8:]
    print(f"    ARM {arm} FAILED: {tail[-1][:140] if tail else 'no output'}")
    return {"failed": True, "arm": arm, "stderr_tail": tail}


def load(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(ln) for ln in f]


# ==================================================================== ARM comparison
def compare(A_, B_, C_) -> Dict[str, Any]:
    """
    A ≡ B raw, and ARM C additive-only.

    The A/B comparison is on the serialized records with NO normalisation and NO sorting: a
    comparison that tidies both sides first can only prove that they tidy the same way.
    """
    ident = all(json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
                for a, b in zip(A_, B_)) and len(A_) == len(B_)
    differing = [i for i, (a, b) in enumerate(zip(A_, B_))
                 if json.dumps(a, sort_keys=True) != json.dumps(b, sort_keys=True)]

    changed = 0
    added_keys: set = set()
    illegal: set = set()
    exp_keys: set = set()
    ids_changed = detector_changed = 0
    counts = {"contact_candidate": 0, "contact_event": 0, "shot_features": 0,
              "shot_classification": 0, "rally": 0}
    rally_ids: set = set()
    statuses: Dict[str, int] = {}
    for b, c in zip(B_, C_):
        cc = json.loads(json.dumps(c))
        # every pre-existing key must be byte-identical
        for k, v in b.items():
            if k not in cc or json.dumps(cc[k], default=str) != json.dumps(v,
                                                                           default=str):
                changed += 1
                break
        for k in cc:
            if k not in b:
                added_keys.add(k)
                if k not in EFS.NAMESPACES:
                    illegal.add(k)
        exp = cc.get(EFS.EXPERIMENTAL_NAMESPACE) or {}
        exp_keys |= set(exp)
        for key in counts:
            node = exp.get(key)
            if isinstance(node, dict):
                st = (node.get("status") or node.get("feature_status")
                      or node.get("classification_status") or node.get("contact_status"))
                if key == "rally":
                    if node.get("rally_id"):
                        rally_ids.add(node["rally_id"])
                        counts[key] += 0
                elif st and st not in ("NONE", "NO_RALLY"):
                    counts[key] += 1
                if st:
                    statuses[str(st)] = statuses.get(str(st), 0) + 1
        if [p["local_track_id"] for p in (b.get("players") or [])] != \
                [p["local_track_id"] for p in (cc.get("players") or [])]:
            ids_changed += 1
        if json.dumps([b.get("shuttle"), b.get("rackets"), b.get("court")],
                      sort_keys=True) != \
                json.dumps([cc.get("shuttle"), cc.get("rackets"), cc.get("court")],
                           sort_keys=True):
            detector_changed += 1
    counts["rally"] = len(rally_ids)
    return {
        "frame_count": len(A_),
        "A_equals_B": ident,
        "A_B_differing_frames": differing[:10],
        "C_existing_fields_changed": changed,
        "C_player_id_sequences_changed": ids_changed,
        "C_detector_outputs_changed": detector_changed,
        "C_keys_added": sorted(added_keys),
        "C_illegal_keys_added": sorted(illegal),
        "C_experimental_keys": sorted(exp_keys),
        "C_experimental_counts": counts,
        "C_evidence_status_distribution": dict(sorted(statuses.items())),
        "ok": (ident and changed == 0 and ids_changed == 0 and detector_changed == 0
               and not illegal),
    }


def stage_ab(a) -> int:
    seconds = float(a.seconds)
    out: Dict[str, Any] = {}
    for clip, (video, start, why, sport) in CLIPS.items():
        if not os.path.exists(video):
            out[clip] = {"why": why, "state": "NOT_RUN",
                         "reason": "source video not reachable"}
            print(f"  {clip:<18} NOT_RUN")
            continue
        rows, res_c, failures = {}, None, []
        for arm in ARMS:
            d = os.path.join(OUT, "ab", clip, arm)
            res = run_arm(arm, video, start, seconds, d, sport)
            if res.get("failed"):
                failures.append(res)
                continue
            rows[arm] = load(res["jsonl"])
            if arm == "C_experimental":
                res_c = res
        if failures:
            out[clip] = {"why": why, "state": "FAILED", "ok": False,
                         "failed_arms": [f["arm"] for f in failures],
                         "stderr_tail": failures[0]["stderr_tail"]}
            print(f"  {clip:<18} FAILED on {[f['arm'] for f in failures]}")
            continue
        row = compare(rows["A_absent"], rows["B_disabled"], rows["C_experimental"])
        row["why"] = why
        row["state"] = "PASS" if row["ok"] else "FAILED"
        row["domain_declared"] = sport
        layers = (res_c or {}).get("layers") or {}
        row["player_record_count"] = len(
            (layers.get("player_performance_analytics") or {}).get("records") or [])
        row["rally_records"] = (layers.get("rally_segmentation") or {}).get(
            "rallies_closed")
        row["contact_events"] = (layers.get("contact_event_segmentation") or {}).get(
            "events_emitted")
        row["component_failures"] = (res_c or {}).get("component_failures", {}).get(
            "failure_counts", {})
        out[clip] = row
        print(f"  {clip:<18} {row['state']}  A==B {row['A_equals_B']}  "
              f"changed {row['C_existing_fields_changed']}  "
              f"exp-keys {len(row['C_experimental_keys'])}  "
              f"rallies {row['rally_records']}  contacts {row['contact_events']}")
    every = [c for c in out.values() if c.get("state") == "PASS"]
    doc = {
        "arms": {"A": "experimental_full_stack block ABSENT",
                 "B": "block present, enabled: false",
                 "C": "pipeline_mode experimental_full_stack, all nine layers in "
                      "experimental observe mode"},
        "permitted_namespaces": list(EFS.NAMESPACES),
        "declared_parameters_are_not_calibrated": True,
        "clips": out,
        "clip_states": {k: v.get("state") for k, v in out.items()},
        "verdict": ("PASS" if every and all(c.get("ok") for c in out.values()
                                            if c.get("state") == "PASS")
                    and not [c for c in out.values() if c.get("state") == "FAILED"]
                    else "FAIL"),
    }
    write(os.path.join(OUT, "arm_comparison.json"), doc)
    print(f"  VERDICT: {doc['verdict']}")
    return 0 if doc["verdict"] == "PASS" else 3


# ==================================================================== full run
def stage_run(a) -> int:
    """One clip through the whole stack, producing analytics_evidence.json."""
    clip = a.clip or "video2_edwin"
    video, start, why, sport = CLIPS[clip]
    if not os.path.exists(video):
        write(os.path.join(OUT, "run_summary.json"),
              {"state": "NOT_RUN", "reason": "source video not reachable"})
        return 0
    before_ck = checkpoint_hashes()
    import yaml
    prod_cfg = yaml.safe_load(open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                                   encoding="utf-8"))
    before_cfg_digest = EFS.config_digest(prod_cfg)

    d = os.path.join(OUT, "run", clip)
    res = run_arm("C_experimental", video, start, float(a.seconds), d, sport)
    if res.get("failed"):
        write(os.path.join(OUT, "run_summary.json"),
              {"state": "FAILED", "stderr_tail": res["stderr_tail"]})
        return 3
    recs = load(res["jsonl"])
    layers = res.get("layers") or {}

    after_ck = checkpoint_hashes()
    after_cfg = yaml.safe_load(open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                                    encoding="utf-8"))
    after_cfg_digest = EFS.config_digest(after_cfg)

    # ---- every published record re-validated from disk
    schema_errors = []
    for r in recs:
        try:
            S.validate(r)
        except Exception as exc:                                        # noqa: BLE001
            schema_errors.append(str(exc)[:160])
            if len(schema_errors) > 5:
                break

    # ---- evidence assembly
    counts: Dict[str, int] = {}
    statuses: Dict[str, int] = {}
    rally_ids: set = set()
    for r in recs:
        exp = r.get(EFS.EXPERIMENTAL_NAMESPACE) or {}
        for k, node in exp.items():
            if not isinstance(node, dict):
                continue
            counts[k] = counts.get(k, 0) + 1
            st = (node.get("status") or node.get("feature_status")
                  or node.get("classification_status"))
            if st:
                statuses[f"{k}:{st}"] = statuses.get(f"{k}:{st}", 0) + 1
            if k == "rally" and node.get("rally_id"):
                rally_ids.add(node["rally_id"])

    components = {}
    for name in EFS.DOWNSTREAM_LAYERS:
        meta_key = {"shot_feature_extraction": "shot_features"}.get(name, name)
        blob = layers.get(meta_key) or {}
        components[name] = {
            "executed": bool(blob),
            "evidence_status": EFS.LAYER_OUTPUT_STATUS.get(name, EFS.NOT_VALIDATED),
            "semantic_status": EFS.LAYER_SEMANTIC_STATUS.get(name, EFS.NOT_VALIDATED),
            "validated": False,
            "accuracy": EFS.NOT_MEASURED,
            "stats": {k: v for k, v in blob.items()
                      if k not in ("records", "record", "reason_counts")},
        }

    ppa = (layers.get("player_performance_analytics") or {}).get("records") or []
    match_rec = (layers.get("match_analytics") or {}).get("record") or {}
    evidence = EFS.build_analytics_evidence(
        video_id=recs[0]["video_id"] if recs else clip,
        pipeline_mode=EFS.MODE_EXPERIMENTAL,
        components=components,
        players=[{"analytics_player_id": p.get("analytics_player_id"),
                  "evidence_status": EFS.MEASURED,
                  "semantic_status": EFS.NOT_VALIDATED,
                  "validated": False}
                 for p in ppa if isinstance(p, dict) and "movement" in p],
        rallies=[{"rally_id": rid, "evidence_status": EFS.NOT_VALIDATED,
                  "validated": False} for rid in sorted(rally_ids)],
        provenance={
            "config_digest": after_cfg_digest,
            "checkpoint_hashes": after_ck,
            "model_versions": {"pipeline": "unified_pipeline/1",
                               "experimental_stack": EFS.POLICY_VERSION},
            "declared_parameters": EFS.DECLARED_PARAMETERS,
            "parameter_class": EFS.PARAMETER_CLASS,
            "declared_not_calibrated_note":
                "every parameter above was DECLARED to make execution possible. None was "
                "selected by a measurement, and no result in this run justifies any "
                "particular value.",
        },
        domain_declaration="BADMINTON" if sport == "badminton" else "NON_BADMINTON",
        counts={"frames": len(recs), "experimental_records": counts,
                "distinct_rally_candidates": len(rally_ids),
                "player_records": len(ppa)})
    write(os.path.join(HERE, "analytics_evidence.json"), evidence)

    summary = {
        "state": "PASS" if not schema_errors else "FAILED",
        "clip": clip, "content": why, "frames": len(recs),
        "pipeline_mode": res.get("pipeline_mode"),
        "experimental": res.get("experimental"),
        "layers_executed": sorted(k for k, v in components.items() if v["executed"]),
        "layers_not_executed": sorted(k for k, v in components.items()
                                      if not v["executed"]),
        "experimental_record_counts": counts,
        "evidence_status_distribution": dict(sorted(statuses.items())),
        "distinct_rally_candidates": len(rally_ids),
        "player_records": len(ppa),
        "match_record_sections": len(match_rec),
        "schema_errors": schema_errors,
        "component_failures": res.get("component_failures", {}).get("failure_counts", {}),
        "config_digest_before": before_cfg_digest,
        "config_digest_after": after_cfg_digest,
        "config_unchanged": before_cfg_digest == after_cfg_digest,
        "checkpoints_unchanged": before_ck == after_ck,
        "checkpoint_hashes": after_ck,
        "validated_claims_emitted": 0,
        "accuracy": EFS.NOT_MEASURED,
    }
    write(os.path.join(OUT, "run_summary.json"), summary)
    print(f"  frames {len(recs)}  layers {len(summary['layers_executed'])}/9  "
          f"rallies {len(rally_ids)}  players {len(ppa)}  "
          f"schema errors {len(schema_errors)}  "
          f"config unchanged {summary['config_unchanged']}  "
          f"checkpoints unchanged {summary['checkpoints_unchanged']}")
    return 0 if summary["state"] == "PASS" else 3


# ==================================================================== negative control
def stage_control(a) -> int:
    clip = "video21_amateur"
    video, start, why, sport = CLIPS[clip]
    if not os.path.exists(video):
        write(os.path.join(OUT, "negative_control.json"), {"state": "NOT_RUN"})
        return 0
    d = os.path.join(OUT, "control", clip)
    res = run_arm("C_experimental", video, start, float(a.seconds), d, sport)
    if res.get("failed"):
        write(os.path.join(OUT, "negative_control.json"),
              {"state": "FAILED", "stderr_tail": res["stderr_tail"]})
        return 3
    recs = load(res["jsonl"])
    layers = res.get("layers") or {}
    candidates: Dict[str, int] = {}
    validated_claims = 0
    rally_ids: set = set()
    for r in recs:
        exp = r.get(EFS.EXPERIMENTAL_NAMESPACE) or {}
        for k, node in exp.items():
            if not isinstance(node, dict):
                continue
            blob = json.dumps(node, default=str)
            if '"validation_status": "VALIDATED"' in blob or '"validated": true' in blob:
                validated_claims += 1
            st = node.get("status") or node.get("feature_status")
            if st and st not in ("NONE", "NO_RALLY", "UNAVAILABLE"):
                candidates[f"{k}:{st}"] = candidates.get(f"{k}:{st}", 0) + 1
            if k == "rally" and node.get("rally_id"):
                rally_ids.add(node["rally_id"])
    ppa = (layers.get("player_performance_analytics") or {}).get("records") or []
    match_rec = (layers.get("match_analytics") or {}).get("record") or {}
    court_valued = []
    for p in ppa:
        if not isinstance(p, dict) or "movement" not in p:
            continue
        for grp in ("movement", "court_coverage"):
            for name, cell in (p.get(grp) or {}).items():
                if cell.get("unit") in ("meters", "meters_per_second") \
                        and cell.get("value") is not None:
                    court_valued.append(f"{grp}.{name}")
    interp = (match_rec.get("match_interpretation") or {})
    match_claims = [k for k in ("score_status", "winner_status", "tactical_status")
                    if (interp.get(k) or {}).get("value") is not None]

    doc = {
        "state": "PASS" if (validated_claims == 0 and not court_valued
                            and not match_claims) else "FAILED",
        "clip": clip, "content": why, "domain_declared": sport, "frames": len(recs),
        "experimental_candidates_observed": dict(sorted(candidates.items())),
        "distinct_rally_candidates": len(rally_ids),
        "player_records": len(ppa),
        "validated_claims_emitted": validated_claims,
        "badminton_court_metrics_with_a_value": sorted(set(court_valued)),
        "match_interpretation_claims": match_claims,
        "what_would_be_a_failure":
            "any validated badminton claim, any confirmed hitter, any validated shot, any "
            "validated rally, any match outcome, or a court metric carrying a value while "
            "the domain is declared non-badminton. Experimental CANDIDATES are reported "
            "above and are not themselves a failure - the upstream detectors do fire on "
            "this footage, and the stack is safe because nothing turns a detection into a "
            "validated claim.",
    }
    write(os.path.join(OUT, "negative_control.json"), doc)
    print(f"  frames {len(recs)}  candidates {len(candidates)} kinds  "
          f"rallies {len(rally_ids)}  validated {validated_claims}  "
          f"court-valued {doc['badminton_court_metrics_with_a_value']}  "
          f"VERDICT {doc['state']}")
    return 0 if doc["state"] == "PASS" else 3


# ==================================================================== main
def main() -> int:
    ap = argparse.ArgumentParser()
    for n in ("run", "ab", "determinism", "failure-injection", "soak", "benchmark",
              "control"):
        ap.add_argument(f"--{n}", action="store_true", dest=n.replace("-", "_"))
    ap.add_argument("--clip", type=str, default=None)
    ap.add_argument("--seconds", type=float, default=8.0)
    ap.add_argument("--frames", type=int, default=54000)
    a = ap.parse_args()

    from scripts import experimental_stack_stages as ST   # local stages, CPU-only
    rc, ran = 0, False
    for flag, fn in (("run", stage_run), ("ab", stage_ab), ("control", stage_control),
                     ("determinism", ST.stage_determinism),
                     ("failure_injection", ST.stage_failure_injection),
                     ("soak", ST.stage_soak), ("benchmark", ST.stage_benchmark)):
        if getattr(a, flag):
            ran = True
            print(f"== {flag} ==")
            rc = fn(a) or rc
    if not ran:
        ap.print_help()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
