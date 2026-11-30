"""Live global technology discovery from Brave web results.

This endpoint exposes discovery leads only. Evidence verification and LLM ranking
belong to the subsequent solution-search pipeline, not to Brave snippets.
"""
from __future__ import annotations

import ipaddress
import os
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.enrichment.discovery import BraveSearchApi
from app.enrichment.profile_models import SourceRateLimited, SourceUnavailable
from app.enrichment.providers import HttpFetcher

router = APIRouter(prefix="/api/v1", tags=["solution-discovery"])


class DiscoveryRequest(BaseModel):
    query: str = Field(min_length=3, max_length=600)
    limit: int = Field(default=10, ge=1, le=20)


class DiscoveryLead(BaseModel):
    url: str
    title: str
    snippet: str
    source: str = "BRAVE_SEARCH_API"
    evidence_status: str = "UNVERIFIED_SEARCH_HIT"


class DiscoveryResponse(BaseModel):
    query: str
    results: list[DiscoveryLead]


def make_fetcher() -> HttpFetcher:
    return HttpFetcher(timeout=8, min_interval=0)


def _public_https(url: str) -> bool:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
        if parts.scheme != "https" or not host or parts.username is not None or parts.password is not None:
            return False
        _ = parts.port  # Reject malformed/out-of-range ports before any request.
        if host == "localhost" or host.endswith((".local", ".localhost", ".internal")):
            return False
        try:
            return ipaddress.ip_address(host).is_global
        except ValueError:
            return "." in host
    except ValueError:
        return False


@router.post("/solution-discovery", response_model=DiscoveryResponse,
             summary="Discover global technology pages via Brave Search API")
def discover(req: DiscoveryRequest) -> DiscoveryResponse:
    key = os.getenv("BRAVE_SEARCH_API_KEY", "").strip()
    if not key:
        raise HTTPException(503, detail={"code": "BRAVE_NOT_CONFIGURED", "message": "BRAVE_SEARCH_API_KEY is not configured"})
    fetcher = make_fetcher()
    try:
        hits = BraveSearchApi(key, fetcher).search_web(req.query, count=req.limit)
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "INVALID_QUERY", "message": str(exc)}) from exc
    except SourceRateLimited as exc:
        raise HTTPException(503, detail={"code": "BRAVE_RATE_LIMITED", "message": str(exc)}) from exc
    except SourceUnavailable as exc:
        raise HTTPException(503, detail={"code": "BRAVE_UNAVAILABLE", "message": str(exc)}) from exc
    finally:
        fetcher.close()
    seen: set[str] = set()
    results: list[DiscoveryLead] = []
    for hit in hits:
        url = hit.url.strip()
        if not _public_https(url) or url in seen:
            continue
        seen.add(url)
        results.append(DiscoveryLead(url=url, title=hit.title, snippet=hit.snippet))
    return DiscoveryResponse(query=req.query, results=results)
