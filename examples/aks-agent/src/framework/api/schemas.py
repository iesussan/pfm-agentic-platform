"""Request/response schemas and SSE streaming helpers for the API layer.

Consolidates:
- Pydantic request/response models (previously in utils/rest_api.py)
- SSE content simplification helpers (previously in utils/response_models.py)
"""

from __future__ import annotations

import json
import time
from typing import Annotated, Any, Literal, Optional, Union

from agent_framework import Content, Message, UsageDetails, add_usage_details
from pydantic import BaseModel, Field

from framework.utils.logging import get_logger
from framework.widget_registry import WidgetRegistry

logger = get_logger()


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class TextMessageRequest(BaseModel):
    type: Literal["text"]
    text: str = Field(min_length=1, max_length=5000)


class ImageMessageRequest(BaseModel):
    type: Literal["image"]
    uri: str = Field(min_length=1)
    media_type: str = Field(min_length=1)


CreateMessageRequest = Annotated[
    Union[TextMessageRequest, ImageMessageRequest],
    Field(discriminator="type"),
]


# ---------------------------------------------------------------------------
# Accounts / auth
# ---------------------------------------------------------------------------


class RegisterRequest(BaseModel):
    user_email: str = Field(min_length=1, max_length=255)
    name: str = Field(min_length=1, max_length=255)
    last_name: str = Field(min_length=1, max_length=255)


class TokenResponse(BaseModel):
    token: str
    user_id: str
    user_email: str
    name: str
    last_name: str


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class MessageResponse(BaseModel):
    """Representación serializable de un mensaje para respuestas de la API."""

    role: str
    content: str
    metadata_: Optional[str] = None
    raw_response: Optional[str] = None


# ---------------------------------------------------------------------------
# Message conversion
# ---------------------------------------------------------------------------

def message_request_to_agent_message(
    msg: Union[TextMessageRequest, ImageMessageRequest],
) -> Message:
    """Convert a CreateMessageRequest variant into an agent Message."""
    if msg.type == "text":
        return Message(role="user", contents=[msg.text])
    return Message(role="user", contents=[Content.from_uri(uri=msg.uri, media_type=msg.media_type)])


# ---------------------------------------------------------------------------
# SSE content simplification
# ---------------------------------------------------------------------------

SimplifiedContentType = Literal[
    "text",
    "reasoning",
    "tool_call",
    "tool_result",
    "media",
    "resource",
    "error",
    "approval_request",
    "approval_response",
    "stream_end",
    "conversation_created",
]


def _safe_parse_arguments(content: Content) -> dict[str, Any] | str | None:
    raw = getattr(content, "arguments", None)
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            return raw
    try:
        return dict(raw)
    except Exception:
        return str(raw)


def _simplify_annotations(content: Content) -> list[dict[str, Any]] | None:
    annotations = getattr(content, "annotations", None)
    if not annotations:
        return None
    return [dict(a) for a in annotations]


def _simplify_nested_contents(contents: list[Content] | None, tool_memory: dict[str, Any]) -> list[dict[str, Any]] | None:
    if not contents:
        return None
    result = []
    for c in contents:
        simplified = simplify_content(c, tool_memory)
        if simplified is not None:
            result.append(simplified)
    return result or None


def _make_event(event_type: str, content: dict[str, Any]) -> dict[str, Any]:
    return {"type": event_type, "content": content}


