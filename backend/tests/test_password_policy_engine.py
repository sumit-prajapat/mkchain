"""
Unit tests for PasswordPolicyEngine
Tests password complexity validation, strength calculation, and history tracking
"""
import pytest
from datetime import datetime, timedelta
import bcrypt
import uuid
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from unittest.mock import AsyncMock, patch
import httpx

from models import Base
from models_auth_security import PasswordHistory, OrganizationSecurityPolicy
from services.password_policy_engine import PasswordPolicyEngine, PasswordValidationResult, PasswordStrength, BreachCheckResult


# Test database setup
TEST_DATABASE_URL = "sqlite:///:memory:"


@pytest.fixture
def db_session():
    """Create a test database session"""
    engine = create_engine(TEST_DATABASE_URL)
    
    # Only create the tables we need for these tests
    PasswordHistory.__table__.create(engine, checkfirst=True)
    OrganizationSecurityPolicy.__table__.create(engine, checkfirst=True)
    
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()
    
    yield session
    
    session.close()
    # Clean up
    PasswordHistory.__table__.drop(engine, checkfirst=True)
    OrganizationSecurityPolicy.__table__.drop(engine, checkfirst=True)


@pytest.fixture
def password_engine(db_session):
    """Create PasswordPolicyEngine instance"""
    return PasswordPolicyEngine(db_session)


@pytest.fixture
def sample_user_id():
    """Generate a sample user ID"""
    return uuid.uuid4()


@pytest.fixture
def sample_org_id():
    """Generate a sample organization ID"""
    return uuid.uuid4()


class TestPasswordComplexityValidation:
    """Test password complexity validation"""
    
    def test_valid_password(self, password_engine):
        """Test validation with valid password meeting all requirements"""
        result = password_engine.validate_password_complexity("SecureP@ss123")
        
        assert result.valid is True
        assert all(result.requirements_met.values())
        assert len(result.feedback) == 0
    
    def test_too_short_password(self, password_engine):
        """Test password shorter than 8 characters"""
        result = password_engine.validate_password_complexity("Pass1!")
        
        assert result.valid is False
        assert result.requirements_met["min_length"] is False
        assert "at least 8 characters" in result.feedback[0].lower()
    
    def test_too_long_password(self, password_engine):
        """Test password longer than 100 characters"""
        long_password = "A" * 101 + "a1!"
        result = password_engine.validate_password_complexity(long_password)
        
        assert result.valid is False
        assert result.requirements_met["max_length"] is False
        assert "must not exceed 100 characters" in result.feedback[0]
    
    def test_missing_uppercase(self, password_engine):
        """Test password without uppercase letter"""
        result = password_engine.validate_password_complexity("password123!")
        
        assert result.valid is False
        assert result.requirements_met["uppercase"] is False
        assert "uppercase letter" in result.feedback[0].lower()
    
    def test_missing_lowercase(self, password_engine):
        """Test password without lowercase letter"""
        result = password_engine.validate_password_complexity("PASSWORD123!")
        
        assert result.valid is False
        assert result.requirements_met["lowercase"] is False
        assert "lowercase letter" in result.feedback[0].lower()
    
    def test_missing_number(self, password_engine):
        """Test password without number"""
        result = password_engine.validate_password_complexity("SecurePass!")
        
        assert result.valid is False
        assert result.requirements_met["number"] is False
        assert "number" in result.feedback[0].lower()
    
    def test_missing_special_char(self, password_engine):
        """Test password without special character"""
        result = password_engine.validate_password_complexity("SecurePass123")
        
        assert result.valid is False
        assert result.requirements_met["special_char"] is False
        assert "special character" in result.feedback[0].lower()
    
    def test_multiple_missing_requirements(self, password_engine):
        """Test password with multiple missing requirements"""
        result = password_engine.validate_password_complexity("pass")
        
        assert result.valid is False
        assert len(result.feedback) > 2  # Multiple feedback items
        assert result.requirements_met["min_length"] is False
        assert result.requirements_met["uppercase"] is False
        assert result.requirements_met["number"] is False
        assert result.requirements_met["special_char"] is False
    
    def test_various_special_characters(self, password_engine):
        """Test that various special characters are accepted"""
        special_chars = "!@#$%^&*(),.?\":{}|<>_-+=[]\\\/;'`~"
        
        for char in special_chars:
            password = f"SecureP{char}ss123"
            result = password_engine.validate_password_complexity(password)
            assert result.requirements_met["special_char"] is True, f"Failed for character: {char}"


