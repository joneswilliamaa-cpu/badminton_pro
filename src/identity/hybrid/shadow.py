"""
Shadow mode and the runtime hook (brief sections 1, 33, 39).

    after_identity(analysis)   called by scripts/analyse_video.py after the production identity
                               post-pass. OFF: returns None and does nothing at all. SHADOW /
                               HYBRID (and a refused PRODUCTION): runs the hybrid layer with no
                               user answers, compares it with the production (legacy) identity
                               and writes outputs/hybrid_identity/shadow/<video_id>.json. The
                               analysis it is given is never modified, so production analytics
                               and everything a user sees stay exactly as they were.
    run_shadow(...)            the comparison itself (also used by the benchmark and the CLI)

A shadow record is reproducible: its content_sha256 covers everything except timings and the
time it was written, so two runs on the same input, configuration and code give the same hash.
"""
from __future__ import annotations

import collections
import io
import json
import os
import time
from typing import Any, Dict, Optional, Tuple

from src.identity import player_identity as PI
from src.identity.hybrid import config as HC
from src.identity.hybrid import questions as Q
from src.identity.hybrid import resolver as R

SHADOW_SCHEMA = "hybrid_shadow/1"


def production_identity_section() -> Dict[str, Any]:
    """config/player_identity.yaml's section, read as written (the hybrid layer runs its base
    stack in mode `persistent`; the production mode itself is never changed)."""
    import yaml
    path = os.path.join(HC.ROOT, "config", "player_identity.yaml")
    with io.open(path, encoding="utf-8") as fh:
        return dict((yaml.safe_load(fh) or {}).get("player_identity") or {})


def load_manager(jsonl: str, video_path: Optional[str], base_cfg: Dict[str, Any]
                 ) -> Tuple[Any, str, float]:
    """The identity manager for one analysis, built exactly as the production post-pass builds
    it (records, then one appearance decode). Perception is never re-run."""
    from src.components import player_identity as CPI
    from src.identity import player_identity_io as IO
    rec = CPI.first_record(jsonl) or {}
    video_id = str(rec.get("video_id") or os.path.splitext(os.path.basename(jsonl))[0])
    fps = CPI.video_fps(jsonl, video_path)
    cfg = dict(base_cfg, mode=PI.MODE_PERSISTENT)
    m = IO.manager_from_records(IO.iter_jsonl(jsonl), cfg, video_id, fps)
    IO.add_appearance(m, video_path)
    return m, video_id, fps


def compare(legacy: Optional[Dict[str, Any]], hybrid: Dict[str, Any], m) -> Dict[str, Any]:
    """Observation by observation: what the production identity and the hybrid layer each
    assign. Player numberings differ, so the two are aligned by the one-to-one mapping that
    maximises co-assigned observations. Both sides are model output: a disagreement is a
    RISK INDICATOR, not an error count."""
    if not legacy:
        return {"status": "NO_PRODUCTION_RESOLUTION"}
    rl, rh = PI.Resolution(legacy), PI.Resolution(hybrid)
    pairs, n = [], 0
    only_l = only_h = neither = 0
    for t, obs in m.tracks.items():
        for o in obs:
            if not o.real:
                continue
            n += 1
            a, b = rl.player_id(t, o.frame), rh.player_id(t, o.frame)
            if a and b:
                pairs.append((a, b))
            elif a:
                only_l += 1
            elif b:
                only_h += 1
            else:
                neither += 1
    cnt = collections.Counter(pairs)
    mapping: Dict[str, str] = {}
    if cnt:
        import numpy as np
        from scipy.optimize import linear_sum_assignment
        la = sorted({a for a, _ in cnt})
        lb = sorted({b for _, b in cnt})
        M = np.zeros((len(la), len(lb)))
        for (a, b), k in cnt.items():
            M[la.index(a), lb.index(b)] = k
        r, c = linear_sum_assignment(-M)
        mapping = {la[i]: lb[j] for i, j in zip(r, c) if M[i, j] > 0}
    agree = sum(k for (a, b), k in cnt.items() if mapping.get(a) == b)
    both = sum(cnt.values())
    return {"real_observations": n, "assigned_by_both": both, "agree_after_mapping": agree,
            "disagree_after_mapping": both - agree, "production_only": only_l,
            "hybrid_only": only_h, "neither": neither,
            "production_coverage": round((both + only_l) / n, 4) if n else None,
            "hybrid_coverage": round((both + only_h) / n, 4) if n else None,
            "note": "both sides are model output; disagreement is a risk indicator, never an "
                    "error count"}


