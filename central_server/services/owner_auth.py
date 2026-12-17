"""Single-owner passcode verification shared by the local CLI and FastAPI server."""

import hmac

from central_server.config import CYPHER_PASSCODE


def verify_passcode(passcode: str) -> bool:
    """Return True if the provided passcode matches CYPHER_PASSCODE in constant time."""
    if not passcode:
        return False
    return hmac.compare_digest(passcode.strip(), CYPHER_PASSCODE)
