# Mizu — Eternia Voice Integration

Mizu is Eternia's multilingual, voice-first AI companion. This repository contains its React/TypeScript experience, FastAPI service, live WebSocket voice pipeline, authentication, and MongoDB/Supabase persistence. The browser UI can run standalone during development or be embedded in the Eternia website.

This README describes the implementation currently in this repository. In particular, Eternia's existing login token is **not automatically trusted** by Mizu: host SSO/token exchange must be agreed and implemented before production integration. See [Authentication and host SSO](#authentication-and-host-sso).

## What Mizu does

- Captures browser microphone audio and transcribes it with Groq Whisper (`whisper-large-v3-turbo`).
- Streams a concise response from Groq using `qwen/qwen3.8-27b` by default, with `reasoning_effort="none"` for Qwen 3 models.
- Detects English (`en`), natural Roman-script Hinglish (`hinglish`), or Devanagari Hindi (`hi`) from each current text or voice turn. Only brief ambiguous fillers retain the prior response language; clear English/Hinglish/Hindi shifts are automatic. Hindi/Hinglish replies use feminine first-person forms for Mizu.
- Limits answers to the user's personal/social life and routines, mental wellbeing and coping, or Eternia features and progress. Other requests receive a brief active-language redirect; the assistant does not diagnose or prescribe, and crisis disclosures receive safe support.
- Synthesizes speech with the configured Cartesia model and language-specific voice IDs. The optional Edge TTS fallback is disabled unless explicitly enabled.
- Sends transcript, independently playable MP3 speech chunks, response metadata, quota state, and errors over a live WebSocket.
- Persists conversations, messages, account data, memory consent, approved memories, and daily voice usage through the repository/database adapter.
- Schedules consent-checked, selective memory extraction in the background. After the user enables memory, useful durable preferences, personal details, relationships and meaningful events can be saved automatically without repeated save commands or delaying the voice response. The minimal voice UI has no memory settings button.
- Enforces a four-hour daily voice quota per user and protects browser API/WebSocket access with explicit origin allowlists and short-lived, single-use tickets.
- Supports Eternia iframe page context and compact/expanded widget-state messaging.

## Architecture and request flow

```text
Eternia page / Mizu React UI
  ├─ existing authenticated Bearer JWT -> POST /api/v1/voice/session-ticket
  ├─ single-use ticket -> WSS /api/v1/voice/live
  ├─ MediaRecorder audio -> Whisper transcription -> Qwen streamed text
  ├─ bounded text/TTS queue -> Cartesia MP3 chunks -> browser playback
  └─ persisted conversation, quota session, and consented background memory
```

The application reuses asynchronous Groq and Cartesia clients and starts speech synthesis while response text is still streaming. Voice response text is capped at 112 completion tokens; a short clause or a word-bounded segment (at least five words / 28 characters) can flush into TTS before generation finishes. History and memory context are bounded in code to reduce input-token use, and request-size plus stage timings are logged without logging prompt contents. A Groq `429` is logged and surfaced without an automatic retry; only selected transient connection/timeout/5xx failures receive a bounded retry. Daily quota and conversation state are stored in the selected database provider.

The repository supports MongoDB and Supabase. Supabase deployments must apply the SQL migrations in `backend/migrations/` in order, including the voice-ticket and daily-usage migrations. The current implementation does not provide a host-specific Eternia SSO adapter or distributed rate limiter.

## Main Eternia website integration

### 1. Decide and implement identity integration

All protected routes use Mizu's `Authorization: Bearer <JWT>` authentication and verify the active user in the database. The repository currently issues its own JWT via `POST /api/v1/auth/login` or `POST /api/v1/auth/register`; it does not validate Eternia's token issuer, audience, or signing keys.

For production, Eternia and Mizu owners must choose one of these server-side approaches:

1. **Token exchange (recommended):** Eternia's trusted backend exchanges the authenticated host session for a short-lived Mizu access token mapped to the same user.
2. **Shared identity provider:** Add and test explicit issuer, audience, signature/key-rotation, expiry, and user-mapping validation in Mizu before accepting host-issued tokens.

Do not pass a Supabase service-role key, Groq/Cartesia key, or a token that Mizu has not been configured to validate into browser code. Do not let the browser supply an arbitrary user ID; the ticket is bound to the authenticated user and an owned conversation.

### 2. Create or select an owned conversation

Use the authenticated API:

- `POST /api/v1/conversations` with `{"title":"Mizu voice chat"}` to create one.
- `GET /api/v1/conversations` to list the user's conversations.
- `GET /api/v1/voice/daily-usage` to read `is_limit_reached` and `remaining_seconds`.

The conversation ID is required for ticket creation. The backend checks ownership when issuing and consuming the ticket.

