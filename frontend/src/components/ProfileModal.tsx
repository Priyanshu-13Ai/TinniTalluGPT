import { useState } from 'react'
import { X, LogOut } from 'lucide-react'
import { useApp } from '../AppContext'

interface Props {
  onClose: () => void
}

export function ProfileModal({ onClose }: Props) {
  const { currentUser, profile, saveProfile, logoutUser } = useApp()
  const [name, setName] = useState(currentUser?.name || profile?.name || '')
  const [email, setEmail] = useState(currentUser?.email || profile?.email || '')
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)

  const handleSave = async () => {
    setSaving(true)
    try {
      await saveProfile({ name, email: email || undefined })
      setSaved(true)
      setTimeout(() => setSaved(false), 2000)
    } catch {
      alert('Failed to save profile.')
    } finally {
      setSaving(false)
    }
  }

  const handleLogout = async () => {
    onClose()
    await logoutUser()
  }

  return (
    <div className="modal-overlay" onClick={e => e.target === e.currentTarget && onClose()}>
      <div className="modal">
        <div className="modal-header">
          <span className="modal-title">{currentUser?.name || 'Profile'}</span>
          <button className="icon-btn" onClick={onClose}><X size={18} /></button>
        </div>
        <div className="modal-body">
          {/* Avatar */}
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6 }}>
            <div style={{
              width: 72, height: 72, borderRadius: '50%',
              background: 'var(--accent)', color: 'var(--accent-text)',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              fontSize: 28, fontWeight: 700,
            }}>
              {name?.[0]?.toUpperCase() || 'U'}
            </div>
            {currentUser?.username && (
              <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>@{currentUser.username}</span>
            )}
          </div>

          <div className="form-group">
            <label className="form-label">Name</label>
            <input
              className="form-input"
              value={name}
              onChange={e => setName(e.target.value)}
              placeholder="Your name"
            />
          </div>

          <div className="form-group">
            <label className="form-label">Email</label>
            <input
              className="form-input"
              type="email"
              value={email}
              onChange={e => setEmail(e.target.value)}
              placeholder="your@email.com"
            />
          </div>

          {(currentUser?.created_at || profile?.created_at) && (
            <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
              Account created: {new Date((currentUser?.created_at || profile?.created_at)!).toLocaleDateString()}
            </div>
          )}

          <button
            className="primary-btn"
            onClick={handleSave}
            disabled={saving || !name.trim()}
          >
            {saved ? '✓ Saved' : saving ? 'Saving...' : 'Save Changes'}
          </button>

          <div style={{ borderTop: '1px solid var(--border)', paddingTop: 14, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ fontSize: 13, color: 'var(--text-secondary)' }}>Sign out of your session</span>
            <button
              className="danger-btn"
              onClick={handleLogout}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
            >
              <LogOut size={14} />
              <span>Logout</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
