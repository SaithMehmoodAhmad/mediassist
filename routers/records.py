# routers/records.py — Complete CRUD for medical records

from fastapi import APIRouter, Depends, HTTPException, status   #noqa
from sqlalchemy.orm import Session
from typing import List #noqa 
import models, schemas, crud
from database import get_db
from auth.dependencies import get_current_user

router = APIRouter(prefix="/records", tags=["Medical_records"])

@router.post("/", response_model=schemas.MedicalRecordResponse, status_code=201)
def create_record(record: schemas.MedicalRecordCreate, db: Session = Depends(get_db)):#noqa
    # Verify patient exists
    patient = crud.get_patient(db, record.patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return crud.create_medical_record(db, record)


@router.get("/my-records/", response_model=List[schemas.MedicalRecordResponse])         #noqa
def read_my_records(
    current_user: models.User = Depends(get_current_user),      #noqa
    db: Session = Depends(get_db)                   #noqa
):
    # Only patients can access this endpoint
    if current_user.role != "patient":          #type:ignore
        raise HTTPException(
            status_code=403,
            detail="Only patients can access their own records"
        )

    # Check whether this account is linked to a patient
    if not current_user.patient_id:             #type:ignore
        raise HTTPException(
            status_code=404,
            detail="No patient profile linked to this account"
        )

    # Get only the logged-in patient's medical records
    records = db.query(models.MedicalRecord).filter(
        models.MedicalRecord.patient_id == current_user.patient_id
    ).all()

    return records

@router.get("/{record_id}", response_model=schemas.MedicalRecordResponse)
def read_record(record_id: int, db: Session = Depends(get_db)): #noqa 
    record = db.query(models.MedicalRecord).filter(models.MedicalRecord.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Record not found")
    return record

@router.get("/", response_model=List[schemas.MedicalRecordResponse])#noqa
def read_all_records(skip: int = 0, limit: int = 50, db: Session = Depends(get_db)):    #noqa
    return db.query(models.MedicalRecord).offset(skip).limit(limit).all()

@router.put("/{record_id}", response_model=schemas.MedicalRecordResponse)
def update_record(record_id: int, update: schemas.MedicalRecordBase, db: Session = Depends(get_db)):    #noqa
    record = db.query(models.MedicalRecord).filter(models.MedicalRecord.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Record not found")
    for field, value in update.model_dump(exclude_unset=True).items():
        setattr(record, field, value)
    db.commit()
    db.refresh(record)
    return record

@router.delete("/{record_id}", status_code=204)
def delete_record(record_id: int, db: Session = Depends(get_db)):   #noqa
    record = db.query(models.MedicalRecord).filter(models.MedicalRecord.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Record not found")
    db.delete(record)
    db.commit()
