from typing import Literal

from pydantic import BaseModel, Field


class AgentInfo(BaseModel):
    key: str = Field(description="Agent key.", examples=["order_ops_agent"])
    description: str = Field(description="Agent description.")


class ServiceMetadata(BaseModel):
    service_name: str
    agents: list[AgentInfo]
    default_agent: str


class UserInput(BaseModel):
    message: str = Field(description="User input to the agent.")
    thread_id: str | None = Field(default=None, description="Future conversation thread id.")
    user_id: str | None = Field(default=None, description="Future operator/user id.")


class ChatMessage(BaseModel):
    type: Literal["human", "ai", "tool", "custom"]
    content: str

