# Mizu / VoiceSense AI — Session Change Log

**Last updated:** 2026-12-12

## 2026-12-12 — Cartesia credit restoration, Groq streaming/fallback guard, website wellbeing suggestions, and non-lip-sync avatar

- Restored Cartesia credits and confirmed `backend/app/core/config.py` and `backend/.env` configurations for `TTS_PROVIDER=cartesia`, `CARTESIA_MODEL=sonic-3.6`, `CARTESIA_ENGLISH_VOICE_ID`, and `CARTESIA_HINDI_VOICE_ID` (with optional Edge TTS fallback support).
- Refactored `backend/app/services/voice_service.py` to replace aggressive 4-word mid-sentence slicing with sentence/clause-aware splitting (8-word minimum for clause breaks) and tightened pre-LLM lookup timeouts.
- Updated `backend/app/services/groq_service.py` to disable model reasoning (`reasoning_effort="none"`, `include_reasoning=False`) on `qwen/qwen3.8-27b`, set `VOICE_MAX_COMPLETION_TOKENS = 128`, broaden product/website intent matching, and return a localized fallback reply when a stream or completion returns empty content instead of failing the turn with `RuntimeError`.
- Added `select_wellbeing_support_suggestions` in `backend/app/services/eternia_knowledge.py` and wired it into `prepare_generation_messages` so when a user says they are not feeling well or not doing good, Mizu empathetically suggests relevant Eternia website features (**BlackBox**, **Peer Connect**, **Expert Connect**, and **Sound Therapy**) in spoken style while never recommending Mizu or Saara AI.
- Added a state-driven animated Mizu avatar inside `.mizu-voice-orb` in the frontend dashboard (`CompanionDashboard`), animating a looping mouth motion only while `mizuState === "speaking"` without phoneme lip-sync or extra backend latency.

## 2026-12-09 — Mizu scope, latency, language, and memory update

- Renamed active product copy, prompts, UI/state identifiers, service logs, docs and tests to Mizu. Kept API routes/env variable names, existing `SAARA_*` parent-message protocol names, and the persisted `saara_onboarding_*` local-storage key.
- Added a strict system-prompt scope: user personal/social life and routines, consented memory, mental wellbeing/coping, and Eternia features/progress only. Out-of-scope requests get an active-language redirect; diagnosis/prescribing are prohibited; recognized crisis/self-harm phrases still take the safe-support branch.
- Applied the same sticky `en` / `hinglish` / `hi` language selection in text and voice; localized the deterministic crisis response and kept Hinglish Roman-script/feminine first-person phrasing.
- Language selection now prioritizes the current turn, tracks the latest clear user-language signal, recognizes common Roman Hindi greetings, and ignores short acknowledgements when considering a switch. Added text-route, first-turn, and mid-chat switching tests.
- Reduced prompt history to four messages of at most 420 characters each, memory context to 600 characters, and identity context to 80 characters. Eternia product context now includes only relevant sections. In a reproducible synthetic Peer Connect/Hinglish comparison, total prompt/context characters fell from 14,038 to 5,911 (57.9%); this is not a measured latency improvement.
- Added a first-TTS flush after a short clause or five complete words. Existing first-token/text/audio, TTS queue/synthesis and total-turn timing logs remain, and prompt-size logging records counts only.
- Automatic memory extraction no longer depends on a repeated save request. It remains consent-checked before model use and again before each persistence operation, limits candidates to durable relevant user facts, skips disallowed categories/noise, and deduplicates.

### Verification

- `python -m pytest tests -q`: **193 passed**, two dependency deprecation warnings.
- `npm run build`: passed; Vite reports its existing `__dirname` configuration warning.
- Scoped Ruff `E`/`F`/`I` checks on changed backend modules/tests: passed.
- No live Groq/Cartesia before/after latency run was made; compare runtime `time_to_first_text_ms`, `time_to_first_tts_audio_ms`, and stage-duration logs under equivalent provider/network conditions.

## 2026-12-09 — Live voice pause tuning

- Lowered browser silence endpointing from 850 ms to 700 ms and log the measured endpoint delay as `endpoint_ms`.
- Flush TTS on short comma/clause boundaries or a five-word budget. Two bounded TTS workers synthesize ahead, while emitted audio remains in original order.
- Added `stt_ms`, `llm_ttft_ms`, `tts_first_chunk_ms`, and server/client `inter_chunk_gap_ms` logs alongside existing stage, queue, and total-turn timings. Memory extraction remains fire-and-forget and does not gate progressive audio; Groq and Cartesia async clients remain reusable.
- Added regression tests for early clause/word flushing, delivery before the reply stream finishes, concurrent synthesis with ordered audio, and latency metric logging.
- Live provider/network latency was not benchmarked in this environment; the automated tests validate ordering and early flush behavior, not production millisecond gains.
- Validation: `python -m pytest tests -q` — **196 passed**, two dependency deprecation warnings; `npm run build` — passed; scoped Ruff checks and `git diff --check` — passed.

## 2026-12-09 — Language detection and switching

- Detect the current turn's language independently for every text message or voice transcript; no additional model call is made. Devanagari selects Hindi, Roman Hindi/mixed cues select Hinglish, and English selects English, regardless of earlier-turn language preferences.
- Keep the prior response language only for a brief generic filler. Ensure Hindi prompts request idiomatic Devanagari and feminine first-person agreement; Hinglish prompts request natural conversational Roman script rather than all-English fallback.
- Added coverage for long mixed Hinglish detection, automatic language switching, text response language, and prior-language retention only for ambiguous fillers.
- Automated tests do not represent a live provider latency benchmark.
- Validation: `python -m pytest tests -q` — **198 passed**, two dependency deprecation warnings; `npm run build` — passed; scoped Ruff checks passed.

