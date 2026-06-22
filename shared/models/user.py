"""
User-related domain models.
"""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class AccessLevel(str, Enum):
    """GitLab access levels supported by the portal."""
    REPORTER = "Reporter"
    DEVELOPER = "Developer"
    MAINTAINER = "Maintainer"


class TeamMembership(BaseModel):
    """Represents a user's membership in a team."""
    team_name: str
    role: str  # member, lead, admin


class User(BaseModel):
    """
    Authenticated user from Azure AD / Microsoft Entra ID.
    Decoded from JWT claims.
    """
    email: str
    name: str
    oid: str  # Azure AD Object ID
    tenant_id: str
    teams: list[TeamMembership] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)  # app roles from Azure AD

    @property
    def is_approver(self) -> bool:
        """Check if user has approver role."""
        return "approver" in self.roles or any(
            m.role in ("lead", "admin") for m in self.teams
        )
