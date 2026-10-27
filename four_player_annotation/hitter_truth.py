"""
Blind hitter ground truth for four-player badminton (`four_player_hitter_ground_truth/1`):
two independent passes draw the hitter's box at the contact frame, a third person adjudicates.

THIS MODULE IS THE DATA-ACCESS LAYER. Blindness is enforced here, not in a page:
    - it imports the rights gate, the store, the video reader and the settings ONLY. It never
      imports or reads AI outputs, tracker records, dataset references, stroke or hitter-rule
      outputs, or diagnostic results, so nothing model-derived can reach a caller through it;
    - its records hold human evidence only: every value comes from an explicit argument a
      person supplied (a drawn or typed box, a chosen slot, a reason); there is no parameter
      for a track id, a score or a suggestion, and nothing is prefilled or copied between passes;
    - what an identity may read is decided per call: a pass annotator reads its OWN pass only,
      before and after submitting; the adjudicator reads both passes only once both are
      submitted. A refusal names the rule, never the other pass's content.

WHO (the project's own records, re-checked at every call)
    the video          must pass the project's rights gate for its EXACT bytes and the purpose's
                       uses: GROUND_TRUTH = storage + annotation + evaluation, PRACTICE = storage +
                       annotation (the synthetic demo's existing authorization). A refused video
                       is never decoded. A file whose bytes changed since it was opened is refused.
    pass A / pass B    an assigned annotator of the video (owner list) holding exactly one of
                       STROKE_ANNOTATE_PASS_1 (A) / STROKE_ANNOTATE_PASS_2 (B) in the permission
                       ledger; the first such person to save owns that pass for the video.
    adjudicator        the video's assigned adjudicator holding STROKE_ADJUDICATE; never a pass
                       annotator of the video. Also sets the match's slot legend (the project has
                       no separate coordinator permission; blind.py reuses the role the same way).
    IDENTITY IS NOT AUTHENTICATED: an id is a typed claim the ledger authorizes. Every record says
    so (`identity_assurance`), and no record can become evaluation-ready while that is true.

THE RECORDS (one SQLite store per purpose, separate from every other store of the app)
    slot legend    per match group: a human description of P1-P4 (e.g. "far court, red shirt"),
                   set by the adjudicator before any pass starts, then locked, so the slots mean
                   the same people for both passes and the whole match
    annotation     one contact found by one pass: frame index (0-based, container order) and its
                   presentation timestamp (never shifted), the hitter as PERSON_BOX (a box the
                   person drew, source-frame pixels [x1, y1, x2, y2], origin top-left, x right,
                   y down, x1 < x2 <= width, y1 < y2 <= height), UNSURE or NOT_VISIBLE; slot
                   P1-P4 or UNKNOWN; contact and hitter certainty kept apart; reasons; a note;
                   the person's confirmation that the box covers the intended player
    submission     a pass's ownership and its final submission (a submitted pass is final)
    adjudication   per compared item: copies of both pass records, every disagreement, the
                   outcome (CONFIRMED_AGREEMENT / RESOLVED / UNRESOLVED_DISAGREEMENT /
                   NOT_A_CONTACT), the final reading, the rationale and the adjudicator
    Every create, correction, withdrawal, submission and adjudication is in the store's
    append-only, hash-chained audit history; a correction keeps the previous values there.

NOT EVALUATION DATA BY EXISTING. `readiness` lists what is missing; this tool has no way to
register anything for evaluation, and `ground_truth_document` is always marked not ready.
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import json
import math
import os
from typing import Any, Dict, List, Optional, Sequence

from four_player_annotation import rights as R
from four_player_annotation import store as ST

SCHEMA_VERSION = "four_player_hitter_ground_truth/1"
GT_DOCUMENT_SCHEMA = "court_side_attribution_ground_truth/1"
STORE_FILE, PRACTICE_STORE_FILE = "hitter_ground_truth.sqlite", \
    "hitter_ground_truth_practice.sqlite"
GROUND_TRUTH, PRACTICE = "GROUND_TRUTH", "PRACTICE_ONLY"
GT_USES = ("storage", "annotation", "evaluation")
PRACTICE_USES = tuple(R.ANNOTATION_USES)
LEGEND, ANNOTATION = "hitter_gt_slot_legend", "hitter_gt_annotation"
SUBMISSION, ADJUDICATION = "hitter_gt_pass_submission", "hitter_gt_adjudication"
KINDS = (LEGEND, ANNOTATION, SUBMISSION, ADJUDICATION)
PASS_A, PASS_B, ADJUDICATOR = "A", "B", "ADJUDICATOR"
SLOTS = ("P1", "P2", "P3", "P4")
SLOT_UNKNOWN = "UNKNOWN"
PERSON_BOX, UNSURE, NOT_VISIBLE = "PERSON_BOX", "UNSURE", "NOT_VISIBLE"
HITTER_OUTCOMES = (PERSON_BOX, UNSURE, NOT_VISIBLE)
CERTAIN, UNCERTAIN = "CERTAIN", "UNCERTAIN"
CERTAINTIES = (CERTAIN, UNCERTAIN)
# the frozen validation protocol's condition vocabulary, word for word (a test pins it)
REASONS = ("PLAYERS_OVERLAP", "HITTER_WRIST_HIDDEN", "PARTNER_COLLISION",
           "TRACK_SWITCH_SUSPECTED", "NET_LINE_AMBIGUOUS", "HITTER_OFF_FRAME",
           "CONTACT_FRAME_UNCERTAIN")
REASON_TEXT = {
    "PLAYERS_OVERLAP": "overlapping players",
    "HITTER_WRIST_HIDDEN": "hitter partly hidden (striking arm or racket not visible)",
    "PARTNER_COLLISION": "partner collision (both partners swing or cross)",
    "TRACK_SWITCH_SUSPECTED": "suspected identity switch (players swapped through occlusion)",
    "NET_LINE_AMBIGUOUS": "ambiguous court side (net line)",
    "HITTER_OFF_FRAME": "hitter not in view",
    "CONTACT_FRAME_UNCERTAIN": "unclear contact (frame uncertain)"}
HITTER_REASONS = tuple(r for r in REASONS if r != "CONTACT_FRAME_UNCERTAIN")
BOX_SOURCES = ("HUMAN_DRAG", "HUMAN_TYPED")
DRAFT, SUBMITTED, WITHDRAWN = "DRAFT", "SUBMITTED", "WITHDRAWN"
ADJ_OUTCOMES = ("CONFIRMED_AGREEMENT", "RESOLVED", "UNRESOLVED_DISAGREEMENT", "NOT_A_CONTACT")
IDENTITY_ASSURANCE = "LEDGER_AUTHORIZED_TYPED_ID_NOT_AUTHENTICATED"
MIN_BOX_PX = 4                    # declared: a box smaller than this is a slip, not a person
BOX_IOU_AGREE = 0.5               # = the contact-annotation workflow's hitter agreement rule
TOLERANCE_MS = 5 * 1000.0 / 30.0  # = the project's contact event tolerance (5 frames at 30 fps)
MAX_NOTE, MAX_RATIONALE, MAX_LEGEND = 2000, 4000, 200
TIME_EPS = 1e-6


class HitterRefused(PermissionError):
    """The action is not permitted or would break a rule. The message names the rule only."""


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _canon(o) -> str:
    return json.dumps(o, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def store_path_for(cfg_store_path: str, purpose: str, practice_base: Optional[str] = None) -> str:
    """The ground-truth store's own file: never the stroke-annotation store."""
    if purpose == PRACTICE:
        return os.path.join(practice_base or os.path.dirname(cfg_store_path),
                            PRACTICE_STORE_FILE)
    return os.path.join(os.path.dirname(cfg_store_path), STORE_FILE)


