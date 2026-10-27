"""
Hybrid identity performance (brief sections 29, 35, 38).

    python scripts/hybrid_identity_performance.py

Each session runs in a FRESH process, so peak memory and "was torch / CUDA ever initialised"
belong to that run alone. Measured per session:
    production post-pass   the legacy identity post-pass (what production pays today)
    hybrid shadow          what rollout shadow / hybrid ADDS: re-reading the frame records, one
                           appearance decode, the base resolution, the policy, the comparison
                           (exactly src/identity/hybrid/shadow.after_identity)
    one answer             the re-resolution one user answer costs (the question loop)
    (policy v4) crossing events   building every crossing event with its two-sided evidence
    question               choosing the next question (the selection itself)
    review card            building one CONTINUITY / CROSSING card, and decoding its pictures
                           from the video (what the screen waits for)
    structure answer       the re-resolution a "same player throughout" answer costs
Perception is NOT re-run: its wall time is the stored analysis's own.

Judged against the policy declared in config/hybrid_identity.yaml BEFORE this ran:
    long video (>= long_video_seconds):  FPS drop from the hybrid layer <= long_video_max_fps_drop
    short video:                         added wall time <= short_video_max_added_seconds
Writes outputs/hybrid_identity/hybrid_performance.json.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "outputs", "hybrid_identity", "hybrid_performance.json")
SESSIONS = ("upload_85833c4c32", "upload_acde4ff912", "upload_0e46ae10d1")


def one(session: str) -> dict:
    import psutil
    proc = psutil.Process()
    from src.components import player_identity as CPI
    from src.config_validation import resolve_player_identity_config
    from src.identity.hybrid import config as HC
    from src.identity.hybrid import resolver as R
    from src.identity.hybrid import shadow as SH
    base = json.load(open(os.path.join(ROOT, "outputs", "analysis_pre_identity",
                                       f"{session}.json"), encoding="utf-8"))
    sec = SH.production_identity_section()
    icfg = resolve_player_identity_config({"player_identity": dict(sec, mode="legacy")})
    t0 = time.perf_counter()
    legacy = CPI.resolve_jsonl(base["jsonl"], base["video"], icfg)
    t1 = time.perf_counter()
    hcfg = HC.load(override={"enabled": True, "rollout": "shadow"})
    tmp = tempfile.mkdtemp(prefix="hybrid_perf_")
    analysis = dict(base, player_identity=legacy)
    t2 = time.perf_counter()
    try:
        rec = SH.after_identity(analysis, hcfg=hcfg, out_dir=tmp)
        t3 = time.perf_counter()
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)       # the shadow record is not needed here
    # one answer: load once more (as the dashboard keeps it) and time ONE re-resolution
    m, vid, fps = SH.load_manager(base["jsonl"], base["video"], sec)
    res = R.HybridIdentityResolver(hcfg, sec)
    b0 = res.finalize(m, [])
    # an "Is this you?" answer: a reference plus a second whole segment, which makes the base
    # re-resolve with an anchor (the expensive path; a lone "which player" answer is cheaper)
    decs = res.resolve(m, video_id=vid, base0=b0)["hybrid"]["decisions"]
    first = next((d for d in decs if d["state"] == "AUTO_CONFIRMED"), None)
    second = next((d for d in decs if first and d["part"] == "WHOLE" and
                   d["track_id"] != first["track_id"] and
                   d["frame_start"] > first["frame_end"]), None)
    t4 = time.perf_counter()
    if first and second:
        res.resolve(m, video_id=vid, base0=b0, statements=[
            {"statement_id": "p1", "identity_segment_id": first["identity_segment_id"],
             "me": True, "seq": 1, "created_at": "t", "corrected": False},
            {"statement_id": "p2", "identity_segment_id": second["identity_segment_id"],
             "me": True, "seq": 2, "created_at": "t", "corrected": False}])
    t5 = time.perf_counter()
    first = first if second else None
    # policy v4: crossing events, question selection, a review card and its pictures
    from src.identity.hybrid import questions as Q
    from src.identity.hybrid import service as SV
    from streamlit_app.services import identity_review_service as IRS
    res2 = R.HybridIdentityResolver(hcfg, sec)
    t6 = time.perf_counter()
    events = res2.crossing_events(vid, b0[0], b0[1])
    t7 = time.perf_counter()
    hyb0 = res.resolve(m, video_id=vid, base0=b0)["hybrid"]
    t8 = time.perf_counter()
    q0 = Q.next_question(hyb0, set(), {}, 0, hcfg)
    t9 = time.perf_counter()
    card_s = img_s = n_imgs = answer_s = None
    card_kind = None
    root = tempfile.mkdtemp(prefix="hybrid_perf_card_")
    try:
        svc = SV.HybridIdentityService(hcfg, sec, root=root)
        svc.register_video(vid, lambda: m, base["video"])
        svc._videos[vid]["base0"] = b0
        tok = svc.issue_user_token("perf", "perf")["token"]
        q = svc.question(tok, vid)
        guard = 0
        while q is not None and q["kind"] not in Q.VERDICT_KINDS and guard < 6:
            svc.answer(tok, vid, q["question_id"], Q.NOT_SURE if Q.NOT_SURE in q["choices"]
                       else q["choices"][-1])
            q = svc.question(tok, vid, more=True)
            guard += 1
        if q is not None and q["kind"] in Q.VERDICT_KINDS:
            card_kind = q["kind"]
            c0 = time.perf_counter()
            card = svc.review_card(tok, vid, q["question_id"])
            c1 = time.perf_counter()
            frames = ([f for it in card.get("items", []) for f in it["frames"]] +
                      [f for p in card.get("people", []) for k in ("before", "after")
                       for f in p[k]["frames"]])
            IRS.crops(base["video"], frames)
            c2 = time.perf_counter()
            same = Q.SAME_THROUGHOUT if q["kind"] == Q.CONTINUITY else Q.NO_SWAP
            svc.answer(tok, vid, q["question_id"], same)
            svc.decisions(tok, vid)
            c3 = time.perf_counter()
            card_s, img_s, n_imgs, answer_s = c1 - c0, c2 - c1, len(frames), c3 - c2
    finally:
        import shutil
        shutil.rmtree(root, ignore_errors=True)
    frames = legacy["stats"]["frames"]
    mi = proc.memory_info()
    peak = getattr(mi, "peak_wset", None) or getattr(mi, "peak_rss", None) or mi.rss
    wall = base.get("wall_seconds")
    seconds = round(frames / fps, 1)
    before = wall + (t1 - t0) if wall else None
    return {
        "session": session, "frames": frames, "video_seconds": seconds,
        "perception_wall_seconds": wall,
        "production_post_pass_seconds": round(t1 - t0, 3),
        "hybrid_shadow_seconds": round(t3 - t2, 3),
        "hybrid_ms_per_frame": round(1000 * (t3 - t2) / frames, 3),
        "one_answer_resolve_seconds": round(t5 - t4, 3) if first else None,
        "crossing_events": len(events),
        "crossing_events_seconds": round(t7 - t6, 3),
        "resolve_with_events_seconds": round(t8 - t7, 3),
        "question_selection_seconds": round(t9 - t8, 4),
        "first_question_kind": q0 and q0["kind"],
        "review_card_kind": card_kind,
        "review_card_seconds": None if card_s is None else round(card_s, 3),
        "review_card_image_decode_seconds": None if img_s is None else round(img_s, 3),
        "review_card_pictures": n_imgs,
        "structure_answer_resolve_seconds": None if answer_s is None else round(answer_s, 3),
        "fps_without_hybrid": round(frames / before, 4) if before else None,
        "fps_with_hybrid": round(frames / (before + (t3 - t2)), 4) if before else None,
        "fps_drop": (round(1 - (before / (before + (t3 - t2))), 5) if before else None),
        "shadow_record": {k: (rec or {}).get(k) for k in ("content_sha256", "state_counts")},
        "peak_rss_mb": round(peak / 2 ** 20, 1),
        "torch_imported": "torch" in sys.modules,
        "cuda_initialised": bool("torch" in sys.modules and
                                 sys.modules["torch"].cuda.is_initialized()),
    }


def main() -> int:
    if len(sys.argv) > 2 and sys.argv[1] == "--one":
        print("RESULT " + json.dumps(one(sys.argv[2])), flush=True)
        return 0
    from src.identity.hybrid import config as HC
    pol = HC.load()["performance"]
    rows = []
    for s in SESSIONS:
        p = subprocess.run([sys.executable, "-X", "utf8", __file__, "--one", s], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        line = next((l for l in p.stdout.splitlines() if l.startswith("RESULT ")), None)
        if line is None:
            rows.append({"session": s, "error": (p.stderr or "")[-800:]})
            print(s, "FAILED", flush=True)
            continue
        r = json.loads(line[len("RESULT "):])
        long_ = r["video_seconds"] >= float(pol["long_video_seconds"])
        r["policy"] = ("LONG: fps_drop <= %s" % pol["long_video_max_fps_drop"] if long_ else
                       "SHORT: added seconds <= %s" % pol["short_video_max_added_seconds"])
        r["within_policy"] = ((r["fps_drop"] is not None and
                               r["fps_drop"] <= float(pol["long_video_max_fps_drop"]))
                              if long_ else
                              r["hybrid_shadow_seconds"] <= float(
                                  pol["short_video_max_added_seconds"]))
        rows.append(r)
        print(s, r["video_seconds"], "s video; hybrid adds", r["hybrid_shadow_seconds"], "s;",
              "fps drop", r["fps_drop"], "; one answer", r["one_answer_resolve_seconds"], "s;",
              "events", r["crossing_events"], r["crossing_events_seconds"], "s; card",
              r["review_card_kind"], r["review_card_seconds"], "s + pictures",
              r["review_card_image_decode_seconds"], "s; structure answer",
              r["structure_answer_resolve_seconds"], "s;",
              "rss", r["peak_rss_mb"], "MB; torch", r["torch_imported"], "; within",
              r["within_policy"], flush=True)
    out = {"schema": "hybrid_identity_performance/1",
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "policy": pol,
           "policy_status": "PROPOSED - declared in config/hybrid_identity.yaml before this "
                            "measurement; the owner approves it",
           "sessions": rows}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    print("written", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
