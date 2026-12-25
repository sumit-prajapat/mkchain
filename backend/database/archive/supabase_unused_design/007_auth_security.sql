-- MKChain Migration 007: Authentication & Security
-- Creates tables for TOTP 2FA, password policies, and security features
-- Requirements: 1.1, 1.2, 1.3, 14.1-14.8, 16.1-16.6

-- ============================================================================
-- AUTHENTICATION SECURITY TABLES
-- ============================================================================

-- User TOTP secrets table for two-factor authentication
CREATE TABLE IF NOT EXISTS public.user_totp_secrets (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL UNIQUE,
    org_id                  UUID NOT NULL REFERENCES public.organizations(id) ON DELETE CASCADE,
    encrypted_secret        VARCHAR(255) NOT NULL,
    is_enabled              BOOLEAN NOT NULL DEFAULT FALSE,
    verified_at             TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for user_totp_secrets
CREATE INDEX IF NOT EXISTS idx_totp_secrets_user ON public.user_totp_secrets(user_id);
CREATE INDEX IF NOT EXISTS idx_totp_secrets_org ON public.user_totp_secrets(org_id);

-- User backup codes table for 2FA recovery
CREATE TABLE IF NOT EXISTS public.user_backup_codes (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL,
    code_hash               VARCHAR(255) NOT NULL,
    is_used                 BOOLEAN NOT NULL DEFAULT FALSE,
    used_at                 TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for user_backup_codes
CREATE INDEX IF NOT EXISTS idx_backup_codes_user ON public.user_backup_codes(user_id);
CREATE INDEX IF NOT EXISTS idx_backup_codes_user_unused ON public.user_backup_codes(user_id, is_used);

-- Password history table for reuse prevention
CREATE TABLE IF NOT EXISTS public.password_history (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL,
    password_hash           VARCHAR(255) NOT NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for password_history
CREATE INDEX IF NOT EXISTS idx_password_history_user ON public.password_history(user_id);
CREATE INDEX IF NOT EXISTS idx_password_history_user_created ON public.password_history(user_id, created_at);

-- Organization security policies table
CREATE TABLE IF NOT EXISTS public.organization_security_policies (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                  UUID NOT NULL UNIQUE REFERENCES public.organizations(id) ON DELETE CASCADE,
    
    -- 2FA policy
    require_2fa             BOOLEAN NOT NULL DEFAULT FALSE,
    enforce_2fa_grace_days  INTEGER NOT NULL DEFAULT 7,
    
    -- Password policy
    require_password_rotation BOOLEAN NOT NULL DEFAULT FALSE,
    password_rotation_days  INTEGER NOT NULL DEFAULT 90,
    
    -- Session policy
    session_expiry_days     INTEGER NOT NULL DEFAULT 7,
    
    -- Metadata
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_by              UUID
);

-- Indexes for organization_security_policies
CREATE INDEX IF NOT EXISTS idx_security_policies_org ON public.organization_security_policies(org_id);

-- ============================================================================
-- CONSTRAINTS
-- ============================================================================

-- Ensure valid grace period for 2FA enforcement (1-30 days)
ALTER TABLE public.organization_security_policies
    ADD CONSTRAINT check_2fa_grace_days CHECK (enforce_2fa_grace_days BETWEEN 1 AND 30);

-- Ensure valid password rotation period (30-365 days)
ALTER TABLE public.organization_security_policies
    ADD CONSTRAINT check_password_rotation_days CHECK (password_rotation_days BETWEEN 30 AND 365);

-- Ensure valid session expiry (1-30 days)
ALTER TABLE public.organization_security_policies
    ADD CONSTRAINT check_session_expiry_days CHECK (session_expiry_days BETWEEN 1 AND 30);

-- ============================================================================
-- TRIGGERS
-- ============================================================================

-- Auto-update updated_at timestamp for organization_security_policies
CREATE OR REPLACE FUNCTION public.update_security_policies_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trigger_update_security_policies_updated_at ON public.organization_security_policies;
CREATE TRIGGER trigger_update_security_policies_updated_at
    BEFORE UPDATE ON public.organization_security_policies
    FOR EACH ROW
    EXECUTE FUNCTION public.update_security_policies_updated_at();

-- ============================================================================
-- DATA BACKFILL
-- ============================================================================

-- Create default security policies for existing organizations
INSERT INTO public.organization_security_policies (
    org_id, 
    require_2fa, 
    enforce_2fa_grace_days,
    require_password_rotation,
    password_rotation_days,
    session_expiry_days
)
SELECT 
    id,
    FALSE,  -- Default: 2FA not required
    7,      -- Default: 7-day grace period
    FALSE,  -- Default: password rotation not required
    90,     -- Default: 90-day rotation period
    7       -- Default: 7-day session expiry
FROM public.organizations
WHERE id NOT IN (SELECT org_id FROM public.organization_security_policies)
ON CONFLICT (org_id) DO NOTHING;

-- ============================================================================
-- ROW LEVEL SECURITY (RLS)
-- ============================================================================

-- Enable RLS on authentication security tables
ALTER TABLE public.user_totp_secrets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_backup_codes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.password_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organization_security_policies ENABLE ROW LEVEL SECURITY;

-- TOTP secrets: Users can only view and modify their own secrets
CREATE POLICY "Users can view own totp secrets"
    ON public.user_totp_secrets FOR SELECT
    USING (user_id = auth.uid());

CREATE POLICY "Users can manage own totp secrets"
    ON public.user_totp_secrets FOR ALL
    USING (user_id = auth.uid());

-- Backup codes: Users can only view and use their own backup codes
CREATE POLICY "Users can view own backup codes"
    ON public.user_backup_codes FOR SELECT
    USING (user_id = auth.uid());

CREATE POLICY "Users can manage own backup codes"
    ON public.user_backup_codes FOR ALL
    USING (user_id = auth.uid());

-- Password history: Users can only view their own password history
CREATE POLICY "Users can view own password history"
    ON public.password_history FOR SELECT
    USING (user_id = auth.uid());

CREATE POLICY "Service can manage password history"
    ON public.password_history FOR ALL
    USING (user_id = auth.uid());

-- Security policies: Organization members can view, owners/admins can modify
CREATE POLICY "Members can view org security policies"
    ON public.organization_security_policies FOR SELECT
    USING (
        org_id IN (
            SELECT org_id FROM public.organization_members WHERE user_id = auth.uid()
        )
    );

CREATE POLICY "Owners and admins can update security policies"
    ON public.organization_security_policies FOR UPDATE
    USING (
        org_id IN (
            SELECT m.org_id FROM public.organization_members m
            WHERE m.user_id = auth.uid()
            AND m.role IN ('owner', 'admin')
        )
    );

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE public.user_totp_secrets IS 'Encrypted TOTP secrets for two-factor authentication';
COMMENT ON TABLE public.user_backup_codes IS 'Hashed backup codes for 2FA recovery (one-time use)';
COMMENT ON TABLE public.password_history IS 'Password history for reuse prevention (last 5 passwords)';
COMMENT ON TABLE public.organization_security_policies IS 'Organization-level security policies for 2FA and passwords';

COMMENT ON COLUMN public.user_totp_secrets.encrypted_secret IS 'TOTP secret encrypted with Fernet (AES-128)';
COMMENT ON COLUMN public.user_totp_secrets.is_enabled IS 'Whether 2FA is active for this user';
COMMENT ON COLUMN public.user_totp_secrets.verified_at IS 'When the user successfully verified their first TOTP code';

COMMENT ON COLUMN public.user_backup_codes.code_hash IS 'Backup code hashed with bcrypt (one-time use for 2FA recovery)';
COMMENT ON COLUMN public.user_backup_codes.is_used IS 'Whether this backup code has been used';
COMMENT ON COLUMN public.user_backup_codes.used_at IS 'When this backup code was used';

COMMENT ON COLUMN public.password_history.password_hash IS 'Password hash (bcrypt) for reuse prevention';

COMMENT ON COLUMN public.organization_security_policies.require_2fa IS 'Whether all organization members must enable 2FA';
COMMENT ON COLUMN public.organization_security_policies.enforce_2fa_grace_days IS 'Grace period (days) for users to enable 2FA after policy activation';
COMMENT ON COLUMN public.organization_security_policies.require_password_rotation IS 'Whether users must change passwords periodically';
COMMENT ON COLUMN public.organization_security_policies.password_rotation_days IS 'Days between required password changes';
COMMENT ON COLUMN public.organization_security_policies.session_expiry_days IS 'Days until user sessions expire';

-- ============================================================================
-- CLEANUP FUNCTION
-- ============================================================================

-- Function to clean up old password history entries (keep only last 5 per user)
CREATE OR REPLACE FUNCTION public.cleanup_old_password_history()
RETURNS void AS $$
BEGIN
    DELETE FROM public.password_history
    WHERE id IN (
        SELECT id FROM (
            SELECT id,
                   ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY created_at DESC) as rn
            FROM public.password_history
        ) t
        WHERE t.rn > 5
    );
END;
$$ LANGUAGE plpgsql;

COMMENT ON FUNCTION public.cleanup_old_password_history IS 'Removes password history entries beyond the last 5 per user';
