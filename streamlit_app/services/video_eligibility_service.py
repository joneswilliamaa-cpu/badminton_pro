"""
May this video be decoded, hashed, fingerprinted or passed to a model at all?

    check(analysis)            the answer for a stored analysis's video
    check_path(path, use)      the answer for a file
    require(path, use)         the same, raising VideoNotEligible unless it is CLEARED
    processing_status(use)     whether ANY video is cleared, from the records alone: an upload box
                               stays shut while none is, so not one byte arrives
    -> {"state": CLEARED | REFUSED | CHECK_FAILED, "reasons": [...], ...}
    clearance_steps(use)       the owner's checklist for a use, with how many of each record exist
    record_check(sha256, use)  every gate check for one video's digest (scripts/video_clearance.py)

EVERY ROUTE CALLS THIS (tests/test_video_eligibility_routes.py holds the inventory)
    the shared pipeline reader (src/components/video_reader.py), scripts/analyse_video.py, the
    dashboard's upload-and-analyse panels, pipeline_service, the overlay and crop services, the
    frame-geometry and timebase reads, and the annotation apps. A new decode call fails that test
    until it is classified.

WHAT IT IS
    A caller of the project's own rights gate (src/stroke_temporal/data_readiness.validate_candidate),
    intended use "product". It adds no rule, records no right and writes nothing. A rollout switch
    says whether a feature is on; this says whether the video may be used. Both must agree.

THE ORDER, AND WHY IT NEVER READS UNCLEARED BYTES
    1. The content digest comes from the file NAME the upload path gave the video (the first 32 hex
       digits of the sha256 of its bytes, pipeline_service). No digest in the name -> refused.
    2. That digest is looked up in the RECORDS: rights declarations, documentary findings, prior
       use, the owner's candidate list. No record -> refused.
    3. The gate decides from those records alone.
    4. Only when the gate passes are the bytes hashed, and they must be the cleared bytes.
    So nothing about a video that is not cleared is opened, decoded or hashed here.

THE GATE'S INPUT
    Built the way the project's other callers build it: the source family from the records, and from
    the owner's list (config/coach_video_candidates.json, or the file named by
    COACH_VIDEO_CANDIDATES; written by the owner, never here, absent today) the facts no record can
    know: the consent session and the near-duplicate check, and for annotation, training and
    evaluation the partition, the two annotators and the adjudicator, and the annotation contract
    version. The gate checks each person against the permission ledger and the version against
    the contract approvals, so naming them grants nothing. Anything neither supplies stays empty,
    so the gate blocks. The records' source family wins over the owner's list.

FAILING CLOSED
    Any error is CHECK_FAILED, which the router treats as a refusal and never caches.

NO EXCEPTION BY FORMAT, FOLDER OR SWITCH
    A rollout flag cannot open this and no environment variable can. VIDEO_ELIGIBILITY_USE only
    names which use is asked about (`evaluation` for an evaluation run), and the records must clear
    that use. The one way past is `register_synthetic`: a file or folder of GENERATED video named
    in-process by code, never from a record, a file or the environment. Only the synthetic demos and
    tests call it, and the route test scans for any other caller. A folder must be NEW: empty and
    directly inside the temp folder, so the temp folder itself (where other programs, sessions and
    uploads keep real files) can never be named. `register_synthetic_scoped` names a file for one
    block and leaves every other registration as it was.

THE PROCESS'S USE (`set_process_use`)
    An evaluation process asks every question about `evaluation`, not `product`. Only the contact
    evaluation scope (streamlit_app/services/contact_evaluation_scope.py) sets it, in-process, when
    it is activated; the route test scans for any other caller. It changes which use is asked and
    nothing else: the records must clear that use. An explicit `use` argument still wins. Without it,
    `check` asks product exactly as before and never reads the environment.

STORED ANALYSES
    Reading a stored analysis reads records, not video, and is not gated here. Every step back to
    the video is.

THE OWNER'S EVALUATION ATTESTATION (2026-11-03, see ATTESTED_USES below)
    For `evaluation` only, a file the owner attested on the evaluation dashboard
    (evaluation_attestation_service.py writes the log; this module only reads it) is cleared for that
    use unless the records mark its bytes as never usable. Product use is unchanged.
"""
from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import os
import re
import tempfile
from typing import Any, Dict, List, Optional

VERSION = "coach_video_eligibility/1"
USE = "product"
USES = ("storage", "annotation", "training", "evaluation", "product", "local")
# `local` (owner decision, 2026-11-03): the owner's own analysis on this machine, through the local
# analysis dashboard (streamlit_app/dashboard/local_app.py). The project's gate has no such use, so
# it is judged as product for the records (a video the records clear for product is cleared for
# local analysis) and for what can never be used; otherwise it needs the owner's statement for that
# file. It never makes a video product-cleared.
GATE_USE = {"local": "product"}
ENV_USE = "VIDEO_ELIGIBILITY_USE"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CANDIDATES_PATH = os.path.join(ROOT, "config", "coach_video_candidates.json")
ENV = "COACH_VIDEO_CANDIDATES"

