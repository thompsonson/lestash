# Page history

**Status:** proposed, for the owner's review. Every behaviour is `evolving` until the
owner settles it, except where **Settled in** cites a decision.

## Problem

The owner moves through LeStash's app with links, Back and Forward, on the phone and on a
computer. On a phone, Back is the main way out of a page. A long page, such as the
Timeline, a person's page or a long item, is read by scrolling down it.

Coming back to a page with Back or Forward should show it where the owner left it. Today
that holds only for a page left by a link. A page left with Back or Forward, or by closing
the item sheet, comes back at an older place, often the top. The owner then has to find
their place again by scrolling.

A link may also name a part of a page, such as the themes heading on Collections. That
link should open at that part the first time. Coming back later should show where the
owner was, not the named part again.

Found in review rounds 5 to 8 of #422. Tracked in #423. Three fixes tried in those rounds
each raised new problems, so this goes through behaviours and a model first. The model
goes in `docs/models/page-history/`; it replaces the request in thompsonson/atomicguard#666.

## Terms

The shared terms are in the [glossary](../glossary.md): item, collection. The places and
the item sheet are as in the
[UX object model](../ux-object-model-design.md#navigation).

- **Page:** what one address shows, as the router draws it.
- **Entry:** one step in the app's history: Back and Forward move between entries. The same
  address can have several entries.
- **Place:** how far down a page is scrolled.
- **Saved place:** the place LeStash keeps for an entry, to show when Back or Forward
  returns to it.
- **Leave:** the page on screen stops being shown: by a link, Back, Forward, closing the
  item sheet, or a tab button.
- **New visit:** an entry made by a link or a typed address, or one that replaces the entry
  shown.
- **Return:** coming back to an existing entry with Back or Forward.
- **Fragment:** the `#part` of an address, naming a part of the page.
- **Item sheet:** an item opened from a list, shown over that list: a sheet on a phone, a
  panel on the right on a wider screen. It scrolls on its own, apart from the list.

## Behaviours

### B-1 — Back and Forward reopen a page where the owner left it

- **Observed behaviour:** a return shows the page where the owner left it, however it was
  left: by a link, Back, Forward or closing the item sheet.
- **Done when:** for each way of leaving, leaving a scrolled page and returning to it shows
  it at the same place.
- **Settled in:** `evolving`.
- **Mechanism lives in:** [mechanism, Saving a place](page-history-mechanism.md#saving-a-place).
- **Rules:**
  - R-1.1 (invariant): Each entry's saved place is where the owner last left that page.
  - R-1.2 (liveness): A return eventually shows the saved place, unless the owner scrolls
    first or the page is shorter than it.
  - R-1.3 (safety): A page's place is never saved to another entry: not the sheet's to the
    list's, nor the page left to the page returned to.
  - R-1.4 (example, negative, #422 r6.1 and r7.1): The owner scrolls the second page to 800,
    presses Back, then Forward. The second page opens at 800. Today it opens at 0.
  - R-1.5 (example, negative, #422 r8.2): The owner scrolls and presses Back at once. The
    place reached by that last scroll is the one saved. A fix tried in #422 lost the last
    150 ms of scrolling.
  - R-1.6 (example, negative, #422 r8.1): The owner opens an item in the sheet, scrolls it,
    and closes it with Back. Forward reopens the item where the sheet was scrolled. A fix
    tried in #422 never saw the sheet's scrolling.
  - R-1.7 (example): On a wide screen, the owner opens an item in the panel, scrolls the list
    beside it, then closes the panel. The list stays where the owner scrolled it.
  - R-1.8 (example): The owner opens three items one after another in the sheet, then
    presses ✕ Close. The list shows at its place, and Forward reopens the last item at its
    place.
- **Open:**
  - Is a reload a way of leaving? If so, the page reloads at the place on screen.
  - Android may close the app while it is in the background. Should reopening it return to
    the last page and place?

### B-2 — A new visit to an address with a fragment opens at the fragment

- **Observed behaviour:** a link to `/collections#themes-title` opens Collections at the
  themes heading. Returning to that entry later shows where the owner left it, not the
  heading again.
- **Done when:** a new visit opens at the part the fragment names, and a return opens at the
  saved place.
- **Settled in:** #422, merged by the owner on 27 Nov 2026. Its description states the
  rule: "The router now opens an address at its `#anchor` on a new visit; Back and Forward
  restore the saved place instead."
- **Mechanism lives in:** [mechanism, Following a fragment](page-history-mechanism.md#following-a-fragment).
- **Rules:**
  - R-2.1 (example): The Library's "Suggested themes" link opens Collections at the themes
    heading.
  - R-2.2 (invariant): A return to an entry with a fragment opens at the saved place, never
    at the fragment.
  - R-2.3 (example, negative, #422 r5.1): The owner follows a link to a fragment, scrolls to
    the top, leaves, and comes back. The page opens at the top. The top is a saved place,
    not "no place saved".
  - R-2.4 (example, negative, #422 r6.1 and r7.1): The owner leaves an entry with a fragment
    by Back, then returns with Forward. The page opens where they left it: not at the top,
    and not at the fragment.
  - R-2.5 (example, negative, #422 r7.2): An address that replaces the entry shown is a new
    visit. Its fragment is followed, whatever the old entry held.
  - R-2.6 (example, #422 r1.4 and r2.3): A fragment naming nothing, a hidden part, or
    written wrongly opens the page at the top.
- **Open:**
  - Is a reload of an address with a fragment a new visit or a return?

### B-3 — LeStash's own scrolling never changes a saved place

- **Observed behaviour:** only the owner's scrolling moves a saved place. The scrolling
  LeStash does to restore a place, or that happens when a page's content changes, does not.
- **Done when:** a return to a page whose content arrives slowly, then leaving it, keeps the
  saved place it had.
- **Settled in:** `evolving`.
- **Mechanism lives in:** [mechanism, Restoring a place](page-history-mechanism.md#restoring-a-place).
- **Rules:**
  - R-3.1 (safety): Scrolling done by LeStash, not the owner, never changes a saved place.
  - R-3.2 (example, negative, #422 r8.3): The owner returns to a long page saved at 3000. As
    its content arrives, LeStash scrolls to 1200, then 2400, then 3000. Neither 1200 nor
    2400 becomes the saved place. A fix tried in #422 saved them.
  - R-3.3 (safety): Hiding a page to show another doesn't change the hidden page's saved
    place, though the browser may move its scroller to the top.
- **Open:**
  - The owner leaves a page before LeStash has reached its saved place. Is the place saved
    the one on screen, or the one LeStash was restoring?
  - A restore gives up at 3 s, or when the page is shorter than the place. Is the place
    then on screen the new saved place?

### B-4 — A page drawn again keeps its place

- **Observed behaviour:** a page drawn again stays where it was, on screen and as its saved
  place. That is a redraw after the owner's own change, a page whose load failed being drawn
  again, or a link to the page already shown.
- **Done when:** after each kind of drawing again, the page shows at the same place.
- **Settled in:** in part. R-4.1 and R-4.2 are the "Redraws" rule of
  [How a screen is built](../ux-object-model-design.md#how-a-screen-is-built-adopted-2-dec-2026) and "How a page redraws" in
  `app/src/js/router.js` (#459). The rest is `evolving`.
- **Mechanism lives in:** [mechanism, Drawing again](page-history-mechanism.md#drawing-again).
- **Rules:**
  - R-4.1 (invariant): After the owner's own change, a page drawn again shows at the place
    it was.
  - R-4.2 (safety): Something the owner didn't do, such as a reconnect, never moves a page
    that loaded.
  - R-4.3 (example): A link to the page already shown keeps its place.
  - R-4.4 (safety): Drawing a page again never changes its saved place, even if its content
    is briefly shorter.
- **Open:**
  - A redraw while LeStash is still restoring a place stops the restore today. Should the
    restore go on to the saved place?

## Not in scope

- Where a dialog's own content is scrolled.
- Swipes between days on the Timeline: they call `navigate()`, so here they count as links.
- Which page opens when the app starts.
