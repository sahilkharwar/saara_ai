# MIZU / ETERNIA — Master Project Change Log

**Log version:** 1.9
**Last updated:** 9 December 2026
**Project root (Windows):** `C:\Users\sahil\Desktop\voicesense-ai`  
**Previous product name:** VoiceSense AI  
**Current product name:** Mizu
**Host platform:** Eternia  
**Current development phase:** Voice-pipeline release hardening and main Eternia integration handoff
**Current delivery status:** Provider-locked Cartesia TTS, opt-in Edge fallback, per-turn English/Hinglish/Hindi detection, intentional-speech barge-in gating, consented background memory saving, WebSocket origin checks, integration documentation, quota enforcement, and resilient session cleanup are present in code. Full browser acceptance and host SSO/token exchange remain pending; see the verification record below.

> **Record-keeping rule:** This log distinguishes implementation, automated test evidence, manual runtime observations, hypotheses and pending work. A passing unit test is not evidence that a live browser voice session works. This is a reconstructed cumulative project log from the supplied Version 1.2 change log, the subsequent 5 November records and confirmed conversation results. It is not a Git commit history or a byte-for-byte inventory of every change ever made.

---

## Recent release updates — 9 December 2026

### Added / changed

- **Lower live-voice pause latency:** Stream on comma/clause boundaries or a five-word budget, with two bounded Cartesia TTS workers synthesizing ahead while audio is emitted in order. Reduce automatic silence endpointing from 850 ms to 700 ms; persistent Groq and Cartesia clients and post-delivery background memory extraction are retained. Log `endpoint_ms`, `stt_ms`, `llm_ttft_ms`, `tts_first_chunk_ms`, and `inter_chunk_gap_ms`.
- **Per-turn language detection:** Detect Devanagari Hindi, Roman Hindi/Hinglish cues (including mixed-language turns), or English from each current text/transcribed turn without an extra model/API call. Only brief ambiguous fillers retain the prior response language. Prompt rules require idiomatic Hindi with feminine first-person agreement and conversational Roman-script Hinglish.
- **Mizu product rename:** Updated active UI copy, prompts, logs, service labels, documentation, tests, and internal state identifiers. Kept existing API routes, environment variable names, Eternia `SAARA_*` postMessage contract, and the `saara_onboarding_*` local-storage key compatible.
- **Strict answer scope:** Mizu answers only about the user's feelings, routines, personal/social life and consented memories; mental wellbeing and coping; or Eternia features and progress. Other requests receive a short redirect in the active language. Diagnosis/prescribing are prohibited, and expanded English/Roman-Hindi/Devanagari self-harm phrases select a localized safe-support path.
- **Language and phrasing:** Text and voice turns use the detected current-turn `en` / `hinglish` / `hi` selection. Hinglish stays Roman-script; Hindi prompts require natural grammar and feminine first-person agreement for Mizu.
- **Lower prompt/context cost:** The assistant now selects only relevant Eternia guide sections. For the same synthetic Hinglish Peer Connect request and history, prompt plus context fell from **14,038 to 5,911 characters (57.9%)**. History caps changed from 6 × 600 to 4 × 420 characters; memory context from 900 to 600; identity context from 120 to 80. The voice cap remains 112 tokens with `reasoning_effort="none"`; reusable Groq/Cartesia clients remain in place.
- **Earlier speech and diagnostics:** Streamed voice queues speech on short clause boundaries or a five-word budget. Logs include prompt character counts and first-token, first-text, first-audio, queue, synthesis, and total-turn timings without recording prompt contents.
- **Selective background memory:** With consent active, extraction automatically saves only durable user preferences, personal details, relationships and meaningful events. It skips noise/trivia and disallowed categories, deduplicates candidates, rechecks consent before persistence, and does not delay the response.

### Verification

- Voice streaming tests cover clause/word-budget flushing, audio delivery before model-stream completion, ordered output during concurrent TTS synthesis, and the new stage metrics. Latest full validation, including per-turn language detection: `python -m pytest tests -q` — **198 passed**, two dependency deprecation warnings; `npm run build` — passed.
- A live Groq/Cartesia before/after latency benchmark was not run; the 57.9% figure is a repeatable prompt-size comparison, not a latency claim. Runtime logs now expose the stages needed for a comparable live measurement.
- Initial scope/memory update validation: `python -m pytest tests -q` — **181 passed**, two dependency deprecation warnings.
- Frontend: `npm run build` — passed; Vite reports the existing `__dirname` configuration warning.
- Scoped Ruff `E`/`F`/`I` checks on changed backend modules/tests — passed.

---

## Recent release updates — 6 December 2026

These updates are code/documentation changes in the working release. They do not imply that the release has been deployed or that authenticated Eternia browser acceptance has completed.

### Added / changed

- **Groq model/default and rate-limit handling:** Lock `GROQ_MODEL` to `qwen/qwen3.8-27b` and fail configuration validation for any other value, keep `reasoning_effort="none"`, cap voice replies at 112 completion tokens, trim request history/memory context, and gate Eternia product knowledge to relevant questions/page context. Groq `429` responses are not automatically retried; selected transient connection/timeout/5xx failures receive a bounded retry with diagnostic logging.
- **Streaming voice delivery:** Keep Groq's asynchronous client reused and overlap streamed text generation with sequential TTS chunk synthesis through a bounded queue. Emit stage timings for upload/validation, transcription, context lookup, first token/text/audio, chunk synthesis/queueing, and total turn duration.
- **Strict TTS voice/provider selection:** Cartesia uses only `settings.cartesia_model` and the configured English or Hindi/Hinglish voice ID. English is locked to `db6b0ed5-d5d3-463d-ae85-518a07d3c2b4` by default and in the safe env template. Missing language-specific IDs fail closed rather than borrowing the other language's voice. Edge TTS is an explicitly configured fallback and is disabled by default; enabling it logs the fallback provider, language, and configured voice without logging response text or credentials.
- **Language locking:** Keep the established `en`, `hinglish`, or `hi` response language across turns and change only on explicit language requests. Prompts enforce English-only, Roman Hinglish, or Devanagari Hindi output with consistent feminine first-person language.
- **Intentional-speech barge-in:** The bundled UI requires RMS above `0.04` for `600 ms` (with brief-pause tolerance) before interrupting playback; short candidate recordings are discarded. Explicit user stop remains available.
- **Minimal Eternia-aligned UI and memory:** Apply the light lavender/white/purple card design and remove the voice-screen Memory settings control. The consent prompt remains; after explicit consent, background extraction saves new approved memories without per-item UI. No automatic approval is applied to older pending proposals. Memory requests receive warm active-language acknowledgements without invented privacy refusals, personal-record redirects, or claims that persistent memory is unavailable. Mizu does not claim a specific detail was saved without confirmation. Extraction prioritizes explicit durable facts while retaining consent checks before model use and persistence; it remains background work and does not delay voice delivery.
- **WebSocket/session security and resilience:** Reject browser WebSocket origins outside `CORS_ORIGINS`, retain the short-lived single-use session ticket, bound audio/control frames, enforce the daily quota, and retry transient Supabase transport errors once during session teardown without crashing the disconnect path.
- **Main-site handoff:** Replace the starter README with the end-to-end integration protocol, environment reference, auth/SSO caveat, page-context/widget messaging, deployment guidance, and client event/audio handling. Add safe backend/frontend environment templates.

### Verification and remaining acceptance

- Backend: `python -m pytest tests -q` — **170 passed**, two dependency deprecation warnings.
- Frontend: `npm run build` — passed; Vite reports the existing `__dirname` configuration warning.
- Python: scoped Ruff `E`/`F`/`I` checks on changed backend modules/tests — passed.
- Repository: `git diff --check` passes after this documentation whitespace cleanup.
- Authenticated Eternia SSO/token exchange, production deployment, and real-device/browser voice acceptance remain unverified. In particular, a backend JWT integration for Eternia's existing identity provider is not implemented in this repository.

## Recent implementation updates — 2 December 2026

These updates record work verified in the current development sessions; they do not imply production deployment or end-to-end browser acceptance.

### Added / changed

