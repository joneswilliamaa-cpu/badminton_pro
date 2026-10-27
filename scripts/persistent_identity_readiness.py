"""
Persistent identity readiness - the 12 admission gates of the brief (section 26) and the
reproducibility record (section 30), from measured artefacts only.

    python scripts/persistent_identity_readiness.py

FINAL STATUS (exactly one)
    NO_ADMISSIBLE_ARM          no benchmark arm passes every benchmark gate (G1-G6, G9, G10)
    NOT_READY_FOR_PRODUCTION   an arm is admissible but G7 / G8 / G11 / G12 fails
    READY_WITH_RISK            every gate passes, but the evidence is MODEL-MADE labels (no
                               frozen human ground truth exists) - the risk is named
    READY_FOR_PRODUCTION       every gate passes on frozen HUMAN ground truth
Production stays `legacy` whatever this says: only a separate, explicit change moves it.

Writes outputs/player_identity_benchmark/PERSISTENT_READINESS.json. It does NOT write
PRODUCTION_READINESS.json (the record the production guard reads belongs to the readiness of a
mode that is being promoted; this mode is not).
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
B = os.path.join(ROOT, "outputs", "player_identity_benchmark")
OUT = os.path.join(B, "PERSISTENT_READINESS.json")
HUMAN = os.path.join(B, "ground_truth", "FROZEN_HUMAN_VERIFIED_V2.json")
IDENTITY_MODULES = ("test_persistent_identity_manager.py", "test_player_identity_production.py",
                    "test_player_identity_v6.py", "test_player_identity_v5_1.py",
                    "test_player_identity_v5.py", "test_player_identity_v4.py",
                    "test_player_identity_hardening.py", "test_player_identity_layer.py",
                    "test_identity.py", "test_cross_shot_identity.py",
                    "test_player_identity_appearance.py", "test_appearance_identity.py",
                    "test_annotation_app_reliability.py")


def load(name):
    p = os.path.join(B, name)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def sha(rel):
    p = rel if os.path.isabs(rel) else os.path.join(ROOT, rel)
    if not os.path.exists(p):
        return None
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def gate(status, criterion, evidence):
    return {"status": status, "criterion": criterion, "evidence": evidence}


def environment() -> dict:
    env = {"python": platform.python_version(), "platform": platform.platform()}
    try:
        import torch
        env.update(torch=torch.__version__, cuda=torch.version.cuda,
                   gpu=(torch.cuda.get_device_name(0) if torch.cuda.is_available() else None))
    except Exception as exc:                                             # noqa: BLE001
        env["torch"] = f"unavailable: {exc}"
    try:
        env["git_commit"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                           capture_output=True, text=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT,
                               capture_output=True, text=True).stdout
        env["git_worktree_dirty"] = bool(dirty.strip())
    except OSError:
        env["git_commit"] = None
    return env


def main():
    sel = load("persistent_selection.json") or {}
    perf = load("persistent_performance.json") or {}
    e2e = load("persistent_e2e_check.json") or {}
    tests = load("persistent_tests.json") or []
    repro = load("persistent_reproduction.json") or {}
    selected = (sel.get("selection") or {}).get("selected")
    arm = selected or "E"
    ag = (sel.get("gates") or {}).get(arm) or {}
    G = {}
    names = {"G1_no_regression_on_regression_clips": "G01",
             "G2_no_cross_team_false_merges": "G02", "G3_same_kit_false_merges_zero": "G03",
             "G4_camera_cut_recovery_improves_safely": "G04",
             "G5_doubles_evaluated_and_not_regressed": "G05",
             "G6_false_merges_within_threshold": "G06", "G9_no_unapproved_model": "G09",
             "G10_provenance_complete": "G10"}
    for k, short in names.items():
        g = ag.get(k) or {"status": "NOT_EVALUATED", "why": ["no benchmark result"]}
        G[f"{short}_{k[k.index('_') + 1:]}"] = gate(
            g["status"], f"benchmark gate {k} for arm {arm} (pre-declared in "
                         "scripts/persistent_identity_benchmark.py)",
            {"why": g.get("why"), "labels": "MODEL_MADE"})
    # ---- G7 / G8 performance (identity budget: <= 2x V4 ms/frame, FPS drop <= 1%; VRAM: none)
    runs = {(r["session"], r["mode"]): r for r in perf.get("runs") or [] if "error" not in r}
    lat, vram, ok7, ok8 = {}, {}, bool(runs), bool(runs)
    for s in sorted({k[0] for k in runs}):
        v4, p = runs.get((s, "candidate")), runs.get((s, "persistent"))
        if not v4 or not p:
            ok7 = ok8 = False
            continue
        drop = 1 - p["pipeline_plus_post_pass_fps"] / p["BEFORE"]["pipeline_fps_end_to_end"]
        o7 = p["identity_ms_per_frame"] <= 2 * v4["identity_ms_per_frame"] and drop <= 0.01
        ok7 &= o7
        lat[s] = {"ok": o7, "v4_ms": v4["identity_ms_per_frame"],
                  "legacy_ms": (runs.get((s, "legacy")) or {}).get("identity_ms_per_frame"),
                  "v6_production_ms": (runs.get((s, "v6_production")) or {}).get(
                      "identity_ms_per_frame"),
                  "persistent_ms": p["identity_ms_per_frame"], "fps_drop": round(drop, 5),
                  "peak_rss_mb": p.get("peak_rss_mb")}
        o8 = not p.get("torch_imported") and not p.get("cuda_initialised")
        ok8 &= o8
        vram[s] = {"ok": o8, "torch_imported": p.get("torch_imported"),
                   "cuda_initialised": p.get("cuda_initialised"),
                   "pipeline_peak_vram_mb_before": (p.get("BEFORE") or {}).get("peak_vram_mb")}
    G["G07_latency_within_identity_budget"] = gate(
        "PASS" if ok7 else ("FAIL" if runs else "NOT_EVALUATED"),
        "persistent identity <= 2x V4 ms/frame and end-to-end FPS drop <= 1% (the budget every "
        "earlier phase was held to)", lat)
    G["G08_vram_within_production_budget"] = gate(
        "PASS" if ok8 else ("FAIL" if runs else "NOT_EVALUATED"),
        "the shipped configuration loads no model: torch never imported, CUDA never "
        "initialised, 0 MB added VRAM", vram)
    # ---- G11 user confirmation end to end
    G["G11_user_confirmation_fallback_end_to_end"] = gate(
        "PASS" if e2e.get("final_status") == "PASS" else
        ("FAIL" if e2e else "NOT_EVALUATED"),
        "dashboard -> representative frames -> answer -> append-only store -> re-resolution -> "
        "the segment is USER_CONFIRMED on the chosen player; production analysis untouched",
        {k: e2e.get(k) for k in ("final_status", "production_analysis_untouched", "checked_at",
                                 "session")} | {"steps": {k: (v.get("ok") if isinstance(v, dict)
                                                              else v)
                                                          for k, v in (e2e.get("steps") or {}
                                                                       ).items()}})
    # ---- G12 existing identity regression tests + reproduction of every earlier mode
    mods = {x["module"]: x for x in tests}
    missing = [m for m in IDENTITY_MODULES if m not in mods]
    failing = [f"{m}: {mods[m].get('passed')} passed, {mods[m].get('failed')} failed "
               f"({mods[m].get('status')})" for m in IDENTITY_MODULES
               if m in mods and (mods[m].get("status") != "ok" or mods[m].get("failed"))]
    ok12 = not missing and not failing and repro.get("all_identical") is True
    G["G12_existing_identity_regression_tests_pass"] = gate(
        "PASS" if ok12 else "FAIL",
        "every identity / annotation-reliability test module passes unmodified AND every earlier "
        "mode (legacy, V3, V4, V5, V5.1 arms, V6 arms, V6-P arms) reproduces its stored "
        "resolutions exactly",
        {"modules": {m: (f"{mods[m].get('passed')} passed, {mods[m].get('failed')} failed"
                         if m in mods else "NOT RUN") for m in IDENTITY_MODULES},
         "failing": failing, "missing": missing,
         "reproduction": {k: repro.get(k) for k in ("all_identical", "comparisons",
                                                    "provider_unavailable", "measured_at")}})
    # ---- reproducibility (section 30)
    clips = list((sel.get("clips") or {}).keys())
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "b5", os.path.join(ROOT, "scripts", "player_identity_v5_benchmark.py"))
    b5 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b5)
    data, gt = {}, {}
    for c in clips:
        meta = b5.CLIPS.get(c) or {}
        perc = meta.get("perception", c)
        for cand in (os.path.join(b5.PERC, f"{perc}.jsonl"),
                     os.path.join(b5.PERC, f"{perc}_full.jsonl")):
            if os.path.exists(cand):
                data[c] = {"path": os.path.relpath(cand, ROOT), "sha256": sha(cand)}
                break
        else:
            # clips loaded from a stored analysis (its .jsonl) or a ground-truth segment
            from src.identity import player_identity_io as IO
            a_json = os.path.join(ROOT, "outputs", "analysis", f"{c}.json")
            src = None
            if os.path.exists(a_json):
                with open(a_json, encoding="utf-8") as fh:
                    src = json.load(fh).get("jsonl")
            if not src or not os.path.exists(src):
                seg = IO.segment_paths(c)[0]
                src = seg if os.path.exists(seg) else None
            data[c] = {"path": os.path.relpath(src, ROOT) if src else None,
                       "sha256": sha(src) if src else None}
        if meta.get("gt"):
            p = os.path.join(b5.GT_DIR, meta["gt"])
            gt[c] = {"path": os.path.relpath(p, ROOT), "sha256": sha(p), "kind": "MODEL_MADE"}
    from src.identity import player_identity as PI
    import yaml
    with open(os.path.join(ROOT, "config", "player_identity.yaml"), encoding="utf-8") as fh:
        sec = yaml.safe_load(fh)["player_identity"]
    repro_rec = {
        "environment": environment(),
        "config_sha256": sha("config/player_identity.yaml"),
        "config_digest_persistent_shipped": PI.config_digest(PI.merge_config(
            dict(sec, mode="persistent"))),
        "code_sha256": {f: sha(f) for f in (
            "src/identity/persistent_identity_manager.py",
            "src/identity/identity_confirmations.py", "src/identity/reid_provider.py",
            "src/identity/player_identity.py", "src/identity/player_identity_production.py",
            "src/identity/track_purity.py", "src/identity/player_identity_v6.py",
            "src/identity/player_identity_v5_1.py", "src/identity/player_identity_v5.py",
            "src/identity/player_identity_overlay.py",
            "streamlit_app/services/identity_review_service.py",
            "streamlit_app/dashboard/views/identity_review.py",
            "scripts/persistent_identity_benchmark.py")},
        "model_sha256": {"shipped": "no model is loaded by the shipped configuration",
                         "evaluation_only_candidates": {
                             "person_detector_dinov2_backbone":
                                 "3da646f94f979b8d10a4881f8c55fec6b0030c0ebce530cf6c9ddf43433740b4",
                             "qwen3_vl_8b_ollama_blob":
                                 "ed12a4674d727a74ac4816c906094ea9d3119fbea46ca93288c3ce4ffbe38c55"}},
        "dataset_sha256": data,
        "ground_truth_sha256": gt,
        "human_ground_truth_sha256": sha(HUMAN),
        "benchmark_results_sha256": sha(os.path.join(B, "persistent_selection.json")),
        "benchmark_seed": "deterministic: no random sampling (the simulated user answers the "
                          "queue in order); reproduced by persistent_identity_reproduce.py",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    critical_missing = [k for k, v in (("human_ground_truth_sha256",
                                        repro_rec["human_ground_truth_sha256"]),
                                       ("benchmark_results_sha256",
                                        repro_rec["benchmark_results_sha256"]))
                        if v is None] + [f"dataset:{c}" for c, v in data.items()
                                         if not v.get("sha256")]
    repro_rec["critical_hashes_missing"] = critical_missing
    repro_rec["reproducible_claim"] = (
        "NOT CLAIMED: " + ", ".join(critical_missing) if critical_missing else "CLAIMED")
    # ---- status
    bench_gates = [k for k in G if k[:3] in ("G01", "G02", "G03", "G04", "G05", "G06", "G09",
                                             "G10")]
    other = [k for k in G if k not in bench_gates]
    if not selected:
        final = "NO_ADMISSIBLE_ARM"
    elif any(G[k]["status"] != "PASS" for k in other):
        final = "NOT_READY_FOR_PRODUCTION"
    elif repro_rec["human_ground_truth_sha256"] is None:
        final = "READY_WITH_RISK"
    else:
        final = "READY_FOR_PRODUCTION"
    counts = {}
    for g in G.values():
        counts[g["status"]] = counts.get(g["status"], 0) + 1
    doc = {"schema": "persistent_identity_readiness/1",
           "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "candidate_arm": arm, "selection": sel.get("selection"),
           "final_status": final, "production_mode": "legacy",
           "status_counts": counts, "gates": G,
           "gates_not_passing": sorted(k for k, g in G.items() if g["status"] != "PASS"),
           "labels": "MODEL_MADE - no frozen human ground truth exists",
           "reproducibility": repro_rec,
           "rule": "NO_ADMISSIBLE_ARM if no arm passes the benchmark gates; "
                   "NOT_READY_FOR_PRODUCTION if any other gate fails; READY_WITH_RISK at most "
                   "while the evidence is model-made; never 'production ready' because tests "
                   "pass"}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, default=str)
    print(final, counts)
    for k, g in G.items():
        print(f"  {k:52s} {g['status']}")
    print("reproducibility:", repro_rec["reproducible_claim"])


if __name__ == "__main__":
    main()
