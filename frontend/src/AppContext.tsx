import { createContext, useContext, useState, useEffect, useCallback, ReactNode } from 'react'
import {
  AuthUser, Conversation, Message, Document, Profile, SourceReference,
  UnauthorizedError, login as apiLogin, logout as apiLogout, getMe,
  listConversations, getConversation, deleteConversation, clearAllConversations,
  listDocuments, getDocument, uploadDocument, retryDocument, deleteDocument, deleteAllDocuments,
  getProfile, updateProfile, streamChat,
} from './api'

// ─── Types ───────────────────────────────────────────────────────────────────

interface AppState {
  currentUser: AuthUser | null
  authChecking: boolean
  authError: string | null
  theme: 'light' | 'dark' | 'system'
  sidebarOpen: boolean
  conversations: Conversation[]
  activeConversationId: string | null
  messages: Message[]
  documents: Document[]
  activeDocumentIds: string[]
  profile: Profile | null
  isLoading: boolean
  isSending: boolean
  error: string | null
  toast: string | null
}

interface AppActions {
  loginUser: (username: string, password: string) => Promise<void>
  logoutUser: () => Promise<void>
  clearAuthError: () => void
  setTheme: (t: 'light' | 'dark' | 'system') => void
  toggleSidebar: () => void
  setSidebarOpen: (v: boolean) => void
  loadConversations: () => Promise<void>
  selectConversation: (id: string) => Promise<void>
  startNewChat: () => void
  sendMessage: (text: string) => Promise<void>
  deleteConv: (id: string) => Promise<void>
  clearConvs: () => Promise<void>
  loadDocuments: () => Promise<void>
  uploadDoc: (file: File) => Promise<Document>
  retryDoc: (id: string) => Promise<void>
  removeDoc: (id: string) => Promise<void>
  clearDocs: () => Promise<void>
  toggleDocumentActive: (id: string) => void
  loadProfile: () => Promise<void>
  saveProfile: (data: Partial<Profile>) => Promise<void>
  setError: (e: string | null) => void
}

const AppContext = createContext<(AppState & AppActions) | null>(null)

