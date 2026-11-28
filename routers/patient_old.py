# routers/patients.py
# Moving patient routes into a separate router file (better organization)

from fastapi import (  # noqa
    APIRouter,
    Depends,
    HTTPException,
    status,
    Query,
    File,
    Form,
    UploadFile,
)
import zipfile
from datetime import datetime, timezone
import hashlib
from fastapi.responses import FileResponse, StreamingResponse, Response
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas  # noqa
from sqlalchemy.orm import Session
from sqlalchemy import or_
from typing import List, Optional  # noqa
from sqlalchemy.exc import IntegrityError
from math import ceil
from sqlalchemy import func
from uuid import uuid4, UUID
from pathlib import Path
import shutil
from PIL import Image, ImageOps, UnidentifiedImageError
from io import BytesIO

from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.units import inch  # noqa
from xml.sax.saxutils import escape

import csv
import io
import shutil  # noqa
from pydantic import ValidationError

import models
import schemas
import crud
from database import get_db
from auth.dependencies import require_admin, require_medical_staff

# APIRouter is like a mini FastAPI app
# prefix="/patients" means all routes here start with /patients
# tags=["patients"] groups these endpoints in the API docs
router = APIRouter(prefix="/patients", tags=["Patients"])
UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

PHOTOS_DIR = UPLOAD_DIR / "photos"
SCANS_DIR = UPLOAD_DIR / "scans"
REPORTS_DIR = UPLOAD_DIR / "reports"

PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
SCANS_DIR.mkdir(parents=True, exist_ok=True)
REPORTS_DIR.mkdir(parents=True, exist_ok=True)


CHUNK_SIZE = 5 * 1024 * 1024  # 5 MB per chunk
MAX_CHUNKS = 1000


# CREATE — POST /patients/
@router.post(
    "/", response_model=schemas.PatientResponse, status_code=status.HTTP_201_CREATED
)
def create_patient(
    patient: schemas.PatientCreate, current_user: models.User = Depends(require_medical_staff), db: Session = Depends(get_db)  # noqa
):
    """
    Create a new patient.

    - **full_name**: Patient's full name (required)
    - **age**: Patient's age (0-150, required)
    - **email**: Optional email (must be unique)
    - **phone**: Optional phone number
    - **blood_type**: Optional blood type (A+, B-, etc.)
    """
    # Check for duplicate email
    if patient.email:
        existing = crud.get_patient_by_email(db, email=patient.email)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,  # 409 = Conflict (duplicate)
                detail=f"A patient with email {patient.email} already exists",
            )

    return crud.create_patient(db=db, patient=patient)


# READ ALL — GET /patients/
@router.get("/", response_model=List[schemas.PatientResponse])  # noqa
def read_patients(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    search: Optional[str] = Query(default=None),  # noqa
    is_active: Optional[bool] = Query(default=None),  # noqa
    sort_by: str = Query(default="id", pattern="^(id|full_name|age)$"),
    order: str = Query(default="asc", pattern="^(asc|desc)$"),
    db: Session = Depends(get_db),  # noqa
):
    # 1. Start database query
    query = db.query(models.Patient)
    if search:
        query = query.filter(
            or_(
                models.Patient.full_name.ilike(f"%{search}%"),
                models.Patient.email.ilike(f"%{search}%"),
            )
        )

    # 4. Select sorting column
    sort_col = getattr(models.Patient, sort_by)

    # 5. Apply sorting direction
    if order == "desc":
        sort_col = sort_col.desc()

    # 6. Sort, paginate and execute
    return query.order_by(sort_col).offset(skip).limit(limit).all()


@router.get("/download/sample/")
def download_sample():
    """Create a sample text file and return it"""
    # Create a simple text file
    sample_path = Path("uploads/sample.txt")
    sample_path.parent.mkdir(exist_ok=True)

    # Write some sample content if file doesn't exist
    if not sample_path.exists():
        sample_path.write_text(
            "This is a sample file from MediAssist API!\nLine 2\nLine 3"
        )

    return FileResponse(
        path=sample_path,
        media_type="text/plain",
        filename="mediassist_sample.txt",  # What the user sees as download name
    )


@router.get("/default-avatar/")
def get_default_avatar():
    """Return the application's default avatar image"""

    avatar_path = Path("assets/default_avatar.png")

    if not avatar_path.is_file():
        raise HTTPException(status_code=404, detail="Default avatar image not found")

    return FileResponse(path=avatar_path, media_type="image/png")


@router.post(
    "/bulk/", response_model=schemas.BulkPatientCreateResponse, status_code=201
)
def bulk_create_patients(
    bulk: schemas.BulkPatientCreate, db: Session = Depends(get_db)  # noqa
):
    """Create multiple patients at once."""

    created = []
    errors = []
    seen_emails = set()

    # Process each patient
    for i, patient_data in enumerate(bulk.patients):

        # Check duplicate email
        if patient_data.email:
            email = patient_data.email.strip().lower()

            # Check duplicate within the same request
            if email in seen_emails:
                errors.append(f"Patient {i+1}: Duplicate email in request")
                continue

            seen_emails.add(email)

            # Check duplicate in database
            existing = crud.get_patient_by_email(db, email=patient_data.email)

            if existing:
                errors.append(f"Patient {i+1}: Email already exists")
                continue

        # Create SQLAlchemy patient object
        new_patient = models.Patient(**patient_data.model_dump())

        created.append(new_patient)

    # Save all valid patients together
    if created:
        try:
            db.add_all(created)
            db.commit()

            # Refresh objects to get database-generated values
            for patient in created:
                db.refresh(patient)

        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Bulk creation failed due to a database constraint.",
            )

    return {
        "created": created,
        "errors": errors,
        "total_created": len(created),
        "total_failed": len(errors),
    }


