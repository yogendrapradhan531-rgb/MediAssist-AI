import os
import time
import env_loader
import requests

# Retrieve and clean API key
key = os.getenv("GEMINI_API_KEY", "").strip()
base = "https://generativelanguage.googleapis.com/v1beta/models"

# 1. List available Flash models supporting content generation
t = time.time()
r = requests.get(base, headers={"x-goog-api-key": key}, timeout=30)
print(f"list models: {r.status_code} {round(time.time() - t, 1)} s")

for m in r.json().get("models", []):
    if "flash" in m["name"] and "generateContent" in m.get(
        "supportedGenerationMethods", []
    ):
        print("  ", m["name"])

# 2. Generate content using the specified model (defaulting to gemini-flash-latest)
model = os.getenv("GEMINI_MODEL") or "gemini-flash-latest"

t = time.time()
r = requests.post(
    f"{base}/{model}:generateContent",
    headers={"x-goog-api-key": key},
    json={"contents": [{"parts": [{"text": "Say hello"}]}]},
    timeout=120,
)

print(f"{model} {r.status_code} {round(time.time() - t, 1)} s")
for model in ["gemini-2.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-2.5-flash"]:
    t = time.time()
    try:
        r = requests.post(f"{base}/{model}:generateContent", headers={"x-goog-api-key": key},
                          json={"contents": [{"parts": [{"text": "Say hello"}]}]}, timeout=60)
        print(model, r.status_code, round(time.time() - t, 1), "s")
    except Exception as e:
        print(model, type(e).__name__)