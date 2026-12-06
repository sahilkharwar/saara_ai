import type { EterniaPageContext } from "./eterniaContext";

// frontend/src/lib/api.ts

// -----------------------------------------------------------------------------
// API configuration
// -----------------------------------------------------------------------------

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ??
  "http://127.0.0.1:8000/api/v1";

// -----------------------------------------------------------------------------
// Authentication token management
// -----------------------------------------------------------------------------

let accessToken: string | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function hasAccessToken(): boolean {
  return Boolean(accessToken);
}

export function clearAccessToken(): void {
  accessToken = null;
}

// -----------------------------------------------------------------------------
// API errors
// -----------------------------------------------------------------------------

export class ApiError extends Error {
  status: number;
  detail?: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

// -----------------------------------------------------------------------------
// Generic API request
// -----------------------------------------------------------------------------

export interface RequestOptions {
  method?: string;
  body?: unknown;
  headers?: HeadersInit;
  signal?: AbortSignal;
}

export async function apiRequest<T>(
  endpoint: string,
  options: RequestOptions = {},
): Promise<T> {
  const {
    method = "GET",
    body,
    headers: customHeaders,
    signal,
  } = options;

  const headers = new Headers(customHeaders);

  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  let requestBody: BodyInit | undefined;

  if (body instanceof FormData) {
    requestBody = body;
  } else if (body !== undefined) {
    headers.set("Content-Type", "application/json");
    requestBody = JSON.stringify(body);
  }

  let response: Response;

  try {
    response = await fetch(`${API_BASE_URL}${endpoint}`, {
      method,
      headers,
      body: requestBody,
      signal,
    });
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") {
      throw error;
    }

    throw new ApiError(503, "Unable to connect to the Saara server.");
  }

