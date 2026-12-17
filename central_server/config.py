"""Application settings loaded from the project's .env file."""

import os
from dotenv import load_dotenv

# Populate os.environ from .env at import time
load_dotenv()

# Personal owner identity and passcode used to unlock Cypher
OWNER_NAME = os.getenv("OWNER_NAME", "Owner").strip() or "Owner"
CYPHER_PASSCODE = os.getenv("CYPHER_PASSCODE", "").strip()

# Fail fast on startup if no owner passcode is configured
if not CYPHER_PASSCODE:
    raise ValueError("Set CYPHER_PASSCODE in your .env file")
