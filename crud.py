# crud.py — All database operations live here
# CRUD = Create, Read, Update, Delete
# Keeping these separate from routes makes code cleaner and reusable

from sqlalchemy.orm import Session, joinedload, selectinload # type hint for database #NOQA
from typing import List, Optional  # noqa
import models  # sqlalchemy models
import schemas  # pydantic models     
from sqlalchemy import or_, func  # For combining multiple conditions with OR  # For aggregate functions like count, avg
from auth.hashing import hash_password, verify_password
import json



def get_patient(db: Session, patient_id: int) -> Optional[models.Patient]:  #noqa
    """Retrieve a single patient by ID."""
    return db.query(models.Patient).filter(models.Patient.id == patient_id).first()


def get_patient_by_email(db:Session, email: str) -> Optional[models.Patient]: #noqa
    """Retrieve a patient by email"""
    return db.query(models.Patient).filter(models.Patient.email==email).first()


def get_patients(db:Session, skip:int=0, limit:int=100) -> List[models.Patient]: #noqa
    """Retrieve a list of patients with pagination."""
    return db.query(models.Patient).offset(skip).limit(limit).all()

def create_patient(db:Session, patient:schemas.PatientCreate)-> models.Patient: 
    """Creating Patient """

    db_patient= models.Patient(**patient.model_dump()) 


    db.add(db_patient)

    db.commit()

    db.refresh(db_patient)

    return db_patient


def update_patient(
        db: Session,
        patient_id: int,
        patient_update: schemas.PatientUpdate) -> Optional[models.Patient]: #noqa
    """Update an existing patient's information"""
    # First, find the patient
    db_patient = get_patient(db, patient_id)

    if db_patient is None:
        return None  # Patient not found

    # model_dump(exclude_unset=True) only returns fields that were actually provided
    # So if you only send {"age": 25}, only age gets updated — other fields stay the same
    update_data = patient_update.model_dump(exclude_unset=True)

    # Loop through the fields and update each one
    for field, value in update_data.items():
        setattr(db_patient, field, value)  # setattr(obj, "age", 25) = obj.age = 25

    db.commit()
    db.refresh(db_patient)
    return db_patient


def delete_patient (db:Session, patient_id:int)->bool:
    db_patient=get_patient(db, patient_id)

    db.delete(db_patient)

    db.commit()

    return True


def create_medical_record(db: Session, record: schemas.MedicalRecordCreate) -> models.MedicalRecord:
    """Create a new medical record for a patient"""
    db_record = models.MedicalRecord(**record.model_dump())
    db.add(db_record)
    db.commit()
    db.refresh(db_record)
    return db_record


def get_patient_records(db: Session, patient_id: int) -> list[models.MedicalRecord]:
    """Get all medical records for a specific patient"""
    return db.query(models.MedicalRecord).filter(
        models.MedicalRecord.patient_id == patient_id
    ).all()

def search_patients(
    db: Session,
    search_term: str,
    skip: int = 0,
    limit: int = 20
) -> List[models.Patient]:#noqa 
    """Search patients by name, email, or phone number"""
    # or_() means match if ANY condition is true (like SQL's OR)
    # ilike() is case-insensitive LIKE — searches anywhere in the string
    # f"%{search_term}%" means "contains search_term anywhere"
    return db.query(models.Patient).filter(
        or_(
            models.Patient.full_name.ilike(f"%{search_term}%"),
            models.Patient.email.ilike(f"%{search_term}%"),
            models.Patient.phone.ilike(f"%{search_term}%")
        )
    ).offset(skip).limit(limit).all()


def get_patients_by_blood_type(db: Session, blood_type: str) -> List[models.Patient]: #noqa 
    """Get patients with a specific blood type"""
    return db.query(models.Patient).filter(
        models.Patient.blood_type == blood_type
    ).all()

def get_patient_stats(db: Session) -> dict:
    """Get overall statistics about patients"""
    # func.count() counts rows
    total_patients = db.query(func.count(models.Patient.id)).scalar()

    # Count only active patients
    active_patients = db.query(func.count(models.Patient.id)).filter(
        models.Patient.is_active == True
    ).scalar()

    # Average age using func.avg()
    avg_age = db.query(func.avg(models.Patient.age)).scalar()

    # Count of medical records total
    total_records = db.query(func.count(models.MedicalRecord.id)).scalar()

    return {
        "total_patients": total_patients,
        "active_patients": active_patients,
        "inactive_patients": total_patients - active_patients,
        "average_age": round(float(avg_age or 0), 1),
        "total_medical_records": total_records
    }



def get_all_patients_count(db: Session) -> int:
    """Return total number of patients"""
    # .scalar() returns a single value instead of a list
    return db.query(func.count(models.Patient.id)).scalar()

# More filtering examples — filter by active status, blood type, age range

def get_active_patients(db: Session) -> List[models.Patient]:#noqa
    """Get only active patients"""
    return db.query(models.Patient).filter(
        models.Patient.is_active == True
    ).all()

# In crud.py:
def soft_delete_patient(db: Session, patient_id: int) -> Optional[models.Patient]: #noqa
    """Mark patient as inactive instead of actually deleting them"""
    db_patient = get_patient(db, patient_id)

    if db_patient is None:
        return None

    # Just set is_active to False — data stays in database
    db_patient.is_active = False    #type:ignore
    db.commit()
    db.refresh(db_patient)
    return db_patient

