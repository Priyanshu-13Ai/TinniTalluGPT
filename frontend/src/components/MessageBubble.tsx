import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter'
import { oneLight, oneDark } from 'react-syntax-highlighter/dist/esm/styles/prism'
import { Message, SourceReference } from '../api'
import { normalizeAiResponse } from '../utils/normalizeResponse'

interface Props {
  message: Message
  isDark?: boolean
}

function SourceChips({ sources }: { sources: SourceReference[] }) {
  const [selectedIdx, setSelectedIdx] = useState<number | null>(null)
  if (!sources.length) return null
  return (
    <div className="sources-section">
      <div className="sources-label">Sources</div>
      <div>
        {sources.map((s, i) => (
          <button
            key={i}
            type="button"
            className="source-chip"
            onClick={() => setSelectedIdx(selectedIdx === i ? null : i)}
            title="Click to view extracted text"
          >
            📄 {s.filename} — Page {s.page_number}
          </button>
        ))}
      </div>
      {selectedIdx !== null && sources[selectedIdx] && (
        <div
          style={{
            marginTop: 8,
            padding: '10px 12px',
            borderRadius: 8,
            background: 'var(--bg-secondary)',
            border: '1px solid var(--border)',
            fontSize: 12.5,
            color: 'var(--text-secondary)',
            lineHeight: 1.5,
            whiteSpace: 'pre-wrap',
          }}
        >
          <div style={{ fontWeight: 600, color: 'var(--text-primary)', marginBottom: 4 }}>
            {sources[selectedIdx].filename} — Page {sources[selectedIdx].page_number}
          </div>
          {sources[selectedIdx].excerpt}
        </div>
      )}
    </div>
  )
}

function TypingIndicator() {
  return (
    <div className="typing-indicator">
      <div className="typing-dot" />
      <div className="typing-dot" />
      <div className="typing-dot" />
    </div>
  )
}

export function MessageBubble({ message, isDark }: Props) {
  const isUser = message.role === 'user'
  const codeStyle = isDark ? oneDark : oneLight

  return (
    <div className={`message-row ${isUser ? 'user' : 'assistant'}`}>
      <div className={`message-avatar ${isUser ? 'user' : 'assistant'}`}>
        {isUser ? 'U' : 'T'}
      </div>
      <div className="message-content">
        <div className={`message-bubble ${isUser ? 'user' : 'assistant'}`}>
          {isUser ? (
            <span style={{ whiteSpace: 'pre-wrap' }}>{message.content}</span>
          ) : message.streaming && !message.content ? (
            <TypingIndicator />
          ) : (
            <div className="markdown">
              <ReactMarkdown
                remarkPlugins={[remarkGfm]}
                components={{
                  code({ node, className, children, ...props }: any) {
                    const match = /language-(\w+)/.exec(className || '')
                    const isInline = !match
                    return isInline ? (
                      <code className={className} {...props}>{children}</code>
                    ) : (
                      <SyntaxHighlighter
                        style={codeStyle}
                        language={match[1]}
                        PreTag="div"
                      >
                        {String(children).replace(/\n$/, '')}
                      </SyntaxHighlighter>
                    )
                  },
                }}
              >
                {normalizeAiResponse(message.content)}
              </ReactMarkdown>
              {message.streaming && (
                <span style={{ display: 'inline-block', width: 2, height: 16, background: 'currentColor', marginLeft: 2, verticalAlign: 'middle', animation: 'pulse 0.8s ease-in-out infinite' }} />
              )}
            </div>
          )}
        </div>
        {!isUser && message.sources && message.sources.length > 0 && (
          <SourceChips sources={message.sources} />
        )}
      </div>
    </div>
  )
}
