"""
DOMAIN REVIEW — who may decide a taxonomy question, what they decided, and what is left.

WHAT THIS LAYER IS
    A register of reviewers, an append-only decision history over the twelve open domain
    questions, and one deterministic gate that answers DEFINITION_APPROVED yes/no with
    the exact blockers.

WHAT IT IS NOT
    A decider. It records decisions; it never makes one. Every `record_decision()` call
    requires a registered reviewer whose role permits that decision, and there is no code
    path that resolves a question, approves a definition, or rules on DEFENCE without one.

THE DISTINCTION THIS MODULE EXISTS TO HOLD
    A repository definition is PROVENANCE. An approved definition is a DECISION.

    `SHOT_LABEL_TAXONOMY.json` and `SHOT_ANNOTATION_PROTOCOL.md` §2 both carry prose
    definitions. Both are hand-authored and neither names an approving badminton
    authority. A reviewer may adopt that wording verbatim — and doing so is an explicit
    decision with a name and a timestamp on it, not a copy. `approve_definition()` will
    not accept `ADOPT_REPOSITORY_WORDING` without a reviewer, and nothing copies the
    string automatically.

FIVE ROLES, KEPT APART
    §4 of the brief asks for five, and the reason is the third and fourth being confused:

        REPOSITORY_AUTHOR      wrote the prose that is now provenance
        SOFTWARE_DEVELOPER     built the pipeline
        ANNOTATION_REVIEWER    labels events under an approved protocol
        BADMINTON_DOMAIN_REVIEWER  can say what a stroke IS
        APPROVING_AUTHORITY    can sign a taxonomy off

    A software developer is not a domain authority by having written the code, and the
    person who authored the glosses is not thereby qualified to approve them.
    `DOMAIN_DECISION_ROLES` is the only pair that may resolve a domain question.

WHAT THIS PROCESS MAY NOT DO
    `threshold_authority.FORBIDDEN_AUTHORITIES` already lists the identities this process
    must never claim — "claude", "assistant", "model", "system", "qwen" among them.
    `register_reviewer()` refuses them, so the module cannot register itself as the
    authority whose absence it reports.
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import io
import json
import os
import re
import sys
import unicodedata
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import stroke_annotation_service as ANN         # noqa: E402

SERVICE_VERSION = "domain_review_service/1"
REVIEW_VERSION = "domain_review/1"

QUESTIONS_PATH = os.path.join(ROOT, "DOMAIN_REVIEW_QUESTIONS.json")
REVIEW_PATH = os.path.join(ROOT, "TAXONOMY_DOMAIN_REVIEW.json")
APPROVAL_PATH = os.path.join(ROOT, "STROKE_DEFINITION_APPROVAL.json")
SPEC_PATH = os.path.join(ROOT, "STROKE_LABEL_SPECIFICATION.json")
TAXONOMY_PATH = os.path.join(ROOT, "SHOT_LABEL_TAXONOMY.json")
PROTOCOL_PATH = os.path.join(ROOT, "SHOT_ANNOTATION_PROTOCOL.md")

# ==================================================================== vocabularies
OPEN = "OPEN"
APPROVED = "APPROVED"
REJECTED = "REJECTED"
NEEDS_REVISION = "NEEDS_REVISION"
QUESTION_STATUSES = (OPEN, APPROVED, REJECTED, NEEDS_REVISION)

# A question is RESOLVED when it has an outcome. NEEDS_REVISION is an outcome that does
# not resolve it: somebody looked and asked for more.
RESOLVED_STATUSES = (APPROVED, REJECTED)

REPOSITORY_AUTHOR = "REPOSITORY_AUTHOR"
SOFTWARE_DEVELOPER = "SOFTWARE_DEVELOPER"
ANNOTATION_REVIEWER = "ANNOTATION_REVIEWER"
BADMINTON_DOMAIN_REVIEWER = "BADMINTON_DOMAIN_REVIEWER"
APPROVING_AUTHORITY = "APPROVING_AUTHORITY"
REVIEWER_ROLES = (REPOSITORY_AUTHOR, SOFTWARE_DEVELOPER, ANNOTATION_REVIEWER,
                  BADMINTON_DOMAIN_REVIEWER, APPROVING_AUTHORITY)

# The ONLY roles that may resolve a domain question or approve a definition. Writing the
# pipeline does not qualify somebody to say what a drop shot is.
DOMAIN_DECISION_ROLES = (BADMINTON_DOMAIN_REVIEWER, APPROVING_AUTHORITY)

ROLE_MEANING = {
    REPOSITORY_AUTHOR: "Wrote prose now held as provenance. Not thereby qualified to "
                       "approve it.",
    SOFTWARE_DEVELOPER: "Built the pipeline. Not a domain authority by that fact.",
    ANNOTATION_REVIEWER: "Labels events under an approved protocol. Applies "
                         "definitions; does not write them.",
    BADMINTON_DOMAIN_REVIEWER: "Can say what a stroke is. May resolve domain questions.",
    APPROVING_AUTHORITY: "May sign off a taxonomy version.",
}

# The DEFENCE boundary. Its resolutions are the two the protocol already named; a third
# option is not offered here because the protocol ruled the sibling arrangement out.
DEFENCE_DROP_LABEL = "DROP_DEFENCE_ANNOTATE_TRAJECTORY_ONLY"
DEFENCE_SECOND_AXIS = "DEFENCE_AS_INDEPENDENT_SECOND_AXIS"
DEFENCE_RULINGS = (DEFENCE_DROP_LABEL, DEFENCE_SECOND_AXIS)
DEFENCE_QUESTION_IDS = ("Q1", "Q2", "Q10")

# How a label's definition may be approved.
ADOPT_REPOSITORY_WORDING = "ADOPT_REPOSITORY_WORDING"
SUPPLY_NEW_WORDING = "SUPPLY_NEW_WORDING"
APPROVAL_MODES = (ADOPT_REPOSITORY_WORDING, SUPPLY_NEW_WORDING)

PENDING = "PENDING"
DEFINITION_STATUSES = (PENDING, APPROVED, REJECTED)


class DomainReviewError(ValueError):
    """A refusal to record something as a decision when it is not one."""


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _read(path: str) -> Optional[dict]:
    try:
        with io.open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def _digest(obj: Any) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str)
        .encode("utf-8")).hexdigest()[:16]


def _forbidden() -> tuple:
    """Identities this process must never claim. Imported, never re-typed."""
    try:
        from src.eval.threshold_authority import FORBIDDEN_AUTHORITIES
        return tuple(FORBIDDEN_AUTHORITIES)
    except Exception:                                   # pragma: no cover
        return ("claude", "assistant", "ai", "model", "gpt", "llm", "system",
                "automated", "self", "pipeline", "qwen")


# Names that identify this kind of process wherever they appear INSIDE a word, because
# no person is called them: "chatgpt" and "gpt-4" both name a model. Matching these as
# whole tokens only let `chatgpt` register as a badminton domain reviewer, which is
# precisely the identity the registry exists to refuse.
_FORBIDDEN_SUBSTRINGS = ("claude", "gpt", "qwen", "llm", "gemini", "copilot",
                         "anthropic", "openai", "chatbot")

# Characters that carry no identity but break a match. A zero-width space between "c" and
# "laude" reads as "claude" to a human and as nothing at all to a substring test.
#
# WHY CODEPOINTS AND NOT THE CHARACTERS THEMSELVES
#     Written literally, this table is invisible in every editor that opens the file, and
#     an editor, a linter, a copy-paste or an encoding round-trip that quietly drops one
#     of them would silently reopen the bypass it closes. A security rule must not depend
#     on bytes nobody can see. Spelled as hex, the table is readable and diffable, and
#     this module stays pure ASCII.
_INVISIBLE = dict.fromkeys((
    0x00AD,     # SOFT HYPHEN
    0x200B,     # ZERO WIDTH SPACE
    0x200C,     # ZERO WIDTH NON-JOINER
    0x200D,     # ZERO WIDTH JOINER
    0x200E,     # LEFT-TO-RIGHT MARK
    0x200F,     # RIGHT-TO-LEFT MARK
    0x2060,     # WORD JOINER
    0xFEFF,     # ZERO WIDTH NO-BREAK SPACE (BOM)
    0x180E,     # MONGOLIAN VOWEL SEPARATOR
))

# Bidirectional overrides do not hide a character, they REORDER what is drawn: prefixed
# with U+202E, the stored text "edualc" is displayed as "claude". Stripping them is not
# enough, because the stored letters are still in the wrong order, so their presence also
# makes the guard check the reversed reading. They are tested for on the RAW input, before
# any folding, and no legitimate reviewer name contains one.
_BIDI_OVERRIDES = frozenset((
    0x202A,     # LEFT-TO-RIGHT EMBEDDING
    0x202B,     # RIGHT-TO-LEFT EMBEDDING
    0x202C,     # POP DIRECTIONAL FORMATTING
    0x202D,     # LEFT-TO-RIGHT OVERRIDE
    0x202E,     # RIGHT-TO-LEFT OVERRIDE
    0x2066,     # LEFT-TO-RIGHT ISOLATE
    0x2067,     # RIGHT-TO-LEFT ISOLATE
    0x2068,     # FIRST STRONG ISOLATE
    0x2069,     # POP DIRECTIONAL ISOLATE
))
_INVISIBLE.update(dict.fromkeys(_BIDI_OVERRIDES))

# Non-Latin codepoints that render as Latin letters. Cyrillic U+0441 and Latin "c" are
# different characters and the same glyph, so one substituted into "claude" defeats every
# ASCII rule while being indistinguishable on screen. NFKC does NOT fold these - it is a
# compatibility mapping, not a confusables mapping - so the table is explicit.
_CONFUSABLE_GROUPS = {
    "a": (0x0430, 0x03B1),                  # CYRILLIC A, GREEK ALPHA
    "b": (0x0432, 0x03B2),                  # CYRILLIC VE, GREEK BETA
    "c": (0x0441,),                         # CYRILLIC ES
    "d": (0x0501, 0x0111),                  # CYRILLIC KOMI DE, LATIN D WITH STROKE
    "e": (0x0435, 0x03B5),                  # CYRILLIC IE, GREEK EPSILON
    "g": (0x0261,),                         # LATIN SCRIPT G
    "h": (0x043D, 0x04BB),                  # CYRILLIC EN, CYRILLIC SHHA
    "i": (0x0456, 0x03B9, 0x0131, 0x0269),  # BYELORUSSIAN I, IOTA, DOTLESS I, IOTA HOOK
    "j": (0x0458,),                         # CYRILLIC JE
    "k": (0x043A, 0x03BA),                  # CYRILLIC KA, GREEK KAPPA
    "l": (0x0142,),                         # LATIN L WITH STROKE
    "m": (0x043C,),                         # CYRILLIC EM
    "n": (0x03B7,),                         # GREEK ETA
    "o": (0x043E, 0x03BF, 0x03C3, 0x00F8),  # CYRILLIC O, OMICRON, SIGMA, O WITH STROKE
    "p": (0x0440, 0x03C1, 0x00FE, 0x01BF),  # CYRILLIC ER, RHO, THORN, WYNN
    "q": (0x051B,),                         # CYRILLIC QA
    "r": (0x0491, 0x0433),                  # CYRILLIC GHE UPTURN, CYRILLIC GHE
    "s": (0x0455,),                         # CYRILLIC DZE
    "t": (0x0442, 0x03C4),                  # CYRILLIC TE, GREEK TAU
    "u": (0x03C5, 0x03BC),                  # GREEK UPSILON, GREEK MU
    "v": (0x03BD,),                         # GREEK NU
    "w": (0x0461,),                         # CYRILLIC OMEGA
    "x": (0x0445, 0x03C7),                  # CYRILLIC HA, GREEK CHI
    "y": (0x0443, 0x03B3, 0x0263),          # CYRILLIC U, GREEK GAMMA, LATIN GAMMA
}
_CONFUSABLES = {point: letter
                for letter, points in _CONFUSABLE_GROUPS.items()
                for point in points}

# Digit and symbol substitutions. Applied ONLY for the exact-run rule below, never for
# substring matching: folding "4" -> "a" everywhere would start reading identities into
# ordinary strings that merely contain digits.
_LEET = {ord(k): v for k, v in
         {"0": "o", "1": "l", "3": "e", "4": "a", "5": "s", "7": "t",
          "@": "a", "$": "s", "!": "l", "|": "l"}.items()}

_MAX_TOKENS = 64          # an identity longer than this is pathological, not a name


def _fold(text: str, leet: bool = False) -> str:
    """
    Reduce a candidate identity to the letters a human actually reads.

    Casing, width, accents, invisible joiners and Latin-lookalike codepoints are all
    removed, because none of them changes who the string names. Full-width "claude",
    Cyrillic-es "claude" and accented "claude" are three spellings of one identity.
    """
    text = unicodedata.normalize("NFKC", str(text)).lower()
    text = text.translate(_INVISIBLE)
    if leet:
        text = text.translate(_LEET)
    text = text.translate(_CONFUSABLES)
    # Decompose and drop combining marks so an accented letter folds to its base.
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c))


def _joined_runs(text: str, limit: int) -> set:
    """
    Every concatenation of CONSECUTIVE letter-tokens, up to `limit` characters.

    This catches an identity spelled across separators - "cl aude", "c.h.a.t.g.p.t",
    "sys_tem" - without the false positives of simply deleting every separator and
    matching substrings. Deleting separators turns the real name "Sam G. P. Turner" into
    "samgpturner", which CONTAINS "gpt"; token-aligned runs turn it into {"sam", "samg",
    "samgp", "g", "gp", ...} and none of those IS a banned identity. The rule is equality,
    never containment, for exactly that reason.

    `limit` is the longest banned word: a longer run cannot equal one, so it is not built.
    """
    tokens = [t for t in re.split(r"[^a-z]+", text) if t][:_MAX_TOKENS]
    runs = set()
    for start in range(len(tokens)):
        joined = ""
        for token in tokens[start:]:
            joined += token
            if len(joined) > limit:
                break
            runs.add(joined)
    return runs


def _names_this_process(reviewer_id: str, name_or_handle: str) -> Optional[str]:
    """
    The banned identity a candidate names, or None.

    Three matching rules, deliberately different, because no single rule is safe in both
    directions at once:

    1. SUBSTRING, brand names only. "chatgpt" and "gpt-4" name a model wherever they
       appear inside a word, and no person is called them.
    2. WHOLE TOKEN, generic words. "ai", "model", "self", "system" match only as complete
       tokens, because a substring or prefix rule on "ai" rejects Aiden and Aisha and one
       on "system" rejects "Systematic Coach". Refusing a real badminton coach over the
       spelling of their name is its own kind of failure.
    3. EXACT JOINED RUN, every banned word. Catches an identity spelled across
       punctuation, spaces or underscores - "cl aude", "c.h.a.t.g.p.t", "G P T" - which
       rules 1 and 2 both miss because the banned word is never contiguous.

    A candidate carrying a bidirectional override is additionally read backwards, because
    such a character makes the displayed name differ from the stored one. The reversed
    reading is NOT checked otherwise: it would refuse the real given name "Ia", whose
    reverse is "ai".

    All three run over a Unicode-folded view, so full-width, homoglyph, accented and
    zero-width-joined spellings collapse onto the same letters before any rule sees them.
    Both fields are checked separately as well as together, so an identity split across
    `reviewer_id` and `name_or_handle` is not hidden by the space between them.

    KNOWN RESIDUAL FALSE POSITIVES, accepted knowingly:
      - Rule 3 cannot distinguish a process spelling itself out from a person whose
        initials spell a banned word: "G. P. T. Nair" is refused.
      - Rule 2 refuses the given name "Ai", which is a real name. This predates the
        Unicode hardening; it is inherent in banning "ai" as a token at all.
    Both costs are recoverable - a refused human reads the reason and registers under a
    fuller name. The converse is not: a process that registers itself silently becomes
    the authority whose absence this registry exists to report, and nothing downstream
    can detect that it happened.
    """
    generic = tuple(_forbidden())
    every = _FORBIDDEN_SUBSTRINGS + generic
    longest = max(len(b) for b in every)

    combined = f"{reviewer_id} {name_or_handle}"
    folded = _fold(combined)

    for banned in _FORBIDDEN_SUBSTRINGS:
        if banned in folded:
            return banned

    tokens = {t for t in re.split(r"[^a-z]+", folded) if t}
    for banned in generic:
        if banned in tokens:
            return banned

    runs = set()
    for text in (combined, str(reviewer_id), str(name_or_handle)):
        for leet in (False, True):
            folded_text = _fold(text, leet=leet)
            runs |= _joined_runs(folded_text, longest)
            if any(ord(c) in _BIDI_OVERRIDES for c in str(text)):
                runs |= _joined_runs(folded_text[::-1], longest)
    for banned in every:
        if banned in runs:
            return banned
    return None


# ==================================================================== the questions
def _specification() -> Dict[str, Any]:
    return _read(SPEC_PATH) or {"labels": [], "open_questions": []}


def build_question_records() -> List[Dict[str, Any]]:
    """
    The twelve questions as review records, built from the specification.

    LOADED, NEVER INVENTED. If the specification's question list changes, this follows;
    there is no second list of questions in this module, and a question the specification
    does not contain cannot be reviewed here.
    """
    spec = _specification()
    records = []
    for question in spec.get("open_questions") or []:
        records.append({
            "question_id": question["id"],
            "question": question["question"],
            "affected_labels": list(question.get("affects") or []),
            "source_file": "STROKE_LABEL_SPECIFICATION.json",
            "source_section": "open_questions",
            "raised_by": question.get("raised_by"),
            "status": OPEN,
            "decision": None,
            "rationale": None,
            "reviewer_id": None,
            "reviewer_role": None,
            "reviewed_at": None,
            "is_defence_boundary": question["id"] in DEFENCE_QUESTION_IDS,
        })
    return records


def questions(history: Optional[Sequence[dict]] = None) -> List[Dict[str, Any]]:
    """
    The current review records: the specification's questions, with any recorded outcome.

    The QUESTION text always comes from the specification, never from the review file —
    so an edit to the review store cannot silently change what was asked.

    The OUTCOME comes from the decision history when one is supplied, and from the stored
    file otherwise. An earlier version read the file only, so a decision held in memory
    never reached the gate and the blocker printed "Q1 remains APPROVED" — a sentence that
    cannot be true, which is how the defect was found.
    """
    stored = {entry["question_id"]: entry
              for entry in (_read(QUESTIONS_PATH) or {}).get("questions") or []}
    decided = current_decisions(history)
    out = []
    for record in build_question_records():
        saved = stored.get(record["question_id"]) or {}
        for field in ("status", "decision", "rationale", "reviewer_id",
                      "reviewer_role", "reviewed_at"):
            if saved.get(field) is not None:
                record[field] = saved[field]
        entry = decided.get(record["question_id"])
        if entry:
            record["status"] = entry["status"]
            record["decision"] = entry["decision"]
            record["rationale"] = entry["rationale"]
            record["reviewer_id"] = entry["reviewer_id"]
            record["reviewer_role"] = entry["reviewer_role"]
            record["reviewed_at"] = entry["reviewed_at"]
        out.append(record)
    return out


def list_open_domain_questions(history: Optional[Sequence[dict]] = None
                               ) -> List[Dict[str, Any]]:
    return [q for q in questions(history) if q["status"] not in RESOLVED_STATUSES]


def get_review_status(history: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """Counts per status, and which questions still block."""
    rows = questions(history)
    counts: Dict[str, int] = {status: 0 for status in QUESTION_STATUSES}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    unresolved = [r["question_id"] for r in rows
                  if r["status"] not in RESOLVED_STATUSES]
    return {
        "service_version": SERVICE_VERSION,
        "questions": len(rows),
        "by_status": counts,
        "unresolved": unresolved,
        "resolved": [r["question_id"] for r in rows
                     if r["status"] in RESOLVED_STATUSES],
        "defence_questions": [r["question_id"] for r in rows
                              if r["is_defence_boundary"]],
    }


# ==================================================================== reviewers
def reviewers() -> List[Dict[str, Any]]:
    return list((_read(REVIEW_PATH) or {}).get("reviewers") or [])


def register_reviewer(reviewer_id: str,
                      name_or_handle: str,
                      role: str,
                      qualification_basis: str,
                      store: Optional[List[dict]] = None) -> Dict[str, Any]:
    """
    Record a reviewer identity. Raises rather than assuming anything about them.

    `qualification_basis` is mandatory and free text supplied by the caller. NOTHING here
    infers it: a reviewer is a badminton authority because somebody stated the basis, not
    because a role string was passed.

    This process cannot register itself. The refused identities come from
    `threshold_authority.FORBIDDEN_AUTHORITIES`.
    """
    # The caller's list IS the store. Appending to a copy would make this look
    # append-only while recording nothing — the failure mode is silent and total.
    existing = store if store is not None else reviewers()
    for field, value in (("reviewer_id", reviewer_id),
                         ("name_or_handle", name_or_handle),
                         ("qualification_basis", qualification_basis)):
        if not value or not str(value).strip():
            raise DomainReviewError(f"{field} is required and must not be blank")
    if role not in REVIEWER_ROLES:
        raise DomainReviewError(f"role must be one of {REVIEWER_ROLES}")

    banned = _names_this_process(reviewer_id, name_or_handle)
    if banned:
        raise DomainReviewError(
            f"{banned!r} may not be registered as a reviewer. This process cannot "
            f"be the authority whose absence it reports. If you are a person whose "
            f"name or initials happen to spell this, register with a fuller form of "
            f"your name; the check reads the letters, not the punctuation between "
            f"them.")
    if any(r["reviewer_id"] == reviewer_id for r in existing):
        raise DomainReviewError(f"reviewer {reviewer_id!r} is already registered")

    record = {
        "reviewer_id": reviewer_id,
        "reviewer_name_or_handle": name_or_handle,
        "reviewer_role": role,
        "qualification_basis": qualification_basis,
        "registered_at": _now(),
        "review_version": REVIEW_VERSION,
        "may_decide_domain_questions": role in DOMAIN_DECISION_ROLES,
    }
    existing.append(record)
    return record


def domain_reviewers(store: Optional[Sequence[dict]] = None) -> List[Dict[str, Any]]:
    """Registered reviewers whose role permits a domain decision."""
    return [r for r in (store if store is not None else reviewers())
            if r.get("reviewer_role") in DOMAIN_DECISION_ROLES]


# ==================================================================== decisions
def record_decision(question_id: str,
                    status: str,
                    decision: str,
                    rationale: str,
                    reviewer: Dict[str, Any],
                    history: Optional[List[dict]] = None,
                    specification_version: Optional[str] = None) -> Dict[str, Any]:
    """
    Append one domain decision. APPEND-ONLY: nothing is overwritten or removed.

    A revision is a new entry that supersedes the previous one and leaves it in place, so
    the record shows what was decided, by whom, and what changed. Deleting the earlier
    decision would make an audit of a reversal impossible.
    """
    # Appended to IN PLACE. See register_reviewer: a copied store records nothing.
    history = history if history is not None else []
    if status not in QUESTION_STATUSES:
        raise DomainReviewError(f"status must be one of {QUESTION_STATUSES}")
    if status == OPEN:
        raise DomainReviewError("OPEN is the absence of a decision, not a decision")
    if not decision or not str(decision).strip():
        raise DomainReviewError("a decision requires its text")
    if not rationale or not str(rationale).strip():
        raise DomainReviewError(
            "a decision requires a rationale; an unexplained ruling cannot be reviewed, "
            "disagreed with, or revised on any basis")
    if not isinstance(reviewer, dict) or not reviewer.get("reviewer_id"):
        raise DomainReviewError("a decision requires a registered reviewer")
    if reviewer.get("reviewer_role") not in DOMAIN_DECISION_ROLES:
        raise DomainReviewError(
            f"role {reviewer.get('reviewer_role')!r} may not resolve a domain question. "
            f"Only {DOMAIN_DECISION_ROLES} may.")

    known = {q["question_id"] for q in build_question_records()}
    if question_id not in known:
        raise DomainReviewError(
            f"{question_id!r} is not a question in the specification. A decision about a "
            f"question nobody asked has nothing to resolve.")

    previous = [h for h in history if h["question_id"] == question_id]
    entry = {
        "review_version": REVIEW_VERSION,
        "question_id": question_id,
        "status": status,
        "decision": decision,
        "rationale": rationale,
        "reviewer_id": reviewer["reviewer_id"],
        "reviewer_role": reviewer["reviewer_role"],
        "reviewed_at": _now(),
        "specification_version": (specification_version
                                  or _specification().get("specification_version")),
        "supersedes": previous[-1]["decision_digest"] if previous else None,
        "revision": len(previous) + 1,
    }
    entry["decision_digest"] = _digest(
        {k: v for k, v in entry.items() if k != "decision_digest"})
    history.append(entry)
    return entry


def get_decision_history(history: Optional[Sequence[dict]] = None,
                         question_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Every decision ever recorded, oldest first. Nothing is filtered out by outcome."""
    rows = list(history or (_read(REVIEW_PATH) or {}).get("decision_history") or [])
    if question_id:
        rows = [r for r in rows if r["question_id"] == question_id]
    return rows


