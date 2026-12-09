import { useEffect, useRef, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import {
  createConversation,
  getDailyVoiceUsage,
  getMemoryConsent,
  type MemoryConsent,
} from "./companionApi";
import MemoryConsentModal from "./MemoryConsentModal";
import {
  connectVoiceLive,
  streamVoiceAudio,
  type VoiceLiveSession,
} from "../../lib/api";
import OnboardingModal from "./OnboardingModal";
import {
  initializeEterniaPageContext,
  notifyEterniaWidgetState,
  subscribeEterniaPageContext,
  type EterniaPageContext,
} from "../../lib/eterniaContext";

type MizuState = "idle" | "listening" | "thinking" | "speaking";

const AUDIO_TYPES = [
  "audio/webm;codecs=opus",
  "audio/webm",
  "audio/mp4",
  "audio/wav",
];

const MAX_AUDIO_SIZE_BYTES = 15 * 1024 * 1024;
const SPEECH_THRESHOLD = 0.025;
const BARGE_IN_RMS_THRESHOLD = 0.04;
const SPEECH_END_SILENCE_MS = 700;
const BARGE_IN_SUSTAINED_SPEECH_MS = 600;
const BARGE_IN_PAUSE_TOLERANCE_MS = 120;
const DAILY_VOICE_LIMIT_MESSAGE =
  "Your 4-hour daily chat limit with Mizu has ended. Come back tomorrow to continue.";

function getSupportedAudioType(): string {
  if (typeof MediaRecorder === "undefined") return "";

  return (
    AUDIO_TYPES.find((type) => MediaRecorder.isTypeSupported(type)) ?? ""
  );
}

export default function CompanionDashboard() {
  const { user } = useAuth();
  const [eterniaPageContext, setEterniaPageContext] =
    useState<EterniaPageContext | null>(null);

  useEffect(() => {
    const stopListening = initializeEterniaPageContext();
    const unsubscribe = subscribeEterniaPageContext(setEterniaPageContext);
    return () => {
      unsubscribe();
      stopListening();
    };
  }, []);

  const [mizuState, setMizuState] = useState<MizuState>("idle");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [isInitializing, setIsInitializing] = useState(true);
  const [isSessionActive, setIsSessionActive] = useState(false);
  const [isRecording, setIsRecording] = useState(false);
  const [isCompact, setIsCompact] = useState(false);
  const screenRef = useRef<HTMLElement | null>(null);
  const [isSessionExpired, setIsSessionExpired] = useState(false);
  const [isLoadingDailyUsage, setIsLoadingDailyUsage] = useState(true);
  const [dailyUsageError, setDailyUsageError] = useState("");

  useEffect(() => {
    const screen = screenRef.current;
    if (!screen) return;

    const frame = window.requestAnimationFrame(() => {
      const { width, height } = screen.getBoundingClientRect();
      notifyEterniaWidgetState({
        compact: isCompact,
        width,
        height,
      });
    });

    return () => window.cancelAnimationFrame(frame);
  }, [isCompact]);

  useEffect(() => {
    let cancelled = false;

    async function loadDailyUsage() {
      if (!user?.id) {
        setIsLoadingDailyUsage(false);
        setIsSessionExpired(false);
        return;
      }

      setIsLoadingDailyUsage(true);
      setDailyUsageError("");
      setIsSessionExpired(false);

      try {
        const usage = await getDailyVoiceUsage();
        if (cancelled) return;

        setIsSessionExpired(usage.is_limit_reached);
      } catch (loadError) {
        console.error("Unable to load daily Mizu voice usage:", loadError);
        if (!cancelled) {
          setDailyUsageError(
            "Daily chat availability could not be checked. Try again.",
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoadingDailyUsage(false);
        }
      }
    }

    void loadDailyUsage();
    return () => {
      cancelled = true;
    };
  }, [user?.id]);

  const [showOnboarding, setShowOnboarding] = useState(false);
  const [memoryConsent, setMemoryConsent] = useState<MemoryConsent | null>(
    null,
  );

  const conversationInitializationRef = useRef<{
    userId: string;
    promise: ReturnType<typeof createConversation>;
  } | null>(null);

  const mountedRef = useRef(true);
  const sessionActiveRef = useRef(false);
  const busyRef = useRef(false);

  const streamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const monitorFrameRef = useRef<number | null>(null);

  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const recordedBytesRef = useRef(0);
  const recordingLimitReachedRef = useRef(false);

  const silenceStartRef = useRef<number | null>(null);
  const speechStartRef = useRef<number | null>(null);
  const speechPauseStartRef = useRef<number | null>(null);
  const bargeInCandidateRef = useRef(false);
  const discardRecordingRef = useRef(false);
  const inactivityTimerRef = useRef<ReturnType<typeof setTimeout> | null>(
    null,
  );

  const playbackContextRef = useRef<AudioContext | null>(null);
  const playbackAnalyserRef = useRef<AnalyserNode | null>(null);
  const playbackSourcesRef = useRef<Set<AudioBufferSourceNode>>(new Set());
  const playbackNextTimeRef = useRef(0);
  const playbackPendingRef = useRef(0);
  const playbackStreamCompleteRef = useRef(false);
  const streamAbortControllerRef = useRef<AbortController | null>(null);
  const voiceLiveSessionRef = useRef<VoiceLiveSession | null>(null);
  const playbackDecodingRef = useRef(0);
  const playbackActiveRef = useRef(false);
  const interruptingRef = useRef(false);
  const playbackGenerationRef = useRef(0);
  const voiceTurnStartedAtRef = useRef<number | null>(null);
  const firstAudioReceivedLoggedRef = useRef(false);
  const firstAudioPlaybackLoggedRef = useRef(false);
  const clientTurnSettledLoggedRef = useRef(false);

  const displayName = user?.display_name || "there";

  // Check whether this user has already completed onboarding.
  useEffect(() => {
    if (!user?.id) {
      setShowOnboarding(false);
      return;
    }

    try {
      const saved = localStorage.getItem(
        `saara_onboarding_${user.id}`,
      );

      const completed = saved
        ? JSON.parse(saved)?.completed === true
        : false;

      setShowOnboarding(!completed);
    } catch {
      setShowOnboarding(true);
    }
  }, [user?.id]);

  // Load the server-side memory consent decision for this account.
  useEffect(() => {
    let cancelled = false;

    if (!user?.id) {
      setMemoryConsent(null);
      return;
    }

    setMemoryConsent(null);

    getMemoryConsent()
      .then((consent) => {
        if (!cancelled) {
          setMemoryConsent(consent);
        }
      })
      .catch((loadError) => {
        console.error("Unable to load Mizu memory consent:", loadError);

        if (!cancelled) {
          setError(
            "Memory privacy settings could not be loaded. Voice chat remains available.",
          );
        }
      });

    return () => {
      cancelled = true;
    };
  }, [user?.id]);

  useEffect(() => {
    mountedRef.current = true;

    async function initializeConversation() {
      let initialization: {
        userId: string;
        promise: ReturnType<typeof createConversation>;
      } | null = null;

      try {
        setIsInitializing(true);
        setError("");

        if (!user?.id) return;

        initialization = conversationInitializationRef.current;

        if (!initialization || initialization.userId !== user.id) {
          setConversationId(null);
          initialization = {
            userId: user.id,
            promise: createConversation(),
          };
          conversationInitializationRef.current = initialization;
        }

        const conversation = await initialization.promise;

        if (!mountedRef.current) return;

        setConversationId(conversation.id);
      } catch (err) {
        if (
          initialization &&
          conversationInitializationRef.current === initialization
        ) {
          conversationInitializationRef.current = null;
        }

        if (mountedRef.current) {
          setError(
            err instanceof Error
              ? err.message
              : "Unable to initialize Mizu.",
          );
        }
      } finally {
        if (mountedRef.current) {
          setIsInitializing(false);
        }
      }
    }

    void initializeConversation();

    return () => {
      mountedRef.current = false;
      sessionActiveRef.current = false;

      if (monitorFrameRef.current !== null) {
        cancelAnimationFrame(monitorFrameRef.current);
      }

      if (inactivityTimerRef.current !== null) {
        clearTimeout(inactivityTimerRef.current);
      }

      if (recorderRef.current?.state === "recording") {
        recorderRef.current.onstop = null;
        recorderRef.current.stop();
      }

      streamRef.current?.getTracks().forEach((track) => track.stop());

      if (audioContextRef.current) {
        void audioContextRef.current.close();
      }

      streamAbortControllerRef.current?.abort();
      voiceLiveSessionRef.current?.close();
      voiceLiveSessionRef.current = null;
      window.speechSynthesis?.cancel();

      playbackSourcesRef.current.forEach((source) => {
        try {
          source.stop();
        } catch {
          // Already stopped.
        }
      });

      playbackSourcesRef.current.clear();

      if (
        playbackContextRef.current &&
        playbackContextRef.current !== audioContextRef.current
      ) {
        void playbackContextRef.current.close();
      }
      playbackContextRef.current = null;
    };
  }, []);

  function clearInactivityTimer() {
    if (inactivityTimerRef.current !== null) {
      clearTimeout(inactivityTimerRef.current);
      inactivityTimerRef.current = null;
    }
  }

  // Mizu stays active until the user explicitly closes the voice session.
  // Keep this helper so existing recording flow calls remain simple.
  function scheduleInactivityTimer() {
    clearInactivityTimer();
  }

  function releaseMicrophone() {
    if (monitorFrameRef.current !== null) {
      cancelAnimationFrame(monitorFrameRef.current);
      monitorFrameRef.current = null;
    }

    if (inactivityTimerRef.current !== null) {
      clearTimeout(inactivityTimerRef.current);
      inactivityTimerRef.current = null;
    }

    if (recorderRef.current?.state === "recording") {
      recorderRef.current.onstop = null;
      recorderRef.current.stop();
    }

    recorderRef.current = null;
    chunksRef.current = [];
    recordedBytesRef.current = 0;

    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;

    if (audioContextRef.current) {
      void audioContextRef.current.close();
      audioContextRef.current = null;
    }

    analyserRef.current = null;
    playbackContextRef.current = null;
    playbackAnalyserRef.current = null;
    silenceStartRef.current = null;
    speechStartRef.current = null;
    speechPauseStartRef.current = null;
    bargeInCandidateRef.current = false;
    discardRecordingRef.current = false;

    setIsRecording(false);
    setIsSessionActive(false);
  }

  function stopVoiceSession(message = "") {
    sessionActiveRef.current = false;
    busyRef.current = false;
    playbackActiveRef.current = false;
    interruptingRef.current = false;
    playbackGenerationRef.current += 1;

    releaseMicrophone();
    window.speechSynthesis?.cancel();

    streamAbortControllerRef.current?.abort();
    streamAbortControllerRef.current = null;
    voiceLiveSessionRef.current?.close();
    voiceLiveSessionRef.current = null;

    playbackSourcesRef.current.forEach((source) => {
      try {
        source.stop();
      } catch {
        // Already stopped.
      }
    });

    playbackSourcesRef.current.clear();
    playbackAnalyserRef.current = null;
    playbackPendingRef.current = 0;
    playbackDecodingRef.current = 0;
    playbackStreamCompleteRef.current = false;
    playbackNextTimeRef.current = 0;

    if (playbackContextRef.current) {
      void playbackContextRef.current.close();
      playbackContextRef.current = null;
    }

    setMizuState("idle");

    if (message) {
      setError(message);
    }
  }

  function speakWithBrowserFallback(text: string): Promise<boolean> {
    if (
      typeof window === "undefined" ||
      !window.speechSynthesis ||
      typeof SpeechSynthesisUtterance === "undefined" ||
      !text.trim()
    ) {
      return Promise.resolve(false);
    }

    return new Promise((resolve) => {
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = /[\u0900-\u097F]/u.test(text) ? "hi-IN" : "en-IN";
      utterance.rate = 0.96;

      utterance.onend = () => {
        playbackActiveRef.current = false;
        resolve(true);
      };

      utterance.onerror = () => {
        playbackActiveRef.current = false;
        resolve(false);
      };

      window.speechSynthesis.cancel();
      playbackActiveRef.current = true;
      setMizuState("speaking");
      window.speechSynthesis.speak(utterance);
    });
  }

  function interruptAssistantPlayback() {
    if (
      !busyRef.current ||
      !playbackActiveRef.current ||
      interruptingRef.current
    ) {
      return;
    }

    // Ignore audio chunks that were already being decoded when interruption began.
    interruptingRef.current = true;
    playbackGenerationRef.current += 1;
    playbackActiveRef.current = false;

    playbackStreamCompleteRef.current = true;
    playbackPendingRef.current = 0;
    playbackDecodingRef.current = 0;
    playbackNextTimeRef.current =
      playbackContextRef.current?.currentTime ?? 0;

    playbackSourcesRef.current.forEach((source) => {
      try {
        source.stop();
      } catch {
        // Source may already have stopped.
      }
    });

    playbackSourcesRef.current.clear();
    window.speechSynthesis?.cancel();

    const liveSession = voiceLiveSessionRef.current;

    if (liveSession) {
      const interruptSent = liveSession.interrupt();

      if (!interruptSent) {
        interruptingRef.current = false;
      }
    } else {
      // The HTTP fallback is cancelled through its AbortController.
      streamAbortControllerRef.current?.abort();
      streamAbortControllerRef.current = null;
      interruptingRef.current = false;
    }

    busyRef.current = false;
    setMizuState("listening");
  }

  function startUtteranceRecording() {
    const stream = streamRef.current;

    if (!stream || !sessionActiveRef.current || recorderRef.current) {
      return;
    }

    // Recording is allowed during playback, but not while Mizu is only thinking.
    if (busyRef.current && !playbackActiveRef.current) {
      return;
    }

    try {
      const audioType = getSupportedAudioType();

      const recorder = new MediaRecorder(
        stream,
        audioType ? { mimeType: audioType } : undefined,
      );

      chunksRef.current = [];
      recordedBytesRef.current = 0;
      recordingLimitReachedRef.current = false;
      if (!bargeInCandidateRef.current) {
        discardRecordingRef.current = false;
      }
      silenceStartRef.current = null;

      recorderRef.current = recorder;

      recorder.ondataavailable = (event) => {
        if (event.data.size <= 0) return;

        const nextSize = recordedBytesRef.current + event.data.size;

        if (nextSize > MAX_AUDIO_SIZE_BYTES) {
          recordingLimitReachedRef.current = true;

          if (recorder.state === "recording") {
            recorder.stop();
          }

          return;
        }

        recordedBytesRef.current = nextSize;
        chunksRef.current.push(event.data);
      };

      recorder.onstop = () => {
        const audioBlob = new Blob(chunksRef.current, {
          type: recorder.mimeType,
        });

        chunksRef.current = [];
        recordedBytesRef.current = 0;
        recorderRef.current = null;

        if (!mountedRef.current || !sessionActiveRef.current) return;

        setIsRecording(false);

        const discardRecording = discardRecordingRef.current;
        discardRecordingRef.current = false;
        bargeInCandidateRef.current = false;

        if (discardRecording) {
          if (busyRef.current && playbackActiveRef.current) {
            setMizuState("speaking");
          }
          return;
        }

        if (recordingLimitReachedRef.current) {
          recordingLimitReachedRef.current = false;
          setError("Recording exceeded the 15 MB audio limit.");
          setMizuState("listening");
          scheduleInactivityTimer();
          return;
        }

        if (audioBlob.size === 0) {
          setMizuState("listening");
          scheduleInactivityTimer();
          return;
        }

        if (audioBlob.size > MAX_AUDIO_SIZE_BYTES) {
          setError("Recording is too large. Please try again.");
          setMizuState("listening");
          scheduleInactivityTimer();
          return;
        }

        void submitVoice(audioBlob, recorder.mimeType);
      };

      recorder.start(250);

      setIsRecording(true);
      setMizuState(
        busyRef.current && playbackActiveRef.current
          ? "speaking"
          : "listening",
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to start audio recording.",
      );

      setMizuState("listening");
      scheduleInactivityTimer();
    }
  }

  function monitorVoiceActivity() {
    const analyser = analyserRef.current;

    if (!analyser || !sessionActiveRef.current) return;

    const buffer = new Float32Array(analyser.fftSize);

    const monitor = () => {
      if (!sessionActiveRef.current) return;

      const canListenForBargeIn =
        busyRef.current && playbackActiveRef.current;

      // Keep the analyser running while Mizu is speaking.
      // Do not start recording while she is only thinking.
      if (busyRef.current && !canListenForBargeIn) {
        speechStartRef.current = null;
        speechPauseStartRef.current = null;
        if (bargeInCandidateRef.current) {
          bargeInCandidateRef.current = false;
          discardRecordingRef.current = true;
          if (recorderRef.current?.state === "recording") {
            recorderRef.current.stop();
          }
        }
        monitorFrameRef.current = requestAnimationFrame(monitor);
        return;
      }

      analyser.getFloatTimeDomainData(buffer);

      let sum = 0;

      for (let i = 0; i < buffer.length; i++) {
        sum += buffer[i] * buffer[i];
      }

      const rms = Math.sqrt(sum / buffer.length);
      const now = performance.now();

      if (canListenForBargeIn) {
        if (rms > BARGE_IN_RMS_THRESHOLD) {
          speechPauseStartRef.current = null;
          silenceStartRef.current = null;

          if (speechStartRef.current === null) {
            speechStartRef.current = now;
            bargeInCandidateRef.current = true;
            discardRecordingRef.current = true;
            if (!recorderRef.current) {
              startUtteranceRecording();
            }
          }

          if (now - speechStartRef.current >= BARGE_IN_SUSTAINED_SPEECH_MS) {
            if (!recorderRef.current) {
              bargeInCandidateRef.current = true;
              discardRecordingRef.current = true;
              startUtteranceRecording();
            }

            if (
              recorderRef.current?.state === "recording" &&
              busyRef.current &&
              playbackActiveRef.current
            ) {
              bargeInCandidateRef.current = false;
              discardRecordingRef.current = false;
              clearInactivityTimer();
              interruptAssistantPlayback();
            }
          }
        } else if (speechStartRef.current !== null) {
          if (speechPauseStartRef.current === null) {
            speechPauseStartRef.current = now;
          }

          if (
            now - speechPauseStartRef.current >=
            BARGE_IN_PAUSE_TOLERANCE_MS
          ) {
            speechStartRef.current = null;
            speechPauseStartRef.current = null;
            if (bargeInCandidateRef.current) {
              bargeInCandidateRef.current = false;
              discardRecordingRef.current = true;
              if (recorderRef.current?.state === "recording") {
                recorderRef.current.stop();
              }
            }
          }
        }
      } else if (rms > SPEECH_THRESHOLD) {
        // Normal user turns keep the original lower threshold and fast start.
        speechStartRef.current = null;
        speechPauseStartRef.current = null;
        if (bargeInCandidateRef.current) {
          bargeInCandidateRef.current = false;
          discardRecordingRef.current = false;
        }
        clearInactivityTimer();
        silenceStartRef.current = null;

        if (!recorderRef.current) {
          startUtteranceRecording();
        }
      } else {
        if (!canListenForBargeIn) {
          speechStartRef.current = null;
          speechPauseStartRef.current = null;
          if (bargeInCandidateRef.current) {
            bargeInCandidateRef.current = false;
            discardRecordingRef.current = true;
            if (recorderRef.current?.state === "recording") {
              recorderRef.current.stop();
            }
          }
        }

        if (recorderRef.current?.state === "recording") {
          if (silenceStartRef.current === null) {
            silenceStartRef.current = now;
          }

          if (
            now - silenceStartRef.current >= SPEECH_END_SILENCE_MS
          ) {
            const recorder = recorderRef.current;
            const endpointMs = now - silenceStartRef.current;

            silenceStartRef.current = null;

            if (recorder?.state === "recording") {
              console.info(
                `Mizu voice endpoint_ms=${endpointMs.toFixed(2)} ` +
                  `silence_threshold_ms=${SPEECH_END_SILENCE_MS}`,
              );
              setMizuState("thinking");
              recorder.stop();
            }
          }
        } else if (!busyRef.current) {
          scheduleInactivityTimerIfMissing();
        }
      }

      monitorFrameRef.current = requestAnimationFrame(monitor);
    };

    monitorFrameRef.current = requestAnimationFrame(monitor);
  }

  function scheduleInactivityTimerIfMissing() {
    if (
      !sessionActiveRef.current ||
      busyRef.current ||
      inactivityTimerRef.current !== null
    ) {
      return;
    }

    scheduleInactivityTimer();
  }

  async function startVoiceSession() {
    if (
      sessionActiveRef.current ||
      isInitializing ||
      !conversationId
    ) {
      return;
    }

    try {
      setError("");

      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error(
          "Microphone access is unavailable. Use localhost or HTTPS.",
        );
      }

      if (typeof MediaRecorder === "undefined") {
        throw new Error("Your browser does not support audio recording.");
      }

      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });

      if (!mountedRef.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }

      streamRef.current = stream;

      const audioContext = new AudioContext();
      audioContextRef.current = audioContext;

      if (audioContext.state === "suspended") {
        await audioContext.resume();
      }

      playbackContextRef.current = audioContext;
      const playbackAnalyser = audioContext.createAnalyser();
      playbackAnalyser.fftSize = 1024;
      playbackAnalyser.smoothingTimeConstant = 0.72;
      playbackAnalyser.connect(audioContext.destination);
      playbackAnalyserRef.current = playbackAnalyser;

      const source = audioContext.createMediaStreamSource(stream);
      const analyser = audioContext.createAnalyser();

      analyser.fftSize = 2048;
      analyser.smoothingTimeConstant = 0.2;

      source.connect(analyser);

      analyserRef.current = analyser;

      sessionActiveRef.current = true;
      busyRef.current = false;
      playbackActiveRef.current = false;
      interruptingRef.current = false;

      setIsSessionActive(true);
      setIsRecording(false);
      setMizuState("listening");

      scheduleInactivityTimer();
      monitorVoiceActivity();
    } catch (err) {
      releaseMicrophone();

      setMizuState("idle");

      setError(
        err instanceof Error
          ? err.message
          : "Unable to activate Mizu's microphone.",
      );
    }
  }

  function finishProgressivePlayback() {
    if (
      !playbackStreamCompleteRef.current ||
      playbackPendingRef.current > 0 ||
      playbackDecodingRef.current > 0
    ) {
      return;
    }

    if (!mountedRef.current || !sessionActiveRef.current) return;

    if (!clientTurnSettledLoggedRef.current) {
      clientTurnSettledLoggedRef.current = true;
      const turnStartedAt = voiceTurnStartedAtRef.current;
      console.info(
        `Mizu voice client turn_settled_ms=${
          turnStartedAt === null
            ? "unknown"
            : (performance.now() - turnStartedAt).toFixed(2)
        }`,
      );
    }

    busyRef.current = false;
    playbackActiveRef.current = false;
    streamAbortControllerRef.current = null;
    setMizuState("listening");
    scheduleInactivityTimer();
  }

  async function playWebSocketAudio(audio: ArrayBuffer) {
    if (
      !mountedRef.current ||
      !sessionActiveRef.current ||
      interruptingRef.current
    ) {
      return;
    }

    const playbackGeneration = playbackGenerationRef.current;
    const playbackStartedAt = performance.now();
    playbackDecodingRef.current += 1;

    try {
      let context = playbackContextRef.current;

      if (!context || context.state === "closed") {
        context = new AudioContext();
        playbackContextRef.current = context;
      }

      if (context.state === "suspended") {
        await context.resume();
      }

      if (!playbackAnalyserRef.current) {
        const analyser = context.createAnalyser();
        analyser.fftSize = 1024;
        analyser.smoothingTimeConstant = 0.72;
        analyser.connect(context.destination);
        playbackAnalyserRef.current = analyser;
      }

      const audioBuffer = await context.decodeAudioData(audio.slice(0));

      if (
        !mountedRef.current ||
        !sessionActiveRef.current ||
        playbackGeneration !== playbackGenerationRef.current ||
        interruptingRef.current
      ) {
        return;
      }

      const source = context.createBufferSource();
      source.buffer = audioBuffer;
      source.connect(playbackAnalyserRef.current ?? context.destination);

      const previousAudioEnd = playbackNextTimeRef.current;
      const startAt = Math.max(
        context.currentTime + 0.01,
        previousAudioEnd,
      );
      if (previousAudioEnd > 0) {
        console.info(
          `Mizu voice client inter_chunk_gap_ms=${(
            Math.max(0, startAt - previousAudioEnd) * 1000
          ).toFixed(2)}`,
        );
      }

      playbackNextTimeRef.current = startAt + audioBuffer.duration;
      playbackPendingRef.current += 1;
      playbackSourcesRef.current.add(source);

      source.onended = () => {
        playbackSourcesRef.current.delete(source);
        playbackPendingRef.current = Math.max(0, playbackPendingRef.current - 1);
        finishProgressivePlayback();
      };

      playbackActiveRef.current = true;
      source.start(startAt);
      setMizuState("speaking");
      if (!firstAudioPlaybackLoggedRef.current) {
        firstAudioPlaybackLoggedRef.current = true;
        const turnStartedAt = voiceTurnStartedAtRef.current;
        const now = performance.now();
        console.info(
          `Mizu voice client first_audio_playback_ms=${
            turnStartedAt === null ? "unknown" : (now - turnStartedAt).toFixed(2)
          } decode_and_schedule_ms=${(now - playbackStartedAt).toFixed(2)} ` +
          `audio_bytes=${audio.byteLength}`,
        );
      }
    } catch (err) {
      if (mountedRef.current && sessionActiveRef.current) {
        setError(
          err instanceof Error
            ? `Unable to play Mizu's audio: ${err.message}`
            : "Unable to play Mizu's audio response.",
        );
      }
    } finally {
      playbackDecodingRef.current = Math.max(0, playbackDecodingRef.current - 1);
      finishProgressivePlayback();
    }
  }

  async function submitVoice(audioBlob: Blob, mimeType: string) {
    if (!conversationId || !sessionActiveRef.current) return;

    voiceTurnStartedAtRef.current = performance.now();
    firstAudioReceivedLoggedRef.current = false;
    firstAudioPlaybackLoggedRef.current = false;
    clientTurnSettledLoggedRef.current = false;
    console.info(
      `Mizu voice client turn submitted: audio_bytes=${audioBlob.size}`,
    );
    busyRef.current = true;
    clearInactivityTimer();
    playbackPendingRef.current = 0;
    playbackDecodingRef.current = 0;
    playbackStreamCompleteRef.current = false;
    playbackNextTimeRef.current = 0;

    const controller = new AbortController();
    streamAbortControllerRef.current = controller;

    const extension = mimeType.includes("webm")
      ? "webm"
      : mimeType.includes("mp4")
        ? "m4a"
        : "wav";
    const filename = `mizu_recording.${extension}`;

    try {
      setMizuState("thinking");
      setError("");

      if (!voiceLiveSessionRef.current) {
        const connectionStartedAt = performance.now();
        try {
          voiceLiveSessionRef.current = await connectVoiceLive(
            conversationId,
            {
              onMessage: (message) => {
                if (!mountedRef.current || !sessionActiveRef.current) return;

                if (
                  message.type === "interrupted" ||
                  message.type === "interrupt_acknowledged"
                ) {
                  interruptingRef.current = false;
                  return;
                }

                if (
                  message.type === "session_ready" &&
                  typeof message.remaining_seconds === "number"
                ) {
                  setIsSessionExpired(message.remaining_seconds <= 0);
                  setDailyUsageError("");
                  return;
                }

                if (message.type === "session_expired") {
                  setIsSessionExpired(true);
                  stopVoiceSession(
                    typeof message.detail === "string"
                      ? message.detail
                      : "Your 4-hour daily chat limit with Mizu has ended. Come back tomorrow to continue.",
                  );
                  return;
                }

                if (message.type === "response") {
                  return;
                }

                if (message.type === "turn_complete") {
                  if (message.remaining_seconds === 0) {
                    setIsSessionExpired(true);
                    stopVoiceSession(
                      DAILY_VOICE_LIMIT_MESSAGE,
                    );
                  }
                  playbackStreamCompleteRef.current = true;
                  finishProgressivePlayback();
                  return;
                }

                if (message.type === "error") {
                  playbackStreamCompleteRef.current = true;
                  setError(
                    typeof message.detail === "string"
                      ? message.detail
                      : "Mizu could not process your voice.",
                  );
                  finishProgressivePlayback();
                }
              },
              onAudio: (audio) => {
                if (!firstAudioReceivedLoggedRef.current) {
                  firstAudioReceivedLoggedRef.current = true;
                  const turnStartedAt = voiceTurnStartedAtRef.current;
                  console.info(
                    `Mizu voice client first_audio_received_ms=${
                      turnStartedAt === null
                        ? "unknown"
                        : (performance.now() - turnStartedAt).toFixed(2)
                    } audio_bytes=${audio.byteLength}`,
                  );
                }
                void playWebSocketAudio(audio);
              },
              onClose: () => {
                voiceLiveSessionRef.current = null;
                interruptingRef.current = false;
                if (
                  mountedRef.current &&
                  sessionActiveRef.current &&
                  busyRef.current
                ) {
                  playbackStreamCompleteRef.current = true;
                  setError("Mizu's live connection closed. Please speak again.");
                  finishProgressivePlayback();
                }
              },
            },
          );
          console.info(
            `Mizu voice client live_connect_ms=${(
              performance.now() - connectionStartedAt
            ).toFixed(2)} result=connected`,
          );
        } catch (connectionError) {
          console.info(
            `Mizu voice client live_connect_ms=${(
              performance.now() - connectionStartedAt
            ).toFixed(2)} result=http_fallback`,
          );
          console.warn(
            "Mizu live voice connection unavailable; using HTTP fallback.",
            connectionError,
          );
          await streamVoiceAudio(conversationId, audioBlob, filename, {
            signal: controller.signal,
            onEvent: async (event) => {
              if (!mountedRef.current || !sessionActiveRef.current) return;

              if (event.type === "metadata") return;

              if (event.type === "complete") {
                if (event.remaining_seconds === 0) {
                  setIsSessionExpired(true);
                  stopVoiceSession(
                    DAILY_VOICE_LIMIT_MESSAGE,
                  );
                }
                if (!event.audio_available) {
                  const played = await speakWithBrowserFallback(event.reply);
                  if (controller.signal.aborted) return;

                  if (!played) {
                    setError(
                      "Mizu replied in text, but audio is temporarily unavailable.",
                    );
                  }
                }
                playbackStreamCompleteRef.current = true;
                finishProgressivePlayback();
                return;
              }

              if (event.type !== "audio") return;

              const audioReceivedAt = performance.now();
              if (!firstAudioReceivedLoggedRef.current) {
                firstAudioReceivedLoggedRef.current = true;
                const turnStartedAt = voiceTurnStartedAtRef.current;
                console.info(
                  `Mizu voice client first_audio_received_ms=${
                    turnStartedAt === null
                      ? "unknown"
                      : (audioReceivedAt - turnStartedAt).toFixed(2)
                  } audio_bytes=${Math.floor(event.audio.length * 3 / 4)}`,
                );
              }

              const playbackGeneration = playbackGenerationRef.current;

              let context = playbackContextRef.current;
              if (!context || context.state === "closed") {
                context = new AudioContext();
                playbackContextRef.current = context;
              }
              if (context.state === "suspended") await context.resume();

              if (!playbackAnalyserRef.current) {
                const analyser = context.createAnalyser();
                analyser.fftSize = 1024;
                analyser.smoothingTimeConstant = 0.72;
                analyser.connect(context.destination);
                playbackAnalyserRef.current = analyser;
              }

              const binary = atob(event.audio);
              const bytes = new Uint8Array(binary.length);
              for (let index = 0; index < binary.length; index++) {
                bytes[index] = binary.charCodeAt(index);
              }

              playbackDecodingRef.current += 1;
              try {
                const audioBuffer = await context.decodeAudioData(
                  bytes.buffer.slice(0),
                );

                if (
                  !mountedRef.current ||
                  !sessionActiveRef.current ||
                  playbackGeneration !== playbackGenerationRef.current
                ) {
                  return;
                }

                const source = context.createBufferSource();
                source.buffer = audioBuffer;
                source.connect(
                  playbackAnalyserRef.current ?? context.destination,
                );
                const previousAudioEnd = playbackNextTimeRef.current;
                const startAt = Math.max(
                  context.currentTime + 0.01,
                  previousAudioEnd,
                );
                if (previousAudioEnd > 0) {
                  console.info(
                    `Mizu voice client inter_chunk_gap_ms=${(
                      Math.max(0, startAt - previousAudioEnd) * 1000
                    ).toFixed(2)}`,
                  );
                }
                playbackNextTimeRef.current = startAt + audioBuffer.duration;
                playbackPendingRef.current += 1;
                playbackSourcesRef.current.add(source);
                source.onended = () => {
                  playbackSourcesRef.current.delete(source);
                  playbackPendingRef.current = Math.max(
                    0,
                    playbackPendingRef.current - 1,
                  );
                  finishProgressivePlayback();
                };
                playbackActiveRef.current = true;
                source.start(startAt);
                setMizuState("speaking");
                if (!firstAudioPlaybackLoggedRef.current) {
                  firstAudioPlaybackLoggedRef.current = true;
                  const turnStartedAt = voiceTurnStartedAtRef.current;
                  const now = performance.now();
                  console.info(
                    `Mizu voice client first_audio_playback_ms=${
                      turnStartedAt === null ? "unknown" : (now - turnStartedAt).toFixed(2)
                    } decode_and_schedule_ms=${(now - audioReceivedAt).toFixed(2)} ` +
                    `audio_bytes=${bytes.byteLength}`,
                  );
                }
              } finally {
                playbackDecodingRef.current = Math.max(
                  0,
                  playbackDecodingRef.current - 1,
                );
                finishProgressivePlayback();
              }
            },
          });

          if (!controller.signal.aborted) {
            playbackStreamCompleteRef.current = true;
            finishProgressivePlayback();
          }
          return;
        }
      }

      await voiceLiveSessionRef.current.sendAudio(
        audioBlob,
        filename,
        eterniaPageContext,
      );
    } catch (err) {
      if (
        controller.signal.aborted ||
        !mountedRef.current ||
        !sessionActiveRef.current
      ) {
        return;
      }

      setError(
        err instanceof Error
          ? err.message
          : "Mizu could not process your voice.",
      );
      if (
        err instanceof Error &&
        err.message.toLowerCase().includes("daily chat limit")
      ) {
        setIsSessionExpired(true);
        stopVoiceSession(DAILY_VOICE_LIMIT_MESSAGE);
        return;
      }
      playbackStreamCompleteRef.current = true;
      busyRef.current = false;
      setMizuState("listening");
    } finally {
      if (streamAbortControllerRef.current === controller) {
        streamAbortControllerRef.current = null;
      }
    }
  }

  function toggleVoiceSession() {
    if (sessionActiveRef.current) {
      stopVoiceSession();
    } else {
      void startVoiceSession();
    }
  }

  const stateLabel: Record<MizuState, string> = {
    idle: "Ready to talk",
    listening: "Listening",
    thinking: "Mizu is thinking",
    speaking: "Mizu is speaking",
  };
  const statusText = isInitializing
    ? "Preparing your experience"
    : isLoadingDailyUsage
      ? "Checking daily chat availability"
      : dailyUsageError
        ? "Daily chat availability unknown"
        : isSessionExpired
          ? "Daily chat limit reached"
          : !conversationId
            ? "Connection unavailable"
            : stateLabel[mizuState];
  const descriptionText = isSessionExpired
    ? DAILY_VOICE_LIMIT_MESSAGE
    : dailyUsageError
      ? "Please retry the daily limit check before starting a voice session."
      : isSessionActive
        ? mizuState === "thinking"
          ? "Give me a moment. I'm thinking."
          : mizuState === "speaking"
            ? "I'm speaking. You can interrupt me."
            : "Speak naturally. I'm listening and ready to respond."
        : "Start a conversation with me. Just speak, and I'll respond.";

  return (
    <main
      ref={screenRef}
      className={`mizu-screen ${isCompact ? "compact" : "expanded"}`}
    >
      {showOnboarding && user && (
        <OnboardingModal
          userId={user.id}
          displayName={displayName}
          onComplete={() => setShowOnboarding(false)}
        />
      )}

      <button
        type="button"
        className="mizu-window-toggle"
        onClick={() => setIsCompact((current) => !current)}
        aria-label={isCompact ? "Expand Mizu" : "Minimize Mizu"}
        title={isCompact ? "Expand Mizu" : "Minimize Mizu"}
      >
        {isCompact ? "↗" : "−"}
      </button>

      <header className="mizu-brand">
        <div className="mizu-brand-name">
          MIZU<span>.</span>
        </div>
        <div className="mizu-brand-caption">YOUR AI COMPANION</div>

      </header>

      {!showOnboarding &&
        memoryConsent &&
        !memoryConsent.decided && (
          <MemoryConsentModal
            onSaved={(updatedConsent) => {
              setMemoryConsent(updatedConsent);
            }}
          />
        )}

      <style>{`
        .mizu-voice-visual {
          width: min(72vw, 360px);
          aspect-ratio: 1;
          display: grid;
          place-items: center;
          position: relative;
          margin: 0 auto 2rem;
          isolation: isolate;
        }
        .mizu-voice-orb {
          width: 54%;
          aspect-ratio: 1;
          border-radius: 50%;
          position: relative;
          background: radial-gradient(circle at 34% 28%, #ffffff 0%, #f3edff 9%, #c4b5fd 30%, #8b5cf6 54%, #5b21b6 78%, #2e1065 100%);
          box-shadow: 0 0 30px rgba(124, 58, 237, .24), 0 0 70px rgba(91, 33, 182, .14), inset -15px -18px 30px rgba(46, 16, 101, .24), inset 10px 12px 24px rgba(255,255,255,.72);
          transition: transform .35s ease, filter .35s ease;
          animation: mizu-orb-float 5s ease-in-out infinite;
        }
        .mizu-voice-orb::before, .mizu-voice-orb::after {
          content: "";
          position: absolute;
          inset: -17%;
          border-radius: 50%;
          border: 1px solid rgba(124, 58, 237, .22);
          transform: rotateX(68deg) rotateZ(-22deg);
          animation: mizu-orb-ring 9s linear infinite;
        }
        .mizu-voice-orb::after {
          inset: -29%;
          border-color: rgba(91, 33, 182, .16);
          transform: rotateX(68deg) rotateZ(38deg);
          animation-duration: 13s;
          animation-direction: reverse;
        }
        .mizu-voice-visual.listening .mizu-voice-orb { transform: scale(1.05); filter: saturate(1.12); }
        .mizu-voice-visual.thinking .mizu-voice-orb { animation-duration: 1.8s; filter: brightness(1.04) saturate(1.15); }
        .mizu-voice-visual.speaking .mizu-voice-orb { animation-duration: 1.1s; transform: scale(1.09); filter: brightness(1.08) saturate(1.2); }
        .mizu-voice-orb-core {
          position: absolute;
          inset: 19%;
          border-radius: 50%;
          background: radial-gradient(circle at 35% 30%, rgba(255,255,255,.92), rgba(221,214,254,.34) 38%, rgba(124,58,237,.08) 72%);
          filter: blur(2px);
        }
        .mizu-voice-ripple {
          position: absolute;
          inset: 5%;
          border-radius: 50%;
          border: 1px solid rgba(124, 58, 237, .16);
          animation: mizu-ripple 3.2s ease-out infinite;
        }
        .mizu-voice-visual.speaking .mizu-voice-ripple,
        .mizu-voice-visual.listening .mizu-voice-ripple { animation-duration: 1.5s; }
        .mizu-voice-ripple:nth-child(2) { animation-delay: 1.6s; }
        @keyframes mizu-orb-float { 0%,100% { translate: 0 0; } 50% { translate: 0 -9px; } }
        @keyframes mizu-orb-ring { to { rotate: 360deg; } }
        @keyframes mizu-ripple { 0% { transform: scale(.72); opacity: .65; } 100% { transform: scale(1.45); opacity: 0; } }
        @media (prefers-reduced-motion: reduce) {
          .mizu-voice-orb, .mizu-voice-orb::before, .mizu-voice-orb::after, .mizu-ripple { animation: none !important; }
        }
      `}</style>

      <section className="mizu-experience">
        <div className={`mizu-voice-visual ${mizuState}`} aria-hidden="true">
          <div className="mizu-voice-ripple" />
          <div className="mizu-voice-ripple" />
          <div className="mizu-voice-orb">
            <div className="mizu-voice-orb-core" />
          </div>
        </div>

        <h1 className="mizu-heading">I’m Mizu.</h1>

        <div className={`mizu-status ${mizuState}`} aria-live="polite">
          <span className="mizu-status-indicator" />
          <span>{statusText}</span>
        </div>

        <p className="mizu-description">{descriptionText}</p>

        {dailyUsageError && (
          <button
            type="button"
            className="mizu-session-button speak"
            onClick={() => {
              setDailyUsageError("");
              setIsLoadingDailyUsage(true);
              void getDailyVoiceUsage()
                .then((usage) => {
                  const remaining = Math.max(
                    0,
                    Math.floor(usage.remaining_seconds),
                  );
                  setIsSessionExpired(
                    usage.is_limit_reached || remaining === 0,
                  );
                })
                .catch((retryError) => {
                  console.error(
                    "Unable to retry daily Mizu voice usage:",
                    retryError,
                  );
                  setDailyUsageError(
                    "Daily chat availability could not be checked. Try again.",
                  );
                })
                .finally(() => setIsLoadingDailyUsage(false));
            }}
          >
            Retry daily limit check
          </button>
        )}

        <button
          className={`mizu-session-button ${
            isSessionActive ? "stop" : "speak"
          }`}
          onClick={toggleVoiceSession}
          disabled={
            isInitializing ||
            isLoadingDailyUsage ||
            Boolean(dailyUsageError) ||
            !conversationId ||
            isSessionExpired
          }
          aria-label={
            isSessionActive ? "Stop session" : "Start speaking with Mizu"
          }
          title={isSessionActive ? "Stop session" : "Speak with Mizu"}
        >
          {isSessionActive ? (
            <>
              <span className="mizu-stop-icon" aria-hidden="true" />
              Stop Session
            </>
          ) : (
            <>
              <svg
                className="mizu-mic-icon"
                viewBox="0 0 24 24"
                fill="none"
                aria-hidden="true"
              >
                <rect
                  x="9"
                  y="2"
                  width="6"
                  height="13"
                  rx="3"
                  stroke="currentColor"
                  strokeWidth="2"
                />
                <path
                  d="M5 11a7 7 0 0 0 14 0M12 18v4m-4 0h8"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                />
              </svg>
              Speak
            </>
          )}
        </button>

        {error && (
          <p className="mizu-error" role="alert">
            {error}
          </p>
        )}

      </section>

      <footer className="mizu-footer">
        <span />
        POWERED BY ETERNIA
        <span />
      </footer>
    </main>
  );
}