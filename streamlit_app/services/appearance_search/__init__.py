"""Appearance search: find video-scoped tracks by measured clothing colour."""
from streamlit_app.services.appearance_search import appearance_query_parser as parser
from streamlit_app.services.appearance_search import appearance_search_service as service
from streamlit_app.services.appearance_search import color_resolver as colors
from streamlit_app.services.appearance_search import search_models as models

COLORS = colors.COLORS
COLOR_SYNONYMS = colors.COLOR_SYNONYMS
VAGUE_COLOR_WORDS = colors.VAGUE_COLOR_WORDS
GARMENT_WORDS = colors.GARMENT_WORDS
NON_COLOR_STATES = colors.NON_COLOR_STATES
resolve_color = colors.resolve_color
resolve_garment = colors.resolve_garment
AMBIGUOUS_QUERY = colors.AMBIGUOUS_QUERY

FOUND_ONE = models.FOUND_ONE
FOUND_MANY = models.FOUND_MANY
NO_MATCH = models.NO_MATCH
ATTRIBUTE_UNAVAILABLE = models.ATTRIBUTE_UNAVAILABLE
NO_APPEARANCE_DATA = models.NO_APPEARANCE_DATA
SEARCH_STATUSES = models.SEARCH_STATUSES
APPEARANCE_DISCLAIMER = models.APPEARANCE_DISCLAIMER

parse = parser.parse
is_appearance_question = parser.is_appearance_question
search = service.search
search_question = service.search_question
lines = service.lines
ATTRIBUTE_LABELS = service.ATTRIBUTE_LABELS
