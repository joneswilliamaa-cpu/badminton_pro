"""Identity mapping: video-scoped track identity from appearance evidence."""
from streamlit_app.services.identity_mapping import appearance_matcher as matcher
from streamlit_app.services.identity_mapping import identity_evidence as evidence
from streamlit_app.services.identity_mapping import identity_mapping_service as service
from streamlit_app.services.identity_mapping import identity_scope as scope
from streamlit_app.services.identity_mapping import track_identity_models as models

TRACK_ONLY = models.TRACK_ONLY
APPEARANCE_RESOLVED = models.APPEARANCE_RESOLVED
NUMBER_RESOLVED = models.NUMBER_RESOLVED
AMBIGUOUS = models.AMBIGUOUS
CONFLICTED = models.CONFLICTED
UNAVAILABLE = models.UNAVAILABLE
IDENTITY_STATUSES = models.IDENTITY_STATUSES
STATUS_MEANING = models.STATUS_MEANING
NOT_A_PERSON = models.NOT_A_PERSON
APPEARANCE_ATTRIBUTES = models.APPEARANCE_ATTRIBUTES
DESCRIPTOR_KIND = models.DESCRIPTOR_KIND
DESCRIPTOR_ALLOWED = models.DESCRIPTOR_ALLOWED
DESCRIPTOR_PROHIBITED = models.DESCRIPTOR_PROHIBITED
DESCRIPTOR_NOTE = models.DESCRIPTOR_NOTE
display_name = models.display_name

player_key = scope.player_key
split_key = scope.split_key
bare_lookup = scope.bare_lookup
belongs_to = scope.belongs_to
record_video_id = scope.record_video_id
ScopeError = scope.ScopeError
CROSS_VIDEO_RECORD = scope.CROSS_VIDEO_RECORD
BARE_TRACK_LOOKUP = scope.BARE_TRACK_LOOKUP
UNSCOPED_RECORD = scope.UNSCOPED_RECORD
MISSING_VIDEO_ID = scope.MISSING_VIDEO_ID

attribute = evidence.attribute
all_attributes = evidence.all_attributes
crops = evidence.crops
representative_crop = evidence.representative_crop
descriptor = evidence.descriptor
CROP_SELECTION_RULE = evidence.CROP_SELECTION_RULE

mapping = service.mapping
scoped_records = service.scoped_records
to_mapping = service.to_mapping
by_key = service.by_key
by_track = service.by_track

similarity = matcher.similarity
rank_similar = matcher.rank_similar
merge_across_videos = matcher.merge_across_videos
IdentityClaimRefused = matcher.IdentityClaimRefused
SIMILARITY_NOT_IDENTITY = matcher.SIMILARITY_NOT_IDENTITY
