"""Layer 2 — Extraction: pulls transcript and metadata for a single video."""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field


@dataclass
class Chapter:
    start_time: float  # seconds from start of video
    title: str


@dataclass
class TranscriptSegment:
    start: float     # seconds
    duration: float  # seconds
    text: str


@dataclass
class VideoData:
    video_id: str
    url: str
    title: str
    channel: str
    upload_date: str        # YYYYMMDD as returned by yt-dlp
    duration: int           # seconds
    description: str
    tags: list[str]
    chapters: list[Chapter]
    transcript: list[TranscriptSegment]
    thumbnail_url: str = ""


# ---------------------------------------------------------------------------
# Metadata via yt-dlp
# ---------------------------------------------------------------------------

def fetch_metadata(url: str) -> dict:
    """Fetch video metadata as a JSON dict via yt-dlp (no download)."""
    result = subprocess.run(
        [
            "yt-dlp",
            "--dump-json",
            "--no-download",
            "--no-playlist",
            url,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


# ---------------------------------------------------------------------------
# Transcript via youtube-transcript-api
# ---------------------------------------------------------------------------

def fetch_transcript(video_id: str) -> list[TranscriptSegment]:
    """Fetch auto-generated or manual captions. Returns [] if unavailable."""
    try:
        from youtube_transcript_api import (
            NoTranscriptFound,
            TranscriptsDisabled,
            YouTubeTranscriptApi,
        )
    except ImportError:
        return []

    try:
        raw = YouTubeTranscriptApi.get_transcript(video_id)
        return [
            TranscriptSegment(
                start=entry["start"],
                duration=entry["duration"],
                text=entry["text"],
            )
            for entry in raw
        ]
    except (TranscriptsDisabled, NoTranscriptFound):
        return []


# ---------------------------------------------------------------------------
# Combined extraction entry-point
# ---------------------------------------------------------------------------

def extract(url: str, video_id: str) -> VideoData:
    """Run metadata + transcript extraction and return a VideoData object."""
    meta = fetch_metadata(url)

    chapters = [
        Chapter(start_time=float(ch["start_time"]), title=ch["title"])
        for ch in (meta.get("chapters") or [])
    ]

    transcript = fetch_transcript(video_id)

    return VideoData(
        video_id=video_id,
        url=url,
        title=meta.get("title", ""),
        channel=meta.get("uploader") or meta.get("channel", ""),
        upload_date=meta.get("upload_date", ""),
        duration=int(meta.get("duration") or 0),
        description=meta.get("description", ""),
        tags=list(meta.get("tags") or []),
        chapters=chapters,
        transcript=transcript,
        thumbnail_url=meta.get("thumbnail", ""),
    )
