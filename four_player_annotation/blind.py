"""
Two-pass BLIND annotation of one fixed sample, then adjudication (`four_player_blind_review/1`).

Draft-only. Nothing here approves a taxonomy, makes a label training data, or resolves a
disagreement automatically. It reuses the project's identities and permissions as they are.

WHO (decided by the project's own records, re-checked at every action)
    coordinator   the video's assigned adjudicator (STROKE_ADJUDICATE). The project's governance
                  has no separate coordinator permission; the existing role is reused rather than
                  a new one invented.
    pass 1 / 2    an assigned annotator of the video holding exactly ONE of
                  STROKE_ANNOTATE_PASS_1 / STROKE_ANNOTATE_PASS_2 in the permission ledger.
    adjudicator   the assigned adjudicator, never one of the item's pass annotators.

THE PROTOCOL
    1. The coordinator fixes a SAMPLE of contact frames from UNLABELLED events of a cleared video.
       An event that already carries a hitter or stroke reading cannot enter a sample, so no
       earlier label travels into a blind pass; and while an event is in a sample its reading
       cannot be set in the single-pass workflow either (annotation.py).
    2. Each pass annotator labels every item alone: hitter (or UNKNOWN + why), stroke (or
       UNKNOWN + why), evidence note - the record rules of schema v2. A DRAFT is theirs to change;
       a SUBMITTED pass is final and nobody can change it.
    3. Once BOTH passes of an item are submitted, the adjudicator compares them and records an
       outcome with a rationale. Both pass records stay exactly as submitted; the adjudication
       keeps copies of both, the decision, the rationale and its own revision history.

BLINDNESS - what each identity can read through this service
    pass annotator   the sample's frames and their OWN pass records; never the other pass, an
                     adjudication or a summary.
    adjudicator      both passes of an item only after both are submitted; adjudications;
                     the agreement summary.
    Enforced here, in the service the UI calls, for the identity the permission ledger
    recognises; the History tab redacts blind records. It is NOT protection against someone
    typing another person's id (the app has no authentication) or reading the SQLite file
    directly - see the README.

AGREEMENT IS NOT CORRECTNESS: two people can agree and both be wrong. No accuracy is reported,
and an uncertain or missing reading is never turned into a class or a negative example.
"""
from __future__ import annotations

import copy
import hashlib
from typing import Any, Dict, List, Optional, Sequence

from four_player_annotation import rights as R
from four_player_annotation import schema as SC
from four_player_annotation import store as ST

VERSION = "four_player_blind_review/1"
SAMPLE, PASS, ADJUDICATION = "blind_sample", "blind_pass", "blind_adjudication"
PASSES = (1, 2)
DRAFT, SUBMITTED = "DRAFT", "SUBMITTED"
OUTCOMES = ("CONFIRMED_AGREEMENT", "RESOLVED", "UNRESOLVED_DISAGREEMENT",
            "REFERRED_TO_TAXONOMY_REVIEW")
READING_FIELDS = ("hitter", "hitter_uncertainty", "stroke_status", "stroke_label",
                  "stroke_uncertainty", "note")
EVALUATION_USES = ("annotation", "evaluation")
NOT_MEASURED = "NOT MEASURED"
PRACTICE_SCOPE = "SYNTHETIC_PRACTICE_NOT_EVIDENCE"
REAL_SCOPE = "REAL_RIGHTS_GATED_STORE"
AGREEMENT_NOTE = ("Agreement measures consistency between two annotators, not correctness: two "
                  "people can agree and both be wrong. No accuracy is reported.")
REDACTED = "blind protocol record: not shown here (see the Blind two-pass tab)"
MAX_ITEMS = 500


class BlindRefused(PermissionError):
    """The action is not permitted, or would break a rule. The message names why."""


# ------------------------------------------------------------------ readings
def empty_reading() -> Dict[str, Any]:
    return {"hitter": SC.HITTER_UNRESOLVED, "hitter_uncertainty": None,
            "stroke_status": SC.UNRESOLVED, "stroke_label": None, "stroke_uncertainty": None,
            "note": ""}


