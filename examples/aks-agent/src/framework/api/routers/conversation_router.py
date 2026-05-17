"""Router: /conversations — create, list, and stream messages."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any, AsyncGenerator, Callable, List, Optional

from agent_framework import AgentSession, Message
from agent_framework.foundry import FoundryChatClient
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from framework.api.dependencies import (
    AgentDep,
    ClientDep,
    ConversationProviderDep,
    CurrentUserDep,
    SessionProviderDep,
    WidgetRegistryDep,
)
from framework.api.schemas import (
    CreateMessageRequest,
    accumulate_usage,
    serialize_messages_for_api,
    make_stream_end,
    message_request_to_agent_message,
    simplify_content,
)
from framework.history_provider import SessionProvider
from framework.history_provider.models import ConversationCriteria, Session, SessionCriteria
from framework.utils.logging import get_logger
from framework.widget_registry import WidgetRegistry

logger = get_logger()

router = APIRouter(
    prefix="/conversations",
    tags=["conversations"],
)

# Strong references to fire-and-forget tasks so they aren't GC'd.
_background_tasks: set[asyncio.Task] = set()  # type: ignore[type-arg]


async def _run_in_background(fn: Callable, *, label: str = "db-write") -> None:
    try:
        logger.info("starting background task", label=label)
        await asyncio.to_thread(fn)
        logger.info("background task completed", label=label)
    except Exception as exc:
        logger.warning("background task failed", label=label, error=str(exc), exc_info=True)


async def _get_conversation_title(
    client: FoundryChatClient,
    initial_request: str,
) -> str:
    prompt = (
        f"Genera un titulo de conversación conciso (3-5 palabras) "
        f"partiendo de el primer mensaje:\n\n{initial_request}"
    )
    logger.info("Generating conversation title for initial message", prompt=prompt)
    response = await client.get_response([
        Message(
            role="system",
            contents=[
                "Debes generar un título breve para una conversación de chat, "
                "basado únicamente en el primer mensaje del usuario. El título debe "
                "ser conciso, atractivo y reflejar claramente el tema de la conversación."
            ],
        ),
        Message(role="user", contents=[prompt]),
    ])
    logger.info("Received response for conversation title generation", response=response)
    return response.text


def _stream_response(
    agent: Any,
    session: AgentSession,
    payload: List[CreateMessageRequest],
    session_repo: SessionProvider,
    system_messages: List[Message] = [],
    initial_message: Optional[dict] = None,
    authenticated_user_email: Optional[str] = None,
    widget_registry: Optional[WidgetRegistry] = None,
    title_task: Optional[asyncio.Task] = None,
) -> StreamingResponse:
    """Build a StreamingResponse with SSE for the given agent session."""

    user_messages = [message_request_to_agent_message(msg) for msg in payload]
    joined_messages = system_messages + user_messages
    async def event_stream() -> AsyncGenerator[str, None]:
        accumulated_usage = None
        tool_chunks = {}
        _title_emitted = False

        def _check_title() -> str | None:
            """Return a ``title_generated`` SSE payload when *title_task* completes."""
            nonlocal _title_emitted
            if _title_emitted or title_task is None or not title_task.done():
                return None
            _title_emitted = True
            try:
                title = title_task.result()
            except (Exception, asyncio.CancelledError) as exc:
                logger.warning("title generation failed", error=str(exc))
                return None

            def _update_title() -> None:
                db_sess = session_repo.find_by_id(session.session_id)
                if db_sess is not None:
                    db_sess.session_title = title
                    session_repo.save(db_sess)

            t = asyncio.create_task(
                _run_in_background(_update_title, label="persist_title")
            )
            _background_tasks.add(t)
            t.add_done_callback(_background_tasks.discard)
            return json.dumps({
                "type": "title_generated",
                "content": {"conversation_id": session.session_id, "title": title},
            })

        try:
            logger.info(
                "starting agent run",
                session_id=session.session_id,
                message_count=len(joined_messages),
            )
            response_stream = agent.run(joined_messages, stream=True, session=session)

            if initial_message is not None:
                logger.info("sending initial message before stream", session_id=session.session_id, message=initial_message)
                yield f"data: {json.dumps(initial_message)}\n\n"

            async for update in response_stream:
                title_sse = _check_title()
                if title_sse:
                    yield f"data: {title_sse}\n\n"

                for content in update.contents:
                    accumulated_usage = accumulate_usage(accumulated_usage, content)
                    event = simplify_content(content, tool_chunks, widget_registry)
                    if event is not None:
                        yield f"data: {json.dumps(event)}\n\n"

            # Ensure title is emitted before the stream ends
            if not _title_emitted and title_task is not None:
                try:
                    await title_task
                except (Exception, asyncio.CancelledError):
                    pass
                title_sse = _check_title()
                if title_sse:
                    yield f"data: {title_sse}\n\n"

            stream_end = make_stream_end(session.session_id, accumulated_usage)
            yield f"data: {json.dumps(stream_end)}\n\n"

            async def _finalize(sid: str = session.session_id) -> None:
                try:
                    final = await response_stream.get_final_response()
                    logger.info(
                        "agent run completed",
                        session_id=sid,
                        final_response_role=getattr(final, "role", "unknown"),
                    )
                    state = json.dumps(session.to_dict())

                    def _persist() -> None:
                        db_sess = session_repo.find_by_id(sid)
                        if db_sess is not None:
                            db_sess.serialized_state = state
                            session_repo.save(db_sess)
                        logger.info(
                            "session state persisted",
                            session_id=sid,
                            state_length=len(state),
                        )

                    await _run_in_background(_persist, label="persist_session_state")
                except Exception as exc:
                    logger.warning(
                        "background finalize failed",
                        session_id=sid,
                        error=str(exc),
                        exc_info=True,
                    )

            task = asyncio.create_task(_finalize())
            _background_tasks.add(task)
            task.add_done_callback(_background_tasks.discard)

        except Exception as exc:
            logger.error("event stream error", error=str(exc), exc_info=True)
            error_data = {
                "type": "error",
                "content": {
                    "message": str(exc),
                    "code": type(exc).__name__,
                    "details": None,
                },
                "session_id": session.session_id,
            }
            yield f"data: {json.dumps(error_data)}\n\n"
        except BaseException as exc:
            # CancelledError, SystemExit, etc. — log before the generator dies
            # so the root cause is visible instead of just "ASGI callable returned
            # without completing response".
            logger.error(
                "event stream fatal (BaseException)",
                error=str(exc),
                error_type=type(exc).__name__,
                session_id=session.session_id,
                exc_info=True,
            )
            raise

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("")
async def create_conversation(
    payload: CreateMessageRequest,
    request: Request,
    agent: AgentDep,
    client: ClientDep,
    session_repo: SessionProviderDep,
    current_user: CurrentUserDep,
    widget_registry: WidgetRegistryDep,
):
    session = agent.create_session()
    initial_text = payload.text if payload.type == "text" else payload.uri
    created_at = datetime.now(timezone.utc)

    # Fire title generation concurrently — don't block the stream.
    title_gen_task = asyncio.create_task(
        _get_conversation_title(client, initial_text)
    )

    new_chat_session = Session(
        agent_id=agent.id,
        session_id=session.session_id,
        session_title="",
        user_email=current_user.email,
        serialized_state=json.dumps(session.to_dict()),
    )
    save_task = asyncio.create_task(
        _run_in_background(
            lambda: session_repo.save(new_chat_session),
            label="create_conversation",
        )
    )
    _background_tasks.add(save_task)
    save_task.add_done_callback(_background_tasks.discard)

    return _stream_response(
        agent,
        session,
        [payload],
        session_repo,
        initial_message={
            "type": "conversation_created",
            "content": {
                "conversation_id": session.session_id,
                "created_at": created_at.isoformat(),
            },
        },
        authenticated_user_email=current_user.email,
        widget_registry=widget_registry,
        title_task=title_gen_task,
    )


@router.get("")
async def list_conversations(
    session_repo: SessionProviderDep,
    current_user: CurrentUserDep,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    page = session_repo.find_all(
        SessionCriteria(limit=limit, offset=offset, user_email=current_user.email)
    )
    return {
        "data": page.data,
        "pagination": {
            "total": page.total,
            "limit": page.limit,
            "offset": page.offset,
            "hasMore": page.has_more,
        },
    }


@router.post("/{conversation_id}/messages")
async def create_new_message(
    conversation_id: str,
    payload: List[CreateMessageRequest],
    request: Request,
    agent: AgentDep,
    session_repo: SessionProviderDep,
    current_user: CurrentUserDep,
    widget_registry: WidgetRegistryDep,
):
    database_session = session_repo.find_by_id(conversation_id)
    if not database_session:
        raise HTTPException(status_code=404, detail="Session not found")
    if database_session.user_email != current_user.email:
        raise HTTPException(status_code=403, detail="Not authorized to access this conversation")
    session = AgentSession.from_dict(json.loads(database_session.serialized_state))
    return _stream_response(agent, session, payload, session_repo, authenticated_user_email=current_user.email, widget_registry=widget_registry)


@router.get("/{conversation_id}/messages")
async def list_messages(
    conversation_id: str,
    session_repo: SessionProviderDep,
    message_repo: ConversationProviderDep,
    current_user: CurrentUserDep,
    widget_registry: WidgetRegistryDep,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    database_session = session_repo.find_by_id(conversation_id)
    if not database_session:
        raise HTTPException(status_code=404, detail="Session not found")
    if database_session.user_email != current_user.email:
        raise HTTPException(status_code=403, detail="Not authorized to access this conversation")
    page = message_repo.find_all(
        ConversationCriteria(limit=limit, offset=offset, session_id=conversation_id)
    )
    # Postgres adapter returns DESC (newest first); reverse to chronological for chat UI.
    page.data.reverse()
    # Serialize stored messages into frontend-friendly format.
    # Transforms raw_response contents into SSE-like events with widgets,
    # stripping internal fields (additional_properties, fc_id, etc.).
    serialized_data = serialize_messages_for_api(page.data, widget_registry)
    return {
        "data": serialized_data,
        "pagination": {
            "total": page.total,
            "limit": page.limit,
            "offset": page.offset,
            "hasMore": page.has_more,
        },
    }
