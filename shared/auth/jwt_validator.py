"""
JWT validation for Azure AD / Microsoft Entra ID tokens.

Validates tokens using Azure AD JWKS endpoint, verifies audience, issuer,
and extracts user claims into a User model.

Usage:
    from shared.auth import get_current_user

    # FastAPI dependency:
    @app.get("/endpoint")
    async def endpoint(user: User = Depends(get_current_user)):
        ...
"""

import json
import logging
import time
from typing import Optional

import requests
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from shared.models.user import User

logger = logging.getLogger(__name__)

_security = HTTPBearer()


class AuthenticationError(Exception):
    """Raised when JWT validation fails."""

    def __init__(self, detail: str):
        self.detail = detail
        super().__init__(detail)


class JWKSCache:
    """Caches Azure AD JSON Web Key Sets with expiration."""

    def __init__(self, ttl_seconds: int = 3600):
        self._keys: dict = {}
        self._fetched_at: float = 0
        self._ttl = ttl_seconds

    @property
    def is_expired(self) -> bool:
        return time.time() - self._fetched_at > self._ttl

    def get_keys(self) -> dict:
        return self._keys

    def set_keys(self, keys: dict) -> None:
        self._keys = keys
        self._fetched_at = time.time()


class JWTValidator:
    """
    Validates Azure AD JWT tokens.

    Configuration via environment variables:
      - AZURE_AD_TENANT_ID: Azure AD tenant identifier
      - AZURE_AD_CLIENT_ID: Application (client) ID — used as audience
    """

    def __init__(
        self,
        tenant_id: str,
        client_id: str,
        jwks_cache: Optional[JWKSCache] = None,
    ):
        self.tenant_id = tenant_id
        self.client_id = client_id
        self.issuer = f"https://login.microsoftonline.com/{tenant_id}/v2.0"
        self.jwks_uri = (
            f"https://login.microsoftonline.com/{tenant_id}/discovery/v2.0/keys"
        )
        self._cache = jwks_cache or JWKSCache()

    def _fetch_jwks(self) -> dict:
        """Fetch JSON Web Key Set from Azure AD."""
        if not self._cache.is_expired:
            keys = self._cache.get_keys()
            if keys:
                return keys

        try:
            response = requests.get(self.jwks_uri, timeout=10)
            response.raise_for_status()
            jwks = response.json()
            self._cache.set_keys(jwks)
            return jwks
        except requests.RequestException as e:
            logger.error(f"Failed to fetch JWKS: {e}")
            # Return cached keys if available, even if expired
            cached = self._cache.get_keys()
            if cached:
                return cached
            raise AuthenticationError("Unable to fetch signing keys from Azure AD")

    def validate_token(self, token: str) -> dict:
        """
        Validate a JWT token and return decoded claims.

        Raises AuthenticationError on invalid tokens.
        """
        try:
            import jwt as pyjwt
            from jwt import PyJWKClient
        except ImportError:
            raise AuthenticationError(
                "PyJWT library with cryptography is required for token validation"
            )

        try:
            # Fetch signing keys
            jwks_data = self._fetch_jwks()

            # Decode header to find kid
            unverified_header = pyjwt.get_unverified_header(token)
            kid = unverified_header.get("kid")

            if not kid:
                raise AuthenticationError("Token header missing 'kid' claim")

            # Find matching key
            signing_key = None
            for key in jwks_data.get("keys", []):
                if key.get("kid") == kid:
                    signing_key = key
                    break

            if not signing_key:
                raise AuthenticationError("Unable to find matching signing key")

            # Build public key and decode
            from jwt.algorithms import RSAAlgorithm

            public_key = RSAAlgorithm.from_jwk(json.dumps(signing_key))

            decoded = pyjwt.decode(
                token,
                public_key,
                algorithms=["RS256"],
                audience=self.client_id,
                issuer=self.issuer,
                options={
                    "verify_exp": True,
                    "verify_aud": True,
                    "verify_iss": True,
                },
            )
            return decoded

        except pyjwt.ExpiredSignatureError:
            raise AuthenticationError("Token has expired")
        except pyjwt.InvalidAudienceError:
            raise AuthenticationError("Invalid audience")
        except pyjwt.InvalidIssuerError:
            raise AuthenticationError("Invalid issuer")
        except pyjwt.InvalidTokenError as e:
            raise AuthenticationError(f"Invalid token: {e}")

    def extract_user(self, claims: dict) -> User:
        """Extract a User model from validated JWT claims."""
        return User(
            email=claims.get("preferred_username", claims.get("email", "")),
            name=claims.get("name", ""),
            oid=claims.get("oid", ""),
            tenant_id=claims.get("tid", self.tenant_id),
            roles=claims.get("roles", []),
        )


# ---------------------------------------------------------------------------
# FastAPI dependency
# ---------------------------------------------------------------------------

_validator: Optional[JWTValidator] = None


def configure_auth(tenant_id: str, client_id: str) -> None:
    """Configure the global JWT validator. Call once at app startup."""
    global _validator
    _validator = JWTValidator(tenant_id=tenant_id, client_id=client_id)


def get_validator() -> JWTValidator:
    """Get the configured validator instance."""
    if _validator is None:
        import os

        tenant_id = os.environ.get("AZURE_AD_TENANT_ID", "")
        client_id = os.environ.get("AZURE_AD_CLIENT_ID", "")
        if not tenant_id or not client_id:
            raise AuthenticationError(
                "AZURE_AD_TENANT_ID and AZURE_AD_CLIENT_ID must be set"
            )
        configure_auth(tenant_id, client_id)
    return _validator  # type: ignore


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(_security),
) -> User:
    """
    FastAPI dependency that validates the Bearer token and returns the user.

    Usage:
        @app.get("/api/resource")
        async def get_resource(user: User = Depends(get_current_user)):
            ...
    """
    validator = get_validator()

    try:
        claims = validator.validate_token(credentials.credentials)
        return validator.extract_user(claims)
    except AuthenticationError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=e.detail,
            headers={"WWW-Authenticate": "Bearer"},
        )
