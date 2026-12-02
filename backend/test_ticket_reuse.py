
import asyncio
import json

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed


WS_URL = "ws://127.0.0.1:8000/api/v1/voice/live"
AUTH_TIMEOUT_SECONDS = 10


async def main() -> None:
    ticket = input("Enter fresh voice ticket: ").strip()

    if not ticket:
        print("FAIL: No voice ticket provided.")
        return

    print("\nAttempt 1: First connection")

    try:
        async with connect(WS_URL) as ws:
            await ws.send(json.dumps({
                "type": "authenticate",
                "ticket": ticket,
            }))

            response = json.loads(
                await asyncio.wait_for(
                    ws.recv(),
                    timeout=AUTH_TIMEOUT_SECONDS,
                )
            )

            print("Response:", response)

            if response.get("type") != "session_ready":
                print("FAIL: First authentication rejected.")
                return

            print("PASS: First authentication successful.")

    except asyncio.TimeoutError:
        print("FAIL: First authentication timed out.")
        return

    except ConnectionClosed as exc:
        print(
            f"FAIL: First connection closed unexpectedly "
            f"(code: {exc.code})."
        )
        return

    except Exception as exc:
        print(f"FAIL: First connection error: {exc}")
        return

    print("\nAttempt 2: Reusing the same ticket")

    try:
        async with connect(WS_URL) as ws:
            await ws.send(json.dumps({
                "type": "authenticate",
                "ticket": ticket,
            }))

            response = await asyncio.wait_for(
                ws.recv(),
                timeout=AUTH_TIMEOUT_SECONDS,
            )

            print("Response:", response)
            print("FAIL: Reused ticket was accepted.")

    except ConnectionClosed as exc:
        if exc.code == 4401:
            print("PASS: Reused ticket rejected (4401).")
        else:
            print(
                f"FAIL: Unexpected close code: {exc.code}"
            )

    except asyncio.TimeoutError:
        print("FAIL: Authentication timed out.")

    except Exception as exc:
        print(f"FAIL: Second connection error: {exc}")


if __name__ == "__main__":
    asyncio.run(main())
