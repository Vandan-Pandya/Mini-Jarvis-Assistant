"""Protected API routes for saving and listing user prompt messages."""

from fastapi import APIRouter, Depends, Query, status

from central_server.api.dependencies import verify_owner
from central_server.api.schemas import MessageCreate, MessageResponse
from central_server.database.registry_service import get_messages, save_message

router = APIRouter(
    prefix="/messages",
    tags=["Messages"],
    dependencies=[Depends(verify_owner)],
)


@router.post(
    "/",
    response_model=MessageResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_message(data: MessageCreate):
    """Store a user prompt or task request sent to Cypher."""
    return save_message(data.content)


@router.get("/", response_model=list[MessageResponse])
def list_messages(limit: int = Query(default=50, ge=1, le=200)):
    """Return stored user prompts/tasks, newest first."""
    return get_messages(limit=limit)
