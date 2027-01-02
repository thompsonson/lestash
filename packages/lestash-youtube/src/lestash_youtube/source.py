"""YouTube source plugin implementation."""

import re
import sqlite3
from collections.abc import Iterator
from contextlib import suppress
from datetime import datetime
from typing import Annotated, Any

import typer
from lestash.core.config import as_bool
from lestash.core.database import dump_metadata, mark_recent_history, max_history_id
from lestash.core.google_auth import (
    get_client_secrets_path,
    get_credentials_path,
)
from lestash.core.logging import get_plugin_logger
from lestash.models.item import ActivityCreate, ItemCreate, MediaCreate
from lestash.plugins.base import SourcePlugin
from rich.console import Console
from rich.table import Table

from lestash_youtube.client import (
    check_client_secrets,
    create_youtube_client,
    get_channel_info,
    get_liked_videos,
    get_subscriptions,
    get_watch_history,
    load_credentials,
    run_oauth_flow,
)

console = Console()
logger = get_plugin_logger("youtube")

# activities.source of the likes the API sync records
API_SOURCE = "youtube"


def parse_iso8601_duration(duration: str | None) -> int | None:
    """Parse ISO 8601 duration string to seconds.

    Args:
        duration: Duration string like "PT1H2M3S" or "PT5M30S"

    Returns:
        Duration in seconds, or None if parsing fails
    """
    if not duration:
        return None

    # Pattern for ISO 8601 duration: PT[nH][nM][nS]
    pattern = r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?"
    match = re.match(pattern, duration)

    if not match:
        return None

    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)

    return hours * 3600 + minutes * 60 + seconds


def video_to_item(
    video: dict[str, Any],
    source_subtype: str = "liked",
    note: str | None = None,
) -> ItemCreate:
    """Convert YouTube video data to ItemCreate.

    A video is one item, ``history:{video_id}``, however it arrived (#368). A like is a
    ``liked`` activity of it, at ``liked_at``; a share is recorded by its writer.

    Args:
        video: Video data dictionary from API
        source_subtype: How the video arrived ("liked", "history", "shared")
        note: Optional user note to store in metadata (e.g. from a share capture)

    Returns:
        ItemCreate object for storage
    """
    # For liked videos, use liked_at as the item's created_at
    # For history, use watched_at
    # Fall back to published_at if neither is available
    created_at = None
    action_timestamp = video.get("liked_at") or video.get("watched_at")

    if action_timestamp:
        with suppress(ValueError, AttributeError):
            created_at = datetime.fromisoformat(action_timestamp.replace("Z", "+00:00"))

    # Fall back to published_at if no action timestamp
    if created_at is None and video.get("published_at"):
        with suppress(ValueError, AttributeError):
            created_at = datetime.fromisoformat(video["published_at"].replace("Z", "+00:00"))

    # Build YouTube URL
    video_id = video.get("id")
    url = f"https://www.youtube.com/watch?v={video_id}" if video_id else None

    # Parse duration
    duration_seconds = parse_iso8601_duration(video.get("duration"))

    # Get best thumbnail URL
    thumbnails = video.get("thumbnails", {})
    thumbnail_url = None
    for quality in ["maxres", "high", "medium", "default"]:
        if quality in thumbnails:
            thumbnail_url = thumbnails[quality].get("url")
            break

    # Build metadata
    metadata = {
        "video_id": video_id,
        "channel_id": video.get("channel_id"),
        "channel_title": video.get("channel_title"),
        "source_subtype": "history",
        "duration_seconds": duration_seconds,
        "duration_iso": video.get("duration"),
        "definition": video.get("definition"),
        "thumbnail_url": thumbnail_url,
        "tags": video.get("tags", []),
        "category_id": video.get("category_id"),
    }

    # Store original video publish date in metadata
    if video.get("published_at"):
        metadata["published_at"] = video["published_at"]

    # View, like and comment counts are left out: they change on every
    # sync, and storing them rewrote each video and its history (#413).

    # Store action timestamps in metadata
    if video.get("liked_at"):
        metadata["liked_at"] = video["liked_at"]
    if video.get("watched_at"):
        metadata["watched_at"] = video["watched_at"]

    # Preserve a user note from a share capture
    if note:
        metadata["notes"] = note

    media: list[MediaCreate] | None = None
    if thumbnail_url:
        media = [MediaCreate(media_type="thumbnail", url=thumbnail_url)]

    activities = []
    if source_subtype == "liked" and video.get("liked_at"):
        with suppress(ValueError, AttributeError):
            liked_at = datetime.fromisoformat(video["liked_at"].replace("Z", "+00:00"))
            activities.append(ActivityCreate(verb="liked", occurred_at=liked_at, source=API_SOURCE))

    return ItemCreate(
        source_type="youtube",
        source_id=f"history:{video_id}",
        url=url,
        title=video.get("title"),
        content=video.get("description") or "",
        author=video.get("channel_title"),
        created_at=created_at,
        is_own_content=False,  # Liked/watched videos are not own content
        metadata=metadata,
        media=media,
        activities=activities or None,
    )


