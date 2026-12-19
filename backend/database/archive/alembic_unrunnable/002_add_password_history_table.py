"""Add password history table

This migration adds the password_history table for tracking user password
history to prevent password reuse (last 5 passwords).

Requirements: 14.1, 16.1 (Password Complexity, Password History and Rotation)

Revision ID: 002_add_password_history_table
Revises: 001_add_totp_tables
Create Date: 2024-01-15
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
import uuid

# revision identifiers, used by Alembic.
revision = '002_add_password_history_table'
down_revision = '001_add_totp_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create password_history table"""
    
    # Create password_history table
    op.create_table(
        'password_history',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column('user_id', UUID(as_uuid=True), nullable=False),
        sa.Column('password_hash', sa.String(255), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    
    # Create indexes for password_history
    op.create_index('ix_password_history_user_id', 'password_history', ['user_id'], unique=False)
    op.create_index('ix_password_history_created_at', 'password_history', ['created_at'], unique=False)
    op.create_index('idx_password_history_user_created', 'password_history', ['user_id', 'created_at'], unique=False)


def downgrade() -> None:
    """Drop password_history table"""
    
    # Drop indexes
    op.drop_index('idx_password_history_user_created', table_name='password_history')
    op.drop_index('ix_password_history_created_at', table_name='password_history')
    op.drop_index('ix_password_history_user_id', table_name='password_history')
    
    # Drop table
    op.drop_table('password_history')
