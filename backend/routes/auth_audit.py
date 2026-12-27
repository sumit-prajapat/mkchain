"""
Audit Log API Routes
Handles audit log querying and export operations for security compliance
"""
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session
from typing import Optional
import uuid
import logging
from datetime import datetime

from database import get_db
from middleware.auth_helper import get_current_user_id
from middleware.organization import require_role
from services.audit_logger import AuditLogFilters, AuditLogger
from schemas_auth import (
    AuditLogListResponse,
    AuditEventResponse,
    AuditLogExportRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth/audit-logs", tags=["Audit Logs"])


def get_org_id_from_request(request: Request) -> uuid.UUID:
    """Extract organization ID from request state (set by auth middleware)"""
    org_id = getattr(request.state, "organization_id", None)
    if not org_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Organization ID not found in request context"
        )
    
    # Handle both string and UUID types
    if isinstance(org_id, str):
        try:
            return uuid.UUID(org_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid organization ID format"
            )
    
    return org_id


# ============================================================================
# Audit Log Query Endpoints
# ============================================================================

@router.get("", response_model=AuditLogListResponse, status_code=status.HTTP_200_OK)
async def list_audit_logs(
    request: Request,
    event_type: Optional[str] = None,
    user_id: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    result: Optional[str] = None,
    severity: Optional[str] = None,
    page: int = 1,
    page_size: int = 50,
    current_user_id: str = Depends(get_current_user_id),
    _: None = Depends(require_role(["owner", "admin"])),
    db: Session = Depends(get_db)
):
    """
    Query audit logs with filtering and pagination
    
    Returns audit events for the organization with comprehensive filtering options.
    
    **Access:** Organization administrators only
    
    **Query Parameters:**
    - event_type: Filter by event type (e.g., login_success, api_key_created)
    - user_id: Filter by specific user UUID
    - start_date: Start of date range (ISO 8601 format)
    - end_date: End of date range (ISO 8601 format)
    - result: Filter by result: success, failure, or blocked
    - severity: Filter by severity: info, warning, or critical
    - page: Page number (default 1)
    - page_size: Items per page (default 50, max 100)
    
    **Requirements: 18.3, 18.6, 18.7**
    """
    try:
        # Get organization ID
        org_id = get_org_id_from_request(request)
        
        # Validate result filter
        if result and result not in ['success', 'failure', 'blocked']:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Result must be one of: success, failure, blocked"
            )
        
        # Validate severity filter
        if severity and severity not in ['info', 'warning', 'critical']:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Severity must be one of: info, warning, critical"
            )
        
        # Validate page parameters
        if page < 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Page number must be at least 1"
            )
        
        if page_size < 1 or page_size > 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Page size must be between 1 and 100"
            )
        
        # Parse user_id if provided
        parsed_user_id = None
        if user_id:
            try:
                parsed_user_id = uuid.UUID(user_id)
            except ValueError:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid user_id format"
                )
        
        # Query audit logs
        audit_logger = AuditLogger(db)
        result_data = await audit_logger.query_audit_logs(
            org_id=org_id,
            filters=AuditLogFilters(
                event_type=event_type,
                user_id=parsed_user_id,
                start_date=start_date,
                end_date=end_date,
                result=result,
                severity=severity,
            ),
            page=page,
            page_size=page_size
        )
        
        # Convert to response format
        logs_response = [
            AuditEventResponse(
                id=str(log.id),
                event_type=log.event_type,
                event_category=log.event_category,
                user_id=str(log.user_id) if log.user_id else None,
                ip_address=log.ip_address,
                user_agent=log.user_agent,
                metadata=log.event_metadata,
                result=log.result,
                severity=log.severity,
                created_at=log.created_at
            )
            for log in result_data.logs
        ]
        
        return AuditLogListResponse(
            logs=logs_response,
            pagination={
                "page": result_data.page,
                "page_size": result_data.page_size,
                "total_pages": result_data.total_pages,
                "total_count": result_data.total_count,
            }
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error listing audit logs: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve audit logs"
        )


@router.post("/export", status_code=status.HTTP_200_OK)
async def export_audit_logs(
    request: Request,
    export_request: AuditLogExportRequest,
    current_user_id: str = Depends(get_current_user_id),
    _: None = Depends(require_role(["owner", "admin"])),
    db: Session = Depends(get_db)
):
    """
    Export audit logs as CSV
    
    Generates a CSV file with all matching audit events based on filter criteria.
    Returns the CSV file for download.
    
    **Access:** Organization administrators only
    
    **Body Parameters:**
    - event_type: Filter by event type (optional)
    - user_id: Filter by specific user UUID (optional)
    - start_date: Start of date range (optional)
    - end_date: End of date range (optional)
    - result: Filter by result: success, failure, or blocked (optional)
    - severity: Filter by severity: info, warning, or critical (optional)
    
    **Requirements: 18.4, 18.5, 18.6, 18.7**
    """
    try:
        # Get organization ID
        org_id = get_org_id_from_request(request)
        
        # Parse user_id if provided
        parsed_user_id = None
        if export_request.user_id:
            try:
                parsed_user_id = uuid.UUID(export_request.user_id)
            except ValueError:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid user_id format"
                )
        
        # Export audit logs
        audit_logger = AuditLogger(db)
        csv_data = await audit_logger.export_audit_logs(
            org_id=org_id,
            filters=AuditLogFilters(
                event_type=export_request.event_type,
                user_id=parsed_user_id,
                start_date=export_request.start_date,
                end_date=export_request.end_date,
                result=export_request.result,
                severity=export_request.severity,
            ),
        )
        
        # Generate filename with timestamp
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        filename = f"audit_logs_{org_id}_{timestamp}.csv"
        
        # Return CSV response
        return Response(
            content=csv_data,
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"'
            }
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error exporting audit logs: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to export audit logs"
        )