def run_shadow(m, video_id: str, legacy: Optional[Dict[str, Any]], hcfg: Dict[str, Any],
               base_cfg: Dict[str, Any], out_dir: Optional[str] = None,
               rollout_note: Optional[str] = None) -> Dict[str, Any]:
    t0 = time.perf_counter()
    res = R.HybridIdentityResolver(hcfg, base_cfg)
    doc = res.resolve(m, video_id=video_id, rollout=HC.SHADOW)
    dt = time.perf_counter() - t0
    hyb = doc["hybrid"]
    q = Q.next_question(hyb, set(), {}, 0, hcfg)
    needs = [d for d in hyb["decisions"] if d["state"] in (
        "NEEDS_CONFIRMATION", "NEW_TRACK_CANDIDATE") and d["observations"] >=
        int(hcfg["policy"]["min_question_observations"])]
    rec: Dict[str, Any] = {
        "schema": SHADOW_SCHEMA, "video_id": video_id, "rollout": HC.SHADOW,
        "rollout_note": rollout_note, "config_digest": hyb["config_digest"],
        "base_config_digest": hyb["base_config_digest"],
        "code_fingerprint": hyb["code_fingerprint"], "decisions_sha256": hyb["decisions_sha256"],
        "state_counts": hyb["state_counts"], "state_observations": hyb["state_observations"],
        "identity_segments_split": hyb["identity_segments_split"],
        "comparison_with_production": compare(legacy, doc, m),
        "confirmation_opportunities": {
            "first_question": None if q is None else q["kind"],
            "segments_that_could_need_a_question": len(needs),
            "observations_in_them": sum(d["observations"] for d in needs)},
        "production_analysis_modified": False,
    }
    rec["content_sha256"] = R._sha(rec)
    try:
        from src.identity.hybrid import telemetry as TM
        rec["telemetry"] = TM.log_resolution(hyb, where="shadow")
    except Exception:                                                     # noqa: BLE001
        pass
    frames = max(1, getattr(m, "frames_ingested", 0) or 1)
    rec["latency"] = {"hybrid_resolve_seconds": round(dt, 3),
                      "ms_per_frame": round(1000.0 * dt / frames, 3)}
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in video_id)
        path = os.path.join(out_dir, f"{safe}.json")
        # atomic: an interrupted job leaves the previous record or none, never half a file
        tmp = f"{path}.{os.getpid()}.tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(dict(rec, written_at=time.strftime("%Y-%m-%dT%H:%M:%S")), fh, indent=1,
                      default=str)
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:                  # Windows: a reader holds the file
                if attempt == 4:
                    raise
                time.sleep(0.05 * (attempt + 1))
        rec["path"] = path
    return rec


def after_identity(analysis: Dict[str, Any], hcfg: Optional[Dict[str, Any]] = None,
                   out_dir: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The hook. OFF -> None, nothing read, nothing written. Never raises into the caller: a
    failing shadow run must not fail the analysis it shadows."""
    try:
        hcfg = hcfg or HC.load()
    except HC.HybridConfigError as exc:
        print(f"[hybrid identity] configuration refused, hybrid layer not run: {exc}",
              flush=True)
        return None
    if hcfg.get("instance") == "trial":
        # a trial process (HYBRID_IDENTITY_CONFIG) passes that variable to the analyses it
        # launches; a trial never hooks an analysis - its only data is its own item set
        return None
    roll, why = HC.effective_rollout(hcfg)
    if roll == HC.OFF:
        return None
    try:
        base = production_identity_section()
        m, vid, _ = load_manager(analysis["jsonl"], analysis.get("video"), base)
        return run_shadow(m, vid, analysis.get("player_identity"), hcfg, base,
                          out_dir or os.path.join(HC.store_root(hcfg), "shadow"), why)
    except Exception as exc:                                              # noqa: BLE001
        print(f"[hybrid identity] shadow run failed, production unaffected: "
              f"{type(exc).__name__}: {exc}", flush=True)
        try:
            from src.identity.hybrid import telemetry as TM
            TM.emit("shadow_failed", 40, error=type(exc).__name__)
        except Exception:                                                 # noqa: BLE001
            pass
        return {"status": "SHADOW_FAILED", "error": f"{type(exc).__name__}: {exc}"}
