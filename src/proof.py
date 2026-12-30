from __future__ import annotations

from typing import List

from .models import CreatorRecord, ProofRecord


class ProofLedger:
    """Collects verifiable evidence rows for the required 'Proof' tab."""

    def __init__(self) -> None:
        self.records: List[ProofRecord] = []

    def add(
        self,
        creator: str,
        field: str,
        value: object,
        source_link: str,
        date_checked: str,
    ) -> None:
        val_str = str(value).strip() if value is not None else ""
        if not val_str:
            return
        self.records.append(
            ProofRecord(
                creator=creator,
                field=field,
                value=val_str,
                source_link=source_link or "Not found",
                date_checked=date_checked,
            )
        )

    def record_creator(self, c: CreatorRecord) -> None:
        label = c.channel_name if c.channel_name != "Not found" else c.full_name
        d = c.date_checked
        src = c.primary_url or "Not found"

        self.add(label, "Full Name", c.full_name, src, d)
        self.add(label, "Channel Name", c.channel_name, src, d)
        self.add(label, "Influencer Niche", c.niche, src, d)
        self.add(label, "Gender", c.gender, src, d)
        self.add(label, "Primary Platform", c.primary_platform, src, d)
        self.add(label, "Influencer Tiers", f"{c.tier} ({c.primary_followers or 'Not found'} followers)", src, d)
        self.add(label, "Avg Views (Last 10)", c.avg_views_last_10 if c.avg_views_last_10 is not None else "Not found", src, d)
        self.add(label, "Follower Quality", f"{c.follower_quality_flag}: {c.follower_quality_reason}", src, d)
        self.add(label, "Location", f"{c.city}, {c.state}, {c.country} ({c.region})", src, d)

        lang_src = src
        for post in c.recent_posts:
            if post.audio_language or post.transcript:
                lang_src = post.url
                break
        self.add(
            label,
            "Regional/Primary Language",
            f"{c.language} [method={c.language_source}, confidence={c.language_confidence}]",
            lang_src,
            d,
        )

        self.add(label, "Email Id", c.email, src, d)
        self.add(label, "Contact No.", c.phone, src, d)

        for plat in ["Instagram", "YouTube", "Facebook", "LinkedIn", "Snapchat"]:
            prof = c.profiles.get(plat)
            if prof and prof.url:
                follower_info = f" | followers={prof.followers}" if prof.followers is not None else ""
                same_info = f" | same_person={prof.same_person_proof}" if prof.same_person_proof else ""
                self.add(label, f"Profile - {plat}", f"{prof.url}{follower_info}{same_info}", prof.source_link or prof.url, d)
            else:
                self.add(label, f"Profile - {plat}", "Not found", src, d)

        if c.competitor_mentions:
            for m in c.competitor_mentions:
                self.add(
                    label,
                    f"Competitor - {m.brand} ({m.source_type})",
                    f"{m.evidence_snippet or m.brand} ({m.published_at or 'date unknown'})",
                    m.video_url,
                    d,
                )
        else:
            self.add(label, "Competitor Brands (Last 90 days)", "None found", src, d)

        if c.is_best_30:
            self.add(label, "Best 30 Pick", c.best_30_reason, src, d)