def current_decisions(history: Optional[Sequence[dict]] = None) -> Dict[str, dict]:
    """The latest decision per question. Superseded entries stay in the history."""
    latest: Dict[str, dict] = {}
    for entry in get_decision_history(history):
        latest[entry["question_id"]] = entry
    return latest


# ==================================================================== the DEFENCE gate
def defence_ruling(history: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Whether the DEFENCE boundary has an explicit ruling.

    The protocol named two acceptable resolutions and ruled a third arrangement out. A
    decision on a DEFENCE question must name one of the two; a free-text ruling that
    resolves nothing would let the boundary look settled while reviewers still split.
    """
    decisions = current_decisions(history)
    rulings = []
    for question_id in DEFENCE_QUESTION_IDS:
        entry = decisions.get(question_id)
        if entry and entry["status"] in RESOLVED_STATUSES:
            rulings.append(entry)

    named = [r for r in rulings if r["decision"] in DEFENCE_RULINGS]
    resolved = bool(named) and all(
        decisions.get(q, {}).get("status") in RESOLVED_STATUSES
        for q in DEFENCE_QUESTION_IDS)

    return {
        "service_version": SERVICE_VERSION,
        "resolved": resolved,
        "ruling": named[-1]["decision"] if named else None,
        "acceptable_rulings": DEFENCE_RULINGS,
        "questions": list(DEFENCE_QUESTION_IDS),
        "unresolved_questions": [q for q in DEFENCE_QUESTION_IDS
                                 if decisions.get(q, {}).get("status")
                                 not in RESOLVED_STATUSES],
        # The headline a surface shows. Composed here so no view has to write a stroke
        # label into a string of its own.
        "headline": ("DOMAIN DECISION REQUIRED — the DEFENCE boundary is unresolved."
                     if not resolved else
                     "The DEFENCE boundary has an explicit ruling."),
        "why_it_blocks":
            "SMASH describes a trajectory and DEFENCE describes a posture and a tactical "
            "situation. Leaving them as siblings and letting reviewers decide case by "
            "case manufactures disagreement that looks like reviewer noise and is a "
            "specification defect. — SHOT_ANNOTATION_PROTOCOL.md §3",
        "never_inferred_from":
            "No feature name, model prediction, ShuttleSet mapping, heuristic or language "
            "model may supply this ruling.",
    }


# ==================================================================== definitions
def repository_definitions() -> List[Dict[str, Any]]:
    """
    Per label: the repository's wording, its source, and the approval slot.

    The two are structurally separate fields. `approved_definition` is null on every
    label and only `approve_definition()` fills it.
    """
    rows = []
    for entry in _specification().get("labels") or []:
        existing = entry.get("existing_wording") or {}
        rows.append({
            "label": entry["label"],
            "repository_definition": existing.get("protocol_definition"),
            "repository_definition_source": {
                "file": "SHOT_ANNOTATION_PROTOCOL.md",
                "section": "§2 Label definitions",
            },
            "repository_gloss": existing.get("taxonomy_gloss"),
            "repository_gloss_source": {
                "file": "SHOT_LABEL_TAXONOMY.json",
                "section": f"labels.{entry['label']}.definition",
            },
            "distinguishing_test": existing.get("protocol_distinguishing_test"),
            "approved_definition": None,
            "approval_status": PENDING,
            "approving_reviewer": None,
            "approval_timestamp": None,
            "approval_rationale": None,
        })
    return rows


def approve_definition(label: str,
                       mode: str,
                       reviewer: Dict[str, Any],
                       rationale: str,
                       wording: Optional[str] = None,
                       approvals: Optional[List[dict]] = None) -> Dict[str, Any]:
    """
    Approve one label's definition. The ONLY way `approved_definition` is ever set.

    ADOPT_REPOSITORY_WORDING copies the protocol's string — but only as the recorded
    outcome of this call, with a reviewer and a timestamp on it. Nothing copies it
    without one, which is the whole distinction between provenance and approval.
    """
    approvals = approvals if approvals is not None else []
    if mode not in APPROVAL_MODES:
        raise DomainReviewError(f"mode must be one of {APPROVAL_MODES}")
    if not isinstance(reviewer, dict) or not reviewer.get("reviewer_id"):
        raise DomainReviewError("approving a definition requires a registered reviewer")
    if reviewer.get("reviewer_role") not in DOMAIN_DECISION_ROLES:
        raise DomainReviewError(
            f"role {reviewer.get('reviewer_role')!r} may not approve a definition")
    if not rationale or not str(rationale).strip():
        raise DomainReviewError("approving a definition requires a rationale")

    known = {row["label"]: row for row in repository_definitions()}
    if label not in known:
        raise DomainReviewError(f"{label!r} is not a label in the specification")

    if mode == ADOPT_REPOSITORY_WORDING:
        if wording is not None:
            raise DomainReviewError(
                "ADOPT_REPOSITORY_WORDING takes no wording; supply SUPPLY_NEW_WORDING to "
                "write your own")
        text = known[label]["repository_definition"]
        if not text:
            raise DomainReviewError(
                f"there is no repository wording for {label!r} to adopt")
    else:
        if not wording or not str(wording).strip():
            raise DomainReviewError("SUPPLY_NEW_WORDING requires the wording")
        text = wording

    record = {
        "review_version": REVIEW_VERSION,
        "label": label,
        "approved_definition": text,
        "approval_mode": mode,
        "approval_status": APPROVED,
        "approving_reviewer": reviewer["reviewer_id"],
        "approving_reviewer_role": reviewer["reviewer_role"],
        "approval_timestamp": _now(),
        "approval_rationale": rationale,
        "specification_version": _specification().get("specification_version"),
    }
    record["approval_digest"] = _digest(
        {k: v for k, v in record.items() if k != "approval_digest"})
    approvals.append(record)
    return record


def definition_states(approvals: Optional[Sequence[dict]] = None
                      ) -> List[Dict[str, Any]]:
    """Every label with its provenance and, where one exists, its approval."""
    latest: Dict[str, dict] = {}
    for record in (approvals or (_read(APPROVAL_PATH) or {}).get("approvals") or []):
        latest[record["label"]] = record

    rows = []
    for row in repository_definitions():
        row = copy.deepcopy(row)
        approval = latest.get(row["label"])
        if approval:
            row["approved_definition"] = approval["approved_definition"]
            row["approval_status"] = approval["approval_status"]
            row["approving_reviewer"] = approval["approving_reviewer"]
            row["approval_timestamp"] = approval["approval_timestamp"]
            row["approval_rationale"] = approval["approval_rationale"]
        rows.append(row)
    return rows


# ==================================================================== the gate
def get_definition_approval_status(history: Optional[Sequence[dict]] = None,
                                   approvals: Optional[Sequence[dict]] = None,
                                   registry: Optional[Sequence[dict]] = None
                                   ) -> Dict[str, Any]:
    """
    The nine conditions of §8, evaluated together, with the exact blockers.

    ALL nine must hold. Blockers are specific — "Q7 remains OPEN", not "not ready" — so a
    reader learns what to do rather than that something is wrong.
    """
    rows = questions(history)
    decisions = current_decisions(history)
    definitions = definition_states(approvals)
    defence = defence_ruling(history)
    people = list(registry if registry is not None else reviewers())
    deciders = domain_reviewers(people)

    blockers: List[str] = []

    # 1. every domain question resolved
    for row in rows:
        if row["status"] not in RESOLVED_STATUSES:
            entry = decisions.get(row["question_id"])
            state = entry["status"] if entry else row["status"]
            blockers.append(f"{row['question_id']} remains {state}")

    # 2. every label has an approved definition
    for row in definitions:
        if row["approval_status"] != APPROVED or not row["approved_definition"]:
            blockers.append(
                f"{row['label']} definition has no approved domain decision")

    # 3. DEFENCE has an explicit boundary ruling
    if not defence["resolved"]:
        blockers.append("DEFENCE boundary remains unresolved")

    # 4. required reviewers registered
    if not deciders:
        blockers.append(
            "no reviewer with role BADMINTON_DOMAIN_REVIEWER or APPROVING_AUTHORITY is "
            "registered")

    # 5. every approval carries reviewer provenance
    for row in definitions:
        if row["approval_status"] == APPROVED and not row["approving_reviewer"]:
            blockers.append(f"{row['label']} approval carries no reviewer provenance")
    for entry in decisions.values():
        if not entry.get("reviewer_id") or not entry.get("reviewer_role"):
            blockers.append(
                f"{entry['question_id']} decision carries no reviewer provenance")

    # 6/7. annotation semantics finalised, AMBIGUOUS and UNOBSERVABLE kept apart
    semantics = annotation_semantics()
    if not semantics["finalised"]:
        blockers.append("annotation semantics are not finalised: "
                        + "; ".join(semantics["blockers"]))

    # 8. the protocol has a version
    protocol = protocol_version()
    if not protocol["version"]:
        blockers.append("the annotation protocol has no version")

    # 9. internal consistency
    for entry in decisions.values():
        if entry["reviewer_id"] not in {r["reviewer_id"] for r in people}:
            blockers.append(
                f"{entry['question_id']} was decided by unregistered reviewer "
                f"{entry['reviewer_id']!r}")

    return {
        "service_version": SERVICE_VERSION,
        "definition_approved": not blockers,
        "blockers": blockers,
        "conditions": {
            "all_questions_resolved": not [r for r in rows
                                           if r["status"] not in RESOLVED_STATUSES],
            "all_definitions_approved": all(r["approval_status"] == APPROVED
                                            for r in definitions) and bool(definitions),
            "defence_resolved": defence["resolved"],
            "reviewers_registered": bool(deciders),
            "approvals_carry_provenance": not [
                r for r in definitions
                if r["approval_status"] == APPROVED and not r["approving_reviewer"]],
            "annotation_semantics_finalised": semantics["finalised"],
            "ambiguous_unobservable_separate": semantics["states_separate"],
            "protocol_versioned": bool(protocol["version"]),
            "internally_consistent": not [
                e for e in decisions.values()
                if e["reviewer_id"] not in {r["reviewer_id"] for r in people}],
        },
        "questions": get_review_status(history),
        "defence": defence,
        "registered_reviewers": len(people),
        "domain_reviewers": len(deciders),
    }


def annotation_semantics() -> Dict[str, Any]:
    """
    Whether the annotation vocabulary is settled, and whether the two states stay apart.

    AMBIGUOUS and UNOBSERVABLE have different remedies — a domain ruling versus better
    footage — so merging them would hide which one a corpus is short of. Their separation
    is a condition of approval, not a detail.
    """
    reasons = tuple(ANN.UNCLEAR_REASONS)
    separate = (len(set(reasons)) == 2 and ANN.AMBIGUOUS in reasons
                and ANN.UNOBSERVABLE in reasons)
    blockers = []
    if not separate:
        blockers.append("AMBIGUOUS and UNOBSERVABLE are not separate states")
    # The vocabulary is settled once every label a reviewer may pick is declared. What is
    # NOT settled is what those labels mean, and that is condition 2, not this one.
    if not ANN.stroke_labels():
        blockers.append("the specification declares no stroke labels")
    return {
        "service_version": SERVICE_VERSION,
        "finalised": not blockers,
        "states_separate": separate,
        "unclear_reasons": reasons,
        "annotation_labels": ANN.annotation_labels(),
        "blockers": blockers,
        "remedies": {
            ANN.AMBIGUOUS: "a domain ruling or a specification clarification",
            ANN.UNOBSERVABLE: "better footage or better evidence",
        },
        "never_from_model_confidence":
            "Whether an event is AMBIGUOUS or UNOBSERVABLE is a reviewer's judgement "
            "about the evidence. No model score decides it.",
    }


def protocol_version() -> Dict[str, Any]:
    """The annotation protocol's version, parsed from the protocol itself."""
    try:
        text = io.open(PROTOCOL_PATH, encoding="utf-8").read()
    except OSError:
        return {"version": None, "reason": "SHOT_ANNOTATION_PROTOCOL.md is not present"}
    for line in text.splitlines():
        if line.startswith("**Protocol version:**"):
            return {"version": line.split("`")[1] if "`" in line else None,
                    "source": "SHOT_ANNOTATION_PROTOCOL.md"}
    return {"version": None, "reason": "no protocol version line found"}


# ==================================================================== taxonomy approval
def get_taxonomy_approval_status(history: Optional[Sequence[dict]] = None,
                                 approvals: Optional[Sequence[dict]] = None,
                                 registry: Optional[Sequence[dict]] = None
                                 ) -> Dict[str, Any]:
    """
    The versioned approval artefact, and whether the taxonomy is approved.

    TAXONOMY APPROVAL IS NOT MODEL ACTIVATION. They are separate gates, and this one
    passing changes nothing about the classifier: `stroke_dataset_service` still holds the
    activation policy, and its own seven requirements are unaffected by anything here.
    """
    definition = get_definition_approval_status(history, approvals, registry)
    taxonomy = _read(TAXONOMY_PATH) or {}
    definitions = definition_states(approvals)

    return {
        "service_version": SERVICE_VERSION,
        "taxonomy_version": taxonomy.get("taxonomy_version"),
        "annotation_protocol_version": protocol_version()["version"],
        "specification_version": _specification().get("specification_version"),
        "approval_status": APPROVED if definition["definition_approved"] else PENDING,
        "approved": definition["definition_approved"],
        "approved_labels": [r["label"] for r in definitions
                            if r["approval_status"] == APPROVED],
        "pending_labels": [r["label"] for r in definitions
                           if r["approval_status"] != APPROVED],
        "questions": [{"question_id": q["question_id"], "status": q["status"],
                       "decision": q["decision"]} for q in questions(history)],
        "defence_ruling": defence_ruling(history),
        "reviewers": list(registry if registry is not None else reviewers()),
        "decision_history": get_decision_history(history),
        "blockers": definition["blockers"],
        "approval_timestamp": _now() if definition["definition_approved"] else None,
        "provenance": {
            "taxonomy": TAXONOMY_PATH,
            "protocol": PROTOCOL_PATH,
            "specification": SPEC_PATH,
        },
        "separate_from_activation":
            "Taxonomy approval says what the labels mean. Model activation says a "
            "classifier may emit them. Approving this changes neither ACTIVE_LABELS nor "
            "any state in the activation policy.",
    }


def pipeline_states(history: Optional[Sequence[dict]] = None,
                    approvals: Optional[Sequence[dict]] = None,
                    registry: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    The seven states of §20, each read from the layer that owns it.

    DEFINITION_APPROVED comes from this module's gate. The other six are read from the
    layers that already decide them, so approving a definition here cannot move any of
    them.
    """
    from streamlit_app.services import stroke_dataset_service as DS

    definition = get_definition_approval_status(history, approvals, registry)
    ready = ANN.readiness([])
    states = dict(ready["states"])
    states[ANN.DEFINITION_APPROVED] = definition["definition_approved"]

    return {
        "service_version": SERVICE_VERSION,
        "states": states,
        "definition_blockers": definition["blockers"],
        "active_labels": DS._classifier_labels(),
        "serve_status": ANN.specification() and _taxonomy_status("SERVE"),
        "undeclared_serve_subtypes": _undeclared_serve_subtypes(),
        "validation_status": "NOT_VALIDATED",
    }


def _taxonomy_status(label: str) -> Optional[str]:
    return ((_read(TAXONOMY_PATH) or {}).get("labels") or {}).get(label, {}).get("status")


def _undeclared_serve_subtypes() -> tuple:
    from streamlit_app.services import stroke_service as STK

    declared = STK.declared_labels()
    return tuple(name for name in STK.UNDECLARED_SERVE_SUBTYPES
                 if name not in declared)
