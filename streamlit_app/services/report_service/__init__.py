"""
Deterministic reporting: the layer that turns evidence into sentences without a model.

    LLM EXPLAINS EVIDENCE.  DETERMINISTIC LOGIC COMPARES EVIDENCE.

`comparison()` is the new five-case engine in `comparison_report`. The rest of the
reading helpers - cards, insights, limitations, court points, match sections - keep the
names they already had, so every existing caller and test continues to work against the
same API while the comparison underneath is rebuilt.
"""
from __future__ import annotations

from streamlit_app.services.report_service import availability_report as availability_mod
from streamlit_app.services.report_service import comparison_report as comparison_mod
from streamlit_app.services.report_service import formatters as formatters
from streamlit_app.services.report_service import legacy as _legacy
from streamlit_app.services.report_service import missing_data as missing_data
from streamlit_app.services.report_service import movement_report as movement_mod
from streamlit_app.services.report_service import player_report as player_mod
from streamlit_app.services.report_service import quality_report_service as quality
from streamlit_app.services.report_service import report_service as _orchestrator

# ---- naming and formatting
PUBLIC_METRICS = formatters.PUBLIC_METRICS
COMPARABLE_METRICS = formatters.COMPARABLE_METRICS
pretty_name = formatters.pretty_name
player_name = formatters.player_name
display_name = formatters.display_name
public_name = formatters.public_name
is_internal_name = formatters.is_internal_name
format_value = formatters.format_value
format_difference = formatters.format_difference
measurement = formatters.measurement

# ---- missing data
NOT_AVAILABLE = missing_data.NOT_AVAILABLE
STATUS_MESSAGES = missing_data.STATUS_MESSAGES
AVAILABLE_STATUSES = missing_data.AVAILABLE_STATUSES
explain = missing_data.explain
is_available = missing_data.is_available
is_measured_zero = missing_data.is_measured_zero
display_or_absence = missing_data.display_or_absence

# ---- comparison engine
comparison = comparison_mod.compare
compare_metric = comparison_mod.compare_metric
availability_statement = comparison_mod.availability_statement
metric_across = comparison_mod.metric_across
AVAILABILITY_DISCLAIMER = comparison_mod.AVAILABILITY_DISCLAIMER
LIMITATION = comparison_mod.LIMITATION
CASE_BOTH_MEASURED = comparison_mod.CASE_BOTH_MEASURED
CASE_ONE_MEASURED = comparison_mod.CASE_ONE_MEASURED
CASE_NEITHER_MEASURED = comparison_mod.CASE_NEITHER_MEASURED
CASE_EQUAL = comparison_mod.CASE_EQUAL

# ---- other deterministic reports
rank = movement_mod.rank
player_metrics = player_mod.player_metrics
data_availability = availability_mod.availability

# ---- routing
DETERMINISTIC_INTENTS = _orchestrator.DETERMINISTIC_INTENTS
is_deterministic = _orchestrator.is_deterministic
metric_from_question = _orchestrator.metric_from_question
generate = _orchestrator.generate
SERVICE_VERSION = _orchestrator.SERVICE_VERSION

# ---- reading helpers carried over unchanged
readable = _legacy.readable
tracking_quality = _legacy.tracking_quality
QUALITY_RULE = _legacy.QUALITY_RULE
player_card = _legacy.player_card
all_cards = _legacy.all_cards
insights = _legacy.insights
limitations = _legacy.limitations
court_points = _legacy.court_points
llm_payload = _legacy.llm_payload
LLM_INSTRUCTIONS = _legacy.LLM_INSTRUCTIONS
match_overview = _legacy.match_overview
match_insights = _legacy.match_insights
event_section = _legacy.event_section
CARD_FACE = _legacy.CARD_FACE
COMPARISON_ROWS = _legacy.COMPARISON_ROWS
MATCH_TILES = _legacy.MATCH_TILES
PUBLIC_UNITS = _legacy.PUBLIC_UNITS
PUBLIC_METRIC_NAMES = _legacy.PUBLIC_METRIC_NAMES
WHY_UNAVAILABLE = _legacy.WHY_UNAVAILABLE

# ---- quality-aware reports
quality_comparison = quality.comparison
quality_metric_comparison = quality.metric_comparison
quality_ranking = quality.ranking
quality_table = quality.quality_table
DISTINCTION = quality.DISTINCTION
DISTINCTION_RULE = quality.DISTINCTION_RULE
