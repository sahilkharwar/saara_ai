import { useEffect, useRef } from "react";

import {
  CubismFramework,
  Option,
} from "@framework/live2dcubismframework";

import * as LAppDefine from "./demo/lappdefine";
import { LAppPal } from "./demo/lapppal";
import { LAppSubdelegate } from "./demo/lappsubdelegate";

let cubismInitialized = false;

function initializeCubism(): void {
  if (cubismInitialized) return;

  LAppPal.updateTime();

  const option = new Option();
  option.logFunction = LAppPal.printMessage;
  option.loggingLevel = LAppDefine.CubismLoggingLevel;

  CubismFramework.startUp(option);
  CubismFramework.initialize();

  cubismInitialized = true;
}

interface Live2DCanvasProps {
  className?: string;
  isSpeaking?: boolean;
  useSyntheticLipSync?: boolean;
  audioAnalyserRef?: {
    current: AnalyserNode | null;
  };
}

export default function Live2DCanvas({
  className = "",
  isSpeaking = false,
  useSyntheticLipSync = false,
  audioAnalyserRef,
}: Live2DCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const speakingRef = useRef(isSpeaking);
  const syntheticLipSyncRef = useRef(useSyntheticLipSync);

  useEffect(() => {
    speakingRef.current = isSpeaking;
  }, [isSpeaking]);

  useEffect(() => {
    syntheticLipSyncRef.current = useSyntheticLipSync;
  }, [useSyntheticLipSync]);

  useEffect(() => {
    const canvas = canvasRef.current;

    if (!canvas) return;

    let disposed = false;
    let animationFrame = 0;
    let subdelegate: LAppSubdelegate | null = null;

    const audioData = new Uint8Array(2048);
    let smoothedMouthOpen = 0;

    try {
      initializeCubism();

      subdelegate = new LAppSubdelegate();

      if (!subdelegate.initialize(canvas)) {
        throw new Error("Live2D WebGL initialization failed.");
      }

      const render = () => {
        if (disposed || !subdelegate) return;

        const manager = subdelegate.getLive2DManager();
        const model = manager?._models?.[0];

        if (model) {
          const analyser = audioAnalyserRef?.current;
          let targetMouthOpen = 0;

          if (
            speakingRef.current &&
            analyser &&
            !syntheticLipSyncRef.current
          ) {
            analyser.getByteTimeDomainData(audioData);

            let sum = 0;

            for (let i = 0; i < audioData.length; i++) {
              const sample = (audioData[i] - 128) / 128;
              sum += sample * sample;
            }

            const rms = Math.sqrt(sum / audioData.length);

            // Ignore low-level background noise.
            const threshold = 0.015;
            const sensitivity = 12;

            targetMouthOpen = Math.max(
              0,
              Math.min(1, (rms - threshold) * sensitivity),
            );
          } else if (speakingRef.current) {
            // Browser speech synthesis does not expose audio samples. Use a
            // subtle fallback movement only while that fallback is speaking.
            const phase = performance.now() / 1000;
            targetMouthOpen =
              0.12 + Math.max(0, Math.sin(phase * 15)) * 0.3;
          }

          const easing = targetMouthOpen > smoothedMouthOpen ? 0.45 : 0.3;
          smoothedMouthOpen +=
            (targetMouthOpen - smoothedMouthOpen) * easing;

          if (!speakingRef.current && smoothedMouthOpen < 0.01) {
            smoothedMouthOpen = 0;
          }

          model.setMouthOpen(smoothedMouthOpen);
        }

        subdelegate.update();

        animationFrame = window.requestAnimationFrame(render);
      };

      render();
    } catch (error) {
      console.error(
        "[Saara Live2D] Initialization failed:",
        error,
      );
    }

    return () => {
      disposed = true;

      if (animationFrame) {
        window.cancelAnimationFrame(animationFrame);
      }

      if (subdelegate) {
        try {
          subdelegate.release();
        } catch (error) {
          console.error(
            "[Saara Live2D] Cleanup failed:",
            error,
          );
        }
      }
    };
  }, [audioAnalyserRef]);

  return (
    <canvas
      ref={canvasRef}
      className={className}
      aria-label="Saara Live2D character"
      style={{
        display: "block",
        width: "100%",
        height: "100%",
      }}
    />
  );
}
