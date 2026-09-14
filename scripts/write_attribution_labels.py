"""
ATTRIBUTION GROUND-TRUTH LABELS - written out as data so they can be read, disputed and
re-scored without re-running anything.

HOW THESE WERE PRODUCED
    One registered reviewer opened `outputs/attribution_ground_truth/review_sheets/*.jpg`,
    which show only the frame, the lettered player boxes, the numbered racket boxes and
    the shuttle box. No attribution status, score, candidate rank, reason code, threshold
    or sampling stratum appears anywhere in a packet, and `assert_blind` refuses to write
    one that does. The reviewer therefore did not know, for any packet, what the model had
    decided or which bucket the sampler had drawn it from.

WHAT THE REVIEWER IS
    ONE reviewer, of kind MODEL_ASSISTED. Not two, and not human. That is recorded in the
    registry below and it is why INTER_REVIEWER_AGREEMENT is reported NOT_MEASURED
    everywhere downstream. A second pass by the same reviewer would measure
    self-consistency, which is a different quantity and is never substituted for agreement.

THE DECISION RULE FOR contact_truth, fixed before labelling and applied uniformly
    CONTACT      the shuttle is visibly at or against a racket
    NO_CONTACT   the moment is visibly not a strike - a player standing, walking, in a
                 ready stance, or between rallies - or the shuttle is visibly elsewhere
    AMBIGUOUS    a swing is in progress and the shuttle cannot be seen
    UNAVAILABLE  the region is too dark or too blurred to judge at all

THE DECISION RULE FOR racket_truth
    RACKET_ID    racket structure is visible: a head, strings, or an unmistakable shaft
    NO_RACKET    the box is on something identifiable that is not a racket
    AMBIGUOUS    the box is on an object whose identity cannot be settled at source
                 resolution - most often dark kit against dark kit
    Note that RACKET_ID does NOT imply anyone is holding it: a racket lying in an open kit
    bag is RACKET_ID with player_truth NO_ATTRIBUTABLE_PLAYER, and keeping those two
    judgements apart is the whole point of asking them separately.
"""
from __future__ import annotations

REVIEWERS = [
    {
        "reviewer_id": "r1_model_assisted",
        "reviewer_kind": "MODEL_ASSISTED",
        "declared_at": "2026-08-27T17:30:00+00:00",
        "independent_of": (),
        "note": "the only reviewer. Kind MODEL_ASSISTED, not HUMAN, so "
                "independent_human_reviewers is 0 and agreement is NOT_MEASURED. Labels "
                "were entered from blind packets; the reviewer had no access to any "
                "attribution status, score, reason code or stratum while labelling.",
    },
]

TS = "2026-08-27T17:45:00+00:00"

