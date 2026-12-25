"""
Session Manager Service
Handles user session lifecycle, device tracking, and concurrent session limits
"""
from sqlalchemy.orm import Session as DBSession
from sqlalchemy import and_, desc
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta, timezone
import uuid
import re
import json
import logging
from user_agents import parse
import redis.asyncio as redis

from models_auth_security import Session

logger = logging.getLogger(__name__)


class SessionManager:
    """Service for session lifecycle and device tracking"""
    
    def __init__(self, db: DBSession, redis_client: Optional[redis.Redis] = None, audit_logger=None):
        """
        Initialize SessionManager
        
        Args:
            db: SQLAlchemy database session
            redis_client: Optional Redis client for caching session data
            audit_logger: Optional AuditLogger instance for logging session events
        """
        self.db = db
        self.redis = redis_client
        self.audit_logger = audit_logger
        self.default_expiry_days = 7
        self.cache_ttl_seconds = 300  # 5 minutes cache TTL
        
        # Concurrent session limits by tier
        self.session_limits = {
            "free": 2,
            "pro": 5,
            "enterprise": 10
        }
    
    def _validate_session_binding(
        self,
        session_context: Dict[str, Any],
        current_ip: Optional[str],
        current_user_agent: Optional[str]
    ) -> bool:
        """
        Validate session binding to detect session hijacking
        
        Checks if the current request IP and User-Agent match the session's
        original IP and User-Agent. This helps detect session hijacking attempts
        where an attacker steals a session token but accesses from a different
        device or network.
        
        Args:
            session_context: Session context dictionary with ip_address and user_agent
            current_ip: Current request IP address
            current_user_agent: Current request User-Agent header
            
        Returns:
            True if binding is valid (IP and UA match), False otherwise
            
        Requirements: 10.4
        """
        if not current_ip or not current_user_agent:
            # If no current context provided, skip binding validation
            logger.warning("Session binding validation skipped: missing IP or User-Agent")
            return True
        
        # Validate IP address match
        session_ip = session_context.get("ip_address")
        if session_ip and session_ip != current_ip:
            logger.warning(
                f"Session IP mismatch: session={session_ip}, current={current_ip}"
            )
            return False
        
        # Validate User-Agent match
        # For User-Agent, we check for exact match to detect device changes
        session_ua = session_context.get("user_agent")
        if session_ua and session_ua != current_user_agent:
            logger.warning(
                f"Session User-Agent mismatch: "
                f"session={session_ua[:50]}..., current={current_user_agent[:50]}..."
            )
            return False
        
        return True
    
    def _parse_user_agent(self, user_agent_string: Optional[str]) -> Dict[str, str]:
        """
        Parse user agent string to extract device information
        
        Args:
            user_agent_string: User-Agent header value
            
        Returns:
            Dictionary with device_type, browser, and os
        """
        if not user_agent_string:
            return {
                "device_type": "unknown",
                "browser": "Unknown",
                "os": "Unknown"
            }
        
        try:
            user_agent = parse(user_agent_string)
            
            # Determine device type
            if user_agent.is_mobile:
                device_type = "mobile"
            elif user_agent.is_tablet:
                device_type = "tablet"
            elif user_agent.is_pc:
                device_type = "desktop"
            else:
                device_type = "unknown"
            
            # Extract browser info
            browser = "Unknown"
            if user_agent.browser.family and user_agent.browser.version_string:
                browser = f"{user_agent.browser.family} {user_agent.browser.version_string}"
            elif user_agent.browser.family:
                browser = user_agent.browser.family
            
            # Extract OS info
            os_info = "Unknown"
            if user_agent.os.family and user_agent.os.version_string:
                os_info = f"{user_agent.os.family} {user_agent.os.version_string}"
            elif user_agent.os.family:
                os_info = user_agent.os.family
            
            return {
                "device_type": device_type,
                "browser": browser,
                "os": os_info
            }
        except Exception as e:
            # Fallback to basic parsing if user_agents library fails
            return self._basic_user_agent_parse(user_agent_string)
    
    def _basic_user_agent_parse(self, user_agent_string: str) -> Dict[str, str]:
        """
        Basic fallback user agent parsing using regex patterns
        
        Args:
            user_agent_string: User-Agent header value
            
        Returns:
            Dictionary with device_type, browser, and os
        """
        device_type = "unknown"
        browser = "Unknown"
        os_info = "Unknown"
        
        # Basic device type detection (check iPad before general mobile check)
        if re.search(r'iPad', user_agent_string, re.IGNORECASE):
            device_type = "tablet"
        elif re.search(r'Mobile|Android|iPhone', user_agent_string, re.IGNORECASE):
            if re.search(r'Tablet', user_agent_string, re.IGNORECASE):
                device_type = "tablet"
            else:
                device_type = "mobile"
        else:
            device_type = "desktop"
        
        # Basic browser detection
        if 'Chrome' in user_agent_string:
            match = re.search(r'Chrome/(\d+)', user_agent_string)
            browser = f"Chrome {match.group(1)}" if match else "Chrome"
        elif 'Firefox' in user_agent_string:
            match = re.search(r'Firefox/(\d+)', user_agent_string)
            browser = f"Firefox {match.group(1)}" if match else "Firefox"
        elif 'Safari' in user_agent_string and 'Chrome' not in user_agent_string:
            match = re.search(r'Version/(\d+)', user_agent_string)
            browser = f"Safari {match.group(1)}" if match else "Safari"
        elif 'Edge' in user_agent_string or 'Edg' in user_agent_string:
            match = re.search(r'Edg[e]?/(\d+)', user_agent_string)
            browser = f"Edge {match.group(1)}" if match else "Edge"
        
        # Basic OS detection (check iPad/iPhone before Mac OS X)
        if 'iPhone' in user_agent_string or 'iPad' in user_agent_string:
            match = re.search(r'OS (\d+[_\.]\d+)', user_agent_string)
            os_info = f"iOS {match.group(1).replace('_', '.')}" if match else "iOS"
        elif 'Windows NT 10.0' in user_agent_string:
            os_info = "Windows 10/11"
        elif 'Windows NT' in user_agent_string:
            os_info = "Windows"
        elif 'Mac OS X' in user_agent_string:
            match = re.search(r'Mac OS X (\d+[_\.]\d+)', user_agent_string)
            os_info = f"macOS {match.group(1).replace('_', '.')}" if match else "macOS"
        elif 'Android' in user_agent_string:
            match = re.search(r'Android (\d+)', user_agent_string)
            os_info = f"Android {match.group(1)}" if match else "Android"
        elif 'Linux' in user_agent_string:
            os_info = "Linux"
        
        return {
            "device_type": device_type,
            "browser": browser,
            "os": os_info
        }
    
    def _get_location_from_ip(self, ip_address: str) -> Dict[str, Optional[str]]:
        """
        Get approximate location from IP address (placeholder for future GeoIP integration)
        
        Args:
            ip_address: IPv4 or IPv6 address
            
        Returns:
            Dictionary with country and city (None if not available)
        """
        # TODO: Integrate with GeoIP service (e.g., geoip2, ipapi.co)
        # For now, return None values
        return {
            "country": None,
            "city": None
        }
    
    async def create_session(
        self,
        user_id: uuid.UUID,
        org_id: uuid.UUID,
        ip_address: str,
        user_agent: Optional[str] = None,
        expiry_days: Optional[int] = None
    ) -> Session:
        """
        Create new session with device fingerprinting
        
        Enforces concurrent session limits based on organization tier
        
        Args:
            user_id: UUID of the user
            org_id: UUID of the user's organization
            ip_address: Client IP address (IPv4 or IPv6)
            user_agent: User-Agent header value
            expiry_days: Optional custom expiry in days (defaults to 7)
            
        Returns:
            Created Session object
            
        Requirements: 10.1-10.7
        """
        # Parse device information from user agent
        device_info = self._parse_user_agent(user_agent)
        
        # Get location from IP (placeholder for now)
        location_info = self._get_location_from_ip(ip_address)
        
        # Calculate expiry time
        expiry = expiry_days or self.default_expiry_days
        expires_at = datetime.now(timezone.utc) + timedelta(days=expiry)
        
        # Create session record
        session = Session(
            id=uuid.uuid4(),
            user_id=user_id,
            org_id=org_id,
            ip_address=ip_address,
            user_agent=user_agent,
            device_type=device_info["device_type"],
            browser=device_info["browser"],
            os=device_info["os"],
            country=location_info["country"],
            city=location_info["city"],
            is_active=True,
            expires_at=expires_at
        )
        
        self.db.add(session)
        self.db.commit()
        self.db.refresh(session)
        
        # Ensure timestamps are set (db.refresh might not populate them in all cases)
        if not session.created_at:
            session.created_at = datetime.now(timezone.utc)
        if not session.last_activity_at:
            session.last_activity_at = datetime.now(timezone.utc)
        
        # Cache session data in Redis for fast validation
        if self.redis:
            await self._cache_session(session)
        
        # Enforce concurrent session limits after creating new session
        # This will terminate oldest sessions if limit is exceeded
        await self.enforce_concurrent_limit(user_id, org_id)
        
        return session
    
    async def _cache_session(self, session: Session) -> None:
        """
        Cache session data in Redis for fast validation
        
        Args:
            session: Session object to cache
            
        Requirements: 10.1-10.7, 19.5
        """
        if not self.redis:
            return
        
        try:
            # Build session context for caching
            context = {
                "session_id": str(session.id),
                "user_id": str(session.user_id),
                "org_id": str(session.org_id),
                "ip_address": session.ip_address,
                "device_type": session.device_type,
                "browser": session.browser,
                "os": session.os,
                "created_at": session.created_at.isoformat(),
                "last_activity_at": session.last_activity_at.isoformat(),
                "expires_at": session.expires_at.isoformat(),
                "is_active": session.is_active
            }
            
            # Calculate TTL (min of cache_ttl and time until expiry)
            now = datetime.now(timezone.utc)
            time_until_expiry = int((session.expires_at - now).total_seconds())
            ttl = min(self.cache_ttl_seconds, time_until_expiry)
            
            # Cache with TTL
            cache_key = f"session:{session.id}"
            await self.redis.setex(
                cache_key,
                ttl,
                json.dumps(context)
            )
            
        except Exception as e:
            # Log error but don't fail - graceful degradation
            import logging
            logging.error(f"Failed to cache session {session.id}: {e}")
    
    async def _invalidate_cache(self, session_id: uuid.UUID) -> None:
        """
        Invalidate cached session data in Redis
        
        Args:
            session_id: UUID of the session to invalidate
        """
        if not self.redis:
            return
        
        try:
            cache_key = f"session:{session_id}"
            await self.redis.delete(cache_key)
        except Exception as e:
            import logging
            logging.error(f"Failed to invalidate session cache {session_id}: {e}")
    
    async def get_active_sessions(self, user_id: uuid.UUID) -> List[Session]:
        """
        List all active sessions for user
        
        Args:
            user_id: UUID of the user
            
        Returns:
            List of active Session objects ordered by last activity (most recent first)
        """
        sessions = self.db.query(Session).filter(
            and_(
                Session.user_id == user_id,
                Session.is_active == True,
                Session.expires_at > datetime.now(timezone.utc)
            )
        ).order_by(desc(Session.last_activity_at)).all()
        
        return sessions
    
    async def validate_session(
        self,
        session_id: uuid.UUID,
        current_ip: Optional[str] = None,
        current_user_agent: Optional[str] = None,
        enforce_binding: bool = True
    ) -> Optional[Dict[str, Any]]:
        """
        Validate session and return context (cached in Redis if available)
        
        Implements session binding validation to detect session hijacking by
        validating the current request's IP and User-Agent against the session's
        original values.
        
        Uses Redis caching with 5-minute TTL for performance optimization.
        
        Args:
            session_id: UUID of the session
            current_ip: Current request IP address for binding validation
            current_user_agent: Current request User-Agent for binding validation
            enforce_binding: If True, enforce IP and User-Agent matching
            
        Returns:
            Dictionary with session context (user_id, org_id, etc.) or None if invalid
            
        Requirements: 10.1-10.7, 19.5
        """
        # Check Redis cache first
        if self.redis:
            try:
                cache_key = f"session:{session_id}"
                cached = await self.redis.get(cache_key)
                if cached:
                    context = json.loads(cached)
                    # Verify the session is still active from cache
                    if context.get("is_active"):
                        # Parse expires_at and check if still valid
                        expires_at = datetime.fromisoformat(context["expires_at"])
                        if expires_at > datetime.now(timezone.utc):
                            # Perform session binding validation on cached data
                            if enforce_binding:
                                binding_valid = self._validate_session_binding(
                                    context, current_ip, current_user_agent
                                )
                                if not binding_valid:
                                    logger.warning(
                                        f"Session binding validation failed for cached session {session_id}"
                                    )
                                    return None
                            return context
                    # If inactive or expired in cache, invalidate and fall through to DB
                    await self._invalidate_cache(session_id)
            except Exception as e:
                logger.error(f"Redis cache lookup failed for session {session_id}: {e}")
                # Fall through to database lookup
        
        # Cache miss or Redis unavailable - query database
        session = self.db.query(Session).filter(
            Session.id == session_id
        ).first()
        
        if not session:
            logger.debug(f"Session {session_id} not found in database")
            return None
        
        # Check if session is valid
        now = datetime.now(timezone.utc)
        
        if not session.is_active:
            logger.debug(f"Session {session_id} is not active")
            return None
        
        if session.revoked_at:
            logger.debug(f"Session {session_id} has been revoked")
            return None
        
        if session.expires_at < now:
            # Automatically invalidate expired session
            logger.info(f"Session {session_id} expired, invalidating")
            session.is_active = False
            self.db.commit()
            return None
        
        # Build session context
        context = {
            "session_id": str(session.id),
            "user_id": str(session.user_id),
            "org_id": str(session.org_id),
            "ip_address": session.ip_address,
            "user_agent": session.user_agent,  # Include user_agent for binding validation
            "device_type": session.device_type,
            "browser": session.browser,
            "os": session.os,
            "is_active": session.is_active,  # Include is_active for cache validation
            "created_at": session.created_at.isoformat(),
            "last_activity_at": session.last_activity_at.isoformat(),
            "expires_at": session.expires_at.isoformat()
        }
        
        # Perform session binding validation
        if enforce_binding:
            binding_valid = self._validate_session_binding(
                context, current_ip, current_user_agent
            )
            if not binding_valid:
                logger.warning(
                    f"Session binding validation failed for session {session_id}"
                )
                return None
        
        # Cache in Redis with 5-minute TTL (limited to session expiry)
        if self.redis:
            try:
                time_until_expiry = int((session.expires_at - now).total_seconds())
                ttl = min(self.cache_ttl_seconds, time_until_expiry)
                cache_key = f"session:{session_id}"
                await self.redis.setex(cache_key, ttl, json.dumps(context))
                logger.debug(f"Session {session_id} cached with {ttl}s TTL")
            except Exception as e:
                logger.error(f"Failed to cache session {session_id}: {e}")
        
        return context
    
    async def update_last_activity(self, session_id: uuid.UUID) -> None:
        """
        Update last_activity_at timestamp on each authenticated request
        
        Args:
            session_id: UUID of the session
            
        Requirements: 10.3
        """
        session = self.db.query(Session).filter(
            Session.id == session_id
        ).first()
        
        if session and session.is_active:
            session.last_activity_at = datetime.now(timezone.utc)
            self.db.commit()
            
            # Invalidate cache entry to force refresh on next validation
            await self._invalidate_cache(session_id)
    
    async def revoke_session(self, session_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """
        Revoke specific session
        
        Args:
            session_id: UUID of the session to revoke
            user_id: UUID of the user (for authorization check)
            
        Returns:
            True if session was revoked, False if not found or unauthorized
            
        Requirements: 11.1
        """
        session = self.db.query(Session).filter(
            and_(
                Session.id == session_id,
                Session.user_id == user_id  # Ensure user owns the session
            )
        ).first()
        
        if not session:
            return False
        
        session.is_active = False
        session.revoked_at = datetime.now(timezone.utc)
        self.db.commit()
        
        # Clear cache
        await self._invalidate_cache(session_id)
        
        return True
    
    async def revoke_all_sessions(
        self,
        user_id: uuid.UUID,
        except_session_id: Optional[uuid.UUID] = None
    ) -> int:
        """
        Revoke all user sessions except specified one
        
        Typically used when password changes or for "logout everywhere" functionality
        
        Args:
            user_id: UUID of the user
            except_session_id: Optional session ID to preserve (usually current session)
            
        Returns:
            Number of sessions revoked
            
        Requirements: 11.2, 11.3
        """
        query = self.db.query(Session).filter(
            and_(
                Session.user_id == user_id,
                Session.is_active == True
            )
        )
        
        if except_session_id:
            query = query.filter(Session.id != except_session_id)
        
        sessions = query.all()
        
        now = datetime.now(timezone.utc)
        count = 0
        
        for session in sessions:
            session.is_active = False
            session.revoked_at = now
            count += 1
            
            # Clear cache
            await self._invalidate_cache(session.id)
        
        self.db.commit()
        
        return count
    
    async def cleanup_expired_sessions(self) -> int:
        """
        Background job to remove expired sessions
        
        Returns:
            Number of sessions cleaned up
        """
        now = datetime.now(timezone.utc)
        
        # Find expired sessions that are still marked as active
        sessions = self.db.query(Session).filter(
            and_(
                Session.is_active == True,
                Session.expires_at < now
            )
        ).all()
        
        count = 0
        for session in sessions:
            session.is_active = False
            count += 1
        
        self.db.commit()
        
        return count
    
    async def enforce_concurrent_limit(self, user_id: uuid.UUID, org_id: uuid.UUID) -> None:
        """
        Terminate oldest sessions if limit exceeded based on organization tier
        
        Args:
            user_id: UUID of the user
            org_id: UUID of the organization
        """
        # Get organization tier from database
        # Note: This would need to query the organizations table
        # For now, we'll use a default limit or query it
        from models_organization import Organization
        
        org = self.db.query(Organization).filter(
            Organization.id == org_id
        ).first()
        
        if not org:
            # Default to free tier limit if org not found
            limit = self.session_limits.get("free", 2)
        else:
            tier = org.plan_tier.lower() if org.plan_tier else "free"
            limit = self.session_limits.get(tier, 2)
        
        # Get all active sessions for user
        active_sessions = await self.get_active_sessions(user_id)
        
        # If we're over the limit, terminate oldest sessions
        if len(active_sessions) > limit:
            # Sort by last activity (oldest first)
            active_sessions.sort(key=lambda s: s.last_activity_at)
            
            # Terminate oldest sessions to get back to limit
            sessions_to_terminate = active_sessions[:len(active_sessions) - limit]
            
            now = datetime.now(timezone.utc)
            for session in sessions_to_terminate:
                session.is_active = False
                session.revoked_at = now
                
                # Log session auto-termination to audit logger
                if self.audit_logger:
                    try:
                        await self.audit_logger.log_event(
                            org_id=org_id,
                            user_id=user_id,
                            event_type=self.audit_logger.EVENT_SESSION_REVOKED,
                            event_category=self.audit_logger.CATEGORY_SESSION,
                            ip_address=session.ip_address,
                            user_agent=session.user_agent,
                            metadata={
                                "session_id": str(session.id),
                                "reason": "concurrent_session_limit_exceeded",
                                "tier": tier if org else "free",
                                "limit": limit,
                                "device_type": session.device_type,
                                "browser": session.browser,
                                "os": session.os
                            },
                            result=self.audit_logger.RESULT_SUCCESS,
                            severity=self.audit_logger.SEVERITY_INFO
                        )
                    except Exception as e:
                        logger.warning(f"Failed to log session auto-termination audit event: {e}")
            
            self.db.commit()
    
    async def get_session_count(self, user_id: uuid.UUID) -> int:
        """
        Get count of active sessions for user
        
        Args:
            user_id: UUID of the user
            
        Returns:
            Number of active sessions
        """
        count = self.db.query(Session).filter(
            and_(
                Session.user_id == user_id,
                Session.is_active == True,
                Session.expires_at > datetime.now(timezone.utc)
            )
        ).count()
        
        return count
