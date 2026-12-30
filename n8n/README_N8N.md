# n8n Workflow Export — Dermatouch Creator Pipeline

Import [dermatouch_creator_pipeline.json](./dermatouch_creator_pipeline.json) into your local (free) or cloud **n8n** instance.

## 1. Run n8n free locally
```powershell
npx n8n
```
Open `http://localhost:5678` → **Workflows** → **Import from File** → select `n8n/dermatouch_creator_pipeline.json`.

## 2. Environment variables needed (no real keys stored in JSON)
Set these in your environment before launching `npx n8n` (or in your n8n Docker/Settings environment):
- `YOUTUBE_API_KEY` — YouTube Data API v3 key (free 10k units/day)
- `GEMINI_API_KEY` — Gemini API key
- `GEMINI_MODEL` — optional (defaults to `gemini-3.5-flash-lite`)
- `APIFY_API_TOKEN` — Apify token (free \$5/month credit)
- `GOOGLE_CSE_API_KEY` & `GOOGLE_CSE_CX` — optional Google Custom Search (free 100 queries/day) for Instagram discovery

## 3. What the flow does
1. **Brief Form Trigger:** Interactive form asking for Language, Genre, Keywords, Location, Follower Range, and Max Results.
2. **Parallel Discovery:** YouTube Data API v3 Search + Google CSE (`site:instagram.com`).
3. **Live Enrichment:** YouTube Channel Details + Apify Instagram Profile Scraper (including Email/Call button business contacts & last 10 posts).
4. **Normalize, Filter & Dedup:** Follower tier filtering, cross-platform URL extraction, avg views, `SUSPECT` follower quality flag, 90-day competitor scan, and URL deduplication.
5. **Gemini Verification:** Classifies exact niche dropdown, gender, city/state/region, priority, and 1-line Dermatouch fit reason.
6. **Export:** Outputs `Sheet1` (Dermatouch columns, blank outreach fields) and `Proof` (`creator`, `field`, `value`, `source link`, `date checked`).
