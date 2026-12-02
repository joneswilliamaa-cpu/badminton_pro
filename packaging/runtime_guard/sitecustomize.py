"""
Runtime model guard for the production image. Python imports this file automatically
(`sitecustomize`) in every process whose PYTHONPATH includes this folder; the Dockerfile sets
PYTHONPATH and BADMINTON_DEPLOYMENT_MODE=commercial_production, so the dashboard and every child
process are covered. It does nothing in development (the mode when the variable is unset).

The policy and its enforcement live in src/asset_governance/model_policy.py and model_guard.py.
"""
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from src.asset_governance import model_policy as _MP          # noqa: E402

_MODE = _MP.resolve_mode()
if _MODE != _MP.DEVELOPMENT:
    from src.asset_governance import model_guard as _MG       # noqa: E402
    _st = _MG.install(_MODE, _MP.REGISTRY, os.environ.get("MODEL_GUARD_LOG"))
    if os.environ.get("MODEL_GUARD_QUIET") != "1":
        sys.stderr.write("[model-policy] mode %s: %s\n" % (_MODE, _st.get("summary")))
