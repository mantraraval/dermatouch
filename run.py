from __future__ import annotations

import argparse
import json
import logging
import math
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import yaml
from rich.console import Console
from rich.table import Table

from src.analyzers import GeminiAnalyzer, compute_metrics_and_quality
from src.audio_verify import fetch_reel_transcript_if_enabled
from src.config import (
    APIFY_API_TOKEN,
    BASE_DIR,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GOOGLE_CSE_API_KEY,
    STATE_TO_REGION,
    TODAY_STR,
    YOUTUBE_API_KEY,
)
from src.cross_platform import enrich_cross_platform
from src.dedup import deduplicate_creators
from src.discovery import CreatorDiscovery, WebSearcher
from src.excel_writer import write_onboarding_workbook
from src.instagram_collector import InstagramCollector, extract_contacts
from src.models import CreatorRecord
from src.proof import ProofLedger
from src.youtube_collector import YouTubeCollector

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("dermatouch")
console = Console()


def classify_tier(followers: Optional[int], tiers_cfg: Dict[str, Dict[str, int]]) -> Optional[str]:
    if followers is None:
        return None
    for tier_name, bounds in tiers_cfg.items():
        if bounds["min_followers"] <= followers <= bounds["max_followers"]:
            return tier_name
    return None


def print_status_banner(brief: dict) -> None:
    table = Table(title="Dermatouch Creator Discovery System — Config Check")
    table.add_column("Component", style="cyan")
    table.add_column("Status", style="green")
    table.add_row("Brief", brief.get("name", "unnamed"))
    table.add_row("Gemini AI", f"Configured ({GEMINI_MODEL})" if GEMINI_API_KEY else "Missing (rule-based fallback)")
    table.add_row("YouTube Data API v3", "Configured" if YOUTUBE_API_KEY else "Missing (YouTube discovery skipped)")
    table.add_row("Instagram Apify Scraper", "Configured" if APIFY_API_TOKEN else "Not set (using free Instaloader + meta fallback)")
    table.add_row("Google CSE Search", "Configured" if GOOGLE_CSE_API_KEY else "Not set (using free DuckDuckGo search)")
    console.print(table)


