from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ChatMessageCreate(BaseModel):
    content: str


class ChatMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    created_at: datetime
    # How an assistant reply was produced: "deterministic" (built-in agent
    # over the user's tracked data) or "ai" (LLM with tool calling). Optional
    # and only set on the POST response; stored history has no mode.
    mode: str | None = None
