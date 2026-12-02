# Round 006: patch diff catalog

For the project owner and any reviewer. Date: 2026-11-20. Task BADMINTON-PRODUCTION-READINESS-006, §4.

The exact diff of every owner-decision patch, with its target hashes. Each patch is
applied or reverted only by `scripts/owner_patch.py`, which refuses when a target file
no longer matches its recorded hash. `git apply` is not used (core.autocrlf rewrote whole files).

## P01 (decision 1d): N4: experimental label on every distance and speed metric tile

- State: **APPLIED**. Approval: approved 2026-11-20.
- Existing behaviour → proposed behaviour: Every metric tile for movement_distance, average_speed or maximum_speed (Overview, Players, Performance, Compare) shows 'Experimental estimate: tracking noise is known to inflate this value.' under the value. Other tiles are unchanged. Measured before the patch: the Overview tiles 'Movement Distance 151.27 m', 'Average Speed 1.65 m/s' and 'Maximum Measured Speed 4.00 m/s' carry no label.
- Compatibility impact: wording appears on more tiles; a test that freezes tile HTML may need its expected text updated
- Tests: tests/test_output_safety.py, src/tests/test_dashboard_pillars.py, src/tests/test_coach_dashboard.py, tests/test_movement_smoothing.py
- Rollback: `python -X utf8 scripts/owner_patch.py revert reports/round005_owner_patches/P01.json --confirm`
- `streamlit_app/dashboard/components/metric_card.py`: LF, sha256 before `3c3405eded3d91da`, after `3ee4d925b6769de0`

```diff
--- a/streamlit_app/dashboard/components/metric_card.py
+++ b/streamlit_app/dashboard/components/metric_card.py
@@ -56,8 +56,12 @@
 
 def metric(card_key: str, bundle: Dict[str, Any], icon: str = "", column=None) -> None:
     """A card addressed by metric name, using the public display name."""
+    # owner decision 1d (N4): distance and speed carry the experimental label on every tile
+    from streamlit_app.services import movement_reliability as MR
+    caption = ("\u26a0 " + MR.LABEL + ": tracking noise is known to inflate this value."
+               if MR.is_experimental(card_key) else "")
     cell(RS.display_name(card_key), (bundle.get("cells") or {}).get(card_key),
-         icon, column)
+         icon, column, caption)
 
 
 def fact(label: str, value: Optional[str], icon: str = "", column=None,
```

## P02 (decision 1e): N5: enforce the video container signature on the single-user upload path

- State: **APPLIED**. Approval: approved 2026-11-20.
- Existing behaviour → proposed behaviour: A local (single-operator) upload whose bytes do not start like a video container is refused before it is stored, as the multi-user path already does. Real videos are unaffected.
- Compatibility impact: a test that uploads non-video bytes through the single-user path fails until its payload carries a video header (see the validation record)
- Tests: tests/test_upload_single_user.py, tests/test_upload_isolation.py, src/tests/test_streamlit_dashboard.py, tests/test_security_round005.py
- Rollback: `python -X utf8 scripts/owner_patch.py revert reports/round005_owner_patches/P02.json --confirm`
- `streamlit_app/services/pipeline_service.py`: CRLF, sha256 before `f3aa04b4c1022bae`, after `62f3ecc9dba734fe`

```diff
--- a/streamlit_app/services/pipeline_service.py
+++ b/streamlit_app/services/pipeline_service.py
@@ -174,12 +174,12 @@
     # One isolated lifecycle PER UPLOAD, shared with the multi-user entry (defect O9). The
     # old staging name, `.incoming_<pid><ext>`, was shared by every session of the process,
     # so two uploads at once wrote into each other's file. The content-signature check is
-    # not enforced on this single-user path: `validate_video` decodes the file afterwards.
+    # enforced here too (owner decision 1e, N5), as on the multi-user path.
     from streamlit_app.security import upload_staging as _staging
     try:
         stored = _staging.store_isolated(
             uploaded, clean, size, UPLOAD_DIR, max_bytes=MAX_UPLOAD_BYTES, chunk=chunk,
-            content_check=False,
+            content_check=True,
             root=os.environ.get(_staging.STAGING_ENV) or os.path.join(UPLOAD_DIR, "staging"))
     except _staging.UploadRefused as refusal:
         raise PipelineError(refusal.code if refusal.code in ERROR_MESSAGES else "VIDEO_INVALID",
```

