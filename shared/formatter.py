"""Turns an agent's plain-text analysis into a Pydantic object. Has no tools on purpose."""
from crewai import Agent, Task
from shared.llm import get_llm
from shared.schemas import Position


def build_formatter_agent() -> Agent:
    return Agent(
        role="Formatter",
        goal="Copy an analysis into the required structure exactly, without changing any number.",
        backstory="You are a careful clerk. You never add, remove or change information.",
        tools=[],
        llm=get_llm("groq", temperature=0),
        verbose=True,
    )


def build_format_task(formatter: Agent, analysis_task: Task, agent_name: str) -> Task:
    return Task(
        description=(
            f"Convert the {agent_name} agent's analysis (in your context) into a Position with agent='{agent_name}'. "
            "Copy every order_id and units number exactly. Do not invent orders or suppliers. "
            "If the analysis lists no supplier actions, leave supplier_actions empty."
        ),
        expected_output=f"A Position with agent='{agent_name}'.",
        agent=formatter,
        context=[analysis_task],
        output_pydantic=Position,
    )
