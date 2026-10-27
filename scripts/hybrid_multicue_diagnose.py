"""
Write the multi-cue diagnostic records of a development clip, for the engineering page
(`?section=identity_diagnostics` of the coach dashboard).

    python scripts/hybrid_multicue_diagnose.py --clip upload_85833c4c32 --provider qwen

Resolves the clip with its cue index (scripts/hybrid_multicue_eval.py extract) and the
production fusion rules (cue proposals are NOT applied; a verified roster would be required),
so every record explains what the system decided and why it abstained. Writes
outputs/hybrid_identity/multicue/diagnostics/<clip>.<provider>.json. The read names in it are
personal data: the file is for engineers investigating a decision, and can be deleted at any
time (nothing reads it back into identity).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity.hybrid import config as HC                            # noqa: E402
from src.identity.hybrid import resolver as R                           # noqa: E402

OUT = os.path.join(ROOT, "outputs", "hybrid_identity", "multicue", "diagnostics")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", required=True)
    ap.add_argument("--provider", required=True, choices=("qwen", "easyocr"))
    args = ap.parse_args(argv)
    spec = importlib.util.spec_from_file_location(
        "ev", os.path.join(ROOT, "scripts", "hybrid_multicue_eval.py"))
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    if args.clip == ev.HBM.FINAL_TEST:
        raise SystemExit("the final-test clip is never read")
    idx = json.load(open(ev.index_path(args.clip, args.provider), encoding="utf-8"))
    m, _ = ev.B6.load(args.clip)
    cfg = HC.multi_cue_config({"enabled": True, "jersey_number": {"enabled": True},
                               "player_name": {"enabled": True}, "shoes": {"enabled": True}},
                              "benchmark")
    res = R.HybridIdentityResolver(ev.ABL.cfg_of("H_v4"), ev.PB.HB.raw_section())
    out = res.resolve(m, video_id=args.clip, cues={"index": idx, "cfg": cfg,
                                                   "purpose": "benchmark", "roster": None})
    h = out["hybrid"]
    doc = {"clip": args.clip, "provider": ev.PROVIDERS[args.provider],
           "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "note": "DEVELOPMENT clip; provider not approved (benchmark only); cue proposals "
                   "not applied; read names are personal data",
           "resolver_version": h.get("resolver_version"),
           "decisions_sha256": h.get("decisions_sha256"),
           "crossing_events": [{k: e.get(k) for k in ("event_id", "frames", "tracks",
                                                      "outcome", "outcome_source")}
                               for e in h.get("crossing_events") or []],
           "multi_cue": h.get("multi_cue")}
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"{args.clip}.{args.provider}.json")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, default=str)
    mc = doc["multi_cue"] or {}
    print(json.dumps({"decisions": len(mc.get("diagnostics") or []),
                      "events": len(mc.get("events") or {}),
                      "cut_links": len(mc.get("cut_links") or []),
                      "possible_false_merges": len(mc.get("identity_checks") or [])}))
    print("written", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