## P03 (decision 2): Blank the legacy player_id for UNCERTAIN and HITTER_UNKNOWN contacts

- State: **APPLIED**. Approval: approved 2026-11-20.
- Existing behaviour → proposed behaviour: After the hitter layer runs, a contact, stroke, event or rally step whose hitter is UNCERTAIN or HITTER_UNKNOWN has player_id None. Older surfaces that read player_id (match report, CSV, per-side tables built from result_for) then show 'Unattributed' instead of the decoder's guess. decoder_player_id keeps the guess for audit. The pinned contact service and its own per-side table are not touched.
- Compatibility impact: per-side contact totals on older surfaces fall (uncertain contacts move to 'Unattributed'); tests that assert the legacy value need review
- Tests: tests/test_contact_attribution.py, tests/test_hitter_pipeline_integration.py, tests/test_canonical_rally_contract.py, tests/test_dashboard_flagged_integration.py
- Rollback: `python -X utf8 scripts/owner_patch.py revert reports/round005_owner_patches/P03.json --confirm`
- `streamlit_app/services/hitter_evidence_service.py`: LF, sha256 before `3ff13ae05d95ff8a`, after `aa7cf00f0026c554`

```diff
--- a/streamlit_app/services/hitter_evidence_service.py
+++ b/streamlit_app/services/hitter_evidence_service.py
@@ -163,6 +163,17 @@
                     step["hitter_player_id"] = None
                 elif step.get("hitter_player_id") is None:
                     step["hitter_player_id"] = patch["hitter_player_id"]
+    # owner decision 2 (round 005 patch P03): where no hitter is committed the legacy
+    # player_id is blanked; the decoder's answer stays in decoder_player_id for audit
+    for rows in ((out.get("contact") or {}).get("events") or [],
+                 (out.get("stroke") or {}).get("events") or [], out.get("events") or []):
+        for row in rows:
+            if row.get("hitter_state") in (UNCERTAIN, HITTER_UNKNOWN):
+                row["player_id"] = None
+    for rally in (out.get("rally") or {}).get("rallies") or []:
+        for step in rally.get("sequence") or []:
+            if step.get("hitter_state") in (UNCERTAIN, HITTER_UNKNOWN):
+                step["player_id"] = None
     counts = outcome["counts"]
     total = sum(counts.values())
     out["hitter_attribution"] = {
@@ -173,8 +184,8 @@
         "inferred_gaps": outcome["inferred_gaps"],
         "inferred_missed_contacts": len(outcome["inferred_gaps"]),
         "evidence_label": EVIDENCE_LABEL,
-        "player_id_field": "unchanged: the decoder's answer. Read hitter_player_id for the "
-                           "hitter this layer commits to.",
+        "player_id_field": "blank where no hitter is committed (owner decision 2); the "
+                           "decoder's answer is in decoder_player_id.",
         "note": ("A hitter is named only where the evidence supports it. Validated on "
                  "synthetic rallies only; accuracy on real play has not been measured.")}
     return out
```

## P04 (decision 5): Per-run stopwatch and failure counter in src/unified_pipeline.py (O7, O19)

- State: **APPLIED THEN REVERTED (owner withdrew it after the fingerprint finding)**. Approval: approved, then withdrawn by the owner the same day.
- Existing behaviour → proposed behaviour: Each run() starts with fresh stage timing and failure counts, so a warm instance reports its own run (about 295 ms per stage) rather than an accumulated 593 / 889 ms. Detection, tracking and every output record are unchanged.
- Compatibility impact: the file is hash-pinned: applying it fails the pins listed in the validation record until the owner re-freezes them
- Tests: src/tests/test_unified_pipeline.py, tests/test_full_validation_pipeline.py
- Rollback: `python -X utf8 scripts/owner_patch.py revert reports/round005_owner_patches/P04.json --confirm`
- `src/unified_pipeline.py`: CRLF, sha256 before `a1c03f4ebc21de88`, after `f3f6eff0c3059871`

