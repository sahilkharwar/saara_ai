import asyncio
from pathlib import Path
from app.services.text_to_speech import generate_speech

async def main():
    text = "Hey! Aaj tumhara din kaisa raha? I was waiting to talk to you."

    audio = await generate_speech(text, language="hinglish")

    output = Path("hannah_hinglish_test.wav")
    output.write_bytes(audio)

    print("Voice: Hannah")
    print("Language: Hinglish")
    print("Audio bytes:", len(audio))
    print("Saved:", output.resolve())

asyncio.run(main())
