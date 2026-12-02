
from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.profile import router as profile_router
from app.api.v1.companion import router as companion_router
from app.api.v1.conversation import router as conversation_router
from app.api.v1.voice_session import router as voice_session_router
from app.api.v1.voice_live import router as voice_live_router
from app.api.v1.voice import router as voice_router
from app.api.v1.memory import router as memory_router


api_router = APIRouter()

# Core application routes
api_router.include_router(auth_router)
api_router.include_router(profile_router)
api_router.include_router(companion_router)
api_router.include_router(conversation_router)
api_router.include_router(memory_router)
# Voice routes
# Register specific routes before dynamic conversation routes.
api_router.include_router(voice_session_router)
api_router.include_router(voice_live_router)
api_router.include_router(voice_router)


@api_router.get("/health", tags=["Health"])
async def health_check():
    return {
        "status": "ok",
        "service": "VoiceSense AI API",
        "api_version": "v1",
    }


@api_router.get("/health/db", tags=["Health"])
async def database_health_check():
    from app.db.factory import get_database_adapter

    database = get_database_adapter()

    if database is None:
        return {
            "status": "disconnected",
            "database": "unknown",
            "error": "Database adapter unavailable.",
        }

    try:
        if hasattr(database, "get_database"):
            mongo_database = database.get_database()
            await mongo_database.command("ping")
            provider = "MongoDB"

        elif hasattr(database, "get_client"):
            supabase_client = database.get_client()

            await (
                supabase_client
                .table("users")
                .select("id")
                .limit(1)
                .execute()
            )

            provider = "Supabase"

        else:
            raise RuntimeError("Unsupported database adapter.")

        return {
            "status": "connected",
            "database": provider,
        }

    except Exception as error:
        provider = (
            "MongoDB"
            if hasattr(database, "get_database")
            else "Supabase"
        )

        return {
            "status": "disconnected",
            "database": provider,
            "error": str(error),
        }
