"""LLM assistant (full accounts, only when ANTHROPIC_API_KEY is set).

The model answers through the same deterministic tools as the built-in
assistant (``agent_tools``): it must call them for facts about the user's
search instead of relying on memory or guessing. Tool calls are executed
server-side, scoped to the user, in a bounded loop.

Returns ``None`` when the LLM path is unavailable or fails, so the caller can
fall back to the deterministic assistant instead of showing a dead end.
"""

import json
import os

import anthropic
from anthropic.types import MessageParam
from sqlalchemy.orm import Session

from app.models.chat import ChatMessage
from app.services import agent_tools

MODEL = os.getenv("ANTHROPIC_MODEL", "claude-opus-5")
MAX_TOOL_ITERATIONS = 5

SYSTEM_PROMPT_TEMPLATE = (
    "You are OfferFlow's career assistant, helping a student with their internship "
    "or new-grad job search. Be concise and direct — a few sentences or a short "
    "list, not an essay.\n\n"
    "Ground rules:\n"
    "- Facts about the user's applications, deadlines, contacts, and interviews "
    "come ONLY from the tools provided and the snapshot below. Call a tool "
    "whenever the question is about their tracked data.\n"
    "- Cite the records you use: company, role, status, and dates.\n"
    "- Never invent a company, status, date, deadline, or contact. If a tool "
    "says something isn't tracked, say that plainly and mention what is tracked.\n"
    "- If the data needed to answer is missing, say what's missing instead of "
    "guessing.\n\n"
    "Current data snapshot:\n{context}"
)

NOT_CONFIGURED_MESSAGE = (
    "AI isn't configured yet — set ANTHROPIC_API_KEY on the backend to enable the career assistant."
)
ERROR_MESSAGE = "Something went wrong reaching the AI service. Try again in a moment."


def is_configured() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))


def _model() -> str:
    return os.getenv("ANTHROPIC_MODEL", MODEL)


def _text_of(response) -> str:
    return "".join(block.text for block in response.content if block.type == "text").strip()


def get_reply(
    db: Session,
    user_id: int,
    context_summary: str,
    message_history: list[ChatMessage],
) -> str | None:
    """LLM reply with server-side tool calling, or None if unavailable/failed
    (caller falls back to the deterministic assistant)."""
    if not is_configured():
        return None

    client = anthropic.Anthropic()
    messages: list[MessageParam] = [
        {"role": "user" if m.role == "user" else "assistant", "content": m.content}
        for m in message_history
    ]
    system = SYSTEM_PROMPT_TEMPLATE.format(context=context_summary)

    try:
        for _ in range(MAX_TOOL_ITERATIONS):
            response = client.messages.create(
                model=_model(),
                max_tokens=1024,
                system=system,
                messages=messages,
                tools=agent_tools.TOOL_SCHEMAS,
            )
            if response.stop_reason != "tool_use":
                return _text_of(response) or None

            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                result = agent_tools.execute_tool(db, user_id, block.name, block.input)
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(result, default=str),
                        "is_error": "error" in result,
                    }
                )
            if not tool_results:
                return _text_of(response) or None
            messages.append({"role": "assistant", "content": response.content})
            messages.append({"role": "user", "content": tool_results})

        # Tool budget exhausted: one final answer from what the tools returned.
        response = client.messages.create(
            model=_model(),
            max_tokens=1024,
            system=system,
            messages=messages,
            tools=agent_tools.TOOL_SCHEMAS,
            tool_choice={"type": "none"},
        )
        return _text_of(response) or None
    except (
        anthropic.AuthenticationError,
        anthropic.APIStatusError,
        anthropic.APIConnectionError,
        TypeError,
    ):
        return None
