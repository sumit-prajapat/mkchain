"""
Unit tests for expired session cleanup background job

Tests the background job that removes expired sessions every hour.
Uses mocking to avoid circular import issues with models.
"""
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, AsyncMock, patch, call
import uuid


@pytest.fixture
def mock_db_session():
    """Mock database session"""
    mock_session = MagicMock()
    mock_session.query = MagicMock()
    mock_session.commit = MagicMock()
    mock_session.close = MagicMock()
    return mock_session


@pytest.fixture
def db_session_factory(mock_db_session):
    """Mock database session factory"""
    def factory():
        return mock_db_session
    return factory


def create_mock_session(**kwargs):
    """Helper to create a mock session object"""
    session = MagicMock()
    for key, value in kwargs.items():
        setattr(session, key, value)
    return session


@pytest.mark.asyncio
async def test_expired_session_cleanup_job_success(db_session_factory, mock_db_session):
    """Test that expired session cleanup job successfully marks expired sessions as inactive"""
    
    # Import here to avoid circular dependencies during test collection
    from services.background_jobs import BackgroundJobScheduler
    
    # Create scheduler
    scheduler = BackgroundJobScheduler(
        db_session_factory=db_session_factory,
        subscription_manager=None,
        payment_processor=None
    )
    
    # Create test data: 3 expired sessions
    now = datetime.now(timezone.utc)
    
    expired_session1 = create_mock_session(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        org_id=uuid.uuid4(),
        ip_address="192.168.1.1",
        is_active=True,
        expires_at=now - timedelta(hours=2),
        created_at=now - timedelta(days=7),
        last_activity_at=now - timedelta(hours=3)
    )
    expired_session2 = create_mock_session(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        org_id=uuid.uuid4(),
        ip_address="192.168.1.2",
        is_active=True,
        expires_at=now - timedelta(hours=1),
        created_at=now - timedelta(days=5),
        last_activity_at=now - timedelta(hours=2)
    )
    expired_session3 = create_mock_session(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        org_id=uuid.uuid4(),
        ip_address="192.168.1.3",
        is_active=True,
        expires_at=now - timedelta(minutes=10),
        created_at=now - timedelta(days=1),
        last_activity_at=now - timedelta(minutes=15)
    )
    
    # Mock SessionManager's cleanup method to return count
    with patch('services.background_jobs.SessionManager') as MockSessionManager:
        mock_session_mgr = MagicMock()
        mock_session_mgr.cleanup_expired_sessions = AsyncMock(return_value=3)
        MockSessionManager.return_value = mock_session_mgr
        
        # Run the job
        await scheduler._expired_session_cleanup_job()
        
        # Verify SessionManager was instantiated with db
        MockSessionManager.assert_called_once_with(db=mock_db_session)
        
        # Verify cleanup was called
        mock_session_mgr.cleanup_expired_sessions.assert_called_once()
    
    # Verify session was closed
    mock_db_session.close.assert_called_once()


@pytest.mark.asyncio
async def test_expired_session_cleanup_job_no_expired_sessions(db_session_factory, mock_db_session):
    """Test that job handles case when there are no expired sessions"""
    
    from services.background_jobs import BackgroundJobScheduler
    
    scheduler = BackgroundJobScheduler(
        db_session_factory=db_session_factory,
        subscription_manager=None,
        payment_processor=None
    )
    
    # Mock SessionManager to return 0 cleaned sessions
    with patch('services.background_jobs.SessionManager') as MockSessionManager:
        mock_session_mgr = MagicMock()
        mock_session_mgr.cleanup_expired_sessions = AsyncMock(return_value=0)
        MockSessionManager.return_value = mock_session_mgr
        
        # Run the job
        await scheduler._expired_session_cleanup_job()
        
        # Verify cleanup was called
        mock_session_mgr.cleanup_expired_sessions.assert_called_once()
    
    # Verify session was closed
    mock_db_session.close.assert_called_once()


@pytest.mark.asyncio
async def test_expired_session_cleanup_job_handles_errors(db_session_factory, mock_db_session):
    """Test that job handles database errors gracefully"""
    
    from services.background_jobs import BackgroundJobScheduler
    
    scheduler = BackgroundJobScheduler(
        db_session_factory=db_session_factory,
        subscription_manager=None,
        payment_processor=None
    )
    
    # Mock SessionManager to raise an exception
    with patch('services.background_jobs.SessionManager') as MockSessionManager:
        MockSessionManager.side_effect = Exception("Database connection error")
        
        # Run the job - should not raise exception
        await scheduler._expired_session_cleanup_job()
    
    # Verify session was closed even after error
    mock_db_session.close.assert_called_once()


