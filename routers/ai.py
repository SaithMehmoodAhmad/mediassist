import json  # noqa
from datetime import datetime, timezone
from typing import List, Optional  # noqa

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session
from google.genai import types

from database import get_db
from auth.dependencies import require_medical_staff
import models
from models import User  # noqa
import crud
import schemas
from ai.client import ask_gemini_async, client
from ai.cache import get_cached_summary, cache_summary
from ai.prompts import build_patient_summary_prompt
from models import AIGeneratedSummary

router = APIRouter(prefix="/ai", tags=["AI Features"])



@router.get("/patients/{patient_id}/clinical-stream/")
async def clinical_stream(
    patient_id: int,
    summary_type: Literal["history", "risk", "discharge"] = "history",
    current_user=Depends(require_medical_staff),
    db: Session = Depends(get_db),
):
    # 1. Check AI quota if you have implemented this function.
    # check_ai_quota(current_user.id)

    # 2. Get patient
    patient = crud.get_patient(db, patient_id)

    if not patient:
        raise HTTPException(
            status_code=404,
            detail="Patient not found",
        )

    # 3. Get patient records
    records = crud.get_patient_records(db, patient_id)

    # 4. Build prompt based on summary type
    if summary_type == "history":
        prompt = build_patient_summary_prompt(
            patient=patient,
            records=records,
        )

    elif summary_type == "risk":
        diagnoses = [
            record.diagnosis
            for record in records
            if getattr(record, "diagnosis", None)
        ]

        prompt = f"""
        Review the following patient information and identify
        potential clinical risks.

        Patient: {patient.full_name}
        Diagnoses: {", ".join(diagnoses)}

        Identify possible risks based only on the information provided.
        Recommend clinician review.
        Do not invent medical information.
        """

    else:  # discharge
        diagnoses = [
            record.diagnosis
            for record in records
            if getattr(record, "diagnosis", None)
        ]

        prompt = f"""
        Create a draft discharge summary using the available
        patient information.

        Patient: {patient.full_name}
        Diagnoses: {", ".join(diagnoses)}

        Include:
        - Patient overview
        - Diagnoses
        - Hospital course, if available
        - Discharge considerations
        - Follow-up recommendations

        Do not invent missing information.
        Mark unavailable information as not provided.
        """

    # 5. Gemini system instruction
    system_instruction = """
    You are a clinical documentation assistant.

    Use only the patient information provided.
    Do not invent diagnoses, medications, or clinical findings.
    Clearly identify missing information.
    Your output is a draft for review by a qualified clinician.
    """

    # 6. Stream Gemini response as SSE
    async def generate_sse():
        try:
            # Send metadata first
            metadata = {
                "patient_name": patient.full_name,
                "total_records": len(records),
                "summary_type": summary_type,
            }

            yield (
                "event: metadata\n"
                f"data: {json.dumps(metadata, ensure_ascii=False)}\n\n"
            )

            config = types.GenerateContentConfig(
                max_output_tokens=1000,
                system_instruction=system_instruction,
            )

            # Gemini asynchronous streaming
            stream = await client.aio.models.generate_content_stream(
                model="gemini-3.8-flash",
                contents=prompt,
                config=config,
            )

            async for chunk in stream:
                if chunk.text:
                    event_data = json.dumps(
                        {"token": chunk.text},
                        ensure_ascii=False,
                    )

                    yield (
                        "event: message\n"
                        f"data: {event_data}\n\n"
                    )

            # Tell frontend generation finished
            yield "event: done\ndata: {}\n\n"

        except Exception:
            logger.exception("Gemini clinical stream failed")

            error_data = json.dumps(
                {"message": "AI service temporarily unavailable"}
            )

            yield (
                "event: error\n"
                f"data: {error_data}\n\n"
            )

    # 7. Return SSE response
    return StreamingResponse(
        generate_sse(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )



@router.post("/patients/{patient_id}/discharge-summary/")
async def generate_discharge_summary(
    patient_id: int,
    admission_date: str,
    primary_diagnosis: str,
    procedures_performed: str = "",
    follow_up_instructions: str = "",
    current_user=Depends(require_medical_staff),
    db: Session = Depends(get_db),
):
    """
    Generate a draft discharge summary for a patient.
    Requires physician review and signature before use.
    """

    # 1. Validate admission date
    try:
        datetime.strptime(admission_date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Admission date must be in YYYY-MM-DD format",
        )

    # 2. Get patient from database
    patient = crud.get_patient(db, patient_id)

    if not patient:
        raise HTTPException(
            status_code=404,
            detail="Patient not found",
        )

    # 3. Get patient's medical records
    records = crud.get_patient_records(db, patient_id)

    # 4. Filter records from admission date onward
    relevant_records = [
        record for record in records if str(record.visit_date)[:10] >= admission_date
    ]

    # 5. Prepare medical records for the AI prompt
    records_text = (
        "\n".join(
            f"- {record.diagnosis}: "
            f"{record.prescription or 'No prescription documented'}"
            for record in relevant_records
        )
        or "No records found for this admission period."
    )

    # 6. Build prompt for Gemini
    discharge_date = str(datetime.now(timezone.utc).date())

    prompt = f"""
Generate a professional hospital discharge summary draft.

PATIENT INFORMATION:
Patient: {patient.full_name}
Age: {patient.age}
Admission Date: {admission_date}
Discharge Date: {discharge_date}

PRIMARY DIAGNOSIS:
{primary_diagnosis}

PROCEDURES PERFORMED:
{procedures_performed or "None documented"}

FOLLOW-UP INSTRUCTIONS:
{follow_up_instructions or "None specified"}

MEDICAL RECORDS DURING ADMISSION:
{records_text}

Write the discharge summary using these sections:

1. Reason for Admission
2. Hospital Course Summary
3. Procedures Performed
4. Medications at Discharge
5. Discharge Condition
6. Follow-Up Instructions
7. Return Precautions

IMPORTANT:
- Use only information provided above.
- Do not invent medications, treatments, procedures, or patient conditions.
- If information is missing, write "Not documented".
- Do not create new medication doses or medical instructions.
- Clearly mark this document as a draft requiring physician review.
"""

    # 7. Generate draft using Gemini
    try:
        draft_summary = await ask_gemini_async(
            prompt,
            max_tokens=1200,
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Gemini AI service unavailable",
        )

    # 8. Return draft to the doctor
    return {
        "patient_id": patient_id,
        "patient_name": patient.full_name,
        "discharge_summary_draft": draft_summary,
        "generated_by": current_user.username,
        "status": "DRAFT - REQUIRES PHYSICIAN REVIEW AND SIGNATURE",
        "warning": (
            "This AI-generated draft must be reviewed, edited, "
            "and signed by a licensed physician before being "
            "issued to the patient."
        ),
    }


class HealthRiskAssessment(BaseModel):
    overall_risk_level: str
    risk_score: int
    top_concerns: List[str]
    recommended_follow_up: str
    lifestyle_recommendations: List[str]
    urgent_flags: Optional[List[str]] = None


# AI generates a draft, doctor reviews and approves it


@router.post("/summaries/{summary_id}/review/")
def review_summary(
    summary_id: int,
    approved: bool,
    reviewer_notes: str = None,
    current_user=Depends(require_medical_staff),
    db: Session = Depends(get_db),
):
    """Doctor reviews and approves/rejects an AI-generated summary"""
    summary = (
        db.query(AIGeneratedSummary).filter(AIGeneratedSummary.id == summary_id).first()
    )

    if not summary:
        raise HTTPException(status_code=404, detail="Summary not found")

    if summary.is_reviewed:
        raise HTTPException(status_code=400, detail="Summary already reviewed")

    summary.is_reviewed = True
    summary.reviewer_id = current_user.id

    if reviewer_notes:
        # Append reviewer notes to the content
        summary.content += (
            f"\n\n--- REVIEWER NOTES ({current_user.username}) ---\n{reviewer_notes}"
        )

    db.commit()

    action = "approved" if approved else "rejected"
    return {"message": f"Summary {action} by {current_user.username}"}


@router.get("/patients/{patient_id}/risk-assessment/")
async def get_risk_assessment(
    patient_id: int,
    current_user=Depends(require_medical_staff),
    db: Session = Depends(get_db),
):
    patient = crud.get_patient(db, patient_id)

    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    records = crud.get_patient_records(db, patient_id)

    history = "\n".join(
        [f"- {r.diagnosis} ({str(r.visit_date)[:10]})" for r in records]
    )

    prompt = f"""
Analyze this patient's medical history and provide a structured
risk assessment for a doctor to review.

Patient: {patient.full_name}
Age: {patient.age}
Blood Type: {patient.blood_type or 'Unknown'}

Medical History:
{history or "No records on file"}

Return ONLY valid JSON. Do not include markdown or explanations.

Use this exact structure:
{{
    "overall_risk_level": "low",
    "risk_score": 1,
    "top_concerns": ["concern 1", "concern 2", "concern 3"],
    "recommended_follow_up": "description",
    "lifestyle_recommendations": ["recommendation 1"],
    "urgent_flags": null
}}

Use only information supported by the supplied records.
Do not invent diagnoses, medication instructions, or urgent conditions.
If there is insufficient information, clearly state that in the concerns.
"""

    try:
        raw_response = await ask_gemini_async(prompt, max_tokens=600)

        assessment_data = json.loads(raw_response)

        assessment = HealthRiskAssessment(**assessment_data)

    except json.JSONDecodeError:
        raise HTTPException(
            status_code=500, detail="Gemini returned invalid JSON. Please try again."
        )

    except ValidationError:
        raise HTTPException(
            status_code=500,
            detail="Gemini returned data that does not match the required structure.",
        )

    except Exception:
        raise HTTPException(
            status_code=503, detail="Gemini service temporarily unavailable."
        )

    return {
        "patient_id": patient_id,
        "patient_name": patient.full_name,
        "assessment": assessment.model_dump(),
        "disclaimer": "AI-generated assessment. Requires doctor review.",
    }


@router.post("/records/{record_id}/prescription-instructions/")
async def generate_prescription_instructions(
    record_id: int,
    language: str = "english",
    current_user=Depends(require_medical_staff),
    db: Session = Depends(get_db),
):
    """
    Generate patient-friendly instructions for a prescription.
    Translates medical language into simple terms the patient can understand.
    """
    # Load the medical record
    record = (
        db.query(models.MedicalRecord)
        .filter(models.MedicalRecord.id == record_id)
        .first()
    )

    if not record:
        raise HTTPException(status_code=404, detail="Medical record not found")

    if not record.prescription:
        raise HTTPException(
            status_code=400,
            detail="This record has no prescription to generate instructions for",
        )

    # Load the patient for context
    patient = crud.get_patient(db, record.patient_id)

    prompt = f"""
A doctor has written the following prescription for a patient:

Patient: {patient.full_name}, Age: {patient.age}
Diagnosis: {record.diagnosis}
Prescription: {record.prescription}
Additional notes: {record.notes or 'None'}

Please write clear, simple instructions for the patient in {language}.
Include:
1. What each medication is for (in simple terms, not medical jargon)
2. How and when to take it
3. Common side effects to watch for
4. When to call the doctor immediately
5. Any lifestyle advice relevant to the diagnosis

Write as if speaking directly to the patient. Use simple language, short sentences.
"""

    try:
        instructions = await ask_gemini_async(prompt, max_tokens=800)
    except Exception as e:
        raise HTTPException(status_code=503, detail="AI service unavailable")

    return {
        "record_id": record_id,
        "prescription": record.prescription,
        "patient_instructions": instructions,
        "language": language,
        "generated_at": str(__import__("datetime").datetime.now(timezone.utc)),
    }


@router.post("/chat/")
async def medical_chat(
    chat: schemas.ChatRequest,
    current_user=Depends(require_medical_staff),
    db: Session = Depends(get_db),
):
    """
    Multi-turn medical chat assistant.
    Send the full conversation history every time.
    """

    system = (
        "You are a medical assistant AI for MediAssist hospital system. "
        "You answer questions about medical conditions, medications, and procedures. "
        "You never make final diagnoses. "
        "You are helpful, accurate, and appropriately cautious."
    )

    # Add patient context if patient_id is provided
    if chat.patient_id:
        patient = crud.get_patient(db, chat.patient_id)

        if patient:
            records = crud.get_patient_records(db, chat.patient_id)

            records_summary = "; ".join([r.diagnosis for r in records[-3:]])

            system += (
                f"\n\nCurrent patient context: {patient.full_name}, "
                f"Age {patient.age}, "
                f"Blood type {patient.blood_type or 'unknown'}. "
                f"Recent diagnoses: {records_summary or 'none on file'}."
            )

    # Convert chat messages into Gemini format
    contents = [
        {
            "role": "user" if msg.role == "user" else "model",
            "parts": [{"text": msg.content}],
        }
        for msg in chat.messages
    ]

    # Configure Gemini
    config = types.GenerateContentConfig(
        max_output_tokens=1000, system_instruction=system
    )

    try:
        response = client.models.generate_content(
            model="gemini-3.1-flash-lite", contents=contents, config=config
        )

        reply = response.text or ""

    except Exception:
        raise HTTPException(status_code=503, detail="AI service unavailable")

    return {
        "reply": reply,
        "usage": {
            "input_tokens": (
                response.usage_metadata.prompt_token_count
                if response.usage_metadata
                else 0
            ),
            "output_tokens": (
                response.usage_metadata.candidates_token_count
                if response.usage_metadata
                else 0
            ),
        },
    }
