"""
Within-video visual disambiguation: temporary references to tracked objects.

Nothing here is identity. A descriptor names one tracked object inside one video, for
the length of one conversation, and means nothing outside it.
"""
from streamlit_app.services.visual_descriptor import composite_resolver as composite
from streamlit_app.services.visual_descriptor import court_position_descriptor as court
from streamlit_app.services.visual_descriptor import descriptor_service as service
from streamlit_app.services.visual_descriptor import selection_context as selection

# ---- court position
LEFT = court.LEFT
RIGHT = court.RIGHT
FRONT = court.FRONT
BACK = court.BACK
CENTER = court.CENTER
AMBIGUOUS = court.AMBIGUOUS
UNAVAILABLE = court.UNAVAILABLE
POSITIONS = court.POSITIONS
DESCRIPTOR_RULE = court.DESCRIPTOR_RULE
NOT_A_HABIT = court.NOT_A_HABIT
DOMINANCE_FRACTION = court.DOMINANCE_FRACTION
MIN_SAMPLES = court.MIN_SAMPLES
COURT_WIDTH_M = court.COURT_WIDTH_M
COURT_LENGTH_M = court.COURT_LENGTH_M
describe_position = court.describe
position_sentence = court.sentence
points_by_track = court.points_by_track

# ---- descriptor ladder
LEVEL_SHIRT = service.LEVEL_SHIRT
LEVEL_SHIRT_SHORTS = service.LEVEL_SHIRT_SHORTS
LEVEL_SHIRT_SHORTS_COURT = service.LEVEL_SHIRT_SHORTS_COURT
LEVEL_TRACK_ID = service.LEVEL_TRACK_ID
LEVEL_NAMES = service.LEVEL_NAMES
TEMPORARY_REFERENCE = service.TEMPORARY_REFERENCE
POSITION_LABEL = service.POSITION_LABEL
signature = service.signature
render = service.render
describe_all = service.describe_all
candidate_card = service.candidate_card

# ---- composite references
parse = composite.parse
resolve = composite.resolve

# ---- explicit selection
STATE_KEY = selection.STATE_KEY
ACTIVE = selection.ACTIVE
NO_SELECTION = selection.NO_SELECTION
CLEARED_VIDEO_CHANGED = selection.CLEARED_VIDEO_CHANGED
CLEARED_ANALYSIS_CHANGED = selection.CLEARED_ANALYSIS_CHANGED
video_scope = selection.video_scope
select = selection.select
current_selection = selection.current
resolve_with_selection = selection.resolve_with_selection
