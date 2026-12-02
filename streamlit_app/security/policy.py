"""
Roles and permissions. One table, read by every check.

A permission is granted only by an entry in GRANTS. A role that is missing, misspelt or
unknown has no permissions at all, so a mapping error denies access instead of granting it.
"""
from __future__ import annotations

from typing import FrozenSet

OWNER, ADMIN, COACH, ANALYST, VIEWER = "OWNER", "ADMIN", "COACH", "ANALYST", "VIEWER"
ROLES = (OWNER, ADMIN, COACH, ANALYST, VIEWER)

UPLOAD_VIDEO = "upload_video"
RUN_ANALYSIS = "run_analysis"
VIEW_OWN = "view_own_analyses"
VIEW_TENANT = "view_tenant_analyses"
DELETE_OWN_UPLOAD = "delete_own_upload"
EXPORT_REPORT = "export_report"
USE_COACH = "use_ai_coach"
EDIT_METADATA = "edit_match_metadata"
MANAGE_USERS = "manage_users"
VIEW_ADMIN = "view_administrative_records"
VIEW_UNASSIGNED = "view_unassigned_records"
USE_SERVER_PATH = "analyse_server_side_path"

PERMISSIONS = (UPLOAD_VIDEO, RUN_ANALYSIS, VIEW_OWN, VIEW_TENANT, DELETE_OWN_UPLOAD,
               EXPORT_REPORT, USE_COACH, EDIT_METADATA, MANAGE_USERS, VIEW_ADMIN,
               VIEW_UNASSIGNED, USE_SERVER_PATH)

GRANTS = {
    OWNER: frozenset(PERMISSIONS),
    # owner decision 20 (round 006): ADMIN administers everything except users; only
    # OWNER manages users (and so assigns ownership of unowned records)
    ADMIN: frozenset(PERMISSIONS) - {MANAGE_USERS},
    COACH: frozenset({UPLOAD_VIDEO, RUN_ANALYSIS, VIEW_OWN, VIEW_TENANT, DELETE_OWN_UPLOAD,
                      EXPORT_REPORT, USE_COACH, EDIT_METADATA}),
    ANALYST: frozenset({UPLOAD_VIDEO, RUN_ANALYSIS, VIEW_OWN, VIEW_TENANT,
                        DELETE_OWN_UPLOAD, EXPORT_REPORT, USE_COACH}),
    VIEWER: frozenset({VIEW_OWN, VIEW_TENANT, USE_COACH}),
}


def permissions(role: str) -> FrozenSet[str]:
    return GRANTS.get(str(role or ""), frozenset())


def can(role: str, permission: str) -> bool:
    return permission in permissions(role)
