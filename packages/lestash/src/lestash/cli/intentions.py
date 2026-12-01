"""CLI commands for intentions: what you aim at, and what serves it.

The rules are in lestash.core.intentions. No command deletes an intention: intentions
are never deleted.
"""

from typing import Annotated

import typer
from rich.table import Table

from lestash.core import intentions as core
from lestash.core.database import get_connection, write_transaction
from lestash.core.intentions import IntentionError, Thing
from lestash.core.logging import get_console

app = typer.Typer(help="Hold intentions, and link the items and collections that serve them.")
console = get_console()

ItemOpt = Annotated[int | None, typer.Option("--item", "-i", help="An item's id")]
CollectionOpt = Annotated[int | None, typer.Option("--collection", "-c", help="A collection's id")]
ReasonOpt = Annotated[str | None, typer.Option("--reason", "-r", help="Why, kept in history")]


def _fail(e: Exception) -> None:
    console.print(f"[red]Error: {e}[/red]")
    raise typer.Exit(1)


def _thing(item: int | None, collection: int | None) -> Thing:
    try:
        return Thing(item_id=item, collection_id=collection)
    except IntentionError as e:
        _fail(e)
        raise  # unreachable: _fail exits


@app.command("list")
def list_cmd(
    state: Annotated[str | None, typer.Option("--state", "-s", help="Only this state")] = None,
) -> None:
    """List intentions, most recently changed first."""
    with get_connection() as conn:
        try:
            found = core.list_intentions(conn, state)
        except IntentionError as e:
            _fail(e)
    if not found:
        console.print('[dim]No intentions yet. Add one with: lestash intentions add "…"[/dim]')
        return
    table = Table(show_header=True, header_style="bold")
    for column in ("ID", "State", "Version", "Serving", "Landmarks", "Statement"):
        table.add_column(column)
    for o in found:
        table.add_row(
            str(o.id),
            o.state,
            str(o.version),
            str(len(o.links)),
            str(sum(link.landmark for link in o.links)),
            o.statement,
        )
    console.print(table)


@app.command("add")
def add_cmd(statement: Annotated[str, typer.Argument(help="The intention, in your words")]) -> None:
    """Add an intention: active, with nothing serving it yet."""
    with get_connection() as conn, write_transaction(conn):
        try:
            intention_id = core.create(conn, statement)
        except IntentionError as e:
            _fail(e)
    console.print(f"Intention {intention_id} added.")


@app.command("show")
def show_cmd(intention_id: Annotated[int, typer.Argument(help="The intention's id")]) -> None:
    """Show an intention and what serves it, landmarks first."""
    with get_connection() as conn:
        try:
            o = core.get(conn, intention_id)
        except IntentionError as e:
            _fail(e)
        console.print(f"[bold]{o.statement}[/bold]")
        console.print(f"[dim]{o.state} · version {o.version} · stance {o.stance}[/dim]")
        if not o.links:
            console.print("[dim]Nothing serves it yet.[/dim]")
            return
        table = Table(show_header=True, header_style="bold")
        for column in ("Role", "Kind", "ID", "Title"):
            table.add_column(column)
        for link in o.links:
            if link.item_id is not None:
                row = conn.execute("SELECT title FROM items WHERE id = ?", (link.item_id,))
                kind, thing_id = "item", str(link.item_id)
            else:
                row = conn.execute(
                    "SELECT name FROM collections WHERE id = ?", (link.collection_id,)
                )
                kind, thing_id = "collection", str(link.collection_id)
            title = (row.fetchone() or [None])[0]
            role = "landmark" if link.landmark else "serves"
            table.add_row(role, kind, thing_id, title or "-")
    console.print(table)


@app.command("revise")
def revise_cmd(
    intention_id: Annotated[int, typer.Argument(help="The intention's id")],
    statement: Annotated[str, typer.Argument(help="Its new statement")],
    reason: ReasonOpt = None,
) -> None:
    """Revise the statement: a new version, with the old one kept in history."""
    with get_connection() as conn, write_transaction(conn):
        try:
            changed = core.revise(conn, intention_id, statement, reason)
        except IntentionError as e:
            _fail(e)
    console.print("Revised." if changed else "[dim]The same statement: nothing changed.[/dim]")


@app.command("state")
def state_cmd(
    intention_id: Annotated[int, typer.Argument(help="The intention's id")],
    state: Annotated[str, typer.Argument(help="active, faded, realised or discarded")],
    reason: ReasonOpt = None,
) -> None:
    """Move an intention to any state."""
    with get_connection() as conn, write_transaction(conn):
        try:
            changed = core.set_state(conn, intention_id, state, reason)
        except IntentionError as e:
            _fail(e)
    console.print(f"Now {state}." if changed else f"[dim]Already {state}.[/dim]")


@app.command("link")
def link_cmd(
    intention_id: Annotated[int, typer.Argument(help="The intention's id")],
    item: ItemOpt = None,
    collection: CollectionOpt = None,
    landmark: Annotated[
        bool | None,
        typer.Option(
            "--landmark/--no-landmark", help="An item as a landmark; unset keeps its role"
        ),
    ] = None,
    reason: ReasonOpt = None,
) -> None:
    """Link an item or collection that serves the intention, or set an item's landmark role."""
    thing = _thing(item, collection)
    with get_connection() as conn, write_transaction(conn):
        try:
            changed = core.set_link(conn, intention_id, thing, landmark=landmark, reason=reason)
        except IntentionError as e:
            _fail(e)
    console.print("Linked." if changed else "[dim]Already linked so: nothing changed.[/dim]")


@app.command("unlink")
def unlink_cmd(
    intention_id: Annotated[int, typer.Argument(help="The intention's id")],
    item: ItemOpt = None,
    collection: CollectionOpt = None,
    reason: ReasonOpt = None,
) -> None:
    """Remove an item's or collection's link to the intention."""
    thing = _thing(item, collection)
    with get_connection() as conn, write_transaction(conn):
        try:
            changed = core.remove_link(conn, intention_id, thing, reason)
        except IntentionError as e:
            _fail(e)
    console.print("Unlinked." if changed else "[dim]It wasn't linked: nothing changed.[/dim]")


@app.command("history")
def history_cmd(intention_id: Annotated[int, typer.Argument(help="The intention's id")]) -> None:
    """Show how the intention was before each change, newest first."""
    with get_connection() as conn:
        try:
            entries = core.history(conn, intention_id)
        except IntentionError as e:
            _fail(e)
    if not entries:
        console.print("[dim]No changes yet.[/dim]")
        return
    table = Table(show_header=True, header_style="bold")
    for column in ("Changed", "Reason", "Version", "State", "Links", "Statement"):
        table.add_column(column)
    for h in entries:
        landmarks = sum(link["landmark"] for link in h.links)
        table.add_row(
            h.changed_at,
            h.reason or "-",
            str(h.version),
            h.state,
            f"{len(h.links)} ({landmarks} landmarks)",
            h.statement,
        )
    console.print(table)
