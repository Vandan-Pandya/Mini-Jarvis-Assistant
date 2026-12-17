"""FastAPI application entrypoint for the Cypher / Mini JARVIS central server."""

from fastapi import FastAPI, HTTPException, status

from central_server.api.agent import router as agent_router
from central_server.api.conversation import router as conversation_router
from central_server.api.schemas import VerifyRequest
from central_server.config import OWNER_NAME
from central_server.services.owner_auth import verify_passcode

# Create the main FastAPI instance and register API routers
app = FastAPI(
    title="Mini JARVIS",
    description="Personal Desktop AI Assistant API",
    version="0.4.0",
)

app.include_router(conversation_router)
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
