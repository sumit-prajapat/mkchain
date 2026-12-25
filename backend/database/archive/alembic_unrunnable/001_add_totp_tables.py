"""Add TOTP authentication tables

This migration adds tables for two-factor authentication:
- user_totp_secrets: Stores encrypted TOTP secrets
- user_backup_codes: Stores hashed backup codes for 2FA recovery

Requirements: 1.1 (Two-Factor Authentication Setup)

Revision ID: 001_add_totp_tables
Revises: 0001_initial
Create Date: 2024-01-15
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB
import uuid

# revision identifiers, used by Alembic.
revision = '001_add_totp_tables'
down_revision = '0001_initial'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create TOTP and backup code tables"""
    
    # Create user_totp_secrets table
    op.create_table(
        'user_totp_secrets',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column('user_id', UUID(as_uuid=True), nullable=False),
        sa.Column('org_id', UUID(as_uuid=True), nullable=False),
        sa.Column('encrypted_secret', sa.String(255), nullable=False),
        sa.Column('is_enabled', sa.Boolean(), default=False, nullable=False),
        sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    
    # Create indexes for user_totp_secrets
    op.create_index('ix_user_totp_secrets_user_id', 'user_totp_secrets', ['user_id'], unique=True)
    op.create_index('ix_user_totp_secrets_org_id', 'user_totp_secrets', ['org_id'], unique=False)
    
    # Create foreign key constraint for org_id
    op.create_foreign_key(
        'fk_user_totp_secrets_org_id',
        'user_totp_secrets',
        'organizations',
        ['org_id'],
        ['id']
    )
    
    # Create user_backup_codes table
    op.create_table(
        'user_backup_codes',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column('user_id', UUID(as_uuid=True), nullable=False),
        sa.Column('code_hash', sa.String(255), nullable=False),
        sa.Column('is_used', sa.Boolean(), default=False, nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    
    # Create indexes for user_backup_codes
    op.create_index('ix_user_backup_codes_user_id', 'user_backup_codes', ['user_id'], unique=False)
    op.create_index('idx_backup_codes_user_unused', 'user_backup_codes', ['user_id', 'is_used'], unique=False)


def downgrade() -> None:
    """Drop TOTP and backup code tables"""
    
    # Drop user_backup_codes table
    op.drop_index('idx_backup_codes_user_unused', table_name='user_backup_codes')
    op.drop_index('ix_user_backup_codes_user_id', table_name='user_backup_codes')
    op.drop_table('user_backup_codes')
    
    # Drop user_totp_secrets table
    op.drop_constraint('fk_user_totp_secrets_org_id', 'user_totp_secrets', type_='foreignkey')
    op.drop_index('ix_user_totp_secrets_org_id', table_name='user_totp_secrets')
    op.drop_index('ix_user_totp_secrets_user_id', table_name='user_totp_secrets')
    op.drop_table('user_totp_secrets')
