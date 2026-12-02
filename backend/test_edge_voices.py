import asyncio
import edge_tts

TEXT = "??????! ?? ???? ??? ???? ????"

VOICES = [
    "hi-IN-SwaraNeural",
    "hi-IN-MadhurNeural",
    "en-IN-NeerjaNeural",
]

async def main():
    for voice in VOICES:
        print(f"\nTesting: {voice}")

        try:
            communicator = edge_tts.Communicate(
                text=TEXT,
                voice=voice,
            )

            audio = bytearray()

            async for chunk in communicator.stream():
                if chunk["type"] == "audio":
                    audio.extend(chunk["data"])

            if audio:
                filename = f"{voice}.mp3"
                with open(filename, "wb") as file:
                    file.write(audio)

                print(f"SUCCESS: {len(audio)} bytes")
                print(f"Saved: {filename}")
            else:
                print("FAILED: Empty audio")

        except Exception as exc:
            print(f"FAILED: {type(exc).__name__}: {exc}")

asyncio.run(main())
