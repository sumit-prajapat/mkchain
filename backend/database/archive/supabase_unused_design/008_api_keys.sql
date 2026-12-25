-- MKChain Migration 008: API Key Management & Audit Logging
-- Creates tables for API key generation, validation, management, TOTP recovery, and audit logging
-- Requirements: 4.1-4.8, 22.1-22.4, 21.1-21.6, 17.1-17.8, 18.1-18.7

-- ============================================================================
-- API KEY MANAGEMENT TABLES
-- ============================================================================

-- API keys table for programmatic access
CREATE TABLE IF NOT EXISTS public.api_keys (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL,
    org_id                  UUID NOT NULL REFERENCES public.organizations(id) ON DELETE CASCADE,
    
    -- Key identification and display
    name                    VARCHAR(100) NOT NULL,
    key_prefix              VARCHAR(20) NOT NULL,
    key_hash                VARCHAR(255) NOT NULL UNIQUE,
    
    -- Permissions and scope
    scope                   VARCHAR(50) NOT NULL DEFAULT 'full_access',
    custom_endpoints        JSONB,
    
    -- Status and lifecycle
    is_active               BOOLEAN NOT NULL DEFAULT TRUE,
    expires_at              TIMESTAMPTZ,
    last_used_at            TIMESTAMPTZ,
    
    -- Audit trail
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    revoked_at              TIMESTAMPTZ,
    revoked_by              UUID,
    
    -- Constraints
    CONSTRAINT check_api_key_scope CHECK (scope IN ('read_only', 'full_access', 'custom'))
);

-- ============================================================================
-- INDEXES
-- ============================================================================

-- Index for user's active keys
CREATE INDEX IF NOT EXISTS idx_api_keys_user ON public.api_keys(user_id);
CREATE INDEX IF NOT EXISTS idx_api_keys_user_active ON public.api_keys(user_id, is_active);

-- Index for org's keys
CREATE INDEX IF NOT EXISTS idx_api_keys_org ON public.api_keys(org_id);

-- Index for key prefix lookups (used during validation)
CREATE INDEX IF NOT EXISTS idx_api_keys_key_prefix ON public.api_keys(key_prefix);

-- Index for expiration checks
CREATE INDEX IF NOT EXISTS idx_api_keys_expires_at ON public.api_keys(expires_at) WHERE is_active = TRUE;

-- ============================================================================
-- ROW LEVEL SECURITY (RLS)
-- ============================================================================

-- Enable RLS on api_keys table
ALTER TABLE public.api_keys ENABLE ROW LEVEL SECURITY;

-- Users can view their own API keys
CREATE POLICY "Users can view own api keys"
    ON public.api_keys FOR SELECT
    USING (user_id = auth.uid());

-- Users can create their own API keys
CREATE POLICY "Users can create own api keys"
    ON public.api_keys FOR INSERT
    WITH CHECK (user_id = auth.uid());

-- Users can update (revoke) their own API keys
CREATE POLICY "Users can revoke own api keys"
    ON public.api_keys FOR UPDATE
    USING (user_id = auth.uid());

-- Service role can read all keys for validation
CREATE POLICY "Service can validate api keys"
    ON public.api_keys FOR SELECT
    USING (true);

-- ============================================================================
-- FUNCTIONS
-- ============================================================================

-- Function to count active API keys for a user
CREATE OR REPLACE FUNCTION public.count_user_active_api_keys(p_user_id UUID)
RETURNS INTEGER AS $$
BEGIN
    RETURN (
        SELECT COUNT(*)
        FROM public.api_keys
        WHERE user_id = p_user_id
        AND is_active = TRUE
    );
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

COMMENT ON FUNCTION public.count_user_active_api_keys IS 'Counts active API keys for a user (max 10 per user)';

-- Function to revoke expired API keys (background job)
CREATE OR REPLACE FUNCTION public.revoke_expired_api_keys()
RETURNS INTEGER AS $$
DECLARE
    revoked_count INTEGER;
