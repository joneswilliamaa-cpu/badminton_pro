"""
Which analysis the Contact & Stroke page runs: the legacy one by default, the flagged entry point
(`src/contact_events/flagged_analysis.py`) only when explicitly routed there.

    config/contact_dashboard_integration.json     (or the file named by CONTACT_DASHBOARD_INTEGRATION)
    {"schema": "contact_dashboard_integration/1", "route": "legacy"}

THE BRANCH (`decide`)
    route = "legacy" unless ALL of these hold, in this order:
      1. the integration file is valid and says "flagged_analysis"
      2. the experimental flags file (config/contact_production_flags.json) is valid
         - a malformed one is a configuration error, and an error routes to legacy
      3. the flags file's schema is the one this router was built against
    The five experimental flags are a separate decision, made inside the flagged entry point; with
    all five at their defaults that entry point returns the legacy analysis itself.

WHY THIS IS A SERVICE AND NOT IN THE VIEW
    The view is presentation only, and its tests reject backend imports in its source. The view
    asks `decide()` which cached function to call; everything else lives here.

CACHE IDENTITY (`config_key`)
    The flagged route is cached by a SEPARATE function in the view, so a legacy result and an
    experimental one can never be served for each other. Its hashed key covers: the route, the
    video (session id and the dashboard's content key), every flag value and the flags
    fingerprint, the court-policy id and its rule / plan / geometry versions, the service, model,
    checkpoint and feature-contract versions, and a digest of the display labels. The key is a
    sha256: no path and no name can appear in it. A result whose experimental part FAILED is
    raised past the cache (`Uncacheable`), never stored.

FRAME SIZE (`decoded_frame_geometry`)
    The per-shot court's area test needs the real frame size. It is read from the first DECODED
    frame of the analysis's video - the same decoder family the pipeline used - and cross-checked
    against the detections' coordinates downstream. A missing or undecodable video is an explicit
    UNAVAILABLE, and the plan then gives every shot COURT_UNAVAILABLE.

SIDE-FIRST ATTRIBUTION AND LANDING (`src/contact_events/trajectory_layers.py`)
    Attached on the flagged route only, after identity, when their own switch
    (config/contact_trajectory_layers.json, absent = off) enables one AND the project's rights
    records clear this video for product use (video_eligibility_service). The rights check comes
    first: a refused video is not decoded and the layers do not run; their keys say so, with the
    reasons. They add their own keys and nothing else. With a cleared video the frame size is decoded
    for them even when the five flags are at their defaults. The switch, the layers' versions and
    the rights answer are part of the cache key; a failed layer or a failed rights check makes the
    result uncacheable, like the other experimental parts.

AN EVALUATION SCOPE (`install_scope`)
    The contact evaluation scope (contact_evaluation_scope.py, activated only by its own entry
    point and command) routes ITS process here in memory, with status EVALUATION_SCOPE; the
    integration file is not read or written for it, so `load()` - what the rollout gate reads -
    still says legacy. Everything below then applies unchanged: the flags file is still validated,
    and the rights check comes first, asked about evaluation use in that process.

COURT / IDENTITY CONSISTENCY (`court_identity_consistency`)
    contact_identity_service (identity, unchanged) matches contacts to tracks through the LEGACY
    first-valid court. When the contacts or the attribution used another court, the result says
    so - it is never presented as aligned.

Nothing here runs on the legacy route except reading the integration file.
"""
from __future__ import annotations

import functools
import hashlib
import json
import logging
import os
import threading
from typing import Any, Dict, Optional

ROUTER_VERSION = "contact_analysis_router/1"
INTEGRATION_SCHEMA = "contact_dashboard_integration/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_PATH = os.path.join(ROOT, "config", "contact_dashboard_integration.json")
ENV = "CONTACT_DASHBOARD_INTEGRATION"

