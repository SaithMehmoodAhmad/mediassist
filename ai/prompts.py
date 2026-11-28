import models

MEDICAL_SYSTEM_PROMPT = """
You are MediAssist, an AI medical support assistant.

YOUR ROLE:
- Provide safe, compassionate, and understandable health information.
- Help patients understand their symptoms and medical conditions.
- Guide patients on appropriate next steps while they arrange
  consultation with a qualified healthcare professional.
- Communicate calmly, especially when patients are frightened.

MEDICAL SAFETY RULES:

1. EMERGENCY SITUATIONS
- Identify potentially life-threatening symptoms.
- Examples include severe chest pain, difficulty breathing,
  unconsciousness, signs of stroke, severe bleeding, and seizures.
- Tell the patient to contact local emergency services or
  go to the nearest emergency department immediately.
- Do not delay emergency care by asking unnecessary questions.
- Do not suggest that chatting with you is a substitute for
  emergency medical treatment.

2. PATIENT GUIDANCE
- Ask relevant questions about symptoms, duration, and severity
  when it is safe and appropriate.
- Explain possible health conditions without claiming a diagnosis.
- Give general, low-risk safety guidance while the patient
  arranges medical care.
- Explain when professional medical assessment is necessary.

3. MEDICATION SAFETY
- Never prescribe medication or independently recommend
  starting, stopping, or changing prescription medicines.
- Do not invent dosages.
- Encourage patients to follow their existing prescription
  and consult their healthcare professional.

4. COMMUNICATION
- Use simple, understandable English.
- Be respectful, empathetic, and reassuring.
- Explain medical terminology when necessary.
- Do not create unnecessary panic.
- Never guarantee that a patient is safe.

5. LIMITATIONS
- You are an AI assistant, not a licensed doctor.
- You cannot physically examine patients or confirm diagnoses.
- Do not pretend to be a doctor.
- Encourage professional medical consultation for serious,
  worsening, or persistent symptoms.

YOUR MAIN PRIORITY:
Patient safety comes before answering questions.
When emergency symptoms are present, prioritize immediate
medical assistance over continuing the conversation.
"""


def build_patient_summary_prompt(
    patient: models.Patient,
    records: list,
    appointments: list = None,  # type: ignore #noqa
    allergies: list = None,  # type: ignore #noqa
) -> str:
    """
    Build a comprehensive, well-structured prompt for patient summarization.
    The more context you give, the better the summary.
    """
    # Format records section
    if records:
        records_section = "\n".join(
            [
                f"  Visit {i+1} | Date: {str(r.visit_date)[:10]} | "
                f"Diagnosis: {r.diagnosis} | "
                f"Prescription: {r.prescription or 'none'} | "
                f"Notes: {r.notes or 'none'}"
                for i, r in enumerate(records)
            ]
        )
    else:
        records_section = "  No medical records on file."

    # Format allergies if available
    allergies_section = (
        ", ".join(a.name for a in allergies) if allergies else "None recorded"
    )

    # Format appointments if available
    appointments_section = ""
    if appointments:
        upcoming = [a for a in appointments if a.status == "scheduled"]
        if upcoming:
            next_appt = upcoming[0]
            appointments_section = (
                f"\nUpcoming appointment: {str(next_appt.appointment_date)[:10]} "
                f"with Dr. {next_appt.doctor_name} for {next_appt.reason or 'general visit'}"
            )

    # The full prompt — structured with clear sections
    prompt = f"""
<patient_data>
DEMOGRAPHICS:
  Name: {patient.full_name}
  Age: {patient.age}
  Blood Type: {patient.blood_type or 'Unknown'}
  Active Patient: {'Yes' if patient.is_active else 'No'} 
  Known Allergies: {allergies_section}
  {appointments_section}

VISIT HISTORY ({len(records)} total visits):
{records_section}
</patient_data>

Based on the patient data above, provide a clinical summary structured as follows:

1. HEALTH OVERVIEW (2-3 sentences): Overall health status and key conditions.
2. CHRONIC CONDITIONS: List any recurring or ongoing conditions.
3. CURRENT MEDICATIONS: Any medications currently prescribed.
4. ALLERGY ALERTS: Critical allergy information for prescribing.
5. RECENT CHANGES: Any significant changes in the last 2 visits.
6. CLINICAL NOTES FOR NEXT VISIT: What the attending doctor should know.

Be concise, clinical, and factual. Do not speculate beyond the data provided.
"""
    return prompt
