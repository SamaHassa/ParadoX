"""Turns an agent's plain-text analysis into a Position. Has no tools on purpose.

The Formatter writes the JSON as plain text, and Python (parse_position) turns it into a Position.
We do NOT use output_pydantic here: with Groq that forces a hidden tool call that gpt-oss sometimes skips.
"""
from crewai import Agent, Task
from shared.llm import get_llm
from shared.schemas import Position


def build_formatter_agent() -> Agent:
    return Agent(
        role="Formatter",
        goal="Copy an analysis into the required JSON structure exactly, without changing any number.",
        backstory="You are a careful clerk. You never add, remove or change information.",
        tools=[],
        llm=get_llm("groq", temperature=0),
        verbose=True,
    )


def build_format_task(formatter: Agent, analysis_task: Task, agent_name: str) -> Task:
    return Task(
        description=(
            f"Convert the {agent_name} agent's analysis (in your context) into ONE JSON object with agent='{agent_name}'.\n"
            "Copy every order_id, supplier_id and number exactly. Do not invent orders or suppliers.\n"
            "If the analysis lists no supplier actions, use an empty list. If it lists no allocation, use an empty list.\n"
            "Fields: agent (text), material_id (text), allocation (list of objects with order_id and units),\n"
            "supplier_actions (list of objects with supplier_id and qty), reasoning (text),\n"
            "red_lines (list of text), confidence (number from 0 to 1).\n"
            "Answer with the JSON object only: no markdown, no explanation."
        ),
        expected_output="One JSON object that matches the Position schema, and nothing else.",
        agent=formatter,
        context=[analysis_task],
    )


def parse_position(text: str) -> Position:
    """Python, not LLM: cut out the JSON object from the Formatter's text and validate it with Pydantic."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"Formatter returned no JSON: {text[:200]}")
    return Position.model_validate_json(text[start:end + 1])
