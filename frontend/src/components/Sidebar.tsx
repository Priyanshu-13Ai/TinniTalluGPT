import { useState } from 'react'
import { PenSquare, MessageCircle, MoreHorizontal, Trash2, Settings } from 'lucide-react'
import { useApp } from '../AppContext'
import { Logo } from './Logo'
import { ResizableSidebar } from './ResizableSidebar'

interface Props {
  onSettingsOpen: () => void
  onProfileOpen: () => void
}

export function Sidebar({ onSettingsOpen, onProfileOpen }: Props) {
  const {
    currentUser,
    sidebarOpen, setSidebarOpen,
    conversations, activeConversationId,
    startNewChat, selectConversation, deleteConv,
    profile,
  } = useApp()

  const [menuConvId, setMenuConvId] = useState<string | null>(null)
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null)
  const [deleting, setDeleting] = useState(false)

  const displayName = currentUser?.name || profile?.name || 'User'

  const handleNewChat = () => {
    startNewChat()
    if (window.innerWidth < 769) setSidebarOpen(false)
  }

  const handleSelectConv = (id: string) => {
    setMenuConvId(null)
    selectConversation(id)
    if (window.innerWidth < 769) setSidebarOpen(false)
  }

  const handleConfirmDelete = async () => {
    if (!confirmDeleteId) return
    setDeleting(true)
    try {
      await deleteConv(confirmDeleteId)
      setConfirmDeleteId(null)
    } finally {
      setDeleting(false)
    }
  }

  return (
    <>
      {sidebarOpen && (
        <div
          className="sidebar-overlay"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      <ResizableSidebar isOpen={sidebarOpen} minWidth={240} maxWidth={420} defaultWidth={252}>
        {/* Header */}
        <div className="sidebar-header">
          <div className="sidebar-logo">
            <Logo size={36} />
            <span>TinniTalluGPT</span>
          </div>
        </div>

        {/* New Chat */}
        <button className="new-chat-btn" onClick={handleNewChat}>
          <PenSquare size={15} />
          New Chat
        </button>

        {/* Recents */}
        <div className="sidebar-section" onClick={() => setMenuConvId(null)}>
          {conversations.length > 0 && (
            <div className="sidebar-section-label">Recents</div>
          )}
          {conversations.map(conv => (
            <div
              key={conv.id}
              className={`conv-item ${conv.id === activeConversationId ? 'active' : ''}`}
              onClick={() => handleSelectConv(conv.id)}
            >
              <MessageCircle size={14} style={{ flexShrink: 0 }} />
              <span className="conv-item-text">{conv.title || 'New Conversation'}</span>
              <button
                className="conv-item-delete"
                onClick={e => {
                  e.stopPropagation()
                  setMenuConvId(prev => (prev === conv.id ? null : conv.id))
                }}
                title="Conversation options"
              >
                <MoreHorizontal size={14} />
              </button>

              {menuConvId === conv.id && (
                <div
                  className="conv-menu"
                  onClick={e => e.stopPropagation()}
                >
                  <button
                    className="conv-menu-item danger"
                    onClick={() => {
                      setMenuConvId(null)
                      setConfirmDeleteId(conv.id)
                    }}
                  >
                    <Trash2 size={13} />
                    <span>Delete conversation</span>
                  </button>
                </div>
              )}
            </div>
          ))}
          {conversations.length === 0 && (
            <div style={{ padding: '12px 10px', fontSize: 13, color: 'var(--text-muted)' }}>
              No conversations yet.
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="sidebar-footer">
          <button className="sidebar-footer-btn" onClick={onProfileOpen}>
            <div className="avatar-sm">
              {displayName[0]?.toUpperCase() || 'U'}
            </div>
            <span style={{ flex: 1, textAlign: 'left' }}>{displayName}</span>
            <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>›</span>
          </button>
          <button className="sidebar-footer-btn" onClick={onSettingsOpen}>
            <Settings size={18} />
            <span>Settings</span>
            <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>›</span>
          </button>
        </div>
      </ResizableSidebar>

      {/* Delete confirmation modal */}
      {confirmDeleteId && (
        <div className="modal-overlay" onClick={e => e.target === e.currentTarget && !deleting && setConfirmDeleteId(null)}>
          <div className="modal" style={{ maxWidth: 400 }}>
            <div className="modal-header">
              <span className="modal-title">Delete this conversation?</span>
            </div>
            <div className="modal-body">
              <p style={{ fontSize: 14, color: 'var(--text-secondary)', lineHeight: 1.5 }}>
                This conversation and its messages will be permanently deleted.
              </p>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
                <button
                  className="radio-btn"
                  onClick={() => setConfirmDeleteId(null)}
                  disabled={deleting}
                >
                  Cancel
                </button>
                <button
                  className="danger-btn"
                  onClick={handleConfirmDelete}
                  disabled={deleting}
                >
                  {deleting ? 'Deleting...' : 'Delete'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
