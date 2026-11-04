"""
The side-first hitter attribution and shuttle landing layers: their switch, and how they attach.

    config/contact_trajectory_layers.json   (or the file named by CONTACT_TRAJECTORY_LAYERS)

    {"schema": "contact_trajectory_layers/1",
     "layers": {"side_first_attribution": false, "landing_estimate": false,
                "hitter_stroke_rules": false}}

WHERE THEY RUN
    `attach()` is the integration point: it takes the result the project's own chain already made
    (contact_stroke_service.analyse, then contact_identity_service.apply) and that analysis's
    records, and adds the layers. It has two callers, each behind a rights check on the video: the
    gated product path of the COURTSIDE-style viewer (its orchestrator: rights gate first, the
    project's perception and analysis once each, then this), and the coach dashboard's flagged route
    (owner-approved wiring, 2026-11-01; contact_analysis_router, after video_eligibility_service
    clears the video; a refused video gets `refused()` instead). Each layer is also a BLOCKED
    feature in src/contact_events/rollout.py until an owner authorisation and an independent
    evaluation exist.

THE STROKE OF THE HITTER
    With attribution on, `hitter_stroke` (src/doubles_stroke/inference.py) adds the stroke of each
    attributed track. No checkpoint is approved today, so every record reads UNKNOWN and says why.
    `hitter_stroke_rules` (src/doubles_stroke/rules.py, its own switch) adds an explainable
    RULE-BASED stroke of the same attributed tracks, in its own key so the two can be compared. It
    needs the attribution layer: without that layer's records it says so and classifies nothing. It
    runs last, so a rally's last flight can use the landing layer's estimate when that is on.

WHAT THEY MAY CHANGE
    Nothing. Each layer ADDS one key (`side_first_attribution`, `landing_estimate`,
    `hitter_stroke_rules`) and
    `trajectory_layers` describes the switch; `contact`, `stroke`, `rally`, `events` and identity are
    never written. A layer that raises becomes {"available": False, "state": "LAYER_FAILED"}. The
    evidence is production_layers.Context, built from this call's records only: the per-shot
    validated court (never production's first-valid court), the OBSERVED / INTERPOLATED / MISSING
    trajectory, the player evidence windows and the timeline.

THE SAFETY RULES (those of production_flags.py)
    A missing file means every layer off; only a literal JSON `true` enables one; any configuration
    error (unreadable, wrong schema, unknown key, wrong type) means every layer off, with status
    CONFIG_ERROR_FAIL_SAFE and the errors listed. Read once per process (`current()`); `reload()`
    and `override_for_tests()` exist for tests and an in-process restart.

AN EVALUATION SCOPE (`install_scope`)
    The contact evaluation scope (streamlit_app/services/contact_evaluation_scope.py) installs its
    own switch for its own process, validated like a file, with status EVALUATION_SCOPE and the
    scope's record, which `describe()` carries into every result. The file is neither read nor
    written for it, so `load()` - what the rollout gate reads - still describes production.

THE COURT, FOR INSPECTION
    `trajectory_layers.court_plan` keeps the per-shot plan the layers used: each camera shot's
    status, why it has no court, how many court-valid frames were candidates, how many were accepted
    and why the others were rejected, the support share and the consensus quad. Production's own
    court is not changed or replaced by it.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from typing import Any, Dict, List, Optional

CONFIG_VERSION = "contact_trajectory_layers/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_PATH = os.path.join(ROOT, "config", "contact_trajectory_layers.json")
ENV = "CONTACT_TRAJECTORY_LAYERS"
LAYERS = ("side_first_attribution", "landing_estimate", "hitter_stroke_rules")
DEFAULTS: Dict[str, bool] = {k: False for k in LAYERS}
ATTACH_VERSION = "contact_trajectory_layers_attach/2"
SHOT_FIELDS = ("shot_id", "first_frame", "last_frame", "frames", "status", "reasons",
               "frames_examined", "valid_flagged", "accepted", "rejected", "support_share",
               "quality_flags", "quad")

STATUS_NO_FILE = "DEFAULT_NO_FILE"
STATUS_LOADED = "LOADED"
STATUS_FAIL_SAFE = "CONFIG_ERROR_FAIL_SAFE"
STATUS_SCOPED = "EVALUATION_SCOPE"
STATE_REFUSED = "REFUSED_NOT_CLEARED"
STATE_RIGHTS_CHECK_FAILED = "RIGHTS_CHECK_FAILED"
STATE_NEEDS_ATTRIBUTION = "NEEDS_SIDE_FIRST_ATTRIBUTION"


class Switch:
    """An immutable snapshot of the layer switches and where they came from."""

    __slots__ = ("values", "source", "status", "errors", "fingerprint", "scope")

    def __init__(self, values: Dict[str, bool], source: str, status: str,
                 errors: Optional[List[str]] = None,
                 scope: Optional[Dict[str, Any]] = None) -> None:
        object.__setattr__(self, "values", dict(values))
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "errors", list(errors or []))
        object.__setattr__(self, "scope", json.loads(json.dumps(scope)) if scope else None)
        blob = json.dumps({"version": CONFIG_VERSION, "values": self.values}, sort_keys=True)
        object.__setattr__(self, "fingerprint", hashlib.sha256(blob.encode()).hexdigest()[:16])

    def __setattr__(self, key, value):                                   # noqa: D401
        raise AttributeError("Switch is immutable")

    def __getattr__(self, key):
        try:
            return object.__getattribute__(self, "values")[key]
        except KeyError:
            raise AttributeError(key) from None

    def on(self, key: str) -> bool:
        """Only a literal true; a key this snapshot was built without is off."""
        return self.values.get(key) is True

    @property
    def is_default(self) -> bool:
        return self.values == DEFAULTS

    @property
    def any_enabled(self) -> bool:
        return any(self.values.get(k) is True for k in LAYERS)

    def describe(self) -> Dict[str, Any]:
        # the file NAME only: a full path can carry a user name
        out = {"config_version": CONFIG_VERSION, "values": dict(self.values),
               "fingerprint": self.fingerprint, "status": self.status,
               "source": os.path.basename(self.source) if self.source else None,
               "errors": list(self.errors)}
        if self.scope is not None:
            out["scope"] = json.loads(json.dumps(self.scope))
        return out


def _validate(doc: Any) -> List[str]:
    if not isinstance(doc, dict):
        return ["the file is not a JSON object"]
    errors: List[str] = []
    if doc.get("schema") != CONFIG_VERSION:
        errors.append(f"schema must be {CONFIG_VERSION!r}, found {doc.get('schema')!r}")
    extra = sorted(set(doc) - {"schema", "layers", "comment"})
    if extra:
        errors.append(f"unknown top-level keys {extra}")
    layers = doc.get("layers", {})
    if not isinstance(layers, dict):
        return errors + ["`layers` must be an object"]
    unknown = sorted(set(layers) - set(DEFAULTS))
    if unknown:
        errors.append(f"unknown layers {unknown}")
    for k in LAYERS:
        if k in layers and not isinstance(layers[k], bool):
            errors.append(f"{k} must be a JSON boolean, found {layers[k]!r}")
    return errors


def load(path: Optional[str] = None) -> Switch:
    """Read and validate one switch file. Never raises; an error yields every layer off."""
    chosen = path or os.environ.get(ENV) or DEFAULT_PATH
    if not os.path.exists(chosen):
        if path or os.environ.get(ENV):
            return Switch(DEFAULTS, chosen, STATUS_FAIL_SAFE, ["the named switch file is missing"])
        return Switch(DEFAULTS, chosen, STATUS_NO_FILE)
    try:
        with open(chosen, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        return Switch(DEFAULTS, chosen, STATUS_FAIL_SAFE, [f"unreadable: {type(exc).__name__}"])
    errors = _validate(doc)
    if errors:
        return Switch(DEFAULTS, chosen, STATUS_FAIL_SAFE, errors)
    return Switch({**DEFAULTS, **doc.get("layers", {})}, chosen, STATUS_LOADED)


_LOCK = threading.Lock()
_FROZEN: Optional[Switch] = None


def current() -> Switch:
    """The process-wide snapshot, read on first use and then fixed."""
    global _FROZEN
    with _LOCK:
        if _FROZEN is None:
            _FROZEN = load()
        return _FROZEN


def reload(path: Optional[str] = None) -> Switch:
    global _FROZEN
    with _LOCK:
        _FROZEN = load(path)
        return _FROZEN


def override_for_tests(values: Optional[Dict[str, Any]]) -> Switch:
    """Install an in-memory snapshot (validated like a file); None restores the file's."""
    global _FROZEN
    with _LOCK:
        if values is None:
            _FROZEN = load()
            return _FROZEN
        doc = {"schema": CONFIG_VERSION, "layers": dict(values)}
        errors = _validate(doc)
        _FROZEN = (Switch(DEFAULTS, "<test>", STATUS_FAIL_SAFE, errors) if errors
                   else Switch({**DEFAULTS, **values}, "<test>", STATUS_LOADED))
        return _FROZEN