### 3. Request a single-use ticket

Send the access token in the HTTP Authorization header, never in the query string:

```ts
const ticketResponse = await fetch(
  `${API_BASE_URL}/voice/session-ticket`,
  {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ conversation_id: conversationId }),
  },
);

if (ticketResponse.status === 401) {
  throw new Error("Re-authenticate with Mizu.");
}
if (ticketResponse.status === 403) {
  // The user's daily voice quota may be exhausted.
  throw new Error("Voice session is not available.");
}
if (!ticketResponse.ok) {
  throw new Error(`Ticket request failed (${ticketResponse.status}).`);
}

const { ticket } = await ticketResponse.json();
```

The ticket expires after 60 seconds, can be consumed once, and is stored server-side only as a SHA-256 hash. Do not log, persist, reuse, or put it in a WebSocket URL.

### 4. Open and authenticate the WebSocket

Use `wss://` in production. The API base URL includes `/api/v1`; append `/voice/live` to it after changing the URL scheme:

```ts
const socketUrl = new URL(API_BASE_URL);
socketUrl.protocol = socketUrl.protocol === "https:" ? "wss:" : "ws:";
socketUrl.pathname =
  `${socketUrl.pathname.replace(/\/+$/, "")}/voice/live`;

const socket = new WebSocket(socketUrl);
socket.binaryType = "arraybuffer";

socket.addEventListener("open", () => {
  socket.send(JSON.stringify({ type: "authenticate", ticket }));
});
```

Wait for `session_ready` before sending a turn. Browser `Origin` headers must exactly match an entry in backend `CORS_ORIGINS`; configure that list for the Eternia web origin. Non-browser clients without an `Origin` header are still required to present a valid single-use ticket.

### 5. Send one audio turn

Use a supported recording format and matching filename extension. The supported audio MIME types include WebM, WAV, MP3/MPEG, MP4/M4A, Ogg, FLAC, and AAC. A single upload is limited by `MAX_AUDIO_SIZE_BYTES` (15 MiB by default), 2,000 binary frames, and a 60-second upload timeout. The safest client flow is:

1. Send `{"type":"start_audio","filename":"turn.webm","content_type":"audio/webm","page_context":{...}}`.
2. Wait for the `audio_started` acknowledgement; the server validates metadata before upload.
3. Send the recording as one or more binary WebSocket frames.
4. Send `{"type":"end_audio"}`.

Example:

```ts
socket.send(JSON.stringify({
  type: "start_audio",
  filename: recording.name || "turn.webm",
  content_type: recording.type || "audio/webm",
  page_context: pageContext ?? null,
}));

await waitForMizuEvent(socket, "audio_started");
socket.send(await recording.arrayBuffer());
socket.send(JSON.stringify({ type: "end_audio" }));
```

`waitForMizuEvent` represents a client helper that resolves on the named JSON event and rejects on timeout or an `error` event. Register it before sending `start_audio` so a fast acknowledgement cannot be missed. Do not send a new turn until the previous `turn_complete`.

### 6. Handle server events and binary audio

JSON messages are text frames. MP3 speech segments are binary frames; each segment should be decoded and queued for sequential playback rather than treated as JSON.

| Server event/frame | Meaning and client action |
| --- | --- |
| `session_ready` | Ticket accepted; includes `conversation_id` and `remaining_seconds`. |
| `audio_started` | Start metadata validated; now send binary audio. |
| `processing` | Transcription/response processing started. |
| `transcript` | Recognized user text in `text`; optional `mode` and sanitized `vocal_cue`. |
| Binary MP3 frame | A playable TTS segment; queue/decode it while allowing later chunks to arrive. |
| `response` | Final `text`, `mode`, `audio_format`, `audio_available`, and `audio_failures`. |
| `turn_complete` | Turn persisted; includes remaining quota seconds. The client may now begin another turn. |
| `interrupted` | A pending response was cancelled. |
| `interrupt_acknowledged` | Interrupt received, but no cancellable turn was active. |
| `session_expired` | Daily quota ended; stop capture/playback and close the session. |
| `error` | Request/session error in `detail`; show a safe user-facing message and recover or reconnect as appropriate. |

The server persists both transcript and assistant response. It may send `response` with `audio_available: false` if TTS fails; keep the text visible and do not invent a successful audio state. The client can send `{"type":"close"}` before closing the socket.

### 7. Interrupt only intentional speech

The backend accepts an `interrupt` control event and cancels active generation/synthesis. It does not determine whether speech is intentional. The bundled dashboard gates barge-in at RMS above `0.04` for at least 600 ms, allowing up to 120 ms of low-energy pause. Host clients should use equivalent sustained-speech/VAD gating and discard short noise candidates before sending `{"type":"interrupt"}`. Do not interrupt on every microphone/VAD edge. Explicit user stop controls should still send `interrupt` immediately.

