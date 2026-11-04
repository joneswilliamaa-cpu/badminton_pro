"""
The contact evaluation scope: hitter attribution, landing estimation and the coach dashboard's
outputs and overlay switched on for EVALUATION, in one process, without touching a production
switch. (`contact_evaluation_scope/1`; reports/CONTACT_EVALUATION_SCOPE.md)

WHY IT EXISTS
    The production switches (config/contact_trajectory_layers.json and
    config/contact_dashboard_integration.json) are read by the coach dashboard itself, so they
    cannot tell evaluation from production: turning one on turns the feature on for coaches. The
    rollout gate (src/contact_events/rollout.py) blocks that until an owner authorisation and an
    independent evaluation exist. This scope is the separate, evaluation-only activation.

WHERE IT CAN BE ACTIVE
    Only in a process started for it:
      - the evaluation dashboard (streamlit_app/dashboard/evaluation_app.py), started by
        `python scripts/evaluation_scope.py dashboard`, which activates the scope record that
        command wrote and then runs the coach dashboard unchanged;
      - `python scripts/evaluation_scope.py run`, which writes evaluation records.
    The coach dashboard's own entry point never activates it, nothing in config/ names it, and one
    process holds at most one scope.

WHAT ACTIVATION DOES (all in memory)
    - Rights: this process asks every question that names no use about `evaluation` use
      (video_eligibility_service.set_process_use). The records must clear that use; the scope clears
      no video.
    - The layer switch: side_first_attribution and landing_estimate as the scope enables them
      (trajectory_layers.install_scope). hitter_stroke_rules stays off.
    - The dashboard route: flagged (contact_analysis_router.install_scope). The flags file is still
      read and validated, and every flag keeps its production value.
    No configuration file is read for the switch or the route, and none is written, so the rollout
    gate still describes production (LEGACY_ALL_OFF).

THE FEATURES AND THEIR DECISIONS (`gate`)
    hitter_attribution   ENABLED_FOR_EVALUATION
    landing_estimate     ENABLED_FOR_EVALUATION
    dashboard_outputs    needs hitter_attribution or landing_estimate
    dashboard_overlay    needs dashboard_outputs and hitter_attribution (it draws attributed contacts)
    court_consensus      BLOCKED here, always. It is the CONTACT DETECTOR's court
                         (court_policy: shot_consensus), and its own gate decides it: an owner
                         authorisation and a passing independent evaluation (the rollout gate), then
                         config/contact_production_flags.json. The scope reports that gate's live
                         reasons and never applies it. The attribution and landing layers already use
                         each camera shot's validated consensus court for their OWN geometry; that
                         plan is kept in their results for inspection.
    Each decision also carries the rollout gate's PRODUCTION decision for the matching feature.

NOT CLAIMED
    Enabled for evaluation is not evaluated: nothing here measures accuracy, and no video is cleared
    for evaluation today. Confidence values stay uncalibrated evidence strengths.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from typing import Any, Dict, Iterable, List, Optional

SCOPE_VERSION = "contact_evaluation_scope/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RECORDS_DIR = os.path.join(ROOT, "outputs", "contact_stroke", "evaluation_scope")
RECORD_NAME = "scope.json"
ENV = "CONTACT_EVALUATION_SCOPE"
RIGHTS_USE = "evaluation"
SCOPE = "EVALUATION"

HITTER, LANDING, CONSENSUS = "hitter_attribution", "landing_estimate", "court_consensus"
OUTPUTS, OVERLAY = "dashboard_outputs", "dashboard_overlay"
FEATURES = (HITTER, LANDING, CONSENSUS, OUTPUTS, OVERLAY)
LAYER_OF = {HITTER: "side_first_attribution", LANDING: "landing_estimate"}
PRODUCTION_FEATURE = {HITTER: "side_first_attribution", LANDING: "landing_estimate",
                      CONSENSUS: "court_policy_shot_consensus",
                      OUTPUTS: "dashboard_route_flagged", OVERLAY: "dashboard_route_flagged"}

ENABLED = "ENABLED_FOR_EVALUATION"
BLOCKED = "BLOCKED"
NOT_REQUESTED = "NOT_REQUESTED"

R_DEPENDENCY = "DEPENDENCY_OFF:"
R_CONSENSUS = "SWITCHED_ONLY_BY_ITS_OWN_GATE_NEVER_BY_THIS_SCOPE"
R_LABEL = "LABEL_INVALID"
R_FEATURES = "FEATURES_NOT_AN_OBJECT"
R_UNKNOWN = "UNKNOWN_FEATURES:"
R_NOT_BOOL = "NOT_A_BOOLEAN:"
R_NO_LAYER = "NO_LAYER_ENABLED"
R_REQUIRED = "REQUIRED_FEATURE_NOT_ENABLED:"
R_OTHER_SCOPE = "ANOTHER_SCOPE_IS_ACTIVE_IN_THIS_PROCESS"
R_NO_RECORD = "NO_SCOPE_RECORD_NAMED"
R_OUTSIDE = "SCOPE_RECORD_OUTSIDE_ITS_FOLDER"
R_UNREADABLE = "SCOPE_RECORD_UNREADABLE"
R_SCHEMA = "SCOPE_RECORD_SCHEMA"
R_LABEL_TAKEN = "LABEL_ALREADY_RECORDED_WITH_OTHER_FEATURES"
R_SWITCH = "LAYER_SWITCH_NOT_INSTALLED"
_LABEL = re.compile(r"^[a-z0-9][a-z0-9_-]{2,63}$")

NOTE = ("Enabled for evaluation only, in this process. Production is unchanged. Nothing here has been "
        "evaluated on real footage, and confidence values are uncalibrated evidence strengths.")


class ScopeRefused(Exception):
    """The scope was not activated; `errors` says why. Nothing was switched on."""

    def __init__(self, errors: Iterable[str]) -> None:
        self.errors = list(errors)
        super().__init__("EVALUATION_SCOPE_REFUSED: " + ", ".join(self.errors))


# ==================================================================== the decisions
def production_decisions(ev: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, Any]]:
    """The rollout gate's verdict per production feature, from its own evidence files."""
    from src.contact_events import rollout as RO
    g = RO.gate(None, ev)
    return {k: {"decision": v["decision"], "reasons": list(v["reasons"])}
            for k, v in g["features"].items()}


