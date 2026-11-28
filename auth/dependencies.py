# auth/dependencies.py — The core authentication dependency

from fastapi import Depends, HTTPException, status, Header  # noqa
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from database import get_db
from auth.jwt import decode_access_token
import models
from typing import Optional

revoked_tokens: set = set()
# OAuth2PasswordBearer tells FastAPI:
# "Look for a Bearer token in the Authorization header"
# tokenUrl="/auth/login" = the URL where tokens are obtained (used by Swagger UI)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_current_user(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)  # noqa
) -> models.User:

    # 1. Standard authentication error
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    # 2. Check whether the token has been revoked
    # 2. Check whether the token exists in the database blacklist
    blacklisted = (
        db.query(models.TokenBlacklist)
        .filter(models.TokenBlacklist.token == token)
        .first()
    )

    if blacklisted:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked (logged out)",
        )

    # 3. Decode and validate the JWT
    payload = decode_access_token(token)

    if payload is None:
        raise credentials_exception

    # 4. Extract username from JWT payload
    username: str = payload.get("sub")  # type: ignore

    if username is None:
        raise credentials_exception

    # 5. Find user in database
    user = db.query(models.User).filter(models.User.username == username).first()

    token_version = payload.get("token_version")

    if token_version != user.token_version:     #type:ignore
        raise HTTPException(
            status_code=401, detail="Token expired. Please log in again."
        )

    if user is None:
        raise credentials_exception

    # 6. Check whether account is active
    if not user.is_active:  # type: ignore
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="User account is disabled"
        )

    # 7. Return authenticated user
    return user


def get_current_active_user(current_user=Depends(get_current_user)):  # noqa
    """Ensures the user is active"""
    if not current_user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return current_user


def require_role(*roles: str):
    """Create a dependency that requires specific roles"""

    def checker(current_user: models.User = Depends(get_current_user)):  # noqa
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Required role: {roles}. Your role: {current_user.role}",
            )
        return current_user

    return checker


# Optional authentication
oauth2_scheme_optional = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)


def get_optional_user(
    token: Optional[str] = Depends(oauth2_scheme_optional),  # noqa
    db: Session = Depends(get_db),  # noqa
) -> Optional[models.User]:  # noqa

    if not token:
        return None

    payload = decode_access_token(token)

    if not payload:
        return None

    username = payload.get("sub")

    if not username:
        return None

    user = db.query(models.User).filter(models.User.username == username).first()

    return user


def can_view_patient(current_user: models.User, patient_id: int) -> bool:
    """Check if user can view a specific patient"""
    if current_user.role in ["admin", "doctor", "nurse"]:
        return True
    if current_user.role == "patient":  # type: ignore
        return current_user.patient_id == patient_id  # type: ignore
    return False


def can_modify_patient(current_user: models.User) -> bool:
    """Check if user can create/update patients"""
    return current_user.role in ["admin", "doctor", "nurse"]


def can_delete_patient(current_user: models.User) -> bool:
    """Only admins can delete"""
    return current_user.role == "admin"  # type: ignore


# Reusable role dependencies
require_admin = require_role("admin")
require_doctor = require_role("admin", "doctor")
require_medical_staff = require_role("admin", "doctor", "nurse")


def get_sudo_user(
    admin_user: models.User = Depends(require_admin),  # noqa
    sudo_username: Optional[str] = Header(default=None, alias="X-Admin-Sudo"),  # Noqa
    db: Session = Depends(get_db),  # noqa
):
    """
    Allow an admin to act on behalf of another user.
    """

    # No sudo header: use the admin's own account
    if not sudo_username:
        return admin_user

    # Find the target user
    target_user = (
        db.query(models.User).filter(models.User.username == sudo_username).first()
    )

    if not target_user:
        raise HTTPException(status_code=404, detail="Target user not found")

    if not target_user.is_active:  # type: ignore
        raise HTTPException(status_code=400, detail="Target user account is inactive")

    return target_user