# Medical records are preserved!
# You can "un-delete" by setting is_active back to True


def get_patients_with_many_records(db: Session, min_records: int = 3) -> List[models.Patient]: #noqa
    """Get patients who have more than min_records medical records"""
    # This is a JOIN with GROUP BY and HAVING — more advanced SQL
    return db.query(models.Patient).join(
        models.MedicalRecord  # Join patients with their records
    ).group_by(
        models.Patient.id    # Group rows by patient
    ).having(
        func.count(models.MedicalRecord.id) > min_records  # Only patients with > 3 records
    ).all()

def create_patient_with_audit(db: Session, patient: schemas.PatientCreate, user: str = "system"):
    """Create patient and log the action"""
    db_patient = models.Patient(**patient.model_dump())
    db.add(db_patient)
    db.flush()  # flush() sends to DB but doesn't commit — we get the ID first

    # Log the creation
    log = models.AuditLog(
        table_name="patients",
        record_id=db_patient.id,
        action="CREATE",
        changed_by=user,
        new_values=json.dumps(patient.model_dump())
    )
    db.add(log)
    db.commit()
    db.refresh(db_patient)
    return db_patient

def add_allergy_to_patient(
    db: Session,
    patient_id: int,
    allergy_id: int
):
    patient = (
        db.query(models.Patient)
        .filter(models.Patient.id == patient_id)
        .first()
    )

    allergy = (
        db.query(models.Allergy)
        .filter(models.Allergy.id == allergy_id)
        .first()
    )

    if patient and allergy:
        patient.allergies.append(allergy)

        db.commit()

        return True

    return False


def get_patient_with_records(db: Session, patient_id: int):
    """Get patient AND all their records in a single database query"""
    # joinedload() fetches related data using a SQL JOIN
    # This is ONE query instead of two
    patient = db.query(models.Patient).options(
        joinedload(models.Patient.medical_records)  # Also load records
    ).filter(models.Patient.id == patient_id).first()

    return patient


def get_patients_with_appointments(db: Session):
    """Get all patients with their appointments pre-loaded"""
    # selectinload() uses a separate query but fetches all at once
    # Better than joinedload when there are many related items
    return db.query(models.Patient).options(
        selectinload(models.Patient.appointments)
    ).all()
    
    



def get_patient_full(db: Session, patient_id: int):
    patient = db.query(models.Patient).options(
        selectinload(models.Patient.medical_records),
        selectinload(models.Patient.appointments).selectinload(
            models.Appointment.doctor
        )
    ).filter(models.Patient.id == patient_id).first()

    return patient

def get_patients_of_doctor(
    db: Session,
    doctor_id: int
) -> List[models.Patient]:  #noqa

    return db.query(models.Patient).join(
        models.Appointment,
        models.Patient.id == models.Appointment.patient_id
    ).filter(
        models.Appointment.doctor_id == doctor_id
    ).distinct().all()
    
def get_appointments_with_details(
    db: Session
) -> List[models.Appointment]:      #noqa

    return db.query(models.Appointment).options(
        joinedload(models.Appointment.patient),
        joinedload(models.Appointment.doctor)
    ).all()
    
def get_doctor_appointment_count(db: Session, doctor_id: int) -> int:
    """Count appointments for a specific doctor"""
    return db.query(func.count(models.Appointment.id)).filter(
        models.Appointment.doctor_id == doctor_id
    ).scalar()

def get_patients_with_repeat_doctor_visits(db: Session):
    return (
        db.query(
            models.Patient,
            models.Doctor,
            func.count(models.Appointment.id).label("visit_count")
        )
        .join(
            models.Appointment,
            models.Patient.id == models.Appointment.patient_id
        )
        .join(
            models.Doctor,
            models.Doctor.id == models.Appointment.doctor_id
        )
        .group_by(
            models.Patient.id,
            models.Doctor.id
        )
        .having(
            func.count(models.Appointment.id) > 1
        )
        .all()
    )
    


#  — User creation with password hashing

def create_user(db: Session, user: schemas.UserCreate) -> models.User:
    """Create a new user with hashed password"""
    # Check if username already exists
    existing = db.query(models.User).filter(
        models.User.username == user.username
    ).first()

    if existing:
        raise ValueError("Username already taken")

    # Check if email already exists
    existing_email = db.query(models.User).filter(
        models.User.email == user.email
    ).first()

    if existing_email:
        raise ValueError("Email already registered")

    # Hash the password BEFORE storing!
    # user.password is the plain text from the request
    # We never store user.password — only the hash
    hashed = hash_password(user.password)

    db_user = models.User(
        username=user.username,
        email=user.email,
        hashed_password=hashed,  # Store hash, not plain password
        role=user.role
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)

    return db_user


def authenticate_user_safe(db: Session, username: str, password: str):
    """Authenticate with timing-safe comparison"""
    user = db.query(models.User).filter(
        models.User.username == username
    ).first()

    # If user not found, we STILL run verify_password with a dummy hash
    # This makes the response time the same whether user exists or not
    if not user:
        # This hash won't match anything but takes the same time to check
        dummy_hash = "$2b$12$EixZaYVK1fsbw1Zfbx3OXePaWxn96p36WQoeG6Lruj3vjPGga31lW"
        verify_password(password, dummy_hash)  # Run but ignore result
        return None

    # Normal password check
    if not verify_password(password, user.hashed_password): #type:ignore
        return None

    return user if user.is_active else None #type:ignore