- **Cumulative daily voice quota:** Replaced the per-conversation one-hour cutoff with a four-hour-per-user UTC daily voice quota shared across conversations. Usage intervals are persisted for WebSocket sessions and REST voice processing, overlapping sessions are unioned to avoid double-counting, and active intervals are heartbeated and closed on disconnect/completion.
- **Quota enforcement and UX:** Enforced the quota at voice-ticket creation, WebSocket authentication and before live audio turns, and in REST voice routes. The dashboard fetches persisted quota status and displays a clear “4-hour daily chat limit” message when exhausted. The visible countdown and frontend countdown timer have been removed; usage remains tracked and enforced by the backend.
- **Persistence:** Added the `daily_voice_usage` MongoDB indexes and Supabase migration `backend/migrations/0005_daily_voice_usage.sql`. The Supabase migration must be applied before deploying this change to a Supabase-backed environment.
- **Speech output validation:** Corrected WAV validation to verify the RIFF/WAVE signature and added regression tests. A subsequent direct Edge TTS check produced a valid WAV; transient provider `NoAudioReceived` failures may still occur, and text fallback remains in place.
- **Language consistency:** Detects explicit English, Hindi and Hinglish requests, carries the latest explicit preference through conversation history, and passes the selected language to both Groq and every TTS segment. Hindi and English TTS are now locale-locked; the assistant no longer switches to the other language's voice when one provider voice fails.
- **Live audio latency:** WebSocket responses send Edge TTS MP3 directly, avoiding per-segment FFmpeg WAV conversion; the REST voice paths retain WAV output. Irrelevant Eternia product-guide text is omitted from general turns, and the voice completion-token cap is reduced to 112.
- **Acoustic delivery cues:** Added vectorized RMS/F0/voiced-frame/spectral-brightness analysis with PyAV decoding, a two-second analysis cap, startup decoder warmup, cautious text-mode-aware prompt fusion, and allowlisted WebSocket cue metadata. Short, clipped, silent, or undecodable audio yields no cue. A synthetic one-second WebM benchmark measured 8.29 ms median / 28.15 ms p95 over 20 runs; one scheduler outlier reached 59.58 ms, so this is not a hard latency guarantee or live-device acceptance.
- **Voice context caching:** Added a thread-safe 60-second TTL cache keyed by user and context type for memory and identity context. Consent changes invalidate memory context; profile and memory updates invalidate relevant cached values. Tests cover TTL expiry, user isolation, repeated retrieval, and consent/profile invalidation.
- **Memory hygiene:** Duplicate checks now normalize Unicode, punctuation, case, and whitespace both against stored memories and within an extraction batch. Added `backend/scripts/deduplicate_memories.py`; dry-run is the default, while `--apply` marks duplicate records inactive/superseded without deleting them and guards updates with user ID, active status, and unchanged content.
- **Eternia widget state:** Embedded Mizu now sends `SAARA_WIDGET_STATE` to the configured parent origin on initial render and compact/expanded changes, including compact state and measured dimensions. The parent must listen for this event; host-side behavior and SSO remain unverified without the Eternia contract/repository.
- **Production hardening:** Added bounded process-local IP rate limits (120 general, 10 login/register, 20 voice requests per minute), explicit HTTP(S)-origin validation for CORS, production checks for a 32-character JWT secret/Groq/database credentials/HTTPS CORS, and a 16 KiB live-WebSocket JSON control-frame limit. Existing HTTP upload and WebSocket binary audio limits remain enforced.
- **Other existing work confirmed by repository review:** Consent-gated memory save/propose/review/edit/delete operations and duplicate checks exist; acoustic delivery cues are analyzed off the event loop and passed to Groq with non-diagnostic instructions; Eternia page-context messages are checked against the configured parent origin and their fields are bounded/sanitized. These implementations are partial against the broader feature requests; see Section 13.

### Verification

- Backend: `python -m pytest tests -q` — **130 passed**; two dependency deprecation warnings.
- Frontend: `npm run build` — passed. Vite reports an existing `__dirname` configuration warning.
- Python checks: Ruff `I`/`F` checks on changed Python files — passed.
- User-supplied local runtime logs show the daily-usage and session-ticket endpoints returning HTTP 200 and the live WebSocket being accepted; audio playback and language consistency still need browser acceptance.
- Synthetic component timings: escaped-Unicode Hindi MP3 synthesis completed in **0.95 seconds** and Hinglish in **1.04 seconds** in the latest local probes; an earlier WAV-path probe spent about **2.1 seconds** in conversion. A short Groq GPT-OSS request took about **5.0 seconds** to first token. These are isolated probes, not full browser-turn timings; the requested 2–3 second end-to-end target remains unverified and is not guaranteed by the current hosted model.

### Remaining deployment / acceptance work

- Confirm the Supabase migration is applied in each target environment before deployment.
- Verify a complete authenticated browser voice turn, quota exhaustion behavior, language consistency, audible playback/fallback, and UI recovery.
- Measure end-to-end first text/audio latency; the 2–3 second target is not currently demonstrated.
- Complete the remaining Task 5/6 integration and production blockers plus live acceptance listed in Section 13.

## 1. Product overview and intent

Mizu is a voice-first AI companion intended to be embedded as a feature/module inside the Eternia website. It is not intended to be a separate public companion website.

### Intended experience

- Authenticated Eternia users can access Mizu from within the host platform.
- Eternia remains the source of truth for user identity, authentication and roles.
- Mizu proactively welcomes and onboards the user, explains relevant Eternia features, guides the user and helps track progress.
- Users can interact by text and voice.
- The voice pipeline is intended to support multilingual speech, including Hindi.
- The AI response should be displayed even when speech synthesis is temporarily unavailable.
- A Live2D companion presentation is present in the frontend workstream; speaking/idle animation and lip movement should reflect actual playback state.

### Broader product ideas recorded during planning

The following were part of the broader product vision or earlier planning. They must not be represented as completed MVP functionality without implementation and acceptance evidence:

- Long-term user-controlled memory.
- Optional emotion recognition from vocal tone.
- Proactive reminders and suggestions.
- Manual internet search when explicitly requested.
- A more elaborate holographic/cartoon avatar experience.
- Deep awareness of the current Eternia page, feature and user progress.

The user previously discussed a separate Windows-based voice assistant with emotion recognition and local audio processing. Do not silently merge that separate brief into the Eternia Mizu MVP. Confirm scope before implementing it here.

---

## 2. Current architecture and frozen decisions

### 2.1 Current stack (latest known state)

| Layer                    | Current technology / decision                        | Status / notes                                                                                                          |
| ------------------------ | ---------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| Frontend                 | React, Vite, TypeScript                              | Implemented; browser E2E acceptance still pending                                                                       |
| Routing                  | React Router                                         | Installed and used for application/auth routing                                                                         |
| Styling                  | Existing CSS; Tailwind was discussed/planned         | Do not assume all styling has migrated to Tailwind                                                                      |
| Backend                  | Python, FastAPI, Pydantic                            | Implemented; full backend suite currently passes                                                                        |
| Database                 | Supabase PostgreSQL through adapter/repository layer | Active provider in latest runtime; startup prints `Supabase adapter initialized.`                                       |
| Repository layer         | Generic document repository abstraction              | Repositories use `get_document_repository()`; Supabase `id` is normalized to `_id` at the repository boundary           |
| LLM                      | Groq                                                 | Integrated; isolated direct and service tests have succeeded; intermittent live connectivity error was observed earlier |
| Speech-to-text           | Whisper / Groq Whisper baseline                      | Integrated; live browser transcription still needs acceptance testing                                                   |
| Text-to-speech           | `edge-tts` / Microsoft Edge TTS                      | WAV header validation is fixed and output was verified; transient provider failures remain possible; live browser acceptance is pending |
| Primary Hindi voice      | `hi-IN-SwaraNeural`                                  | Preserve as primary unless evidence and user approval justify a change                                                  |
| Diagnostic Hindi voice   | `hi-IN-MadhurNeural`                                 | Tested in isolation; not confirmed as an active production fallback                                                     |
| Diagnostic English voice | `en-US-AriaNeural`                                   | Control voice for diagnosis; not a product voice decision                                                               |
| Authentication           | Mizu-issued Bearer JWT in current application flow  | Works in current app flow; Eternia SSO is not complete                                                                  |
| Avatar                   | Live2D canvas integration                            | Portrait framing and speaking-state mouth animation have been updated; final UX acceptance pending                      |
| Testing                  | Pytest; frontend TypeScript check and Vite build     | Automated checks exist; live end-to-end verification remains incomplete                                                 |
| Deployment               | Docker/cloud deployment discussed                    | Production deployment and monitoring are not verified complete                                                          |

### 2.2 Historical database correction — important

The earlier Version 1.2 log described MongoDB Atlas as the primary database and documented a `voicesense` database with collections such as `users`, `user_profiles`, `companions`, `conversations`, `messages`, `memories`, `consent_records` and `audit_logs`.

That is historical architecture information from an earlier stage. The later implementation introduced a generic repository/adapter layer and successful live Supabase integration checks. The latest 5 November runtime explicitly reports `Supabase adapter initialized.` Therefore:

- **Current active database provider: Supabase PostgreSQL.**
- MongoDB Atlas was an earlier implementation/design direction and should not be treated as the current active runtime provider merely because it appears in the older log.
- Do not switch database or rewrite the adapter without a reproducible problem and the user's approval.
- Inspect the current schema and repository code before making assumptions about table names or columns.

### 2.3 Frozen architecture constraints