```diff
--- a/src/unified_pipeline.py
+++ b/src/unified_pipeline.py
@@ -317,6 +317,10 @@
         Stream the video. Yields nothing; calls on_record(record) per frame so the
         caller can serialise and release. The whole video is never held in memory.
         """
+        # per-run telemetry (defects O7 / O19): a reused instance no longer accumulates
+        # stage timing and failure counts across videos
+        self.watch = Stopwatch(self.watch._sync, self.device)
+        self.failures = ComponentFailure()
         vcfg = self.cfg["video"]
         rt = self.cfg["runtime"]
         reader = VideoReader(video, float(vcfg["start_sec"]), float(vcfg["seconds"]),
```

## P05 (decision 15): Resource limits for the app container as required, owner-set values

- State: **NOT APPLIED: superseded by P05b (its hash guard refused it after P08, by design)**. Approval: approved (applied as P05b).
- Existing behaviour → proposed behaviour: docker compose refuses to start the app until APP_CPU_LIMIT and APP_MEMORY_LIMIT are set; the values are the owner's (no value is chosen by this patch). Stop grace period defaults to 60 s so a running request can finish.
- Compatibility impact: the deployment needs two more settings; a GPU reservation is separate
- Tests: tests/test_secure_deployment.py, tests/test_production_release_gate.py
- Rollback: `python -X utf8 scripts/owner_patch.py revert reports/round005_owner_patches/P05.json --confirm`
- `deploy/secure/docker-compose.yml`: LF, sha256 before `673fdf15f08fb521`, after `8ae0e32ed9f26d33`

```diff
--- a/deploy/secure/docker-compose.yml
+++ b/deploy/secure/docker-compose.yml
@@ -36,6 +36,14 @@
       - access:/data/access
     networks: [backend]
     expose: ["8502"]          # private network only; this service has no published port
+    # owner decision 15: limits are REQUIRED values, chosen by the owner for the host
+    # (ROUND005_RESOURCE_LIMIT_PROPOSAL.md); compose refuses to start without them
+    deploy:
+      resources:
+        limits:
+          cpus: "${APP_CPU_LIMIT:?set APP_CPU_LIMIT (owner decision 15)}"
+          memory: "${APP_MEMORY_LIMIT:?set APP_MEMORY_LIMIT (owner decision 15)}"
+    stop_grace_period: ${APP_STOP_GRACE:-60s}
 
   oauth2-proxy:
     image: quay.io/oauth2-proxy/oauth2-proxy:${OAUTH2_PROXY_TAG:?pin an exact oauth2-proxy version and digest}
```

## P05b (decision 15): Resource limits for the app container as required, owner-set values

- State: **APPLIED**. Approval: approved (as P05).
- Existing behaviour → proposed behaviour: docker compose refuses to start the app until APP_CPU_LIMIT and APP_MEMORY_LIMIT are set; the values are the owner's (no value is chosen by this patch). Stop grace period defaults to 60 s so a running request can finish.
- Compatibility impact: the deployment needs two more settings; a GPU reservation is separate
- Tests: tests/test_secure_deployment.py, tests/test_production_release_gate.py
- Rollback: `python -X utf8 scripts/owner_patch.py revert reports/round006_owner_patches/P05b.json --confirm`
- `deploy/secure/docker-compose.yml`: LF, sha256 before `d3f6951394a10030`, after `3d2a585d8f883e61`

