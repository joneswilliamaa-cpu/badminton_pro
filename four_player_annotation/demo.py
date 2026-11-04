"""
A SYNTHETIC world for trying the app and for its tests - never real data.

Everything is generated in a folder OUTSIDE the repository (the OS temp folder by default):

    synthetic_demo.mp4        96 drawn frames, 640 x 360 at 30 fps: four coloured "players"
                              and a "shuttle" dot. No person appears in it.
    analysis/                 AI outputs in the project's perception-record format, with three
                              AI contact events
    governance/               a temporary reviewer registry, permission ledger, contract
                              approval, rights declaration, consent record and rights-review
                              decision - written through the project's OWN governance code, so
                              the real gate is what decides. Invented identities only
                              (ann1, ann2, adj1, rev1, own1).
    owner_candidates.json     the owner-list entry for the synthetic video
    store.sqlite              a SYNTHETIC store (it refuses real annotations)

By default the rights decision clears ANNOTATION ONLY - not training - so the app shows the
difference. The governance logs live outside the repository, so the project's audit anchoring
never sees them.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from typing import Any, Dict, Optional, Sequence

from four_player_annotation import rights as R

W, H, FPS, N_FRAMES = 640, 360, 30, 96
CONTACTS = (20, 47, 74)
ISO = "2026-10-01T09:00:00+00:00"
REF = "synthetic-demo-world"
SESSION = "demo_session"
BOXES = {1: (230, 60, 270, 140), 2: (370, 60, 410, 140),      # far pair
         3: (180, 200, 250, 330), 4: (390, 200, 460, 330)}    # near pair


DEMO_DIR_ENV = "FOUR_PLAYER_ANNOTATION_DEMO_DIR"


def default_base() -> str:
    return os.environ.get(DEMO_DIR_ENV) or os.path.join(tempfile.gettempdir(),
                                                         "four_player_annotation_demo")


def _inside_repository(path: str) -> bool:
    """Inside the working copy, by the definition the project's audit anchoring uses: a
    governance log written there would be anchored into the user's REAL anchor journal. The
    app's own location is checked too, in case the app runs from a copy elsewhere."""
    from four_player_annotation import settings as S
    from src.stroke_temporal import audit_anchor as AA
    root = os.path.normcase(os.path.abspath(S.ROOT))
    return AA.inside_repository(path) or \
        os.path.normcase(os.path.abspath(path)).startswith(root + os.sep)


def _box_at(tid: int, f: int):
    x1, y1, x2, y2 = BOXES[tid]
    dx = int(12 * ((f % 40) / 40.0 - 0.5)) * (1 if tid % 2 else -1)
    return (x1 + dx, y1, x2 + dx, y2)


def _shuttle_at(f: int):
    phase = f % 27
    return (200 + 9 * phase, 120 + abs(13 - phase) * 6)


def _pose(box, conf=0.9):
    x1, y1, x2, y2 = box
    w, h, cx = x2 - x1, y2 - y1, (x1 + x2) / 2.0
    rel = [(0, .08), (-.05, .06), (.05, .06), (-.1, .07), (.1, .07), (-.25, .2), (.25, .2),
           (-.35, .35), (.35, .35), (-.4, .5), (.4, .5), (-.15, .55), (.15, .55),
           (-.15, .78), (.15, .78), (-.15, 1.0), (.15, 1.0)]
    return [{"x": round(cx + a * w, 2), "y": round(y1 + b * h, 2), "confidence": conf}
            for a, b in rel]


def write_video(path: str, n_frames: int = N_FRAMES, fps: int = FPS,
                skip_after: Sequence[int] = ()) -> None:
    """`skip_after`: frame indices after which one timestamp is skipped (a gap, as in a
    variable-frame-rate recording). Frames stay contiguous; only their times jump."""
    import fractions
    import av
    import cv2
    import numpy as np
    container = av.open(path, mode="w")
    try:
        stream = container.add_stream("mpeg4", rate=fps)
        stream.width, stream.height, stream.pix_fmt = W, H, "yuv420p"
        stream.codec_context.time_base = fractions.Fraction(1, fps)
        pts = 0
        for f in range(n_frames):
            img = np.full((H, W, 3), (40, 110, 60), dtype=np.uint8)
            cv2.rectangle(img, (150, 40), (490, 340), (230, 230, 230), 2)
            cv2.line(img, (150, 170), (490, 170), (230, 230, 230), 2)
            for tid in BOXES:
                x1, y1, x2, y2 = _box_at(tid, f)
                cv2.rectangle(img, (x1, y1), (x2, y2),
                              ((200, 60, 60), (60, 60, 200), (200, 200, 60), (60, 200, 200))
                              [tid - 1], -1)
            sx, sy = _shuttle_at(f)
            cv2.circle(img, (sx, sy), 4, (255, 255, 255), -1)
            cv2.putText(img, "SYNTHETIC %03d" % f, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                        (255, 255, 255), 1, cv2.LINE_AA)
            frame = av.VideoFrame.from_ndarray(img[:, :, ::-1].copy(), format="rgb24")
            frame.pts = pts
            frame.time_base = fractions.Fraction(1, fps)
            pts += 2 if f in skip_after else 1
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    finally:
        container.close()


