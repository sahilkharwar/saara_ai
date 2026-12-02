import { useEffect, useState } from "react";
import {
  setMemoryConsent,
  getProposedMemories,
  reviewMemoryProposal,
  type MemoryConsent,
  type MemoryProposal,
} from "./companionApi";

interface MemoryConsentModalProps {
  consent: MemoryConsent;
  onClose: () => void;
  onSaved: (consent: MemoryConsent) => void;
}

export default function MemoryConsentModal({
  consent,
  onClose,
  onSaved,
}: MemoryConsentModalProps) {
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState("");
  const [proposals, setProposals] = useState<MemoryProposal[]>([]);
  const [isLoadingProposals, setIsLoadingProposals] = useState(false);
  const [reviewingMemoryId, setReviewingMemoryId] = useState<string | null>(
    null,
  );
  const [proposalError, setProposalError] = useState("");

  const isFirstDecision = !consent.decided;

  useEffect(() => {
    let cancelled = false;

    if (!consent.granted) {
      setProposals([]);
      setIsLoadingProposals(false);
      return;
    }

    setIsLoadingProposals(true);
    setProposalError("");

    getProposedMemories()
      .then((result) => {
        if (!cancelled) {
          setProposals(result.memories);
        }
      })
      .catch((loadError) => {
        console.error("Unable to load Saara memory proposals:", loadError);
        if (!cancelled) {
          setProposalError("Memory suggestions could not be loaded.");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoadingProposals(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [consent.granted]);

  async function handleReviewProposal(
    memoryId: string,
    decision: "approved" | "rejected",
  ) {
    if (reviewingMemoryId) return;

    setReviewingMemoryId(memoryId);
    setProposalError("");

    try {
      await reviewMemoryProposal(memoryId, decision);
      setProposals((current) =>
        current.filter((proposal) => proposal.id !== memoryId),
      );
    } catch (reviewError) {
      console.error("Unable to review Saara memory proposal:", reviewError);
      setProposalError("Your decision could not be saved. Please try again.");
    } finally {
      setReviewingMemoryId(null);
    }
  }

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
          {isFirstDecision
            ? "Would you like Saara to remember useful details?"
            : consent.granted
              ? "Long-term memory is enabled."
              : "Long-term memory is disabled."}
        </h2>

        <p
          id="memory-consent-description"
          className="onboarding-description"
        >
          Saara can identify useful, lasting details from your
          conversations to help personalize future interactions.
          This is optional and separate from your account identity.
        </p>

        <div className="onboarding-info">
          <span aria-hidden="true">✦</span>
          <div>
            <strong>You stay in control</strong>
            <p>
              Identified details are submitted as memory suggestions.
              They remain pending until you review and approve them.
              Enabling memory does not automatically approve suggestions.
            </p>
          </div>
        </div>

        <div className="onboarding-info">
          <span aria-hidden="true">↻</span>
          <div>
            <strong>Change your choice anytime</strong>
            <p>
              You can enable or disable long-term memory later through
              Memory settings. Disabling it stops consent-based memory
              extraction and retrieval.
            </p>
          </div>
        </div>

        {consent.granted && (
          <section className="saara-memory-proposals">
            <h3>Memory suggestions</h3>
            <p className="onboarding-description">
              Review details Saara identified from your conversations.
              Only approved suggestions will be remembered.
            </p>

            {isLoadingProposals && <p>Loading suggestions...</p>}

            {!isLoadingProposals && proposals.length === 0 && (
              <p className="saara-memory-empty">
                No pending suggestions right now.
              </p>
            )}

            {proposals.map((proposal) => (
              <article className="saara-memory-proposal" key={proposal.id}>
                <div>
                  <span className="saara-memory-category">
                    {proposal.category}
                  </span>
                  <p>{proposal.content}</p>
                </div>

                <div className="saara-memory-review-actions">
                  <button
                    type="button"
                    className="onboarding-back"
                    onClick={() =>
                      void handleReviewProposal(proposal.id, "rejected")
                    }
                    disabled={reviewingMemoryId !== null}
                  >
                    {reviewingMemoryId === proposal.id
                      ? "Saving..."
                      : "Reject"}
                  </button>
                  <button
                    type="button"
                    className="onboarding-next"
                    onClick={() =>
                      void handleReviewProposal(proposal.id, "approved")
                    }
                    disabled={reviewingMemoryId !== null}
                  >
                    Approve
                  </button>
                </div>
              </article>
            ))}
          </section>
        )}

        {proposalError && (
          <p role="alert" className="onboarding-description">
            {proposalError}
          </p>
        )}

        {error && (
          <p role="alert" className="onboarding-description">
            {error}
          </p>
        )}

        <div className="onboarding-actions">
          {isFirstDecision ? (
            <>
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
                Enable memory
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                className="onboarding-back"
                onClick={onClose}
                disabled={isSaving}
              >
                Done
              </button>

              <button
                type="button"
                className="onboarding-next"
                onClick={() => void saveChoice(!consent.granted)}
                disabled={isSaving}
              >
                {isSaving
                  ? "Saving..."
                  : consent.granted
                    ? "Turn off memory"
                    : "Enable memory"}
              </button>
            </>
          )}
        </div>

        <p className="onboarding-step-label">
          {isFirstDecision
            ? "YOUR CHOICE IS OPTIONAL"
            : "YOU CAN CHANGE THIS SETTING ANYTIME"}
        </p>
      </section>
    </div>
  );
}
