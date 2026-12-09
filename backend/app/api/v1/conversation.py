
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.dependencies.auth import get_current_user
from app.db.factory import get_document_repository
from app.modules.conversation_modes import (
    detect_conversation_mode,
)
from app.repositories.conversation_repository import conversation_repository
from app.schemas.conversation import (
    ChatResponse,
    ConversationCreate,
    ConversationHistoryResponse,
    ConversationListResponse,
    ConversationResponse,
    MessageCreate,
)
from app.services.groq_service import generate_reply
from app.services.memory_service import memory_service
from app.services.voice_service import (
    resolve_response_language,
    schedule_memory_extraction,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/conversations",
    tags=["Conversations"],
)

CONSENT_COLLECTION = "consent_records"
MEMORY_PURPOSE = "long_term_memory"


def get_authenticated_user_id(current_user: dict) -> str:
    user_id = current_user.get("_id")

    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authenticated user.",
        )

    return str(user_id)


def get_authenticated_identity_context(current_user: dict) -> str | None:
    display_name = current_user.get("display_name")

    if not isinstance(display_name, str):
        return None

    display_name = " ".join(display_name.split())[:100]

    if not display_name:
        return None

    return f"Display name: {display_name}"


async def get_consented_memory_context(user_id: str) -> str:
    """
    Retrieve saved memories only when the user has granted consent.

    Memory failures must not prevent ordinary conversation from working.
    """

    try:
        consent = await get_document_repository().get_one(
            CONSENT_COLLECTION,
            {
                "user_id": user_id,
                "purpose": MEMORY_PURPOSE,
            },
        )

        if not consent or consent.get("granted") is not True:
            return ""

        return await memory_service.build_memory_context(
            user_id=user_id,
            limit=10,
        )

    except Exception:
        logger.exception(
            "Unable to retrieve consented memory context for user."
        )
        return ""


@router.post(
    "",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    payload: ConversationCreate,
    current_user: dict = Depends(get_current_user),
):
    user_id = get_authenticated_user_id(current_user)

    conversation = await conversation_repository.create_conversation(
        user_id=user_id,
        title=payload.title,
    )

    print(
        f"[MIZU] New conversation created: {conversation['id']}",
        flush=True,
    )

    return conversation


@router.get(
    "",
    response_model=ConversationListResponse,
)
async def list_conversations(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
):
    user_id = get_authenticated_user_id(current_user)

    conversations, total = (
        await conversation_repository.list_conversations(
            user_id=user_id,
            skip=skip,
            limit=limit,
        )
    )

    return {
        "conversations": conversations,
        "total": total,
    }


@router.post(
    "/{conversation_id}/messages",
    response_model=ChatResponse,
    status_code=status.HTTP_201_CREATED,
)
async def send_message(
    conversation_id: str,
    payload: MessageCreate,
    current_user: dict = Depends(get_current_user),
):
    user_id = get_authenticated_user_id(current_user)

    print(
        f"\n[MIZU] Incoming message for conversation: {conversation_id}",
        flush=True,
    )

    # 1. Save the user's input.
    user_message = await conversation_repository.add_message(
        conversation_id=conversation_id,
        user_id=user_id,
        role="user",
        content=payload.content,
    )

    if user_message is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    print("[MIZU] User message saved.", flush=True)

    # 2. Retrieve conversation history.
    history_result = await conversation_repository.get_messages(
        conversation_id=conversation_id,
        user_id=user_id,
        skip=0,
        limit=50,
    )

    if history_result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    messages, _ = history_result

    # 3. Prepare conversation context.
    conversation_history = [
        {
            "role": message["role"],
            "content": message["content"],
        }
        for message in messages
        if message.get("role") in {"user", "assistant"}
    ]
    response_language = resolve_response_language(
        payload.content,
        conversation_history,
    )
    print(f"[MIZU LANGUAGE] Selected: {response_language}", flush=True)

    # 4. Detect conversation mode.
    selected_mode = detect_conversation_mode(
        payload.content
    )

    print(
        f"[MIZU MODE] Selected: {selected_mode.value}",
        flush=True,
    )

    # 5. Retrieve memory only when the user has granted consent.
    memory_context = await get_consented_memory_context(user_id)

    if memory_context:
        print("[MIZU MEMORY] Consented memory context loaded.", flush=True)
    else:
        print("[MIZU MEMORY] No available consented memory.", flush=True)

    # 6. Generate mode-aware AI response with optional memory context.
    try:
        print("[MIZU AI] Generating response...", flush=True)

        assistant_content = await generate_reply(
            conversation_history=conversation_history,
            mode=selected_mode,
            memory_context=memory_context or None,
            identity_context=get_authenticated_identity_context(current_user),
            page_context=payload.page_context,
            response_language=response_language,
        )

        print("[MIZU AI] Response generated successfully.", flush=True)

    except Exception:
        logger.exception(
            "Mizu AI response generation failed."
        )

        print(
            "[MIZU ERROR] AI response generation failed.",
            flush=True,
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Mizu is temporarily unable to generate a response. "
                "Your message has been saved. Please try again."
            ),
        )

    # 7. Save assistant response.
    assistant_message = await conversation_repository.add_message(
        conversation_id=conversation_id,
        user_id=user_id,
        role="assistant",
        content=assistant_content,
    )

    if assistant_message is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    print("[MIZU] Assistant response saved.", flush=True)

    # Schedule consent-checked memory extraction without delaying the reply.
    try:
        schedule_memory_extraction(
            user_id=user_id,
            conversation_history=conversation_history,
            assistant_reply=assistant_content,
        )
    except Exception:
        logger.exception("Unable to schedule text conversation memory extraction.")

    print("[MIZU] Conversation request completed.\n", flush=True)

    # 8. Return response to the voice client.
    return {
        "conversation_id": conversation_id,
        "message": user_message,
        "assistant_message": assistant_message,
    }


@router.get(
    "/{conversation_id}/messages",
    response_model=ConversationHistoryResponse,
)
async def get_conversation_history(
    conversation_id: str,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
):
    user_id = get_authenticated_user_id(current_user)

    result = await conversation_repository.get_messages(
        conversation_id=conversation_id,
        user_id=user_id,
        skip=skip,
        limit=limit,
    )

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    messages, total = result

    return {
        "conversation_id": conversation_id,
        "messages": messages,
        "total": total,
    }
