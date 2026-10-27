"""
The switch for the experimental nine-class stroke path on the dashboard's FLAGGED route
(`stroke_classification_config/1`). DISABLED by default; every doubt means disabled.

    config/stroke_classification.json          (env override STROKE_CLASSIFICATION_CONFIG)
    {"schema": "stroke_classification_config/1", "enabled": false, "checkpoint": null,
     "abstain_below_confidence": null, "contact_source": "auto"}

    enabled                    bool; anything else is invalid -> disabled
    checkpoint                 null, or a repository-relative path to a NINE-class checkpoint
                               (never a 12-class BFMD one: refused by name). Null = UNTRAINED:
                               every stroke abstains with the reason.
    abstain_below_confidence   null (no confidence-based abstention), or a number in (0, 1)
                               that the OWNER chose on approved development data
    contact_source             "auto" (the event detector's events when present, else the
                               served contacts), "detector", or "served"

A missing file is DEFAULT_NO_FILE (disabled); an unreadable or invalid file is
CONFIG_ERROR_FAIL_SAFE (disabled). Read once per process, like the other contact switches.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from typing import Any, Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCHEMA = "stroke_classification_config/1"
DEFAULT_PATH = os.path.join(ROOT, "config", "stroke_classification.json")
ENV = "STROKE_CLASSIFICATION_CONFIG"
CONTACT_SOURCES = ("auto", "detector", "served")

STATUS_NO_FILE = "DEFAULT_NO_FILE"
STATUS_LOADED = "LOADED"
STATUS_FAIL_SAFE = "CONFIG_ERROR_FAIL_SAFE"

DEFAULT = {"schema": SCHEMA, "enabled": False, "checkpoint": None,
           "abstain_below_confidence": None, "contact_source": "auto"}


class StrokeConfig:
    __slots__ = ("values", "status", "errors", "source_sha256")

    def __init__(self, values: Dict[str, Any], status: str, errors=None,
                 source_sha256: Optional[str] = None):
        self.values = dict(values)
        self.status = status
        self.errors = list(errors or [])
        self.source_sha256 = source_sha256

    @property
    def enabled(self) -> bool:
        return bool(self.values.get("enabled")) and self.status == STATUS_LOADED

    def describe(self) -> Dict[str, Any]:
        return {"schema": SCHEMA, "status": self.status, "enabled": self.enabled,
                "checkpoint_configured": self.values.get("checkpoint") is not None,
                "abstain_below_confidence": self.values.get("abstain_below_confidence"),
                "contact_source": self.values.get("contact_source"),
                "errors": self.errors}

    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(self.values, sort_keys=True, default=str)
                              .encode("utf-8")).hexdigest()[:16]


def validate(doc: Any):
    errs = []
    if not isinstance(doc, dict):
        return ["not a JSON object"]
    if doc.get("schema") != SCHEMA:
        errs.append("schema must be %r" % SCHEMA)
    extra = sorted(set(doc) - set(DEFAULT))
    if extra:
        errs.append("unknown key(s) %s" % extra)
    if not isinstance(doc.get("enabled"), bool):
        errs.append("enabled must be true or false")
    ck = doc.get("checkpoint")
    if ck is not None and (not isinstance(ck, str) or os.path.isabs(ck) or ".." in ck
                           or not ck.strip()):
        errs.append("checkpoint must be null or a repository-relative path")
    th = doc.get("abstain_below_confidence")
    if th is not None and (isinstance(th, bool) or not isinstance(th, (int, float))
                           or not 0.0 < float(th) < 1.0):
        errs.append("abstain_below_confidence must be null or in (0, 1)")
    if doc.get("contact_source", "auto") not in CONTACT_SOURCES:
        errs.append("contact_source must be one of %s" % (CONTACT_SOURCES,))
    return errs


def load(path: Optional[str] = None) -> StrokeConfig:
    path = path or os.environ.get(ENV) or DEFAULT_PATH
    if not os.path.exists(path):
        return StrokeConfig(DEFAULT, STATUS_NO_FILE)
    try:
        raw = open(path, "rb").read()
        doc = json.loads(raw.decode("utf-8"))
    except Exception as exc:                                           # noqa: BLE001
        return StrokeConfig(DEFAULT, STATUS_FAIL_SAFE, ["unreadable: %s" % type(exc).__name__])
    errs = validate(doc)
    if errs:
        return StrokeConfig(DEFAULT, STATUS_FAIL_SAFE, errs)
    return StrokeConfig({**DEFAULT, **doc}, STATUS_LOADED,
                        source_sha256=hashlib.sha256(raw).hexdigest()[:16])


_LOCK = threading.Lock()
_CURRENT: Optional[StrokeConfig] = None


def current() -> StrokeConfig:
    global _CURRENT
    with _LOCK:
        if _CURRENT is None:
            _CURRENT = load()
        return _CURRENT


def override_for_tests(values: Optional[Dict[str, Any]]) -> StrokeConfig:
    """None restores the shipped file; a dict installs a validated configuration."""
    global _CURRENT
    with _LOCK:
        if values is None:
            _CURRENT = load()
        else:
            doc = {**DEFAULT, **values}
            errs = validate(doc)
            _CURRENT = StrokeConfig(DEFAULT, STATUS_FAIL_SAFE, errs) if errs \
                else StrokeConfig(doc, STATUS_LOADED)
        return _CURRENT


def checkpoint_path(cfg: StrokeConfig) -> Optional[str]:
    ck = cfg.values.get("checkpoint")
    return os.path.join(ROOT, ck) if ck else None


def cache_key_part(cfg: Optional[StrokeConfig] = None) -> Dict[str, Any]:
    """Everything about the stroke path that can change a flagged result. No path."""
    from src.stroke import feature_builder as FB
    from src.stroke_temporal import classifier as CL
    from src.stroke_temporal import labels as LB
    from src.stroke_temporal import window_evidence as WE
    cfg = cfg or current()
    part = {"schema": SCHEMA, "status": cfg.status, "enabled": cfg.enabled,
            "config_fingerprint": cfg.fingerprint(),
            "versions": {"classifier": CL.CLASSIFIER_VERSION,
                         "result": "stroke_inference_result/1",
                         "adapter": "stroke_contact_adapter/1",
                         "feature_schema": FB.SCHEMA_VERSION,
                         "validity": WE.VALIDITY_VERSION,
                         "window_evidence": WE.WINDOW_EVIDENCE_VERSION,
                         "taxonomy": LB.TAXONOMY_VERSION},
            "checkpoint_sha256": None}
    path = checkpoint_path(cfg) if cfg.enabled else None
    if path and os.path.exists(path):
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        part["checkpoint_sha256"] = h.hexdigest()
    elif path:
        part["checkpoint_sha256"] = "MISSING"
    return part
