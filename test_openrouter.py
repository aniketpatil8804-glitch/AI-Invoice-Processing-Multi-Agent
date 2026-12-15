import os
import sys
import time
from dotenv import load_dotenv

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

load_dotenv()

api_key = os.getenv("OPENROUTER_API_KEY")
print("=" * 60)
print("TESTING OPENROUTER API CONNECTION")
print("=" * 60)

if not api_key:
    print("❌ Error: OPENROUTER_API_KEY not found in .env file.")
    sys.exit(1)

print(f"Key loaded: {api_key[:8]}...{api_key[-4:]}")

try:
    from openai import OpenAI
    client = OpenAI(
        api_key=api_key,
        base_url="https://openrouter.ai/api/v1",
        timeout=30.0,
    )
    start_time = time.time()
    response = client.chat.completions.create(
        model="meta-llama/llama-3.1-8b-instruct",
        messages=[{"role": "user", "content": "Respond with: OPENROUTER API IS WORKING PROPERLY"}],
        max_tokens=20,
    )
    elapsed = time.time() - start_time
    print(f"Response: {response.choices[0].message.content.strip()}")
    print(f"Latency: {elapsed:.2f}s")
    print("✅ OpenRouter test PASSED successfully!")
except Exception as e:
    print(f"❌ OpenRouter API error: {type(e).__name__} - {e}")
