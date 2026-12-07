"""Stress, concurrency, and total-outage failover tests for the AI & Orchestrator system."""
import asyncio
import pytest
from unittest.mock import AsyncMock, patch
from app.ai.orchestrator import DeterministicOrchestrator


@pytest.mark.asyncio
async def test_concurrent_burst_orchestrator_stability():
    """Verify 15 simultaneous orchestrator.process calls complete cleanly without deadlocks."""
    orch = DeterministicOrchestrator()

    async def fake_generate_structured(*args, **kwargs):
        return {
            "summary": "Strong candidate.",
            "key_takeaways": ["Good Python"],
            "tips": [],
            "weeks": [{"week": 1, "focus": "Core", "days": [{"day": 1, "action": "Study", "resources": [], "estimated_time": "1h"}]}],
        }

    with patch("app.ai.client.GenAIClient.generate_structured_content", side_effect=fake_generate_structured), \
         patch("app.utils.link_processor.LinkProcessor.process_response", new=AsyncMock(side_effect=lambda x, **kw: x)):
        tasks = [
            orch.process({
                "resume": f"Python Engineer {i} with 3 years experience in FastAPI and Docker.",
                "jd_text": "Looking for Python Engineer with 3 years experience in FastAPI, Docker, and Kubernetes.",
            })
            for i in range(15)
        ]
        results = await asyncio.gather(*tasks)
        assert len(results) == 15
        for res in results:
            assert "overall_score" in res
            assert isinstance(res["overall_score"], (int, float))


@pytest.mark.asyncio
async def test_total_llm_outage_401_and_429_graceful_degradation():
    """Verify simultaneous 401/429 failures on both Mistral and Groq degrade gracefully without crashing."""
    orch = DeterministicOrchestrator()

    with patch(
        "app.ai.client.GenAIClient.generate_structured_content",
        new=AsyncMock(side_effect=RuntimeError("401 Unauthorized / 429 Too Many Requests")),
    ):
        res = await orch.process({
            "resume": "Backend Developer with 4 years of Python and SQL experience.",
            "jd_text": "Senior Backend Developer requiring 5 years Python, SQL, and AWS.",
        })
        assert "overall_score" in res
        assert "degraded_sections" in res
        assert len(res["degraded_sections"]) >= 1
        assert "roadmap" in res
