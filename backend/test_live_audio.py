
import asyncio
import json
import mimetypes
from pathlib import Path

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

WS_URL = "ws://127.0.0.1:8000/api/v1/voice/live"
CHUNK_SIZE = 64 * 1024


async def main():
    ticket = input("Enter a NEW session ticket: ").strip()
    audio_path = Path(input("Enter audio file path: ").strip().strip('"'))

    if not ticket:
        print("Ticket is required.")
        return

    if not audio_path.is_file():
        print("Audio file not found.")
        return

    audio_data = audio_path.read_bytes()

    if not audio_data:
        print("Audio file is empty.")
        return

    content_type = (
        mimetypes.guess_type(audio_path.name)[0]
        or "application/octet-stream"
    )

    if content_type == "audio/x-wav":
        content_type = "audio/wav"

    print(f"Audio size: {len(audio_data)} bytes")
    print(f"Audio type: {content_type}")

    try:
        async with connect(
            WS_URL,
            max_size=60 * 1024 * 1024,
        ) as websocket:

            await websocket.send(json.dumps({
                "type": "authenticate",
                "ticket": ticket,
            }))

            auth_response = json.loads(await websocket.recv())

            if auth_response.get("type") != "session_ready":
                print("Authentication failed:", auth_response)
                return

            print("Authentication successful.")

            await websocket.send(json.dumps({
                "type": "start_audio",
                "filename": audio_path.name,
                "content_type": content_type,
            }))

            for offset in range(0, len(audio_data), CHUNK_SIZE):
                await websocket.send(
                    audio_data[offset:offset + CHUNK_SIZE]
                )

            await websocket.send(json.dumps({
                "type": "end_audio",
            }))

            print("\nWaiting for Saara's response...\n")

            output_audio = None

            while True:
                message = await websocket.recv()

                if isinstance(message, bytes):
                    output_audio = message
                    print("Received binary audio:", len(message), "bytes")
                    continue

                event = json.loads(message)
                event_type = event.get("type")

                print("Event:", event_type)

                if event_type == "transcript":
                    print("You said:", event.get("text"))

                elif event_type == "response":
                    print("Saara:", event.get("text"))
                    print("Mode:", event.get("mode"))

                elif event_type == "error":
                    print("Server error:", event.get("detail"))
                    return

                elif event_type == "turn_complete":
                    break

            if output_audio:
                output_path = Path("saara_response.wav")
                output_path.write_bytes(output_audio)
                print("\nSUCCESS: Response saved to", output_path.resolve())
            else:
                print("\nNo response audio was received.")

    except ConnectionClosed as exc:
        print("WebSocket closed:", exc.code, exc.reason)

    except Exception as exc:
        print("Test failed:", type(exc).__name__, str(exc))


if __name__ == "__main__":
    asyncio.run(main())