  if (!response.ok) {
    let errorData: unknown;

    try {
      errorData = await response.json();
    } catch {
      errorData = await response.text();
    }

    const message =
      typeof errorData === "object" &&
      errorData !== null &&
      "detail" in errorData &&
      typeof errorData.detail === "string"
        ? errorData.detail
        : `Request failed with status ${response.status}.`;

    throw new ApiError(response.status, message, errorData);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

// -----------------------------------------------------------------------------
// Existing HTTP voice upload
// -----------------------------------------------------------------------------

export interface VoiceResponse {
  audio: Blob;
  transcript?: string;
  response_text?: string;
  conversation_id?: string;
}

export async function uploadVoiceAudio(
  conversationId: string,
  audio: Blob,
  filename = "recording.webm",
): Promise<VoiceResponse> {
  const formData = new FormData();
  formData.append("file", audio, filename);

  const headers = new Headers();

  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  let response: Response;

  try {
    response = await fetch(
      `${API_BASE_URL}/voice/${conversationId}`,
      {
        method: "POST",
        headers,
        body: formData,
      },
    );
  } catch {
    throw new ApiError(503, "Unable to upload voice audio.");
  }

  if (!response.ok) {
    let errorData: unknown;

    try {
      errorData = await response.json();
    } catch {
      errorData = await response.text();
    }

    throw new ApiError(
      response.status,
      "Voice processing failed.",
      errorData,
    );
  }

  return {
    audio: await response.blob(),
    transcript: response.headers.get("X-Transcript") ?? undefined,
    response_text:
      response.headers.get("X-Response-Text") ?? undefined,
    conversation_id: conversationId,
  };
}

// -----------------------------------------------------------------------------
// Existing HTTP streaming voice transport
// IMPORTANT: Preserve the four-argument dashboard API.
// -----------------------------------------------------------------------------

export interface VoiceStreamMetadataEvent {
  type: "metadata";
  [key: string]: unknown;
}

export interface VoiceStreamAudioEvent {
  type: "audio";
  audio: string;
  [key: string]: unknown;
}

export interface VoiceStreamCompleteEvent {
  type: "complete";
  reply: string;
  audio_available: boolean;
  remaining_seconds?: number;
  [key: string]: unknown;
}

export interface VoiceStreamErrorEvent {
  type: "error";
  message?: string;
  detail?: string;
  [key: string]: unknown;
}

export type VoiceStreamEvent =
  | VoiceStreamMetadataEvent
  | VoiceStreamAudioEvent
  | VoiceStreamCompleteEvent
  | VoiceStreamErrorEvent;

export interface VoiceStreamOptions {
  signal?: AbortSignal;
  onEvent?: (event: VoiceStreamEvent) => void | Promise<void>;
}

export async function streamVoiceAudio(
  conversationId: string,
  audio: Blob,
  filename: string,
  options: VoiceStreamOptions = {},
): Promise<void> {
  const formData = new FormData();
  formData.append("file", audio, filename);

  const headers = new Headers();

  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  let response: Response;

  try {
    response = await fetch(
      `${API_BASE_URL}/voice/${conversationId}/stream`,
      {
        method: "POST",
        headers,
        body: formData,
        signal: options.signal,
      },
    );
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") {
      throw error;
    }

    throw new ApiError(
      503,
      "Unable to connect to the voice streaming service.",
    );
  }

  if (!response.ok) {
    let errorData: unknown;

    try {
      errorData = await response.json();
    } catch {
      errorData = await response.text();
    }

    const message =
      typeof errorData === "object" &&
      errorData !== null &&
      "detail" in errorData &&
      typeof errorData.detail === "string"
        ? errorData.detail
        : "Voice streaming failed.";

    throw new ApiError(response.status, message, errorData);
  }

  if (!response.body) {
    throw new ApiError(
      500,
      "Voice streaming response has no readable body.",
    );
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const processLine = async (line: string): Promise<void> => {
    const trimmed = line.trim();

    if (!trimmed) {
      return;
    }

    let event: VoiceStreamEvent;

    try {
      event = JSON.parse(trimmed) as VoiceStreamEvent;
    } catch {
      throw new ApiError(
        500,
        "Invalid event received from voice streaming service.",
      );
    }

    if (event.type === "error") {
      throw new ApiError(
        500,
        event.message ?? "Voice processing failed.",
        event,
      );
    }

    await options.onEvent?.(event);
  };

  try {
    while (true) {
      const { value, done } = await reader.read();

      if (done) {
        break;
      }

      buffer += decoder.decode(value, { stream: true });

      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";

      for (const line of lines) {
        await processLine(line);
      }
    }

    buffer += decoder.decode();

    if (buffer.trim()) {
      await processLine(buffer);
    }
  } finally {
    reader.releaseLock();
  }
}

// -----------------------------------------------------------------------------
// Secure ticket-authenticated WebSocket voice transport
// -----------------------------------------------------------------------------

export interface VoiceSessionTicketResponse {
  ticket: string;
  token_type: string;
  expires_in: number;
  conversation_id: string;
}

export interface VoiceLiveMessage {
  type: string;
  detail?: string;
  message?: string;
  [key: string]: unknown;
}

export interface VoiceLiveCallbacks {
  onMessage: (message: VoiceLiveMessage) => void;
  onAudio: (audio: ArrayBuffer) => void;
  onClose?: () => void;
}

export interface VoiceLiveSession {
  sendAudio: (
    audio: Blob,
    filename?: string,
    pageContext?: EterniaPageContext | null,
  ) => Promise<void>;
  interrupt: () => boolean;
  close: () => void;
}

// Request a short-lived, single-use voice session ticket.
export async function requestVoiceSessionTicket(
  conversationId: string,
): Promise<VoiceSessionTicketResponse> {
  return apiRequest<VoiceSessionTicketResponse>(
    "/voice/session-ticket",
    {
      method: "POST",
      body: {
        conversation_id: conversationId,
      },
    },
  );
}

// Establish the authenticated WebSocket session.
export async function connectVoiceLive(
  conversationId: string,
  callbacks: VoiceLiveCallbacks,
): Promise<VoiceLiveSession> {
  const ticketResponse =
    await requestVoiceSessionTicket(conversationId);

  const socketUrl = new URL(API_BASE_URL);

  socketUrl.protocol =
    socketUrl.protocol === "https:" ? "wss:" : "ws:";

  socketUrl.pathname =
    `${socketUrl.pathname.replace(/\/+$/, "")}/voice/live`;

  const socket = new WebSocket(socketUrl.toString());
  socket.binaryType = "arraybuffer";

  return new Promise<VoiceLiveSession>((resolve, reject) => {
    let authenticated = false;
    let settled = false;
    let sendInProgress = false;

    let pendingStartResolve: (() => void) | null = null;
    let pendingStartReject: ((error: Error) => void) | null = null;
    let pendingStartTimeout: number | null = null;

    const clearPendingStart = () => {
      if (pendingStartTimeout !== null) {
        window.clearTimeout(pendingStartTimeout);
        pendingStartTimeout = null;
      }

      pendingStartResolve = null;
      pendingStartReject = null;
    };

    const rejectPendingStart = (error: Error) => {
      const rejectStart = pendingStartReject;
      clearPendingStart();
      rejectStart?.(error);
    };

    const authenticationTimeout = window.setTimeout(() => {
      if (!authenticated && !settled) {
        settled = true;
        socket.close();

        reject(
          new ApiError(
            408,
            "Saara voice connection authentication timed out.",
          ),
        );
      }
    }, 9000);

    const clearAuthenticationTimeout = () => {
      window.clearTimeout(authenticationTimeout);
    };

    socket.onopen = () => {
      socket.send(
        JSON.stringify({
          type: "authenticate",
          ticket: ticketResponse.ticket,
        }),
      );
    };

    socket.onmessage = (event: MessageEvent) => {
      if (event.data instanceof ArrayBuffer) {
        callbacks.onAudio(event.data);
        return;
      }

      if (event.data instanceof Blob) {
        void event.data.arrayBuffer()
          .then(callbacks.onAudio)
          .catch((error) => {
            callbacks.onMessage({
              type: "error",
              detail:
                error instanceof Error
                  ? error.message
                  : "Could not read audio response.",
            });
          });

        return;
      }

      if (typeof event.data !== "string") {
        return;
      }

      let message: VoiceLiveMessage;

      try {
        message = JSON.parse(event.data) as VoiceLiveMessage;
      } catch {
        callbacks.onMessage({
          type: "error",
          detail: "Saara returned an invalid WebSocket message.",
        });

        return;
      }

      if (message.type === "session_ready" && !authenticated) {
        authenticated = true;
        settled = true;
        clearAuthenticationTimeout();

        resolve({
          sendAudio: async (
            audio: Blob,
            filename = "saara_recording.webm",
            pageContext?: EterniaPageContext | null,
          ) => {
            if (sendInProgress) {
              throw new ApiError(
                409,
                "An audio upload is already in progress.",
              );
            }

            if (socket.readyState !== WebSocket.OPEN) {
              throw new ApiError(
                503,
                "Saara voice connection is unavailable.",
              );
            }

            if (!audio.size) {
              throw new ApiError(
                400,
                "The microphone recording is empty. Please speak and try again.",
              );
            }

            sendInProgress = true;

            try {
              const audioUploadStartedAt = performance.now();
              const audioBufferPromise = audio.arrayBuffer();

              // Register the acknowledgement waiter BEFORE sending
              // start_audio so a fast server response cannot be missed.
              const audioStarted = new Promise<void>(
                (resolveStart, rejectStart) => {
                  pendingStartResolve = resolveStart;
                  pendingStartReject = rejectStart;

                  pendingStartTimeout = window.setTimeout(() => {
                    rejectPendingStart(
                      new ApiError(
                        408,
                        "Saara did not acknowledge the audio recording. Please try again.",
                      ),
                    );
                  }, 7000);
                },
              );

              socket.send(
                JSON.stringify({
                  type: "start_audio",
                  filename,
                  content_type:
                    audio.type || "application/octet-stream",
                  page_context: pageContext ?? null,
                }),
              );

              // Wait for backend validation before sending audio.
              const [audioBuffer, audioAckAt] = await Promise.all([
                audioBufferPromise,
                audioStarted.then(() => performance.now()),
              ]);
              console.info(
                `Saara voice client upload_ack_ms=${(
                  audioAckAt - audioUploadStartedAt
                ).toFixed(2)}`,
              );

              if (socket.readyState !== WebSocket.OPEN) {
                throw new ApiError(
                  503,
                  "Saara voice connection closed while sending audio.",
                );
              }

              if (!audioBuffer.byteLength) {
                throw new ApiError(
                  400,
                  "The microphone recording contains no audio data.",
                );
              }

              if (socket.readyState !== WebSocket.OPEN) {
                throw new ApiError(
                  503,
                  "Saara voice connection closed while sending audio.",
                );
              }

              socket.send(audioBuffer);

              socket.send(
                JSON.stringify({
                  type: "end_audio",
                }),
              );
              console.info(
                `Saara voice client upload_send_ms=${(
                  performance.now() - audioUploadStartedAt
                ).toFixed(2)} audio_bytes=${audioBuffer.byteLength}`,
              );
            } finally {
              clearPendingStart();
              sendInProgress = false;
            }
          },

          interrupt: () => {
            if (socket.readyState !== WebSocket.OPEN) {
              return false;
            }

            try {
              socket.send(JSON.stringify({ type: "interrupt" }));
              return true;
            } catch {
              return false;
            }
          },

          close: () => {
            rejectPendingStart(
              new ApiError(499, "Voice session closed."),
            );

            if (socket.readyState === WebSocket.OPEN) {
              socket.send(
                JSON.stringify({
                  type: "close",
                }),
              );
            }

            if (
              socket.readyState === WebSocket.OPEN ||
              socket.readyState === WebSocket.CONNECTING
            ) {
              socket.close();
            }
          },
        });
      }

      // Backend errors use detail, not message.
      if (message.type === "error") {
        const detail =
          typeof message.detail === "string"
            ? message.detail
            : typeof message.message === "string"
              ? message.message
              : "Voice processing failed.";

        if (!authenticated) {
          clearAuthenticationTimeout();
          settled = true;
          socket.close();

          reject(new ApiError(401, detail));
          return;
        }

        if (pendingStartReject) {
          rejectPendingStart(
            new ApiError(400, detail, message),
          );
        }
      }

      // Backend has accepted the recording.
      if (
        message.type === "audio_started" &&
        pendingStartResolve
      ) {
        const resolveStart = pendingStartResolve;
        clearPendingStart();
        resolveStart();
      }

      callbacks.onMessage(message);
    };

    socket.onerror = () => {
      if (!settled) {
        settled = true;
        clearAuthenticationTimeout();

        reject(
          new ApiError(
            503,
            "Unable to establish Saara's voice connection.",
          ),
        );
      }

      rejectPendingStart(
        new ApiError(
          503,
          "Saara voice connection encountered a network error.",
        ),
      );
    };

    socket.onclose = () => {
      clearAuthenticationTimeout();

      rejectPendingStart(
        new ApiError(
          503,
          "Saara voice connection closed before the audio upload completed.",
        ),
      );

      if (!authenticated && !settled) {
        settled = true;

        reject(
          new ApiError(
            503,
            "Saara voice connection closed before authentication.",
          ),
        );
      }

      callbacks.onClose?.();
    };
  });
}
