"""
Feature flags for the contact page's experimental layers - every one defaults to production.

Read by src/contact_events/flagged_analysis.py, the ready-to-wire entry point. It is NOT wired
into the dashboard (blocker: reports/DOUBLES_CONTACT_PRODUCTION_READINESS.md), so today these
flags change nothing a coach sees, whatever their values.

    config/contact_production_flags.json      (or the file named by CONTACT_PRODUCTION_FLAGS)

    {"schema": "contact_production_flags/1",
     "flags": {"court_policy": "production_first_valid",
               "shuttle_trajectory": false, "temporal_contact": false,
               "doubles_attribution": false, "contact_diagnostics": false}}

WHAT EACH FLAG DOES WHEN ON (see reports/DOUBLES_CONTACT_PRODUCTION_READINESS.md)
    court_policy          "shot_consensus": one validated court PER CAMERA SHOT, and the served
                          detector run once per shot; a shot without a reliable court is a typed
                          COURT_UNAVAILABLE and no contact is claimed in it. Changes `contact`.
    shuttle_trajectory    adds `shuttle_trajectory` (observed / interpolated / missing points).
    temporal_contact      adds `contact_candidates` (abstention / CONTACT_UNCERTAIN outcomes
                          beside the served events) and `stroke_gate`.
    doubles_attribution   adds `doubles_attribution` (a track id or UNKNOWN per contact).
    contact_diagnostics   adds `contact_diagnostics` (timebase, warm-up, court candidates,
                          per-point trajectory, per-player evidence windows).
    The four boolean layers are ADDITIVE: they never change `contact`, `stroke`, `rally` or
    `events`. Only `court_policy` can change a production key.

THE SAFETY RULES
    - A missing file means every default: the file's existence turns nothing on, and a file
      whose `flags` is empty turns nothing on. Only a literal JSON `true` (or the policy name)
      enables a layer; "true", 1 and "yes" are configuration errors.
    - ANY configuration error (unreadable file, wrong schema, unknown key, wrong type, unknown
      policy) yields every default, with status CONFIG_ERROR_FAIL_SAFE and the errors listed.
    - The flags are read ONCE PER PROCESS (`current()`). The dashboard caches results on the
      session id alone for 30 minutes, so a flag read per call could serve a result computed
      under another policy. A change takes effect on restart, which clears that cache.
      `reload()` exists for tests and for an operator who restarts in-process.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from typing import Any, Dict, List, Optional

FLAGS_VERSION = "contact_production_flags/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_PATH = os.path.join(ROOT, "config", "contact_production_flags.json")
ENV = "CONTACT_PRODUCTION_FLAGS"

COURT_PRODUCTION = "production_first_valid"
COURT_SHOT_CONSENSUS = "shot_consensus"
COURT_POLICIES = (COURT_PRODUCTION, COURT_SHOT_CONSENSUS)
BOOLEAN_FLAGS = ("shuttle_trajectory", "temporal_contact", "doubles_attribution",
                 "contact_diagnostics")
DEFAULTS: Dict[str, Any] = {"court_policy": COURT_PRODUCTION,
                            **{k: False for k in BOOLEAN_FLAGS}}

STATUS_NO_FILE = "DEFAULT_NO_FILE"
STATUS_LOADED = "LOADED"
STATUS_FAIL_SAFE = "CONFIG_ERROR_FAIL_SAFE"


class Flags:
    """An immutable snapshot of the flag values and where they came from."""

    __slots__ = ("values", "source", "status", "errors", "fingerprint")

    def __init__(self, values: Dict[str, Any], source: str, status: str,
                 errors: Optional[List[str]] = None) -> None:
        object.__setattr__(self, "values", dict(values))
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "errors", list(errors or []))
        blob = json.dumps({"version": FLAGS_VERSION, "values": self.values}, sort_keys=True)
        object.__setattr__(self, "fingerprint", hashlib.sha256(blob.encode()).hexdigest()[:16])

    def __setattr__(self, key, value):                                   # noqa: D401
        raise AttributeError("Flags is immutable")

    def __getattr__(self, key):
        try:
            return object.__getattribute__(self, "values")[key]
        except KeyError:
            raise AttributeError(key) from None

    @property
    def is_default(self) -> bool:
        return self.values == DEFAULTS

    def describe(self) -> Dict[str, Any]:
        # `source` is reported as the file NAME only: a full path can carry a user name
        return {"flags_version": FLAGS_VERSION, "values": dict(self.values),
                "fingerprint": self.fingerprint, "status": self.status,
                "source": os.path.basename(self.source) if self.source else None,
                "errors": list(self.errors)}


def _validate(doc: Any) -> List[str]:
    errors: List[str] = []
    if not isinstance(doc, dict):
        return ["the file is not a JSON object"]
    if doc.get("schema") != FLAGS_VERSION:
        errors.append(f"schema must be {FLAGS_VERSION!r}, found {doc.get('schema')!r}")
    extra = sorted(set(doc) - {"schema", "flags", "comment"})
    if extra:
        errors.append(f"unknown top-level keys {extra}")
    flags = doc.get("flags", {})
    if not isinstance(flags, dict):
        return errors + ["`flags` must be an object"]
    unknown = sorted(set(flags) - set(DEFAULTS))
    if unknown:
        errors.append(f"unknown flags {unknown}")
    if "court_policy" in flags and flags["court_policy"] not in COURT_POLICIES:
        errors.append(f"court_policy must be one of {list(COURT_POLICIES)}, "
                      f"found {flags['court_policy']!r}")
    for k in BOOLEAN_FLAGS:
        if k in flags and not isinstance(flags[k], bool):
            errors.append(f"{k} must be a JSON boolean, found {flags[k]!r}")
    return errors


def load(path: Optional[str] = None) -> Flags:
    """Read and validate one flags file. Never raises; an error yields every default."""
    chosen = path or os.environ.get(ENV) or DEFAULT_PATH
    if not os.path.exists(chosen):
        if path or os.environ.get(ENV):
            # a NAMED file that is missing is an error, not a silent default
            return Flags(DEFAULTS, chosen, STATUS_FAIL_SAFE, ["the named flags file is missing"])
        return Flags(DEFAULTS, chosen, STATUS_NO_FILE)
    try:
        with open(chosen, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        return Flags(DEFAULTS, chosen, STATUS_FAIL_SAFE,
                     [f"unreadable: {type(exc).__name__}"])
    errors = _validate(doc)
    if errors:
        return Flags(DEFAULTS, chosen, STATUS_FAIL_SAFE, errors)
    return Flags({**DEFAULTS, **doc.get("flags", {})}, chosen, STATUS_LOADED)


_LOCK = threading.Lock()
_FROZEN: Optional[Flags] = None


def current() -> Flags:
    """The process-wide snapshot, read on first use and then fixed (see module docstring)."""
    global _FROZEN
    with _LOCK:
        if _FROZEN is None:
            _FROZEN = load()
        return _FROZEN


def reload(path: Optional[str] = None) -> Flags:
    """Re-read the flags (tests, or an in-process restart). Returns the new snapshot."""
    global _FROZEN
    with _LOCK:
        _FROZEN = load(path)
        return _FROZEN


def override_for_tests(values: Optional[Dict[str, Any]]) -> Flags:
    """Install an in-memory snapshot (validated like a file); None restores the file's."""
    global _FROZEN
    with _LOCK:
        if values is None:
            _FROZEN = load()
            return _FROZEN
        doc = {"schema": FLAGS_VERSION, "flags": dict(values)}
        errors = _validate(doc)
        _FROZEN = (Flags(DEFAULTS, "<test>", STATUS_FAIL_SAFE, errors) if errors
                   else Flags({**DEFAULTS, **values}, "<test>", STATUS_LOADED))
        return _FROZEN
