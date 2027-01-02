"""Tests for YouTube video extraction and transformation."""

import pytest
from lestash.models.item import ItemCreate
from lestash_youtube.source import (
    comment_to_item,
    extract_video_id,
    parse_iso8601_duration,
    subscription_to_item,
    video_to_item,
)


class TestExtractVideoId:
    """A YouTube link of any kind gives its video ID (#523)."""

    @pytest.mark.parametrize(
        "url",
        [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/watch?list=PL1&v=dQw4w9WgXcQ&t=3",
            "https://youtu.be/dQw4w9WgXcQ?si=abc",
            "https://youtube.com/shorts/dQw4w9WgXcQ?is=1qk90BgxFsmmSYZO",
            "https://www.youtube.com/live/dQw4w9WgXcQ?feature=share",
            "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
            "youtube.com/shorts/dQw4w9WgXcQ",
            "  https://youtu.be/dQw4w9WgXcQ\n",
            "dQw4w9WgXcQ",
        ],
    )
    def test_finds_the_id(self, url):
        assert extract_video_id(url) == "dQw4w9WgXcQ"

    @pytest.mark.parametrize(
        "url",
        [
            "https://example.com",
            "https://example.com/shorts/dQw4w9WgXcQ",
            "https://example.com/?u=https://youtube.com/shorts/dQw4w9WgXcQ",
            "https://example.com/watch?v=dQw4w9WgXcQ",
            "https://notyoutube.com/live/dQw4w9WgXcQ",
            "",
            "short",
        ],
    )
    def test_other_links_have_none(self, url):
        assert extract_video_id(url) is None


class TestParseIso8601Duration:
    """Test ISO 8601 duration parsing."""

    def test_parses_hours_minutes_seconds(self):
        """Should parse full duration with hours, minutes, and seconds."""
        result = parse_iso8601_duration("PT1H30M45S")
        assert result == 1 * 3600 + 30 * 60 + 45

    def test_parses_minutes_and_seconds(self):
        """Should parse duration with minutes and seconds."""
        result = parse_iso8601_duration("PT4M35S")
        assert result == 4 * 60 + 35

    def test_parses_seconds_only(self):
        """Should parse duration with only seconds."""
        result = parse_iso8601_duration("PT59S")
        assert result == 59

    def test_parses_minutes_only(self):
        """Should parse duration with only minutes."""
        result = parse_iso8601_duration("PT10M")
        assert result == 10 * 60

    def test_parses_hours_only(self):
        """Should parse duration with only hours."""
        result = parse_iso8601_duration("PT2H")
        assert result == 2 * 3600

    def test_parses_hours_and_seconds(self):
        """Should parse duration with hours and seconds, no minutes."""
        result = parse_iso8601_duration("PT1H30S")
        assert result == 1 * 3600 + 30

    def test_returns_none_for_none_input(self):
        """Should return None for None input."""
        result = parse_iso8601_duration(None)
        assert result is None

    def test_returns_none_for_empty_string(self):
        """Should return None for empty string."""
        result = parse_iso8601_duration("")
        assert result is None

    def test_returns_none_for_invalid_format(self):
        """Should return None for invalid duration format."""
        result = parse_iso8601_duration("invalid")
        assert result is None

    def test_returns_none_for_missing_pt_prefix(self):
        """Should return None when PT prefix is missing."""
        result = parse_iso8601_duration("1H30M")
        assert result is None

    def test_parses_zero_duration(self):
        """Should handle zero seconds."""
        result = parse_iso8601_duration("PT0S")
        assert result == 0


