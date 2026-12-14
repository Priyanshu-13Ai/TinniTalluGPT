"""Centralized AI response sanitizer & normalizer.

Ensures no raw HTML, escaped HTML (<br>, \\<br>, &lt;br&gt;), or unsafe tags
ever reach the chat UI, while preserving Markdown, fenced code blocks,
inline code, URLs, and mathematical expressions.
"""

from __future__ import annotations
import re

# Match fenced code blocks (```...```) or inline code (`...`)
_CODE_SEGMENT_RE = re.compile(r"(```[\s\S]*?```|`[^`\n]+`)")

# All <br> variants: <br>, <br/>, <br />, \<br>, \<br/>, &lt;br&gt;, &amp;lt;br&amp;gt;, etc.
_BR_RE = re.compile(
    r"[ \t]*(?:"
    r"&amp;lt;\s*br\s*/?\s*&amp;gt;"
    r"|&lt;\s*br\s*/?\s*&gt;"
    r"|\\?<\s*br\s*/?\s*>"
    r")[ \t]*",
    re.IGNORECASE,
)

# Dangerous tags whose entire content must be stripped
_DANGEROUS_BLOCK_RE = re.compile(
    r"<\s*(script|iframe|style|object|embed)\b[^>]*>[\s\S]*?<\s*/\s*\1\s*>",
    re.IGNORECASE,
)

# Inline formatting HTML tags -> Markdown equivalents
_STRONG_RE = re.compile(r"<\s*(?:strong|b)\b[^>]*>([\s\S]*?)<\s*/\s*(?:strong|b)\s*>", re.IGNORECASE)
_EM_RE = re.compile(r"<\s*(?:em|i)\b[^>]*>([\s\S]*?)<\s*/\s*(?:em|i)\s*>", re.IGNORECASE)

# Block HTML tags -> newline separation
_BLOCK_TAG_RE = re.compile(
    r"[ \t]*</?\s*(?:p|div|li|tr|h[1-6]|section|article|header|footer|blockquote)\b[^>]*>[ \t]*",
    re.IGNORECASE,
)

# Known unwanted HTML tags (targeted list so math expressions like `x < 5` or `a > b` are untouched)
_UNWANTED_TAG_RE = re.compile(
    r"</?\s*(?:span|ul|ol|table|thead|tbody|tfoot|td|th|a|img|hr|font|center|small|big|sub|sup|u|s|del|ins|mark|script|iframe|style|object|embed)\b[^>]*>",
    re.IGNORECASE,
)

# Escaped known HTML tags like &lt;p&gt;, &lt;/div&gt;, \<p>
_ESCAPED_TAG_RE = re.compile(
    r"(?:&lt;|\\<)/?\s*(?:p|div|span|strong|em|b|i|u|ul|ol|li|table|thead|tbody|tr|td|th|h[1-6]|script|iframe|style)\b[^&>\n]*(?:&gt;|>)",
    re.IGNORECASE,
)

# Remove accidental inline source/page tags emitted by the LLM (e.g. "(Source: Page 1)", "[Source: file.pdf — Page 2]")
_SOURCE_TAG_RE = re.compile(
    r"[ \t]*(?:\(\s*Source:\s*[^)\n]+\)|\[\s*Source:\s*[^\]\n]+\])",
    re.IGNORECASE,
)


def _clean_line_breaks_in_segment(segment: str) -> str:
    """Clean <br> variants in a non-code segment, keeping table rows valid."""
    lines = segment.split("\n")
    cleaned_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        is_table_row = stripped.startswith("|") and stripped.endswith("|")
        if is_table_row:
            # Inside a Markdown table row, newlines break the table; replace <br> with "; "
            line = _BR_RE.sub("; ", line)
        else:
            line = _BR_RE.sub("\n\n", line)
        cleaned_lines.append(line)
    return "\n".join(cleaned_lines)


def _sanitize_non_code(text: str) -> str:
    # 1. Remove dangerous blocks (script, iframe, style, object, embed)
    text = _DANGEROUS_BLOCK_RE.sub("", text)

    # 2. Convert <br> / \<br> / &lt;br&gt; / &amp;lt;br&amp;gt;
    text = _clean_line_breaks_in_segment(text)

    # 3. Convert <strong> / <em> to Markdown, block tags to newlines, strip remaining HTML tags
    text = _STRONG_RE.sub(r"**\1**", text)
    text = _EM_RE.sub(r"*\1*", text)
    text = _BLOCK_TAG_RE.sub("\n\n", text)
    text = _UNWANTED_TAG_RE.sub("", text)
    text = _ESCAPED_TAG_RE.sub("", text)
    text = _SOURCE_TAG_RE.sub("", text)

    # 4. Collapse excessive blank lines (3+ newlines -> 2 newlines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def sanitize_ai_response(text: str) -> str:
    """Canonical response normalizer for all AI outputs (live, streamed, and historical)."""
    if not text:
        return text

    parts = _CODE_SEGMENT_RE.split(text)
    result: list[str] = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            # Fenced code block or inline code: preserve verbatim
            result.append(part)
        else:
            result.append(_sanitize_non_code(part))

    return "".join(result).strip()