def gate(requested: Dict[str, Any], ev: Optional[Dict[str, Any]] = None
         ) -> Dict[str, Dict[str, Any]]:
    """ENABLED_FOR_EVALUATION / BLOCKED / NOT_REQUESTED per feature, with every reason."""
    prod = production_decisions(ev)
    want = {k: (requested or {}).get(k) is True for k in FEATURES}
    out: Dict[str, Dict[str, Any]] = {}

    def put(name: str, decision: str, reasons: List[str]) -> None:
        p = prod.get(PRODUCTION_FEATURE[name]) or {}
        out[name] = {"decision": decision, "reasons": reasons,
                     "production_feature": PRODUCTION_FEATURE[name],
                     "production_decision": p.get("decision"),
                     "production_reasons": list(p.get("reasons") or [])}

    for name in (HITTER, LANDING):
        put(name, ENABLED if want[name] else NOT_REQUESTED, [])
    if want[CONSENSUS]:
        put(CONSENSUS, BLOCKED, list((prod.get(PRODUCTION_FEATURE[CONSENSUS]) or {})
                                     .get("reasons") or []) + [R_CONSENSUS])
    else:
        put(CONSENSUS, NOT_REQUESTED, [])
    layer_on = ENABLED in (out[HITTER]["decision"], out[LANDING]["decision"])
    if not want[OUTPUTS]:
        put(OUTPUTS, NOT_REQUESTED, [])
    elif layer_on:
        put(OUTPUTS, ENABLED, [])
    else:
        put(OUTPUTS, BLOCKED, [R_DEPENDENCY + HITTER + "|" + LANDING])
    if not want[OVERLAY]:
        put(OVERLAY, NOT_REQUESTED, [])
    else:
        missing = [d for d in (OUTPUTS, HITTER) if out[d]["decision"] != ENABLED]
        put(OVERLAY, BLOCKED if missing else ENABLED, [R_DEPENDENCY + d for d in missing])
    return out


