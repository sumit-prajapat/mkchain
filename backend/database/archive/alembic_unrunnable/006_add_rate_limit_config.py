"""Add rate limit configuration support for organization tiers

This migration ensures the organization model properly supports rate limiting
by standardizing plan_tier values to match the rate limiting requirements.

The migration updates the organization.plan_tier field to use standardized values:
- 'free' for Free tier (10 req/min, 100 req/hr)
- 'pro' for Pro tier (60 req/min, 1000 req/hr)  
- 'enterprise' for Enterprise tier (300 req/min, unlimited daily)

This aligns with the subscription billing system and enables multi-tier rate limiting
in Redis without requiring additional database tables.

Requirements: 7.1-7.8 (Rate Limiting by Organization Tier)

Revision ID: 006_add_rate_limit_config
Revises: 005_add_totp_recovery_codes
Create Date: 2024-01-17
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '006_add_rate_limit_config'
down_revision = '005_add_totp_recovery_codes'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    Standardize organization plan_tier values for rate limiting.
    
    Migrates existing data:
    - 'starter' -> 'pro'
    - 'professional' -> 'pro'
    - 'free' -> 'free' (no change)
    - 'enterprise' -> 'enterprise' (no change)
    """
    
    # Update any 'starter' or 'professional' tiers to 'pro' for consistency
    op.execute("""
        UPDATE organizations 
        SET plan_tier = 'pro' 
        WHERE plan_tier IN ('starter', 'professional')
    """)
    
    # Add a check constraint to ensure only valid tier values
    # Note: We drop the constraint first if it exists to make migration idempotent
    op.execute("""
        DO $$ 
        BEGIN
            IF EXISTS (
                SELECT 1 FROM pg_constraint 
                WHERE conname = 'check_organization_plan_tier'
            ) THEN
                ALTER TABLE organizations DROP CONSTRAINT check_organization_plan_tier;
            END IF;
        END $$;
    """)
    
    # Add the check constraint
    op.create_check_constraint(
        'check_organization_plan_tier',
        'organizations',
        "plan_tier IN ('free', 'pro', 'enterprise')"
    )


def downgrade() -> None:
    """
    Remove plan_tier check constraint and revert standardization.
    
    Note: Cannot fully restore original 'starter'/'professional' values
    as we don't track which orgs had which value. All 'pro' orgs will
    remain as 'pro' on downgrade.
    """
    
    # Drop the check constraint
    op.drop_constraint('check_organization_plan_tier', 'organizations', type_='check')
    
    # Restore the original constraint allowing more values
    # (This allows the old values but doesn't restore them)
    op.create_check_constraint(
        'check_organization_plan_tier',
        'organizations',
        "plan_tier IN ('free', 'starter', 'professional', 'enterprise')"
    )
