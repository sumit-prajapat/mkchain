"""Add organization security policies table

This migration adds the organization_security_policies table for storing
organization-level security configurations including 2FA requirements,
password rotation policies, and session expiry settings.

Requirements: 1.1, 14.1, 16.1 (2FA Policy, Password Policy, Session Policy)

Revision ID: 003_add_security_policies_table
Revises: 002_add_password_history_table
Create Date: 2024-01-15
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
import uuid

# revision identifiers, used by Alembic.
revision = '003_add_security_policies_table'
down_revision = '002_add_password_history_table'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create organization_security_policies table"""
    
    # Create organization_security_policies table
    op.create_table(
        'organization_security_policies',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column('org_id', UUID(as_uuid=True), nullable=False),
        
        # 2FA policy
        sa.Column('require_2fa', sa.Boolean(), default=False, nullable=False),
        sa.Column('enforce_2fa_grace_days', sa.Integer(), default=7, nullable=False),
        
        # Password policy
        sa.Column('require_password_rotation', sa.Boolean(), default=False, nullable=False),
        sa.Column('password_rotation_days', sa.Integer(), default=90, nullable=False),
        
        # Session policy
        sa.Column('session_expiry_days', sa.Integer(), default=7, nullable=False),
        
        # Metadata
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()'), onupdate=sa.text('now()')),
        sa.Column('updated_by', UUID(as_uuid=True), nullable=True),
    )
    
    # Create indexes for organization_security_policies
    op.create_index('ix_organization_security_policies_org_id', 'organization_security_policies', ['org_id'], unique=True)
    
    # Create foreign key constraint for org_id
    op.create_foreign_key(
        'fk_organization_security_policies_org_id',
        'organization_security_policies',
        'organizations',
        ['org_id'],
        ['id']
    )


def downgrade() -> None:
    """Drop organization_security_policies table"""
    
    # Drop foreign key constraint
    op.drop_constraint('fk_organization_security_policies_org_id', 'organization_security_policies', type_='foreignkey')
    
    # Drop index
    op.drop_index('ix_organization_security_policies_org_id', table_name='organization_security_policies')
    
    # Drop table
    op.drop_table('organization_security_policies')