```diff
--- a/deploy/secure/docker-compose.yml
+++ b/deploy/secure/docker-compose.yml
@@ -39,6 +39,14 @@
       - appdata:/app/outputs
     networks: [backend]
     expose: ["8502"]          # private network only; this service has no published port
+    # owner decision 15: limits are REQUIRED values, chosen by the owner for the host
+    # (ROUND005_RESOURCE_LIMIT_PROPOSAL.md); compose refuses to start without them
+    deploy:
+      resources:
+        limits:
+          cpus: "${APP_CPU_LIMIT:?set APP_CPU_LIMIT (owner decision 15)}"
+          memory: "${APP_MEMORY_LIMIT:?set APP_MEMORY_LIMIT (owner decision 15)}"
+    stop_grace_period: ${APP_STOP_GRACE:-60s}
 
   oauth2-proxy:
     image: quay.io/oauth2-proxy/oauth2-proxy:${OAUTH2_PROXY_TAG:?pin an exact oauth2-proxy version and digest}
```

## P06 (decision 16): Match report: per-player counts by hitter state beside the decoder table

- State: **APPLIED**. Approval: approved 2026-11-20.
- Existing behaviour → proposed behaviour: The match report JSON gains the same 'hitter_attribution' block the event report has (per player: confirmed and inferred kept apart; uncertain and unknown counted as not attributed), and labels its existing per-player table as the side decoder's assignment.
- Compatibility impact: the JSON export gains two keys; a consumer with a strict schema may need it
- Tests: tests/test_contact_attribution.py, tests/test_stroke_report_diagnostics.py, src/tests/test_match_format.py, src/tests/test_production_dashboard.py
- Rollback: `python -X utf8 scripts/owner_patch.py revert reports/round005_owner_patches/P06.json --confirm`
- `streamlit_app/services/match_report_service.py`: LF, sha256 before `71a23fc8697e0bdb`, after `f62036babf5de378`

```diff
--- a/streamlit_app/services/match_report_service.py
+++ b/streamlit_app/services/match_report_service.py
@@ -37,6 +37,7 @@
     sys.path.insert(0, ROOT)
 
 from streamlit_app.services import match_format_service as MF            # noqa: E402
+from streamlit_app.services import contact_attribution_service as CAS    # noqa: E402
 from streamlit_app.services import stroke_report_diagnostics as SRD      # noqa: E402
 
 
@@ -206,6 +207,11 @@
         "pipeline_stages": (diagnostics or {}).get("stages"),
         "court_check": (diagnostics or {}).get("court"),
         "players": players,
+        # owner decision 16: the per-player table above counts the side decoder's
+        # assignment; this block counts only committed hitters (canonical_contact/1)
+        "players_counted_by": "side decoder assignment, not hitter attribution",
+        "hitter_attribution": CAS.report_section(
+            result, (analysis or {}).get("session_id")),
         # THE FORMAT HEADER. A file read on its own must say what a row is a total over,
         # because "player_01: 6 contacts" in a doubles export is two people's work and
         # nothing else in the file would reveal it.
```

## P07 (decision 18): Serialise display-name writes inside player_display_service (root fix)

- State: **APPLIED**. Approval: approved 2026-11-20.
- Existing behaviour → proposed behaviour: Renames in one process can no longer overwrite each other. Round 005 measured 20 of 20 trials losing a name with 2 simultaneous writers. The guard already serialises writes in every enforced (multi-user) process; this patch covers the single-operator path and any caller that bypasses the guard. Several processes sharing one store would still need a file lock.
- Compatibility impact: none known; writes wait for one another (milliseconds)
- Tests: tests/test_security_round005.py, src/tests/test_player_display_names.py, tests/test_player_naming.py
- Rollback: `python -X utf8 scripts/owner_patch.py revert reports/round005_owner_patches/P07.json --confirm`
- `streamlit_app/services/player_display_service.py`: LF, sha256 before `ab579086c6e5cfaf`, after `dfc8bda64705d70a`