def subscription_to_item(subscription: dict[str, Any]) -> ItemCreate:
    """Convert YouTube subscription to ItemCreate.

    Args:
        subscription: Subscription data dictionary from API

    Returns:
        ItemCreate object for storage
    """
    created_at = None
    if subscription.get("published_at"):
        with suppress(ValueError, AttributeError):
            created_at = datetime.fromisoformat(subscription["published_at"].replace("Z", "+00:00"))

    channel_id = subscription.get("channel_id")
    url = f"https://www.youtube.com/channel/{channel_id}" if channel_id else None

    thumbnails = subscription.get("thumbnails", {})
    thumbnail_url = None
    for quality in ["high", "medium", "default"]:
        if quality in thumbnails:
            thumbnail_url = thumbnails[quality].get("url")
            break

    metadata = {
        "subscription_id": subscription.get("id"),
        "channel_id": channel_id,
        "source_subtype": "subscription",
        "thumbnail_url": thumbnail_url,
    }

    sub_media: list[MediaCreate] | None = None
    if thumbnail_url:
        sub_media = [MediaCreate(media_type="thumbnail", url=thumbnail_url)]

    return ItemCreate(
        source_type="youtube",
        source_id=f"subscription:{channel_id}",
        url=url,
        title=subscription.get("title"),
        content=subscription.get("description") or "",
        author=subscription.get("title"),
        created_at=created_at,
        is_own_content=False,
        metadata=metadata,
        media=sub_media,
    )


# A link to a video on YouTube itself, not another site's link that holds one (#523)
_VIDEO_LINK = re.compile(
    r"^(?:https?://)?(?:[\w-]+\.)*"
    r"(?:youtube\.com/(?:watch/?\?(?:[^#]*&)?v=|shorts/|live/)|youtu\.be/)([\w-]{11})",
    re.ASCII | re.IGNORECASE,
)


def extract_video_id(url_or_id: str) -> str | None:
    """The video ID in a YouTube link of any kind, or the ID itself if given one."""
    url_or_id = url_or_id.strip()
    if match := _VIDEO_LINK.match(url_or_id):
        return match.group(1)
    return url_or_id if re.fullmatch(r"[a-zA-Z0-9_-]{11}", url_or_id) else None


def find_video_item(conn: sqlite3.Connection, video_id: str) -> int | None:
    """Find the YouTube video item, ``history:{video_id}``, by id.

    One item stands for a video however it arrived (#368). Returns the item id, or
    None if LeStash holds no item for this video.
    """
    row = conn.execute(
        "SELECT id FROM items WHERE source_type = 'youtube' AND source_id = ?",
        (f"history:{video_id}",),
    ).fetchone()
    return row[0] if row else None