1. Preserve the existing FastAPI + Supabase PostgreSQL + Groq + Whisper + Edge TTS baseline unless evidence and the user justify a change.
2. Keep `hi-IN-SwaraNeural` as the preferred primary Hindi voice during diagnosis.
3. Eternia owns identity, authentication and roles. Mizu must not invent a parallel host identity model once host SSO is integrated.
4. The user currently has access to the Mizu repository; the Eternia repository is not available in this workstream.
5. Do not replace working infrastructure or rewrite broad modules speculatively.
6. Inspect the current file before editing it; work one file or one logical change at a time.
7. Provide exact Windows PowerShell commands and wait for output before proceeding.
8. Do not claim that a bug is fixed until the relevant live flow has been retested.

---

## 3. Development history from project start

### 3.1 Product naming and system architecture

- The project began under the name **VoiceSense AI** and was subsequently referred to as **Mizu**.
- **Eternia** was established as the host website/platform.
- The product direction was changed/clarified: Mizu is embedded inside Eternia, not a standalone end-user product.
- The intended deployment has a separately deployed FastAPI backend and React + Vite + TypeScript frontend.
- Eternia remains the system of record for identity, authentication and user roles.
- The voice stack baseline includes Groq, Whisper/Groq Whisper and Edge TTS.
- Provider and infrastructure changes were explicitly discouraged unless evidence requires them.

### 3.2 Backend foundation and configuration

The FastAPI backend foundation was established. The original implementation/change log recorded the following files:

| File                         | Recorded action / purpose                                      | Status from historical log                        |
| ---------------------------- | -------------------------------------------------------------- | ------------------------------------------------- |
| `backend/pyproject.toml`     | Dependencies and Python project configuration                  | Updated/confirmed                                 |
| `backend/app/core/config.py` | Application, CORS, JWT and audio-size configuration            | Updated/confirmed; subsequently evolved           |
| `backend/.env`               | Environment variables including JWT/provider configuration     | Modified; secrets must never be copied into logs  |
| `backend/app/main.py`        | FastAPI app initialization, lifespan, CORS and router mounting | Updated/confirmed; subsequently evolved           |
| `backend/app/db/mongodb.py`  | Earlier MongoDB connection interface inspection                | Historical; do not assume current active provider |
| `backend/app/db/indexes.py`  | Earlier MongoDB indexes inspection                             | Historical; do not assume current active provider |

Health endpoints recorded and exercised:

- `GET /health`
- `GET /api/v1/health`
- `GET /api/v1/health/db`

A previous health test checkpoint recorded **2 passed**. The `/api/v1/health` response was observed as `{"status":"ok","api_version":"v1"}`.

### 3.3 Authentication and security foundation

The backend authentication layer includes the following recorded files and responsibilities:

| File                                          | Responsibility                                          |
| --------------------------------------------- | ------------------------------------------------------- |
| `backend/app/core/security.py`                | Argon2 password hashing and JWT utilities               |
| `backend/app/schemas/auth.py`                 | Registration, login and authentication response schemas |
| `backend/app/repositories/user_repository.py` | User-account persistence through the repository layer   |
| `backend/app/api/dependencies/auth.py`        | JWT validation and current-user dependency              |
| `backend/app/api/v1/auth.py`                  | Registration, login and current-user API endpoints      |

Authentication endpoints:

| Method | Endpoint                | Purpose                         |
| ------ | ----------------------- | ------------------------------- |
| POST   | `/api/v1/auth/register` | Register a user                 |
| POST   | `/api/v1/auth/login`    | Authenticate a user             |
| GET    | `/api/v1/auth/me`       | Retrieve the authenticated user |

Security decisions recorded:

- Password hashing uses Argon2.
- API access is protected by JWT authentication.
- User-specific operations derive ownership from the authenticated identity.
- Frontend access tokens are held in memory rather than `localStorage`.
- Do not place JWTs, temporary voice tickets, API keys or database credentials in changelogs or screenshots.

Historical manual verification included successful registration (HTTP 201), login, Swagger authorization and authenticated user access. On 5 November, the latest runtime again showed `POST /api/v1/auth/login` returning **HTTP 200**.

### 3.4 User profile management

Recorded files:

- `backend/app/schemas/profile.py`
- `backend/app/repositories/profile_repository.py`
- `backend/app/api/v1/profile.py`

Recorded endpoints:

| Method | Endpoint             | Purpose                                           |
| ------ | -------------------- | ------------------------------------------------- |
| GET    | `/api/v1/profile/me` | Retrieve or initialize the current user's profile |
| PATCH  | `/api/v1/profile/me` | Update the current user's profile                 |

Previously recorded profile fields include bio, preferred language, timezone, user ID and creation/update timestamps. Inspect the current database schema and model before adding fields such as display name, language preference or host-platform metadata. Do not infer a field name from frontend assumptions.

Historical manual checks included authenticated profile retrieval, HTTP 401 for unauthenticated access, profile update HTTP 200 and persistence reported working.

### 3.5 Companion identity and customization

Recorded files:

- `backend/app/schemas/companion.py`
- `backend/app/repositories/companion_repository.py`
- `backend/app/api/v1/companion.py`

Recorded endpoints:

| Method | Endpoint               | Purpose                                             |
| ------ | ---------------------- | --------------------------------------------------- |
| GET    | `/api/v1/companion/me` | Retrieve or initialize the current user's companion |
| PATCH  | `/api/v1/companion/me` | Update companion configuration                      |

Recorded companion configuration fields:

- Name
- Personality
- Communication style
- Preferred language
- Voice ID
- Avatar ID
- Custom instructions

Historical checks included companion initialization/retrieval, customization HTTP 200 and persistence reported working.

### 3.6 Conversation management and repository abstraction

- Conversation creation and message persistence are part of the backend implementation.
- Conversation access is scoped to the authenticated user.
- Voice sessions verify conversation ownership before processing.
- The repository layer was refactored to use a generic document repository through `get_document_repository()`.
- Supabase primary keys (`id`) are normalized to `_id` within the repository abstraction to maintain compatibility with service code that expects `_id`.
- UserRepository, ProfileRepository, ConversationRepository and CompanionRepository were reported to have passed live Supabase integration checks.
- Generic Supabase CRUD tests were reported successful.

Latest live observation on 5 November: **two** `POST /api/v1/conversations` calls returned HTTP 201 in the same run and produced two different conversation IDs. This may be expected from the current UI lifecycle or may be duplicate initialization (for example, repeated effect execution); the cause is **not established**. Inspect the actual frontend call path and runtime before modifying it.

### 3.7 Voice API, audio validation and upload security

Recorded voice and application files:

- `backend/app/api/v1/voice.py`
- `backend/app/api/v1/voice_live.py`
- `backend/app/main.py`
- `backend/app/core/config.py`
- `backend/test_ticket_reuse.py` (manual verification script)

The HTTP voice endpoint includes authenticated upload handling, MIME normalization, supported media validation, conversation ownership checks, audio-size validation, voice processing and audio response handling.

Supported audio types recorded in the source include MPEG/MP3, MP4/M4A, WAV, WebM, OGG and FLAC variants.

Configured upload boundaries recorded in Version 1.2:

- Maximum audio file size: **15 MiB** (`settings.max_audio_size_bytes` / shared audio limit).
- Multipart/request overhead allowance: **1 MiB**.
- Maximum complete HTTP voice-upload request body: **16 MiB**.
- Voice endpoint reads at most configured audio limit plus one byte to detect oversize input.
- WebSocket path enforces cumulative audio payload size.
- Oversized requests return HTTP 413 / WebSocket close/error handling as appropriate.

#### Request-body middleware issue — 2 November 2026

A boundary test initially hung while returning a `StreamingResponse`. The middleware buffered the request body but then returned an empty `http.request` event repeatedly, preventing Starlette from receiving subsequent events from the original ASGI receive channel.

The middleware was updated to:

1. Replay the buffered request body exactly once.
2. Forward subsequent receive calls to the original ASGI `receive` callable.
3. Retain request-size checks and HTTP 413 rejection.

The focused upload tests then recorded **4 passed**. The complete backend suite at that historical checkpoint recorded **15 passed**.

Maintenance note: the middleware buffers the complete request body in memory. Before production, review concurrent upload memory usage and reverse-proxy/server-level body limits.

### 3.8 Voice session tickets and route ordering

A route-order issue was identified: a dynamic path `/voice/{conversation_id}` could capture the static path `/voice/session-ticket` if registered first.

Resolution recorded:

- Register the specific `/voice/session-ticket` route before the dynamic conversation route.
- The endpoint requires the current Mizu Bearer JWT.
- A successful response contains a short-lived, single-use voice session ticket, a 60-second expiry and the requested conversation ID.
- The WebSocket authentication flow hashes the supplied ticket and consumes the hash through `voice_session_repository.consume_ticket(...)`.
- A manual ticket-reuse check succeeded: the ticket worked once and was rejected on reuse.

On 5 November, Swagger/live calls to `POST /api/v1/voice/session-ticket` returned **HTTP 200**. The actual temporary ticket is a secret; never reuse or reproduce a ticket from old logs. Request a fresh one for each test.

Current integration gap: the ticket flow depends on a Mizu Bearer JWT. Eternia host SSO/trusted identity exchange has not yet been completed.

### 3.9 Frontend foundation and authentication

