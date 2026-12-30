from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from .config import APIFY_API_TOKEN, APIFY_IG_ACTOR, IG_SESSION_FILE, IG_USERNAME, REQUEST_DELAY_SEC
from .models import PlatformProfile, VideoPost

logger = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+91[\s\-]?)?[6-9]\d{9}")
HASHTAG_RE = re.compile(r"#(\w+)")
RESERVED_IG_PATHS = {
    "p", "reel", "reels", "tv", "stories", "explore", "accounts", "about",
    "directory", "developer", "legal", "press", "api", "privacy", "terms",
    "popular", "tags", "locations", "web", "direct", "invites", "s", "channel",
}


def extract_ig_username(url_or_handle: str) -> Optional[str]:
    if not url_or_handle:
        return None
    s = url_or_handle.strip()
    if s.startswith("@"):
        candidate = s[1:].strip("/").split("?")[0]
    elif "instagram.com" in s.lower():
        parsed = urlparse(s if s.startswith("http") else f"https://{s}")
        parts = [p for p in parsed.path.split("/") if p]
        if not parts:
            return None
        candidate = parts[0]
    else:
        candidate = s.strip("/").split("?")[0]
    candidate = candidate.lower().strip()
    if not candidate or candidate in RESERVED_IG_PATHS:
        return None
    if not re.match(r"^[a-z0-9._]{1,30}$", candidate):
        return None
    return candidate


def extract_contacts(text: str) -> Tuple[str, str]:
    if not text:
        return "Not found", "Not found"
    emails = [e for e in EMAIL_RE.findall(text) if not e.lower().endswith((".png", ".jpg", ".webp"))]
    phones = PHONE_RE.findall(text)
    email = emails[0] if emails else "Not found"
    phone = phones[0] if phones else "Not found"
    return email, phone


def _within_days(iso_date: Optional[str], days: int = 90) -> bool:
    if not iso_date:
        return False
    try:
        dt = datetime.fromisoformat(iso_date[:10]).replace(tzinfo=timezone.utc)
        return dt >= datetime.now(timezone.utc) - timedelta(days=days)
    except ValueError:
        return False