# ==================================================================== the scope
class Scope:
    """One evaluation scope: what was asked, what was decided, and whether it may activate."""

    __slots__ = ("label", "requested", "decisions", "errors", "production_state", "fingerprint")

    def __init__(self, label: Any, requested: Dict[str, Any], decisions: Dict[str, Any],
                 errors: List[str], production_state: Optional[str]) -> None:
        object.__setattr__(self, "label", label)
        object.__setattr__(self, "requested", dict(requested))
        object.__setattr__(self, "decisions", json.loads(json.dumps(decisions)))
        object.__setattr__(self, "errors", list(errors))
        object.__setattr__(self, "production_state", production_state)
        blob = json.dumps({"version": SCOPE_VERSION, "label": label, "requested": self.requested},
                          sort_keys=True, default=str)
        object.__setattr__(self, "fingerprint", hashlib.sha256(blob.encode()).hexdigest()[:16])

    def __setattr__(self, key, value):                                   # noqa: D401
        raise AttributeError("Scope is immutable")

    @property
    def active(self) -> bool:
        return not self.errors

    def enabled(self, feature: str) -> bool:
        return (self.decisions.get(feature) or {}).get("decision") == ENABLED

    def layer_values(self) -> Dict[str, bool]:
        values = {layer: self.enabled(f) for f, layer in LAYER_OF.items()}
        values["hitter_stroke_rules"] = False
        return values

    def record(self) -> Dict[str, Any]:
        """What every result made in this scope carries (through the layer switch)."""
        return {"scope": SCOPE, "scope_version": SCOPE_VERSION, "label": self.label,
                "fingerprint": self.fingerprint, "rights_use": RIGHTS_USE,
                "features": {k: {"decision": v["decision"], "reasons": list(v["reasons"]),
                                 "production_decision": v["production_decision"],
                                 "production_reasons": list(v["production_reasons"])}
                             for k, v in self.decisions.items()},
                "production_state": self.production_state, "production_enabled": False,
                "evaluated_on_real_footage": False, "confidence_calibrated": False,
                "note": NOTE}


def build(label: Any, requested: Any, ev: Optional[Dict[str, Any]] = None) -> Scope:
    """A scope from a label and the features asked for. Never raises; `errors` lists every fault.
    The decisions are computed now, from the gates' own records, never taken from the caller."""
    from src.contact_events import rollout as RO
    errors: List[str] = []
    if not isinstance(label, str) or not _LABEL.match(label):
        errors.append(R_LABEL)
    if not isinstance(requested, dict):
        errors.append(R_FEATURES)
        requested = {}
    unknown = sorted(str(k) for k in requested if k not in FEATURES)
    if unknown:
        errors.append(R_UNKNOWN + ",".join(unknown))
    for k in FEATURES:
        if k in requested and not isinstance(requested[k], bool):
            errors.append(R_NOT_BOOL + k)
    asked = {k: requested[k] for k in FEATURES if requested.get(k) is True}
    decisions = gate(asked, ev)
    if not any(decisions[f]["decision"] == ENABLED for f in LAYER_OF):
        errors.append(R_NO_LAYER)
    return Scope(label, {k: requested[k] for k in FEATURES if k in requested}, decisions, errors,
                 RO.state()["state"])


# ==================================================================== the record a launcher writes
def record_path(label: str, records_dir: Optional[str] = None) -> str:
    return os.path.join(records_dir or RECORDS_DIR, label, RECORD_NAME)


def write_record(scope: Scope, records_dir: Optional[str] = None) -> str:
    """The scope record the evaluation dashboard activates. A label is recorded once: the same
    features reuse it, other features are refused (a label never changes meaning)."""
    if not scope.active:
        raise ScopeRefused(scope.errors)
    path = record_path(scope.label, records_dir)
    doc = {"schema": SCOPE_VERSION, "label": scope.label, "features": dict(scope.requested),
           "fingerprint": scope.fingerprint,
           "written_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "decisions_when_written": scope.decisions,
           "note": "An activation request for evaluation only. The decisions are recomputed from "
                   "the gates' records whenever it is activated; this file grants nothing."}
    if os.path.exists(path):
        old = _read(path)
        if not isinstance(old, dict) or old.get("features") != doc["features"]:
            raise ScopeRefused([R_LABEL_TAKEN])
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "x", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
        fh.write("\n")
    return path


def _read(path: str) -> Any:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def load(path: Optional[str], records_dir: Optional[str] = None,
         ev: Optional[Dict[str, Any]] = None) -> Scope:
    """The scope a record names. Only a record inside the scope folder is read; its decisions are
    recomputed, never trusted."""
    base = os.path.normcase(os.path.realpath(records_dir or RECORDS_DIR))
    if not path:
        return Scope(None, {}, {}, [R_NO_RECORD], None)
    real = os.path.normcase(os.path.realpath(path))
    try:
        inside = os.path.commonpath([base, real]) == base and real != base
    except ValueError:                                   # another drive
        inside = False
    if not inside:
        return Scope(None, {}, {}, [R_OUTSIDE], None)
    doc = _read(path)
    if not isinstance(doc, dict):
        return Scope(None, {}, {}, [R_UNREADABLE], None)
    if doc.get("schema") != SCOPE_VERSION:
        return Scope(None, {}, {}, [R_SCHEMA], None)
    return build(doc.get("label"), doc.get("features"), ev)


