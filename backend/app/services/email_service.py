"""Email drafting and manipulation service."""

from __future__ import annotations
import logging
from app.services.llm_service import get_llm_service
from app.prompts.templates import EMAIL_PROMPT

logger = logging.getLogger(__name__)

VALID_ACTIONS = {
    "draft", "rewrite", "reply", "summarize", "extract_actions",
    "make_professional", "make_concise", "make_friendly", "fix_grammar", "generate_subject",
}

TASK_DESCRIPTIONS = {
    "draft": "Draft a new email based on the following context and requirements",
    "rewrite": "Rewrite the following email to improve it",
    "reply": "Write a professional reply to the following email",
    "summarize": "Summarize the key points of the following email",
    "extract_actions": "Extract all action items and next steps from the following email",
    "make_professional": "Rewrite the following email in a more professional tone",
    "make_concise": "Rewrite the following email to be more concise, removing unnecessary content",
    "make_friendly": "Rewrite the following email in a friendly, warm tone",
    "fix_grammar": "Fix all grammar, spelling, and punctuation errors in the following email",
    "generate_subject": "Generate an appropriate subject line for the following email",
}


async def process_email(action: str, input_text: str, context: str | None, tone: str | None) -> dict:
    """Process an email request and return structured output."""
    if action not in VALID_ACTIONS:
        raise ValueError(f"Invalid action: {action}")

    llm = get_llm_service()
    task = TASK_DESCRIPTIONS.get(action, action)
    effective_tone = tone or "professional"

    prompt = EMAIL_PROMPT.format(
        action=task,
        tone=effective_tone,
        input_text=input_text,
        additional_context=f"\n## Additional Context\n{context}" if context else "",
    )

    response = await llm.complete(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.4,
    )

    # Parse subject and body
    subject = None
    body = response.strip()

    if response.strip().startswith("Subject:"):
        lines = response.strip().split("\n")
        for i, line in enumerate(lines):
            if line.startswith("Subject:"):
                subject = line.replace("Subject:", "").strip()
            elif line.strip() == "---":
                body = "\n".join(lines[i + 1:]).strip()
                break

    # For subject-only actions
    if action == "generate_subject":
        subject = body.replace("Subject:", "").strip()
        body = ""

    return {
        "subject": subject,
        "body": body,
        "tone": effective_tone,
        "action": action,
    }
