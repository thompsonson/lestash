"""Intentions: what you aim at, and the items and collections that serve it.

The rules are in lestash.core.intentions. There is no route to delete an intention:
intentions are never deleted.
"""

from typing import Literal

from fastapi import APIRouter, HTTPException
from lestash.core import intentions as core
from lestash.core.database import write_transaction
from lestash.core.intentions import IntentionError, Thing
from pydantic import BaseModel

from lestash_server.deps import get_db

router = APIRouter(prefix="/api/intentions", tags=["intentions"])

StateName = Literal["active", "faded", "realised", "discarded"]


class LinkResponse(BaseModel):
    item_id: int | None = None
    collection_id: int | None = None
    landmark: bool
    added_at: str
    title: str | None = None  # the item's title, or the collection's name


class IntentionResponse(BaseModel):
    id: int
    statement: str
    version: int
    stance: str
    state: StateName
    created_at: str
    updated_at: str
    links: list[LinkResponse]


class IntentionCreate(BaseModel):
    statement: str


class IntentionChange(BaseModel):
    """A new statement, a new state, or both; each saves the old record first."""

    statement: str | None = None
    state: StateName | None = None
    reason: str | None = None


class LinkSet(BaseModel):
    """Exactly one of item_id or collection_id. Only an item can be a landmark; leaving
    landmark out keeps an existing link's role."""

    item_id: int | None = None
    collection_id: int | None = None
    landmark: bool | None = None
    reason: str | None = None


class HistoryResponse(BaseModel):
    id: int
    statement: str
    version: int
    stance: str
    state: str
    links: list[dict[str, int]]
    changed_at: str
    reason: str | None = None


def _response(conn, intention: core.Intention) -> IntentionResponse:
    links = []
    for link in intention.links:
        if link.item_id is not None:
            row = conn.execute("SELECT title FROM items WHERE id = ?", (link.item_id,)).fetchone()
        else:
            row = conn.execute(
                "SELECT name FROM collections WHERE id = ?", (link.collection_id,)
            ).fetchone()
        links.append(
            LinkResponse(
                item_id=link.item_id,
                collection_id=link.collection_id,
                landmark=link.landmark,
                added_at=link.added_at,
                title=row[0] if row else None,
            )
        )
    return IntentionResponse(
        id=intention.id,
        statement=intention.statement,
        version=intention.version,
        stance=intention.stance,
        state=intention.state,  # type: ignore[arg-type]
        created_at=intention.created_at,
        updated_at=intention.updated_at,
        links=links,
    )


def _get(conn, intention_id: int) -> IntentionResponse:
    try:
        return _response(conn, core.get(conn, intention_id))
    except IntentionError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None


def _thing(item_id: int | None, collection_id: int | None) -> Thing:
    try:
        return Thing(item_id=item_id, collection_id=collection_id)
    except IntentionError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None


@router.get("", response_model=list[IntentionResponse])
def list_intentions(
    state: StateName | None = None, item_id: int | None = None, collection_id: int | None = None
):
    """Every intention, or those in one state; most recently changed first. With item_id
    or collection_id, only the intentions that thing serves."""
    with get_db() as conn:
        found = core.list_intentions(conn, state)
        if item_id is not None or collection_id is not None:
            serves = {o for o, _ in core.serving(conn, _thing(item_id, collection_id))}
            found = [o for o in found if o.id in serves]
        return [_response(conn, o) for o in found]


@router.post("", response_model=IntentionResponse, status_code=201)
def create_intention(body: IntentionCreate):
    """A new intention: active, version 1 of its statement, nothing serving it yet."""
    with get_db() as conn:
        try:
            with write_transaction(conn):
                intention_id = core.create(conn, body.statement)
        except IntentionError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        return _get(conn, intention_id)


@router.get("/{intention_id}", response_model=IntentionResponse)
def get_intention(intention_id: int):
    with get_db() as conn:
        return _get(conn, intention_id)


@router.patch("/{intention_id}", response_model=IntentionResponse)
def change_intention(intention_id: int, body: IntentionChange):
    """Revise the statement (a new version), move to any state, or both."""
    with get_db() as conn:
        _get(conn, intention_id)
        try:
            with write_transaction(conn):
                if body.statement is not None:
                    core.revise(conn, intention_id, body.statement, body.reason)
                if body.state is not None:
                    core.set_state(conn, intention_id, body.state, body.reason)
        except IntentionError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        return _get(conn, intention_id)


@router.put("/{intention_id}/links", response_model=IntentionResponse)
def set_link(intention_id: int, body: LinkSet):
    """Link an item or collection, or change whether an item is a landmark."""
    thing = _thing(body.item_id, body.collection_id)
    with get_db() as conn:
        _get(conn, intention_id)
        try:
            # The lock first: the link is read, then written, with no other write between
            with write_transaction(conn):
                core.set_link(conn, intention_id, thing, landmark=body.landmark, reason=body.reason)
        except IntentionError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        return _get(conn, intention_id)


@router.delete("/{intention_id}/links", response_model=IntentionResponse)
def remove_link(
    intention_id: int,
    item_id: int | None = None,
    collection_id: int | None = None,
    reason: str | None = None,
):
    """Remove an item's or a collection's link. Removing none that is there changes nothing."""
    thing = _thing(item_id, collection_id)
    with get_db() as conn:
        _get(conn, intention_id)
        with write_transaction(conn):
            core.remove_link(conn, intention_id, thing, reason)
        return _get(conn, intention_id)


@router.get("/{intention_id}/history", response_model=list[HistoryResponse])
def intention_history(intention_id: int):
    """The intention's saved records, newest first: each is how it was before a change."""
    with get_db() as conn:
        _get(conn, intention_id)
        return [
            HistoryResponse(
                id=h.id,
                statement=h.statement,
                version=h.version,
                stance=h.stance,
                state=h.state,
                links=h.links,
                changed_at=h.changed_at,
                reason=h.reason,
            )
            for h in core.history(conn, intention_id)
        ]
