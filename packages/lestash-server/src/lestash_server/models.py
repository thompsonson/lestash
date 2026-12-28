"""Pydantic response models for the API."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class MediaResponse(BaseModel):
    """Media attachment for API responses."""

    id: int
    media_type: str
    url: str | None = None
    serve_url: str
    alt_text: str | None = None
    position: int = 0
    available: bool = False
    mime_type: str | None = None
    version: int = 1
    superseded_at: str | None = None  # set on an older version, kept (#217)


class ItemResponse(BaseModel):
    """Enriched item for API responses."""

    id: int
    source_type: str
    source_id: str | None = None
    url: str | None = None
    title: str | None = None
    content: str
    author: str | None = None
    created_at: datetime | None = None
    fetched_at: datetime
    is_own_content: bool = False
    metadata: dict[str, Any] | None = None
    parent_id: int | None = None
    held: bool = True  # False for a stub, known by its address only
    copies: int = 0  # a stub's copies kept under it: pasted text, screenshots (#322)
    # Enriched fields
    subtype: str
    author_display: str
    actor_display: str
    preview: str
    tags: list[str] = []
    child_count: int = 0
    reaction_count: int = 0  # children that are reactions, shown as one line
    # What the item is (core/kinds.py): "book", its label "Book", and a finer label
    # within the kind where one exists ("Audio overview" for a generated artifact)
    kind: str = "document"
    kind_label: str = "Document"
    kind_detail: str | None = None
    # The item this one is part of, for "up" links and "on <title>" lines
    parent_title: str | None = None
    parent_kind: str | None = None
    # Who it is by, as a person: "by Matt" for you, linking to /people/<by_id>
    by_id: int | None = None
    by_name: str | None = None
    by_self: bool = False
    media: list[MediaResponse] = []
    # Search only: the part that matched (a chat's round, a post's comment, a book's
    # highlight), when the result is the item it is part of (#221)
    match_id: int | None = None
    match_label: str | None = None


class KindFacet(BaseModel):
    """How many results are of one kind, for search's kind chips."""

    kind: str
    label: str  # plural: "Chats"
    count: int


class AttachSuggestions(BaseModel):
    """Items to offer before you search, when attaching something to one (#324)."""

    same_link: list[ItemResponse]  # items that hold or stand for the shared link
    worked_on: list[ItemResponse]  # items you added notes, shares or edits to lately


class ItemListResponse(BaseModel):
    """Paginated item list."""

    items: list[ItemResponse]
    total: int
    limit: int
    offset: int
    # Search only: the kinds among what it found before any kind filter
    facets: list[KindFacet] | None = None


class SourceResponse(BaseModel):
    """Source plugin status."""

    name: str
    description: str
    enabled: bool
    last_sync: str | None = None


class ImportReminder(BaseModel):
    """A manual import: how long since you last ran it, and whether it's due (#403)."""

    key: str
    label: str
    note: str | None = None
    how: str | None = None  # "upload", "drive", a CLI command, or None: can't be read yet
    sync: str | None = None  # for "drive": the source whose sync reads it
    export_url: str | None = None
    last_import: str | None = None  # UTC, ISO 8601
    days: int | None = None  # whole days since; None if never
    aim_days: int  # 0: never remind
    default_aim_days: int
    snoozed_until: str | None = None
    due: bool


class FailingSyncEntry(BaseModel):
    """A source whose recent syncs all failed."""

    source: str
    failed_runs: int
    last_error: str | None = None
    last_ok: str | None = None  # UTC, ISO 8601


class ImportRemindersResponse(BaseModel):
    imports: list[ImportReminder]
    failing: list[FailingSyncEntry]


class ImportAimRequest(BaseModel):
    aim_days: int | None = Field(None, ge=0, le=365)  # None: back to the default


class ImportSnoozeRequest(BaseModel):
    days: int = Field(7, ge=0, le=90)  # 0 ends a snooze


class SyncLogEntry(BaseModel):
    """A single sync log entry."""

    id: int | None = None
    source_type: str
    started_at: str | None = None
    completed_at: str | None = None
    status: str
    items_added: int = 0
    items_updated: int = 0
    error_message: str | None = None


class ProfileResponse(BaseModel):
    """Person profile."""

    urn: str
    profile_url: str | None = None
    display_name: str | None = None
    source: str | None = None


class StatsResponse(BaseModel):
    """Knowledge base statistics."""

    total_items: int
    sources: dict[str, int]
    own_content: int
    date_range: dict[str, str | None]
    last_syncs: dict[str, str | None]


class CopyCreateRequest(BaseModel):
    """The pasted text of a stub's post, kept under it (#322). A screenshot goes to
    /copies/screenshot, with its file."""

    content: str = ""


