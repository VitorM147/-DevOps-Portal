"""
Naming conventions and input validation utilities.

Implements requirement 12.5 (kebab-case validation) and 12.6 (injection prevention).
"""

import re
from typing import Optional


# Kebab-case pattern: lowercase letters, digits, hyphens only.
# Must start and end with alphanumeric. No consecutive hyphens.
_KEBAB_CASE_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

# Maximum length for project and resource names
_MAX_NAME_LENGTH = 100

# Characters that could be used for injection attacks
_DANGEROUS_CHARS = re.compile(r"[;&|`${}()\[\]<>\\'\"\n\r\t]")


def validate_kebab_case(value: str, field_name: str = "name") -> Optional[str]:
    """
    Validate that a value follows kebab-case convention.

    Returns None if valid, or an error message string if invalid.
    """
    if not value:
        return f"{field_name} cannot be empty"

    if len(value) > _MAX_NAME_LENGTH:
        return f"{field_name} must not exceed {_MAX_NAME_LENGTH} characters"

    if not _KEBAB_CASE_PATTERN.match(value):
        return (
            f"{field_name} must be kebab-case "
            "(lowercase alphanumeric characters separated by single hyphens)"
        )

    return None


def sanitize_input(value: str) -> str:
    """
    Sanitize user input to prevent injection attacks.

    Strips dangerous characters and normalizes whitespace.
    """
    # Remove dangerous characters
    cleaned = _DANGEROUS_CHARS.sub("", value)
    # Normalize whitespace
    cleaned = " ".join(cleaned.split())
    return cleaned.strip()