class InstagramCollector:
    """
    Collects public Instagram creator profiles and recent Reels/posts.

    Strategy order (all public data, no fake accounts):
    1. Apify `instagram-profile-scraper` (if APIFY_API_TOKEN is configured — most reliable).
    2. Instaloader public profile fetch (works free; may hit IG rate limits).
    3. Direct public HTML/og:meta fallback (lightweight, extracts public follower text when visible).
    """

    def __init__(self, max_posts: int = 10, lookback_days: int = 90) -> None:
        self.max_posts = max_posts
        self.lookback_days = lookback_days
        self._il_loader = None

    def _get_instaloader(self):
        if self._il_loader is not None:
            return self._il_loader
        try:
            import instaloader

            L = instaloader.Instaloader(
                download_pictures=False,
                download_videos=False,
                download_video_thumbnails=False,
                download_geotags=False,
                download_comments=False,
                save_metadata=False,
                quiet=True,
                max_connection_attempts=2,
            )
            if IG_USERNAME and IG_SESSION_FILE:
                try:
                    L.load_session_from_file(IG_USERNAME, IG_SESSION_FILE)
                    logger.info("Loaded Instagram session for @%s", IG_USERNAME)
                except Exception as exc:
                    logger.warning("Could not load IG session file: %s", exc)
            self._il_loader = L
            return L
        except Exception as exc:
            logger.warning("Instaloader unavailable: %s", exc)
            return None

    def fetch_profile_and_posts(self, url_or_handle: str) -> Tuple[Optional[PlatformProfile], List[VideoPost]]:
        username = extract_ig_username(url_or_handle)
        if not username:
            return None, []

        # 1. Apify (optional, recommended for large 150-creator Instagram runs)
        if APIFY_API_TOKEN:
            profile, posts, not_found = self._fetch_via_apify(username)
            if profile:
                return profile, posts
            if not_found:
                return None, []

        # 2. Instaloader public fetch (free)
        profile, posts = self._fetch_via_instaloader(username)
        if profile:
            return profile, posts

        # 3. Lightweight public HTML meta fallback (free, best-effort)
        profile, posts = self._fetch_via_public_meta(username)
        return profile, posts

    def _fetch_via_apify(self, username: str) -> Tuple[Optional[PlatformProfile], List[VideoPost], bool]:
        actor_slug = APIFY_IG_ACTOR.replace("/", "~")
        endpoint = f"https://api.apify.com/v2/acts/{actor_slug}/run-sync-get-dataset-items"
        params = {"token": APIFY_API_TOKEN, "timeout": 90}
        payload = {"usernames": [username]}
        try:
            with httpx.Client(timeout=100) as client:
                resp = client.post(endpoint, params=params, json=payload)
                if resp.status_code >= 400:
                    logger.warning("Apify IG error %s for @%s: %s", resp.status_code, username, resp.text[:200])
                    return None, [], False
                items = resp.json()
        except Exception as exc:
            logger.warning("Apify request failed for @%s: %s", username, exc)
            return None, [], False

        if not items or not isinstance(items, list):
            return None, [], False
        data = items[0]
        if data.get("error"):
            err = str(data.get("error"))
            logger.warning("Apify returned error for @%s: %s", username, err)
            return None, [], ("not_found" in err.lower() or "no_items" in err.lower())

        bio = data.get("biography") or ""
        ext_url = data.get("externalUrl") or ""
        ext_links = [ext_url] if ext_url else []
        for link_obj in data.get("externalUrls") or []:
            if isinstance(link_obj, dict) and link_obj.get("url"):
                ext_links.append(link_obj["url"])

        # Extract structured Email / Call button fields from Instagram Business/Creator profiles
        bus_email = str(
            data.get("publicEmail")
            or data.get("businessEmail")
            or data.get("email")
            or ""
        ).strip()
        raw_phone = str(
            data.get("publicPhoneNumber")
            or data.get("contactPhoneNumber")
            or data.get("businessPhoneNumber")
            or ""
        ).strip()
        cc = str(data.get("publicPhoneCountryCode") or "").strip().lstrip("+")
        bus_phone = f"+{cc}{raw_phone}" if (raw_phone and cc and not raw_phone.startswith("+")) else raw_phone

        profile = PlatformProfile(
            platform="Instagram",
            url=f"https://www.instagram.com/{username}/",
            handle=f"@{username}",
            display_name=data.get("fullName") or username,
            bio=bio,
            followers=data.get("followersCount"),
            following=data.get("followsCount"),
            post_count=data.get("postsCount"),
            external_links=list(dict.fromkeys(ext_links)),
            business_email=bus_email,
            business_phone=bus_phone,
            source_link=f"https://www.instagram.com/{username}/",
            verified_live=True,
        )

        posts: List[VideoPost] = []
        raw_posts = data.get("latestPosts") or []
        for p in raw_posts[: self.max_posts]:
            ts = p.get("timestamp")
            iso_date = ts[:10] if isinstance(ts, str) and len(ts) >= 10 else None
            caption = p.get("caption") or ""
            short_code = p.get("shortCode") or ""
            post_url = p.get("url") or (f"https://www.instagram.com/p/{short_code}/" if short_code else profile.url)
            views = p.get("videoViewCount") or p.get("videoPlayCount")
            posts.append(
                VideoPost(
                    platform="Instagram",
                    url=post_url,
                    title=caption.split("\n")[0][:120],
                    caption=caption,
                    hashtags=p.get("hashtags") or HASHTAG_RE.findall(caption),
                    published_at=iso_date,
                    views=int(views) if isinstance(views, (int, float)) else None,
                    likes=int(p["likesCount"]) if isinstance(p.get("likesCount"), (int, float)) else None,
                    comments=int(p["commentsCount"]) if isinstance(p.get("commentsCount"), (int, float)) else None,
                    is_within_90_days=_within_days(iso_date, self.lookback_days),
                )
            )
        return profile, posts, False

    def _fetch_via_instaloader(self, username: str) -> Tuple[Optional[PlatformProfile], List[VideoPost]]:
        L = self._get_instaloader()
        if not L:
            return None, []
        try:
            import instaloader

            time.sleep(REQUEST_DELAY_SEC)
            ig = instaloader.Profile.from_username(L.context, username)
            ext_links = [ig.external_url] if ig.external_url else []
            profile = PlatformProfile(
                platform="Instagram",
                url=f"https://www.instagram.com/{ig.username}/",
                handle=f"@{ig.username}",
                display_name=ig.full_name or ig.username,
                bio=ig.biography or "",
                followers=ig.followers,
                following=ig.followees,
                post_count=ig.mediacount,
                external_links=ext_links,
                source_link=f"https://www.instagram.com/{ig.username}/",
                verified_live=True,
            )

            posts: List[VideoPost] = []
            try:
                for idx, p in enumerate(ig.get_posts()):
                    if idx >= self.max_posts:
                        break
                    iso_date = p.date_utc.strftime("%Y-%m-%d") if p.date_utc else None
                    caption = p.caption or ""
                    views = p.video_view_count if p.is_video else None
                    posts.append(
                        VideoPost(
                            platform="Instagram",
                            url=f"https://www.instagram.com/p/{p.shortcode}/",
                            title=caption.split("\n")[0][:120],
                            caption=caption,
                            hashtags=list(p.caption_hashtags or []) or HASHTAG_RE.findall(caption),
                            published_at=iso_date,
                            views=views,
                            likes=p.likes,
                            comments=p.comments,
                            is_within_90_days=_within_days(iso_date, self.lookback_days),
                        )
                    )
            except Exception as post_exc:
                logger.info("IG posts fetch partially skipped for @%s: %s", username, post_exc)

            return profile, posts
        except Exception as exc:
            logger.info("Instaloader failed for @%s: %s", username, exc)
            return None, []

    def _fetch_via_public_meta(self, username: str) -> Tuple[Optional[PlatformProfile], List[VideoPost]]:
        url = f"https://www.instagram.com/{username}/"
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        }
        try:
            time.sleep(REQUEST_DELAY_SEC)
            with httpx.Client(timeout=15, follow_redirects=True, headers=headers) as client:
                resp = client.get(url)
                if resp.status_code != 200:
                    return None, []
                html = resp.text
        except Exception as exc:
            logger.info("Public IG HTML fetch failed for @%s: %s", username, exc)
            return None, []

        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        og_title = (soup.find("meta", property="og:title") or {}).get("content", "")
        meta_desc = (soup.find("meta", attrs={"name": "description"}) or {}).get("content", "")
        if not og_title and not meta_desc:
            return None, []

        followers = _parse_compact_count(meta_desc, r"([\d.,]+[KMBkmb]?)\s+Followers")
        following = _parse_compact_count(meta_desc, r"([\d.,]+[KMBkmb]?)\s+Following")
        post_count = _parse_compact_count(meta_desc, r"([\d.,]+[KMBkmb]?)\s+Posts")

        if followers is None:
            # Instagram served a login wall without follower count; don't mark verified
            return None, []

        display_name = og_title.split("(@")[0].strip() if "(@" in og_title else username
        profile = PlatformProfile(
            platform="Instagram",
            url=url,
            handle=f"@{username}",
            display_name=display_name or username,
            bio=meta_desc,
            followers=followers,
            following=following,
            post_count=post_count,
            source_link=url,
            verified_live=True,
        )
        return profile, []


def _parse_compact_count(text: str, pattern: str) -> Optional[int]:
    m = re.search(pattern, text or "", re.IGNORECASE)
    if not m:
        return None
    raw = m.group(1).replace(",", "").strip().upper()
    mult = 1
    if raw.endswith("K"):
        mult = 1_000
        raw = raw[:-1]
    elif raw.endswith("M"):
        mult = 1_000_000
        raw = raw[:-1]
    elif raw.endswith("B"):
        mult = 1_000_000_000
        raw = raw[:-1]
    try:
        return int(float(raw) * mult)
    except ValueError:
        return None
