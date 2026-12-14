"""Document processing service using LangChain loaders, splitters, Chroma vector store, and BM25 fallback.

Database (Document + DocumentChunk) is the durable source of truth.
When ENABLE_CHROMA=true, HuggingFaceEmbeddings (all-MiniLM-L6-v2) + LangChain Chroma
are used for vector similarity search, with automatic rebuild from DocumentChunk rows
and BM25 keyword hybrid fallback.
"""

from __future__ import annotations
import asyncio
import logging
import re
import uuid
from collections import Counter
from pathlib import Path
from typing import Optional

import aiofiles
from langchain_core.documents import Document as LCDocument
from langchain_text_splitters import RecursiveCharacterTextSplitter
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.tables import Document, DocumentChunk

logger = logging.getLogger(__name__)
settings = get_settings()

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200
TOP_K = 8
SIMILARITY_THRESHOLD = 0.05

_text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=CHUNK_SIZE,
    chunk_overlap=CHUNK_OVERLAP,
    separators=["\n\n", "\n", ". ", " ", ""],
)

_hf_embeddings = None
_chroma_unavailable = False


def _clean_text(text: str) -> str:
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def _tokenize(text: str) -> list[str]:
    """Simple word tokenizer — lowercase, letters+digits only."""
    return re.findall(r"[a-z0-9]+", text.lower())


def _bm25_score(query_tokens: list[str], doc_tokens: list[str], avgdl: float, k1: float = 1.5, b: float = 0.75) -> float:
    """BM25 scoring for a single document chunk."""
    score = 0.0
    doc_len = len(doc_tokens)
    tf = Counter(doc_tokens)
    for token in query_tokens:
        if token not in tf:
            continue
        f = tf[token]
        idf = 1.0
        numerator = f * (k1 + 1)
        denominator = f + k1 * (1 - b + b * doc_len / max(avgdl, 1))
        score += idf * numerator / denominator
    return score


async def save_upload(file_content: bytes, filename: str) -> Path:
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^\w\-.]", "_", filename)
    unique_name = f"{uuid.uuid4().hex}_{safe_name}"
    file_path = upload_dir / unique_name
    async with aiofiles.open(file_path, "wb") as f:
        await f.write(file_content)
    logger.info("FILE_SAVED path=%s size=%d", file_path, len(file_content))
    return file_path


def _load_langchain_documents_sync(file_path: Path, filename: str) -> list[LCDocument]:
    """Load PDF (PyPDFLoader) or TXT (TextLoader) into LangChain Document objects."""
    from langchain_community.document_loaders import PyPDFLoader, TextLoader

    if file_path.suffix.lower() == ".txt":
        loader = TextLoader(str(file_path), encoding="utf-8", autodetect_encoding=True)
        docs = loader.load()
        for d in docs:
            d.page_content = _clean_text(d.page_content)
            d.metadata["page"] = 0
            d.metadata["page_number"] = 1
            d.metadata["source"] = filename
        return docs

    loader = PyPDFLoader(str(file_path))
    docs = loader.load()
    for idx, d in enumerate(docs):
        d.page_content = _clean_text(d.page_content)
        page_zero = d.metadata.get("page", idx)
        d.metadata["page_number"] = int(page_zero) + 1 if isinstance(page_zero, int) else idx + 1
        d.metadata["source"] = filename
    return docs


async def extract_text_from_file(file_path: Path, filename: str = "") -> list[dict]:
    """Extract text using LangChain loaders, returning list of {page, text} dicts."""
    docs = await asyncio.to_thread(_load_langchain_documents_sync, file_path, filename or file_path.name)
    return [{"page": d.metadata.get("page_number", i + 1), "text": d.page_content} for i, d in enumerate(docs)]


def _get_embeddings():
    """Lazy-load HuggingFaceEmbeddings (all-MiniLM-L6-v2) singleton."""
    global _hf_embeddings
    if _hf_embeddings is None:
        from langchain_huggingface import HuggingFaceEmbeddings
        _hf_embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
    return _hf_embeddings


def _get_chroma_vectorstore(doc_id: str):
    """Build a LangChain Chroma vector store instance scoped to a document collection."""
    from langchain_chroma import Chroma
    col_name = f"doc_{doc_id.replace('-', '_')}"
    return Chroma(
        collection_name=col_name,
        embedding_function=_get_embeddings(),
        persist_directory=get_settings().chroma_db_path,
    )


def _delete_chroma_collection(doc_id: str) -> None:
    """Remove any existing ChromaDB collection for this document (best effort)."""
    try:
        import chromadb
        client = chromadb.PersistentClient(path=get_settings().chroma_db_path)
        col_name = f"doc_{doc_id.replace('-', '_')}"
        client.delete_collection(col_name)
    except Exception:
        pass