CLEARED = "CLEARED"
REFUSED = "REFUSED"
CHECK_FAILED = "CHECK_FAILED"
OPEN = "OPEN"
BLOCKED = "BLOCKED"

R_NO_DIGEST = "NO_CONTENT_DIGEST_ON_RECORD"
R_NO_RECORD = "NO_RIGHTS_RECORD_FOR_THIS_VIDEO"
R_AMBIGUOUS = "DIGEST_MATCHES_MORE_THAN_ONE_RECORD"
R_NOT_THE_BYTES = "NOT_THE_CLEARED_BYTES"
R_ERROR = "RIGHTS_CHECK_ERROR"
R_NO_CLEARED = "NO_VIDEO_IS_CLEARED_FOR_THIS_USE"
R_UNKNOWN_USE = "UNKNOWN_USE"

# OWNER ATTESTATION FOR EVALUATION (owner decision, 2026-11-03). On the evaluation dashboard the
# person running the project may state, per video, that they are authorised to analyse it. The
# statement is written by them, through the dashboard (evaluation_attestation_service), to this log,
# bound to the sha256 of the file's bytes. It stands in for the five rights records for the
# `evaluation` use of THAT file only:
#   - it is honoured by check_path / check (the dashboard and the analysis script), never by
#     records_clear or processing_status, so formal evaluations and every count stay records-only;
#   - product, training and annotation uses ignore it;
#   - bytes the records mark as never usable (research-only or broadcast source, LICENSE_BLOCKED,
#     a consumed final test) are refused whatever is attested.
ATTESTED_USES = ("evaluation", "local")
ATTESTATIONS_PATH = os.path.join(ROOT, "outputs", "contact_stroke", "evaluation_scope",
                                 "owner_attestations.jsonl")
ATTESTATION_VERSION = "evaluation_owner_attestation/1"
ATTESTATION_STATEMENT = ("I am authorised to analyse this video for evaluation: I hold the rights "
                         "to it, or its rights holder and every identifiable player in it have "
                         "agreed to this analysis.")
# one statement per use: a statement made for one use never authorises another
ATTESTATION_STATEMENTS = {
    "evaluation": ATTESTATION_STATEMENT,
    "local": ("I am authorised to analyse this video locally on this machine: I hold the rights "
              "to it, or its rights holder and every identifiable player in it have agreed to "
              "this analysis. This does not clear it for product or coach use.")}


def attestation_statement(use: Optional[str] = None) -> Optional[str]:
    return ATTESTATION_STATEMENTS.get(use or _PROCESS_USE or os.environ.get(ENV_USE) or USE)
NEVER_CHECKS = ("license_scope", "documentary_finding", "prior_use")
BASIS_RECORDS, BASIS_ATTESTATION = "RIGHTS_RECORDS", "OWNER_ATTESTATION"

# VIDEO ANALYSIS POLICY (owner decision, 2026-11-03; config/video_analysis_policy.json). The five
# records above are this project's own governance, written for training data. With the policy
# UNRESTRICTED, ANALYSIS (upload, local path, the pipeline, results, renders) needs none of them, for
# the coach dashboard (product), local and evaluation analysis alike. What the records say about a
# video is kept as a NOTICE on the answer, and `product_cleared` still comes from the records, so
# nothing is reported as cleared for deployment. Annotation, training and the formal evaluations
# (records_clear) keep their records gate. A missing or unreadable policy file means RECORDS.
POLICY_PATH = os.path.join(ROOT, "config", "video_analysis_policy.json")
POLICY_VERSION = "video_analysis_policy/1"
POLICY_RECORDS, POLICY_UNRESTRICTED = "RECORDS", "UNRESTRICTED"
ANALYSIS_USES = ("product", "local", "evaluation")
BASIS_POLICY = "ANALYSIS_POLICY_UNRESTRICTED"
R_NO_FILE = "NO_FILE_AT_THAT_PATH"
# the restriction each never-usable finding actually carries, shown with the analysis
NOTICES = {
    "license_scope": ("Research-dataset footage: its licence permits research and non-commercial "
                      "use only. Analyse it for research; do not use it, or renders of it, in a "
                      "commercial product or redistribute it."),
    "documentary_finding": ("Broadcast footage owned by a third party (e.g. BWF TV): no licence "
                            "has been granted to this project. Private analysis of a lawfully "
                            "obtained copy may be permitted where you are; redistributing it or "
                            "its annotated render, or commercial use, is not."),
    "prior_use": ("This footage was already used as a project test set. Analysing it is fine; "
                  "it can no longer serve as independent evaluation evidence."),
}
_POLICY_OVERRIDE: Optional[str] = None


