import { Logo } from './Logo'

interface Props {
  onPrompt?: (text: string) => void
}

const SUGGESTIONS = [
  'Summarise something',
  'Explain a concept',
  'Write or debug code',
  'Draft an email',
  'Brainstorm ideas',
]

export function EmptyState({ onPrompt }: Props) {
  return (
    <div className="empty-state">
      <div className="empty-logo">
        <Logo size={160} />
      </div>

      <p className="empty-subtitle">
        Your intelligent AI assistant — ask anything, anytime.
      </p>

      {onPrompt && (
        <div className="suggestion-chips">
          {SUGGESTIONS.map((label, i) => (
            <button
              key={i}
              className="suggestion-chip"
              style={{ animationDelay: `${i * 60}ms` }}
              onClick={() => onPrompt(label)}
            >
              {label}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
