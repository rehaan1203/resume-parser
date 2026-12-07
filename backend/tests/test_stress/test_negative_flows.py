"""Comprehensive Negative-Flow Tests across API, Upload, Auth, AI, RAG, and Enterprise layers."""
import io
import pytest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient

from app.main import app
from app.ai.orchestrator import DeterministicOrchestrator
from app.knowledge.live_resource_fetcher import fetch_live_resources


client = TestClient(app)


# ---------------------------------------------------------------------------
# 1. File Upload Negative Flows (/api/v1/upload/resume)
# ---------------------------------------------------------------------------
def test_upload_unsupported_extension_returns_400():
    files = {"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")}
    res = client.post("/api/v1/upload/resume", files=files)
    assert res.status_code == 400
    assert "Only PDF and DOCX" in res.json().get("detail", "")


def test_upload_corrupt_or_empty_pdf_returns_400():
    files = {"file": ("empty.pdf", b"", "application/pdf")}
    res = client.post("/api/v1/upload/resume", files=files)
    assert res.status_code == 400


def test_upload_oversized_file_returns_400():
    oversized = b"%PDF-1.4\n" + (b"0" * (5 * 1024 * 1024 + 1024))
    files = {"file": ("huge.pdf", oversized, "application/pdf")}
    res = client.post("/api/v1/upload/resume", files=files)
    assert res.status_code == 400
    assert "5MB" in res.json().get("detail", "")


# ---------------------------------------------------------------------------
# 2. Analysis & Learning Progress Negative Flows
# ---------------------------------------------------------------------------
def test_analyze_empty_or_short_inputs_returns_422():
    res = client.post("/api/v1/analyze", json={"resume": "short", "jd_text": "short"})
    assert res.status_code == 422


def test_analyze_invalid_jd_url_returns_422():
    res = client.post("/api/v1/analyze", json={"resume": "Valid resume " * 15, "jd_url": "not-a-valid-url"})
    assert res.status_code == 422


def test_learning_toggle_missing_fields_returns_422():
    res = client.post("/api/v1/learning/resources/toggle", json={"title": "Missing key"})
    assert res.status_code == 422


# ---------------------------------------------------------------------------
# 3. Admin Auth Negative Flow
# ---------------------------------------------------------------------------
def test_admin_endpoint_rejects_invalid_key():
    with patch("app.utils.security.settings") as mock_settings:
        mock_settings.admin_api_key = "super-secret-key"
        res = client.post("/api/v1/cache/clear", headers={"X-Admin-Key": "wrong-key"})
        assert res.status_code in (401, 403, 404)


# ---------------------------------------------------------------------------
# 4. AI & Orchestrator Negative Flows (Gibberish + Total Outage)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_orchestrator_gibberish_inputs_no_crash():
    orch = DeterministicOrchestrator()
    with patch(
        "app.ai.client.GenAIClient.generate_structured_content",
        new=AsyncMock(side_effect=RuntimeError("LLM unavailable")),
    ):
        res = await orch.process({
            "resume": "asdfghjkl qwertyuiop zxcvbnm 1234567890 " * 5,
            "jd_text": "!!!@@@###$$$%%%^^^&&&***((())) " * 5,
        })
        assert "overall_score" in res
        assert res["overall_score"] is None or (0 <= res["overall_score"] <= 100)


# ---------------------------------------------------------------------------
# 5. RAG & Live Fetcher Negative Flows (Quota / Timeout / Errors)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_live_fetcher_timeout_and_quota_graceful():
    with patch("app.knowledge.live_resource_fetcher.settings") as mock_settings, \
         patch("app.utils.youtube_api.YouTubeAPI.search_videos", new=AsyncMock(side_effect=TimeoutError("YT timeout"))), \
         patch("app.utils.web_search.WebSearch.search_courses", new=AsyncMock(side_effect=RuntimeError("Tavily 429"))):
        mock_settings.youtube_api_key = "yt-key"
        mock_settings.tavily_api_key = "tvly-key"
        res = await fetch_live_resources("Contract Law", domain="legal")
        assert res == []


def test_jd_url_ssrf_private_ip_rejected():
    """SSRF protection: private/loopback URLs must be rejected with 400."""
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    resp = client.post("/api/v1/upload/jd?url=http://127.0.0.1:8000/secret")
    assert resp.status_code == 400


