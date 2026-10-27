"""
Documented amendments of the V3 / V4 / V5 registrations and the V5.1 protocol for the shared
identity files the V6 work changed.

    python scripts/player_identity_v6_amend.py

Each amendment records the file, the previous and the new sha256, what changed, why, and the
evidence that every earlier mode is unaffected: v6_reproduction.json must say ALL IDENTICAL
(legacy, V3, V4, V5 and every V5.1 arm reproduce their stored benchmark resolutions). It refuses
otherwise. An amendment is appended once per (registration, file, new hash).
"""
from __future__ import annotations

import hashlib
import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark")
REPRO = os.path.join(OUT, "v6_reproduction.json")

CHANGES = {
    "src/identity/player_identity.py":
        "mode `v6` (MODE_V6, version v6; V4 logic inside a shot, cross-cut like V5; finalize "
        "calls player_identity_v6.resolve_cross_cut), the `v6` configuration section with its "
        "validation (_check_v6; _merge_two_level now also checks a third level), fork() copies "
        "the V6 keyframe crops, Obs slots `facing` (BACK / FRONT from the shoulders, set at "
        "ingest, read only by V6) and `v6_reid`. No legacy / V3 / V4 / V5 / V5.1 code path or "
        "value changed.",
    "src/identity/player_identity_io.py":
        "add_identity_crops(): the V6 keyframe pass, only for a v6 resolution with a jersey or "
        "embedding source enabled; add_appearance calls it and requests V5.1 adaptive crops "
        "for v5_1 OR v6. Every earlier mode's crops are byte-identical.",
    "config/player_identity.yaml":
        "a documented `v6:` section (used only by mode v6, both sources off) and the mode "
        "comment; default mode stays legacy; no other value changed.",
    "src/components/player_identity.py":
        "`--identity-mode v6` accepted (IDENTITY_MODE_CHOICES).",
}
WHY = ("the V6 brief: V6 is a new opt-in mode beside an unchanged legacy, V3, V4, V5 and V5.1 "
       "(jersey-text and identity-embedding evidence across camera cuts)")


def sha(p):
    return hashlib.sha256(open(os.path.join(ROOT, p), "rb").read()).hexdigest()


def main():
    rep = json.load(open(REPRO, encoding="utf-8"))
    if not rep.get("all_identical"):
        raise SystemExit("REFUSED: v6_reproduction.json does not show every earlier mode "
                         "reproducing exactly")
    evidence = ("v6_reproduction.json: legacy, v3_rejected, V4, V5 and every V5.1 arm "
                "(A_legacy, V4, V5, B-F; E = V5.1 as shipped) of " + ", ".join(rep["clips"]) +
                " are identical to the stored benchmark resolutions (track map: track, segment, "
                "range, player id, canonical state, method, reason; and the participant set); "
                "V3 on heldout_compilation_560 not comparable (other perception run). Plus the "
                "identity test modules (v6_tests.json).")
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    for reg_name in ("V3_PREREGISTRATION.json", "V4_PREREGISTRATION.json",
                     "V5_PREREGISTRATION.json"):
        path = os.path.join(OUT, reg_name)
        reg = json.load(open(path, encoding="utf-8"))
        ams = reg.setdefault("amendments", [])
        added = []
        for f, change in CHANGES.items():
            if f not in reg["hashes"]:
                continue
            allowed = [reg["hashes"][f]] + [a["to_sha256"] for a in ams if a["file"] == f]
            new = sha(f)
            if new in allowed:
                continue
            ams.append({"at": now, "file": f, "from_sha256": allowed[-1], "to_sha256": new,
                        "change": change, "why": WHY, "evidence": evidence})
            added.append(f)
        json.dump(reg, open(path, "w", encoding="utf-8"), indent=1, default=str)
        print(reg_name, "amended:", added or "nothing to amend")
    # the V5.1 protocol (V5.1 was never frozen; its selection-time hashes are recorded)
    proto_path = os.path.join(OUT, "V5_1_PROTOCOL.json")
    proto = json.load(open(proto_path, encoding="utf-8"))
    ams = proto.setdefault("v6_amendments", [])
    base = proto.get("hashes_at_selection") or proto["hashes"]
    added = []
    for f, change in CHANGES.items():
        if f not in base:
            continue
        allowed = [base[f]] + [a["to_sha256"] for a in ams if a["file"] == f]
        new = sha(f)
        if new in allowed:
            continue
        ams.append({"at": now, "file": f, "from_sha256": allowed[-1], "to_sha256": new,
                    "change": change, "why": WHY, "evidence": evidence})
        added.append(f)
    json.dump(proto, open(proto_path, "w", encoding="utf-8"), indent=1)
    print("V5_1_PROTOCOL.json v6 amendments:", added or "nothing to amend")


if __name__ == "__main__":
    main()