def analysis_records(n_frames: int = N_FRAMES, contacts: Sequence[int] = CONTACTS,
                     emit_delay: int = 4):
    """Per-frame records in the project's perception format (only the fields the app reads,
    plus a synthetic video id)."""
    out = []
    for f in range(n_frames):
        players = []
        for tid in BOXES:
            box = _box_at(tid, f)
            players.append({"local_track_id": tid, "bbox": list(box), "confidence": 0.9,
                            "provenance": "detected", "is_player": True,
                            "pose": {"status": "HIGH", "keypoints": _pose(box)}})
        sx, sy = _shuttle_at(f)
        ev = {"event_id": None, "event_key": None, "peak_frame": None}
        for c in contacts:
            if f == c + emit_delay:
                ev = {"event_id": "synthetic_ev_%d" % c, "event_key": "synthetic|%d" % c,
                      "peak_frame": c, "start_frame": c - 1, "end_frame": c + 2,
                      "status": "CONTACT_CANDIDATE", "lifecycle": "CLOSED",
                      "reasons": ["SYNTHETIC_DEMO_EVENT_NOT_A_CONFIRMED_CONTACT"]}
        out.append({"frame_index": f, "timestamp_seconds": round(f / FPS, 4),
                    "video_id": "SYNTHETIC_DEMO_VIDEO", "schema_version": "1.0",
                    "players": players,
                    "shuttle": {"bbox": [sx - 3, sy - 3, sx + 3, sy + 3], "confidence": 0.8,
                                "provenance": "detected"},
                    "court": {"valid": True}, "shot": {"shot_id": 0, "is_boundary": False},
                    "experimental_analytics": {"contact_event": ev}})
    return out


def _write(path: str, doc) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        if isinstance(doc, (dict, list)):
            json.dump(doc, fh)
        else:
            fh.write(doc)
    return path


