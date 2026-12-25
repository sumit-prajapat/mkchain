"""
Unit tests for password validation API routes
Tests password complexity validation and breach checking endpoints
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from unittest.mock import patch, AsyncMock
import httpx

from main import app
from database import Base, get_db
from services.password_policy_engine import BreachCheckResult

# Test database setup
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_password_routes.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    """Override database dependency for testing"""
    try:
        db = TestingSessionLocal()
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db

# Create test client
client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_database():
    """Create and tear down test database for each test"""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


# ============================================================================
# Password Validation Tests
# ============================================================================

class TestPasswordValidation:
    """Test POST /api/auth/password/validate endpoint"""
    
    def test_validate_strong_password_success(self):
        """Test validation of a strong password that meets all requirements"""
        # Mock HIBP API to return no breach
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = "ABC123:5\nDEF456:10"  # No match
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            response = client.post(
                "/api/auth/password/validate",
                json={"password": "StrongP@ssw0rd123"}
            )
            
            assert response.status_code == 200
            data = response.json()
            
            # Check overall validity
            assert data["valid"] is True
            assert data["strength"] in ["strong", "very strong"]
            assert data["strength_score"] >= 60
            assert data["is_breached"] is False
            assert data["breach_count"] == 0
            
            # Check all requirements met
            assert data["requirements_met"]["min_length"] is True
            assert data["requirements_met"]["max_length"] is True
            assert data["requirements_met"]["uppercase"] is True
            assert data["requirements_met"]["lowercase"] is True
            assert data["requirements_met"]["number"] is True
            assert data["requirements_met"]["special_char"] is True
            
            # No feedback for valid password
            assert len(data["feedback"]) == 0
    
    def test_validate_weak_password_missing_requirements(self):
        """Test validation of a weak password missing multiple requirements"""
        # Mock HIBP API
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = "ABC123:5"
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            response = client.post(
                "/api/auth/password/validate",
                json={"password": "weak"}
            )
            
            assert response.status_code == 200
            data = response.json()
            
            # Check overall validity
            assert data["valid"] is False
            assert data["strength"] == "weak"
            assert data["strength_score"] < 40
            
            # Check requirements not met
            assert data["requirements_met"]["min_length"] is False
            assert data["requirements_met"]["uppercase"] is False
            assert data["requirements_met"]["number"] is False
            assert data["requirements_met"]["special_char"] is False
            
            # Should have feedback
            assert len(data["feedback"]) > 0
            assert any("8 characters" in fb for fb in data["feedback"])
    
    def test_validate_password_too_short(self):
        """Test validation rejects password under 8 characters"""
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = ""
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            response = client.post(
                "/api/auth/password/validate",
                json={"password": "Short1!"}
            )
            
            assert response.status_code == 200
            data = response.json()
            
            assert data["valid"] is False
            assert data["requirements_met"]["min_length"] is False
            assert any("8 characters" in fb for fb in data["feedback"])
    
    def test_validate_password_too_long(self):
        """Test validation rejects password over 100 characters"""
        long_password = "A" * 101 + "a1!"
        
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = ""
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            response = client.post(
                "/api/auth/password/validate",
                json={"password": long_password}
            )
            
            assert response.status_code == 200
            data = response.json()
            
            assert data["valid"] is False
            assert data["requirements_met"]["max_length"] is False
            assert any("100 characters" in fb for fb in data["feedback"])
    
    def test_validate_password_no_uppercase(self):
        """Test validation detects missing uppercase letter"""
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = ""
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            response = client.post(
                "/api/auth/password/validate",
                json={"password": "lowercase123!"}
            )
            
            assert response.status_code == 200
            data = response.json()
            
            assert data["valid"] is False
            assert data["requirements_met"]["uppercase"] is False
            assert any("uppercase" in fb for fb in data["feedback"])
    
    def test_validate_password_no_lowercase(self):
        """Test validation detects missing lowercase letter"""
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = ""
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            response = client.post(
                "/api/auth/password/validate",
                json={"password": "UPPERCASE123!"}
            )
            
            assert response.status_code == 200
            data = response.json()
            
            assert data["valid"] is False
            assert data["requirements_met"]["lowercase"] is False
            assert any("lowercase" in fb for fb in data["feedback"])
    
    def test_validate_password_no_number(self):
        """Test validation detects missing number"""
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = ""
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            response = client.post(
                "/api/auth/password/validate",
                json={"password": "NoNumbers!"}
            )
            
            assert response.status_code == 200
            data = response.json()
            
            assert data["valid"] is False
            assert data["requirements_met"]["number"] is False
            assert any("number" in fb for fb in data["feedback"])
    
    def test_validate_password_no_special_char(self):
        """Test validation detects missing special character"""
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = ""
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            response = client.post(
                "/api/auth/password/validate",
                json={"password": "NoSpecialChar123"}
            )
            
            assert response.status_code == 200
            data = response.json()
            
            assert data["valid"] is False
            assert data["requirements_met"]["special_char"] is False
            assert any("special character" in fb for fb in data["feedback"])
    
    def test_validate_breached_password(self):
        """Test validation detects password in breach database"""
        # Mock HIBP API to return breach match
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            # Simulate finding the password hash suffix in response
            mock_response.text = "5BAA61E4C9B93F3F0682250B6CF8331B7EE68FD8:3861493"  # hash suffix for "password"
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            # Use a password that will hash to the mocked value
            # We'll mock the hash check directly
            with patch('services.password_policy_engine.hashlib.sha1') as mock_sha1:
                mock_sha1.return_value.hexdigest.return_value = "5BAA61E4C9B93F3F0682250B6CF8331B7EE68FD8"
                
                response = client.post(
                    "/api/auth/password/validate",
                    json={"password": "Password123!"}
                )
                
                assert response.status_code == 200
                data = response.json()
                
                assert data["is_breached"] is True
                assert data["breach_count"] == 3861493
                assert any("breach" in fb.lower() for fb in data["feedback"])
    
    def test_validate_password_hibp_api_failure(self):
        """Test graceful handling when HIBP API is unavailable"""
        # Mock HIBP API timeout
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(
                side_effect=httpx.TimeoutException("Request timed out")
            )
            
            response = client.post(
                "/api/auth/password/validate",
                json={"password": "ValidP@ssw0rd123"}
            )
            
            assert response.status_code == 200
            data = response.json()
            
            # Should still return valid complexity result
            assert data["valid"] is True
            
            # Breach check should indicate failure gracefully
            assert data["is_breached"] is False
            assert data["breach_count"] == 0
            
            # Should have warning about API unavailability
            assert any("breach check" in fb.lower() or "timed out" in fb.lower() for fb in data["feedback"])
    
    def test_validate_password_strength_scoring(self):
        """Test password strength scoring works correctly"""
        test_cases = [
            ("weak1!", "weak", 0, 39),
            ("BetterPass1!", "fair", 40, 59),
            ("StrongP@ssw0rd!", "strong", 60, 79),
            ("V3ry$tr0ng!P@ssw0rd2024", "very strong", 80, 100),
        ]
        
        for password, expected_strength, min_score, max_score in test_cases:
            with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
                mock_response = AsyncMock()
                mock_response.status_code = 200
                mock_response.text = ""
                
                mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
                
                response = client.post(
                    "/api/auth/password/validate",
                    json={"password": password}
                )
                
                assert response.status_code == 200
                data = response.json()
                
                assert data["strength"] == expected_strength
                assert min_score <= data["strength_score"] <= max_score


# ============================================================================
# Password Breach Check Tests
# ============================================================================

class TestPasswordBreachCheck:
    """Test POST /api/auth/password/check-breach endpoint"""
    
    def test_check_breach_not_found(self):
        """Test breach check for password not in database"""
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = "ABC123:5\nDEF456:10"  # No match
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            response = client.post(
                "/api/auth/password/check-breach",
                json={"password": "UniqueP@ssw0rd123"}
            )
            
            assert response.status_code == 200
            data = response.json()
            
            assert data["is_breached"] is False
            assert data["breach_count"] == 0
            assert data["warning"] is None
    
    def test_check_breach_found(self):
        """Test breach check for password found in database"""
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = "5BAA61E4C9B93F3F0682250B6CF8331B7EE68FD8:3861493"
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            with patch('services.password_policy_engine.hashlib.sha1') as mock_sha1:
                mock_sha1.return_value.hexdigest.return_value = "5BAA61E4C9B93F3F0682250B6CF8331B7EE68FD8"
                
                response = client.post(
                    "/api/auth/password/check-breach",
                    json={"password": "password"}
                )
                
                assert response.status_code == 200
                data = response.json()
                
                assert data["is_breached"] is True
                assert data["breach_count"] == 3861493
                assert "breach" in data["warning"].lower()
                assert "3,861,493" in data["warning"]
    
    def test_check_breach_api_timeout(self):
        """Test breach check handles API timeout gracefully"""
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(
                side_effect=httpx.TimeoutException("Request timed out")
            )
            
            response = client.post(
                "/api/auth/password/check-breach",
                json={"password": "SomePassword123!"}
            )
            
            assert response.status_code == 200
            data = response.json()
            
            assert data["is_breached"] is False
            assert data["breach_count"] == 0
            assert data["warning"] is not None
            assert "timed out" in data["warning"].lower()
    
    def test_check_breach_api_network_error(self):
        """Test breach check handles network errors gracefully"""
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(
                side_effect=httpx.RequestError("Network error")
            )
            
            response = client.post(
                "/api/auth/password/check-breach",
                json={"password": "SomePassword123!"}
            )
            
            assert response.status_code == 200
            data = response.json()
            
            assert data["is_breached"] is False
            assert data["breach_count"] == 0
            assert data["warning"] is not None
            assert "network error" in data["warning"].lower()
    
    def test_check_breach_api_error_status(self):
        """Test breach check handles API error status codes"""
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 503  # Service unavailable
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            response = client.post(
                "/api/auth/password/check-breach",
                json={"password": "SomePassword123!"}
            )
            
            assert response.status_code == 200
            data = response.json()
            
            assert data["is_breached"] is False
            assert data["breach_count"] == 0
            assert data["warning"] is not None
            assert "unavailable" in data["warning"].lower()


# ============================================================================
# Edge Case Tests
# ============================================================================

class TestPasswordValidationEdgeCases:
    """Test edge cases and boundary conditions"""
    
    def test_validate_empty_password(self):
        """Test validation with empty password"""
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = ""
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            response = client.post(
                "/api/auth/password/validate",
                json={"password": ""}
            )
            
            assert response.status_code == 200
            data = response.json()
            assert data["valid"] is False
    
    def test_validate_password_exactly_8_chars(self):
        """Test validation with exactly 8 characters (minimum)"""
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = ""
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            response = client.post(
                "/api/auth/password/validate",
                json={"password": "Abcd123!"}
            )
            
            assert response.status_code == 200
            data = response.json()
            assert data["requirements_met"]["min_length"] is True
    
    def test_validate_password_exactly_100_chars(self):
        """Test validation with exactly 100 characters (maximum)"""
        password = "A" * 95 + "a1!@#"  # 100 chars total
        
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = ""
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            response = client.post(
                "/api/auth/password/validate",
                json={"password": password}
            )
            
            assert response.status_code == 200
            data = response.json()
            assert data["requirements_met"]["max_length"] is True
    
    def test_validate_password_with_unicode(self):
        """Test validation with unicode characters"""
        with patch('services.password_policy_engine.httpx.AsyncClient') as mock_client:
            mock_response = AsyncMock()
            mock_response.status_code = 200
            mock_response.text = ""
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            response = client.post(
                "/api/auth/password/validate",
                json={"password": "Pässw0rd!😀"}
            )
            
            assert response.status_code == 200
            # Should handle unicode without crashing
            data = response.json()
            assert "valid" in data


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