Existing/recorded files include:

- `frontend/src/main.tsx`
- `frontend/src/app/App.tsx`
- `frontend/src/app/router.tsx`
- `frontend/src/styles/global.css`
- `frontend/src/lib/api.ts`
- `frontend/src/vite-env.d.ts`
- `frontend/src/features/auth/authApi.ts`
- `frontend/src/features/auth/AuthContext.tsx`
- `frontend/src/features/auth/LoginPage.tsx`
- `frontend/src/features/auth/RegisterPage.tsx`

Frontend history:

- React Router was installed and wired into routing.
- `frontend/src/lib/api.ts` was created as the central API client.
- Access-token management is in memory.
- The client centralizes the API base URL, Bearer authorization, JSON/FormData requests, response parsing and API errors.
- The client clears the in-memory token after HTTP 401.
- `frontend/src/vite-env.d.ts` was added to resolve TypeScript's `import.meta.env` typing issue.
- Authentication context handles login, registration, logout, current-user state, authentication status and loading state.
- The login/register pages were created or supplied during the earlier auth implementation. Revalidate the current browser flow rather than relying only on file-presence history.

An earlier Vite production build on 2 November passed:

- `tsc -b` successful.
- Vite production build successful.
- 31 modules transformed.
- Build duration recorded as 597 ms.
- Bundle sizes recorded: HTML 0.53 kB (0.33 kB gzip), CSS 8.56 kB (2.74 kB gzip), JS 274.77 kB (86.89 kB gzip).

The build also emitted a non-blocking Vite `__dirname` compatibility warning and bundle-size recommendation.

### 3.10 Companion dashboard, microphone capture and frontend voice transport

Primary frontend files include:

- `frontend/src/features/companion/CompanionDashboard.tsx`
- `frontend/src/features/companion/companionApi.ts`
- `frontend/src/lib/api.ts`
- `frontend/src/lib/live2d/Live2DCanvas.tsx`
- `frontend/src/styles/global.css`

The dashboard contains idle/listening/thinking/speaking states, conversation initialization, onboarding, microphone capture using `MediaRecorder`, silence detection, upload size enforcement, playback queue state, abort/cleanup handling and browser fallback speech code.

The recorded audio capture MIME options include WebM/Opus, WebM, MP4 and WAV depending on browser support. The dashboard enforces a 15 MiB audio limit.

The current WebSocket design is **turn-based audio capture and processing**: the browser records a user turn, sends audio bytes over the WebSocket after the backend acknowledgement and marks the end of that audio turn. Do not describe this as continuous streaming speech recognition or complete full-duplex barge-in unless those capabilities are separately demonstrated.

#### Frontend upload sequencing — 5 November

`frontend/src/lib/api.ts` was updated to:

- Request the short-lived voice session ticket.
- Connect to the authenticated WebSocket.
- Wait for the backend `audio_started` acknowledgement before sending the recorded binary audio and `end_audio` event.
- Serialize upload handling.
- Reject empty recordings.
- Surface backend `detail` errors.

The user ran `npm run typecheck` and reported no TypeScript diagnostics. This verifies type correctness, not a live successful speech round trip.

### 3.11 WebSocket live voice backend and protocol — 5 November

`backend/app/api/v1/voice_live.py` was refactored to use `stream_voice_turn()` instead of the earlier `process_voice_turn()` path for live WebSocket turns.

The expected protocol is:

1. Browser opens `/api/v1/voice/live`.
2. Browser sends ticket authentication.
3. Backend validates and consumes the one-use ticket, validates conversation ownership, then emits `session_ready`.
4. Browser sends `start_audio` with filename and MIME type.
5. Backend acknowledges `audio_started`.
6. Browser sends binary audio chunks.
7. Browser sends `end_audio`.
8. Backend emits `processing`.
9. Backend emits `transcript`.
10. Backend streams zero or more binary response-audio chunks.
11. Backend emits the final `response` event.
12. Backend emits `turn_complete`.
13. User and assistant messages are persisted on completion.

The refactor retained ticket authentication, ownership checks, interruption/close behavior, validation, size limits and timeout protections according to the implementation/test record.

`backend/tests/test_voice_live.py` was updated to mock `stream_voice_turn()` as an async generator rather than the earlier non-streaming `process_voice_turn()` path.

Verification recorded:

- Focused WebSocket tests: **10 passed, 1 warning** at a checkpoint before the final full suite.
- Full backend regression suite after the WebSocket refactor: **28 passed, 2 warnings**.

### 3.12 Groq / Whisper integration and investigation

The project uses Groq for text generation and the Whisper/Groq Whisper baseline for transcription.

Historical live error:

```text
groq.APIConnectionError: Connection error
httpx.ConnectError: All connection attempts failed
```

Later isolated diagnostics recorded:

- DNS resolution for `api.groq.com`: successful, IPv4 addresses returned.
- TCP to port 443: successful.
- HTTPS request to API root: Cloudflare HTTP 404 response (not an API connectivity failure by itself).
- Python HTTPS request: successful.
- Direct Groq API request: successful.
- Direct Devanagari Hindi generation: successful, returning `नमस्ते!`.
- Three isolated non-streaming service tests: successful.
- Isolated streaming service test: successful.

An initial standalone test failed to load the environment key because `.env` auto-discovery did not find it in that invocation's working directory. Loading explicitly with `load_dotenv(dotenv_path=Path.cwd() / ".env")` from the backend directory resolved that diagnostic setup issue.

Interpretation: Groq Hindi generation and service-level streaming worked in isolated tests. An earlier live `APIConnectionError` was observed but its cause was not established. Keep Groq connectivity failures analytically separate from Edge TTS `NoAudioReceived` errors.

### 3.13 Edge TTS failure investigation and resilience work — 3–5 November

#### Environment and selected settings recorded

| Setting                                 | Recorded value                   |
| --------------------------------------- | -------------------------------- |
| Python                                  | 3.13.7                           |
| Virtual environment                     | `backend/.venv`                  |
| `edge-tts`                              | 7.3.1                            |
| Primary voice                           | `hi-IN-SwaraNeural`              |
| Rate                                    | `-4%`                            |
| Pitch                                   | `-2Hz`                           |
| Volume                                  | `+0%`                            |
| Groq model                              | `openai/gpt-oss-120b`            |
| Live endpoint referenced in earlier log | `POST /api/v1/voice/{id}/stream` |
| Current live WebSocket                  | `/api/v1/voice/live`             |

Preserve the primary voice/settings during controlled diagnosis unless a verified issue requires a change.

#### Observed Edge TTS errors

The repeated exception is:

```text
edge_tts.exceptions.NoAudioReceived:
No audio was received. Please verify that your parameters are correct.
```

It occurs while the library iterates over `communicator.stream()` in `backend/app/services/text_to_speech.py`, before the subsequent audio conversion stage can run for that failed synthesis attempt.

An earlier CLI request also returned a WebSocket handshake error:

```text
aiohttp.client_exceptions.WSServerHandshakeError:
503, message='Invalid response status'
```

The endpoint recorded in that attempt was:

```text
wss://speech.platform.bing.com/consumer/speech/synthesize/readaloud/edge/v1
```

Both success and failure were observed in isolated tests:

- A CLI run successfully generated an MP3.
- An earlier Python call returned approximately 152,142 bytes of audio.
- Earlier CLI checks reported successful synthesis with Swara and Madhur.
- Five later sequential Python requests failed in approximately 0.8–0.94 seconds.
- Other tests showed Swara failing while English Aria succeeded; a later test showed Swara/Madhur with English text succeeding while Aria with Hindi text failed.
- The current 5 November live flow again failed with `NoAudioReceived` for Swara.

These mixed results demonstrate intermittent behavior in the recorded test environment. They do not establish a permanent Edge service outage, a confirmed IP block, a Hindi-only defect or a definitive local-code root cause.

#### Earlier mitigation work — 4 November

The following resilience changes were recorded as implemented:

- Serialize Edge synthesis requests per backend process with an async lock to avoid overlapping local synthesis calls as a possible contributor.
- Normalize speech text and remove emoji/control/symbol-only fragments while preserving Devanagari letters and combining marks.
- Merge very short partial streamed sentences until enough speakable text is available; still synthesize a complete short reply at the end.
- Add privacy-preserving diagnostics using segment character count and a SHA-256 text fingerprint rather than dumping full user text.
- Report whether audio was generated and how many TTS segments failed in stream completion metadata.
- Keep generated response text visible/persisted if audio synthesis fails.
- Add browser-native `speechSynthesis` as an attempted audio fallback when Edge returns no audio; request `hi-IN` for Devanagari text and `en-IN` otherwise; cancel fallback speech when the voice session ends.

#### Latest `voice_service.py` guard update — 5 November

The user supplied the current `backend/app/services/voice_service.py` (approximately 1,781 lines in extracted content). A complete replacement based on that file was prepared and copied by the user.

The replacement added Unicode-aware `_has_speakable_content(text)` using `character.isalnum()` and guards:

