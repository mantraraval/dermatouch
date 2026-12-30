from __future__ import annotations

import json
import logging
import re
from typing import Dict, List, Optional, Tuple

from .config import (
    ALLOWED_NICHES,
    COMPETITOR_BRANDS,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    STATE_TO_REGION,
    load_prompt,
)
from .models import CompetitorMention, CreatorRecord, VideoPost

logger = logging.getLogger(__name__)


def _extract_json(text: str):
    if not text:
        return None
    cleaned = text.strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.I)
    if m:
        cleaned = m.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = min((cleaned.find(ch) for ch in ["{", "["] if cleaned.find(ch) != -1), default=-1)
        if start == -1:
            return None
        try:
            return json.loads(cleaned[start:])
        except json.JSONDecodeError:
            return None


def compute_metrics_and_quality(creator: CreatorRecord) -> None:
    """Computes avg views/likes/comments of last 10 posts and flags suspicious follower quality."""
    posts = creator.recent_posts[:10]
    views = [p.views for p in posts if p.views is not None]
    likes = [p.likes for p in posts if p.likes is not None]
    comments = [p.comments for p in posts if p.comments is not None]

    creator.avg_views_last_10 = int(sum(views) / len(views)) if views else None
    creator.avg_likes_last_10 = int(sum(likes) / len(likes)) if likes else None
    creator.avg_comments_last_10 = int(sum(comments) / len(comments)) if comments else None

    followers = creator.primary_followers or 0
    reasons: List[str] = []
    if followers >= 5000 and creator.avg_views_last_10 is not None:
        view_ratio = creator.avg_views_last_10 / max(followers, 1)
        if view_ratio < 0.03:
            reasons.append(f"Very low avg views/followers ratio ({view_ratio:.1%})")
    if creator.avg_views_last_10 and creator.avg_likes_last_10 is not None and creator.avg_views_last_10 >= 1000:
        like_ratio = creator.avg_likes_last_10 / creator.avg_views_last_10
        if like_ratio < 0.005:
            reasons.append(f"Very low likes/views ratio ({like_ratio:.2%})")
    prof = creator.profiles.get(creator.primary_platform)
    if prof and prof.following and followers > 0 and prof.following > followers * 2 and followers >= 5000:
        reasons.append(f"High following/followers ratio ({prof.following}/{followers})")

    if reasons:
        creator.follower_quality_flag = "SUSPECT"
        creator.follower_quality_reason = "; ".join(reasons)
    elif creator.avg_views_last_10 is None:
        creator.follower_quality_flag = "UNKNOWN"
        creator.follower_quality_reason = "Recent post view counts unavailable publicly"
    else:
        ratio = (creator.avg_views_last_10 / followers) if followers > 0 else 0
        creator.follower_quality_flag = "OK"
        creator.follower_quality_reason = f"Avg views {creator.avg_views_last_10:,} ({ratio:.1%} of followers)"


def detect_competitors_rule_based(posts: List[VideoPost], include_spoken: bool = False) -> List[CompetitorMention]:
    """Deterministic keyword/hashtag/@mention scan for competitor brands in last 90 days."""
    mentions: List[CompetitorMention] = []
    seen = set()
    for p in posts:
        if not p.is_within_90_days and not include_spoken:
            continue
        sources: List[Tuple[str, str]] = [
            ("caption/tag", f"{p.title}\n{p.caption}\n{' '.join(p.hashtags)}")
        ]
        if include_spoken and p.transcript:
            sources.append(("spoken_audio", p.transcript))
        for src_type, text in sources:
            low = text.lower()
            if not low.strip():
                continue
            for brand, aliases in COMPETITOR_BRANDS.items():
                for alias in aliases:
                    pattern = r"(?<![a-z0-9])" + re.escape(alias.lower()) + r"(?![a-z0-9])"
                    m = re.search(pattern, low)
                    if m:
                        key = (brand, p.url, src_type)
                        if key not in seen:
                            seen.add(key)
                            start = max(0, m.start() - 25)
                            end = min(len(text), m.end() + 45)
                            snippet = text[start:end].replace("\n", " ").strip()
                            mentions.append(
                                CompetitorMention(
                                    brand=brand,
                                    source_type=src_type,
                                    video_url=p.url,
                                    published_at=p.published_at,
                                    evidence_snippet=snippet[:100],
                                )
                            )
                        break
    return mentions


