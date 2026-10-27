"""
The identity EVALUATION DATASET: frozen, adjudicated human identity ground truth (this package's
blind A/B/adjudication sessions) plus, optionally, adjudicated human TEXT ground truth (what a
jersey actually shows), validated, split by source, fingerprinted and frozen.

    reports/HYBRID_IDENTITY_GROUND_TRUTH_WORKFLOW.md

What it refuses (never "warns and continues"):
  * anything that is not an `identity_ground_truth/1` document from a FROZEN session whose
    files reproduce the recorded hash - model predictions and the old model-made benchmark
    labels (`annotator: claude-...`) are never ground truth;
  * a session whose PRIMARY_A, PRIMARY_B and ADJUDICATOR are not three different people, or
    whose adjudicated records lack an adjudicator;
  * duplicate identity-segment ids, frame ranges that are empty, out of order, overlapping or
    leaving a gap inside one tracker segment, labels outside the vocabulary, records whose
    video differs from their session's, missing provenance, and incomplete sessions (a
    manifest item with no record);
  * a source (video sha256) in more than one split, or with no split.
What it records SEPARATELY from correctness: footage rights, participants' consent and the
owner's footage-use confirmation per source - an annotation can be correct and still not be
usable, and the evaluation reports both.
A dataset built from a store or registry that is not the real one, or with TEST principals, is
marked TEST_ONLY and can never be a final test.

Text ground truth (`identity_text_annotation/1`, one file per annotator, per clip):
    {"schema", "clip_id", "video_sha256", "annotator", "role": PRIMARY_A|PRIMARY_B|ADJUDICATOR,
     "annotation_version", "status": SUBMITTED|LOCKED,
     "observations": [{"obs_id", "frame", "track_id", "crop_sha256",
                       "jersey_number": {"state": READABLE|UNREADABLE|NOT_PRESENT|NOT_VISIBLE,
                                         "text": "7"|null},
                       "printed_name": {...same...},
                       "conditions": {"occlusion": none|partial|heavy,
                                      "blur": none|some|heavy, "angle": back|side|front}}]}
A and B annotate independently; `merge_text` keeps what they agree on (basis AGREED), takes the
adjudicator's answer where they differ (ADJUDICATED), and refuses an unresolved difference.
"""
from __future__ import annotations

import copy
import datetime
import io
import json
import os
import re
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.identity_gt import freeze as FZ
from src.identity_gt import schema as S

SCHEMA = "identity_evaluation_dataset/1"
TEXT_SCHEMA = "identity_text_annotation/1"
SPLITS = ("CALIBRATION", "FINAL_TEST")
TEXT_STATES = ("READABLE", "UNREADABLE", "NOT_PRESENT", "NOT_VISIBLE")
CONDITIONS = {"occlusion": ("none", "partial", "heavy"), "blur": ("none", "some", "heavy"),
              "angle": ("back", "side", "front")}
_PLAYER = re.compile(r"^PLAYER_[1-9][0-9]?$")
_MODEL_HINT = re.compile(r"claude|gpt|model|qwen|pseudo", re.I)


class DatasetError(ValueError):
    pass


def _canon(o) -> str:
    return json.dumps(o, sort_keys=True, separators=(",", ":"), default=str)


def _sha(o) -> str:
    import hashlib
    return hashlib.sha256(_canon(o).encode()).hexdigest()


# ------------------------------------------------------------------ the GT store (read-only)
def frozen_sessions(store_root: str) -> List[Dict[str, Any]]:
    """Every FROZEN session of a GT store with its provenance (read-only)."""
    db = os.path.join(store_root, "store", "identity_gt.sqlite3")
    if not os.path.exists(db):
        return []
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        out = []
        for g in con.execute("SELECT * FROM ground_truth_versions ORDER BY seq"):
            s = con.execute("SELECT * FROM sessions WHERE session_id=?",
                            (g["session_id"],)).fetchone()
            roles: Dict[str, List[str]] = {}
            for a in con.execute("SELECT reviewer_id, reviewer_role FROM assignments WHERE "
                                 "session_id=?", (g["session_id"],)):
                roles.setdefault(a["reviewer_role"], []).append(a["reviewer_id"])
            adj = sorted({r["adjudicator_id"] for r in con.execute(
                "SELECT adjudicator_id FROM adjudications WHERE session_id=?",
                (g["session_id"],))})
            out.append({"session_id": g["session_id"], "video_id": s["video_id"],
                        "video_sha256": s["video_sha256"], "manifest_id": s["manifest_id"],
                        "benchmark_version": s["benchmark_version"],
                        "ground_truth_version": g["ground_truth_version"],
                        "ground_truth_hash": g["ground_truth_hash"],
                        "directory": g["directory"], "roles": roles, "adjudicators": adj})
        return out
    finally:
        con.close()


