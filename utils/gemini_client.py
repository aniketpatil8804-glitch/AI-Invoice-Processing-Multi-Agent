import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

# Prioritize OPENROUTER_API_KEY when calling OpenRouter base URL
api_key = os.getenv("OPENROUTER_API_KEY") or os.getenv("GEMINI_API_KEY") or "dummy_key_for_fallback"

client = OpenAI(
    api_key=api_key,
    base_url="https://openrouter.ai/api/v1",
    timeout=30.0,  # 30-second timeout to keep interactive dashboard responsive
)