## Completed and verified

- Fixed WAV validation to verify the RIFF/WAVE signature and added regression tests. Direct Edge TTS output was verified as a valid WAV; transient provider failures can still occur, and text responses are preserved when synthesis fails.
- Language adherence: explicit language requests and the selected English/Hindi/Hinglish language are passed to Groq and every TTS segment; Edge TTS voices remain locale-locked. Per-turn automatic language selection now supersedes the earlier conversation-wide explicit-only language lock.
- Reduced live voice delay by sending the provider's MP3 directly over WebSocket and skipping per-segment FFmpeg WAV conversion. REST voice routes keep their WAV contract. General turns also omit the large Eternia product guide unless page context or an explicit Eternia feature reference makes it relevant; the voice output cap is 112 tokens.
- Replaced the per-conversation one-hour cutoff with a cumulative four-hour daily voice quota per user (UTC), shared across conversations. Backend usage intervals are persisted for WebSocket sessions and REST voice processing, overlapping intervals are counted once, and active intervals are heartbeated and closed on disconnect/completion.
- Enforced quota checks at live voice authentication, before live turns, at voice-ticket creation, and on REST voice routes. The dashboard fetches backend quota status, disables Speak on exhaustion, and shows a “4-hour daily chat limit” message. The visible countdown and frontend countdown timer are removed.
- Added Supabase migration `backend/migrations/0005_daily_voice_usage.sql` and MongoDB indexes for daily usage records.
- Completed Task 2 acoustic delivery cues: PyAV/NumPy feature extraction, bounded analysis, careful text-mode prompt fusion, and sanitized optional WebSocket cue metadata. Acoustic cues remain tentative and do not diagnose or select safety mode.
- Completed Task 3 voice-context caching: memory and identity context use a user-scoped, thread-safe 60-second TTL cache. Consent/profile/memory mutations invalidate relevant entries. Regression tests cover expiry, user isolation, cache reuse, and consent/profile invalidation.
- Completed Task 4 memory hygiene: normalized Unicode/case/punctuation/whitespace in stored and in-batch duplicate checks; added `backend/scripts/deduplicate_memories.py` with read-only default reporting and an explicit `--apply` mode that archives rather than deletes duplicate rows.
- Task 5 Mizu-side widget integration: strict HTTP(S) origin validation and bounded/sanitized page context remain enforced. The dashboard now sends `SAARA_WIDGET_STATE` (compact, measured width/height) to the configured parent on load and toggle. Eternia must consume that event.
- Task 6 hardening: added HTTP(S)-only CORS origin validation, production-only validation for JWT/Groq/database credentials and HTTPS origins, per-IP process-local rate limits (120 general, 10 auth, 20 voice per minute), and a 16 KiB WebSocket control-frame cap. Existing audio upload, WebSocket byte, and chunk-count limits remain active.
- Earlier project changes recorded in the master log include the Groq/voice prompt updates, parallel pre-LLM work, progressive voice streaming, and text fallback resilience.

## Latest voice verification

- Live WebSocket voice turns asking about the website hit empty `qwen/qwen3.8-27b` responses (`finish_reason=stop` with no text in stream and fallback), triggering `RuntimeError: Groq returned an empty response.` and multi-second delays before the reasoning-disabled and empty-reply fallback fix was applied.
- Earlier probe and runtime logs showed `/voice/daily-usage` and `/voice/session-ticket` returning HTTP 200, followed by an accepted live WebSocket connection.
- Repeating the Hindi/Hinglish TTS probe with Unicode escapes and ASCII-safe output previously succeeded (Hindi MP3 **0.95s**, Hinglish MP3 **1.04s**). No TTS source change was needed.
- Local backend `/health` and frontend `/` both returned HTTP 200. These checks do not prove an authenticated browser voice turn or audible playback.
- An earlier WAV-path probe measured about 2.1 seconds in FFmpeg conversion; that conversion is skipped for live WebSocket segments.
- A short synthetic Groq GPT-OSS request took about 5.0 seconds to first token. The requested 1–2 second (and 2–3 second) end-to-end voice targets are not yet verified in live browser runs with the new changes.

## Verification

- `python -m pytest tests -q`: **198 passed** (from latest recorded full suite run), two dependency deprecation warnings.
- `npm run build`: passed; Vite reports an existing `__dirname` configuration warning.
- Scoped Ruff `E`/`F`/`I` checks on changed Python files: passed.
- No post-2026-12-12 live browser latency run has been logged yet after replacing `voice_service.py`, `eternia_knowledge.py`, `groq_service.py`, and `CompanionDashboard.tsx`.

## Remaining before release

- Restart Uvicorn and run a live browser acceptance check for Cartesia `sonic-3.6` audio, website/wellbeing feature suggestions (excluding Mizu/Saara AI), animated avatar mouth movement during `speaking`, and sub-1–2 second end-to-end latency.
- Run a live browser acceptance check for quota exhaustion and the user-facing message.
- Task 5 host SSO/token refresh and host-side resize handling remain pending. No Eternia repository or token issuer/audience/JWKS/message contract was supplied; the new `SAARA_WIDGET_STATE` event is implemented on Mizu's side but not host-verified.
- The process-local rate limiter is not shared across multiple workers or instances. A shared store or trusted gateway policy, trusted-proxy configuration, deployment/monitoring, and production security/load acceptance remain pending.

The memory cleanup tool can be reviewed without changing the database by running `python -m scripts.deduplicate_memories --dry-run` from `backend`. Only run `--apply` after reviewing the counts and ensuring a recoverable database backup is available.