def iou(a, b) -> float:
    if not a or not b:
        return 0.0
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def tolerance_frames(fps: float) -> int:
    return int(math.floor(TOLERANCE_MS * float(fps) / 1000.0 + 1e-9))


# ------------------------------------------------------------------ the video
def purpose_refusal(g: Dict[str, Any], purpose: str) -> Optional[str]:
    """Why a cleared gate result still may not serve this purpose (None when it may)."""
    if g.get("verdict") != R.PASS:
        return "VIDEO_NOT_CLEARED_FOR_%s: %s" % (purpose, ", ".join(
            g.get("reasons") or ["NO_REASON"]))
    c = g.get("candidate") or {}
    if purpose == GROUND_TRUTH and "SYNTHETIC" in ("%s %s" % (
            c.get("source"), c.get("dataset"))).upper():
        return "SYNTHETIC_FOOTAGE_IS_NEVER_GROUND_TRUTH"
    return None


def open_video(path: str, gate, purpose: str):
    """(Video, gate result). The gate runs on freshly read bytes BEFORE any decoding; a refused
    video raises here and no frame, probe or frame table is ever read from it."""
    from four_player_annotation import video as V
    if purpose not in (GROUND_TRUTH, PRACTICE):
        raise HitterRefused("UNKNOWN_PURPOSE")
    if purpose == GROUND_TRUTH and hasattr(gate, "demo_sha256"):
        raise HitterRefused("THE_DEMO_GATE_CANNOT_CLEAR_GROUND_TRUTH")
    sha = R.fingerprint(path, fresh=True)
    g = gate.check(sha, path, GT_USES if purpose == GROUND_TRUTH else PRACTICE_USES)
    why = purpose_refusal(g, purpose)
    if why:
        raise HitterRefused(why)
    return V.Video(path, g), g


# ------------------------------------------------------------------ validation
def box_problems(box, width: Optional[int], height: Optional[int]) -> List[str]:
    if not (isinstance(box, (list, tuple)) and len(box) == 4 and all(_int(v) for v in box)):
        return ["BOX_MUST_BE_FOUR_INTEGER_PIXELS"]
    x1, y1, x2, y2 = box
    out = []
    if not (x1 < x2 and y1 < y2):
        out.append("BOX_CORNERS_NOT_ORDERED")
    if not (_int(width) and _int(height)) or width <= 0 or height <= 0:
        return out + ["FRAME_SIZE_UNKNOWN"]
    if x1 < 0 or y1 < 0 or x2 > width or y2 > height:
        out.append("BOX_OUTSIDE_THE_FRAME")
    if x2 - x1 < MIN_BOX_PX or y2 - y1 < MIN_BOX_PX:
        out.append("BOX_SMALLER_THAN_%d_PX" % MIN_BOX_PX)
    return out


def box_from_drag(xs: Sequence[float], ys: Sequence[float], width: int, height: int):
    """The rectangle a person dragged on the frame (the page draws the frame in source-pixel
    coordinates) -> ([x1, y1, x2, y2], cut). Corners are rounded to whole pixels; a drag that runs
    past the frame edge is cut at the edge and `cut` says so, so the page can tell the person
    before they confirm the box. Nothing else changes what the person drew."""
    raw = [min(xs), min(ys), max(xs), max(ys)]
    box = [int(round(float(v))) for v in raw]
    out = [max(0, min(width, box[0])), max(0, min(height, box[1])),
           max(0, min(width, box[2])), max(0, min(height, box[3]))]
    return out, out != box


