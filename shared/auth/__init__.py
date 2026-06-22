"""
Authentication module — JWT validation for Azure AD / Microsoft Entra ID.
"""

from shared.auth.jwt_validator import (
    JWTValidator,
    get_current_user,
    AuthenticationError,
)

__all__ = ["JWTValidator", "get_current_user", "AuthenticationError"]
