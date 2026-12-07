"""Learning management endpoints."""
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from fastapi import APIRouter, HTTPException, status, Depends
from pydantic import BaseModel
from app.ai.learning_orchestrator import LearningOrchestrator
from app.config import settings
from app.utils.logger import logger

router = APIRouter()

class ResourceToggleRequest(BaseModel):
    resource_key: str
    title: str = ""
    url: str = ""
    completed: bool

def _get_store_path() -> Path:
    return Path(getattr(settings, "learning_store_path", "./data/learning_memory.json"))

def _load_store_data() -> dict:
    path = _get_store_path()
    if not path.exists():
        return {"patterns": [], "feedback": [], "completed_resources": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if "completed_resources" not in data:
            data["completed_resources"] = {}
        return data
    except Exception as e:
        logger.warning(f"Failed to read learning store: {e}")
        return {"patterns": [], "feedback": [], "completed_resources": {}}

def _save_store_data(data: dict) -> None:
    path = _get_store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")

def get_learning_orchestrator() -> LearningOrchestrator:
    return LearningOrchestrator()

@router.get(
    "/stats",
    summary="Get learning statistics"
)
async def get_learning_stats(
    orchestrator: LearningOrchestrator = Depends(get_learning_orchestrator)
):
    """Get statistics about the learning system."""
    return await orchestrator.get_stats()

@router.get(
    "/patterns",
    summary="Get patterns for a context"
)
async def get_patterns_for_context(
    resume_domain: str,
    jd_domain: str,
    orchestrator: LearningOrchestrator = Depends(get_learning_orchestrator)
):
    """Get patterns relevant to a specific context."""
    context = {
        "resume_domain": resume_domain,
        "jd_domain": jd_domain
    }
    return await orchestrator.get_patterns_for_context(context)

@router.get(
    "/resources/progress",
    summary="Get completed roadmap resources"
)
async def get_resource_progress():
    """Return map of completed roadmap learning resources."""
    data = _load_store_data()
    return {"completed_resources": data.get("completed_resources", {})}

@router.post(
    "/resources/toggle",
    summary="Toggle completion status of a roadmap learning resource"
)
async def toggle_resource_completion(payload: ResourceToggleRequest):
    """Persist completion state for a roadmap learning resource."""
    try:
        data = _load_store_data()
        completed_map = data.setdefault("completed_resources", {})
        if payload.completed:
            completed_map[payload.resource_key] = {
                "title": payload.title,
                "url": payload.url,
                "completed_at": datetime.now(timezone.utc).isoformat()
            }
        else:
            completed_map.pop(payload.resource_key, None)
        _save_store_data(data)
        return {"status": "ok", "completed_resources": completed_map}
    except Exception as e:
        logger.error(f"Failed to toggle resource completion: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save resource completion state"
        )