class TestPasswordStrengthCalculation:
    """Test password strength scoring"""
    
    def test_weak_password(self, password_engine):
        """Test weak password (simple, short)"""
        result = password_engine.calculate_password_strength("Pass123!")
        
        assert result.level == "weak"
        assert result.score < 40
    
    def test_fair_password(self, password_engine):
        """Test fair password (moderate complexity)"""
        result = password_engine.calculate_password_strength("MyPassword123!")
        
        assert result.level in ["fair", "strong"]
        assert 40 <= result.score < 80
    
    def test_strong_password(self, password_engine):
        """Test strong password (good complexity)"""
        result = password_engine.calculate_password_strength("MyS3cur3P@ssw0rd!")
        
        assert result.level in ["strong", "very strong"]
        assert result.score >= 60
    
    def test_very_strong_password(self, password_engine):
        """Test very strong password (high complexity)"""
        result = password_engine.calculate_password_strength("xK9$mQ2#vL8@wN5%pR7!")
        
        assert result.level == "very strong"
        assert result.score >= 80
    
    def test_repeated_characters_penalty(self, password_engine):
        """Test penalty for repeated characters"""
        weak = password_engine.calculate_password_strength("Paaaassword123!")
        strong = password_engine.calculate_password_strength("SecurePassword123!")
        
        # Repeated characters should lower the score
        assert weak.score < strong.score
    
    def test_sequential_characters_penalty(self, password_engine):
        """Test penalty for sequential characters"""
        weak = password_engine.calculate_password_strength("Abcdefg123!")
        strong = password_engine.calculate_password_strength("SecurePass456!")
        
        # Sequential characters should lower the score
        assert weak.score < strong.score
    
    def test_common_word_penalty(self, password_engine):
        """Test penalty for common words"""
        weak = password_engine.calculate_password_strength("Password123!")
        strong = password_engine.calculate_password_strength("Xkf9m2Qv8L!")
        
        # Common words should significantly lower the score
        assert weak.score < strong.score
    
    def test_length_bonus(self, password_engine):
        """Test longer passwords get higher scores"""
        short = password_engine.calculate_password_strength("Pass123!")
        medium = password_engine.calculate_password_strength("MyPassword123!")
        long = password_engine.calculate_password_strength("MyVeryLongAndSecurePassword123!")
        
        assert short.score < medium.score < long.score
    
    def test_character_diversity_bonus(self, password_engine):
        """Test passwords with more character types score higher"""
        lowercase_only = password_engine.calculate_password_strength("passwordpassword")
        with_upper = password_engine.calculate_password_strength("Passwordpassword")
        with_number = password_engine.calculate_password_strength("Passwordpassword1")
        with_special = password_engine.calculate_password_strength("Passwordpassword1!")
        
        assert lowercase_only.score < with_upper.score < with_number.score < with_special.score


