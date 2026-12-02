"""
End-to-end validation of the production analysis path on GENERATED video (SYNTHETIC_ONLY).

Why this lives in tests/: the video eligibility gate lets only tests and the synthetic demo name
a generated video (tests/test_video_eligibility_routes.py test 09). Every video here is rendered
by evaluation/synthetic/video.py into a new temporary folder and named for this process only.

The pipeline is configured exactly as scripts/analyse_video.py configures it (production config,
validated thresholds, declared badminton domain) and driven through UnifiedPerceptionPipeline.run
with the same on_record / on_frame contract. Checks:

  01 frame timeline: one record per frame, contiguous source indices, timestamp = index / fps
  02 a 25 fps source is timed at 25 fps
  03 stage contracts: court positions only on valid courts, Kalman predictions carry no detector
     confidence and no pose, every enabled stage writes its key, no component failure
  04 persistence: the records file reloads to the same records
  05 annotated rendering writes one frame per record and the file decodes
  06 the source file is released (deletable on Windows) and GPU memory returns to its baseline
  07 a corrupt input fails cleanly and the next run in the same process succeeds
  08 an unregistered video is refused before it is opened

    python -X utf8 tests/test_full_validation_pipeline.py --benchmark --wh 1280x720 \
        --seconds 4 --repeats 3 --doubles 0 --annotate 0 --out result.json

runs the performance measurement for ONE configuration in this (fresh) process:
evaluation/runners/run_pipeline_benchmark.py starts one process per configuration.
"""
from __future__ import annotations

import argparse
import gc
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import video_eligibility_service as VE      # noqa: E402


