import {
  useEffect,
  useRef,
  useState,
  type CSSProperties,
} from "react";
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
  const [, setIsRecording] = useState(false);
  const [isExpanded, setIsExpanded] = useState(false);
  const screenRef = useRef<HTMLElement | null>(null);
  const [isSessionExpired, setIsSessionExpired] = useState(false);
  const [isLoadingDailyUsage, setIsLoadingDailyUsage] = useState(true);
  const [dailyUsageError, setDailyUsageError] = useState("");

  useEffect(() => {
    const screen = screenRef.current;
    if (!screen) return;

    const emitBounds = () => {
      const { width, height } = screen.getBoundingClientRect();
      notifyEterniaWidgetState({
        compact: !isExpanded,
        width: Math.round(width),
        height: Math.round(height),
      });
    };

    const frame = window.requestAnimationFrame(emitBounds);
    const observer =
      typeof ResizeObserver !== "undefined"
        ? new ResizeObserver(() => emitBounds())
        : null;
    observer?.observe(screen);

    return () => {
      window.cancelAnimationFrame(frame);
      observer?.disconnect();
    };
  }, [isExpanded]);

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

  useEffect(() => {
    if (!user?.id) {
      setShowOnboarding(false);
      return;
    }

    try {
      const saved = localStorage.getItem(`saara_onboarding_${user.id}`);
      const completed = saved ? JSON.parse(saved)?.completed === true : false;
      setShowOnboarding(!completed);
    } catch {
      setShowOnboarding(true);
    }
  }, [user?.id]);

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
            err instanceof Error ? err.message : "Unable to initialize Mizu.",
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
  }, [user?.id]);

  function clearInactivityTimer() {
    if (inactivityTimerRef.current !== null) {
      clearTimeout(inactivityTimerRef.current);
      inactivityTimerRef.current = null;
    }
  }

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

          if (now - silenceStartRef.current >= SPEECH_END_SILENCE_MS) {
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
                      : DAILY_VOICE_LIMIT_MESSAGE,
                  );
                  return;
                }

                if (message.type === "response") {
                  return;
                }

                if (message.type === "turn_complete") {
                  if (message.remaining_seconds === 0) {
                    setIsSessionExpired(true);
                    stopVoiceSession(DAILY_VOICE_LIMIT_MESSAGE);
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
                  stopVoiceSession(DAILY_VOICE_LIMIT_MESSAGE);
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
                  } audio_bytes=${Math.floor((event.audio.length * 3) / 4)}`,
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
    ? "Preparing your space"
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
            ? "I'm speaking. You can interrupt me anytime."
            : "Speak naturally. I'm listening and right here with you."
        : "Your always-available wellbeing companion for late-night overthinking, emotion, and gentle guidance.";

  const shellStyle: CSSProperties = isExpanded
    ? {
        width: "100vw",
        height: "100vh",
      }
    : {
        width: "min(360px, 100%)",
        height: "min(540px, 100%)",
      };

  return (
    <main
      ref={screenRef}
      style={shellStyle}
      className={`eternia-mizu-shell ${isExpanded ? "expanded" : "compact"} ${mizuState}`}
    >
      {showOnboarding && user && (
        <OnboardingModal
          userId={user.id}
          displayName={displayName}
          onComplete={() => setShowOnboarding(false)}
        />
      )}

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
        .eternia-mizu-shell {
          --et-bg-top: #9d8fc7;
          --et-bg-mid: #e6dff5;
          --et-bg-bottom: #fbf9ff;
          --et-card-night: #18112d;
          --et-ink: #1e1930;
          --et-ink-muted: #5a5272;
          --et-gold: #f3c64f;
          --et-gold-hover: #f7d26d;

          position: relative;
          width: 100%;
          height: 100%;
          min-width: 300px;
          min-height: 410px;
          max-width: 100%;
          max-height: 100%;
          box-sizing: border-box;
          font-family: "Plus Jakarta Sans", "Inter", system-ui, -apple-system, sans-serif;
          color: var(--et-ink);
          background:
            radial-gradient(120% 75% at 50% 0%, rgba(138, 118, 194, 0.55) 0%, rgba(226, 217, 246, 0.55) 48%, rgba(251, 249, 255, 0.98) 100%),
            linear-gradient(180deg, var(--et-bg-top) 0%, var(--et-bg-mid) 45%, var(--et-bg-bottom) 100%);
          display: flex;
          flex-direction: column;
          justify-content: space-between;
          align-items: center;
          padding: 0.75rem 0.85rem 0.7rem;
          border-radius: 22px;
          border: 1px solid rgba(255, 255, 255, 0.92);
          box-shadow:
            0 18px 42px rgba(24, 17, 45, 0.22),
            0 4px 12px rgba(24, 17, 45, 0.08);
          overflow: hidden;
          isolation: isolate;
          transition: width 0.22s ease, height 0.22s ease, padding 0.22s ease;
        }

        .eternia-mizu-shell.expanded {
          position: fixed;
          inset: 0;
          z-index: 9999;
          width: 100vw;
          height: 100vh;
          max-width: 100vw;
          max-height: 100vh;
          padding: 1.25rem 1.5rem 1.1rem;
          border-radius: 0;
          border: none;
          box-shadow: none;
        }

        .eternia-mizu-wave {
          position: absolute;
          inset: -10% -20% auto -20%;
          height: 58%;
          background:
            radial-gradient(ellipse at 30% 40%, rgba(243, 198, 79, 0.24), transparent 62%),
            radial-gradient(ellipse at 72% 30%, rgba(167, 139, 250, 0.28), transparent 60%);
          filter: blur(18px);
          pointer-events: none;
          z-index: 0;
        }

        .eternia-mizu-topbar {
          position: relative;
          z-index: 2;
          width: 100%;
          max-width: 440px;
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 0.4rem;
          padding: 0.4rem 0.5rem 0.4rem 0.75rem;
          background: rgba(255, 255, 255, 0.88);
          backdrop-filter: blur(14px);
          -webkit-backdrop-filter: blur(14px);
          border: 1px solid rgba(255, 255, 255, 0.94);
          border-radius: 999px;
          box-shadow: 0 8px 24px rgba(46, 28, 92, 0.08);
          flex-shrink: 0;
        }

        .eternia-mizu-shell.expanded .eternia-mizu-topbar,
        .eternia-mizu-shell.expanded .eternia-mizu-card {
          max-width: 680px;
        }

        .eternia-mizu-brand {
          display: inline-flex;
          align-items: center;
          gap: 0.42rem;
          min-width: 0;
          font-weight: 700;
          font-size: 0.9rem;
          letter-spacing: -0.01em;
          color: var(--et-ink);
        }

        .eternia-mizu-infinity {
          width: 22px;
          height: 22px;
          flex-shrink: 0;
          border-radius: 999px;
          background: linear-gradient(135deg, #241942, #5b3fa6);
          color: var(--et-gold);
          display: grid;
          place-items: center;
          font-size: 0.78rem;
          font-weight: 800;
        }

        .eternia-mizu-brand-sub {
          font-size: 0.68rem;
          font-weight: 600;
          color: var(--et-ink-muted);
          padding: 0.14rem 0.48rem;
          border-radius: 999px;
          background: rgba(139, 104, 199, 0.12);
          white-space: nowrap;
        }

        .eternia-mizu-resize-btn {
          width: 28px;
          height: 28px;
          flex-shrink: 0;
          border-radius: 999px;
          border: 1px solid rgba(139, 104, 199, 0.22);
          background: #ffffff;
          color: var(--et-ink);
          font-size: 0.85rem;
          font-weight: 700;
          line-height: 1;
          display: grid;
          place-items: center;
          cursor: pointer;
          transition: transform 0.16s ease, background-color 0.16s ease;
        }

        .eternia-mizu-resize-btn:hover {
          background: #f4effd;
          transform: scale(1.05);
        }

        .eternia-mizu-card {
          position: relative;
          z-index: 2;
          width: 100%;
          max-width: 440px;
          flex: 1 1 auto;
          min-height: 0;
          margin: 0.55rem 0;
          padding: 0.85rem 0.85rem 0.9rem;
          border-radius: 20px;
          background: rgba(255, 255, 255, 0.9);
          backdrop-filter: blur(16px);
          -webkit-backdrop-filter: blur(16px);
          border: 1px solid rgba(255, 255, 255, 0.96);
          box-shadow: 0 16px 38px rgba(34, 24, 59, 0.1);
          display: flex;
          flex-direction: column;
          justify-content: center;
          align-items: center;
          text-align: center;
          overflow-y: auto;
        }

        .eternia-mizu-shell.expanded .eternia-mizu-card {
          padding: 1.15rem 1.1rem;
          border-radius: 24px;
        }

        .eternia-mizu-eyebrow {
          display: inline-flex;
          align-items: center;
          gap: 0.35rem;
          padding: 0.24rem 0.65rem;
          border-radius: 999px;
          background: #ffffff;
          border: 1px solid rgba(139, 104, 199, 0.2);
          font-size: 0.62rem;
          font-weight: 700;
          letter-spacing: 0.07em;
          text-transform: uppercase;
          color: #4b3f6b;
          margin-bottom: 0.65rem;
        }

        .eternia-mizu-eyebrow-spark {
          color: #e5a91a;
          font-size: 0.78rem;
        }

        .eternia-mizu-stage {
          position: relative;
          width: clamp(104px, 24vh, 136px);
          aspect-ratio: 1;
          display: grid;
          place-items: center;
          margin: 0 auto 0.55rem;
          flex-shrink: 0;
        }

        .eternia-mizu-shell.expanded .eternia-mizu-stage {
          width: clamp(132px, 34vw, 176px);
          margin-bottom: 0.75rem;
        }

        .eternia-mizu-halo {
          position: absolute;
          inset: -7%;
          border-radius: 50%;
          border: 1.5px solid rgba(243, 198, 79, 0.45);
          box-shadow: 0 0 24px rgba(139, 104, 199, 0.26);
          animation: et-mizu-halo 3.6s ease-in-out infinite;
          pointer-events: none;
        }

        .eternia-mizu-halo.second {
          inset: -14%;
          border-color: rgba(139, 104, 199, 0.24);
          animation-delay: 1.4s;
        }

        .eternia-mizu-shell.listening .eternia-mizu-halo {
          border-color: rgba(139, 104, 199, 0.7);
          animation-duration: 1.8s;
        }

        .eternia-mizu-shell.speaking .eternia-mizu-halo {
          border-color: rgba(243, 198, 79, 0.88);
          animation-duration: 1.3s;
        }

        .eternia-mizu-medallion {
          position: relative;
          width: 100%;
          height: 100%;
          border-radius: 50%;
          overflow: hidden;
          background:
            radial-gradient(circle at 75% 22%, rgba(243, 198, 79, 0.28) 0%, transparent 32%),
            radial-gradient(circle at 30% 20%, #372863 0%, #1d1536 58%, #120c24 100%);
          border: 2.5px solid rgba(255, 255, 255, 0.94);
          box-shadow: 0 12px 28px rgba(24, 17, 45, 0.26);
          transition: transform 0.28s ease, box-shadow 0.28s ease;
        }

        .eternia-mizu-shell.listening .eternia-mizu-medallion {
          transform: scale(1.03);
        }

        .eternia-mizu-shell.speaking .eternia-mizu-medallion {
          transform: scale(1.05);
          box-shadow:
            0 14px 32px rgba(24, 17, 45, 0.32),
            0 0 0 4px rgba(243, 198, 79, 0.32);
        }

        .eternia-mizu-avatar {
          width: 100%;
          height: 100%;
          display: block;
          transform-origin: 50% 65%;
          animation: et-mizu-idle 4.2s ease-in-out infinite;
        }

        .eternia-mizu-shell.listening .eternia-mizu-avatar {
          transform: translateY(-2px) rotate(-1.4deg);
          animation: none;
        }

        .eternia-mizu-shell.thinking .eternia-mizu-avatar {
          animation: et-mizu-think 1.7s ease-in-out infinite;
        }

        .eternia-mizu-shell.speaking .eternia-mizu-avatar {
          animation: et-mizu-speak-nod 0.56s ease-in-out infinite;
        }

        .et-mizu-eyes {
          transform-box: fill-box;
          transform-origin: center;
          animation: et-mizu-blink 4.8s infinite;
        }

        .et-mizu-mouth {
          transform-box: fill-box;
          transform-origin: center;
          transition: transform 0.12s ease;
        }

        .eternia-mizu-shell.speaking .et-mizu-mouth {
          animation: et-mizu-lip-loop 0.21s ease-in-out infinite alternate;
        }

        .et-mizu-star {
          animation: et-mizu-twinkle 2.8s ease-in-out infinite;
        }

        .et-mizu-star.s2 {
          animation-delay: 1.1s;
        }

        .eternia-mizu-title {
          margin: 0 0 0.35rem;
          font-size: 1.12rem;
          font-weight: 800;
          letter-spacing: -0.025em;
          line-height: 1.15;
          color: var(--et-ink);
        }

        .eternia-mizu-shell.expanded .eternia-mizu-title {
          font-size: clamp(1.25rem, 3.6vw, 1.56rem);
        }

        .eternia-mizu-status-pill {
          display: inline-flex;
          align-items: center;
          gap: 0.4rem;
          padding: 0.24rem 0.7rem;
          border-radius: 999px;
          background: #f5f1fc;
          border: 1px solid rgba(139, 104, 199, 0.22);
          font-size: 0.74rem;
          font-weight: 700;
          color: #3e2f63;
          margin-bottom: 0.45rem;
        }

        .eternia-mizu-status-dot {
          width: 7px;
          height: 7px;
          border-radius: 50%;
          background: #9c8ec4;
        }

        .eternia-mizu-status-pill.listening .eternia-mizu-status-dot {
          background: #7c3aed;
          box-shadow: 0 0 0 4px rgba(124, 58, 237, 0.18);
        }

        .eternia-mizu-status-pill.thinking .eternia-mizu-status-dot {
          background: #8b68c7;
          animation: et-mizu-pulse 1s ease-in-out infinite;
        }

        .eternia-mizu-status-pill.speaking .eternia-mizu-status-dot {
          background: #eab308;
          box-shadow: 0 0 0 4px rgba(243, 198, 79, 0.28);
        }

        .eternia-mizu-desc {
          margin: 0 0 0.7rem;
          max-width: 33ch;
          font-size: 0.76rem;
          line-height: 1.45;
          color: var(--et-ink-muted);
        }

        .eternia-mizu-shell.expanded .eternia-mizu-desc {
          font-size: 0.82rem;
          margin-bottom: 0.85rem;
        }

        .eternia-mizu-cta {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          gap: 0.5rem;
          min-width: 168px;
          padding: 0.7rem 1.3rem;
          border-radius: 999px;
          border: none;
          font-family: inherit;
          font-size: 0.86rem;
          font-weight: 700;
          cursor: pointer;
          transition: transform 0.18s ease, box-shadow 0.18s ease, background-color 0.18s ease;
        }

        .eternia-mizu-cta.speak {
          background: var(--et-gold);
          color: #1e1930;
          box-shadow: 0 8px 20px rgba(243, 198, 79, 0.34);
        }

        .eternia-mizu-cta.speak:hover:not(:disabled) {
          background: var(--et-gold-hover);
          transform: translateY(-1px);
        }

        .eternia-mizu-cta.stop {
          background: #241942;
          color: #ffffff;
          box-shadow: 0 8px 20px rgba(36, 25, 66, 0.24);
        }

        .eternia-mizu-cta.stop:hover:not(:disabled) {
          background: #312358;
          transform: translateY(-1px);
        }

        .eternia-mizu-cta:disabled {
          opacity: 0.55;
          cursor: not-allowed;
          box-shadow: none;
        }

        .eternia-mizu-mic-icon {
          width: 16px;
          height: 16px;
        }

        .eternia-mizu-stop-square {
          width: 10px;
          height: 10px;
          border-radius: 3px;
          background: var(--et-gold);
        }

        .eternia-mizu-trust {
          margin-top: 0.75rem;
          padding: 0.36rem 0.75rem;
          border-radius: 999px;
          background: #ffffff;
          border: 1px solid rgba(139, 104, 199, 0.18);
          display: inline-flex;
          flex-wrap: wrap;
          justify-content: center;
          align-items: center;
          gap: 0.55rem;
          font-size: 0.66rem;
          font-weight: 600;
          color: #463c63;
        }

        .eternia-mizu-shell.compact .eternia-mizu-trust {
          display: none;
        }

        .eternia-mizu-trust-item {
          display: inline-flex;
          align-items: center;
          gap: 0.25rem;
        }

        .eternia-mizu-error {
          margin: 0.6rem 0 0;
          padding: 0.45rem 0.7rem;
          border-radius: 12px;
          background: #fef2f2;
          border: 1px solid #fecaca;
          color: #991b1b;
          font-size: 0.74rem;
          font-weight: 600;
        }

        .eternia-mizu-footer {
          position: relative;
          z-index: 2;
          max-width: 100%;
          box-sizing: border-box;
          padding: 0.32rem 0.75rem;
          border-radius: 999px;
          background: #18112d;
          color: rgba(255, 255, 255, 0.88);
          font-size: 0.62rem;
          font-weight: 700;
          letter-spacing: 0.06em;
          text-transform: uppercase;
          display: inline-flex;
          align-items: center;
          justify-content: center;
          gap: 0.4rem;
          text-align: center;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
          flex-shrink: 0;
        }

        .eternia-mizu-footer-dot {
          width: 6px;
          height: 6px;
          flex-shrink: 0;
          border-radius: 50%;
          background: var(--et-gold);
        }

        @keyframes et-mizu-idle {
          0%, 100% { transform: translateY(0px); }
          50% { transform: translateY(-3px); }
        }

        @keyframes et-mizu-think {
          0%, 100% { transform: translateY(0px) rotate(0deg); }
          50% { transform: translateY(-2px) rotate(2deg); }
        }

        @keyframes et-mizu-speak-nod {
          0%, 100% { transform: translateY(0px) rotate(0deg); }
          50% { transform: translateY(-2.5px) rotate(-1.2deg); }
        }

        @keyframes et-mizu-blink {
          0%, 93%, 100% { transform: scaleY(1); }
          96.5% { transform: scaleY(0.08); }
        }

        @keyframes et-mizu-lip-loop {
          0% { transform: scaleX(0.9) scaleY(0.45); }
          100% { transform: scaleX(1.16) scaleY(1.5); }
        }

        @keyframes et-mizu-halo {
          0%, 100% { transform: scale(0.98); opacity: 0.75; }
          50% { transform: scale(1.04); opacity: 0.35; }
        }

        @keyframes et-mizu-twinkle {
          0%, 100% { opacity: 0.95; transform: scale(1); }
          50% { opacity: 0.35; transform: scale(0.75); }
        }

        @keyframes et-mizu-pulse {
          0%, 100% { opacity: 1; transform: scale(1); }
          50% { opacity: 0.45; transform: scale(0.8); }
        }

        @media (prefers-reduced-motion: reduce) {
          .eternia-mizu-halo,
          .eternia-mizu-avatar,
          .et-mizu-eyes,
          .et-mizu-mouth,
          .et-mizu-star,
          .eternia-mizu-status-dot {
            animation: none !important;
          }
        }
      `}</style>

      <div className="eternia-mizu-wave" aria-hidden="true" />

      <header className="eternia-mizu-topbar">
        <div className="eternia-mizu-brand">
          <span className="eternia-mizu-infinity" aria-hidden="true">
            ∞
          </span>
          <span>Mizu</span>
          <span className="eternia-mizu-brand-sub">by Eternia</span>
        </div>

        <button
          type="button"
          className="eternia-mizu-resize-btn"
          onClick={() => setIsExpanded((current) => !current)}
          aria-label={isExpanded ? "Shrink chat window" : "Expand chat window"}
          title={isExpanded ? "Chat window size" : "Full screen"}
        >
          {isExpanded ? "↙" : "↗"}
        </button>
      </header>

      <section className="eternia-mizu-card">
        <div className="eternia-mizu-eyebrow">
          <span className="eternia-mizu-eyebrow-spark" aria-hidden="true">
            ✦
          </span>
          <span>Your Safe Voice Sanctuary</span>
        </div>

        <div className="eternia-mizu-stage" aria-hidden="true">
          <div className="eternia-mizu-halo" />
          <div className="eternia-mizu-halo second" />

          <div className="eternia-mizu-medallion">
            <svg
              className="eternia-mizu-avatar"
              viewBox="0 0 200 200"
              fill="none"
            >
              <path
                d="M150 28 C142 33, 140 44, 146 52 C151 58, 160 60, 167 56 C160 64, 147 64, 140 56 C133 48, 134 35, 143 29 C145 28, 148 28, 150 28 Z"
                fill="#F3C64F"
                opacity="0.9"
              />
              <circle
                className="et-mizu-star"
                cx="42"
                cy="42"
                r="2.2"
                fill="#FDE68A"
              />
              <circle
                className="et-mizu-star s2"
                cx="166"
                cy="82"
                r="2"
                fill="#E9D5FF"
              />
              <circle
                className="et-mizu-star"
                cx="32"
                cy="92"
                r="1.7"
                fill="#F3C64F"
              />

              <path
                d="M14 134 C54 114, 142 146, 188 112"
                stroke="#F3C64F"
                strokeWidth="2.5"
                strokeOpacity="0.55"
                strokeLinecap="round"
              />

              <path
                d="M46 112 C42 52, 158 52, 154 112 C158 142, 146 164, 134 170 L66 170 C54 164, 42 142, 46 112 Z"
                fill="#4A2E2B"
              />

              <path
                d="M36 196 C46 154, 154 154, 164 196 Z"
                fill="#9E86D8"
              />
              <path
                d="M72 158 C84 172, 116 172, 128 158"
                stroke="#DDD6FE"
                strokeWidth="3"
                strokeLinecap="round"
              />

              <rect x="89" y="132" width="22" height="24" rx="10" fill="#F8D7C4" />

              <path
                d="M50 96 C50 56, 150 56, 150 96"
                stroke="#3B4D8C"
                strokeWidth="8"
                strokeLinecap="round"
              />

              <ellipse cx="100" cy="102" rx="40" ry="44" fill="#FDE6D8" />

              <ellipse cx="74" cy="113" rx="6.5" ry="3.4" fill="#F49FB6" opacity="0.55" />
              <ellipse cx="126" cy="113" rx="6.5" ry="3.4" fill="#F49FB6" opacity="0.55" />

              <path
                d="M58 96 C60 58, 140 58, 142 96 C130 78, 114 74, 98 85 C85 75, 69 80, 58 96 Z"
                fill="#5B3934"
              />

              <rect x="44" y="88" width="16" height="34" rx="8" fill="#2E3F7F" />
              <rect x="48" y="93" width="6" height="24" rx="3" fill="#6378C4" />
              <rect x="140" y="88" width="16" height="34" rx="8" fill="#2E3F7F" />
              <rect x="146" y="93" width="6" height="24" rx="3" fill="#6378C4" />

              <path
                d="M75 93 Q83 90 90 93"
                stroke="#4A2E2B"
                strokeWidth="2.4"
                strokeLinecap="round"
              />
              <path
                d="M110 93 Q117 90 125 93"
                stroke="#4A2E2B"
                strokeWidth="2.4"
                strokeLinecap="round"
              />

              <g className="et-mizu-eyes">
                <circle cx="83" cy="103" r="5" fill="#241942" />
                <circle cx="84.8" cy="101.2" r="1.7" fill="#FFFFFF" />
                <circle cx="117" cy="103" r="5" fill="#241942" />
                <circle cx="118.8" cy="101.2" r="1.7" fill="#FFFFFF" />
              </g>

              <ellipse
                className="et-mizu-mouth"
                cx="100"
                cy="124"
                rx="7.5"
                ry="3.6"
                fill="#C85A72"
              />
            </svg>
          </div>
        </div>

        <h1 className="eternia-mizu-title">Talk. Share. Feel Heard.</h1>

        <div className={`eternia-mizu-status-pill ${mizuState}`} aria-live="polite">
          <span className="eternia-mizu-status-dot" />
          <span>{statusText}</span>
        </div>

        <p className="eternia-mizu-desc">{descriptionText}</p>

        {dailyUsageError && (
          <button
            type="button"
            className="eternia-mizu-cta speak"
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
          className={`eternia-mizu-cta ${isSessionActive ? "stop" : "speak"}`}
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
              <span className="eternia-mizu-stop-square" aria-hidden="true" />
              End Voice Session
            </>
          ) : (
            <>
              <svg
                className="eternia-mizu-mic-icon"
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
                  strokeWidth="2.1"
                />
                <path
                  d="M5 11a7 7 0 0 0 14 0M12 18v4m-4 0h8"
                  stroke="currentColor"
                  strokeWidth="2.1"
                  strokeLinecap="round"
                />
              </svg>
              Talk with Mizu
            </>
          )}
        </button>

        <div className="eternia-mizu-trust" aria-hidden="true">
          <span className="eternia-mizu-trust-item">🛡️ 100% Anonymous</span>
          <span className="eternia-mizu-trust-item">✦ DPDP Compliant</span>
          <span className="eternia-mizu-trust-item">🔒 AES-256 Encrypted</span>
        </div>

        {error && (
          <p className="eternia-mizu-error" role="alert">
            {error}
          </p>
        )}
      </section>

      <footer className="eternia-mizu-footer">
        <span className="eternia-mizu-footer-dot" />
        <span>
          {isExpanded ? "Powered by Eternia • 24/7 Safe Space" : "Powered by Eternia"}
        </span>
      </footer>
    </main>
  );
}