class ItemCreateRequest(BaseModel):
    """Request body for creating a single item."""

    source_type: str
    source_id: str | None = None
    url: str | None = None
    title: str | None = None
    content: str
    author: str | None = None
    created_at: datetime | None = None
    is_own_content: bool = True
    metadata: dict[str, Any] | None = None
    parent_id: int | None = None


_UNSET = object()


class ItemPatchRequest(BaseModel):
    """Request body for partially updating an item."""

    model_config = {"arbitrary_types_allowed": True}

    title: str | None | object = _UNSET
    content: str | None = None
    parent_id: int | None | object = _UNSET


class HistoryVersion(BaseModel):
    """One version snapshot in an item's history (list view)."""

    id: int
    changed_at: datetime
    change_reason: str | None
    change_type: str | None
    title_old: str | None
    content_preview: str | None
    parent_id_old: int | None


class HistoryVersionDetail(BaseModel):
    """Full snapshot of a single version (detail view)."""

    id: int
    item_id: int
    changed_at: datetime
    change_reason: str | None
    change_type: str | None
    title_old: str | None
    content_old: str | None
    author_old: str | None
    url_old: str | None
    metadata_old: dict[str, Any] | None
    is_own_content_old: bool | None
    parent_id_old: int | None


class HistoryListResponse(BaseModel):
    versions: list[HistoryVersion]


class Activity(BaseModel):
    """Something done to an item at a time: watched, searched, prompted, ..."""

    id: int
    verb: str
    occurred_at: datetime
    source: str
    context_id: int | None = None
    details: dict[str, Any] | None = None
    actor_id: int | None = None  # the person who did it; None is you
    actor: str | None = None  # their name


class ActivityListResponse(BaseModel):
    """An item's activities, newest first; ``total`` counts them all."""

    activities: list[Activity]
    total: int


class PersonAccount(BaseModel):
    """One of a person's accounts: a channel, a member profile, an address."""

    platform: str
    identifier: str
    url: str | None = None


class AgentPerson(BaseModel):
    id: int
    name: str
    kind: str  # person, organization, group, software
    is_self: bool = False


class ItemAgent(BaseModel):
    """Who took part in an item, and how: author, creator, narrator, ..."""

    role: str
    position: int | None = None
    person: AgentPerson
    accounts: list[PersonAccount]


class ItemAgentListResponse(BaseModel):
    agents: list[ItemAgent]


class LinkedItem(BaseModel):
    """The item at the other end of a link."""

    id: int
    source_type: str
    title: str | None = None
    url: str | None = None
    preview: str | None = None  # the start of its text, whitespace folded


class ItemLink(BaseModel):
    """A typed link: ``outgoing`` from this item to ``item``, or ``incoming`` from it."""

    direction: Literal["outgoing", "incoming"]
    kind: str  # references, syndication, revision_of, ...
    evidence: str | None = None
    origin: str
    item: LinkedItem


class ItemLinkListResponse(BaseModel):
    """An item's confirmed links, both directions."""

    links: list[ItemLink]


class RelatedSuggestion(BaseModel):
    """An item from another source whose vector is close to this one's (#219)."""

    item: ItemResponse
    score: float  # cosine similarity of the two vectors


class RelatedSuggestionsResponse(BaseModel):
    """An item's suggested related items, best first, and the ones you confirmed."""

    suggestions: list[RelatedSuggestion]
    confirmed: list[ItemResponse] = []  # latest decision first (#424)


class RelatedDecision(BaseModel):
    """Confirm or reject that two items are related."""

    status: Literal["confirmed", "rejected"]


class ItemVersionLink(BaseModel):
    """Make this item the next version of ``older_id`` (a ``revision_of`` link, #338)."""

    older_id: int


class ItemVersion(BaseModel):
    """One version of a document."""

    id: int
    source_type: str
    title: str | None = None
    created_at: str | None = None


class ItemKobo(BaseModel):
    """Where an item stands on the Kobo (#338)."""

    wanted: bool  # marked on its own, or in a collection shown on the Kobo
    marked: bool  # you asked for it on its own
    collections: list[str]  # collections shown on the Kobo that hold it
    newest_id: int  # the version that goes: the newest
    on: bool  # the newest version is on the Kobo
    path: str | None = None  # the copy LeStash made, from the Kobo's root
    copied_at: str | None = None
    error: str | None = None
    notes: int = 0  # notes drawn on it or its Kobo copies, not erased
    text: str  # "On the Kobo", "For the Kobo, copied at the next plug-in", ...