def reading_problems(r: Dict[str, Any], width, height, frame_count) -> List[str]:
    """The rules of one hitter reading (a pass annotation or an adjudicated final reading)."""
    out = []
    f = r.get("frame_index")
    if not _int(f) or not 0 <= f < (frame_count or 0):
        out.append("FRAME_OUTSIDE_THE_VIDEO")
    hc, cc = r.get("hitter_outcome"), r.get("contact_certainty")
    if hc not in HITTER_OUTCOMES:
        out.append("HITTER_OUTCOME_INVALID")
    if cc not in CERTAINTIES or r.get("hitter_certainty") not in CERTAINTIES:
        out.append("CERTAINTY_INVALID")
    reasons = r.get("uncertainty_reasons")
    if not isinstance(reasons, list) or len(set(reasons)) != len(reasons) or \
            any(x not in REASONS for x in reasons):
        out.append("REASONS_INVALID")
        reasons = []
    slot = r.get("player_slot")
    if slot not in SLOTS + (SLOT_UNKNOWN,):
        out.append("PLAYER_SLOT_INVALID")
    note = r.get("note")
    if not isinstance(note, str) or len(note) > MAX_NOTE:
        out.append("NOTE_INVALID")
    box = r.get("box")
    if hc == PERSON_BOX:
        out += box_problems(box, width, height)
        if r.get("box_source") not in BOX_SOURCES:
            out.append("BOX_SOURCE_MUST_BE_A_HUMAN_ACTION")
        if r.get("box_confirmed") is not True:
            out.append("CONFIRM_THE_BOX_COVERS_THE_INTENDED_PLAYER")
        if slot == SLOT_UNKNOWN and (r.get("hitter_certainty") != UNCERTAIN or
                                     not set(reasons) & set(HITTER_REASONS)):
            out.append("UNKNOWN_SLOT_NEEDS_UNCERTAIN_HITTER_AND_A_REASON")
    elif hc == UNSURE:
        if slot != SLOT_UNKNOWN:
            out.append("UNSURE_HITTER_TAKES_NO_SLOT")
        if box is not None:
            out += box_problems(box, width, height)
            if r.get("box_confirmed") is not True:
                out.append("CONFIRM_THE_BOX_COVERS_THE_INTENDED_PLAYER")
        if not set(reasons) & set(HITTER_REASONS):
            out.append("UNSURE_NEEDS_A_HITTER_REASON")
    elif hc == NOT_VISIBLE:
        if box is not None:
            out.append("NOT_VISIBLE_TAKES_NO_BOX")
        if slot != SLOT_UNKNOWN:
            out.append("NOT_VISIBLE_TAKES_NO_SLOT")
        if not set(reasons) & set(HITTER_REASONS):
            out.append("NOT_VISIBLE_NEEDS_A_HITTER_REASON")
    if hc in (UNSURE, NOT_VISIBLE) and r.get("hitter_certainty") != UNCERTAIN:
        out.append("AN_UNIDENTIFIED_HITTER_IS_UNCERTAIN")
    if cc == UNCERTAIN and "CONTACT_FRAME_UNCERTAIN" not in reasons:
        out.append("UNCERTAIN_CONTACT_NEEDS_CONTACT_FRAME_UNCERTAIN")
    if r.get("hitter_certainty") == UNCERTAIN and not set(reasons) & set(HITTER_REASONS):
        out.append("UNCERTAIN_HITTER_NEEDS_A_HITTER_REASON")
    return out


READING_KEYS = ("frame_index", "hitter_outcome", "box", "box_source", "box_confirmed",
                "player_slot", "contact_certainty", "hitter_certainty", "uncertainty_reasons",
                "note")


def _reading(**kw) -> Dict[str, Any]:
    r = {k: kw.get(k) for k in READING_KEYS}
    r["box"] = list(r["box"]) if isinstance(r["box"], (list, tuple)) else r["box"]
    r["uncertainty_reasons"] = list(r["uncertainty_reasons"] or [])
    r["note"] = r["note"] if r["note"] is not None else ""
    return r


