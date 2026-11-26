import { useState } from 'react'
import { PanelLeft } from 'lucide-react'
import { useApp } from './AppContext'
import { Sidebar } from './components/Sidebar'
import { ChatWindow } from './components/ChatWindow'
import { ChatInput } from './components/ChatInput'
import { SettingsModal } from './components/SettingsModal'
import { ProfileModal } from './components/ProfileModal'
import { LoginScreen } from './components/LoginScreen'
import { Logo } from './components/Logo'
import './index.css'
import './styles.css'

export default function App() {
  const {
    currentUser, authChecking,
    messages, isLoading, error, toast,
    sendMessage, sidebarOpen, toggleSidebar, theme,
  } = useApp()
  const [showSettings, setShowSettings] = useState(false)
  const [showProfile, setShowProfile] = useState(false)

  const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches
  const isDark = theme === 'dark' || (theme === 'system' && prefersDark)

  if (authChecking) {
    return (
      <div className="login-page">
        <div className="spinner" />
      </div>
    )
  }

  if (!currentUser) {
    return <LoginScreen />
  }

  const handlePrompt = (text: string) => {
    sendMessage(text)
  }

  return (
    <div className="app-layout">
      <Sidebar
        onSettingsOpen={() => setShowSettings(true)}
        onProfileOpen={() => setShowProfile(true)}
      />

      <div className="main-area">
        <div className="topbar">
          <button className="icon-btn" onClick={toggleSidebar} title="Toggle sidebar">
            <PanelLeft size={18} />
          </button>
          <div className="topbar-title">
            {!sidebarOpen && (
              <span style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600, color: 'var(--text-primary)' }}>
                <Logo size={28} /> TinniTalluGPT
              </span>
            )}
          </div>
        </div>

        {error && (
          <div className="error-bar">
            <span>⚠</span>
            <span>{error}</span>
          </div>
        )}

        <ChatWindow
          messages={messages}
          isLoading={isLoading}
          isDark={isDark}
          onPrompt={handlePrompt}
        />

        <ChatInput onSend={sendMessage} disabled={isLoading} />
      </div>

      {toast && <div className="toast">{toast}</div>}

      {showSettings && <SettingsModal onClose={() => setShowSettings(false)} />}
      {showProfile && <ProfileModal onClose={() => setShowProfile(false)} />}
    </div>
  )
}
