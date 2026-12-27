"""
Audit Logger Service
Records security-relevant events for compliance and investigation
"""
from sqlalchemy.orm import Session
from sqlalchemy import and_
from dataclasses import dataclass, field
from typing import List, Optional
from datetime import datetime, timezone, timedelta
import uuid
import logging

from models_auth_security import AuditEvent
from models_billing import Subscription


@dataclass
class AuditLogFilters:
    """Optional filters for querying or exporting audit logs."""
    event_type: Optional[str] = None
    user_id: Optional[uuid.UUID] = None
    ip_address: Optional[str] = None
    result: Optional[str] = None
    severity: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None


@dataclass
class PaginatedAuditLogs:
    """One page of audit events plus pagination totals."""
    logs: List[AuditEvent] = field(default_factory=list)
    total_count: int = 0
    page: int = 1
    page_size: int = 50
    total_pages: int = 0

logger = logging.getLogger(__name__)


class AuditLogger:
    """Service for security audit logging"""
    
    # Event type constants
    EVENT_LOGIN_ATTEMPT = "login_attempt"
    EVENT_LOGIN_SUCCESS = "login_success"
    EVENT_LOGIN_FAILURE = "login_failure"
    EVENT_LOGOUT = "logout"
    EVENT_2FA_ENABLED = "2fa_enabled"
    EVENT_2FA_DISABLED = "2fa_disabled"
    EVENT_2FA_VERIFY_SUCCESS = "2fa_verify_success"
    EVENT_2FA_VERIFY_FAILURE = "2fa_verify_failure"
    EVENT_PASSWORD_CHANGED = "password_changed"
    EVENT_PASSWORD_RESET_REQUESTED = "password_reset_requested"
    EVENT_PASSWORD_RESET_COMPLETED = "password_reset_completed"
    EVENT_API_KEY_CREATED = "api_key_created"
    EVENT_API_KEY_REVOKED = "api_key_revoked"
    EVENT_API_KEY_USED = "api_key_used"
    EVENT_SESSION_CREATED = "session_created"
    EVENT_SESSION_REVOKED = "session_revoked"
    EVENT_SESSION_EXPIRED = "session_expired"
    EVENT_ACCESS_DENIED = "access_denied"
    EVENT_IP_BLOCKED = "ip_blocked"
    EVENT_RATE_LIMIT_EXCEEDED = "rate_limit_exceeded"
    EVENT_SECURITY_POLICY_UPDATED = "security_policy_updated"
    EVENT_IP_WHITELIST_ADDED = "ip_whitelist_added"
    EVENT_IP_WHITELIST_REMOVED = "ip_whitelist_removed"
    
    # Event categories
    CATEGORY_AUTHENTICATION = "authentication"
    CATEGORY_AUTHORIZATION = "authorization"
    CATEGORY_CONFIGURATION = "configuration"
    CATEGORY_SESSION = "session"
    CATEGORY_API_KEY = "api_key"
    
    # Result types
    RESULT_SUCCESS = "success"
    RESULT_FAILURE = "failure"
    RESULT_BLOCKED = "blocked"
    
    # Severity levels
    SEVERITY_INFO = "info"
    SEVERITY_WARNING = "warning"
    SEVERITY_CRITICAL = "critical"
    
    def __init__(self, db: Session):
        self.db = db
    
    async def log_event(
        self,
        org_id: uuid.UUID,
        user_id: Optional[uuid.UUID],
        event_type: str,
        event_category: str,
        ip_address: str,
        user_agent: Optional[str] = None,
        metadata: Optional[dict] = None,
        result: str = RESULT_SUCCESS,
        severity: str = SEVERITY_INFO
    ) -> None:
        """
        Log an audit event
        
        This is non-blocking - failures will be logged but won't block the main request
        
        Args:
            org_id: Organization UUID
            user_id: User UUID (optional for system events)
            event_type: Type of event (e.g., "login_success")
            event_category: Category (authentication, authorization, configuration)
            ip_address: Source IP address
            user_agent: User agent string
            metadata: Additional event-specific data (JSON)
            result: success, failure, or blocked
            severity: info, warning, or critical
        """
        try:
            audit_event = AuditEvent(
                id=uuid.uuid4(),
                org_id=org_id,
                user_id=user_id,
                event_type=event_type,
                event_category=event_category,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata=metadata or {},
                result=result,
                severity=severity,
                created_at=datetime.now(timezone.utc)
            )
            
            self.db.add(audit_event)
            self.db.commit()
            
        except Exception as e:
            # Log the error but don't block the main request
            logger.error(f"Failed to log audit event {event_type}: {e}")
            self.db.rollback()
    
    def log_event_sync(
        self,
        org_id: uuid.UUID,
        user_id: Optional[uuid.UUID],
        event_type: str,
        event_category: str,
        ip_address: str,
        user_agent: Optional[str] = None,
        metadata: Optional[dict] = None,
        result: str = RESULT_SUCCESS,
        severity: str = SEVERITY_INFO
    ) -> None:
        """
        Synchronous version of log_event for non-async contexts
        
        Args:
            Same as log_event()
        """
        try:
            audit_event = AuditEvent(
                id=uuid.uuid4(),
                org_id=org_id,
                user_id=user_id,
                event_type=event_type,
                event_category=event_category,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata=metadata or {},
                result=result,
                severity=severity,
                created_at=datetime.now(timezone.utc)
            )
            
            self.db.add(audit_event)
            self.db.commit()
            
        except Exception as e:
            # Log the error but don't block the main request
            logger.error(f"Failed to log audit event {event_type}: {e}")
            self.db.rollback()
    
    async def query_audit_logs(
        self,
        org_id: uuid.UUID,
        event_type: Optional[str] = None,
        user_id: Optional[uuid.UUID] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        result: Optional[str] = None,
        severity: Optional[str] = None,
        page: int = 1,
        page_size: int = 50
    ) -> dict:
        """
        Query audit logs with filtering and pagination
        
        Args:
            org_id: Organization UUID
            event_type: Filter by event type (optional)
            user_id: Filter by user UUID (optional)
            start_date: Start of date range (optional)
            end_date: End of date range (optional)
            result: Filter by result: success, failure, blocked (optional)
            severity: Filter by severity: info, warning, critical (optional)
            page: Page number (default 1)
            page_size: Items per page (default 50, max 100)
            
        Returns:
            dict with logs and pagination info
        """
        try:
            # Enforce max page size
            page_size = min(page_size, 100)
            
            # Build query with org isolation
            query = self.db.query(AuditEvent).filter(AuditEvent.org_id == org_id)
            
            # Apply filters
            if event_type:
                query = query.filter(AuditEvent.event_type == event_type)
            
            if user_id:
                query = query.filter(AuditEvent.user_id == user_id)
            
            if start_date:
                query = query.filter(AuditEvent.created_at >= start_date)
            
            if end_date:
                query = query.filter(AuditEvent.created_at <= end_date)
            
            if result:
                query = query.filter(AuditEvent.result == result)
            
            if severity:
                query = query.filter(AuditEvent.severity == severity)
            
            # Get total count
            total_count = query.count()
            
            # Calculate pagination
            total_pages = (total_count + page_size - 1) // page_size if total_count > 0 else 0
            offset = (page - 1) * page_size
            
            # Get paginated results, ordered by newest first
            logs = query.order_by(AuditEvent.created_at.desc()).offset(offset).limit(page_size).all()
            
            return {
                "logs": logs,
                "pagination": {
                    "page": page,
                    "page_size": page_size,
                    "total_pages": total_pages,
                    "total_count": total_count
                }
            }
            
        except Exception as e:
            logger.error(f"Failed to query audit logs: {e}")
            raise
    
    async def export_audit_logs_csv(
        self,
        org_id: uuid.UUID,
        event_type: Optional[str] = None,
        user_id: Optional[uuid.UUID] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        result: Optional[str] = None,
        severity: Optional[str] = None
    ) -> str:
        """
        Export audit logs as CSV
        
        Args:
            Same filtering options as query_audit_logs
            
        Returns:
            CSV string with all matching audit logs
        """
        try:
            import csv
            from io import StringIO
            
            # Build query with org isolation (no pagination for export)
            query = self.db.query(AuditEvent).filter(AuditEvent.org_id == org_id)
            
            # Apply filters
            if event_type:
                query = query.filter(AuditEvent.event_type == event_type)
            
            if user_id:
                query = query.filter(AuditEvent.user_id == user_id)
            
            if start_date:
                query = query.filter(AuditEvent.created_at >= start_date)
            
            if end_date:
                query = query.filter(AuditEvent.created_at <= end_date)
            
            if result:
                query = query.filter(AuditEvent.result == result)
            
            if severity:
                query = query.filter(AuditEvent.severity == severity)
            
            # Get all matching logs
            logs = query.order_by(AuditEvent.created_at.desc()).all()
            
            # Create CSV
            output = StringIO()
            writer = csv.writer(output)
            
            # Write header
            writer.writerow([
                'Timestamp',
                'Event Type',
                'Event Category',
                'User ID',
                'IP Address',
                'User Agent',
                'Result',
                'Severity',
                'Metadata'
            ])
            
            # Write data rows
            for log in logs:
                import json
                writer.writerow([
                    log.created_at.isoformat(),
                    log.event_type,
                    log.event_category,
                    str(log.user_id) if log.user_id else '',
                    log.ip_address,
                    log.user_agent or '',
                    log.result,
                    log.severity,
                    json.dumps(log.event_metadata) if log.event_metadata else ''
                ])
            
            return output.getvalue()
            
        except Exception as e:
            logger.error(f"Failed to export audit logs: {e}")
            raise

    async def cleanup_old_logs(self) -> int:
        """
        Background job to delete audit logs beyond retention period
        
        Retention periods based on organization tier:
        - Free/Pro tier: 90 days
        - Enterprise tier: 1 year (365 days)
        
        Returns:
            Number of audit logs deleted
        """
        try:
            now = datetime.now(timezone.utc)
            deleted_count = 0
            
            # Get all organizations with their subscription tiers
            subscriptions = self.db.query(Subscription).all()
            
            for subscription in subscriptions:
                try:
                    # Determine retention period based on plan tier
                    if subscription.plan_tier == 'enterprise':
                        retention_days = 365  # 1 year for Enterprise
                    else:
                        retention_days = 90  # 90 days for Free/Pro
                    
                    cutoff_date = now - timedelta(days=retention_days)
                    
                    # Delete audit logs older than cutoff date for this organization
                    result = self.db.query(AuditEvent).filter(
                        and_(
                            AuditEvent.org_id == subscription.org_id,
                            AuditEvent.created_at < cutoff_date
                        )
                    ).delete(synchronize_session=False)
                    
                    if result > 0:
                        logger.info(
                            f"Deleted {result} audit logs for org {subscription.org_id} "
                            f"(tier: {subscription.plan_tier}, retention: {retention_days} days)"
                        )
                        deleted_count += result
                    
                except Exception as e:
                    logger.error(
                        f"Failed to cleanup audit logs for org {subscription.org_id}: {e}"
                    )
                    continue
            
            self.db.commit()
            logger.info(f"Audit log cleanup completed: {deleted_count} total logs deleted")
            return deleted_count
            
        except Exception as e:
            logger.error(f"Audit log cleanup job failed: {e}")
            self.db.rollback()
            return 0
    
    async def query_audit_logs(
        self,
        org_id: uuid.UUID,
        filters: AuditLogFilters,
        page: int = 1,
        page_size: int = 50
    ) -> PaginatedAuditLogs:
        """
        Query audit logs with filtering and pagination
        
        Args:
            org_id: Organization UUID (enforces org-level isolation)
            filters: AuditLogFilters object with optional filters
            page: Page number (1-indexed)
            page_size: Number of results per page (max 100)
        
        Returns:
            PaginatedAuditLogs with logs and pagination info
        """
        try:
            # Enforce max page size
            page_size = min(page_size, 100)
            
            # Build query with org isolation
            query = self.db.query(AuditEvent).filter(AuditEvent.org_id == org_id)
            
            # Apply filters
            if filters.event_type:
                query = query.filter(AuditEvent.event_type == filters.event_type)
            
            if filters.user_id:
                query = query.filter(AuditEvent.user_id == filters.user_id)
            
            if filters.ip_address:
                query = query.filter(AuditEvent.ip_address == filters.ip_address)
            
            if filters.result:
                query = query.filter(AuditEvent.result == filters.result)
            
            if filters.severity:
                query = query.filter(AuditEvent.severity == filters.severity)
            
            if filters.start_date:
                query = query.filter(AuditEvent.created_at >= filters.start_date)
            
            if filters.end_date:
                query = query.filter(AuditEvent.created_at <= filters.end_date)
            
            # Get total count
            total_count = query.count()
            
            # Calculate pagination
            total_pages = (total_count + page_size - 1) // page_size
            offset = (page - 1) * page_size
            
            # Get paginated results ordered by created_at descending (newest first)
            logs = query.order_by(AuditEvent.created_at.desc()).offset(offset).limit(page_size).all()
            
            return PaginatedAuditLogs(
                logs=logs,
                total_count=total_count,
                page=page,
                page_size=page_size,
                total_pages=total_pages
            )
            
        except Exception as e:
            logger.error(f"Failed to query audit logs: {e}")
            raise
    
    async def export_audit_logs(
        self,
        org_id: uuid.UUID,
        filters: AuditLogFilters,
        format: str = "csv"
    ) -> bytes:
        """
        Export audit logs as CSV
        
        Args:
            org_id: Organization UUID (enforces org-level isolation)
            filters: AuditLogFilters object with optional filters
            format: Export format (currently only "csv" supported)
        
        Returns:
            CSV content as bytes
        """
        try:
            # Build query with org isolation (no pagination for export)
            query = self.db.query(AuditEvent).filter(AuditEvent.org_id == org_id)
            
            # Apply filters (same as query_audit_logs)
            if filters.event_type:
                query = query.filter(AuditEvent.event_type == filters.event_type)
            
            if filters.user_id:
                query = query.filter(AuditEvent.user_id == filters.user_id)
            
            if filters.ip_address:
                query = query.filter(AuditEvent.ip_address == filters.ip_address)
            
            if filters.result:
                query = query.filter(AuditEvent.result == filters.result)
            
            if filters.severity:
                query = query.filter(AuditEvent.severity == filters.severity)
            
            if filters.start_date:
                query = query.filter(AuditEvent.created_at >= filters.start_date)
            
            if filters.end_date:
                query = query.filter(AuditEvent.created_at <= filters.end_date)
            
            # Get all matching logs
            logs = query.order_by(AuditEvent.created_at.desc()).all()
            
            # Generate CSV
            output = io.StringIO()
            writer = csv.writer(output)
            
            # Write header
            writer.writerow([
                'id',
                'timestamp',
                'event_type',
                'event_category',
                'user_id',
                'ip_address',
                'user_agent',
                'result',
                'severity',
                'metadata'
            ])
            
            # Write rows
            for log in logs:
                writer.writerow([
                    str(log.id),
                    log.created_at.isoformat() if log.created_at else '',
                    log.event_type,
                    log.event_category,
                    str(log.user_id) if log.user_id else '',
                    log.ip_address,
                    log.user_agent or '',
                    log.result,
                    log.severity,
                    str(log.event_metadata) if log.event_metadata else '{}'
                ])
            
            # Return as bytes
            return output.getvalue().encode('utf-8')
            
        except Exception as e:
            logger.error(f"Failed to export audit logs: {e}")
            raise
    
    async def cleanup_old_logs(self, org_id: Optional[uuid.UUID] = None) -> int:
        """
        Background job to remove logs beyond retention period
        
        Retention periods based on organization tier:
        - Free/Pro: 90 days
        - Enterprise: 365 days (1 year)
        
        Args:
            org_id: Optional organization UUID. If None, cleans up for all organizations.
        
        Returns:
            Number of logs deleted
        """
        try:
            deleted_count = 0
            
            # If org_id specified, clean up for that org only
            if org_id:
                org_ids = [org_id]
            else:
                # Get all unique org_ids from audit_events
                org_ids = [row[0] for row in self.db.query(AuditEvent.org_id).distinct().all()]
            
            for org_id in org_ids:
                # Determine retention period based on subscription tier
                retention_days = await self._get_retention_days(org_id)
                cutoff_date = datetime.now(timezone.utc) - timedelta(days=retention_days)
                
                # Delete old logs for this organization
                result = self.db.query(AuditEvent).filter(
                    and_(
                        AuditEvent.org_id == org_id,
                        AuditEvent.created_at < cutoff_date
                    )
                ).delete(synchronize_session=False)
                
                deleted_count += result
            
            self.db.commit()
            logger.info(f"Cleaned up {deleted_count} old audit logs")
            return deleted_count
            
        except Exception as e:
            logger.error(f"Failed to cleanup old logs: {e}")
            self.db.rollback()
            raise
    
    async def _get_retention_days(self, org_id: uuid.UUID) -> int:
        """
        Get retention period in days based on organization's subscription tier
        
        Args:
            org_id: Organization UUID
        
        Returns:
            Retention days (90 for Free/Pro, 365 for Enterprise)
        """
        try:
            # Query subscription for this organization
            subscription = self.db.query(Subscription).filter(
                Subscription.org_id == org_id
            ).first()
            
            if subscription and subscription.plan_tier == "enterprise":
                return 365  # 1 year for enterprise
            else:
                return 90  # 90 days for free/pro
                
        except Exception as e:
            logger.warning(f"Could not determine retention for org {org_id}, defaulting to 90 days: {e}")
            return 90  # Default to 90 days on error
