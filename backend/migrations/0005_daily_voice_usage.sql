-- Cumulative active voice usage, stored as per-session UTC-day intervals.

CREATE TABLE IF NOT EXISTS public.daily_voice_usage (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL
        REFERENCES public.users(id) ON DELETE CASCADE,
    conversation_id UUID,
    session_id VARCHAR(32) NOT NULL,
    usage_date DATE NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    last_heartbeat_at TIMESTAMPTZ NOT NULL,
    ended_at TIMESTAMPTZ,

    CONSTRAINT daily_voice_usage_session_day_unique
        UNIQUE (user_id, session_id, usage_date),
    CONSTRAINT daily_voice_usage_interval_check
        CHECK (ended_at IS NULL OR ended_at >= started_at)
);

CREATE INDEX IF NOT EXISTS user_daily_voice_usage
ON public.daily_voice_usage (user_id, usage_date, started_at);

ALTER TABLE public.daily_voice_usage ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.daily_voice_usage
FROM PUBLIC, anon, authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE
ON TABLE public.daily_voice_usage
TO service_role;