def reading_problems(reading: Any, taxonomy: Dict[str, Any], submitted: bool) -> List[str]:
    """The record rules of schema v2, applied to one pass (or adjudicated) reading."""
    if not isinstance(reading, dict) or set(reading) - set(READING_FIELDS):
        return ["READING_MALFORMED"]
    r = {**empty_reading(), **reading}
    out = []
    if r["hitter"] not in SC.HITTER_VALUES:
        out.append("HITTER")
    st, lab = r["stroke_status"], r["stroke_label"]
    if st not in SC.STROKE_STATUSES:
        out.append("STROKE_STATUS")
    elif st == SC.LABELLED:
        if not isinstance(lab, str) or not lab:
            out.append("LABELLED_WITHOUT_LABEL")
        elif lab.strip().lower() in SC.NOT_CLASSES:
            out.append("NOT_A_STROKE_CLASS")
        elif lab not in taxonomy["labels"]:
            out.append("LABEL_NOT_IN_TAXONOMY")
    elif lab is not None:
        out.append("LABEL_ON_A_NON_LABELLED_STROKE")
    hu, su = r["hitter_uncertainty"], r["stroke_uncertainty"]
    out += SC._uncertainty_problems(hu, "HITTER", SC.HITTER_UNCERTAINTY_REASONS, SC.SLOTS)
    out += SC._uncertainty_problems(su, "STROKE", SC.STROKE_UNCERTAINTY_REASONS,
                                    taxonomy["labels"])
    if isinstance(hu, dict) and r["hitter"] in SC.SLOTS:
        out.append("HITTER_SLOT_WITH_UNCERTAINTY")
    if isinstance(su, dict) and st == SC.LABELLED and su.get("reason") not in \
            SC.LABELLED_MAY_CARRY:
        out.append("LABELLED_STROKE_WITH_UNCERTAINTY")
    if not isinstance(r["note"], str) or len(r["note"]) > 2000:
        out.append("NOTE")
    if submitted:
        if r["hitter"] == SC.HITTER_UNRESOLVED:
            out.append("HITTER_UNRESOLVED")
        if st == SC.UNRESOLVED:
            out.append("STROKE_UNRESOLVED")
        if r["hitter"] == SC.HITTER_UNKNOWN and not isinstance(hu, dict):
            out.append("HITTER_UNKNOWN_WITHOUT_REASON")
        if st == SC.UNKNOWN and not isinstance(su, dict):
            out.append("STROKE_UNKNOWN_WITHOUT_REASON")
    return out


def _reason(u) -> Optional[str]:
    return (u or {}).get("reason")


