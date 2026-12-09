"""Automated tests for LangChain integration across LLM, RAG, Document, Email, and Job services."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

os.environ.setdefault("GROQ_API_KEY", "gsk_test_dummy_key_for_unit_tests")

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.models.database import Base
from app.models.tables import Document, DocumentChunk, User
from app.services.application_service import analyze_job
from app.services.document_service import (
    _load_langchain_documents_sync,
    _text_splitter,
    process_document,
    retrieve_relevant_chunks,
)
from app.services.email_service import process_email
from app.services.llm_service import IntentClassification, LLMService, to_langchain_messages
from app.services.rag_service import UserIsolatedDocumentRetriever, answer_with_rag


def make_simple_pdf_bytes(pages_text: list[str]) -> bytes:
    """Create a minimal valid PDF with text per page."""
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog_id = add_obj(b"")
    pages_id = add_obj(b"")
    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids: list[int] = []
    for text in pages_text:
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream_bytes = f"BT\n/F1 12 Tf\n50 750 Td\n({escaped}) Tj\nET".encode("latin-1")
        cid = add_obj(f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii") + stream_bytes + b"\nendstream")
        pid = add_obj(
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {cid} 0 R >>".encode("ascii")
        )
        page_ids.append(pid)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii") + body + b"\nendobj\n")
    xref = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    return bytes(out)


class TestLangChainIntegration(unittest.IsolatedAsyncioTestCase):
    def test_1_chatgroq_initialization_and_message_conversion(self):
        svc = LLMService()
        model = svc.get_chat_model()
        self.assertEqual(model.model_name, svc._default_model)
        msgs = to_langchain_messages([
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "hello"},
        ])
        self.assertIsInstance(msgs[0], SystemMessage)
        self.assertIsInstance(msgs[1], HumanMessage)
        self.assertIsInstance(msgs[2], AIMessage)

    async def test_2_normal_completion_ainvoke(self):
        svc = LLMService()
        mock_model = MagicMock()
        mock_model.ainvoke = AsyncMock(return_value=AIMessage(content="LangChain completion OK"))
        with patch.object(svc, "get_chat_model", return_value=mock_model):
            res = await svc.complete([{"role": "user", "content": "test"}])
        self.assertEqual(res, "LangChain completion OK")
        mock_model.ainvoke.assert_awaited_once()

    async def test_3_async_streaming_astream(self):
        svc = LLMService()

        async def fake_astream(_msgs):
            for tok in ["Hello ", "from ", "ChatGroq!"]:
                yield AIMessage(content=tok)

        mock_model = MagicMock()
        mock_model.astream = fake_astream
        with patch.object(svc, "get_chat_model", return_value=mock_model):
            chunks = [c async for c in svc.stream([{"role": "user", "content": "hi"}])]
        self.assertEqual("".join(chunks), "Hello from ChatGroq!")

    async def test_4_intent_detection_structured_and_fallback(self):
        svc = LLMService()
        mock_structured = MagicMock()
        mock_structured.ainvoke = AsyncMock(return_value=IntentClassification(intent="PDF_QA"))
        mock_model = MagicMock()
        mock_model.with_structured_output.return_value = mock_structured
        with patch.object(svc, "get_chat_model", return_value=mock_model):
            intent = await svc.detect_intent("What is on page 2?", True, [])
        self.assertEqual(intent, "PDF_QA")

        # Fallback when structured output raises
        mock_structured.ainvoke = AsyncMock(side_effect=RuntimeError("no tool calling"))
        mock_model.ainvoke = AsyncMock(return_value=AIMessage(content="EMAIL_DRAFT"))
        with patch.object(svc, "get_chat_model", return_value=mock_model):
            intent2 = await svc.detect_intent("Draft an email to HR", False, [])
        self.assertEqual(intent2, "EMAIL_DRAFT")

    def test_5_pdf_and_txt_loading_and_splitting(self):
        with tempfile.TemporaryDirectory() as tmp:
            p_pdf = Path(tmp) / "sample.pdf"
            p_pdf.write_bytes(make_simple_pdf_bytes(["Page one unique alpha text.", "Page two unique beta text."]))
            pdf_docs = _load_langchain_documents_sync(p_pdf, "sample.pdf")
            self.assertEqual(len(pdf_docs), 2)
            self.assertEqual(pdf_docs[0].metadata["page_number"], 1)
            self.assertEqual(pdf_docs[1].metadata["page_number"], 2)
            self.assertEqual(pdf_docs[0].metadata["source"], "sample.pdf")

            splits = _text_splitter.split_documents(pdf_docs)
            self.assertGreaterEqual(len(splits), 2)

            p_txt = Path(tmp) / "notes.txt"
            p_txt.write_text("Plain text loader test content.", encoding="utf-8")
            txt_docs = _load_langchain_documents_sync(p_txt, "notes.txt")
            self.assertEqual(len(txt_docs), 1)
            self.assertIn("Plain text loader", txt_docs[0].page_content)

    async def test_6_bm25_rag_source_pages_and_user_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test_rag.db"
            engine = create_async_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}", poolclass=NullPool)
            SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            pdf_path = Path(tmp) / "orion.pdf"
            pdf_path.write_bytes(make_simple_pdf_bytes([
                "Page One: Project Orion budget is 42000.",
                "Page Two: Lead engineer is Dr. Elena Vance.",
            ]))

            async with SessionLocal() as db:
                db.add(User(id="user-a", username="usera", name="User A"))
                db.add(User(id="user-b", username="userb", name="User B"))
                db.add(Document(id="doc-a", user_id="user-a", filename="orion.pdf", file_path=str(pdf_path), file_size=200, status="processing"))
                await db.commit()

                await process_document("doc-a", pdf_path, "orion.pdf", db)
                doc = await db.get(Document, "doc-a")
                self.assertEqual(doc.status, "ready")
                self.assertEqual(doc.page_count, 2)

                # User A retrieves Page 2
                hits_a = await retrieve_relevant_chunks(["doc-a"], "Who is lead engineer Elena Vance?", db=db, user_id="user-a")
                self.assertTrue(any(h["page_number"] == 2 for h in hits_a))

                # User B MUST NOT retrieve User A's document
                hits_b = await retrieve_relevant_chunks(["doc-a"], "Who is lead engineer Elena Vance?", db=db, user_id="user-b")
                self.assertEqual(hits_b, [])

                # Retriever returns LangChain Documents with metadata
                retriever = UserIsolatedDocumentRetriever(doc_ids=["doc-a"], user_id="user-a", db=db, intent="PDF_QA")
                lc_docs = await retriever.ainvoke("lead engineer Elena Vance")
                self.assertTrue(len(lc_docs) > 0)
                self.assertEqual(lc_docs[0].metadata["filename"], "orion.pdf")

            await engine.dispose()

    async def test_7_email_and_job_analysis_with_langchain(self):
        mock_llm = MagicMock()
        mock_llm.complete = AsyncMock(return_value="Subject: Follow-up\n---\nHello, following up on our meeting.")
        with patch("app.services.email_service.get_llm_service", return_value=mock_llm):
            res = await process_email("draft", "Follow up on meeting", None, "professional")
        self.assertEqual(res["subject"], "Follow-up")
        self.assertIn("following up", res["body"])

        mock_llm.complete_json = AsyncMock(return_value={
            "role": "Backend Engineer",
            "required_skills": ["Python", "FastAPI"],
            "preferred_skills": [],
            "responsibilities": ["Build APIs"],
            "experience_requirements": "2+ years",
            "education_requirements": "BS CS",
            "candidate_matches": ["Python"],
            "missing_skills": ["FastAPI"],
            "suggested_preparation": ["Review FastAPI"],
            "confidence": "high",
        })
        with patch("app.services.application_service.get_llm_service", return_value=mock_llm):
            jd = await analyze_job("Looking for Python FastAPI engineer", None)
        self.assertEqual(jd["role"], "Backend Engineer")
        self.assertEqual(jd["candidate_matches"], [])


if __name__ == "__main__":
    unittest.main()
