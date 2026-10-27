"""
Every annotation action, with its rules. The UI calls only this; tests drive it directly.

EVERY WRITE RE-CHECKS, AT THE MOMENT OF THE ACTION
    the video: the project's rights gate must PASS for `annotation` on these exact bytes;
    the person: annotate actions need STROKE_ANNOTATE_PASS_1 or _PASS_2 and an assignment as
    an annotator of this video; review needs STROKE_ADJUDICATE, the adjudicator assignment, and
    must not be the event's annotator. A typed identity is only a claim; the ledger decides.

WHAT AN AI OUTPUT CAN DO
    propose a contact frame (a DRAFT event with no hitter and no stroke) and be shown as an
    overlay. It never fills the hitter or the stroke, never confirms, never verifies.

WHAT A DATASET REFERENCE CAN DO (references.py)
    be shown when it is ALIGNED with these exact bytes. A person decides: ACCEPT or CORRECT
    (only after stating they looked at the frames) creates a DRAFT event carrying the values the
    person accepted; REJECT, UNKNOWN or UNRESOLVED create nothing. The reference's own label is
    kept apart (decision record and the event's source_refs), and the event still needs the
    person's confirmations to be submitted. A reference never grants access to a video.

STATE CHANGES
    create (AI import or by hand)           -> DRAFT
    submit (person confirms hitter, stroke) -> PENDING
    flag                                    -> NEEDS_REVIEW
    reject candidate (with reason)          -> REJECTED
    review: approve / return / reject       -> VERIFIED / NEEDS_REVIEW / REJECTED
    a substantive edit after submission     -> DRAFT again (confirmations and review cleared)
    delete (DRAFT or PENDING, own events)   -> hidden; record and history kept
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

from four_player_annotation import blind as BL
from four_player_annotation import rights as R
from four_player_annotation import schema as SC
from four_player_annotation import store as ST

SUBSTANTIVE = ("contact_frame", "contact_interval", "hitter", "hitter_track_id_at_contact",
               "stroke_label", "stroke_status", "contact_visibility", "contact_quality",
               "rally_number", "hitter_uncertainty", "stroke_uncertainty")
SUGGESTION_FIELDS = ("hitter", "stroke_status", "stroke_label")
# while an event is in a blind two-pass sample, these are decided in that workflow only
BLIND_LOCKED = ("contact_frame", "contact_interval", "hitter", "hitter_uncertainty",
                "hitter_track_id_at_contact", "stroke_status", "stroke_label",
                "stroke_uncertainty")
EDITABLE = SUBSTANTIVE + ("annotator_notes",)
# a person's decision on one aligned dataset reference
REF_KIND, REF_SCHEMA = "REFERENCE_DECISION", "four_player_reference_decision/1"
REF_ACCEPT, REF_CORRECT, REF_REJECT, REF_UNKNOWN, REF_UNRESOLVED = (
    "ACCEPT", "CORRECT", "REJECT", "UNKNOWN", "UNRESOLVED")
REF_DECISIONS = (REF_ACCEPT, REF_CORRECT, REF_REJECT, REF_UNKNOWN, REF_UNRESOLVED)
REF_VALUE_FIELDS = ("contact_frame", "hitter", "stroke_status", "stroke_label")
# what a decision was made on; a change in any of these means the reference itself changed
REF_COMPARED = ("frame", "hitter_slot", "stroke_source_label", "stroke_candidate",
                "stroke_mapping", "rally_position")


def reference_changed(prev: Optional[Dict[str, Any]], sug: Dict[str, Any]) -> bool:
    """Was `prev` (a decision record) made on a different version of this reference?"""
    if not prev:
        return False
    old = prev.get("reference") or {}
    return any(old.get(k) != sug.get(k) for k in REF_COMPARED) or \
        (old.get("alignment") or {}).get("evidence") != (sug.get("alignment") or {}).get(
            "evidence")


class ActionRefused(PermissionError):
    """The action is not permitted, or would break a rule. The message names why."""


class VideoContext:
    """One cleared video, as the service needs it. `time_of` maps a frame to container time."""

    def __init__(self, *, sha256: str, path: Optional[str], gate: Dict[str, Any],
                 frame_count: int, fps: Optional[float], time_of, match_id: Optional[str] = None):
        self.sha256 = sha256
        self.path = path
        self.gate = gate
        self.frame_count = int(frame_count)
        self.fps = fps
        self.time_of = time_of
        cand = (gate or {}).get("candidate") or {}
        self.match_id = match_id or (cand.get("group") if SC.is_identifier(cand.get("group"))
                                     else SC.default_match_id(sha256))


class AnnotationService:
    def __init__(self, store: ST.Store, taxonomy: Dict[str, Any], gate: R.RightsGate,
                 actor_id: str, duplicate_tolerance_at_30fps: int = 5,
                 guidance: Optional[Dict[str, Any]] = None):
        self.store = store
        self.taxonomy = taxonomy
        self.gate = gate
        self.actor = (actor_id or "").strip()
        self.tol30 = int(duplicate_tolerance_at_30fps)
        self.synthetic = store.mode == ST.SYNTHETIC
        # the draft guidance the annotator works under; stored on every new event
        self.guidance_ref = (guidance or {}).get("ref")

    # ------------------------------------------------------------------ permission
    def _recheck(self, video: VideoContext) -> Dict[str, Any]:
        """The gate, again, now. A decision revoked since the video was opened takes effect."""
        g = self.gate.check(video.sha256, video.path, R.ANNOTATION_USES)
        if g["verdict"] != R.PASS:
            raise ActionRefused("VIDEO_NOT_CLEARED_FOR_ANNOTATION: " + ", ".join(g["reasons"]))
        return g

    def _require_annotator(self, video: VideoContext) -> None:
        g = self._recheck(video)
        roles = self.gate.roles(self.actor, g)
        if not roles["annotate"]:
            raise ActionRefused("NOT_PERMITTED_TO_ANNOTATE: " + ", ".join(
                roles["why_not_annotate"]))

    def _require_reviewer(self, video: VideoContext, rec: Dict[str, Any]) -> None:
        g = self._recheck(video)
        roles = self.gate.roles(self.actor, g)
        if not roles["review"]:
            raise ActionRefused("NOT_PERMITTED_TO_REVIEW: " + ", ".join(roles["why_not_review"]))
        if self.actor == rec.get("annotator_id") or self.actor in (
                rec.get("hitter_confirmed_by"), rec.get("stroke_confirmed_by")):
            raise ActionRefused("A_REVIEWER_CANNOT_REVIEW_THEIR_OWN_ANNOTATION")

    # ------------------------------------------------------------------ helpers
    def _tolerance(self, video: VideoContext) -> int:
        fps = video.fps or 30.0
        return max(1, int(round(self.tol30 * fps / 30.0)))

    def _active(self, video: VideoContext) -> List[Dict[str, Any]]:
        return [e for e in self.store.events(video.sha256)
                if e["status"] != SC.REJECTED and not e["deleted"]]

    def _check_frame(self, video: VideoContext, frame: int, own_id: Optional[str] = None
                     ) -> Optional[str]:
        """Refuses an out-of-range frame or an exact duplicate; returns a near-duplicate's id."""
        if not isinstance(frame, int) or isinstance(frame, bool) or not \
                0 <= frame < video.frame_count:
            raise ActionRefused("CONTACT_FRAME_OUT_OF_RANGE: %r not in 0..%d"
                                % (frame, video.frame_count - 1))
        near = None
        for e in self._active(video):
            if e["event_id"] == own_id:
                continue
            if e["contact_frame"] == frame:
                raise ActionRefused("DUPLICATE_CONTACT_FRAME: event %s is already at frame %d"
                                    % (e["event_id"], frame))
            if abs(e["contact_frame"] - frame) <= self._tolerance(video):
                near = e["event_id"]
        return near

    def _validate(self, rec: Dict[str, Any], video: VideoContext) -> None:
        bad = SC.validate_event(rec, self.taxonomy, video.frame_count)
        if bad:
            raise ActionRefused("INVALID_RECORD: " + ", ".join(bad))

    def _get(self, event_id: str, video: VideoContext) -> Dict[str, Any]:
        rec = self.store.get(event_id)
        if rec is None or rec["video_sha256"] != video.sha256:
            raise ActionRefused("NO_SUCH_EVENT_FOR_THIS_VIDEO")
        if rec["deleted"]:
            raise ActionRefused("EVENT_IS_DELETED")
        return rec

    def _save(self, rec: Dict[str, Any], video: VideoContext, action: str,
              detail: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        rev = rec.pop("_revision")
        rec["modified_at"] = SC.now()
        self._validate(rec, video)
        new_rev = self.store.update_event(rec, rev, self.actor, action, rec["modified_at"],
                                          detail)
        rec["_revision"] = new_rev
        return rec

    # ------------------------------------------------------------------ creation
    def import_ai_candidates(self, video: VideoContext, candidates: List[Dict[str, Any]],
                             rally_number: int = 1, ai_shown: bool = True,
                             analysis_ref: Optional[str] = None) -> Dict[str, Any]:
        """One DRAFT per AI contact event not imported before. No hitter, no stroke."""
        self._require_annotator(video)
        made, skipped = [], []
        existing = {r.get("source_refs", [{}])[0].get("source_ref")
                    for r in self.store.events(video.sha256, include_deleted=True)
                    if r.get("origin") == SC.AI_PROPOSED and r.get("source_refs")}
        for c in candidates:
            if c["source_ref"] in existing:
                skipped.append((c["source_ref"], "ALREADY_IMPORTED"))
                continue
            try:
                near = self._check_frame(video, c["frame"])
            except ActionRefused as exc:
                skipped.append((c["source_ref"], str(exc).split(":")[0]))
                continue
            rec = SC.new_event(
                video_sha256=video.sha256, match_id=video.match_id, rally_number=rally_number,
                contact_frame=c["frame"], contact_time_s=video.time_of(c["frame"]),
                origin=SC.AI_PROPOSED, origin_key="ai:" + c["source_ref"],
                annotator_id=self.actor, taxonomy=self.taxonomy, interval=c.get("interval"),
                source_refs=[{"source": c["source"], "source_ref": c["source_ref"],
                              "analysis_ref": analysis_ref, "ai_frame": c["frame"],
                              "ai_interval": c.get("interval"), "ai_status": c.get("ai_status"),
                              "verified": False}],
                ai_suggestions_shown=ai_shown, synthetic=self.synthetic,
                guidance_version=self.guidance_ref)
            rec["near_duplicate_of"] = near
            self._validate(rec, video)
            try:
                self.store.insert_event(rec, "ai:" + c["source_ref"], self.actor,
                                        "CREATE_FROM_AI_CANDIDATE", rec["created_at"])
            except ST.StoreError:
                skipped.append((c["source_ref"], "DUPLICATE_EVENT"))
                continue
            made.append(rec["event_id"])
        return {"created": made, "skipped": skipped}

    def create_manual(self, video: VideoContext, frame: int, rally_number: int = 1,
                      ai_shown: bool = False) -> Dict[str, Any]:
        self._require_annotator(video)
        near = self._check_frame(video, frame)
        created = SC.now()
        key = "manual:%s:%s:%d" % (self.actor, created, frame)
        rec = SC.new_event(
            video_sha256=video.sha256, match_id=video.match_id, rally_number=rally_number,
            contact_frame=frame, contact_time_s=video.time_of(frame), origin=SC.MANUAL,
            origin_key=key, annotator_id=self.actor, taxonomy=self.taxonomy,
            ai_suggestions_shown=ai_shown, synthetic=self.synthetic,
            guidance_version=self.guidance_ref)
        rec["near_duplicate_of"] = near
        self._validate(rec, video)
        self.store.insert_event(rec, key, self.actor, "CREATE_MANUAL", rec["created_at"])
        return self.store.get(rec["event_id"])

    # ------------------------------------------------------------------ dataset references
    def linked_event_active(self, prev: Optional[Dict[str, Any]]) -> bool:
        """Does a decision's event still stand (not deleted, not rejected)?"""
        if not prev or not prev.get("event_id"):
            return False
        e = self.store.get(prev["event_id"])
        return bool(e) and not e.get("deleted") and e.get("status") != SC.REJECTED

    def decide_reference(self, video: VideoContext, index, source_record_id: str, decision: str,
                         *, verified: bool = False, note: str = "",
                         corrected: Optional[Dict[str, Any]] = None,
                         rally_number: int = 1) -> Dict[str, Any]:
        """A person's decision on one dataset reference. The suggestion is re-derived from the
        index for THESE bytes, so only an aligned reference can be decided at all. A reference
        was shown, so anything created from it records that suggestions were shown."""
        self._require_annotator(video)
        if decision not in REF_DECISIONS:
            raise ActionRefused("REFERENCE_DECISION_INVALID: %r" % decision)
        sug = next((s for s in index.suggestions(video.sha256, video.frame_count,
                                                 self.taxonomy["labels"])
                    if s["source_record_id"] == source_record_id), None)
        if sug is None:
            raise ActionRefused("REFERENCE_NOT_ALIGNED_WITH_THIS_VIDEO: %s" % source_record_id)
        key = "%s|%s" % (video.sha256, source_record_id)
        prev = self.store.get_record(REF_KIND, key)
        if self.linked_event_active(prev):
            raise ActionRefused("REFERENCE_ALREADY_ACCEPTED: change event %s in the event "
                                "workflow" % prev["event_id"])
        note = (note or "").strip()
        values, event_id = None, None
        if decision in (REF_ACCEPT, REF_CORRECT):
            if verified is not True:
                raise ActionRefused("VISUAL_VERIFICATION_REQUIRED: look at the frames around the "
                                    "reference before accepting or correcting it")
            values = {"contact_frame": sug["frame"],
                      "hitter": sug["hitter_slot"] or SC.HITTER_UNRESOLVED,
                      "stroke_status": SC.LABELLED if sug["stroke_candidate"] else SC.UNRESOLVED,
                      "stroke_label": sug["stroke_candidate"]}
            if decision == REF_CORRECT:
                bad = sorted(set(corrected or {}) - set(REF_VALUE_FIELDS))
                if bad:
                    raise ActionRefused("CORRECTION_FIELDS_NOT_ALLOWED: %s" % bad)
                new = {**values, **(corrected or {})}
                if new == values:
                    raise ActionRefused("A_CORRECTION_MUST_CHANGE_SOMETHING")
                values = new
            # a new attempt after a deleted or rejected event gets its own event id
            attempt = (prev["_revision"] + 1) if prev else 1
            event_id = self._create_from_reference(video, sug, values, rally_number,
                                                   attempt)["event_id"]
        elif decision in (REF_REJECT, REF_UNKNOWN) and not note:
            raise ActionRefused("A_NOTE_IS_REQUIRED: say why")
        rec = {"schema": REF_SCHEMA, "video_sha256": video.sha256,
               "source_dataset": sug["source_dataset"], "source_record_id": source_record_id,
               "reference": copy.deepcopy(sug), "decision": decision, "human_values": values,
               "visual_verification": bool(verified), "note": note, "event_id": event_id,
               "decided_by": self.actor, "decided_at": SC.now(), "synthetic": self.synthetic}
        if prev:
            self.store.update_record(REF_KIND, key, rec, prev["_revision"], self.actor,
                                     "REFERENCE_" + decision, rec["decided_at"])
        else:
            self.store.insert_record(REF_KIND, key, video.sha256, rec, self.actor,
                                     "REFERENCE_" + decision, rec["decided_at"])
        return rec

    def _create_from_reference(self, video: VideoContext, sug: Dict[str, Any],
                               values: Dict[str, Any], rally_number: int, attempt: int
                               ) -> Dict[str, Any]:
        frame = values["contact_frame"]
        near = self._check_frame(video, frame)
        key = "reference:%s:%d" % (sug["source_record_id"], attempt)
        rec = SC.new_event(
            video_sha256=video.sha256, match_id=video.match_id, rally_number=rally_number,
            contact_frame=frame, contact_time_s=video.time_of(frame),
            origin=SC.REFERENCE_SUGGESTED, origin_key=key, annotator_id=self.actor,
            taxonomy=self.taxonomy,
            source_refs=[{"source": "REFERENCE:" + sug["source_dataset"],
                          "source_ref": sug["source_record_id"], "alignment": sug["alignment"],
                          "reference_label": {k: sug[k] for k in (
                              "frame", "hitter_slot", "stroke_source_label", "stroke_candidate",
                              "stroke_mapping", "rally_position")},
                          "verified": False}],
            ai_suggestions_shown=True, synthetic=self.synthetic,
            guidance_version=self.guidance_ref)
        rec.update(hitter=values["hitter"], stroke_status=values["stroke_status"],
                   stroke_label=values["stroke_label"])
        rec["near_duplicate_of"] = near
        self._validate(rec, video)
        self.store.insert_event(rec, key, self.actor, "CREATE_FROM_REFERENCE", rec["created_at"])
        return self.store.get(rec["event_id"])

    # ------------------------------------------------------------------ editing
    def edit(self, video: VideoContext, event_id: str, changes: Dict[str, Any],
             expected_revision: int, ai_shown: bool = False) -> Dict[str, Any]:
        self._require_annotator(video)
        rec = self._get(event_id, video)
        if rec["_revision"] != expected_revision:
            raise ActionRefused("EVENT_CHANGED_SINCE_IT_WAS_READ")
        unknown = sorted(set(changes) - set(EDITABLE))
        if unknown:
            raise ActionRefused("NOT_EDITABLE: " + ", ".join(unknown))
        if set(changes) & set(BLIND_LOCKED) and \
                event_id in BL.events_in_samples(self.store, video.sha256):
            raise ActionRefused("EVENT_IN_A_BLIND_SAMPLE: its contact, hitter and stroke are "
                                "labelled in the blind two-pass workflow")
        if rec["status"] == SC.REJECTED and rec["review_status"] == "REJECTED":
            raise ActionRefused("REJECTED_ON_REVIEW_IS_CLOSED: create a new event if needed")
        new = copy.deepcopy(rec)
        new.update(changes)
        substantive = any(new.get(k) != rec.get(k) for k in SUBSTANTIVE)
        if new["contact_frame"] != rec["contact_frame"]:
            new["near_duplicate_of"] = self._check_frame(video, new["contact_frame"], event_id)
            new["contact_time_s"] = video.time_of(new["contact_frame"])
            new["contact_time_source"] = SC.TIME_SOURCE_PTS
        if new["rally_number"] != rec["rally_number"]:
            new["rally_id"] = SC.rally_id(new["match_id"], new["rally_number"])
        if new.get("stroke_status") != SC.LABELLED:
            new["stroke_label"] = None
        if substantive:
            new["hitter_confirmed_by"] = None
            new["stroke_confirmed_by"] = None
            if rec["status"] in (SC.PENDING, SC.VERIFIED, SC.NEEDS_REVIEW, SC.REJECTED):
                new["status"] = SC.DRAFT
                new["review_status"] = "NOT_REVIEWED"
                new["reviewer_id"] = None
        new["ai_suggestions_shown"] = bool(rec["ai_suggestions_shown"] or ai_shown)
        return self._save(new, video, "EDIT", {"substantive": substantive,
                                               "previous_status": rec["status"]})

    def submit(self, video: VideoContext, event_id: str, expected_revision: int, *,
               confirm_hitter: bool, confirm_stroke: bool, ai_shown: bool = False
               ) -> Dict[str, Any]:
        """A person confirms what they chose. Unresolved values cannot be submitted."""
        self._require_annotator(video)
        rec = self._get(event_id, video)
        if rec["_revision"] != expected_revision:
            raise ActionRefused("EVENT_CHANGED_SINCE_IT_WAS_READ")
        if rec["status"] not in (SC.DRAFT, SC.NEEDS_REVIEW):
            raise ActionRefused("ONLY_DRAFT_OR_NEEDS_REVIEW_EVENTS_CAN_BE_SUBMITTED")
        if event_id in BL.events_in_samples(self.store, video.sha256):
            raise ActionRefused("EVENT_IN_A_BLIND_SAMPLE: submit it in the blind two-pass "
                                "workflow")
        if not (confirm_hitter is True and confirm_stroke is True):
            raise ActionRefused("HUMAN_CONFIRMATION_REQUIRED_FOR_HITTER_AND_STROKE")
        if rec["hitter"] == SC.HITTER_UNRESOLVED:
            raise ActionRefused("HITTER_UNRESOLVED: choose A-D or UNKNOWN, or flag for review")
        if rec["stroke_status"] == SC.UNRESOLVED:
            raise ActionRefused("STROKE_UNRESOLVED: choose a label or UNKNOWN, or flag for "
                                "review")
        # "unknown" is a decision, and a decision needs its reason - recorded separately for
        # the hitter and for the stroke
        if rec["hitter"] == SC.HITTER_UNKNOWN and not rec.get("hitter_uncertainty"):
            raise ActionRefused("HITTER_UNKNOWN_NEEDS_A_REASON: record why the hitter cannot "
                                "be identified")
        if rec["stroke_status"] == SC.UNKNOWN and not rec.get("stroke_uncertainty"):
            raise ActionRefused("STROKE_UNKNOWN_NEEDS_A_REASON: record why the stroke cannot "
                                "be labelled (POSSIBLE_PUSH_RUSH for a push / rush)")
        new = copy.deepcopy(rec)
        new.update({"status": SC.PENDING, "hitter_confirmed_by": self.actor,
                    "stroke_confirmed_by": self.actor, "review_status": "NOT_REVIEWED",
                    "reviewer_id": None,
                    "ai_suggestions_shown": bool(rec["ai_suggestions_shown"] or ai_shown)})
        return self._save(new, video, "SUBMIT")

    def flag_needs_review(self, video: VideoContext, event_id: str, expected_revision: int,
                          note: str) -> Dict[str, Any]:
        self._require_annotator(video)
        rec = self._get(event_id, video)
        if rec["_revision"] != expected_revision:
            raise ActionRefused("EVENT_CHANGED_SINCE_IT_WAS_READ")
        if rec["status"] not in (SC.DRAFT, SC.PENDING):
            raise ActionRefused("ONLY_DRAFT_OR_PENDING_EVENTS_CAN_BE_FLAGGED")
        if not (note or "").strip():
            raise ActionRefused("A_NOTE_IS_REQUIRED")
        new = copy.deepcopy(rec)
        new.update({"status": SC.NEEDS_REVIEW, "hitter_confirmed_by": None,
                    "stroke_confirmed_by": None,
                    "annotator_notes": (rec["annotator_notes"] + "\n" + note).strip()})
        return self._save(new, video, "FLAG_NEEDS_REVIEW", {"note": note})

    def reject_candidate(self, video: VideoContext, event_id: str, expected_revision: int,
                         reason: str) -> Dict[str, Any]:
        """A false contact candidate. Kept, marked REJECTED, with the reason."""
        self._require_annotator(video)
        rec = self._get(event_id, video)
        if rec["_revision"] != expected_revision:
            raise ActionRefused("EVENT_CHANGED_SINCE_IT_WAS_READ")
        if rec["status"] not in (SC.DRAFT, SC.NEEDS_REVIEW, SC.PENDING):
            raise ActionRefused("ONLY_UNREVIEWED_EVENTS_CAN_BE_REJECTED_BY_THE_ANNOTATOR")
        if not (reason or "").strip():
            raise ActionRefused("A_REASON_IS_REQUIRED")
        new = copy.deepcopy(rec)
        new.update({"status": SC.REJECTED, "hitter_confirmed_by": None,
                    "stroke_confirmed_by": None,
                    "annotator_notes": (rec["annotator_notes"] + "\nREJECTED: " + reason).strip()})
        return self._save(new, video, "REJECT_CANDIDATE", {"reason": reason})

    def delete(self, video: VideoContext, event_id: str, expected_revision: int,
               reason: str) -> Dict[str, Any]:
        """Hide an event created in error. Only its own annotator, only before review. The
        record and its history stay."""
        self._require_annotator(video)
        rec = self._get(event_id, video)
        if rec["_revision"] != expected_revision:
            raise ActionRefused("EVENT_CHANGED_SINCE_IT_WAS_READ")
        if rec["annotator_id"] != self.actor:
            raise ActionRefused("ONLY_THE_CREATING_ANNOTATOR_MAY_DELETE")
        if rec["status"] not in (SC.DRAFT, SC.PENDING):
            raise ActionRefused("ONLY_DRAFT_OR_PENDING_EVENTS_CAN_BE_DELETED; reject instead")
        if not (reason or "").strip():
            raise ActionRefused("A_REASON_IS_REQUIRED")
        new = copy.deepcopy(rec)
        new["deleted"] = True
        return self._save(new, video, "DELETE", {"reason": reason})

    # ------------------------------------------------------------------ review
    def _suggestion(self, suggestion: Optional[Dict[str, Any]], decision: str
                    ) -> Optional[Dict[str, Any]]:
        """A reviewer's alternative reading, kept as evidence of a disagreement. It is checked
        like a label but never written into the event's own fields."""
        if not suggestion:
            return None
        if decision not in ("RETURN", "REJECT"):
            raise ActionRefused("A_SUGGESTION_IS_RECORDED_ONLY_WHEN_RETURNING_OR_REJECTING")
        bad = sorted(set(suggestion) - set(SUGGESTION_FIELDS))
        if bad:
            raise ActionRefused("SUGGESTION_FIELDS_NOT_ALLOWED: " + ", ".join(bad))
        out = {k: suggestion[k] for k in SUGGESTION_FIELDS if suggestion.get(k) is not None}
        if "hitter" in out and out["hitter"] not in SC.HITTER_VALUES:
            raise ActionRefused("SUGGESTED_HITTER_INVALID")
        st, lab = out.get("stroke_status"), out.get("stroke_label")
        if st is not None and st not in SC.STROKE_STATUSES:
            raise ActionRefused("SUGGESTED_STROKE_STATUS_INVALID")
        if (st == SC.LABELLED) != (lab is not None):
            raise ActionRefused("SUGGESTED_LABEL_NEEDS_STATUS_LABELLED")
        if lab is not None and (str(lab).strip().lower() in SC.NOT_CLASSES or
                                lab not in self.taxonomy["labels"]):
            raise ActionRefused("SUGGESTED_LABEL_NOT_IN_TAXONOMY")
        return out or None

    def review(self, video: VideoContext, event_id: str, expected_revision: int,
               decision: str, notes: str = "",
               suggestion: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        rec = self._get(event_id, video)
        self._require_reviewer(video, rec)
        sugg = self._suggestion(suggestion, decision)
        if rec["_revision"] != expected_revision:
            raise ActionRefused("EVENT_CHANGED_SINCE_IT_WAS_READ")
        if rec["status"] not in (SC.PENDING, SC.NEEDS_REVIEW):
            raise ActionRefused("ONLY_PENDING_OR_NEEDS_REVIEW_EVENTS_CAN_BE_REVIEWED")
        new = copy.deepcopy(rec)
        new["reviewer_id"] = self.actor
        new["reviewer_notes"] = (rec["reviewer_notes"] + "\n" + notes).strip()
        if decision == "APPROVE":
            if rec["status"] != SC.PENDING:
                raise ActionRefused("ONLY_A_SUBMITTED_(PENDING)_EVENT_CAN_BE_APPROVED")
            new.update({"status": SC.VERIFIED, "review_status": "APPROVED"})
        elif decision == "RETURN":
            if not (notes or "").strip():
                raise ActionRefused("NOTES_REQUIRED_WHEN_RETURNING")
            new.update({"status": SC.NEEDS_REVIEW, "review_status": "RETURNED",
                        "hitter_confirmed_by": None, "stroke_confirmed_by": None})
        elif decision == "REJECT":
            if not (notes or "").strip():
                raise ActionRefused("NOTES_REQUIRED_WHEN_REJECTING")
            new.update({"status": SC.REJECTED, "review_status": "REJECTED"})
        else:
            raise ActionRefused("DECISION_MUST_BE_APPROVE_RETURN_OR_REJECT")
        detail = {"notes": notes}
        if sugg:
            # the disagreement is evidence for the owner; the annotator's reading stays as is
            detail["suggestion"] = sugg
            detail["annotated"] = {k: rec[k] for k in SUGGESTION_FIELDS}
        return self._save(new, video, "REVIEW_" + decision, detail)

    # ------------------------------------------------------------------ match settings
    def set_slot_map(self, video: VideoContext, entries: List[Dict[str, Any]]) -> int:
        """Which tracker id a person saw as slot A-D, over which frames. A display aid and
        evidence; never used to fill the hitter."""
        self._require_annotator(video)
        clean = []
        for e in entries:
            slot, tid, lo, hi = e.get("slot"), e.get("track_id"), e.get("first_frame"), \
                e.get("last_frame")
            if slot not in SC.SLOTS:
                raise ActionRefused("SLOT_MUST_BE_A_B_C_OR_D")
            if not all(isinstance(v, int) and not isinstance(v, bool) for v in (tid, lo, hi)) \
                    or not 0 <= lo <= hi < video.frame_count:
                raise ActionRefused("SLOT_MAP_ENTRY_INVALID")
            clean.append({"slot": slot, "track_id": tid, "first_frame": lo, "last_frame": hi})
        for i, a in enumerate(clean):
            for b in clean[i + 1:]:
                overlap = a["first_frame"] <= b["last_frame"] and b["first_frame"] <= \
                    a["last_frame"]
                if overlap and (a["slot"] == b["slot"]) != (a["track_id"] == b["track_id"]):
                    raise ActionRefused("SLOT_MAP_CONFLICT: one slot to two tracks, or one "
                                        "track to two slots, over the same frames")
        return self.store.put_setting(video.sha256, "slot_map", clean, self.actor, SC.now())

    def set_team_map(self, video: VideoContext, teams: Optional[Dict[str, List[str]]]) -> int:
        """Teams only as established by an authorised annotator; None clears it."""
        self._require_annotator(video)
        if teams is not None:
            if set(teams) != set(SC.TEAMS) or sorted(s for v in teams.values() for s in v) != \
                    list(SC.SLOTS) or any(len(v) != 2 for v in teams.values()):
                raise ActionRefused("TEAM_MAP_MUST_SPLIT_A_B_C_D_INTO_T1_AND_T2_TWO_EACH")
        return self.store.put_setting(video.sha256, "team_map", teams, self.actor, SC.now())


def slot_of_track(slot_map: Optional[List[Dict[str, Any]]], frame: int) -> Dict[int, str]:
    out = {}
    for e in slot_map or []:
        if e["first_frame"] <= frame <= e["last_frame"]:
            out[e["track_id"]] = e["slot"]
    return out
