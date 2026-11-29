"""Objectives: what you aim at, and the items and collections that serve it.

The rules are in lestash.core.objectives. There is no route to delete an objective:
objectives are never deleted.
"""

from typing import Literal

from fastapi import APIRouter, HTTPException
from lestash.core import objectives as core
from lestash.core.database import write_transaction
from lestash.core.objectives import ObjectiveError, Thing
from pydantic import BaseModel

from lestash_server.deps import get_db

router = APIRouter(prefix="/api/objectives", tags=["objectives"])

StateName = Literal["active", "faded", "reached", "discarded"]


class LinkResponse(BaseModel):
    item_id: int | None = None
    collection_id: int | None = None
    landmark: bool
    added_at: str
    title: str | None = None  # the item's title, or the collection's name


class ObjectiveResponse(BaseModel):
    id: int
    statement: str
    version: int
    stance: str
    state: StateName
    created_at: str
    updated_at: str
    links: list[LinkResponse]


class ObjectiveCreate(BaseModel):
    statement: str


class ObjectiveChange(BaseModel):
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


def _response(conn, objective: core.Objective) -> ObjectiveResponse:
    links = []
    for link in objective.links:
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
    return ObjectiveResponse(
        id=objective.id,
        statement=objective.statement,
        version=objective.version,
        stance=objective.stance,
        state=objective.state,  # type: ignore[arg-type]
        created_at=objective.created_at,
        updated_at=objective.updated_at,
        links=links,
    )


def _get(conn, objective_id: int) -> ObjectiveResponse:
    try:
        return _response(conn, core.get(conn, objective_id))
    except ObjectiveError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None


def _thing(item_id: int | None, collection_id: int | None) -> Thing:
    try:
        return Thing(item_id=item_id, collection_id=collection_id)
    except ObjectiveError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None


@router.get("", response_model=list[ObjectiveResponse])
def list_objectives(state: StateName | None = None):
    """Every objective, or those in one state; most recently changed first."""
    with get_db() as conn:
        return [_response(conn, o) for o in core.list_objectives(conn, state)]


@router.post("", response_model=ObjectiveResponse, status_code=201)
def create_objective(body: ObjectiveCreate):
    """A new objective: active, version 1 of its statement, nothing serving it yet."""
    with get_db() as conn:
        try:
            with write_transaction(conn):
                objective_id = core.create(conn, body.statement)
        except ObjectiveError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        return _get(conn, objective_id)


@router.get("/{objective_id}", response_model=ObjectiveResponse)
def get_objective(objective_id: int):
    with get_db() as conn:
        return _get(conn, objective_id)


@router.patch("/{objective_id}", response_model=ObjectiveResponse)
def change_objective(objective_id: int, body: ObjectiveChange):
    """Revise the statement (a new version), move to any state, or both."""
    with get_db() as conn:
        _get(conn, objective_id)
        try:
            with write_transaction(conn):
                if body.statement is not None:
                    core.revise(conn, objective_id, body.statement, body.reason)
                if body.state is not None:
                    core.set_state(conn, objective_id, body.state, body.reason)
        except ObjectiveError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        return _get(conn, objective_id)


@router.put("/{objective_id}/links", response_model=ObjectiveResponse)
def set_link(objective_id: int, body: LinkSet):
    """Link an item or collection, or change whether an item is a landmark."""
    thing = _thing(body.item_id, body.collection_id)
    with get_db() as conn:
        _get(conn, objective_id)
        try:
            # The lock first: the link is read, then written, with no other write between
            with write_transaction(conn):
                core.set_link(conn, objective_id, thing, landmark=body.landmark, reason=body.reason)
        except ObjectiveError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        return _get(conn, objective_id)


@router.delete("/{objective_id}/links", response_model=ObjectiveResponse)
def remove_link(
    objective_id: int,
    item_id: int | None = None,
    collection_id: int | None = None,
    reason: str | None = None,
):
    """Remove an item's or a collection's link. Removing none that is there changes nothing."""
    thing = _thing(item_id, collection_id)
    with get_db() as conn:
        _get(conn, objective_id)
        with write_transaction(conn):
            core.remove_link(conn, objective_id, thing, reason)
        return _get(conn, objective_id)


@router.get("/{objective_id}/history", response_model=list[HistoryResponse])
def objective_history(objective_id: int):
    """The objective's saved records, newest first: each is how it was before a change."""
    with get_db() as conn:
        _get(conn, objective_id)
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
            for h in core.history(conn, objective_id)
        ]
