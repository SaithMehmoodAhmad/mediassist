# A function to check if a password is strong enough

import re #Noqa

def validate_password_strength(password: str) -> dict:
    """
    Check password strength.
    Returns a dict with: is_strong, score, issues
    """
    issues = []
    score = 0

    # Length check
    if len(password) < 8:
        issues.append("Must be at least 8 characters")
    elif len(password) >= 12:
        score += 2  # Extra points for longer passwords
    else:
        score += 1

    # Has uppercase letter
    if re.search(r"[A-Z]", password):
        score += 1
    else:
        issues.append("Should contain at least one uppercase letter")

    # Has lowercase letter
    if re.search(r"[a-z]", password):
        score += 1
    else:
        issues.append("Should contain at least one lowercase letter")

    # Has number
    if re.search(r"\d", password):
        score += 1
    else:
        issues.append("Should contain at least one number")

    # Has special character
    if re.search(r"[!@#$%^&*(),.?\":{}|<>]", password):
        score += 2  # Extra points for special chars
    else:
        issues.append("Consider adding special characters (!@#$%...)")

    # Common password check
    common_passwords = ["password", "123456", "qwerty", "admin", "letmein"]
    if password.lower() in common_passwords:
        issues.append("This is a very common password — please choose something unique")
        score = 0  # Override score

    return {
        "is_strong": score >= 4 and len(issues) == 0,
        "score": score,
        "max_score": 7,
        "strength": "weak" if score < 2 else "medium" if score < 5 else "strong",
        "issues": issues
    }