@router.get("/paginated/", response_model=schemas.PaginatedPatients)
def read_patients_paginated(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),  # noqa
):
    # Calculate how many records to skip
    skip = (page - 1) * page_size

    # Count total patients
    total = db.query(func.count(models.Patient.id)).scalar() or 0

    # Calculate total pages
    total_pages = ceil(total / page_size)

    # Fetch patients in a consistent order
    patients = (
        db.query(models.Patient)
        .order_by(models.Patient.id)
        .offset(skip)
        .limit(page_size)
        .all()
    )

    return {
        "data": patients,
        "meta": {
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_prev": page > 1,
        },
    }


@router.delete("/bulk/", status_code=200)
def bulk_delete_patients(
    request: schemas.BulkDeleteRequest,current_user: models.User = Depends(require_admin), db: Session = Depends(get_db)  # noqa
):
    """Delete multiple patients by their IDs"""
    deleted_count = 0
    not_found = []

    for patient_id in request.patient_ids:
        patient = crud.get_patient(db, patient_id=patient_id)
        if patient is None:
            not_found.append(patient_id)
        else:
            db.delete(patient)
            deleted_count += 1

    db.commit()  # Commit all deletes at once

    return {
        "deleted": deleted_count,
        "not_found": not_found,
        "total_requested": len(request.patient_ids),
    }


@router.get("/sorted/", response_model=List[schemas.PatientResponse])  # noqa
def read_patients_sorted(
    sort_by: schemas.PatientSortField = schemas.PatientSortField.created,
    order: schemas.SortOrder = schemas.SortOrder.desc,
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),  # noqa
):
    """Get patients with custom sorting"""
    # Get the actual column from the model using getattr
    # getattr(models.Patient, "full_name") = models.Patient.full_name
    sort_column = getattr(models.Patient, sort_by.value)

    # Apply sort direction
    if order == schemas.SortOrder.desc:
        sort_column = sort_column.desc()  # newest/highest first

    return (
        db.query(models.Patient).order_by(sort_column).offset(skip).limit(limit).all()
    )


@router.get("/appointments/detailed/")
def get_detailed_appointments(db: Session = Depends(get_db)):  # noqa

    appointments = crud.get_appointments_with_details(db)

    return [
        {
            "appointment_id": a.id,
            "date": str(a.appointment_date),
            "patient": a.patient.full_name,
            "doctor": a.doctor.full_name,
            "specialization": a.doctor.specialization,
            "status": a.status,
        }
        for a in appointments
    ]


@router.post("/import-csv/", status_code=200)
async def import_patients_from_csv(
    file: UploadFile = File(...), db: Session = Depends(get_db)  # noqa  # noqa
):
    # 1. Check filename
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are accepted")

    # 2. Read CSV with a 5 MB limit
    content = await file.read(5 * 1024 * 1024 + 1)

    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="CSV file cannot exceed 5 MB")

    # 3. Decode bytes into text
    try:
        content_str = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="CSV must use UTF-8 encoding")

    # 4. Read CSV headers and rows
    reader = csv.DictReader(io.StringIO(content_str))

    required_columns = {"full_name", "age"}

    if not required_columns.issubset(set(reader.fieldnames or [])):
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Required CSV columns are missing",
                "required_columns": sorted(required_columns),
                "found_columns": reader.fieldnames,
            },
        )

    # 5. Prepare result lists
    imported = []
    errors = []

    # 6. Process each CSV row
    for row_number, row in enumerate(reader, start=2):

        try:
            # Convert CSV row into Pydantic model
            patient_data = schemas.PatientCreate(
                full_name=row["full_name"],
                age=int(row["age"]),
                email=row.get("email") or None,
                phone=row.get("phone") or None,
                blood_type=row.get("blood_type") or None,
            )

            # Save patient using existing CRUD function
            new_patient = crud.create_patient(db, patient_data)

            imported.append(
                {
                    "row": row_number,
                    "patient_id": new_patient.id,
                    "name": new_patient.full_name,
                }
            )

        except (ValueError, ValidationError) as e:
            errors.append({"row": row_number, "error": str(e)})

        except IntegrityError:
            db.rollback()
            errors.append(
                {
                    "row": row_number,
                    "error": "Database constraint failed. Check for duplicate or invalid data.",
                }
            )

    # 7. Return import report
    return {
        "message": "CSV import completed",
        "total_imported": len(imported),
        "total_failed": len(errors),
        "imported_patients": imported,
        "errors": errors,
    }