- Before `split_text_for_speech()` in `synthesize_and_emit()`.
- Before queueing extracted `ready_text`.
- Before queueing the final `speech_buffer`.

Purpose: punctuation-only or otherwise non-speakable fragments should not be passed to TTS. Existing Groq streaming/bounded queue, memory context/extraction, retry handling, safety response path, progressive audio events and response/audio limits were preserved according to the supplied file and replacement description.

This is an input-sanitization guard, not a fix for an upstream/no-audio Edge TTS failure. The subsequent live log still showed `NoAudioReceived` on an 11-character segment.

#### Retry and fallback behavior

The current log shows four total attempts in the retry policy, with delays of 1, 2 and 4 seconds between retries. The latest visible logs include attempts 1/4, 2/4 and 3/4 followed by the terminal message that the retry policy was exhausted. The failure was logged with an 11-character segment and a privacy-safe SHA-256 prefix.

When TTS fails, the service preserves the text response. The browser speech synthesis fallback was implemented in the frontend code according to the earlier log, but successful audible Hindi browser fallback in the live browser has **not** yet been confirmed.

#### Prior implementation record for voice and avatar files

| File                                                     | Recorded change                                                                                                                   | Purpose / current evidence                                                |
| -------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------- |
| `backend/app/services/text_to_speech.py`                 | Unicode speech-text preparation; Devanagari preservation; removal of emoji/control/non-speakable text; Edge request serialization | Implemented in prior change record; upstream no-audio still observed      |
| `backend/app/services/voice_service.py`                  | Short partial text handling; retry/logging; audio availability/failure completion metadata; speakable-content guards              | Updated; targeted and full tests passed; live TTS still fails             |
| `backend/tests/test_text_to_speech.py`                   | Tests for Devanagari preservation and emoji-only rejection                                                                        | Updated; included in targeted test run                                    |
| `backend/tests/test_voice_stream.py`                     | Audio-status assertions and reply completion when all TTS attempts fail                                                           | Updated; included in targeted test run                                    |
| `backend/app/api/v1/voice_live.py`                       | WebSocket live protocol refactored to `stream_voice_turn()`                                                                       | Updated; targeted and full suite passed                                   |
| `backend/tests/test_voice_live.py`                       | Async generator mock and WebSocket protocol tests                                                                                 | Updated; focused test checkpoint passed                                   |
| `frontend/src/lib/api.ts`                                | Voice completion type plus ticket-authenticated WebSocket transport and `audio_started` sequencing                                | Updated; typecheck passed                                                 |
| `frontend/src/features/companion/CompanionDashboard.tsx` | Final text display, browser speech fallback, speech cancellation, audio/session lifecycle                                         | Updated in earlier work; complete live acceptance pending                 |
| `frontend/src/lib/live2d/Live2DCanvas.tsx`               | Speaking-state-gated mouth animation; analyser-driven Edge lip sync; subtle fallback animation                                    | Updated in earlier work; live visual acceptance pending                   |
| `frontend/src/styles/global.css`                         | Portrait face-focused crop/zoom, speaking treatment and response text styling                                                     | Updated in earlier work; visual acceptance pending                        |
| `CHANGELOG.md`                                           | Sections documenting voice resilience, avatar presentation and tests                                                              | Version 1.2 source supplied; this document supersedes it with Version 1.3 |

### 3.14 Live2D presentation and lip-sync work

Earlier change notes record:

- The Live2D portrait frame was cropped/centered around the face.
- Mouth movement is gated by the companion's actual speaking state.
- The mouth closes smoothly when playback ends.
- Edge-generated audio drives mouth opening using a playback analyser.
- Browser-speech fallback uses subtle synthetic mouth movement while browser speech is active because browser `SpeechSynthesis` does not expose the same audio analyser path.
- Idle, listening and thinking states should keep the portrait still.

These are implementation records. They do not prove final visual quality or correct timing in every browser; repeat live acceptance.

---

## 4. API and runtime endpoint inventory

This table records endpoints that have appeared in the project history. Inspect the current router before assuming every endpoint/path remains unchanged.

| Method / transport | Endpoint                          | Purpose                                                | Evidence / status                                                      |
| ------------------ | --------------------------------- | ------------------------------------------------------ | ---------------------------------------------------------------------- |
| GET                | `/health`                         | Basic health                                           | Implemented historically                                               |
| GET                | `/api/v1/health`                  | Versioned API health                                   | Previously returned `status: ok`, `api_version: v1`                    |
| GET                | `/api/v1/health/db`               | Database health                                        | Implemented historically                                               |
| POST               | `/api/v1/auth/register`           | Register                                               | Earlier HTTP 201 observed                                              |
| POST               | `/api/v1/auth/login`              | Login                                                  | Latest live HTTP 200 observed on 5 Nov                                 |
| GET                | `/api/v1/auth/me`                 | Authenticated identity                                 | Implemented historically                                               |
| GET                | `/api/v1/profile/me`              | Current user profile                                   | Implemented historically; earlier manual checks passed                 |
| PATCH              | `/api/v1/profile/me`              | Update profile                                         | Earlier HTTP 200 observed                                              |
| GET                | `/api/v1/companion/me`            | Retrieve/create companion                              | Implemented historically                                               |
| PATCH              | `/api/v1/companion/me`            | Update companion                                       | Earlier HTTP 200 observed                                              |
| POST               | `/api/v1/conversations`           | Create conversation                                    | Latest live HTTP 201 observed; two POSTs in one run need investigation |
| POST               | `/api/v1/voice/session-ticket`    | Create short-lived one-use voice ticket                | Latest live HTTP 200 observed                                          |
| WebSocket          | `/api/v1/voice/live`              | Ticket-authenticated live voice session                | Accepted in latest live log; complete successful turn not verified     |
| POST               | `/api/v1/voice/{conversation_id}` | Earlier HTTP upload voice route                        | Implemented historically; verify current router if needed              |
| POST               | `/api/v1/voice/{id}/stream`       | Earlier stream path referenced in diagnostic changelog | Historical reference; verify current router before use                 |

---

## 5. Testing and verification ledger

### 5.1 Backend test history

| Date / checkpoint       | Command or test group                                                                      | Result                              | Interpretation                                                        |
| ----------------------- | ------------------------------------------------------------------------------------------ | ----------------------------------- | --------------------------------------------------------------------- |
| Earlier foundation      | Health tests                                                                               | 2 passed                            | Historical health regression checkpoint                               |
| 2 Nov 2026              | Focused upload tests                                                                       | 4 passed                            | Upload boundary/middleware focused tests passed after ASGI replay fix |
| 2 Nov 2026              | Full backend suite                                                                         | 15 passed                           | Historical full-suite checkpoint; later superseded by larger suite    |
| 4 Nov 2026              | Voice/TTS resilience suite                                                                 | 7 passed (recorded in supplied log) | Targeted voice stream and text-to-speech tests passed                 |
| 4 Nov 2026              | Full backend suite after resilience work                                                   | 22 passed                           | Historical full-suite checkpoint                                      |
| 5 Nov 2026              | Focused `test_voice_live.py` after streaming refactor                                      | 10 passed, 1 warning                | WebSocket tests passed at the focused checkpoint                      |
| 5 Nov 2026              | Focused `test_voice_stream.py` and `test_text_to_speech.py` after latest guard replacement | 7 passed                            | Targeted voice/TTS tests passed                                       |
| 5 Nov 2026              | `python -m compileall backend\app\services\voice_service.py`                               | Passed                              | Python syntax compilation passed for the updated service              |
| **5 Nov 2026 — latest** | `python -m pytest -q`                                                                      | **28 passed, 2 warnings in 26.46s** | Latest complete backend regression result                             |

Latest full-suite warnings:

1. `StarletteDeprecationWarning`: `httpx` with `starlette.testclient` is deprecated; warning recommends `httpx2`.
2. `StarletteDeprecationWarning`: `HTTP_413_REQUEST_ENTITY_TOO_LARGE` is deprecated; use `HTTP_413_CONTENT_TOO_LARGE`.

Both are non-failing deprecation warnings. They are maintenance tasks, not the live TTS root cause.

### 5.2 Frontend verification history

| Check                        | Result                         | Boundary                                                 |
| ---------------------------- | ------------------------------ | -------------------------------------------------------- |
| React Router installation    | Confirmed                      | Dependency install, not full flow acceptance             |
| Vite environment typing      | Fixed with `vite-env.d.ts`     | Type issue resolved                                      |
| Centralized API client       | Implemented                    | Browser E2E still required                               |
| Auth context and auth pages  | Implemented in project history | Browser flow should be revalidated                       |
| `npm run build` on 2 Nov     | Passed                         | Production bundle generated; not deployment verification |
| `npm run typecheck` on 5 Nov | Passed with no diagnostics     | Type correctness only; not live WebSocket acceptance     |

### 5.3 Manual/runtime checks