BEGIN
    WITH revoked AS (
        UPDATE public.api_keys
        SET is_active = FALSE,
            revoked_at = NOW()
        WHERE is_active = TRUE
        AND expires_at IS NOT NULL
        AND expires_at < NOW()
        RETURNING id
    )
    SELECT COUNT(*) INTO revoked_count FROM revoked;
    
    RETURN revoked_count;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

COMMENT ON FUNCTION public.revoke_expired_api_keys IS 'Automatically revokes expired API keys (called by background job)';

-- Function to update last_used_at timestamp
CREATE OR REPLACE FUNCTION public.update_api_key_last_used(p_key_id UUID)
RETURNS void AS $$
BEGIN
    UPDATE public.api_keys
    SET last_used_at = NOW()
    WHERE id = p_key_id;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

COMMENT ON FUNCTION public.update_api_key_last_used IS 'Updates last_used_at timestamp for an API key';

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE public.api_keys IS 'API keys for programmatic access to MKChain platform';

COMMENT ON COLUMN public.api_keys.name IS 'User-friendly name for the API key';
COMMENT ON COLUMN public.api_keys.key_prefix IS 'Visible prefix (e.g., mkc_abc12345) for identification';
COMMENT ON COLUMN public.api_keys.key_hash IS 'bcrypt hash of full API key (mkc_{prefix}_{secret})';
COMMENT ON COLUMN public.api_keys.scope IS 'Access scope: read_only (GET only), full_access (all methods), custom (specific endpoints)';
COMMENT ON COLUMN public.api_keys.custom_endpoints IS 'JSON array of allowed endpoints when scope is custom';
COMMENT ON COLUMN public.api_keys.expires_at IS 'Optional expiration timestamp (NULL = never expires)';
COMMENT ON COLUMN public.api_keys.last_used_at IS 'Last time this key was used for authentication';
COMMENT ON COLUMN public.api_keys.revoked_at IS 'When this key was revoked (NULL = not revoked)';
COMMENT ON COLUMN public.api_keys.revoked_by IS 'User ID who revoked this key';


-- ============================================================================
-- TOTP RECOVERY CODES TABLE
-- ============================================================================

