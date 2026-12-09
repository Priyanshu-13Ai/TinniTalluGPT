# TinniTalluGPT

> **Your AI work assistant** — grounded, evidence-based, production-quality.

---

## 1. Project Overview

TinniTalluGPT is a full-stack AI assistant web application built around **factual grounding** and **evidence-based answers**. It integrates with the **Groq API** for fast LLM inference and supports PDF document Q&A, email drafting, job application generation, and general productivity tasks.

### Core Design Principle

> **GROUNDING > CONFIDENCE** | **EVIDENCE > GUESSING** | **REAL TOOL RESULT > ASSUMPTION**

The application runs every user query through a controlled pipeline:

```
USER INPUT → Intent Detection → Context Collection → Document Retrieval → LLM → Response
```

The LLM is explicitly instructed never to fabricate facts, invent document content, or claim success on actions that haven't been confirmed.

---

## 2. LangChain AI & RAG Architecture

```
USER INPUT
  → Intent Detection (LangChain ChatPromptTemplate + ChatGroq structured output)
  → User-Isolated Retrieval (UserIsolatedDocumentRetriever)
      ├── LangChain Chroma + HuggingFaceEmbeddings (all-MiniLM-L6-v2) [when ENABLE_CHROMA=true]
      └── BM25 SQL Fallback (DocumentChunk table in PostgreSQL / SQLite)
  → Grounded Context Injection (<DOCUMENT_EVIDENCE>)
  → ChatGroq (ainvoke / astream SSE)
  → Response Sanitizer (sanitize_ai_response)
```

### LangChain Components Integrated
- `langchain` / `langchain-core`: `ChatPromptTemplate`, `MessagesPlaceholder`, `BaseRetriever`, `SystemMessage`, `HumanMessage`, `AIMessage`
- `langchain-groq`: `ChatGroq` (`GROQ_MODEL` primary, `GROQ_FAST_MODEL` for intent classification)
- `langchain-community`: `PyPDFLoader`, `TextLoader`
- `langchain-text-splitters`: `RecursiveCharacterTextSplitter`
- `langchain-huggingface`: `HuggingFaceEmbeddings` (`all-MiniLM-L6-v2`)
- `langchain-chroma`: `Chroma` vector store with user & document metadata isolation
- `langchain-classic`: `create_stuff_documents_chain`, `create_retrieval_chain` in `rag_service.py`

## 3. Directory Structure

```
tinnitallu-gpt/
├── backend/                # FastAPI Python backend
│   ├── app/
│   │   ├── main.py         # FastAPI app entry point
│   │   ├── config.py       # Environment configuration
│   │   ├── models/         # SQLAlchemy ORM models
│   │   ├── schemas/        # Pydantic request/response schemas
│   │   ├── routes/         # API route handlers
│   │   │   ├── chat.py
│   │   │   ├── documents.py
│   │   │   ├── tools.py    # Email, application, job analysis
│   │   │   └── profile.py
│   │   ├── services/       # Business logic
│   │   │   ├── llm_service.py       # Groq API abstraction
│   │   │   ├── chat_service.py      # Chat pipeline + intent routing
│   │   │   ├── document_service.py  # PDF processing + vector search
│   │   │   ├── email_service.py     # Email drafting
│   │   │   └── application_service.py # Application generation + JD analysis
│   │   ├── prompts/        # Prompt templates (system, pdf_qa, email, etc.)
│   │   └── utils/
│   ├── uploads/            # Uploaded files (gitignored)
│   ├── chroma_db/          # ChromaDB vector store (gitignored)
│   └── requirements.txt
│
└── frontend/               # React + TypeScript frontend
    ├── src/
    │   ├── App.tsx          # Root component
    │   ├── AppContext.tsx   # Global state management
    │   ├── api.ts           # Backend API client (no Groq key here)
    │   ├── components/
    │   │   ├── Sidebar.tsx
    │   │   ├── ChatWindow.tsx
    │   │   ├── MessageBubble.tsx
    │   │   ├── ChatInput.tsx
    │   │   ├── EmptyState.tsx
    │   │   ├── SettingsModal.tsx
    │   │   ├── ProfileModal.tsx
    │   │   └── Logo.tsx
    │   ├── styles.css       # All component styles
    │   └── index.css        # Global styles + CSS variables
    └── vite.config.ts       # Vite dev server with backend proxy
```

