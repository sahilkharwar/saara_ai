
-- Saara migration 0004
-- Secure, short-lived, single-use voice session tickets.

CREATE TABLE IF NOT EXISTS public.voice_session_tickets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    token_hash VARCHAR(64) NOT NULL UNIQUE,

    user_id UUID NOT NULL
        REFERENCES public.users(id) ON DELETE CASCADE,

    conversation_id UUID NOT NULL,

    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT voice_ticket_conversation_owner_fk
        FOREIGN KEY (conversation_id, user_id)
        REFERENCES public.conversations (id, user_id)
        ON DELETE CASCADE,

    CONSTRAINT voice_ticket_expiry_check
        CHECK (expires_at > created_at)
);

CREATE INDEX IF NOT EXISTS voice_ticket_user_expiry
ON public.voice_session_tickets (user_id, expires_at);

CREATE INDEX IF NOT EXISTS voice_ticket_expiry
ON public.voice_session_tickets (expires_at);

ALTER TABLE public.voice_session_tickets ENABLE ROW LEVEL SECURITY;


-- Atomically consume a valid, unexpired, unused ticket.
-- The function returns the authenticated user and conversation
-- only when the ticket is successfully consumed.

CREATE OR REPLACE FUNCTION public.consume_voice_session_ticket(
    p_token_hash VARCHAR(64)
)
RETURNS TABLE (
    user_id UUID,
    conversation_id UUID
)
LANGUAGE SQL
SECURITY INVOKER
SET search_path = ''
AS $$
    UPDATE public.voice_session_tickets AS ticket
    SET consumed_at = NOW()
    WHERE ticket.token_hash = p_token_hash
      AND ticket.consumed_at IS NULL
      AND ticket.expires_at > NOW()
    RETURNING ticket.user_id, ticket.conversation_id;
$$;


-- 4. Restrict access to voice session tickets.

REVOKE ALL ON TABLE public.voice_session_tickets
FROM PUBLIC, anon, authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE
ON TABLE public.voice_session_tickets
TO service_role;

-- Only the backend service role can consume tickets.
REVOKE ALL ON FUNCTION
public.consume_voice_session_ticket(VARCHAR)
FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION
public.consume_voice_session_ticket(VARCHAR)
TO service_role;
