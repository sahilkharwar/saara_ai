import asyncio
from pathlib import Path
from app.services.text_to_speech import generate_speech

async def main():
    text = "Hey! It's good to hear from you. Tell me, what's going on?"
    audio = await generate_speech(text, language="en")

    output = Path("hannah_voice_test.wav")
    output.write_bytes(audio)

    print("Voice: Hannah")
    print("Audio bytes:", len(audio))
    print("Saved:", output.resolve())

asyncio.run(main())
