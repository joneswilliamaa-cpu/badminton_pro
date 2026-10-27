"""
Evaluate player identity against frozen HUMAN ground truth (reports/HYBRID_IDENTITY_GROUND_TRUTH_WORKFLOW.md).

    python scripts/hybrid_human_eval.py freeze-config
    python scripts/hybrid_human_eval.py evaluate --dataset <dir> --split CALIBRATION|FINAL_TEST
                                                --sources <sources.json> [--statements <file>]
                                                [--cue-index-dir <dir>]

MODES (never mixed; each reported on its own)
  legacy      the production identity (player_identity mode legacy)
  shadow      the hybrid layer's automatic identities with multi-cue evidence computed but NOT
              applied (production fusion rules); cue reads, crossing proposals and cut links are
              scored as diagnostics
  assisted    the hybrid layer after REAL users' answers (`--statements`, exported from the
              hybrid store); without real answers: NOT_EVALUATED - a simulated user is never
              used here
  automatic   the hybrid layer with cue proposals APPLIED (a proposed automatic mode):
              evaluated for engineering on CALIBRATION; on FINAL_TEST only as frozen in the
              evaluation configuration

PROTOCOL
  * the evaluation configuration (cue rules, metric parameters, mode definitions) is FROZEN
    before any final-test run (`freeze-config`; never overwritten);
  * final-test runs are logged append-only (outputs/hybrid_identity/human_eval/runs.jsonl); a
    final-test run with a configuration different from the first one is refused - thresholds
    are never tuned on the final test;
  * a TEST_ONLY dataset (test principals, a sandbox store) is never a final test;
  * every source must match the frame records pinned in its GT manifest (perception_sha256).
`sources.json`: {"<video_id>": {"jsonl": "<frame records>", "video": "<video file>"}}.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity.hybrid import config as HC                            # noqa: E402
from src.identity.hybrid import human_eval as HE                        # noqa: E402
from src.identity_gt import eval_dataset as DS                          # noqa: E402

OUT_DIR = os.path.join(ROOT, "outputs", "hybrid_identity", "human_eval")
CONFIG = os.path.join(OUT_DIR, "eval_config.json")
RUNS = os.path.join(OUT_DIR, "runs.jsonl")
MODES = ("legacy", "shadow", "assisted", "automatic")


def _sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def default_config():
    return {"schema": "hybrid_identity_human_eval_config/1",
            "metrics": {"min_obs": 15, "crossing_window_frames": 45, "cut_window_frames": 300,
                        "strata": {"height_px": [100, 150, 200, 300],
                                   "sharpness": [60, 150, 400], "coverage": [0.05, 0.25]}},
            "multi_cue_shadow": HC.multi_cue_config({"enabled": True,
                                                     "jersey_number": {"enabled": True},
                                                     "player_name": {"enabled": True},
                                                     "shoes": {"enabled": True}}, "identity"),
            "automatic_mode": None,
            "note": "automatic_mode null: no proposed automatic mode is frozen for the final "
                    "test; it may be evaluated on CALIBRATION only"}


def cmd_freeze(path=CONFIG):
    if os.path.exists(path):
        print(f"refused: {path} is frozen; a new configuration is a new file")
        return 2
    cfg = default_config()
    cfg["frozen_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    cfg["code_fingerprint"] = HC.code_fingerprint()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(cfg, fh, indent=1, sort_keys=True)
    sha = _sha_file(path)
    with io.open(path + ".sha256", "w", encoding="utf-8") as fh:
        fh.write(sha + "\n")
    print("frozen", path, sha[:16])
    return 0


def check_protocol(man, split, config_path=CONFIG, runs_path=RUNS, allow_test=False):
    """-> config sha. Raises SystemExit with the reason when the run is not allowed."""
    if split not in DS.SPLITS:
        raise SystemExit(f"split must be one of {DS.SPLITS}")
    if man["status"] != "HUMAN_GROUND_TRUTH" and not allow_test:
        raise SystemExit(f"refused: the dataset is {man['status']}, not human ground truth")
    if split == "FINAL_TEST" and man["status"] != "HUMAN_GROUND_TRUTH":
        raise SystemExit("refused: a TEST_ONLY dataset is never a final test")
    if not os.path.exists(config_path):
        if split == "FINAL_TEST":
            raise SystemExit("refused: freeze the evaluation configuration before the final "
                             "test (python scripts/hybrid_human_eval.py freeze-config)")
        return None
    sha = _sha_file(config_path)
    pinned = open(config_path + ".sha256").read().strip() if os.path.exists(
        config_path + ".sha256") else None
    if pinned and pinned != sha:
        raise SystemExit("refused: the frozen evaluation configuration was modified")
    if split == "FINAL_TEST" and os.path.exists(runs_path):
        for line in open(runs_path, encoding="utf-8"):
            r = json.loads(line)
            if r["split"] == "FINAL_TEST" and r["dataset"] == man["fingerprint"] and \
                    r["config_sha256"] != sha:
                raise SystemExit("refused: the final test was already evaluated with another "
                                 "configuration - thresholds are never tuned on it")
    return sha


def log_run(entry, runs_path=RUNS):
    os.makedirs(os.path.dirname(runs_path), exist_ok=True)
    with io.open(runs_path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")


def intervals_assign(decisions, states=("AUTO_CONFIRMED",)):
    by = {}
    for d in decisions:
        if d.get("player_id") and d.get("state") in states:
            by.setdefault(int(d["track_id"]), []).append(
                (int(d["frame_start"]), int(d["frame_end"]), d["player_id"]))

    def f(t, fr):
        for a, b, p in by.get(int(t), ()):
            if a <= fr <= b:
                return p
        return None
    return f


def evaluate_clip(labels, observations, modes):
    """`modes`: {name: {"assign": fn} | {"status": "NOT_EVALUATED", "why": ...}}"""
    out = {}
    for name, m in modes.items():
        if "assign" not in m:
            out[name] = {k: v for k, v in m.items()}
            continue
        out[name] = HE.identity_metrics(labels, observations, m["assign"])
        for k in ("crossings", "cues", "cut_links", "text", "timing", "questions"):
            if k in m:
                out[name][k] = m[k]
    return out


def shadow_cues(args, man, s, hres, m, vid, base0, labels, h):
    """Cue diagnostics of the shadow mode, scored only from an index made by an APPROVED
    provider and only against the dataset's adjudicated text truth."""
    d = getattr(args, "cue_index_dir", None)
    path = os.path.join(d, f"{s['video_id']}.json") if d else None
    if not path or not os.path.exists(path):
        return {"status": "NOT_EVALUATED", "why": "no cue index for this clip"}
    idx = json.load(open(path, encoding="utf-8"))
    if ((idx.get("providers") or {}).get("text") or {}).get("status") != "APPROVED":
        return {"status": "NOT_EVALUATED",
                "why": "the cue index was not made by an owner-approved provider"}
    cfg = HC.multi_cue_config({"enabled": True, "jersey_number": {"enabled": True},
                               "player_name": {"enabled": True}, "shoes": {"enabled": True}},
                              "identity")
    hc = hres.resolve(m, video_id=vid, base0=base0,
                      cues={"index": idx, "cfg": cfg, "purpose": "identity",
                            "roster": None})["hybrid"]
    mc = hc.get("multi_cue") or {}
    out = {"status": mc.get("status"), "applied": mc.get("applied"),
           "timing": idx.get("timing")}
    text = next((t for t in man["text_ground_truth"] if t["video_sha256"] ==
                 s["video_sha256"]), None)
    if text:
        tg = json.load(open(os.path.join(args.dataset, f"text_{text['clip_id']}.json"),
                            encoding="utf-8"))
        st = {"height": lambda r, o: HE.bin_of((r.get("quality") or {}).get("h"),
                                               [100, 150, 200, 300], "px"),
              "blur": lambda r, o: (o.get("conditions") or {}).get("blur") or "unknown",
              "occlusion": lambda r, o: (o.get("conditions") or {}).get("occlusion")
              or "unknown",
              "angle": lambda r, o: (o.get("conditions") or {}).get("angle") or "unknown"}
        out["text"] = {c: HE.text_metrics(tg["observations"], idx["reads"], c, st)
                       for c in ("jersey_number", "player_name")}
    else:
        out["text"] = {"status": "NOT_EVALUATED", "why": "no human text ground truth"}
    links = []
    for L in mc.get("cut_links") or []:
        def piece(x):
            sid, rng = x.split("@")
            a, b = (int(v) for v in rng.split("-"))
            return (int(sid[1:].split(".")[0]), a, b)
        links.append({"before": piece(L["before"]), "after": piece(L["after"])})
    out["cut_links"] = HE.cut_link_metrics(labels, links, [])
    return out