def install_scope(values: Dict[str, Any], source: str, scope: Dict[str, Any]) -> Switch:
    """The evaluation scope's switch for this process (see the docstring). Validated like a file;
    any error installs every layer off, with the errors. The file is untouched."""
    global _FROZEN
    with _LOCK:
        errors = _validate({"schema": CONFIG_VERSION, "layers": dict(values)})
        _FROZEN = (Switch(DEFAULTS, source, STATUS_FAIL_SAFE, errors, scope) if errors
                   else Switch({**DEFAULTS, **values}, source, STATUS_SCOPED, None, scope))
        return _FROZEN


def _shot(s: Dict[str, Any]) -> Dict[str, Any]:
    return {k: json.loads(json.dumps(s.get(k), default=str)) for k in SHOT_FIELDS}


def cache_key_part(switch: Optional[Switch] = None) -> Dict[str, Any]:
    """Everything here that can change a flagged result, for the router's cache key."""
    from src.contact_events import hitter_attribution as HA
    from src.contact_events import landing_estimate as LE
    from src.doubles_stroke import inference as DSI
    from src.doubles_stroke import rules as RS
    s = switch or current()
    rules = None
    if s.values.get("hitter_stroke_rules"):
        loaded = RS.load_settings()
        rules = {"status": loaded["status"], "problems": loaded["problems"],
                 "version": RS.classifier_version(loaded["settings"]) if loaded["settings"]
                 else None, "taxonomy": RS.taxonomy()["status"]}
    return {"version": CONFIG_VERSION, "attach": ATTACH_VERSION, "values": dict(s.values),
            "status": s.status, "fingerprint": s.fingerprint,
            "scope": (s.scope or {}).get("fingerprint"),
            "attribution": HA.SCHEMA, "landing": LE.SCHEMA, "stroke": DSI.VERSION,
            "stroke_model": DSI.model_status() if s.any_enabled else None,
            "stroke_rules": RS.VERSION, "stroke_rules_settings": rules}


