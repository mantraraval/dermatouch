# Dermatouch Creator Discovery & Verification System

A reusable, brief-driven Python pipeline that discovers real **nano (1K–10K)** and **micro (10K–100K)** Indian creators across **Instagram and YouTube**, cross-checks their profiles across **Facebook, LinkedIn, and Snapchat**, verifies every detail live, audits competitor skincare promotions, and outputs the exact **Dermatouch onboarding sheet** plus a verifiable **`Proof` tab**.

> **Zero fabrication guarantee:** Missing emails, phone numbers, genders, or locations are written as `"Not found"`. Unhappened outreach columns (`DM`, contact dates, responses, status, commercials, deliverables, Sir's Comments) are left **blank**.

---

## 1. What the project does, step by step

1. **Reads a YAML brief** (`brief.yaml` or any new brief passed with `--brief`) defining target languages, follower tier ranges, genres, niche dropdown options, location, and output file path.
2. **Discovers candidates on both Instagram and YouTube:**
   - **Instagram:** Searches public profiles via Google CSE (optional) or DuckDuckGo (`site:instagram.com`).
   - **YouTube:** Searches Indian channels via YouTube Data API v3 (`regionCode="IN"`).
3. **Verifies profiles & recent posts live:**
   - **Instagram collector** (`src/instagram_collector.py`): Uses Apify `instagram-profile-scraper` when `APIFY_API_TOKEN` is set (most reliable for 150 creators), and falls back automatically to free public `instaloader` + public `og:meta` HTML parsing.
   - **YouTube collector** (`src/youtube_collector.py`): Pulls channel stats, bio links, and last 10 videos/shorts via YouTube Data API v3, plus spoken transcripts via `youtube-transcript-api`.
4. **Computes engagement & flags suspicious followers** (`src/analyzers.py`):
   - Calculates average views, likes, and comments across the last 10 posts/reels.
   - Flags `SUSPECT` accounts with reasons (e.g., views/followers < 3%, likes/views < 0.5%, following > 2× followers).
5. **Checks cross-platform identity ("same person" proof)** (`src/cross_platform.py`):
   - Extracts Instagram, YouTube, Facebook, LinkedIn, and Snapchat links published directly in the creator's own bio, or exact-handle matches from public search.
6. **Verifies language, niche, gender, and location** using Gemini (`gemini-2.5-flash`) with transparent prompts in `prompts/`. Language is verified from transcripts/audio tags (and optional audio clips via `--audio` + `yt-dlp`).
7. **Audits competitor skincare promotions (last 90 days):**
   - Deterministic regex + Gemini verification against 25 relevant Indian/clinical skincare brands (`src/config.py`), logging the exact video/reel URL and snippet.
8. **Deduplicates strictly** (`src/dedup.py`) across canonical profile URLs, cross-platform links, published emails, and phone numbers.
9. **Selects Best 30 creators** with a 1-line Dermatouch fit reason in `Remarks` and checks **spoken audio/transcript mentions** across their last 10 videos.
10. **Writes the exact Excel workbook** (`src/excel_writer.py`):
    - Loads `Onboarding Format (1) 1.xlsx` directly (keeping a clean backup at `output/Onboarding_Template_Backup.xlsx`), preserving all headers (`A1:AI2`), merged cells (`I1:M1`, `AD1:AG1`), yellow fills (`G1`, `H1`, `AA1`), and native dropdown validations.
    - Adds the **`Proof`** tab with the 5 required columns (`creator`, `field`, `value`, `source link`, `date checked`).
    - **Auto-checkpoint & resume:** Saves `output/brief_checkpoint.json` and updates the Excel workbook after every completed category, so runs can be paused/resumed with zero lost work.

---

## Current Submission Results (Dermatouch Brief)

- **File:** `Onboarding Format (1) 1.xlsx` (`Sheet1` + `Proof` tab)
- **Total unique verified creators:** **119** *(deduplicated from 129; 0 invented rows)*
- **`Proof` tab rows:** **2,188**
- **Primary platforms:** **79 YouTube**, **40 Instagram** *(47 IG, 88 YT, 14 FB, 3 LinkedIn total links)*
- **Tier mix:** **60 Micro (10K–100K)**, **59 Nano (1K–10K)**
- **Genre / niche mix:** `Entertainment` (24), `Beauty` (23), `pharmacist` (21), `Salon/Parlour` (21), `Dermat` (19), `Vlogs` (11)
- **Language (verified from `audio_language` tags/transcripts):** `Hindi` (25), `Gujarati` (20), `English` (16), `Marathi` (12), `Not found` (46 — mostly Instagram Reels without audio transcription)
- **Contacts (public / business Email & Call buttons only):** **16 emails**, **18 phone numbers**
- **Best 30:** **30** marked `[BEST 30]` in `Remarks` | **Fake-follower audit:** **18 `SUSPECT`** flagged
- **Why 119 instead of 150?** Per the assignment rule (*"A gap costs you far less than a made-up row"*), public nano/micro availability in regional `Vlogs` (11/25), `Dermat` (19/25), `pharmacist` (21/25), and `Salon/Parlour` (21/25) yielded 119 unique live-verified creators rather than forcing unverified rows.

---

## 2. Tools, accounts, and API keys

Copy `.env.example` to `.env` and fill in the keys you use (**never commit `.env`**):

| Key Name | Required? | Purpose & Free Tier |
|---|---|---|
| `GEMINI_API_KEY` | Recommended | AI verification (language, niche, competitor promos, Best 30). Generous free tier on Google AI Studio. |
| `GEMINI_MODEL` | Optional | Defaults to `gemini-2.5-flash`. |
| `YOUTUBE_API_KEY` | Recommended | YouTube Data API v3 discovery & live channel/video metrics (free 10,000 units/day). |
| `APIFY_API_TOKEN` | Optional | Reliable public Instagram profile & last-10 Reels/post scraping (`apify/instagram-profile-scraper`). Without it, the tool falls back to free `instaloader` + public meta tags. |
| `GOOGLE_CSE_API_KEY` / `GOOGLE_CSE_CX` | Optional | Google Custom Search (free 100 queries/day) for extra IG/cross-platform discovery. Without it, free DuckDuckGo search (`ddgs`) is used. |
| `USE_AUDIO_DOWNLOAD` | Optional | Set `true` (or pass `--audio`) to download short audio snippets via `yt-dlp` for spoken verification on Instagram Reels & YouTube videos. |

---

## 3. How to install and run on a new brief

```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment variables
Copy-Item .env.example .env
# Edit .env with your keys

# 4. Dry run check (no API calls)
python run.py --brief briefs/sample_test_brief.yaml --dry-run

# 5. Run the 10-creator reviewer test brief
python run.py --brief briefs/sample_test_brief.yaml --limit 10

# 6. Run the full 150-creator Dermatouch brief
python run.py --brief brief.yaml

# Optional: include yt-dlp audio snippet transcription for spoken language & Best 30 brand mentions
python run.py --brief briefs/sample_test_brief.yaml --limit 10 --audio
```

To run on a completely **new brief**, copy `briefs/sample_test_brief.yaml`, edit `languages`, `tiers`, `genres`, `location`, and `output_file`, and run `python run.py --brief path/to/new_brief.yaml`.

---

## 4. Which AI model was chosen, and why

- **Model:** `gemini-3.5-flash-lite` (via the official `google-genai` SDK).
- **Why:**
  1. Strong multilingual support across **Hindi, Gujarati, Marathi, and Hinglish/English**.
  2. **Native multimodal audio input** — can directly transcribe short `.mp3`/`.m4a` clips from Instagram Reels and YouTube Shorts to verify spoken language and catch spoken competitor brand mentions without needing a separate Whisper GPU server.
  3. Very low cost per token and fast structured JSON output.

---

## 5. Cost per creator (with working)

| Component | Usage per creator | Unit cost | Cost / creator |
|---|---|---|---|
| **YouTube Data API v3** | ~1 search (100u) + 1 channel (1u) + 1 playlist (1u) + 1 videos (1u) | Free (10,000 units/day) | **\$0.000** |
| **Gemini 2.5 Flash (text)** | ~3 calls × (~1,200 input + ~250 output tokens) | Free tier / ~\$0.30/1M in, ~\$2.50/1M out | **~\$0.0029** |
| **Gemini 2.5 Flash (audio, Best 30 only)** | ~3 clips × 45s (~4,300 audio tokens amortized across 150 creators) | ~\$1.00/1M audio tokens | **~\$0.0009** |
| **DuckDuckGo / Instaloader / yt-dlp** | Public lookups | Free | **\$0.000** |
| **Apify IG Scraper (optional)** | 1 profile + 10 posts (~$2.30 / 1,000 profiles on paid plan; free $5/mo credit covers ~2,000 profiles) | \$0.000 within free credit (~\$0.0023 after) | **\$0.000 – \$0.0023** |

- **Total estimated cost (free tiers + Apify credit):** **~\$0.00 per creator**
- **Total paid-rate upper bound (all 150 creators):** **~\$0.006 per creator (~$0.90 total for 150 creators)**

---

## 6. Competitor brand list rationale

Defined in `src/config.py` (`COMPETITOR_BRANDS`). Selected 25 brands competing directly with Dermatouch for Indian active-ingredient, dermatologist-backed, and daily clinical skincare spend:
- Direct Indian D2C active-ingredient rivals: *The Derma Co, Minimalist, Dot & Key, Dr. Sheth's, Foxtale, Aqualogica, Deconstruct, Plum, Pilgrim, Hyphen, Conscious Chemist, Suganda, Re'equil*
- Pharmacy / derm-prescribed competitors: *Fixderma, Cetaphil, Simple, Brinton / UV Doux, La Shield, Cipla / Saslic / Excela*
- High-volume mass skincare competitors frequently promoted by regional creators: *Mamaearth, Lakme, Nivea, Garnier, L'Oreal, Neutrogena*

---

## 7. Where it fails & what I would fix next

1. **Instagram rate-limiting without Apify:** Anonymous `instaloader` and public HTML fetches are frequently throttled or shown a login wall by Instagram. *Fix:* Use Apify free monthly credit (`APIFY_API_TOKEN`) for Instagram runs, or add a cached retry queue with exponential backoff.
2. **Instagram Reels audio & view counts:** Without Apify or `ffmpeg` + `yt-dlp` audio extraction, some Reels lack public transcripts. *Fix:* Pre-install `ffmpeg` and cache downloaded audio transcripts locally in `.cache/` so re-runs never re-download.
3. **Niche scarcity (Pharmacists/Chemist & Gujarati/Marathi Doctors):** Very few nano/micro pharmacists explicitly publish English keywords or business emails. *Fix:* Add Devanagari/Gujarati native-script search keywords (e.g., `त्वचा डॉक्टर`, `फार्मासिस्ट`, `स्किन केयर`) to `brief.yaml`.
4. **Cross-platform false negatives:** Creators using different handles on LinkedIn/Snapchat won't match automatically. *Fix:* Add link-in-bio aggregator crawling (Linktree, Beacons, Taplink) to extract all linked socials reliably.
