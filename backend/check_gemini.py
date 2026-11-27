"""
check_gemini.py
---------------
Explains exactly why drafts are (or aren't) using Gemini. Run from the backend folder:

    python check_gemini.py
"""

import os
import sys

before = os.environ.get("GEMINI_API_KEY")
import env_loader  # noqa: E402  (applies backend/.env)
from env_loader import ENV_PATH, OVERRIDDEN, read_env_file  # noqa: E402


def tail(v):
    return f"...{v[-4:]}" if v and len(v) >= 4 else "(empty)"


print(f".env file: {ENV_PATH}")
if not os.path.exists(ENV_PATH):
    print("  NOT FOUND. Create it:  Copy-Item .env.example .env   then  notepad .env")
    folder = os.path.dirname(ENV_PATH)
    lookalikes = [f for f in os.listdir(folder) if f.lower().startswith(".env") and f != ".env.example"]
    if lookalikes:
        print(f"  Found {lookalikes} -- rename it to exactly .env (Notepad may have added .txt)")
    sys.exit(1)

file_key = read_env_file().get("GEMINI_API_KEY", "")
print(f"  GEMINI_API_KEY in .env: {tail(file_key) if file_key else 'MISSING or empty'}")
if before:
    print(f"  Windows/terminal also had a key ending {tail(before)}"
          + (" -- ignored, the .env value is used" if "GEMINI_API_KEY" in OVERRIDDEN else ""))

key = os.getenv("GEMINI_API_KEY", "").strip()
if not key:
    print("\nRESULT: no API key -> AI drafts are disabled (there is no offline substitute).")
    print("Fix: put GEMINI_API_KEY=your-key in .env (no spaces, no quotes), save, restart the backend.")
    sys.exit(1)
if not key.startswith("AIza"):
    print(f"  Note: this key starts with '{key[:4]}' rather than the usual 'AIza'. That is fine if the test below passes.")

print(f"\nKey in use ends with {tail(key)}. Testing a real call to Gemini (this takes a few seconds)...")
import ai_service  # noqa: E402

result = ai_service.check_gemini()
if result.get("ok"):
    print(f"RESULT: OK -- {result['detail']}")
    print("Restart the backend (Ctrl+C, then uvicorn main:app --reload) and click Regenerate AI Draft.")
else:
    print(f"RESULT: Gemini is NOT answering: {result.get('detail')}")
    d = str(result.get("detail", ""))
    if "429" in d:
        print("Meaning: the free quota for this key's Google project is used up. A NEW key in the SAME project")
        print("shares the same quota. Wait for the reset (per-minute: 1 min; daily: midnight Pacific time,")
        print("about 12:30 PM India time), or create the key in a NEW project in Google AI Studio.")
    elif "400" in d or "401" in d or "403" in d:
        print("Meaning: Google rejected the key. Common causes:")
        print("  - it is not a Gemini key (create one at https://aistudio.google.com/apikey -> 'Create API key')")
        print("  - it was copied incompletely or with extra characters (copy it again with the Copy button in AI Studio)")
        print("  - the key was deleted, or restricted in Google Cloud Console to other APIs")
        print(f"  Key length here: {len(key)} characters")
    elif "503" in d or "500" in d:
        print("Meaning: Google's servers are busy. Try again in a minute.")
    else:
        print("Meaning: network problem or unexpected error -- check your internet connection.")
