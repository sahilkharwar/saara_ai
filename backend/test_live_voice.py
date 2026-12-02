
import asyncio
import json

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

WS_URL = "ws://127.0.0.1:8000/api/v1/voice/live"


async def main():
    ticket = input("Enter a NEW session ticket: ").strip()

    try:
        async with connect(WS_URL) as websocket:
            await websocket.send(json.dumps({
                "type": "authenticate",
                "ticket": ticket
            }))

            response = await websocket.recv()
            print("Server response:", response)

    except ConnectionClosed as exc:
        print("Authentication rejected.")
        print("Close code:", exc.code)
        print("Close reason:", exc.reason)

    except Exception as exc:
        print("Test error:", type(exc).__name__, str(exc))


if __name__ == "__main__":
    asyncio.run(main())