@router.get("/exports/patients.csv/")
def export_patients_csv(db: Session = Depends(get_db)):  # noqa
    """Export all patients as a downloadable CSV"""
    patients = db.query(models.Patient).all()

    # Create CSV in memory
    output = io.StringIO()
    writer = csv.writer(output)

    # Write header row
    writer.writerow(
        [
            "ID",
            "Full Name",
            "Age",
            "Email",
            "Phone",
            "Blood Type",
            "Active",
            "Created At",
        ]
    )

    # Write each patient as a row
    for p in patients:
        writer.writerow(
            [
                p.id,
                p.full_name,
                p.age,
                p.email or "",
                p.phone or "",
                p.blood_type or "",
                "Yes" if p.is_active else "No",  # type: ignore
                str(p.created_at)[:10],  # Just the date part
            ]
        )

    # Move cursor to start
    output.seek(0)

    # Encode to bytes (StreamingResponse needs bytes or a bytes generator)
    return StreamingResponse(
        iter([output.getvalue().encode("utf-8")]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="patients.csv"'},
    )


@router.get(
    "/doctors/{doctor_id}/patients/",
    response_model=List[schemas.PatientResponse],  # noqa
)
def get_doctor_patients(doctor_id: int, db: Session = Depends(get_db)):  # noqa
    """Get all unique patients who have appointments with this doctor"""

    doctor = db.query(models.Doctor).filter(models.Doctor.id == doctor_id).first()

    if not doctor:
        raise HTTPException(status_code=404, detail="Doctor not found")

    patients = (
        db.query(models.Patient)
        .join(models.Appointment)
        .filter(models.Appointment.doctor_id == doctor_id)
        .distinct()
        .all()
    )

    return patients


@router.get("/count/")
def get_patient_count(db: Session = Depends(get_db)):  # noqa
    """Return total number of patients in the system"""
    count = db.query(func.count(models.Patient.id)).scalar()
    return {"total_patients": count}


@router.delete("/deactivate-all/", status_code=200)
def deactivate_all_patients(db: Session = Depends(get_db),current_user: models.User = Depends(require_admin)):  # noqa
    """Deactivate all patients (soft delete)"""
    # Update all patients at once using bulk update
    count = db.query(models.Patient).update({"is_active": False})
    db.commit()
    return {"message": f"Deactivated {count} patients"}


@router.get("/inactive/", response_model=List[schemas.PatientResponse])  # noqa
def get_inactive_patients(db: Session = Depends(get_db)):  # noqa
    # Get only inactive patients
    patients = db.query(models.Patient).filter(models.Patient.is_active == False).all()

    return patients


@router.get("/download/report/{filename}")
def download_report(filename: str):
    """Download a PDF report"""

    file_path = Path("uploads/reports") / filename

    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    return FileResponse(
        path=file_path, media_type="application/pdf", filename="report.pdf"
    )


@router.get("/view/image/{filename}")
def view_image(filename: str):
    """Display an image in the browser"""

    file_path = Path("uploads/photos") / filename

    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Image not found")

    return FileResponse(
        path=file_path,
        media_type="image/jpeg",
        headers={"Content-Disposition": "inline"},
    )


# READ ONE — GET /patients/{id}
@router.get("/{patient_id}", response_model=schemas.PatientResponse)
def read_patient(patient_id: int, db: Session = Depends(get_db)):  # noqa
    """Get a specific patient by their ID"""
    patient = crud.get_patient(db, patient_id=patient_id)

    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient with ID {patient_id} not found",
        )

    return patient


# UPDATE — PUT /patients/{id}
@router.put("/{patient_id}", response_model=schemas.PatientResponse)
def update_patient(
    patient_id: int,
    patient_update: schemas.PatientUpdate,
    db: Session = Depends(get_db),  # noqa
):
    """Update a patient's information (only send the fields you want to change)"""
    # Check if new email conflicts with another patient
    if patient_update.email:
        existing = crud.get_patient_by_email(db, email=patient_update.email)
        if existing and existing.id != patient_id:  # type: ignore
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This email is already used by another patient",
            )

    updated = crud.update_patient(
        db, patient_id=patient_id, patient_update=patient_update
    )

    if updated is None:
        raise HTTPException(status_code=404, detail="Patient not found")

    return updated


# PATCH — Partially update a patient
@router.patch("/{patient_id}", response_model=schemas.PatientResponse)
def patch_patient(
    patient_id: int,
    patient_patch: schemas.PatientPatch,
    db: Session = Depends(get_db),  # noqa
):
    """
    Partially update a patient.
    Only the fields sent in the request will be updated.
    """

    # 1. Find patient by ID
    db_patient = crud.get_patient(db, patient_id=patient_id)

    if db_patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found"
        )

    # 2. Check duplicate email
    if patient_patch.email:
        existing = crud.get_patient_by_email(db, email=patient_patch.email)

        # Allow patient's own email, reject another patient's email
        if existing and existing.id != patient_id:  # type: ignore
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This email is already used by another patient",
            )

    # 3. Extract only fields sent by the client
    patch_data = patient_patch.model_dump(exclude_unset=True)

    # 4. Update patient attributes
    for field, value in patch_data.items():
        setattr(db_patient, field, value)

    # 5. Save changes
    db.commit()
    db.refresh(db_patient)

    # 6. Return updated patient
    return db_patient


