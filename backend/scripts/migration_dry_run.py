
import argparse
import asyncio
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid5

from bson import ObjectId
from pymongo import AsyncMongoClient
from supabase import create_async_client

from app.core.config import settings


NAMESPACE = UUID("f31b7b6a-ec9a-4a8e-92c2-1e96a2d54c31")

TABLES = ["users", "user_profiles", "companions"]


def make_uuid(collection: str, mongo_id: str) -> str:
    """Generate a deterministic UUID from a MongoDB ID."""
    return str(uuid5(NAMESPACE, f"voicesense:{collection}:{mongo_id}"))


def convert(value):
    """Convert MongoDB values into JSON-compatible values."""
    if isinstance(value, ObjectId):
        return str(value)

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    if isinstance(value, Decimal):
        return float(value)

    if isinstance(value, dict):
        return {str(k): convert(v) for k, v in value.items()}

    if isinstance(value, list):
        return [convert(v) for v in value]

    return value


def prepare_documents(documents):
    """Transform MongoDB records into PostgreSQL records."""
    users, profiles, companions = documents

    user_map = {}
    rows = {table: [] for table in TABLES}

    # 1. Prepare users.
    for user in users:
        old_id = str(user["_id"])
        new_id = make_uuid("users", old_id)
        user_map[old_id] = new_id

        rows["users"].append({
            "id": new_id,
            "email": user["email"],
            "display_name": user["display_name"],
            "password_hash": user["password_hash"],
            "is_active": user.get("is_active", True),
            "created_at": convert(user["created_at"]),
            "updated_at": convert(user["updated_at"]),
            "last_login_at": convert(user.get("last_login_at")),
        })

    # 2. Prepare user profiles.
    for profile in profiles:
        old_user_id = str(profile["user_id"])

        if old_user_id not in user_map:
            raise ValueError("Profile references an unknown user.")

        old_id = str(profile["_id"])

        rows["user_profiles"].append({
            "id": make_uuid("user_profiles", old_id),
            "user_id": user_map[old_user_id],
            "bio": profile.get("bio"),
            "preferred_language": profile.get(
                "preferred_language", "en"
            ),
            "timezone": profile.get("timezone", "Asia/Kolkata"),
            "created_at": convert(profile["created_at"]),
            "updated_at": convert(profile["updated_at"]),
        })

    # 3. Prepare companions.
    for companion in companions:
        old_user_id = str(companion["user_id"])

        if old_user_id not in user_map:
            raise ValueError("Companion references an unknown user.")

        old_id = str(companion["_id"])

        rows["companions"].append({
            "id": make_uuid("companions", old_id),
            "user_id": user_map[old_user_id],
            "name": companion.get("name", "VoiceSense"),
            "personality": companion.get("personality", "Friendly"),
            "communication_style": companion.get(
                "communication_style", "Casual"
            ),
            "preferred_language": companion.get(
                "preferred_language", "en"
            ),
            "voice_id": companion.get("voice_id"),
            "avatar_id": companion.get("avatar_id"),
            "custom_instructions": companion.get(
                "custom_instructions"
            ),
            "created_at": convert(companion["created_at"]),
            "updated_at": convert(companion["updated_at"]),
        })

    return rows


async def verify_import(supabase, rows):
    """Verify imported IDs and ownership relationships."""

    for table in TABLES:
        expected_ids = {row["id"] for row in rows[table]}

        result = await (
            supabase.table(table).select("id").execute()
        )

        actual_ids = {
            item["id"]
            for item in (result.data or [])
            if item["id"] in expected_ids
        }

        if actual_ids != expected_ids:
            raise RuntimeError(
                f"Post-import verification failed for {table}."
            )

    # Verify profile ownership.
    profile = rows["user_profiles"][0]
    companion = rows["companions"][0]
    user_id = rows["users"][0]["id"]

    if profile["user_id"] != user_id:
        raise RuntimeError("Profile ownership verification failed.")

    if companion["user_id"] != user_id:
        raise RuntimeError("Companion ownership verification failed.")

    print("Record IDs and ownership relationships verified.")


