"""
Two-pass, adjudicated nine-class stroke labelling - the storage and rules behind an annotation
tool (`stroke_annotation_store/1`). It is the BACK END the existing nine-class app
(`streamlit_app/manual_stroke_annotation_app.py`) lacks: that app records one label per
candidate from any ACTIVE reviewer; this store records two independent passes and an
adjudication, each from a reviewer whose PERMISSION in the governance ledger authorises it
(`governance.py`: STROKE_ANNOTATE_PASS_1 / _PASS_2 / STROKE_ADJUDICATE).

    Store(path).append(record)       one label record (`stroke_label_record/1`), validated
    Store(path).history(event_key)   every record for one contact event, oldest first
    Store(path).agreement()          AGREED / DISAGREED / INCOMPLETE per event
    Store(path).adjudication_queue() events needing a third person
    Store(path).resolved()           the final label per event (agreed or adjudicated)
    Store(path).export()             resolved labels + contract version + store hash
    Store(path).verify_chain()       [] when the history is intact

RULES (each refused with a ValueError, never coerced)
    - the record must validate against the contract (`annotation_contract.validate_label`)
    - the contract must be APPROVED - except in a SANDBOX store, which must live outside the
      repository's data/ and outputs/ folders (tests, training of annotators)
    - pass 1 needs STROKE_ANNOTATE_PASS_1 and pass 2 STROKE_ANNOTATE_PASS_2, effective now in
      the ledger (a revoked or inactive reviewer is refused); the two passes of one event by
      two DIFFERENT people; a correction names the record it `supersedes` (same reviewer, same
      pass) and the superseded record stays in the history
    - ADJUDICATION needs STROKE_ADJUDICATE, from a person who annotated neither pass, only for
      an event whose passes DISAGREE, with a reason. It is APPENDED: the two original labels
      stay in the history and in every export
    - append-only, hash-chained: every entry carries the previous entry's sha256, and nothing
      is appended to a history whose chain is broken
    - owner decisions 2026-10-12: a review-state INPUT term (UNKNOWN, AMBIGUOUS, UNLABELABLE,
      REVIEW_REQUIRED) is mapped onto the canonical state before validation, with `mapped_from`
      kept; every record must attest blind labelling (`blinding`); no single pass is ever
      final - `resolved()` holds only agreed or adjudicated events
    - real (non-sandbox) appends are anchored outside the working copy (`audit_anchor.py`)

REAL LABELS live at REAL_STORE_PATH (none exist). Sandbox stores are for tests and training.
"""
from __future__ import annotations

import collections
import datetime
import hashlib
import json
import os
from typing import Any, Dict, List, Optional

from src.stroke_temporal import annotation_contract as AC
from src.stroke_temporal import audit_anchor as AA
from src.stroke_temporal import governance as GV

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VERSION = "stroke_annotation_store/1"
PASS_PERMISSION = {1: GV.PASS_1, 2: GV.PASS_2, "ADJUDICATION": GV.ADJUDICATE}
WINDOW_PRE = WINDOW_POST = 15
_PROTECTED_DIRS = (os.path.join(ROOT, "data"), os.path.join(ROOT, "outputs"))
REAL_STORE_PATH = os.path.join(ROOT, "data", "stroke_annotation", "two_pass_labels.jsonl")


def event_key(event: Dict[str, Any]) -> str:
    """One physical contact: the video's bytes and the contact frame."""
    return "evk_" + hashlib.sha256(("%s|%s" % (event.get("video_sha256"),
                                               event.get("contact_frame"))).encode()
                                   ).hexdigest()[:16]


