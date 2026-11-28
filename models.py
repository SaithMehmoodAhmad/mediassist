# models.py — These are the "blueprints" for our database tables

# Import Column types from SQLAlchemy
# Each type represents what kind of data the column holds
from sqlalchemy import (  # NOQA
    Column,
    Integer,
    String,
    Boolean,
    DateTime,
    Text,
    ForeignKey,
    Table,
    DATETIME,
)
from sqlalchemy.orm import relationship  # For connecting related tables
from sqlalchemy.sql import func  # For automatic timestamps
from database import Base  # Import our Base class
from datetime import datetime,timezone
from enum import Enum

# This is the "bridge" table connecting patients to allergies
patient_allergies = Table(
    "patient_allergies",  # Table name in database
    Base.metadata,  # Attach to our Base
    # Two foreign key columns — one pointing to each table
    Column("patient_id", Integer, ForeignKey("patients.id"), primary_key=True),
    Column("allergy_id", Integer, ForeignKey("allergies.id"), primary_key=True),
    # The combo of (patient_id, allergy_id) forms the primary key
    # This prevents duplicate entries
)

record_medications = Table(
    "record_medications",
    Base.metadata,
    Column("record_id", Integer, ForeignKey("medical_records.id"), primary_key=True),
    Column("medication_id", Integer, ForeignKey("medications.id"), primary_key=True),
)


# Patient model — represents the "patients" table in the database
# Every attribute with Column() becomes a column in the table
class Patient(Base):
    # __tablename__ tells SQLAlchemy what to name the table in the database
    __tablename__ = "patients"

    # Integer primary key — auto-increments (1, 2, 3, 4...)
    # index=True makes searching by ID faster
    id = Column(Integer, primary_key=True, index=True)

    # String columns for text data
    # index=True on name makes searching by name faster
    full_name = Column(String, index=True)
    photo_path = Column(String, nullable=True)
    # nullable=False means this field is REQUIRED — can't be empty
    age = Column(Integer, nullable=False)

    # nullable=True (default) means optional — can be empty/None
    email = Column(String, unique=True, index=True, nullable=True)
    phone = Column(String, nullable=True)

    # Blood type is optional
    blood_type = Column(String, nullable=True)

    gender = Column(String, nullable=True)

    # Boolean — True/False field
    # default=True means new patients are active by default
    is_active = Column(Boolean, default=True)

    # server_default=func.now() automatically sets created_at to current time
    # when a new patient is added
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),  # Set when created
        onupdate=func.now(),  # Automatically update when row changes
    )

    # relationship() creates a Python-level connection between Patient and MedicalRecord
    # "MedicalRecord" is the class name of the related model
    # back_populates="patient" means MedicalRecord also knows about Patient
    medical_records = relationship(
        "MedicalRecord",
        back_populates="patient",
        cascade="all, delete-orphan",  # Delete records when patient is deleted
    )

    allergies = relationship(
        "Allergy", secondary=patient_allergies, back_populates="patient"
    )

    appointments = relationship("Appointment", back_populates="patient")
    documents = relationship("Document", back_populates="patient")

    # __repr__ is what Python shows when you print a Patient object
    def __repr__(self):
        return f"<Patient(id={self.id}, name={self.full_name})>"


# MedicalRecord model — represents the "medical_records" table
class MedicalRecord(Base):
    __tablename__ = "medical_records"

    id = Column(Integer, primary_key=True, index=True)

    # ForeignKey links this column to the patients table
    # "patients.id" means: this column references the id column in patients table
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)

    # Text type for longer text (vs String which has length limit)
    diagnosis = Column(Text, nullable=False)
    prescription = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)

    # When was this record created
    visit_date = Column(DateTime(timezone=True), server_default=func.now())

    medications = relationship(
        "Medication", secondary=record_medications, back_populates="medical_records"
    )

    # This creates the reverse relationship — from record back to patient
    patient = relationship("Patient", back_populates="medical_records")

    def __repr__(self):
        return f"<MedicalRecord(id={self.id}, patient_id={self.patient_id})>"


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    doctor_id = Column(Integer, ForeignKey("doctors.id"), nullable=True)
    doctor_name = Column(String, nullable=False)
    appointment_date = Column(DateTime(timezone=True), nullable=False)
    reason = Column(Text, nullable=True)

    # Status can only be one of these three values
    # You'd validate this in Pydantic schema
    status = Column(
        String, default="scheduled"
    )  # "scheduled" | "completed" | "cancelled"

    # Relationships
    patient = relationship("Patient", back_populates="appointments")

    doctor = relationship("Doctor", back_populates="appointments")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    table_name = Column(String, nullable=False)  # Which table was changed
    record_id = Column(Integer, nullable=False)  # Which record
    action = Column(String, nullable=False)  # "CREATE", "UPDATE", "DELETE"
    changed_by = Column(String, default="system")  # Who made the change
    changed_at = Column(DateTime(timezone=True), server_default=func.now())
    old_values = Column(Text, nullable=True)  # What it was before (JSON string)
    new_values = Column(Text, nullable=True)  # What it changed to (JSON string)


