import { Sparkles, FileText, Code2, MessageCircle, Lightbulb } from 'lucide-react'
import { Logo } from './Logo'

interface Props {
  onPrompt?: (text: string) => void
}

const SUGGESTIONS = [
  { icon: <Sparkles size={13} />, label: 'Summarise something' },
  { icon: <FileText size={13} />, label: 'Explain a concept' },
  { icon: <Code2 size={13} />, label: 'Write or debug code' },
  { icon: <MessageCircle size={13} />, label: 'Draft an email' },
  { icon: <Lightbulb size={13} />, label: 'Brainstorm ideas' },
]

export function EmptyState({ onPrompt }: Props) {
  return (
    <div className="empty-state">
      <div className="empty-logo">
        <Logo size={160} />
      </div>

      <h1 className="empty-title">
        How can <span>TINNI.AI</span> help?
      </h1>

      <p className="empty-subtitle">
        Your intelligent AI assistant — ask anything, anytime.
      </p>

      {onPrompt && (
        <div className="suggestion-chips">
          {SUGGESTIONS.map((s, i) => (
            <button
              key={i}
              className="suggestion-chip"
              style={{ animationDelay: `${i * 60}ms` }}
              onClick={() => onPrompt(s.label)}
            >
              {s.icon}
              {s.label}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
