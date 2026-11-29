import os
from dotenv import load_dotenv
from crewai import LLM

load_dotenv()

# All on Groq. Each model has its OWN rate limit (~200K tokens/day, ~8K tokens/minute),
# so spreading agents across models keeps the orchestrator under the limits.
MODELS = {
    "large":  "groq/openai/gpt-oss-120b",   # hardest reasoning
    "medium": "groq/qwen/qwen3.8-27b",      # good reasoning, separate quota
    "small":  "groq/openai/gpt-oss-20b",    # simple jobs (formatting)
}


def get_llm(size: str = "large", temperature: float = 0.3) -> LLM:
    model = MODELS[size]
    extra = {}
    if "gpt-oss" in model:
        # gpt-oss "thinks" in hidden tokens before answering. Too much thinking can use up the answer space
        # (empty response) and the tokens-per-minute limit. "low" keeps the thinking short.
        extra["reasoning_effort"] = "low"
    return LLM(model=model, api_key=os.getenv("GROQ_API_KEY"), temperature=temperature, max_tokens=4000, **extra)