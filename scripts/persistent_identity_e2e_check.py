"""
Gate 11 - the user-confirmation fallback, end to end, through the real dashboard.

    python scripts/persistent_identity_e2e_check.py [--session upload_85833c4c32]

Headless (streamlit.testing AppTest) on the coach dashboard, section `identity`:
    1. no working copy yet -> "Run assisted identity" -> the persistent manager resolves the
       stored frame records (no perception re-run)
    2. the review shows uncertain segments with representative frames and player options
    3. an answer is chosen and confirmed -> appended to the store -> re-resolved
    4. the working copy now carries USER_CONFIRMED provenance for that segment, with the
       confirmation id and the frames that were shown
SANDBOX: the working copy and the confirmation store are TEMPORARY directories; the answer is
a TEST FIXTURE (`confirmed_by: e2e_test_fixture`, first option offered) and is never written to
the real store. The production analysis file is hashed before and after and must not change.
Writes outputs/player_identity_benchmark/persistent_e2e_check.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark", "persistent_e2e_check.json")


def sha(p):
    with open(p, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", default="upload_85833c4c32")
    a = ap.parse_args()
    from streamlit.testing.v1 import AppTest
    from src.identity import identity_confirmations as IC
    from streamlit_app.services import identity_review_service as IRS
    prod = os.path.join(ROOT, "outputs", "analysis", f"{a.session}.json")
    before = sha(prod)
    with open(prod, encoding="utf-8") as fh:
        analysis = json.load(fh)
    rec = {"session": a.session, "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "sandbox": True, "fixture_answer": "first option offered, confirmed_by "
           "e2e_test_fixture - a mechanism test, not an identity judgement", "steps": {}}
    with tempfile.TemporaryDirectory() as tmp:
        review_dir, store_dir = os.path.join(tmp, "review"), os.path.join(tmp, "store")
        IRS.REVIEW_DIR = review_dir
        IRS.CONFIRMATIONS_DIR = store_dir
        store = IC.ConfirmationStore(store_dir)
        app = os.path.join(ROOT, "streamlit_app", "dashboard", "app.py")

        def apptest():
            at = AppTest.from_file(app, default_timeout=900)
            at.query_params["section"] = "identity"
            at.session_state["analysis"] = analysis
            at.session_state["bd_section"] = "identity"
            return at
        at = apptest()
        at.run()
        run_btn = [b for b in at.button if b.key == "idr_run"]
        rec["steps"]["1_offer_to_run"] = {"ok": bool(run_btn) and not at.exception,
                                          "exceptions": [str(e.value)[:200]
                                                         for e in at.exception]}
        t0 = time.perf_counter()
        run_btn[0].click().run()
        rec["steps"]["1_resolve_seconds"] = round(time.perf_counter() - t0, 1)
        doc = IRS.review_resolution(analysis, review_dir)
        rv = IRS.review(doc) if doc else {}
        items = rv.get("items") or []
        rec["steps"]["2_review_shown"] = {
            "ok": doc is not None and bool(items) and not at.exception,
            "pending_segments": rv.get("pending_segments"), "items_offered": len(items),
            "player_options": [o["label"] for o in rv.get("player_options") or []],
            "frames_per_item": [len(it["representative_frames"]) for it in items][:5],
            "status_before": IRS.status_summary(doc) if doc else None,
            "exceptions": [str(e.value)[:200] for e in at.exception]}
        if not items:
            rec["final_status"] = "FAIL"
        else:
            at = apptest()
            at.run()
            first = items[0]
            radio = next(r for r in at.radio if r.key == "idr_choice")
            choice = list(radio.options)[0]
            radio.set_value(choice).run()
            next(t for t in at.text_input if t.key == "idr_who").set_value(
                "e2e_test_fixture").run()
            confirm = next(b for b in at.button if b.key == "idr_confirm")
            t0 = time.perf_counter()
            confirm.click().run()
            rec["steps"]["3_confirm_and_reresolve_seconds"] = round(time.perf_counter() - t0, 1)
            recs, bad = store.read(doc["player_identity"]["video_id"])
            after_doc = IRS.review_resolution(analysis, review_dir)
            row = next((e for e in after_doc["player_identity"]["track_map"]
                        if e["segment_id"] == first["track_segment_id"]), {})
            prov = row.get("provenance") or {}
            rec["steps"]["3_answer_stored"] = {
                "ok": len(recs) == 1 and not bad and
                recs[0]["track_segment_id"] == first["track_segment_id"] and
                recs[0]["presented_frames"] == [f["frame"] for f in
                                                first["representative_frames"]],
                "answer": {k: recs[0].get(k) for k in ("decision", "target_player_label",
                                                       "track_segment_id", "confirmed_by",
                                                       "presented_frames")} if recs else None}
            target = recs[0].get("target_player_id") if recs else None
            rec["steps"]["4_applied"] = {
                "ok": prov.get("source") in ("USER_CONFIRMED", "USER_IGNORED") and
                prov.get("confirmation_id") == (recs[0]["confirmation_id"] if recs else None)
                and (target is None or prov.get("player_id") == target),
                "chosen_player_id": target, "resulting_player_id": prov.get("player_id"),
                "segment": first["track_segment_id"], "provenance": prov,
                "status_after": IRS.status_summary(after_doc),
                "exceptions": [str(e.value)[:200] for e in at.exception]}
            rec["final_status"] = "PASS" if all(
                (v.get("ok") if isinstance(v, dict) else True)
                for v in rec["steps"].values()) else "FAIL"
    rec["production_analysis_untouched"] = sha(prod) == before
    if not rec["production_analysis_untouched"]:
        rec["final_status"] = "FAIL"
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, indent=1, default=str)
    print(json.dumps({k: rec[k] for k in ("final_status", "production_analysis_untouched")}),
          json.dumps(rec["steps"], default=str)[:1500])
    return 0 if rec["final_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