| Date    | Check                       | Result                                                       |
| ------- | --------------------------- | ------------------------------------------------------------ |
| Earlier | Registration                | HTTP 201 observed                                            |
| Earlier | Login                       | Successful; latest 5 Nov HTTP 200                            |
| Earlier | Profile/companion API       | Earlier manual checks reported successful                    |
| Earlier | Voice ticket route ordering | Fixed; static route registered before dynamic route          |
| Earlier | Ticket single-use behavior  | Manual reuse check succeeded; second use rejected            |
| 5 Nov   | Supabase startup            | `Supabase adapter initialized.`                              |
| 5 Nov   | Conversation creation       | HTTP 201; two separate calls and IDs observed                |
| 5 Nov   | Voice session ticket        | HTTP 200                                                     |
| 5 Nov   | WebSocket connection        | `[accepted]`, `connection open`                              |
| 5 Nov   | Live Edge TTS               | Failed repeatedly with `NoAudioReceived` on Swara            |
| 5 Nov   | Live Hindi speech playback  | Not verified as successful; current blocking failure remains |

---

## 6. Latest live failure record — 5 November 2026

### 6.1 Runtime sequence that succeeded

Latest backend output began:

```text
Supabase adapter initialized.
INFO: Application startup complete.
```

Authentication and conversation endpoints then succeeded:

```text
POST /api/v1/auth/login HTTP/1.1 200 OK
POST /api/v1/conversations HTTP/1.1 201 Created
POST /api/v1/conversations HTTP/1.1 201 Created
POST /api/v1/voice/session-ticket HTTP/1.1 200 OK
WebSocket /api/v1/voice/live [accepted]
INFO: connection open
```

Two different conversation IDs were printed. This is a separate unresolved frontend lifecycle/initialization observation; do not claim it caused the TTS problem.

### 6.2 Latest Edge TTS failure

The live session then logged repeated failures for the configured primary voice:

```text
TTS voice failed. Voice=hi-IN-SwaraNeural,
Error=No audio was received. Please verify that your parameters are correct.

edge_tts.exceptions.NoAudioReceived:
No audio was received. Please verify that your parameters are correct.
```

The retry log identified one segment of **11 characters** and showed retry attempts with 1, 2 and 4 second delays, followed by:

```text
Mizu TTS segment failed after retry policy; preserving text response.
segment=1 characters=11
```

The traceback path was:

```text
backend/app/services/voice_service.py
  synthesize_and_emit()
    -> generate_speech_with_retry()
      -> backend/app/services/text_to_speech.py: generate_speech()
        -> generate_edge_speech()
          -> _synthesize_with_voice()
            -> async for chunk in communicator.stream()
              -> edge_tts.exceptions.NoAudioReceived
```

The terminal wrapper error was:

```text
RuntimeError: All eligible TTS voices failed. hi-IN-SwaraNeural: NoAudioReceived...
```

The production error listed only Swara as an eligible voice. **Do not assume Madhur is configured as a production fallback.** Inspect the current `text_to_speech.py` voice selection/configuration to understand why only Swara appears.

### 6.3 What the latest log proves — and what it does not

Confirmed:

- Supabase adapter initialization succeeded.
- Authentication succeeded in the live app.
- Conversation creation API succeeded (twice).
- Session-ticket endpoint succeeded.
- WebSocket was accepted and opened.
- Edge TTS streaming failed before audio was received.
- The TTS retry policy was exhausted.
- The service logged that it preserves the text response after TTS failure.

Not proven:

- That Whisper transcribed the latest microphone audio correctly.
- That Groq generated the specific live reply successfully in this exact request (the shown excerpt starts at TTS failure).
- That the browser-native `speechSynthesis` fallback actually played Hindi audio.
- That `turn_complete` always arrives after every TTS failure.
- That the frontend returns to listening state after every failed or partially failed turn.
- That Edge TTS itself, the network route, the voice parameters, local cancellation/concurrency or IP/service restrictions are the exact root cause.
- That a different Edge voice will reliably solve the issue.

---

## 7. Historical delivery risks recorded 5 November 2026 — superseded by later evidence where noted

The project is not stuck at the FastAPI scaffold or basic authentication level. It is in the last-mile integration and reliability stage. The current delay comes from the difference between components passing isolated tests and the complete product succeeding in a live browser session.

### 7.1 Critical blocker — Edge TTS returns no audio

- `hi-IN-SwaraNeural` repeatedly fails with `NoAudioReceived` in live sessions.
- Four attempts under the current retry policy did not recover the latest 11-character segment.
- Earlier isolated tests showed mixed success and failure across Swara, Madhur and Aria, so the root cause is not yet known.
- The punctuation-only guard does not fix this current case because the failing segment is reported as 11 characters.
- The text fallback is intended to preserve the reply, but audible Hindi fallback and full UI recovery still need live verification.

**Impact:** This prevents acceptance of the key voice-first user experience. Do not mark Mizu's Hindi voice experience complete while this persists.

### 7.2 Root cause is still unconfirmed

Potential areas to discriminate through controlled tests include:

- Edge TTS upstream availability or request rejection.
- Network path, proxy, VPN, firewall or IP/service restrictions.
- `edge-tts` client/library compatibility and WebSocket handshake/session behavior.
- Exact voice/rate/pitch/text request parameters.
- Mizu wrapper behavior, cancellation or timing.
- Concurrent requests from the same process or duplicate frontend turn creation.

These are **investigation hypotheses**, not established root causes. Repeatedly increasing retry counts or switching voice providers without evidence is not a permanent solution.

### 7.3 Live end-to-end acceptance is incomplete

Even though 28 backend tests pass, they do not prove that the physical microphone, browser recording, WebSocket upload, Whisper transcription, Groq response, Edge/browser speech playback and UI state transitions work as one chain.

### 7.4 Conversation creation occurs twice in the latest log

Two `POST /api/v1/conversations` calls and two new IDs were observed in one run. Possible causes include repeated component initialization or an effect being run more than once, but no cause has been confirmed. It may create duplicate conversation records or be intentional. Inspect before changing.

### 7.5 Host SSO and Eternia integration are incomplete

- Current tested access uses Mizu's own Bearer JWT.
- Eternia is supposed to remain the source of truth for identity and roles.
- The Eternia repository is unavailable in this workstream, preventing complete validation of host-side auth, iframe/embedding behavior and identity exchange.
- This is an integration dependency, not a failure in the current local login route.

### 7.6 Voice session lifetime and product behavior need alignment

The inspected dashboard snapshot includes `INACTIVITY_TIMEOUT_MS = 10000` (10 seconds). Earlier product direction preferred keeping the voice session active until the user closes it. Confirm the desired behavior and remove/adjust the timeout only after inspecting the current complete lifecycle. Do not silently alter it while debugging TTS.

### 7.7 Language preference and profile data are not fully settled

- The latest transcript appears to influence language behavior in the current workstream.
- No completed persistent user language-preference flow has been verified.
- No display-name/profile-field mapping should be added until the actual current profile schema is inspected.
- Noisy ASR output could affect language selection; this is a risk to test, not a confirmed cause of Edge no-audio.

### 7.8 Broader features remain outside the verified MVP core

Memory lifecycle, acoustic emotion recognition, proactive behavior, deep Eternia page awareness, final avatar animation/lip sync acceptance, production deployment, monitoring, privacy/accessibility and multi-user security acceptance are not all verified complete. Scope must be prioritized rather than expanded during the voice blocker investigation.

### 7.9 Deadline risk

The project history states that delivery has a hard deadline, but the exact committed deadline date is not present in the records available for this log. Therefore this log marks delivery as **at risk**, rather than inventing a due date or completion percentage.

The main schedule risk is the unresolved live voice pipeline plus the separate Eternia SSO/embedding dependency. Scope expansion into nonessential features before these are closed increases the risk further.

---

## 8. Historical controlled diagnostic plan from 5 November 2026 — superseded

**Do not edit code before running and reviewing this diagnostic.** It tests `edge_tts` directly outside FastAPI/Mizu, and compares two Swara attempts, two Madhur attempts and one English Aria control attempt.

Run in a new PowerShell terminal:

```powershell
cd C:\Users\sahil\Desktop\voicesense-ai\backend
.\.venv\Scripts\Activate.ps1
```

Then execute:

