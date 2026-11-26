"""Application and job analysis generation service."""

from __future__ import annotations
import logging
import json
from app.services.llm_service import get_llm_service
from app.prompts.templates import APPLICATION_PROMPT, JOB_ANALYSIS_PROMPT

logger = logging.getLogger(__name__)

VALID_ACTIONS = {
    "cover_letter", "introduction", "professional_summary",
    "why_hire", "why_join", "skills_match", "application_answers", "recruiter_message",
}

TASK_DESCRIPTIONS = {
    "cover_letter": "Write a compelling cover letter for this role",
    "introduction": "Write a short professional introduction (2-3 sentences) for this role",
    "professional_summary": "Write a professional summary section for the resume",
    "why_hire": "Write a response to 'Why should we hire you?' based strictly on the resume",
    "why_join": "Write a response to 'Why do you want to join us?' based on the job description",
    "skills_match": "Analyze skill alignment between the resume and job description",
    "application_answers": "Answer all application questions using ONLY the information in the resume",
    "recruiter_message": "Write a professional LinkedIn/email message to the recruiter",
}


async def generate_application(
    action: str,
    resume_text: str,
    job_description: str,
    additional_info: str | None,
    specific_question: str | None,
) -> dict:
    """Generate application content grounded strictly in resume."""
    if action not in VALID_ACTIONS:
        raise ValueError(f"Invalid action: {action}")

    llm = get_llm_service()
    task = TASK_DESCRIPTIONS.get(action, action)
    if specific_question:
        task += f"\n\nSpecific question to answer: {specific_question}"

    prompt = APPLICATION_PROMPT.format(
        resume_text=resume_text,
        job_description=job_description,
        additional_info=f"\n## Additional Information\n{additional_info}" if additional_info else "",
        task=task,
    )

    response = await llm.complete(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
    )

    # Extract skills information with a quick follow-up
    skills_prompt = f"""Based on:
Resume: {resume_text[:3000]}
Job Description: {job_description[:3000]}

List:
1. Skills from resume that match the JD (comma-separated)
2. Skills in JD NOT found in resume (comma-separated)

Format:
MATCHING: skill1, skill2
MISSING: skill3, skill4"""

    skills_response = await llm.complete(
        messages=[{"role": "user", "content": skills_prompt}],
        temperature=0.0,
        max_tokens=500,
    )

    matching_skills = []
    missing_skills = []
    for line in skills_response.split("\n"):
        if line.startswith("MATCHING:"):
            raw = line.replace("MATCHING:", "").strip()
            matching_skills = [s.strip() for s in raw.split(",") if s.strip() and s.strip() != "None"]
        elif line.startswith("MISSING:"):
            raw = line.replace("MISSING:", "").strip()
            missing_skills = [s.strip() for s in raw.split(",") if s.strip() and s.strip() != "None"]

    warning = None
    if missing_skills:
        warning = f"Note: The following skills from the job description were not found in the provided resume: {', '.join(missing_skills[:5])}."

    return {
        "action": action,
        "content": response.strip(),
        "matching_skills": matching_skills,
        "missing_skills": missing_skills,
        "warning": warning,
    }


async def analyze_job(job_description: str, resume_text: str | None) -> dict:
    """Analyze a job description and optionally match against a resume."""
    llm = get_llm_service()

    resume_section = ""
    if resume_text:
        resume_section = f"\n## Candidate Resume\n{resume_text[:4000]}\n\nUse this resume to populate candidate_matches and missing_skills."
    else:
        resume_section = "\nNo resume was provided. Leave candidate_matches and missing_skills as empty arrays."

    prompt = JOB_ANALYSIS_PROMPT.format(
        job_description=job_description[:6000],
        resume_section=resume_section,
    )

    result = await llm.complete_json(
        messages=[{"role": "user", "content": prompt}],
        max_tokens=2048,
    )

    # Validate required fields
    required_fields = [
        "role", "required_skills", "preferred_skills", "responsibilities",
        "experience_requirements", "education_requirements",
        "candidate_matches", "missing_skills", "suggested_preparation", "confidence",
    ]
    for field in required_fields:
        if field not in result:
            result[field] = [] if field.endswith("s") or field == "candidate_matches" else ""

    # Safety: clear candidate-specific fields if no resume
    if not resume_text:
        result["candidate_matches"] = []
        result["missing_skills"] = []

    return result
