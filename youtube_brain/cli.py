"""CLI entry-point — `yt-brain ingest / query / list`."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from . import config
from .extraction import extract
from .ingestion import URLKind, parse_url
from .storage import init_db, is_ingested, list_videos, search, store

app = typer.Typer(
    name="yt-brain",
    help="YouTube second-brain — ingest, index, and query video transcripts.",
    add_completion=False,
)
console = Console()


# ---------------------------------------------------------------------------
# Global options / init
# ---------------------------------------------------------------------------

@app.callback()
def _global(
    vault: Optional[Path] = typer.Option(
        None, "--vault", envvar="YT_BRAIN_VAULT",
        help="Directory for .md files (default: vault/)",
    ),
    db: Optional[Path] = typer.Option(
        None, "--db", envvar="YT_BRAIN_DB",
        help="SQLite database path (default: brain.db)",
    ),
):
    if vault:
        config.VAULT_DIR = vault
    if db:
        config.DB_PATH = db
    init_db(config.DB_PATH)


# ---------------------------------------------------------------------------
# ingest
# ---------------------------------------------------------------------------

@app.command()
def ingest(
    url: str = typer.Argument(..., help="YouTube video, playlist, or channel URL"),
    force: bool = typer.Option(
        False, "--force", "-f",
        help="Re-ingest even if this video is already stored",
    ),
):
    """Ingest a YouTube URL into the second brain.

    Accepts single videos, playlists, and channel handles.
    Each video's transcript and metadata are written to a .md file
    in the vault directory and indexed in the SQLite database.
    """
    try:
        parsed = parse_url(url)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1)

    if parsed.kind == URLKind.VIDEO:
        _ingest_one(url, parsed.video_id, force)
    else:
        _ingest_playlist(url, force)


def _ingest_one(url: str, video_id: str, force: bool) -> None:
    if not force and is_ingested(video_id, config.DB_PATH):
        console.print(
            f"[dim]Skipping {video_id} — already ingested "
            f"(pass --force to re-ingest)[/dim]"
        )
        return

    console.print(f"Extracting [bold]{video_id}[/bold] …")
    try:
        video = extract(url, video_id)
    except subprocess.CalledProcessError as exc:
        console.print(f"[red]yt-dlp error:[/red] {exc.stderr.strip()}")
        raise typer.Exit(1)
    except Exception as exc:
        console.print(f"[red]Extraction failed:[/red] {exc}")
        raise typer.Exit(1)

    md_path = store(video, config.DB_PATH, config.VAULT_DIR)
    console.print(f"[green]✓[/green] {video.title!r}  →  [cyan]{md_path}[/cyan]")

    if not video.transcript:
        console.print(
            "[yellow]  ⚠  No captions found — transcript body is empty.[/yellow]"
        )


def _ingest_playlist(url: str, force: bool) -> None:
    """Enumerate playlist/channel entries via yt-dlp --flat-playlist."""
    console.print("[dim]Fetching playlist/channel entries…[/dim]")
    try:
        result = subprocess.run(
            ["yt-dlp", "--flat-playlist", "--dump-json", "--no-download", url],
            capture_output=True,
            text=True,
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        console.print(f"[red]yt-dlp error:[/red] {exc.stderr.strip()}")
        raise typer.Exit(1)

    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        vid_id = entry.get("id")
        if not vid_id:
            continue
        vid_url = f"https://www.youtube.com/watch?v={vid_id}"
        _ingest_one(vid_url, vid_id, force)


# ---------------------------------------------------------------------------
# query
# ---------------------------------------------------------------------------

@app.command()
def query(
    text: str = typer.Argument(..., help="Full-text search query"),
    limit: int = typer.Option(10, "--limit", "-n", help="Maximum results to show"),
):
    """Search ingested transcripts, titles, and descriptions by keyword."""
    results = search(text, limit=limit, db_path=config.DB_PATH)

    if not results:
        console.print(f'[yellow]No results for "{text}".[/yellow]')
        return

    table = Table(title=f'Results for "{text}"', show_lines=True)
    table.add_column("Video ID", style="dim", width=12)
    table.add_column("Title", style="bold")
    table.add_column("Channel")
    table.add_column("Date", width=10)
    table.add_column("File", style="cyan")

    for r in results:
        table.add_row(
            r["video_id"],
            r["title"],
            r["channel"],
            r["upload_date"] or "—",
            r["md_path"],
        )

    console.print(table)


# ---------------------------------------------------------------------------
# list
# ---------------------------------------------------------------------------

@app.command(name="list")
def list_cmd(
    limit: int = typer.Option(20, "--limit", "-n", help="Maximum rows to show"),
):
    """List all ingested videos, most recent first."""
    videos = list_videos(limit=limit, db_path=config.DB_PATH)

    if not videos:
        console.print("[dim]No videos ingested yet.[/dim]")
        return

    table = Table(title="Ingested videos", show_lines=True)
    table.add_column("Video ID", style="dim", width=12)
    table.add_column("Title", style="bold")
    table.add_column("Channel")
    table.add_column("Date", width=10)
    table.add_column("Duration", width=8)

    for v in videos:
        dur = v["duration_sec"] or 0
        h, rem = divmod(dur, 3600)
        m, s = divmod(rem, 60)
        dur_str = f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
        table.add_row(
            v["video_id"],
            v["title"],
            v["channel"],
            v["upload_date"] or "—",
            dur_str,
        )

    console.print(table)
