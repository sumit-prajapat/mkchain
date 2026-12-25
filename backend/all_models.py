"""
Import all models to ensure they're registered with Base.metadata
This file is imported by Alembic to detect all tables for migrations
"""

# Import base models first
from models import Base

# Import all other models to register them with Base.metadata
from models_auth_security import (
    UserTOTPSecret,
    UserBackupCode,
    PasswordHistory,
    OrganizationSecurityPolicy,
    TOTPRecoveryCode,
    APIKey,
    Session,
    AuditEvent,
    IPWhitelist
)

from models_organization import Organization, OrganizationMember, OrganizationInvite

from models_billing import (
    Subscription,
    UsageMetric,
    Invoice,
    PaymentMethod,
    WebhookEvent,
    RateLimit,
    RetentionCleanupLog
)

# Export Base for Alembic
__all__ = ['Base']
