
import asyncio
import io
import shutil
import subprocess
from pathlib import Path

import edge_tts

from app.services.text_to_speech import FFMPEG_PATH


async def main():
    text = "??????! ???? ??? ?? ????? ??? ????????? ?? ??? ??? ????, ?? ???????? ??? ???? ????"

    communicator = edge_tts.Communicate(
        text=text,
        voice="hi-IN-SwaraNeural",
        rate="+0%",
        volume="+0%",
    )

    audio_stream = io.BytesIO()

    async for chunk in communicator.stream():
        if chunk["type"] == "audio":
            audio_stream.write(chunk["data"])

    mp3_audio = audio_stream.getvalue()

    if not mp3_audio:
        raise RuntimeError("Swara returned empty audio.")

    ffmpeg = shutil.which("ffmpeg") or FFMPEG_PATH

    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel", "error",
        "-i", "pipe:0",
        "-af", "atempo=0.92,volume=1.15,alimiter=limit=0.95",
        "-acodec", "pcm_s16le",
        "-f", "wav",
        "pipe:1",
    ]

    result = subprocess.run(
        command,
        input=mp3_audio,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )

    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode(errors="replace"))

    output = Path("swara_hindi_test.wav")
    output.write_bytes(result.stdout)

    print("Voice: Swara")
    print("Audio bytes:", len(result.stdout))
    print("Saved:", output.resolve())


if __name__ == "__main__":
    asyncio.run(main())