def build(base: Optional[str] = None, *, fresh: bool = False,
          permitted_uses: Sequence[str] = ("storage", "annotation"),
          grants: bool = True, approve_contract: bool = True, rights_decision: str =
          "RIGHTS_CLEARED", licence_blocked_finding: bool = False, consent_status: str =
          "COMPLETE", owner_list: bool = True, training_consented: bool = False,
          annotators: Sequence[str] = ("ann1", "ann2"), adjudicator: str = "adj1",
          deployment_consented: bool = False) -> Dict[str, Any]:
    """Build (or reuse) a synthetic world. Refuses any folder inside the repository.

    `deployment_consented` (default False, which keeps every existing world unchanged) sets
    the two flags the project gate needs for the "product" use on the synthetic asset - the
    rights declaration's `deployment_permitted` and the consent's `commercial_model_deployment`
    - so the integrated product path (courtside_viz) can be exercised on synthetic data
    through the project's own gate. "product" must still be passed in `permitted_uses`."""
    from four_player_annotation import rights as R
    from src.stroke_temporal import annotation_contract as AC
    from src.stroke_temporal import data_readiness as DR
    from src.stroke_temporal import governance as GV
    from src.stroke_temporal import rights_review as RR
    base = os.path.abspath(base or default_base())
    if _inside_repository(base):
        raise ValueError("the synthetic world must live outside the repository")
    done = os.path.join(base, "WORLD_COMPLETE")
    if fresh and os.path.isdir(base):
        shutil.rmtree(base)
    os.makedirs(base, exist_ok=True)
    gdir = os.path.join(base, "governance")
    world = {"base": base, "synthetic": True,
             "video_path": os.path.join(base, "synthetic_demo.mp4"),
             "analysis_dir": os.path.join(base, "analysis"),
             "owner_candidates_path": os.path.join(base, "owner_candidates.json"),
             "store_path": os.path.join(base, "store.sqlite"),
             "export_root": os.path.join(base, "exports")}
    world["analysis_jsonl"] = os.path.join(world["analysis_dir"], "synthetic_demo.jsonl")
    world["analysis_summary"] = os.path.join(world["analysis_dir"], "synthetic_demo.json")
    paths = {"reviewers": os.path.join(gdir, "reviewers.json"),
             "ledger": os.path.join(gdir, "ledger.jsonl"),
             "contract_approvals": os.path.join(gdir, "contract_approvals.jsonl"),
             "rights_reviews": os.path.join(gdir, "rights_reviews.jsonl"),
             "requirements_approvals": os.path.join(gdir, "requirements_approvals.jsonl"),
             "rights": os.path.join(gdir, "rights.json"),
             "consent": os.path.join(gdir, "consent.json"),
             "registry": os.path.join(gdir, "registry.json"),
             "hash_index": os.path.join(gdir, "index.json"),
             "requirements": os.path.join(gdir, "requirements.json"),
             "acceptance_criteria": os.path.join(gdir, "criteria.json"),
             "heldout_freeze": os.path.join(gdir, "heldout_freeze.jsonl")}
    world["paths"] = paths
    if os.path.isfile(done):
        world["sha256"] = R.fingerprint(world["video_path"])
        return world
    if not os.path.isfile(world["video_path"]):
        write_video(world["video_path"])
    sha = R.fingerprint(world["video_path"])
    world["sha256"] = sha
    recs = analysis_records()
    _write(world["analysis_jsonl"], "".join(json.dumps(r) + "\n" for r in recs))
    _write(world["analysis_summary"], {"session_id": "synthetic_demo", "frames": len(recs),
                                       "video": world["video_path"],
                                       "jsonl": world["analysis_jsonl"]})
    people = [("ann1", "BADMINTON_DOMAIN_REVIEWER"), ("ann2", "BADMINTON_DOMAIN_REVIEWER"),
              ("ann3", "BADMINTON_DOMAIN_REVIEWER"), ("adj1", "BADMINTON_DOMAIN_REVIEWER"),
              ("rev1", "BADMINTON_DOMAIN_REVIEWER"), ("own1", "APPROVING_AUTHORITY")]
    _write(paths["reviewers"], {"registry_version": "reviewer_registry/2", "reviewers": [
        {"reviewer_id": rid, "display_name": "Synthetic %s" % rid, "role": role,
         "status": "ACTIVE", "registered_at": ISO, "scope": []} for rid, role in people]})
    with open(DR.PATHS["rights"], encoding="utf-8") as fh:
        real = json.load(fh)
    decl = {"video_path": "<synthetic>", "video_sha256": sha, "declared_by": "Synthetic Owner",
            "declared_at": ISO, "rights_basis": "SELF_RECORDED_OWN_EQUIPMENT",
            "rights_evidence": "generated by four_player_annotation/demo.py",
            "commercial_training_permitted": bool(training_consented),
            "deployment_permitted": bool(deployment_consented),
            "derived_clip_redistribution_permitted": False,
            "third_party_upload_permitted": False, "player_consent_obtained": True,
            "player_consent_evidence": "synthetic: no person appears"}
    _write(paths["rights"], {"rights_basis_values": real["rights_basis_values"],
                             "rights_basis_values_explicitly_not_accepted":
                                 real["rights_basis_values_explicitly_not_accepted"],
                             "declarations": [decl]})
    _write(paths["consent"], {"declarations": [{
        "session_id": SESSION, "recording_owner": "Synthetic", "recording_location": "nowhere",
        "recording_date": "2026-10-01",
        "participants": [{"participant": "P%d" % i, "consent_document_reference": "syn-%d" % i}
                         for i in range(1, 5)],
        "video_rights_owner": "Synthetic", "commercial_ml_training": bool(training_consented),
        "commercial_model_deployment": bool(deployment_consented), "temporal_annotation": True,
        "third_party_processing": False, "participant_consent": True,
        "consent_document_reference": "synthetic", "restrictions": "synthetic test data",
        "declaration_status": consent_status}]})
    findings = [{"file": {"sha256": sha}, "source": "SYNTHETIC",
                 "final_rights_status": "LICENSE_BLOCKED"}] if licence_blocked_finding else []
    _write(paths["registry"], {"videos": findings})
    _write(paths["hash_index"], {"videos": {}})
    for key in ("requirements", "acceptance_criteria"):
        shutil.copyfile(DR.PATHS[key], paths[key])
    gov = GV.Governance(paths["reviewers"], paths["ledger"])
    if grants:
        for rid, perm in (("ann1", GV.PASS_1), ("ann2", GV.PASS_2), ("ann3", GV.PASS_1),
                          ("adj1", GV.ADJUDICATE), ("own1", GV.CONTRACT_APPROVE),
                          ("rev1", GV.RIGHTS_REVIEW)):
            gov.grant(rid, perm, authorised_by=GV.OWNER, reference=REF, effective_from=ISO)
        if approve_contract:
            AC.approve(AC.load(), approver="own1", reference=REF,
                       approvals_path=paths["contract_approvals"],
                       registry_path=paths["reviewers"], ledger_path=paths["ledger"])
        if rights_decision:
            rr = RR.RightsReviews(paths["rights_reviews"], paths["reviewers"], paths["ledger"])
            rr.record(content_sha256=sha, decision=rights_decision, reviewer="rev1",
                      evidence_reference=REF,
                      permitted_uses=list(permitted_uses)
                      if rights_decision == "RIGHTS_CLEARED" else [],
                      declaration_sha256=RR.declaration_sha(decl))
    if owner_list:
        _write(world["owner_candidates_path"], {"candidates": [{
            "content_sha256": sha, "source": "SYNTHETIC_DEMO", "dataset": "synthetic_demo",
            "session_id": SESSION, "group": "demo_match",
            "reviewers": {"annotators": list(annotators), "adjudicator": adjudicator},
            "near_duplicate_check": {"method": "synthetic", "result": "NONE_FOUND"},
            "annotation_contract_version": AC.load()["contract_version"]}]})
    _write(done, "synthetic world complete\n")
    return world


