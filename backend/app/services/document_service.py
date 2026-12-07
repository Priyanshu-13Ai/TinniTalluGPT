"""Document processing service: PDF extraction, chunking, vector/BM25 hybrid retrieval, and recovery.

Database (Document + DocumentChunk) is the durable source of truth.
ChromaDB vector indexing is used when chromadb + sentence-transformers are installed,
with automatic rebuild from DocumentChunk rows and BM25 keyword hybrid scoring.
"""

from __future__ import annotations
import asyncio
import logging
import uuid
import re
from pathlib import Path
from collections import Counter
from typing import Optional

import aiofiles
from pypdf import PdfReader
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete

from app.config import get_settings
from app.models.tables import Document, DocumentChunk

logger = logging.getLogger(__name__)
settings = get_settings()

CHUNK_SIZE = 800           # characters per chunk
CHUNK_OVERLAP = 150        # overlap between chunks
TOP_K = 5                  # number of chunks to retrieve
SIMILARITY_THRESHOLD = 0.05  # minimum score for retrieval


def _clean_text(text: str) -> str:
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def _chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    if not text:
        return []
    chunks: list[str] = []
    start = 0
    step = max(chunk_size - overlap, 1)
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(chunk)
        if end >= len(text):
            break
        start += step
    return chunks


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


def _extract_pdf_pages_sync(file_path: Path) -> list[dict]:
    reader = PdfReader(str(file_path))
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
            pages.append({"page": i, "text": _clean_text(text)})
        except Exception as exc:
            logger.warning("Page %d extraction failed: %s", i, exc)
            pages.append({"page": i, "text": ""})
    return pages


async def extract_text_from_file(file_path: Path) -> list[dict]:
    """Extract text from PDF or TXT, returning list of {page, text} dicts."""
    if file_path.suffix.lower() == ".txt":
        async with aiofiles.open(file_path, "r", encoding="utf-8", errors="replace") as f:
            content = await f.read()
        return [{"page": 1, "text": _clean_text(content)}]

    return await asyncio.to_thread(_extract_pdf_pages_sync, file_path)


def _delete_chroma_collection(doc_id: str) -> None:
    """Remove any existing ChromaDB collection for this document (best effort)."""
    try:
        import chromadb
        client = chromadb.PersistentClient(path=settings.chroma_db_path)
        col_name = f"doc_{doc_id.replace('-', '_')}"
        client.delete_collection(col_name)
    except Exception:
        pass


_chroma_ef = None
_chroma_unavailable = False


def _get_chroma_client_and_ef():
    global _chroma_ef, _chroma_unavailable
    if _chroma_unavailable:
        return None, None
    import chromadb
    from chromadb.utils import embedding_functions

    if _chroma_ef is None:
        _chroma_ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
    client = chromadb.PersistentClient(path=settings.chroma_db_path)
    return client, _chroma_ef


def _store_in_chroma_sync(doc_id: str, filename: str, chunk_rows: list[tuple[str, str, int, int]]) -> bool:
    client, ef = _get_chroma_client_and_ef()
    if client is None:
        return False
    col_name = f"doc_{doc_id.replace('-', '_')}"
    try:
        client.delete_collection(col_name)
    except Exception:
        pass
    collection = client.get_or_create_collection(name=col_name, embedding_function=ef)
    ids = [r[0] for r in chunk_rows]
    documents = [r[1] for r in chunk_rows]
    metadatas = [
        {"document_id": doc_id, "filename": filename, "page_number": r[2], "chunk_index": r[3]}
        for r in chunk_rows
    ]
    batch_size = 100
    for i in range(0, len(ids), batch_size):
        collection.add(
            ids=ids[i:i + batch_size],
            documents=documents[i:i + batch_size],
            metadatas=metadatas[i:i + batch_size],
        )
    return True


