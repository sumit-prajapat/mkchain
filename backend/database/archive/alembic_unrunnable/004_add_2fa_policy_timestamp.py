"""Add require_2fa_enabled_at timestamp to security policies

This migration adds a timestamp field to track when mandatory 2FA was enabled
for implementing the 7-day grace period.

Requirements: 3.5 (7-day grace period for mandatory 2FA)

Revision ID: 004_add_2fa_policy_timestamp
Revises: 003_add_security_policies_table
Create Date: 2024-01-16
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '004_add_2fa_policy_timestamp'
down_revision = '003_add_security_policies_table'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add require_2fa_enabled_at column to organization_security_policies"""
    
    op.add_column(
        'organization_security_policies',
        sa.Column('require_2fa_enabled_at', sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    """Remove require_2fa_enabled_at column from organization_security_policies"""
    
    op.drop_column('organization_security_policies', 'require_2fa_enabled_at')
