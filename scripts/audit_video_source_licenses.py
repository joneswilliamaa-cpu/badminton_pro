"""
Rights audit for publicly-licensed badminton video candidates.

    python scripts/audit_video_source_licenses.py

WHAT THIS IS
    A record of licenses READ FROM AUTHORITATIVE SOURCES on 2026-09-26, plus a derivation of
    each candidate's production eligibility from those readings. The five criteria are
    evaluated per candidate; a candidate is RIGHTS_CLEARED only when all five pass.

WHY STATUSES ARE DERIVED, NOT WRITTEN DOWN
    Every final_status here is computed from the recorded license facts by `evaluate()`. If a
    status could be typed in directly it could also be typed in wrongly, and a hand-asserted
    RIGHTS_CLEARED is exactly the failure this pipeline exists to prevent.

THE RULE THAT DECIDES ALMOST EVERYTHING
    A copyright licence is not a consent form. CC BY 4.0 section 2(b)(1) says so in terms:

        "Moral rights, such as the right of integrity, are not licensed under this Public
         License, nor are publicity, privacy, and/or other similar personality rights"

    and section 1(7) limits the Licensed Rights to "all Copyright and Similar Rights". So no
    CC licence - CC0 included - conveys the depicted players' personality rights. For footage
    of identifiable players intended for commercial deployment, criterion 5 cannot be
    satisfied by the licence, only by the participants.

NEVER INFER PASS FROM SILENCE
    Pixabay and Pexels say nothing about ML training. Silence is UNKNOWN, not permission.
    Coverr is the counter-example that proves the point: it says so explicitly, and forbids it.
"""
from __future__ import annotations

import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

AUDIT_DATE = "2026-09-26"
LICENSES_OUT = os.path.join(ROOT, "config", "video_source_licenses.json")
INVENTORY_OUT = os.path.join(ROOT, "data", "production", "metadata",
                             "video_acquisition_inventory.json")

PASS, FAIL, UNKNOWN = "PASS", "FAIL", "UNKNOWN"
RIGHTS_CLEARED = "RIGHTS_CLEARED"
LICENSE_BLOCKED = "LICENSE_BLOCKED"
NEEDS_REVIEW = "NEEDS_HUMAN_RIGHTS_REVIEW"

NINE_CLASSES = ("Smash", "Drop", "Clear", "Drive", "Lift", "Net Shot",
                "High Serve", "Flick Serve", "Low Serve")
POSSIBLE, LIKELY, NOT_OBSERVED = "POSSIBLE", "LIKELY", "NOT_OBSERVED"

# --------------------------------------------------------------- licence rule table
# What each licence grants on the COPYRIGHT axis. None of them grants personality rights.
LICENSE_RULES = {
    "CC0 1.0": {
        "commercial_use": True, "derivative_use": True, "ml_training": PASS,
        "commercial_deployment": PASS, "third_party_annotation": PASS,
        "url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "note": ("a public-domain dedication: the broadest copyright grant available, with no "
                 "attribution condition. Still silent on personality rights."),
    },
    "Public Domain Mark 1.0": {
        "commercial_use": True, "derivative_use": True, "ml_training": PASS,
        "commercial_deployment": PASS, "third_party_annotation": PASS,
        "url": "https://creativecommons.org/publicdomain/mark/1.0/",
        "note": ("asserts the work is already out of copyright. Carries no copyright "
                 "restriction at all - but the assertion is territorial: 'public domain in "
                 "its country of origin' is not automatically public domain everywhere."),
    },
    "CC BY 3.0": {
        "commercial_use": True, "derivative_use": True, "ml_training": PASS,
        "commercial_deployment": PASS, "third_party_annotation": PASS,
        "url": "https://creativecommons.org/licenses/by/3.0/",
        "note": ("commercial use and derivatives permitted; attribution is a condition that "
                 "must be carried into any derivative, including a training corpus."),
    },
    "CC BY 4.0": {
        "commercial_use": True, "derivative_use": True, "ml_training": PASS,
        "commercial_deployment": PASS, "third_party_annotation": PASS,
        "url": "https://creativecommons.org/licenses/by/4.0/",
        "note": "as CC BY 3.0, with clearer wording on the excluded personality rights.",
    },
    "CC BY-SA 3.0": {
        "commercial_use": True, "derivative_use": True, "ml_training": PASS,
        "commercial_deployment": UNKNOWN, "third_party_annotation": PASS,
        "url": "https://creativecommons.org/licenses/by-sa/3.0/",
        "note": ("share-alike. Commercial use is permitted, but an adaptation must be "
                 "released under the same licence. Whether a model trained on the footage is "
                 "an 'adaptation' is unsettled, and getting it wrong would oblige us to "
                 "licence the production model under CC BY-SA. Recorded as UNKNOWN for "
                 "deployment rather than guessed either way."),
    },
    "CC BY-SA 3.0 nl": {
        "commercial_use": True, "derivative_use": True, "ml_training": PASS,
        "commercial_deployment": UNKNOWN, "third_party_annotation": PASS,
        "url": "https://creativecommons.org/licenses/by-sa/3.0/nl/",
        "note": "the Dutch port of CC BY-SA 3.0; same share-alike concern for deployment.",
    },
    "CC BY-SA 4.0": {
        "commercial_use": True, "derivative_use": True, "ml_training": PASS,
        "commercial_deployment": UNKNOWN, "third_party_annotation": PASS,
        "url": "https://creativecommons.org/licenses/by-sa/4.0/",
        "note": "same share-alike concern for deployment.",
    },
    "CC BY-NC 4.0": {
        "commercial_use": False, "derivative_use": True, "ml_training": FAIL,
        "commercial_deployment": FAIL, "third_party_annotation": UNKNOWN,
        "url": "https://creativecommons.org/licenses/by-nc/4.0/",
        "note": "NonCommercial. Disqualifying for a commercial production model.",
    },
    "CC BY-NC-ND 4.0": {
        "commercial_use": False, "derivative_use": False, "ml_training": FAIL,
        "commercial_deployment": FAIL, "third_party_annotation": FAIL,
        "url": "https://creativecommons.org/licenses/by-nc-nd/4.0/",
        "note": "NonCommercial and NoDerivatives. Disqualifying twice over.",
    },
    "Pixabay Content License": {
        "commercial_use": True, "derivative_use": True, "ml_training": UNKNOWN,
        "commercial_deployment": UNKNOWN, "third_party_annotation": UNKNOWN,
        "url": "https://pixabay.com/service/license-summary/",
        "note": ("read on 2026-09-26: permits free use and modification, forbids selling or "
                 "distributing content 'on a Standalone basis', and says NOTHING about ML "
                 "training or datasets. Silence is UNKNOWN. It also disclaims consent: "
                 "'It is your responsibility to check whether you require the consent of a "
                 "third party or a license'. The standalone-distribution bar is why "
                 "third-party annotation upload is UNKNOWN too."),
    },
    "Pexels License": {
        "commercial_use": True, "derivative_use": True, "ml_training": UNKNOWN,
        "commercial_deployment": UNKNOWN, "third_party_annotation": UNKNOWN,
        "url": "https://www.pexels.com/license/",
        "note": ("read on 2026-09-26: 'free to use', modification permitted, and NOTHING "
                 "about AI training or datasets. Silence is UNKNOWN. It forbids redistributing "
                 "on 'other stock photo or wallpaper platforms' and grants no model release."),
    },
    "Coverr License": {
        "commercial_use": True, "derivative_use": True, "ml_training": FAIL,
        "commercial_deployment": FAIL, "third_party_annotation": FAIL,
        "url": "https://coverr.co/license",
        "note": ("read on 2026-09-26 and it is the decisive counter-example to inferring "
                 "permission from permissiveness. Commercial use is free and modification is "
                 "allowed, but it PROHIBITS 'Using videos or music from Coverr.co for "
                 "training AI algorithms, creating AI models, or as a dataset in any form'. "
                 "It also states model releases exist but are NOT provided to users."),
    },
    "UNKNOWN": {
        "commercial_use": None, "derivative_use": None, "ml_training": UNKNOWN,
        "commercial_deployment": UNKNOWN, "third_party_annotation": UNKNOWN,
        "url": None,
        "note": "no licence identified. Not production eligible.",
    },
}

