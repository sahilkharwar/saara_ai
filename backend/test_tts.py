import asyncio
import edge_tts

async def main():
    text = "Namaste, main Saara hoon. Aapse milkar achha laga."

    voices = [
        "hi-IN-SwaraNeural",
        "hi-IN-MadhurNeural",
    ]

    for voice in voices:
        output = f"test_{voice}.mp3"
        print(f"\nTesting {voice}...")

        try:
            communicate = edge_tts.Communicate(
                text,
                voice,
            )
            await communicate.save(output)
            print(f"SUCCESS: {output}")

        except Exception as exc:
            print(f"FAILED: {type(exc).__name__}: {exc}")

asyncio.run(main())
