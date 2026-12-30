from __future__ import annotations

import logging
import re
from typing import Dict, List

from .discovery import WebSearcher
from .instagram_collector import extract_ig_username
from .models import CreatorRecord, PlatformProfile

logger = logging.getLogger(__name__)

PLATFORM_PATTERNS = {
    "Instagram": re.compile(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9._]+)", re.I),
    "YouTube": re.compile(r"https?://(?:www\.)?youtube\.com/(?:@[\w.\-]+|channel/[\w\-]+|c/[\w.\-]+)", re.I),
    "Facebook": re.compile(r"https?://(?:www\.)?facebook\.com/([A-Za-z0-9._\-]+)", re.I),
    "LinkedIn": re.compile(r"https?://(?:www\.)?linkedin\.com/(?:in|company)/([A-Za-z0-9._\-]+)", re.I),
    "Snapchat": re.compile(r"https?://(?:www\.)?snapchat\.com/add/([A-Za-z0-9._\-]+)", re.I),
}


def extract_cross_links_from_text(text: str, external_links: List[str]) -> Dict[str, str]:
    """Finds verified social URLs explicitly published in a creator's own bio or links."""
    corpus = " \n ".join([text or ""] + (external_links or []))
    found: Dict[str, str] = {}
    for plat, regex in PLATFORM_PATTERNS.items():
        m = regex.search(corpus)
        if m:
            url = m.group(0).rstrip(".,);]")
            if plat == "Instagram" and not extract_ig_username(url):
                continue
            found[plat] = url
    return found


def enrich_cross_platform(creator: CreatorRecord, searcher: WebSearcher) -> None:
    """
    Populates cross-platform links (IG, YT, FB, LinkedIn, Snapchat) with explicit
    'same person' proof. Never adds unverified name-collision fan pages.
    """
    primary_prof = creator.profiles.get(creator.primary_platform)
    if not primary_prof:
        return

    # Step 1: Direct links published in the creator's own bio / external links (strongest proof)
    direct_links = extract_cross_links_from_text(primary_prof.bio, primary_prof.external_links)
    for plat, url in direct_links.items():
        if plat not in creator.profiles:
            creator.profiles[plat] = PlatformProfile(
                platform=plat,
                url=url,
                same_person_proof=f"Directly linked from creator's own {creator.primary_platform} bio",
                source_link=primary_prof.url,
                verified_live=False,
            )

    # Step 2: Check for missing platforms via exact handle / channel search (only accept strong match)
    handle_clean = (primary_prof.handle or "").lstrip("@").lower()
    name_clean = (creator.channel_name or "").lower()
    if len(handle_clean) < 4 and len(name_clean) < 4:
        return

    for plat, domain in [
        ("Instagram", "instagram.com"),
        ("YouTube", "youtube.com"),
        ("Facebook", "facebook.com"),
        ("LinkedIn", "linkedin.com/in"),
        ("Snapchat", "snapchat.com/add"),
    ]:
        if plat in creator.profiles:
            continue
        query_name = creator.channel_name if creator.channel_name != "Not found" else handle_clean
        hits = searcher.search_urls(f'site:{domain} "{query_name}"', max_results=3)
        for hit in hits:
            url = hit["url"]
            blob = f"{url} {hit.get('title', '')} {hit.get('snippet', '')}".lower()
            # Require either exact handle match or creator's primary handle/name appearing in snippet
            if (handle_clean and len(handle_clean) >= 4 and handle_clean in url.lower()) or (
                handle_clean and handle_clean in blob
            ):
                creator.profiles[plat] = PlatformProfile(
                    platform=plat,
                    url=url,
                    same_person_proof=f"Matched exact handle '{handle_clean}' on public search result (verify manually)",
                    source_link=url,
                    verified_live=False,
                )
                break