COMMONS = "Wikimedia Commons"
UPLOAD = "https://upload.wikimedia.org/wikipedia/commons/"
DESC = "https://commons.wikimedia.org/wiki/File:"

# --------------------------------------------------------------- recorded candidates
# Every field below was READ from the source on 2026-09-26 (Commons API extmetadata, or the
# platform's own licence page). Nothing is estimated. `content_note` records what the footage
# actually is, which is separate from what its filename suggests.
CANDIDATES = [
    # ---- the three strongest technical candidates: 1080p, minutes long, real match play
    {
        "video_id": "web_0001", "filename": "Битва Корпорацій (5-й сезон) - 2020-06-21 - Бадмінтон - Нова Пошта - Бісквіт-Шоколад (Женщины).webm",
        "title": "Битва Корпорацій, 5th season, badminton, Nova Poshta vs Biscuit-Chocolate (women)",
        "creator": "savinkins", "platform": COMMONS, "license_name": "CC BY 3.0",
        "duration_s": 858.741, "width": 1920, "height": 1080, "mime": "video/webm",
        "origin": "YouTube, re-uploaded to Commons",
        "license_evidence": ("Commons extmetadata LicenseShortName='CC BY 3.0'; category "
                             "'License reviewed by YouTubeReviewBot', i.e. a bot verified the "
                             "source YouTube video carried CC BY at upload time. Credit field "
                             "records the YouTube origin explicitly."),
        "license_review": "REVIEWED_BY_YOUTUBEREVIEWBOT",
        "content_note": ("amateur corporate-league badminton match play. Full court in frame, "
                         "fixed camera. The best technical fit found on any open source."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {"Smash": LIKELY, "Drop": LIKELY, "Clear": LIKELY, "Drive": LIKELY,
                     "Lift": LIKELY, "Net Shot": LIKELY, "High Serve": POSSIBLE,
                     "Flick Serve": POSSIBLE, "Low Serve": POSSIBLE},
    },
    {
        "video_id": "web_0002", "filename": "Битва Корпорацій (5-й сезон) - 2020-06-21 - Бадмінтон - Нова Пошта - Бісквіт-Шоколад (Мужчины).webm",
        "title": "Битва Корпорацій, 5th season, badminton, Nova Poshta vs Biscuit-Chocolate (men)",
        "creator": "savinkins", "platform": COMMONS, "license_name": "CC BY 3.0",
        "duration_s": 519.381, "width": 1920, "height": 1080, "mime": "video/webm",
        "origin": "YouTube, re-uploaded to Commons",
        "license_evidence": ("as web_0001: LicenseShortName='CC BY 3.0', category 'License "
                             "reviewed by YouTubeReviewBot'"),
        "license_review": "REVIEWED_BY_YOUTUBEREVIEWBOT",
        "content_note": "amateur corporate-league badminton match play, men's tie",
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {"Smash": LIKELY, "Drop": LIKELY, "Clear": LIKELY, "Drive": LIKELY,
                     "Lift": LIKELY, "Net Shot": LIKELY, "High Serve": POSSIBLE,
                     "Flick Serve": POSSIBLE, "Low Serve": POSSIBLE},
    },
    {
        "video_id": "web_0003", "filename": "Битва Корпорацій (5-й сезон) - 2020-06-21 - Бадмінтон - Нова Пошта - Турбоатом (Мужчины).webm",
        "title": "Битва Корпорацій, 5th season, badminton, Nova Poshta vs Turboatom (men)",
        "creator": "savinkins", "platform": COMMONS, "license_name": "CC BY 3.0",
        "duration_s": 438.741, "width": 1920, "height": 1080, "mime": "video/webm",
        "origin": "YouTube, re-uploaded to Commons",
        "license_evidence": ("as web_0001: LicenseShortName='CC BY 3.0', category 'License "
                             "reviewed by YouTubeReviewBot'"),
        "license_review": "REVIEWED_BY_YOUTUBEREVIEWBOT",
        "content_note": "amateur corporate-league badminton match play",
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {"Smash": LIKELY, "Drop": LIKELY, "Clear": LIKELY, "Drive": LIKELY,
                     "Lift": LIKELY, "Net Shot": LIKELY, "High Serve": POSSIBLE,
                     "Flick Serve": POSSIBLE, "Low Serve": POSSIBLE},
    },
    # ---- club-authored, 1080p, short
    {
        "video_id": "web_0004", "filename": "Zmagovalna točka Kaje Stanković za tretji naslov slovenske prvakinje.webm",
        "title": "Winning point of Kaja Stanković for her third Slovenian championship",
        "creator": "Badminton klub Ljubljana", "platform": COMMONS, "license_name": "CC BY 3.0",
        "duration_s": 32.481, "width": 1920, "height": 1080, "mime": "video/webm",
        "origin": "Commons",
        "license_evidence": "Commons extmetadata LicenseShortName='CC BY 3.0'",
        "license_review": "NOT_STATED",
        "content_note": ("a single championship-winning rally, filmed by the club itself - so "
                         "the copyright author is plausibly first-party. 32 s is short but a "
                         "rally yields several contacts."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {"Smash": POSSIBLE, "Drop": POSSIBLE, "Clear": POSSIBLE, "Drive": POSSIBLE,
                     "Lift": POSSIBLE, "Net Shot": POSSIBLE, "High Serve": NOT_OBSERVED,
                     "Flick Serve": NOT_OBSERVED, "Low Serve": NOT_OBSERVED},
    },
    # ---- tournament footage with an UNREVIEWED CC tag: the laundering risk
    {
        "video_id": "web_0005", "filename": "Wang Zhiyi triumph in all-Chinese China Open finals I China Open 2025.webm",
        "title": "Wang Zhiyi triumph in all-Chinese China Open finals, China Open 2025",
        "creator": "Badminton Sphere", "platform": COMMONS, "license_name": "CC BY 3.0",
        "duration_s": 505.828, "width": 1920, "height": 1080, "mime": "video/webm",
        "origin": "YouTube (https://www.youtube.com/watch?v=CKErzNzPSvQ), re-uploaded by user TaronjaSatsuma",
        "license_evidence": ("the page carries CC BY 3.0 BUT ALSO the tag 'This file, which "
                             "was originally posted to an external website, has not yet been "
                             "reviewed by an administrator or reviewer to confirm that the "
                             "above license is valid', plus category 'License review needed "
                             "(video)'. The licence is asserted, not verified."),
        "license_review": "LICENSE_REVIEW_NEEDED",
        "content_note": ("BWF World Tour tournament footage. A CC BY tag applied by a channel "
                         "that is very unlikely to hold the broadcast rights, re-uploaded by a "
                         "third party, and unverified by Commons. This is the shape of licence "
                         "laundering: the tag is downstream of the rights, not evidence of "
                         "them. Consistent with the project's existing BWF determinations."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "rights_defect": "UNVERIFIED_CC_TAG_ON_THIRD_PARTY_TOURNAMENT_FOOTAGE",
        "coverage": {c: LIKELY for c in NINE_CLASSES},
    },
    # ---- broadcaster and news-agency uploads
    {
        "video_id": "web_0006", "filename": "Sport en France - Maxine retrouve Qi Xuefei, championne de France de badminton !.webm",
        "title": "Sport en France - Maxine meets Qi Xuefei, French badminton champion",
        "creator": "Sport en France", "platform": COMMONS, "license_name": "CC BY 3.0",
        "duration_s": 645.22, "width": 3840, "height": 2160, "mime": "video/webm",
        "origin": "Sport en France (French sports broadcaster)",
        "license_evidence": "Commons extmetadata LicenseShortName='CC BY 3.0'",
        "license_review": "NOT_STATED",
        "content_note": ("4K, but a broadcast magazine feature built around an interview. "
                         "Continuous match play is not the format, so stroke yield is likely "
                         "low despite the resolution."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {"Smash": POSSIBLE, "Drop": POSSIBLE, "Clear": POSSIBLE, "Drive": POSSIBLE,
                     "Lift": POSSIBLE, "Net Shot": POSSIBLE, "High Serve": POSSIBLE,
                     "Flick Serve": NOT_OBSERVED, "Low Serve": POSSIBLE},
    },
    {
        "video_id": "web_0007", "filename": "中国(福州)羽毛球公开赛落幕 中国选手夺女单、混双两冠.webm",
        "title": "China (Fuzhou) Badminton Open concludes; Chinese players take women's singles and mixed doubles titles",
        "creator": "中国新闻网 (China News Service)", "platform": COMMONS,
        "license_name": "CC BY 3.0",
        "duration_s": 180.421, "width": 1920, "height": 1080, "mime": "video/webm",
        "origin": "China News Service",
        "license_evidence": "Commons extmetadata LicenseShortName='CC BY 3.0'",
        "license_review": "NOT_STATED",
        "content_note": ("a 3-minute news report on a tournament. News packages cut rapidly, "
                         "so complete 31-frame windows around a contact are uncertain. Also "
                         "carries the same concern as web_0005: a news agency's CC tag on "
                         "tournament footage it may not own outright."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {"Smash": POSSIBLE, "Drop": POSSIBLE, "Clear": POSSIBLE, "Drive": POSSIBLE,
                     "Lift": POSSIBLE, "Net Shot": POSSIBLE, "High Serve": NOT_OBSERVED,
                     "Flick Serve": NOT_OBSERVED, "Low Serve": NOT_OBSERVED},
    },
    # ---- CC0, but tiny or low resolution
    {
        "video_id": "web_0008", "filename": "Badminton in school, 2009.webm",
        "title": "Badminton in school, 2009",
        "creator": "H3lla3x", "platform": COMMONS, "license_name": "CC0 1.0",
        "duration_s": 59.9, "width": 320, "height": 240, "mime": "video/webm",
        "origin": "own work",
        "license_evidence": ("the file page states 'This file is made available under the "
                             "Creative Commons CC0 1.0 Universal Public Domain Dedication'; "
                             "source 'Own work'"),
        "license_review": "OWN_WORK_CC0",
        "content_note": ("the strongest COPYRIGHT position of any candidate - CC0 and own "
                         "work - and among the weakest on every other axis. 320x240 is far "
                         "below the 720p requirement: at that size a shuttle is a few pixels "
                         "and wrist keypoints are not resolvable. It also shows CHILDREN in a "
                         "school setting, so consent is not merely unobtained but would "
                         "require guardians."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "rights_defect": "MINORS_VISIBLE_NO_GUARDIAN_CONSENT",
        "coverage": {"Smash": POSSIBLE, "Drop": POSSIBLE, "Clear": POSSIBLE, "Drive": POSSIBLE,
                     "Lift": POSSIBLE, "Net Shot": POSSIBLE, "High Serve": POSSIBLE,
                     "Flick Serve": NOT_OBSERVED, "Low Serve": POSSIBLE},
    },
    {
        "video_id": "web_0009", "filename": "BIM badminton.webm",
        "title": "BIM badminton",
        "creator": "PeaceSeekers", "platform": COMMONS, "license_name": "CC0 1.0",
        "duration_s": 2.633, "width": 1440, "height": 1440, "mime": "video/webm",
        "origin": "Commons",
        "license_evidence": "Commons extmetadata LicenseShortName='CC0'",
        "license_review": "NOT_STATED",
        "content_note": ("2.6 seconds, square 1440x1440. At 30 fps that is ~79 frames, so at "
                         "most a couple of complete 31-frame windows even if a contact is "
                         "centred perfectly."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {c: POSSIBLE if c in ("Smash", "Clear", "Drive") else NOT_OBSERVED
                     for c in NINE_CLASSES},
    },
    # ---- public domain 1932 newsreel: the one where consent is structurally different
    {
        "video_id": "web_0010", "filename": "Demonstratie badminton.webm",
        "title": "Demonstratie badminton (1932 newsreel)",
        "creator": "Polygoon Hollands Nieuws / Nederlands Instituut voor Beeld en Geluid",
        "platform": COMMONS, "license_name": "Public Domain Mark 1.0",
        "duration_s": 96.018, "width": 720, "height": 576, "mime": "video/webm",
        "origin": "Open Beelden, Netherlands Institute for Sound and Vision",
        "license_evidence": ("the file page states 'This work is in the public domain in its "
                             "country of origin', curated by the Netherlands Institute for "
                             "Sound and Vision via Open Beelden"),
        "license_review": "INSTITUTIONAL_PUBLIC_DOMAIN",
        "content_note": ("a 1932 badminton demonstration. Unique among the candidates: the "
                         "participants are near-certainly long deceased, so personality "
                         "rights have lapsed rather than merely being unobtained - the only "
                         "candidate where criterion 5 is arguably moot rather than open. "
                         "Against that: 720x576 SD, monochrome, and 1932 technique and "
                         "equipment differ enough from the modern game that the nine classes "
                         "may not map cleanly onto what is demonstrated."),
        "identifiable_players": True,
        "participant_consent_evidence": ("NONE OBTAINED, but personality rights in a 1932 "
                                         "recording have in all likelihood expired. That is a "
                                         "legal judgement for a person to make, not an "
                                         "automatic PASS, so it is recorded and left to "
                                         "review."),
        "coverage": {"Smash": POSSIBLE, "Drop": POSSIBLE, "Clear": POSSIBLE, "Drive": POSSIBLE,
                     "Lift": POSSIBLE, "Net Shot": POSSIBLE, "High Serve": POSSIBLE,
                     "Flick Serve": NOT_OBSERVED, "Low Serve": POSSIBLE},
    },
    # ---- Dutch institutional newsreels, CC BY-SA 3.0 nl, all SD
    {
        "video_id": "web_0011", "filename": "Jeugdkampioenschap badminton-516096.ogv",
        "title": "Jeugdkampioenschap badminton (youth badminton championship)",
        "creator": "Polygoon-Profilti / Nederlands Instituut voor Beeld en Geluid",
        "platform": COMMONS, "license_name": "CC BY-SA 3.0 nl",
        "duration_s": 91.28, "width": 384, "height": 288, "mime": "application/ogg",
        "origin": "Open Beelden",
        "license_evidence": "Commons extmetadata LicenseShortName='CC BY-SA 3.0 nl'",
        "license_review": "INSTITUTIONAL",
        "content_note": ("youth championship newsreel at 384x288. Both a resolution failure "
                         "and a minors-consent problem."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "rights_defect": "MINORS_VISIBLE_NO_GUARDIAN_CONSENT",
        "coverage": {c: POSSIBLE if c in ("Smash", "Clear", "Drop", "Drive") else NOT_OBSERVED
                     for c in NINE_CLASSES},
    },
    {
        "video_id": "web_0012", "filename": "11628.11618.WEEKNUMMER592-HRE0001B0CB.ogv",
        "title": "Polygoon newsreel, week 592",
        "creator": "Nederlands Instituut voor Beeld en Geluid", "platform": COMMONS,
        "license_name": "CC BY-SA 3.0 nl",
        "duration_s": 73.6, "width": 352, "height": 288, "mime": "application/ogg",
        "origin": "Open Beelden",
        "license_evidence": "Commons extmetadata LicenseShortName='CC BY-SA 3.0 nl'",
        "license_review": "INSTITUTIONAL",
        "content_note": "352x288 newsreel; badminton content incidental and unverified",
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {c: NOT_OBSERVED for c in NINE_CLASSES},
    },
    {
        "video_id": "web_0013",
        "filename": "Nieuw sportcentrum voor studenten Weeknummer 59-23 - Open Beelden - 11621.ogv",
        "title": "New sports centre for students, newsreel week 59-23",
        "creator": "Nederlands Instituut voor Beeld en Geluid", "platform": COMMONS,
        "license_name": "CC BY-SA 3.0 nl",
        "duration_s": 73.6, "width": 320, "height": 240, "mime": "application/ogg",
        "origin": "Open Beelden",
        "license_evidence": "Commons extmetadata LicenseShortName='CC BY-SA 3.0 nl'",
        "license_review": "INSTITUTIONAL",
        "content_note": ("a newsreel about a sports centre opening. Badminton is incidental at "
                         "best; 320x240."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {c: NOT_OBSERVED for c in NINE_CLASSES},
    },
    # ---- CC BY-SA 4.0 competition footage, sub-720p
    {
        "video_id": "web_0014",
        "filename": "Badmington Competition EuroGames 2 2023 in Wankdork, Bern.webm",
        "title": "Badminton competition, EuroGames 2023, Bern",
        "creator": "Hyruspex", "platform": COMMONS, "license_name": "CC BY-SA 4.0",
        "duration_s": 96.903, "width": 619, "height": 464, "mime": "video/webm",
        "origin": "Commons",
        "license_evidence": "Commons extmetadata LicenseShortName='CC BY-SA 4.0'",
        "license_review": "NOT_STATED",
        "content_note": ("real competition play, 96 s, but 619x464 - an unusual non-standard "
                         "resolution well below 720p."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {"Smash": POSSIBLE, "Drop": POSSIBLE, "Clear": POSSIBLE, "Drive": POSSIBLE,
                     "Lift": POSSIBLE, "Net Shot": POSSIBLE, "High Serve": POSSIBLE,
                     "Flick Serve": NOT_OBSERVED, "Low Serve": POSSIBLE},
    },
    {
        "video_id": "web_0015", "filename": "Badmington competition EuroGames Bern 2023.webm",
        "title": "Badminton competition, EuroGames 2023, Bern (second clip)",
        "creator": "Hyruspex", "platform": COMMONS, "license_name": "CC BY-SA 4.0",
        "duration_s": 25.603, "width": 619, "height": 464, "mime": "video/webm",
        "origin": "Commons",
        "license_evidence": "Commons extmetadata LicenseShortName='CC BY-SA 4.0'",
        "license_review": "NOT_STATED",
        "content_note": "as web_0014, 25.6 s",
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {c: POSSIBLE if c in ("Smash", "Clear", "Drive", "Net Shot")
                     else NOT_OBSERVED for c in NINE_CLASSES},
    },
    # ---- title says badminton, content does not
    {
        "video_id": "web_0016", "filename": "Ball Badminton.webm",
        "title": "Ball Badminton",
        "creator": "Ganesh Kumar", "platform": COMMONS, "license_name": "CC BY 3.0",
        "duration_s": 53.832, "width": 1280, "height": 720, "mime": "video/webm",
        "origin": "Commons",
        "license_evidence": "Commons extmetadata LicenseShortName='CC BY 3.0'",
        "license_review": "NOT_STATED",
        "content_note": ("WRONG SPORT. Ball badminton is a distinct five-a-side game played "
                         "with a wool ball, not a shuttlecock. 720p and CC BY would otherwise "
                         "make it a candidate, which is exactly why the title was not taken "
                         "at face value. None of the nine classes applies."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "rights_defect": None,
        "content_defect": "DIFFERENT_SPORT_NOT_BADMINTON",
        "coverage": {c: NOT_OBSERVED for c in NINE_CLASSES},
    },
    {
        "video_id": "web_0017", "filename": "Huldiging Special Olympics in Gemeentehuis.webm",
        "title": "Honouring Special Olympics participants at the town hall",
        "creator": "AAVISIE", "platform": COMMONS, "license_name": "CC BY 3.0",
        "duration_s": 266.361, "width": 1920, "height": 1080, "mime": "video/webm",
        "origin": "Commons",
        "license_evidence": "Commons extmetadata LicenseShortName='CC BY 3.0'",
        "license_review": "NOT_STATED",
        "content_note": ("a civic ceremony, not play. Surfaced only because 'Special Olympics' "
                         "co-occurs with badminton. It also depicts people with intellectual "
                         "disabilities, for whom consent requirements are heightened rather "
                         "than merely unmet."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "content_defect": "CEREMONY_NOT_MATCH_PLAY",
        "rights_defect": "VULNERABLE_PARTICIPANTS_HEIGHTENED_CONSENT_REQUIREMENT",
        "coverage": {c: NOT_OBSERVED for c in NINE_CLASSES},
    },
    {
        "video_id": "web_0018", "filename": "Show Jana Krause 26. 10. 2016 - úvod.webm",
        "title": "Show Jana Krause, 26 October 2016, opening",
        "creator": "Show Jana Krause", "platform": COMMONS, "license_name": "CC BY 3.0",
        "duration_s": 796.15, "width": 1280, "height": 720, "mime": "video/webm",
        "origin": "Commons",
        "license_evidence": "Commons extmetadata LicenseShortName='CC BY 3.0'",
        "license_review": "NOT_STATED",
        "content_note": "a Czech television talk show. Matched the query, not the requirement.",
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "content_defect": "TALK_SHOW_NOT_BADMINTON",
        "identifiable_players_correction": (
            "first recorded as False, which was simply wrong - a television talk show is "
            "nothing but identifiable people. The error surfaced because evaluate() DERIVES "
            "the status: it promoted this record to RIGHTS_CLEARED, which was visibly absurd "
            "for a talk show. Had the status been hand-written the mistake would have sat in "
            "the data unchallenged."),
        "coverage": {c: NOT_OBSERVED for c in NINE_CLASSES},
    },
    {
        "video_id": "web_0019",
        "filename": "Home Movie -38, HM38- The Johnsons at Camp David, Campobello Island and LBJ Ranch (1280x720).webm",
        "title": "Home Movie 38: The Johnsons at Camp David, Campobello Island and LBJ Ranch",
        "creator": "TheLBJLibrary", "platform": COMMONS, "license_name": "CC BY 3.0",
        "duration_s": 607.792, "width": 1280, "height": 720, "mime": "video/webm",
        "origin": "LBJ Presidential Library",
        "license_evidence": "Commons extmetadata LicenseShortName='CC BY 3.0'",
        "license_review": "INSTITUTIONAL",
        "content_note": ("a presidential home movie. Any badminton is incidental and "
                         "recreational - no court markings, no rally structure."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "content_defect": "INCIDENTAL_RECREATIONAL_NOT_MATCH_PLAY",
        "coverage": {c: NOT_OBSERVED for c in NINE_CLASSES},
    },
    # ---- platform-level determinations: the licence governs the whole library
    {
        "video_id": "web_0020", "filename": "(Pixabay badminton video library)",
        "title": "Pixabay badminton videos (library-level determination)",
        "creator": "various Pixabay contributors", "platform": "Pixabay",
        "license_name": "Pixabay Content License",
        "duration_s": None, "width": None, "height": None, "mime": None,
        "origin": "https://pixabay.com/videos/search/badminton/",
        "license_evidence": ("licence summary read on 2026-09-26. Permits free use and "
                             "modification; forbids selling or distributing content on a "
                             "'Standalone basis'; SILENT on ML training; disclaims consent - "
                             "'It is your responsibility to check whether you require the "
                             "consent of a third party or a license'."),
        "license_review": "PLATFORM_LICENCE_READ",
        "content_note": ("a library-level record, not one file. The licence governs every item "
                         "identically, so no individual video can outrank it. Search summaries "
                         "described this library as 'true CC0 public domain'; the licence "
                         "itself is a bespoke Pixabay licence and is not CC0."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {c: POSSIBLE for c in NINE_CLASSES},
    },
    {
        "video_id": "web_0021", "filename": "(Pexels badminton video library)",
        "title": "Pexels badminton videos (library-level determination)",
        "creator": "various Pexels contributors", "platform": "Pexels",
        "license_name": "Pexels License",
        "duration_s": None, "width": None, "height": None, "mime": None,
        "origin": "https://www.pexels.com/search/videos/badminton/",
        "license_evidence": ("licence read on 2026-09-26: 'free to use', modification "
                             "permitted, redistribution on other stock platforms forbidden, "
                             "SILENT on AI training or datasets, no model release granted."),
        "license_review": "PLATFORM_LICENCE_READ",
        "content_note": "library-level record; the licence governs every item identically",
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {c: POSSIBLE for c in NINE_CLASSES},
    },
    {
        "video_id": "web_0022", "filename": "(Coverr badminton video library)",
        "title": "Coverr badminton videos (library-level determination)",
        "creator": "various Coverr contributors", "platform": "Coverr",
        "license_name": "Coverr License",
        "duration_s": None, "width": None, "height": None, "mime": None,
        "origin": "https://coverr.co/stock-video-footage/badminton",
        "license_evidence": ("licence read on 2026-09-26. Free for commercial use and "
                             "modification, BUT expressly prohibits 'Using videos or music "
                             "from Coverr.co for training AI algorithms, creating AI models, "
                             "or as a dataset in any form'. Also states model releases exist "
                             "but are not provided to users."),
        "license_review": "PLATFORM_LICENCE_READ",
        "content_note": ("the clearest result of this search. Search summaries called this "
                         "library 'cleared for ads, client projects, websites' with 'no "
                         "attribution required', which reads as maximally permissive - and it "
                         "forbids precisely the one use this project needs. Blocked on the "
                         "licence's own words, not on an inference."),
        "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {c: POSSIBLE for c in NINE_CLASSES},
    },
    {
        "video_id": "web_0023", "filename": "(Internet Archive badminton items)",
        "title": "Internet Archive badminton search results (source-level determination)",
        "creator": "various uploaders", "platform": "Internet Archive",
        "license_name": "UNKNOWN",
        "duration_s": None, "width": None, "height": None, "mime": None,
        "origin": "https://archive.org/search?query=badminton&and[]=mediatype%3A%22movies%22",
        "license_evidence": ("the Archive's own rights help page, read 2026-09-26: it 'does "
                             "not make guarantees as to the copyright status of items and "
                             "cannot guarantee information posted regarding copyright or "
                             "other intellectual property rights.' Licences are entered by "
                             "uploaders and are not verified by the Archive. Badminton "
                             "results returned were books and magazines, not match video."),
        "license_review": "UPLOADER_ASSERTED_NOT_VERIFIED",
        "content_note": ("source-level record. An uploader-asserted licence that the host "
                         "explicitly declines to stand behind is not rights evidence. "
                         "Per-item review would be required, and no usable badminton match "
                         "video surfaced."),
        "identifiable_players": None,
        "participant_consent_evidence": None,
        "coverage": {c: NOT_OBSERVED for c in NINE_CLASSES},
    },
]


# --------------------------------------------------------------- authorization model
# What an authorization document may grant. Kept separate from the licence table because these
# are grants by PEOPLE, not by a licence, and they are the only route to criterion 5.
AUTHORIZATION_SCOPES = (
    "machine_learning_training",
    "commercial_ml_training",
    "commercial_model_deployment",
    "frame_extraction_and_temporal_annotation",
    "production_dataset_storage",
    "third_party_processing",
)


def participant_consent(candidate):
    """
    Resolve criterion 5, and return (verdict, basis).

    The whole point of this function is what it REFUSES to accept:

      - a licence, of any kind, including CC0 and public domain
      - the uploader holding copyright, or granting every copyright permission asked for
      - a tournament organizer granting permission, UNLESS that grant documents actual
        authority to bind the participants
      - public availability, platform terms, or another dataset's claim

    Copyright and personality rights are held by different people. Someone who owns the
    footage outright still cannot consent on a player's behalf, so the most generous
    copyright grant imaginable leaves this criterion exactly where it started.
    """
    if candidate.get("identifiable_players") is False:
        return PASS, "NO_IDENTIFIABLE_PERSON_SO_NOBODY_HAS_TO_CONSENT"

    auth = candidate.get("authorizations") or {}

    # (a) the participants themselves, or a documented representative
    doc = auth.get("participant_consent_document")
    if doc and doc.get("granted") is True and doc.get("evidence_reference"):
        missing = [s for s in AUTHORIZATION_SCOPES if s not in (doc.get("scope") or [])]
        if missing:
            return UNKNOWN, "PARTICIPANT_DOCUMENT_DOES_NOT_COVER: %s" % ",".join(missing)
        return PASS, "DOCUMENTED_PARTICIPANT_CONSENT"

    # (b) an organizer, but ONLY where the grant documents authority to bind participants
    org = auth.get("organizer_permission")
    if org and org.get("granted") is True:
        if org.get("authority_to_bind_participants") is True and org.get("authority_evidence"):
            missing = [s for s in AUTHORIZATION_SCOPES if s not in (org.get("scope") or [])]
            if missing:
                return UNKNOWN, "ORGANIZER_AUTHORITY_DOES_NOT_COVER: %s" % ",".join(missing)
            return PASS, "ORGANIZER_WITH_DOCUMENTED_AUTHORITY_TO_BIND_PARTICIPANTS"
        return UNKNOWN, ("ORGANIZER_PERMISSION_WITHOUT_DOCUMENTED_AUTHORITY_OVER_"
                         "PARTICIPANT_RIGHTS")

    # (c) the uploader. Copyright holder is not the same person as rights-of-personality
    #     holder, so this never reaches criterion 5 however broad the grant.
    up = auth.get("uploader_permission")
    if up and up.get("granted") is True:
        return UNKNOWN, ("UPLOADER_PERMISSION_IS_A_COPYRIGHT_GRANT_AND_DOES_NOT_REACH_"
                         "PARTICIPANT_RIGHTS")

    if candidate.get("participant_consent_evidence"):
        return UNKNOWN, "EVIDENCE_RECORDED_BUT_A_HUMAN_MUST_WEIGH_IT"
    return UNKNOWN, "NO_PARTICIPANT_AUTHORIZATION_ON_FILE"


# --------------------------------------------------------------- derivation
def evaluate(candidate):
    """Derive the five criteria and the final status from the recorded licence facts."""
    rule = LICENSE_RULES[candidate["license_name"]]

    # 1. rights owner / basis. An unverified third-party tag is not a basis, and neither is
    #    an uploader assertion the host refuses to vouch for.
    review = candidate.get("license_review")
    if candidate["license_name"] == "UNKNOWN":
        basis = FAIL
    elif review in ("LICENSE_REVIEW_NEEDED", "UPLOADER_ASSERTED_NOT_VERIFIED"):
        basis = UNKNOWN
    else:
        basis = PASS

    # 2-4. copyright axis, straight from the licence
    ml = rule["ml_training"]
    deployment = rule["commercial_deployment"]
    annotation = rule["third_party_annotation"]
    if rule["commercial_use"] is False:
        deployment = FAIL
    if basis == UNKNOWN:
        # a licence that may not be valid cannot grant anything with confidence
        ml = ml if ml == FAIL else UNKNOWN
        deployment = deployment if deployment == FAIL else UNKNOWN
        annotation = annotation if annotation == FAIL else UNKNOWN

    # 5. participants. THE CRUX: no copyright licence conveys personality rights, so this can
    #    pass ONLY on documented authorization, never on a licence, an uploader's goodwill or
    #    an organizer's say-so.
    participants, participant_basis = participant_consent(candidate)

    criteria = {
        "rights_owner_or_rights_basis": basis,
        "commercial_ml_training": ml,
        "commercial_deployment": deployment,
        "third_party_upload_or_annotation_permission": annotation,
        "participant_consent": participants,
    }

    eligible = FAIL not in criteria.values() and all(v == PASS for v in criteria.values())
    signoff = candidate.get("human_rights_signoff")

    if FAIL in criteria.values():
        status = LICENSE_BLOCKED
    elif eligible and signoff and signoff.get("reviewer_id"):
        # All five criteria pass AND a named person has signed off. Both are required: the
        # criteria are a checklist, and a checklist is not an authority.
        status = RIGHTS_CLEARED
    else:
        status = NEEDS_REVIEW

    # Content suitability is an INDEPENDENT bar, applied after the rights criteria. A talk
    # show, a civic ceremony, a different sport or incidental recreational footage cannot be
    # production eligible for a badminton stroke dataset however clean its licence is. This
    # exists because the derivation promoted a Czech talk show to RIGHTS_CLEARED on a data
    # error, and a clean licence over useless content is the one combination most likely to
    # slip through unexamined.
    if candidate.get("content_defect") and status == RIGHTS_CLEARED:
        status = NEEDS_REVIEW
        criteria = dict(criteria, content_suitability=FAIL)
    elif candidate.get("content_defect"):
        criteria = dict(criteria, content_suitability=FAIL)
    else:
        criteria = dict(criteria, content_suitability=PASS)

    detail = {
        "participant_consent_basis": participant_basis,
        "eligible_for_clearance": eligible and criteria["content_suitability"] == PASS,
        "human_rights_signoff": signoff,
        "awaiting": ("a named reviewer's sign-off" if eligible and not signoff
                     else [k for k, v in criteria.items() if v != PASS]),
    }
    return criteria, status, rule, detail


def build():
    records, inventory = [], []
    for c in CANDIDATES:
        criteria, status, rule, detail = evaluate(c)
        records.append({
            "video_id": c["video_id"],
            "source_url": (DESC + c["filename"].replace(" ", "_")
                           if c["platform"] == COMMONS else c["origin"]),
            "download_url": None,
            "title": c["title"],
            "filename": c["filename"],
            "creator": c["creator"],
            "platform": c["platform"],
            "origin": c["origin"],
            "license_name": c["license_name"],
            "license_url": rule["url"],
            "license_evidence": c["license_evidence"],
            "license_review_state": c.get("license_review"),
            "license_note": rule["note"],
            "commercial_use": rule["commercial_use"],
            "derivative_use": rule["derivative_use"],
            "ml_training": criteria["commercial_ml_training"],
            "commercial_deployment": criteria["commercial_deployment"],
            "third_party_annotation": criteria["third_party_upload_or_annotation_permission"],
            "participant_rights": criteria["participant_consent"],
            "criteria": criteria,
            "rights_owner": c["creator"],
            "rights_basis": c["license_name"],
            "final_status": status,
            "participant_consent_basis": detail["participant_consent_basis"],
            "eligible_for_clearance": detail["eligible_for_clearance"],
            "human_rights_signoff": detail["human_rights_signoff"],
            "awaiting": detail["awaiting"],
            "rights_defect": c.get("rights_defect"),
            "content_defect": c.get("content_defect"),
            "content_note": c["content_note"],
            "identifiable_players": c.get("identifiable_players"),
            "participant_consent_evidence": c.get("participant_consent_evidence"),
            "duration_s": c["duration_s"],
            "width": c["width"],
            "height": c["height"],
            "mime": c["mime"],
            "potential_strokes": c["coverage"],
            "evidence_timestamp": AUDIT_DATE,
            "sha256": None,
            "downloaded": False,
            "not_downloaded_because": (
                None if status == RIGHTS_CLEARED else
                "final_status is %s. Download happens only after rights pass." % status),
        })
        inventory.append({
            "video_id": c["video_id"],
            "source": c["platform"],
            "source_url": records[-1]["source_url"],
            "title": c["title"],
            "creator": c["creator"],
            "license": c["license_name"],
            "license_url": rule["url"],
            "rights_status": status,
            "commercial_ml_training": criteria["commercial_ml_training"],
            "commercial_deployment": criteria["commercial_deployment"],
            "participant_rights": criteria["participant_consent"],
            "third_party_annotation":
                criteria["third_party_upload_or_annotation_permission"],
            "duration": c["duration_s"],
            "fps": None,
            "width": c["width"],
            "height": c["height"],
            "codec": c["mime"],
            "sha256": None,
            "potential_classes": [k for k, v in c["coverage"].items() if v != NOT_OBSERVED],
            "human_review_required": status != RIGHTS_CLEARED,
        })

    by_status = {}
    for r in records:
        by_status.setdefault(r["final_status"], []).append(r["video_id"])

    doc = {
        "audit_version": "video_source_licenses/1",
        "audited_at": AUDIT_DATE,
        "generated_by": "scripts/audit_video_source_licenses.py",
        "how_statuses_are_produced": (
            "Derived by evaluate() from the recorded licence facts. No final_status is typed "
            "in by hand, because a hand-written RIGHTS_CLEARED is the failure this pipeline "
            "exists to prevent."),
        "the_rule_that_decides_almost_everything": (
            "CC BY 4.0 section 2(b)(1): 'Moral rights, such as the right of integrity, are "
            "not licensed under this Public License, nor are publicity, privacy, and/or other "
            "similar personality rights'. Section 1(7) limits the grant to 'Copyright and "
            "Similar Rights'. So no CC licence, CC0 included, conveys the depicted players' "
            "personality rights - and criterion 5 therefore cannot be satisfied by any "
            "licence, only by the participants."),
        "never_inferred_pass_from_silence": (
            "Pixabay and Pexels say nothing about ML training, so both are UNKNOWN rather "
            "than PASS. Coverr shows why that restraint matters: it addresses the question "
            "explicitly and forbids it."),
        "fps_note": (
            "fps is null for every record. No file was downloaded, and Commons extmetadata "
            "does not publish frame rate. Reporting a frame rate here would be a fabricated "
            "measurement."),
        "license_rules": LICENSE_RULES,
        "candidates": records,
        "summary": {
            "total_candidates": len(records),
            "by_status": by_status,
            "rights_cleared": len(by_status.get(RIGHTS_CLEARED, [])),
            "license_blocked": len(by_status.get(LICENSE_BLOCKED, [])),
            "needs_human_rights_review": len(by_status.get(NEEDS_REVIEW, [])),
            "downloaded": sum(1 for r in records if r["downloaded"]),
        },
    }

    inv = {
        "inventory_version": "video_acquisition_inventory/1",
        "generated_at": AUDIT_DATE,
        "generated_by": "scripts/audit_video_source_licenses.py",
        "videos": inventory,
        "eligible_count": sum(1 for v in inventory if v["rights_status"] == RIGHTS_CLEARED),
        "human_review_required_count": sum(1 for v in inventory
                                           if v["human_review_required"]),
    }
    return doc, inv


def main():
    doc, inv = build()
    for path, payload in ((LICENSES_OUT, doc), (INVENTORY_OUT, inv)):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        io.open(path, "w", encoding="utf-8").write(
            json.dumps(payload, ensure_ascii=False, indent=1))

    s = doc["summary"]
    print("=" * 94)
    print("VIDEO SOURCE LICENCE AUDIT")
    print("=" * 94)
    print("%-11s %-26s %-28s %-8s %s"
          % ("video_id", "licence", "final_status", "dur_s", "resolution"))
    for r in doc["candidates"]:
        res = ("%sx%s" % (r["width"], r["height"])) if r["width"] else "-"
        print("%-11s %-26s %-28s %-8s %s"
              % (r["video_id"], r["license_name"], r["final_status"],
                 r["duration_s"] if r["duration_s"] else "-", res))
    print()
    print("total candidates            :", s["total_candidates"])
    print("RIGHTS_CLEARED              :", s["rights_cleared"])
    print("LICENSE_BLOCKED             :", s["license_blocked"])
    print("NEEDS_HUMAN_RIGHTS_REVIEW   :", s["needs_human_rights_review"])
    print("downloaded                  :", s["downloaded"])
    print()
    print("wrote", os.path.relpath(LICENSES_OUT, ROOT))
    print("wrote", os.path.relpath(INVENTORY_OUT, ROOT))
    return doc


if __name__ == "__main__":
    main()
