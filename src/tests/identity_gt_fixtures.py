"""
Test fixtures for the identity ground-truth layer. NOT ground truth.

Everything here lives in a temporary directory: a TEMPORARY reviewer registry of obviously fake
TEST principals (`@example.invalid`), synthetic tracker records, tiny generated videos and
scripted answers. Nothing is written to config/reviewer_registry.json or to
artifacts/identity_ground_truth/, and no answer here is a human judgement; tests that run the
whole flow prove the software, never the labels.

The synthetic perception records deliberately carry the in-pipeline identity fields that real
records carry (`identity`, `global_player_id`, `is_player`, `court_half`, `confidence`, `pose`),
so the tests can prove none of them reaches a manifest or a payload.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.identity_gt import manifest as MF                          # noqa: E402
from src.identity_gt import schema as S                             # noqa: E402
from src.identity_gt.service import IdentityGTService               # noqa: E402

A_ID = "test.reviewer.a@example.invalid"
B_ID = "test.reviewer.b@example.invalid"
C_ID = "test.adjudicator.c@example.invalid"
D_ID = "test.reviewer.d@example.invalid"
E_ID = "test.both.scopes.e@example.invalid"
ADMIN_ID = "test.admin@example.invalid"
OUTSIDER_ID = "test.outsider@example.invalid"
INACTIVE_ID = "test.inactive@example.invalid"

MODEL_STRINGS = ("P_MODEL_7", "0.9137", "REID_SIM", "JERSEY_42", "PURITY_SUSPECT")


def registry(path: str) -> str:
    def r(rid, name, scope, status="ACTIVE"):
        return {"reviewer_id": rid, "display_name": name, "status": status,
                "role": "BADMINTON_DOMAIN_REVIEWER", "scope": scope,
                "_fixture": "TEST PRINCIPAL - not a person"}
    doc = {"registry_version": "test", "reviewers": [
        r(A_ID, "TEST FIXTURE A", ["player_identity_annotation"]),
        r(B_ID, "TEST FIXTURE B", ["player_identity_annotation"]),
        r(D_ID, "TEST FIXTURE D", ["player_identity_annotation"]),
        r(C_ID, "TEST FIXTURE C", ["player_identity_adjudication"]),
        r(E_ID, "TEST FIXTURE E", ["player_identity_annotation",
                                   "player_identity_adjudication"]),
        r(ADMIN_ID, "TEST FIXTURE ADMIN", ["player_identity_gt_admin"]),
        r(OUTSIDER_ID, "TEST FIXTURE OUTSIDER", ["serve_subtype_annotation"]),
        r(INACTIVE_ID, "TEST FIXTURE INACTIVE", ["player_identity_annotation"],
          status="INACTIVE")]}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)
    return path


def write_video(path: str, frames: int, size=(160, 120), fps: float = 30.0,
                cut: int = None) -> str:
    """A tiny MJPG AVI whose every frame differs a little (smooth drift, no spurious spike)
    and which, when `cut` is given, has one hard camera cut there."""
    import cv2
    w = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), fps, size)
    for f in range(frames):
        t = f / frames
        img = np.zeros((size[1], size[0], 3), np.uint8)
        img[:, :, 0] = int(40 + 150 * t)
        img[:, :, 1] = int(200 - 120 * t)
        if cut is not None and f >= cut:
            img[:, :, 2] = 220
            img[:, :, 0] = 255 - img[:, :, 0]
        x = int(t * (size[0] - 30))
        cv2.rectangle(img, (x, 10), (x + 20, 40), (255, 255, 255), -1)
        w.write(img)
    w.release()
    return path


def _player(tid, f, x, real=True):
    pose = {"attempted": True, "keypoints": [{"x": 1.0, "y": 1.0, "confidence": 0.9}] * 17}
    return {"local_track_id": tid, "bbox": [x, 30 + (f % 5), x + 30, 100],
            "provenance": "detected" if real else "predicted",
            "frames_since_real_detection": 0 if real else 3,
            # model output that must never travel further:
            "confidence": 0.9137, "is_player": True, "court_half": "near",
            "global_player_id": "P_MODEL_7",
            "identity": {"stable_player_id": "P_MODEL_7", "reid_similarity": "REID_SIM",
                         "jersey": "JERSEY_42", "purity": "PURITY_SUSPECT"},
            "pose": pose}


def perception(path: str, video_id: str, frames: int, tracks: dict, cut: int = None) -> str:
    """tracks: {track_id: (first, last, x)}. A Kalman-predicted box is added after each real
    run, and it must be dropped."""
    with open(path, "w", encoding="utf-8") as fh:
        for f in range(frames):
            players = []
            for tid, (a, b, x) in tracks.items():
                if a <= f <= b:
                    players.append(_player(tid, f, x))
                elif f == b + 1:
                    players.append(_player(tid, f, x, real=False))
            shot = 1 if (cut is not None and f >= cut) else 0
            fh.write(json.dumps({"frame_index": f, "timestamp_seconds": round(f / 30.0, 4),
                                 "video_id": video_id,
                                 "shot": {"shot_id": shot, "is_boundary": f == cut},
                                 "players": players}) + "\n")
    return path


class World:
    """One sandbox: store, registry, two frozen-manifest videos (doubles with a cut, singles)."""

    def __init__(self, decode: bool = True):
        self.tmp = tempfile.mkdtemp(prefix="igt_test_")
        self.root = os.path.join(self.tmp, "store_root")
        self.registry = registry(os.path.join(self.tmp, "registry.json"))
        self.svc = IdentityGTService(root=self.root, registry_path=self.registry)
        vd = write_video(os.path.join(self.tmp, "doubles.avi"), 200, cut=100)
        vs = write_video(os.path.join(self.tmp, "singles.avi"), 60, size=(176, 120))
        pd = perception(os.path.join(self.tmp, "doubles.jsonl"), "vid_doubles", 200,
                        {1: (0, 99, 10), 2: (0, 99, 50), 3: (100, 199, 90),
                         4: (0, 199, 120), 5: (0, 10, 5)}, cut=100)
        ps = perception(os.path.join(self.tmp, "singles.jsonl"), "vid_singles", 60,
                        {1: (0, 59, 10), 2: (0, 59, 100)})
        self.manifest = MF.build_manifest(
            "test-bench-1", "test-data-1",
            [{"video_id": "vid_doubles", "perception_jsonl": pd, "video_path": vd,
              "player_label_count": 4, "player_label_basis": "TEST doubles"},
             {"video_id": "vid_singles", "perception_jsonl": ps, "video_path": vs,
              "player_label_count": 2, "player_label_basis": "TEST singles"}],
            decode=decode, created_at="2026-01-01T00:00:00+00:00", purpose="TEST")
        fr = MF.freeze_manifest(self.manifest, self.root)
        self.manifest_path = fr["path"]
        self.admin = self.svc.issue_admin_token(ADMIN_ID, operator="test")["token"]
        self.manifest_id = self.svc.register_manifest(self.admin, self.manifest_path)[
            "manifest_id"]

    def session(self, video_id: str = "vid_doubles", adjudicator: bool = True) -> dict:
        s = self.svc.create_session(self.admin, self.manifest_id, video_id)
        sid = s["session_id"]
        a = self.svc.assign(self.admin, sid, A_ID, S.PRIMARY_A)
        b = self.svc.assign(self.admin, sid, B_ID, S.PRIMARY_B)
        out = {"sid": sid, "a": a["token"], "b": b["token"], "a_asg": a["assignment_id"],
               "b_asg": b["assignment_id"], "a_token_id": a["token_id"],
               "b_token_id": b["token_id"]}
        if adjudicator:
            c = self.svc.assign(self.admin, sid, C_ID, S.ADJUDICATOR)
            out.update(c=c["token"], c_asg=c["assignment_id"])
        out["items"] = MF.video_entry(self.manifest, video_id)["items"]
        return out

    def close(self) -> None:
        from src.identity_gt import frames as FR
        FR.release(self.tmp)
        shutil.rmtree(self.tmp, ignore_errors=True)


def whole(item: dict, label: str, unc: str = S.CONFIDENT) -> list:
    return [{"frame_start": item["frame_start"], "frame_end": item["frame_end"],
             "semantic_identity": label, "uncertainty": unc}]


def split_at(item: dict, frame: int, first: str, second: str, mid: str = None,
             mid_len: int = 0) -> list:
    out = [{"frame_start": item["frame_start"], "frame_end": frame - 1,
            "semantic_identity": first, "uncertainty": S.CONFIDENT}]
    start = frame
    if mid:
        out.append({"frame_start": frame, "frame_end": frame + mid_len - 1,
                    "semantic_identity": mid, "uncertainty": S.UNSURE})
        start = frame + mid_len
    out.append({"frame_start": start, "frame_end": item["frame_end"],
                "semantic_identity": second, "uncertainty": S.CONFIDENT})
    return out


def answer_all(svc, token: str, items: list, labels: dict) -> None:
    """labels: {item_id: segments}; a missing item is answered UNKNOWN."""
    for it in items:
        svc.submit(token, it["item_id"], labels.get(it["item_id"]) or whole(it, S.UNKNOWN))


def api_call(api, method: str, path: str, token: str = None, query: str = "",
             body=None, raw_body: bytes = None):
    """Drive the WSGI app in-process: (status, headers, decoded body)."""
    import io as _io
    raw = raw_body if raw_body is not None else (json.dumps(body).encode()
                                                 if body is not None else b"")
    env = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query,
           "CONTENT_LENGTH": str(len(raw)), "wsgi.input": _io.BytesIO(raw)}
    if token:
        env["HTTP_AUTHORIZATION"] = "Bearer " + token
    got = {}

    def start_response(status, headers):
        got["status"], got["headers"] = status, dict(headers)

    out = b"".join(api(env, start_response))
    try:
        data = json.loads(out.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        data = out
    return int(got["status"].split()[0]), got["headers"], data


def primary_blob(w: "World", s: dict, token: str) -> str:
    """Everything a primary reviewer can obtain, through the service AND the API, as one
    string - for scanning."""
    from src.identity_gt.api import API
    svc = w.svc
    parts = [svc.whoami(token), svc.work_items(token), svc.my_submissions(token),
             svc.export_mine(token), svc.player_reminders(token)]
    for it in s["items"]:
        parts.append(svc.work_item(token, it["item_id"]))
        f = svc.frame_image(token, it["item_id"], it["representative_frames"][0]["frame"])
        parts.append({k: v for k, v in f.items() if k != "png"})
    api = API(svc)
    for path in ("/api/v1/me", "/api/v1/items", "/api/v1/submissions", "/api/v1/export",
                 "/api/v1/items/" + s["items"][0]["item_id"]):
        parts.append(api_call(api, "GET", path, token)[2])
    return json.dumps(parts, default=str)


def all_keys(obj) -> set:
    out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(str(k))
            out |= all_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            out |= all_keys(v)
    return out


def locked(w: "World", s: dict, labels_a: dict, labels_b: dict) -> None:
    answer_all(w.svc, s["a"], s["items"], labels_a)
    answer_all(w.svc, s["b"], s["items"], labels_b)
    w.svc.lock(s["a"], confirm=True)
    w.svc.lock(s["b"], confirm=True)


def decide_all(w: "World", s: dict, pick=None) -> None:
    """Adjudicate every open disagreement (fixture decisions: A's label unless `pick`)."""
    for d in w.svc.disagreements(s["c"])["disagreements"]:
        if d["decision"]:
            continue
        final = pick(d) if pick else (d["reviewer_a"]["label"]
                                      if d["reviewer_a"]["label"] != S.TRANSITION
                                      else d["reviewer_b"]["label_in_reviewer_a_naming"])
        w.svc.adjudicate(s["c"], d["disagreement_id"], final, S.CONFIDENT,
                         "test fixture decision")
