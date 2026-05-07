"""Layer 1 — Ingestion: accepts and validates YouTube URLs."""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum, auto
from urllib.parse import parse_qs, urlparse


class URLKind(Enum):
    VIDEO = auto()
    PLAYLIST = auto()
    CHANNEL = auto()


@dataclass(frozen=True)
class ParsedURL:
    raw: str
    kind: URLKind
    video_id: str | None = None
    playlist_id: str | None = None
    channel_handle: str | None = None


_YOUTU_BE_RE = re.compile(r"youtu\.be/([A-Za-z0-9_-]{11})")
_SHORTS_RE = re.compile(r"youtube\.com/shorts/([A-Za-z0-9_-]{11})")
_CHANNEL_RE = re.compile(r"youtube\.com/@([\w.-]+)")


def parse_url(url: str) -> ParsedURL:
    """Parse and validate a YouTube URL into a structured descriptor.

    Accepts: single videos (watch?v=, youtu.be/, /shorts/),
             playlists (?list=), and channel handles (@handle).
    Raises ValueError for non-YouTube or unrecognised URLs.
    """
    # youtu.be short links
    m = _YOUTU_BE_RE.search(url)
    if m:
        return ParsedURL(raw=url, kind=URLKind.VIDEO, video_id=m.group(1))

    # /shorts/
    m = _SHORTS_RE.search(url)
    if m:
        return ParsedURL(raw=url, kind=URLKind.VIDEO, video_id=m.group(1))

    parsed = urlparse(url)
    if "youtube.com" not in parsed.netloc:
        raise ValueError(f"Not a YouTube URL: {url!r}")

    qs = parse_qs(parsed.query)

    # Single video (may also carry a playlist context — treat as video)
    if "v" in qs:
        return ParsedURL(
            raw=url,
            kind=URLKind.VIDEO,
            video_id=qs["v"][0],
            playlist_id=qs["list"][0] if "list" in qs else None,
        )

    # Pure playlist
    if "list" in qs:
        return ParsedURL(raw=url, kind=URLKind.PLAYLIST, playlist_id=qs["list"][0])

    # Channel handle (@username)
    m = _CHANNEL_RE.search(url)
    if m:
        return ParsedURL(raw=url, kind=URLKind.CHANNEL, channel_handle=m.group(1))

    raise ValueError(f"Unrecognised YouTube URL format: {url!r}")
