
from agents.orchestrator import AGENTS


def get_available_agents() -> list[str]:
    return list(AGENTS.keys())


def is_supported_agent(name: str) -> bool:
    return name in AGENTS