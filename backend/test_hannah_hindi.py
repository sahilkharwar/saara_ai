import asyncio
from pathlib import Path
from app.services.text_to_speech import generate_speech

async def main():
    text = "Namaste! Kaisi ho? Aaj tumse baat karke achha lag raha hai. Waise, aaj tumhara din kaisa raha?"
    audio = await generate_speech(text, language="hi")

    output = Path("hannah_hindi_test.wav")
    output.write_bytes(audio)

    print("Voice: Hannah")
    print("Language: Hindi")
    print("Audio bytes:", len(audio))
    print("Saved:", output.resolve())

asyncio.run(main())
