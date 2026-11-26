import { Logo } from './Logo'

interface Props {
  onPrompt?: (text: string) => void
}

export function EmptyState(_props: Props) {
  return (
    <div className="empty-state">
      <div className="empty-logo">
        <Logo size={200} />
      </div>
      <p className="empty-subtitle">Your AI assistant. Always ready to help.</p>
    </div>
  )
}
