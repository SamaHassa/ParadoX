import os
from dotenv import load_dotenv
from crewai import LLM

load_dotenv()  

MODELS = {
    "gemini": ("gemini/gemini-3.8-flash", "GEMINI_API_KEY"),
    "groq":   ("groq/openai/gpt-oss-120b", "GROQ_API_KEY"),
}

def get_llm(provider: str = "gemini", temperature: float = 0.3) -> LLM:
    model, key_name = MODELS[provider]
    return LLM(model=model, api_key=os.getenv(key_name), temperature=temperature)