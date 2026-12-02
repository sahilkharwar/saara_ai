from app.db.mongodb import mongodb


async def create_indexes() -> None:
    db = mongodb.get_database()

    # User accounts
    await db.users.create_index(
        [("email", 1)],
        unique=True,
        name="unique_user_email",
    )

    # User profiles
    await db.user_profiles.create_index(
        [("user_id", 1)],
        unique=True,
        name="unique_profile_user",
    )

    # Companion configuration
    await db.companions.create_index(
        [("user_id", 1)],
        unique=True,
        name="unique_companion_user",
    )

    # Conversations
    await db.conversations.create_index(
        [("user_id", 1), ("updated_at", -1)],
        name="user_conversations",
    )

    # Messages
    await db.messages.create_index(
        [
            ("user_id", 1),
            ("conversation_id", 1),
            ("created_at", 1),
        ],
        name="conversation_messages",
    )

    # Daily voice usage intervals
    await db.daily_voice_usage.create_index(
        [
            ("user_id", 1),
            ("usage_date", 1),
            ("started_at", 1),
        ],
        name="user_daily_voice_usage",
    )

    await db.daily_voice_usage.create_index(
        [
            ("user_id", 1),
            ("session_id", 1),
            ("usage_date", 1),
        ],
        unique=True,
        name="unique_daily_voice_session",
    )

    # Long-term memories
    await db.memories.create_index(
        [("user_id", 1), ("approved", 1)],
        name="user_approved_memories",
    )

    await db.memories.create_index(
        [("user_id", 1), ("memory_type", 1)],
        name="user_memory_type",
    )

    # Consent records
    await db.consent_records.create_index(
        [("user_id", 1), ("created_at", -1)],
        name="user_consent_history",
    )

    # Audit logs
    await db.audit_logs.create_index(
        [("user_id", 1), ("created_at", -1)],
        name="user_audit_history",
    )

    print("VoiceSense AI database indexes initialized.")