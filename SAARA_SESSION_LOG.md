# Saara / VoiceSense AI — Session Change Log

**Last updated:** 2026-12-02

## Completed and verified

- Fixed WAV validation to verify the RIFF/WAVE signature and added regression tests. Direct Edge TTS output was verified as a valid WAV; transient provider failures can still occur, and text responses are preserved when synthesis fails.
- Improved language adherence: the latest explicit language request is carried through conversation history, and the same selected English/Hindi/Hinglish language is sent to Groq and every TTS segment. Edge TTS voices are locale-locked, so a failed Hindi voice no longer falls back to English (or vice versa).
- Reduced live voice delay by sending the provider's MP3 directly over WebSocket and skipping per-segment FFmpeg WAV conversion. REST voice routes keep their WAV contract. General turns also omit the large Eternia product guide unless page context or an explicit Eternia feature reference makes it relevant; the voice output cap is 112 tokens.
- Replaced the per-conversation one-hour cutoff with a cumulative four-hour daily voice quota per user (UTC), shared across conversations. Backend usage intervals are persisted for WebSocket sessions and REST voice processing, overlapping intervals are counted once, and active intervals are heartbeated and closed on disconnect/completion.
- Enforced quota checks at live voice authentication, before live turns, at voice-ticket creation, and on REST voice routes. The dashboard fetches backend quota status, disables Speak on exhaustion, and shows a “4-hour daily chat limit” message. The visible countdown and frontend countdown timer are removed.
- Added Supabase migration `backend/migrations/0005_daily_voice_usage.sql` and MongoDB indexes for daily usage records.
- Completed Task 2 acoustic delivery cues: PyAV/NumPy feature extraction, bounded analysis, careful text-mode prompt fusion, and sanitized optional WebSocket cue metadata. Acoustic cues remain tentative and do not diagnose or select safety mode.
- Completed Task 3 voice-context caching: memory and identity context use a user-scoped, thread-safe 60-second TTL cache. Consent/profile/memory mutations invalidate relevant entries. Regression tests cover expiry, user isolation, cache reuse, and consent/profile invalidation.
- Completed Task 4 memory hygiene: normalized Unicode/case/punctuation/whitespace in stored and in-batch duplicate checks; added `backend/scripts/deduplicate_memories.py` with read-only default reporting and an explicit `--apply` mode that archives rather than deletes duplicate rows.
- Task 5 Saara-side widget integration: strict HTTP(S) origin validation and bounded/sanitized page context remain enforced. The dashboard now sends `SAARA_WIDGET_STATE` (compact, measured width/height) to the configured parent on load and toggle. Eternia must consume that event.
- Task 6 hardening: added HTTP(S)-only CORS origin validation, production-only validation for JWT/Groq/database credentials and HTTPS origins, per-IP process-local rate limits (120 general, 10 auth, 20 voice per minute), and a 16 KiB WebSocket control-frame cap. Existing audio upload, WebSocket byte, and chunk-count limits remain active.
- Earlier project changes recorded in the master log include the Groq/voice prompt updates, parallel pre-LLM work, progressive voice streaming, and text fallback resilience.

## Latest voice verification

- User-supplied runtime logs show `/voice/daily-usage` and `/voice/session-ticket` returning HTTP 200, followed by an accepted live WebSocket connection.
- The previous Hindi TTS terminal probe failed before synthesis because PowerShell piped its literal Devanagari source using ASCII (`$OutputEncoding=us-ascii`); Python's console output also could not represent Devanagari in the active code page. Repeating the probe with Unicode escapes and ASCII-safe output succeeded: Hindi MP3 **0.95s**, Hinglish MP3 **1.04s**. No TTS source change was needed.
- Local backend `/health` and frontend `/` both returned HTTP 200. These checks do not prove an authenticated browser voice turn or audible playback.
- An earlier WAV-path probe measured about 2.1 seconds in FFmpeg conversion; that conversion is skipped for live WebSocket segments.
- A short synthetic Groq GPT-OSS request took about 5.0 seconds to first token. The 2–3 second end-to-end voice target is not yet demonstrated and cannot be guaranteed from these isolated timings.

## Verification

- `python -m pytest tests -q`: **130 passed**, with two dependency deprecation warnings.
- `npm run build`: passed; Vite reports an existing `__dirname` configuration warning.
- Ruff `I`/`F` checks on changed Python files: passed.

## Remaining before release

- Run a live browser acceptance check for Hindi/Hinglish voice consistency and first-audio latency after restarting the backend.
- Run a live browser acceptance check for quota exhaustion and the user-facing message.
- Task 5 host SSO/token refresh and host-side resize handling remain pending. No Eternia repository or token issuer/audience/JWKS/message contract was supplied; the new `SAARA_WIDGET_STATE` event is implemented on Saara's side but not host-verified.
- The process-local rate limiter is not shared across multiple workers or instances. A shared store or trusted gateway policy, trusted-proxy configuration, deployment/monitoring, and production security/load acceptance remain pending.
- Live browser voice, quota-exhaustion, avatar/accessibility, and end-to-end latency acceptance remain unverified. The requested 2–3 second end-to-end target is not established by the available component timings.

The memory cleanup tool can be reviewed without changing the database by running `python -m scripts.deduplicate_memories --dry-run` from `backend`. Only run `--apply` after reviewing the counts and ensuring a recoverable database backup is available.
