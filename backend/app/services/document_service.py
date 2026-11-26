"""Document processing service: PDF extraction, chunking, and BM25-style retrieval.

Vector search with ChromaDB is supported when chromadb + sentence-transformers are installed.
Falls back to keyword-based retrieval (TF-IDF / BM25-like scoring) automatically.
"""

from __future__ import annotations
import logging
import uuid
import os
import re
import math
from pathlib import Path
from collections import Counter
from typing import Optional

import aiofiles
from pypdf import PdfReader
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.config import get_settings
from app.models.tables import Document, DocumentChunk

logger = logging.getLogger(__name__)
settings = get_settings()

CHUNK_SIZE = 800        # characters per chunk
CHUNK_OVERLAP = 150     # overlap between chunks
TOP_K = 5               # number of chunks to retrieve
SIMILARITY_THRESHOLD = 0.05  # minimum score for keyword retrieval


def _clean_text(text: str) -> str:
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def _chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    if not text:
        return []
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(chunk)
        start = end - overlap
    return chunks


def _tokenize(text: str) -> list[str]:
    """Simple word tokenizer — lowercase, letters+digits only."""
    return re.findall(r'[a-z0-9]+', text.lower())


def _bm25_score(query_tokens: list[str], doc_tokens: list[str], avgdl: float, k1: float = 1.5, b: float = 0.75) -> float:
    """BM25 scoring for a single document."""
    score = 0.0
    doc_len = len(doc_tokens)
    tf = Counter(doc_tokens)
    for token in query_tokens:
        if token not in tf:
            continue
        f = tf[token]
        idf = 1.0  # simplified IDF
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
    return file_path


async def extract_text_from_file(file_path: Path) -> list[dict]:
    """Extract text from PDF or TXT, returning list of {page, text} dicts."""
    if file_path.suffix.lower() == ".txt":
        async with aiofiles.open(file_path, "r", encoding="utf-8", errors="replace") as f:
            content = await f.read()
        return [{"page": 1, "text": _clean_text(content)}]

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


async def process_document(doc_id: str, file_path: Path, filename: str, db: AsyncSession) -> None:
    doc = await db.get(Document, doc_id)
    if not doc:
        return

    try:
        pages = await extract_text_from_file(file_path)
        total_pages = len(pages)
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

        if not all_chunks:
            doc.status = "failed"
            doc.error_message = "No text could be extracted from this PDF. It may be scanned or password-protected."
            await db.commit()
            return

        # Try ChromaDB first; fall back to SQL-only storage
        chroma_ok = await _try_store_in_chroma(doc_id, filename, all_chunks)
        if chroma_ok:
            logger.info("ChromaDB storage successful for doc %s", doc_id)
        else:
            logger.info("ChromaDB unavailable; using keyword retrieval for doc %s", doc_id)

        for chunk in all_chunks:
            db.add(chunk)

        doc.status = "ready"
        doc.page_count = total_pages
        await db.commit()
        logger.info("Document %s processed: %d chunks, %d pages", doc_id, len(all_chunks), total_pages)

    except Exception as exc:
        logger.error("Document processing failed for %s: %s", doc_id, exc, exc_info=True)
        doc.status = "failed"
        doc.error_message = "Document processing failed. The file may be corrupted or in an unsupported format."
        await db.commit()


async def _try_store_in_chroma(doc_id: str, filename: str, chunks: list[DocumentChunk]) -> bool:
    """Try to store in ChromaDB; return False if unavailable."""
    try:
        import chromadb
        from chromadb.utils import embedding_functions

        client = chromadb.PersistentClient(path=settings.chroma_db_path)
        ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
        collection = client.get_or_create_collection(
            name=f"doc_{doc_id.replace('-', '_')}",
            embedding_function=ef,
        )
        ids = [chunk.id for chunk in chunks]
        documents = [chunk.content for chunk in chunks]
        metadatas = [
            {
                "document_id": doc_id,
                "filename": filename,
                "page_number": chunk.page_number,
                "chunk_index": chunk.chunk_index,
            }
            for chunk in chunks
        ]
        batch_size = 100
        for i in range(0, len(ids), batch_size):
            collection.add(
                ids=ids[i:i + batch_size],
                documents=documents[i:i + batch_size],
                metadatas=metadatas[i:i + batch_size],
            )
        return True
    except ImportError:
        return False
    except Exception as exc:
        logger.warning("ChromaDB store failed: %s", exc)
        return False


async def _retrieve_from_chroma(doc_id: str, query: str, top_k: int) -> list[dict] | None:
    """Try ChromaDB retrieval; return None if unavailable."""
    try:
        import chromadb
        from chromadb.utils import embedding_functions

        client = chromadb.PersistentClient(path=settings.chroma_db_path)
        ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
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
    except ImportError:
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

    # Calculate average doc length
    avgdl = sum(c.char_count for c in chunks) / len(chunks) / 5  # rough token estimate

    scored = []
    for chunk in chunks:
        doc_tokens = _tokenize(chunk.content)
        score = _bm25_score(query_tokens, doc_tokens, avgdl)
        if score >= threshold:
            scored.append((score, chunk))

    scored.sort(key=lambda x: x[0], reverse=True)

    # Get document filename from parent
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


async def retrieve_relevant_chunks(
    doc_ids: list[str],
    query: str,
    top_k: int = TOP_K,
    threshold: float = SIMILARITY_THRESHOLD,
    db: Optional[AsyncSession] = None,
) -> list[dict]:
    """Retrieve relevant chunks, using ChromaDB if available, else keyword search."""
    all_results = []
    for doc_id in doc_ids:
        # Try ChromaDB first
        chroma_results = await _retrieve_from_chroma(doc_id, query, top_k)
        if chroma_results is not None:
            all_results.extend(r for r in chroma_results if r["similarity"] >= threshold)
        elif db is not None:
            # Keyword fallback
            kw_results = await _retrieve_keyword(doc_id, query, db, top_k, threshold)
            all_results.extend(kw_results)
        else:
            logger.warning("No retrieval method available for doc %s (db not provided)", doc_id)

    all_results.sort(key=lambda x: x["similarity"], reverse=True)
    return all_results[:top_k]


def build_context_string(chunks: list[dict]) -> str:
    if not chunks:
        return ""
    parts = []
    for chunk in chunks:
        parts.append(
            f"[Source: {chunk['filename']} — Page {chunk['page_number']}]\n{chunk['content']}"
        )
    return "\n\n---\n\n".join(parts)