async def _try_store_in_chroma(doc_id: str, filename: str, chunks: list[DocumentChunk]) -> bool:
    """Try to embed and store chunks in ChromaDB when enabled; return False to use BM25 SQL index."""
    global _chroma_unavailable
    if not get_settings().enable_chroma or _chroma_unavailable:
        logger.info("VECTOR_INDEX_COMPLETED doc_id=%s backend=bm25_sql", doc_id)
        return False
    try:
        logger.info("EMBEDDING_STARTED doc_id=%s chunks=%d", doc_id, len(chunks))
        chunk_rows = [(c.id, c.content, c.page_number, c.chunk_index) for c in chunks]
        ok = await asyncio.wait_for(
            asyncio.to_thread(_store_in_chroma_sync, doc_id, filename, chunk_rows),
            timeout=8.0,
        )
        if ok:
            logger.info("EMBEDDING_COMPLETED doc_id=%s", doc_id)
            logger.info("VECTOR_INDEX_COMPLETED doc_id=%s backend=chromadb", doc_id)
        return ok
    except ImportError:
        _chroma_unavailable = True
        logger.info("VECTOR_INDEX_COMPLETED doc_id=%s backend=bm25_sql (chromadb not installed)", doc_id)
        return False
    except Exception as exc:
        _chroma_unavailable = True
        logger.warning("ChromaDB store failed/timed out for doc_id=%s: %s (disabling ChromaDB, using BM25 SQL index)", doc_id, exc)
        return False


async def process_document(doc_id: str, file_path: Path, filename: str, db: AsyncSession) -> None:
    """Extract text, chunk, index, and mark Document ready (or failed on any error)."""
    doc = await db.get(Document, doc_id)
    if not doc:
        logger.warning("DOCUMENT_PROCESSING_FAILED doc_id=%s reason=document_row_missing", doc_id)
        return

    try:
        if not file_path.exists():
            raise FileNotFoundError(f"Uploaded file not found at {file_path}")

        logger.info("TEXT_EXTRACTION_STARTED doc_id=%s filename=%s", doc_id, filename)
        pages = await extract_text_from_file(file_path)
        total_pages = len(pages)
        logger.info("TEXT_EXTRACTION_COMPLETED doc_id=%s pages=%d", doc_id, total_pages)

        all_chunks: list[DocumentChunk] = []
        chunk_index = 0
        for page_info in pages:
            page_num = page_info["page"]
            page_text = page_info["text"]
            if not page_text.strip():
                continue

            page_chunks = _chunk_text(page_text)
            for chunk_text_content in page_chunks:
                chunk = DocumentChunk(
                    id=str(uuid.uuid4()),
                    document_id=doc_id,
                    chunk_index=chunk_index,
                    page_number=page_num,
                    content=chunk_text_content,
                    char_count=len(chunk_text_content),
                )
                all_chunks.append(chunk)
                chunk_index += 1

        logger.info("CHUNKING_COMPLETED doc_id=%s chunks=%d", doc_id, len(all_chunks))

        if not all_chunks:
            doc.status = "failed"
            doc.page_count = total_pages
            doc.error_message = "Could not extract readable text from this PDF."
            await db.commit()
            logger.warning("DOCUMENT_PROCESSING_FAILED doc_id=%s reason=no_extractable_text", doc_id)
            return

        # Clean any stale chunks before inserting new ones
        await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc_id))

        # Store durable chunks in DB first (source of truth)
        for chunk in all_chunks:
            db.add(chunk)

        # Build vector index if ChromaDB is available; otherwise BM25 SQL index is ready
        await _try_store_in_chroma(doc_id, filename, all_chunks)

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
            doc.error_message = f"Document processing failed: {exc}" if isinstance(exc, (ValueError, FileNotFoundError)) else "Could not process this PDF. The file may be corrupted or in an unsupported format."
            await db.commit()


async def recover_stale_processing_documents(db: AsyncSession) -> int:
    """Detect documents left in 'processing' after an interrupted server restart."""
    result = await db.execute(select(Document).where(Document.status == "processing"))
    stale_docs = result.scalars().all()
    if not stale_docs:
        return 0

    recovered = 0
    for doc in stale_docs:
        # Check if chunks were already persisted before interruption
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


def _query_chroma_sync(doc_id: str, query: str, top_k: int) -> list[dict] | None:
    client, ef = _get_chroma_client_and_ef()
    if client is None:
        return None
    col_name = f"doc_{doc_id.replace('-', '_')}"
    try:
        collection = client.get_collection(col_name, embedding_function=ef)
    except Exception:
        return None

    count = collection.count()
    if count == 0:
        return []

    query_results = collection.query(query_texts=[query], n_results=min(top_k, count))
    results = []
    for i, text in enumerate(query_results["documents"][0]):
        distance = query_results["distances"][0][i] if query_results.get("distances") else 1.0
        similarity = max(0.0, 1.0 - distance)
        meta = query_results["metadatas"][0][i]
        results.append({
            "content": text,
            "document_id": meta.get("document_id", doc_id),
            "filename": meta.get("filename", "Unknown"),
            "page_number": meta.get("page_number", 0),
            "chunk_id": query_results["ids"][0][i],
            "similarity": similarity,
        })
    return results