def simplify_content(
    content: Content,
    tool_memory: dict[str, Any],
    widget_registry: WidgetRegistry | None = None,
) -> dict[str, Any] | None:  # noqa: C901
    """Convert an agent_framework Content object into a simplified SSE event dict.

    Returns None for usage-type content (accumulated separately).
    """
    _widgets = widget_registry or WidgetRegistry()
    content_type: str = content.type

    if content_type == "text":
        payload: dict[str, Any] = {"text": content.text or ""}
        annotations = _simplify_annotations(content)
        if annotations:
            payload["annotations"] = annotations
        return _make_event("text", payload)

    if content_type == "text_reasoning":
        payload = {}
        if content.text is not None:
            payload["text"] = content.text
        if getattr(content, "protected_data", None) is not None:
            payload["protected_data"] = content.protected_data
        content_id = getattr(content, "id", None)
        if content_id is not None:
            payload["id"] = content_id
        return _make_event("reasoning", payload)

    if content_type == "function_call":
        call_id = content.call_id
        if call_id is None:
            return None
        # Normalise the current chunk's arguments to a plain string for accumulation
        raw_args = getattr(content, "arguments", None)
        if isinstance(raw_args, dict):
            try:
                raw_args_str: str = json.dumps(raw_args, default=lambda o: o.model_dump() if hasattr(o, "model_dump") else str(o))
            except Exception:
                raw_args_str = str(raw_args)
        elif isinstance(raw_args, str):
            raw_args_str = raw_args
        elif raw_args is not None:
            raw_args_str = str(raw_args)
        else:
            raw_args_str = ""

        if call_id in tool_memory:
            # Append this chunk to the accumulated arguments
            tool_memory[call_id]["arguments"]["arguments"] += raw_args_str
            if raw_args_str:
                tool_memory[call_id]["last_emmited_chunk"] = raw_args_str[-1]
        else:
            # First chunk for this call_id — start tracking
            tool_memory[call_id] = {
                "call_id": call_id,
                "arguments": {
                    "name": content.name,
                    "arguments": raw_args_str,
                },
                "last_emmited_chunk": raw_args_str[-1] if raw_args_str else "",
            }

        # Emit only when the closing brace signals a complete JSON arguments string
        if tool_memory[call_id]["last_emmited_chunk"] != "}":
            return None

        entry = tool_memory[call_id]
        accumulated = entry["arguments"]["arguments"]
        try:
            parsed_args: dict[str, Any] | str | None = json.loads(accumulated)
        except (json.JSONDecodeError, ValueError):
            parsed_args = accumulated or None
        logger.info("Tool call started", call_id=call_id, name=content.name, arguments=parsed_args)
        tool_call_payload: dict[str, Any] = {
            "call_id": entry["call_id"],
            "tool_type": "function",
            "name": entry["arguments"]["name"],
            "arguments": parsed_args,
        }
        widget = _widgets.resolve("function_result", entry["arguments"]["name"])
        if widget is not None:
            tool_call_payload["result_widget"] = widget
        return _make_event("tool_call", tool_call_payload)

    if content_type == "function_result":
        result = content.result
        # Resolve name from tool_memory if the content doesn't carry it
        call_id = content.call_id
        name = content.name
        if not name and call_id and call_id in tool_memory:
            name = tool_memory[call_id]["arguments"].get("name")
        logger.info("Tool call ended", call_id=call_id, name=name, arguments=result)
        if hasattr(result, "model_dump"):
            result = result.model_dump()
        payload = {
            "call_id": call_id,
            "tool_type": "function",
            "name": name,
            "result": result,
            "error": getattr(content, "exception", None),
        }
        widget = _widgets.resolve("function_result", name)
        if widget is not None:
            payload["result_widget"] = widget
        return _make_event("tool_result", payload)

    if content_type == "mcp_server_tool_call":
        mcp_tool_name = getattr(content, "tool_name", None)
        call_id = content.call_id
        logger.info("MCP tool call", call_id=call_id, tool_name=mcp_tool_name, server_name=getattr(content, "server_name", None))
        # Track start time for elapsed calculation on result
        if call_id:
            tool_memory[f"_mcp_t0_{call_id}"] = time.monotonic()
        mcp_call_payload: dict[str, Any] = {
            "call_id": call_id,
            "tool_type": "mcp",
            "name": mcp_tool_name,
            "arguments": _safe_parse_arguments(content),
            "server_name": getattr(content, "server_name", None),
        }
        widget = _widgets.resolve("mcp_server_tool_result", mcp_tool_name)
        if widget is not None:
            mcp_call_payload["result_widget"] = widget
        return _make_event("tool_call", mcp_call_payload)

    if content_type == "mcp_server_tool_result":
        tool_name = getattr(content, "tool_name", None)
        call_id = content.call_id
        elapsed_ms: int | None = None
        t0_key = f"_mcp_t0_{call_id}" if call_id else None
        if t0_key and t0_key in tool_memory:
            elapsed_ms = round((time.monotonic() - tool_memory.pop(t0_key)) * 1000)
        mcp_error = getattr(content, "error", None)
        log_kwargs: dict[str, Any] = {
            "call_id": call_id,
            "tool_name": tool_name,
            "server_name": getattr(content, "server_name", None),
            "result": getattr(content, "output", None),
            "error": mcp_error,
        }
        if elapsed_ms is not None:
            log_kwargs["elapsed_ms"] = elapsed_ms
        if mcp_error:
            logger.warning("MCP tool result (error)", **log_kwargs)
        else:
            logger.info("MCP tool result", **log_kwargs)
        payload = {
            "call_id": call_id,
            "tool_type": "mcp",
            "name": tool_name,
            "result": getattr(content, "output", None),
            "error": None,
        }
        widget = _widgets.resolve("mcp_server_tool_result", tool_name)
        if widget is not None:
            payload["result_widget"] = widget
        return _make_event("tool_result", payload)

    if content_type == "code_interpreter_tool_call":
        logger.info("Code interpreter tool call", call_id=getattr(content, "call_id", None))
        return _make_event("tool_call", {
            "call_id": getattr(content, "call_id", None),
            "tool_type": "code_interpreter",
            "inputs": _simplify_nested_contents(getattr(content, "inputs", None), tool_memory),
        })

    if content_type == "code_interpreter_tool_result":
        logger.info("Code interpreter tool result", call_id=getattr(content, "call_id", None), outputs=getattr(content, "outputs", None))
        return _make_event("tool_result", {
            "call_id": getattr(content, "call_id", None),
            "tool_type": "code_interpreter",
            "outputs": _simplify_nested_contents(getattr(content, "outputs", None), tool_memory),
        })

    if content_type == "image_generation_tool_call":
        logger.info("Image generation tool call", tool_name=getattr(content, "tool_name", None))
        return _make_event("tool_call", {
            "tool_type": "image_generation",
            "image_id": getattr(content, "image_id", None),
        })

    if content_type == "image_generation_tool_result":
        logger.info("Image generation tool result", tool_name=getattr(content, "tool_name", None), image_id=getattr(content, "image_id", None), outputs=getattr(content, "outputs", None))
        return _make_event("tool_result", {
            "tool_type": "image_generation",
            "image_id": getattr(content, "image_id", None),
            "outputs": _simplify_nested_contents(getattr(content, "outputs", None), tool_memory),
        })

    if content_type == "data":
        return _make_event("media", {
            "media_type": getattr(content, "media_type", None),
            "uri": getattr(content, "uri", None),
            "is_inline": True,
        })

    if content_type == "uri":
        return _make_event("media", {
            "media_type": getattr(content, "media_type", None),
            "uri": getattr(content, "uri", None),
            "is_inline": False,
        })

    if content_type == "hosted_file":
        return _make_event("resource", {
            "resource_type": "file",
            "id": getattr(content, "file_id", None),
            "name": getattr(content, "name", None),
            "media_type": getattr(content, "media_type", None),
        })

    if content_type == "hosted_vector_store":
        return _make_event("resource", {
            "resource_type": "vector_store",
            "id": getattr(content, "vector_store_id", None),
        })

    if content_type == "error":
        logger.error("Error content emitted", message=getattr(content, "message", None), code=getattr(content, "error_code", None), details=getattr(content, "error_details", None))
        return _make_event("error", {
            "message": getattr(content, "message", None),
            "code": getattr(content, "error_code", None),
            "details": getattr(content, "error_details", None),
        })

    if content_type == "function_approval_request":
        fc = getattr(content, "function_call", None)
        fc_payload: dict[str, Any] | None = None
        logger.info("Function approval requested", call_id=getattr(fc, "call_id", None), name=getattr(fc, "name", None), arguments=_safe_parse_arguments(fc))
        if fc is not None:
            fc_payload = {
                "call_id": getattr(fc, "call_id", None),
                "name": getattr(fc, "name", None),
                "arguments": _safe_parse_arguments(fc),
            }
        return _make_event("approval_request", {
            "id": getattr(content, "id", None),
            "function_call": fc_payload,
        })

    if content_type == "function_approval_response":
        return _make_event("approval_response", {
            "id": getattr(content, "id", None),
            "approved": getattr(content, "approved", None),
        })

    if content_type == "usage":
        return None

    logger.warning("unknown content type, passing through raw dict", content_type=content_type)
    return _make_event(content_type, content.to_dict())