def analysis_policy() -> str:
    """UNRESTRICTED or RECORDS. Fails closed to RECORDS on a missing or malformed file."""
    if _POLICY_OVERRIDE in (POLICY_RECORDS, POLICY_UNRESTRICTED):
        return _POLICY_OVERRIDE
    try:
        with open(POLICY_PATH, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return POLICY_RECORDS
    if isinstance(doc, dict) and doc.get("schema") == POLICY_VERSION and \
            doc.get("analysis") == POLICY_UNRESTRICTED:
        return POLICY_UNRESTRICTED
    return POLICY_RECORDS


def override_policy_for_tests(policy: Optional[str]) -> None:
    """Tests that exercise the records gate pin RECORDS; None reads the file again."""
    global _POLICY_OVERRIDE
    _POLICY_OVERRIDE = policy


def _unrestricted(path: Optional[str], use: str, paths, candidates_path) -> Dict[str, Any]:
    """The answer under the UNRESTRICTED policy: any existing file may be analysed. The records are
    still read, for the notices and for whether product deployment is cleared."""
    if not isinstance(path, str) or not os.path.isfile(path):
        return _answer(REFUSED, [R_NO_FILE], use=use)
    from src.stroke_temporal import data_readiness as DR
    ctx = DR.load_context(paths)
    registry = DR._load({**DR.PATHS, **(paths or {})}["registry"]) or {}
    owner = _owner_rows(candidates_path)
    digest = _digest_of_path(path)
    declared = _declared_at(path, ctx["rights"]) if digest is None else []
    known = (set(ctx["rights"]) | set(ctx["findings"]) | set(ctx["prior_use"])
             | {str(r.get("content_sha256") or "").lower() for r in owner})
    key = digest or (declared[0] if len(declared) == 1 else None)
    if key is None:
        # no digest in the name: analysis may read the file, so its bytes identify it (a renamed
        # copy of a research or broadcast video still carries its notice)
        st = os.stat(path)
        key = _bytes_sha(path, st.st_mtime_ns, st.st_size)
    matches = sorted(s for s in known if key and s.startswith(key))
    sha = matches[0] if len(matches) == 1 else None
    notices, product_cleared = [], False
    if sha:
        gate = _gate(sha, path, use, ctx, registry, owner, DR)
        if gate is not None:
            failing = {k["check"] for k in gate["checks"] if k["status"] == DR.FAIL}
            notices = [NOTICES[c] for c in NEVER_CHECKS if c in failing]
        prod = _gate(sha, path, "product", ctx, registry, owner, DR)
        product_cleared = bool(prod and prod["verdict"] == DR.PASS)
    return {**_answer(CLEARED, [], sha, None, use), "basis": BASIS_POLICY,
            "licence_notices": notices, "product_cleared": product_cleared,
            "note": "analysis allowed by the owner's video analysis policy; not a rights clearance"}


_DIGEST = re.compile(r"^([0-9a-f]{32,64})$")
_SYNTHETIC_FILES: set = set()
_SYNTHETIC_DIRS: set = set()
_PROCESS_USE: Optional[str] = None


class VideoNotEligible(PermissionError):
    """Nothing may read this video. `answer` says why; no byte of it was read to find out."""

    def __init__(self, answer: Dict[str, Any]):
        self.answer = answer
        super().__init__("VIDEO_NOT_ELIGIBLE: %s" % ", ".join(answer.get("reasons") or []))


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def register_synthetic(path: str) -> None:
    """Name one GENERATED video in this process. Never for footage; see the docstring."""
    _SYNTHETIC_FILES.add(_norm(path))


def register_synthetic_dir(folder: str) -> None:
    """Name a folder this process writes GENERATED clips into: a NEW one, as tempfile.mkdtemp()
    makes it. A folder that is not directly inside the temp folder, or that already holds anything,
    could hold footage, so it is refused."""
    p = _norm(folder)
    if os.path.dirname(p) != _norm(tempfile.gettempdir()):
        raise ValueError("a folder of generated clips must be made directly inside the temp folder")
    if not os.path.isdir(p) or os.listdir(p):
        raise ValueError("a folder of generated clips must be new and empty when it is named")
    _SYNTHETIC_DIRS.add(p)


def unregister_synthetic(path: str) -> None:
    """Forget one named file or folder; every other registration stays."""
    _SYNTHETIC_FILES.discard(_norm(path))
    _SYNTHETIC_DIRS.discard(_norm(path))


@contextlib.contextmanager
def register_synthetic_scoped(path: str):
    """Name one GENERATED file for the length of a block, leaving every other registration as it
    was (clear_synthetic would also forget other modules' clips in a shared test process)."""
    key = _norm(path)
    added = key not in _SYNTHETIC_FILES
    _SYNTHETIC_FILES.add(key)
    try:
        yield path
    finally:
        if added:
            _SYNTHETIC_FILES.discard(key)


def clear_synthetic() -> None:
    _SYNTHETIC_FILES.clear()
    _SYNTHETIC_DIRS.clear()


def set_process_use(use: Optional[str]) -> None:
    """The use this process asks about when a caller names none (see the docstring); None restores
    product. Only a known use other than product may be named."""
    global _PROCESS_USE
    if use is not None and (use not in USES or use == USE):
        raise ValueError("a process use must be one of %s other than %s" % (list(USES), USE))
    _PROCESS_USE = use


def process_use() -> Optional[str]:
    return _PROCESS_USE


def _is_synthetic(path: Optional[str]) -> bool:
    if not isinstance(path, str) or not path:
        return False
    p = _norm(path)
    return p in _SYNTHETIC_FILES or any(p.startswith(d.rstrip(os.sep) + os.sep)
                                        for d in _SYNTHETIC_DIRS)


def digest_of(analysis: Optional[dict]) -> Optional[str]:
    """The sha256 prefix in the video's file name, or None. The path is read, never returned."""
    path = (analysis or {}).get("video")
    if not isinstance(path, str) or not path:
        return None
    stem = os.path.splitext(os.path.basename(path))[0].lower()
    m = _DIGEST.match(stem)
    return m.group(1) if m else None


def _owner_rows(path: Optional[str]) -> List[Dict[str, Any]]:
    chosen = path or os.environ.get(ENV) or CANDIDATES_PATH
    if not os.path.isfile(chosen):
        return []
    with open(chosen, encoding="utf-8-sig") as fh:
        doc = json.load(fh)
    rows = doc.get("candidates") if isinstance(doc, dict) else None
    return [r for r in rows or [] if isinstance(r, dict)]


def attestation_path(paths: Optional[Dict[str, str]] = None) -> str:
    return (paths or {}).get("evaluation_attestations") or ATTESTATIONS_PATH


def attestation_rows(paths: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """The owner's evaluation attestations that are well formed. Reads only."""
    chosen = attestation_path(paths)
    if not os.path.isfile(chosen):
        return []
    rows = []
    with open(chosen, encoding="utf-8") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if (isinstance(r, dict) and r.get("version") == ATTESTATION_VERSION
                    and r.get("use") in ATTESTED_USES
                    and _SHA256.match(str(r.get("content_sha256") or ""))
                    and str(r.get("attested_by") or "").strip()
                    and r.get("statement") == ATTESTATION_STATEMENTS.get(r.get("use"))):
                rows.append(r)
    return rows


def attestation_allowed(use: Optional[str] = None) -> bool:
    """May uploads for this process's use be authorised by the owner's per-video attestation?"""
    return (use or _PROCESS_USE or os.environ.get(ENV_USE) or USE) in ATTESTED_USES


def never_clearable(sha256: str, path: Optional[str], use: str,
                    paths: Optional[Dict[str, str]] = None,
                    candidates_path: Optional[str] = None) -> List[str]:
    """The reasons no record or attestation can clear these bytes for this use (research-only or
    broadcast source, a licence block, a consumed final test). Empty when none applies."""
    from src.stroke_temporal import data_readiness as DR
    ctx = DR.load_context(paths)
    registry = DR._load({**DR.PATHS, **(paths or {})}["registry"]) or {}
    gate = _gate(str(sha256).lower(), path, use, ctx, registry, _owner_rows(candidates_path), DR)
    if gate is None:
        return [R_AMBIGUOUS]
    return [k.get("reason") or k["check"] for k in gate["checks"]
            if k["status"] == DR.FAIL and k["check"] in NEVER_CHECKS]


def _source_facts(sha: str, path: Optional[str], ctx: Dict[str, Any], registry: Dict[str, Any]
                  ) -> Dict[str, Any]:
    """The source family the project's records give these bytes."""
    prior = ctx["prior_use"].get(sha)
    if prior is not None:
        return {"source": ((prior or {}).get("sources") or ["UNKNOWN"])[0],
                "dataset": "registered_project_video", "known": True}
    for v in registry.get("videos") or []:
        if str(((v.get("file") or {}).get("sha256")) or "").lower() == sha:
            src = "BWF_TV" if "BWF" in str(v.get("source") or "").upper() \
                else "EXTERNAL_UNVERIFIED"
            return {"source": src, "dataset": "external_validation_candidate", "known": True}
    uploads = os.path.normcase(os.path.abspath(os.path.join(ROOT, "outputs", "uploads")))
    if path and os.path.normcase(os.path.abspath(path)).startswith(uploads + os.sep):
        return {"source": "OPERATOR_UPLOAD", "dataset": "operator_upload", "known": True}
    return {"source": "UNREGISTERED_LOCAL_FILE", "dataset": "unregistered_local_file",
            "known": False}


@functools.lru_cache(maxsize=8)
def _bytes_sha(path: str, mtime_ns: int, size: int) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def _answer(state: str, reasons: List[str], sha: Optional[str] = None,
            gate: Optional[Dict[str, Any]] = None, use: str = USE) -> Dict[str, Any]:
    return {"version": VERSION, "use": use, "state": state, "reasons": sorted(set(reasons)),
            "sha256_prefix": sha[:12] if sha else None,
            "gate_verdict": (gate or {}).get("verdict"),
            "note": "decided by the project's rights records; a track-free summary, no path"}


def _digest_of_path(path: Optional[str]) -> Optional[str]:
    return digest_of({"video": path})


def check(analysis: Optional[dict], paths: Optional[Dict[str, str]] = None,
          candidates_path: Optional[str] = None, use: Optional[str] = None) -> Dict[str, Any]:
    """The eligibility answer for one analysis's video. Never raises. The use asked is `use`, else
    the process's use, else product; never the environment."""
    return check_path((analysis or {}).get("video"), use or _PROCESS_USE or USE, paths,
                      candidates_path)


def check_path(path: Optional[str], use: Optional[str] = None,
               paths: Optional[Dict[str, str]] = None,
               candidates_path: Optional[str] = None) -> Dict[str, Any]:
    """The eligibility answer for one file. Never raises, and reads no byte of it unless the
    records clear it."""
    chosen = use or _PROCESS_USE or os.environ.get(ENV_USE) or USE
    if chosen not in USES:
        return _answer(CHECK_FAILED, ["%s:%s" % (R_UNKNOWN_USE, chosen)], use=USE)
    try:
        if _is_synthetic(path):
            return {**_answer(CLEARED, [], use=chosen), "synthetic": True,
                    "note": "generated video named in-process; no rights record is involved"}
        if chosen in ANALYSIS_USES and analysis_policy() == POLICY_UNRESTRICTED:
            return _unrestricted(path, chosen, paths, candidates_path)
        return _check(path, chosen, paths, candidates_path)
    except Exception as exc:                                              # noqa: BLE001
        return _answer(CHECK_FAILED, ["%s:%s" % (R_ERROR, type(exc).__name__)], use=chosen)


def require(path: Optional[str], use: Optional[str] = None) -> Dict[str, Any]:
    """Raise VideoNotEligible unless the video is CLEARED. Call it before touching the file."""
    answer = check_path(path, use)
    if answer["state"] != CLEARED:
        raise VideoNotEligible(answer)
    return answer


def _declared_at(path: str, rights: Dict[str, Any]) -> List[str]:
    """The sha256s whose rights declaration names this exact path: identity without hashing."""
    want = _norm(path)
    out = []
    for sha, decls in rights.items():
        for d in decls or []:
            where = d.get("video_path") if isinstance(d, dict) else None
            if isinstance(where, str) and where and _norm(where) == want:
                out.append(sha)
    return out


def _check(video: Optional[str], use: str, paths, candidates_path) -> Dict[str, Any]:
    if not isinstance(video, str) or not video:
        return _answer(REFUSED, [R_NO_DIGEST], use=use)
    from src.stroke_temporal import data_readiness as DR
    ctx = DR.load_context(paths)
    record_paths = {**DR.PATHS, **(paths or {})}
    registry = DR._load(record_paths["registry"]) or {}
    owner = _owner_rows(candidates_path)
    attested = [r for r in attestation_rows(paths) if r["use"] == use] \
        if use in ATTESTED_USES else []
    digest = _digest_of_path(video)
    if digest is None:
        declared = _declared_at(video, ctx["rights"]) or sorted(
            {r["content_sha256"] for r in attested
             if isinstance(r.get("path"), str) and _norm(r["path"]) == _norm(video)})
        if not declared:
            return _answer(REFUSED, [R_NO_DIGEST], use=use)
        if len(set(declared)) > 1:
            return _answer(REFUSED, [R_AMBIGUOUS], use=use)
        digest = declared[0]
    known = (set(ctx["rights"]) | set(ctx["findings"]) | set(ctx["prior_use"])
             | {str(r.get("content_sha256") or "").lower() for r in owner}
             | {r["content_sha256"] for r in attested})
    matches = sorted(s for s in known if s and s.startswith(digest))
    if not matches:
        return _answer(REFUSED, [R_NO_RECORD], use=use)
    if len(matches) > 1:
        return _answer(REFUSED, [R_AMBIGUOUS], use=use)
    sha = matches[0]
    gate = _gate(sha, video, use, ctx, registry, owner, DR)
    if gate is None:
        return _answer(REFUSED, [R_AMBIGUOUS], sha, use=use)
    basis = BASIS_RECORDS
    if gate["verdict"] != DR.PASS:
        reasons = [k.get("reason") or k["check"] for k in gate["checks"]
                   if k["status"] in (DR.BLOCKED, DR.FAIL)]
        never = [k.get("reason") or k["check"] for k in gate["checks"]
                 if k["status"] == DR.FAIL and k["check"] in NEVER_CHECKS]
        if not any(r["content_sha256"] == sha for r in attested):
            return _answer(REFUSED, reasons or [gate["verdict"]], sha, gate, use)
        if never:
            return _answer(REFUSED, never, sha, gate, use)
        basis = BASIS_ATTESTATION
    # cleared by the records or the owner's attestation: only now are the bytes read, and they
    # must be the cleared bytes
    if not os.path.isfile(video):
        return _answer(REFUSED, [R_NOT_THE_BYTES], sha, gate, use)
    st = os.stat(video)
    if _bytes_sha(video, st.st_mtime_ns, st.st_size) != sha:
        return _answer(REFUSED, [R_NOT_THE_BYTES], sha, gate, use)
    return {**_answer(CLEARED, [], sha, gate, use), "basis": basis}


def _gate(sha: str, video: Optional[str], use: str, ctx, registry, owner, DR
          ) -> Optional[Dict[str, Any]]:
    """The project's gate for these bytes and this use; None when the owner's list is ambiguous."""
    facts = _source_facts(sha, video, ctx, registry)
    cand: Dict[str, Any] = {"candidate_id": "coach_" + sha[:10], "content_sha256": sha,
                            "source": facts["source"], "dataset": facts["dataset"],
                            "group": "grp_" + sha[:10],
                            "intended_uses": [GATE_USE.get(use, use)]}
    rows = [r for r in owner if str(r.get("content_sha256") or "").lower() == sha]
    if len(rows) > 1:
        return None
    if rows:
        # `reviewers` and `annotation_contract_version` are what the gate checks against the
        # permission ledger and the contract approvals for annotation, training and evaluation;
        # without them those uses could never clear, whatever was recorded
        for k in ("session_id", "near_duplicate_check", "group", "partition", "reviewers",
                  "annotation_contract_version"):
            if rows[0].get(k) not in (None, "", [], {}):
                cand[k] = rows[0][k]
        if not facts["known"]:
            for k in ("source", "dataset"):
                if rows[0].get(k):
                    cand[k] = rows[0][k]
    return DR.validate_candidate(cand, ctx)


def records_clear(sha256: str, use: str, paths: Optional[Dict[str, str]] = None,
                  candidates_path: Optional[str] = None) -> bool:
    """Do the records clear these bytes for this use? Reads no video; False on any error."""
    try:
        from src.stroke_temporal import data_readiness as DR
        ctx = DR.load_context(paths)
        registry = DR._load({**DR.PATHS, **(paths or {})}["registry"]) or {}
        gate = _gate(str(sha256).lower(), None, use, ctx, registry,
                     _owner_rows(candidates_path), DR)
        return bool(gate and gate["verdict"] == DR.PASS)
    except Exception:                                                     # noqa: BLE001
        return False


def without_uncleared_media(analysis: Optional[dict]) -> Optional[dict]:
    """The analysis a page may play from: a render of a video the records do not clear is left
    out, so the page says no video is available. The records it reads are untouched."""
    if not isinstance(analysis, dict) or not analysis.get("annotated_video"):
        return analysis
    if check(analysis)["state"] == CLEARED:
        return analysis
    return {**analysis, "annotated_video": None}


def without_video(analysis: Optional[dict]) -> Optional[dict]:
    """The analysis with its file withheld, for a chain that may read only the records."""
    if not isinstance(analysis, dict):
        return analysis
    return {**analysis, "video": None, "annotated_video": None}


def processing_status(use: Optional[str] = None, paths: Optional[Dict[str, str]] = None,
                      candidates_path: Optional[str] = None) -> Dict[str, Any]:
    """Is any video cleared for this use? From the records alone: no file is named or read."""
    chosen = use or _PROCESS_USE or os.environ.get(ENV_USE) or USE
    if chosen in ANALYSIS_USES and analysis_policy() == POLICY_UNRESTRICTED:
        # analysis needs no record: the box is open. `cleared` stays the records' count
        open_ = {"version": VERSION, "use": chosen, "state": OPEN, "reasons": [],
                 "basis": BASIS_POLICY}
        records = _records_status(chosen, paths, candidates_path)
        return {**open_, "cleared": records.get("cleared", 0)}
    return _records_status(chosen, paths, candidates_path)


def _records_status(chosen: str, paths, candidates_path) -> Dict[str, Any]:
    base = {"version": VERSION, "use": chosen, "state": BLOCKED, "cleared": 0, "reasons": []}
    try:
        from src.stroke_temporal import data_readiness as DR
        ctx = DR.load_context(paths)
        registry = DR._load({**DR.PATHS, **(paths or {})}["registry"]) or {}
        owner = _owner_rows(candidates_path)
        shas = set(ctx["rights"]) | {str(r.get("content_sha256") or "").lower() for r in owner}
        shas.discard("")
        cleared = 0
        for sha in sorted(shas):
            gate = _gate(sha, None, chosen, ctx, registry, owner, DR)
            cleared += bool(gate and gate["verdict"] == DR.PASS)
    except Exception as exc:                                              # noqa: BLE001
        return {**base, "reasons": ["%s:%s" % (R_ERROR, type(exc).__name__)]}
    if not cleared:
        return {**base, "reasons": [R_NO_CLEARED]}
    return {**base, "state": OPEN, "cleared": cleared}


def blocked_text(status: Dict[str, Any]) -> str:
    """The sentence an operator sees when nothing can be analysed, and what opens it."""
    use = status.get("use") or USE
    people = ("; for %s use also two annotators, an adjudicator and the approved annotation "
              "contract" % use) if use in PEOPLE_USES else ""
    return ("New analyses are blocked: no video is cleared for %s use (%s). A video is cleared only "
            "when the project's records hold its rights declaration, a consent declaration for its "
            "recording session, the owner's candidate entry, and a review decision by a registered "
            "rights reviewer%s. Stored analyses can still be opened."
            % (use, ", ".join(status.get("reasons") or []), people))


GOVERNANCE_CLI = "python -X utf8 scripts/stroke_annotation_governance.py"
NEVER_CLEARED = ("Broadcast recordings (BWF TV) and the research datasets (BFMD, High Serve and the "
                 "other research-only sources) cannot be cleared for training, evaluation or "
                 "product use, whatever else is recorded.")


PEOPLE_USES = ("annotation", "training", "evaluation")


def _flags(names: List[str]) -> str:
    return "".join(", %s: true" % n for n in names)


def _grant(permission: str, who: str = "ID") -> str:
    return ("%s grant --reviewer %s --permission %s --authorised-by PROJECT_OWNER "
            "--reference REF --confirm" % (GOVERNANCE_CLI, who, permission))


def _steps(chosen: str, need: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    """The records one video needs for this use, worded with the permission flags the gate checks
    for that use (data_readiness._use_rights)."""
    people = chosen in PEOPLE_USES
    steps = [
        {"step": "Rights declaration", "record": "config/footage_rights_declaration.json",
         "who": "the person who obtained the footage",
         "what": ("the exact file and the sha256 of its bytes, an accepted rights basis with its "
                  "evidence, player_consent_obtained: true%s" % _flags(need["rights"])),
         "how": "written by that person; this page never writes it"},
        {"step": "Consent declaration", "record": "config/first_party_recording_consent.json",
         "who": "the person who ran the recording and holds the signed consent forms",
         "what": ("one recording session: every player named, each with a signed consent "
                  "document (a guardian for a minor), participant_consent: true%s, status "
                  "COMPLETE" % _flags(need["consent"])),
         "how": "written by that person; this page never writes it"},
        {"step": "Candidate entry", "record": "config/coach_video_candidates.json",
         "who": "the project owner",
         "what": ("the video's sha256, the consent session it was recorded in, and a recorded "
                  "near-duplicate check with no match"
                  + ("; for %s use also its partition (TRAIN, DEV or HELDOUT), the two "
                     "annotators and the adjudicator, and the approved annotation contract "
                     "version" % chosen if people else "")),
         "how": "written by the project owner; this page never writes it"},
        {"step": "Rights reviewer", "record": "config/stroke_permission_ledger.jsonl",
         "who": "the project owner grants it to a registered, active reviewer",
         "what": "a person holding DATASET_RIGHTS_REVIEW, the only permission that records a "
                 "rights decision",
         "how": _grant("DATASET_RIGHTS_REVIEW")},
        {"step": "Review decision", "record": "config/footage_rights_review_ledger.jsonl",
         "who": "a reviewer holding DATASET_RIGHTS_REVIEW",
         "what": ("RIGHTS_CLEARED for these bytes, naming %s use, made on the current rights "
                  "declaration" % chosen),
         "how": ("%s rights-decision --sha256 HEX --decision RIGHTS_CLEARED --reviewer ID "
                 "--evidence REF --uses %s --declaration-sha256 HEX --confirm"
                 % (GOVERNANCE_CLI, chosen))},
    ]
    if people:
        steps += [
            {"step": "Annotators", "record": "config/stroke_permission_ledger.jsonl",
             "who": "the project owner grants it to two different registered, active reviewers",
             "what": ("one person holding STROKE_ANNOTATE_PASS_1 and a different person holding "
                      "STROKE_ANNOTATE_PASS_2, both named in the candidate entry"),
             "how": "\n".join((_grant("STROKE_ANNOTATE_PASS_1", "ID1"),
                               _grant("STROKE_ANNOTATE_PASS_2", "ID2")))},
            {"step": "Adjudicator", "record": "config/stroke_permission_ledger.jsonl",
             "who": "the project owner grants it to a third registered, active reviewer",
             "what": ("a person holding STROKE_ADJUDICATE who is neither annotator, named in the "
                      "candidate entry"),
             "how": _grant("STROKE_ADJUDICATE", "ID3")},
            {"step": "Annotation contract approval",
             "record": "config/stroke_annotation_contract.approvals.jsonl",
             "who": ("a registered reviewer with the APPROVING_AUTHORITY role who labels nothing, "
                     "granted STROKE_CONTRACT_APPROVE by the project owner"),
             "what": ("the current annotation contract (config/stroke_annotation_contract."
                      "proposed.json) approved, its version named in the candidate entry"),
             "how": "\n".join((_grant("STROKE_CONTRACT_APPROVE", "APPROVER"),
                               "%s approve-contract --approver APPROVER --reference REF "
                               "--confirm" % GOVERNANCE_CLI))},
        ]
    return steps


def clearance_steps(use: Optional[str] = None, paths: Optional[Dict[str, str]] = None,
                    candidates_path: Optional[str] = None) -> Dict[str, Any]:
    """The records that clear a video for a use, and how many of each exist now: what the person
    running the project needs to see while the upload box is shut. From the records alone: no
    video is named or read, and nothing is written. The counts are what the gate itself would
    find; a record that is present still has to be complete and agree with the others.
    Product and storage need five records; annotation, training and evaluation also need the
    annotators, the adjudicator and the approved annotation contract.

    -> {"use", "cleared", "steps": [{"step", "record", "who", "what", "present", "how"}], ...}
       `present` is None when the records could not be read (fail closed: nothing is claimed)."""
    chosen = use or _PROCESS_USE or os.environ.get(ENV_USE) or USE
    chosen = GATE_USE.get(chosen, chosen)            # local: the records route is product's
    try:
        from src.stroke_temporal import data_readiness as DR
        need = DR._use_rights([chosen])
    except Exception:                                                     # noqa: BLE001
        need = {"rights": [], "consent": []}
    steps = _steps(chosen, need)
    out = {"version": VERSION, "use": chosen, "cleared": None, "steps": steps,
           "never_cleared": NEVER_CLEARED,
           "opens": ("The upload box opens by itself once one video is cleared for %s use: no "
                     "switch and no restart." % chosen)}
    if chosen not in USES:
        out["error"] = "%s:%s" % (R_UNKNOWN_USE, chosen)
        for s in steps:
            s["present"] = None
        return out
    try:
        from src.stroke_temporal import data_readiness as DR
        from src.stroke_temporal import governance as GV
        from src.stroke_temporal import rights_review as RR
        ctx = DR.load_context(paths)
        owner = _owner_rows(candidates_path)
        reviews = ctx["reviews"]
        decided = 0
        for sha in sorted({str(e.get("content_sha256") or "") for e in reviews.log.entries()}):
            decls = ctx["rights"].get(sha) or []
            now = reviews.current(sha, RR.declaration_sha(decls[0]) if len(decls) == 1 else None)
            decided += (now.get("state") == "DECIDED" and now.get("decision") == "RIGHTS_CLEARED"
                        and chosen in (now.get("permitted_uses") or []))
        gov = ctx["gov"]
        counts = (sum(len(v) for v in ctx["rights"].values()), len(ctx["consent"]), len(owner),
                  len(gov.holders(GV.RIGHTS_REVIEW)), decided,
                  len(set(gov.holders(GV.PASS_1)) | set(gov.holders(GV.PASS_2))),
                  len(gov.holders(GV.ADJUDICATE)),
                  int((ctx.get("contract_approval") or {}).get("status") == "APPROVED"))
        status = processing_status(chosen, paths, candidates_path)
    except Exception as exc:                                              # noqa: BLE001
        out["error"] = "%s:%s" % (R_ERROR, type(exc).__name__)
        for s in steps:
            s["present"] = None
        return out
    for s, n in zip(steps, counts):
        s["present"] = n
    out["cleared"] = status.get("cleared") if status.get("state") == OPEN else 0
    return out


_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def record_check(sha256: str, use: Optional[str] = None, paths: Optional[Dict[str, str]] = None,
                 candidates_path: Optional[str] = None) -> Dict[str, Any]:
    """Where one video stands, from the records alone: every check of the project's gate for
    these bytes and this use, as the upload box counts it, and the digest of the video's current
    rights declaration (the value a RIGHTS_CLEARED decision must name). It takes the sha256 the
    owner computed and is never given a file, so no byte of any video is read. Writes nothing;
    any error claims nothing.

    -> {"use", "sha256", "verdict": PASS | BLOCKED | FAIL | None, "checks": [...],
        "declaration_sha256", "candidate_entries", "cleared_by_records"[, "error"]}"""
    chosen = use or _PROCESS_USE or os.environ.get(ENV_USE) or USE
    sha = str(sha256 or "").strip().lower()
    out: Dict[str, Any] = {"version": VERSION, "use": chosen, "sha256": sha or None,
                           "verdict": None, "checks": [], "declaration_sha256": None,
                           "candidate_entries": None, "cleared_by_records": False}
    if chosen not in USES:
        return {**out, "error": "%s:%s" % (R_UNKNOWN_USE, chosen)}
    if not _SHA256.match(sha):
        return {**out, "error": "NOT_A_SHA256"}
    try:
        from src.stroke_temporal import data_readiness as DR
        from src.stroke_temporal import rights_review as RR
        ctx = DR.load_context(paths)
        registry = DR._load({**DR.PATHS, **(paths or {})}["registry"]) or {}
        owner = _owner_rows(candidates_path)
        gate = _gate(sha, None, chosen, ctx, registry, owner, DR)
        decls = ctx["rights"].get(sha) or []
        declaration = RR.declaration_sha(decls[0]) if len(decls) == 1 else None
    except Exception as exc:                                              # noqa: BLE001
        return {**out, "error": "%s:%s" % (R_ERROR, type(exc).__name__)}
    out["candidate_entries"] = sum(1 for r in owner
                                   if str(r.get("content_sha256") or "").lower() == sha)
    if gate is None:
        return {**out, "error": R_AMBIGUOUS}
    out.update(verdict=gate["verdict"], declaration_sha256=declaration,
               checks=[{"check": k["check"], "status": k["status"], "reason": k.get("reason")}
                       for k in gate["checks"]],
               cleared_by_records=gate["verdict"] == DR.PASS)
    return out


def key(answer: Dict[str, Any]) -> Dict[str, Any]:
    """The parts of an answer a cached result depends on: a rights change must miss the cache."""
    return {"version": answer.get("version"), "state": answer.get("state"),
            "reasons": list(answer.get("reasons") or []),
            "sha256_prefix": answer.get("sha256_prefix")}
