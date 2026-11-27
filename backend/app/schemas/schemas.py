"""Pydantic schemas for request/response validation."""

from __future__ import annotations
from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, Field


# ─── Auth ─────────────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=50)
    password: str = Field(..., min_length=1, max_length=255)


class AuthUserOut(BaseModel):
    id: str
    username: str
    name: str
    email: Optional[str] = None
    avatar_url: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class AuthResponse(BaseModel):
    user: AuthUserOut
    access_token: Optional[str] = None


# ─── Chat ─────────────────────────────────────────────────────────────────────

class ChatMessage(BaseModel):
    role: str  # user | assistant | system
    content: str


class ChatRequest(BaseModel):
    conversation_id: Optional[str] = None
    message: str = Field(..., min_length=1, max_length=32000)
    document_ids: list[str] = Field(default_factory=list)
    history: list[ChatMessage] = Field(default_factory=list)
    stream: bool = True


class SourceReference(BaseModel):
    document_id: str
    filename: str
    page_number: int
    excerpt: str


class ChatResponse(BaseModel):
    conversation_id: str
    message_id: str
    role: str = "assistant"
    content: str
    intent: Optional[str] = None
    sources: list[SourceReference] = Field(default_factory=list)


# ─── Conversations ─────────────────────────────────────────────────────────────

class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    intent: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}


class ConversationOut(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[MessageOut] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class ConversationListItem(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ─── Documents ─────────────────────────────────────────────────────────────────

class DocumentOut(BaseModel):
    id: str
    filename: str
    file_size: int
    page_count: int
    status: str
    error_message: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}


# ─── Email ─────────────────────────────────────────────────────────────────────

class EmailRequest(BaseModel):
    action: str = Field(..., description="draft | rewrite | reply | summarize | extract_actions | make_professional | make_concise | make_friendly | fix_grammar | generate_subject")
    input_text: str = Field(..., min_length=1, max_length=16000)
    context: Optional[str] = None
    tone: Optional[str] = None


class EmailResponse(BaseModel):
    subject: Optional[str]
    body: str
    tone: str
    action: str


# ─── Application ──────────────────────────────────────────────────────────────

class ApplicationRequest(BaseModel):
    action: str = Field(..., description="cover_letter | introduction | professional_summary | why_hire | why_join | skills_match | application_answers | recruiter_message")
    resume_text: str = Field(..., min_length=1, max_length=16000)
    job_description: str = Field(..., min_length=1, max_length=16000)
    additional_info: Optional[str] = None
    specific_question: Optional[str] = None


class ApplicationResponse(BaseModel):
    action: str
    content: str
    matching_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    warning: Optional[str] = None


# ─── Job Analysis ─────────────────────────────────────────────────────────────

class JobAnalysisRequest(BaseModel):
    job_description: str = Field(..., min_length=1, max_length=16000)
    resume_text: Optional[str] = None


class JobAnalysisResponse(BaseModel):
    role: str
    required_skills: list[str]
    preferred_skills: list[str]
    responsibilities: list[str]
    experience_requirements: str
    education_requirements: str
    candidate_matches: list[str]
    missing_skills: list[str]
    suggested_preparation: list[str]
    confidence: str


# ─── Profile ──────────────────────────────────────────────────────────────────

class ProfileOut(BaseModel):
    id: str
    name: str
    email: Optional[str]
    avatar_url: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}


class ProfileUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    email: Optional[str] = Field(None, max_length=255)
    avatar_url: Optional[str] = None


# ─── Generic ──────────────────────────────────────────────────────────────────

class ErrorResponse(BaseModel):
    detail: str
    code: Optional[str] = None
