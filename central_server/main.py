"""FastAPI application entrypoint for the Cypher / Mini JARVIS central server."""

import os

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware

from central_server.api.agent import router as agent_router
from central_server.api.messages import router as messages_router
from central_server.api.schemas import VerifyRequest
from central_server.api.system import router as system_router
from central_server.config import OWNER_NAME
from central_server.services.owner_auth import verify_passcode

# Create the main FastAPI instance and register API routers
app = FastAPI(
    title="Mini JARVIS",
    description="Personal Desktop AI Assistant API",
    version="0.4.0",
)

# Allow the Cypher web frontend (served from another address) to call this API.
# Add your own page address (e.g. your GitHub Pages URL) to CORS_ORIGINS in .env, comma separated.
_origins = os.getenv(
    "CORS_ORIGINS", "http://localhost:8080,http://127.0.0.1:8080"
).split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _origins if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(messages_router)
app.include_router(system_router)
app.include_router(agent_router)


@app.get("/")
def home():
    """Health-check endpoint to confirm the central server is running."""
    return {
        "message": "Mini JARVIS is running!",
        "status": "healthy",
    }


@app.post("/verify")
def verify_owner_passcode(data: VerifyRequest):
    """Verify the owner's passcode before unlocking Cypher on the laptop."""
    if not verify_passcode(data.passcode):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Verification failed: incorrect passcode.",
        )
    return {
        "verified": True,
        "owner": OWNER_NAME,
        "message": f"Welcome back, {OWNER_NAME}. Cypher is unlocked.",
    }
