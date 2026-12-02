"""
Full-pipeline performance benchmark: one FRESH PROCESS per configuration.

    python -X utf8 evaluation/runners/run_pipeline_benchmark.py            # the configured matrix
    python -X utf8 evaluation/runners/run_pipeline_benchmark.py --quick    # 720p 4 s only

Each configuration runs tests/test_full_validation_pipeline.py --benchmark in a new Python
process (a CUDA caching allocator carried across configurations corrupts peak-memory and timing
comparisons; see the pose benchmark methodology). Inside a process, run 0 is the COLD run (first
inference after model load) and runs 1..n are WARM. Results are appended to the benchmark history
as `pipeline_performance` records. Content is generated video, so the numbers describe compute
cost on this hardware, not behaviour on real matches (detections differ).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.chdir(ROOT)

import yaml                                                              # noqa: E402

from evaluation import core as C                                         # noqa: E402
from evaluation.metrics import performance_metrics as PM                 # noqa: E402

HARNESS = os.path.join("tests", "test_full_validation_pipeline.py")


CHECKS = {
    "test_01_one_record_per_frame_on_the_source_timeline":
        ("frame extraction -> every stage", "decoded frames", "one record per frame, source index, timestamp"),
    "test_02_a_25_fps_source_is_timed_at_25_fps":
        ("frame extraction", "25 fps source", "timestamps at the source rate"),
    "test_03_stage_contracts_hold_on_every_record":
        ("detection -> tracking -> pose -> court -> analytics", "per-frame detections and court fit",
         "court positions only on valid courts; predictions carry no confidence or pose; no failure"),
    "test_04_records_persist_and_reload_identically":
        ("persistence (records file)", "frame records", "reloaded records equal"),
    "test_05_annotated_video_has_one_frame_per_record":
        ("annotated rendering", "frames + records", "one rendered frame per record, decodable"),
    "test_06_handles_and_gpu_memory_are_released":
        ("resource lifecycle", "a completed and a failed run", "source deletable, GPU memory back to baseline"),
    "test_07_a_corrupt_input_fails_cleanly_and_the_next_run_succeeds":
        ("failure recovery", "truncated container", "clean failure, next run complete"),
    "test_08_the_gate_follows_the_owner_policy_and_refuses_under_records":
        ("video validation gate", "unregistered file", "policy answer; refused before open under RECORDS"),
}


def integration() -> int:
    import re
    t0 = time.perf_counter()
    p = subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", "-q", "-rA",
                        "-p", "no:cacheprovider", HARNESS], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=7200)
    out = p.stdout + p.stderr
    status = {m.group(2): m.group(1) for m in
              re.finditer(r"^(PASSED|FAILED|ERROR)\s+\S+::(\w+)", out, re.M)}
    rows = []
    for name, (stage, inp, expected) in CHECKS.items():
        rows.append({"check": name, "stage": stage, "input": inp, "expected": expected,
                     "tested": name in status, "result": status.get(name, "NOT_RUN")})
    rec = C.new_record("pipeline_end_to_end", model_id="production stack (7 core roles)",
                       model_sha256=None, config={"harness": HARNESS},
                       dataset_id="synthetic:match_video",
                       dataset_provenance="SYNTHETIC_GENERATED (evaluation/synthetic/video.py)",
                       data_kind="SYNTHETIC", ground_truth_version="match_video/1")
    rec["metrics"] = {"integration_matrix": rows,
                      "passed": sum(1 for r in rows if r["result"] == "PASSED"),
                      "failed": sum(1 for r in rows if r["result"] in ("FAILED", "ERROR")),
                      "pytest_exit": p.returncode,
                      "pytest_tail": "\n".join(out.strip().splitlines()[-3:])}
    rec["processing_seconds"] = round(time.perf_counter() - t0, 2)
    rec["failure_count"] = rec["metrics"]["failed"]
    rec["limitations"] = ["generated video; the stage contracts are checked, not accuracy",
                          "the dashboard and AI coach stages are covered by their own records"]
    rec["evidence"] = [HARNESS]
    C.decide(rec, "SYNTHETIC_ONLY")
    path = C.save_record(rec)
    print("integration: %d passed, %d failed -> %s" % (rec["metrics"]["passed"],
                                                       rec["metrics"]["failed"],
                                                       os.path.relpath(path, ROOT)))
    return 0 if p.returncode == 0 else 1


def configurations(pc, quick=False):
    if quick:
        return [{"wh": "1280x720", "seconds": 4, "repeats": 2, "doubles": 0, "annotate": 0}]
    out = []
    for w, h in pc["resolutions"]:
        for s in pc["seconds"]:
            out.append({"wh": "%dx%d" % (w, h), "seconds": s, "repeats": pc["repeats"],
                        "doubles": 0, "annotate": 0})
    out.append({"wh": "1280x720", "seconds": 4, "repeats": pc["repeats"], "doubles": 1,
                "annotate": 0})
    out.append({"wh": "1280x720", "seconds": 4, "repeats": pc["repeats"], "doubles": 0,
                "annotate": 1})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", default="",
                    help="comma-separated configuration names, e.g. 1280x720_20s,1920x1080_4s")
    ap.add_argument("--note", default=None,
                    help="recorded on each result, e.g. why a configuration was re-run")
    ap.add_argument("--integration", action="store_true",
                    help="run the end-to-end checks (pytest) and record them instead")
    a = ap.parse_args(argv)
    if a.integration:
        return integration()
    only = {n for n in a.only.split(",") if n}
    with open(os.path.join(ROOT, "evaluation", "config", "benchmark_config.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    pc = cfg["performance"]
    failures = 0
    for conf in configurations(pc, a.quick):
        name = "%s_%ss%s%s" % (conf["wh"], conf["seconds"], "_doubles" if conf["doubles"] else "",
                               "_annotated" if conf["annotate"] else "")
        if only and name not in only:
            continue
        out = os.path.join(tempfile.mkdtemp(prefix="fullval_perfout_"), "result.json")
        cmd = [sys.executable, "-X", "utf8", HARNESS, "--benchmark", "--wh", conf["wh"],
               "--seconds", str(conf["seconds"]), "--repeats", str(conf["repeats"]),
               "--doubles", str(conf["doubles"]), "--annotate", str(conf["annotate"]),
               "--out", out]
        t0 = time.perf_counter()
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=7200)
        wall = time.perf_counter() - t0
        if p.returncode != 0 or not os.path.isfile(out):
            failures += 1
            print("FAILED %s\n%s" % (name, (p.stdout + p.stderr)[-3000:]), flush=True)
            continue
        doc = json.load(open(out, encoding="utf-8"))
        warm = [r for r in doc["runs"] if r["run"] > 0]
        cold = doc["runs"][0]
        stage_keys = sorted({k for r in warm for k in r["stage_ms_per_frame"]})
        lat = [r["wall_seconds"] * 1000 / r["frames"] for r in warm]
        rec = C.new_record("pipeline_performance", model_id="production stack (7 core roles)",
                           model_sha256=None, config=dict(conf, scenario=name),
                           dataset_id="synthetic:match_video",
                           dataset_provenance="SYNTHETIC_GENERATED (evaluation/synthetic/video.py)",
                           data_kind="SYNTHETIC", ground_truth_version="match_video/1")
        w, h = (int(x) for x in conf["wh"].split("x"))
        rec["resolution"] = [w, h]
        rec["frame_count"] = doc["frames_in_video"]
        rec["processing_seconds"] = round(wall, 2)
        rec["metrics"] = {
            "process_wall_seconds": round(wall, 2),
            "model_load_seconds": doc["model_load_seconds"],
            "pipeline_construct_seconds": doc["pipeline_construct_seconds"],
            "cold_run": cold,
            "warm_runs": warm,
            "warm_fps_end_to_end_mean": (sum(r["fps_end_to_end"] for r in warm) / len(warm)
                                         if warm else None),
            "warm_realtime_factor_mean": (sum(r["realtime_factor"] for r in warm) / len(warm)
                                          if warm else None),
            "warm_seconds_per_minute_of_video": (sum(r["seconds_per_minute_of_video"]
                                                     for r in warm) / len(warm) if warm else None),
            "warm_run_latency_ms_per_frame": PM.latency_summary(lat),
            "stage_ms_per_frame_warm_mean": {
                k: round(sum(r["stage_ms_per_frame"].get(k) or 0 for r in warm) / len(warm), 3)
                for k in stage_keys} if warm else {},
            "decode_ms_per_frame": doc["decode_ms_per_frame"],
            "peak_vram_mb_per_run": [r["peak_vram_mb"] for r in doc["runs"]],
            "torch_max_memory_allocated_mb": doc["torch_max_memory_allocated_mb"],
            "resources": doc["resources"],
            "note_percentiles": "per-frame latency is amortised per run (GPU work is chunked); "
                                "p95/p99 need more runs than were made and are left empty"}
        rec["failure_count"] = sum(sum((r["component_failures"] or {}).values())
                                   for r in doc["runs"])
        rec["limitations"] = [
            "generated video: detection counts (and so per-player stage cost) differ from real "
            "matches", "one machine; numbers are not portable to other GPUs",
            "a run is all frames of one short clip; long-video soak was not run"]
        rec["evidence"] = [HARNESS, "evaluation/runners/run_pipeline_benchmark.py"]
        if a.note:
            rec["limitations"].append("re-run: " + a.note)
        C.decide(rec, "SYNTHETIC_ONLY")
        path = C.save_record(rec)
        print("%-32s warm %.2f fps  rtf %.3f  vram %s  -> %s" % (
            name, rec["metrics"]["warm_fps_end_to_end_mean"] or 0,
            rec["metrics"]["warm_realtime_factor_mean"] or 0, rec["metrics"]["peak_vram_mb_per_run"],
            os.path.relpath(path, ROOT)), flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