# ---------------------------------------------------------------------------
# Usage accumulation
# ---------------------------------------------------------------------------


def accumulate_usage(
    accumulated: UsageDetails | None,
    content: Content,
) -> UsageDetails | None:
    """Merge a usage-type Content into the running total."""
    if content.type != "usage":
        return accumulated
    details = getattr(content, "usage_details", None)
    if details is None:
        return accumulated
    return add_usage_details(accumulated, details)


def make_stream_end(
    session_id: str,
    usage: UsageDetails | None = None,
) -> dict[str, Any]:
    """Build the final stream_end event."""
    content: dict[str, Any] = {"session_id": session_id}
    if usage:
        content["usage"] = {
            "input_tokens": usage.get("input_token_count"),
            "output_tokens": usage.get("output_token_count"),
            "total_tokens": usage.get("total_token_count"),
        }
    return _make_event("stream_end", content)


# ---------------------------------------------------------------------------
# Historical message serialization
# ---------------------------------------------------------------------------

# Maps raw_response content types to widget registry keys (for results)
_WIDGET_CONTENT_MAP: dict[str, tuple[str, str]] = {
    "function_result": ("function_result", "name"),
    "mcp_server_tool_result": ("mcp_server_tool_result", "tool_name"),
}

# Content types that carry the tool name and should be indexed by call_id
_CALL_NAME_TYPES: dict[str, str] = {
    "function_call": "name",
    "mcp_server_tool_call": "tool_name",
}

