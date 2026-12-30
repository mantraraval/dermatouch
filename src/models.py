from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class VideoPost(BaseModel):
    platform: str  # "Instagram" | "YouTube"
    url: str
    title: str = ""
    caption: str = ""
    hashtags: List[str] = Field(default_factory=list)
    published_at: Optional[str] = None  # ISO date YYYY-MM-DD
    views: Optional[int] = None
    likes: Optional[int] = None
    comments: Optional[int] = None
    transcript: str = ""
    audio_language: str = ""
    is_within_90_days: bool = False


class CompetitorMention(BaseModel):
    brand: str
    source_type: str  # "caption/tag" | "spoken_audio"
    video_url: str
    published_at: Optional[str] = None
    evidence_snippet: str = ""


class PlatformProfile(BaseModel):
    platform: str  # Instagram | YouTube | Facebook | LinkedIn | Snapchat
    url: str
    handle: str = ""
    display_name: str = ""
    bio: str = ""
    followers: Optional[int] = None
    following: Optional[int] = None
    post_count: Optional[int] = None
    external_links: List[str] = Field(default_factory=list)
    business_email: str = ""
    business_phone: str = ""
    same_person_proof: str = ""
    source_link: str = ""
    verified_live: bool = False


class CreatorRecord(BaseModel):
    # Identity
    creator_id: str  # canonical key (e.g. handle or channel id)
    date_checked: str
    priority: str = "Priority 2"  # Exact dropdown value from Dermatouch template
    full_name: str = "Not found"
    channel_name: str = "Not found"
    genre_group: str = ""  # One of the 6 assignment groups
    niche: str = ""  # Exact dropdown value from ALLOWED_NICHES
    gender: str = "Not found"  # Male | Female | Other | Not found
    tier: str = ""  # Nano | Micro
    primary_platform: str = ""  # Instagram | YouTube

    # Primary metrics
    primary_followers: Optional[int] = None
    primary_url: str = ""
    avg_views_last_10: Optional[int] = None
    avg_likes_last_10: Optional[int] = None
    avg_comments_last_10: Optional[int] = None
    follower_quality_flag: str = "OK"  # OK | SUSPECT
    follower_quality_reason: str = ""

    # Cross-platform profiles
    profiles: Dict[str, PlatformProfile] = Field(default_factory=dict)

    # Contacts (public business only)
    email: str = "Not found"
    phone: str = "Not found"

    # Location
    country: str = "India"
    state: str = "Not found"
    city: str = "Not found"
    region: str = "Not found"

    # Language verification (heard in reels/videos)
    language: str = "Not found"
    language_source: str = ""  # e.g., "transcript_gemini" | "audio_gemini" | "caption_only_needs_audio"
    language_confidence: str = "low"

    # Recent posts & competitors
    recent_posts: List[VideoPost] = Field(default_factory=list)
    competitor_mentions: List[CompetitorMention] = Field(default_factory=list)

    # Best 30 selection
    is_best_30: bool = False
    best_30_reason: str = ""

    def profile_url(self, platform: str) -> str:
        prof = self.profiles.get(platform)
        return prof.url if prof and prof.url else "Not found"


class ProofRecord(BaseModel):
    creator: str
    field: str
    value: str
    source_link: str
    date_checked: str
