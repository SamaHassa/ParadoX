import os
from crewai import LLM
from dotenv import load_dotenv

load_dotenv()

MODELS={
  "gemini": ("gemini/gemini-3.8-flash", "GEMINI_API_KEY"),
  "groq":   ("groq/openai/gpt-oss-120b", "GROQ_API_KEY"),
}

def get_llm(model_name: str) -> LLM:
    if model_name not in MODELS:
        raise ValueError(f"Model '{model_name}' is not supported. Supported models are: {list(MODELS.keys())}")

    model_id, api_key_env_var = MODELS[model_name]
    api_key = os.getenv(api_key_env_var)

    if not api_key:
        raise ValueError(f"API key for model '{model_name}' is not set. Please set the environment variable '{api_key_env_var}'.")

    return LLM(model=model_id, api_key=api_key)