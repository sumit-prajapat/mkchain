"""
Alembic Migration: Add sessions table for session management

Migration: 007_add_sessions_table
Created: 2024-01-XX
Description: Creates the sessions table for tracking user sessions with device information
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID


def upgrade():
    """
    Create sessions table with device tracking and activity monitoring
    
    Implements:
    - Session tracking with user_id and org_id
    - Device fingerprinting (IP, user agent, device type, browser, OS)
    - Optional location tracking (country, city)
    - Session lifecycle management (active, created_at, last_activity_at, expires_at, revoked_at)
    - Performance indexes for queries
    """
    
    # Create sessions table
    op.create_table(
        'sessions',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column('user_id', UUID(as_uuid=True), nullable=False),
        sa.Column('org_id', UUID(as_uuid=True), nullable=False),
        
        # Device information
        sa.Column('ip_address', sa.String(45), nullable=False),  # IPv4 or IPv6
        sa.Column('user_agent', sa.Text(), nullable=True),
        sa.Column('device_type', sa.String(50), nullable=True),  # mobile, desktop, tablet, unknown
        sa.Column('browser', sa.String(100), nullable=True),
        sa.Column('os', sa.String(100), nullable=True),
        
        # Location (optional)
        sa.Column('country', sa.String(100), nullable=True),
        sa.Column('city', sa.String(100), nullable=True),
        
        # Session state
        sa.Column('is_active', sa.Boolean(), nullable=False, default=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('last_activity_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        
        # Foreign key to organizations
        sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name='fk_sessions_org_id'),
    )
    
    # Create indexes for performance
    # Index for querying active sessions by user
    op.create_index(
        'idx_sessions_user_id',
        'sessions',
        ['user_id']
    )
    
    # Index for querying by IP address (for security monitoring)
    op.create_index(
        'idx_sessions_ip_address',
        'sessions',
        ['ip_address']
    )
    
    # Index for checking active sessions
    op.create_index(
        'idx_sessions_is_active',
        'sessions',
        ['is_active']
    )
    
    # Index for querying by last activity
    op.create_index(
        'idx_sessions_last_activity_at',
        'sessions',
        ['last_activity_at']
    )
    
    # Index for finding expired sessions
    op.create_index(
        'idx_sessions_expires_at',
        'sessions',
        ['expires_at']
    )
    
    # Composite index for user active sessions query (most common query)
    op.create_index(
        'idx_sessions_user_active',
        'sessions',
        ['user_id', 'is_active']
    )
    
    # Composite index for user active sessions with activity sorting
    op.create_index(
        'idx_sessions_user_active_last_activity',
        'sessions',
        ['user_id', 'is_active', 'last_activity_at']
    )
    
    # Index on org_id for multi-tenancy queries
    op.create_index(
        'idx_sessions_org_id',
        'sessions',
        ['org_id']
    )
    
    print("✓ Created sessions table")
    print("✓ Created 8 indexes for session queries")
    print("✓ Migration 007 completed successfully")


def downgrade():
    """
    Drop sessions table and all associated indexes
    """
    # Drop indexes first
    op.drop_index('idx_sessions_org_id', table_name='sessions')
    op.drop_index('idx_sessions_user_active_last_activity', table_name='sessions')
    op.drop_index('idx_sessions_user_active', table_name='sessions')
    op.drop_index('idx_sessions_expires_at', table_name='sessions')
    op.drop_index('idx_sessions_last_activity_at', table_name='sessions')
    op.drop_index('idx_sessions_is_active', table_name='sessions')
    op.drop_index('idx_sessions_ip_address', table_name='sessions')
    op.drop_index('idx_sessions_user_id', table_name='sessions')
    
    # Drop table
    op.drop_table('sessions')
    
    print("✓ Dropped sessions table and indexes")
    print("✓ Rollback of migration 007 completed successfully")
