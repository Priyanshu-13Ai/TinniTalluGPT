"""Application and job analysis generation service powered by LangChain ChatPromptTemplate + ChatGroq."""

from __future__ import annotations
import logging
from langchain_core.prompts import ChatPromptTemplate

from app.services.llm_service import get_llm_service
from app.prompts.templates import APPLICATION_PROMPT_TEMPLATE, JOB_ANALYSIS_PROMPT_TEMPLATE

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

SKILLS_MATCH_PROMPT_TEMPLATE = ChatPromptTemplate.from_template(
    "Based on:\n"
    "Resume: {resume_snippet}\n"
    "Job Description: {jd_snippet}\n\n"
    "List:\n"
    "1. Skills from resume that match the JD (comma-separated)\n"
    "2. Skills in JD NOT found in resume (comma-separated)\n\n"
    "Format:\n"
    "MATCHING: skill1, skill2\n"
    "MISSING: skill3, skill4"
)


async def generate_application(
    action: str,
    resume_text: str,
    job_description: str,
    additional_info: str | None,
    specific_question: str | None,
) -> dict:
    """Generate application content grounded strictly in resume using LangChain templates."""
    if action not in VALID_ACTIONS:
        raise ValueError(f"Invalid action: {action}")

    llm = get_llm_service()
    task = TASK_DESCRIPTIONS.get(action, action)
    if specific_question:
        task += f"\n\nSpecific question to answer: {specific_question}"

    prompt_value = await APPLICATION_PROMPT_TEMPLATE.ainvoke({
        "resume_text": resume_text,
        "job_description": job_description,
        "additional_info": f"\n## Additional Information\n{additional_info}" if additional_info else "",
        "task": task,
    })

    response = await llm.complete(
        messages=prompt_value.to_messages(),
        temperature=0.3,
    )

    skills_prompt_value = await SKILLS_MATCH_PROMPT_TEMPLATE.ainvoke({
        "resume_snippet": resume_text[:3000],
        "jd_snippet": job_description[:3000],
    })

    skills_response = await llm.complete(
        messages=skills_prompt_value.to_messages(),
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
        warning = (
            "Note: The following skills from the job description were not found in the provided resume: "
            f"{', '.join(missing_skills[:5])}."
        )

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

    if resume_text:
        resume_section = (
            f"\n## Candidate Resume\n{resume_text[:4000]}\n\n"
            "Use this resume to populate candidate_matches and missing_skills."
        )
    else:
        resume_section = "\nNo resume was provided. Leave candidate_matches and missing_skills as empty arrays."

    prompt_value = await JOB_ANALYSIS_PROMPT_TEMPLATE.ainvoke({
        "job_description": job_description[:6000],
        "resume_section": resume_section,
    })

    result = await llm.complete_json(
        messages=prompt_value.to_messages(),
        max_tokens=2048,
    )

    required_fields = [
        "role", "required_skills", "preferred_skills", "responsibilities",
        "experience_requirements", "education_requirements",
        "candidate_matches", "missing_skills", "suggested_preparation", "confidence",
    ]
    for field in required_fields:
        if field not in result:
            result[field] = [] if field.endswith("s") or field == "candidate_matches" else ""

    if not resume_text:
        result["candidate_matches"] = []
        result["missing_skills"] = []

    return result
