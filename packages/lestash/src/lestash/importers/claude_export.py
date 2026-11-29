"""Parse a Claude data export ZIP (claude.ai: Settings → Privacy → Export data) (#88).

- conversations.json: a `claude` item per conversation, with its messages as children.
- projects: a `claude-project` item per project, with its documents as children.
- memories.json: `claude-memory` items, the account's memory and each project's.

Two layouts:
- One ZIP holding conversations.json, users.json, projects.json and memories.json
  (the export until 2026).
- A manifest of ZIPs, one per part (from November 2026): `conversations-000.zip` holds
  conversations.json alone; `projects-000.zip` holds `projects/<uuid>.json`, one project
  each. The other parts import nothing here and say why: `light_metadata` (account and
  login history), `frames` and `artifact_data` (Artifacts, #437) and `claude_code_cloud`
  (routines, #439).

Items keep the source ids and fields the first import of an export stored, so a newer
export updates those items rather than adding copies.

A message's text is its `text` blocks, joined as Claude joins them. Its blocks as the
export gives them (text, thinking, tool use and results) go to the file store, one JSON
file per message, named by its SHA-256 (#443): ``store_content_blocks`` puts them there
before the import writes, and the item's metadata names the file. A message with no
text, only thinking or tool use, is kept too, so replies that follow it stay in order.
"""

import contextlib
import io
import json
import logging
import re
import zipfile
from datetime import UTC, datetime

from lestash.core.blobs import Blob, BlobStore
from lestash.models.item import ItemCreate

logger = logging.getLogger(__name__)

# A conversation with no summary shows the start of its first message
SUMMARY_CHARS = 200
# A message you sent is titled by its start
TITLE_CHARS = 80
EMPTY_CONVERSATION = "(empty conversation)"
# A message with thinking or tool use only
NO_TEXT = "(no text)"
# Until store_content_blocks swaps them for the file they're stored in
BLOCKS_KEY = "_content_blocks"
CONTENT_BLOCKS_TYPE = "application/json"
NO_DESCRIPTION = "(no description)"
PROMPT_HEADING = "\n\n---\n\n**Prompt template:**\n"


PROJECT_FILE = re.compile(r"^projects/[^/]+\.json$")
# The single-ZIP export's files; an empty one holds these and nothing else
LIST_FILES = frozenset({"conversations.json", "projects.json", "memories.json"})
EXPORT_FILES = LIST_FILES | {"users.json"}
ARTIFACT_FILE = re.compile(r"^artifacts/[^/]+/(artifact\.json|data/documents\.json)$")


class NothingToImport(ValueError):
    """A part of a Claude export that LeStash reads nothing from (yet)."""


def detect_claude_zip(names: list[str]) -> bool:
    """Whether the ZIP may be a Claude export, or a part of one, by its file names.

    Only the export as Claude delivers it is read: files where Claude puts them, from the
    ZIP's root. A re-packed export is not handled, by choice (Matt, 28 Nov 2026, #88).

    ``parse_claude_zip`` then checks the content, so a ZIP of the same names from
    elsewhere (a ChatGPT export's conversations.json) is left to the other importers.
    """
    found = set(names)
    return bool(
        found & {"conversations.json", "projects.json", "memories.json", "login_history.json"}
        or "claude_code_cloud/routines.json" in found
        or any(PROJECT_FILE.match(n) or ARTIFACT_FILE.match(n) for n in found)
    )


def parse_claude_zip(zf: zipfile.ZipFile) -> list[ItemCreate] | None:
    """Every conversation, project and memory in the export, parents before children.

    Each file is taken only if it has Claude's shape. None if nothing in the ZIP does,
    so the other importers can try it. Raises NothingToImport for a part of a Claude
    export LeStash reads nothing from.
    """
    names = set(zf.namelist())
    conversations = [
        c
        for c in (_read_list(zf, "conversations.json") if "conversations.json" in names else [])
        # A ChatGPT export's conversations have a `mapping`, not `chat_messages`
        if "uuid" in c and "chat_messages" in c
    ]
    projects = _read_list(zf, "projects.json") if "projects.json" in names else []
    projects += [
        p for name in sorted(filter(PROJECT_FILE.match, names)) if (p := _read_dict(zf, name))
    ]
    projects = [p for p in projects if "uuid" in p and "docs" in p]
    memories = [
        m
        for m in (_read_list(zf, "memories.json") if "memories.json" in names else [])
        if "conversations_memory" in m or "project_memories" in m
    ]
    if not (conversations or projects or memories):
        if names <= EXPORT_FILES and any(_read_json(zf, n) == [] for n in names & LIST_FILES):
            return []  # an empty export: imported, with nothing in it
        why = _not_imported(zf, names)
        if why:
            raise NothingToImport(why)
        return None

    items: list[ItemCreate] = []
    for conversation in conversations:
        items.extend(_conversation(conversation))
    for project in projects:
        items.extend(_project(project))
    for memory in memories:
        items.extend(_memories(memory))
    return items


