from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

PROMPTS_DIR = BASE_DIR / "prompts"
CACHE_DIR = BASE_DIR / ".cache"
TMP_AUDIO_DIR = BASE_DIR / "tmp_audio"
OUTPUT_DIR = BASE_DIR / "output"

CACHE_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "").strip()
APIFY_API_TOKEN = os.getenv("APIFY_API_TOKEN", "").strip()
APIFY_IG_ACTOR = os.getenv("APIFY_IG_ACTOR", "apify/instagram-profile-scraper").strip()
GOOGLE_CSE_API_KEY = os.getenv("GOOGLE_CSE_API_KEY", "").strip()
GOOGLE_CSE_CX = os.getenv("GOOGLE_CSE_CX", "").strip()
IG_USERNAME = os.getenv("IG_USERNAME", "").strip()
IG_SESSION_FILE = os.getenv("IG_SESSION_FILE", "").strip()
USE_AUDIO_DOWNLOAD = os.getenv("USE_AUDIO_DOWNLOAD", "false").lower() == "true"
MAX_VIDEO_SECONDS = int(os.getenv("MAX_VIDEO_SECONDS", "60"))
REQUEST_DELAY_SEC = float(os.getenv("REQUEST_DELAY_SEC", "1.5"))

TODAY_STR = datetime.now(timezone.utc).strftime("%Y-%m-%d")

# Exact niche dropdown options from Dermatouch onboarding sheet / assignment PDF
ALLOWED_NICHES: List[str] = [
    "Beauty",
    "Dermat",
    "Doctor",
    "Cosmetologist",
    "pharmacist",
    "Chemist",
    "Salon/Parlour",
    "Clinic",
    "Vlogs",
    "Entertainment",
    "Fact",
    "RJ",
    "Series",
]

GENRE_TO_NICHES: Dict[str, List[str]] = {
    "Beauty": ["Beauty"],
    "Doctors": ["Dermat", "Doctor", "Cosmetologist"],
    "Pharmacists": ["pharmacist", "Chemist"],
    "Salons and clinics": ["Salon/Parlour", "Clinic"],
    "Vlogs": ["Vlogs"],
    "Entertainment": ["Entertainment", "Fact", "RJ", "Series"],
}

# Indian D2C & clinical skincare competitors directly competing with Dermatouch
# Chosen because they target the same active-ingredient / dermatologist-backed /
# affordable Indian skincare audience (niacinamide, salicylic acid, sunscreen, pigmentation).
COMPETITOR_BRANDS: Dict[str, List[str]] = {
    "The Derma Co": ["the derma co", "derma co", "thedermaco", "#thedermaco", "@thedermacoindia"],
    "Minimalist": ["minimalist", "beminimalist", "#beminimalist", "@beminimalist__"],
    "Dot & Key": ["dot & key", "dot and key", "dotandkey", "#dotandkey", "@dotandkey.skincare"],
    "Dr. Sheth's": ["dr. sheth", "dr sheth", "drsheths", "#drsheths", "@drsheths"],
    "Foxtale": ["foxtale", "#foxtale", "@foxtaleskin"],
    "Aqualogica": ["aqualogica", "#aqualogica", "@aqualogica.in"],
    "Deconstruct": ["deconstruct", "thedeconstruct", "#deconstruct", "@thedeconstruct_"],
    "Plum": ["plum goodness", "plumgoodness", "#plumgoodness", "@plumgoodness"],
    "Pilgrim": ["pilgrim", "discoverpilgrim", "#discoverpilgrim", "@discover.pilgrim"],
    "Fixderma": ["fixderma", "#fixderma", "@fixderma.skincare"],
    "Cetaphil": ["cetaphil", "#cetaphil", "@cetaphil_india"],
    "Simple": ["simple skincare", "simpleskincare", "@simpleskincareindia"],
    "Mamaearth": ["mamaearth", "#mamaearth", "@mamaearth.in"],
    "Lakme": ["lakme", "lakmé", "@lakmeindia"],
    "Nivea": ["nivea", "@niveaindia"],
    "Garnier": ["garnier", "@garnierindia"],
    "L'Oreal": ["l'oreal", "loreal", "@lorealparis"],
    "Neutrogena": ["neutrogena", "@neutrogena.india"],
    "Hyphen": ["hyphen", "letshyphen", "@letshyphen"],
    "Conscious Chemist": ["conscious chemist", "consciouschemist", "@consciouschemistindia"],
    "Suganda": ["suganda", "@suganda.co"],
    "Re'equil": ["re'equil", "reequil", "@reequil"],
    "Brinton / UV Doux": ["uv doux", "uvdoux", "brinton"],
    "La Shield": ["la shield", "lashield"],
    "Cipla / Saslic / Excela": ["saslic", "excela", "rivela"],
}

STATE_TO_REGION: Dict[str, str] = {
    "delhi": "North",
    "uttar pradesh": "North",
    "punjab": "North",
    "haryana": "North",
    "rajasthan": "North",
    "uttarakhand": "North",
    "himachal pradesh": "North",
    "jammu and kashmir": "North",
    "chandigarh": "North",
    "maharashtra": "West",
    "gujarat": "West",
    "goa": "West",
    "madhya pradesh": "Central",
    "chhattisgarh": "Central",
    "west bengal": "East",
    "odisha": "East",
    "bihar": "East",
    "jharkhand": "East",
    "assam": "East",
    "karnataka": "South",
    "tamil nadu": "South",
    "kerala": "South",
    "telangana": "South",
    "andhra pradesh": "South",
}


def load_prompt(filename: str) -> str:
    path = PROMPTS_DIR / filename
    return path.read_text(encoding="utf-8") if path.exists() else ""