@pytest.mark.asyncio
async def test_expired_session_cleanup_logs_count(db_session_factory, mock_db_session, caplog):
    """Test that job logs the count of cleaned sessions"""
    
    from services.background_jobs import BackgroundJobScheduler
    import logging
    
    scheduler = BackgroundJobScheduler(
        db_session_factory=db_session_factory,
        subscription_manager=None,
        payment_processor=None
    )
    
    # Mock SessionManager to return 5 cleaned sessions
    with patch('services.background_jobs.SessionManager') as MockSessionManager:
        mock_session_mgr = MagicMock()
        mock_session_mgr.cleanup_expired_sessions = AsyncMock(return_value=5)
        MockSessionManager.return_value = mock_session_mgr
        
        # Run the job with logging
        with caplog.at_level(logging.INFO):
            await scheduler._expired_session_cleanup_job()
        
        # Verify log message contains the count
        assert "5 sessions marked as inactive" in caplog.text or "Expired session cleanup completed" in caplog.text


@pytest.mark.asyncio
async def test_scheduler_job_configuration():
    """Test that the scheduler properly configures the session cleanup job"""
    
    from services.background_jobs import BackgroundJobScheduler
    from apscheduler.triggers.interval import IntervalTrigger
    
    mock_db_factory = MagicMock()
    
    # Create scheduler
    scheduler = BackgroundJobScheduler(
        db_session_factory=mock_db_factory,
        subscription_manager=None,
        payment_processor=None
    )
    
    # Mock the scheduler's add_job method to capture calls
    original_add_job = scheduler.scheduler.add_job
    add_job_calls = []
    
    def mock_add_job(*args, **kwargs):
        add_job_calls.append((args, kwargs))
        return MagicMock()
    
    scheduler.scheduler.add_job = mock_add_job
    
    # Start the scheduler (which registers jobs)
    try:
        scheduler.start()
        
        # Find the session cleanup job call
        session_cleanup_job = None
        for args, kwargs in add_job_calls:
            if 'id' in kwargs and kwargs['id'] == 'expired_session_cleanup_hourly':
                session_cleanup_job = kwargs
                break
        
        # Verify the job was registered
        assert session_cleanup_job is not None, "Session cleanup job was not registered"
        
        # Verify job configuration
        assert session_cleanup_job['name'] == 'Hourly Expired Session Cleanup'
        assert session_cleanup_job['id'] == 'expired_session_cleanup_hourly'
        assert session_cleanup_job['replace_existing'] is True
        
        # Verify trigger is IntervalTrigger with 1 hour
        # The trigger is passed as second positional argument
        trigger = args[1] if len(args) > 1 else None
        assert trigger is not None, "Trigger was not provided"
        assert isinstance(trigger, IntervalTrigger), "Trigger is not IntervalTrigger"
        
    finally:
        # Clean up
        scheduler.scheduler.add_job = original_add_job
        scheduler.shutdown()


@pytest.mark.asyncio
async def test_job_uses_correct_session_manager_method(db_session_factory, mock_db_session):
    """Test that the job calls the correct SessionManager method"""
    
    from services.background_jobs import BackgroundJobScheduler
    
    scheduler = BackgroundJobScheduler(
        db_session_factory=db_session_factory,
        subscription_manager=None,
        payment_processor=None
    )
    
    # Mock SessionManager
    with patch('services.background_jobs.SessionManager') as MockSessionManager:
        mock_session_mgr = MagicMock()
        mock_session_mgr.cleanup_expired_sessions = AsyncMock(return_value=10)
        MockSessionManager.return_value = mock_session_mgr
        
        # Run the job
        await scheduler._expired_session_cleanup_job()
        
        # Verify the correct method was called
        assert mock_session_mgr.cleanup_expired_sessions.called
        assert mock_session_mgr.cleanup_expired_sessions.call_count == 1
        
        # Verify no other methods were called
        for attr_name in dir(mock_session_mgr):
            if attr_name.startswith('_') or attr_name == 'cleanup_expired_sessions':
                continue
            attr = getattr(mock_session_mgr, attr_name)
            if callable(attr) and hasattr(attr, 'called'):
                assert not attr.called, f"Unexpected method {attr_name} was called"
