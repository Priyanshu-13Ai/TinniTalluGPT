import { useState } from 'react'
import { X } from 'lucide-react'
import { useApp } from '../AppContext'

interface Props {
  onClose: () => void
}

export function SettingsModal({ onClose }: Props) {
  const { theme, setTheme, clearConvs, clearDocs } = useApp()
  const [confirmClear, setConfirmClear] = useState(false)

  const handleClearConversations = async () => {
    if (!confirmClear) {
      setConfirmClear(true)
      setTimeout(() => setConfirmClear(false), 3000)
      return
    }
    await clearConvs()
    setConfirmClear(false)
    onClose()
  }

  return (
    <div className="modal-overlay" onClick={e => e.target === e.currentTarget && onClose()}>
      <div className="modal">
        <div className="modal-header">
          <span className="modal-title">Settings</span>
          <button className="icon-btn" onClick={onClose}><X size={18} /></button>
        </div>
        <div className="modal-body">

          {/* Appearance */}
          <div>
            <div className="settings-section-title">Appearance</div>
            <div className="settings-row">
              <div>
                <div className="settings-row-label">Theme</div>
              </div>
              <div className="radio-group">
                {(['light', 'dark', 'system'] as const).map(t => (
                  <button
                    key={t}
                    className={`radio-btn ${theme === t ? 'active' : ''}`}
                    onClick={() => setTheme(t)}
                  >
                    {t.charAt(0).toUpperCase() + t.slice(1)}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Privacy */}
          <div>
            <div className="settings-section-title">Privacy</div>
            <div className="settings-row">
              <div>
                <div className="settings-row-label">Clear Conversations</div>
                <div className="settings-row-desc">Delete all conversation history</div>
              </div>
              <button className="danger-btn" onClick={handleClearConversations}>
                {confirmClear ? 'Confirm?' : 'Clear All'}
              </button>
            </div>
            <div className="settings-row">
              <div>
                <div className="settings-row-label">Delete Uploaded Files</div>
                <div className="settings-row-desc">Remove all uploaded documents</div>
              </div>
              <button className="danger-btn" onClick={clearDocs}>
                Delete All
              </button>
            </div>
          </div>

          {/* About */}
          <div>
            <div className="settings-section-title">About</div>
            <div className="settings-row">
              <div className="settings-row-label">TinniTalluGPT</div>
              <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>v1.0.0</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