def cmd_evaluate(args) -> int:
    man = DS.load(args.dataset)
    cfg_sha = check_protocol(man, args.split, allow_test=args.allow_test_dataset)
    sources = json.load(open(args.sources, encoding="utf-8"))
    import yaml
    from src.components import player_identity as CPI
    from src.config_validation import resolve_player_identity_config
    from src.identity import player_identity as PI
    from src.identity.hybrid import resolver as R
    from src.identity.hybrid import shadow as SHD
    ic = resolve_player_identity_config(yaml.safe_load(open(
        os.path.join(ROOT, "config", "unified_pipeline.yaml"), encoding="utf-8")))
    statements = json.load(open(args.statements, encoding="utf-8")) if args.statements else {}
    res = {"dataset": man["fingerprint"], "dataset_status": man["status"], "split": args.split,
           "config_sha256": cfg_sha, "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "code_fingerprint": HC.code_fingerprint(), "clips": {}}
    for s in man["sessions"]:
        if s["split"] != args.split:
            continue
        src = sources.get(s["video_id"])
        mpath = os.path.join(man["store_root"], "manifests")
        entry = None
        for bv in os.listdir(mpath):
            mm = json.load(open(os.path.join(mpath, bv, "manifest.json"), encoding="utf-8"))
            entry = next((v for v in mm["videos"] if v["video_id"] == s["video_id"]), entry)
        if not src or not entry or _sha_file(src["jsonl"]) != entry["perception_sha256"]:
            res["clips"][s["video_id"]] = {"status": "SOURCE_NOT_VERIFIED"}
            continue
        labels = HE.Labels(DS.records_of(man, s["session_id"]))
        # manifest observations are [frame, x1, y1, x2, y2]: the frames the reviewers labelled
        obs = [(int(it["track_id"]), int(o[0]) if isinstance(o, (list, tuple)) else
                int(o["frame"]) if isinstance(o, dict) else int(o))
               for it in entry["items"] for o in it.get("observations") or []]
        legacy = PI.Resolution(CPI.resolve_jsonl(src["jsonl"], src.get("video"), ic))
        m, vid, _ = SHD.load_manager(src["jsonl"], src.get("video"),
                                     SHD.production_identity_section())
        hcfg = HC.load(override={"enabled": True, "rollout": "shadow"})
        hres = R.HybridIdentityResolver(hcfg, SHD.production_identity_section())
        base0 = hres.finalize(m, [])
        h = hres.resolve(m, video_id=vid, base0=base0)["hybrid"]
        modes = {"legacy": {"assign": lambda t, f: legacy.player_id(t, f)},
                 "shadow": {"assign": intervals_assign(h["decisions"])}}
        st = statements.get(s["video_id"])
        if st:
            ha = hres.resolve(m, video_id=vid, base0=base0, statements=st)["hybrid"]
            modes["assisted"] = {"assign": intervals_assign(
                ha["decisions"], ("AUTO_CONFIRMED", "USER_CONFIRMED")),
                "questions": {"answers": len(st)}}
        else:
            modes["assisted"] = {"status": "NOT_EVALUATED",
                                 "why": "no real user answers for this clip"}
        modes["automatic"] = {"status": "NOT_EVALUATED",
                              "why": "no proposed automatic mode is frozen (automatic_mode "
                                     "null); cue proposals need an approved provider and a "
                                     "human-label calibration"}
        crossings = HE.crossing_metrics(labels, h.get("crossing_events") or [], lambda ev: {
            "SAME_IDENTITY": HE.CONTINUE, "DIFFERENT_IDENTITIES": HE.SWAP}.get(ev["outcome"]))
        modes["shadow"]["crossings"] = crossings
        modes["shadow"]["cues"] = shadow_cues(args, man, s, hres, m, vid, base0, labels, h)
        res["clips"][s["video_id"]] = dict(evaluate_clip(labels, obs, modes),
                                           authorization=s["authorization"])
    if args.split == "FINAL_TEST":
        log_run({"split": args.split, "dataset": man["fingerprint"],
                 "config_sha256": cfg_sha, "at": res["measured_at"]})
    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, f"{args.split}_{man['fingerprint'][:16]}.json")
    with io.open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1, default=str)
    print("written", out)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    fz = sub.add_parser("freeze-config")
    fz.add_argument("--out", default=CONFIG)
    e = sub.add_parser("evaluate")
    e.add_argument("--dataset", required=True)
    e.add_argument("--split", required=True)
    e.add_argument("--sources", required=True)
    e.add_argument("--statements")
    e.add_argument("--cue-index-dir")
    e.add_argument("--allow-test-dataset", action="store_true",
                   help="tests only: evaluate a TEST_ONLY dataset on CALIBRATION")
    args = ap.parse_args(argv)
    return cmd_freeze(args.out) if args.cmd == "freeze-config" else cmd_evaluate(args)


if __name__ == "__main__":
    raise SystemExit(main())