```diff
--- a/streamlit_app/services/player_display_service.py
+++ b/streamlit_app/services/player_display_service.py
@@ -46,6 +46,7 @@
 from __future__ import annotations
 
 import io
+import threading
 import json
 import os
 import re
@@ -201,6 +202,9 @@
     return out
 
 
+_STORE_LOCK = threading.Lock()     # owner decision 18: one writer at a time
+
+
 def assign_name(analysis: Optional[Dict[str, Any]], track_id: str,
                 name: Optional[str]) -> Dict[str, Any]:
     """
@@ -211,12 +215,13 @@
     video, session = video_id(analysis), analysis_id(analysis)
     key = scope_key(video, session, str(track_id))
     text = clean_name(name)
-    store = _load_store()
-    if text:
-        store[key] = text
-    else:
-        store.pop(key, None)
-    saved = _write_store(store)
+    with _STORE_LOCK:                # read, change, replace: never interleaved
+        store = _load_store()
+        if text:
+            store[key] = text
+        else:
+            store.pop(key, None)
+        saved = _write_store(store)
     return {"service_version": SERVICE_VERSION, "key": key, "name": text or None,
             "saved": saved, "video_id": video, "analysis_id": session,
             "track_id": str(track_id),
```

## P08 (decision 19): Give the production container a writable, persistent data volume

- State: **APPLIED**. Approval: approved 2026-11-20.
- Existing behaviour → proposed behaviour: In the compose deployment the app's root filesystem is read-only and only /data/uploads and /data/access are writable, but the app writes to /app/outputs (uploads, analyses, the name store, scoreboards). The patch mounts a named volume at /app/outputs, creates it owned by the runtime user, and moves upload staging onto the same volume so the final rename stays atomic.
- Compatibility impact: needs a Docker build to confirm; backups must now include the appdata volume
- Tests: tests/test_secure_deployment.py, tests/test_asset_governance.py, tests/test_release_readiness.py
- Rollback: `python -X utf8 scripts/owner_patch.py revert reports/round005_owner_patches/P08.json --confirm`
- `deploy/secure/docker-compose.yml`: LF, sha256 before `673fdf15f08fb521`, after `d3f6951394a10030`
- `Dockerfile`: LF, sha256 before `b698a28c51382121`, after `dd6e34c3c1fdbd88`

```diff
--- a/deploy/secure/docker-compose.yml
+++ b/deploy/secure/docker-compose.yml
@@ -29,11 +29,14 @@
       BADMINTON_ACCESS_ROLES_FILE: /run/secrets/access_roles
       BADMINTON_OWNERSHIP_REGISTRY: /data/access/ownership.json
       BADMINTON_ACCESS_AUDIT_LOG: /data/access/audit.jsonl
-      BADMINTON_UPLOAD_STAGING_DIR: /data/uploads/staging
+      BADMINTON_UPLOAD_STAGING_DIR: /app/outputs/uploads/staging
     secrets: [proxy_shared_secret, access_roles]
     volumes:
       - uploads:/data/uploads
       - access:/data/access
+      # owner decision 19: the app writes uploads, analyses, names and scoreboards
+      # under /app/outputs; with read_only: true it needs a volume there
+      - appdata:/app/outputs
     networks: [backend]
     expose: ["8502"]          # private network only; this service has no published port
 
@@ -77,6 +80,7 @@
 volumes:
   uploads: {}
   access: {}
+  appdata: {}
 
 secrets:
   proxy_shared_secret:
--- a/Dockerfile
+++ b/Dockerfile
@@ -51,8 +51,8 @@
       org.opencontainers.image.description="Coach dashboard without model weights; inference unavailable until models are PACKAGE_APPROVED" \
       org.opencontainers.image.licenses="NOASSERTION"
 RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin coach \
- && mkdir -p /data/uploads \
- && chown coach:coach /data/uploads
+ && mkdir -p /data/uploads /app/outputs \
+ && chown coach:coach /data/uploads /app/outputs
 COPY --from=deps /opt/venv /opt/venv
 COPY --from=verify --chown=coach:coach /stage /app
 ENV PATH=/opt/venv/bin:$PATH \
@@ -67,7 +67,7 @@
 WORKDIR /app
 USER coach
 EXPOSE 8502
-VOLUME ["/data/uploads"]
+VOLUME ["/data/uploads", "/app/outputs"]
 HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
     CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8502/_stcore/health', timeout=4).status == 200 else 1)"]
 # The container starts the MULTI-USER entry (secure_app.py), which shows nothing until the caller
```

