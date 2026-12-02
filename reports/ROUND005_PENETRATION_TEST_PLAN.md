# Round 005: independent penetration test package

For an independent, qualified security tester and the project owner who engages them.
Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, B3.

**Status: PENDING_EXTERNAL_SECURITY_REVIEW.** No penetration test has been performed. The
automated tests listed in `ROUND005_SECURITY_REVALIDATION.md` are not a penetration test and
must not be reported as one. Only an independent tester can perform and sign off this activity.
The release gate condition `external_penetration_test` stays pending until
`reports/EXTERNAL_PENTEST_RESULT.json` holds the tester's signed-off result.

## 1. System overview

The product is a badminton video analysis dashboard (Streamlit, Python 3.13):
- Coaches upload match video.
- An analysis subprocess tracks players, the shuttle and contacts.
- Pages show statistics, reports and exports, and an AI Coach answers questions from the
  measured data.
- In production it runs as three containers: nginx (TLS, the only published port), oauth2-proxy
  (OIDC sign-in), and the app on an internal network.

Architecture, trust boundaries, authentication flow, authorization model and threats are in
`ROUND005_THREAT_MODEL.md`. Known findings and their history are in
`ROUND005_SECURITY_REMEDIATION_REGISTER.json`.

## 2. Interface inventory

| Interface | Reached through | Notes |
| --- | --- | --- |
| `GET /healthz` | nginx | static 200 |
| `/oauth2/*` (`start`, `callback`, `sign_out`, `auth`) | nginx to oauth2-proxy | sign-in rate limit 5/min |
| `/` and `/_stcore/*` (HTTP + WebSocket `stream`), `/media/*` | nginx to app, after `auth_request` | every page interaction travels over the Streamlit WebSocket |
| Upload | Streamlit file uploader to the staging lifecycle | 2 GB maximum; extensions `.mp4 .mov .avi .mkv .m4v .webm`; container signature checked on the production path |
| Downloads (PDF, JSON, CSV, exports) | Streamlit download buttons, gated by role (`export_report`) | |
| Back-end service functions | in process | `pipeline_service`: list, load, frames, store, start, stop, cleanup, adopt; name store; scoreboard store; all wrapped by the guard |
| Model server | `127.0.0.1:11434` (Ollama) | outside compose; not reachable from outside the host |

There is no REST API beyond these.

## 3. Test environment requirements

- A dedicated staging deployment built from the exact image to be released, with:
  - the commercial_production mode;
  - a real identity provider tenant created for testing;
  - TLS.
- **Never production data.**
- Synthetic, generated videos only, which the project can provide. **No broadcast, BFMD,
  third-party or unknown-origin footage may be uploaded**: those assets are restricted
  (`ROUND005_DATASET_PROVENANCE_AUDIT.md`).
- The staging host must not be publicly indexed. Restrict access to the tester's addresses if
  possible.
- A snapshot of the staging volumes before testing, so the environment can be restored.

## 4. Test accounts and roles

Created by the owner in the test identity provider and the staging role file. No real person's
account is used.

| Account | Role | Tenant |
| --- | --- | --- |
| owner-a | OWNER | tenant-a |
| admin-a | ADMIN | tenant-a |
| coach-a1, coach-a2 | COACH | tenant-a |
| analyst-a | ANALYST | tenant-a |
| viewer-a | VIEWER | tenant-a |
| coach-b | COACH | tenant-b |
| unmapped | (valid at the provider, absent from the role file) | — |

## 5. Scope

**In scope:**
- authentication and session handling: login, logout, expiry, fixation, cookie flags;
- authorization and tenant isolation through every page and download;
- upload handling:
  - type spoofing, oversize and truncated uploads;
  - concurrent and interrupted uploads;
  - file-name injection and traversal;
- stored and reflected injection: display names, file names, scoreboard labels, Coach questions;
- WebSocket message tampering: session state, widget values;
- error handling and information disclosure;
- nginx configuration: headers, CSP, TLS, rate limits, request smuggling;
- the proxy trust boundary: header injection, direct access to the app;
- AI Coach prompt injection: unsupported claims, data from another tenant;
- denial of service limited to resource-limit verification at low volume, agreed in advance.

**Out of scope:**
- the identity provider itself;
- the hosting provider's infrastructure;
- other tenants' real data;
- any restricted or unknown-origin footage;
- social engineering;
- volumetric denial of service;
- research apps (`identity_gt_app`, `four_player_annotation`, `courtside_viz`), which are not in
  the image.

## 6. Minimum test cases

1. Tenant B cannot list, open, export or rename anything of tenant A through any page, any
   widget state or any download, including by guessing session ids and stored-video paths.
   Round 004 fixed an IDOR through stored-video paths; retest it.
2. A malformed identity is refused. Cases:
   - an empty tenant;
   - an unknown role;
   - a missing e-mail;
   - an unmapped account;
   - a role claim that disagrees with the mapping.
3. Requests that bypass nginx and reach the app directly, with forged `X-Auth-Request-Email`,
   `X-Forwarded-*` and tenant headers, are refused.
4. Session behaviour:
   - logout ends the session;
   - an idle and an absolute expiry end it;
   - a session id from before sign-in is not reused afterwards.
5. Hostile display names, file names and Coach questions never execute in another user's
   browser. Payload classes: script, attribute break, `javascript:` URL, Unicode controls,
   long strings.
6. Upload abuse: a non-video renamed `.mp4`; a stream larger than its declared size; parallel
   identical uploads; an upload interrupted mid-way.
7. Error pages and failed analyses reveal no stack trace, server path or library version
   (fixed in round 005; retest).
8. Rename races: two users renaming at the same moment lose nothing (fixed in round 005 in
   enforced processes; retest).

## 7. Evidence and report format

The tester delivers:
- a report with scope, dates, method, tools and versions, and test accounts used;
- each finding with:
  - severity (CVSS v3.1 or v4.0 vector);
  - affected component;
  - reproduction steps;
  - evidence, redacted of tokens and secrets;
  - recommended fix.

After the fixes:
- a retest with the closure status of each finding;
- a signed summary.

The owner records the result in `reports/EXTERNAL_PENTEST_RESULT.json`: tester organisation,
independent: true, dates, scope and report references, open findings by severity, retest
complete, signed off by. Each finding is entered into
`ROUND005_SECURITY_REMEDIATION_REGISTER.json` → `external_findings`, with severity, evidence,
component, fix, retest and closure status.
