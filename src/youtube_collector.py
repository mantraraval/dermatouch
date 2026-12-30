from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from googleapiclient.discovery import build
from youtube_transcript_api import YouTubeTranscriptApi

from .config import YOUTUBE_API_KEY
from .models import PlatformProfile, VideoPost

logger = logging.getLogger(__name__)

URL_RE = re.compile(r"https?://[^\s)\]>\"']+")
HASHTAG_RE = re.compile(r"#(\w+)")


def _within_days(iso_date: Optional[str], days: int = 90) -> bool:
    if not iso_date:
        return False
    try:
        dt = datetime.fromisoformat(iso_date[:10]).replace(tzinfo=timezone.utc)
        return dt >= datetime.now(timezone.utc) - timedelta(days=days)
    except ValueError:
        return False


class YouTubeCollector:
    """Fetches public YouTube channel metrics, last 10 videos, transcripts, and bio links."""

    def __init__(self, max_posts: int = 10, lookback_days: int = 90) -> None:
        self.max_posts = max_posts
        self.lookback_days = lookback_days
        self.service = None
        if YOUTUBE_API_KEY:
            try:
                self.service = build("youtube", "v3", developerKey=YOUTUBE_API_KEY, cache_discovery=False)
            except Exception as exc:
                logger.warning("Could not initialize YouTube Data API client: %s", exc)

    def search_channels(self, query: str, max_results: int = 15, region_code: str = "IN") -> List[str]:
        if not self.service:
            return []
        try:
            resp = (
                self.service.search()
                .list(
                    part="snippet",
                    q=query,
                    type="channel",
                    regionCode=region_code,
                    maxResults=min(max_results, 25),
                )
                .execute()
            )
            ids = []
            for item in resp.get("items", []):
                cid = item.get("id", {}).get("channelId")
                if cid:
                    ids.append(cid)
            return ids
        except Exception as exc:
            logger.warning("YouTube search failed for '%s': %s", query, exc)
            return []

    def fetch_channel_and_posts(self, channel_id: str) -> Tuple[Optional[PlatformProfile], List[VideoPost]]:
        if not self.service:
            return None, []
        try:
            ch_resp = (
                self.service.channels()
                .list(part="snippet,statistics,contentDetails", id=channel_id)
                .execute()
            )
            items = ch_resp.get("items", [])
            if not items:
                return None, []
            item = items[0]
            snippet = item.get("snippet", {})
            stats = item.get("statistics", {})
            uploads_playlist = (
                item.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
            )
            if stats.get("hiddenSubscriberCount"):
                followers = None
            else:
                followers = int(stats["subscriberCount"]) if stats.get("subscriberCount") else None

            desc = snippet.get("description", "") or ""
            custom_url = snippet.get("customUrl", "")
            channel_url = (
                f"https://www.youtube.com/{custom_url}"
                if custom_url.startswith("@")
                else f"https://www.youtube.com/channel/{channel_id}"
            )
            profile = PlatformProfile(
                platform="YouTube",
                url=channel_url,
                handle=custom_url or channel_id,
                display_name=snippet.get("title", "Not found"),
                bio=desc,
                followers=followers,
                post_count=int(stats["videoCount"]) if stats.get("videoCount") else None,
                external_links=list(dict.fromkeys(URL_RE.findall(desc))),
                source_link=channel_url,
                verified_live=True,
            )

            posts = self._fetch_recent_videos(uploads_playlist) if uploads_playlist else []
            return profile, posts
        except Exception as exc:
            logger.warning("YouTube channel fetch failed for %s: %s", channel_id, exc)
            return None, []

    def _fetch_recent_videos(self, uploads_playlist_id: str) -> List[VideoPost]:
        if not self.service:
            return []
        try:
            pl_resp = (
                self.service.playlistItems()
                .list(part="contentDetails", playlistId=uploads_playlist_id, maxResults=self.max_posts)
                .execute()
            )
            video_ids = [
                it["contentDetails"]["videoId"]
                for it in pl_resp.get("items", [])
                if it.get("contentDetails", {}).get("videoId")
            ]
            if not video_ids:
                return []

            vid_resp = (
                self.service.videos()
                .list(part="snippet,statistics", id=",".join(video_ids))
                .execute()
            )
            posts: List[VideoPost] = []
            for v in vid_resp.get("items", []):
                vid = v["id"]
                sn = v.get("snippet", {})
                st = v.get("statistics", {})
                pub = sn.get("publishedAt", "")
                iso_date = pub[:10] if len(pub) >= 10 else None
                desc = sn.get("description", "") or ""
                title = sn.get("title", "") or ""
                tags = list(sn.get("tags") or [])
                hashtags = list(dict.fromkeys(HASHTAG_RE.findall(f"{title} {desc}") + tags))
                url = f"https://www.youtube.com/watch?v={vid}"
                posts.append(
                    VideoPost(
                        platform="YouTube",
                        url=url,
                        title=title,
                        caption=desc,
                        hashtags=hashtags,
                        published_at=iso_date,
                        views=int(st["viewCount"]) if st.get("viewCount") else None,
                        likes=int(st["likeCount"]) if st.get("likeCount") else None,
                        comments=int(st["commentCount"]) if st.get("commentCount") else None,
                        audio_language=sn.get("defaultAudioLanguage", "") or sn.get("defaultLanguage", ""),
                        is_within_90_days=_within_days(iso_date, self.lookback_days),
                    )
                )
            return posts
        except Exception as exc:
            logger.warning("YouTube recent videos fetch failed: %s", exc)
            return []

    @staticmethod
    def fetch_transcript(video_url: str, preferred_langs: Optional[List[str]] = None) -> str:
        m = re.search(r"(?:v=|shorts/)([A-Za-z0-9_\-]{11})", video_url)
        if not m:
            return ""
        vid = m.group(1)
        langs = preferred_langs or ["hi", "gu", "mr", "en-IN", "en"]
        try:
            api = YouTubeTranscriptApi()
            transcript = api.fetch(vid, languages=langs)
            text = " ".join(chunk.text for chunk in transcript if getattr(chunk, "text", ""))
            return text[:4000]
        except Exception:
            try:
                transcript_list = YouTubeTranscriptApi.get_transcript(vid, languages=langs)
                return " ".join(chunk.get("text", "") for chunk in transcript_list)[:4000]
            except Exception:
                return ""