export function AppProvider({ children }: { children: ReactNode }) {
  const [currentUser, setCurrentUser] = useState<AuthUser | null>(null)
  const [authChecking, setAuthChecking] = useState(true)
  const [authError, setAuthError] = useState<string | null>(null)

  const [theme, setThemeState] = useState<'light' | 'dark' | 'system'>('system')
  const [sidebarOpen, setSidebarOpen] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth > 768 : true,
  )
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [documents, setDocuments] = useState<Document[]>([])
  const [activeDocumentIds, setActiveDocumentIds] = useState<string[]>([])
  const [profile, setProfile] = useState<Profile | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [isSending, setIsSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)

  const showToast = useCallback((msg: string) => {
    setToast(msg)
    setTimeout(() => setToast(prev => (prev === msg ? null : prev)), 2500)
  }, [])

  const resetClientSessionState = useCallback(() => {
    setCurrentUser(null)
    setConversations([])
    setActiveConversationId(null)
    setMessages([])
    setDocuments([])
    setActiveDocumentIds([])
    setProfile(null)
    setError(null)
  }, [])

  const handleAuthFailure = useCallback((err: unknown) => {
    if (err instanceof UnauthorizedError) {
      console.info('[TinniTalluGPT] 401 Unauthorized — clearing session:', (err as Error).message)
      resetClientSessionState()
      setAuthError((err as Error).message)
      return true
    }
    return false
  }, [resetClientSessionState])

  // Apply theme
  useEffect(() => {
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches
    const effective = theme === 'system' ? (prefersDark ? 'dark' : 'light') : theme
    document.documentElement.setAttribute('data-theme', effective)
  }, [theme])

  const setTheme = useCallback((t: 'light' | 'dark' | 'system') => {
    setThemeState(t)
    localStorage.setItem('tg-theme', t)
  }, [])

  useEffect(() => {
    const saved = localStorage.getItem('tg-theme') as 'light' | 'dark' | 'system' | null
    if (saved) setThemeState(saved)
  }, [])

  const loadConversations = useCallback(async () => {
    try {
      const convs = await listConversations()
      setConversations(convs)
      // Auto-reset stale activeConversationId (e.g. after backend DB reset on Render restart)
      setActiveConversationId(prev => {
        if (prev && !convs.find(c => c.id === prev)) {
          // The active conversation no longer exists on the server — reset silently
          setMessages([])
          setError(null)
          return null
        }
        return prev
      })
    } catch (err) {
      handleAuthFailure(err)
    }
  }, [handleAuthFailure])

  const loadDocuments = useCallback(async () => {
    try {
      const docs = await listDocuments()
      setDocuments(docs)
      const readySet = new Set(docs.filter(d => d.status === 'ready').map(d => d.id))
      setActiveDocumentIds(prev => prev.filter(id => readySet.has(id)))
    } catch (err) {
      handleAuthFailure(err)
    }
  }, [handleAuthFailure])

  const loadProfile = useCallback(async () => {
    try {
      const p = await getProfile()
      setProfile(p)
    } catch (err) {
      handleAuthFailure(err)
    }
  }, [handleAuthFailure])

  const loadUserWorkspace = useCallback(async () => {
    await Promise.all([loadConversations(), loadDocuments(), loadProfile()])
  }, [loadConversations, loadDocuments, loadProfile])

  // Check existing HTTP-only cookie session on initial load
  useEffect(() => {
    let active = true
    ;(async () => {
      try {
        const user = await getMe()
        if (!active) return
        setCurrentUser(user)
        setProfile(user)
        await Promise.all([loadConversations(), loadDocuments()])
      } catch (err: any) {
        if (!active) return
        resetClientSessionState()
        // On initial app load, a 401 simply means the user has no active session yet
        // (or their previous session expired while away). Show the clean login screen
        // without flashing an error banner before they've even tried to log in.
        if (err instanceof UnauthorizedError) {
          console.info('[TinniTalluGPT] No active session on startup:', err.message)
        } else if (err?.message?.includes('Cannot reach the server')) {
          console.warn('[TinniTalluGPT] Could not restore session (server unreachable):', err.message)
        }
      } finally {
        if (active) setAuthChecking(false)
      }
    })()
    return () => { active = false }
  }, [])

  const loginUser = useCallback(async (username: string, password: string) => {
    setAuthError(null)
    try {
      const { user } = await apiLogin(username, password)
      setCurrentUser(user)
      setProfile(user)
      setActiveConversationId(null)
      setMessages([])
      setActiveDocumentIds([])
      await loadUserWorkspace()
    } catch (err: any) {
      // Re-throw so LoginScreen can display the actual error message
      throw err
    }
  }, [loadUserWorkspace])

  const logoutUser = useCallback(async () => {
    try {
      await apiLogout()
    } catch {
      // ignore network errors on logout
    } finally {
      resetClientSessionState()
      setAuthError(null)
    }
  }, [resetClientSessionState])

  const clearAuthError = useCallback(() => setAuthError(null), [])

  const selectConversation = useCallback(async (id: string) => {
    setActiveConversationId(id)
    setIsLoading(true)
    setError(null)
    try {
      const conv = await getConversation(id)
      setMessages(conv.messages || [])
    } catch (err: any) {
      if (handleAuthFailure(err)) return
      // Conversation no longer exists on server (DB reset / Render restart) —
      // remove it from the sidebar silently and start a fresh chat.
      const isGone = err.message?.includes('not found') || err.message?.includes('404') || err.message?.includes('410')
      if (isGone) {
        setConversations(prev => prev.filter(c => c.id !== id))
        setActiveConversationId(null)
        setMessages([])
        setError(null)
      } else {
        setError(err.message || 'Failed to load conversation.')
      }
    } finally {
      setIsLoading(false)
    }
  }, [handleAuthFailure])

  const startNewChat = useCallback(() => {
    setActiveConversationId(null)
    setMessages([])
    setActiveDocumentIds([])
    setError(null)
  }, [])

  const sendMessage = useCallback(async (text: string) => {
    if (!text.trim() || isSending) return
    setIsSending(true)
    setError(null)

    const tempUserMsg: Message = {
      id: `temp-user-${Date.now()}`,
      role: 'user',
      content: text,
      created_at: new Date().toISOString(),
    }
    const tempAssistantId = `temp-assistant-${Date.now()}`
    const tempAssistantMsg: Message = {
      id: tempAssistantId,
      role: 'assistant',
      content: '',
      created_at: new Date().toISOString(),
      streaming: true,
    }

    setMessages(prev => [...prev, tempUserMsg, tempAssistantMsg])

    let conversationId = activeConversationId
    // If the stored conversationId is no longer in our conversations list (stale after
    // a Render DB reset), treat this as a brand-new conversation so the backend
    // creates a fresh one instead of returning "Conversation not found."
    if (conversationId && !conversations.find(c => c.id === conversationId)) {
      conversationId = null
      setActiveConversationId(null)
    }
    let sources: SourceReference[] = []

    const recentHistory = messages
      .filter(m => !m.streaming && m.content.trim() && (m.role === 'user' || m.role === 'assistant'))
      .slice(-10)
      .map(m => ({ role: m.role, content: m.content }))

    try {
      for await (const event of streamChat({
        conversation_id: conversationId || undefined,
        message: text,
        document_ids: activeDocumentIds,
        history: recentHistory,
      })) {
        if (event.type === 'meta') {
          conversationId = event.conversation_id
          sources = event.sources
          setActiveConversationId(event.conversation_id)
        } else if (event.type === 'chunk') {
          setMessages(prev =>
            prev.map(m =>
              m.id === tempAssistantId
                ? { ...m, content: m.content + event.content }
                : m,
            ),
          )
        } else if (event.type === 'done') {
          setMessages(prev =>
            prev.map(m =>
              m.id === tempAssistantId
                ? { ...m, content: event.content ?? m.content, streaming: false, sources }
                : m,
            ),
          )
          await loadConversations()
        } else if (event.type === 'error') {
          throw new Error(event.detail)
        }
      }
    } catch (err: any) {
      if (handleAuthFailure(err)) return
      setMessages(prev =>
        prev.map(m =>
          m.id === tempAssistantId
            ? { ...m, content: err.message || 'Something went wrong. Please try again.', streaming: false }
            : m,
        ),
      )
      setError(err.message || 'Failed to send message.')
    } finally {
      setIsSending(false)
    }
  }, [activeConversationId, activeDocumentIds, conversations, isSending, loadConversations, handleAuthFailure])

  const deleteConv = useCallback(async (id: string) => {
    try {
      await deleteConversation(id)
      setConversations(prev => prev.filter(c => c.id !== id))
      if (activeConversationId === id) startNewChat()
      showToast('Conversation deleted')
    } catch (err: any) {
      if (!handleAuthFailure(err)) {
        setError(err.message || 'Failed to delete conversation.')
      }
    }
  }, [activeConversationId, startNewChat, handleAuthFailure, showToast])

  const clearConvs = useCallback(async () => {
    try {
      await clearAllConversations()
      startNewChat()
      setConversations([])
    } catch (err) {
      handleAuthFailure(err)
    }
  }, [startNewChat, handleAuthFailure])

  const pollDocumentUntilSettled = useCallback((docId: string) => {
    const poll = async (attempts = 0) => {
      if (attempts >= 30) {
        setDocuments(prev =>
          prev.map(d =>
            d.id === docId && d.status === 'processing'
              ? { ...d, status: 'failed', error_message: 'Processing timed out. Please retry.' }
              : d,
          ),
        )
        return
      }
      await new Promise(r => setTimeout(r, 1000))
      try {
        const updated = await getDocument(docId)
        setDocuments(prev => prev.map(d => (d.id === docId ? updated : d)))
        if (updated.status === 'processing') {
          poll(attempts + 1)
        } else if (updated.status === 'ready') {
          setActiveDocumentIds(prev => (prev.includes(docId) ? prev : [...prev, docId]))
        } else if (updated.status === 'failed') {
          setActiveDocumentIds(prev => prev.filter(id => id !== docId))
          if (updated.error_message) setError(updated.error_message)
        }
      } catch (err: any) {
        if (handleAuthFailure(err)) return
        const isNotFound = err?.message?.toLowerCase().includes('not found')
        setDocuments(prev =>
          prev.map(d =>
            d.id === docId
              ? {
                  ...d,
                  status: 'failed',
                  error_message: isNotFound
                    ? 'Document record is missing on the server. Please re-upload.'
                    : err?.message || 'Failed to check document status.',
                }
              : d,
          ),
        )
        setActiveDocumentIds(prev => prev.filter(id => id !== docId))
      }
    }
    poll()
  }, [handleAuthFailure])

  const uploadDoc = useCallback(async (file: File): Promise<Document> => {
    setError(null)
    const doc = await uploadDocument(file, activeConversationId || undefined)
    setDocuments(prev => [doc, ...prev.filter(d => d.id !== doc.id)])

    if (doc.status === 'processing') {
      pollDocumentUntilSettled(doc.id)
    } else if (doc.status === 'ready') {
      setActiveDocumentIds(prev => (prev.includes(doc.id) ? prev : [...prev, doc.id]))
    } else if (doc.status === 'failed') {
      setActiveDocumentIds(prev => prev.filter(id => id !== doc.id))
      if (doc.error_message) setError(doc.error_message)
    }

    return doc
  }, [activeConversationId, pollDocumentUntilSettled])

  const retryDoc = useCallback(async (id: string) => {
    setError(null)
    setDocuments(prev =>
      prev.map(d => (d.id === id ? { ...d, status: 'processing', error_message: undefined } : d)),
    )
    try {
      const updated = await retryDocument(id)
      setDocuments(prev => prev.map(d => (d.id === id ? updated : d)))
      if (updated.status === 'processing') {
        pollDocumentUntilSettled(id)
      } else if (updated.status === 'ready') {
        setActiveDocumentIds(prev => (prev.includes(id) ? prev : [...prev, id]))
        showToast('Document processed and ready')
      } else if (updated.status === 'failed' && updated.error_message) {
        setError(updated.error_message)
      }
    } catch (err: any) {
      if (handleAuthFailure(err)) return
      const msg = err?.message || 'Retry failed. Please re-upload the file.'
      setDocuments(prev =>
        prev.map(d => (d.id === id ? { ...d, status: 'failed', error_message: msg } : d)),
      )
      setError(msg)
    }
  }, [handleAuthFailure, pollDocumentUntilSettled, showToast])

  const removeDoc = useCallback(async (id: string) => {
    try {
      await deleteDocument(id)
      setDocuments(prev => prev.filter(d => d.id !== id))
      setActiveDocumentIds(prev => prev.filter(did => did !== id))
    } catch (err) {
      handleAuthFailure(err)
    }
  }, [handleAuthFailure])

  const clearDocs = useCallback(async () => {
    try {
      await deleteAllDocuments()
      setDocuments([])
      setActiveDocumentIds([])
    } catch (err) {
      handleAuthFailure(err)
    }
  }, [handleAuthFailure])

  const toggleDocumentActive = useCallback((id: string) => {
    setActiveDocumentIds(prev =>
      prev.includes(id) ? prev.filter(d => d !== id) : [...prev, id],
    )
  }, [])

  const saveProfile = useCallback(async (data: Partial<Profile>) => {
    const updated = await updateProfile(data)
    setProfile(updated)
    setCurrentUser(prev => (prev ? { ...prev, name: updated.name, email: updated.email } : prev))
  }, [])

  const toggleSidebar = () => setSidebarOpen(o => !o)

  return (
    <AppContext.Provider
      value={{
        currentUser, authChecking, authError,
        theme, sidebarOpen, conversations, activeConversationId,
        messages, documents, activeDocumentIds,
        profile, isLoading, isSending, error, toast,
        loginUser, logoutUser, clearAuthError,
        setTheme, toggleSidebar, setSidebarOpen,
        loadConversations, selectConversation, startNewChat, sendMessage,
        deleteConv, clearConvs,
        loadDocuments, uploadDoc, retryDoc, removeDoc, clearDocs, toggleDocumentActive,
        loadProfile, saveProfile,
        setError,
      }}
    >
      {children}
    </AppContext.Provider>
  )
}

export function useApp() {
  const ctx = useContext(AppContext)
  if (!ctx) throw new Error('useApp must be used inside AppProvider')
  return ctx
}
