import { useRef, useEffect } from 'react'
import { MessageBubble } from './MessageBubble'
import { EmptyState } from './EmptyState'
import { Message } from '../api'

interface Props {
  messages: Message[]
  isLoading: boolean
  isDark: boolean
  onPrompt: (text: string) => void
}

export function ChatWindow({ messages, isLoading, isDark, onPrompt }: Props) {
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  if (messages.length === 0 && !isLoading) {
    return <EmptyState onPrompt={onPrompt} />
  }

  return (
    <div className="chat-window">
      <div className="chat-messages">
        {isLoading && messages.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '40px', color: 'var(--text-muted)', fontSize: 14 }}>
            <div className="spinner" style={{ margin: '0 auto 12px' }} />
            Loading conversation...
          </div>
        ) : (
          messages.map(msg => (
            <MessageBubble key={msg.id} message={msg} isDark={isDark} />
          ))
        )}
        <div ref={bottomRef} />
      </div>
    </div>
  )
}
