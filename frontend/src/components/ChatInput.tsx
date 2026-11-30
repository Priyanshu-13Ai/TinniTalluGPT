import { useRef, useEffect, useState, KeyboardEvent, useCallback } from 'react'
import { ArrowUp, Paperclip, Mic, Square } from 'lucide-react'
import { useApp } from '../AppContext'

interface Props {
  onSend: (text: string) => void
  disabled?: boolean
}

interface SpeechRecognitionInstance extends EventTarget {
  continuous: boolean
  interimResults: boolean
  lang: string
  start: () => void
  stop: () => void
  abort: () => void
  onresult: ((event: any) => void) | null
  onerror: ((event: any) => void) | null
  onend: (() => void) | null
}

function getSpeechRecognition(): (new () => SpeechRecognitionInstance) | null {
  if (typeof window === 'undefined') return null
  const w = window as any
  return w.SpeechRecognition || w.webkitSpeechRecognition || null
}

export function ChatInput({ onSend, disabled }: Props) {
  const { documents, activeDocumentIds, toggleDocumentActive, uploadDoc, removeDoc, isSending } = useApp()
  const [text, setText] = useState('')
  const [uploading, setUploading] = useState(false)
  const [isListening, setIsListening] = useState(false)
  const [interimText, setInterimText] = useState('')
  const [voiceError, setVoiceError] = useState<string | null>(null)
  const [elapsedSec, setElapsedSec] = useState(0)

  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const recognitionRef = useRef<SpeechRecognitionInstance | null>(null)

  // Auto-resize textarea
  useEffect(() => {
    const ta = textareaRef.current
    if (!ta) return
    ta.style.height = 'auto'
    ta.style.height = `${Math.min(ta.scrollHeight, 200)}px`
  }, [text, interimText])

  // Recording timer
  useEffect(() => {
    if (!isListening) {
      setElapsedSec(0)
      return
    }
    const id = setInterval(() => setElapsedSec(s => s + 1), 1000)
    return () => clearInterval(id)
  }, [isListening])

  const stopListening = useCallback(() => {
    if (recognitionRef.current) {
      try {
        recognitionRef.current.stop()
      } catch {
        // ignore
      }
      recognitionRef.current = null
    }
    setIsListening(false)
    setInterimText('')
  }, [])

  // Cleanup mic on unmount
  useEffect(() => stopListening, [stopListening])

  const toggleVoiceInput = () => {
    setVoiceError(null)
    if (isListening) {
      stopListening()
      return
    }

    const SpeechRecognitionCtor = getSpeechRecognition()
    if (!SpeechRecognitionCtor) {
      setVoiceError('Voice input is not supported in this browser. Try Chrome, Edge, or Safari.')
      setTimeout(() => setVoiceError(null), 4000)
      return
    }

    const recognition = new SpeechRecognitionCtor()
    recognition.continuous = true
    recognition.interimResults = true
    recognition.lang = navigator.language || 'en-US'

    recognition.onresult = (event: any) => {
      let finalChunk = ''
      let interimChunk = ''
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const transcript = event.results[i][0]?.transcript || ''
        if (event.results[i].isFinal) {
          finalChunk += transcript
        } else {
          interimChunk += transcript
        }
      }
      if (finalChunk.trim()) {
        setText(prev => {
          const base = prev.trimEnd()
          return base ? `${base} ${finalChunk.trim()}` : finalChunk.trim()
        })
      }
      setInterimText(interimChunk.trim())
    }

    recognition.onerror = (event: any) => {
      const code = event?.error
      if (code === 'not-allowed' || code === 'service-not-allowed') {
        setVoiceError('Microphone permission denied. Please allow microphone access in browser settings.')
      } else if (code === 'no-speech') {
        setVoiceError('No speech detected. Try speaking closer to the mic.')
      } else if (code !== 'aborted') {
        setVoiceError('Voice recognition error. Please try again.')
      }
      setTimeout(() => setVoiceError(null), 4000)
      stopListening()
    }

    recognition.onend = () => {
      recognitionRef.current = null
      setIsListening(false)
      setInterimText('')
    }

    try {
      recognition.start()
      recognitionRef.current = recognition
      setIsListening(true)
    } catch {
      setVoiceError('Could not start microphone. Please try again.')
      setTimeout(() => setVoiceError(null), 4000)
    }
  }

  const handleSend = () => {
    const combined = [text.trim(), interimText.trim()].filter(Boolean).join(' ')
    if (!combined || disabled || isSending) return
    if (isListening) stopListening()
    onSend(combined)
    setText('')
    setInterimText('')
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
      if (!activeDocumentIds.includes(doc.id)) {
        toggleDocumentActive(doc.id)
      }
    } catch (err: any) {
      alert(err.message || 'Upload failed')
    } finally {
      setUploading(false)
    }
  }

  const formatTimer = (sec: number) => {
    const m = Math.floor(sec / 60)
    const s = sec % 60
    return `${m}:${s < 10 ? '0' : ''}${s}`
  }

  const relevantDocs = documents.filter(d => d.status !== 'failed').slice(0, 5)
  const displayValue = interimText ? `${text}${text && !text.endsWith(' ') ? ' ' : ''}${interimText}` : text

  return (
    <div className="chat-input-area">
      <div className="chat-input-container">
        {/* Voice error banner */}
        {voiceError && (
          <div className="voice-error-banner">
            <span>{voiceError}</span>
          </div>
        )}

        {/* Live Voice Listening Bar */}
        {isListening && (
          <div className="voice-listening-bar">
            <div className="voice-wave" aria-hidden="true">
              <span /><span /><span /><span /><span />
            </div>
            <span className="voice-status-text">
              Listening… <span className="voice-timer">{formatTimer(elapsedSec)}</span>
            </span>
            <button
              type="button"
              className="voice-stop-pill"
              onClick={stopListening}
            >
              Stop
            </button>
          </div>
        )}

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
        <div className={`input-box ${isListening ? 'listening' : ''}`}>
          <textarea
            ref={textareaRef}
            className="chat-textarea"
            placeholder={isListening ? 'Speak now...' : 'Ask TINNI.AI anything...'}
            value={displayValue}
            onChange={e => {
              if (!isListening) setText(e.target.value)
            }}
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

            {/* Voice Input */}
            <button
              type="button"
              className={`input-action-btn voice-btn ${isListening ? 'recording' : ''}`}
              title={isListening ? 'Stop voice input' : 'Voice input'}
              onClick={toggleVoiceInput}
              disabled={disabled || isSending}
            >
              {isListening ? <Square size={14} fill="currentColor" /> : <Mic size={17} />}
            </button>

            {/* Send */}
            <button
              className="send-btn"
              onClick={handleSend}
              disabled={!displayValue.trim() || isSending || disabled}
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
