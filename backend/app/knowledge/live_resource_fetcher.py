"""Universal Live Web & YouTube Resource Fetcher for Any Domain."""
import asyncio
import hashlib
from typing import List
from app.config import settings
from app.knowledge.models import VerifiedResource
from app.utils.logger import logger


def _make_id(prefix: str, url: str) -> str:
    digest = hashlib.md5(url.encode("utf-8")).hexdigest()[:10]
    return f"{prefix}-{digest}"


async def _fetch_youtube_videos(skill: str, domain: str, limit: int = 1) -> List[VerifiedResource]:
    """Fetch live YouTube video tutorials using YOUTUBE_API_KEY."""
    if not getattr(settings, "youtube_api_key", None):
        return []
    try:
        from app.utils.youtube_api import YouTubeAPI
        yt = YouTubeAPI()
        query = f"{skill} {domain} tutorial" if domain and domain != "general" else f"{skill} tutorial"
        results = await yt.search_videos(query, max_results=limit)
        resources: List[VerifiedResource] = []
        for item in results or []:
            url = item.get("url")
            if not url:
                continue
            resources.append(
                VerifiedResource(
                    id=_make_id("live-yt", url),
                    title=item.get("title") or f"{skill} Video Tutorial",
                    url=url,
                    platform="YouTube",
                    type="youtube_video",
                    domain=domain or "tech",
                    skills_covered=[skill.lower()],
                    difficulty="intermediate",
                    duration_hours=1.5,
                    is_free=True,
                    description=f"Live YouTube tutorial for {skill} ({item.get('channel', 'YouTube')}).",
                    health_status="active",
                )
            )
        return resources
    except Exception as e:
        logger.debug(f"Live YouTube fetch skipped for '{skill}': {e}")
        return []


async def _fetch_web_articles_and_books(skill: str, domain: str, limit: int = 2) -> List[VerifiedResource]:
    """Fetch live articles, documentation, and books using TAVILY_API_KEY."""
    if not getattr(settings, "tavily_api_key", None):
        return []
    try:
        from app.utils.web_search import WebSearch
        ws = WebSearch()
        dom_hint = domain if domain and domain != "general" else ""
        query = f"{skill} {dom_hint} guide OR documentation OR book".strip()
        results = await ws.search_courses(query)
        resources: List[VerifiedResource] = []
        for item in results or []:
            url = item.get("url")
            if not url:
                continue
            title = item.get("title") or f"{skill} Guide"
            is_book = any(k in title.lower() or k in url.lower() for k in ("book", "amazon.com", "goodreads", "oreilly", "press"))
            resources.append(
                VerifiedResource(
                    id=_make_id("live-web", url),
                    title=title,
                    url=url,
                    platform="Book / Reference" if is_book else "Web Guide",
                    type="documentation",
                    domain=domain or "tech",
                    skills_covered=[skill.lower()],
                    difficulty="intermediate",
                    duration_hours=3.0,
                    is_free=not is_book,
                    description=(item.get("content") or item.get("snippet") or f"Authoritative resource for {skill}.")[:220],
                    health_status="active",
                )
            )
        return resources
    except Exception as e:
        logger.debug(f"Live Tavily fetch skipped for '{skill}': {e}")
        return []


async def fetch_live_resources(
    skill: str,
    domain: str = "general",
    need_video: bool = True,
    need_docs: bool = True,
    timeout_seconds: float = 6.0,
) -> List[VerifiedResource]:
    """Concurrently fetch live YouTube videos and web articles/books for any domain."""
    tasks = []
    if need_video:
        tasks.append(_fetch_youtube_videos(skill, domain, limit=1))
    if need_docs:
        tasks.append(_fetch_web_articles_and_books(skill, domain, limit=1))
    if not tasks:
        return []

    try:
        results = await asyncio.wait_for(
            asyncio.gather(*tasks, return_exceptions=True),
            timeout=timeout_seconds,
        )
    except asyncio.TimeoutError:
        logger.debug(f"Live resource fetch timed out for '{skill}'")
        return []

    merged: List[VerifiedResource] = []
    for res in results:
        if isinstance(res, list):
            merged.extend(res)
    return merged