# ------------------------------------------------------------------ the service
class HitterTruthService:
    def __init__(self, store: ST.Store, gate, actor_id: str, purpose: str):
        if purpose not in (GROUND_TRUTH, PRACTICE):
            raise HitterRefused("UNKNOWN_PURPOSE")
        if purpose == PRACTICE and store.mode != ST.SYNTHETIC:
            raise HitterRefused("PRACTICE_NEEDS_A_SYNTHETIC_STORE")
        if purpose == GROUND_TRUTH and (store.mode != ST.REAL or hasattr(gate, "demo_sha256")):
            raise HitterRefused("GROUND_TRUTH_NEEDS_A_REAL_STORE_AND_THE_PROJECT_GATE")
        if os.path.basename(store.path) not in (STORE_FILE, PRACTICE_STORE_FILE):
            raise HitterRefused("NOT_A_HITTER_GROUND_TRUTH_STORE")
        self.store, self.gate, self.purpose = store, gate, purpose
        self.actor = (actor_id or "").strip()

    # -------------------------------------------------------------- gate and identity
    def uses(self) -> tuple:
        return GT_USES if self.purpose == GROUND_TRUTH else PRACTICE_USES

    def _gate(self, video, fresh: bool = False) -> Dict[str, Any]:
        """Re-run the rights gate for this purpose. Every write re-reads the bytes (`fresh`): a
        cached hash would miss bytes changed in place with size and mtime restored."""
        if R.fingerprint(video.path, fresh=fresh) != video.sha256:
            raise HitterRefused("FILE_CHANGED_SINCE_IT_WAS_AUTHORIZED")
        g = self.gate.check(video.sha256, video.path, self.uses())
        why = purpose_refusal(g, self.purpose)
        if why:
            raise HitterRefused(why)
        return g

    def role(self, video, g: Optional[Dict[str, Any]] = None) -> str:
        from src.stroke_temporal import governance as GV
        g = g or self._gate(video)
        if not self.actor:
            raise HitterRefused("NO_IDENTITY_GIVEN")
        rv = (g.get("candidate") or {}).get("reviewers") or {}
        if self.actor == rv.get("adjudicator"):
            if self.actor in (rv.get("annotators") or []):
                raise HitterRefused("ASSIGNED_AS_BOTH_ANNOTATOR_AND_ADJUDICATOR")
            ok, why = self.gate.person(self.actor, GV.ADJUDICATE)
            if not ok:
                raise HitterRefused("NO_ADJUDICATION_PERMISSION: %s" % why)
            return ADJUDICATOR
        if self.actor not in (rv.get("annotators") or []):
            raise HitterRefused("NOT_ASSIGNED_TO_THIS_VIDEO")
        p1 = self.gate.person(self.actor, GV.PASS_1)[0]
        p2 = self.gate.person(self.actor, GV.PASS_2)[0]
        if p1 and p2:
            raise HitterRefused("HOLDS_BOTH_PASS_PERMISSIONS: an independent pass needs exactly "
                                "one")
        if not (p1 or p2):
            raise HitterRefused("NO_PASS_PERMISSION_IN_THE_LEDGER")
        return PASS_A if p1 else PASS_B

    def _session(self, g: Dict[str, Any]) -> Dict[str, Any]:
        c = g.get("candidate") or {}
        return {"session_id": c.get("session_id"), "match_group": c.get("group")}

    def _rights(self, video, g: Dict[str, Any]) -> Dict[str, Any]:
        """The rights decision these records rely on, read from the same project records the
        gate read (never typed)."""
        from src.stroke_temporal import data_readiness as DR
        from src.stroke_temporal import rights_review as RRV
        ctx = DR.load_context(self.gate.paths)
        decls = ctx["rights"].get(video.sha256) or []
        decl = RRV.declaration_sha(decls[0]) if len(decls) == 1 else None
        cur = ctx["reviews"].current(video.sha256, decl)
        cons = ctx["consent"].get(str(self._session(g)["session_id"] or "")) or []
        consent_ok = any(k.get("check") == "player_consent" and k.get("status") == R.PASS
                         for k in g.get("checks") or [])
        return {"decision_entry_sha256": cur.get("entry_sha256"), "declaration_sha256": decl,
                "decision": cur.get("decision"), "permitted_uses": cur.get("permitted_uses"),
                # a reference to the session's existing consent declaration, never a new record
                "consent_declaration_sha256": hashlib.sha256(_canon(cons[0]).encode())
                .hexdigest() if consent_ok and len(cons) == 1 else None,
                "checked_uses": list(self.uses()), "checked_at": _now()}

    def _frame_size(self, video):
        return video.meta.get("width"), video.meta.get("height")

    # -------------------------------------------------------------- the slot legend
    def legend(self, video) -> Optional[Dict[str, Any]]:
        g = self._gate(video)
        self.role(video, g)                       # any assigned, permitted person may read it
        mg = self._session(g)["match_group"]
        return self.store.get_record(LEGEND, "%s:%s" % (self.purpose, mg)) if mg else None

    def set_legend(self, video, descriptions: Dict[str, str]) -> Dict[str, Any]:
        g = self._gate(video, fresh=True)
        if self.role(video, g) != ADJUDICATOR:
            raise HitterRefused("ONLY_THE_ADJUDICATOR_SETS_THE_SLOT_LEGEND")
        mg = self._session(g)["match_group"]
        if not mg:
            raise HitterRefused("VIDEO_HAS_NO_MATCH_GROUP")
        if not isinstance(descriptions, dict) or set(descriptions) != set(SLOTS) or any(
                not isinstance(v, str) or not v.strip() or len(v) > MAX_LEGEND
                for v in descriptions.values()):
            raise HitterRefused("LEGEND_NEEDS_A_DESCRIPTION_FOR_EACH_OF_P1_P4")
        if len({v.strip().lower() for v in descriptions.values()}) != 4:
            raise HitterRefused("LEGEND_DESCRIPTIONS_MUST_DIFFER")
        started = [r for r in self.store.records(ANNOTATION)
                   if r["session"]["match_group"] == mg and r["purpose"] == self.purpose]
        if started:
            raise HitterRefused("LEGEND_LOCKED: a pass has already started in this match")
        key = "%s:%s" % (self.purpose, mg)
        rec = {"schema_version": SCHEMA_VERSION, "purpose": self.purpose, "match_group": mg,
               "slots": {k: descriptions[k].strip() for k in SLOTS}, "set_by": self.actor,
               "identity_assurance": IDENTITY_ASSURANCE, "set_at": _now()}
        cur = self.store.get_record(LEGEND, key)
        if cur is None:
            self.store.insert_record(LEGEND, key, video.sha256, rec, self.actor,
                                     "HT_LEGEND_SET", rec["set_at"])
        else:
            self.store.update_record(LEGEND, key, rec, cur["_revision"], self.actor,
                                     "HT_LEGEND_CHANGED", rec["set_at"])
        return self.store.get_record(LEGEND, key)

    # -------------------------------------------------------------- a pass
    def _submission(self, video, p: str) -> Optional[Dict[str, Any]]:
        return self.store.get_record(SUBMISSION, "%s:%s" % (video.sha256, p))

    def _my_pass(self, video, g) -> str:
        p = self.role(video, g)
        if p not in (PASS_A, PASS_B):
            raise HitterRefused("ONLY_A_PASS_ANNOTATOR_ANNOTATES")
        sub = self._submission(video, p)
        if sub is not None and sub["annotator_id"] != self.actor:
            raise HitterRefused("PASS_%s_BELONGS_TO_ANOTHER_ANNOTATOR" % p)
        return p

    def my_pass(self, video) -> Dict[str, Any]:
        g = self._gate(video)
        p = self._my_pass(video, g)
        sub = self._submission(video, p)
        return {"pass": p, "status": (sub or {}).get("status", "NOT_STARTED"),
                "annotations": self.my_annotations(video)}

    def my_annotations(self, video) -> List[Dict[str, Any]]:
        """This person's own pass records for this video - never the other pass."""
        g = self._gate(video)
        p = self._my_pass(video, g)
        return [r for r in self.store.records(ANNOTATION, video.sha256)
                if r["pass"] == p and r["annotator_id"] == self.actor and
                r["purpose"] == self.purpose]

    def save_annotation(self, video, *, frame_index, hitter_outcome, box=None,
                        box_source=None, box_confirmed=False, player_slot=SLOT_UNKNOWN,
                        contact_certainty=CERTAIN, hitter_certainty=CERTAIN,
                        uncertainty_reasons=(), note="", timestamp_s=None,
                        annotation_id: Optional[str] = None,
                        expected_revision: Optional[int] = None) -> Dict[str, Any]:
        """Create (annotation_id None) or correct one of this person's DRAFT annotations.
        Every value is an explicit human input; a correction keeps the previous values in the
        audit history."""
        g = self._gate(video, fresh=True)
        p = self._my_pass(video, g)
        sub = self._submission(video, p)
        if sub is not None and sub["status"] == SUBMITTED:
            raise HitterRefused("PASS_ALREADY_SUBMITTED: a submitted pass is final")
        sess = self._session(g)
        if not sess["match_group"] or self.store.get_record(
                LEGEND, "%s:%s" % (self.purpose, sess["match_group"])) is None:
            raise HitterRefused("SLOT_LEGEND_NOT_SET: the adjudicator describes P1-P4 first")
        r = _reading(frame_index=frame_index, hitter_outcome=hitter_outcome, box=box,
                     box_source=box_source, box_confirmed=box_confirmed,
                     player_slot=player_slot, contact_certainty=contact_certainty,
                     hitter_certainty=hitter_certainty,
                     uncertainty_reasons=uncertainty_reasons, note=note)
        w, h = self._frame_size(video)
        probs = reading_problems(r, w, h, video.frame_count)
        if probs:
            raise HitterRefused("INVALID_ANNOTATION: " + ", ".join(probs))
        ts = video.time_of(r["frame_index"])
        if timestamp_s is not None and (not isinstance(timestamp_s, (int, float)) or
                                        abs(float(timestamp_s) - ts) > TIME_EPS):
            raise HitterRefused("TIMESTAMP_DOES_NOT_MATCH_THE_FRAME: the frame is never shifted")
        live = [a for a in self.my_annotations(video) if a["status"] == DRAFT and
                a["annotation_id"] != annotation_id]
        if any(a["reading"]["frame_index"] == r["frame_index"] for a in live):
            raise HitterRefused("DUPLICATE_CONTACT_FRAME_IN_THIS_PASS")
        at = _now()
        if annotation_id is None:
            rights = self._rights(video, g)
            missing = [k for k, v in (("rights_decision", rights["decision_entry_sha256"]),
                                      ("rights_declaration", rights["declaration_sha256"]),
                                      ("session_id", sess["session_id"]),
                                      ("match_group", sess["match_group"])) if not v]
            if missing:
                raise HitterRefused("PROVENANCE_MISSING: " + ", ".join(missing))
            if sub is None:
                srec = {"schema_version": SCHEMA_VERSION, "purpose": self.purpose,
                        "video_sha256": video.sha256, "pass": p, "annotator_id": self.actor,
                        "identity_assurance": IDENTITY_ASSURANCE, "status": DRAFT,
                        "started_at": at, "submitted_at": None}
                self.store.insert_record(SUBMISSION, "%s:%s" % (video.sha256, p),
                                         video.sha256, srec, self.actor, "HT_PASS_STARTED", at)
            n = len([a for a in self.store.records(ANNOTATION, video.sha256)
                     if a["pass"] == p])
            aid = "ht_" + hashlib.sha256(("%s|%s|%s|%d|%d" % (
                video.sha256, p, self.actor, r["frame_index"], n)).encode()).hexdigest()[:16]
            rec = {"schema_version": SCHEMA_VERSION, "annotation_id": aid,
                   "purpose": self.purpose, "video_sha256": video.sha256,
                   "rights": rights, "session": sess, "pass": p,
                   "annotator_id": self.actor, "identity_assurance": IDENTITY_ASSURANCE,
                   "status": DRAFT, "reading": r, "timestamp_s": ts,
                   "time_source": "CONTAINER_PRESENTATION_TIMESTAMP",
                   "frame_size": [w, h], "box_coordinates":
                       "source-frame pixels [x1, y1, x2, y2], origin top-left, x right, y down",
                   "evidence": "HUMAN_ONLY", "ai_suggestions_shown": False,
                   "reference_suggestions_shown": False, "created_at": at, "revised_at": at}
            self.store.insert_record(ANNOTATION, aid, video.sha256, rec, self.actor,
                                     "HT_ANNOTATION_CREATED", at)
            return self.store.get_record(ANNOTATION, aid)
        cur = self.store.get_record(ANNOTATION, annotation_id)
        if cur is None or cur["video_sha256"] != video.sha256 or cur["pass"] != p:
            raise HitterRefused("NO_SUCH_ANNOTATION_IN_YOUR_PASS")
        if cur["annotator_id"] != self.actor:
            raise HitterRefused("ANNOTATION_BELONGS_TO_ANOTHER_ANNOTATOR")
        if cur["status"] != DRAFT:
            raise HitterRefused("ONLY_A_DRAFT_ANNOTATION_CAN_BE_CORRECTED")
        if expected_revision is not None and expected_revision != cur["_revision"]:
            raise HitterRefused("RECORD_CHANGED_SINCE_IT_WAS_READ")
        new = {k: v for k, v in cur.items() if k != "_revision"}
        new.update({"reading": r, "timestamp_s": ts, "revised_at": at})
        self.store.update_record(ANNOTATION, annotation_id, new, cur["_revision"], self.actor,
                                 "HT_ANNOTATION_CORRECTED", at)
        return self.store.get_record(ANNOTATION, annotation_id)

    def withdraw_annotation(self, video, annotation_id: str, note: str) -> Dict[str, Any]:
        """Reject one's own DRAFT annotation (e.g. not a contact). Kept, marked WITHDRAWN."""
        g = self._gate(video, fresh=True)
        p = self._my_pass(video, g)
        cur = self.store.get_record(ANNOTATION, annotation_id)
        if cur is None or cur["video_sha256"] != video.sha256 or cur["pass"] != p or \
                cur["annotator_id"] != self.actor:
            raise HitterRefused("NO_SUCH_ANNOTATION_IN_YOUR_PASS")
        if cur["status"] != DRAFT:
            raise HitterRefused("ONLY_A_DRAFT_ANNOTATION_CAN_BE_WITHDRAWN")
        if not isinstance(note, str) or not note.strip():
            raise HitterRefused("A_WITHDRAWAL_NEEDS_A_NOTE")
        at = _now()
        new = {k: v for k, v in cur.items() if k != "_revision"}
        new.update({"status": WITHDRAWN, "withdrawn_note": note.strip()[:MAX_NOTE],
                    "revised_at": at})
        self.store.update_record(ANNOTATION, annotation_id, new, cur["_revision"], self.actor,
                                 "HT_ANNOTATION_WITHDRAWN", at)
        return self.store.get_record(ANNOTATION, annotation_id)

    def submit_pass(self, video, confirm: bool) -> Dict[str, Any]:
        g = self._gate(video, fresh=True)
        p = self._my_pass(video, g)
        if confirm is not True:
            raise HitterRefused("CONFIRM_THE_PASS_IS_COMPLETE")
        sub = self._submission(video, p)
        if sub is None:
            raise HitterRefused("NOTHING_ANNOTATED_IN_THIS_PASS")
        if sub["status"] == SUBMITTED:
            raise HitterRefused("PASS_ALREADY_SUBMITTED")
        at = _now()
        mine = [a for a in self.my_annotations(video) if a["status"] == DRAFT]
        for a in mine:
            new = {k: v for k, v in a.items() if k != "_revision"}
            new.update({"status": SUBMITTED, "revised_at": at})
            self.store.update_record(ANNOTATION, a["annotation_id"], new, a["_revision"],
                                     self.actor, "HT_ANNOTATION_SUBMITTED", at)
        new = {k: v for k, v in sub.items() if k != "_revision"}
        new.update({"status": SUBMITTED, "submitted_at": at, "contacts": len(mine)})
        self.store.update_record(SUBMISSION, "%s:%s" % (video.sha256, p), new,
                                 sub["_revision"], self.actor, "HT_PASS_SUBMITTED", at)
        return self._submission(video, p)

    # -------------------------------------------------------------- adjudication
    def _require_adjudicator(self, video, fresh: bool = False) -> Dict[str, Any]:
        g = self._gate(video, fresh=fresh)
        if self.role(video, g) != ADJUDICATOR:
            raise HitterRefused("ONLY_THE_ADJUDICATOR_COMPARES_AND_ADJUDICATES")
        return g

    def _both_submitted(self, video) -> Dict[str, Dict[str, Any]]:
        subs = {p: self._submission(video, p) for p in (PASS_A, PASS_B)}
        if not all(s and s["status"] == SUBMITTED for s in subs.values()):
            raise HitterRefused("BOTH_PASSES_MUST_BE_SUBMITTED_FIRST")
        people = {subs[PASS_A]["annotator_id"], subs[PASS_B]["annotator_id"]}
        if len(people) != 2:
            raise HitterRefused("THE_TWO_PASSES_NEED_TWO_DIFFERENT_PEOPLE")
        if self.actor in people:
            raise HitterRefused("A_PASS_ANNOTATOR_CANNOT_ADJUDICATE")
        return subs

    def comparison(self, video) -> Dict[str, Any]:
        """Both independent passes side by side, paired by contact time, every disagreement
        named. Nothing is resolved here."""
        self._require_adjudicator(video)
        subs = self._both_submitted(video)
        recs = [r for r in self.store.records(ANNOTATION, video.sha256)
                if r["status"] == SUBMITTED and r["purpose"] == self.purpose]
        a = sorted((r for r in recs if r["pass"] == PASS_A),
                   key=lambda r: r["reading"]["frame_index"])
        b = sorted((r for r in recs if r["pass"] == PASS_B),
                   key=lambda r: r["reading"]["frame_index"])
        tol = tolerance_frames(video.meta.get("fps") or 30.0)
        pairs = sorted(((abs(x["reading"]["frame_index"] - y["reading"]["frame_index"]), i, j)
                        for i, x in enumerate(a) for j, y in enumerate(b)
                        if abs(x["reading"]["frame_index"] - y["reading"]["frame_index"])
                        <= tol))
        used_a, used_b, items = set(), set(), []
        for d, i, j in pairs:
            if i in used_a or j in used_b:
                continue
            used_a.add(i)
            used_b.add(j)
            items.append(self._item(a[i], b[j], tol))
        items += [self._item(x, None, tol) for i, x in enumerate(a) if i not in used_a]
        items += [self._item(None, y, tol) for j, y in enumerate(b) if j not in used_b]
        items.sort(key=lambda it: it["frame_index"])
        return {"tolerance_frames": tol, "pass_annotators": {
            p: subs[p]["annotator_id"] for p in (PASS_A, PASS_B)}, "items": items}

    @staticmethod
    def _item(x, y, tol) -> Dict[str, Any]:
        dis = []
        if x is None or y is None:
            dis.append("CONTACT_FOUND_BY_ONE_PASS_ONLY")
            ra = (x or y)["reading"]
            key = "only_%s:%s" % ("a" if x else "b", (x or y)["annotation_id"])
            return {"item_key": key, "frame_index": ra["frame_index"],
                    "pass_a": copy.deepcopy(x), "pass_b": copy.deepcopy(y),
                    "disagreements": dis, "frame_difference": None, "box_iou": None}
        ra, rb = x["reading"], y["reading"]
        df = rb["frame_index"] - ra["frame_index"]
        if df != 0:                       # any frame difference: the adjudicator picks the frame
            dis.append("CONTACT_TIMING")
        if ra["hitter_outcome"] != rb["hitter_outcome"]:
            dis.append("HITTER_OUTCOME")
        ov = iou(ra["box"], rb["box"]) if ra["box"] and rb["box"] else None
        if (ra["box"] is None) != (rb["box"] is None) or (ov is not None and
                                                          ov < BOX_IOU_AGREE):
            dis.append("HITTER_BOX")
        if ra["player_slot"] != rb["player_slot"]:
            dis.append("PLAYER_SLOT")
        if sorted(ra["uncertainty_reasons"]) != sorted(rb["uncertainty_reasons"]):
            dis.append("UNCERTAINTY_REASONS")
        if (ra["contact_certainty"], ra["hitter_certainty"]) != \
                (rb["contact_certainty"], rb["hitter_certainty"]):
            dis.append("CERTAINTY")
        return {"item_key": "pair:%s:%s" % (x["annotation_id"], y["annotation_id"]),
                "frame_index": min(ra["frame_index"], rb["frame_index"]),
                "pass_a": copy.deepcopy(x), "pass_b": copy.deepcopy(y), "disagreements": dis,
                "frame_difference": df, "box_iou": None if ov is None else round(ov, 4)}

    def adjudicate(self, video, item_key: str, outcome: str, rationale: str, *,
                   choose: Optional[str] = None, final: Optional[Dict[str, Any]] = None,
                   expected_revision: Optional[int] = None) -> Dict[str, Any]:
        """The adjudicator's decision on one compared item. Never automatic: CONFIRMED_AGREEMENT
        only when the passes agree, and even then the adjudicator chooses whose reading stands;
        RESOLVED needs the adjudicator's own final reading or an explicit choice; disagreements
        may stay UNRESOLVED_DISAGREEMENT (excluded)."""
        self._require_adjudicator(video, fresh=True)
        cmp_ = self.comparison(video)
        item = next((it for it in cmp_["items"] if it["item_key"] == item_key), None)
        if item is None:
            raise HitterRefused("NO_SUCH_ITEM")
        if outcome not in ADJ_OUTCOMES:
            raise HitterRefused("OUTCOME_MUST_BE_ONE_OF: " + ", ".join(ADJ_OUTCOMES))
        if not isinstance(rationale, str) or not rationale.strip() or \
                len(rationale) > MAX_RATIONALE:
            raise HitterRefused("A_RATIONALE_IS_REQUIRED")
        chosen = None
        if choose is not None:
            if choose not in (PASS_A, PASS_B):
                raise HitterRefused("CHOOSE_PASS_A_OR_B")
            chosen = item["pass_a" if choose == PASS_A else "pass_b"]
            if chosen is None:
                raise HitterRefused("THAT_PASS_HAS_NO_READING_FOR_THIS_ITEM")
        result = None
        if outcome == "CONFIRMED_AGREEMENT":
            if item["disagreements"]:
                raise HitterRefused("THE_PASSES_DISAGREE: record RESOLVED or "
                                    "UNRESOLVED_DISAGREEMENT")
            if chosen is None or final is not None:
                raise HitterRefused("CONFIRMED_AGREEMENT_NEEDS_A_CHOSEN_PASS_AND_NO_NEW_READING")
            result = copy.deepcopy(chosen["reading"])
        elif outcome == "RESOLVED":
            if (chosen is None) == (final is None):
                raise HitterRefused("RESOLVED_NEEDS_EITHER_A_CHOSEN_PASS_OR_YOUR_OWN_READING")
            if final is not None:
                extra = sorted(set(final) - set(READING_KEYS)) if isinstance(final, dict) \
                    else ["NOT_A_MAPPING"]
                if extra:
                    raise HitterRefused("UNKNOWN_FIELDS_IN_FINAL_READING: " + ", ".join(extra))
                result = _reading(**{k: final.get(k) for k in READING_KEYS})
                w, h = self._frame_size(video)
                probs = reading_problems(result, w, h, video.frame_count)
                if probs:
                    raise HitterRefused("INVALID_FINAL_READING: " + ", ".join(probs))
            else:
                result = copy.deepcopy(chosen["reading"])
        elif chosen is not None or final is not None:
            raise HitterRefused("NO_READING_IS_RECORDED_WITH_" + outcome)
        key = "%s:%s" % (video.sha256, item_key)
        if result is not None and any(
                a["item_key"] != item_key and a["final_reading"] and
                a["final_reading"]["frame_index"] == result["frame_index"]
                for a in self.store.records(ADJUDICATION, video.sha256)
                if a["purpose"] == self.purpose):
            raise HitterRefused("ANOTHER_ADJUDICATED_CONTACT_ALREADY_HAS_THIS_FRAME")
        at = _now()
        rec = {"schema_version": SCHEMA_VERSION, "purpose": self.purpose,
               "video_sha256": video.sha256, "item_key": item_key,
               "pass_a": item["pass_a"], "pass_b": item["pass_b"],
               "disagreements": item["disagreements"],
               "frame_difference": item["frame_difference"], "box_iou": item["box_iou"],
               "outcome": outcome, "chosen_pass": choose, "final_reading": result,
               "final_timestamp_s": None if result is None else
               video.time_of(result["frame_index"]),
               "rationale": rationale.strip(), "adjudicator_id": self.actor,
               "identity_assurance": IDENTITY_ASSURANCE, "resolved_automatically": False,
               "adjudicated_at": at}
        cur = self.store.get_record(ADJUDICATION, key)
        if cur is None:
            self.store.insert_record(ADJUDICATION, key, video.sha256, rec, self.actor,
                                     "HT_ADJUDICATED", at)
        else:
            if expected_revision is not None and expected_revision != cur["_revision"]:
                raise HitterRefused("RECORD_CHANGED_SINCE_IT_WAS_READ")
            self.store.update_record(ADJUDICATION, key, rec, cur["_revision"], self.actor,
                                     "HT_READJUDICATED", at)
        return self.store.get_record(ADJUDICATION, key)

    def adjudications(self, video) -> List[Dict[str, Any]]:
        self._require_adjudicator(video)
        return [r for r in self.store.records(ADJUDICATION, video.sha256)
                if r["purpose"] == self.purpose]

    # -------------------------------------------------------------- history
    def history(self, video) -> List[Dict[str, Any]]:
        """Audit entries this identity may see: a pass annotator sees its own actions only; the
        adjudicator sees pass details only once both passes are submitted."""
        g = self._gate(video)
        role = self.role(video, g)
        rows = [h for h in self.store.history() if h["video_sha256"] == video.sha256]
        if role in (PASS_A, PASS_B):
            return [h for h in rows if h["actor"] == self.actor]
        try:
            self._both_submitted(video)
            return rows
        except HitterRefused:
            return [h if not h["action"].startswith(("HT_ANNOTATION", "HT_PASS")) else
                    {**h, "event_id": None, "detail": {
                        "redacted": "pass record: shown once both passes are submitted"}}
                    for h in rows]

    # -------------------------------------------------------------- readiness and the document
    def readiness(self, video, perception_records: Optional[Dict[str, Any]] = None
                  ) -> Dict[str, Any]:
        """Everything still missing before these labels could be considered for evaluation.
        This tool never registers anything: registration belongs to the frozen protocol's own
        procedure, after every approval exists."""
        self.role(video, self._gate(video))
        reasons = []
        if self.purpose == PRACTICE:
            reasons.append("SYNTHETIC_PRACTICE_NEVER_GROUND_TRUTH")
        reasons.append("IDENTITY_NOT_AUTHENTICATED: identities are typed ids authorized by the "
                       "permission ledger; no authentication exists")
        g = self.gate.check(video.sha256, video.path, GT_USES)
        if g.get("verdict") != R.PASS:
            reasons.append("RIGHTS_NOT_CLEARED_FOR_EVALUATION: " +
                           ", ".join(g.get("reasons") or []))
        subs = {p: self._submission(video, p) for p in (PASS_A, PASS_B)}
        for p, s in subs.items():
            if not s or s["status"] != SUBMITTED:
                reasons.append("PASS_%s_NOT_SUBMITTED" % p)
        if all(s and s["status"] == SUBMITTED for s in subs.values()):
            try:
                items = self.comparison(video)["items"]
                done = {r["item_key"] for r in self.store.records(ADJUDICATION, video.sha256)}
                open_ = [it for it in items if it["item_key"] not in done]
                if open_:
                    reasons.append("ITEMS_NOT_ADJUDICATED:%d" % len(open_))
            except HitterRefused as exc:
                reasons.append("ADJUDICATION_NOT_AVAILABLE: %s" % str(exc).split(":")[0])
        if not perception_records or not perception_records.get("sha256"):
            reasons.append("PERCEPTION_RECORDS_NOT_FROZEN")
        reasons.append("PRIOR_DATA_USE_NOT_CHECKED_HERE: the frozen protocol checks development "
                       "and consumed-test use at registration; this tool does not")
        reasons.append("HELDOUT_REGISTRATION_MISSING: the match is not registered as a held-out "
                       "evaluation match (an owner procedure outside this tool)")
        return {"status": "NOT_READY", "evaluation_ready": False, "reasons": reasons}

    def ground_truth_document(self, video, perception_records: Optional[Dict[str, Any]] = None
                              ) -> Dict[str, Any]:
        """The adjudicated labels in the frozen protocol's ground-truth format, built in memory
        and ALWAYS marked not ready. Not a registration; nothing is written."""
        g = self._require_adjudicator(video)
        subs = self._both_submitted(video)
        adjs = self.adjudications(video)
        sess = self._session(g)
        recs = [r for r in self.store.records(ANNOTATION, video.sha256)
                if r["status"] == SUBMITTED and r["purpose"] == self.purpose]
        rights = self._rights(video, g)

        def h(rows):
            return hashlib.sha256(_canon([{k: v for k, v in r.items() if k != "_revision"}
                                          for r in rows]).encode()).hexdigest()
        contacts = []
        for adj in sorted(adjs, key=lambda a: a["item_key"]):
            if adj["outcome"] == "NOT_A_CONTACT":
                continue
            f = adj["final_reading"]
            if f is None:                     # UNRESOLVED_DISAGREEMENT: no hitter is asserted
                both = [p["reading"] for p in (adj["pass_a"], adj["pass_b"]) if p]
                frame = min(r["frame_index"] for r in both)
                reasons = sorted({x for r in both for x in r["uncertainty_reasons"]})
                hitter = {"kind": UNSURE}
            else:
                frame, reasons = f["frame_index"], sorted(f["uncertainty_reasons"])
                hitter = {"kind": f["hitter_outcome"]}
                if f["hitter_outcome"] == PERSON_BOX and f["player_slot"] in SLOTS:
                    hitter.update(box=list(f["box"]), player_slot=f["player_slot"])
                elif f["hitter_outcome"] == PERSON_BOX:
                    hitter = {"kind": UNSURE}  # a box without an identified slot names nobody
            contacts.append({"frame": frame, "origin": "MANUAL",
                             "ai_suggestions_shown": False,
                             "reference_suggestions_shown": False,
                             "adjudication": adj["outcome"], "hitter": hitter,
                             "conditions": reasons})
        contacts.sort(key=lambda c: c["frame"])
        session = {
            "session_id": sess["session_id"], "video_sha256": video.sha256,
            "match_group": sess["match_group"], "partition": "UNREGISTERED",
            "player_slots": list(SLOTS),
            "permissions": {"rights_decision_ref": rights["decision_entry_sha256"],
                            "declaration_sha256": rights["declaration_sha256"],
                            "consent_ref": rights["consent_declaration_sha256"]},
            "annotators": {"pass_1": subs[PASS_A]["annotator_id"],
                           "pass_2": subs[PASS_B]["annotator_id"],
                           "adjudicator": self.actor},
            "label_files": {"pass_1_sha256": h([r for r in recs if r["pass"] == PASS_A]),
                            "pass_2_sha256": h([r for r in recs if r["pass"] == PASS_B]),
                            "adjudicated_sha256": h(adjs)},
            "records": dict(perception_records or {"path": None, "sha256": None}),
            "video_context": {"fps": video.meta.get("fps"), "width": video.meta.get("width"),
                              "height": video.meta.get("height")},
            "contacts": contacts}
        doc = {"schema": GT_DOCUMENT_SCHEMA, "template": False, "protocol_sha256": None,
               "purpose": self.purpose, "identity_assurance": IDENTITY_ASSURANCE,
               "sessions": [session]}
        return {"document": doc, "evaluation_ready": False,
                "readiness": self.readiness(video, perception_records),
                "excluded": {"not_a_contact": sum(1 for a in adjs
                                                  if a["outcome"] == "NOT_A_CONTACT")}}