class ItemKoboSwitch(BaseModel):
    """Ask for an item on the Kobo on its own, or stop asking."""

    wanted: bool


class ItemVersionsResponse(BaseModel):
    """Every version of an item's document, newest first, the item included."""

    versions: list[ItemVersion]


class CollectionCreate(BaseModel):
    """Request to create a collection."""

    name: str
    description: str | None = None


class CollectionKobo(BaseModel):
    """Whether a collection is shown on the Kobo, and how far the Kobo is from it (#315)."""

    shown: bool
    on_kobo: int = 0
    list_changes: int = 0
    to_copy: int = 0
    copied: int = 0
    status: str = ""  # "19 on the Kobo · 2 to change on the Kobo's list · 3 to copy ..."
    last_written: str | None = None
    error: str | None = None


class CollectionResponse(BaseModel):
    """Collection summary."""

    id: int
    name: str
    description: str | None = None
    item_count: int = 0
    created_at: datetime | None = None
    kobo: CollectionKobo | None = None  # None: never shown on the Kobo


class CollectionDetailResponse(BaseModel):
    """Collection with its items, in reading order (#317)."""

    id: int
    name: str
    description: str | None = None
    items: list[ItemResponse]
    created_at: datetime | None = None
    kobo: CollectionKobo | None = None


class CollectionItemAdd(BaseModel):
    """Request to add an item to a collection, at the end of its reading order."""

    item_id: int
    note: str | None = None


class CollectionItemMove(BaseModel):
    """Request to move an item in a collection's reading order; 1 is first."""

    position: int = Field(ge=1)


class CollectionKoboSwitch(BaseModel):
    """Show a collection on the Kobo, or take it off, at the next plug-in."""

    shown: bool


class ImportResponse(BaseModel):
    """Response from file import."""

    status: str
    source_type: str
    items_added: int
    items_updated: int
    errors: list[str]
    # A single page or file: the item that holds it, and 1 if it was held already
    item_id: int | None = None
    items_held: int = 0


class DriveImportRequest(BaseModel):
    """Request to import files from Google Drive."""

    file_ids: list[str]


class DriveSyncRequest(BaseModel):
    """Request to sync Google Drive files/folders with Docling conversion."""

    urls: list[str]
    # A single file goes under this item, and is saved now (+ Add → New link)
    parent_id: int | None = None


class DriveSyncResponse(BaseModel):
    """Response from Drive sync import."""

    status: str
    items_added: int
    items_skipped: int
    errors: list[str]
    # With parent_id: files already held, left where they were
    items_held: int = 0


class RefineRequest(BaseModel):
    """Request to refine a transcript via LLM."""

    text: str
    prompt: str | None = None
    model: str | None = None


class RefineResponse(BaseModel):
    """Response from LLM refinement."""

    refined_text: str
    model_used: str
    prompt_used: str


class TranscribeRequest(BaseModel):
    """Request options for audio transcription."""

    model: str = "base.en"
    title: str | None = None


class SpeechModels(BaseModel):
    """The speech models a recording can be transcribed with, by name."""

    default: str
    models: list[str]
    used: list[str] = []  # those a recording already has a transcript from, if one was named


class TranscribeRecordingRequest(BaseModel):
    """The speech model to transcribe a kept recording with."""

    model: str


class TranscribeResponse(BaseModel):
    """Response from audio transcription."""

    text: str
    language: str
    duration_seconds: float
    model: str
    item_id: int
    title: str
    parent_id: int | None = None  # the item the note went under, if any
    transcript_id: int | None = None  # the transcript under a kept recording (item_id)


class TagInfo(BaseModel):
    """A tag with its usage count."""

    name: str
    count: int


class TagListResponse(BaseModel):
    """List of all tags."""

    tags: list[TagInfo]


class TagAddRequest(BaseModel):
    """Request to add a tag to an item."""

    name: str


class HealthResponse(BaseModel):
    """Server health check."""

    status: str = "ok"
    version: str
    items: int


# --- micro.blog publish (Wave 2a slice 3) ---


class MicroblogPublishRequest(BaseModel):
    """Payload to POST /api/microblog/publish.

    Mirrors `lestash.plugins.ComposeRequest` but as a Pydantic model so
    FastAPI validates the wire format. The route converts to ComposeRequest
    before handing to the publisher.
    """

    item_id: int
    title: str | None = None
    body: str
    image_url: str | None = None
    categories: list[str] = []
    visibility: Literal["public", "draft"] = "public"
    if_not_already_published: bool = False


class MicroblogPublishResponse(BaseModel):
    """Response from a successful publish — the canonical URL of the new post."""

    url: str
    target: Literal["microblog"] = "microblog"