def resolve_transcript_parent(conn: sqlite3.Connection, video_id: str) -> int | None:
    """Find the best existing item to parent a transcript for ``video_id`` to.

    Preference order:
      1. The YouTube video item (``history:``).
      2. Any item whose URL references the video_id (e.g. a generic ``share``
         capture created from the share sheet).

    Returns the parent item id, or None if nothing matches.
    """
    # 1. Prefer a real YouTube video item for this id.
    video_item_id = find_video_item(conn, video_id)
    if video_item_id is not None:
        return video_item_id

    # 2. Fall back to any item that references the video by URL (e.g. a share).
    #    Escape LIKE metacharacters so an id containing '_' matches literally.
    escaped = video_id.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    row = conn.execute(
        r"""
        SELECT id FROM items
        WHERE url LIKE '%' || ? || '%' ESCAPE '\'
          AND NOT (source_type = 'youtube' AND source_id LIKE 'transcript:%')
        ORDER BY id
        LIMIT 1
        """,
        (escaped,),
    ).fetchone()
    return row[0] if row else None


def resolve_youtube_transcript_parents(conn: sqlite3.Connection) -> int:
    """Backfill parent_id for orphan YouTube transcripts.

    For each transcript without a parent, link it to the video item it belongs
    to (matched by video_id) if one now exists. Mirrors resolve_linkedin_parents
    so re-running a sync repairs transcripts captured before their video.

    Returns the number of transcripts re-parented.
    """
    rows = conn.execute(
        """
        SELECT id, json_extract(metadata, '$.video_id')
        FROM items
        WHERE source_type = 'youtube'
          AND source_id LIKE 'transcript:%'
          AND parent_id IS NULL
        """
    ).fetchall()

    pre_max = max_history_id(conn)
    updated: list[int] = []
    for transcript_id, video_id in rows:
        if not video_id:
            continue
        parent_id = resolve_transcript_parent(conn, video_id)
        if parent_id and parent_id != transcript_id:
            conn.execute(
                "UPDATE items SET parent_id = ? WHERE id = ?",
                (parent_id, transcript_id),
            )
            updated.append(transcript_id)

    if updated:
        mark_recent_history(conn, pre_max, "sync", item_ids=updated)
    conn.commit()
    return len(updated)


def transcript_to_item(
    video_id: str,
    transcript: dict[str, Any],
    video_title: str | None = None,
    video_author: str | None = None,
) -> ItemCreate:
    """Create an ItemCreate for a video transcript.

    Args:
        video_id: YouTube video ID.
        transcript: Dict from get_transcript() with full_text, segments, language.
        video_title: Video title for context.
        video_author: Video channel name.

    Returns:
        ItemCreate with transcript as searchable content.
    """
    title_prefix = f"Transcript: {video_title}" if video_title else f"Transcript: {video_id}"

    return ItemCreate(
        source_type="youtube",
        source_id=f"transcript:{video_id}",
        url=f"https://www.youtube.com/watch?v={video_id}",
        title=title_prefix,
        content=transcript["full_text"],
        author=video_author,
        is_own_content=False,
        metadata={
            "type": "transcript",
            "video_id": video_id,
            "language": transcript.get("language", "en"),
            "segment_count": len(transcript.get("segments", [])),
            "_parent_source_id": f"history:{video_id}",
        },
    )


def comment_to_item(
    comment: dict[str, Any],
    video_id: str,
    video_title: str | None = None,
) -> ItemCreate:
    """Create an ItemCreate for a video comment.

    Args:
        comment: Comment dict from get_comments().
        video_id: YouTube video ID.
        video_title: Video title for context.

    Returns:
        ItemCreate for the comment.
    """
    created_at = None
    if comment.get("published_at"):
        with suppress(ValueError, AttributeError):
            created_at = datetime.fromisoformat(comment["published_at"].replace("Z", "+00:00"))

    return ItemCreate(
        source_type="youtube",
        source_id=f"comment:{comment['id']}",
        url=f"https://www.youtube.com/watch?v={video_id}",
        title=f"Comment on {video_title or video_id}",
        content=comment.get("text", ""),
        author=comment.get("author"),
        created_at=created_at,
        is_own_content=False,
        metadata={
            "type": "comment",
            "video_id": video_id,
            "comment_id": comment["id"],
            "_parent_source_id": f"history:{video_id}",
        },
    )