```powershell
@'
import asyncio
import time
from importlib.metadata import version

import edge_tts

TEXT_HINDI = (
    "\u0928\u092e\u0938\u094d\u0924\u0947, "
    "\u092e\u0948\u0902 \u0938\u093e\u0930\u093e "
    "\u0939\u0942\u0901\u0964 "
    "\u0906\u091c \u092e\u0948\u0902 "
    "\u0906\u092a\u0915\u0940 \u0915\u0948\u0938\u0947 "
    "\u092e\u0926\u0926 \u0915\u0930 "
    "\u0938\u0915\u0924\u0940 \u0939\u0942\u0901?"
)

TEXT_ENGLISH = "Hello, I am Mizu. How can I help you today?"

TESTS = [
    ("Swara - primary 1", "hi-IN-SwaraNeural", TEXT_HINDI),
    ("Swara - primary 2", "hi-IN-SwaraNeural", TEXT_HINDI),
    ("Madhur - fallback 1", "hi-IN-MadhurNeural", TEXT_HINDI),
    ("Madhur - fallback 2", "hi-IN-MadhurNeural", TEXT_HINDI),
    ("Aria - English control", "en-US-AriaNeural", TEXT_ENGLISH),
]

async def test_voice(label, voice, text):
    start = time.perf_counter()
    audio_bytes = 0
    try:
        communicator = edge_tts.Communicate(text, voice)
        async for chunk in communicator.stream():
            if chunk["type"] == "audio":
                audio_bytes += len(chunk["data"])
        elapsed = time.perf_counter() - start
        if audio_bytes:
            print(f"PASS | {label} | {audio_bytes} bytes | {elapsed:.2f}s")
        else:
            print(f"FAIL | {label} | Empty audio | {elapsed:.2f}s")
    except Exception as exc:
        elapsed = time.perf_counter() - start
        print(
            f"FAIL | {label} | {type(exc).__name__}: {exc} | {elapsed:.2f}s"
        )

async def main():
    print("Edge TTS version:", version("edge-tts"))
    print("=" * 65)
    for label, voice, text in TESTS:
        await test_voice(label, voice, text)
        await asyncio.sleep(2)
    print("=" * 65)
    print("Diagnostic completed.")

asyncio.run(main())
'@ | python -
```

### Interpret the results

| Result                                       | Next investigation direction                                                                                                                                                          |
| -------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Swara fails but Madhur succeeds consistently | Inspect voice configuration and consider a controlled secondary-voice fallback while retaining Swara as primary                                                                       |
| Both Hindi voices fail, Aria succeeds        | Investigate Hindi voice service behavior/availability and request parameters; do not assume the text itself is the cause                                                              |
| All voices fail                              | Investigate Edge endpoint/network/proxy/IP/service restrictions and package compatibility                                                                                             |
| All direct tests succeed                     | Compare direct `edge_tts.Communicate` with Mizu's `generate_edge_speech()` using identical text, voice and rate/pitch/volume; inspect wrapper, cancellation and concurrency behavior |

A second Edge voice is still the same upstream provider, not an independent provider-level fallback. Consider a local independent TTS option only after test evidence and a discussion of language quality, runtime dependencies, latency and packaging.

---

## 9. Historical MVP acceptance checklist from 5 November 2026 — consult Section 13 for current state

### Priority 0 — Stabilize one complete voice turn

- [ ] Run the direct Edge diagnostic from Section 8 and record the complete output.
- [ ] Inspect current `backend/app/services/text_to_speech.py`; identify why the failed production request lists only Swara as eligible.
- [ ] Compare direct library behavior with the Mizu wrapper under identical settings.
- [ ] Confirm whether browser `speechSynthesis` fallback speaks Hindi audibly on the actual test machine/browser.
- [ ] Verify browser receives and displays the generated response text when Edge fails.
- [ ] Verify the client receives the terminal `turn_complete` event after success and failure.
- [ ] Verify busy/processing state is cleared and the session returns to listening after success and failure.
- [ ] Complete repeated Hindi live mic-to-transcript-to-reply-to-audio tests.
- [ ] Complete at least one English control flow.

### Priority 1 — Remove remaining local integration surprises

- [ ] Investigate the two conversation creation calls and confirm expected/duplicate behavior.
- [ ] Validate ticket issuance, one-use consumption, expiry and conversation ownership using fresh tickets.
- [ ] Check whether inactivity timeout should remain; align it with the product requirement.
- [ ] Confirm recording stop, upload cancellation, WebSocket close and microphone cleanup behavior.
- [ ] Review language selection and preference persistence against the actual user profile schema.
- [ ] Re-run frontend typecheck and production build after any frontend edit.
- [ ] Re-run full backend suite after any backend edit.

### Priority 2 — Host website integration

- [ ] Obtain/access the Eternia integration repository or a documented host integration contract.
- [ ] Complete SSO or secure host-token exchange so Eternia remains the identity source of truth.
- [ ] Validate access control for authenticated and unauthenticated users.
- [ ] Complete iframe/embedded module messaging, origin restrictions and logout/session-expiry behavior.
- [ ] Verify host-to-Mizu user context and permitted feature/progress context.

### Priority 3 — Production and broader scope

- [ ] Define production deployment configuration and secrets management.
- [ ] Add operational logging/monitoring and provider failure visibility.
- [ ] Review request-size limits, buffering and concurrent upload memory usage.
- [ ] Complete privacy, retention, consent, multi-user isolation and security checks.
- [ ] Define memory lifecycle controls: review, edit/correct, disable, revoke consent and delete.
- [ ] Treat voice emotion recognition as unverified until implemented, consented to and evaluated.
- [ ] Complete avatar/lip-sync acceptance and accessibility review.
- [ ] Add reminders, proactive behavior and deeper Eternia awareness only if confirmed in MVP scope.

---

## 10. Historical status snapshot — 5 November 2026

This table records the state at that date only. Its Edge TTS blocker and test counts are superseded by the 2 December update in Section 13.

| Area                             | Status                            | Evidence / caveat                                                                  |
| -------------------------------- | --------------------------------- | ---------------------------------------------------------------------------------- |
| FastAPI backend foundation       | Implemented                       | Backend starts; latest regression suite passes                                     |
| Supabase adapter                 | Working at startup                | Latest log: `Supabase adapter initialized.`                                        |
| Repository abstraction           | Implemented                       | Supabase integration checks reported successful                                    |
| Authentication                   | Working in latest local run       | Login HTTP 200                                                                     |
| Profile APIs                     | Implemented historically          | Revalidate current schema and complete browser flow                                |
| Companion APIs                   | Implemented historically          | Revalidate current browser flow                                                    |
| Conversation API                 | Working                           | HTTP 201; duplicate creation observation unresolved                                |
| Voice session ticket             | Working in latest local run       | HTTP 200; single-use ticket design tested previously                               |
| WebSocket connection             | Opens                             | Accepted in latest log; successful full turn not yet proven                        |
| WebSocket streaming path         | Implemented and regression-tested | 10 focused tests and 28 full-suite tests reported; real browser E2E pending        |
| Groq response generation         | Isolated tests successful         | Earlier live connection error remains unexplained                                  |
| Whisper transcription            | Integrated                        | Latest end-to-end transcription not confirmed in supplied log                      |
| Edge TTS primary voice           | Critical blocker                  | `hi-IN-SwaraNeural` returns `NoAudioReceived` live                                 |
| Browser speech fallback          | Implemented in code history       | Audible Hindi fallback not yet verified live                                       |
| Text response preservation       | Implemented in service/UI         | Latest log says text is preserved after TTS failure; verify actual browser display |
| Live2D speaking animation        | Updated                           | Live visual acceptance pending                                                     |
| Frontend typecheck               | Passed                            | No diagnostics in reported 5 Nov run                                               |
| Frontend production build        | Passed historically               | 2 Nov build; rerun after later frontend changes if needed                          |
| Full backend regression          | <strong>28 passed</strong>        | Latest 5 Nov run: 28 passed, 2 deprecation warnings, 26.46s                        |
| Eternia SSO                      | Incomplete                        | Host repository/integration contract unavailable here                              |
| Eternia embedding                | Incomplete                        | Host-side validation pending                                                       |
| Production deployment/monitoring | Pending                           | No verified production deployment record                                           |
| MVP live acceptance              | Not complete                      | Live Hindi speech fails; full browser turn not verified                            |

**Do not assign a high completion percentage based on the backend test count.** The core blocker affects the defining voice experience, and host SSO/embedding is still pending. No exact deadline date was provided in the available record; delivery should be treated as at risk until live voice and host integration gates are closed.

---

## 11. Development and handoff rules

1. Implement one file or one logical change at a time.
2. Inspect the current code before proposing a replacement.
3. Preserve working functionality and avoid broad refactoring.
4. Provide full replacement files only when requested or when a full-file replacement is the safest option.
5. Give exact PowerShell commands for Windows.
6. Wait for the user's output before moving to the next step.
7. Keep separate records for implementation, automated test results and live/manual verification.
8. Never expose access tokens, voice tickets, API keys, database URLs or other secrets.
9. Maintain strict authenticated-user and conversation ownership checks.
10. Keep the active provider architecture frozen unless an evidence-based change is explicitly approved.
11. Keep the changelog append-only; do not delete earlier evidence or rewrite an old result as if it occurred later.
12. When new evidence supersedes an earlier status, add a dated correction/addendum and clearly mark the old information as historical.
13. Do not claim a permanent fix from a single successful test. Repeat live tests under normal usage conditions.
14. Keep the deadline and scope in view; prioritize one reliable MVP flow over optional features.

---

## 12. Version history and update record

