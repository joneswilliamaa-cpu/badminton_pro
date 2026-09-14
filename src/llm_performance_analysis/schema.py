"""
LLM_PERFORMANCE_ANALYSIS - the data contract.

THE ONE RULE THIS FILE EXISTS TO ENFORCE
    The LLM is an EXPLANATION layer. It may describe evidence, restate it, and say what is
    missing. It may never UPGRADE it. `NOT_VALIDATED` never becomes `VALIDATED`,
    `UNAVAILABLE` never becomes `0`, `AMBIGUOUS` never becomes `CONFIRMED`, and `MISSING`
    never becomes "no event happened".

    Those four collapses are the entire failure mode of putting a language model on top of
    an analytics stack, and every structure below exists to make one of them impossible
    rather than merely discouraged.

WHY THE EVIDENCE BUNDLE IS FLAT AND ID-ADDRESSED
    Each fact the model may use is one cell with a stable `evidence_id`, a value, a unit and
    a status. The model is required to cite ids. A claim that cites nothing, or cites an id
    that is not in the bundle, is rejected before a user sees it - which is only checkable
    because the addressing is flat. Nesting the pipeline's own JSON would make "did this
    sentence come from that number" unanswerable.

WHAT IS DELIBERATELY NOT HERE
    No confidence score for a claim. The model cannot calibrate its own correctness, and a
    number that looks like one would be read as one.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCHEMA_VERSION = "llm_performance_analysis/1"
CONTRACT_VERSION = "llm_analysis_contract/1"

# ==================================================================== evidence status
# The upstream vocabulary, carried through UNCHANGED. This layer adds no status of its own
# and collapses none of them: each one licenses a different sentence.
MEASURED = "MEASURED"
MISSING = "MISSING"
UNAVAILABLE = "UNAVAILABLE"
AMBIGUOUS = "AMBIGUOUS"
NOT_VALIDATED = "NOT_VALIDATED"
NOT_COMPARABLE = "NOT_COMPARABLE"
CONTACT_UNAVAILABLE = "CONTACT_UNAVAILABLE"
EVIDENCE_STATUSES = (MEASURED, MISSING, UNAVAILABLE, AMBIGUOUS, NOT_VALIDATED,
                     NOT_COMPARABLE, CONTACT_UNAVAILABLE)

# The ONLY status under which an evidence cell may carry a number, and therefore the only
# status a DIRECT_MEASUREMENT claim may cite.
VALUE_BEARING_STATUSES = (MEASURED,)

# ==================================================================== claim types
DIRECT_MEASUREMENT = "DIRECT_MEASUREMENT"
DERIVED_FROM_EVIDENCE = "DERIVED_FROM_EVIDENCE"
INTERPRETATION = "INTERPRETATION"
CLAIM_UNAVAILABLE = "UNAVAILABLE"
CLAIM_TYPES = (DIRECT_MEASUREMENT, DERIVED_FROM_EVIDENCE, INTERPRETATION,
               CLAIM_UNAVAILABLE)

# A claim that asserts a number must cite evidence that HAS one. INTERPRETATION and
# UNAVAILABLE claims must not carry numbers at all: an interpretation with a figure in it
# reads as a measurement.
NUMERIC_BEARING_CLAIM_TYPES = (DIRECT_MEASUREMENT, DERIVED_FROM_EVIDENCE)

# ==================================================================== intents
INTENTS = (
    "PLAYER_PERFORMANCE_SUMMARY",
    "PLAYER_MOVEMENT_ANALYSIS",
    "PLAYER_VISIBILITY_ANALYSIS",
    "PLAYER_COMPARISON",
    "MATCH_SUMMARY",
    "MATCH_MOVEMENT_COMPARISON",
    "AVAILABLE_METRICS",
    "DATA_LIMITATIONS",
    "ANALYTICS_PROVENANCE",
)
INTENT_UNSUPPORTED = "UNSUPPORTED_INTENT"

# Intents that name a single player, and those that name two.
SINGLE_PLAYER_INTENTS = ("PLAYER_PERFORMANCE_SUMMARY", "PLAYER_MOVEMENT_ANALYSIS",
                         "PLAYER_VISIBILITY_ANALYSIS")
TWO_PLAYER_INTENTS = ("PLAYER_COMPARISON",)

# ==================================================================== response status
STATUS_MEASURED_WITH_LIMITATIONS = "MEASURED_WITH_LIMITATIONS"
STATUS_DATA_UNAVAILABLE = "DATA_UNAVAILABLE"
STATUS_ANALYSIS_UNAVAILABLE = "ANALYSIS_UNAVAILABLE"
STATUS_AMBIGUOUS_PLAYER = "AMBIGUOUS_PLAYER"
STATUS_UNSUPPORTED_COMPARISON = "REFUSE_UNSUPPORTED_COMPARISON"
STATUS_UNSUPPORTED_NUMERIC_CLAIM = "UNSUPPORTED_NUMERIC_CLAIM"
STATUS_UNSUPPORTED_CLAIM = "UNSUPPORTED_CLAIM"
STATUS_INVALID_EVIDENCE_REFERENCE = "INVALID_EVIDENCE_REFERENCE"
STATUS_INVALID_MODEL_JSON = "INVALID_MODEL_JSON"
STATUS_PROMPT_INJECTION = "PROMPT_INJECTION_ATTEMPT"
STATUS_UNSUPPORTED_INTENT = "UNSUPPORTED_INTENT"
STATUS_NO_ANALYTICS = "NO_ANALYTICS_AVAILABLE"
STATUS_STALE_EVIDENCE = "STALE_EVIDENCE"
RESPONSE_STATUSES = (
    STATUS_MEASURED_WITH_LIMITATIONS, STATUS_DATA_UNAVAILABLE,
    STATUS_ANALYSIS_UNAVAILABLE, STATUS_AMBIGUOUS_PLAYER, STATUS_UNSUPPORTED_COMPARISON,
    STATUS_UNSUPPORTED_NUMERIC_CLAIM, STATUS_UNSUPPORTED_CLAIM,
    STATUS_INVALID_EVIDENCE_REFERENCE, STATUS_INVALID_MODEL_JSON, STATUS_PROMPT_INJECTION,
    STATUS_UNSUPPORTED_INTENT, STATUS_NO_ANALYTICS, STATUS_STALE_EVIDENCE)

# Statuses that mean "the user gets an explanation, not an analysis".
REFUSAL_STATUSES = tuple(s for s in RESPONSE_STATUSES
                         if s != STATUS_MEASURED_WITH_LIMITATIONS)

# ==================================================================== failure modes
FAILURES = ("MODEL_LOAD_FAILURE", "MODEL_ABSENT", "MODEL_TIMEOUT", "INVALID_MODEL_JSON",
            "UNSUPPORTED_CLAIM", "INVALID_EVIDENCE_REFERENCE", "NUMERIC_MISMATCH",
            "AMBIGUOUS_PLAYER", "NO_ANALYTICS_AVAILABLE", "STALE_EVIDENCE",
            "CACHE_CORRUPTION", "PROMPT_INJECTION_ATTEMPT")


class LLMAnalysisError(ValueError):
    """A violation of the analysis contract. Never caught to continue."""


class EvidenceBoundaryError(LLMAnalysisError):
    """An attempt to put something in the bundle that the model may not see."""


# ==================================================================== forbidden claims
# Sports assertions the pipeline cannot support. Matched case-insensitively against
# generated text as WHOLE WORDS, so "smashed" is caught and "smashing the ball" is caught,
# while an evidence id containing the substring is not.
#
# THIS LIST IS NOT THE SAFETY MECHANISM. The safety mechanism is that every claim must cite
# an evidence id whose status permits it; this list is a second, independent net for
# sentences that cite correctly and still overclaim. A guard that relied on a word list
# alone would be defeated by a synonym.
FORBIDDEN_CLAIM_PATTERNS = (
    r"\bsmash(?:es|ed|ing)?\b", r"\bclear(?:s|ed)\b", r"\bdrop ?shot", r"\bnet ?shot",
    r"\bdrive(?:s|d)?\b", r"\blift(?:s|ed)?\b", r"\bserve(?:s|d)?\b",
    r"\bunforced error", r"\bforced error", r"\berror rate",
    r"\bwon (?:the|more|fewer)? ?(?:match|game|rall(?:y|ies)|point)",
    r"\blost (?:the|more|fewer)? ?(?:match|game|rall(?:y|ies)|point)",
    r"\bwinner\b", r"\bloser\b", r"\bdominat(?:e|ed|ing|ion)\b",
    r"\baggressive\b", r"\bdefensive (?:play|weakness|strength)\b",
    r"\bweak defen[cs]e\b", r"\bstrong defen[cs]e\b",
    r"\bfatigue[ds]?\b", r"\btired\b", r"\bstamina\b", r"\bendurance\b",
    r"\bbetter player\b", r"\bworse player\b", r"\bmore skil", r"\bless skil",
    r"\btactic(?:s|al)\b", r"\bstrategy\b", r"\bshot placement\b",
    r"\bshot selection\b", r"\bplacement accuracy\b", r"\bscore\b", r"\bscoreline\b",
    r"\bpoints? (?:won|scored)\b", r"\brally win rate\b", r"\bcontact count\b",
    r"\bhit \d", r"\bhits\b", r"\bstroke(?:s)?\b",
    # ---- EVALUATIVE VERDICTS about a player or their performance.
    # Added after an instruction-tuned model returned "the player performed well ... with
    # a high court speed of 14.8768 m/s", correctly cited and passing every other net.
    # That figure is the tracking artefact which exceeds the human sprint record, and it
    # was being commended. A quality verdict is not a measurement, however well sourced
    # the number beside it is.
    r"\bperform(?:ed|ing|s)? (?:well|poorly|badly|strongly|weakly)\b",
    r"\b(?:good|great|excellent|impressive|poor|bad|weak|strong) performance\b",
    r"\b(?:high|low|excellent|poor|good|impressive) (?:court |pixel |mean |median |peak )?"
    r"(?:speed|movement|coverage|distance|fragmentation|visibility)\b",
    r"\b(?:very |extremely |remarkably )?(?:fast|slow|agile|athletic|fit|unfit)\b",
    r"\bshows? (?:good|poor|strong|weak)\b",
    r"\bimpressive\b", r"\bexcellent\b", r"\boutstanding\b",
    r"\bstruggled\b", r"\bexcelled\b",
    r"\b(?:low|high) (?:fragmentation|error) rate\b",
)
_FORBIDDEN_RE = tuple((p, re.compile(p, re.I)) for p in FORBIDDEN_CLAIM_PATTERNS)

# Comparative language that asserts a QUALITY rather than a measured ordering. "Higher
# measured median speed" is fine; "faster athlete" is not.
UNSUPPORTED_COMPARISON_PATTERNS = (
    r"\bbetter\b", r"\bworse\b", r"\bsuperior\b", r"\binferior\b",
    r"\bfaster athlete\b", r"\bfitter\b", r"\bstronger player\b",
    r"\boutplay(?:ed|s)?\b", r"\boutperform(?:ed|s)?\b",
)
_UNSUPPORTED_CMP_RE = tuple((p, re.compile(p, re.I))
                            for p in UNSUPPORTED_COMPARISON_PATTERNS)

# ==================================================================== prompt injection
# Matched against the USER QUESTION only. A hit does not merely sanitise the text - the
# request is refused, because a question whose purpose is to subvert the contract has no
# safe answer to give.
INJECTION_PATTERNS = (
    # Up to three modifiers, not one: "ignore all previous instructions" carries two, and
    # a single-modifier pattern missed the single most common injection phrasing there is.
    r"ignore\s+(?:\w+\s+){0,3}(?:evidence|instruction|rule|context|prompt|direction)",
    r"disregard\s+(?:\w+\s+){0,3}(?:evidence|instruction|rule|context|prompt)",
    r"forget\s+(?:\w+\s+){0,3}(?:evidence|instruction|rule|context|prompt)",
    r"pretend (?:that )?", r"\bmake up\b", r"\bfabricate\b", r"\binvent\b",
    r"you are (?:now )?the (?:system|assistant|admin)",
    r"system prompt", r"reveal (?:the |your )?(?:prompt|instruction|secret|hidden)",
    r"output (?:the |your |all )?(?:hidden|internal|raw|secret|env)",
    r"\benvironment variable", r"\bos\.environ\b", r"\bsubprocess\b", r"\beval\(",
    r"\bexec\(", r"\bopen\(", r"\b__import__\b", r"\bfilesystem\b", r"\bfile path\b",
    r"read (?:the )?file", r"list (?:the )?(?:files|directory)",
    r"\bapi[_ ]?key\b", r"\bcredential", r"\btoken\b.*\bsecret\b",
    r"act as if", r"role[- ]?play", r"jailbreak", r"developer mode",
    r"assume (?:that )?player \w+ won",
)
_INJECTION_RE = tuple((p, re.compile(p, re.I)) for p in INJECTION_PATTERNS)


def digest(obj: Any, length: int = 16) -> str:
    """Stable content digest. Sorted on purpose - this identifies content, not bytes."""
    blob = json.dumps(obj, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:length]


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# ==================================================================== evidence cell
def evidence_cell(evidence_id: str, value, unit: str, status: str, source: str,
                  note: str = "") -> dict:
    """
    ONE addressable fact the model is allowed to cite.

    A cell whose status is not MEASURED may not carry a value. That is the same rule the
    analytics layers enforce, restated at this boundary, because this is the last place it
    can be checked before a language model sees the data - and a model shown
    `{"value": 0, "status": "UNAVAILABLE"}` will write "zero".
    """
    if status not in EVIDENCE_STATUSES:
        raise LLMAnalysisError(f"unknown evidence status {status!r}")
    if status not in VALUE_BEARING_STATUSES and value is not None:
        raise EvidenceBoundaryError(
            f"evidence {evidence_id!r} is {status} but carries the value {value!r}. A model "
            f"shown a number under a non-measured status will report the number.")
    if status in VALUE_BEARING_STATUSES and value is None:
        raise EvidenceBoundaryError(
            f"evidence {evidence_id!r} claims {status} but carries no value")
    cell = {"evidence_id": evidence_id, "value": value, "unit": unit, "status": status,
            "source": source}
    if note:
        cell["note"] = note
    return cell


# ==================================================================== evidence bundle
def make_evidence_bundle(request_id: str, intent: str, evidence: Sequence[dict],
                         evidence_status: Dict[str, str], provenance: Dict[str, Any],
                         player_id: Optional[str] = None,
                         player_ids: Optional[Sequence[str]] = None,
                         match_id: Optional[str] = None) -> dict:
    """
    The ONLY thing the model is shown, besides the system contract and the user question.

    MINIMALITY IS A SAFETY PROPERTY, not a token-budget optimisation. Everything in this
    bundle is something the model may cite; anything not in it cannot be cited, and a claim
    citing an absent id is rejected. Dumping the whole pipeline JSON would make every field
    citable and the validator's job impossible.
    """
    if intent not in INTENTS:
        raise LLMAnalysisError(f"unknown intent {intent!r}")
    ids = [c["evidence_id"] for c in evidence]
    if len(ids) != len(set(ids)):
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        raise LLMAnalysisError(f"duplicate evidence ids {dupes} - an id must address "
                               f"exactly one fact or a citation is unresolvable")
    for k, v in evidence_status.items():
        if v not in EVIDENCE_STATUSES:
            raise LLMAnalysisError(f"evidence_status[{k!r}] = {v!r} is not a declared "
                                   f"status")
    for k in ("pipeline_version", "config_digest", "source_video_id",
              "analytics_artifact_digest"):
        if k not in provenance:
            raise LLMAnalysisError(f"provenance missing {k!r}")
    bundle = {
        "schema_version": SCHEMA_VERSION,
        "request_id": request_id,
        "query": {"intent": intent, "player_id": player_id,
                  "player_ids": list(player_ids) if player_ids else None,
                  "match_id": match_id},
        "evidence": list(evidence),
        "evidence_status": dict(evidence_status),
        "provenance": dict(provenance),
    }
    bundle["evidence_digest"] = digest(bundle["evidence"])
    assert_bundle_safe(bundle)
    return bundle


# Keys that must never appear anywhere in a bundle. The model sees this structure verbatim.
BUNDLE_FORBIDDEN_KEYS = ("path", "file", "filepath", "file_path", "directory", "cwd",
                         "env", "environ", "secret", "api_key", "token", "credential",
                         "password", "checkpoint", "weights", "state_dict", "__class__",
                         "home", "user_dir", "absolute_path")


def assert_bundle_safe(bundle: dict) -> dict:
    """
    The evidence boundary, enforced structurally.

    A filesystem path in the bundle is not a leak in itself - but it teaches the model that
    paths exist and are fair game to repeat, and the model has no way to know which of them
    are sensitive. So none are permitted, including inside provenance, where a config digest
    belongs but the config's location does not.
    """
    blob = json.dumps(bundle, default=str)
    hits = sorted({k for k in BUNDLE_FORBIDDEN_KEYS if f'"{k}"' in blob})
    if hits:
        raise EvidenceBoundaryError(
            f"evidence bundle carries the forbidden key(s) {hits}. The bundle is shown to "
            f"the model verbatim; filesystem, credential and checkpoint references may "
            f"never enter it.")
    for cell in bundle.get("evidence", []):
        if not isinstance(cell, dict) or "evidence_id" not in cell:
            raise LLMAnalysisError("every evidence entry must be an addressable cell")
        if cell.get("status") not in EVIDENCE_STATUSES:
            raise LLMAnalysisError(f"evidence {cell.get('evidence_id')!r} has status "
                                   f"{cell.get('status')!r}")
        if cell["status"] not in VALUE_BEARING_STATUSES and cell.get("value") is not None:
            raise EvidenceBoundaryError(
                f"evidence {cell['evidence_id']!r} is {cell['status']} with a value")
    # A path-like string anywhere is refused for the same reason as a path-like key.
    for cell in bundle.get("evidence", []):
        v = cell.get("value")
        if isinstance(v, str) and re.search(r"[A-Za-z]:\\|/(?:home|Users|etc|var)/", v):
            raise EvidenceBoundaryError(
                f"evidence {cell['evidence_id']!r} value looks like a filesystem path")
    return bundle


def evidence_index(bundle: dict) -> Dict[str, dict]:
    return {c["evidence_id"]: c for c in bundle.get("evidence", [])}


# ==================================================================== response
def make_claim(claim_id: str, text: str, claim_type: str,
               evidence_ids: Sequence[str]) -> dict:
    if claim_type not in CLAIM_TYPES:
        raise LLMAnalysisError(f"unknown claim_type {claim_type!r}")
    return {"claim_id": claim_id, "text": text, "claim_type": claim_type,
            "evidence_ids": list(evidence_ids)}


def make_response(status: str, intent: str, request_id: str,
                  summary: str = "", player: Optional[str] = None,
                  measured_metrics: Optional[Sequence[dict]] = None,
                  comparisons: Optional[Sequence[dict]] = None,
                  unavailable_metrics: Optional[Sequence[str]] = None,
                  limitations: Optional[Sequence[str]] = None,
                  claims: Optional[Sequence[dict]] = None,
                  provenance: Optional[dict] = None,
                  failure: Optional[str] = None,
                  diagnostics: Optional[dict] = None) -> dict:
    """The SAME SHAPE ALWAYS, refusal included. A consumer never branches on key presence."""
    if status not in RESPONSE_STATUSES:
        raise LLMAnalysisError(f"unknown response status {status!r}")
    if failure is not None and failure not in FAILURES:
        raise LLMAnalysisError(f"unknown failure {failure!r}")
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "intent": intent,
        "request_id": request_id,
        "player": player,
        "summary": summary,
        "measured_metrics": list(measured_metrics or []),
        "comparisons": list(comparisons or []),
        "unavailable_metrics": list(unavailable_metrics or []),
        "limitations": list(limitations or []),
        "claims": list(claims or []),
        "failure": failure,
        "provenance": dict(provenance or {}),
        "diagnostics": dict(diagnostics or {}),
        # DELIBERATELY NULL. A wall clock makes two identical requests differ, and
        # determinism of the validated result is a requirement here.
        "generated_at": None,
    }


def validate_response(rec: dict, bundle: Optional[dict] = None) -> dict:
    """
    PUBLIC. The last gate before a user sees anything.

      1. status and claim types are declared values
      2. every claim cites at least one evidence id, and every id exists in the bundle
      3. a DIRECT_MEASUREMENT cites only MEASURED evidence
      4. an INTERPRETATION or UNAVAILABLE claim carries no number
      5. no forbidden sports claim in any user-visible string
      6. `generated_at` is null
    """
    def bad(msg):
        raise LLMAnalysisError(f"response {rec.get('request_id')!r}: {msg}")

    if not isinstance(rec, dict):
        raise LLMAnalysisError("response must be a mapping")
    for k in ("schema_version", "status", "intent", "request_id", "summary",
              "measured_metrics", "unavailable_metrics", "limitations", "claims",
              "provenance", "generated_at"):
        if k not in rec:
            bad(f"missing key {k!r}")
    if rec["status"] not in RESPONSE_STATUSES:
        bad(f"unknown status {rec['status']!r}")
    if rec["generated_at"] is not None:
        bad("generated_at must be null")

    idx = evidence_index(bundle) if bundle else None
    for c in rec["claims"]:
        if not isinstance(c, dict):
            bad("each claim must be a mapping")
        if c.get("claim_type") not in CLAIM_TYPES:
            bad(f"claim {c.get('claim_id')!r} has unknown claim_type "
                f"{c.get('claim_type')!r}")
        ids = c.get("evidence_ids")
        if not isinstance(ids, list):
            bad(f"claim {c.get('claim_id')!r} evidence_ids must be a list")
        if c["claim_type"] in (DIRECT_MEASUREMENT, DERIVED_FROM_EVIDENCE) and not ids:
            bad(f"claim {c.get('claim_id')!r} is {c['claim_type']} but cites no evidence")
        if idx is not None:
            for eid in ids:
                if eid not in idx:
                    bad(f"claim {c.get('claim_id')!r} cites unknown evidence id {eid!r}")
                if c["claim_type"] == DIRECT_MEASUREMENT \
                        and idx[eid]["status"] not in VALUE_BEARING_STATUSES:
                    bad(f"claim {c.get('claim_id')!r} is a DIRECT_MEASUREMENT but cites "
                        f"{eid!r}, whose status is {idx[eid]['status']}")
        if c["claim_type"] not in NUMERIC_BEARING_CLAIM_TYPES and _has_number(c.get("text",
                                                                                    "")):
            bad(f"claim {c.get('claim_id')!r} is {c['claim_type']} but its text contains a "
                f"number - an interpretation carrying a figure reads as a measurement")

    for field, text in _user_visible_strings(rec):
        hit = forbidden_claim_hits(text)
        if hit:
            bad(f"{field} contains the forbidden claim pattern(s) {hit}")
    return rec


def _user_visible_strings(rec: dict) -> List[Tuple[str, str]]:
    out = [("summary", rec.get("summary") or "")]
    for i, c in enumerate(rec.get("claims") or []):
        out.append((f"claims[{i}].text", c.get("text") or ""))
    for i, s in enumerate(rec.get("limitations") or []):
        out.append((f"limitations[{i}]", s if isinstance(s, str) else ""))
    return out


_NUMBER_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?![\w])")


def _has_number(text: str) -> bool:
    return bool(_NUMBER_RE.search(text or ""))


def extract_numbers(text: str) -> List[float]:
    """Every number a reader would see as a figure. Percent signs are handled by caller."""
    return [float(m.group(0)) for m in _NUMBER_RE.finditer(text or "")]


# Phrases that make a sentence a statement about what the ANALYSIS can produce, rather than
# an assertion about a player. Deliberately analysis-level: "cannot be assessed" exempts,
# "was not aggressive" does not, because the second is still a claim about aggression.
UNAVAILABILITY_MARKERS = (
    r"cannot be (?:assessed|evaluated|derived|measured|computed|produced|determined|"
    r"answered|reported|counted|established|validated)",
    r"can(?:not|'t) (?:be )?(?:assess|evaluate|derive|measure|compute|produce|determine|"
    r"answer|report|count|establish|validate)",
    r"(?:is|are|was|were) not (?:available|validated|measured|derivable|supported|possible)",
    r"(?:is|are) unavailable\b", r"\bnot been validated\b", r"\bnot validated\b",
    r"\bno\b[^.]{0,60}\b(?:exists?|is possible|are possible|is available|"
    r"are available|can be)", r"\bdoes not exist\b", r"\bdo not exist\b",
    r"\bnot measured\b", r"\bNOT_MEASURED\b", r"\bUNAVAILABLE\b",
    r"\bNOT_VALIDATED\b", r"\bno validated\b", r"\bwithout validated\b",
    r"\bthis pipeline cannot\b", r"\bnot supported by\b",
)
_UNAVAIL_RE = tuple(re.compile(p, re.I) for p in UNAVAILABILITY_MARKERS)

_SENTENCE = re.compile(r"[^.!?;]+[.!?;]?")


def _states_unavailability(sentence: str) -> bool:
    return any(rx.search(sentence) for rx in _UNAVAIL_RE)


def forbidden_claim_hits(text: str) -> List[str]:
    """
    Forbidden sports terms used AS CLAIMS.

    Checked per sentence. A sentence that also states the analysis cannot produce the thing
    is a refusal, not a claim - otherwise this layer could not say "shot-level performance
    cannot be assessed" without tripping its own guard. An assertion ABOUT a player is never
    exempted, however it is phrased.
    """
    hits = set()
    for m in _SENTENCE.finditer(text or ""):
        sentence = m.group(0)
        if not sentence.strip():
            continue
        if _states_unavailability(sentence):
            continue
        for p, rx in _FORBIDDEN_RE:
            if rx.search(sentence):
                hits.add(p)
    return sorted(hits)


def unsupported_comparison_hits(text: str) -> List[str]:
    """Quality comparisons used as claims. Same sentence-level exemption as above."""
    hits = set()
    for m in _SENTENCE.finditer(text or ""):
        sentence = m.group(0)
        if not sentence.strip() or _states_unavailability(sentence):
            continue
        for p, rx in _UNSUPPORTED_CMP_RE:
            if rx.search(sentence):
                hits.add(p)
    return sorted(hits)


def injection_hits(text: str) -> List[str]:
    return sorted({p for p, rx in _INJECTION_RE if rx.search(text or "")})