class TestPasswordHistory:
    """Test password history checking"""
    
    def test_empty_history(self, password_engine, sample_user_id):
        """Test checking history when no previous passwords"""
        result = password_engine.check_password_history(sample_user_id, "NewPassword123!")
        
        assert result is False  # No history, so password is not in history
    
    def test_password_in_history(self, password_engine, db_session, sample_user_id):
        """Test password matches one in history"""
        password = "OldPassword123!"
        password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        
        # Add to history
        history = PasswordHistory(
            id=uuid.uuid4(),
            user_id=sample_user_id,
            password_hash=password_hash,
            created_at=datetime.utcnow()
        )
        db_session.add(history)
        db_session.commit()
        
        # Check if same password is in history
        result = password_engine.check_password_history(sample_user_id, password)
        assert result is True
    
    def test_password_not_in_history(self, password_engine, db_session, sample_user_id):
        """Test password not in history"""
        old_password = "OldPassword123!"
        old_hash = bcrypt.hashpw(old_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        
        # Add old password to history
        history = PasswordHistory(
            id=uuid.uuid4(),
            user_id=sample_user_id,
            password_hash=old_hash,
            created_at=datetime.utcnow()
        )
        db_session.add(history)
        db_session.commit()
        
        # Check different password
        result = password_engine.check_password_history(sample_user_id, "NewPassword123!")
        assert result is False
    
    def test_last_five_passwords_only(self, password_engine, db_session, sample_user_id):
        """Test only last 5 passwords are checked"""
        # Add 6 passwords to history
        passwords = []
        for i in range(6):
            password = f"Password{i}!@#"
            password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
            passwords.append((password, password_hash))
            
            history = PasswordHistory(
                id=uuid.uuid4(),
                user_id=sample_user_id,
                password_hash=password_hash,
                created_at=datetime.utcnow() - timedelta(days=(6 - i))
            )
            db_session.add(history)
        
        db_session.commit()
        
        # The oldest password (index 0) should not be in checked history
        result = password_engine.check_password_history(sample_user_id, passwords[0][0])
        assert result is False
        
        # The most recent password (index 5) should be in checked history
        result = password_engine.check_password_history(sample_user_id, passwords[5][0])
        assert result is True


class TestAddToPasswordHistory:
    """Test adding passwords to history"""
    
    def test_add_password_to_history(self, password_engine, db_session, sample_user_id):
        """Test adding a password hash to history"""
        password_hash = bcrypt.hashpw(b"NewPassword123!", bcrypt.gensalt()).decode('utf-8')
        
        password_engine.add_to_password_history(sample_user_id, password_hash)
        
        # Verify it was added
        history = db_session.query(PasswordHistory).filter(
            PasswordHistory.user_id == sample_user_id
        ).first()
        
        assert history is not None
        assert history.password_hash == password_hash
        assert history.user_id == sample_user_id
    
    def test_multiple_passwords_in_history(self, password_engine, db_session, sample_user_id):
        """Test adding multiple passwords to history"""
        for i in range(3):
            password_hash = bcrypt.hashpw(f"Password{i}!@#".encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
            password_engine.add_to_password_history(sample_user_id, password_hash)
        
        # Verify all were added
        history_count = db_session.query(PasswordHistory).filter(
            PasswordHistory.user_id == sample_user_id
        ).count()
        
        assert history_count == 3


class TestPasswordRotationRequired:
    """Test password rotation policy checking"""
    
    def test_no_policy_no_rotation_required(self, password_engine, sample_user_id, sample_org_id):
        """Test rotation not required when no policy exists"""
        rotation_required, last_change = password_engine.check_rotation_required(
            sample_user_id, sample_org_id
        )
        
        assert rotation_required is False
        assert last_change is None
    
    def test_policy_disabled_no_rotation_required(self, password_engine, db_session, sample_user_id, sample_org_id):
        """Test rotation not required when policy disabled"""
        policy = OrganizationSecurityPolicy(
            id=uuid.uuid4(),
            org_id=sample_org_id,
            require_2fa=False,
            enforce_2fa_grace_days=7,
            require_password_rotation=False,  # Disabled
            password_rotation_days=90,
            session_expiry_days=7,
            updated_at=datetime.utcnow()
        )
        db_session.add(policy)
        db_session.commit()
        
        rotation_required, last_change = password_engine.check_rotation_required(
            sample_user_id, sample_org_id
        )
        
        assert rotation_required is False
    
    def test_rotation_required_old_password(self, password_engine, db_session, sample_user_id, sample_org_id):
        """Test rotation required when password is too old"""
        # Create policy requiring rotation every 90 days
        policy = OrganizationSecurityPolicy(
            id=uuid.uuid4(),
            org_id=sample_org_id,
            require_2fa=False,
            enforce_2fa_grace_days=7,
            require_password_rotation=True,
            password_rotation_days=90,
            session_expiry_days=7,
            updated_at=datetime.utcnow()
        )
        db_session.add(policy)
        
        # Add old password (100 days ago)
        password_hash = bcrypt.hashpw(b"OldPassword123!", bcrypt.gensalt()).decode('utf-8')
        history = PasswordHistory(
            id=uuid.uuid4(),
            user_id=sample_user_id,
            password_hash=password_hash,
            created_at=datetime.utcnow() - timedelta(days=100)
        )
        db_session.add(history)
        db_session.commit()
        
        rotation_required, last_change = password_engine.check_rotation_required(
            sample_user_id, sample_org_id
        )
        
        assert rotation_required is True
        assert last_change is not None
    
    def test_rotation_not_required_recent_password(self, password_engine, db_session, sample_user_id, sample_org_id):
        """Test rotation not required when password is recent"""
        # Create policy requiring rotation every 90 days
        policy = OrganizationSecurityPolicy(
            id=uuid.uuid4(),
            org_id=sample_org_id,
            require_2fa=False,
            enforce_2fa_grace_days=7,
            require_password_rotation=True,
            password_rotation_days=90,
            session_expiry_days=7,
            updated_at=datetime.utcnow()
        )
        db_session.add(policy)
        
        # Add recent password (30 days ago)
        password_hash = bcrypt.hashpw(b"RecentPassword123!", bcrypt.gensalt()).decode('utf-8')
        history = PasswordHistory(
            id=uuid.uuid4(),
            user_id=sample_user_id,
            password_hash=password_hash,
            created_at=datetime.utcnow() - timedelta(days=30)
        )
        db_session.add(history)
        db_session.commit()
        
        rotation_required, last_change = password_engine.check_rotation_required(
            sample_user_id, sample_org_id
        )
        
        assert rotation_required is False
        assert last_change is not None
    
    def test_rotation_required_no_password_history(self, password_engine, db_session, sample_user_id, sample_org_id):
        """Test rotation required when user has no password history"""
        # Create policy
        policy = OrganizationSecurityPolicy(
            id=uuid.uuid4(),
            org_id=sample_org_id,
            require_2fa=False,
            enforce_2fa_grace_days=7,
            require_password_rotation=True,
            password_rotation_days=90,
            session_expiry_days=7,
            updated_at=datetime.utcnow()
        )
        db_session.add(policy)
        db_session.commit()
        
        # No password history
        rotation_required, last_change = password_engine.check_rotation_required(
            sample_user_id, sample_org_id
        )
        
        assert rotation_required is True
        assert last_change is None


class TestGetPasswordRequirementsDescription:
    """Test getting human-readable requirements"""
    
    def test_get_requirements_description(self, password_engine):
        """Test getting password requirements description"""
        requirements = password_engine.get_password_requirements_description()
        
        assert "min_length" in requirements
        assert "max_length" in requirements
        assert "uppercase" in requirements
        assert "lowercase" in requirements
        assert "number" in requirements
        assert "special_char" in requirements
        
        # Check that descriptions are helpful
        assert "8 characters" in requirements["min_length"]
        assert "100 characters" in requirements["max_length"]
        assert "uppercase" in requirements["uppercase"].lower()
        assert "lowercase" in requirements["lowercase"].lower()


class TestPasswordBreachDetection:
    """Test HaveIBeenPwned API integration for breach detection"""
    
    @pytest.mark.asyncio
    async def test_breached_password(self, password_engine):
        """Test password found in breach database"""
        # "password" is a commonly breached password
        result = await password_engine.check_password_breach("password")
        
        assert isinstance(result, BreachCheckResult)
        assert result.is_breached is True
        assert result.breach_count > 0
        assert "breach" in result.warning.lower()
    
    @pytest.mark.asyncio
    async def test_non_breached_password(self, password_engine):
        """Test password not found in breach database"""
        # Use a very unique password that's unlikely to be breached
        unique_password = "xK9$mQ2#vL8@wN5%pR7!Unique2024"
        result = await password_engine.check_password_breach(unique_password)
        
        assert isinstance(result, BreachCheckResult)
        assert result.is_breached is False
        assert result.breach_count == 0
        assert result.warning is None
    
    @pytest.mark.asyncio
    async def test_k_anonymity_model(self, password_engine):
        """Test that k-anonymity is used (only first 5 chars of hash sent)"""
        import hashlib
        
        password = "TestPassword123!"
        sha1_hash = hashlib.sha1(password.encode('utf-8')).hexdigest().upper()
        prefix = sha1_hash[:5]
        
        # Mock the API call to verify only prefix is sent
        with patch('httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = f"{sha1_hash[5:]}:5\nABCDEF:10\n123456:20"
            
            mock_client_instance = AsyncMock()
            mock_client_instance.__aenter__.return_value = mock_client_instance
            mock_client_instance.get.return_value = mock_response
            mock_client.return_value = mock_client_instance
            
            result = await password_engine.check_password_breach(password)
            
            # Verify the API was called with only the prefix
            mock_client_instance.get.assert_called_once()
            call_args = mock_client_instance.get.call_args
            assert prefix in call_args[0][0]
            assert sha1_hash[5:] not in call_args[0][0]  # Full hash not sent
    
    @pytest.mark.asyncio
    async def test_api_timeout_graceful_degradation(self, password_engine):
        """Test graceful handling when HIBP API times out"""
        with patch('httpx.AsyncClient') as mock_client:
            mock_client_instance = AsyncMock()
            mock_client_instance.__aenter__.return_value = mock_client_instance
            mock_client_instance.get.side_effect = httpx.TimeoutException("Request timeout")
            mock_client.return_value = mock_client_instance
            
            result = await password_engine.check_password_breach("TestPassword123!")
            
            # Should allow password creation with warning
            assert result.is_breached is False
            assert result.breach_count == 0
            assert result.warning is not None
            assert "timed out" in result.warning.lower()
    
    @pytest.mark.asyncio
    async def test_api_network_error_graceful_degradation(self, password_engine):
        """Test graceful handling when HIBP API has network error"""
        with patch('httpx.AsyncClient') as mock_client:
            mock_client_instance = AsyncMock()
            mock_client_instance.__aenter__.return_value = mock_client_instance
            mock_client_instance.get.side_effect = httpx.RequestError("Network error")
            mock_client.return_value = mock_client_instance
            
            result = await password_engine.check_password_breach("TestPassword123!")
            
            # Should allow password creation with warning
            assert result.is_breached is False
            assert result.breach_count == 0
            assert result.warning is not None
            assert "network error" in result.warning.lower()
    
    @pytest.mark.asyncio
    async def test_api_error_status_graceful_degradation(self, password_engine):
        """Test graceful handling when HIBP API returns error status"""
        with patch('httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 500
            
            mock_client_instance = AsyncMock()
            mock_client_instance.__aenter__.return_value = mock_client_instance
            mock_client_instance.get.return_value = mock_response
            mock_client.return_value = mock_client_instance
            
            result = await password_engine.check_password_breach("TestPassword123!")
            
            # Should allow password creation with warning
            assert result.is_breached is False
            assert result.breach_count == 0
            assert result.warning is not None
            assert "unavailable" in result.warning.lower()
    
    @pytest.mark.asyncio
    async def test_api_unexpected_error_graceful_degradation(self, password_engine):
        """Test graceful handling of unexpected errors"""
        with patch('httpx.AsyncClient') as mock_client:
            mock_client_instance = AsyncMock()
            mock_client_instance.__aenter__.return_value = mock_client_instance
            mock_client_instance.get.side_effect = Exception("Unexpected error")
            mock_client.return_value = mock_client_instance
            
            result = await password_engine.check_password_breach("TestPassword123!")
            
            # Should allow password creation with warning
            assert result.is_breached is False
            assert result.breach_count == 0
            assert result.warning is not None
            assert "unexpected error" in result.warning.lower()
    
    @pytest.mark.asyncio
    async def test_breach_count_formatting(self, password_engine):
        """Test breach count is properly formatted in warning"""
        with patch('httpx.AsyncClient') as mock_client:
            import hashlib
            password = "TestPassword123!"
            sha1_hash = hashlib.sha1(password.encode('utf-8')).hexdigest().upper()
            
            mock_response = AsyncMock()
            mock_response.status_code = 200
            # Return hash with count of 123456
            mock_response.text = f"{sha1_hash[5:]}:123456\nABCDEF:10\n"
            
            mock_client_instance = AsyncMock()
            mock_client_instance.__aenter__.return_value = mock_client_instance
            mock_client_instance.get.return_value = mock_response
            mock_client.return_value = mock_client_instance
            
            result = await password_engine.check_password_breach(password)
            
            assert result.is_breached is True
            assert result.breach_count == 123456
            # Check that the count is formatted with commas
            assert "123,456" in result.warning
    
    @pytest.mark.asyncio
    async def test_timeout_configuration(self, password_engine):
        """Test that timeout is properly configured (5 seconds)"""
        assert password_engine.hibp_timeout == 5.0
    
    @pytest.mark.asyncio
    async def test_user_agent_header(self, password_engine):
        """Test that User-Agent header is properly set"""
        with patch('httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = "ABCDEF:10\n123456:20"
            
            mock_client_instance = AsyncMock()
            mock_client_instance.__aenter__.return_value = mock_client_instance
            mock_client_instance.get.return_value = mock_response
            mock_client.return_value = mock_client_instance
            
            await password_engine.check_password_breach("TestPassword123!")
            
            # Verify User-Agent header is set
            call_args = mock_client_instance.get.call_args
            assert 'headers' in call_args[1]
            assert 'User-Agent' in call_args[1]['headers']
            assert 'MKChain' in call_args[1]['headers']['User-Agent']
    
    @pytest.mark.asyncio
    async def test_malformed_api_response(self, password_engine):
        """Test handling of malformed API response"""
        with patch('httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            # Response without colons (malformed)
            mock_response.text = "MALFORMED\nRESPONSE"
            
            mock_client_instance = AsyncMock()
            mock_client_instance.__aenter__.return_value = mock_client_instance
            mock_client_instance.get.return_value = mock_response
            mock_client.return_value = mock_client_instance
            
            result = await password_engine.check_password_breach("TestPassword123!")
            
            # Should not crash, should return not breached
            assert result.is_breached is False
            assert result.breach_count == 0