# DELETE — DELETE /patients/{id}
@router.delete("/{patient_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_patient(patient_id: int,current_user: models.User = Depends(require_admin), db: Session = Depends(get_db)):  # noqa
    """Permanently delete a patient and all their records"""
    deleted = crud.delete_patient(db, patient_id=patient_id)

    if not deleted:
        raise HTTPException(status_code=404, detail="Patient not found")

    # Return nothing — 204 means "success, no content"
    return None  # noqa


# Complete, production-ready document upload endpoint


@router.post(
    "/{patient_id}/documents/", response_model=schemas.DocumentResponse, status_code=201
)
async def upload_patient_document(
    patient_id: int,
    file: UploadFile = File(...),  # noqa
    db: Session = Depends(get_db),  # Noqa
):
    # Check patient
    patient = crud.get_patient(db, patient_id)

    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    # Validate file type
    allowed_types = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png"}

    if file.content_type not in allowed_types:
        raise HTTPException(
            status_code=400, detail="Only PDF, JPEG and PNG files are allowed"
        )

    # Read file
    content = await file.read()

    # Check maximum size: 10 MB
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(
            status_code=400, detail="File too large. Maximum size is 10 MB"
        )

    # Generate unique filename
    extension = allowed_types[file.content_type]
    safe_name = f"{uuid4()}.{extension}"

    # Save file
    file_path = REPORTS_DIR / safe_name

    with open(file_path, "wb") as f:  # noqa
        f.write(content)

    # Create database record
    document = models.Document(
        patient_id=patient_id,
        filename=safe_name,
        file_size=len(content),
        file_type=file.content_type,
    )

    try:
        db.add(document)
        db.commit()
        db.refresh(document)

    except Exception:  # noqa
        db.rollback()
        file_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail="Document could not be saved")

    return document


@router.delete("/documents/{document_id}/")
def delete_document(document_id: int, db: Session = Depends(get_db)):  # noqa
    """Delete document record and physical file"""

    doc = db.query(models.Document).filter(models.Document.id == document_id).first()

    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    # Delete physical file from disk
    file_path = Path(doc.file_path)

    if file_path.exists():
        file_path.unlink()

    # Delete database record
    db.delete(doc)
    db.commit()

    return {
        "message": f"Deleted document {document_id} and file {doc.original_filename}"
    }


