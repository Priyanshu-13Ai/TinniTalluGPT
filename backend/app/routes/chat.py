"""FastAPI route handlers for chat and conversation endpoints (strictly user-isolated)."""

from __future__ import annotations
import json
import logging
import os

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete

from app.config import get_settings
from app.models.database import get_db
from app.models.tables import Conversation, Document, DocumentChunk, Message, User
from app.schemas.schemas import (
    ChatRequest, ChatResponse, ConversationOut, ConversationListItem,
    MessageOut,
)
from app.services.auth_service import get_current_user
from app.services.chat_service import process_chat, stream_chat
from app.services.response_sanitizer import sanitize_ai_response

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["chat"])
settings = get_settings()


class ConversationMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=32000)
    document_ids: list[str] = Field(default_factory=list)
    stream: bool = False


async def _get_owned_conversation(
    conversation_id: str,
    current_user: User,
    db: AsyncSession,
) -> Conversation:
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    if conv.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to access this conversation.")
    return conv


@router.post("/chat")
async def chat(
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Main chat endpoint. Enforces authenticated user ownership."""
    if not request.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    if request.conversation_id:
        existing = await db.get(Conversation, request.conversation_id)
        if existing and existing.user_id != current_user.id:
            raise HTTPException(status_code=403, detail="Not authorized to access this conversation.")

    if request.stream:
        async def event_stream():
            try:
                async for event in stream_chat(
                    conversation_id=request.conversation_id,
                    user_id=current_user.id,
                    user_message=request.message,
                    document_ids=request.document_ids,
                    db=db,
                    fallback_history=request.history,
                ):
                    yield f"data: {json.dumps(event)}\n\n"
            except HTTPException as exc:
                yield f"data: {json.dumps({'type': 'error', 'detail': exc.detail})}\n\n"
            except ValueError as exc:
                yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)})}\n\n"
            except Exception as exc:
                logger.error("Streaming chat error: %s", exc, exc_info=True)
                yield f"data: {json.dumps({'type': 'error', 'detail': 'Something went wrong while processing your request. Please try again.'})}\n\n"

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    conv, response_text, sources, intent = await process_chat(
        conversation_id=request.conversation_id,
        user_id=current_user.id,
        user_message=request.message,
        document_ids=request.document_ids,
        db=db,
        fallback_history=request.history,
    )
    return ChatResponse(
        conversation_id=conv.id,
        message_id="",
        content=response_text,
        intent=intent,
        sources=sources,
    )


@router.post("/conversations", response_model=ConversationOut)
async def create_conversation(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new empty conversation owned by the authenticated user."""
    conv = Conversation(user_id=current_user.id)
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    return ConversationOut(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[],
    )


@router.get("/conversations", response_model=list[ConversationListItem])
async def list_conversations(
    limit: int = Query(50, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List recent conversations belonging ONLY to the authenticated user."""
    result = await db.execute(
        select(Conversation)
        .where(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc())
        .limit(limit)
    )
    convs = result.scalars().all()
    return [
        ConversationListItem(
            id=c.id,
            title=c.title,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c in convs
    ]


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
async def get_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a conversation and its messages after verifying ownership."""
    conv = await _get_owned_conversation(conversation_id, current_user, db)

    result = await db.execute(
        select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at)
    )
    messages = result.scalars().all()

    return ConversationOut(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[
            MessageOut(
                id=m.id,
                role=m.role,
                content=sanitize_ai_response(m.content) if m.role == "assistant" else m.content,
                intent=m.intent,
                created_at=m.created_at,
            )
            for m in messages
        ],
    )


@router.post("/conversations/{conversation_id}/messages", response_model=ChatResponse)
async def send_conversation_message(
    conversation_id: str,
    request: ConversationMessageRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Send a message to an existing owned conversation."""
    await _get_owned_conversation(conversation_id, current_user, db)
    conv, response_text, sources, intent = await process_chat(
        conversation_id=conversation_id,
        user_id=current_user.id,
        user_message=request.message,
        document_ids=request.document_ids,
        db=db,
    )
    return ChatResponse(
        conversation_id=conv.id,
        message_id="",
        content=response_text,
        intent=intent,
        sources=sources,
    )


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a conversation, its messages, and any conversation-attached documents."""
    conv = await _get_owned_conversation(conversation_id, current_user, db)

    # Clean up documents specifically attached to this conversation
    docs_res = await db.execute(
        select(Document).where(
            Document.conversation_id == conversation_id,
            Document.user_id == current_user.id,
        )
    )
    for doc in docs_res.scalars().all():
        try:
            if os.path.exists(doc.file_path):
                os.remove(doc.file_path)
        except Exception as exc:
            logger.warning("Failed removing doc file %s: %s", doc.file_path, exc)
        await db.delete(doc)

    await db.delete(conv)
    await db.commit()
    return {"deleted": True}


@router.delete("/conversations")
async def clear_all_conversations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Clear all conversations belonging ONLY to the authenticated user."""
    conv_ids_res = await db.execute(
        select(Conversation.id).where(Conversation.user_id == current_user.id)
    )
    conv_ids = [row[0] for row in conv_ids_res.all()]
    if conv_ids:
        await db.execute(delete(Message).where(Message.conversation_id.in_(conv_ids)))
        await db.execute(delete(Conversation).where(Conversation.id.in_(conv_ids)))
        await db.commit()
    return {"deleted": True}
