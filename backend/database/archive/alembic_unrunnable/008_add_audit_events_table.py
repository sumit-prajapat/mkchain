"""
Alembic Migration: Add audit_events table for security audit logging

Migration: 008_add_audit_events_table
Created: 2024-01-XX
Description: Creates the audit_events table for comprehensive security audit logging
             with organization isolation, event classification, and compliance retention
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB


def upgrade():
    """
    Create audit_events table for security audit logging
    
    Implements:
    - Event logging with org_id and optional user_id (nullable for system events)
    - Event classification (event_type, event_category)
    - Context capture (ip_address, user_agent, event_metadata JSONB)
    - Result tracking (success/failure/blocked)
    - Severity levels (info/warning/critical)
    - Timestamp tracking with timezone support
    - Multi-tenancy isolation via org_id
    - Check constraints for enum validation
    - Performance indexes for common queries
    
    Requirements: 17.1-17.8
    """
    
    # Create audit_events table
    op.create_table(
        'audit_events',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column('org_id', UUID(as_uuid=True), nullable=False),
        sa.Column('user_id', UUID(as_uuid=True), nullable=True),  # Nullable for system events
        
        # Event classification
        sa.Column('event_type', sa.String(100), nullable=False),  # login_attempt, password_change, etc.
        sa.Column('event_category', sa.String(50), nullable=False),  # authentication, authorization, configuration
        
        # Context
        sa.Column('ip_address', sa.String(45), nullable=False),  # IPv4 or IPv6
        sa.Column('user_agent', sa.Text(), nullable=True),
        sa.Column('event_metadata', JSONB, nullable=True),  # Additional event-specific data
        
        # Result
        sa.Column('result', sa.String(20), nullable=False),  # success, failure, blocked
        sa.Column('severity', sa.String(20), nullable=False),  # info, warning, critical
        
        # Timestamp
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        
        # Foreign key to organizations
        sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name='fk_audit_events_org_id'),
        
        # Check constraints for enum validation
        sa.CheckConstraint(
            "result IN ('success', 'failure', 'blocked')",
            name='check_audit_result'
        ),
        sa.CheckConstraint(
            "severity IN ('info', 'warning', 'critical')",
            name='check_audit_severity'
        ),
    )
    
    # Create indexes for performance
    # Index on org_id for multi-tenancy queries (most common query pattern)
    op.create_index(
        'idx_audit_events_org_id',
        'audit_events',
        ['org_id']
    )
    
    # Index on user_id for user-specific audit trails
    op.create_index(
        'idx_audit_events_user_id',
        'audit_events',
        ['user_id']
    )
    
    # Index on event_type for filtering by event type
    op.create_index(
        'idx_audit_events_event_type',
        'audit_events',
        ['event_type']
    )
    
    # Index on event_category for category-based filtering
    op.create_index(
        'idx_audit_events_event_category',
        'audit_events',
        ['event_category']
    )
    
    # Index on ip_address for IP-based queries (security monitoring)
    op.create_index(
        'idx_audit_events_ip_address',
        'audit_events',
        ['ip_address']
    )
    
    # Index on result for filtering by result status
    op.create_index(
        'idx_audit_events_result',
        'audit_events',
        ['result']
    )
    
    # Index on severity for critical event monitoring
    op.create_index(
        'idx_audit_events_severity',
        'audit_events',
        ['severity']
    )
    
    # Index on created_at for time-based queries and retention cleanup
    op.create_index(
        'idx_audit_events_created_at',
        'audit_events',
        ['created_at']
    )
    
    # Composite index: org_id + created_at (most common query pattern for timeline view)
    op.create_index(
        'idx_audit_org_created',
        'audit_events',
        ['org_id', 'created_at']
    )
    
    # Composite index: user_id + created_at (user-specific audit trail)
    op.create_index(
        'idx_audit_user_created',
        'audit_events',
        ['user_id', 'created_at']
    )
    
    # Composite index: event_type + created_at (event type timeline)
    op.create_index(
        'idx_audit_type_created',
        'audit_events',
        ['event_type', 'created_at']
    )
    
    print("✓ Created audit_events table")
    print("✓ Created check constraints for result and severity enums")
    print("✓ Created 11 indexes for audit query performance:")
    print("  - idx_audit_events_org_id")
    print("  - idx_audit_events_user_id")
    print("  - idx_audit_events_event_type")
    print("  - idx_audit_events_event_category")
    print("  - idx_audit_events_ip_address")
    print("  - idx_audit_events_result")
    print("  - idx_audit_events_severity")
    print("  - idx_audit_events_created_at")
    print("  - idx_audit_org_created (composite)")
    print("  - idx_audit_user_created (composite)")
    print("  - idx_audit_type_created (composite)")
    print("✓ Migration 008 completed successfully")


def downgrade():
    """
    Drop audit_events table and all associated indexes
    """
    # Drop composite indexes
    op.drop_index('idx_audit_type_created', table_name='audit_events')
    op.drop_index('idx_audit_user_created', table_name='audit_events')
    op.drop_index('idx_audit_org_created', table_name='audit_events')
    
    # Drop single-column indexes
    op.drop_index('idx_audit_events_created_at', table_name='audit_events')
    op.drop_index('idx_audit_events_severity', table_name='audit_events')
    op.drop_index('idx_audit_events_result', table_name='audit_events')
    op.drop_index('idx_audit_events_ip_address', table_name='audit_events')
    op.drop_index('idx_audit_events_event_category', table_name='audit_events')
    op.drop_index('idx_audit_events_event_type', table_name='audit_events')
    op.drop_index('idx_audit_events_user_id', table_name='audit_events')
    op.drop_index('idx_audit_events_org_id', table_name='audit_events')
    
    # Drop table (constraints are dropped automatically with the table)
    op.drop_table('audit_events')
    
    print("✓ Dropped audit_events table and all indexes")
    print("✓ Rollback of migration 008 completed successfully")
