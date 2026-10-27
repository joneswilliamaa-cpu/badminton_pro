"""
Documented amendments of the V3 / V4 / V5 registrations, the V5.1 protocol and (if it exists)
the V6 registration, for the shared identity files the production-candidate work changed.

    python scripts/player_identity_production_amend.py

Each amendment records the file, the previous and the new sha256, WHAT changed, WHY, and the
EVIDENCE that every earlier mode is unaffected: `production_reproduction.json` must say ALL
IDENTICAL (legacy, V3, V4, V5, every V5.1 arm and every V6 arm reproduce their stored
benchmark resolutions). It refuses otherwise - which is the point. An amendment that could be
recorded without the reproduction passing would be a note, not a control.

An amendment is appended once per (registration, file, new hash), so re-running is safe.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark")
REPRO = os.path.join(OUT, "production_reproduction.json")

CHANGES = {
    "src/identity/player_identity.py":
        "mode `v6_production` (MODE_V6P, version v6_production; V4 logic inside a shot and "
        "cross-cut like V5, as V6 has): the `v6_production` configuration section with its "
        "validation (_check_v6_production, routed through _merge_two_level), finalize() "
        "dispatching to player_identity_production.resolve_cross_cut, `purity` on the "
        "track_map row FOR MODE v6_production ONLY, and a new read-side accessor "
        "Resolution.event_contract (the five-field contract). "
        "event_identity KEEPS its four keys unchanged - several frozen phases assert that "
        "shape, so the fifth field is published beside it rather than added to it. No "
        "legacy / V3 / V4 / V5 / V5.1 / V6 code path or value changed.",
    "config/player_identity.yaml":
        "a documented `v6_production:` section (read only by mode v6_production) with the "
        "purity thresholds, the privilege switches and the jersey cost rules; default mode "
        "stays legacy; no other value changed.",
    "src/components/player_identity.py":
        "`--identity-mode v6_production` accepted (IDENTITY_MODE_CHOICES).",
    "src/identity/player_identity_overlay.py":
        "the debug overlay prints the SEGMENT id beside the tracker and player ids, and the "
        "purity state when purity is not positively established. Read-only: it reads a "
        "finished resolution and returns a new image, so it cannot alter inference.",
    "streamlit_app/services/player_identity_service.py":
        "event_contract(): the five-field downstream contract in one place, so a consumer "
        "needing the whole contract does not reassemble it from owner_key plus a second "
        "lookup. owner_key / player_for_event / player_shot_counts unchanged.",
    "streamlit_app/services/contact_identity_service.py":
        "contact rows and rally sequence steps carry track_segment_id (and the rally steps "
        "now also the confidence and identity state they were missing). A contact belongs to "
        "a SEGMENT of a track: two contacts on one tracker id can belong to two people.",
    "scripts/analyse_video.py":
        "`--identity-mode v6_production` accepted.",
}
WHY = ("the production-grade player identity brief: V6-P is a new opt-in mode beside an "
       "unchanged legacy, V3, V4, V5, V5.1 and V6, adding track purity as a first-class "
       "component so that a tracking unit which may be two people cannot name a player, "
       "anchor an exclusion, or (on adverse evidence) write a gallery - the F-V6-1 failure")


def sha(p: str) -> str:
    with io.open(os.path.join(ROOT, p), "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def load(p: str):
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def save(p: str, d) -> None:
    with io.open(p, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, default=str)


def amend(base: dict, ams: list, evidence: str, now: str) -> list:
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
    return added


def main() -> int:
    if not os.path.exists(REPRO):
        raise SystemExit(f"REFUSED: {os.path.relpath(REPRO, ROOT)} does not exist - run "
                         "scripts/player_identity_production_reproduce.py first")
    rep = load(REPRO)
    if not rep.get("all_identical"):
        raise SystemExit("REFUSED: production_reproduction.json does not show every earlier "
                         f"mode reproducing exactly: {rep.get('differences')}")
    clips = ", ".join(sorted(rep.get("clips") or {}))
    unverified = sorted({f"{c}/{t}" for c, r in (rep.get("clips") or {}).items()
                         for t, v in r.items() if v.get("status") == "PROVIDER_UNAVAILABLE"})
    evidence = (f"production_reproduction.json: {rep.get('comparisons')} comparisons over "
                f"{clips} - legacy, v3_rejected, V4, V5, every V5.1 arm (A_legacy, V4, V5, "
                "B-F; E = V5.1 as shipped) and every V6 arm (A_legacy, V4, V5, A_V5_1, B-E) "
                "are identical to the stored benchmark resolutions (track map: track, "
                "segment, frame range, player id, canonical state, method, reason; and the "
                "participant set). V3 on heldout_compilation_560 not comparable (other "
                "perception run)." +
                (f" NOT verified, provider unreachable: {', '.join(unverified)}."
                 if unverified else "") +
                " Plus the identity test modules.")
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    touched = 0
    for reg_name in ("V3_PREREGISTRATION.json", "V4_PREREGISTRATION.json",
                     "V5_PREREGISTRATION.json", "V6_PREREGISTRATION.json"):
        path = os.path.join(OUT, reg_name)
        if not os.path.exists(path):
            print(f"{reg_name}: absent (never frozen) - nothing to amend")
            continue
        reg = load(path)
        ams = reg.setdefault("amendments", [])
        added = amend(reg.get("hashes") or {}, ams, evidence, now)
        save(path, reg)
        touched += len(added)
        print(f"{reg_name} amended:", added or "nothing to amend")
    proto_path = os.path.join(OUT, "V5_1_PROTOCOL.json")
    if os.path.exists(proto_path):
        proto = load(proto_path)
        ams = proto.setdefault("production_amendments", [])
        base = proto.get("hashes_at_selection") or proto.get("hashes") or {}
        added = amend(base, ams, evidence, now)
        save(proto_path, proto)
        touched += len(added)
        print("V5_1_PROTOCOL.json production amendments:", added or "nothing to amend")
    print(f"\n{touched} amendment(s) recorded")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