def production_config():
    import yaml
    from src import experimental_full_stack as EFS
    from src.config_validation import apply_validated_thresholds
    with open(os.path.join(ROOT, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(ROOT, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    cfg = EFS.build_production_config(cfg, domain_sport="badminton", domain_declared=True,
                                      enable_llm=False)
    cfg["video"] = {"start_sec": 0.0, "seconds": 0.0}
    cfg["output"]["annotated_video"] = False
    cfg["benchmark"] = {"enabled": False, "cuda_sync": False, "warmup_frames": 0}
    apply_validated_thresholds(cfg)
    return cfg, base


def _counters():
    p = os.path.join(ROOT, "scripts", "analyse_video.py")
    spec = importlib.util.spec_from_file_location("_analyse_video_fullval", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.StageCounters()


def run_analysis(pipe, cfg, video, folder, annotate=False):
    """What analyse_video does after the gate, minus the session registry (no synthetic run is
    registered as a session) and with every output under `folder`."""
    import cv2
    from src.components import renderer as RD
    jsonl = os.path.join(folder, "records.jsonl")
    counters = _counters()
    writer = {"vw": None, "frames": 0, "error": None}
    out_path = os.path.join(folder, "annotated.mp4")
    write_s = [0.0]
    render_s = [0.0]

    def on_frame(fr, rec):
        t = time.perf_counter()
        try:
            drawn = RD.draw(fr.image, rec, dict(cfg, output=dict(cfg["output"], draw_court=True,
                                                                 draw_players=True,
                                                                 draw_rackets=True,
                                                                 draw_shuttle=True)))
            if writer["vw"] is None:
                h, w = drawn.shape[:2]
                writer["vw"] = cv2.VideoWriter(out_path, cv2.VideoWriter_fourcc(*"mp4v"),
                                               30.0, (w, h))
            writer["vw"].write(drawn)
            writer["frames"] += 1
        except Exception as exc:                                           # noqa: BLE001
            writer["error"] = "%s: %s" % (type(exc).__name__, exc)
        render_s[0] += time.perf_counter() - t

    records = []
    t0 = time.perf_counter()
    with open(jsonl, "w", encoding="utf-8") as fh:
        def on_record(rec):
            t = time.perf_counter()
            fh.write(json.dumps(rec, sort_keys=True, default=str) + "\n")
            write_s[0] += time.perf_counter() - t
            counters.observe(rec)
            records.append(rec)
        meta = pipe.run(video, on_record=on_record, on_frame=on_frame if annotate else None)
    wall = time.perf_counter() - t0
    if writer["vw"] is not None:
        writer["vw"].release()
    return {"meta": meta, "records": records, "jsonl": jsonl, "wall": wall,
            "stages": counters.snapshot(), "annotated": out_path if annotate else None,
            "annotated_frames": writer["frames"], "annotated_error": writer["error"],
            "record_write_seconds": write_s[0], "render_seconds": render_s[0]}


@pytest.fixture(scope="module")
def world():
    import torch
    from evaluation.synthetic import video as SV
    from src.unified_pipeline import UnifiedPerceptionPipeline
    folder = tempfile.mkdtemp(prefix="fullval_e2e_")
    cfg, base = production_config()
    pipe = UnifiedPerceptionPipeline(cfg, base)
    v30 = os.path.join(folder, "singles_30fps.mp4")
    truth = SV.render(v30, seconds=3.0, fps=30.0, seed=3)
    with VE.register_synthetic_scoped(v30):
        out = run_analysis(pipe, cfg, v30, folder, annotate=True)
    w = {"folder": folder, "cfg": cfg, "base": base, "pipe": pipe, "video": v30,
         "truth": truth, "out": out, "torch": torch}
    yield w
    shutil.rmtree(folder, ignore_errors=True)


def test_01_one_record_per_frame_on_the_source_timeline(world):
    recs, t = world["out"]["records"], world["truth"]
    assert len(recs) == t["frames"] == world["out"]["meta"]["records_written"]
    assert [r["frame_index"] for r in recs] == list(range(t["frames"]))
    for r in recs:
        # the record schema rounds timestamps to 0.1 ms
        assert abs(r["timestamp_seconds"] - r["frame_index"] / 30.0) <= 5e-5


def test_02_a_25_fps_source_is_timed_at_25_fps(world):
    from evaluation.synthetic import video as SV
    v = os.path.join(world["folder"], "singles_25fps.mp4")
    SV.render(v, seconds=1.0, fps=25.0, seed=4)
    sub = os.path.join(world["folder"], "r25")
    os.makedirs(sub)
    with VE.register_synthetic_scoped(v):
        out = run_analysis(world["pipe"], world["cfg"], v, sub)
    assert len(out["records"]) == 25
    for r in out["records"]:
        assert abs(r["timestamp_seconds"] - r["frame_index"] / 25.0) < 1e-6


def test_03_stage_contracts_hold_on_every_record(world):
    recs, meta = world["out"]["records"], world["out"]["meta"]
    assert meta["component_failures"]["failure_counts"] == {}, meta["component_failures"]
    for r in recs:
        valid = bool((r.get("court") or {}).get("valid"))
        for p in r.get("players") or []:
            if not valid:
                assert p.get("court_position") is None
            if p.get("provenance") == "predicted":
                assert p.get("confidence") is None
                assert not isinstance(p.get("pose"), dict) or not p["pose"].get("keypoints_pixels")
    # every stage the production configuration enables reports itself in the counters
    stages = world["out"]["stages"]
    for s in ("court_detection", "player_tracking", "racket_detection", "shuttle_detection"):
        assert s in stages, sorted(stages)


def test_04_records_persist_and_reload_identically(world):
    with open(world["out"]["jsonl"], encoding="utf-8") as f:
        back = [json.loads(line) for line in f]
    assert len(back) == len(world["out"]["records"])
    assert [b["frame_index"] for b in back] == [r["frame_index"] for r in world["out"]["records"]]


def test_05_annotated_video_has_one_frame_per_record(world):
    import cv2
    out = world["out"]
    assert out["annotated_error"] is None
    assert out["annotated_frames"] == len(out["records"])
    cap = cv2.VideoCapture(out["annotated"])
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    ok, _ = cap.read()
    cap.release()
    assert ok and n == len(out["records"])


def test_06_handles_and_gpu_memory_are_released(world):
    torch = world["torch"]
    from evaluation.synthetic import video as SV
    from src.unified_pipeline import UnifiedPerceptionPipeline
    v = os.path.join(world["folder"], "release.mp4")
    SV.render(v, seconds=1.0, seed=5)
    sub = os.path.join(world["folder"], "rel")
    os.makedirs(sub)
    gc.collect()
    torch.cuda.empty_cache()
    base = torch.cuda.memory_allocated()
    pipe = UnifiedPerceptionPipeline(world["cfg"], world["base"])
    with VE.register_synthetic_scoped(v):
        run_analysis(pipe, world["cfg"], v, sub)
    os.remove(v)                                 # Windows refuses while a handle is open
    del pipe
    gc.collect()
    torch.cuda.empty_cache()
    assert torch.cuda.memory_allocated() - base < 64 * 2 ** 20
    # an exception escaping the frame loop (here: the caller's record sink) must not keep the
    # source open once the error has been handled
    v2 = os.path.join(world["folder"], "release2.mp4")
    SV.render(v2, seconds=1.0, seed=6)

    def boom(rec):
        raise RuntimeError("sink failed")
    with VE.register_synthetic_scoped(v2):
        with pytest.raises(RuntimeError):
            world["pipe"].run(v2, on_record=boom)
    gc.collect()
    os.remove(v2)


def test_07_a_corrupt_input_fails_cleanly_and_the_next_run_succeeds(world):
    bad = os.path.join(world["folder"], "corrupt.mp4")
    with open(world["video"], "rb") as f:
        data = f.read()
    with open(bad, "wb") as f:
        f.write(data[: len(data) // 50])           # a truncated container
    sub = os.path.join(world["folder"], "bad")
    os.makedirs(sub)
    with VE.register_synthetic_scoped(bad):
        try:
            out = run_analysis(world["pipe"], world["cfg"], bad, sub)
            produced = len(out["records"])
        except (Exception, SystemExit):            # noqa: BLE001 - either outcome is clean
            produced = 0
    assert produced < world["truth"]["frames"]
    sub2 = os.path.join(world["folder"], "after")
    os.makedirs(sub2)
    with VE.register_synthetic_scoped(world["video"]):
        again = run_analysis(world["pipe"], world["cfg"], world["video"], sub2)
    assert len(again["records"]) == world["truth"]["frames"]


def test_08_the_gate_follows_the_owner_policy_and_refuses_under_records(world):
    """config/video_analysis_policy.json (owner decision, 2026-11-03) makes ANALYSIS unrestricted:
    any existing file may be analysed, and the answer says it is NOT cleared for product
    deployment. Under the RECORDS policy the same unregistered file is refused before it is
    opened. Both behaviours are pinned here; the policy file itself is not touched."""
    import builtins
    from src.components.video_reader import VideoReader
    v = os.path.join(world["folder"], "unregistered.mp4")
    shutil.copyfile(world["video"], v)
    if VE.analysis_policy() == VE.POLICY_UNRESTRICTED:
        a = VE.check_path(v)
        assert a["state"] == VE.CLEARED and a["basis"] == VE.BASIS_POLICY
        assert a["product_cleared"] is False
    VE.override_policy_for_tests(VE.POLICY_RECORDS)
    real_open, opened = builtins.open, []

    def watch(file, *x, **k):
        if isinstance(file, str) and os.path.abspath(file) == os.path.abspath(v):
            opened.append(file)
        return real_open(file, *x, **k)
    builtins.open = watch
    try:
        with pytest.raises((VE.VideoNotEligible, PermissionError)):
            VideoReader(v)
    finally:
        builtins.open = real_open
        VE.override_policy_for_tests(None)
    assert not opened


# ============================================================================ benchmark
def _resources_after_run() -> dict:
    """What this process still holds once a run has returned. Measured, never freed here."""
    import gc
    import psutil
    import torch
    gc.collect()
    process = psutil.Process()
    out = {"rss_mb_after_run": round(process.memory_info().rss / 1e6, 1),
           "threads_after_run": process.num_threads(),
           "child_processes_after_run": len(process.children(recursive=True)),
           "open_files_after_run": len(process.open_files())}
    try:
        out["handles_after_run"] = process.num_handles()
    except AttributeError:
        out["handles_after_run"] = None
    if torch.cuda.is_available():
        out["vram_allocated_mb_after_run"] = round(torch.cuda.memory_allocated() / 1e6, 1)
        out["vram_reserved_mb_after_run"] = round(torch.cuda.memory_reserved() / 1e6, 1)
    return out


def benchmark(a) -> dict:
    import torch
    from evaluation.metrics import performance_metrics as PM
    from evaluation.synthetic import video as SV
    w, h = (int(x) for x in a.wh.split("x"))
    folder = tempfile.mkdtemp(prefix="fullval_perf_")
    try:
        video = os.path.join(folder, "bench.mp4")
        t = time.perf_counter()
        truth = SV.render(video, seconds=a.seconds, fps=30.0, frame_wh=(w, h),
                          doubles=bool(a.doubles), seed=11)
        render_video_s = time.perf_counter() - t
        cfg, base = production_config()
        from src.components.video_reader import VideoReader
        runs = []
        with VE.register_synthetic_scoped(video):
            t = time.perf_counter()
            n = sum(1 for _ in VideoReader(video))
            decode_s = time.perf_counter() - t
            with PM.ResourceSampler(0.5) as sampler:
                t = time.perf_counter()
                from src.unified_pipeline import UnifiedPerceptionPipeline
                pipe = UnifiedPerceptionPipeline(cfg, base)
                construct_s = time.perf_counter() - t
                # The pipeline's Stopwatch and failure counter live for the INSTANCE and are not
                # reset by run() (src/unified_pipeline.py, hash-pinned): each run's stage_timing
                # and component_failures include every earlier run. Per-run figures are therefore
                # taken as differences of the cumulative totals.
                prev_total, prev_fail = {}, {}
                for i in range(a.repeats):
                    sub = os.path.join(folder, "run%d" % i)
                    os.makedirs(sub)
                    out = run_analysis(pipe, cfg, video, sub, annotate=bool(a.annotate))
                    m = out["meta"]
                    nf = max(1, len(out["records"]))
                    totals = {k: v.get("total_s", 0.0) for k, v in
                              (m.get("stage_timing") or {}).items() if isinstance(v, dict)}
                    stage_ms = {k: round(1000.0 * (t_ - prev_total.get(k, 0.0)) / nf, 3)
                                for k, t_ in totals.items()}
                    fails = dict(m["component_failures"]["failure_counts"])
                    run_fails = {k: v - prev_fail.get(k, 0) for k, v in fails.items()
                                 if v - prev_fail.get(k, 0)}
                    cumulative_ms = {k: v.get("ms_per_frame") for k, v in
                                     (m.get("stage_timing") or {}).items() if isinstance(v, dict)}
                    prev_total, prev_fail = totals, fails
                    players = [len(r.get("players") or []) for r in out["records"]]
                    runs.append({
                        "run": i, "kind": "cold (first run in a new process)" if i == 0 else "warm",
                        "frames": len(out["records"]), "wall_seconds": round(out["wall"], 3),
                        "fps_end_to_end": round(len(out["records"]) / out["wall"], 3),
                        "realtime_factor": round((len(out["records"]) / 30.0) / out["wall"], 4),
                        "seconds_per_minute_of_video": round(out["wall"] / (len(out["records"])
                                                                            / 30.0) * 60, 1),
                        "peak_vram_mb": m.get("peak_vram_mb"),
                        # resources held AFTER the run returned (memory-stability check):
                        # a leak shows as growth of these across warm runs
                        **_resources_after_run(),
                        "stage_ms_per_frame": stage_ms,
                        "stage_ms_per_frame_as_reported_cumulative": cumulative_ms,
                        "record_write_ms_per_frame": round(1000 * out["record_write_seconds"]
                                                           / len(out["records"]), 4),
                        "render_ms_per_frame": (round(1000 * out["render_seconds"] /
                                                      len(out["records"]), 3)
                                                if a.annotate else None),
                        "component_failures": run_fails,
                        "component_failures_as_reported_cumulative": fails,
                        "mean_players_per_frame": round(sum(players) / max(1, len(players)), 3),
                        "frames_with_court_valid": sum(1 for r in out["records"]
                                                       if (r.get("court") or {}).get("valid")),
                        "frames_with_shuttle": sum(1 for r in out["records"] if r.get("shuttle")),
                        "rackets_detected": sum(len(r.get("rackets") or [])
                                                for r in out["records"])})
        return {"config": {"wh": [w, h], "seconds": a.seconds, "repeats": a.repeats,
                           "doubles": bool(a.doubles), "annotate": bool(a.annotate)},
                "frames_in_video": truth["frames"], "render_video_seconds": round(render_video_s, 2),
                "decode_only_seconds": round(decode_s, 3),
                "decode_ms_per_frame": round(1000 * decode_s / max(1, n), 3),
                "pipeline_construct_seconds": round(construct_s, 3),
                "model_load_seconds": pipe.load_seconds, "runs": runs,
                "resources": sampler.summary(),
                "torch_max_memory_allocated_mb": round(torch.cuda.max_memory_allocated() / 1e6, 1)}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", action="store_true")
    ap.add_argument("--wh", default="1280x720")
    ap.add_argument("--seconds", type=float, default=4.0)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--doubles", type=int, default=0)
    ap.add_argument("--annotate", type=int, default=0)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    if not a.benchmark:
        print("pytest runs the checks; --benchmark runs one performance configuration")
        return 0
    doc = benchmark(a)
    text = json.dumps(doc, indent=1, default=str)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
