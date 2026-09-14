"""Natural player references: appearance descriptions to video-scoped tracks."""
from streamlit_app.services.player_reference import appearance_label as labels
from streamlit_app.services.player_reference import appearance_report as reports
from streamlit_app.services.player_reference import reference_models as models
from streamlit_app.services.player_reference import reference_resolver as resolver

RESOLVED = models.RESOLVED
AMBIGUOUS = models.AMBIGUOUS
UNAVAILABLE = models.UNAVAILABLE
CROSS_VIDEO_RECORD_REJECTED = models.CROSS_VIDEO_RECORD_REJECTED
APPEARANCE_NOT_AVAILABLE = models.APPEARANCE_NOT_AVAILABLE
AMBIGUOUS_REFERENCE = models.AMBIGUOUS_REFERENCE
NO_REFERENCE = models.NO_REFERENCE
REFERENCE_STATUSES = models.REFERENCE_STATUSES
MESSAGES = models.MESSAGES
COLOR_GLYPHS = models.COLOR_GLYPHS
APPEARANCE_IS_NOT_IDENTITY = models.APPEARANCE_IS_NOT_IDENTITY
NOT_ABILITY = models.NOT_ABILITY
message = models.message

label_for = labels.label_for
labels_for = labels.labels_for
label_index = labels.label_index
chart_label = labels.chart_label
color_tally = labels.color_tally
relabel_series = labels.relabel_series

extract_reference = resolver.extract_reference
resolve = resolver.resolve
resolve_pair = resolver.resolve_pair
inherit = resolver.inherit
is_pronoun_reference = resolver.is_pronoun_reference

performance = reports.performance
comparison = reports.comparison