def hitter_agrees(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    return a["hitter"] == b["hitter"]


def stroke_agrees(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    return (a["stroke_status"], a["stroke_label"]) == (b["stroke_status"], b["stroke_label"])


def definition_unclear(r: Optional[Dict[str, Any]]) -> bool:
    return _reason((r or {}).get("stroke_uncertainty")) == "DEFINITION_UNCLEAR"


def _merge_uncertainty(u1, u2):
    if not u1 and not u2:
        return None
    return {"reason": _reason(u1 or u2),
            "candidates": sorted(set((u1 or {}).get("candidates") or []) |
                                 set((u2 or {}).get("candidates") or [])), "note": ""}


def _snapshot(rec: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: copy.deepcopy(v) for k, v in rec.items() if k != "_revision"}
    out["pass_revision"] = rec["_revision"]
    return out


def pass_key(sample_id: str, item_id: str, n: int) -> str:
    return "%s:%s:p%d" % (sample_id, item_id, n)


def adjudication_key(sample_id: str, item_id: str) -> str:
    return "%s:%s" % (sample_id, item_id)


def events_in_samples(store: ST.Store, video_sha256: str) -> set:
    return {it["event_id"] for s in store.records(SAMPLE, video_sha256) for it in s["items"]}


def redact_history(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """History rows with every blind pass and adjudication detail removed (the History tab is
    open to anyone who may open the video, so it must not show a pass's reading)."""
    out = []
    for h in entries:
        if h["action"].startswith("BLIND_PASS") or "ADJUDICATE" in h["action"]:
            h = {**h, "detail": {"redacted": REDACTED}}
        out.append(h)
    return out


# ------------------------------------------------------------------ evaluation status
def evaluation_exclusions(p1: Optional[Dict[str, Any]], p2: Optional[Dict[str, Any]],
                          adj: Optional[Dict[str, Any]], taxonomy: Dict[str, Any],
                          synthetic: bool, footage_cleared_for_evaluation: bool) -> List[str]:
    """Every reason an item's reading may not be used as a finalized evaluation label (empty =
    finalized). An uncertain or missing reading is excluded, never made a negative example."""
    out = []
    if synthetic:
        out.append("SYNTHETIC_PRACTICE_NEVER_EVALUATION_DATA")
    if taxonomy["status"] != "APPROVED":
        out.append("TAXONOMY_NOT_APPROVED")
    if not footage_cleared_for_evaluation:
        out.append("FOOTAGE_NOT_CLEARED_FOR_EVALUATION")
    subs = {n: p for n, p in ((1, p1), (2, p2)) if p and p["status"] == SUBMITTED}
    for n in PASSES:
        if n not in subs:
            out.append("AWAITING_PASS_%d" % n)
    if len(subs) < 2:
        return out
    if adj is None:
        out.append("NOT_ADJUDICATED")
        return out
    if adj["outcome"] in ("UNRESOLVED_DISAGREEMENT", "REFERRED_TO_TAXONOMY_REVIEW"):
        out.append(adj["outcome"])
        return out
    f = adj["final_reading"]
    unclear = definition_unclear(f) or any(definition_unclear(p["reading"])
                                           for p in subs.values())
    # re-reviewed = adjudicated again under an APPROVED taxonomy with the flag cleared
    re_reviewed = adj["taxonomy"]["status"] == "APPROVED" and not definition_unclear(f)
    if unclear and not re_reviewed:
        out.append("DEFINITION_UNCLEAR_PENDING_RE_REVIEW")
    if f["stroke_status"] != SC.LABELLED:
        out.append("STROKE_NOT_LABELLED:%s" % f["stroke_status"])
    if f["hitter"] not in SC.SLOTS:
        out.append("HITTER_NOT_IDENTIFIED:%s" % f["hitter"])
    su = _reason(f.get("stroke_uncertainty"))
    if su in SC.TAXONOMY_REVIEW_REASONS and su != "DEFINITION_UNCLEAR":
        out.append("TAXONOMY_REVIEW_PENDING:%s" % su)
    return out


# ------------------------------------------------------------------ the summary
def _measure(num: int, den: int) -> Dict[str, Any]:
    if den <= 0:
        return {"numerator": None, "denominator": 0, "value": NOT_MEASURED}
    return {"numerator": num, "denominator": den, "value": round(num / den, 4)}


def blind_summary(store: ST.Store, taxonomy: Dict[str, Any], video_sha256: Optional[str] = None,
                  sample_id: Optional[str] = None,
                  footage_cleared_for_evaluation: bool = False) -> Dict[str, Any]:
    """Agreement and status counts, each with its denominator. Nothing is resolved here."""
    synthetic = store.mode == ST.SYNTHETIC
    samples = [s for s in store.records(SAMPLE, video_sha256)
               if sample_id in (None, s["sample_id"])]
    items = [(s, it) for s in samples for it in s["items"]]
    n = len(items)
    both = hit_ok = str_ok = awaiting_dis = awaiting_any = unclear = finalized = 0
    agree_c = {lab: 0 for lab in taxonomy["labels"]}
    any_c = {lab: 0 for lab in taxonomy["labels"]}
    submitted = {1: 0, 2: 0}
    drafts = {1: 0, 2: 0}
    unk_stroke = {1: 0, 2: 0}
    unk_hitter = {1: 0, 2: 0}
    excluded: Dict[str, int] = {}
    for s, it in items:
        p = {k: store.get_record(PASS, pass_key(s["sample_id"], it["item_id"], k))
             for k in PASSES}
        adj = store.get_record(ADJUDICATION, adjudication_key(s["sample_id"], it["item_id"]))
        subs = {k: r for k, r in p.items() if r and r["status"] == SUBMITTED}
        for k in PASSES:
            if p[k] and p[k]["status"] == DRAFT:
                drafts[k] += 1
        for k, r in subs.items():
            submitted[k] += 1
            unk_stroke[k] += r["reading"]["stroke_status"] == SC.UNKNOWN
            unk_hitter[k] += r["reading"]["hitter"] == SC.HITTER_UNKNOWN
        if len(subs) == 2:
            a, b = subs[1]["reading"], subs[2]["reading"]
            both += 1
            h_ok, s_ok = hitter_agrees(a, b), stroke_agrees(a, b)
            hit_ok += h_ok
            str_ok += s_ok
            for lab in taxonomy["labels"]:
                chose = [r["stroke_status"] == SC.LABELLED and r["stroke_label"] == lab
                         for r in (a, b)]
                any_c[lab] += any(chose)
                agree_c[lab] += all(chose)
            if adj is None:
                awaiting_any += 1
                awaiting_dis += not (h_ok and s_ok)
        if any(definition_unclear(r["reading"]) for r in subs.values()) or \
                definition_unclear((adj or {}).get("final_reading")):
            unclear += 1
        reasons = evaluation_exclusions(p[1], p[2], adj, taxonomy, synthetic,
                                        footage_cleared_for_evaluation)
        for r in reasons:
            excluded[r] = excluded.get(r, 0) + 1
        finalized += not reasons
    return {
        "version": VERSION, "store_mode": store.mode,
        "scope": PRACTICE_SCOPE if synthetic else REAL_SCOPE,
        "population": "%d item(s) in %d blind sample(s) of this store" % (n, len(samples)),
        "agreement_note": AGREEMENT_NOTE,
        "accuracy": "NOT REPORTED: agreement is not correctness",
        "events_assigned_to_both_passes": n if n else NOT_MEASURED,
        "events_with_both_passes_submitted": _measure(both, n),
        "stroke_label_agreement": {"matching": _measure(str_ok, both),
                                   "differing": _measure(both - str_ok, both)},
        "hitter_identity_agreement": {"matching": _measure(hit_ok, both),
                                      "differing": _measure(both - hit_ok, both)},
        # per class: both passes chose the label / at least one pass chose it
        "per_class_stroke_agreement": {lab: _measure(agree_c[lab], any_c[lab])
                                       for lab in taxonomy["labels"]},
        "unknown_among_submitted": {
            "pass_%d" % k: {"stroke": _measure(unk_stroke[k], submitted[k]),
                            "hitter": _measure(unk_hitter[k], submitted[k])} for k in PASSES},
        "unresolved_drafts": {"pass_%d" % k: _measure(drafts[k], n) for k in PASSES},
        "definition_unclear": _measure(unclear, n),
        "awaiting_adjudication": {"disagreeing": _measure(awaiting_dis, both),
                                  "all": _measure(awaiting_any, both)},
        "excluded_from_evaluation": ({"denominator": n, "by_reason": dict(sorted(
            excluded.items()))} if n else NOT_MEASURED),
        "finalized_evaluation_labels": _measure(finalized, n),
        "resolved_automatically": 0,
    }


# ------------------------------------------------------------------ the service
class BlindReviewService:
    def __init__(self, store: ST.Store, taxonomy: Dict[str, Any], gate: R.RightsGate,
                 actor_id: str, guidance: Optional[Dict[str, Any]] = None):
        self.store = store
        self.taxonomy = taxonomy
        self.gate = gate
        self.actor = (actor_id or "").strip()
        self.guidance_ref = (guidance or {}).get("ref")
        self.synthetic = store.mode == ST.SYNTHETIC

    # -------------------------------------------------------------- identity
    def _gate(self, video) -> Dict[str, Any]:
        g = self.gate.check(video.sha256, video.path, R.ANNOTATION_USES)
        if g["verdict"] != R.PASS:
            raise BlindRefused("VIDEO_NOT_CLEARED_FOR_ANNOTATION: " + ", ".join(g["reasons"]))
        return g

    def pass_of(self, video) -> int:
        """1 or 2: the pass this identity annotates on this video. Refuses otherwise."""
        from src.stroke_temporal import governance as GV
        g = self._gate(video)
        if not self.actor:
            raise BlindRefused("NO_IDENTITY_GIVEN")
        rv = (g.get("candidate") or {}).get("reviewers") or {}
        if self.actor not in (rv.get("annotators") or []):
            raise BlindRefused("NOT_AN_ASSIGNED_ANNOTATOR_FOR_THIS_VIDEO")
        p1 = self.gate.person(self.actor, GV.PASS_1)[0]
        p2 = self.gate.person(self.actor, GV.PASS_2)[0]
        if p1 and p2:
            raise BlindRefused("HOLDS_BOTH_PASS_PERMISSIONS: a blind pass needs exactly one")
        if not (p1 or p2):
            raise BlindRefused("NO_PASS_PERMISSION_IN_THE_LEDGER")
        return 1 if p1 else 2

    def _require_adjudicator(self, video) -> Dict[str, Any]:
        g = self._gate(video)
        roles = self.gate.roles(self.actor, g)
        if not roles["review"]:
            raise BlindRefused("NOT_PERMITTED_TO_COORDINATE_OR_ADJUDICATE: " +
                               ", ".join(roles["why_not_review"]))
        return g

    def _sample(self, video, sample_id: str) -> Dict[str, Any]:
        s = self.store.get_record(SAMPLE, sample_id)
        if s is None or s["video_sha256"] != video.sha256:
            raise BlindRefused("NO_SUCH_SAMPLE_FOR_THIS_VIDEO")
        return s

    def _item(self, sample: Dict[str, Any], item_id: str) -> Dict[str, Any]:
        for it in sample["items"]:
            if it["item_id"] == item_id:
                return it
        raise BlindRefused("NO_SUCH_ITEM_IN_THE_SAMPLE")

    def _taxonomy_ref(self) -> Dict[str, Any]:
        return {"id": self.taxonomy["id"], "version": self.taxonomy["version"],
                "status": self.taxonomy["status"]}

    # -------------------------------------------------------------- the sample
    def create_sample(self, video, event_ids: Sequence[str]) -> Dict[str, Any]:
        """The coordinator fixes the items both passes will label: frames only."""
        self._require_adjudicator(video)
        ids = list(event_ids or [])
        if not ids or len(ids) > MAX_ITEMS or len(set(ids)) != len(ids):
            raise BlindRefused("A_SAMPLE_NEEDS_1_TO_%d_DISTINCT_EVENTS" % MAX_ITEMS)
        taken = events_in_samples(self.store, video.sha256)
        chosen = []
        for eid in ids:
            e = self.store.get(eid)
            if e is None or e["video_sha256"] != video.sha256 or e["deleted"]:
                raise BlindRefused("NO_SUCH_EVENT_FOR_THIS_VIDEO: %s" % eid)
            if e["status"] == SC.REJECTED:
                raise BlindRefused("EVENT_IS_A_REJECTED_CANDIDATE: %s" % eid)
            if e.get("origin") == SC.REFERENCE_SUGGESTED or SC.reference_refs(e):
                # whoever accepted it saw the reference's labels: no longer a blind contact
                raise BlindRefused("EVENT_DERIVED_FROM_A_REFERENCE: %s (a blind sample takes "
                                   "contacts nobody has seen a reference label for)" % eid)
            if e["hitter"] != SC.HITTER_UNRESOLVED or e["stroke_status"] != SC.UNRESOLVED or \
                    e.get("hitter_uncertainty") or e.get("stroke_uncertainty"):
                raise BlindRefused("EVENT_ALREADY_CARRIES_A_READING: %s (a blind sample takes "
                                   "unlabelled contacts only)" % eid)
            if eid in taken:
                raise BlindRefused("EVENT_ALREADY_IN_A_BLIND_SAMPLE: %s" % eid)
            chosen.append(e)
        chosen.sort(key=lambda e: (e["contact_frame"], e["event_id"]))
        items = [{"item_id": "it%03d" % i, "event_id": e["event_id"],
                  "contact_frame": e["contact_frame"], "contact_interval": e["contact_interval"]}
                 for i, e in enumerate(chosen, 1)]
        at = SC.now()
        sid = "bls_" + hashlib.sha256(("%s|%s|%s" % (video.sha256, ",".join(sorted(ids)), at))
                                      .encode("utf-8")).hexdigest()[:16]
        rec = {"version": VERSION, "sample_id": sid, "video_sha256": video.sha256,
               "created_by": self.actor, "created_at": at, "items": items,
               "taxonomy": self._taxonomy_ref(), "guidance_version": self.guidance_ref,
               "synthetic": self.synthetic}
        self.store.insert_record(SAMPLE, sid, video.sha256, rec, self.actor,
                                 "BLIND_SAMPLE_CREATE", at)
        rec["_revision"] = 1
        return rec

    def samples(self, video) -> List[Dict[str, Any]]:
        """The video's samples (frames only), for its pass annotators and its adjudicator."""
        g = self._gate(video)
        if not self.gate.roles(self.actor, g)["review"]:
            self.pass_of(video)
        return self.store.records(SAMPLE, video.sha256)

    # -------------------------------------------------------------- passes
    def my_pass(self, video, sample_id: str) -> Dict[str, Any]:
        """The sample as THIS pass annotator may see it: frames and their own records only."""
        n = self.pass_of(video)
        s = self._sample(video, sample_id)
        items = []
        for it in s["items"]:
            rec = self.store.get_record(PASS, pass_key(sample_id, it["item_id"], n))
            if rec is not None and rec["annotator_id"] != self.actor:
                rec = {"status": "TAKEN_BY_ANOTHER_ANNOTATOR"}       # no content
            items.append({**it, "own_record": rec})
        return {"pass": n, "sample_id": sample_id, "items": items}

    def save_pass(self, video, sample_id: str, item_id: str, reading: Dict[str, Any],
                  expected_revision: Optional[int] = None, submit: bool = False,
                  confirm: bool = False, ai_shown: bool = False) -> Dict[str, Any]:
        n = self.pass_of(video)
        s = self._sample(video, sample_id)
        self._item(s, item_id)
        key = pass_key(sample_id, item_id, n)
        cur = self.store.get_record(PASS, key)
        if cur is not None:
            if cur["annotator_id"] != self.actor:
                raise BlindRefused("PASS_RECORD_BELONGS_TO_ANOTHER_ANNOTATOR")
            if cur["status"] == SUBMITTED:
                raise BlindRefused("PASS_ALREADY_SUBMITTED: a submitted pass is final; "
                                   "disagreements go to adjudication")
            if expected_revision != cur["_revision"]:
                raise BlindRefused("RECORD_CHANGED_SINCE_IT_WAS_READ")
        problems = reading_problems(reading, self.taxonomy, submitted=submit)
        if problems:
            raise BlindRefused("INVALID_READING: " + ", ".join(problems))
        if submit and confirm is not True:
            raise BlindRefused("HUMAN_CONFIRMATION_REQUIRED_FOR_HITTER_AND_STROKE")
        at = SC.now()
        rec = {"version": VERSION, "key": key, "sample_id": sample_id, "item_id": item_id,
               "pass": n, "video_sha256": video.sha256, "annotator_id": self.actor,
               "status": SUBMITTED if submit else DRAFT,
               "reading": {**empty_reading(), **copy.deepcopy(reading)},
               "guidance_version": self.guidance_ref, "taxonomy": self._taxonomy_ref(),
               "ai_suggestions_shown": bool((cur or {}).get("ai_suggestions_shown") or ai_shown),
               "synthetic": self.synthetic,
               "created_at": cur["created_at"] if cur else at, "modified_at": at,
               "submitted_at": at if submit else None}
        action = "BLIND_PASS_SUBMIT" if submit else "BLIND_PASS_SAVE"
        if cur is None:
            rev = self.store.insert_record(PASS, key, video.sha256, rec, self.actor, action, at)
        else:
            rev = self.store.update_record(PASS, key, rec, cur["_revision"], self.actor,
                                           action, at)
        rec["_revision"] = rev
        return rec

    # -------------------------------------------------------------- adjudication
    def compare(self, video, sample_id: str) -> Dict[str, Any]:
        """For the adjudicator: an item's two passes, only once both are submitted."""
        self._require_adjudicator(video)
        s = self._sample(video, sample_id)
        rows = []
        for it in s["items"]:
            p = {k: self.store.get_record(PASS, pass_key(sample_id, it["item_id"], k))
                 for k in PASSES}
            subs = {k: r for k, r in p.items() if r and r["status"] == SUBMITTED}
            row = {**it, "passes_submitted": sorted(subs),
                   "adjudication": self.store.get_record(
                       ADJUDICATION, adjudication_key(sample_id, it["item_id"]))}
            if len(subs) == 2:
                a, b = subs[1]["reading"], subs[2]["reading"]
                row.update(pass_1=subs[1], pass_2=subs[2], hitter_agrees=hitter_agrees(a, b),
                           stroke_agrees=stroke_agrees(a, b))
            rows.append(row)
        return {"sample_id": sample_id, "items": rows}

    def adjudicate(self, video, sample_id: str, item_id: str, outcome: str, rationale: str,
                   final_reading: Optional[Dict[str, Any]] = None,
                   expected_revision: Optional[int] = None) -> Dict[str, Any]:
        self._require_adjudicator(video)
        s = self._sample(video, sample_id)
        self._item(s, item_id)
        p = {k: self.store.get_record(PASS, pass_key(sample_id, item_id, k)) for k in PASSES}
        if not all(p[k] and p[k]["status"] == SUBMITTED for k in PASSES):
            raise BlindRefused("BOTH_PASSES_MUST_BE_SUBMITTED_FIRST")
        if self.actor in (p[1]["annotator_id"], p[2]["annotator_id"]):
            raise BlindRefused("A_PASS_ANNOTATOR_CANNOT_ADJUDICATE_THE_ITEM")
        if outcome not in OUTCOMES:
            raise BlindRefused("OUTCOME_MUST_BE_ONE_OF: " + ", ".join(OUTCOMES))
        if not (rationale or "").strip():
            raise BlindRefused("A_RATIONALE_IS_REQUIRED")
        a, b = p[1]["reading"], p[2]["reading"]
        if outcome == "CONFIRMED_AGREEMENT":
            if final_reading is not None:
                raise BlindRefused("CONFIRMED_AGREEMENT_TAKES_NO_NEW_READING")
            same = hitter_agrees(a, b) and stroke_agrees(a, b) and \
                _reason(a["hitter_uncertainty"]) == _reason(b["hitter_uncertainty"]) and \
                _reason(a["stroke_uncertainty"]) == _reason(b["stroke_uncertainty"])
            if not same:
                raise BlindRefused("THE_PASSES_DISAGREE: record RESOLVED with your reading, "
                                   "UNRESOLVED_DISAGREEMENT or REFERRED_TO_TAXONOMY_REVIEW")
            final = {"hitter": a["hitter"],
                     "hitter_uncertainty": _merge_uncertainty(a["hitter_uncertainty"],
                                                              b["hitter_uncertainty"]),
                     "stroke_status": a["stroke_status"], "stroke_label": a["stroke_label"],
                     "stroke_uncertainty": _merge_uncertainty(a["stroke_uncertainty"],
                                                              b["stroke_uncertainty"]),
                     "note": ""}
        elif outcome == "RESOLVED":
            if final_reading is None:
                raise BlindRefused("RESOLVED_NEEDS_THE_ADJUDICATED_READING")
            problems = reading_problems(final_reading, self.taxonomy, submitted=True)
            if problems:
                raise BlindRefused("INVALID_READING: " + ", ".join(problems))
            final = {**empty_reading(), **copy.deepcopy(final_reading)}
        else:
            if final_reading is not None:
                raise BlindRefused("NO_READING_IS_RECORDED_WITH_" + outcome)
            final = None
        key = adjudication_key(sample_id, item_id)
        cur = self.store.get_record(ADJUDICATION, key)
        if cur is not None and expected_revision != cur["_revision"]:
            raise BlindRefused("RECORD_CHANGED_SINCE_IT_WAS_READ")
        at = SC.now()
        rec = {"version": VERSION, "key": key, "sample_id": sample_id, "item_id": item_id,
               "video_sha256": video.sha256, "outcome": outcome, "rationale": rationale.strip(),
               "final_reading": final, "reviewer_id": self.actor, "adjudicated_at": at,
               "pass_1": _snapshot(p[1]), "pass_2": _snapshot(p[2]),
               "taxonomy": self._taxonomy_ref(), "guidance_version": self.guidance_ref,
               "synthetic": self.synthetic,
               "re_review_of_revision": cur["_revision"] if cur else None}
        if cur is None:
            rev = self.store.insert_record(ADJUDICATION, key, video.sha256, rec, self.actor,
                                           "BLIND_ADJUDICATE", at)
        else:
            rev = self.store.update_record(ADJUDICATION, key, rec, cur["_revision"], self.actor,
                                           "BLIND_RE_ADJUDICATE", at)
        rec["_revision"] = rev
        return rec

    # -------------------------------------------------------------- summary
    def summary(self, video, sample_id: Optional[str] = None) -> Dict[str, Any]:
        """Agreement and status counts, for the adjudicator only (a pass annotator must not see
        the other pass, even in aggregate)."""
        self._require_adjudicator(video)
        ev = self.gate.check(video.sha256, video.path, EVALUATION_USES)
        return blind_summary(self.store, self.taxonomy, video.sha256, sample_id,
                             footage_cleared_for_evaluation=ev["verdict"] == R.PASS)