@router.get("/{patient_id}/documents/{doc_id}")
def stream_document(
    patient_id: int, doc_id: int, db: Session = Depends(get_db)  # noqa
):
    """Stream a document — memory efficient for large files"""
    # Look up document in database
    doc = (
        db.query(models.Document)
        .filter(
            models.Document.id == doc_id,
            models.Document.patient_id == patient_id,  # Security: verify ownership
        )
        .first()
    )

    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    file_path = Path(doc.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk")

    # Generator function — reads file in chunks
    def file_generator():
        with open(file_path, "rb") as f:
            while True:
                chunk = f.read(1024 * 1024)  # Read 1MB at a time
                if not chunk:
                    break
                yield chunk  # Send chunk to client

    # Content-Disposition controls download behavior
    # attachment = force download
    # filename= suggests the download filename
    content_disposition = f'attachment; filename="{doc.original_filename}"'

    return StreamingResponse(
        file_generator(),  # Our generator that yields file chunks
        media_type=doc.mime_type,
        headers={"Content-Disposition": content_disposition},
    )


@router.get("/{patient_id}/documents/{doc_id}/download/")
def download_patient_document(
    patient_id: int, doc_id: int, db: Session = Depends(get_db)  # NOQA
):
    """Stream a patient's document with its correct MIME type"""

    # 1. Find document and verify patient ownership
    doc = (
        db.query(models.Document)
        .filter(models.Document.id == doc_id, models.Document.patient_id == patient_id)
        .first()
    )

    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    # 2. Build physical file path
    file_path = REPORTS_DIR / doc.filename

    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Document file not found on server")

    # 3. Read file in chunks
    def file_generator():
        with open(file_path, "rb") as file:  # type: ignore
            while True:
                chunk = file.read(1024 * 1024)  # 1 MB
                if not chunk:
                    break
                yield chunk

    # 4. Return streamed download
    return StreamingResponse(
        file_generator(),
        media_type=doc.file_type,  # type: ignore
        headers={"Content-Disposition": f'attachment; filename="{doc.filename}"'},
    )


@router.get("/{patient_id}/medical-history/download/")
def download_medical_history(patient_id: int, db: Session = Depends(get_db)):  # noqa
    # Check whether patient exists
    patient = crud.get_patient(db, patient_id)

    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    # Get all medical records for this patient
    records = crud.get_patient_records(db, patient_id)

    if not records:
        raise HTTPException(status_code=404, detail="No medical history found")

    # Build plain text content
    history = []

    history.append("PATIENT MEDICAL HISTORY")
    history.append("=" * 40)
    history.append(f"Patient ID: {patient.id}")
    history.append(f"Patient Name: {patient.name}")
    history.append("")
    history.append("MEDICAL RECORDS")
    history.append("=" * 40)

    for index, record in enumerate(records, start=1):
        history.append(f"\nRecord #{index}")
        history.append("-" * 30)
        history.append(f"Diagnosis: {record.diagnosis}")
        history.append(f"Treatment: {record.treatment}")
        history.append(f"Notes: {record.notes}")
        history.append(f"Date: {record.date}")

    # Convert list of lines into one text string
    text_content = "\n".join(history)

    return Response(
        content=text_content,
        media_type="text/plain",
        headers={
            "Content-Disposition": f'attachment; filename="patient_{patient_id}_medical_history.txt"'
        },
    )


@router.post("/{patient_id}/photo/")
async def upload_patient_photo(
    patient_id: int,
    file: UploadFile = File(...),  # noqa
    db: Session = Depends(get_db),  # noqa
):
    patient = crud.get_patient(db, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    if file.content_type not in ["image/jpeg", "image/png", "image/webp"]:
        raise HTTPException(status_code=400, detail="Only image files accepted")

    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image too large (max 5MB)")

    photo_dir = Path("uploads/photos")
    photo_dir.mkdir(parents=True, exist_ok=True)

    ext = file.filename.split(".")[-1].lower()  # type: ignore
    filename = f"patient_{patient_id}_{uuid4()}.{ext}"
    path = photo_dir / filename

    with open(path, "wb") as f:  # noqa
        f.write(content)

    # Update patient's photo path in DB
    patient.photo_path = str(path)
    db.commit()

    return {"message": "Photo saved", "path": str(path)}


# GET — Retrieve patient's photo
@router.get("/{patient_id}/photo/")
def get_patient_photo(patient_id: int, db: Session = Depends(get_db)):  # noqa
    """Get a patient's photo — only if they have one"""

    # 1. Find patient in database
    patient = crud.get_patient(db, patient_id)

    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    # 2. Check whether patient has a photo path
    if not patient.photo_path:
        raise HTTPException(status_code=404, detail="Patient has no photo on file")

    # 3. Convert stored path into Path object
    file_path = Path(patient.photo_path)

    # 4. Check whether physical file exists
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Photo file not found on server")

    # 5. Determine media type from file extension
    ext = file_path.suffix.lower()

    media_types = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }

    media_type = media_types.get(ext, "application/octet-stream")

    # 6. Send image to client
    return FileResponse(path=file_path, media_type=media_type)


# Generate patient photo thumbnail


@router.get("/{patient_id}/photo/thumbnail/")
def get_patient_photo_thumbnail(
    patient_id: int,
    size: str = Query(default="medium", pattern="^(small|medium|large)$"),
    db: Session = Depends(get_db),  # noqa
):
    """Generate a patient photo thumbnail using a preset size"""

    # 1. Find patient
    patient = crud.get_patient(db, patient_id)

    if not patient or not patient.photo_path:
        raise HTTPException(status_code=404, detail="Patient photo not found")

    # 2. Check physical image file
    file_path = Path(patient.photo_path)

    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Photo file not found")

    # 3. Define available thumbnail sizes
    thumbnail_sizes = {"small": (100, 100), "medium": (250, 250), "large": (500, 500)}

    width, height = thumbnail_sizes[size]

    # 4. Open and process image
    try:
        with Image.open(file_path) as image:

            image = ImageOps.exif_transpose(image)
            image = image.convert("RGB")

            # Resize while maintaining aspect ratio
            image.thumbnail((width, height))

            # 5. Save thumbnail in memory
            buffer = BytesIO()

            image.save(buffer, format="JPEG", quality=85)

    except (OSError, Image.DecompressionBombError):
        raise HTTPException(status_code=400, detail="Unable to process image")

    # 6. Return image bytes
    return Response(
        content=buffer.getvalue(),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.post("/{patient_id}/photos/processed/")
async def upload_processed_photo(
    patient_id: int,
    file: UploadFile = File(...),  # noqa
    db: Session = Depends(get_db),  # noqa
):
    # 1. Check patient exists
    patient = crud.get_patient(db, patient_id)

    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    # 2. Read uploaded file with a 10 MB limit
    content = await file.read(10 * 1024 * 1024 + 1)

    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(
            status_code=400, detail="Image too large. Maximum size is 10 MB"
        )

    # 3. Verify actual image content
    try:
        with Image.open(BytesIO(content)) as image:
            image_format = image.format
            image.verify()

        # Reopen because verify() consumes the image data
        with Image.open(BytesIO(content)) as image:
            image.load()

            if image_format not in {"JPEG", "PNG", "WEBP"}:
                raise HTTPException(
                    status_code=400,
                    detail="Only JPEG, PNG and WEBP images are accepted",
                )

            # Correct orientation using EXIF metadata
            image = ImageOps.exif_transpose(image)

            # Resize while preserving aspect ratio
            image.thumbnail((800, 800))

            # Convert JPEG to a compatible color mode
            if image_format == "JPEG" and image.mode not in ("RGB", "L"):
                image = image.convert("RGB")

            # Choose extension from verified image format
            extensions = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}

            extension = extensions[image_format]
            safe_name = f"{uuid4()}.{extension}"

            # Create destination directory
            PHOTOS_DIR.mkdir(parents=True, exist_ok=True)

            file_path = PHOTOS_DIR / safe_name

            # Save processed image
            image.save(file_path, format=image_format)

            return {
                "message": "Image uploaded and resized successfully",
                "patient_id": patient_id,
                "filename": safe_name,
                "width": image.width,
                "height": image.height,
                "format": image_format,
            }

    except UnidentifiedImageError:
        raise HTTPException(
            status_code=400, detail="Uploaded file is not a valid image"
        )

    except (OSError, Image.DecompressionBombError):
        raise HTTPException(status_code=400, detail="Image is corrupted or unsafe")


@router.get("/{patient_id}/avatar")
def get_patient_avatar(patient_id: int, db: Session = Depends(get_db)):  # noqa
    """Get patient avatar with browser caching"""

    patient = crud.get_patient(db, patient_id)

    # Return default avatar if patient/photo is unavailable
    if not patient or not patient.photo_path:

        default_avatar = Path("assets/default_avatar.png")

        if default_avatar.exists():
            return FileResponse(default_avatar, media_type="image/png")

        raise HTTPException(status_code=404, detail="No photo available")

    # Check patient's actual photo
    file_path = Path(patient.photo_path)

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Photo not found")

    # Get modification time
    mod_time = file_path.stat().st_mtime

    # Generate ETag
    etag = hashlib.md5(f"{patient_id}{mod_time}".encode()).hexdigest()

    # Cache for one hour
    cache_duration = 3600

    # Detect image type
    media_types = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }

    media_type = media_types.get(file_path.suffix.lower(), "application/octet-stream")

    return FileResponse(
        path=file_path,
        media_type=media_type,
        headers={
            "ETag": etag,
            "Cache-Control": f"private, max-age={cache_duration}",
            "Last-Modified": datetime.fromtimestamp(
                mod_time, tz=timezone.utc  # noqa
            ).strftime("%a, %d %b %Y %H:%M:%S GMT"),
        },
    )