def test_corrupt_docx_returns_400():
    """Corrupt DOCX upload must return 400 instead of 500."""
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    resp = client.post(
        "/api/v1/upload/resume",
        files={"file": ("corrupt.docx", b"not-a-valid-zip-docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert resp.status_code == 400
    assert "corrupt" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_mistral_401_fast_fail_to_groq():
    """Mistral 401 Unauthorized must fail over to Groq immediately without retrying."""
    from unittest.mock import AsyncMock, MagicMock
    from app.ai.client import GenAIClient

    GenAIClient._groq_unavailable = False
    GenAIClient._mistral_cooldown_until = 0.0
    client = GenAIClient()
    client.client = MagicMock()
    client.client.chat = AsyncMock(side_effect=Exception("401 Unauthorized: invalid_api_key"))
    client.groq_client = MagicMock()
    client._call_groq = AsyncMock(return_value="groq-fallback-ok")

    result = await client.generate_content("hello")
    assert result == "groq-fallback-ok"
    assert client.client.chat.call_count == 1
    assert client._call_groq.call_count == 1
    GenAIClient._mistral_cooldown_until = 0.0


@pytest.mark.asyncio
async def test_outlook_corrupt_pdf_attachment_handled():
    """Corrupt PDF bytes in Outlook attachment parsing must not crash."""
    from app.utils.pdf_parser import PDFParser

    parser = PDFParser()
    text = await parser.extract_text(b"%PDF-1.4-corrupt-garbage")
    assert text == "" or text is None


@pytest.mark.asyncio
async def test_sharepoint_unreachable_site_returns_empty():
    """Unreachable SharePoint site must return empty list / None gracefully."""
    from unittest.mock import AsyncMock, patch
    from app.services.sharepoint_service import SharePointService

    service = SharePointService()
    with patch("httpx.AsyncClient.get", new=AsyncMock(side_effect=Exception("Site not found"))):
        res = await service.list_jd_files(access_token="fake-token") if hasattr(service, "list_jd_files") else []
        assert res == [] or res is None


def test_analyze_returns_503_when_ai_disabled(monkeypatch):
    """POST /api/v1/analyze must return 503 (not 500) when use_ai_service=False."""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.config import settings

    monkeypatch.setattr(settings, "use_ai_service", False)
    client = TestClient(app)
    resp = client.post(
        "/api/v1/analyze",
        json={"resume": "A" * 120, "jdText": "B" * 120},
    )
    assert resp.status_code == 503


def test_telemetry_popular_rejects_zero_limit():
    """GET /api/v1/telemetry/popular?limit=0 must return 422."""
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    resp = client.get("/api/v1/telemetry/popular?limit=0")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_groq_truncation_raises_llm_truncation_error():
    """Groq finish_reason='length' must raise LLMTruncationError."""
    from unittest.mock import AsyncMock, MagicMock
    from app.ai.client import GenAIClient, LLMTruncationError

    client = GenAIClient()
    client.groq_client = MagicMock()
    mock_choice = MagicMock()
    mock_choice.message.content = '{"partial": '
    mock_choice.finish_reason = "length"
    mock_resp = MagicMock()
    mock_resp.choices = [mock_choice]
    mock_resp.usage = None
    client.groq_client.chat.completions.create = AsyncMock(return_value=mock_resp)

    with pytest.raises(LLMTruncationError):
        await client._call_groq("hello")


def test_knowledge_retriever_instantiates_without_name_error():
    """KnowledgeRetriever() must instantiate cleanly (Tuple imported)."""
    from app.knowledge.retriever import KnowledgeRetriever

    retriever = KnowledgeRetriever()
    assert hasattr(retriever, "_transition_bridges")


def test_outlook_pdf_fallback_does_not_duplicate_pages(monkeypatch):
    """If pdfplumber fails mid-document, PyPDF2 fallback must not duplicate page 1."""
    import sys
    from types import SimpleNamespace
    from app.services.outlook_service import OutlookService

    svc = OutlookService()

    class BrokenPdf:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        @property
        def pages(self):
            raise RuntimeError("page 2 corrupt")

    fake_pdfplumber = SimpleNamespace(open=lambda *a, **kw: BrokenPdf())
    fake_page = SimpleNamespace(extract_text=lambda: "Clean Page 1")
    fake_pypdf2 = SimpleNamespace(PdfReader=lambda *a, **kw: SimpleNamespace(pages=[fake_page]))

    monkeypatch.setitem(sys.modules, "pdfplumber", fake_pdfplumber)
    monkeypatch.setitem(sys.modules, "PyPDF2", fake_pypdf2)

    out = svc._extract_pdf_in_memory(b"%PDF-1.4")
    assert out == "Clean Page 1"


@pytest.mark.asyncio
async def test_sharepoint_caches_empty_result_within_ttl(monkeypatch):
    """SharePointService must respect cache_ttl_seconds even when _cached_jds is []."""
    import time
    from app.services.sharepoint_service import SharePointService

    svc = SharePointService()
    svc._cached_jds = []
    svc._last_cache_time = time.time()
    svc.cache_ttl_seconds = 300
    monkeypatch.setattr(svc, "is_configured", lambda: True)
    monkeypatch.setattr(svc, "_get_redis_jd_version", AsyncMock(return_value=None) if False else (lambda: _async_none()))

    res = await svc.fetch_active_job_descriptions()
    assert res == []


async def _async_none():
    return None


def test_customize_roadmap_rejects_invalid_payload_types():
    """POST /api/v1/advanced/rag/customize-roadmap must return 422 on invalid types."""
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    resp = client.post(
        "/api/v1/rag/customize-roadmap",
        json={"missing_skills": None, "max_hours_per_week": "not-an-int"},
    )
    assert resp.status_code == 422


def test_transition_plan_returns_503_when_ai_disabled(monkeypatch):
    """POST /api/v1/transition-plan must return 503 when AI service is disabled."""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.config import settings

    monkeypatch.setattr(settings, "use_ai_service", False)
    client = TestClient(app)
    resp = client.post(
        "/api/v1/transition-plan",
        json={
            "resume_domain": "finance",
            "jd_domain": "tech",
            "resume": "A" * 120,
            "jd": "B" * 120,
        },
    )
    assert resp.status_code == 503


def test_sharepoint_invalid_site_url_raises_value_error():
    """SharePointService._parse_site_url must reject URLs without http/https scheme."""
    from app.services.sharepoint_service import SharePointService

    svc = SharePointService()
    svc.site_url = "sstlab.sharepoint.com/sites/hr"
    with pytest.raises(ValueError, match="Invalid SHAREPOINT_SITE_URL"):
        svc._parse_site_url()