def _entry_sha(entry: Dict[str, Any]) -> str:
    body = {k: v for k, v in entry.items() if k != "entry_sha256"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def _label_token(rec: Dict[str, Any]):
    lab = rec.get("label") or {}
    if lab.get("class_name"):
        return ("CLASS", lab["class_name"])
    return ("STATE", lab.get("review_state"), tuple(sorted(lab.get("between") or [])))


class Store:
    def __init__(self, path: str, *, contract: Optional[Dict[str, Any]] = None,
                 approvals_path: str = AC.APPROVALS_PATH,
                 registry_path: str = GV.REGISTRY_PATH, ledger_path: str = GV.LEDGER_PATH,
                 sandbox: bool = False, anchor_dir: Optional[str] = None,
                 heldout_videos: Optional[set] = None,
                 freeze_paths: Optional[Dict[str, str]] = None):
        """`heldout_videos`: content sha256s the candidate plan puts in HELDOUT. Given it, the
        store refuses their labels until the held-out freeze is APPROVED - enforcement BEFORE
        labelling. The manifest builder and the training gate re-check the timestamps whether
        or not a store was told."""
        self.path = os.path.abspath(path)
        self.heldout_videos = {str(v).lower() for v in (heldout_videos or ())}
        self.freeze_paths = freeze_paths
        self.anchor_dir = anchor_dir
        self.last_anchor: Optional[Dict[str, Any]] = None
        self.sandbox = bool(sandbox)
        if self.sandbox and any(self.path.startswith(d + os.sep) for d in _PROTECTED_DIRS):
            raise ValueError("a sandbox store may not live under the repository's data/ or "
                             "outputs/ folders - sandbox labels must never mix with real ones")
        self.contract = contract or AC.load()
        self.approvals_path = approvals_path
        self.registry_path = registry_path
        self.ledger_path = ledger_path
        self.gov = GV.Governance(registry_path, ledger_path)

    # ------------------------------------------------------------------ read
    def entries(self) -> List[Dict[str, Any]]:
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8") as fh:
            return [json.loads(l) for l in fh if l.strip()]

    def verify_chain(self) -> List[str]:
        problems, prev = [], None
        for i, e in enumerate(self.entries()):
            if e.get("prev_entry_sha256") != prev:
                problems.append("entry %d: broken link" % i)
            if _entry_sha(e) != e.get("entry_sha256"):
                problems.append("entry %d: content changed" % i)
            prev = e.get("entry_sha256")
        return problems

    def history(self, key: str) -> List[Dict[str, Any]]:
        return [e for e in self.entries() if e.get("event_key") == key]

    def _current_passes(self, key: str) -> Dict[Any, Dict[str, Any]]:
        """The latest, non-superseded record per pass."""
        hist = self.history(key)
        superseded = {e["record"].get("supersedes") for e in hist if e["record"].get(
            "supersedes")}
        cur: Dict[Any, Dict[str, Any]] = {}
        for e in hist:
            if e["entry_sha256"] not in superseded:
                cur[e["record"]["pass"]] = e
        return cur

    # ------------------------------------------------------------------ write
    def append(self, record: Dict[str, Any]) -> Dict[str, Any]:
        # every rule below reads the history, so a broken history is refused before any of them
        broken = self.verify_chain()
        if broken:
            raise ValueError("the label history is broken; nothing may be appended until it is "
                             "investigated: %s" % broken[:3])
        record = dict(record)
        record["label"] = AC.map_review_term(record.get("label") or {})
        errs = AC.validate_label(record, self.contract)
        if errs:
            raise ValueError("label record refused: %s" % errs)
        if not self.sandbox:
            st = AC.approval_status(self.contract, self.approvals_path, self.registry_path,
                                    self.ledger_path)
            if st["status"] != "APPROVED":
                raise ValueError("the annotation contract is not approved: %s" % st["reasons"])
        rid, p = record["reviewer_id"], record["pass"]
        ok, why = self.gov.effective(rid, PASS_PERMISSION[p])
        if not ok:
            raise ValueError("reviewer lacks %s: %s" % (PASS_PERMISSION[p], why))
        if str(record["event"].get("video_sha256")).lower() in self.heldout_videos:
            from src.stroke_temporal import heldout_freeze as HF
            fst = HF.status(self.freeze_paths, self.gov)
            if fst["status"] != "APPROVED":
                raise ValueError("held-out labelling has not been frozen: the acceptance "
                                 "criteria and minimums must be frozen first (%s)"
                                 % ",".join(fst.get("reasons") or [fst["status"]]))
        key = event_key(record["event"])
        cur = self._current_passes(key)
        sup = record.get("supersedes")
        if sup:
            old = next((e for e in self.history(key) if e["entry_sha256"] == sup), None)
            if not old or old["record"]["reviewer_id"] != rid or old["record"]["pass"] != p:
                raise ValueError("a correction may supersede only the same reviewer's record "
                                 "for the same pass")
        elif p in cur:
            raise ValueError("pass %s already recorded for this event; append a correction "
                             "that names `supersedes`" % p)
        if p in (1, 2):
            other = cur.get(2 if p == 1 else 1)
            if other and other["record"]["reviewer_id"] == rid:
                raise ValueError("the two passes of one event need two different annotators")
        else:
            annotators = {cur[k]["record"]["reviewer_id"] for k in (1, 2) if k in cur}
            if len([k for k in (1, 2) if k in cur]) < 2:
                raise ValueError("adjudication needs both passes first")
            if rid in annotators:
                raise ValueError("the adjudicator must not have annotated this event")
            if _label_token(cur[1]["record"]) == _label_token(cur[2]["record"]):
                raise ValueError("the passes agree; there is nothing to adjudicate")
            if not (record.get("adjudication_reason") or "").strip():
                raise ValueError("an adjudication needs a reason")
        prev = (self.entries() or [{}])[-1].get("entry_sha256")
        entry = {"store_version": VERSION, "event_key": key, "record": record,
                 "recorded_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                 "prev_entry_sha256": prev, "sandbox": self.sandbox}
        entry["entry_sha256"] = _entry_sha(entry)
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(entry, sort_keys=True, default=str) + "\n")
        if self.sandbox and self.anchor_dir is None:
            self.last_anchor = {"status": "NOT_COVERED", "reason": "SANDBOX_STORE"}
        else:
            self.last_anchor = AA.anchor(self.path, len(self.entries()),
                                         entry["entry_sha256"], self.anchor_dir)
        return entry

    # ------------------------------------------------------------------ resolve
    def agreement(self) -> Dict[str, str]:
        out = {}
        for key in sorted({e["event_key"] for e in self.entries()}):
            cur = self._current_passes(key)
            if 1 not in cur or 2 not in cur:
                out[key] = "INCOMPLETE"
            elif _label_token(cur[1]["record"]) == _label_token(cur[2]["record"]):
                out[key] = "AGREED"
            else:
                out[key] = "DISAGREED"
        return out

    def adjudication_queue(self) -> List[str]:
        return [k for k, v in self.agreement().items()
                if v == "DISAGREED" and "ADJUDICATION" not in self._current_passes(k)]

    def resolved(self) -> Dict[str, Dict[str, Any]]:
        out = {}
        for key, state in self.agreement().items():
            cur = self._current_passes(key)
            if state == "AGREED":
                out[key] = {"label": cur[1]["record"]["label"], "via": "AGREED"}
            elif state == "DISAGREED" and "ADJUDICATION" in cur:
                out[key] = {"label": cur["ADJUDICATION"]["record"]["label"],
                            "via": "ADJUDICATED",
                            "reason": cur["ADJUDICATION"]["record"]["adjudication_reason"]}
        return out

    def export(self) -> Dict[str, Any]:
        res = self.resolved()
        raw = open(self.path, "rb").read() if os.path.exists(self.path) else b""
        rows = []
        for key, r in sorted(res.items()):
            ev = self.history(key)[0]["record"]["event"]
            rows.append({"event_key": key, "video_sha256": ev["video_sha256"],
                         "contact_frame": ev["contact_frame"],
                         "contact_time_s": ev.get("contact_time_s"),
                         "label": r["label"], "resolved_via": r["via"]})
        agree = self.agreement()
        return {"store_version": VERSION,
                "contract_version": self.contract.get("contract_version"),
                "contract_sha256": self.contract.get("_sha256"),
                "store_sha256": hashlib.sha256(raw).hexdigest(),
                "sandbox": self.sandbox, "rows": rows,
                "counts": dict(collections.Counter(agree.values())),
                "pending_adjudication": len(self.adjudication_queue())}

    def export_guide_schema(self, video_info: Optional[Dict[str, Dict[str, Any]]] = None
                            ) -> List[Dict[str, Any]]:
        """Resolved labels in the EXISTING annotator guide's export schema
        (docs/STROKE_ANNOTATION_GUIDE.md section 9), so the app's consumers keep working.
        Fields the store cannot know come from `video_info` (keyed by video sha256) or are
        null with the reason - never invented."""
        info = video_info or {}
        rows = []
        for key, r in sorted(self.resolved().items()):
            ev = self.history(key)[0]["record"]["event"]
            vi = info.get(ev["video_sha256"]) or {}
            lab = r["label"]
            cf = ev["contact_frame"]
            passes = self._current_passes(key)
            # the moment the label became final: the adjudication, or the later of two agreeing
            # passes - a recorded time, never the export time
            resolving = [passes["ADJUDICATION"]] if "ADJUDICATION" in passes else \
                [passes[k] for k in (1, 2) if k in passes]
            rows.append({
                "video_id": vi.get("video_id"), "sha256": ev["video_sha256"],
                "session_id": vi.get("session_id"), "match_id": vi.get("match_id"),
                "player_id": None, "contact_frame": cf, "start_frame": cf - WINDOW_PRE,
                "end_frame": cf + WINDOW_POST, "fps": vi.get("fps"),
                "label": lab.get("class_name"),
                "resolved_via": r["via"],
                "annotator": [passes[k]["record"]["reviewer_id"] for k in (1, 2) if k in passes],
                "adjudicator": (passes["ADJUDICATION"]["record"]["reviewer_id"]
                                if "ADJUDICATION" in passes else None),
                "annotation_timestamp": max(e["recorded_at"] for e in resolving),
                "annotation_status": "APPROVED" if lab.get("class_name") else
                lab.get("review_state"),
                "rights_reference": vi.get("rights_reference"),
                "contract_version": self.contract.get("contract_version"),
                # the guide's rule: null WITH a reason, in the evidence vocabulary
                "null_reasons": {k: "MISSING:NOT_RECORDED_BY_THE_STORE" for k, v in (
                    ("video_id", vi.get("video_id")), ("session_id", vi.get("session_id")),
                    ("match_id", vi.get("match_id")), ("fps", vi.get("fps")),
                    ("rights_reference", vi.get("rights_reference"))) if v is None}
                | {"player_id": "UNAVAILABLE:HITTER_IDENTITY_IS_NOT_PART_OF_THE_STROKE_LABEL"}})
        return rows