@router.get("/{patient_id}/export/zip/")
def export_patient_documents_zip(
    patient_id: int, db: Session = Depends(get_db)  #noqa 
):  
    # 1. Check whether patient exists
    patient = crud.get_patient(db, patient_id)

    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    # 2. Get all documents belonging to this patient
    documents = (
        db.query(models.Document).filter(models.Document.patient_id == patient_id).all()
    )

    if not documents:
        raise HTTPException(
            status_code=404, detail="No documents found for this patient"
        )

    # 3. Create ZIP file in memory
    zip_buffer = io.BytesIO()

    added_count = 0

    # 4. Write documents into ZIP archive
    with zipfile.ZipFile(
        zip_buffer, mode="w", compression=zipfile.ZIP_DEFLATED
    ) as zip_file:

        for doc in documents:

            # Find document on disk
            file_path = REPORTS_DIR / doc.filename

            if file_path.is_file():

                # Add document to ZIP
                zip_file.write(file_path, arcname=doc.filename)  # type: ignore

                added_count += 1

    # 5. Check whether any files were added
    if added_count == 0:
        raise HTTPException(
            status_code=404, detail="No physical documents found on server"
        )

    # 6. Prepare ZIP for downloading
    zip_buffer.seek(0)

    return Response(
        content=zip_buffer.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="patient_{patient_id}_documents.zip"'
        },
    )


# Download all documents belonging to a patient as a ZIP file
@router.get("/{patient_id}/download-all/")
def download_all_patient_files(patient_id: int, db: Session = Depends(get_db)):  # noqa
    """Download all patient documents as a ZIP archive"""

    # 1. Check whether patient exists
    patient = crud.get_patient(db, patient_id)

    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    # 2. Get all documents belonging to this patient
    documents = (
        db.query(models.Document).filter(models.Document.patient_id == patient_id).all()
    )

    if not documents:
        raise HTTPException(
            status_code=404, detail="No documents found for this patient"
        )

    # 3. Create an in-memory ZIP buffer
    zip_buffer = io.BytesIO()

    # 4. Create ZIP archive
    added_count = 0

    with zipfile.ZipFile(zip_buffer, "w", compression=zipfile.ZIP_DEFLATED) as zip_file:

        for doc in documents:

            # Your upload endpoint saves files in REPORTS_DIR
            file_path = REPORTS_DIR / doc.filename

            if file_path.is_file():

                # Add file to ZIP archive
                zip_file.write(file_path, arcname=doc.filename)  # type: ignore

                added_count += 1

    # 5. Check whether any physical files were added
    if added_count == 0:
        raise HTTPException(
            status_code=404, detail="No physical documents found on the server"
        )

    # 6. Move buffer position to the beginning
    zip_buffer.seek(0)

    # 7. Return ZIP file to the client
    return Response(
        content=zip_buffer.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="patient_{patient_id}_documents.zip"'
        },
    )


@router.get("/{patient_id}/report/pdf/")
def generate_patient_pdf(patient_id: int, db: Session = Depends(get_db)):  # noqa
    # 1. Get patient information
    patient = crud.get_patient(db, patient_id)

    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    # 2. Get all medical records
    records = crud.get_patient_records(db, patient_id)

    # 3. Create an in-memory PDF buffer
    buffer = io.BytesIO()

    # 4. Create PDF document
    pdf = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=50,
        leftMargin=50,
        topMargin=50,
        bottomMargin=50,
    )

    # 5. Define PDF styles
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        alignment=TA_CENTER,
        textColor=colors.darkblue,
        spaceAfter=20,
    )

    heading_style = styles["Heading2"]
    normal_style = styles["Normal"]

    # 6. Build PDF content
    story = []

    story.append(Paragraph("PATIENT MEDICAL HISTORY REPORT", title_style))

    story.append(Spacer(1, 15))

    # Patient information section
    story.append(Paragraph("Patient Information", heading_style))

    patient_data = [
        ["Patient ID", str(patient.id)],
        ["Patient Name", escape(str(patient.name))],
    ]

    patient_table = Table(patient_data, colWidths=[150, 300])

    patient_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.lightgrey),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("PADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )

    story.append(patient_table)
    story.append(Spacer(1, 25))

    # Medical records section
    story.append(Paragraph("Medical Records", heading_style))

    if not records:
        story.append(Paragraph("No medical records available.", normal_style))

    else:
        for index, record in enumerate(records, start=1):

            story.append(Paragraph(f"Medical Record #{index}", heading_style))

            record_data = [
                ["Diagnosis", escape(str(record.diagnosis or "N/A"))],
                ["Treatment", escape(str(record.treatment or "N/A"))],
                ["Notes", escape(str(record.notes or "N/A"))],
                ["Date", escape(str(record.date or "N/A"))],
            ]

            record_table = Table(record_data, colWidths=[150, 300])

            record_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("PADDING", (0, 0), (-1, -1), 8),
                    ]
                )
            )

            story.append(record_table)
            story.append(Spacer(1, 20))

    # 7. Add page numbers to every page
    def add_page_number(canvas, document):  # noqa
        canvas.saveState()
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(550, 25, f"Page {document.page}")
        canvas.restoreState()

    # 8. Generate multi-page PDF
    pdf.build(story, onFirstPage=add_page_number, onLaterPages=add_page_number)

    # 9. Get generated PDF bytes
    pdf_bytes = buffer.getvalue()
    buffer.close()

    # 10. Return downloadable PDF
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="patient_{patient_id}_medical_history.pdf"'
        },
    )