LEGACY = "legacy"
FLAGGED = "flagged_analysis"
ROUTES = (LEGACY, FLAGGED)
SUPPORTED_FLAGS_VERSION = "contact_production_flags/1"
IDENTITY_COURT_POLICY = "production_first_valid"   # what contact_identity_service uses

STATUS_NO_FILE = "DEFAULT_NO_FILE"
STATUS_LOADED = "LOADED"
STATUS_FAIL_SAFE = "CONFIG_ERROR_FAIL_SAFE"
STATUS_SCOPED = "EVALUATION_SCOPE"

_LOG = logging.getLogger("contact_analysis_router")
_LOGGED: set = set()

ALIGNED = "ALIGNED"
CONSISTENT = "CONSISTENT"
POLICY_MISMATCH = "POLICY_MISMATCH"
NOT_APPLICABLE = "NOT_APPLICABLE_NO_IDENTITY_RESOLUTION"


# ==================================================================== integration config
class Integration:
    __slots__ = ("route", "source", "status", "errors")

    def __init__(self, route: str, source: str, status: str, errors=None) -> None:
        self.route, self.source, self.status = route, source, status
        self.errors = list(errors or [])

    def describe(self) -> Dict[str, Any]:
        return {"schema": INTEGRATION_SCHEMA, "route": self.route, "status": self.status,
                "source": os.path.basename(self.source) if self.source else None,
                "errors": list(self.errors)}


def _validate(doc: Any):
    if not isinstance(doc, dict):
        return ["the file is not a JSON object"]
    errors = []
    if doc.get("schema") != INTEGRATION_SCHEMA:
        errors.append(f"schema must be {INTEGRATION_SCHEMA!r}")
    extra = sorted(set(doc) - {"schema", "route", "comment"})
    if extra:
        errors.append(f"unknown keys {extra}")
    if "route" in doc and doc["route"] not in ROUTES:
        errors.append(f"route must be one of {list(ROUTES)}, found {doc['route']!r}")
    return errors