class TestVideoToItem:
    """Test video data to ItemCreate conversion."""

    def test_converts_basic_video(self, youtube_video_factory):
        """Should convert video data to ItemCreate with correct fields."""
        video = youtube_video_factory(
            video_id="abc123",
            title="My Test Video",
            description="This is a test video description",
            channel_title="Test Channel",
        )

        item = video_to_item(video, "liked")

        assert isinstance(item, ItemCreate)
        assert item.source_type == "youtube"
        assert item.source_id == "history:abc123"  # one item per video (#368)
        assert item.title == "My Test Video"
        assert item.content == "This is a test video description"
        assert item.author == "Test Channel"

    def test_builds_youtube_url(self, youtube_video_factory):
        """Should construct YouTube watch URL from video ID."""
        video = youtube_video_factory(video_id="dQw4w9WgXcQ")

        item = video_to_item(video, "liked")

        assert item.url == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

    def test_uses_liked_at_as_created_at(self, youtube_video_factory):
        """Should use liked_at timestamp as item created_at for liked videos."""
        video = youtube_video_factory(
            published_at="2015-01-15T10:30:45Z",  # Video published 10 years ago
            liked_at="2026-01-20T14:00:00Z",  # Liked today
        )

        item = video_to_item(video, "liked")

        # created_at should be when user liked the video, not when it was published
        assert item.created_at is not None
        assert item.created_at.year == 2026
        assert item.created_at.month == 1
        assert item.created_at.day == 20
        assert item.created_at.hour == 14

    def test_stores_published_at_in_metadata(self, youtube_video_factory):
        """Should store original video publish date in metadata."""
        video = youtube_video_factory(
            published_at="2015-06-15T12:00:00Z",
            liked_at="2026-01-20T14:00:00Z",
        )

        item = video_to_item(video, "liked")

        assert item.metadata["published_at"] == "2015-06-15T12:00:00Z"
        assert item.metadata["liked_at"] == "2026-01-20T14:00:00Z"

    def test_falls_back_to_published_at_if_no_liked_at(self, youtube_video_factory):
        """Should fall back to published_at if liked_at is not available."""
        video = youtube_video_factory(published_at="2025-01-15T10:30:45Z")
        video.pop("liked_at")  # Remove liked_at

        item = video_to_item(video, "liked")

        assert item.created_at is not None
        assert item.created_at.year == 2025
        assert item.created_at.month == 1
        assert item.created_at.day == 15

    def test_sets_is_own_content_false(self, youtube_video_factory):
        """Should set is_own_content to False for liked/watched videos."""
        video = youtube_video_factory()

        item = video_to_item(video, "liked")

        assert item.is_own_content is False

    def test_a_like_is_an_activity_of_the_one_video_item(self, youtube_video_factory):
        """A liked video is the same history: item, with a liked activity (#368)."""
        video = youtube_video_factory()
        video["liked_at"] = "2026-01-20T14:00:00Z"

        liked_item = video_to_item(video, "liked")
        history_item = video_to_item(video, "history")

        assert liked_item.source_id == history_item.source_id == f"history:{video['id']}"
        assert liked_item.metadata["source_subtype"] == "history"
        assert [(a.verb, a.source) for a in liked_item.activities] == [("liked", "youtube")]
        assert liked_item.activities[0].occurred_at.isoformat() == "2026-01-20T14:00:00+00:00"
        assert history_item.activities is None

    def test_shared_subtype_and_note(self, youtube_video_factory):
        """Shared captures carry the subtype and a user note in metadata."""
        video = youtube_video_factory()
        video["liked_at"] = None
        video["watched_at"] = None

        item = video_to_item(video, "shared", note="great explainer")

        assert item.source_id == f"history:{video['id']}"
        assert item.metadata["source_subtype"] == "history"
        assert item.activities is None  # the share path records its own saved time
        assert item.metadata["notes"] == "great explainer"
        # No action timestamp -> created_at falls back to published_at.
        assert item.created_at is not None
        assert item.created_at.year == 2025

    def test_no_note_omits_notes_key(self, youtube_video_factory):
        """Without a note, metadata has no notes key."""
        item = video_to_item(youtube_video_factory(), "shared")

        assert "notes" not in item.metadata

    def test_stores_duration_in_metadata(self, youtube_video_factory):
        """Should store duration in both seconds and ISO format."""
        video = youtube_video_factory(duration="PT1H23M45S")

        item = video_to_item(video, "liked")

        assert item.metadata["duration_seconds"] == 1 * 3600 + 23 * 60 + 45
        assert item.metadata["duration_iso"] == "PT1H23M45S"

    def test_leaves_counts_out_of_metadata(self, youtube_video_factory):
        """Counts change on every sync, so they are not stored (#413)."""
        video = youtube_video_factory(
            view_count="1000000",
            like_count="50000",
            comment_count="5000",
        )

        item = video_to_item(video, "liked")

        for key in ("view_count", "like_count", "comment_count"):
            assert key not in item.metadata

    def test_same_video_with_new_counts_gives_same_item(self, youtube_video_factory):
        """A video whose counts moved yields an identical item (#413)."""
        before = video_to_item(youtube_video_factory(view_count="10"), "history")
        after = video_to_item(youtube_video_factory(view_count="11"), "history")

        assert before == after

    def test_stores_channel_info_in_metadata(self, youtube_video_factory):
        """Should store channel ID and title in metadata."""
        video = youtube_video_factory(
            channel_id="UC_test_channel",
            channel_title="My Channel",
        )

        item = video_to_item(video, "liked")

        assert item.metadata["channel_id"] == "UC_test_channel"
        assert item.metadata["channel_title"] == "My Channel"

    def test_stores_thumbnail_url(self, youtube_video_factory):
        """Should store best available thumbnail URL."""
        video = youtube_video_factory(
            thumbnails={
                "default": {"url": "https://example.com/default.jpg"},
                "high": {"url": "https://example.com/high.jpg"},
            }
        )

        item = video_to_item(video, "liked")

        assert item.metadata["thumbnail_url"] == "https://example.com/high.jpg"

    def test_prefers_maxres_thumbnail(self, youtube_video_factory):
        """Should prefer maxres thumbnail when available."""
        video = youtube_video_factory(
            thumbnails={
                "default": {"url": "https://example.com/default.jpg"},
                "high": {"url": "https://example.com/high.jpg"},
                "maxres": {"url": "https://example.com/maxres.jpg"},
            }
        )

        item = video_to_item(video, "liked")

        assert item.metadata["thumbnail_url"] == "https://example.com/maxres.jpg"

    def test_stores_tags_in_metadata(self, youtube_video_factory):
        """Should store video tags."""
        video = youtube_video_factory(tags=["python", "tutorial", "coding"])

        item = video_to_item(video, "liked")

        assert item.metadata["tags"] == ["python", "tutorial", "coding"]

    def test_stores_definition_in_metadata(self, youtube_video_factory):
        """Should store video definition (hd/sd)."""
        video = youtube_video_factory(definition="hd")

        item = video_to_item(video, "liked")

        assert item.metadata["definition"] == "hd"

    def test_stores_category_id(self, youtube_video_factory):
        """Should store YouTube category ID."""
        video = youtube_video_factory(category_id="28")

        item = video_to_item(video, "liked")

        assert item.metadata["category_id"] == "28"


