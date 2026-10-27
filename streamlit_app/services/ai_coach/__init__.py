"""
AI Coach: a presentation layer that explains existing measurements.

It computes nothing, modifies nothing, and never answers a question the pipeline has no
evidence for. When the model cannot be used or its answer cannot be verified, the reader
gets the deterministic report rather than an error.
"""
from streamlit_app.services.ai_coach import chart_context as charts
from streamlit_app.services.ai_coach import coach_context as context
from streamlit_app.services.ai_coach import coach_fallback as fallback
from streamlit_app.services.ai_coach import coach_questions as questions
from streamlit_app.services.ai_coach import insight_engine as engine
from streamlit_app.services.ai_coach import insight_rules as rules
from streamlit_app.services.ai_coach import insight_templates as templates
from streamlit_app.services.ai_coach import metric_interpreter as interpreter
from streamlit_app.services.ai_coach import response_validator as rewrite_validator
from streamlit_app.services.ai_coach import coach_prompt as prompt
from streamlit_app.services.ai_coach import coach_response as response
from streamlit_app.services.ai_coach import coach_service as service
from streamlit_app.services.ai_coach import coaching_modes as modes
from streamlit_app.services.ai_coach import event_facts as events
from streamlit_app.services.ai_coach import coaching_validator as validator
from streamlit_app.services.ai_coach import limitations as limits
from streamlit_app.services.ai_coach import recommendation_guard as guard

# ---- modes
MOVEMENT_COACH = modes.MOVEMENT_COACH
PLAYER_COMPARISON_COACH = modes.PLAYER_COMPARISON_COACH
DATA_EXPLANATION_COACH = modes.DATA_EXPLANATION_COACH
COURT_MOVEMENT_COACH = modes.COURT_MOVEMENT_COACH
LIMITATIONS_COACH = modes.LIMITATIONS_COACH
MATCH_EVENTS_COACH = modes.MATCH_EVENTS_COACH
REFUSED = modes.REFUSED
MODES = modes.MODES
MODE_PURPOSE = modes.MODE_PURPOSE
classify = modes.classify

# ---- model
DECLARED_MODEL = service.DECLARED_MODEL
DECLARED_DIGEST = service.DECLARED_DIGEST
DECLARED_QUANTIZATION = service.DECLARED_QUANTIZATION
MODEL_ABSENT = service.MODEL_ABSENT
MODEL_IDENTITY_MISMATCH = service.MODEL_IDENTITY_MISMATCH
MODEL_READY = service.MODEL_READY
model_state = service.model_state
ask = service.ask
SERVICE_VERSION = service.SERVICE_VERSION

# ---- context
CONTEXT_VERSION = context.CONTEXT_VERSION
PERMITTED_METRICS = context.PERMITTED_METRICS
FORBIDDEN_KEYS = context.FORBIDDEN_KEYS
build_context = context.build
comparison_block = context.comparison_block
numeric_values = context.numeric_values
permitted_labels = context.permitted_labels
audit_context = context.audit

# ---- prompt
SYSTEM_PROMPT = prompt.SYSTEM_PROMPT
PROMPT_VERSION = prompt.PROMPT_VERSION
render_context = prompt.render_context
build_prompt = prompt.build

# ---- validation
validate = validator.validate
check_numbers = validator.check_numbers
check_attribution = validator.check_attribution
check_entities = validator.check_entities
check_missing_data = validator.check_missing_data
VALIDATOR_VERSION = validator.VALIDATOR_VERSION

# ---- guard
PROHIBITED = guard.PROHIBITED
guard_check = guard.check
guard_hits = guard.hits

# ---- response
structure = response.structure
deterministic = response.deterministic
SOURCE_MODEL = response.SOURCE_MODEL
SOURCE_FALLBACK = response.SOURCE_FALLBACK

# ---- limitations
collect_limitations = limits.collect
validation_sentence = limits.validation_sentence
NOT_VALIDATED = limits.NOT_VALIDATED
NOT_ABILITY = limits.NOT_ABILITY
NOT_ZERO = limits.NOT_ZERO

# ---- insight engine (facts first, model second)
build_insights = engine.build
insight_cards = engine.insight_cards
match_summary = engine.match_summary
ENGINE_VERSION = engine.ENGINE_VERSION
player_facts = rules.player_facts
comparison_facts = rules.comparison_facts
court_facts = rules.court_facts
match_facts = rules.match_facts
quality_facts = rules.quality_facts
CLOSING = templates.CLOSING
COMPARATIVE = templates.COMPARATIVE
QUALITY_NOTES = templates.QUALITY_NOTES

# ---- metric interpretation
interpret = interpreter.interpret
metric_card = interpreter.card
explain_status = interpreter.explain_status
INTERPRETATIONS = interpreter.INTERPRETATIONS

# ---- suggestions
suggest_questions = questions.suggest
questions_by_category = questions.by_category

# ---- rewrite validation
validate_rewrite = rewrite_validator.validate_rewrite
check_no_added_numbers = rewrite_validator.check_no_added_numbers
check_no_dropped_numbers = rewrite_validator.check_no_dropped_numbers
check_units_preserved = rewrite_validator.check_units_preserved
check_no_new_entities = rewrite_validator.check_no_new_entities

# ---- fallback and sources
build_fallback = fallback.build
from_model = fallback.from_model
SOURCE_DETERMINISTIC = fallback.SOURCE_DETERMINISTIC
SOURCE_LANGUAGE_LAYER = fallback.SOURCE_MODEL
FALLBACK_REASONS = fallback.REASONS

# ---- chart linking
chart_from_answer = charts.from_answer
chart_button_label = charts.button_label
highlight_players = charts.highlight_players
highlight_comparison = charts.highlight_comparison
highlight_court_positions = charts.highlight_court_positions
CHART_ACTIONS = charts.ACTIONS

# ---- the insight-first entry point
coach = service.coach
DATA_MODE = service.DATA_MODE
COACH_MODE = service.COACH_MODE
REWRITE_PROMPT = prompt.REWRITE_PROMPT
build_rewrite_prompt = prompt.build_rewrite