class YouTubeSource(SourcePlugin):
    """YouTube source plugin."""

    name = "youtube"
    description = "YouTube liked videos, watch history, subscriptions, and transcripts"

    def get_commands(self) -> typer.Typer:
        """Return Typer app with YouTube commands."""
        app = typer.Typer(help="YouTube source commands.")

        @app.command("auth")
        def auth_cmd() -> None:
            """Authenticate with YouTube using OAuth 2.0.

            Before running this command, you need to set up OAuth credentials:

            1. Go to https://console.cloud.google.com/apis/credentials
            2. Create a project (or select existing one)
            3. Enable the YouTube Data API v3
            4. Create OAuth 2.0 Client ID (Application type: Desktop app)
            5. Download the JSON file
            6. Save it as youtube_client_secrets.json in LeStash's config folder
               (``lestash config show`` names it)

            Then run: lestash youtube auth
            """
            secrets_path = get_client_secrets_path()

            if not check_client_secrets():
                console.print("[red]OAuth client secrets not found.[/red]\n")
                console.print("To authenticate with YouTube, you need OAuth credentials:\n")
                console.print(
                    "1. Go to [link]https://console.cloud.google.com/apis/credentials[/link]"
                )
                console.print("2. Create a project (or select existing one)")
                console.print("3. Enable the [bold]YouTube Data API v3[/bold]")
                console.print("4. Create [bold]OAuth 2.0 Client ID[/bold] (Desktop application)")
                console.print("5. Download the JSON file")
                console.print(f"6. Save it as: [cyan]{secrets_path}[/cyan]\n")
                console.print("Then run: [green]lestash youtube auth[/green]")
                raise typer.Exit(1)

            try:
                console.print("[dim]Starting OAuth flow...[/dim]")
                console.print("[dim]A browser window will open for authentication.[/dim]\n")

                run_oauth_flow()

                console.print("[green]Authentication successful![/green]")
                console.print(f"[dim]Credentials saved to {get_credentials_path()}[/dim]")

                # Show account info
                youtube = create_youtube_client()
                channel = get_channel_info(youtube)

                if channel:
                    console.print(f"\n[bold]Connected as:[/bold] {channel['title']}")
                    if channel.get("custom_url"):
                        url = channel["custom_url"]
                        console.print(f"[dim]Channel URL: youtube.com/{url}[/dim]")

            except FileNotFoundError as e:
                console.print(f"[red]{e}[/red]")
                raise typer.Exit(1) from None
            except Exception as e:
                logger.error(f"Authentication failed: {e}", exc_info=True)
                console.print(f"[red]Authentication failed: {e}[/red]")
                raise typer.Exit(1) from None

        @app.command("status")
        def status_cmd() -> None:
            """Check YouTube authentication and account status.

            Displays:
            - Authentication status
            - Channel information
            - API access status
            """
            console.print("[bold]YouTube Status[/bold]\n")

            # Check client secrets
            secrets_path = get_client_secrets_path()
            if check_client_secrets():
                console.print(f"Client Secrets: [green]Found[/green] ({secrets_path})")
            else:
                console.print(f"Client Secrets: [red]Not found[/red] ({secrets_path})")
                console.print("[dim]  Run 'lestash youtube auth' for setup instructions[/dim]")
                raise typer.Exit(1)

            # Check credentials
            creds_path = get_credentials_path()
            creds = load_credentials()
            if creds:
                console.print(f"Credentials: [green]Found[/green] ({creds_path})")
            else:
                console.print(f"Credentials: [red]Not found[/red] ({creds_path})")
                console.print("[dim]  Run 'lestash youtube auth' to authenticate[/dim]")
                raise typer.Exit(1)

            # Try to connect
            try:
                console.print("\n[dim]Checking API connection...[/dim]")
                youtube = create_youtube_client()
                channel = get_channel_info(youtube)

                if channel:
                    console.print("Connection: [green]Connected[/green]\n")

                    table = Table(show_header=False, box=None)
                    table.add_column("Field", style="dim")
                    table.add_column("Value")

                    table.add_row("Channel", channel["title"])
                    if channel.get("custom_url"):
                        table.add_row("URL", f"youtube.com/{channel['custom_url']}")
                    table.add_row("Subscribers", str(channel.get("subscriber_count", "N/A")))
                    table.add_row("Videos", str(channel.get("video_count", "N/A")))
                    table.add_row("Total Views", str(channel.get("view_count", "N/A")))

                    console.print(table)
                else:
                    console.print("Connection: [yellow]Connected but no channel found[/yellow]")

            except Exception as e:
                logger.error(f"Status check failed: {e}", exc_info=True)
                console.print("Connection: [red]Failed[/red]")
                console.print(f"[red]{e}[/red]")
                console.print("\n[dim]Run 'lestash youtube auth' to re-authenticate[/dim]")
                raise typer.Exit(1) from None

        @app.command("sync")
        def sync_cmd(
            likes: Annotated[
                bool,
                typer.Option("--likes/--no-likes", help="Sync liked videos"),
            ] = True,
            history: Annotated[
                bool,
                typer.Option("--history/--no-history", help="Attempt to sync watch history"),
            ] = True,
            subscriptions: Annotated[
                bool,
                typer.Option("--subscriptions/--no-subscriptions", "-s", help="Sync subscriptions"),
            ] = False,
        ) -> None:
            """Sync YouTube data to the knowledge base.

            By default, syncs liked videos and attempts watch history.
            Watch history may be empty due to YouTube API restrictions.

            Examples:
                lestash youtube sync                    # Sync likes + try history
                lestash youtube sync --no-history       # Only liked videos
                lestash youtube sync --subscriptions    # Include subscriptions
            """
            from lestash.core.config import Config
            from lestash.core.database import get_connection

            # Check credentials
            creds = load_credentials()
            if not creds:
                console.print("[red]Not authenticated. Run 'lestash youtube auth' first.[/red]")
                raise typer.Exit(1)

            try:
                youtube = create_youtube_client()
                config = Config.load()
                total_added = 0

                with get_connection(config) as conn:
                    # Sync liked videos
                    if likes:
                        console.print("[dim]Fetching liked videos...[/dim]")
                        liked_videos = get_liked_videos(youtube)
                        console.print(f"[dim]Found {len(liked_videos)} liked videos[/dim]")

                        for video in liked_videos:
                            try:
                                item = video_to_item(video, "liked")
                                total_added += _store_item(conn, item)
                            except Exception as e:
                                logger.warning(f"Failed to process video {video.get('id')}: {e}")

                        conn.commit()
                        console.print(f"[green]Synced {len(liked_videos)} liked videos[/green]")

                    # Attempt watch history
                    if history:
                        console.print("[dim]Attempting to fetch watch history...[/dim]")
                        history_videos = get_watch_history(youtube)

                        if history_videos:
                            console.print(f"[dim]Found {len(history_videos)} history items[/dim]")

                            for video in history_videos:
                                try:
                                    item = video_to_item(video, "history")
                                    total_added += _store_item(conn, item)
                                except Exception as e:
                                    vid = video.get("id")
                                    logger.warning(f"Failed to process video {vid}: {e}")

                            conn.commit()
                            count = len(history_videos)
                            console.print(f"[green]Synced {count} history items[/green]")
                        else:
                            console.print(
                                "[yellow]Watch history is empty or restricted.[/yellow]\n"
                                "[dim]YouTube restricts API access to watch history.\n"
                                "Consider using Google Takeout for full history:\n"
                                "https://takeout.google.com (select YouTube > History)[/dim]"
                            )

                    # Sync subscriptions
                    if subscriptions:
                        console.print("[dim]Fetching subscriptions...[/dim]")
                        subs = get_subscriptions(youtube)
                        console.print(f"[dim]Found {len(subs)} subscriptions[/dim]")

                        for sub in subs:
                            try:
                                item = subscription_to_item(sub)
                                total_added += _store_item(conn, item)
                            except Exception as e:
                                logger.warning(f"Failed to process subscription: {e}")

                        conn.commit()
                        console.print(f"[green]Synced {len(subs)} subscriptions[/green]")

                logger.info(f"Sync completed: {total_added} items added/updated")
                console.print(f"\n[bold green]Total: {total_added} items synced[/bold green]")

            except Exception as e:
                logger.error(f"Sync failed: {e}", exc_info=True)
                console.print(f"[red]Sync failed: {e}[/red]")
                raise typer.Exit(1) from None

        @app.command("likes")
        def likes_cmd(
            limit: Annotated[
                int,
                typer.Option("--limit", "-n", help="Maximum videos to show"),
            ] = 20,
        ) -> None:
            """List your liked videos without syncing.

            Useful for previewing what will be synced.
            """
            creds = load_credentials()
            if not creds:
                console.print("[red]Not authenticated. Run 'lestash youtube auth' first.[/red]")
                raise typer.Exit(1)

            try:
                youtube = create_youtube_client()
                console.print("[dim]Fetching liked videos...[/dim]\n")

                videos = get_liked_videos(youtube)

                table = Table(title=f"Liked Videos ({len(videos)} total)")
                table.add_column("Title", max_width=50)
                table.add_column("Channel", max_width=25)
                table.add_column("Duration")
                table.add_column("Published")

                for video in videos[:limit]:
                    duration = parse_iso8601_duration(video.get("duration"))
                    duration_str = ""
                    if duration:
                        mins, secs = divmod(duration, 60)
                        hours, mins = divmod(mins, 60)
                        if hours:
                            duration_str = f"{hours}:{mins:02d}:{secs:02d}"
                        else:
                            duration_str = f"{mins}:{secs:02d}"

                    published = video.get("published_at", "")[:10]

                    table.add_row(
                        video.get("title", "")[:50],
                        video.get("channel_title", "")[:25],
                        duration_str,
                        published,
                    )

                console.print(table)

                if len(videos) > limit:
                    console.print(f"\n[dim]Showing {limit} of {len(videos)} videos[/dim]")

            except Exception as e:
                logger.error(f"Failed to fetch likes: {e}", exc_info=True)
                console.print(f"[red]Failed: {e}[/red]")
                raise typer.Exit(1) from None

        @app.command("history")
        def history_cmd(
            limit: Annotated[
                int,
                typer.Option("--limit", "-n", help="Maximum videos to show"),
            ] = 20,
        ) -> None:
            """Attempt to list watch history.

            Note: YouTube API access to watch history is restricted.
            This may return empty results. Use Google Takeout for full history.
            """
            creds = load_credentials()
            if not creds:
                console.print("[red]Not authenticated. Run 'lestash youtube auth' first.[/red]")
                raise typer.Exit(1)

            try:
                youtube = create_youtube_client()
                console.print("[dim]Attempting to fetch watch history...[/dim]\n")

                videos = get_watch_history(youtube)

                if not videos:
                    console.print("[yellow]Watch history is empty or restricted.[/yellow]\n")
                    console.print("YouTube restricts API access to watch history.")
                    console.print("For full history, use Google Takeout:")
                    console.print("  1. Go to [link]https://takeout.google.com[/link]")
                    console.print(
                        "  2. Deselect all, then select [bold]YouTube and YouTube Music[/bold]"
                    )
                    console.print(
                        "  3. Click 'Multiple formats' and set History to [bold]JSON[/bold]"
                    )
                    console.print("  4. Deliver it to Drive, then: lestash sources sync takeout")
                    return

                table = Table(title=f"Watch History ({len(videos)} items)")
                table.add_column("Title", max_width=50)
                table.add_column("Channel", max_width=25)
                table.add_column("Watched")

                for video in videos[:limit]:
                    watched = video.get("watched_at", "")[:10]
                    table.add_row(
                        video.get("title", "")[:50],
                        video.get("channel_title", "")[:25],
                        watched,
                    )

                console.print(table)

            except Exception as e:
                logger.error(f"Failed to fetch history: {e}", exc_info=True)
                console.print(f"[red]Failed: {e}[/red]")
                raise typer.Exit(1) from None

        @app.command("fetch-transcript")
        def fetch_transcript_cmd(
            url_or_id: Annotated[str, typer.Argument(help="YouTube video URL or ID")],
        ) -> None:
            """Fetch and store a transcript for a YouTube video."""
            from lestash.core.config import Config
            from lestash.core.database import get_connection, upsert_item

            from lestash_youtube.client import get_transcript

            # Extract video ID from URL
            video_id = extract_video_id(url_or_id)
            if not video_id:
                console.print(f"[red]Could not extract video ID from: {url_or_id}[/red]")
                raise typer.Exit(1)

            console.print(f"[dim]Fetching transcript for {video_id}...[/dim]")
            transcript = get_transcript(video_id)
            if not transcript:
                console.print(
                    "[red]No transcript available.[/red] "
                    "[dim]Check logs — YouTube may be blocking this IP.[/dim]"
                )
                raise typer.Exit(1)

            # Try to get video metadata if we have auth
            video_title = None
            video_author = None
            try:
                youtube = create_youtube_client()
                response = youtube.videos().list(part="snippet", id=video_id).execute()
                if response.get("items"):
                    snippet = response["items"][0]["snippet"]
                    video_title = snippet.get("title")
                    video_author = snippet.get("channelTitle")
            except Exception:
                pass

            item = transcript_to_item(video_id, transcript, video_title, video_author)

            config = Config.load()
            with get_connection(config) as conn:
                # Link to the video item if one exists (any subtype, or a share).
                parent_id = resolve_transcript_parent(conn, video_id)
                if parent_id:
                    item.parent_id = parent_id
                if item.metadata:
                    item.metadata.pop("_parent_source_id", None)
                upsert_item(conn, item)
                conn.commit()

            word_count = len(transcript["full_text"].split())
            console.print(
                f"[green]Saved transcript for"
                f" {video_title or video_id} ({word_count} words)[/green]"
            )

        @app.command("fetch-posts")
        def fetch_posts_cmd(
            dry_run: Annotated[
                bool, typer.Option("--dry-run", help="List what would be fetched; change nothing")
            ] = False,
        ) -> None:
            """Fetch the YouTube community posts you shared as links (#489).

            Each share of a youtube.com/post/ link becomes the post: its text, channel
            and images. Images not yet stored are fetched, and the text in each image
            not yet read is read once (needs ANTHROPIC_API_KEY). A post that can't be
            fetched stays a link. Back up the database first.
            """
            from lestash.core.config import Config
            from lestash.core.database import get_connection

            from lestash_youtube import posts

            config = Config.load()
            with get_connection(config) as conn:
                shares = posts.shares_of_posts(conn)
                missing = posts.posts_missing_images(conn)
                unread = posts.posts_with_unread_images(conn)
            if dry_run:
                for share in shares:
                    console.print(
                        f"would fetch post {share.post_id} for share {share.item_id}: "
                        f"{share.title or ''}"
                    )
                for item_id, _post in missing:
                    console.print(f"would fetch the missing images of post item {item_id}")
                for item_id in unread:
                    console.print(f"would read the text in the images of item {item_id}")
                console.print(
                    f"{len(shares)} shares to fetch, {len(missing)} posts missing images, "
                    f"{len(unread)} posts with images to read."
                )
                return
            for share in shares:
                outcome = posts.enrich_share(share.item_id, config=config)
                if outcome.item_id is None:
                    console.print(
                        f"[yellow]share {share.item_id} kept as a link: {outcome.message}[/yellow]"
                    )
                else:
                    console.print(
                        f"share {share.item_id} → post item {outcome.item_id}: "
                        f"{outcome.images} images, text in the images {outcome.image_text}"
                    )
            for item_id, post in missing:
                got = posts.attach_images(item_id, post, config=config)
                console.print(f"item {item_id}: {got} missing images stored")
            with get_connection(config) as conn:
                unread = posts.posts_with_unread_images(conn)
            for item_id in unread:
                status = posts.read_image_text(item_id, config=config)
                console.print(f"item {item_id}: text in the images {status}")

        return app

    def sync(self, config: dict) -> Iterator[ItemCreate]:
        """Sync YouTube data.

        Args:
            config: Plugin configuration

        Yields:
            ItemCreate objects for each video/subscription
        """
        from google.auth.exceptions import RefreshError

        try:
            youtube = create_youtube_client()
        except (ValueError, RefreshError) as e:
            # Auth failures should propagate so sync shows as "failed"
            raise RuntimeError(f"YouTube auth failed: {e}") from e

        # Sync liked videos
        if as_bool(config.get("sync_likes", True)):
            for video in get_liked_videos(youtube):
                try:
                    yield video_to_item(video, "liked")
                except Exception as e:
                    logger.warning(f"Failed to process video {video.get('id')}: {e}")

        # Attempt watch history
        if as_bool(config.get("sync_history", True)):
            for video in get_watch_history(youtube):
                try:
                    yield video_to_item(video, "history")
                except Exception as e:
                    logger.warning(f"Failed to process video {video.get('id')}: {e}")

        # Sync subscriptions
        if as_bool(config.get("sync_subscriptions", False)):
            for sub in get_subscriptions(youtube):
                try:
                    yield subscription_to_item(sub)
                except Exception as e:
                    logger.warning(f"Failed to process subscription: {e}")

    def configure(self) -> dict:
        """Interactive configuration."""
        return {
            "sync_likes": True,
            "sync_history": True,
            "sync_subscriptions": False,
        }


