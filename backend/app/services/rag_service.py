"""LangChain RAG orchestration service.

Pipeline:
  Doc Loader -> Text Splitter -> Embeddings -> VDB (ChromaDB) -> Retriever
  -> Prompt Template -> LLM (ChatGroq) -> Output Parser (StrOutputParser + Sanitizer) -> Result
"""

from __future__ import annotations
import logging
from typing import Any, Optional

from langchain_core.callbacks import AsyncCallbackManagerForRetrieverRun, CallbackManagerForRetrieverRun
from langchain_core.documents import Document as LCDocument
from langchain_core.output_parsers import StrOutputParser
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

try:
    from langchain.chains import create_retrieval_chain
    from langchain.chains.combine_documents import create_stuff_documents_chain
except ImportError:
    from langchain_classic.chains import create_retrieval_chain
    from langchain_classic.chains.combine_documents import create_stuff_documents_chain

from app.prompts.templates import PDF_QA_PROMPT_TEMPLATE, PDF_SUMMARY_PROMPT_TEMPLATE
from app.schemas.schemas import SourceReference
from app.services.document_service import (
    TOP_K,
    build_context_string,
    retrieve_relevant_chunks,
)
from app.services.llm_service import get_llm_service
from app.services.response_sanitizer import sanitize_ai_response

logger = logging.getLogger(__name__)
_str_parser = StrOutputParser()


class UserIsolatedDocumentRetriever(BaseRetriever):
    """LangChain BaseRetriever enforcing user-level and document-level isolation."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    doc_ids: list[str]
    user_id: str
    db: AsyncSession
    intent: Optional[str] = None
    top_k: int = TOP_K

    def _get_relevant_documents(
        self,
        query: str,
        *,
        run_manager: CallbackManagerForRetrieverRun,
    ) -> list[LCDocument]:
        raise NotImplementedError("Use async retrieval (ainvoke) with UserIsolatedDocumentRetriever.")

    async def _aget_relevant_documents(
        self,
        query: str,
        *,
        run_manager: AsyncCallbackManagerForRetrieverRun,
    ) -> list[LCDocument]:
        chunks = await retrieve_relevant_chunks(
            doc_ids=self.doc_ids,
            query=query,
            top_k=self.top_k,
            db=self.db,
            intent=self.intent,
            user_id=self.user_id,
        )
        return [
            LCDocument(
                page_content=c["content"],
                metadata={
                    "document_id": c["document_id"],
                    "filename": c["filename"],
                    "source": c["filename"],
                    "page_number": c["page_number"],
                    "chunk_id": c["chunk_id"],
                    "similarity": c["similarity"],
                },
            )
            for c in chunks
        ]


def _docs_to_sources(docs: list[LCDocument]) -> list[SourceReference]:
    sources: list[SourceReference] = []
    for d in docs:
        m = d.metadata or {}
        sources.append(
            SourceReference(
                document_id=m.get("document_id", ""),
                filename=m.get("filename", m.get("source", "Unknown")),
                page_number=int(m.get("page_number", 0)),
                excerpt=str(d.page_content)[:200],
            )
        )
    return sources


async def retrieve_rag_evidence(
    doc_ids: list[str],
    user_id: str,
    query: str,
    db: AsyncSession,
    intent: Optional[str] = None,
    top_k: int = TOP_K,
) -> tuple[str, list[SourceReference]]:
    """Retrieve clean document context and internal SourceReference list via UserIsolatedDocumentRetriever."""
    retriever = UserIsolatedDocumentRetriever(
        doc_ids=doc_ids,
        user_id=user_id,
        db=db,
        intent=intent,
        top_k=top_k,
    )
    docs = await retriever.ainvoke(query)
    if not docs:
        return "", []
    chunks = [{"content": d.page_content} for d in docs]
    return build_context_string(chunks), _docs_to_sources(docs)


async def answer_with_rag(
    doc_ids: list[str],
    user_id: str,
    query: str,
    db: AsyncSession,
    intent: str = "PDF_QA",
    top_k: int = TOP_K,
) -> tuple[str, list[SourceReference]]:
    """Run full LangChain RAG chain: Retriever -> PromptTemplate -> ChatGroq -> StrOutputParser -> Sanitizer."""
    try:
        from langchain.chains import create_retrieval_chain
        from langchain.chains.combine_documents import create_stuff_documents_chain
    except ImportError:
        from langchain_classic.chains import create_retrieval_chain
        from langchain_classic.chains.combine_documents import create_stuff_documents_chain

    llm_service = get_llm_service()
    chat_model = llm_service.get_chat_model()
    retriever = UserIsolatedDocumentRetriever(
        doc_ids=doc_ids,
        user_id=user_id,
        db=db,
        intent=intent,
        top_k=top_k,
    )
    prompt = PDF_SUMMARY_PROMPT_TEMPLATE if intent == "PDF_SUMMARY" else PDF_QA_PROMPT_TEMPLATE
    combine_docs_chain = create_stuff_documents_chain(chat_model, prompt)
    rag_chain = create_retrieval_chain(retriever, combine_docs_chain)

    result: dict[str, Any] = await rag_chain.ainvoke({"input": query})
    context_docs: list[LCDocument] = result.get("context") or []
    sources = _docs_to_sources(context_docs)
    parsed_text = _str_parser.invoke(str(result.get("answer") or ""))
    answer = sanitize_ai_response(parsed_text)
    return answer, sources
