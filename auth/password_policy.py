# Enforce organization-wide password policies
from pydantic import BaseModel  #noqa
import re




class PasswordPolicy(BaseModel):
    min_length: int = 8
    require_uppercase: bool = True
    require_lowercase: bool = True
    require_numbers: bool = True
    require_special: bool = False
    max_age_days: int = 90   # Force password change every 90 days
    prevent_reuse_count: int = 5  # Can't reuse last 5 passwords


MEDIASSIST_PASSWORD_POLICY = PasswordPolicy(
    min_length=10,
    require_uppercase=True,
    require_lowercase=True,
    require_numbers=True,
    require_special=True,
    max_age_days=60,
    prevent_reuse_count=5
)


def validate_against_policy(password: str, policy: PasswordPolicy) -> list[str]:
    """
    Check password against policy.
    Returns list of violations (empty list = password is OK).
    """
    violations = []

    if len(password) < policy.min_length:
        violations.append(f"Must be at least {policy.min_length} characters")

    if policy.require_uppercase and not re.search(r"[A-Z]", password):
        violations.append("Must contain at least one uppercase letter")

    if policy.require_lowercase and not re.search(r"[a-z]", password):
        violations.append("Must contain at least one lowercase letter")

    if policy.require_numbers and not re.search(r"\d", password):
        violations.append("Must contain at least one number")

    if policy.require_special and not re.search(r"[!@#$%^&*(),.?\":{}|<>]", password):
        violations.append("Must contain at least one special character")

    return violations