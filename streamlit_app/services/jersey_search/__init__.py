"""Jersey number search. A number identifies a track, never a person."""
from streamlit_app.services.jersey_search import jersey_number_resolver as resolver
from streamlit_app.services.jersey_search import jersey_search_service as service
from streamlit_app.services.jersey_search import number_conflict as conflict
from streamlit_app.services.jersey_search import number_evidence as evidence

MEASURED = evidence.MEASURED
AMBIGUOUS = evidence.AMBIGUOUS
CONFLICTED = evidence.CONFLICTED
UNAVAILABLE = evidence.UNAVAILABLE
NOT_APPLICABLE = evidence.NOT_APPLICABLE
JERSEY_STATUSES = evidence.JERSEY_STATUSES
MIN_OBSERVATIONS = evidence.MIN_OBSERVATIONS
MIN_AGREEMENT = evidence.MIN_AGREEMENT
MIN_CONFIDENCE = evidence.MIN_CONFIDENCE
EVIDENCE_RULE = evidence.EVIDENCE_RULE
NO_NUMBER_MESSAGE = evidence.NO_NUMBER_MESSAGE
NOT_ZERO = evidence.NOT_ZERO
resolve_observations = evidence.resolve_observations

SINGLE_TRACK = conflict.SINGLE_TRACK
MULTIPLE_TRACKS = conflict.MULTIPLE_TRACKS
NO_TRACK = conflict.NO_TRACK
resolve_matches = conflict.resolve_matches

resolve = resolver.resolve
all_numbers = service.all_numbers
search = service.search
shirt_color_of_number = service.shirt_color_of_number
number_in = service.number_in
lines = service.lines
DISCLAIMER = service.DISCLAIMER