# (event_id, contact, racket, racket_no, player, letter, pair, contact_letter, note)
ROWS = [
    # ------------------------------------------------------------- night_portrait
    ("ai_night_portrait_002_000002", "NO_CONTACT", "RACKET_ID", 1,
     "PLAYER_TRACK_OR_LOCAL_ID", "A", "ASSOCIATED", None,
     "yellow racket, strings visible, gripped by the left-hand player"),
    ("ai_night_portrait_010_000150", "UNAVAILABLE", "RACKET_ID", 2,
     "PLAYER_TRACK_OR_LOCAL_ID", "B", "ASSOCIATED", None,
     "night footage, heavy motion blur. The racket is unmistakable mid-swing and only one "
     "person is within reach of it; the contact question cannot be answered at all"),
    # ------------------------------------------------------------- video1_kff
    ("ai_video1_kff_005_006058", "NO_CONTACT", "AMBIGUOUS", None, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "wide broadcast shot, box falls in the crowd behind the court; the object cannot be "
     "identified and no holder is visible"),
    ("ai_video1_kff_008_006240", "NO_CONTACT", "RACKET_ID", 1,
     "PLAYER_TRACK_OR_LOCAL_ID", "B", "ASSOCIATED", None,
     "racket head and strings clearly visible hanging from the player's hand. Note a "
     "second player box sits on the broadcast scoreboard graphic, which is a person-"
     "detector false positive rather than an attribution question"),
    ("ai_video1_kff_012_006331", "NO_CONTACT", "AMBIGUOUS", None, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "far-court detection a few pixels across in a wide shot; nothing is resolvable"),
    ("ai_video1_kff_015_006537", "NO_CONTACT", "RACKET_ID", 1,
     "PLAYER_TRACK_OR_LOCAL_ID", "A", "ASSOCIATED", None,
     "close-up portrait, one player, racket held beside the face with strings visible"),
    ("ai_video1_kff_019_006589", "AMBIGUOUS", "RACKET_ID", 2,
     "PLAYER_TRACK_OR_LOCAL_ID", "B", "ASSOCIATED", None,
     "lunging player with the racket in the extended arm; the shuttle is not visible so "
     "the contact question is left open"),
    ("ai_video1_kff_015_006600", "AMBIGUOUS", "AMBIGUOUS", None, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "mid-rally, the box overlaps an advertising board and no racket structure separates "
     "from it"),
    ("ai_video1_kff_022_006608", "AMBIGUOUS", "RACKET_ID", 1,
     "PLAYER_TRACK_OR_LOCAL_ID", "A", "ASSOCIATED", None,
     "overhead stroke, racket visible in the raised hand; shuttle not visible"),
    ("ai_video1_kff_022_006690", "AMBIGUOUS", "RACKET_ID", 1,
     "PLAYER_TRACK_OR_LOCAL_ID", "B", "ASSOCIATED", None,
     "racket head and strings clearly visible in the raised hand of the near player"),
    ("ai_video1_kff_018_006724", "NO_CONTACT", "RACKET_ID", 1, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "a racket shaft is unmistakable, but several overlapping player boxes cover the "
     "region and no single letter can be tied to the hand on the grip"),
    # ------------------------------------------------------------- video2_edwin
    ("ai_video2_edwin_002_018060", "NO_CONTACT", "RACKET_ID", 1,
     "PLAYER_TRACK_OR_LOCAL_ID", "A", "ASSOCIATED", None,
     "racket hanging at the left player's side; the second player holds a different racket "
     "up, so the two are separable"),
    ("ai_video2_edwin_003_018192", "NO_CONTACT", "RACKET_ID", 2,
     "PLAYER_TRACK_OR_LOCAL_ID", "B", "ASSOCIATED", None,
     "yellow-strung racket head low at the far player's hip"),
    ("ai_video2_edwin_007_018303", "NO_CONTACT", "AMBIGUOUS", None, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "the box lies over a player's thigh; nothing separates a racket from the leg"),
    ("ai_video2_edwin_001_018412", "NO_CONTACT", "RACKET_ID", 1,
     "PLAYER_TRACK_OR_LOCAL_ID", "A", "ASSOCIATED", None,
     "hand on the grip, shaft and head both visible; the arm enters from the left player"),
    ("ai_video2_edwin_007_018470", "NO_CONTACT", "RACKET_ID", 4,
     "PLAYER_TRACK_OR_LOCAL_ID", "D", "ASSOCIATED", None,
     "yellow racket head at the far-right player's hip, clearly separable from the board "
     "behind it"),
    ("ai_video2_edwin_007_018729", "NO_CONTACT", "RACKET_ID", 3, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "a racket is visible against the board, but two player boxes sit at almost the same "
     "image position and the holder cannot be resolved to one letter"),
    ("ai_video2_edwin_008_018750", "NO_CONTACT", "RACKET_ID", 1,
     "PLAYER_TRACK_OR_LOCAL_ID", "B", "ASSOCIATED", None,
     "racket head with strings in the near-right player's hand"),
    ("ai_video2_edwin_009_018807", "NO_CONTACT", "RACKET_ID", 3,
     "PLAYER_TRACK_OR_LOCAL_ID", "D", "ASSOCIATED", None,
     "far-right player in a ready crouch with the racket held in front of the body"),
    ("ai_video2_edwin_008_018810", "NO_CONTACT", "AMBIGUOUS", None, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "the box sits on the floor beside a player's legs; no racket structure is visible"),
    ("ai_video2_edwin_007_018989", "NO_CONTACT", "RACKET_ID", 3,
     "PLAYER_TRACK_OR_LOCAL_ID", "C", "ASSOCIATED", None,
     "lunging far-court player with the racket at the end of the reaching arm"),
    ("ai_video2_edwin_005_019230", "NO_CONTACT", "RACKET_ID", 1,
     "PLAYER_TRACK_OR_LOCAL_ID", "A", "ASSOCIATED", None,
     "the racket sits between two near players; the hand on the grip belongs to the left "
     "one, whose forearm is visible entering the box"),
    ("ai_video2_edwin_009_019333", "NO_CONTACT", "AMBIGUOUS", None, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "far court, the box falls between two lunging players' legs"),
    ("ai_video2_edwin_005_019402", "NO_CONTACT", "RACKET_ID", 1,
     "PLAYER_TRACK_OR_LOCAL_ID", "A", "ASSOCIATED", None,
     "racket hanging from the near-left player's hand, head visible against the floor"),
    # ------------------------------------------------------------- video3_usopen
    ("ai_video3_usopen_004_006330", "NO_CONTACT", "NO_RACKET", None,
     "NO_ATTRIBUTABLE_PLAYER", None, "NOT_ASSOCIATED", None,
     "the box is on a plastic DRINKS BOTTLE the player is drinking from. Real rackets are "
     "visible in the kit bag lower in the same frame and are a different box"),
    ("ai_video3_usopen_004_006394", "NO_CONTACT", "RACKET_ID", 1,
     "NO_ATTRIBUTABLE_PLAYER", None, "NOT_ASSOCIATED", None,
     "a genuine racket lying in an open KIT BAG. Nobody is holding it, so there is no "
     "player to attribute it to - RACKET_ID and NO_ATTRIBUTABLE_PLAYER together"),
    ("ai_video3_usopen_004_006510", "NO_CONTACT", "NO_RACKET", None,
     "NO_ATTRIBUTABLE_PLAYER", None, "NOT_ASSOCIATED", None,
     "the drinks bottle again, at a later moment of the same break"),
    ("ai_video3_usopen_004_006828", "NO_CONTACT", "RACKET_ID", 1,
     "NO_ATTRIBUTABLE_PLAYER", None, "NOT_ASSOCIATED", None,
     "rackets in the open kit bag; both people present are standing away from it"),
    # ------------------------------------------------------------- video4_allindia
    ("ai_video4_allindia_005_001426", "NO_CONTACT", "AMBIGUOUS", None, "AMBIGUOUS", None,
     "AMBIGUOUS", None, "heavy motion blur; the box covers a moving leg"),
    ("ai_video4_allindia_006_001470", "AMBIGUOUS", "AMBIGUOUS", None, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "two players meeting at the net with two shuttle candidates in frame; the moment is "
     "too blurred to settle either question"),
    ("ai_video4_allindia_005_001500", "NO_CONTACT", "AMBIGUOUS", None, "AMBIGUOUS", None,
     "AMBIGUOUS", None, "blurred close pass; the box covers a leg"),
    ("ai_video4_allindia_006_001590", "NO_CONTACT", "RACKET_ID", 1,
     "PLAYER_TRACK_OR_LOCAL_ID", "A", "ASSOCIATED", None,
     "racket held down at the near player's side, directly under that player's own box"),
    ("ai_video4_allindia_006_001620", "NO_CONTACT", "RACKET_ID", 2,
     "PLAYER_TRACK_OR_LOCAL_ID", "B", "ASSOCIATED", None,
     "racket alongside the walking player's leg, inside that player's box"),
    ("ai_video4_allindia_006_001710", "NO_CONTACT", "RACKET_ID", 1, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "the racket sits in the GAP between two players walking side by side and neither hand "
     "is visible on the grip"),
    ("ai_video4_allindia_001_001710", "NO_CONTACT", "RACKET_ID", 2, "AMBIGUOUS", None,
     "AMBIGUOUS", None, "same gap between the same two walking players, one frame apart"),
    ("ai_video4_allindia_006_001740", "NO_CONTACT", "RACKET_ID", 1, "AMBIGUOUS", None,
     "AMBIGUOUS", None, "same gap again; no hand is visible on the grip"),
    ("ai_video4_allindia_005_001755", "NO_CONTACT", "RACKET_ID", 1, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "a racket is visible but the nearer player's body is occluded by the other, so no "
     "letter can be tied to it"),
    ("ai_video4_allindia_006_001770", "NO_CONTACT", "RACKET_ID", 1, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "TWO OVERLAPPING PLAYER BOXES cover the same person, so no single letter identifies "
     "the holder even though the holder is obvious to the eye"),
    ("ai_video4_allindia_001_001846", "NO_CONTACT", "RACKET_ID", 2,
     "PLAYER_TRACK_OR_LOCAL_ID", "C", "ASSOCIATED", None,
     "racket at the right-hand player's own side, well clear of the other player"),
    ("ai_video4_allindia_006_001992", "NO_CONTACT", "RACKET_ID", 1,
     "PLAYER_TRACK_OR_LOCAL_ID", "A", "ASSOCIATED", None,
     "racket at the left player's side; the second player is a body-width away"),
    # ------------------------------------------------------------- video5_lindan
    ("ai_video5_lindan_002_000030", "AMBIGUOUS", "RACKET_ID", 1,
     "PLAYER_TRACK_OR_LOCAL_ID", "B", "ASSOCIATED", None,
     "far player lunging at the net with the racket at the end of the reaching arm; the "
     "shuttle cannot be located so the contact question is left open"),
    ("ai_video5_lindan_001_000060", "NO_CONTACT", "RACKET_ID", 1,
     "PLAYER_TRACK_OR_LOCAL_ID", "A", "ASSOCIATED", None,
     "racket handle at the near player's hand; the shuttle is on the floor away from it"),
    ("ai_video5_lindan_002_000152", "AMBIGUOUS", "RACKET_ID", 2,
     "PLAYER_TRACK_OR_LOCAL_ID", "B", "ASSOCIATED", None,
     "far player in a lunge with the racket at their side; shuttle not visible"),
    ("ai_video5_lindan_003_000210", "NO_CONTACT", "AMBIGUOUS", None, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "the box lies on the player's own dark kit; a racket cannot be separated from it"),
    ("ai_video5_lindan_003_000300", "NO_CONTACT", "AMBIGUOUS", None, "AMBIGUOUS", None,
     "AMBIGUOUS", None, "dark racket against dark kit at the hip; not separable"),
    ("ai_video5_lindan_002_000390", "AMBIGUOUS", "AMBIGUOUS", None, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "the shuttle is airborne and a lunge is in progress, but the subject box covers court "
     "and sleeve rather than an identifiable racket"),
    ("ai_video5_lindan_003_000497", "NO_CONTACT", "AMBIGUOUS", None, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "the box is on the reaching arm rather than on a visible racket; the shuttle is high "
     "above the net"),
    ("ai_video5_lindan_004_000660", "AMBIGUOUS", "AMBIGUOUS", None, "AMBIGUOUS", None,
     "AMBIGUOUS", None,
     "a serve is being prepared with the shuttle in the free hand; the subject box covers "
     "the torso and no racket is separable"),
]


def annotations():
    """The reviewer's raw labels, in packet order. Never rewritten in place."""
    from src.eval import attribution_ground_truth as G
    out = []
    for (eid, contact, racket, rno, player, letter, pair, clet, note) in ROWS:
        unsettled = (player in G.UNSETTLED_TRUTH or racket in G.UNSETTLED_TRUTH
                     or contact in G.UNSETTLED_TRUTH or pair in G.UNSETTLED_TRUTH)
        out.append(G.make_annotation(
            event_id=eid, reviewer_id=REVIEWERS[0]["reviewer_id"], review_timestamp=TS,
            contact_truth=contact, racket_truth=racket, racket_number=rno,
            player_truth=player, player_letter=letter, player_racket_truth=pair,
            contact_player_letter=clet,
            optional_reason=("" if unsettled else note),
            abstention_reason=(note if unsettled else "")))
    return out
