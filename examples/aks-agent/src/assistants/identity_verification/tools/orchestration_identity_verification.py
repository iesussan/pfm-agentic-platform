"""TL-101: orchestration_identity_verification — Validate operator identity.

Executes Entra ID group membership and TFC team membership checks in parallel
via asyncio.gather.  Persists the result using the SDK's FileCheckpointStorage
(WorkflowCheckpoint), replacing the legacy in-memory _identity_store.

Session contract
----------------
All public functions that read an identity checkpoint require an explicit
``session_id`` (== ``checkpoint_id``).  ``storage.get_latest`` is intentionally
NOT used in production paths — doing so would allow any session to piggyback
on the most-recently-verified checkpoint of another user (cross-session leakage).
"""

from __future__ import annotations

import asyncio
import json
import logging
from functools import lru_cache
from typing import Annotated, Any

from agent_framework import WorkflowCheckpoint, tool
from framework.utils.checkpoint import resolve_checkpoint_storage
from framework.utils.tfc_client import get_tfc_client
from pydantic import Field

from framework.config import get_settings
from framework.utils.entra_client import EntraClient

logger = logging.getLogger(__name__)

_FAILURE_MESSAGE = (
    "No fue posible validar su identidad ni sus permisos para "
    "aprovisionar, ya que su usuario no pertenece al grupo "
    "consultado. Por favor, comuníquese con el equipo de "
    "Administradores Cloud."
)

_WORKFLOW_NAME = "identity-verification"


def _extract_verified_state(checkpoint: Any) -> dict[str, Any] | None:
    """Single predicate: is this checkpoint a verified identity?

    Returns the state dict (with correlation_id injected) if verified,
    None otherwise. ALL verification checks in the system delegate here
    so the meaning of "verified" is defined in exactly one place.
    """
    if checkpoint is None:
        return None
    state = checkpoint.state or {}
    if state.get("identity_state") != "verified":
        return None
    return {**state, "correlation_id": state.get("correlation_id", checkpoint.checkpoint_id)}


async def load_verified_by_id(correlation_id: str) -> dict[str, Any] | None:
    """Load a checkpoint by exact ID and return its state only if verified.

    Used by the identity guard (require_verified_identity) for gates that
    already know their correlation_id.
    """
    try:
        checkpoint = await resolve_checkpoint_storage("identity").load(correlation_id)
        return _extract_verified_state(checkpoint)
    except Exception:  # noqa: BLE001
        return None


async def load_verified_by_user(user_email: str) -> dict[str, Any] | None:
    """Load the most recent verified checkpoint for a user by email.

    Cross-session lookup: finds the latest identity checkpoint for this email
    regardless of the session_id it was created under.  Used by _build_agent
    to skip IdentityAgent when a stateless client (e.g. CLI) reconnects with
    a new session_id but the same user_email.

    Returns None if the storage backend does not support get_latest_by_user
    (i.e. before T2/T3 are deployed) or when no verified checkpoint exists.
    """
    storage = resolve_checkpoint_storage("identity")
    if not hasattr(storage, "get_latest_by_user"):
        return None
    try:
        checkpoint = await storage.get_latest_by_user(
            workflow_name=_WORKFLOW_NAME,
            user_email=user_email,
        )
        return _extract_verified_state(checkpoint)
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------------------
# Identity validation logic (reuses EntraClient / TfcClient directly)
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _get_entra() -> EntraClient:
    settings = get_settings()
    return EntraClient(
        tenant_id=settings.graph_tenant_id,
        client_id=settings.graph_client_id,
        client_secret=settings.graph_client_secret,
    )


async def _run_identity_validation(
    user_email: str,
    tfc_username: str,
    app_code: str,
    organization: str,
) -> dict[str, Any]:
    """Run Entra ID + TFC dual validation in parallel, return {valid, reason}."""
    settings = get_settings()
    entra_group = settings.entra_group_name
    tfc_team_name = settings.tfc_group_prefix + app_code.upper()

    # Parallel execution — both I/O-bound, no dependency between them
    entra_result, tfc_teams_data = await asyncio.gather(
        _get_entra().check_group_membership(user_email, entra_group),
        get_tfc_client().list_teams(q=tfc_team_name),
        return_exceptions=True,
    )

    # Process Entra result
    entra_valid = False
    entra_reason = ""
    if isinstance(entra_result, BaseException):
        entra_reason = f"Entra ID validation error: {entra_result}"
    else:
        entra_valid = entra_result["is_member"]
        if not entra_valid:
            entra_reason = f"Entra ID: user not in group '{entra_group}'"

    # Process TFC result
    tfc_valid = False
    tfc_reason = ""
    if isinstance(tfc_teams_data, BaseException):
        tfc_reason = f"TFC validation error: {tfc_teams_data}"
    else:
        target_team = next(
            (t for t in tfc_teams_data.get("data", []) if t["attributes"]["name"] == tfc_team_name),
            None,
        )
        if target_team is None:
            tfc_reason = f"Team '{tfc_team_name}' not found in organization '{organization}'"
        else:
            team_id = target_team["id"]
            members_data = await get_tfc_client().get_team_members(team_id)
            tfc_valid = any(
                m["attributes"]["username"] == tfc_username for m in members_data.get("data", [])
            )
            if not tfc_valid:
                tfc_reason = f"User '{tfc_username}' is NOT a member of team '{tfc_team_name}'"

    valid = entra_valid and tfc_valid
    reasons: list[str] = []
    if not entra_valid:
        reasons.append(entra_reason)
    if not tfc_valid:
        reasons.append(tfc_reason)

    if not valid:
        reason = "; ".join(reasons)
        logger.warning(
            "Identity validation FAILED for %s (app_code=%s): %s",
            user_email, app_code, reason,
        )
        return {"valid": False, "reason": reason}

    logger.info(
        "Identity validation PASSED for %s (app_code=%s)",
        user_email, app_code,
    )
    return {"valid": True, "reason": None}


# ---------------------------------------------------------------------------
# Tool
# ---------------------------------------------------------------------------


@tool(approval_mode="never_require")
async def verify_identity(
    user_email: Annotated[str, Field(description="Corporate email of the operator")],
    tfc_username: Annotated[str, Field(description="Terraform Cloud username")],
    app_code: Annotated[str, Field(description="Application code (e.g., ABC123)")],
    session_id: Annotated[
        str,
        Field(description="Session ID from the conversation — used as correlation_id"),
    ],
) -> str:
    correlation_id = session_id
    tfc_organization = get_settings().tfc_organization

    result = await _run_identity_validation(
        user_email, tfc_username, app_code, tfc_organization,
    )

    identity_state = "verified" if result["valid"] else "failed"

    # Persist via SDK FileCheckpointStorage
    checkpoint = WorkflowCheckpoint(
        workflow_name=_WORKFLOW_NAME,
        graph_signature_hash="identity",
        checkpoint_id=correlation_id,
        state={
            "correlation_id": correlation_id,
            "identity_state": identity_state,
            "user_email": user_email,
            "tfc_username": tfc_username,
            "app_code": app_code,
            "organization": tfc_organization,
            "failure_reason": result["reason"],
        },
    )
    await resolve_checkpoint_storage("identity").save(checkpoint)

    if not result["valid"]:
        return json.dumps({
            "correlation_id": correlation_id,
            "identity_state": "failed",
            "message": _FAILURE_MESSAGE,
            "failure_reason": result["reason"],
        })

    return json.dumps({
        "correlation_id": correlation_id,
        "identity_state": "verified",
        "organization": tfc_organization,
    })
