from dataclasses import dataclass

from s_pay_agent.agents.order_ops_agent import OrderOpsAgent, order_ops_agent
from s_pay_agent.schema import AgentInfo

DEFAULT_AGENT = "order_ops_agent"


@dataclass(frozen=True)
class AgentRegistration:
    description: str
    agent: OrderOpsAgent


_AGENTS: dict[str, AgentRegistration] = {
    order_ops_agent.key: AgentRegistration(
        description=order_ops_agent.description,
        agent=order_ops_agent,
    )
}


def get_agent(agent_id: str) -> OrderOpsAgent:
    try:
        return _AGENTS[agent_id].agent
    except KeyError as exc:
        raise KeyError(f"unknown agent: {agent_id}") from exc


def get_all_agent_info() -> list[AgentInfo]:
    return [
        AgentInfo(key=agent_id, description=registration.description)
        for agent_id, registration in _AGENTS.items()
    ]