## P09 (decision 1a/1b/1c): Reject the round-004 edits to your three files (restore their pre-round-004 bytes)

- State: **APPLIED**. Approval: approved 2026-11-20 (clarified after a contradictory answer).
- Existing behaviour → proposed behaviour: Restores event_report_service.py, views/players.py and views/overview.py to the exact bytes they had before round 004: the report's hitter section, the swap warnings on Players and Overview, and the refused-rename message are removed. Apply only the files of the decisions you reject (edit the patch file to keep only those entries).
- Compatibility impact: the round-004 tests that pin these surfaces fail by design (listed in the validation record); removing them is part of the rejection
- Tests: tests/test_contact_attribution.py, tests/test_identity_warnings.py, tests/test_doubles_identity_integration.py
- Rollback: `python -X utf8 scripts/owner_patch.py revert reports/round005_owner_patches/P09.json --confirm`
- `streamlit_app/services/event_report_service.py`: LF, sha256 before `fab6cdc6a0bbb8f5`, after `8e3b179a9a5a9268`
- `streamlit_app/dashboard/views/players.py`: LF, sha256 before `898afab51834532d`, after `381ab2f637ff0e34`
- `streamlit_app/dashboard/views/overview.py`: LF, sha256 before `dc41a0c8d55f8cf7`, after `d7e5551c86cc73f7`

```diff
--- a/streamlit_app/services/event_report_service.py
+++ b/streamlit_app/services/event_report_service.py
@@ -100,11 +100,7 @@
     stroke_counts = [r["stroke_count"] for r in (rally.get("rallies") or [])
                      if r.get("stroke_count") is not None]
 
-    from streamlit_app.services import contact_attribution_service as CAS
-    hitter_section = CAS.report_section(result, analysis.get("session_id"))
-
     return {
-        "hitter_attribution": hitter_section,
         "service_version": SERVICE_VERSION,
         "generated_at": _now(),
         "title": "Badminton AI — Contact, Stroke and Rally Report",
@@ -279,9 +275,6 @@
         add("")
         add("### Contacts per player")
         add("")
-        add("_Side decoder assignment, not hitter attribution: see \"Hitter attribution\" "
-            "below for which contacts have a confirmed or inferred hitter._")
-        add("")
         add("| Player | Contacts |")
         add("|---|---|")
         for player, count in sorted(contact["contacts_per_player"].items()):
@@ -362,36 +355,6 @@
                     add(f"{step['order']}. {_fmt(step['player'])} — {step['stroke']} "
                         f"({_fmt(step['confidence'])})")
             add("")
-
-    # ---------------- hitter attribution
-    hitter = report.get("hitter_attribution") or {}
-    if hitter:
-        add(f"## Hitter attribution ({hitter.get('provenance')})")
-        add("")
-        if not hitter.get("available"):
-            add(f"**Not evaluated.** {_fmt(hitter.get('message'))}")
-        else:
-            counts = hitter.get("counts") or {}
-            add("| Hitter state | Contacts |")
-            add("|---|---|")
-            for state in ("CONFIRMED", "INFERRED", "UNCERTAIN", "HITTER_UNKNOWN"):
-                add(f"| {state} | {counts.get(state, 0)} |")
-            add("")
-            add("| Player | Confirmed contacts | Confirmed strokes | Inferred contacts | "
-                "Inferred strokes |")
-            add("|---|---|---|---|---|")
-            for row in hitter.get("players") or []:
-                add(f"| {row['player_id']} | {row['CONFIRMED']['contacts']} | "
-                    + (", ".join(f"{k}: {v}" for k, v in row["CONFIRMED"]["by_stroke"].items())
-                       or "none named")
-                    + f" | {row['INFERRED']['contacts']} | "
-                    + (", ".join(f"{k}: {v}" for k, v in row["INFERRED"]["by_stroke"].items())
-                       or "none named") + " |")
-            add("")
-            add(f"_{hitter.get('rule')} Inferred contacts are never added to confirmed ones. "
-                f"Attribution confidence is not calibrated. Real-world accuracy: "
-                f"{hitter.get('real_world_accuracy')}._")
-        add("")
 
     # ---------------- players
     players = report["player_analysis"]
--- a/streamlit_app/dashboard/views/players.py
+++ b/streamlit_app/dashboard/views/players.py
@@ -34,7 +34,6 @@
 from streamlit_app.services import match_format_service as MF          # noqa: E402
 from streamlit_app.services import output_safety as SAFE                # noqa: E402
 from streamlit_app.dashboard.components import format_notice as FN     # noqa: E402
-from streamlit_app.dashboard.components import identity_warnings as IW  # noqa: E402
 
 
 def _format_notice(ctx) -> None:
@@ -132,10 +131,7 @@
         if row[1].button("Save name", key=f"pl_save_{track}", width="stretch",
                          type="primary"):
             result = PDS.assign_name(ctx["analysis"], track, typed)
-            if not result["saved"] and result.get("refused") == "ACCESS_DENIED":
-                st.error("Your role cannot rename players in this analysis, so the name "
-                         "was not saved.")
-            elif not result["saved"]:
+            if not result["saved"]:
                 st.error("The name could not be written to disk, so it was not saved.")
             else:
                 st.rerun()
@@ -277,7 +273,6 @@
         return
     _format_notice(ctx)
     _identity_notice(ctx)
-    IW.show(ctx, detail=True)
     _doubles_slots(ctx)
     _identity_debug(ctx)
     track = ST.selected_track(ctx)
--- a/streamlit_app/dashboard/views/overview.py
+++ b/streamlit_app/dashboard/views/overview.py
@@ -413,8 +413,6 @@
     _match_score(ctx)
     st.divider()
     _format_notice(ctx)
-    from streamlit_app.dashboard.components import identity_warnings as IW
-    IW.show(ctx)
     _event_summary(ctx)
     st.divider()
 
```