# Maps tool_call content types to the registry key used to resolve their widget
_WIDGET_CALL_MAP: dict[str, tuple[str, str]] = {
    "function_call": ("function_result", "name"),
    "mcp_server_tool_call": ("mcp_server_tool_result", "tool_name"),
}


def _simplify_stored_content(
    item: dict[str, Any],
    call_name_index: dict[str, str],
    widget_registry: WidgetRegistry,
) -> dict[str, Any] | None:
    """Transform a single stored raw_response content dict into an SSE-like event.

    Returns None for content types that should be omitted (e.g. usage).
    """
    content_type = item.get("type")

    if content_type == "text":
        return _make_event("text", {"text": item.get("text", "")})

    if content_type == "text_reasoning":
        payload: dict[str, Any] = {}
        if item.get("text") is not None:
            payload["text"] = item["text"]
        if item.get("protected_data") is not None:
            payload["protected_data"] = item["protected_data"]
        if item.get("id") is not None:
            payload["id"] = item["id"]
        return _make_event("reasoning", payload)

    if content_type == "function_call":
        call_id = item.get("call_id")
        name = item.get("name")
        raw_args = item.get("arguments")
        if isinstance(raw_args, str):
            try:
                parsed_args: Any = json.loads(raw_args)
            except (json.JSONDecodeError, ValueError):
                parsed_args = raw_args
        else:
            parsed_args = raw_args
        payload = {
            "call_id": call_id,
            "tool_type": "function",
            "name": name,
            "arguments": parsed_args,
        }
        widget = widget_registry.resolve("function_result", name)
        if widget is not None:
            payload["result_widget"] = widget
        return _make_event("tool_call", payload)

    if content_type == "function_result":
        call_id = item.get("call_id")
        name = item.get("name")
        if not name and call_id:
            name = call_name_index.get(call_id)
        result = item.get("result")
        payload = {
            "call_id": call_id,
            "tool_type": "function",
            "name": name,
            "result": result,
            "error": item.get("exception"),
        }
        widget = widget_registry.resolve("function_result", name)
        if widget is not None:
            payload["result_widget"] = widget
        return _make_event("tool_result", payload)

    if content_type == "mcp_server_tool_call":
        tool_name = item.get("tool_name")
        payload = {
            "call_id": item.get("call_id"),
            "tool_type": "mcp",
            "name": tool_name,
            "arguments": item.get("arguments"),
            "server_name": item.get("server_name"),
        }
        widget = widget_registry.resolve("mcp_server_tool_result", tool_name)
        if widget is not None:
            payload["result_widget"] = widget
        return _make_event("tool_call", payload)

    if content_type == "mcp_server_tool_result":
        tool_name = item.get("tool_name")
        payload = {
            "call_id": item.get("call_id"),
            "tool_type": "mcp",
            "name": tool_name,
            "result": item.get("output"),
            "error": item.get("error"),
        }
        widget = widget_registry.resolve("mcp_server_tool_result", tool_name)
        if widget is not None:
            payload["result_widget"] = widget
        return _make_event("tool_result", payload)

    if content_type == "error":
        return _make_event("error", {
            "message": item.get("message"),
            "code": item.get("error_code"),
            "details": item.get("error_details"),
        })

    if content_type == "usage":
        return None

    # Pass through unknown types with minimal info
    return _make_event(content_type or "unknown", {
        k: v for k, v in item.items()
        if k not in ("type", "additional_properties")
    })


