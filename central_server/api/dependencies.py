"""FastAPI dependencies for single-owner passcode verification."""

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from central_server.config import OWNER_NAME
from central_server.services.owner_auth import verify_passcode

# Expects the owner's personal passcode in the X-Cypher-Passcode HTTP header
passcode_header = APIKeyHeader(name="X-Cypher-Passcode", auto_error=False)


def verify_owner(passcode: str | None = Security(passcode_header)) -> str:
    """Confirm the caller is the laptop owner before allowing API actions."""
    if not passcode or not verify_passcode(passcode):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Verification failed: enter your Cypher passcode in X-Cypher-Passcode.",
        )
    return OWNER_NAME
