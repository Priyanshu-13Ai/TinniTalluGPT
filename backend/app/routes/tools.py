"""Email, application, and job analysis route handlers."""

from __future__ import annotations
import logging

from fastapi import APIRouter, Depends, HTTPException
from app.models.tables import User
from app.schemas.schemas import (
    EmailRequest, EmailResponse,
    ApplicationRequest, ApplicationResponse,
    JobAnalysisRequest, JobAnalysisResponse,
)
from app.services.auth_service import get_current_user
from app.services.email_service import process_email
from app.services.application_service import generate_application, analyze_job

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["tools"])


@router.post("/email/draft", response_model=EmailResponse)
async def email_draft(request: EmailRequest, _user: User = Depends(get_current_user)):
    """Process an email request (draft, rewrite, etc.)."""
    try:
        result = await process_email(
            action=request.action,
            input_text=request.input_text,
            context=request.context,
            tone=request.tone,
        )
        return EmailResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error("Email processing error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to process email request.")


@router.post("/application/generate", response_model=ApplicationResponse)
async def application_generate(request: ApplicationRequest, _user: User = Depends(get_current_user)):
    """Generate application content grounded in provided resume."""
    try:
        result = await generate_application(
            action=request.action,
            resume_text=request.resume_text,
            job_description=request.job_description,
            additional_info=request.additional_info,
            specific_question=request.specific_question,
        )
        return ApplicationResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error("Application generation error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to generate application content.")


@router.post("/job/analyze", response_model=JobAnalysisResponse)
async def job_analyze(request: JobAnalysisRequest, _user: User = Depends(get_current_user)):
    """Analyze a job description and optionally match it to a resume."""
    try:
        result = await analyze_job(
            job_description=request.job_description,
            resume_text=request.resume_text,
        )
        return JobAnalysisResponse(**result)
    except Exception as e:
        logger.error("Job analysis error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to analyze job description.")
