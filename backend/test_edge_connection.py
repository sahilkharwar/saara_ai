import asyncio
import aiohttp

async def main():
    url = "https://speech.platform.bing.com/"

    try:
        timeout = aiohttp.ClientTimeout(total=15)

        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as response:
                print("HTTP status:", response.status)
                print("Response:", (await response.text())[:500])

    except Exception as exc:
        print("Connection failed:", repr(exc))

asyncio.run(main())