def _not_imported(zf: zipfile.ZipFile, names: set[str]) -> str | None:
    """Why a part of a split Claude export imports nothing, if it is one."""
    if "users.json" in names and "login_history.json" in names:
        history = _read_dict(zf, "login_history.json")
        if history is not None and "login_events" in history:
            return (
                "This part of the Claude export holds account details and login history"
                " only; nothing in it is imported."
            )
    artifact = next((n for n in sorted(names) if ARTIFACT_FILE.match(n)), None)
    if artifact:
        data = _read_dict(zf, artifact) or {}
        if {"versions", "active_version"} <= data.keys() or "documents" in data:
            return "Artifacts from the Claude export aren't imported yet (#437)."
    if "claude_code_cloud/routines.json" in names:
        routines = _read_dict(zf, "claude_code_cloud/routines.json")
        if routines is not None and "claude_code_cloud" in routines:
            return "Claude Code routines from the Claude export aren't imported yet (#439)."
    return None


def _read_json(zf: zipfile.ZipFile, name: str) -> object:
    try:
        return json.loads(zf.read(name))
    except (json.JSONDecodeError, UnicodeDecodeError, KeyError):
        logger.warning("Could not read %s in the Claude export", name)
        return None


def _read_list(zf: zipfile.ZipFile, name: str) -> list[dict]:
    data = _read_json(zf, name)
    if not isinstance(data, list):
        if data is not None:
            logger.warning("%s in the Claude export is not a list", name)
        return []
    return [entry for entry in data if isinstance(entry, dict)]


def _read_dict(zf: zipfile.ZipFile, name: str) -> dict | None:
    data = _read_json(zf, name)
    return data if isinstance(data, dict) else None


def _when(value: object) -> datetime | None:
    if not value:
        return None
    with contextlib.suppress(ValueError, TypeError):
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return None


def _blocks(message: dict) -> list[dict] | None:
    """The message's content blocks; None for an export that has none."""
    blocks = message.get("content")
    if not isinstance(blocks, list):
        return None
    return [b for b in blocks if isinstance(b, dict)]


def _text(message: dict) -> str:
    """The message's `text` blocks. Adjacent ones are joined with nothing between them, as
    Claude joins them; text after thinking or a tool call starts a new paragraph, where
    Claude's own rendering put a placeholder, so the sentences don't run together.

    The export's `text` field also holds the thinking, unmarked, and a placeholder for
    each tool call, so it is used only when a message has no blocks.
    """
    blocks = _blocks(message)
    if not blocks:
        return message.get("text") or ""
    parts: list[str] = []
    after_other = False
    for block in blocks:
        if block.get("type") != "text":
            after_other = True
            continue
        text = block.get("text") or ""
        if parts and after_other and text:
            parts.append("\n\n")
        if text:
            parts.append(text)
            after_other = False
    return "".join(parts)


def _conversation(conversation: dict) -> list[ItemCreate]:
    uuid = conversation.get("uuid")
    if not uuid:
        logger.warning("Skipping a Claude conversation with no uuid")
        return []
    messages = [m for m in conversation.get("chat_messages") or [] if isinstance(m, dict)]
    children = [child for m in messages if (child := _message(m, uuid))]
    first = next((t for m in messages if (t := _text(m)).strip()), "")
    parent = ItemCreate(
        source_type="claude",
        source_id=uuid,
        title=conversation.get("name"),  # an untitled one is stored with an empty title
        content=conversation.get("summary") or first[:SUMMARY_CHARS] or EMPTY_CONVERSATION,
        created_at=_when(conversation.get("created_at")),
        is_own_content=True,
        metadata={
            "source": "export",
            "message_count": len(messages),
            "has_attachments": any(m.get("attachments") for m in messages),
            "has_files": any(m.get("files") for m in messages),
        },
    )
    if conversation.get("updated_at"):
        assert parent.metadata is not None
        parent.metadata["updated_at"] = conversation["updated_at"]
    return [parent, *children]