---

## 3. Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite |
| Styling | Pure CSS with CSS custom properties (no framework) |
| Markdown | react-markdown, remark-gfm, react-syntax-highlighter |
| Backend | Python 3.12, FastAPI, Uvicorn |
| ORM | SQLAlchemy 2.0 (async) |
| Database | SQLite (async via aiosqlite) — PostgreSQL ready |
| LLM | Groq API via LangChain `ChatGroq` (`langchain-groq`) |
| RAG & Loaders | LangChain (`PyPDFLoader`, `TextLoader`, `RecursiveCharacterTextSplitter`, `create_retrieval_chain`) |
| Vector Store | LangChain `Chroma` + `HuggingFaceEmbeddings` (`all-MiniLM-L6-v2`) with BM25 SQL fallback |
| Validation | Pydantic v2 |

---

## 4. Environment Variables

### Backend (`backend/.env`)

Copy `backend/.env.example` to `backend/.env` and fill in your values:

```env
# Required
GROQ_API_KEY=gsk_your_key_here

# Optional — defaults shown
GROQ_MODEL=llama-3.3-70b-versatile
GROQ_MAX_TOKENS=4096
GROQ_TEMPERATURE=0.3

APP_ENV=development
SECRET_KEY=change-me-in-production
ALLOWED_ORIGINS=http://localhost:5173

DATABASE_URL=sqlite+aiosqlite:///./tinnitallu.db
UPLOAD_DIR=./uploads
MAX_FILE_SIZE_MB=20
CHROMA_DB_PATH=./chroma_db
```

### Frontend (`frontend/.env`)

```env
VITE_API_URL=http://localhost:8000
```

> The frontend communicates through the Vite dev proxy (`/api → localhost:8000`). The Groq API key is **never** in the frontend.

---

## 5. Installation

### Prerequisites

- Python 3.10+ (tested on 3.12)
- Node.js 18+ (tested on 24)
- npm 9+

### Backend

```bash
cd tinnitallu-gpt/backend

# Create virtual environment (recommended)
python -m venv venv
venv\Scripts\activate      # Windows
# source venv/bin/activate # macOS/Linux

# Install dependencies
pip install -r requirements.txt

# Set up environment
copy .env.example .env
# Edit .env and add your GROQ_API_KEY
```

### Frontend

```bash
cd tinnitallu-gpt/frontend
npm install
copy .env.example .env
```

---

## 6. Running the App

### Start the backend

```bash
cd backend
uvicorn app.main:app --reload --port 8000
```

The backend will:
- Initialize the SQLite database automatically
- Create the `uploads/` and `chroma_db/` directories
- Log a warning if `GROQ_API_KEY` is not set

### Start the frontend

```bash
cd frontend
npm run dev
```

Open: **http://localhost:5173**

The Vite dev server proxies `/api` requests to `http://localhost:8000`, so no CORS issues during development.

---

## 7. Groq API Setup