### 8. Pass trusted Eternia page context and embed the UI

When embedding the existing UI, configure `VITE_ETERNIA_ORIGIN` to the exact host origin. Mizu sends `SAARA_READY` to that origin. The host can then send:

```js
iframe.contentWindow.postMessage(
  {
    type: "ETERNIA_PAGE_CONTEXT",
    payload: {
      pageId: "course-overview",
      pageTitle: "Course overview",
      feature: "Learning",
      section: "Progress",
      availableActions: ["open lessons", "view progress"],
    },
  },
  SAARA_ORIGIN,
);
```

Supported fields are `pageId`, `pageTitle`, `feature`, `section`, and `availableActions`. Keep values brief and non-sensitive; Mizu bounds/sanitizes them and uses them only when relevant to the user's question. Send `{"type":"ETERNIA_PAGE_CONTEXT_CLEAR"}` to clear context. On each audio turn the context is included in `start_audio.page_context`.

Mizu also posts `SAARA_WIDGET_STATE` with `{compact,width,height}`. The host must validate both `event.origin` and `event.source === iframe.contentWindow` before using any message. Configure the iframe's `allow="microphone"` and the host's CSP/frame policy for the exact Mizu/Eternia origins; serve both sites over HTTPS in production.

## Environment and configuration reference

Copy the safe templates and replace placeholders:

```powershell
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env
```

Never commit either `.env` file. Backend configuration is defined in `backend/app/core/config.py`; names below map to uppercase environment variables.

### Backend variables

| Variable | Required | Default / purpose |
| --- | --- | --- |
| `APP_NAME` | No | `Mizu AI`; FastAPI service title. |
| `APP_VERSION` | No | `0.1.0`. |
| `ENVIRONMENT` | No | `development`; use `production` for production validation. |
| `DATABASE_PROVIDER` | No | `mongodb`; set `supabase` to use Supabase. |
| `MONGODB_URI` | If MongoDB | Mongo connection URI; required to use MongoDB and enforced in production. |
| `MONGODB_DATABASE` | No | `voicesense`. |
| `SUPABASE_URL` | If Supabase | Supabase project URL; required in production when Supabase is selected. |
| `SUPABASE_SERVICE_ROLE_KEY` | If Supabase | Server-only secret; required in production. Never expose to the frontend. |
| `JWT_SECRET_KEY` | Yes | JWT signing secret; production requires at least 32 characters. Use a secret manager. |
| `JWT_ALGORITHM` | No | `HS256`. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | `30` (1–1440). |
| `GROQ_API_KEY` | Yes for production AI | Server-side Groq credential. |
| `GROQ_MODEL` | No | Locked to `qwen/qwen3.8-27b`; any other value fails configuration validation. |
| `GROQ_TEMPERATURE` | No | `0.7` (0–2). |
| `GROQ_MAX_TOKENS` | No | Legacy setting (`1024`, 1–8192); current chat completions use the fixed voice cap of 112 and do not read this field. |
| `CARTESIA_API_KEY` | Yes for primary TTS | Server-side Cartesia credential. Required in production unless Edge fallback is explicitly enabled. |
| `CARTESIA_MODEL` | No | `sonic-3.6`; the selected primary model. |
| `CARTESIA_ENGLISH_VOICE_ID` | With Cartesia | English Cartesia voice ID; defaults to `db6b0ed5-d5d3-463d-ae85-518a07d3c2b4`; no Hindi/English substitution. |
| `CARTESIA_HINDI_VOICE_ID` | With Cartesia | Explicit Hindi/Hinglish Cartesia voice ID. |
| `CARTESIA_TIMEOUT_SECONDS` | No | `10` seconds (1–60). |
| `CARTESIA_FALLBACK_ENABLED` | No | `false`. Set `true` only to explicitly permit Edge TTS after Cartesia failure or when Cartesia is unavailable. |
| `EDGE_TTS_ENGLISH_VOICE` | No | `en-US-JennyNeural`; configured English-only fallback voice. |
| `EDGE_TTS_HINDI_VOICE` | No | `hi-IN-SwaraNeural`; configured Hindi/Hinglish-only fallback voice. |
| `MAX_AUDIO_SIZE_BYTES` | No | `15728640` (15 MiB). |
| `RATE_LIMIT_DEFAULT_PER_MINUTE` | No | `120`, process-local. |
| `RATE_LIMIT_AUTH_PER_MINUTE` | No | `10`, process-local. |
| `RATE_LIMIT_VOICE_PER_MINUTE` | No | `20`, process-local. |
| `CORS_ORIGINS` | Yes for deployment | JSON array of exact HTTP(S) origins; wildcards/paths are rejected. Also used for browser WebSocket Origin validation. |
| `FFMPEG_PATH` | Optional | Executable path when WAV conversion requires FFmpeg; otherwise Mizu searches `PATH`. |