class TestVideoToItemHistorySpecific:
    """Test history-specific video conversion."""

    def test_stores_watched_at_timestamp(self, youtube_history_video_factory):
        """Should store watched_at timestamp for history videos."""
        video = youtube_history_video_factory(watched_at="2025-01-20T19:30:00Z")

        item = video_to_item(video, "history")

        assert item.metadata["watched_at"] == "2025-01-20T19:30:00Z"

    def test_uses_history_source_id_prefix(self, youtube_history_video_factory):
        """Should use history prefix in source_id."""
        video = youtube_history_video_factory(video_id="hist_vid_123")

        item = video_to_item(video, "history")

        assert item.source_id == "history:hist_vid_123"


class TestVideoToItemEdgeCases:
    """Test edge cases in video conversion."""

    def test_handles_missing_description(self, youtube_video_factory):
        """Should handle videos without description."""
        video = youtube_video_factory()
        video["description"] = None

        item = video_to_item(video, "liked")

        assert item.content == ""

    def test_handles_empty_description(self, youtube_video_factory):
        """Should handle empty description string."""
        video = youtube_video_factory(description="")

        item = video_to_item(video, "liked")

        assert item.content == ""

    def test_handles_missing_duration(self, youtube_video_factory):
        """Should handle missing duration gracefully."""
        video = youtube_video_factory()
        video["duration"] = None

        item = video_to_item(video, "liked")

        assert item.metadata["duration_seconds"] is None
        assert item.metadata["duration_iso"] is None

    def test_handles_missing_thumbnails(self, youtube_video_factory):
        """Should handle missing thumbnails."""
        video = youtube_video_factory(thumbnails={})

        item = video_to_item(video, "liked")

        assert item.metadata["thumbnail_url"] is None

    def test_handles_invalid_timestamp(self, youtube_video_factory):
        """Should handle invalid timestamp gracefully."""
        video = youtube_video_factory(
            published_at="invalid-date",
            liked_at="also-invalid",
        )

        item = video_to_item(video, "liked")

        assert item.created_at is None

    def test_handles_missing_video_id(self, youtube_video_factory):
        """Should handle missing video ID."""
        video = youtube_video_factory()
        video["id"] = None

        item = video_to_item(video, "liked")

        assert item.url is None
        assert item.source_id == "history:None"