# ------------------------------------------------------------------ validation
def refuse_model_labels(doc: Dict[str, Any]) -> None:
    if not isinstance(doc, dict) or doc.get("schema") != S.SCHEMA_VERSION:
        raise DatasetError(f"not an {S.SCHEMA_VERSION} document from the blind GT system: "
                           f"model predictions and model-made labels are never ground truth")
    if _MODEL_HINT.search(str(doc.get("annotator") or "")):
        raise DatasetError("labels made by a model are never ground truth")


def validate_records(doc: Dict[str, Any], manifest_items: Optional[Sequence[Dict]] = None
                     ) -> List[str]:
    problems: List[str] = []
    recs = doc.get("records") or []
    if doc.get("record_count") != len(recs):
        problems.append("record_count does not match the records")
    seen = set()
    by_seg: Dict[str, List[Tuple[int, int]]] = {}
    for r in recs:
        rid = r.get("identity_segment_id")
        if not rid or rid in seen:
            problems.append(f"duplicate or missing identity_segment_id {rid!r}")
        seen.add(rid)
        try:
            a, b = int(r["frame_start"]), int(r["frame_end"])
        except (KeyError, TypeError, ValueError):
            problems.append(f"{rid}: invalid frame range")
            continue
        if a < 0 or b < a:
            problems.append(f"{rid}: frame range [{a}, {b}] is empty or negative")
        lab = r.get("semantic_identity")
        if not (lab in (S.UNKNOWN, S.OFF_COURT, S.TRANSITION) or _PLAYER.match(str(lab))):
            problems.append(f"{rid}: label {lab!r} outside the vocabulary")
        if r.get("uncertainty") not in S.UNCERTAINTY:
            problems.append(f"{rid}: uncertainty {r.get('uncertainty')!r} invalid")
        if r.get("video_sha256") != doc.get("video_sha256"):
            problems.append(f"{rid}: video differs from the session's")
        prov = r.get("provenance") or {}
        if not (prov.get("reviewer_a", {}).get("assignment_id") and
                prov.get("reviewer_b", {}).get("assignment_id")):
            problems.append(f"{rid}: provenance lacks both primary reviews")
        if prov.get("basis") == "ADJUDICATED" and not r.get("adjudication_reference"):
            problems.append(f"{rid}: adjudicated without an adjudication reference")
        by_seg.setdefault(r.get("track_segment_id"), []).append((a, b))
    for sid, spans in by_seg.items():
        spans.sort()
        for (a1, b1), (a2, b2) in zip(spans, spans[1:]):
            if a2 <= b1:
                problems.append(f"{sid}: identity segments overlap ({a1}-{b1}, {a2}-{b2})")
            elif a2 != b1 + 1:
                problems.append(f"{sid}: gap between identity segments ({b1}, {a2})")
    for it in manifest_items or []:
        if it.get("track_segment_id") not in by_seg:
            problems.append(f"incomplete: manifest item {it.get('item_id')} has no record")
    return problems


def check_roles(sess: Dict[str, Any], records: Sequence[Dict[str, Any]]) -> List[str]:
    problems = []
    a = sess["roles"].get(S.PRIMARY_A) or []
    b = sess["roles"].get(S.PRIMARY_B) or []
    adj = sess["roles"].get(S.ADJUDICATOR) or []
    people = [x for x in (a[:1] + b[:1] + adj[:1])]
    if not a or not b:
        problems.append("both primary reviewers are required")
    if len(set(people)) != len(people):
        problems.append("A, B and the adjudicator must be three different people")
    if any((r.get("provenance") or {}).get("basis") == "ADJUDICATED" for r in records) and \
            not sess.get("adjudicators"):
        problems.append("adjudicated records but no adjudication by an adjudicator")
    return problems


