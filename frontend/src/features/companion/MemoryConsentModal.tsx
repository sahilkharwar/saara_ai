import { useState } from "react";
import {
  setMemoryConsent,
  type MemoryConsent,
} from "./companionApi";

interface MemoryConsentModalProps {
  onSaved: (consent: MemoryConsent) => void;
}

export default function MemoryConsentModal({
  onSaved,
}: MemoryConsentModalProps) {
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState("");

  async function saveChoice(granted: boolean) {
    if (isSaving) return;

    setIsSaving(true);
    setError("");

    try {
      const updatedConsent = await setMemoryConsent(granted);
      onSaved(updatedConsent);
    } catch (saveError) {
      console.error("Unable to update Saara memory consent:", saveError);
      setError(
        "Your choice could not be saved. Please check your connection and try again.",
      );
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <div className="saara-onboarding-backdrop">
      <section
        className="saara-onboarding-modal saara-memory-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="memory-consent-title"
        aria-describedby="memory-consent-description"
        aria-busy={isSaving}
      >
        <p className="onboarding-eyebrow">
          SAARA · PRIVACY SETTINGS
        </p>

        <div className="onboarding-icon" aria-hidden="true">
          ✦
        </div>

        <h2 id="memory-consent-title">
          Would you like Saara to remember useful details?
        </h2>

        <p
          id="memory-consent-description"
          className="onboarding-description"
        >
          With your consent, Saara can automatically save useful, lasting
          details from conversations to personalize future interactions.
          This is optional and separate from your account identity.
        </p>

        <div className="onboarding-info">
          <span aria-hidden="true">✦</span>
          <div>
            <strong>Optional and private</strong>
            <p>
              Your choice is saved to your account and used only to personalize
              future conversations with Saara.
            </p>
          </div>
        </div>

        {error && (
          <p role="alert" className="onboarding-description">
            {error}
          </p>
        )}

        <div className="onboarding-actions">
          <button
            type="button"
            className="onboarding-back"
            onClick={() => void saveChoice(false)}
            disabled={isSaving}
          >
            {isSaving ? "Saving..." : "Not now"}
          </button>

          <button
            type="button"
            className="onboarding-next"
            onClick={() => void saveChoice(true)}
            disabled={isSaving}
          >
            {isSaving ? "Saving..." : "Enable memory"}
          </button>
        </div>

        <p className="onboarding-step-label">
          YOUR CHOICE IS OPTIONAL
        </p>
      </section>
    </div>
  );
}