async def _retrieve_from_chroma(
    doc_id: str,
    query: str,
    top_k: int,
    db: Optional[AsyncSession] = None,
) -> list[dict] | None:
    """Try ChromaDB retrieval when enabled; otherwise return None to use BM25 SQL retrieval."""
    global _chroma_unavailable
    if not get_settings().enable_chroma or _chroma_unavailable:
        return None
    try:
        results = await asyncio.wait_for(
            asyncio.to_thread(_query_chroma_sync, doc_id, query, top_k),
            timeout=10.0,
        )
        if results is not None:
            return results

        # Rebuild from durable DocumentChunk rows if available
        if db is None:
            return None
        chunk_res = await db.execute(
            select(DocumentChunk).where(DocumentChunk.document_id == doc_id).order_by(DocumentChunk.chunk_index)
        )
        db_chunks = chunk_res.scalars().all()
        if not db_chunks:
            return None
        doc = await db.get(Document, doc_id)
        filename = doc.filename if doc else "Unknown"
        rebuilt = await _try_store_in_chroma(doc_id, filename, list(db_chunks))
        if not rebuilt:
            return None
        return await asyncio.wait_for(
            asyncio.to_thread(_query_chroma_sync, doc_id, query, top_k),
            timeout=10.0,
        )
    except ImportError:
        _chroma_unavailable = True
        return None
    except Exception as exc:
        logger.warning("ChromaDB retrieval failed: %s", exc)
        return None


async def _retrieve_keyword(
    doc_id: str,
    query: str,
    db: AsyncSession,
    top_k: int,
    threshold: float,
) -> list[dict]:
    """BM25-style keyword retrieval from SQL chunks."""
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

    doc = await db.get(Document, doc_id)
    filename = doc.filename if doc else "Unknown"

    return [
        {
            "content": chunk.content,
            "document_id": doc_id,
            "filename": filename,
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
) -> list[dict]:
    """Return representative leading chunks ordered by chunk_index for broad summary/overview queries."""
    result = await db.execute(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == doc_id)
        .order_by(DocumentChunk.chunk_index)
        .limit(top_k)
    )
    chunks = result.scalars().all()
    if not chunks:
        return []

    doc = await db.get(Document, doc_id)
    filename = doc.filename if doc else "Unknown"

    return [
        {
            "content": chunk.content,
            "document_id": doc_id,
            "filename": filename,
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
) -> list[dict]:
    """Hybrid retrieval merging ChromaDB vector similarity and BM25 keyword scoring,
    with representative chunk fallback for broad summary/overview requests.
    """
    merged_by_id: dict[str, dict] = {}

    for doc_id in doc_ids:
        chroma_results = await _retrieve_from_chroma(doc_id, query, top_k, db=db)
        if chroma_results is not None:
            for r in chroma_results:
                if r["similarity"] >= threshold:
                    merged_by_id[r["chunk_id"]] = r

        if db is not None:
            kw_results = await _retrieve_keyword(doc_id, query, db, top_k, threshold)
            for r in kw_results:
                cid = r["chunk_id"]
                if cid in merged_by_id:
                    # Boost chunks matched by both vector and keyword search
                    merged_by_id[cid]["similarity"] = max(merged_by_id[cid]["similarity"], r["similarity"]) + 0.25
                else:
                    merged_by_id[cid] = r

    results = sorted(merged_by_id.values(), key=lambda x: x["similarity"], reverse=True)[:top_k]

    # For broad summary/overview requests (e.g. "what is this pdf all about"),
    # if no specific keywords matched, return leading chunks from each document.
    if not results and db is not None and intent in {"PDF_SUMMARY", "PDF_QA", "PDF_EXTRACTION"}:
        overview_triggers = {"all", "about", "summary", "summarize", "overview", "describe", "explain", "document", "pdf", "file", "contents"}
        q_tokens = set(_tokenize(query))
        if intent == "PDF_SUMMARY" or bool(q_tokens & overview_triggers):
            per_doc = max(1, top_k // max(len(doc_ids), 1))
            for doc_id in doc_ids:
                results.extend(await _retrieve_overview_chunks(doc_id, db, per_doc))
            results = results[:top_k]

    return results


def build_context_string(chunks: list[dict]) -> str:
    if not chunks:
        return ""
    parts = []
    for chunk in chunks:
        parts.append(
            f"[Source: {chunk['filename']} — Page {chunk['page_number']}]\n{chunk['content']}"
        )
    return "\n\n---\n\n".join(parts)
