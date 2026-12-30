from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Optional

from .config import GEMINI_API_KEY, GEMINI_MODEL, MAX_VIDEO_SECONDS, TMP_AUDIO_DIR, USE_AUDIO_DOWNLOAD

logger = logging.getLogger(__name__)


def download_audio_snippet(video_url: str, output_stem: str) -> Optional[Path]:
    """
    Uses yt-dlp to download a short audio snippet (works for public Instagram Reels & YouTube videos).
    Requires `yt-dlp` on PATH (installed via requirements.txt) and `ffmpeg` for audio conversion.
    """
    TMP_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    out_template = str(TMP_AUDIO_DIR / f"{output_stem}.%(ext)s")
    cmd = [
        "yt-dlp",
        "-f", "bestaudio/best",
        "--max-filesize", "15M",
        "--no-playlist",
        "--quiet",
        "-o", out_template,
        "--download-sections", f"*0-{MAX_VIDEO_SECONDS}",
        video_url,
    ]
    try:
        subprocess.run(cmd, check=True, timeout=60)
        matches = list(TMP_AUDIO_DIR.glob(f"{output_stem}.*"))
        return matches[0] if matches else None
    except Exception as exc:
        logger.info("Audio download skipped for %s: %s", video_url, exc)
        return None


def transcribe_audio_with_gemini(audio_path: Path) -> str:
    """Uploads short audio snippet to Gemini File API to transcribe spoken speech & detect brand mentions."""
    if not GEMINI_API_KEY or not audio_path.exists():
        return ""
    try:
        from google import genai

        client = genai.Client(api_key=GEMINI_API_KEY)
        uploaded = client.files.upload(file=str(audio_path))
        prompt = (
            "Transcribe the spoken audio faithfully in its original language (Hindi, Gujarati, Marathi, or English). "
            "Pay special attention to any skincare brand names mentioned. Return plain text transcript only."
        )
        resp = client.models.generate_content(model=GEMINI_MODEL, contents=[uploaded, prompt])
        text = getattr(resp, "text", "") or ""
        try:
            client.files.delete(name=uploaded.name)
        except Exception:
            pass
        return text[:4000]
    except Exception as exc:
        logger.info("Gemini audio transcription failed for %s: %s", audio_path.name, exc)
        return ""


def fetch_reel_transcript_if_enabled(video_url: str, key: str, force: bool = False) -> str:
    if not (USE_AUDIO_DOWNLOAD or force):
        return ""
    audio_path = download_audio_snippet(video_url, key)
    if not audio_path:
        return ""
    try:
        return transcribe_audio_with_gemini(audio_path)
    finally:
        try:
            audio_path.unlink(missing_ok=True)
        except Exception:
            pass
