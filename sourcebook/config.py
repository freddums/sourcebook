"""API keys from the environment or the repo's .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def env(key: str) -> str:
    val = os.environ.get(key, "").strip()
    if not val:
        raise SystemExit(f"{key} is not set. Add it to .env (see .env.example).")
    return val
