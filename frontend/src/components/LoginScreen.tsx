import { useState, FormEvent } from 'react'
import { ArrowLeft } from 'lucide-react'
import { useApp } from '../AppContext'
import { Logo } from './Logo'

const ACCOUNTS = [
  { username: 'priyanshu', name: 'Priyanshu' },
  { username: 'vivek', name: 'Vivek' },
]

export function LoginScreen() {
  const { loginUser, authError, clearAuthError } = useApp()
  const [selected, setSelected] = useState<{ username: string; name: string } | null>(null)
  const [password, setPassword] = useState('')
  const [localError, setLocalError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const handleSelectAccount = (account: { username: string; name: string }) => {
    setSelected(account)
    setPassword('')
    setLocalError(null)
    clearAuthError()
  }

  const handleBack = () => {
    setSelected(null)
    setPassword('')
    setLocalError(null)
    clearAuthError()
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    if (!selected || !password) return
    setSubmitting(true)
    setLocalError(null)
    clearAuthError()
    try {
      await loginUser(selected.username, password)
    } catch (err: any) {
      setLocalError(err.message || 'Incorrect password. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  const displayedError = localError || authError

  return (
    <div className="login-page">
      <div className="login-card">
        <div className="login-logo">
          <Logo size={110} />
        </div>

        {!selected ? (
          <>
            <h1 className="login-title">Welcome back</h1>
            <p className="login-subtitle">Select your account</p>

            {displayedError && (
              <div className="login-error">{displayedError}</div>
            )}

            <div className="login-accounts">
              {ACCOUNTS.map(account => (
                <button
                  key={account.username}
                  type="button"
                  className="login-account-btn"
                  onClick={() => handleSelectAccount(account)}
                >
                  <span className="avatar-sm">{account.name[0]}</span>
                  <span>{account.name}</span>
                </button>
              ))}
            </div>
          </>
        ) : (
          <form onSubmit={handleSubmit} className="login-form">
            <h1 className="login-title">Welcome back, {selected.name}</h1>

            {displayedError && (
              <div className="login-error">{displayedError}</div>
            )}

            <div className="form-group" style={{ textAlign: 'left', width: '100%' }}>
              <label className="form-label" htmlFor="login-password">Password</label>
              <input
                id="login-password"
                type="password"
                className="form-input"
                value={password}
                onChange={e => setPassword(e.target.value)}
                placeholder="Enter password"
                autoFocus
                required
              />
            </div>

            <button
              type="submit"
              className="primary-btn"
              style={{ width: '100%' }}
              disabled={submitting || !password}
            >
              {submitting ? 'Logging in...' : 'Login'}
            </button>

            <button
              type="button"
              className="login-back-btn"
              onClick={handleBack}
            >
              <ArrowLeft size={14} />
              <span>Switch account</span>
            </button>
          </form>
        )}
      </div>
    </div>
  )
}
