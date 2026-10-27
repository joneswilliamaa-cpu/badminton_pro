"""
Baseline record taken BEFORE the multi-cue identity work changes anything.

    python scripts/hybrid_multicue_baseline.py [--out outputs/hybrid_identity/multicue/baseline.json]

Records: git commit and dirty-entry count; sha256 of the production and identity configuration;
the event_identity contract keys (from a real legacy resolution); the legacy identity output
digest of three stored analyses (wall-clock fields excluded, as in the isolation check); the
current release-gate statuses; every identity-related model checkpoint with its registry
licence and approval; the hardware. Read-only on everything it inspects.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CONFIGS = ["config/player_identity.yaml", "config/hybrid_identity.yaml",
           "config/hybrid_identity.trial.yaml", "config/unified_pipeline.yaml",
           "config/player_identity_reid.yaml", "config/player_identity_jersey.yaml",
           "config/reviewer_registry.json", "config/hybrid_identity_owner_decisions.json",
           "config/footage_rights_declaration.json", "config/first_party_recording_consent.json"]


def sha(p):
    h = hashlib.sha256()
    with open(os.path.join(ROOT, p), "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git(*a):
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8").stdout.strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="outputs/hybrid_identity/multicue/baseline.json")
    args = ap.parse_args(argv)
    import yaml
    spec = importlib.util.spec_from_file_location(
        "iso", os.path.join(ROOT, "scripts", "hybrid_trial_isolation_check.py"))
    iso = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(iso)
    rec = {"recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "git": {"head": git("rev-parse", "HEAD"),
                   "dirty_entries": len(git("status", "--porcelain").splitlines())},
           "config_sha256": {p: sha(p) for p in CONFIGS if os.path.exists(os.path.join(ROOT, p))}}
    pi = yaml.safe_load(open(os.path.join(ROOT, "config/player_identity.yaml"),
                             encoding="utf-8"))["player_identity"]
    hy = yaml.safe_load(open(os.path.join(ROOT, "config/hybrid_identity.yaml"),
                             encoding="utf-8"))["persistent_identity"]
    rec["production"] = {"player_identity.mode": pi.get("mode"),
                         "hybrid.enabled": hy.get("enabled"), "hybrid.rollout": hy.get("rollout"),
                         "crossing_resolution.enabled":
                             hy["policy"]["crossing_resolution"].get("enabled")}
    # the event_identity contract, read from a real legacy resolution
    from src.components import player_identity as CPI
    from src.config_validation import resolve_player_identity_config
    from src.identity import player_identity as PI
    ic = resolve_player_identity_config(yaml.safe_load(open(
        os.path.join(ROOT, "config/unified_pipeline.yaml"), encoding="utf-8")))
    a = json.load(open(os.path.join(ROOT, "outputs/analysis/upload_7e2d2e46f0.json"),
                       encoding="utf-8"))
    doc = CPI.resolve_jsonl(a["jsonl"], a.get("video"), ic)
    first = doc["track_map"][0]
    keys = sorted(PI.Resolution(doc).event_identity(first["track_id"], first["start_frame"]))
    rec["contracts"] = {"event_identity_keys": keys, "identity_hierarchy":
                        "track_id -> track_segment_id -> identity_segment_id -> player_id"}
    rec["legacy_output_digests"] = iso.legacy_digests()
    rd = json.load(open(os.path.join(ROOT, "outputs/hybrid_identity/HYBRID_READINESS.json"),
                        encoding="utf-8"))
    rec["release_gates"] = {"status": rd["status"],
                            "gates": {g["id"]: g["status"] for g in rd["gates"]}}
    models = []
    for reg, key in (("config/player_identity_reid.yaml", "models"),
                     ("config/player_identity_jersey.yaml", "providers")):
        for e in (yaml.safe_load(open(os.path.join(ROOT, reg), encoding="utf-8")) or {}).get(
                key) or []:
            ck = e.get("checkpoint")
            models.append({"name": e.get("name"), "registry": reg, "kind": e.get("kind"),
                           "licence": e.get("license"),
                           "approval": (e.get("approval") or {}).get("status"),
                           "checkpoint_present": bool(ck and os.path.exists(
                               os.path.join(ROOT, ck))) if ck else None})
    rec["models"] = models
    try:
        import torch
        gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
        vram = round(torch.cuda.get_device_properties(0).total_memory / 2 ** 30, 1) \
            if gpu else None
    except Exception:                                                     # noqa: BLE001
        gpu, vram = None, None
    rec["hardware"] = {"platform": platform.platform(), "python": sys.version.split()[0],
                       "cpu_count": os.cpu_count(), "gpu": gpu, "gpu_memory_gib": vram}
    out = os.path.join(ROOT, args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(rec, fh, indent=1, default=str)
    print(json.dumps(rec, indent=1, default=str)[:5000])
    print("written", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