## P10 (decision 21): Upgrade three runtime pins with published security fixes (certifi, pillow, urllib3)

- State: **NOT APPLIED: failed its compatibility condition (streamlit 1.62.0 requires pillow<13)**. Approval: approved conditionally; condition failed.
- Existing behaviour → proposed behaviour: The production image installs certifi 2026.10.18, pillow 13.0.0 and urllib3 2.8.0, the lowest versions that fix every advisory OSV lists for the current pins (60 distinct advisories: certifi 1, pillow 56, urllib3 3; ROUND005_DEPENDENCY_SCAN.json).
- Compatibility impact: pillow 13 is a major version: Streamlit and reportlab compatibility must be confirmed by installing it and running the full regression and an image build (NOT_VALIDATED here); the development and inference locks pin the same versions and should move together
- Tests: tests/test_release_readiness.py, tests/test_production_release_gate.py
- Rollback: `python -X utf8 scripts/owner_patch.py revert reports/round005_owner_patches/P10.json --confirm`
- `requirements/runtime.lock.txt`: LF, sha256 before `88b5a3ba8f6cab0c`, after `ca1b95b0f6647458`

```diff
--- a/requirements/runtime.lock.txt
+++ b/requirements/runtime.lock.txt
@@ -7,7 +7,7 @@
 attrs==26.1.0
 av==18.0.0
 blinker==1.9.0
-certifi==2026.7.22
+certifi==2026.10.18
 charset-normalizer==3.4.9
 click==8.4.2
 h11==0.16.0
@@ -24,7 +24,7 @@
 opencv-python-headless==4.10.0.84
 packaging==26.3
 pandas==2.3.3
-pillow==12.2.0
+pillow==13.0.0
 plotly==7.0.0
 protobuf==7.35.1
 pyarrow==25.0.1
@@ -44,7 +44,7 @@
 toml==0.10.2
 typing_extensions==4.15.0
 tzdata==2026.3
-urllib3==2.7.0
+urllib3==2.8.0
 uvicorn==0.52.1
 watchdog==6.0.0
 websockets==16.1.1
```