def _store_item(conn, item: ItemCreate) -> int:
    """Store an item in the database.

    Args:
        conn: Database connection
        item: Item to store

    Returns:
        1 if item was added/updated, 0 otherwise
    """
    from lestash.core.activities import record_activities
    from lestash.importers import merge_with_stored

    # Keep fields another writer stored, e.g. Takeout watch times on history items
    if not merge_with_stored(conn, item):
        return 0
    metadata_json = dump_metadata(item.metadata) if item.metadata else None

    cursor = conn.execute(
        """
        INSERT INTO items (
            source_type, source_id, url, title, content,
            author, created_at, is_own_content, metadata
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(source_type, source_id) DO UPDATE SET
            content = excluded.content,
            title = excluded.title,
            author = excluded.author,
            metadata = excluded.metadata
        """,
        (
            item.source_type,
            item.source_id,
            item.url,
            item.title,
            item.content,
            item.author,
            item.created_at,
            item.is_own_content,
            metadata_json,
        ),
    )
    if item.activities:
        row = conn.execute(
            "SELECT id FROM items WHERE source_type = ? AND source_id = ?",
            (item.source_type, item.source_id),
        ).fetchone()
        record_activities(conn, row[0], item.activities)
    return 1 if cursor.rowcount > 0 else 0
