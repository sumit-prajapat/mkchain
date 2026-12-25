"""Add TOTP recovery codes table for email-based 2FA recovery

This migration adds a table for time-limited recovery codes sent via email
when users lose access to their 2FA device.

Requirements: 21.1-21.6 (TOTP Recovery via Email)

Revision ID: 005_add_totp_recovery_codes
Revises: 004_add_2fa_policy_timestamp
Create Date: 2024-01-16
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
import uuid

# revision identifiers, used by Alembic.
revision = '005_add_totp_recovery_codes'
down_revision = '004_add_2fa_policy_timestamp'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create totp_recovery_codes table"""
    
    # Create totp_recovery_codes table
    op.create_table(
        'totp_recovery_codes',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column('user_id', UUID(as_uuid=True), nullable=False),
        sa.Column('code_hash', sa.String(255), nullable=False),
        sa.Column('is_used', sa.Boolean(), default=False, nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    
    # Create indexes for totp_recovery_codes
    op.create_index('ix_totp_recovery_codes_user_id', 'totp_recovery_codes', ['user_id'], unique=False)
    op.create_index('idx_recovery_codes_user_unused', 'totp_recovery_codes', ['user_id', 'is_used'], unique=False)
    op.create_index('idx_recovery_codes_expires', 'totp_recovery_codes', ['expires_at'], unique=False)


def downgrade() -> None:
    """Drop totp_recovery_codes table"""
    
    # Drop indexes
    op.drop_index('idx_recovery_codes_expires', table_name='totp_recovery_codes')
    op.drop_index('idx_recovery_codes_user_unused', table_name='totp_recovery_codes')
    op.drop_index('ix_totp_recovery_codes_user_id', table_name='totp_recovery_codes')
    
    # Drop table
    op.drop_table('totp_recovery_codes')