-- TOTP recovery codes table for email-based 2FA recovery
CREATE TABLE IF NOT EXISTS public.totp_recovery_codes (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL,
    code_hash               VARCHAR(255) NOT NULL,
    is_used                 BOOLEAN NOT NULL DEFAULT FALSE,
    used_at                 TIMESTAMPTZ,
    expires_at              TIMESTAMPTZ NOT NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for totp_recovery_codes
CREATE INDEX IF NOT EXISTS idx_recovery_codes_user ON public.totp_recovery_codes(user_id);
CREATE INDEX IF NOT EXISTS idx_recovery_codes_user_unused ON public.totp_recovery_codes(user_id, is_used);
CREATE INDEX IF NOT EXISTS idx_recovery_codes_expires ON public.totp_recovery_codes(expires_at);

-- Enable RLS on totp_recovery_codes
ALTER TABLE public.totp_recovery_codes ENABLE ROW LEVEL SECURITY;

-- Users can manage their own recovery codes
CREATE POLICY "Users can manage own recovery codes"
    ON public.totp_recovery_codes FOR ALL
    USING (user_id = auth.uid());

COMMENT ON TABLE public.totp_recovery_codes IS 'Time-limited recovery codes for 2FA email recovery (10-minute expiry)';
COMMENT ON COLUMN public.totp_recovery_codes.code_hash IS 'bcrypt hash of recovery code';
COMMENT ON COLUMN public.totp_recovery_codes.expires_at IS '10-minute expiry from creation';

-- ============================================================================
-- AUDIT EVENTS TABLE
-- ============================================================================

-- Audit events table for security event logging
CREATE TABLE IF NOT EXISTS public.audit_events (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                  UUID NOT NULL REFERENCES public.organizations(id) ON DELETE CASCADE,
    user_id                 UUID,  -- Nullable for system events
    
    -- Event classification
    event_type              VARCHAR(100) NOT NULL,
    event_category          VARCHAR(50) NOT NULL,
    
    -- Context
    ip_address              VARCHAR(45) NOT NULL,
    user_agent              TEXT,
    event_metadata          JSONB,
    
    -- Result
    result                  VARCHAR(20) NOT NULL,
    severity                VARCHAR(20) NOT NULL,
    
    -- Timestamp
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Constraints
    CONSTRAINT check_audit_result CHECK (result IN ('success', 'failure', 'blocked')),
    CONSTRAINT check_audit_severity CHECK (severity IN ('info', 'warning', 'critical'))
);

-- Indexes for audit_events
CREATE INDEX IF NOT EXISTS idx_audit_org ON public.audit_events(org_id);
CREATE INDEX IF NOT EXISTS idx_audit_org_created ON public.audit_events(org_id, created_at);
CREATE INDEX IF NOT EXISTS idx_audit_user ON public.audit_events(user_id);
CREATE INDEX IF NOT EXISTS idx_audit_user_created ON public.audit_events(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_audit_event_type ON public.audit_events(event_type);
CREATE INDEX IF NOT EXISTS idx_audit_type_created ON public.audit_events(event_type, created_at);
CREATE INDEX IF NOT EXISTS idx_audit_ip_address ON public.audit_events(ip_address);
CREATE INDEX IF NOT EXISTS idx_audit_created ON public.audit_events(created_at);

-- Enable RLS on audit_events
ALTER TABLE public.audit_events ENABLE ROW LEVEL SECURITY;

-- Organization members can view audit logs for their organization
CREATE POLICY "Members can view org audit events"
    ON public.audit_events FOR SELECT
    USING (
        org_id IN (
            SELECT m.org_id FROM public.organization_members m
            WHERE m.user_id = auth.uid()
            AND m.role IN ('owner', 'admin')
        )
    );

-- Service role can write all audit events
CREATE POLICY "Service can create audit events"
    ON public.audit_events FOR INSERT
    WITH CHECK (true);

COMMENT ON TABLE public.audit_events IS 'Security audit events for compliance and investigation';
COMMENT ON COLUMN public.audit_events.event_type IS 'Event type: login_attempt, password_change, api_key_created, etc.';
COMMENT ON COLUMN public.audit_events.event_category IS 'Category: authentication, authorization, configuration, data_access';
COMMENT ON COLUMN public.audit_events.ip_address IS 'Source IP address (IPv4 or IPv6)';
COMMENT ON COLUMN public.audit_events.event_metadata IS 'Additional event-specific data in JSON format';
COMMENT ON COLUMN public.audit_events.result IS 'Event outcome: success, failure, or blocked';
COMMENT ON COLUMN public.audit_events.severity IS 'Event severity: info, warning, or critical';

-- Function to clean up old audit events based on retention policy
CREATE OR REPLACE FUNCTION public.cleanup_old_audit_events()
RETURNS INTEGER AS $$
DECLARE
    deleted_count INTEGER;
BEGIN
    -- Delete events older than retention period based on org tier
    -- Standard tier: 90 days, Enterprise tier: 1 year
    WITH deleted AS (
        DELETE FROM public.audit_events ae
        WHERE ae.created_at < NOW() - INTERVAL '90 days'
        AND ae.org_id NOT IN (
            SELECT o.id FROM public.organizations o
            WHERE o.plan_tier = 'enterprise'
        )
        OR (
            ae.created_at < NOW() - INTERVAL '1 year'
            AND ae.org_id IN (
                SELECT o.id FROM public.organizations o
                WHERE o.plan_tier = 'enterprise'
            )
        )
        RETURNING id
    )
    SELECT COUNT(*) INTO deleted_count FROM deleted;
    
    RETURN deleted_count;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

COMMENT ON FUNCTION public.cleanup_old_audit_events IS 'Removes audit events beyond retention period (90 days standard, 1 year enterprise)';