## P10b (decision 21): Runtime security pins within Streamlit 1.62's constraints: certifi 2026.10.18, urllib3 2.8.0, pillow 12.3.0

- State: **APPLIED**. Approval: approved 2026-11-20 after the P10 finding.
- Existing behaviour → proposed behaviour: The production image installs certifi 2026.10.18 and urllib3 2.8.0 (every OSV advisory for the old pins fixed) and pillow 12.3.0 (13 of 56 pillow advisories fixed; 43 remain because pillow 13 conflicts with streamlit 1.62.0's pillow<13).
- Compatibility impact: none recorded
- Tests: compat probe (image formats, EXIF, resize, OpenCV round-trip, reportlab PDF, match-report PDF, HTTPS with certifi), 12 focused modules under both library sets: no difference, pip check: no broken requirements
- Rollback: `python -X utf8 scripts/owner_patch.py revert reports/round006_owner_patches/P10b.json --confirm`
- `requirements/runtime.lock.txt`: LF, sha256 before `88b5a3ba8f6cab0c`, after `b12df87ccb1c3d37`

```diff
--- a/requirements/runtime.lock.txt
+++ b/requirements/runtime.lock.txt
@@ -7,7 +7,7 @@
 attrs==26.1.0
 av==18.0.0
 blinker==1.9.0
-certifi==2026.7.22
+certifi==2026.10.18
 charset-normalizer==3.4.9
 click==8.4.2
 h11==0.16.0
@@ -24,7 +24,7 @@
 opencv-python-headless==4.10.0.84
 packaging==26.3
 pandas==2.3.3
-pillow==12.2.0
+pillow==12.3.0
 plotly==7.0.0
 protobuf==7.35.1
 pyarrow==25.0.1
@@ -44,7 +44,7 @@
 toml==0.10.2
 typing_extensions==4.15.0
 tzdata==2026.3
-urllib3==2.7.0
+urllib3==2.8.0
 uvicorn==0.52.1
 watchdog==6.0.0
 websockets==16.1.1
```

## P11 (decision 20): ADMIN without manage_users (least privilege)

- State: **APPLIED**. Approval: approved 2026-11-20 (decision 20: ADMIN without user management).
- Existing behaviour → proposed behaviour: ADMIN keeps every permission except manage_users. Today manage_users is checked by one action: assigning an owner to an unowned record (ownership.assign). After the patch only OWNER can do that.
- Compatibility impact: an ADMIN who used to assign unowned legacy records can no longer do so
- Tests: tests/test_access_control.py, tests/test_authorization_final.py, tests/test_service_boundary.py, tests/test_authorization_round006.py
- Rollback: `python -X utf8 scripts/owner_patch.py revert reports/round006_owner_patches/P11.json --confirm`
- `streamlit_app/security/policy.py`: LF, sha256 before `7dfdbda74206a74c`, after `9be78e08a649e5e5`

```diff
--- a/streamlit_app/security/policy.py
+++ b/streamlit_app/security/policy.py
@@ -30,7 +30,9 @@
 
 GRANTS = {
     OWNER: frozenset(PERMISSIONS),
-    ADMIN: frozenset(PERMISSIONS) - {MANAGE_USERS} | {MANAGE_USERS},
+    # owner decision 20 (round 006): ADMIN administers everything except users; only
+    # OWNER manages users (and so assigns ownership of unowned records)
+    ADMIN: frozenset(PERMISSIONS) - {MANAGE_USERS},
     COACH: frozenset({UPLOAD_VIDEO, RUN_ANALYSIS, VIEW_OWN, VIEW_TENANT, DELETE_OWN_UPLOAD,
                       EXPORT_REPORT, USE_COACH, EDIT_METADATA}),
     ANALYST: frozenset({UPLOAD_VIDEO, RUN_ANALYSIS, VIEW_OWN, VIEW_TENANT,
```

