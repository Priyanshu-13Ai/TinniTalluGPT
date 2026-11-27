// Canonical frontend AI response normalizer.
// Mirrors backend sanitize_ai_response() so streamed chunks, live answers,
// and previously saved history all render cleanly without raw/escaped HTML.

const CODE_SEGMENT_RE = /(```[\s\S]*?```|`[^`\n]+`)/g
const BR_RE =
  /[ \t]*(?:&amp;lt;\s*br\s*\/?\s*&amp;gt;|&lt;\s*br\s*\/?\s*&gt;|\\?<\s*br\s*\/?\s*>)[ \t]*/gi
const DANGEROUS_BLOCK_RE =
  /<\s*(script|iframe|style|object|embed)\b[^>]*>[\s\S]*?<\s*\/\s*\1\s*>/gi
const STRONG_RE = /<\s*(?:strong|b)\b[^>]*>([\s\S]*?)<\s*\/\s*(?:strong|b)\s*>/gi
const EM_RE = /<\s*(?:em|i)\b[^>]*>([\s\S]*?)<\s*\/\s*(?:em|i)\s*>/gi
const BLOCK_TAG_RE =
  /[ \t]*<\/?\s*(?:p|div|li|tr|h[1-6]|section|article|header|footer|blockquote)\b[^>]*>[ \t]*/gi
const UNWANTED_TAG_RE =
  /<\/?\s*(?:span|ul|ol|table|thead|tbody|tfoot|td|th|a|img|hr|font|center|small|big|sub|sup|u|s|del|ins|mark|script|iframe|style|object|embed)\b[^>]*>/gi
const ESCAPED_TAG_RE =
  /(?:&lt;|\\<)\/?\s*(?:p|div|span|strong|em|b|i|u|ul|ol|li|table|thead|tbody|tr|td|th|h[1-6]|script|iframe|style)\b[^&>\n]*(?:&gt;|>)/gi

function sanitizeNonCode(segment: string): string {
  let out = segment.replace(DANGEROUS_BLOCK_RE, '')

  out = out
    .split('\n')
    .map(line => {
      const trimmed = line.trim()
      const isTableRow = trimmed.startsWith('|') && trimmed.endsWith('|')
      return line.replace(BR_RE, isTableRow ? '; ' : '\n\n')
    })
    .join('\n')

  out = out
    .replace(STRONG_RE, '**$1**')
    .replace(EM_RE, '*$1*')
    .replace(BLOCK_TAG_RE, '\n\n')
    .replace(UNWANTED_TAG_RE, '')
    .replace(ESCAPED_TAG_RE, '')
    .replace(/\n{3,}/g, '\n\n')

  return out
}

export function normalizeAiResponse(text: string): string {
  if (!text) return text
  const parts = text.split(CODE_SEGMENT_RE)
  return parts
    .map((part, idx) => (idx % 2 === 1 ? part : sanitizeNonCode(part)))
    .join('')
    .trim()
}
