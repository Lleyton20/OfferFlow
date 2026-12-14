from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.rate_limit import ai_limiter, assistant_tool_limiter
from app.schemas.chat import ChatMessageCreate, ChatMessageRead
from app.services import agent_service, agent_tools, assistant_ai_service, assistant_service

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.get("/messages", response_model=list[ChatMessageRead])
def get_messages(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return assistant_service.list_messages(db, current_user.id)


@router.post("/messages", response_model=ChatMessageRead, status_code=201)
def send_message(
    data: ChatMessageCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Works for every account, including demo accounts: the deterministic
    agent answers from the user's tracked data with no API key needed. The
    LLM path (tool calling) is used only for full accounts when
    ANTHROPIC_API_KEY is configured, and any LLM failure falls back to the
    deterministic agent rather than a dead end."""
    ai_limiter.check(str(current_user.id))
    if len(data.content) > 4000:
        raise HTTPException(status_code=422, detail="Message is too long (max 4000 characters).")
    assistant_service.add_message(db, current_user.id, "user", data.content)

    reply_text: str | None = None
    mode = agent_service.MODE
    if not current_user.is_demo and assistant_ai_service.is_configured():
        history = assistant_service.list_messages(db, current_user.id)[
            -assistant_service.MAX_HISTORY :
        ]
        # Anthropic requires the first message in a turn to be role "user" — a
        # slice of an alternating user/assistant sequence can start on
        # "assistant" if the window boundary lands there, so drop a leading
        # assistant message.
        if history and history[0].role == "assistant":
            history = history[1:]
        context_summary = assistant_service.build_context_summary(db, current_user.id)
        reply_text = assistant_ai_service.get_reply(db, current_user.id, context_summary, history)
        if reply_text:
            mode = "ai"

    if not reply_text:
        reply_text = agent_service.get_reply(db, current_user.id, data.content)["content"]
        mode = agent_service.MODE

    message = assistant_service.add_message(db, current_user.id, "assistant", reply_text)
    return ChatMessageRead(
        id=message.id,
        role=message.role,
        content=message.content,
        created_at=message.created_at,
        mode=mode,
    )


@router.delete("/messages", status_code=204)
def clear_messages(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    assistant_service.clear_messages(db, current_user.id)


@router.get("/tools")
def list_tools(current_user: User = Depends(get_current_user)):
    """The tools the assistant can call over your data (transparency/testing)."""
    return {"tools": agent_tools.list_tools()}


@router.post("/tools/{name}")
def run_tool(
    name: str,
    args: dict[str, Any] = Body(default_factory=dict),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Run one assistant tool directly against your own data."""
    assistant_tool_limiter.check(str(current_user.id))
    result = agent_tools.execute_tool(db, current_user.id, name, args)
    if result.get("error_type") == "unknown_tool":
        return JSONResponse(status_code=404, content=result)
    if result.get("error_type") == "validation":
        return JSONResponse(status_code=400, content=result)
    return result
