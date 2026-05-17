"""Compaction provider — wraps ``agent_framework.CompactionProvider`` with orphan sanitization.

SlidingWindowStrategy may split tool-call chains when the assistant ``function_call``
and its ``function_result`` land in different message groups.  Foundry rejects requests
containing a ``function_result`` without its matching ``function_call`` (HTTP 400).

This module builds a ``CompactionProvider`` with a patched ``before_run`` that:

1. Runs the original sliding-window compaction.
2. Scans for orphaned ``function_call`` / ``function_result`` pairs.
3. Removes the orphans so the request stays valid.
4. Logs the effectiveness of both steps.
"""

from __future__ import annotations

import logging
from typing import Any

from agent_framework import CompactionProvider, SlidingWindowStrategy

_log = logging.getLogger("compaction")

# Sidecar containers that SlidingWindow may split — kept here for documentation,
# but the orphan logic is call-id based, not container-name based.


def _sanitize_orphaned_tool_pairs(ctx: Any) -> int:
    """Remove messages with orphaned function_call/function_result after compaction.

    Returns the number of messages removed.
    """
    fc_ids: set[str] = set()
    tool_ids: set[str] = set()

    for sid in ctx.context_messages:
        for m in ctx.context_messages[sid]:
            for c in (m.contents or []):
                if c.type == "function_call" and c.call_id:
                    fc_ids.add(c.call_id)
                elif c.type == "function_result" and c.call_id:
                    tool_ids.add(c.call_id)

    orphan_tool_ids = tool_ids - fc_ids
    orphan_fc_ids = fc_ids - tool_ids

    if not orphan_tool_ids and not orphan_fc_ids:
        return 0

    removed = 0
    for sid in list(ctx.context_messages):
        cleaned: list[Any] = []
        for m in ctx.context_messages[sid]:
            has_orphan = False
            for c in (m.contents or []):
                if c.type == "function_result" and c.call_id in orphan_tool_ids:
                    has_orphan = True
                    break
                if c.type == "function_call" and c.call_id in orphan_fc_ids:
                    has_orphan = True
                    break
            if has_orphan:
                removed += 1
                continue
            cleaned.append(m)
        ctx.context_messages[sid] = cleaned
    return removed


def build_compaction_provider(
    *,
    history_source_id: str,
    keep_last_groups: int = 4,
) -> CompactionProvider:
    """Create a ``CompactionProvider`` with orphan-safe sliding window.

    Parameters
    ----------
    history_source_id:
        The ``source_id`` of the ``HistoryProvider`` whose messages will be
        compacted (must match ``ConversationProvider.source_id``).
    keep_last_groups:
        Number of recent message groups to keep after compaction.
    """
    provider = CompactionProvider(
        before_strategy=SlidingWindowStrategy(keep_last_groups=keep_last_groups),
        history_source_id=history_source_id,
    )

    _orig_before_run = provider.before_run

    async def _logged_before_run(**kwargs: Any) -> Any:
        ctx = kwargs.get("context")
        before_count = len(ctx.get_messages()) if ctx else 0
        result = await _orig_before_run(**kwargs)
        after_count = len(ctx.get_messages()) if ctx else 0

        sanitized = _sanitize_orphaned_tool_pairs(ctx) if ctx else 0
        final_count = len(ctx.get_messages()) if ctx else after_count

        _log.info(
            "before_run: %d msgs → %d msgs (sanitized %d orphans → %d msgs)",
            before_count,
            after_count,
            sanitized,
            final_count,
        )
        return result

    provider.before_run = _logged_before_run  # type: ignore[assignment]
    return provider
