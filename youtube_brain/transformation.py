"""Layer 3 — Transformation: cleans transcript and emits Markdown + YAML frontmatter."""
from __future__ import annotations

import re
from datetime import datetime, timezone

from .extraction import Chapter, TranscriptSegment, VideoData


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fmt_duration(seconds: int) -> str:
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _fmt_ts(seconds: float) -> str:
    return _fmt_duration(int(seconds))


def _clean(text: str) -> str:
    """Strip HTML entities and collapse whitespace."""
    text = re.sub(r"&#\d+;", " ", text)
    text = re.sub(r"&[a-z]+;", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------------------
# Transcript → Markdown body
# ---------------------------------------------------------------------------

def _transcript_to_markdown(
    segments: list[TranscriptSegment],
    chapters: list[Chapter],
) -> str:
    if not segments:
        return "_No transcript available for this video._\n"

    # Build a sorted list of (start_second, chapter_title) boundaries
    boundaries = sorted((ch.start_time, ch.title) for ch in chapters)
    boundary_idx = 0

    lines: list[str] = []
    emitted_chapters: set[str] = set()

    for seg in segments:
        # Advance through chapter boundaries we've passed
        while (
            boundary_idx < len(boundaries)
            and seg.start >= boundaries[boundary_idx][0]
        ):
            ch_title = boundaries[boundary_idx][1]
            if ch_title not in emitted_chapters:
                lines.append(f"\n## {ch_title}\n")
                emitted_chapters.add(ch_title)
            boundary_idx += 1

        text = _clean(seg.text)
        if text:
            lines.append(f"`[{_fmt_ts(seg.start)}]` {text}")

    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# VideoData → full Markdown document
# ---------------------------------------------------------------------------

def to_markdown(video: VideoData) -> str:
    """Render a VideoData as a Markdown string with YAML frontmatter."""
    # Normalise upload_date YYYYMMDD → YYYY-MM-DD
    ud = video.upload_date
    if len(ud) == 8 and ud.isdigit():
        ud = f"{ud[:4]}-{ud[4:6]}-{ud[6:]}"

    def _esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace('"', '\\"')

    tags_yaml = (
        "\n".join(f'  - "{_esc(t)}"' for t in video.tags[:20])
        if video.tags
        else "  []"
    )

    chapters_yaml = (
        "\n".join(
            f'  - start: {ch.start_time}\n    title: "{_esc(ch.title)}"'
            for ch in video.chapters
        )
        if video.chapters
        else "  []"
    )

    desc_oneline = _esc(video.description.replace("\n", " "))[:500]
    ingested_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    frontmatter = f"""\
---
title: "{_esc(video.title)}"
channel: "{_esc(video.channel)}"
video_id: "{video.video_id}"
url: "{video.url}"
upload_date: "{ud}"
duration: "{_fmt_duration(video.duration)}"
duration_seconds: {video.duration}
description: "{desc_oneline}"
tags:
{tags_yaml}
chapters:
{chapters_yaml}
thumbnail_url: "{video.thumbnail_url}"
ingested_at: "{ingested_at}"
---"""

    body = _transcript_to_markdown(video.transcript, video.chapters)
    return f"{frontmatter}\n\n# {video.title}\n\n{body}"


# ---------------------------------------------------------------------------
# Safe filename derivation
# ---------------------------------------------------------------------------

def safe_filename(title: str, video_id: str) -> str:
    """Derive a filesystem-safe .md filename from the video title and ID."""
    slug = re.sub(r"[^\w\s-]", "", title.lower())
    slug = re.sub(r"[\s_-]+", "-", slug).strip("-")[:60]
    return f"{slug}-{video_id}.md"