def _store_in_chroma_sync(
    doc_id: str,
    user_id: str,
    filename: str,
    chunk_rows: list[tuple[str, str, int, int]],
) -> bool:
    _delete_chroma_collection(doc_id)
    vectorstore = _get_chroma_vectorstore(doc_id)
    lc_docs = [
        LCDocument(
            page_content=content,
            metadata={
                "document_id": doc_id,
                "user_id": user_id,
                "filename": filename,
                "source": filename,
                "page_number": page_number,
                "chunk_index": chunk_index,
                "chunk_id": chunk_id,
            },
        )
        for chunk_id, content, page_number, chunk_index in chunk_rows
    ]
    ids = [r[0] for r in chunk_rows]
    batch_size = 100
    for i in range(0, len(lc_docs), batch_size):
        vectorstore.add_documents(documents=lc_docs[i:i + batch_size], ids=ids[i:i + batch_size])
    return True


async def _try_store_in_chroma(
    doc_id: str,
    user_id: str,
    filename: str,
    chunks: list[DocumentChunk],
) -> bool:
    """Try to embed and store chunks in LangChain Chroma when enabled; else use BM25 SQL index."""
    global _chroma_unavailable
    if not get_settings().enable_chroma or _chroma_unavailable:
        logger.info("VECTOR_INDEX_COMPLETED doc_id=%s backend=bm25_sql", doc_id)
        return False

    try:
        logger.info("EMBEDDING_STARTED doc_id=%s chunks=%d", doc_id, len(chunks))
        chunk_rows = [(c.id, c.content, c.page_number, c.chunk_index) for c in chunks]
        ok = await asyncio.wait_for(
            asyncio.to_thread(_store_in_chroma_sync, doc_id, user_id, filename, chunk_rows),
            timeout=15.0,
        )
        if ok:
            logger.info("EMBEDDING_COMPLETED doc_id=%s", doc_id)
            logger.info("VECTOR_INDEX_COMPLETED doc_id=%s backend=langchain_chroma", doc_id)
        return ok
    except ImportError:
        _chroma_unavailable = True
        logger.info("VECTOR_INDEX_COMPLETED doc_id=%s backend=bm25_sql (chroma/hf not installed)", doc_id)
        return False
    except Exception as exc:
        _chroma_unavailable = True
        logger.warning("LangChain Chroma store failed/timed out for doc_id=%s: %s (using BM25 SQL index)", doc_id, exc)
        return False


async def process_document(doc_id: str, file_path: Path, filename: str, db: AsyncSession) -> None:
    """Load via LangChain, split with RecursiveCharacterTextSplitter, index, and mark Document ready."""
    doc = await db.get(Document, doc_id)
    if not doc:
        logger.warning("DOCUMENT_PROCESSING_FAILED doc_id=%s reason=document_row_missing", doc_id)
        return

    try:
        if not file_path.exists():
            raise FileNotFoundError(f"Uploaded file not found at {file_path}")

        logger.info("TEXT_EXTRACTION_STARTED doc_id=%s filename=%s", doc_id, filename)
        raw_lc_docs = await asyncio.to_thread(_load_langchain_documents_sync, file_path, filename)
        total_pages = len(raw_lc_docs)
        logger.info("TEXT_EXTRACTION_COMPLETED doc_id=%s pages=%d", doc_id, total_pages)

        non_empty_docs = [d for d in raw_lc_docs if d.page_content.strip()]
        split_docs = _text_splitter.split_documents(non_empty_docs) if non_empty_docs else []

        all_chunks: list[DocumentChunk] = []
        for idx, sd in enumerate(split_docs):
            content = sd.page_content.strip()
            if not content:
                continue
            page_num = int(sd.metadata.get("page_number", 1))
            all_chunks.append(
                DocumentChunk(
                    id=str(uuid.uuid4()),
                    document_id=doc_id,
                    chunk_index=idx,
                    page_number=page_num,
                    content=content,
                    char_count=len(content),
                )
            )

        logger.info("CHUNKING_COMPLETED doc_id=%s chunks=%d", doc_id, len(all_chunks))

        if not all_chunks:
            doc.status = "failed"
            doc.page_count = total_pages
            doc.error_message = "Could not extract readable text from this PDF."
            await db.commit()
            logger.warning("DOCUMENT_PROCESSING_FAILED doc_id=%s reason=no_extractable_text", doc_id)
            return

        await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc_id))
        for chunk in all_chunks:
            db.add(chunk)

        await _try_store_in_chroma(doc_id, doc.user_id, filename, all_chunks)

        doc.status = "ready"
        doc.page_count = total_pages
        doc.error_message = None
        await db.commit()
        logger.info("DOCUMENT_READY doc_id=%s chunks=%d pages=%d", doc_id, len(all_chunks), total_pages)

    except Exception as exc:
        logger.error("DOCUMENT_PROCESSING_FAILED doc_id=%s error=%s", doc_id, exc, exc_info=True)
        await db.rollback()
        doc = await db.get(Document, doc_id)
        if doc:
            doc.status = "failed"
            doc.error_message = (
                f"Document processing failed: {exc}"
                if isinstance(exc, (ValueError, FileNotFoundError))
                else "Could not process this PDF. The file may be corrupted or in an unsupported format."
            )
            await db.commit()