class Doctor(Base):
    __tablename__ = "doctors"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String, nullable=False)
    specialization = Column(String, nullable=False)  # e.g., "Cardiology"
    email = Column(String, unique=True, nullable=False)
    phone = Column(String, nullable=True)
    license_number = Column(String, unique=True, nullable=False)
    is_active = Column(Boolean, default=True)

    # One doctor can have many appointments
    appointments = relationship("Appointment", back_populates="doctor")

    hospital_id = Column(Integer, ForeignKey("hospitals.id"), nullable=True)
    hospital = relationship("Hospital", back_populates="doctors")

    # Self-referential relationship
    supervisor_id = Column(Integer, ForeignKey("doctors.id"), nullable=True)

    supervisor = relationship(
        "Doctor",
        foreign_keys=[supervisor_id],
        back_populates="subordinates",
        remote_side=[id],
    )

    subordinates = relationship(
        "Doctor", foreign_keys=[supervisor_id], back_populates="supervisor"
    )


class Allergy(Base):
    __tablename__ = "allergies"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, nullable=False)  # "Penicillin", "Pollen", etc.
    severity = Column(String, default="moderate")  # mild/moderate/severe
    description = Column(Text, nullable=True)

    # Back-reference to patients with this allergy
    patient = relationship(
        "Patient", secondary=patient_allergies, back_populates="allergies"
    )


class Hospital(Base):
    __tablename__ = "hospitals"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    city = Column(String, nullable=False)
    phone = Column(String, nullable=True)

    # One hospital → many doctors
    doctors = relationship("Doctor", back_populates="hospital")


class Medication(Base):
    __tablename__ = "medications"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False, unique=True)
    dosage = Column(String, nullable=True)
    description = Column(Text, nullable=True)

    medical_records = relationship(
        "MedicalRecord", secondary=record_medications, back_populates="medications"
    )


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)

    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)

    filename = Column(String, nullable=False)
    file_size = Column(Integer, nullable=False)
    file_type = Column(String, nullable=False)
    upload_date = Column(DateTime, default=datetime.now(timezone.utc), nullable=False)

    # Relationship back to patient
    patient = relationship("Patient", back_populates="documents")

class UserRole(str, Enum):
    """Enum for user roles — only these values are allowed"""
    ADMIN = "admin"
    DOCTOR = "doctor"
    NURSE = "nurse"
    PATIENT = "patient"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, nullable=False, index=True)
    email = Column(String, unique=True, nullable=False, index=True)

    # We NEVER store plain passwords! Only the hash (explained in Chapter 17)
    hashed_password = Column(String, nullable=False)

    # Role determines what this user can do
    role = Column(String, default=UserRole.DOCTOR)

    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # If user is a doctor, link to their doctor profile
    doctor_id = Column(Integer, ForeignKey("doctors.id"), nullable=True)
    patient_id = Column(
    Integer,
    ForeignKey("patients.id"),
    nullable=True,
    unique=True
)
    token_version = Column(Integer, default=0, nullable=False)
    
    def __repr__(self):
        return f"<User(username={self.username}, role={self.role})>"


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    token = Column(String, unique=True, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used = Column(Boolean, default=False)


class PasswordHistory(Base):
    __tablename__ = "password_history"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    hashed_password = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    


class RefreshTokenStore(Base):
    """Store refresh tokens in database for revocation support"""
    __tablename__ = "refresh_tokens"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    token_hash = Column(String, nullable=False)  # Store hash of token, not token itself
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class TokenBlacklist(Base):
    """Revoked tokens — checked before processing any request"""
    __tablename__ = "token_blacklist"

    id = Column(Integer, primary_key=True)
    token = Column(String, nullable=False, unique=True, index=True)
    revoked_at = Column(DateTime(timezone=True), server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=False) 

class AIGeneratedSummary(Base):
    __tablename__ = "ai_summaries"

    id = Column(Integer, primary_key=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    summary_type = Column(String, nullable=False)  # "history", "risk", "discharge"
    content = Column(Text, nullable=False)          # The AI-generated text
    model_used = Column(String, nullable=False)     # Which AI model generated it
    generated_at = Column(DateTime(timezone=True), server_default=func.now())
    generated_by_user_id = Column(Integer, ForeignKey("users.id"))
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    is_reviewed = Column(Boolean, default=False)    # Doctor reviewed and approved?
    reviewer_id = Column(Integer, ForeignKey("users.id"), nullable=True)