def is_test_principal(reviewer_id: str, registry: Dict[str, Any]) -> bool:
    e = next((r for r in registry.get("reviewers") or [] if r.get("reviewer_id") ==
              reviewer_id), None)
    return e is None or bool(e.get("_fixture")) or str(reviewer_id).endswith(".invalid")


# ------------------------------------------------------------------ text ground truth
def validate_text(doc: Dict[str, Any], registry: Dict[str, Any]) -> List[str]:
    p: List[str] = []
    if doc.get("schema") != TEXT_SCHEMA:
        return [f"not a {TEXT_SCHEMA} document"]
    role = doc.get("role")
    scope = S.ROLE_SCOPE.get(role)
    who = next((r for r in registry.get("reviewers") or [] if r.get("reviewer_id") ==
                doc.get("annotator")), None)
    if scope is None or role == S.ADMIN:
        p.append(f"role {role!r} cannot annotate")
    elif who is None or who.get("status") != "ACTIVE" or scope not in (who.get("scope") or []):
        p.append(f"{doc.get('annotator')!r} is not an ACTIVE reviewer with {scope!r}")
    if doc.get("status") not in ("SUBMITTED", "LOCKED"):
        p.append("only SUBMITTED or LOCKED annotations are used")
    ids = set()
    for o in doc.get("observations") or []:
        oid = o.get("obs_id")
        if not oid or oid in ids:
            p.append(f"duplicate or missing obs_id {oid!r}")
        ids.add(oid)
        if not isinstance(o.get("frame"), int) or o["frame"] < 0 or \
                not isinstance(o.get("track_id"), int):
            p.append(f"{oid}: frame / track_id must be non-negative integers")
        if not o.get("crop_sha256"):
            p.append(f"{oid}: no evidence reference (crop_sha256)")
        for cue in ("jersey_number", "printed_name"):
            c = o.get(cue) or {}
            if c.get("state") not in TEXT_STATES:
                p.append(f"{oid}: {cue}.state invalid")
            elif (c.get("state") == "READABLE") != bool(c.get("text")):
                p.append(f"{oid}: {cue}.text is required exactly when READABLE")
        for k, allowed in CONDITIONS.items():
            v = (o.get("conditions") or {}).get(k)
            if v is not None and v not in allowed:
                p.append(f"{oid}: conditions.{k} {v!r} invalid")
    return p


def _norm(cue: str, t: Optional[str]) -> Optional[str]:
    if t is None:
        return None
    if cue == "jersey_number":
        return re.sub(r"[^0-9]", "", t).lstrip("0") or "0"
    return re.sub(r"[^A-Z]", "", t.upper())


def merge_text(a: Dict[str, Any], b: Dict[str, Any], adj: Optional[Dict[str, Any]] = None
               ) -> Dict[str, Any]:
    """Final text truth from two independent annotations (+ an adjudication)."""
    if a.get("annotator") == b.get("annotator") or (adj and adj.get("annotator") in (
            a.get("annotator"), b.get("annotator"))):
        raise DatasetError("A, B and the adjudicator must be three different people")
    if a.get("video_sha256") != b.get("video_sha256"):
        raise DatasetError("the two annotations are about different videos")
    A = {o["obs_id"]: o for o in a["observations"]}
    B = {o["obs_id"]: o for o in b["observations"]}
    J = {o["obs_id"]: o for o in (adj or {}).get("observations") or []}
    if set(A) != set(B):
        raise DatasetError("A and B annotated different observations")
    final, open_ = [], []
    for oid in sorted(A):
        out = {k: A[oid][k] for k in ("obs_id", "frame", "track_id", "crop_sha256")}
        out["conditions"] = A[oid].get("conditions")
        for cue in ("jersey_number", "printed_name"):
            ca, cb = A[oid][cue], B[oid][cue]
            same = ca["state"] == cb["state"] and _norm(cue, ca.get("text")) == \
                _norm(cue, cb.get("text"))
            if same:
                out[cue] = dict(ca, basis="AGREED")
            elif oid in J:
                out[cue] = dict(J[oid][cue], basis="ADJUDICATED",
                                adjudicator=adj["annotator"])
            else:
                open_.append(f"{oid}:{cue}")
        final.append(out)
    if open_:
        raise DatasetError(f"{len(open_)} unresolved text disagreement(s), e.g. {open_[:3]}: "
                           f"an adjudicator decides them - never a model")
    return {"schema": "identity_text_ground_truth/1", "clip_id": a["clip_id"],
            "video_sha256": a["video_sha256"],
            "annotators": {"A": a["annotator"], "B": b["annotator"],
                           "adjudicator": adj and adj["annotator"]},
            "observations": final, "sha256": _sha(final)}