class TestSubscriptionToItem:
    """Test subscription data to ItemCreate conversion."""

    def test_converts_basic_subscription(self, youtube_subscription_factory):
        """Should convert subscription data to ItemCreate."""
        sub = youtube_subscription_factory(
            channel_id="UC_test_channel",
            title="My Favorite Channel",
            description="Great content about testing",
        )

        item = subscription_to_item(sub)

        assert isinstance(item, ItemCreate)
        assert item.source_type == "youtube"
        assert item.source_id == "subscription:UC_test_channel"
        assert item.title == "My Favorite Channel"
        assert item.content == "Great content about testing"
        assert item.author == "My Favorite Channel"

    def test_builds_channel_url(self, youtube_subscription_factory):
        """Should construct YouTube channel URL."""
        sub = youtube_subscription_factory(channel_id="UC_abc123")

        item = subscription_to_item(sub)

        assert item.url == "https://www.youtube.com/channel/UC_abc123"

    def test_sets_source_subtype(self, youtube_subscription_factory):
        """Should set source_subtype to subscription."""
        sub = youtube_subscription_factory()

        item = subscription_to_item(sub)

        assert item.metadata["source_subtype"] == "subscription"

    def test_stores_subscription_id(self, youtube_subscription_factory):
        """Should store subscription ID in metadata."""
        sub = youtube_subscription_factory(subscription_id="sub_xyz789")

        item = subscription_to_item(sub)

        assert item.metadata["subscription_id"] == "sub_xyz789"

    def test_stores_thumbnail_url(self, youtube_subscription_factory):
        """Should store channel thumbnail URL."""
        sub = youtube_subscription_factory(
            thumbnails={"high": {"url": "https://example.com/channel_thumb.jpg"}}
        )

        item = subscription_to_item(sub)

        assert item.metadata["thumbnail_url"] == "https://example.com/channel_thumb.jpg"

    def test_parses_subscription_date(self, youtube_subscription_factory):
        """Should parse subscription timestamp."""
        sub = youtube_subscription_factory(published_at="2024-06-15T08:00:00Z")

        item = subscription_to_item(sub)

        assert item.created_at is not None
        assert item.created_at.year == 2024
        assert item.created_at.month == 6

    def test_sets_is_own_content_false(self, youtube_subscription_factory):
        """Should set is_own_content to False."""
        sub = youtube_subscription_factory()

        item = subscription_to_item(sub)

        assert item.is_own_content is False

    def test_handles_missing_description(self, youtube_subscription_factory):
        """Should handle missing description."""
        sub = youtube_subscription_factory()
        sub["description"] = None

        item = subscription_to_item(sub)

        assert item.content == ""


class TestCommentToItem:
    """Tests for comment_to_item."""

    def test_leaves_counts_out_of_metadata(self):
        """Comment like and reply counts are not stored (#413)."""
        comment = {"id": "c1", "text": "hi", "like_count": 3, "reply_count": 1}

        item = comment_to_item(comment, "vid1", "A video")

        assert "like_count" not in item.metadata
        assert "reply_count" not in item.metadata
