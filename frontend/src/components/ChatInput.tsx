import { useRef, useEffect, useState, KeyboardEvent } from 'react'
import { ArrowUp, Paperclip, Mic } from 'lucide-react'
import { useApp } from '../AppContext'

interface Props {
  onSend: (text: string) => void
  disabled?: boolean
}

export function ChatInput({ onSend, disabled }: Props) {
  const { documents, activeDocumentIds, toggleDocumentActive, uploadDoc, removeDoc, isSending } = useApp()
  const [text, setText] = useState('')
  const [uploading, setUploading] = useState(false)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  // Auto-resize textarea
  useEffect(() => {
    const ta = textareaRef.current
    if (!ta) return
    ta.style.height = 'auto'
    ta.style.height = `${Math.min(ta.scrollHeight, 200)}px`
  }, [text])

  const handleSend = () => {
    if (!text.trim() || disabled || isSending) return
    onSend(text.trim())
    setText('')
    if (textareaRef.current) textareaRef.current.style.height = 'auto'
  }

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    e.target.value = ''
    setUploading(true)
    try {
      const doc = await uploadDoc(file)
      // Auto-activate newly uploaded document
      if (!activeDocumentIds.includes(doc.id)) {
        toggleDocumentActive(doc.id)
      }
    } catch (err: any) {
      alert(err.message || 'Upload failed')
    } finally {
      setUploading(false)
    }
  }

  // Show only ready/processing docs
  const relevantDocs = documents.filter(d => d.status !== 'failed').slice(0, 5)

  return (
    <div className="chat-input-area">
      <div className="chat-input-container">
        {/* File chips */}
        {relevantDocs.length > 0 && (
          <div className="file-chips">
            {relevantDocs.map(doc => (
              <div
                key={doc.id}
                className={`file-chip ${doc.status}`}
                onClick={() => toggleDocumentActive(doc.id)}
                title={
                  activeDocumentIds.includes(doc.id)
                    ? 'Click to deactivate for this chat'
                    : 'Click to use in this chat'
                }
                style={{
                  cursor: 'pointer',
                  outline: activeDocumentIds.includes(doc.id) ? '2px solid currentColor' : 'none',
                  outlineOffset: '1px',
                }}
              >
                <span>📄</span>
                <span style={{ maxWidth: 120, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {doc.filename}
                </span>
                <span style={{ fontSize: 10 }}>
                  {doc.status === 'processing' ? '⏳' : doc.status === 'ready' ? '✓' : '✗'}
                </span>
                <span
                  className="file-chip-remove"
                  onClick={e => { e.stopPropagation(); removeDoc(doc.id) }}
                >
                  ×
                </span>
              </div>
            ))}
          </div>
        )}

        {/* Input box */}
        <div className="input-box">
          <textarea
            ref={textareaRef}
            className="chat-textarea"
            placeholder="Ask TinniTalluGPT anything..."
            value={text}
            onChange={e => setText(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={disabled || isSending}
            rows={1}
          />
          <div className="input-actions">
            {/* File upload */}
            <button
              className="input-action-btn"
              title="Attach PDF"
              disabled={uploading}
              onClick={() => fileRef.current?.click()}
            >
              {uploading ? <div className="spinner" /> : <Paperclip size={17} />}
            </button>
            <input
              ref={fileRef}
              type="file"
              accept=".pdf,.txt"
              style={{ display: 'none' }}
              onChange={handleFileUpload}
            />

            {/* Voice — not yet configured */}
            <button
              className="input-action-btn"
              title="Voice input (not configured)"
              onClick={() => alert('Voice input is not configured yet.')}
            >
              <Mic size={17} />
            </button>

            {/* Send */}
            <button
              className="send-btn"
              onClick={handleSend}
              disabled={!text.trim() || isSending || disabled}
              title="Send message"
            >
              {isSending ? <div className="spinner" style={{ borderTopColor: 'white', borderColor: 'rgba(255,255,255,0.3)' }} /> : <ArrowUp size={17} />}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