def _message(message: dict, conversation_uuid: str) -> ItemCreate | None:
    uuid = message.get("uuid")
    if not uuid:
        return None
    text = _text(message)
    sender = message.get("sender") or "unknown"
    own = sender == "human"
    metadata: dict[str, object] = {"sender": sender, "_parent_source_id": conversation_uuid}
    # The message it follows: a conversation with branches has several replies to one
    # message. The export's root marker is kept as given.
    if message.get("parent_message_uuid"):
        metadata["parent_message_uuid"] = message["parent_message_uuid"]
    if message.get("updated_at"):
        metadata["updated_at"] = message["updated_at"]
    blocks = _blocks(message)
    if blocks:
        metadata[BLOCKS_KEY] = blocks
    attachments = [a for a in message.get("attachments") or [] if isinstance(a, dict)]
    if attachments:
        metadata["attachments"] = [
            {
                key: a.get(key)
                for key in ("file_name", "file_size", "file_type", "extracted_content")
            }
            for a in attachments
        ]
    files = [f.get("file_name") for f in message.get("files") or [] if isinstance(f, dict)]
    if files:
        metadata["files"] = files
    title = None
    if own and text.strip():
        title = text[:TITLE_CHARS] + ("..." if len(text) > TITLE_CHARS else "")
    return ItemCreate(
        source_type="claude",
        source_id=uuid,
        title=title,
        content=text if text.strip() else NO_TEXT,
        created_at=_when(message.get("created_at")),
        is_own_content=own,
        metadata=metadata,
    )


def _project(project: dict) -> list[ItemCreate]:
    uuid = project.get("uuid")
    if not uuid:
        logger.warning("Skipping a Claude project with no uuid")
        return []
    docs = [d for d in project.get("docs") or [] if isinstance(d, dict)]
    content = project.get("description") or ""
    if project.get("prompt_template"):
        content += PROMPT_HEADING + project["prompt_template"]
    content = content or NO_DESCRIPTION
    items = [
        ItemCreate(
            source_type="claude-project",
            source_id=uuid,
            title=project.get("name") or None,
            content=content,
            created_at=_when(project.get("created_at")),
            is_own_content=True,
            metadata={
                "source": "export",
                "doc_count": len(docs),
                "is_private": project.get("is_private"),
            },
        )
    ]
    for doc in docs:
        if not doc.get("uuid") or not (doc.get("content") or "").strip():
            continue
        items.append(
            ItemCreate(
                source_type="claude-project",
                source_id=doc["uuid"],
                title=doc.get("filename") or None,
                content=doc["content"],
                created_at=_when(doc.get("created_at")),
                is_own_content=True,
                metadata={"source": "export", "type": "doc", "_parent_source_id": uuid},
            )
        )
    return items


def _memories(memory: dict) -> list[ItemCreate]:
    """Memories carry no date, so they are dated when imported."""
    now = datetime.now(UTC)
    items = []
    account = memory.get("conversations_memory")
    if isinstance(account, str) and account.strip():
        items.append(
            ItemCreate(
                source_type="claude-memory",
                source_id="conversations-memory",
                title="Conversation Memory",
                content=account,
                created_at=now,
                is_own_content=True,
                metadata={"source": "export", "type": "conversations"},
            )
        )
    projects = memory.get("project_memories")
    for project_uuid, text in (projects if isinstance(projects, dict) else {}).items():
        if not isinstance(text, str) or not text.strip():
            continue
        items.append(
            ItemCreate(
                source_type="claude-memory",
                source_id=f"project-memory-{project_uuid}",
                title=f"Project Memory ({project_uuid[:8]}...)",
                content=text,
                created_at=now,
                is_own_content=True,
                metadata={"source": "export", "type": "project", "project_uuid": project_uuid},
            )
        )
    return items


def store_content_blocks(items: list[ItemCreate], store: BlobStore) -> list[Blob]:
    """Put each message's content blocks in the file store, and name the file in its
    metadata: ``content_blocks`` with its sha256, size and number of blocks.

    Run before the import writes: it is file work. The JSON is written the same way each
    time, so the same blocks are the same file, and a newer export changes the item only
    where its blocks changed. Returns the files, for the caller to record.
    """
    stored: list[Blob] = []
    for item in items:
        if not item.metadata or BLOCKS_KEY not in item.metadata:
            continue
        blocks = item.metadata.pop(BLOCKS_KEY)
        if not isinstance(blocks, list):
            logger.warning("Skipping content blocks that are not a list: %s", item.source_id)
            continue
        # ASCII, so any text encodes: a block can hold a lone surrogate, which UTF-8 can't
        data = json.dumps(blocks, sort_keys=True, separators=(",", ":"))
        blob = store.put_stream(io.BytesIO(data.encode()))
        item.metadata["content_blocks"] = {
            "sha256": blob.sha256,
            "size": blob.size,
            "count": len(blocks),
        }
        stored.append(blob)
    return stored
