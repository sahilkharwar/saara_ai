from app.services.text_to_speech import prepare_speech_text

tests = [
    "नमस्ते 😊✨ आप कैसे हैं?",
    "Hello **Sahil**! How are you?",
    "Here is your result: `print('hello')`",
    "Visit https://example.com for details.",
    "Your score is 85% 🔥",
    "मैं आपकी मदद कर सकती हूँ।",
    "```python\nprint('Hello')\n```",
    "This is a normal conversation."
]

for item in tests:
    try:
        print("INPUT :", repr(item))
        print("OUTPUT:", repr(prepare_speech_text(item)))
    except ValueError as exc:
        print("SKIPPED:", exc)
    print("-" * 40)