def _failed(exc: BaseException) -> Dict[str, Any]:
    return {"available": False, "state": "LAYER_FAILED",
            "message": "%s: %s" % (type(exc).__name__, str(exc)[:200])}


def refused(result: Dict[str, Any], switch: Switch, rights: Dict[str, Any]) -> Dict[str, Any]:
    """The video may not be used, so the enabled layers did not run: said in their own keys, so a
    reader sees the refusal and its reasons rather than an absence. No record was read for this."""
    if not switch.any_enabled:
        return result
    state = STATE_RIGHTS_CHECK_FAILED if rights.get("state") == "CHECK_FAILED" else STATE_REFUSED
    result["trajectory_layers"] = {**switch.describe(), "attach_version": ATTACH_VERSION,
                                   "rights": rights}
    for k in LAYERS:
        if switch.on(k):
            result[k] = {"available": False, "state": state,
                         "reasons": list(rights.get("reasons") or [])}
    return result


def attach(result: Dict[str, Any], frames, analysis: Optional[dict], switch: Switch,
           frame_geometry: Optional[dict] = None, timebase: Optional[str] = None,
           rights: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Add the enabled layers to `result` (in place, and returned). Nothing is added when no layer
    is enabled. Only the new keys are written. `rights` is the caller's eligibility answer, kept
    beside the switch so the result says what cleared the video."""
    if not switch.any_enabled:
        return result
    from src.contact_events import hitter_attribution as HA
    from src.contact_events import landing_estimate as LE
    from src.contact_events import production_layers as PL
    result["trajectory_layers"] = {**switch.describe(), "attach_version": ATTACH_VERSION}
    if rights is not None:
        result["trajectory_layers"]["rights"] = rights
    try:
        ctx = PL.Context(frames or [], analysis, result, timebase, frame_geometry)
    except Exception as exc:                                              # noqa: BLE001
        for k in LAYERS:
            if switch.on(k):
                result[k] = _failed(exc)
        return result
    result["trajectory_layers"]["frame_geometry"] = ctx.frame_geometry
    result["trajectory_layers"]["court_plan"] = {
        "plan_version": ctx.plan.get("plan_version"),
        "policy": ctx.plan.get("policy"), "quad_rules": ctx.plan.get("quad_rules"),
        "shots_with_court": ctx.plan.get("shots_with_court"),
        "shots_without_court": ctx.plan.get("shots_without_court"),
        "shots": [_shot(s) for s in ctx.plan.get("shots") or [] if isinstance(s, dict)]}
    if switch.side_first_attribution:
        try:
            result["side_first_attribution"] = HA.layer(ctx)
        except Exception as exc:                                          # noqa: BLE001
            result["side_first_attribution"] = _failed(exc)
        # the stroke of the track that layer named, and of nobody else
        if (result["side_first_attribution"] or {}).get("state") == "OK":
            from src.doubles_stroke import inference as DSI
            try:
                result["hitter_stroke"] = DSI.layer(ctx, result["side_first_attribution"])
            except Exception as exc:                                      # noqa: BLE001
                result["hitter_stroke"] = _failed(exc)
    if switch.landing_estimate:
        try:
            result["landing_estimate"] = LE.layer(ctx, result)
        except Exception as exc:                                          # noqa: BLE001
            result["landing_estimate"] = _failed(exc)
    if switch.on("hitter_stroke_rules"):
        # the rule-based stroke of the tracks the attribution layer named, and of nobody else
        att = result.get("side_first_attribution")
        if not isinstance(att, dict):
            result["hitter_stroke_rules"] = {"available": False, "state": STATE_NEEDS_ATTRIBUTION,
                                             "reasons": ["SIDE_FIRST_ATTRIBUTION_OFF"]}
        elif att.get("state") != "OK":
            result["hitter_stroke_rules"] = {
                "available": False, "state": STATE_NEEDS_ATTRIBUTION,
                "reasons": ["SIDE_FIRST_ATTRIBUTION_%s" % att.get("state")]}
        else:
            from src.doubles_stroke import rules as RS
            try:
                result["hitter_stroke_rules"] = RS.layer(ctx, att, result)
            except Exception as exc:                                      # noqa: BLE001
                result["hitter_stroke_rules"] = _failed(exc)
    return result