async def recover_stale_processing_documents(db: AsyncSession) -> int:
    """Detect documents left in 'processing' after an interrupted server restart."""
    result = await db.execute(select(Document).where(Document.status == "processing"))
    stale_docs = result.scalars().all()
    if not stale_docs:
        return 0

    recovered = 0
    for doc in stale_docs:
        chunk_res = await db.execute(
            select(DocumentChunk).where(DocumentChunk.document_id == doc.id).limit(1)
        )
        has_chunks = chunk_res.scalar_one_or_none() is not None
        if has_chunks and doc.page_count > 0:
            doc.status = "ready"
            doc.error_message = None
            logger.info("Recovered stale processing doc %s -> ready (chunks present)", doc.id)
        else:
            await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
            file_exists = bool(doc.file_path and Path(doc.file_path).exists())
            doc.status = "failed"
            doc.error_message = (
                "Processing was interrupted by a server restart. Click Retry to process again."
                if file_exists
                else "Processing was interrupted and the uploaded file is no longer available. Please re-upload."
            )
            logger.warning("Marked stale processing doc %s -> failed (file_exists=%s)", doc.id, file_exists)
        recovered += 1

    await db.commit()
    return recovered


def _query_chroma_sync(doc_id: str, user_id: Optional[str], query: str, top_k: int) -> list[dict] | None:
    vectorstore = _get_chroma_vectorstore(doc_id)
    try:
        count = vectorstore._collection.count()
    except Exception:
        return None
    if count == 0:
        return None

    where_filter = {"user_id": user_id} if user_id else None
    pairs = vectorstore.similarity_search_with_score(
        query,
        k=min(top_k, count),
        filter=where_filter,
    )
    results = []
    for lc_doc, distance in pairs:
        similarity = max(0.0, 1.0 - float(distance))
        meta = lc_doc.metadata or {}
        results.append({
            "content": lc_doc.page_content,
            "document_id": meta.get("document_id", doc_id),
            "filename": meta.get("filename", meta.get("source", "Unknown")),
            "page_number": meta.get("page_number", 0),
            "chunk_id": meta.get("chunk_id", ""),
            "similarity": similarity,
        })
    return results


async def _retrieve_from_chroma(
    doc_id: str,
    query: str,
    top_k: int,
    db: Optional[AsyncSession] = None,
    user_id: Optional[str] = None,
) -> list[dict] | None:
    """Try LangChain Chroma retrieval; rebuild from DocumentChunk rows if missing after restart."""
    global _chroma_unavailable
    if not get_settings().enable_chroma or _chroma_unavailable:
        return None
    try:
        results = await asyncio.wait_for(
            asyncio.to_thread(_query_chroma_sync, doc_id, user_id, query, top_k),
            timeout=10.0,
        )
        if results is not None:
            return results

        if db is None:
            return None
        chunk_res = await db.execute(
            select(DocumentChunk).where(DocumentChunk.document_id == doc_id).order_by(DocumentChunk.chunk_index)
        )
        db_chunks = chunk_res.scalars().all()
        if not db_chunks:
            return None
        doc = await db.get(Document, doc_id)
        if user_id and doc and doc.user_id != user_id:
            return None
        filename = doc.filename if doc else "Unknown"
        owner_id = doc.user_id if doc else (user_id or "")
        rebuilt = await _try_store_in_chroma(doc_id, owner_id, filename, list(db_chunks))
        if not rebuilt:
            return None
        return await asyncio.wait_for(
            asyncio.to_thread(_query_chroma_sync, doc_id, user_id, query, top_k),
            timeout=10.0,
        )
    except ImportError:
        _chroma_unavailable = True
        return None
    except Exception as exc:
        logger.warning("LangChain Chroma retrieval failed: %s", exc)
        return None