@router.get("/{patient_id}/report/pdf/download/")
def download_patient_pdf_report(patient_id: int):
    """Download an existing patient's PDF report from disk"""

    report_path = REPORTS_DIR / f"patient_{patient_id}_report.pdf"

    if not report_path.is_file():
        raise HTTPException(status_code=404, detail="Patient PDF report not found")

    return FileResponse(
        path=report_path,
        media_type="application/pdf",
        filename=f"patient_{patient_id}_report.pdf",
    )


@router.post("/{patient_id}/uploads/chunks/{upload_id}/complete")
def complete_chunked_upload(
    patient_id: int,
    upload_id: UUID,
    total_chunks: int = Query(..., ge=1, le=MAX_CHUNKS),
    original_filename: str = Form(...),
    db: Session = Depends(get_db),  # noqa
):
    # 1. Check patient
    patient = crud.get_patient(db, patient_id)

    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    # 2. Check filename extension
    extension = Path(original_filename).suffix.lower()

    allowed_extensions = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}

    if extension not in allowed_extensions:
        raise HTTPException(status_code=400, detail="Unsupported file extension")

    # 3. Locate temporary chunks
    chunk_dir = UPLOAD_DIR / "chunks" / str(patient_id) / str(upload_id)

    if not chunk_dir.is_dir():
        raise HTTPException(status_code=404, detail="Upload chunks not found")

    # 4. Check that every chunk exists
    chunk_paths = [chunk_dir / f"chunk_{i:05d}.part" for i in range(total_chunks)]

    missing = [i for i, path in enumerate(chunk_paths) if not path.is_file()]

    if missing:
        raise HTTPException(
            status_code=400,
            detail={"message": "Some chunks are missing", "missing_chunks": missing},
        )

    # 5. Create final destination
    output_dir = UPLOAD_DIR / "chunked" / str(patient_id)
    output_dir.mkdir(parents=True, exist_ok=True)

    final_name = f"{uuid4()}{extension}"
    final_path = output_dir / final_name
    temporary_path = output_dir / f".{upload_id}.assembling"

    # 6. Join chunks in their correct order
    total_size = 0
    max_total_size = 500 * 1024 * 1024  # 500 MB

    try:
        with open(temporary_path, "wb") as output_file:
            for chunk_path in chunk_paths:
                chunk_size = chunk_path.stat().st_size
                total_size += chunk_size

                if total_size > max_total_size:
                    raise HTTPException(
                        status_code=400, detail="Complete file cannot exceed 500 MB"
                    )

                with open(chunk_path, "rb") as chunk_file:
                    shutil.copyfileobj(chunk_file, output_file)

        # 7. Rename assembled file to final filename
        temporary_path.replace(final_path)

    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise

    # 8. Delete temporary chunks after success
    shutil.rmtree(chunk_dir)

    return {
        "message": "File assembled successfully",
        "patient_id": patient_id,
        "filename": final_name,
        "saved_path": str(final_path),
        "size_bytes": total_size,
        "total_chunks": total_chunks,
    }


@router.post("/{patient_id}/uploads/chunks/{upload_id}/{chunk_index}")
async def upload_chunk(
    patient_id: int,
    upload_id: UUID,
    chunk_index: int,
    total_chunks: int = Query(..., ge=1, le=MAX_CHUNKS),
    file: UploadFile = File(...),  # noqa
    db: Session = Depends(get_db),  # noqa
):
    # Check patient
    patient = crud.get_patient(db, patient_id)

    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    # Validate chunk number
    if chunk_index < 0 or chunk_index >= total_chunks:
        raise HTTPException(status_code=400, detail="Invalid chunk index")

    # Read only one chunk
    content = await file.read(CHUNK_SIZE + 1)

    if len(content) > CHUNK_SIZE:
        raise HTTPException(status_code=400, detail="Chunk cannot exceed 5 MB")

    if not content:
        raise HTTPException(status_code=400, detail="Empty chunk is not allowed")

    # Create temporary directory
    chunk_dir = UPLOAD_DIR / "chunks" / str(patient_id) / str(upload_id)

    chunk_dir.mkdir(parents=True, exist_ok=True)

    # Save chunk using its index
    chunk_path = chunk_dir / f"chunk_{chunk_index:05d}.part"

    chunk_path.write_bytes(content)

    return {
        "message": "Chunk uploaded successfully",
        "patient_id": patient_id,
        "upload_id": str(upload_id),
        "chunk_index": chunk_index,
        "total_chunks": total_chunks,
        "chunk_size": len(content),
    }