class GeminiAnalyzer:
    """Uses Gemini (gemini-2.5-flash) with transparent prompts and safe rule-based fallbacks."""

    def __init__(self) -> None:
        self.client = None
        self._quota_exhausted = False
        if GEMINI_API_KEY:
            try:
                from google import genai

                self.client = genai.Client(api_key=GEMINI_API_KEY)
            except Exception as exc:
                logger.warning("Failed to initialize Gemini client: %s", exc)

    def _generate_text(self, prompt: str) -> str:
        if not self.client or self._quota_exhausted:
            return ""
        try:
            resp = self.client.models.generate_content(model=GEMINI_MODEL, contents=prompt)
            return getattr(resp, "text", "") or ""
        except Exception as exc:
            msg = str(exc)
            if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                logger.warning("Gemini daily quota exhausted — switching remaining calls to rule-based fallback.")
                self._quota_exhausted = True
            else:
                logger.warning("Gemini generate_content failed: %s", msg[:300])
            return ""

    def classify_creator(self, creator: CreatorRecord, allowed_niche_subset: List[str]) -> None:
        prof = creator.profiles.get(creator.primary_platform)
        bio = prof.bio if prof else ""
        captions = "\n".join(f"- {p.title}: {p.caption[:180]}" for p in creator.recent_posts[:5])

        if not self.client:
            creator.niche = allowed_niche_subset[0] if allowed_niche_subset else ALLOWED_NICHES[0]
            return

        prompt = load_prompt("classify_creator.txt").format(
            allowed_niches=", ".join(allowed_niche_subset or ALLOWED_NICHES),
            genre_group=creator.genre_group,
            channel_name=creator.channel_name,
            primary_platform=creator.primary_platform,
            bio=bio[:1500],
            recent_captions=captions[:2000],
        )
        data = _extract_json(self._generate_text(prompt))
        if isinstance(data, dict):
            niche = str(data.get("niche", "")).strip()
            if niche in (allowed_niche_subset or ALLOWED_NICHES):
                creator.niche = niche
            elif allowed_niche_subset:
                creator.niche = allowed_niche_subset[0]
            full_name = str(data.get("full_name", "")).strip()
            if full_name and full_name.lower() != "not found" and creator.full_name == "Not found":
                creator.full_name = full_name
            gender = str(data.get("gender", "")).strip()
            if gender in {"Male", "Female", "Other", "Not found"}:
                creator.gender = gender
            city = str(data.get("city", "")).strip()
            if city and city.lower() != "not found":
                creator.city = city
            state = str(data.get("state", "")).strip()
            if state and state.lower() != "not found":
                creator.state = state
                region = STATE_TO_REGION.get(state.lower())
                if region:
                    creator.region = region
            if creator.region == "Not found":
                reg = str(data.get("region", "")).strip()
                if reg in {"North", "South", "East", "West", "Central"}:
                    creator.region = reg
            score = data.get("relevance_score")
            if isinstance(score, (int, float)):
                creator.priority = "Priority 1" if score >= 8 else ("Priority 2" if score >= 5 else "Not Relevant ")

    def verify_language(self, creator: CreatorRecord, fallback_target_lang: str) -> None:
        evidence_lines = []
        for p in creator.recent_posts[:5]:
            if p.transcript:
                evidence_lines.append(f"[{p.platform} transcript] {p.transcript[:500]}")
            elif p.audio_language:
                evidence_lines.append(f"[{p.platform} audio_lang tag] {p.audio_language}")

        if not evidence_lines:
            creator.language = "Not found"
            creator.language_source = "no_transcript_or_audio_available"
            creator.language_confidence = "low"
            return

        if not self.client:
            joined = " ".join(evidence_lines).lower()
            if any(tag in joined for tag in ["gu", "gujarati"]):
                creator.language = "Gujarati"
            elif any(tag in joined for tag in ["mr", "marathi"]):
                creator.language = "Marathi"
            elif any(tag in joined for tag in ["hi", "hindi"]):
                creator.language = "Hindi"
            else:
                creator.language = fallback_target_lang
            creator.language_source = "audio_tag_rule_based"
            creator.language_confidence = "medium"
            return

        prompt = load_prompt("verify_language.txt").format(evidence="\n".join(evidence_lines)[:3500])
        data = _extract_json(self._generate_text(prompt))
        if isinstance(data, dict) and data.get("language"):
            creator.language = str(data["language"]).strip()
            creator.language_source = "transcript_or_audio_gemini"
            creator.language_confidence = str(data.get("confidence", "medium")).strip()
        else:
            # Rule-based fallback using actual audio_language tags / transcripts when Gemini is unavailable
            joined = " ".join(evidence_lines).lower()
            if any(re.search(p, joined) for p in [r"\bgu\b", r"\bgu-in\b", r"gujarati"]):
                creator.language = "Gujarati"
                creator.language_source = "audio_language_tag"
                creator.language_confidence = "medium"
            elif any(re.search(p, joined) for p in [r"\bmr\b", r"\bmr-in\b", r"marathi"]):
                creator.language = "Marathi"
                creator.language_source = "audio_language_tag"
                creator.language_confidence = "medium"
            elif any(re.search(p, joined) for p in [r"\bhi\b", r"\bhi-in\b", r"hindi"]):
                creator.language = "Hindi"
                creator.language_source = "audio_language_tag"
                creator.language_confidence = "medium"
            elif any(re.search(p, joined) for p in [r"\ben\b", r"\ben-in\b", r"english"]):
                creator.language = "English"
                creator.language_source = "audio_language_tag"
                creator.language_confidence = "medium"
            else:
                creator.language = "Not found"
                creator.language_source = "no_matching_audio_tag"
                creator.language_confidence = "low"

    def detect_competitors(self, creator: CreatorRecord, include_spoken: bool = False) -> None:
        rule_hits = detect_competitors_rule_based(creator.recent_posts, include_spoken=include_spoken)
        existing_keys = {(m.brand, m.video_url, m.source_type) for m in rule_hits}
        creator.competitor_mentions = rule_hits

        if not self.client:
            return

        post_blocks = []
        for p in creator.recent_posts[:10]:
            if p.is_within_90_days or include_spoken:
                body = (p.caption or "")[:400]
                post_blocks.append(f"URL: {p.url} | Date: {p.published_at} | Type: caption/tag | Text: {p.title} {body}")
                if include_spoken and p.transcript:
                    post_blocks.append(f"URL: {p.url} | Date: {p.published_at} | Type: spoken_audio | Text: {p.transcript[:600]}")

        if not post_blocks:
            return

        prompt = load_prompt("detect_competitors.txt").format(
            competitors=", ".join(COMPETITOR_BRANDS.keys()),
            posts_text="\n".join(post_blocks)[:5000],
        )
        data = _extract_json(self._generate_text(prompt))
        if isinstance(data, list):
            for item in data:
                if not isinstance(item, dict):
                    continue
                brand = str(item.get("brand", "")).strip()
                url = str(item.get("video_url", "")).strip()
                src_type = str(item.get("source_type", "caption/tag")).strip()
                if brand and url and (brand, url, src_type) not in existing_keys:
                    existing_keys.add((brand, url, src_type))
                    creator.competitor_mentions.append(
                        CompetitorMention(
                            brand=brand,
                            source_type=src_type,
                            video_url=url,
                            published_at=item.get("published_at"),
                            evidence_snippet=str(item.get("evidence_snippet", ""))[:100],
                        )
                    )

    def select_best_30(self, creators: List[CreatorRecord], count: int = 30) -> None:
        if not creators:
            return
        eligible = sorted(
            creators,
            key=lambda c: (
                0 if c.follower_quality_flag == "OK" else 1,
                0 if c.language_confidence == "high" else (1 if c.language_confidence == "medium" else 2),
                -(c.avg_views_last_10 or 0),
            ),
        )
        if not self.client:
            for c in eligible[:count]:
                c.is_best_30 = True
                c.best_30_reason = (
                    f"Strong {c.niche} fit in {c.language} with {c.avg_views_last_10 or 'N/A'} avg views "
                    f"and {c.follower_quality_flag} follower quality."
                )
            return

        payload = [
            {
                "creator_id": c.creator_id,
                "name": c.channel_name,
                "niche": c.niche,
                "language": c.language,
                "platform": c.primary_platform,
                "followers": c.primary_followers,
                "avg_views": c.avg_views_last_10,
                "quality": c.follower_quality_flag,
                "competitors_found": len(c.competitor_mentions),
            }
            for c in eligible[: min(len(eligible), 150)]
        ]
        prompt = load_prompt("select_best30.txt").format(
            count=count,
            candidates_json=json.dumps(payload, ensure_ascii=False)[:14000],
        )
        data = _extract_json(self._generate_text(prompt))
        by_id = {c.creator_id: c for c in creators}
        picked = 0
        if isinstance(data, list):
            for row in data:
                if not isinstance(row, dict):
                    continue
                cid = str(row.get("creator_id", "")).strip()
                reason = str(row.get("reason", "")).strip()
                if cid in by_id and not by_id[cid].is_best_30 and picked < count:
                    by_id[cid].is_best_30 = True
                    by_id[cid].best_30_reason = reason or "Top regional fit for Dermatouch."
                    picked += 1
        if picked < count:
            for c in eligible:
                if not c.is_best_30 and picked < count:
                    c.is_best_30 = True
                    c.best_30_reason = f"High-relevance {c.niche} creator in {c.language}."
                    picked += 1
