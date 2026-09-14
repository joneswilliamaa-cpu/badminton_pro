"""Comparability: whether two measurements may be set beside each other."""
from streamlit_app.services.comparability import comparability_models as models
from streamlit_app.services.comparability import comparability_rules as rules
from streamlit_app.services.comparability import comparability_service as service

COMPARABLE = models.COMPARABLE
LIMITED_COMPARABILITY = models.LIMITED_COMPARABILITY
NOT_COMPARABLE = models.NOT_COMPARABLE
POLICY_NOT_LOCKED = models.POLICY_NOT_LOCKED
STATUSES = models.STATUSES
display = models.display

compare = service.compare
compare_all = service.compare_all
rankable = service.rankable
SERVICE_VERSION = service.SERVICE_VERSION

METRIC_CONDITIONS = rules.METRIC_CONDITIONS
policy_limits = rules.policy_limits
limits_declared = rules.limits_declared
condition_diagnostics = rules.condition_diagnostics
ratio = rules.ratio
difference = rules.difference
