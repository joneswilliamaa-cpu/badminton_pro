"""
Documented amendments of the V3 / V4 / V5 registrations and the V5.1 protocol for the shared
identity files the persistent-identity work changed.

    python scripts/persistent_identity_amend.py

Each amendment records the file, the previous and the new sha256, WHAT changed, WHY, and the
EVIDENCE that every earlier mode is unaffected: `persistent_reproduction.json` must say ALL
IDENTICAL (legacy, V3, V4, V5, every V5.1 arm, every V6 arm and every V6-P arm reproduce their
stored benchmark resolutions) AND must have been produced from the very file hashes being
amended to. It refuses otherwise - an amendment for a hash the reproduction never ran on would
be a note, not a control. Appended once per (registration, file, new hash).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark")
REPRO = os.path.join(OUT, "persistent_reproduction.json")

CHANGES = {
    "src/identity/player_identity.py":
        "mode `persistent` (MODE_PERSISTENT, version persistent; V4 logic inside a shot and "
        "cross-cut like V6-P): the `persistent` configuration section with its validation "
        "(_check_persistent; _derive_persistent makes its mechanism switches KILL switches "
        "for the V5.1 / V6-P keys they govern and its two model switches authoritative), "
        "finalize() dispatching to persistent_identity_manager.resolve_cross_cut and adding a "
        "`persistent` block, `provenance` on the track_map row, fork() carrying the person's "
        "answers, and _participants() making a player a person confirmed a participant - ALL "
        "FOR MODE persistent ONLY. No legacy / V3 / V4 / V5 / V5.1 / V6 / V6-P code path or "
        "value changed.",
    "config/player_identity.yaml":
        "a documented `persistent:` section (read only by mode persistent) and the mode "
        "comment; default mode stays legacy; no other value changed.",
    "src/components/player_identity.py":
        "`--identity-mode persistent` accepted (IDENTITY_MODE_CHOICES).",
    "src/identity/player_identity_overlay.py":
        "rows carrying provenance (mode persistent) are drawn as PLAYER_N / ID: <category> / "
        "SRC: <source> [/ REASON]; an uncertain player is never drawn as identified. Rows of "
        "every other mode are drawn exactly as before. Read-only.",
}
WHY = ("the persistent player identity brief: a persistent identity MANAGER (mode "
       "`persistent`) beside an unchanged legacy, V3, V4, V5, V5.1, V6 and V6-P - V6-P's "
       "automatic stages plus user-confirmed anchors, per-decision provenance, confidence "
       "categories and a review queue")


def sha(p: str) -> str:
    with io.open(os.path.join(ROOT, p), "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def load(p: str):
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def save(p: str, d) -> None:
    with io.open(p, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, default=str)


def amend(base: dict, ams: list, evidence: str, now: str, earlier: list = ()) -> list:
    """`earlier`: amendments other phases already recorded in the same registration - a hash
    one of them covers is not this work's change and is never re-recorded as one."""
    added = []
    for f, change in CHANGES.items():
        if f not in base:
            continue
        allowed = [base[f]] + [a["to_sha256"] for a in list(earlier) + list(ams)
                               if a["file"] == f]
        new = sha(f)
        if new in allowed:
            continue
        ams.append({"at": now, "file": f, "from_sha256": allowed[-1], "to_sha256": new,
                    "change": change, "why": WHY, "evidence": evidence})
        added.append(f)
    return added


def main() -> int:
    if not os.path.exists(REPRO):
        raise SystemExit("REFUSED: run scripts/persistent_identity_reproduce.py first")
    rep = load(REPRO)
    if not rep.get("all_identical"):
        raise SystemExit(f"REFUSED: not every earlier mode reproduces: {rep.get('differences')}")
    ran_on = rep.get("file_hashes") or {}
    stale = [f for f in CHANGES if os.path.exists(os.path.join(ROOT, f)) and
             ran_on.get(f) != sha(f)]
    if stale:
        raise SystemExit(f"REFUSED: the reproduction did not run on the current {stale} - "
                         "re-run scripts/persistent_identity_reproduce.py")
    unverified = rep.get("provider_unavailable") or 0
    evidence = (f"persistent_reproduction.json ({rep.get('measured_at')}): "
                f"{rep.get('comparisons')} comparisons over "
                f"{', '.join(sorted(rep.get('clips') or {}))} - legacy, v3_rejected, V4, V5, "
                "every V5.1 arm, every V6 arm and every V6-P arm (P0-P3, V6, V6_D) identical "
                "to the stored benchmark resolutions (track map: track, segment, frame range, "
                "player id, canonical state, method, reason; and the participant set), run on "
                "exactly these file hashes. V3 on heldout_compilation_560 not comparable." +
                (f" {unverified} provider-dependent comparisons NOT verified (provider "
                 "unreachable)." if unverified else "") + " Plus the identity test modules.")
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    touched = 0
    for reg_name in ("V3_PREREGISTRATION.json", "V4_PREREGISTRATION.json",
                     "V5_PREREGISTRATION.json", "V6_PREREGISTRATION.json"):
        path = os.path.join(OUT, reg_name)
        if not os.path.exists(path):
            print(f"{reg_name}: absent (never frozen) - nothing to amend")
            continue
        reg = load(path)
        added = amend(reg.get("hashes") or {}, reg.setdefault("amendments", []), evidence, now)
        save(path, reg)
        touched += len(added)
        print(f"{reg_name} amended:", added or "nothing to amend")
    proto_path = os.path.join(OUT, "V5_1_PROTOCOL.json")
    if os.path.exists(proto_path):
        proto = load(proto_path)
        base = proto.get("hashes_at_selection") or proto.get("hashes") or {}
        earlier = [a for k, v in proto.items() if k.endswith("amendments") and
                   k != "persistent_amendments" for a in v]
        added = amend(base, proto.setdefault("persistent_amendments", []), evidence, now,
                      earlier)
        save(proto_path, proto)
        touched += len(added)
        print("V5_1_PROTOCOL.json persistent amendments:", added or "nothing to amend")
    print(f"\n{touched} amendment(s) recorded")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
