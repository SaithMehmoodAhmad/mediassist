# Protect all routes in a router at once

from fastapi import APIRouter, Depends, HTTPException #noqa
from auth.dependencies import get_current_user, require_admin       #noqa
from database import get_db
from sqlalchemy.orm import Session
import models

# All routes in this router require authentication
admin_router = APIRouter(
    prefix="/admin",
    tags=["Admin"],
    dependencies=[Depends(require_admin)]  # Applied to ALL routes here!
)


@admin_router.get("/users/")
def list_users(db: Session = Depends(get_db)):          #noqa
    """No need to add Depends(require_admin) here — it's on the router!"""
    return db.query(models.User).all()


@admin_router.delete("/users/{user_id}")
def delete_user(user_id: int, db: Session = Depends(get_db)):       #noqa
    """Also protected by router-level auth"""
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    db.delete(user)
    db.commit()
    return {"message": "User deleted"}

@admin_router.post("/users/{user_id}/force-logout/")
def force_logout_user(
    user_id: int,
    db: Session = Depends(get_db)       #noqa
):
    user = db.query(models.User).filter(
        models.User.id == user_id
    ).first()

    if not user:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        )

    user.token_version += 1     #type:ignore
    db.commit()

    return {
        "message": "All existing access tokens have been invalidated",
        "user_id": user.id
    }