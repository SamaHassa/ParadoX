"""Turns an agent's plain-text analysis into a Position. Has no tools on purpose.

The Formatter writes the JSON as plain text, and Python (parse_position) turns it into a Position.
We do NOT use output_pydantic here: with Groq that forces a hidden tool call that gpt-oss sometimes skips.
"""
from crewai import Agent, Crew, Task
from pydantic import ValidationError
from shared.llm import get_llm
from shared.schemas import Position


def build_formatter_agent() -> Agent:
    return Agent(
        role="Formatter",
        goal="Copy an analysis into the required JSON structure exactly, without changing any number.",
        backstory="You are a careful clerk. You never add, remove or change information.",
        tools=[],
        llm=get_llm("small", temperature=0),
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
            "Use EXACTLY these key names: order_id, units, supplier_id, qty. Never rename them.\n"
            "Never invent anything. If the analysis has no reasoning, write reasoning='NOT GIVEN'; "
            "if it has no confidence, use confidence=0.\n"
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


def _safe(text: str) -> str:
    """CrewAI treats {name} in a task description as a template variable, so swap braces for brackets."""
    return str(text).replace("{", "(").replace("}", ")")


# Evaluation: one record per parse (how many tries the Formatter needed). Read by evaluation/agents_eval.py.
RETRY_STATS: list[dict] = []


def parse_with_retry(result, formatter: Agent, agent_name: str, retries: int = 2) -> Position:
    """Parse the Formatter's JSON. If Pydantic rejects it, show the Formatter the exact error and ask again.

    Self-correction loop: Python finds the mistake, the LLM only fixes it. The expensive analysis agent is NOT re-run.
    """
    text = result.raw
    analysis = result.tasks_output[0].raw  # the analysis agent's plain text (first task)
    for attempt in range(retries + 1):
        try:
            position = parse_position(text)
            RETRY_STATS.append({"agent": agent_name, "attempts": attempt + 1, "ok": True})
            return position
        except (ValueError, ValidationError) as err:
            if attempt == retries:
                RETRY_STATS.append({"agent": agent_name, "attempts": attempt + 1, "ok": False})
                raise
            print(f"[Formatter retry {attempt + 1}] JSON was invalid: {err}")
            fix = Task(
                description=(
                    f"Your previous JSON for the {agent_name} agent was rejected with this error:\n{_safe(err)}\n\n"
                    f"Here is the original analysis again:\n{_safe(analysis)}\n\n"
                    f"Write ONE corrected JSON object with agent='{agent_name}'. "
                    "Use EXACTLY these key names: agent, material_id, allocation (order_id, units), "
                    "supplier_actions (supplier_id, qty), reasoning, red_lines, confidence. "
                    "Answer with the JSON object only."
                ),
                expected_output="One corrected JSON object, and nothing else.",
                agent=formatter,
            )
            text = Crew(agents=[formatter], tasks=[fix]).kickoff().raw