@router.get(
    "/{patient_id}/documents/", response_model=List[schemas.DocumentResponse]  # noqa
)
def get_patient_documents(patient_id: int, db: Session = Depends(get_db)):  # noqa
    # Check whether patient exists
    patient = crud.get_patient(db, patient_id)

    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    # Get all documents belonging to this patient
    documents = (
        db.query(models.Document).filter(models.Document.patient_id == patient_id).all()
    )

    return documents


@router.get("/{patient_id}/allergies/")
def get_patient_allergies(patient_id: int, db: Session = Depends(get_db)):  # noqa
    patient = db.query(models.Patient).filter(models.Patient.id == patient_id).first()

    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    return patient.allergies


@router.get("/{patient_id}/summary")
def get_patient_summary(patient_id: int, db: Session = Depends(get_db)):  # noqa
    patient = crud.get_patient(db, patient_id=patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="patient not found")

    record_count = (
        db.query(func.count(models.MedicalRecord))
        .filter(models.MedicalRecord.patient_id == patient_id)
        .scalar()
    )

    return {
        "id": patient.id,
        "full_name": patient.full_name,
        "age": patient.age,
        "record_count": record_count,
    }


# Soft delete is safer than hard delete — data can be recovered
@router.delete("/{patient_id}/soft", response_model=schemas.PatientResponse)
def soft_delete_patient(patient_id: int, db: Session = Depends(get_db)):  # noqa
    """Deactivate a patient without deleting their data"""
    patient = crud.get_patient(db, patient_id=patient_id)

    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")

    patient.is_active = False  # type: ignore
    db.commit()
    db.refresh(patient)
    return patient


@router.post("/{patient_id}/restore", response_model=schemas.PatientResponse)
def restore_patient(patient_id: int, db: Session = Depends(get_db)):  # noqa
    """Restore a soft-deleted (deactivated) patient"""
    # Query including inactive patients
    patient = (
        db.query(models.Patient).filter(models.Patient.id == patient_id).first()
    )  # This finds even inactive patients

    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")

    if patient.is_active:  # type: ignore
        raise HTTPException(status_code=400, detail="Patient is already active")

    patient.is_active = True  # type: ignore
    db.commit()
    db.refresh(patient)
    return patient


@router.get("/{patient_id}/timeline/")
def get_patient_timeline(patient_id: int, db: Session = Depends(get_db)):  # noqa
    """Get patient records sorted by visit date (newest first)"""
    patient = crud.get_patient(db, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    records = (
        db.query(models.MedicalRecord)
        .filter(models.MedicalRecord.patient_id == patient_id)
        .order_by(models.MedicalRecord.visit_date.desc())  # Newest first
        .all()
    )

    return {
        "patient": patient.full_name,
        "total_visits": len(records),
        "timeline": [
            {
                "visit_number": i + 1,
                "date": str(r.visit_date),
                "diagnosis": r.diagnosis,
                "prescription": r.prescription,
            }
            for i, r in enumerate(records)
        ],
    }


@router.post("/{patient_id}/transfer/")
def transfer_records(
    patient_id: int, target_patient_id: int, db: Session = Depends(get_db)  # noqa
):
    """Transfer all medical records from one patient to another"""
    # Verify both patients exist
    source = crud.get_patient(db, patient_id)
    if not source:
        raise HTTPException(status_code=404, detail="Source patient not found")

    target = crud.get_patient(db, target_patient_id)
    if not target:
        raise HTTPException(status_code=404, detail="Target patient not found")

    if patient_id == target_patient_id:
        raise HTTPException(
            status_code=400, detail="Source and target cannot be the same patient"
        )

    # Update all records belonging to source patient
    updated_count = (
        db.query(models.MedicalRecord)
        .filter(models.MedicalRecord.patient_id == patient_id)
        .update({"patient_id": target_patient_id})
    )

    db.commit()

    return {
        "message": f"Transferred {updated_count} records",
        "from_patient": source.full_name,
        "to_patient": target.full_name,
    }


@router.get("/{patient_id}/full", response_model=schemas.PatientDetailResponse)
def read_patient_full(patient_id: int, db: Session = Depends(get_db)):  # noqa
    """Get patient with all related records and appointments"""
    patient = crud.get_patient_full(db, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient


@router.post("/{patient_id}/allergies/{allergy_id}/", status_code=201)
def add_allergy_to_patient(
    patient_id: int, allergy_id: int, db: Session = Depends(get_db)  # noqa
):
    # Find patient
    patient = db.query(models.Patient).filter(models.Patient.id == patient_id).first()

    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    # Find allergy
    allergy = db.query(models.Allergy).filter(models.Allergy.id == allergy_id).first()

    if not allergy:
        raise HTTPException(status_code=404, detail="Allergy not found")

    # Prevent duplicate assignment
    if allergy in patient.allergies:
        raise HTTPException(
            status_code=409, detail="This allergy is already assigned to the patient"
        )

    # Connect allergy with patient
    patient.allergies.append(allergy)

    db.commit()

    return {
        "message": "Allergy successfully added to patient",
        "patient_id": patient.id,
        "allergy_id": allergy.id,
        "allergy_name": allergy.name,
    }
