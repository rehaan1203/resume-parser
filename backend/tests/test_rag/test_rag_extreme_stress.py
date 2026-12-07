"""Extreme RAG stress tests: oversized 15k inputs, special chars, 0-match CRAG, and cache saturation."""
import pytest
from app.knowledge.retriever import get_retriever
from app.knowledge.semantic_cache import SemanticVectorCache


@pytest.mark.asyncio
async def test_rag_extreme_oversized_and_special_char_queries():
    """Verify RAG handles 15,000-char inputs, empty strings, and special-char tech skills (C++, C#, .NET)."""
    retriever = get_retriever()
    oversized = ("python fastapi " * 1000)[:15000]
    res_big = await retriever.retrieve_for_skill_gaps([oversized])
    assert res_big is not None

    res_empty = await retriever.retrieve_for_skill_gaps([])
    assert res_empty is not None

    res_special = await retriever.retrieve_for_skill_gaps(["C++", "C#", ".NET"])
    assert res_special is not None


@pytest.mark.asyncio
async def test_rag_zero_match_crag_no_crash():
    """Verify completely unknown/nonsense skills do not crash RAG or CRAG grading."""
    retriever = get_retriever()
    res = await retriever.retrieve_for_skill_gaps(["xyzzy_nonexistent_skill_99999"])
    assert res is not None


def test_semantic_cache_saturation_stability():
    """Verify SemanticVectorCache handles rapid insertion of 250+ entries without crashing."""
    cache = SemanticVectorCache(max_entries=100)
    for i in range(250):
        vec = [float((i % 10) == j) for j in range(10)]
        cache.set(f"query skill {i}", vec, {"result": i})
    assert len(cache._entries) <= 100
