"""
Identity ground truth - regression guards for everything this layer must NOT change.

  r01  `Resolution.event_identity` still returns exactly its four frozen keys
  r02  production identity mode is still `legacy`
  r03  the GT package and its screen import no identity algorithm, dashboard or model
  r04  a complete sandbox run (manifest -> two reviews -> adjudication -> freeze) writes nothing
       outside its own temporary root: not the registry, not any existing annotation store,
       not the identity confirmation stores, not the real GT store
  r05  no identity layer has produced output for the final-test clip
  r06  the existing annotation services still expose their contracts

The existing annotation / ground-truth / identity test modules themselves are re-run and compared,
test by test, with the pre-change baseline by scripts/identity_gt_tests.py.
"""
from __future__ import annotations

import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import yaml                                                              # noqa: E402

import identity_gt_fixtures as F                                         # noqa: E402
from _runner import main                                                 # noqa: E402

WATCHED = [
    "config/reviewer_registry.json", "config/player_identity.yaml",
    "config/unified_pipeline.yaml", "annotations", "outputs/identity_confirmations",
    "outputs/identity_review", "outputs/identity_registry",
    "outputs/player_identity_benchmark/ground_truth", "outputs/external_validation",
    "artifacts/identity_ground_truth/store", "artifacts/identity_ground_truth/sessions",
]


def _snapshot():
    out = {}
    for rel in WATCHED:
        p = os.path.join(ROOT, rel)
        if os.path.isfile(p):
            st = os.stat(p)
            out[rel] = (st.st_size, st.st_mtime_ns)
        elif os.path.isdir(p):
            for dirpath, _, files in os.walk(p):
                for f in files:
                    q = os.path.join(dirpath, f)
                    try:
                        st = os.stat(q)
                    except OSError:
                        continue
                    out[os.path.relpath(q, ROOT)] = (st.st_size, st.st_mtime_ns)
        else:
            out[rel] = None
    return out


def test_r01_event_identity_keeps_four_keys():
    from src.identity import player_identity as PI
    doc = {"schema": PI.SCHEMA,
           "track_map": [{"track_id": 1, "start_frame": 0, "end_frame": 100,
                          "player_id": "P1", "association_confidence": 0.8,
                          "identity_state": "CONFIRMED"}],
           "players": [{"player_id": "P1", "participant": True}]}
    ev = PI.Resolution(doc).event_identity(1, 50)
    assert set(ev) == {"track_id", "player_id", "player_identity_confidence",
                       "identity_state"}, ev


def test_r02_production_identity_mode_is_legacy():
    with open(os.path.join(ROOT, "config", "player_identity.yaml"), encoding="utf-8") as fh:
        section = (yaml.safe_load(fh) or {}).get("player_identity") or {}
    assert section.get("mode") == "legacy", section.get("mode")


def test_r03_gt_layer_imports_no_identity_algorithm():
    from src.identity_gt import readiness as RD
    chk = RD.audit_check()["checks"][-1]
    assert chk["passed"], chk["detail"]


def test_r04_full_sandbox_run_touches_no_existing_store():
    before = _snapshot()
    w = F.World()
    try:
        s = w.session()
        F.locked(w, s, {it["item_id"]: F.whole(it, "PLAYER_1") for it in s["items"]},
                 {it["item_id"]: F.whole(it, "PLAYER_2") for it in s["items"]})
        w.svc.start_adjudication(w.admin, s["sid"])
        F.decide_all(w, s)
        w.svc.freeze(w.admin, s["sid"], "gt-r04")
    finally:
        w.close()
    after = _snapshot()
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    assert not changed, changed[:10]


def test_r05_no_identity_output_for_the_final_test_clip():
    hits = [p for p in glob.glob(os.path.join(ROOT, "outputs", "player_identity_benchmark",
                                              "*v4_test_compilation_900*"))
            if "resolution" in os.path.basename(p).lower()]
    assert not hits, hits


def test_r06_existing_annotation_contracts_still_exposed():
    from src.external_validation import annotation as EVA
    from streamlit_app.services import manual_stroke_annotation_service as MAN
    from streamlit_app.services import project_annotation_service as PRJ
    from streamlit_app.services import serve_annotation_service as SRV
    assert callable(EVA.record) and callable(EVA.ground_truth)
    assert callable(MAN.record_annotation) and callable(MAN.annotations)
    assert callable(PRJ.adjudicate) and callable(PRJ.second_review_packet)
    assert callable(SRV.record_decision)


if __name__ == "__main__":
    main(globals(), "identity_gt_regression")