def serialize_messages_for_api(
    messages: list[Any],
    widget_registry: WidgetRegistry,
) -> list[dict[str, Any]]:
    """Transform stored messages into frontend-friendly dicts.

    Replaces ``raw_response`` with an ``events`` list of simplified
    SSE-like event objects. Internal fields (``additional_properties``,
    ``fc_id``, ``output_index``, etc.) are stripped.

    Returns a new list of plain dicts — originals are not mutated.
    """
    # --- Pass 1: index call_id → tool name across ALL messages ---
    call_name_index: dict[str, str] = {}
    for msg in messages:
        for item in (msg.raw_response or {}).get("contents") or []:
            if not isinstance(item, dict):
                continue
            name_field = _CALL_NAME_TYPES.get(item.get("type", ""))
            if name_field is None:
                continue
            call_id = item.get("call_id")
            tool_name = item.get(name_field)
            if call_id and tool_name:
                call_name_index[call_id] = tool_name

    # --- Pass 2: serialize each message ---
    result: list[dict[str, Any]] = []
    for msg in messages:
        raw_contents = (msg.raw_response or {}).get("contents") or []
        events: list[dict[str, Any]] = []

        # Only include non-text events (tool_call, tool_result, error, etc.)
        # Text and reasoning are already represented in msg.content.
        _SKIP_EVENT_TYPES = {"text", "reasoning"}

        for item in raw_contents:
            if not isinstance(item, dict):
                continue
            if item.get("type") in _SKIP_EVENT_TYPES:
                continue
            simplified = _simplify_stored_content(item, call_name_index, widget_registry)
            if simplified is not None:
                events.append(simplified)

        serialized: dict[str, Any] = {
            "message_id": msg.message_id,
            "session_id": msg.session_id,
            "role": msg.role,
            "content": msg.content,
            "created_at": msg.created_at.isoformat() if msg.created_at else None,
        }
        if events:
            serialized["events"] = events

        result.append(serialized)

    return result