# ==================================================================== activation
_LOCK = threading.Lock()
_ACTIVE: Optional[Scope] = None


def current() -> Optional[Scope]:
    return _ACTIVE


def activate(scope: Scope, require: Iterable[str] = ()) -> Scope:
    """Switch this process into the scope (see the docstring). Refused, with nothing switched, for
    an invalid scope, a required feature that is not enabled, or a second, different scope."""
    global _ACTIVE
    missing = [f for f in require if not scope.enabled(f)]
    if scope.errors or missing:
        raise ScopeRefused(list(scope.errors) + [R_REQUIRED + f for f in missing])
    with _LOCK:
        if _ACTIVE is not None:
            if _ACTIVE.fingerprint == scope.fingerprint:
                return _ACTIVE
            raise ScopeRefused([R_OTHER_SCOPE])
        from src.contact_events import trajectory_layers as TRL
        from streamlit_app.services import contact_analysis_router as CAR
        from streamlit_app.services import video_eligibility_service as VE
        source = "evaluation_scope:%s" % scope.label
        VE.set_process_use(RIGHTS_USE)
        switch = TRL.install_scope(scope.layer_values(), source, scope.record())
        if switch.status != TRL.STATUS_SCOPED:
            VE.set_process_use(None)
            TRL.reload()
            raise ScopeRefused([R_SWITCH] + list(switch.errors))
        CAR.install_scope(source)
        _ACTIVE = scope
        return scope


def activate_from_env(require: Iterable[str] = (OUTPUTS,),
                      records_dir: Optional[str] = None) -> Scope:
    """The evaluation dashboard's activation: the record named by CONTACT_EVALUATION_SCOPE."""
    return activate(load(os.environ.get(ENV), records_dir), require)


def deactivate() -> None:
    """Back to the files' configuration and the product question (tests; an in-process restart)."""
    global _ACTIVE
    with _LOCK:
        if _ACTIVE is None:
            return
        from src.contact_events import trajectory_layers as TRL
        from streamlit_app.services import contact_analysis_router as CAR
        from streamlit_app.services import video_eligibility_service as VE
        VE.set_process_use(None)
        TRL.reload()
        CAR.reload()
        _ACTIVE = None


# ==================================================================== what a reader is told
def banner(scope: Scope) -> str:
    """The sentence at the top of every evaluation page."""
    on = [f.replace("_", " ") for f in FEATURES if scope.enabled(f)]
    c = scope.decisions.get(CONSENSUS) or {}
    consensus = ("court consensus for contact detection: BLOCKED (%s)"
                 % ", ".join(c.get("reasons") or []) if c.get("decision") == BLOCKED else
                 "court consensus for contact detection: not requested")
    from streamlit_app.services import video_eligibility_service as VE
    rule = ("every video may be analysed under your video analysis policy; nothing is cleared for "
            "deployment by it" if VE.analysis_policy() == VE.POLICY_UNRESTRICTED else
            "a video is processed only when the rights records clear it for evaluation or you "
            "have stated, for that file, that you are authorised to analyse it")
    return ("EVALUATION SCOPE '%s': %s switched on for evaluation in this process only. Production "
            "is unchanged (%s). Every video question asks about evaluation use: %s. %s. Nothing "
            "shown here has been evaluated on real footage; confidence values are uncalibrated."
            % (scope.label, ", ".join(on) or "nothing", scope.production_state, rule,
               consensus[:1].upper() + consensus[1:]))


def status(requested: Optional[Dict[str, Any]] = None, label: str = "status-check"
           ) -> Dict[str, Any]:
    """What a scope would enable, what production says, and how many videos the records clear
    for evaluation. From records alone: no video and no stored analysis is read."""
    from streamlit_app.services import video_eligibility_service as VE
    scope = build(label, requested if requested is not None else {f: True for f in FEATURES})
    eligible = VE.processing_status(RIGHTS_USE)
    return {"scope_version": SCOPE_VERSION, "would_activate": scope.active,
            "errors": list(scope.errors),
            "features": scope.decisions, "production_state": scope.production_state,
            "evaluation_eligibility": {"state": eligible.get("state"),
                                       "cleared": eligible.get("cleared"),
                                       "reasons": list(eligible.get("reasons") or [])},
            "workflows": {
                "evaluation dashboard": "scripts/evaluation_scope.py dashboard",
                "evaluation records": "scripts/evaluation_scope.py run",
                "coach dashboard (production)": "unchanged: legacy route, layers off"},
            "note": NOTE}
