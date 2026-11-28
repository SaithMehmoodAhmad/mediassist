# routers/auth.py

from fastapi import APIRouter, Depends, HTTPException, status  # noqa
from sqlalchemy.orm import Session
from auth.password_policy import MEDIASSIST_PASSWORD_POLICY
import models, schemas, crud
from database import get_db
from auth.hashing import hash_password, verify_password
import secrets
from datetime import datetime, timedelta, timezone
from auth.jwt import (
    create_access_token,
    ACCESS_TOKEN_EXPIRE_MINUTES,
    decode_access_token,
)
from auth.dependencies import get_current_user, revoked_tokens, oauth2_scheme       #noqa
from fastapi.security import OAuth2PasswordRequestForm

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=schemas.TokenResponse)
def login(
    # OAuth2PasswordRequestForm automatically reads username + password from form data
    form_data: OAuth2PasswordRequestForm = Depends(),  # noqa
    db: Session = Depends(get_db),  # noqa
):
    """
    Login and get access token.
    Send as form data (not JSON!):
    - username
    - password
    """
    # Find user in database
    user = (
        db.query(models.User).filter(models.User.username == form_data.username).first()
    )

    # Check user exists and password is correct
    if not user or not verify_password(form_data.password, user.hashed_password):  # type: ignore
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={
                "WWW-Authenticate": "Bearer"
            },  # Tell client to use Bearer token auth
        )

    # Check if user account is active
    if not user.is_active:  # type: ignore
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is disabled. Contact admin.",
        )

    # Create token with user info inside
    token_data = {
        "sub": user.username,  # "sub" = subject (standard JWT claim)
        "role": user.role,  # Include role for authorization
        "user_id": user.id,  # Include user ID for convenience
        "token_version": user.token_version 
    }

    # Create token with custom expiry
    access_token = create_access_token(
        data=token_data, expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)   #type:ignore
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": ACCESS_TOKEN_EXPIRE_MINUTES * 60,  # In seconds
        "user": {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "role": user.role,
            "is_active": user.is_active,
            "created_at": user.created_at,
        },
    }


@router.get("/me/", response_model=schemas.UserResponse)
def get_my_profile(current_user: models.User = Depends(get_current_user)):  # noqa
    """
    Get the profile of the currently logged-in user.
    """
    return current_user


@router.post("/refresh/")
def refresh_access_token(refresh_token: str, db: Session = Depends(get_db)):  # noqa
    """Exchange a refresh token for a new access token"""
    payload = decode_access_token(refresh_token)

    if not payload or payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    user_id = int(payload.get("sub"))  # type: ignore
    user = db.query(models.User).filter(models.User.id == user_id).first()

    if not user or not user.is_active:  # type: ignore
        raise HTTPException(status_code=401, detail="User not found or inactive")

    # Issue new access token
    new_access_token = create_access_token(
        {"sub": user.username, "role": user.role, "user_id": user.id}
    )

    return {"access_token": new_access_token, "token_type": "bearer"}


@router.post("/logout/")
def logout(
    token: str = Depends(oauth2_scheme),
    current_user: models.User = Depends(get_current_user),  #noqa
    db: Session = Depends(get_db),      #noqa
):
    """Logout by storing the current token in the database blacklist"""

    payload = decode_access_token(token)

    if not payload:
        raise HTTPException(status_code=401, detail="Invalid token")

    expires = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)       #noqa

    blacklisted = models.TokenBlacklist(token=token, expires_at=expires)

    db.add(blacklisted)
    db.commit()

    return {"message": "Successfully logged out"}


# Useful for debugging — see what's inside a token


@router.get("/token-info/")
def get_token_info(
    current_user=Depends(get_current_user), token: str = Depends(oauth2_scheme)     #noqa
):  
    """See the contents of your current token (for debugging)"""
    payload = decode_access_token(token)

    if not payload:
        raise HTTPException(status_code=401, detail="Invalid token")

    # Convert exp timestamp to human-readable datetime
    exp_timestamp = payload.get("exp")
    exp_datetime = datetime.fromtimestamp(exp_timestamp) if exp_timestamp else None

    iat_timestamp = payload.get("iat")
    iat_datetime = datetime.fromtimestamp(iat_timestamp) if iat_timestamp else None

    minutes_left = None
    if exp_datetime:
        delta = exp_datetime - datetime.now(timezone.utc)  # noqa
        minutes_left = max(0, int(delta.total_seconds() / 60))

    return {
        "username": payload.get("sub"),
        "role": payload.get("role"),
        "user_id": payload.get("user_id"),
        "issued_at": str(iat_datetime),
        "expires_at": str(exp_datetime),
        "minutes_until_expiry": minutes_left,
    }


@router.post("/register/", response_model=schemas.UserResponse, status_code=201)
def register_user(user: schemas.UserCreate, db: Session = Depends(get_db)):  # noqa
    """Register a new user account"""
    # Check for duplicate username
    existing_username = (
        db.query(models.User).filter(models.User.username == user.username).first()
    )

    if existing_username:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Username already taken"
        )

    # Check for duplicate email
    existing_email = (
        db.query(models.User).filter(models.User.email == user.email).first()
    )

    if existing_email:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
        )

    try:
        new_user = crud.create_user(db, user)
        return new_user
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/change-password/")
def change_password(
    old_password: str,
    new_password: str,
    current_user=Depends(get_current_user),  # noqa
    db: Session = Depends(get_db),  # noqa
):
    """Change the current user's password"""
    # Verify old password first
    if not verify_password(old_password, current_user.hashed_password):
        raise HTTPException(status_code=401, detail="Current password is incorrect")

    # Validate new password strength
    if len(new_password) < 8:
        raise HTTPException(
            status_code=400, detail="New password must be at least 8 characters"
        )

    # Hash and save new password
    current_user.hashed_password = hash_password(new_password)
    db.commit()

    return {"message": "Password changed successfully"}


@router.post("/forgot-password/")
def forgot_password(email: str, db: Session = Depends(get_db)):  # noqa
    """Send password reset link"""

    user = db.query(models.User).filter(models.User.email == email).first()

    if not user:
        return {"message": "If this email exists, a reset link has been sent"}

    reset_token = secrets.token_urlsafe(32)

    token_record = models.PasswordResetToken(
        user_id=user.id,
        token=reset_token,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),  # noqa
    )

    db.add(token_record)
    db.commit()

    reset_url = f"https://mediassist.com/reset-password?token={reset_token}"

    # Testing only: don't expose reset links in production
    print(f"Password reset URL: {reset_url}")

    return {"message": "If this email exists, a reset link has been sent"}


@router.post("/reset-password/")
def reset_password(
    token: str, new_password: str, db: Session = Depends(get_db)  # noqa
):
    """Use reset token to set new password"""

    token_record = (
        db.query(models.PasswordResetToken)
        .filter(
            models.PasswordResetToken.token == token,
            models.PasswordResetToken.used.is_(False),
        )
        .first()
    )

    if not token_record:
        raise HTTPException(
            status_code=400, detail="Invalid or already used reset token"
        )
        # type: ignore
        raise HTTPException(
            status_code=400, detail="Reset token has expired. Please request a new one."
        )

    user = db.query(models.User).filter(models.User.id == token_record.user_id).first()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    user.hashed_password = hash_password(new_password)  # type: ignore

    token_record.used = True  # type: ignore

    db.commit()

    return {"message": "Password successfully reset. You can now log in."}


# Add this to routers/auth.py when implementing Q10.


@router.get("/password-policy/")
def get_password_policy():
    return MEDIASSIST_PASSWORD_POLICY.model_dump()
