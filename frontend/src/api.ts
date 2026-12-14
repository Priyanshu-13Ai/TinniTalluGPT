// API client — communicates with the FastAPI backend

const API_ROOT = (import.meta.env.VITE_API_URL ?? '').replace(/\/$/, '')
const API_BASE = API_ROOT ? `${API_ROOT}/api` : '/api'

if (import.meta.env.DEV) {
  console.info('[TINNI.AI] API_BASE =', API_BASE)
}
if (!API_ROOT && import.meta.env.PROD) {
  console.error(
    '[TINNI.AI] VITE_API_URL is not set! ' +
    'Set it to your Render backend URL in Vercel environment variables.',
  )
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const target = `${API_BASE}${path}`
  const fetchInit: RequestInit = {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(options?.headers as Record<string, string> | undefined),
    },
  }

  let res: Response
  try {
    res = await fetch(target, fetchInit)
  } catch {
    // Retry once after 1.5s in case Render free tier is waking up from sleep
    await new Promise(r => setTimeout(r, 1500))
    try {
      res = await fetch(target, fetchInit)
    } catch (networkErr: any) {
      console.error('[TINNI.AI] Network error reaching', target, networkErr)
      throw new Error(
        `Cannot reach the server (${API_ROOT || 'same-origin'}). ` +
        `If the server just restarted or is waking up, wait 15 seconds and try again. ` +
        `(${networkErr?.message ?? 'Failed to fetch'})`,
      )
    }
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }))
    throw new Error(err.detail || `Request failed: ${res.status}`)
  }
  return res.json()
}

// ─── Types ───────────────────────────────────────────────────────────────────

export interface SourceReference {
  document_id: string
  filename: string
  page_number: number
  excerpt: string
}

export interface Message {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  intent?: string
  created_at: string
  sources?: SourceReference[]
  streaming?: boolean
}

export interface Conversation {
  id: string
  title: string
  created_at: string
  updated_at: string
  messages?: Message[]
}

export interface Document {
  id: string
  filename: string
  file_size: number
  page_count: number
  status: 'processing' | 'ready' | 'failed'
  error_message?: string
  created_at: string
}

export interface Profile {
  id: string
  name: string
  email?: string
  avatar_url?: string
  created_at: string
}

export interface EmailRequest {
  action: string
  input_text: string
  context?: string
  tone?: string
}

export interface EmailResponse {
  subject?: string
  body: string
  tone: string
  action: string
}

export interface ApplicationRequest {
  action: string
  resume_text: string
  job_description: string
  additional_info?: string
  specific_question?: string
}

export interface JobAnalysisRequest {
  job_description: string
  resume_text?: string
}

// ─── Chat ────────────────────────────────────────────────────────────────────

export type StreamEvent =
  | { type: 'meta'; conversation_id: string; intent: string; sources: SourceReference[] }
  | { type: 'chunk'; content: string }
  | { type: 'done'; conversation_id: string; content?: string }
  | { type: 'error'; detail: string }

export async function* streamChat(params: {
  conversation_id?: string
  message: string
  document_ids?: string[]
  history?: { role: string; content: string }[]
}): AsyncGenerator<StreamEvent> {
  let res: Response
  try {
    res = await fetch(`${API_BASE}/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...params, stream: true }),
    })
  } catch (networkErr: any) {
    yield { type: 'error', detail: `Cannot reach the server. (${networkErr?.message ?? 'Failed to fetch'})` }
    return
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Chat request failed' }))
    yield { type: 'error', detail: err.detail || 'Chat request failed' }
    return
  }
  const reader = res.body!.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() || ''
    for (const line of lines) {
      if (line.startsWith('data: ')) {
        try {
          const data = JSON.parse(line.slice(6))
          yield data as StreamEvent
        } catch {
          // skip malformed
        }
      }
    }
  }
}

// ─── Conversations ───────────────────────────────────────────────────────────

export const listConversations = (): Promise<Conversation[]> =>
  request<Conversation[]>('/conversations')

export const createConversation = (): Promise<Conversation> =>
  request<Conversation>('/conversations', { method: 'POST' })

export const getConversation = (id: string): Promise<Conversation> =>
  request<Conversation>(`/conversations/${id}`)

export const deleteConversation = (id: string): Promise<void> =>
  request<void>(`/conversations/${id}`, { method: 'DELETE' })

export const clearAllConversations = (): Promise<void> =>
  request<void>('/conversations', { method: 'DELETE' })

// ─── Documents ───────────────────────────────────────────────────────────────

export const listDocuments = (): Promise<Document[]> =>
  request<Document[]>('/documents')

export const getDocument = (id: string): Promise<Document> =>
  request<Document>(`/documents/${id}`)

export const retryDocument = (id: string): Promise<Document> =>
  request<Document>(`/documents/${id}/retry`, { method: 'POST' })

export const deleteDocument = (id: string): Promise<void> =>
  request<void>(`/documents/${id}`, { method: 'DELETE' })

export const deleteAllDocuments = (): Promise<void> =>
  request<void>('/documents', { method: 'DELETE' })

export async function uploadDocument(file: File, conversationId?: string): Promise<Document> {
  const form = new FormData()
  form.append('file', file)
  if (conversationId) form.append('conversation_id', conversationId)
  let res: Response
  try {
    res = await fetch(`${API_BASE}/documents/upload`, {
      method: 'POST',
      body: form,
    })
  } catch (networkErr: any) {
    throw new Error(`Cannot reach the server. (${networkErr?.message ?? 'Failed to fetch'})`)
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Upload failed' }))
    throw new Error(err.detail || 'Upload failed')
  }
  return res.json()
}

// ─── Email ───────────────────────────────────────────────────────────────────

export const draftEmail = (req: EmailRequest): Promise<EmailResponse> =>
  request<EmailResponse>('/email/draft', { method: 'POST', body: JSON.stringify(req) })

// ─── Application ─────────────────────────────────────────────────────────────

export const generateApplication = (req: ApplicationRequest) =>
  request('/application/generate', { method: 'POST', body: JSON.stringify(req) })

export const analyzeJob = (req: JobAnalysisRequest) =>
  request('/job/analyze', { method: 'POST', body: JSON.stringify(req) })

// ─── Profile ─────────────────────────────────────────────────────────────────

export const getProfile = (): Promise<Profile> =>
  request<Profile>('/profile')

export const updateProfile = (data: Partial<Profile>): Promise<Profile> =>
  request<Profile>('/profile', { method: 'PATCH', body: JSON.stringify(data) })