async def _retrieve_keyword(
    doc_id: str,
    query: str,
    db: AsyncSession,
    top_k: int,
    threshold: float,
    user_id: Optional[str] = None,
) -> list[dict]:
    """BM25-style keyword retrieval from SQL chunks with user ownership check."""
    doc = await db.get(Document, doc_id)
    if not doc or (user_id and doc.user_id != user_id):
        return []

    result = await db.execute(
        select(DocumentChunk).where(DocumentChunk.document_id == doc_id)
    )
    chunks = result.scalars().all()
    if not chunks:
        return []

    query_tokens = _tokenize(query)
    if not query_tokens:
        return []

    avgdl = sum(c.char_count for c in chunks) / len(chunks) / 5
    scored = []
    for chunk in chunks:
        doc_tokens = _tokenize(chunk.content)
        score = _bm25_score(query_tokens, doc_tokens, avgdl)
        if score >= threshold:
            scored.append((score, chunk))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "content": chunk.content,
            "document_id": doc_id,
            "filename": doc.filename,
            "page_number": chunk.page_number,
            "chunk_id": chunk.id,
            "similarity": score,
        }
        for score, chunk in scored[:top_k]
    ]


async def _retrieve_overview_chunks(
    doc_id: str,
    db: AsyncSession,
    top_k: int,
    user_id: Optional[str] = None,
) -> list[dict]:
    """Return representative leading chunks ordered by chunk_index for broad summary/overview queries."""
    doc = await db.get(Document, doc_id)
    if not doc or (user_id and doc.user_id != user_id):
        return []

    result = await db.execute(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == doc_id)
        .order_by(DocumentChunk.chunk_index)
        .limit(top_k)
    )
    chunks = result.scalars().all()
    return [
        {
            "content": chunk.content,
            "document_id": doc_id,
            "filename": doc.filename,
            "page_number": chunk.page_number,
            "chunk_id": chunk.id,
            "similarity": 0.1,
        }
        for chunk in chunks
    ]


async def retrieve_relevant_chunks(
    doc_ids: list[str],
    query: str,
    top_k: int = TOP_K,
    threshold: float = SIMILARITY_THRESHOLD,
    db: Optional[AsyncSession] = None,
    intent: Optional[str] = None,
    user_id: Optional[str] = None,
) -> list[dict]:
    """Hybrid retrieval merging LangChain Chroma similarity search and BM25 keyword scoring,
    enforcing user-level isolation and overview fallback.
    """
    merged_by_id: dict[str, dict] = {}

    for doc_id in doc_ids:
        chroma_results = await _retrieve_from_chroma(doc_id, query, top_k, db=db, user_id=user_id)
        if chroma_results is not None:
            for r in chroma_results:
                if r["similarity"] >= threshold:
                    key = r["chunk_id"] or f"{r['document_id']}:{r['page_number']}:{r['content'][:40]}"
                    merged_by_id[key] = r

        if db is not None:
            kw_results = await _retrieve_keyword(doc_id, query, db, top_k, threshold, user_id=user_id)
            for r in kw_results:
                cid = r["chunk_id"]
                if cid in merged_by_id:
                    merged_by_id[cid]["similarity"] = max(merged_by_id[cid]["similarity"], r["similarity"]) + 0.25
                else:
                    merged_by_id[cid] = r

    results = sorted(merged_by_id.values(), key=lambda x: x["similarity"], reverse=True)[:top_k]

    if db is not None and intent in {"PDF_SUMMARY", "PDF_QA", "PDF_EXTRACTION", "UNKNOWN", "TEXT_SUMMARY"}:
        overview_triggers = {"all", "about", "summary", "summarize", "overview", "describe", "explain", "document", "pdf", "file", "contents", "resume", "cv"}
        q_tokens = set(_tokenize(query))
        if not results or (len(results) < top_k and (intent == "PDF_SUMMARY" or bool(q_tokens & overview_triggers))):
            seen_ids = {r.get("chunk_id") for r in results if r.get("chunk_id")}
            per_doc = max(1, top_k // max(len(doc_ids), 1))
            for doc_id in doc_ids:
                for ov in await _retrieve_overview_chunks(doc_id, db, per_doc, user_id=user_id):
                    if ov.get("chunk_id") not in seen_ids and len(results) < top_k:
                        results.append(ov)
                        seen_ids.add(ov.get("chunk_id"))

    return results


def build_context_string(chunks: list[dict]) -> str:
    if not chunks:
        return ""
    return "\n\n---\n\n".join(chunk["content"] for chunk in chunks if chunk.get("content"))