# ------------------------------------------------------------------ authorization (separate)
def authorization(video_sha256: str, rights: Dict[str, Any], consent: Dict[str, Any],
                  confirmed_sources: Sequence[str],
                  consent_session_of: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Footage use, recorded apart from annotation correctness. `consent_session_of` maps a
    source sha256 to its first-party consent session (the collection manifest's
    consent_session_id); without that link, consent is not established."""
    decl = [d for d in rights.get("declarations") or [] if d.get("video_sha256") ==
            video_sha256]
    ok_basis = set(rights.get("rights_basis_values") or [])
    rights_ok = bool(decl) and decl[-1].get("rights_basis") in ok_basis and \
        decl[-1].get("player_consent_obtained") is True
    sid = (consent_session_of or {}).get(video_sha256)
    sessions = [s for s in consent.get("declarations") or []
                if sid and s.get("session_id") == sid]
    consent_ok = bool(sessions) and sessions[-1].get("declaration_status") == "COMPLETE"
    return {"rights_declared": rights_ok, "consent_complete": consent_ok,
            "footage_use_confirmed": video_sha256 in set(confirmed_sources),
            "authorized": rights_ok and consent_ok and video_sha256 in set(confirmed_sources)}


# ------------------------------------------------------------------ build / load
def build(store_root: str, registry_path: str, splits: Dict[str, str], out_root: str,
          rights: Dict[str, Any], consent: Dict[str, Any],
          confirmed_sources: Sequence[str] = (), text_gt: Sequence[Dict[str, Any]] = (),
          real_store_root: Optional[str] = None, real_registry: Optional[str] = None,
          consent_session_of: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    registry = json.load(io.open(registry_path, encoding="utf-8"))
    sessions = frozen_sessions(store_root)
    if not sessions:
        raise DatasetError("no FROZEN identity ground-truth session in this store")
    out_sessions, problems, test_only = [], [], False
    for s in sessions:
        bad = FZ.verify_files(s["directory"], s["ground_truth_hash"])
        if bad:
            problems.append(f"{s['session_id']}: {'; '.join(bad)}")
            continue
        doc = json.load(io.open(os.path.join(s["directory"], FZ.GT_JSON), encoding="utf-8"))
        refuse_model_labels(doc)
        items = None
        mpath = os.path.join(store_root, "manifests", s["benchmark_version"], "manifest.json")
        if os.path.exists(mpath):
            m = json.load(io.open(mpath, encoding="utf-8"))
            items = next((v["items"] for v in m["videos"] if v["video_id"] == s["video_id"]),
                         None)
        p = validate_records(doc, items) + check_roles(s, doc["records"])
        problems.extend(f"{s['session_id']}: {x}" for x in p)
        people = [x for v in s["roles"].values() for x in v]
        if any(is_test_principal(x, registry) for x in people):
            test_only = True
        split = splits.get(s["video_sha256"])
        if split not in SPLITS:
            problems.append(f"{s['session_id']}: source {s['video_sha256'][:12]} has no split")
        out_sessions.append({"session_id": s["session_id"], "video_id": s["video_id"],
                             "video_sha256": s["video_sha256"], "split": split,
                             "ground_truth_version": s["ground_truth_version"],
                             "ground_truth_hash": s["ground_truth_hash"],
                             "reviewers": s["roles"], "adjudicators": s["adjudicators"],
                             "records": len(doc["records"]),
                             "authorization": authorization(s["video_sha256"], rights,
                                                            consent, confirmed_sources,
                                                            consent_session_of)})
    srcs: Dict[str, set] = {}
    for s in out_sessions:
        srcs.setdefault(s["video_sha256"], set()).add(s["split"])
    for v, sp in srcs.items():
        if len(sp) > 1:
            problems.append(f"source {v[:12]} is in more than one split: {sorted(sp)}")
    texts = []
    for t in text_gt:
        if t.get("schema") != "identity_text_ground_truth/1" or t.get("sha256") != \
                _sha(t.get("observations")):
            problems.append(f"text ground truth for {t.get('clip_id')} is not a merged, "
                            f"hashed identity_text_ground_truth/1")
            continue
        texts.append({"clip_id": t["clip_id"], "video_sha256": t["video_sha256"],
                      "sha256": t["sha256"], "observations": len(t["observations"]),
                      "annotators": t["annotators"]})
        if any(is_test_principal(x, registry) for x in t["annotators"].values() if x):
            test_only = True
    if problems:
        raise DatasetError(f"{len(problems)} problem(s): " + " | ".join(problems[:8]))
    if real_store_root and os.path.normcase(os.path.abspath(store_root)) != \
            os.path.normcase(os.path.abspath(real_store_root)):
        test_only = True
    if real_registry and os.path.normcase(os.path.abspath(registry_path)) != \
            os.path.normcase(os.path.abspath(real_registry)):
        test_only = True
    core = {"sessions": [{k: s[k] for k in ("session_id", "video_sha256", "split",
                                            "ground_truth_hash")} for s in out_sessions],
            "text": [{k: t[k] for k in ("clip_id", "video_sha256", "sha256")} for t in texts]}
    fp = _sha(core)
    man = {"schema": SCHEMA, "fingerprint": fp,
           "status": "TEST_ONLY" if test_only else "HUMAN_GROUND_TRUTH",
           "built_at": datetime.datetime.now(datetime.timezone.utc).isoformat(
               timespec="seconds"),
           "store_root": os.path.abspath(store_root), "registry": os.path.abspath(registry_path),
           "sessions": out_sessions, "text_ground_truth": texts,
           "splits": {sp: sorted({s["video_sha256"] for s in out_sessions
                                  if s["split"] == sp}) for sp in SPLITS}}
    d = os.path.join(out_root, fp[:16])
    path = os.path.join(d, "dataset.json")
    if os.path.exists(path):
        old = json.load(io.open(path, encoding="utf-8"))
        if old.get("fingerprint") != fp:
            raise DatasetError("a different dataset already exists under this fingerprint")
        return old
    os.makedirs(d, exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, indent=1, sort_keys=True)
    for t in text_gt:
        with io.open(os.path.join(d, f"text_{t['clip_id']}.json"), "w", encoding="utf-8",
                     newline="\n") as fh:
            json.dump(t, fh, indent=1, sort_keys=True)
    return man


def load(dataset_dir: str, expected_fingerprint: Optional[str] = None) -> Dict[str, Any]:
    man = json.load(io.open(os.path.join(dataset_dir, "dataset.json"), encoding="utf-8"))
    core = {"sessions": [{k: s[k] for k in ("session_id", "video_sha256", "split",
                                            "ground_truth_hash")} for s in man["sessions"]],
            "text": [{k: t[k] for k in ("clip_id", "video_sha256", "sha256")}
                     for t in man["text_ground_truth"]]}
    if _sha(core) != man["fingerprint"] or (expected_fingerprint and
                                            man["fingerprint"] != expected_fingerprint):
        raise DatasetError("the dataset does not reproduce its fingerprint")
    return man


def records_of(man: Dict[str, Any], session_id: str) -> List[Dict[str, Any]]:
    s = next(x for x in man["sessions"] if x["session_id"] == session_id)
    root = man["store_root"]
    g = next(x for x in frozen_sessions(root) if x["session_id"] == session_id)
    if FZ.verify_files(g["directory"], s["ground_truth_hash"]):
        raise DatasetError(f"{session_id}: frozen files no longer verify")
    return json.load(io.open(os.path.join(g["directory"], FZ.GT_JSON),
                             encoding="utf-8"))["records"]
