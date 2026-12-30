from __future__ import annotations

import logging
import time
from typing import Dict, List, Set

import httpx

from .config import GOOGLE_CSE_API_KEY, GOOGLE_CSE_CX, REQUEST_DELAY_SEC
from .instagram_collector import extract_ig_username
from .youtube_collector import YouTubeCollector

logger = logging.getLogger(__name__)


class WebSearcher:
    """Public web discovery using Google CSE (if keyed) or DuckDuckGo (free, no key)."""

    def search_urls(self, query: str, max_results: int = 10) -> List[Dict[str, str]]:
        if GOOGLE_CSE_API_KEY and GOOGLE_CSE_CX:
            res = self._google_cse(query, max_results)
            if res:
                return res
        return self._ddg_search(query, max_results)

    def _google_cse(self, query: str, max_results: int) -> List[Dict[str, str]]:
        url = "https://www.googleapis.com/customsearch/v1"
        params = {
            "key": GOOGLE_CSE_API_KEY,
            "cx": GOOGLE_CSE_CX,
            "q": query,
            "num": min(max_results, 10),
        }
        try:
            with httpx.Client(timeout=15) as client:
                resp = client.get(url, params=params)
                if resp.status_code != 200:
                    return []
                data = resp.json()
                return [
                    {
                        "url": item.get("link", ""),
                        "title": item.get("title", ""),
                        "snippet": item.get("snippet", ""),
                    }
                    for item in data.get("items", [])
                ]
        except Exception as exc:
            logger.info("Google CSE failed: %s", exc)
            return []

    def _ddg_search(self, query: str, max_results: int) -> List[Dict[str, str]]:
        try:
            from ddgs import DDGS

            time.sleep(max(0.5, REQUEST_DELAY_SEC * 0.5))
            with DDGS() as ddgs:
                raw = list(ddgs.text(query, max_results=max_results))
            return [
                {
                    "url": r.get("href", ""),
                    "title": r.get("title", ""),
                    "snippet": r.get("body", ""),
                }
                for r in raw
                if r.get("href")
            ]
        except Exception as exc:
            logger.info("DuckDuckGo search failed for '%s': %s", query, exc)
            return []


class CreatorDiscovery:
    """Discovers candidate Instagram handles AND YouTube channel IDs from a brief."""

    def __init__(self, yt_collector: YouTubeCollector, web_searcher: WebSearcher) -> None:
        self.yt = yt_collector
        self.web = web_searcher

    def discover_instagram_handles(
        self,
        language: str,
        keywords: List[str],
        search_terms: List[str],
        location_terms: str = "",
        limit: int = 20,
    ) -> List[str]:
        handles: List[str] = []
        seen: Set[str] = set()
        lang_term = search_terms[0] if search_terms else language.lower()
        loc_suffix = f" {location_terms}".strip()
        for kw in keywords:
            if len(handles) >= limit:
                break
            # Try unquoted + simpler queries so public search engines return real IG profiles
            for query in [
                f"instagram.com {kw} {lang_term} {loc_suffix}".strip(),
                f"site:instagram.com {kw} {lang_term} india",
            ]:
                for hit in self.web.search_urls(query, max_results=10):
                    u = extract_ig_username(hit["url"])
                    if u and u not in seen:
                        seen.add(u)
                        handles.append(u)
                        if len(handles) >= limit:
                            break
                if len(handles) >= limit:
                    break
        return handles

    def discover_youtube_channels(
        self,
        language: str,
        keywords: List[str],
        search_terms: List[str],
        location_terms: str = "",
        limit: int = 20,
    ) -> List[str]:
        channel_ids: List[str] = []
        seen: Set[str] = set()
        lang_term = search_terms[0] if search_terms else language
        for kw in keywords:
            if len(channel_ids) >= limit:
                break
            q = f"{kw} {lang_term} {location_terms}".strip()
            for cid in self.yt.search_channels(q, max_results=15):
                if cid not in seen:
                    seen.add(cid)
                    channel_ids.append(cid)
                    if len(channel_ids) >= limit:
                        break
        return channel_ids
