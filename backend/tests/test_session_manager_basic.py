"""
Basic tests for SessionManager service
Tests session creation, validation, and device parsing
"""
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, MagicMock
import uuid

from services.session_manager import SessionManager
from models_auth_security import Session


class TestSessionManagerBasic:
    """Basic tests for SessionManager functionality"""
    
    def test_parse_user_agent_chrome(self):
        """Test parsing Chrome user agent"""
        db_mock = Mock()
        manager = SessionManager(db_mock)
        
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        result = manager._parse_user_agent(ua)
        
        assert result["device_type"] == "desktop"
        assert "Chrome" in result["browser"]
        assert "Windows" in result["os"]
    
    def test_parse_user_agent_mobile(self):
        """Test parsing mobile user agent"""
        db_mock = Mock()
        manager = SessionManager(db_mock)
        
        ua = "Mozilla/5.0 (iPhone; CPU iPhone OS 15_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/15.0 Mobile/15E148 Safari/604.1"
        result = manager._parse_user_agent(ua)
        
        assert result["device_type"] in ["mobile", "tablet"]
        # Should detect either iPhone-specific details or fall back to Safari/Mobile
    
    def test_parse_user_agent_none(self):
        """Test parsing None user agent"""
        db_mock = Mock()
        manager = SessionManager(db_mock)
        
        result = manager._parse_user_agent(None)
        
        assert result["device_type"] == "unknown"
        assert result["browser"] == "Unknown"
        assert result["os"] == "Unknown"
    
    def test_get_location_from_ip_placeholder(self):
        """Test location extraction (placeholder implementation)"""
        db_mock = Mock()
        manager = SessionManager(db_mock)
        
        result = manager._get_location_from_ip("192.168.1.1")
        
        # Current implementation returns None values
        assert result["country"] is None
        assert result["city"] is None
    
    def test_session_limits(self):
        """Test session limits are correctly defined"""
        db_mock = Mock()
        manager = SessionManager(db_mock)
        
        assert manager.session_limits["free"] == 2
        assert manager.session_limits["pro"] == 5
        assert manager.session_limits["enterprise"] == 10
    
    def test_basic_user_agent_parse_chrome(self):
        """Test basic fallback parser for Chrome"""
        db_mock = Mock()
        manager = SessionManager(db_mock)
        
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
        result = manager._basic_user_agent_parse(ua)
        
        assert result["device_type"] == "desktop"
        assert "Chrome" in result["browser"]
        assert "Windows" in result["os"]
    
    def test_basic_user_agent_parse_firefox(self):
        """Test basic fallback parser for Firefox"""
        db_mock = Mock()
        manager = SessionManager(db_mock)
        
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0"
        result = manager._basic_user_agent_parse(ua)
        
        assert result["device_type"] == "desktop"
        assert "Firefox" in result["browser"]
    
    def test_basic_user_agent_parse_mobile_android(self):
        """Test basic fallback parser for Android mobile"""
        db_mock = Mock()
        manager = SessionManager(db_mock)
        
        ua = "Mozilla/5.0 (Linux; Android 13; SM-S908B) AppleWebKit/537.36 Chrome/112.0.0.0 Mobile Safari/537.36"
        result = manager._basic_user_agent_parse(ua)
        
        assert result["device_type"] == "mobile"
        assert "Android" in result["os"]
    
    def test_basic_user_agent_parse_ipad(self):
        """Test basic fallback parser for iPad"""
        db_mock = Mock()
        manager = SessionManager(db_mock)
        
        ua = "Mozilla/5.0 (iPad; CPU OS 15_0 like Mac OS X) AppleWebKit/605.1.15"
        result = manager._basic_user_agent_parse(ua)
        
        assert result["device_type"] == "tablet"
        assert "iOS" in result["os"]


if __name__ == "__main__":
    # Run tests
    import sys
    sys.exit(pytest.main([__file__, "-v"]))
