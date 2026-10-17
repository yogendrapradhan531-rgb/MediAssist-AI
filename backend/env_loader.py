"""
env_loader.py
-------------
Reads settings from backend/.env (if it exists) so you don't have to type
$env:... lines in every new terminal. Format, one per line:

    GEMINI_API_KEY=your-key-here

Values in the .env file WIN over older values set in Windows or the terminal
(e.g. an old key saved with `setx`), so editing .env is always enough.
Empty values are ignored. Set MEDIASSIST_SKIP_ENV_FILE=1 to ignore the file (used by tests).
"""

import os

ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")

# What the environment held before the file was applied -- used by check_gemini.py to explain overrides.
OVERRIDDEN: dict[str, str] = {}


def read_env_file(path: str = ENV_PATH) -> dict:
    values = {}
    if not os.path.exists(path):
        return values
    # utf-8-sig: Windows Notepad sometimes adds an invisible BOM at the start of the file
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip().removeprefix("export ").strip()
            value = value.strip().strip('"').strip("'").strip()
            if key and value:
                values[key] = value
    return values


def load_env_file(path: str = ENV_PATH) -> None:
    if os.getenv("MEDIASSIST_SKIP_ENV_FILE") == "1":
        return
    for key, value in read_env_file(path).items():
        previous = os.environ.get(key)
        if previous is not None and previous != value:
            OVERRIDDEN[key] = previous
        os.environ[key] = value


load_env_file()
