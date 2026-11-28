# schemas.py — Pydantic models for request/response validation
# These are DIFFERENT from SQLAlchemy models
# SQLAlchemy models = database structure
# Pydantic schemas = what data comes IN and goes OUT of API

from pydantic import BaseModel, EmailStr, Field, field_validator  #noqa
from enum import Enum
from typing import Optional, List, Literal  # noqa
from datetime import datetime
from auth.password_policy import MEDIASSIST_PASSWORD_POLICY, validate_against_policy
# --- PATIENT SCHEMAS ---


# PatientBase has fields shared by all patient schemas
class PatientBase(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=100)
    age: int = Field(..., ge=0, le=150)  # ge=0 means age >= 0
    email: Optional[EmailStr] = None  # noqa
    phone: Optional[str] = None  # noqa
    blood_type: Optional[str] = None  # noqa


# PatientCreate is for POST /patients — what the user sends
# Inherits all fields from PatientBase
class PatientCreate(PatientBase):
    pass  # No extra fields needed for creation


# PatientUpdate is for PUT /patients/{id} — all fields optional for partial updates
class PatientUpdate(BaseModel):
    full_name: Optional[str] = None  # noqa
    age: Optional[int] = None  # noqa
    email: Optional[EmailStr] = None  # noqa
    phone: Optional[str] = None  # noqa
    blood_type: Optional[str] = None  # noqa
    is_active: Optional[bool] = None  # noqa


class PatientPatch(BaseModel):
    """For PATCH requests — every field is optional"""

    full_name: Optional[str] = None  # noqa
    age: Optional[int] = None  # noqa
    email: Optional[EmailStr] = None  # noqa
    phone: Optional[str] = None  # noqa
    blood_type: Optional[str] = None  # noqa
    is_active: Optional[bool] = None  # noqa


# PatientResponse is what we SEND BACK to the user
# Includes fields that the database adds (id, created_at, is_active)
class PatientResponse(PatientBase):
    id: int
    is_active: bool
    created_at: datetime
    medical_records: List["MedicalRecordResponse"] = []  # noqa

    # orm_mode (Pydantic v1) or from_attributes (Pydantic v2) allows reading
    # from SQLAlchemy objects, not just dictionaries
    model_config = {"from_attributes": True}


class BulkPatientCreate(BaseModel):
    patients: List[PatientCreate]  # noqa


class BulkPatientCreateResponse(BaseModel):
    created: List[PatientResponse]  # noqa
    errors: List[str]  # noqa
    total_created: int
    total_failed: int


class BulkDeleteRequest(BaseModel):
    patient_ids: List[int]  # Noqa


# --- MEDICAL RECORD SCHEMAS ---


class MedicalRecordBase(BaseModel):
    diagnosis: str = Field(..., min_length=3)
    prescription: Optional[str] = None  # noqa
    notes: Optional[str] = None  # noqa


class MedicalRecordCreate(MedicalRecordBase):
    patient_id: int  # Required when creating — which patient is this for?


class MedicalRecordResponse(BaseModel):
    id: int
    diagnosis: str
    prescription: Optional[str]  # noqa
    notes: Optional[str]  # noqa
    visit_date: datetime
    model_config = {"from_attributes": True}


# For creating an appointment
class AppointmentCreate(BaseModel):
    patient_id: int
    doctor_name: str
    appointment_date: datetime
    reason: Optional[str] = None  # noqa
    status: Literal["scheduled", "completed", "cancelled"] = "scheduled"


# For updating an appointment
class AppointmentUpdate(BaseModel):
    doctor_name: Optional[str] = None  # noqa
    appointment_date: Optional[datetime] = None  # noqa
    reason: Optional[str] = None  # noqa
    status: Optional[Literal["scheduled", "completed", "cancelled"]] = None  # noqa


class DoctorBrief(BaseModel):
    """A brief doctor info — used inside other schemas"""

    id: int
    full_name: str
    specialization: str
    model_config = {"from_attributes": True}


# For returning appointment data
class AppointmentResponse(BaseModel):
    id: int
    appointment_date: datetime
    reason: Optional[str]  # noqa
    status: str
    # Nested doctor info — shows doctor details inside the appointment
    doctor: DoctorBrief
    model_config = {"from_attributes": True}


class PaginationMeta(BaseModel):
    total: int  # Total records in database
    page: int  # Current page number
    page_size: int  # Records per page
    total_pages: int  # Total number of pages
    has_next: bool  # Is there a next page?
    has_prev: bool  # Is there a previous page?


class PaginatedPatients(BaseModel):
    data: List[PatientResponse]  # noqa
    meta: PaginationMeta


class PatientSortField(str, Enum):
    name = "full_name"  # type: ignore
    created = "created_at"


class SortOrder(str, Enum):
    asc = "asc"
    desc = "desc"


class RecordUpdate(BaseModel):
    diagnosis: Optional[str] = None  # noqa
    prescription: Optional[str] = None  # noqa


class PatientDetailResponse(BaseModel):
    """Full patient details including all related data"""

    id: int
    full_name: str
    age: int
    email: Optional[str]  # noqa
    blood_type: Optional[str]  # noqa
    is_active: bool
    created_at: datetime

    # Lists of related objects — nested!
    medical_records: List[MedicalRecordResponse] = Field(default_factory=list)  # noqa
    appointments: List[AppointmentResponse] = Field(default_factory=list)  # noqa

    model_config = {"from_attributes": True}


class DocumentResponse(BaseModel):
    id: int
    patient_id: int
    filename: str
    file_size: int
    file_type: str
    upload_date: datetime

    model_config = {"from_attributes": True}
    
    
    
    
# schemas.py — User-related Pydantic schemas


class UserRole(str, Enum):
    ADMIN = "admin"
    DOCTOR = "doctor"
    NURSE = "nurse"
    PATIENT = "patient"



class UserCreate(BaseModel):
    username: str
    email: EmailStr
    password: str
    role: UserRole = UserRole.DOCTOR

    
@field_validator("password")
@classmethod
def password_must_follow_policy(cls, v):
    violations = validate_against_policy(
        v,
        MEDIASSIST_PASSWORD_POLICY
    )

    if violations:
        raise ValueError(
            f"Password policy violations: {', '.join(violations)}"
        )

    return v

class UserResponse(BaseModel):
    """What we return — NEVER include the password!"""
    id: int
    username: str
    email: str
    role: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class LoginRequest(BaseModel):
    """For POST /auth/login"""
    username: str
    password: str


class TokenResponse(BaseModel):
    """What we return after successful login"""
    access_token: str       # The JWT token
    token_type: str = "bearer"  # Always "bearer" (standard name)
    expires_in: int         # How many seconds until token expires
    user: UserResponse      # Include user info for convenience


class ChatMessage(BaseModel):
    role: str       # "user" or "assistant"
    content: str

class ChatRequest(BaseModel):
    messages: List[ChatMessage]         #noqa
    patient_id: int = None  # Optional patient context #type:ignore