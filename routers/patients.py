# routers/patients.py — Full protected patient router

from fastapi import APIRouter, Depends, HTTPException, status, Query  # noqa
from sqlalchemy.orm import Session
from typing import List, Optional  # noqa
from sqlalchemy import func
import models, schemas, crud
from database import get_db
from auth.dependencies import (
    get_current_user,
    require_medical_staff,
    require_admin,
    get_optional_user,
    can_view_patient,      
)
router = APIRouter(
    prefix="/patients",
    tags=["Patients"],
    dependencies=[Depends(get_current_user)]
)


@router.get("/", response_model=List[schemas.PatientResponse])  # noqa
def read_patients(
    skip: int = 0,
    limit: int = 20,
    current_user: models.User = Depends(get_current_user),  # noqa  # Must be logged in
    db: Session = Depends(get_db),  # noqa
):
    """Get list of patients — requires authentication"""
    # Patients can only see themselves
    if current_user.role == "patient":  # type: ignore
        # Find patient record linked to this user
        if current_user.patient_id:     #type:ignore
            patient = crud.get_patient(db, current_user.patient_id)     #type:ignore
            return [patient] if patient else []
        return []

    # Staff can see all patients
    return crud.get_patients(db, skip=skip, limit=limit)


@router.get("/{patient_id}", response_model=schemas.PatientResponse)
def read_patient(
    patient_id: int,
    current_user: models.User = Depends(get_current_user),  # noqa
    db: Session = Depends(get_db),  # noqa
):
    """Get specific patient — patients can only see themselves"""
    # Check ownership for patient role
    if current_user.role == "patient":  # type: ignore  #noqa
        if current_user.patient_id != patient_id:           #type:ignore
            raise HTTPException(
                status_code=403, detail="You can only view your own patient record"
            )

    patient = crud.get_patient(db, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient


@router.post("/", response_model=schemas.PatientResponse, status_code=201)
def create_patient(
    patient: schemas.PatientCreate,
    current_user: models.User = Depends(        #noqa
        require_medical_staff
    ),  # Only staff           
    db: Session = Depends(get_db),  # noqa
):
    """Create patient — medical staff only"""
    if patient.email:
        existing = crud.get_patient_by_email(db, patient.email)
        if existing:
            raise HTTPException(status_code=409, detail="Email already registered")
    return crud.create_patient(db, patient)



@router.get("/public/patients-count/")
def public_patient_count(
    current_user: Optional[models.User] = Depends(get_optional_user),#noqa
    db: Session = Depends(get_db)           #noqa
):
    """Public statistics with additional details for logged-in users"""

    total = db.query(func.count(models.Patient.id)).scalar()

    if not current_user:
        return {"total_patients": total}

    active = db.query(func.count(models.Patient.id)).filter(
        models.Patient.is_active == True
    ).scalar()

    return {
        "total_patients": total,
        "active_patients": active,
        "queried_by": current_user.username
    }


@router.put("/{patient_id}", response_model=schemas.PatientResponse)
def update_patient(
    patient_id: int,
    patient_update: schemas.PatientUpdate,
    current_user: models.User = Depends(require_medical_staff),  # noqa
    db: Session = Depends(get_db),  # noqa
):
    """Update patient — medical staff only"""
    updated = crud.update_patient(db, patient_id, patient_update)
    if not updated:
        raise HTTPException(status_code=404, detail="Patient not found")
    return updated


@router.delete("/{patient_id}", status_code=204)
def delete_patient(
    patient_id: int,
    current_user: models.User = Depends(require_admin),  # Admin only!      #noqa
    db: Session = Depends(get_db),  # noqa
):
    """Permanently delete a patient — admin only"""
    if not crud.delete_patient(db, patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")


@router.get("/{patient_id}/records/")
def get_records(
    patient_id: int,
    current_user: models.User = Depends(get_current_user),      #noqa
    db: Session = Depends(get_db)       #noqa
):
    if not can_view_patient(current_user, patient_id):
        raise HTTPException(status_code=403, detail="Access denied")

    patient = crud.get_patient(db, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    return crud.get_patient_records(db, patient_id)