async def main(apply=False):
    mongo = None
    supabase = None
    inserted = []

    try:
        if not settings.mongodb_uri:
            raise RuntimeError("MongoDB URI is missing.")

        if (
            not settings.supabase_url
            or not settings.supabase_service_role_key
        ):
            raise RuntimeError("Supabase credentials are missing.")

        print("\n=== SAARA DATA MIGRATION ===")
        print("Mode:", "APPLY" if apply else "DRY RUN")

        # Connect to MongoDB.
        mongo = AsyncMongoClient(
            settings.mongodb_uri,
            serverSelectionTimeoutMS=5000,
        )

        await mongo.admin.command("ping")
        source = mongo[settings.mongodb_database]

        documents = [
            await source[name].find({}).to_list(length=None)
            for name in TABLES
        ]

        rows = prepare_documents(documents)

        print("\nSource and prepared counts:")

        for table in TABLES:
            source_count = len(
                documents[TABLES.index(table)]
            )
            prepared_count = len(rows[table])

            print(
                f"{table}: {source_count} -> {prepared_count}"
            )

            if source_count != prepared_count:
                raise RuntimeError(
                    f"Record count mismatch for {table}."
                )

        # Validate the current migration scope.
        if len(rows["users"]) != 1:
            raise ValueError(
                "Expected exactly one user for this migration."
            )

        if len(rows["user_profiles"]) != 1:
            raise ValueError(
                "Expected exactly one profile for this migration."
            )

        if len(rows["companions"]) != 1:
            raise ValueError(
                "Expected exactly one companion for this migration."
            )

        user_id = rows["users"][0]["id"]

        if rows["user_profiles"][0]["user_id"] != user_id:
            raise ValueError("Profile owner mapping is incorrect.")

        if rows["companions"][0]["user_id"] != user_id:
            raise ValueError("Companion owner mapping is incorrect.")

        if not rows["users"][0]["password_hash"].startswith(
            "$argon2id$"
        ):
            raise ValueError("Unexpected password hash format.")

        print("\nMongoDB mapping validation passed.")

        # Connect to Supabase.
        supabase = await create_async_client(
            settings.supabase_url,
            settings.supabase_service_role_key,
        )

        # Require all three target tables to be empty.
        for table in TABLES:
            result = await (
                supabase.table(table).select("id").execute()
            )

            if result.data:
                raise RuntimeError(
                    f"Target table {table} is not empty. "
                    "Migration cancelled."
                )

        # Check for email collisions.
        result = await (
            supabase.table("users").select("email").execute()
        )

        existing_emails = {
            item["email"].strip().lower()
            for item in (result.data or [])
            if item.get("email")
        }

        source_emails = {
            row["email"].strip().lower()
            for row in rows["users"]
        }

        if source_emails.intersection(existing_emails):
            raise RuntimeError(
                "Target email collision detected."
            )

        print("Supabase preflight checks passed.")

        # Dry-run stops here.
        if not apply:
            print("\nDRY RUN PASSED.")
            print("No Supabase records were written.")
            print("Use --apply only after explicit approval.")
            return

        # Import in foreign-key dependency order.
        for table in TABLES:
            for row in rows[table]:
                result = await (
                    supabase.table(table).insert(row).execute()
                )

                if not result.data:
                    raise RuntimeError(
                        f"Insert returned no data for {table}."
                    )

                inserted.append((table, row["id"]))

                print(f"Inserted record into {table}.")

        # Verify inserted records.
        await verify_import(supabase, rows)

        print("\n=== MIGRATION SUCCESSFUL ===")
        print("Users imported: 1")
        print("Profiles imported: 1")
        print("Companions imported: 1")
        print("MongoDB source remains unchanged.")

    except Exception:
        print("\n=== MIGRATION FAILED ===")

        if supabase is not None and inserted:
            print("Attempting compensating cleanup.")

            for table, record_id in reversed(inserted):
                try:
                    await (
                        supabase.table(table)
                        .delete()
                        .eq("id", record_id)
                        .execute()
                    )
                    print(f"Cleanup attempted for {table}.")

                except Exception:
                    print(
                        f"WARNING: Manual cleanup required for {table}."
                    )

        raise

    finally:
        if supabase is not None:
            await supabase.auth.close()

        if mongo is not None:
            await mongo.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--apply",
        action="store_true",
        help="Explicitly import records into Supabase.",
    )

    args = parser.parse_args()

    asyncio.run(main(apply=args.apply))