1. Sign up at [console.groq.com](https://console.groq.com)
2. Create an API key
3. Add it to `backend/.env`:
   ```
   GROQ_API_KEY=gsk_...
   ```

**To change the model**, edit `GROQ_MODEL` in `.env`. Available models include:
- `llama-3.3-70b-versatile` (default, recommended)
- `llama-3.1-8b-instant` (faster, smaller)
- `mixtral-8x7b-32768`
- `gemma2-9b-it`

The model is configured only on the backend — no frontend changes required.

---

## 8. PDF Processing

PDF upload flow:
1. File is uploaded to `/api/documents/upload`
2. Backend saves it to `uploads/` with a sanitized filename
3. `pypdf` extracts text page by page
4. Text is chunked (800 chars with 150 char overlap)
5. Chunks are embedded with `sentence-transformers/all-MiniLM-L6-v2`
6. Embeddings stored in ChromaDB

For PDF Q&A:
- User query is embedded and matched against ChromaDB
- Top-5 most relevant chunks (above similarity threshold 0.3) are retrieved
- Only those chunks are sent to the LLM — not the whole document
- Sources (filename + page number) are shown in the UI

---

## 9. Database Setup

The app uses SQLite by default. Tables are created automatically on first run.

**Tables:**
- `users` — profile information
- `conversations` — chat sessions
- `messages` — individual messages (role, content, intent)
- `documents` — uploaded document metadata
- `document_chunks` — text chunks with page numbers

**To use PostgreSQL:**

```env
DATABASE_URL=postgresql+asyncpg://user:password@localhost/tinnitallu
```

Install the driver:
```bash
pip install asyncpg
```

---

## 10. API Endpoints

| Method | Path | Description |
|---|---|---|
| POST | `/api/chat` | Chat (streaming SSE or JSON) |
| POST | `/api/conversations` | Create new conversation |
| GET | `/api/conversations` | List conversations |
| GET | `/api/conversations/{id}` | Get conversation with messages |
| DELETE | `/api/conversations/{id}` | Delete conversation |
| DELETE | `/api/conversations` | Clear all conversations |
| POST | `/api/documents/upload` | Upload PDF/TXT |
| GET | `/api/documents` | List documents |
| GET | `/api/documents/{id}` | Get document status |
| DELETE | `/api/documents/{id}` | Delete document |
| DELETE | `/api/documents` | Delete all documents |
| POST | `/api/email/draft` | Email operations |
| POST | `/api/application/generate` | Application generation |
| POST | `/api/job/analyze` | Job description analysis |
| GET | `/api/profile` | Get profile |
| PATCH | `/api/profile` | Update profile |
| GET | `/health` | Backend health check |
| GET | `/docs` | FastAPI Swagger UI |

---

## 11. Security Notes

- **API key is backend-only** — `GROQ_API_KEY` is never sent to or stored in the frontend
- **File validation** — Only `.pdf` and `.txt` are accepted; size limit enforced (default 20MB)
- **Filename sanitization** — Uploaded filenames are sanitized before storage
- **CORS** — Configured via `ALLOWED_ORIGINS` env variable
- **Input validation** — All requests validated via Pydantic schemas
- **No stack traces to users** — All errors return friendly messages; technical details go to logs
- **`.env` files are gitignored** — Never commit real credentials

---

## 12. Deployment Instructions

### Production Backend

```bash
# Install production dependencies
pip install gunicorn

# Run with gunicorn
gunicorn app.main:app -w 4 -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000
```

Set in production `.env`:
```env
APP_ENV=production
SECRET_KEY=your-strong-random-secret
ALLOWED_ORIGINS=https://yourdomain.com
DATABASE_URL=postgresql+asyncpg://...
```

### Production Frontend

```bash
cd frontend
npm run build
# Serve the dist/ folder with nginx, Cloudflare Pages, Vercel, etc.
```

For nginx, proxy `/api` to the backend.

---

## 13. Features

| Feature | Status |
|---|---|
| Chat with Groq | ✅ Working |
| Streaming responses | ✅ Working |
| New chat | ✅ Working |
| Conversation history | ✅ Working |
| PDF upload | ✅ Working |
| PDF text extraction | ✅ Working |
| PDF Q&A with sources | ✅ Working |
| PDF summary | ✅ Working |
| Email drafting | ✅ Working |
| Application generation | ✅ Working |
| Job description analysis | ✅ Working |
| Intent detection | ✅ Working |
| Hallucination defense | ✅ Working |
| Dark/light mode | ✅ Working |
| Responsive design | ✅ Working |
| Profile management | ✅ Working |
| Voice input | ⚠ UI only (not configured) |
| Email sending | ⚠ Drafting only (no SMTP configured) |

---

## 14. Future Improvements

- [ ] Gmail / SMTP integration for actual email sending
- [ ] Multi-user authentication (JWT)
- [ ] Speech-to-text via Whisper API
- [ ] Image/screenshot upload support
- [ ] Conversation export (PDF, Markdown)
- [ ] PostgreSQL migration script
- [ ] Semantic conversation search
- [ ] More Groq model options in Settings UI
- [ ] Rate limiting with Redis
- [ ] File sharing between conversations
