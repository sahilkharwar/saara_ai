import { useState } from "react";

interface OnboardingModalProps {
  userId: string;
  displayName: string;
  onComplete: () => void;
}

const GOALS = [
  "Learn about Eternia",
  "Explore Eternia's learning features",
  "Organize my daily routine",
  "Reflect on my wellbeing",
  "Talk through my feelings or relationships",
  "Just explore Mizu",
];

export default function OnboardingModal({
  userId,
  displayName,
  onComplete,
}: OnboardingModalProps) {
  const [step, setStep] = useState(0);
  const [selectedGoals, setSelectedGoals] = useState<string[]>([]);

  function toggleGoal(goal: string) {
    setSelectedGoals((current) =>
      current.includes(goal)
        ? current.filter((item) => item !== goal)
        : [...current, goal],
    );
  }

  function finishOnboarding() {
    try {
      localStorage.setItem(
        `saara_onboarding_${userId}`,
        JSON.stringify({
          completed: true,
          goals: selectedGoals,
          completedAt: new Date().toISOString(),
        }),
      );
    } catch (error) {
      console.error("Unable to save onboarding progress:", error);
    }

    onComplete();
  }

  return (
    <div
      className="mizu-onboarding-backdrop"
      role="presentation"
    >
      <section
        className="mizu-onboarding-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="onboarding-title"
      >
        <div className="onboarding-progress">
          {[0, 1, 2].map((item) => (
            <span
              key={item}
              className={item <= step ? "active" : ""}
            />
          ))}
        </div>

        <p className="onboarding-eyebrow">
          MIZU · YOUR AI COMPANION
        </p>

        {step === 0 && (
          <>
            <div className="onboarding-orb">
              ✦
            </div>

            <h2 id="onboarding-title">
              Welcome, {displayName}.
            </h2>

            <p className="onboarding-description">
              I'm Mizu, your AI companion inside Eternia.
              I can support your wellbeing, help you reflect
              on routines and relationships, and guide you
              through Eternia's features.
            </p>

            <div className="onboarding-info">
              <span>✦</span>
              <div>
                <strong>Your companion, your way</strong>
                <p>
                  Interact with me naturally using your voice.
                </p>
              </div>
            </div>
          </>
        )}

        {step === 1 && (
          <>
            <div className="onboarding-icon">⌘</div>

            <h2 id="onboarding-title">
              Let's explore together.
            </h2>

            <p className="onboarding-description">
              Eternia is your platform. I'll help you
              understand and navigate the features available
              to you.
            </p>

            <div className="onboarding-feature-list">
              <div>
                <span>01</span>
                <p>
                  <strong>Discover</strong>
                  Explore the features available in Eternia.
                </p>
              </div>

              <div>
                <span>02</span>
                <p>
                  <strong>Get guidance</strong>
                  Ask questions and get help when you need it.
                </p>
              </div>

              <div>
                <span>03</span>
                <p>
                  <strong>Speak naturally</strong>
                  Start a voice conversation with Mizu.
                </p>
              </div>
            </div>
          </>
        )}

        {step === 2 && (
          <>
            <div className="onboarding-icon">✧</div>

            <h2 id="onboarding-title">
              What brings you here?
            </h2>

            <p className="onboarding-description">
              Choose what you'd like help with. You can
              select multiple interests or skip this step.
            </p>

            <div className="onboarding-goals">
              {GOALS.map((goal) => (
                <button
                  key={goal}
                  type="button"
                  className={
                    selectedGoals.includes(goal)
                      ? "onboarding-goal selected"
                      : "onboarding-goal"
                  }
                  onClick={() => toggleGoal(goal)}
                  aria-pressed={selectedGoals.includes(goal)}
                >
                  <span>
                    {selectedGoals.includes(goal) ? "✓" : "+"}
                  </span>
                  {goal}
                </button>
              ))}
            </div>
          </>
        )}

        <div className="onboarding-actions">
          {step > 0 ? (
            <button
              type="button"
              className="onboarding-back"
              onClick={() => setStep((current) => current - 1)}
            >
              Back
            </button>
          ) : (
            <button
              type="button"
              className="onboarding-back"
              onClick={finishOnboarding}
            >
              Skip introduction
            </button>
          )}

          <button
            type="button"
            className="onboarding-next"
            onClick={() =>
              step === 2
                ? finishOnboarding()
                : setStep((current) => current + 1)
            }
          >
            {step === 2 ? "Get started" : "Continue"}
            <span>→</span>
          </button>
        </div>

        <p className="onboarding-step-label">
          STEP {step + 1} OF 3
        </p>
      </section>
    </div>
  );
}