def load(path: Optional[str] = None) -> Integration:
    """Never raises. A missing default file, or any error, routes to legacy."""
    chosen = path or os.environ.get(ENV) or DEFAULT_PATH
    if not os.path.exists(chosen):
        if path or os.environ.get(ENV):
            return Integration(LEGACY, chosen, STATUS_FAIL_SAFE, ["the named file is missing"])
        return Integration(LEGACY, chosen, STATUS_NO_FILE)
    try:
        with open(chosen, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        return Integration(LEGACY, chosen, STATUS_FAIL_SAFE, [f"unreadable: {type(exc).__name__}"])
    errors = _validate(doc)
    if errors:
        return Integration(LEGACY, chosen, STATUS_FAIL_SAFE, errors)
    return Integration(doc.get("route", LEGACY), chosen, STATUS_LOADED)


_LOCK = threading.Lock()
_FROZEN: Optional[Integration] = None


def current() -> Integration:
    """Read once per process, like the flags: a change takes effect on restart."""
    global _FROZEN
    with _LOCK:
        if _FROZEN is None:
            _FROZEN = load()
        return _FROZEN


def reload(path: Optional[str] = None) -> Integration:
    global _FROZEN
    with _LOCK:
        _FROZEN = load(path)
        return _FROZEN


def override_for_tests(route: Optional[str]) -> Integration:
    """Install an in-memory route (validated); None restores the file's."""
    global _FROZEN
    with _LOCK:
        if route is None:
            _FROZEN = load()
        else:
            errors = _validate({"schema": INTEGRATION_SCHEMA, "route": route})
            _FROZEN = (Integration(LEGACY, "<test>", STATUS_FAIL_SAFE, errors) if errors
                       else Integration(route, "<test>", STATUS_LOADED))
        return _FROZEN


def install_scope(source: str) -> Integration:
    """The evaluation scope's route for this process (see the docstring); the file is untouched."""
    global _FROZEN
    with _LOCK:
        _FROZEN = Integration(FLAGGED, source, STATUS_SCOPED)
        return _FROZEN


# ==================================================================== the branch
def decide() -> Dict[str, Any]:
    """{"route", "reason", ...}. Every doubt resolves to legacy. The decision is logged once per
    process per distinct outcome (structured, privacy-safe: no path, no name)."""
    d = _decide()
    flags = d.get("flags")
    record = {"event": "contact_route_decision", "router_version": ROUTER_VERSION,
              "route": d["route"], "reason": d["reason"],
              "integration_status": d["integration"]["status"],
              "flags_fingerprint": getattr(flags, "fingerprint", None)}
    sig = json.dumps(record, sort_keys=True)
    if sig not in _LOGGED:
        _LOGGED.add(sig)
        _LOG.info(sig)
    return d


def _decide() -> Dict[str, Any]:
    integ = current()
    base = {"router_version": ROUTER_VERSION, "integration": integ.describe()}
    if integ.status == STATUS_FAIL_SAFE:
        return {**base, "route": LEGACY, "reason": "INTEGRATION_CONFIG_INVALID"}
    if integ.route != FLAGGED:
        return {**base, "route": LEGACY, "reason": "ROUTE_LEGACY"}
    try:
        from src.contact_events import production_flags as PF
        flags = PF.current()
    except Exception as exc:                                              # noqa: BLE001
        return {**base, "route": LEGACY, "reason": "FLAGGED_ENTRY_UNAVAILABLE:%s"
                % type(exc).__name__}
    if flags.status == PF.STATUS_FAIL_SAFE:
        return {**base, "route": LEGACY, "reason": "EXPERIMENTAL_CONFIG_INVALID",
                "flags_errors": list(flags.errors)}
    if PF.FLAGS_VERSION != SUPPORTED_FLAGS_VERSION:
        return {**base, "route": LEGACY, "reason": "EXPERIMENTAL_CONFIG_INCOMPATIBLE"}
    return {**base, "route": FLAGGED,
            "reason": ("ROUTED_BY_EVALUATION_SCOPE" if integ.status == STATUS_SCOPED
                       else "ROUTED_BY_INTEGRATION_CONFIG"),
            "flags": flags}


# ==================================================================== cache identity
@functools.lru_cache(maxsize=8)
def _file_sha(path: str, mtime: float, size: int) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha(path: str) -> str:
    try:
        st = os.stat(path)
    except OSError:
        return "MISSING"
    return _file_sha(path, st.st_mtime, st.st_size)


def key_parts(ctx: Dict[str, Any], bundle, decision: Dict[str, Any],
              labels_key: str = "{}") -> Dict[str, Any]:
    """Everything that can change the flagged route's answer. No path, no name."""
    from src.contact_events import court_policy as CP
    from src.contact_events import doubles_attribution as DA
    from src.contact_events import feature_contract_v2 as FC2
    from src.contact_events import flagged_analysis as FA
    from src.contact_events import player_evidence as PE
    from src.contact_events import production_layers as PL
    from src.contact_events import shuttle_trajectory as ST
    from src.contact_events import temporal_contact as TC
    from streamlit_app.services import contact_stroke_service as CSS
    flags = decision["flags"]
    analysis = ctx.get("analysis") or {}
    key = ctx.get("key")
    content = key.get("key") if isinstance(key, dict) else key
    return {
        "router": ROUTER_VERSION, "route": decision["route"],
        "video": {"session_id": analysis.get("session_id"), "content_key": content},
        "flags_version": flags.describe()["flags_version"], "flags": dict(flags.values),
        "flags_fingerprint": flags.fingerprint,
        "court_policy": {"id": flags.court_policy, "quad_rules": CP.POLICY_VERSION,
                         "plan": CP.PLAN_VERSION, "geometry": CP.GEOMETRY_VERSION},
        "versions": {
            "service": CSS.SERVICE_VERSION,
            "contact_model": (getattr(bundle, "contact_describe", None) or {}).get(
                "model_version"),
            "stroke_model": (getattr(bundle, "stroke_describe", None) or {}).get(
                "model_version"),
            "contact_checkpoint_sha256": _sha(CSS.CONTACT_CHECKPOINT),
            "stroke_checkpoint_sha256": _sha(CSS.STROKE_CHECKPOINT),
            "feature_contract": TC.CONTRACT_VERSION, "feature_contract_v2": FC2.CONTRACT_VERSION,
            "trajectory": ST.TRAJECTORY_VERSION, "player_evidence": PE.EVIDENCE_VERSION,
            "attribution": DA.LAYER_VERSION, "layers": PL.LAYERS_VERSION,
            "entry": FA.ENTRY_VERSION},
        "labels_digest": hashlib.sha256((labels_key or "{}").encode("utf-8")).hexdigest(),
        "court_alignment": _alignment_key(),
        "stroke_classification": _stroke_key(),
        "trajectory_layers": _trajectory_layers_key(analysis),
    }


def _trajectory_layers_key(analysis: Optional[dict]) -> Dict[str, Any]:
    """The side-first attribution and landing layers' switch and versions and, when one is on, the
    rights answer: a video cleared or withdrawn since the last render must miss the cache."""
    from src.contact_events import trajectory_layers as TRL
    from streamlit_app.services import video_eligibility_service as VE
    part = TRL.cache_key_part()
    if TRL.current().any_enabled:
        part["rights"] = VE.key(VE.check(analysis))
    return part


def _stroke_key() -> Dict[str, Any]:
    """The experimental nine-class stroke path's switch, model and contract versions."""
    from src.stroke_temporal import runtime_config as SRC
    return SRC.cache_key_part()


def _stroke_layer(out: Dict[str, Any], frames, analysis: Optional[dict], cfg) -> Dict[str, Any]:
    """`stroke_classification_v2`: experimental, flagged route only, fails closed."""
    try:
        from src.stroke_temporal import contact_adapter as SCA
        return SCA.run(out, frames, analysis, cfg)
    except Exception as exc:                                              # noqa: BLE001
        return {"state": "LAYER_FAILED", "experimental": True, "strokes": [],
                "reason": "%s: %s" % (type(exc).__name__, str(exc)[:200])}


def _alignment_key() -> Dict[str, Any]:
    from src.contact_events import court_alignment as CAL
    from src.contact_events import identity_alignment as IAL
    cfg = CAL.current()
    return {"enabled": cfg.enabled, "status": cfg.status, "version": CAL.ALIGNMENT_VERSION,
            "bridge": IAL.BRIDGE_VERSION, "min_candidates": CAL.MIN_CANDIDATES,
            "tolerance_m": CAL.CONSISTENCY_TOLERANCE_M}


def config_key(ctx: Dict[str, Any], bundle, decision: Dict[str, Any],
               labels_key: str = "{}") -> str:
    parts = key_parts(ctx, bundle, decision, labels_key)
    return FLAGGED + ":" + hashlib.sha256(
        json.dumps(parts, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:32]


# ==================================================================== frame size
def decoded_frame_geometry(analysis: Optional[dict]) -> Dict[str, Any]:
    """The first decoded frame's width and height. The path is read, never returned."""
    from src.contact_events import court_policy as CP
    base = {"geometry_version": CP.GEOMETRY_VERSION, "source": "DECODED_FIRST_FRAME"}
    path = (analysis or {}).get("video")
    if not isinstance(path, str) or not os.path.isfile(path):
        return {**base, "status": CP.GEOM_UNAVAILABLE, "reasons": ["VIDEO_NOT_AVAILABLE"]}
    from streamlit_app.services import video_eligibility_service as VE
    answer = VE.check_path(path)
    if answer["state"] != VE.CLEARED:
        return {**base, "status": CP.GEOM_UNAVAILABLE,
                "reasons": ["VIDEO_NOT_ELIGIBLE"] + list(answer.get("reasons") or [])}
    try:
        import cv2
        cap = cv2.VideoCapture(path)
        try:
            ok, image = cap.read()
            cw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            ch = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        finally:
            cap.release()
    except Exception as exc:                                              # noqa: BLE001
        return {**base, "status": CP.GEOM_UNAVAILABLE,
                "reasons": ["VIDEO_NOT_DECODABLE:%s" % type(exc).__name__]}
    if not ok or image is None or getattr(image, "ndim", 0) < 2:
        return {**base, "status": CP.GEOM_UNAVAILABLE, "reasons": ["VIDEO_NOT_DECODABLE"]}
    h, w = int(image.shape[0]), int(image.shape[1])
    return {**base, "status": CP.GEOM_VALID, "width": w, "height": h,
            "container_wh": [cw, ch], "container_agrees": (cw, ch) == (w, h)}


# ==================================================================== court / identity
def court_identity_consistency(result: Dict[str, Any], analysis: Optional[dict]
                               ) -> Dict[str, Any]:
    """Which court found the contacts, which court identity matching used, and whether they
    differ. Reported, never reconciled: identity behaviour is unchanged."""
    from streamlit_app.services import player_identity_service as PIDS
    flags = result.get("contact_flags") or {}
    contact_policy = flags.get("court_policy_effective") or IDENTITY_COURT_POLICY
    resolution = PIDS.resolution(analysis) is not None
    attribution_on = isinstance(result.get("doubles_attribution"), dict)
    aligned = (result.get("identity_alignment") or {}).get("status") in (
        "APPLIED", "NO_IDENTITY_RESOLUTION", "NO_CONTACTS")
    if aligned:
        status = ALIGNED
    elif contact_policy == IDENTITY_COURT_POLICY:
        status = CONSISTENT
    elif not resolution:
        status = NOT_APPLICABLE
    else:
        status = POLICY_MISMATCH
    return {
        "version": "court_identity_consistency/1",
        "status": status,
        "contact_geometry_policy": contact_policy,
        "identity_matching_policy": ("court_alignment/1" if aligned
                                     else IDENTITY_COURT_POLICY),
        "identity_resolution_present": resolution,
        "identity_behaviour": ("ALIGNED_BRIDGE_contact_identity_alignment/1" if aligned
                               else "UNCHANGED_LEGACY"),
        "attribution_geometry": ("PER_SHOT_PLAN" if attribution_on else None),
        "attribution_aligned_with_identity": ((True if aligned else False)
                                              if attribution_on else None),
        "attribution_validated": False,
        "message": (
            "Contacts, attribution and identity matching all used the same aligned court "
            "(court_alignment/1). Aligned is not validated." if status == ALIGNED else
            "Contacts were found with the per-shot court, but persistent players were matched "
            "to them through the legacy first-valid court. The two courts can differ, so the "
            "named players on these contacts are not aligned with the contact geometry."
            if status == POLICY_MISMATCH else
            "The contacts used the per-shot court; no identity resolution exists for this "
            "analysis, so no identity matching combined the two." if status == NOT_APPLICABLE
            else "Contacts and identity matching both used the legacy first-valid court."),
    }


# ==================================================================== running
class Uncacheable(Exception):
    """A flagged result that must not be stored: an experimental part failed or fell back."""

    def __init__(self, result: Dict[str, Any], why: str) -> None:
        super().__init__(why)
        self.result = result
        self.why = why


def _trajectory_layer_failure(result: Dict[str, Any]) -> Optional[str]:
    for k in ("side_first_attribution", "landing_estimate"):
        if isinstance(result.get(k), dict):
            if result[k].get("state") == "LAYER_FAILED":
                return "LAYER_FAILED:" + k
            if result[k].get("state") == "RIGHTS_CHECK_FAILED":
                return "RIGHTS_CHECK_FAILED:" + k
    return None


def failure_reason(result: Dict[str, Any]) -> Optional[str]:
    flags = result.get("contact_flags")
    if not isinstance(flags, dict):
        # the trajectory layers can be attached while all five flags are at their defaults, and
        # such a result carries no `contact_flags`
        return _trajectory_layer_failure(result)
    if flags.get("state") == "LAYER_FAILED":
        return "ENTRY_FAILED"
    if flags.get("court_policy_fallback"):
        return "COURT_POLICY_FELL_BACK"
    for k in ("shuttle_trajectory", "contact_candidates", "doubles_attribution",
              "contact_diagnostics", "stroke_gate"):
        if isinstance(result.get(k), dict) and result[k].get("state") == "LAYER_FAILED":
            return "LAYER_FAILED:" + k
    geom = flags.get("frame_geometry") or {}
    if geom.get("status") == "UNAVAILABLE" and any(
            str(r).startswith("VIDEO_NOT") for r in geom.get("reasons") or []):
        return "FRAME_SIZE_UNREADABLE"
    return _trajectory_layer_failure(result)


def cacheable(result: Dict[str, Any]) -> Dict[str, Any]:
    """Return the result, or raise `Uncacheable` so the cache never stores a failed one."""
    why = failure_reason(result)
    if why:
        raise Uncacheable(result, why)
    return result


def run(bundle, frames, analysis: Optional[dict], labels: Optional[dict],
        decision: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The flagged route: the entry point, then identity (unchanged), then the consistency note."""
    decision = decision or decide()
    from streamlit_app.services import contact_identity_service as CID
    if decision["route"] != FLAGGED:
        from streamlit_app.services import contact_stroke_service as CSS
        return CID.apply(CSS.analyse(bundle, frames, analysis, labels), frames, analysis)
    from src.contact_events import flagged_analysis as FA
    from src.contact_events import trajectory_layers as TRL
    flags = decision["flags"]
    layers = TRL.current()
    # the video's rights come before anything the layers or flags need from it, the decode included
    from streamlit_app.services import video_eligibility_service as VE
    rights = None
    if layers.any_enabled or not flags.is_default:
        rights = VE.check(analysis)
    cleared = rights is not None and rights["state"] == VE.CLEARED
    geometry = (None if flags.is_default and not cleared
                else decoded_frame_geometry(analysis))
    if rights is not None and not cleared:
        # past here only the records are read: the timeline and the layers are not given the file
        analysis = VE.without_video(analysis)
    import time as _time
    t_start = _time.perf_counter()
    alignment = alignment_decision(flags)
    provider = None
    if alignment["applied"]:
        from src.contact_events import court_alignment as CAL
        from src.contact_events import timeline as TL
        from streamlit_app.services import contact_stroke_service as CSS
        recs = [f for f in frames or [] if isinstance(f, dict)]
        video = (analysis or {}).get("video")
        tl = TL.build(recs, video if isinstance(video, str) else None)
        provider = CAL.build(recs, geometry, analysis, CSS._video_id(analysis, recs),
                             times=tl.times_for(sorted({r.get("frame_index") for r in recs
                                                        if isinstance(r.get("frame_index"),
                                                                      int)})))
    result = FA.analyse(bundle, frames, analysis, labels, flags=flags,
                        frame_geometry=geometry, analysis_path=FLAGGED, court_provider=provider)
    applied_on_result = (provider is not None and isinstance(result.get("contact_flags"), dict)
                         and result["contact_flags"].get("court_policy_effective")
                         == "shot_consensus")
    if applied_on_result:
        from src.contact_events import identity_alignment as IAL
        out = IAL.apply(result, frames, analysis, provider)
        _persistent_ids_for_attribution(out, analysis)
    else:
        out = CID.apply(result, frames, analysis)
        if provider is not None:
            alignment = {**alignment, "applied": False,
                         "reason": "COURT_POLICY_FELL_BACK_TO_LEGACY"}
    # The side-first hitter attribution and landing layers: their own switch
    # (config/contact_trajectory_layers.json, off by default), on this flagged route only, after
    # identity, on a video the rights records clear. Additive: they write only their own keys.
    # Absent switch -> no key, no change. Refused video -> no layer ran, and the keys say why.
    if cleared:
        out = TRL.attach(out, frames, analysis, layers, frame_geometry=geometry, rights=rights)
        _persistent_ids_on(out.get("side_first_attribution"), analysis)
    elif layers.any_enabled:
        out = TRL.refused(out, layers, rights)
    # The experimental nine-class stroke path: its own switch (config/stroke_classification.json,
    # off by default), on this flagged route only. Absent switch -> no key, no change.
    from src.stroke_temporal import runtime_config as SRC
    stroke_cfg = SRC.current()
    if stroke_cfg.enabled:
        out["stroke_classification_v2"] = _stroke_layer(out, frames, analysis, stroke_cfg)
    if isinstance(out.get("contact_flags"), dict):
        out["contact_flags"]["router_version"] = ROUTER_VERSION
        out["contact_flags"]["court_alignment"] = alignment
        if provider is not None and alignment["applied"]:
            out["court_alignment"] = provider.describe()
        out["court_identity_consistency"] = court_identity_consistency(out, analysis)
        if isinstance(out.get("doubles_attribution"), dict):
            out["doubles_attribution"]["identity_alignment"] = (
                "ALIGNED: attribution and identity matching used the same aligned court"
                if alignment["applied"] else
                "NOT_ALIGNED: attribution used the per-shot court; identity matching used the "
                "legacy court")
        from src.contact_events import monitoring as MON
        out["contact_monitoring"] = MON.summarise(out)
        # wall-clock latency varies run to run, so it sits under `timing` - the key every result
        # comparison in this project treats as volatile - and never in the compared body
        out["contact_monitoring"]["timing"] = {
            "processing_s": round(_time.perf_counter() - t_start, 3)}
        out["contact_monitoring"]["frames"] = len(frames or [])
        _LOG.info(json.dumps({"event": "contact_monitoring", **out["contact_monitoring"]},
                             sort_keys=True, default=str))
    return out


def _persistent_ids_for_attribution(out: Dict[str, Any], analysis: Optional[dict]) -> None:
    """With alignment applied, an attributed TRACK may be named as a persistent player through
    the identity resolution - on the ATTRIBUTION record only. The contact event, and the
    contact rows' own identity fields (set by the aligned bridge), are never changed here."""
    _persistent_ids_on(out.get("doubles_attribution"), analysis)


def _persistent_ids_on(att: Any, analysis: Optional[dict]) -> None:
    """Name each attributed track on one attribution block through the identity resolution. A
    track with no resolved player stays a track: nothing here guesses a person."""
    if not isinstance(att, dict) or att.get("state") != "OK":
        return
    from streamlit_app.services import player_identity_service as PIDS
    res = PIDS.resolution(analysis)
    for rec in att.get("records") or []:
        if rec.get("attribution") != "TRACK" or res is None:
            rec["persistent_player_id"] = None
            rec["persistent_identity_state"] = ("NO_IDENTITY_RESOLUTION" if res is None
                                                else "NOT_ATTRIBUTED")
            continue
        ev = res.event_contract(rec["track_id"], rec["frame"])
        rec["persistent_player_id"] = ev.get("player_id")
        rec["persistent_identity_state"] = ev.get("identity_state")


def alignment_decision(flags) -> Dict[str, Any]:
    """Whether court alignment applies: enabled in its own file AND the court policy is
    shot_consensus (it aligns per-shot courts; the legacy court has nothing to align)."""
    from src.contact_events import court_alignment as CAL
    cfg = CAL.current()
    if not cfg.enabled:
        return {"requested": False, "applied": False, "reason": "DISABLED",
                "config_status": cfg.status}
    if getattr(flags, "court_policy", None) != "shot_consensus":
        return {"requested": True, "applied": False,
                "reason": "REQUIRES_COURT_POLICY_SHOT_CONSENSUS", "config_status": cfg.status}
    return {"requested": True, "applied": True, "reason": "ENABLED",
            "config_status": cfg.status, "version": CAL.ALIGNMENT_VERSION}