Voice ticket TTL (60 seconds), live audio frame count (2,000), JSON control frame size (16 KiB), WebSocket timeouts, daily quota (4 hours per user/UTC day), Groq voice token cap (112), and extraction caps are code settings, not environment variables.

### Frontend variables

| Variable | Required | Default / purpose |
| --- | --- | --- |
| `VITE_API_BASE_URL` | Production | API root including `/api/v1`; defaults to `http://127.0.0.1:8000/api/v1` for local development. |
| `VITE_ETERNIA_ORIGIN` | For iframe bridge | Exact parent Eternia origin, e.g. `https://eternia.example.com`; no wildcard. Without it, parent messaging is disabled. |

Vite variables are public build-time values. Never put secrets in `VITE_*`.

## Production deployment and operations

1. Use HTTPS/WSS, a trusted TLS certificate, and a reverse proxy configured for WebSocket upgrade/idle timeouts. Forward the real client IP only from trusted proxies.
2. Configure exact `CORS_ORIGINS` entries for the Eternia site and any allowed local/staging clients. Browser WebSockets with an Origin outside this list are rejected before ticket authentication.
3. Configure secrets in the deployment secret manager. Use separate production Supabase/MongoDB, Groq, and Cartesia credentials; never ship service-role/API keys to the browser or logs.
4. For Supabase, apply `0001_initial_schema.sql` through `0005_daily_voice_usage.sql` in order before deploying code that uses their tables. Keep database migrations in the release process.
5. In production, set `CARTESIA_API_KEY`, both Cartesia voice IDs, and the intended `CARTESIA_MODEL`. Keep `CARTESIA_FALLBACK_ENABLED=false` for strict provider locking. If fallback is deliberately allowed, set the flag and verify the configured Edge voice IDs match the intended languages.
6. `/health` and `/api/v1/health` are liveness checks. `/api/v1/health/db` checks database connectivity and should be used as a readiness check only where its access is appropriately restricted.
7. Process-local request limits do not coordinate across workers/replicas. Use an API gateway or shared distributed limiter for horizontally scaled deployments.
8. Groq input-token `429` errors are not retried automatically. Reduce request rate/context, inspect the logged retry-after metadata, and retry a later user turn with backoff. The four-hour quota is independent of provider rate limits.

Logs include stage timings such as `audio_upload_validation`, `transcription`, `acoustic_analysis`, `memory_context_lookup`, `identity_context_lookup`, `time_to_first_text_ms`, `time_to_first_tts_audio_ms`, TTS queue/synthesis timings, Groq `time_to_first_token_ms`, and `total_duration_ms`. Browser logs include connection, upload acknowledgement/send, first audio received/playback, and turn settlement. Treat transcripts, memory text, audio, JWTs, tickets, and provider credentials as sensitive: do not log them, and scrub exception/trace data before forwarding to third-party observability.

## Local development and verification

Requirements: Python 3.11+, Node.js/npm, a MongoDB or Supabase database, Groq credentials, and Cartesia credentials/voice IDs (or explicitly enabled Edge fallback).

Backend:

```powershell
Copy-Item backend\.env.example backend\.env
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m pytest tests -q
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

For a non-editable install of the backend's runtime dependencies, run `python -m pip install -r requirements.txt` from the repository root. The root requirements file is for the Python backend; install frontend packages separately with npm.

Frontend, in a second terminal:

```powershell
Copy-Item frontend\.env.example frontend\.env
Set-Location frontend
npm install
npm run build
npm run dev
```

The local API is at `http://127.0.0.1:8000`; OpenAPI docs are at `/docs`. Run `npm run typecheck` for a standalone TypeScript check. For a live browser acceptance pass, verify authenticated ticket issuance, origin validation, binary MP3 playback, quota exhaustion, explicit language switches, VAD-gated interruptions, Cartesia failure with fallback both disabled and deliberately enabled, consented memory saving, and widget page-context origin checks.

## Live2D assets and licensing

Live2D Cubism Core and the Haru sample model are not included. To enable the avatar, obtain and use required Core/model assets under the applicable Live2D agreements. The app expects `frontend/public/Core/live2dcubismcore.js` and assets under `frontend/public/Resources/Haru/`; these local files are intentionally ignored by Git. The included Cubism Framework source contains its own Live2D Open Software License notices. See the [official license](https://www.live2d.com/eula/live2d-open-software-license-agreement_en.html).
