from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

class EntraClient:
    def __init__(self, tenant_id: str, client_id: str, client_secret: str) -> None:
        from azure.identity.aio import ClientSecretCredential
        from msgraph import GraphServiceClient

        self._credential = ClientSecretCredential(
            tenant_id=tenant_id,
            client_id=client_id,
            client_secret=client_secret,
        )
        self._client = GraphServiceClient(self._credential)  # type: ignore[arg-type]

    async def close(self) -> None:
        """Release underlying credential resources."""
        await self._credential.close()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _resolve_group_id(self, group_name: str) -> str | None:
        """Resolve a group display-name to its object-id via ``$filter``."""
        from kiota_abstractions.base_request_configuration import RequestConfiguration
        from msgraph.generated.groups.groups_request_builder import GroupsRequestBuilder

        query = GroupsRequestBuilder.GroupsRequestBuilderGetQueryParameters(
            filter=f"displayName eq '{group_name}'",
            select=["id", "displayName"],
            top=1,
        )
        config = RequestConfiguration(query_parameters=query)
        result = await self._client.groups.get(request_configuration=config)
        if result and result.value:
            return result.value[0].id
        return None

    # ------------------------------------------------------------------
    # Public API (same signature as before for backward compatibility)
    # ------------------------------------------------------------------

    async def check_group_membership(
        self,
        user_email: str,
        group_name: str,
    ) -> dict[str, Any]:
        # 1. Resolve group name → object-id
        group_id = await self._resolve_group_id(group_name)

        if not group_id:
            logger.warning(
                "Entra ID group '%s' not found (displayName filter returned empty). "
                "Verify the group exists and the SP has Group.Read.All permission.",
                group_name,
            )
            return {
                "is_member": False,
                "group_id": "",
                "message": f"Group '{group_name}' not found in Entra ID",
            }

        # 2. Server-side membership check (1 call, no pagination)
        from msgraph.generated.users.item.check_member_groups.check_member_groups_post_request_body import (  # noqa: E501
            CheckMemberGroupsPostRequestBody,
        )

        request_body = CheckMemberGroupsPostRequestBody(group_ids=[group_id])
        result = await self._client.users.by_user_id(
            user_email,
        ).check_member_groups.post(request_body)

        matched_ids = list(result.value) if result and result.value else []
        is_member = group_id in matched_ids

        return {
            "is_member": is_member,
            "group_id": group_id,
            "message": (
                f"User '{user_email}' is a member of '{group_name}'"
                if is_member
                else f"User '{user_email}' is NOT a member of '{group_name}'"
            ),
        }

    @staticmethod
    def build_group_name(app_code: str) -> str:
        return f"HTFC-CONSUMER-PROJECT-{app_code}"