SCOPE_REASON = "DEMO_GATE_CLEARS_ONLY_THE_SYNTHETIC_DEMO_ASSET"
# synthetic example references, for practising the reference workflow: (frame, slot, label).
# One per case the panel must handle - a full candidate, a stroke with no draft label, a missing
# stroke, a frame outside the video - plus one bound to other bytes (never shown).
DEMO_REFERENCES = ((20, "C", "smash"), (47, None, "push"), (74, "B", None), (150, "A", "lift"))


def synthetic_references(world: Dict[str, Any]):
    """References bound to the demo video's own bytes. SYNTHETIC: not ground truth, practice
    only, built in memory (nothing is written)."""
    from four_player_annotation import references as RF
    note = ["SYNTHETIC example reference for practice - not ground truth"]

    def ref(i, frame, slot, label, sha):
        return RF.event(source_dataset=RF.DEMO, source_record_id="demo_ref:%s" % i,
                        match_ref="demo_match", format=RF.DOUBLES, frame=frame,
                        frame_semantics="frame index of the synthetic demo video",
                        binding={"method": RF.DEMO_BINDING, "video_sha256": sha,
                                 "evidence": "four_player_annotation/demo.py (synthetic)"},
                        hitter_slot=slot, stroke_source_label=label,
                        restrictions=["synthetic practice data; never training data"],
                        notes=note)
    out = [ref(i, f, s, lab, world["sha256"]) for i, (f, s, lab) in
           enumerate(DEMO_REFERENCES, start=1)]
    out.append(ref("other_bytes", 10, "D", "drive", "0" * 64))
    return out


def gate_for(world: Dict[str, Any]):
    return DemoGate(world)


class DemoGate(R.RightsGate):
    """The project's own gate over the demo world's synthetic records, SCOPED to the demo asset:
    bytes other than the demo video's are refused before any record is read. The synthetic
    records name only the demo video too, but the scope does not depend on that - so the demo
    can never clear a real video, whatever its records come to contain."""

    def __init__(self, world: Dict[str, Any]):
        super().__init__(world["paths"], world["owner_candidates_path"],
                         uploads_dir=os.path.join(world["base"], "uploads"))
        self.demo_sha256 = str(world["sha256"]).lower()

    def check(self, sha: str, path: Optional[str], uses: Sequence[str] = R.ANNOTATION_USES
              ) -> Dict[str, Any]:
        sha = str(sha or "").lower()
        if sha != self.demo_sha256:
            return {"verdict": R.BLOCKED, "uses": list(uses), "sha256": sha,
                    "checks": [{"check": "demo_scope", "status": R.BLOCKED,
                                "reason": SCOPE_REASON}],
                    "reasons": [SCOPE_REASON], "candidate": None,
                    "candidate_facts": {"known_from": "DEMO_SCOPE"}}
        return super().check(sha, path, uses)
