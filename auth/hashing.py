import bcrypt #noqa
from typing import Optional     #noqa
import secrets
import string

# Initialize password hashing context

def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))

def generate_temp_password(length: int = 12) -> str:
    """
    Generate a temporary random password.
    Used when admin creates accounts or for password resets.
    """
    # Alphabet includes all character types for a strong temp password
    alphabet = string.ascii_letters + string.digits + "!@#$%"

    # Keep generating until we get one that meets requirements
    while True:
        password = ''.join(secrets.choice(alphabet) for _ in range(length))

        # Check it has all required types
        has_upper = any(c.isupper() for c in password)
        has_lower = any(c.islower() for c in password)
        has_digit = any(c.isdigit() for c in password)
        has_special = any(c in "!@#$%" for c in password)

        if all([has_upper, has_lower, has_digit, has_special]):
            return password


def needs_rehash(hashed_password: str) -> bool:
    """
    Check whether the stored bcrypt hash uses an outdated cost factor.
    """
    try:
        parts = hashed_password.split("$")

        if len(parts) < 4:
            return True

        current_rounds = int(parts[2])
        desired_rounds = 12

        return current_rounds < desired_rounds

    except (ValueError, IndexError):
        return True 


# Example usage and output:
if __name__ == "__main__":
    # Test the functions
    original = "MySecurePass123!"
    hashed = hash_password(original)

    print(f"Original: {original}")
    print(f"Hashed:   {hashed[:30]}...")
    print(f"Matches:  {verify_password(original, hashed)}")
    print(f"Wrong:    {verify_password('wrongpass', hashed)}")
    print(f"Temp pwd: {generate_temp_password()}")