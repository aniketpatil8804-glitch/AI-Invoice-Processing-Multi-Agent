import os
import sys
from dotenv import load_dotenv

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

load_dotenv()

gemini_key = os.getenv("GEMINI_API_KEY")
openrouter_key = os.getenv("OPENROUTER_API_KEY")

print("=" * 60)
print("TESTING GEMINI / LLM CONFIGURATION")
print("=" * 60)

if gemini_key:
    print(f"GEMINI_API_KEY found: {gemini_key[:8]}... (Length: {len(gemini_key)})")
else:
    print("ℹ️ GEMINI_API_KEY not set in .env")

if openrouter_key:
    print(f"OPENROUTER_API_KEY found: {openrouter_key[:8]}... (Primary LLM Provider)")
else:
    print("⚠️ OPENROUTER_API_KEY not set in .env")

# Test client from utils
try:
    from utils.gemini_client import client
    print("utils.gemini_client loaded successfully.")
    print("API Base URL:", client.base_url)
    print("✅ Configuration is valid!")
except Exception as e:
    print(f"❌ Error loading gemini_client: {e}")
