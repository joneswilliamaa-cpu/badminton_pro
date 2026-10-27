"""
One clip through mode v6_production, end to end, with the F-V6-1 chain inspected.

    python scripts/player_identity_production_smoke.py
    python scripts/player_identity_production_smoke.py --clip upload_0e46ae10d1

A development aid, not evidence: it resolves one clip and prints what the purity gate did.
The graded comparison against V5.1 / V6 is `scripts/player_identity_production_benchmark.py`.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                      # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B6 = _load("player_identity_v6_common")
B5, VB, HB = B6.B5, B6.VB, B6.B51.HB


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--clip", default="heldout_compilation_560")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

    m, _info = VB.load_clip(a.clip)
    f = m.fork(dict(HB.raw_section(), mode=PI.MODE_V6P))
    doc = f.finalize()
    v5 = doc.get("v5") or {}
    print("mode            ", doc.get("mode"), "| identity_version", doc.get("identity_version"))
    print("participants    ", doc["stats"]["participants"],
          "| tracklets", doc["stats"]["tracklets"],
          "| uncertainty_rate", doc["stats"]["uncertainty_rate"])
    print("decisions       ", json.dumps(v5.get("decisions") or {}))
    pur = v5.get("purity") or {}
    print("purity chains   ", json.dumps(pur.get("chain_states") or {}))
    print("purity segments ", json.dumps(pur.get("segment_states") or {}))
    print("withheld        ", json.dumps(pur.get("withheld") or {}))
    print("jersey cost     ", json.dumps((v5.get("v6_production") or {}).get("jersey_cost")
                                         or {}))
    print("timing          ", json.dumps(v5.get("timing") or {}))

    rows = [e for e in doc["track_map"] if (e.get("purity") or {}).get("chain")]
    print(f"\ntrack_map rows carrying purity: {len(rows)} of {len(doc['track_map'])}")
    for e in rows[:4]:
        p = e["purity"]
        print(f"  {e['segment_id']:<10} chain={p['chain']['purity_state']:<16} "
              f"seg={p['segment']['purity_state']:<16} "
              f"name={p['privileges']['may_name_player']} "
              f"gallery={p['privileges']['may_write_gallery']}")

    # the five-key downstream contract
    res = PI.Resolution(doc)
    e0 = next((e for e in doc["track_map"] if e.get("player_id")), doc["track_map"][0])
    ev = res.event_identity(e0["track_id"], e0["start_frame"])
    print("\nevent_identity  ", json.dumps(ev))
    assert set(ev) == {"track_id", "player_id", "player_identity_confidence",
                       "identity_state", "track_segment_id"}, ev

    # F-V6-1
    f61 = [e for e in doc["track_map"] if e["track_id"] == 33
           and e["start_frame"] <= 20770 <= e["end_frame"]]
    if f61:
        e = f61[0]
        print("\nF-V6-1 segment  ", e["segment_id"], "player", e.get("player_id"),
              "state", e.get("identity_state"), "canonical", e.get("canonical_state"))
        print("  purity        ", json.dumps(e.get("purity")))
        print("  cross_cut     ", json.dumps(e.get("cross_cut")))
        print("  intervals     ", json.dumps(e.get("intervals")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
