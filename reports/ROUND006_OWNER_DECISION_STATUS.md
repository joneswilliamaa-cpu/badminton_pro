# Round 006: owner decision status

For the project owner. Date: 2026-11-20. Detail: `ROUND006_OWNER_DECISION_REGISTER.md`.

| Outcome this round | Count | IDs |
| --- | --- | --- |
| Approved and applied | 9 | 1d, 1e, 2, 15a (mandatory limits; values still pending), 16, 18, 19, 20, 21 (as P10b) |
| Rejected (applied as a revert, P09) | 4 | 1a, 1b, 1c, 1f |
| Approved, then withdrawn after new information | 1 | 5 (P04) |
| Pending: owner choice | 14 | 3, 4, 6, 14, 15b, 17, 22, 23, 24, 25, 26, 27, 28, 29 |
| Pending: configuration / Docker | 2 | 7, 8 |
| Blocked: external parties | 5 | 9, 10, 11, 12, 13 |
| **Total rows** | **35** | the 29 of round 005 plus 24 to 29 |

## Decisions without patches: proposals ready for you (G11)

| ID | Proposal |
| --- | --- |
| 3 | Keep D1 to D4 for doubles slots and "Player 1/2" for singles display. `PLAYER_01/02` already mean the court halves, so reusing them for people would be ambiguous |
| 4 | Keep enforcement at the service boundary, which is tested in every enforced process. Add in-file checks only after your changes to `pipeline_service.py` are committed |
| 6 | Keep the O20 sentence: "The breakdown of where X's movement occurred is not available; the court coverage figure below is a separate measurement" |
| 17 | Keep the research apps out of any shared deployment (they are not in the image today) |
| 20 | **decided**: ADMIN without user management |
| 22 | Show the developer toggle to OWNER and ADMIN only |
| 23 | Keep content-addressed storage: identical bytes are stored once, and analyses stay per tenant. Revisit if tenants must never share bytes |

Each proposal is a recommendation, not a decision.