def run_pipeline(brief_path: Path, limit_override: Optional[int] = None, enable_audio: bool = False, dry_run: bool = False) -> None:
    brief = yaml.safe_load(brief_path.read_text(encoding="utf-8"))
    print_status_banner(brief)

    tiers_cfg = brief.get("tiers", {"Nano": {"min_followers": 1000, "max_followers": 10000}, "Micro": {"min_followers": 10000, "max_followers": 100000}})
    lookback_days = int(brief.get("competitor_lookback_days", 90))
    recent_posts_n = int(brief.get("recent_posts_to_check", 10))
    best_pick_count = int(brief.get("best_pick_count", 30))
    output_path = BASE_DIR / brief.get("output_file", "output/dermatouch_creators.xlsx")

    languages = brief.get("languages", [])
    genres = brief.get("genres", [])
    total_target = sum(int(g["target"]) for g in genres)
    if limit_override:
        total_target = min(total_target, limit_override)

    if dry_run:
        console.print(f"[bold yellow]DRY RUN[/bold yellow] — Would collect up to {total_target} creators across {len(languages)} languages and {len(genres)} genres.")
        console.print(f"Output workbook path: [bold]{output_path}[/bold]")
        return

    ig_collector = InstagramCollector(max_posts=recent_posts_n, lookback_days=lookback_days)
    yt_collector = YouTubeCollector(max_posts=recent_posts_n, lookback_days=lookback_days)
    web_searcher = WebSearcher()
    discovery = CreatorDiscovery(yt_collector, web_searcher)
    analyzer = GeminiAnalyzer()
    proof = ProofLedger()

    loc_cfg = brief.get("location", {}) or {}
    loc_country = str(loc_cfg.get("country", "India")).strip()
    loc_state = str(loc_cfg.get("state", "")).strip()
    loc_city = str(loc_cfg.get("city", "")).strip()
    loc_region = str(loc_cfg.get("region_filter", "")).strip()
    location_query_terms = " ".join(x for x in [loc_city, loc_state, loc_region, loc_country] if x).strip()

    collected: List[CreatorRecord] = []
    checkpoint_path = BASE_DIR / "output" / f"{brief_path.stem}_checkpoint.json"
    completed_cells: Set[str] = set()
    if checkpoint_path.exists():
        try:
            cp = json.loads(checkpoint_path.read_text(encoding="utf-8"))
            collected = [CreatorRecord.model_validate(r) for r in cp.get("creators", [])]
            completed_cells = set(cp.get("completed_cells", []))
            console.print(f"[bold green]Resumed checkpoint:[/bold green] {len(collected)} creators from {len(completed_cells)} completed cells.")
        except Exception as exc:
            logger.warning("Could not load checkpoint %s: %s", checkpoint_path, exc)

    def save_checkpoint_and_workbook() -> None:
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        cp_payload = {
            "completed_cells": sorted(completed_cells),
            "creators": [c.model_dump() for c in collected],
        }
        checkpoint_path.write_text(json.dumps(cp_payload, ensure_ascii=False), encoding="utf-8")
        # Save incremental Excel snapshot too so progress is always visible
        tmp_proof = ProofLedger()
        for r in deduplicate_creators(collected):
            tmp_proof.record_creator(r)
        write_onboarding_workbook(output_path, deduplicate_creators(collected), tmp_proof.records)

    # Exact per-language and per-genre quota tracking (prevents overshooting early cells)
    genre_remaining: Dict[str, int] = {g["group"]: int(g["target"]) for g in genres}
    lang_remaining: Dict[str, int] = {l["name"]: int(l["target"]) for l in languages}
    for r in collected:
        if r.genre_group in genre_remaining:
            genre_remaining[r.genre_group] = max(0, genre_remaining[r.genre_group] - 1)
        if r.language in lang_remaining:
            lang_remaining[r.language] = max(0, lang_remaining[r.language] - 1)
    if limit_override and limit_override < sum(genre_remaining.values()):
        ratio = limit_override / max(1, sum(genre_remaining.values()))
        genre_remaining = {k: max(1, round(v * ratio)) for k, v in genre_remaining.items()}
        lang_remaining = {k: max(1, round(v * ratio)) for k, v in lang_remaining.items()}

    for l_idx, lang_cfg in enumerate(languages):
        lang_name = lang_cfg["name"]
        search_terms = lang_cfg.get("search_terms", [lang_name.lower()])
        remaining_langs_count = len(languages) - l_idx

        for g_idx, genre_cfg in enumerate(genres):
            if len(collected) >= total_target:
                break
            genre_group = genre_cfg["group"]
            cell_key = f"{lang_name}|{genre_group}"
            if cell_key in completed_cells:
                console.print(f"[dim]Skipping already-checkpointed cell: {cell_key}[/dim]")
                continue
            if lang_remaining[lang_name] <= 0 or genre_remaining[genre_group] <= 0:
                continue
            niche_options = genre_cfg["niche_options"]
            keywords = genre_cfg["keywords"]
            # Evenly split this language's remaining quota across remaining genres that still need creators
            genres_left_with_need = max(
                1,
                sum(1 for gg in genres[g_idx:] if genre_remaining[gg["group"]] > 0),
            )
            fair_share = math.ceil(lang_remaining[lang_name] / genres_left_with_need)
            # Also ensure we don't starve later languages for this genre
            genre_share = math.ceil(genre_remaining[genre_group] / max(1, remaining_langs_count))
            cell_target = min(
                fair_share,
                genre_share,
                lang_remaining[lang_name],
                genre_remaining[genre_group],
                total_target - len(collected),
            )
            if cell_target <= 0:
                continue
            console.print(f"\n[bold]Searching:[/bold] {lang_name} | {genre_group} (target: {cell_target})")

            cell_records: List[CreatorRecord] = []

            # 1) Instagram discovery & live verification
            ig_handles = discovery.discover_instagram_handles(
                lang_name, keywords, search_terms, location_terms=location_query_terms, limit=cell_target * 3
            )
            console.print(f"  Found {len(ig_handles)} Instagram candidates")
            for username in ig_handles:
                if len(cell_records) >= cell_target:
                    break
                prof, posts = ig_collector.fetch_profile_and_posts(username)
                if not prof or not prof.verified_live:
                    continue
                tier = classify_tier(prof.followers, tiers_cfg)
                if not tier:
                    continue
                bio_email, bio_phone = extract_contacts(prof.bio)
                email = prof.business_email or bio_email
                phone = prof.business_phone or bio_phone
                record = CreatorRecord(
                    creator_id=f"ig:{username}",
                    date_checked=TODAY_STR,
                    full_name=prof.display_name or "Not found",
                    channel_name=prof.handle or f"@{username}",
                    genre_group=genre_group,
                    niche=niche_options[0],
                    tier=tier,
                    primary_platform="Instagram",
                    primary_followers=prof.followers,
                    primary_url=prof.url,
                    profiles={"Instagram": prof},
                    email=email,
                    phone=phone,
                    country=brief.get("location", {}).get("country", "India"),
                    language="Not found",
                    recent_posts=posts,
                )
                if enable_audio:
                    for p_idx, p in enumerate(record.recent_posts[:3]):
                        if not p.transcript:
                            p.transcript = fetch_reel_transcript_if_enabled(p.url, f"ig_{username}_{p_idx}", force=True)
                cell_records.append(record)

            # 2) YouTube discovery & live verification (fills remaining slots in this cell)
            if len(cell_records) < cell_target and yt_collector.service:
                yt_ids = discovery.discover_youtube_channels(
                    lang_name,
                    keywords,
                    search_terms,
                    location_terms=" ".join(x for x in [loc_city, loc_state] if x),
                    limit=(cell_target - len(cell_records)) * 4,
                )
                console.print(f"  Found {len(yt_ids)} YouTube candidates")
                for cid in yt_ids:
                    if len(cell_records) >= cell_target:
                        break
                    prof, posts = yt_collector.fetch_channel_and_posts(cid)
                    if not prof or not prof.verified_live:
                        continue
                    tier = classify_tier(prof.followers, tiers_cfg)
                    if not tier:
                        continue
                    # Fetch transcripts for recent videos so language is verified from speech
                    for p in posts[:5]:
                        if not p.transcript:
                            p.transcript = yt_collector.fetch_transcript(p.url)
                    email, phone = extract_contacts(prof.bio)
                    record = CreatorRecord(
                        creator_id=f"yt:{cid}",
                        date_checked=TODAY_STR,
                        full_name=prof.display_name or "Not found",
                        channel_name=prof.display_name or prof.handle,
                        genre_group=genre_group,
                        niche=niche_options[0],
                        tier=tier,
                        primary_platform="YouTube",
                        primary_followers=prof.followers,
                        primary_url=prof.url,
                        profiles={"YouTube": prof},
                        email=email,
                        phone=phone,
                        country=brief.get("location", {}).get("country", "India"),
                        language="Not found",
                        recent_posts=posts,
                    )
                    cell_records.append(record)

            # Enrich, verify & analyze each accepted creator
            filtered_cell: List[CreatorRecord] = []
            for rec in cell_records:
                compute_metrics_and_quality(rec)
                enrich_cross_platform(rec, web_searcher)
                analyzer.classify_creator(rec, niche_options)
                analyzer.verify_language(rec, lang_name)
                analyzer.detect_competitors(rec, include_spoken=False)
                if rec.state != "Not found" and rec.region == "Not found":
                    rec.region = STATE_TO_REGION.get(rec.state.lower(), "Not found")
                # Enforce optional location filters from brief (keep "Not found" if undisclosed)
                if loc_state and rec.state != "Not found" and rec.state.lower() != loc_state.lower():
                    console.print(f"  [yellow]Skipped (state mismatch):[/yellow] {rec.channel_name} ({rec.state} != {loc_state})")
                    continue
                if loc_city and rec.city != "Not found" and rec.city.lower() != loc_city.lower():
                    console.print(f"  [yellow]Skipped (city mismatch):[/yellow] {rec.channel_name} ({rec.city} != {loc_city})")
                    continue
                if loc_region and rec.region != "Not found" and rec.region.lower() != loc_region.lower():
                    console.print(f"  [yellow]Skipped (region mismatch):[/yellow] {rec.channel_name} ({rec.region} != {loc_region})")
                    continue
                filtered_cell.append(rec)

            collected.extend(filtered_cell)
            lang_remaining[lang_name] = max(0, lang_remaining[lang_name] - len(filtered_cell))
            genre_remaining[genre_group] = max(0, genre_remaining[genre_group] - len(filtered_cell))
            completed_cells.add(cell_key)
            save_checkpoint_and_workbook()
            console.print(f"  [green]Checkpoint saved:[/green] {len(collected)} total creators -> {output_path.name}")

    # Strict cross-platform deduplication
    before_dedup = len(collected)
    collected = deduplicate_creators(collected)
    console.print(f"\n[bold]Deduplication:[/bold] {before_dedup} -> {len(collected)} unique creators")

    # Select Best 30 and check spoken mentions across their last 10 videos
    pick_n = min(best_pick_count, len(collected))
    analyzer.select_best_30(collected, count=pick_n)
    for rec in collected:
        if rec.is_best_30:
            for p_idx, p in enumerate(rec.recent_posts[:10]):
                if not p.transcript:
                    if p.platform == "YouTube":
                        p.transcript = yt_collector.fetch_transcript(p.url)
                    elif enable_audio:
                        p.transcript = fetch_reel_transcript_if_enabled(p.url, f"{rec.creator_id.replace(':', '_')}_{p_idx}", force=True)
            analyzer.detect_competitors(rec, include_spoken=True)

    # Build Proof tab ledger
    for rec in collected:
        proof.record_creator(rec)

    saved = write_onboarding_workbook(output_path, collected, proof.records)
    console.print(f"\n[bold green]Done![/bold green] Wrote {len(collected)} creators and {len(proof.records)} proof rows to: {saved}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Dermatouch Creator Discovery & Verification Pipeline")
    parser.add_argument("--brief", type=str, default="brief.yaml", help="Path to YAML brief file")
    parser.add_argument("--limit", type=int, default=None, help="Optional cap on total creators collected")
    parser.add_argument("--audio", action="store_true", help="Download short audio snippets via yt-dlp for spoken verification")
    parser.add_argument("--dry-run", action="store_true", help="Validate brief & keys without calling external APIs")
    args = parser.parse_args()

    brief_path = Path(args.brief)
    if not brief_path.is_absolute():
        brief_path = BASE_DIR / brief_path
    if not brief_path.exists():
        raise FileNotFoundError(f"Brief file not found: {brief_path}")

    run_pipeline(brief_path, limit_override=args.limit, enable_audio=args.audio, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
