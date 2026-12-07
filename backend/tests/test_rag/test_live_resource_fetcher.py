"""Hermetic unit tests for Universal Live Web & YouTube Resource Fetcher."""
import pytest
from unittest.mock import AsyncMock, patch
from app.knowledge.live_resource_fetcher import fetch_live_resources


@pytest.mark.asyncio
async def test_fetch_live_resources_legal_domain():
    """Verify non-tech domains (e.g., legal) fetch both YouTube videos and web articles/books."""
    mock_yt = [{"title": "Contract Negotiation Masterclass", "url": "https://www.youtube.com/watch?v=abc123", "channel": "Legal Academy"}]
    mock_web = [{"title": "ABA Guide to Contract Negotiation (Book)", "url": "https://www.americanbar.org/contract-guide", "content": "Comprehensive legal guide."}]

    with patch("app.knowledge.live_resource_fetcher.settings") as mock_settings, \
         patch("app.utils.youtube_api.YouTubeAPI.search_videos", new=AsyncMock(return_value=mock_yt)), \
         patch("app.utils.web_search.WebSearch.search_courses", new=AsyncMock(return_value=mock_web)):
        mock_settings.youtube_api_key = "yt-test-key"
        mock_settings.tavily_api_key = "tvly-test-key"

        resources = await fetch_live_resources("Contract Negotiation", domain="legal", need_video=True, need_docs=True)
        types = {r.type for r in resources}
        assert "youtube_video" in types
        assert "documentation" in types
        assert any(r.domain == "legal" for r in resources)


@pytest.mark.asyncio
async def test_fetch_live_resources_handles_api_errors_gracefully():
    """Verify external API failures never crash the recommendation pipeline."""
    with patch("app.knowledge.live_resource_fetcher.settings") as mock_settings, \
         patch("app.utils.youtube_api.YouTubeAPI.search_videos", new=AsyncMock(side_effect=RuntimeError("YT quota"))), \
         patch("app.utils.web_search.WebSearch.search_courses", new=AsyncMock(side_effect=RuntimeError("Tavily down"))):
        mock_settings.youtube_api_key = "yt-test-key"
        mock_settings.tavily_api_key = "tvly-test-key"

        resources = await fetch_live_resources("Clinical Triage", domain="healthcare")
        assert resources == []
