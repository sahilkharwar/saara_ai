
-- Saara migration 0003
-- Memory containers, consent history and audit events.

-- 1. Emotion-linked memories
CREATE TABLE IF NOT EXISTS public.memories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    user_id UUID NOT NULL
        REFERENCES public.users(id) ON DELETE CASCADE,

    memory_type VARCHAR(80) NOT NULL,
    container_ids TEXT[] NOT NULL DEFAULT '{}',

    trigger TEXT,
    event_summary TEXT,
    user_meaning TEXT,

    emotion_labels TEXT[] NOT NULL DEFAULT '{}',
    confidence NUMERIC(4,3)
        CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1),

    evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    source_message_id UUID
        REFERENCES public.messages(id) ON DELETE SET NULL,

    first_seen TIMESTAMPTZ,
    last_seen TIMESTAMPTZ,
    last_confirmed TIMESTAMPTZ,
    valid_from TIMESTAMPTZ,
    valid_until TIMESTAMPTZ,

    consent_status VARCHAR(20) NOT NULL DEFAULT 'proposed'
        CHECK (
            consent_status IN (
                'proposed', 'approved', 'rejected', 'revoked'
            )
        ),

    approved BOOLEAN NOT NULL DEFAULT FALSE,

    sensitivity VARCHAR(50),
    visibility BOOLEAN NOT NULL DEFAULT FALSE,

    status VARCHAR(20) NOT NULL DEFAULT 'active'
        CHECK (
            status IN (
                'active', 'superseded', 'expired', 'deleted', 'disputed'
            )
        ),

    helpful_response TEXT,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT memory_approval_consistency
        CHECK (approved = (consent_status = 'approved'))
);

CREATE INDEX IF NOT EXISTS user_approved_memories
ON public.memories (user_id, approved);

CREATE INDEX IF NOT EXISTS user_memory_type
ON public.memories (user_id, memory_type);

CREATE INDEX IF NOT EXISTS user_memory_status
ON public.memories (user_id, status);


-- 2. Consent history
CREATE TABLE IF NOT EXISTS public.consent_records (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    user_id UUID NOT NULL
        REFERENCES public.users(id) ON DELETE CASCADE,

    consent_type VARCHAR(80) NOT NULL,
    status VARCHAR(20) NOT NULL
        CHECK (
            status IN ('granted', 'revoked', 'denied')
        ),

    purpose TEXT,
    policy_version VARCHAR(50) NOT NULL,

    consented_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ,

    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS user_consent_history
ON public.consent_records (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS user_consent_type
ON public.consent_records (user_id, consent_type);


-- 3. Audit events
CREATE TABLE IF NOT EXISTS public.audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    user_id UUID
        REFERENCES public.users(id) ON DELETE SET NULL,

    actor_type VARCHAR(30) NOT NULL,
    actor_id UUID,

    action VARCHAR(120) NOT NULL,

    target_type VARCHAR(80),
    target_id VARCHAR(255),

    reason TEXT,

    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS user_audit_history
ON public.audit_logs (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS audit_actor_history
ON public.audit_logs (actor_type, actor_id, created_at DESC);

CREATE INDEX IF NOT EXISTS audit_target_history
ON public.audit_logs (target_type, target_id, created_at DESC);


-- Enable Row Level Security
ALTER TABLE public.memories ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.consent_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;
