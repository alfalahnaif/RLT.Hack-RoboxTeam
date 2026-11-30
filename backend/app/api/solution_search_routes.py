"""Evidence-grounded global technology search, independent of procurement data."""
from __future__ import annotations

import os

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.solution_search import SearchResult, configured_llm, run_search

router = APIRouter(prefix="/api/v1", tags=["solution-search"])


class SolutionSearchRequest(BaseModel):
    query: str = Field(min_length=10, max_length=1000)


@router.post("/solution-search", response_model=SearchResult,
             summary="Search global technology solutions using Brave and source-grounded LLM assessment")
def solution_search(req: SolutionSearchRequest) -> SearchResult:
    key = os.getenv("BRAVE_SEARCH_API_KEY", "").strip()
    if not key:
        raise HTTPException(503, detail={"code": "BRAVE_NOT_CONFIGURED", "message": "Brave API key is missing"})
    try:
        llm = configured_llm()
    except ValueError as exc:
        raise HTTPException(503, detail={"code": "SOLUTION_LLM_NOT_CONFIGURED", "message": str(exc)}) from exc
    try:
        return run_search(req.query.strip(), brave_key=key, llm=llm)
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise HTTPException(503, detail={"code": "SOLUTION_SEARCH_UNAVAILABLE", "message": type(exc).__name__}) from exc