| Version | Date                              | Summary                                                                                                                                                                                                                                                                                                                                                                                                                       |
| ------- | --------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1.1     | 2 Nov 2026 (historical)           | Backend foundation, authentication/profile/companion APIs, initial voice/upload implementation, middleware fix, early tests and frontend work                                                                                                                                                                                                                                                                                 |
| 1.2     | 4 Nov 2026 (source file supplied) | Added live Groq/Edge TTS investigation, retry observations and first voice-stream resilience/Live2D changes; documented 22-pass full suite from that checkpoint                                                                                                                                                                                                                                                               |
| **1.3** | **5 Nov 2026**                    | Corrected current database provider to Supabase based on latest runtime; added repository abstraction and Supabase history; documented streaming WebSocket refactor, frontend audio-start acknowledgement, latest `voice_service.py` speakable-content guard, current 28-pass backend suite, latest live Edge TTS failure, duplicate conversation creation observation, blockers, deadline risk, and next isolated diagnostic |
| **1.4** | **2 Dec 2026**                    | Recorded cumulative four-hour daily voice quota, WAV validation, locale-locked Hindi/English TTS, explicit language preference, direct MP3 WebSocket output, selective Eternia product context, and current automated checks. |
| **1.5** | **2 Dec 2026**                    | Reconciled the current repository against the broader master implementation tasks; corrected the stale November blocker/checklist status and documented completed, partial, and pending work in Section 13. |
| **1.6** | **2 Dec 2026**                    | Completed and tested Tasks 2–4: acoustic delivery cues, user-scoped 60-second voice-context caching, and memory duplicate normalization plus safe dry-run/apply archive tooling. Updated the suite count to 119 and listed remaining work. |
| **1.7** | **2 Dec 2026**                    | Added strict HTTP(S) parent-origin validation, tighter context schema sanitization, and the `SAARA_WIDGET_STATE` compact/expanded notification. Host-side auth exchange remains blocked on the Eternia token contract. |
| **1.8** | **2 Dec 2026**                    | Added process-local rate limits, explicit CORS origin validation, production-only required-secret/provider checks, and bounded WebSocket control frames; verified with 130 backend tests and a frontend build. Distributed rate limiting and deployment acceptance remain pending. |

### Version 1.3 correction notes

- Older MongoDB Atlas/database-collection descriptions are retained as historical design information, not current runtime truth.
- The 22-pass suite in the supplied Version 1.2 record is historical. The latest full backend suite on 5 November is **28 passed, 2 warnings in 26.46s**.
- Earlier successful isolated Edge TTS runs do not negate the latest live `NoAudioReceived` failure.
- The latest live failure is not confirmed to be Hindi-text-specific; the exact root cause remains open.
- The browser speech fallback and text persistence are implemented according to prior change records but still require real browser acceptance.

---

## 13. Current repository audit and pending work — 2 December 2026

This section supersedes the 5 November “current blocker,” diagnostic plan, and acceptance checklist where later implementation or verification is recorded. Older dated runtime observations remain historical; they are not claims about the current provider state.

### Current implementation status

| Master task / area | Repository status | Verified evidence and remaining gap |
| --- | --- | --- |
| **Task 1 — Daily voice quota** | Implemented and regression-tested | UTC per-user four-hour usage is tracked across voice sessions; HTTP voice routes, ticket issuance, and live WebSocket checks enforce the cap. Dashboard consumes backend status without a visible countdown. Daily usage boundary and cross-session cases are covered by `test_daily_voice_usage.py`. Deployment still requires confirming migration `0005_daily_voice_usage.sql` has been applied in the target Supabase environment; browser quota-exhaustion acceptance is pending. |
| **Language/TTS safeguards** | Implemented and regression-tested | Explicit English/Hindi/Hinglish preference is resolved from current/history user messages, passed to Groq and TTS, and TTS voices are locale-locked. Live WebSocket audio uses MP3 while REST defaults to WAV. The previous 5 November `NoAudioReceived` report is historical; the current local logs show the session ticket and WebSocket opening, but do not prove a complete audible browser turn. |
| **Task 2 — Acoustic delivery cues** | Implemented and regression-tested | Vectorized analysis extracts RMS dynamics, F0 spread, voiced-frame ratio, and spectral brightness after in-process PyAV decoding, capped to the first two seconds. Short/clipped/silent/undecodable samples are skipped; cues are fused with text-derived modes in Groq guidance and allowlisted in WebSocket metadata. Dedicated tests cover cue extraction, safety/playful prompt behavior, and metadata sanitization. A synthetic 1-second WebM run measured 8.29 ms median / 28.15 ms p95 / 59.58 ms maximum over 20 runs; real-device performance and complete live-turn acceptance remain unverified. |
| **Task 3 — Context caching** | Implemented and regression-tested | A thread-safe, 60-second cache is keyed by user ID and context kind. Memory/identity lookups are cached, cache invalidation is wired to consent and profile/memory changes, and tests cover expiry, user isolation, retrieval reuse, and invalidation. |
| **Task 4 — Memory hygiene** | Implemented and regression-tested | Memory duplicate checks normalize Unicode, case, punctuation, and whitespace for stored records and same-turn extraction candidates. `backend/scripts/deduplicate_memories.py` defaults to read-only reporting; `--apply` archives duplicates as inactive/superseded, preserves the rows, and guards writes by user, active state, ID, and expected content. Tests cover canonical selection (approved first, otherwise oldest), user isolation, CLI default, archive behavior, and duplicate proposals. Back up the target database and inspect the dry-run before applying. |
| **Task 5 — Eternia integration** | Partially implemented; host auth blocked | Inbound page context is accepted only from `window.parent` at the configured HTTP(S) origin; schema fields are bounded/sanitized. Mizu emits `SAARA_WIDGET_STATE` with compact state and measured width/height. Current auth remains Mizu-issued JWT login, with no host-token exchange or refresh. The requested secure SSO/refresh flow cannot be implemented or verified without the host issuer/audience, verification/JWKS contract, event schema, and Eternia repository. |
| **Task 6 — Production readiness** | Partially implemented and regression-tested | CORS rejects wildcards/non-origin URLs; production settings require a 32-character JWT secret, Groq key, selected database credentials, and HTTPS origins. HTTP upload bodies, live binary audio, chunk count, and JSON control frames are bounded. A bounded process-local IP limiter applies configurable defaults of 120 general, 10 login/register, and 20 voice requests per minute. This limiter is not shared across workers/instances; a shared store or trusted gateway policy is still required for multi-worker production. Deployment, monitoring, trusted-proxy configuration, and security/load acceptance remain unverified. |
| **Live UX / performance** | Not fully accepted | User-provided logs confirm `/voice/daily-usage` and `/voice/session-ticket` returned HTTP 200 and the WebSocket was accepted. This does not verify transcription, generated response, MP3 playback, TTS fallback, UI recovery, or quota exhaustion in a real browser. The measured ~5-second Groq time-to-first-token also means the requested 2–3-second complete response target is not established. |
| **Avatar and accessibility** | Partially verified | Live2D and speaking-state presentation code exist, but visual acceptance, assistive-technology review, reduced-motion behavior across the product, and device/browser coverage remain to be completed. |

### Latest automated and runtime evidence

- Backend: `python -m pytest tests -q` — **130 passed** on 2 December 2026; two dependency deprecation warnings were reported.
- Frontend: `npm run build` — passed; the existing Vite `__dirname` configuration warning remains.
- Python: Ruff `I`/`F` checks on changed Python files passed.
- User-supplied local runtime logs showed daily-usage and session-ticket HTTP 200 responses and an accepted live WebSocket; no completed audio turn was included.
- Synthetic Hindi Edge MP3 generation was about **1.2 seconds**; a separate Groq GPT-OSS probe took about **5.0 seconds** to first token. These are component timings, not end-to-end browser latency.

### Pending work, in recommended order

1. **Complete live voice acceptance:** Exercise Hindi, Hinglish, and English from browser microphone through transcription, response, progressive audio, text fallback, terminal event, and return-to-listening state. Record first-text/first-audio and total-turn timing.
2. **Verify quota in target environment:** Apply/confirm the Supabase daily-usage migration, then test cross-conversation accumulation, exact exhaustion, user-facing message, and subsequent denial in a browser.
3. **Complete Eternia integration:** Agree the host contract; implement secure token exchange/refresh and logout/session expiry; have the host consume `SAARA_WIDGET_STATE`; and validate origin/schema handling in the actual host.
4. **Production hardening:** Replace or complement process-local rate limits with a shared store/trusted gateway policy for multi-worker deployment; validate trusted-proxy client IP behavior; define deployment and monitoring; perform payload/concurrency, privacy/retention, multi-user isolation, and security/load acceptance.
5. **Close user-experience gates:** Verify avatar/lip sync and accessibility on supported browsers/devices. Treat reminders, proactive behavior, internet search, and broader emotion recognition as out of scope until the user confirms priorities.

**End of Master Project Change Log — Version 1.8 (2 December 2026).**

This file is the current cumulative handoff and change log. Use Section 13 as the current status; dated earlier sections remain historical evidence.
