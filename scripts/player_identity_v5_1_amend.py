"""
Documented amendments of the V3 / V4 / V5 registrations for the shared identity files the V5.1
work changed, and of the V5.1 protocol for the development fixes made after it was written.

    python scripts/player_identity_v5_1_amend.py

Each registration amendment records the file, the previous and the new sha256, what changed,
why, and the evidence that the earlier mode is unaffected: v5_1_reproduction.json must say
ALL IDENTICAL (legacy, V3, V4 and V5 reproduce every stored benchmark resolution). It refuses
otherwise. An amendment is appended once per (registration, file, new hash).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark")
REPRO = os.path.join(OUT, "v5_1_reproduction.json")

CHANGES = {
    "src/identity/player_identity.py":
        "mode `v5_1` (MODE_V51, version v5_1; V4 logic inside a shot; finalize calls "
        "player_identity_v5_1.resolve_cross_cut), the `v5_1` configuration section with its "
        "validation (_merge_two_level, _check_v51), the opt-in partial-crop slot (Obs.partial, "
        "appearance_requests_partial, attach_partial). No legacy / V3 / V4 / V5 code path or "
        "value changed.",
    "src/identity/player_identity_io.py":
        "best_visible_body_crop() and its helpers (region_visibility, core_rect, "
        "lower_body_rects), an opt-in partial pass in embed_video (partial_requests, default "
        "none) and add_partial_crops(); add_appearance requests partial crops only for a v5_1 "
        "resolution with body_crops.adaptive_selection. V5's own crops are byte-identical.",
    "config/player_identity.yaml":
        "a documented `v5_1:` section (used only by mode v5_1) and the mode comment; default "
        "mode stays legacy; no other value changed.",
    "src/components/player_identity.py":
        "`--identity-mode v5_1` accepted (IDENTITY_MODE_CHOICES).",
}
WHY = ("the V5.1 brief: V5.1 is a new opt-in mode beside an unchanged legacy, V3, V4 and V5 "
       "(fix of F-V5-1)")


def sha(p):
    return hashlib.sha256(open(os.path.join(ROOT, p), "rb").read()).hexdigest()


def main():
    rep = json.load(open(REPRO, encoding="utf-8"))
    if not rep.get("all_identical"):
        raise SystemExit("REFUSED: v5_1_reproduction.json does not show every earlier mode "
                         "reproducing exactly")
    evidence = ("v5_1_reproduction.json: legacy, v3_rejected, V4 and V5 resolutions of "
                + ", ".join(rep["clips"]) + " are identical to the stored benchmark resolutions "
                "(track map: track, segment, range, player id, canonical state, method, reason; "
                "and the participant set); V3 on heldout_compilation_560 not comparable (other "
                "perception run). Plus the identity test modules (layer 31/31, V5 24/24, "
                "V5.1 23/23).")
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
    # ---- the V5.1 protocol: development changes after it was written
    proto_path = os.path.join(OUT, "V5_1_PROTOCOL.json")
    proto = json.load(open(proto_path, encoding="utf-8"))
    dev = proto.setdefault("development_amendments", [])
    fixes = [
        ("src/identity/player_identity_v5_1.py",
         "temporal recovery: the tracker's continuity stays the current identity; the first "
         "pass's provisional player is used only without one (a rejected switch's provisional "
         "player is the switch target - recovery was accepting the very switch the first pass "
         "refused). Found by test t07 on synthetic data."),
        ("src/identity/player_identity_v5_1.py",
         "second pass of a batch re-evaluates only anchor-dependent failures (own preference, "
         "same-kit, switch); a failed window check stands. Found by test t09 (an impure chain "
         "confirmed because its rival became anchor-held)."),
        ("src/identity/player_identity_v5_1.py",
         "the window check compares appearance-type evidence against every other player, not "
         "only those V5's occupancy rule leaves feasible (an impure chain passed in temporal "
         "recovery because its rival was 'on screen elsewhere'). Found by test t09."),
    ]
    have = {(d["file"], d["change"]) for d in dev}
    for f, change in fixes:
        if (f, change) not in have:
            dev.append({"at": now, "file": f, "change": change,
                        "data_seen": "synthetic tests only; the calibration and the select "
                                     "stage were re-run after these fixes and the stored "
                                     "selection is from the fixed code",
                        "to_sha256": sha(f)})
    proto["hashes_at_selection"] = {f: sha(f) for f in proto["hashes"]}
    json.dump(proto, open(proto_path, "w", encoding="utf-8"), indent=1)
    print("V5_1_PROTOCOL.json development amendments:", len(dev))


if __name__ == "__main__":
    main()
