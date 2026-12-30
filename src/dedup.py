from __future__ import annotations

import re
from typing import List, Set

from .models import CreatorRecord


def _norm_url(url: str) -> str:
    if not url or url.lower() == "not found":
        return ""
    u = url.lower().strip().rstrip("/")
    u = re.sub(r"^https?://(?:www\.)?", "", u)
    return u.split("?")[0]


def deduplicate_creators(creators: List[CreatorRecord]) -> List[CreatorRecord]:
    """
    Removes duplicate people across platforms by checking:
    - primary URL / canonical ID
    - any cross-platform profile URL (IG, YT, FB, LinkedIn, Snapchat)
    - published business email or phone number
    """
    seen_urls: Set[str] = set()
    seen_emails: Set[str] = set()
    seen_phones: Set[str] = set()
    unique: List[CreatorRecord] = []

    for c in creators:
        urls = {_norm_url(c.primary_url)}
        for prof in c.profiles.values():
            urls.add(_norm_url(prof.url))
        urls.discard("")

        email = c.email.lower().strip() if c.email and c.email.lower() != "not found" else ""
        phone = re.sub(r"\D", "", c.phone) if c.phone and c.phone.lower() != "not found" else ""

        if any(u in seen_urls for u in urls):
            continue
        if email and email in seen_emails:
            continue
        if phone and len(phone) >= 10 and phone in seen_phones:
            continue

        seen_urls.update(urls)
        if email:
            seen_emails.add(email)
        if phone and len(phone) >= 10:
            seen_phones.add(phone)
        unique.append(c)

    return unique
