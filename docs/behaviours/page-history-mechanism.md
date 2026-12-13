# Page history: mechanism

How LeStash meets [Page history](page-history.md), B-1 to B-4, today, where it breaks
them, and the alternatives for the fix in #423. No alternative is chosen yet: the owner
chooses, and this document then records the choice.

The code is `app/src/js/router.js`, with `app/src/js/sheet.js` and `showOnly()` and
`closeItemView()` in `app/src/js/legacy.js`.

## How it works today

### What scrolls

- `main()` returns the element that scrolls: `#item-view` while the item sheet is open
  (`body.sheet-open`), else `<main>`.
- `<main>` has `overflow-y: auto`; the document itself doesn't scroll.
- The open sheet is `position: fixed` with its own `overflow-y: auto`.
- On a wide screen the list in `<main>` stays visible and scrollable beside the panel.

### What each entry holds

- `history.state` is `{depth, scrollY}`: how many entries deep it is, and its saved place.
- `current` holds the address and state of the entry on screen, written by `remember()`.

### Saving a place

- `saveScroll()` writes `main().scrollTop` into the entry on screen, with
  `history.replaceState`.
- It runs only in `navigate()`: before a link pushes a new entry, and on a link to the page
  already shown.
- A pushed entry starts at `scrollY: 0`. A replaced entry gets `scrollY: 0` too.
- `onPop` runs on `popstate`, after the browser has already switched `history.state` to the
  entry returned to. It can't write to the entry left.
- `onPop` writes a place in two cases only: a `#section` link's entry, and putting the page
  back after Back closed a dialog. Both read `main().scrollTop` of the page still on screen.

### Following a fragment

- `render({restoring})`: `onPop` passes `restoring: true`; `navigate()` and `startRouter()`
  don't.
- When not restoring, a fragment naming a visible element scrolls it into view
  (`scrollIntoView`). Otherwise the saved place is restored.
- A fragment that doesn't decode, or names nothing or a hidden element, falls back to the
  saved place, 0 on a new entry.

### Restoring a place

- After the page draws, `restoreScroll(y, token)` sets `scrollTop = y`.
- If the page is too short yet, a `MutationObserver` sets it again on each change, until
  the place is reached, the owner scrolls (`wheel`, `touchstart`, `keydown`,
  `pointerdown`), a newer draw starts, or 3 s pass.
- Each set may be clamped short by the browser. Each set fires a `scroll` event.
- `restoreScroll` never writes the saved place.

### Drawing again

- `redraw()` calls `render({again: true})`: no restore and no fragment, so the page stays
  where it is.
- `recover()` draws a failed page with `render()`, which restores the entry's saved place.
  A page that loaded is left alone, or given its own `refresh`.
- A new draw replaces `rendering`, so a running restore stops at its next step.

### The app's own moves through history

- `back()`: the page's ← Back calls `history.back()` when the entry is deeper than 0.
- `closeItemView()`: ✕ Close, the backdrop, Escape or a swipe down on the sheet calls
  `history.go(sheetFrom - depth)`, back to the list under the sheet, or `back()`.
- `onPop`: Forward with a dialog open calls `history.back()`.
- None of them saves the place first.

## Where it breaks each behaviour

### B-1, left by Back or Forward (R-1.1, R-1.4)

1. The owner is on page P2, at entry E2, scrolled to 800. E2 holds `scrollY: 0` from its
   push.
2. The owner presses Back. The browser makes E1 current: `history.state` is E1's.
3. `popstate` fires; `onPop` runs and draws P1 at E1's place. E2 still holds 0.
4. The owner presses Forward. `onPop` draws P2 at 0, not 800.

The same order runs for Forward then Back. An entry left this way keeps the place it had
when last left by a link, or 0.

### B-1, closing the item sheet (R-1.6, R-1.8)

1. The owner opens an item from a list: `navigate()` saves the list's place, then pushes the
   item's entry at 0.
2. The owner scrolls the sheet to 1500.
3. ✕ Close calls `history.go(-n)`. No place is saved for the item's entry.
4. Forward reopens the item at 0, or at the place it had when a link last left it.

### B-1, the list beside the panel (R-1.7)

1. On a wide screen, the owner opens item I from the list at 600. The list's entry saves 600.
2. With the panel open, the owner scrolls the list beside it to 2000.
3. The owner opens item J from the panel. `saveScroll()` reads `main()`, which is now
   `#item-view`: it saves I's place, not the list's.
4. The owner presses ✕ Close. The list is drawn again at 600, not 2000.

### B-1, leaving the app

- A reload keeps `history.state`, but the place on screen was never saved: the page reloads
  at the place it had when a link last left it. Whether a reload counts is Open in B-1.

### B-2, a return to an entry with a fragment (R-2.2, R-2.4)

- A return passes `restoring: true`, so the fragment is not followed. That part holds.
- But the place restored is the stale one from B-1. An entry with a fragment, left by Back
  and returned to with Forward, opens at 0: neither where the owner was nor at the fragment.

### B-3, LeStash's own scrolling (R-3.1, R-3.2)

- Today nothing saves on scroll, so `restoreScroll`'s steps are never saved as such.
- But `navigate()` saves whatever `scrollTop` is. If the owner taps a link while a restore
  is still on its way to 3000, at 1200, then 1200 is saved. Whether that is right is Open in
  B-3.
- Any fix that saves on scroll meets this head-on: #422 rounds 6 and 7 did, and round 8
  found restore's steps saved over the real place (r8.3).

### B-4, drawing again (R-4.4)

- `redraw()` holds today: it neither restores nor saves.
- A redraw while a restore is running stops the restore short. Whether it should go on is
  Open in B-4.
- Any fix that saves on scroll must not save a scroll the browser makes when new content is
  briefly shorter.

## What #422 tried

- **Round 5:** tell "no place saved" from "the top" (r5.1). Kept.
- **Rounds 6 and 7:** mark an entry as saved, then save the place 150 ms after the last
  scroll, on `<main>`, while no draw runs. Round 8 found three problems:
  - r8.1: the sheet scrolls `#item-view`, and `scroll` doesn't bubble to `<main>`;
  - r8.2: the last 150 ms of scrolling before Back is lost, and `onPop` can't write it;
  - r8.3: `restoreScroll` keeps scrolling for up to 3 s after the draw ends, and its steps
    were saved.
- #422 went back to the round 5 version and left the rest to #423.

## Alternatives

Each alternative is judged against B-1 to B-4. The owner chooses.

### (A) Save before each leave LeStash can see

Save the place on `pagehide` and `visibilitychange`, and before each `history.back()` or
`history.go()` the app makes: `back()`, `closeItemView()`, and `onPop`'s Forward with a
dialog open. `navigate()` saves as today.

- **Events that interleave:**
  - The app's own Back: save, then `history.back()`, then a later `popstate`. The save is a
    `replaceState` on the entry still current, so it lands in the right entry.
  - `pagehide` and `visibilitychange`: fire on reload, closing the tab and the app going to
    the background, not on Back or Forward within the app.
  - The browser's Back button, Android's Back and a swipe Back give no event before
    `popstate`. Nothing can run in time.
- **For:**
  - Small: a few save calls, and no scroll listener.
  - No restore step and no clamped scroll can be saved: it reads `scrollTop` only at a leave.
  - Fixes closing the sheet (R-1.6, R-1.8) and a reload, if a reload counts.
- **Against:**
  - Doesn't fix the main case: Back or Forward from the browser or Android (R-1.4, R-2.4).
  - Still reads `main()` at a leave, so the list beside the panel stays broken (R-1.7)
    unless the sheet's list place is saved too.
  - A leave during a restore still saves the partial place (B-3, Open).
- **A model must check:** every leave the app starts saves first; that no leave the browser
  starts is covered, as a known counterexample to R-1.1.

### (B) Keep places in a map by entry key, written on scroll

Give each entry a key in `history.state` when it is made. Keep a map from key to place in
memory. On each `scroll` of the element `main()` returns, write its `scrollTop` to the key
of the entry on screen at once, with no debounce. Ignore scrolls `restoreScroll` causes. On
a return, read the place from the map, falling back to `history.state`.

- **Events that interleave:**
  - Owner's scroll, then Back: the last `scroll` event writes the map with `current`'s key
    before `popstate` changes `current`. Nothing is lost (r8.2). A `scroll` event is
    dispatched at the next frame, so one may still be queued when `popstate` runs; it must be
    written to the key of the element's own page, not to `current`.
  - Restore: `restoreScroll` sets `scrollTop`; its `scroll` events come a frame later. A flag
    cleared at once would miss them. The map is written with the target when the restore
    starts, and scrolls are ignored until it stops (r8.3).
  - Hiding a page: `showOnly()` hides the old page, `<main>` may clamp to 0 and fire
    `scroll`. That event must not be written to either entry (R-3.3).
  - The sheet: listen in the capture phase on `document`, since `scroll` doesn't bubble
    (r8.1). A scroll of `<main>` while the panel is open belongs to the list's entry under
    the sheet (`sheetFrom`), which only `legacy.js` knows today (R-1.7).
  - Redraw: content briefly shorter clamps `scrollTop` and fires `scroll` (R-4.4).
- **For:**
  - Covers every leave, the browser's Back included, since the place is written before the
    leave.
  - A map write is cheap. `replaceState` on every scroll is not: browsers throttle it, which
    is why #422 debounced.
  - Fixes R-1.4 to R-1.8 and R-2.4 with one rule.
- **Against:**
  - Most moving parts: a scroll listener, a restore window, and which scroll belongs to
    which entry.
  - Each of #422's round 8 findings is a case it must handle on purpose.
  - The map lives in memory: a reload loses it, unless (A)'s `pagehide` save copies it to
    `history.state` or `sessionStorage`.
- **A model must check:** owner scrolls, restore steps, clamps and redraws, interleaved with
  link, Back, Forward, sheet open and close, and draws that finish late; that R-1.1, R-1.3
  and R-3.1 hold in every order.

### (C) The browser's own `history.scrollRestoration`

Let the browser restore the place on Back and Forward, with `history.scrollRestoration`
left as `'auto'`.

- **Where it fits:**
  - It restores the document's own scroll. LeStash's pages scroll `<main>` and the sheet,
    not the document, so today it restores nothing.
  - It would fit only if the page scrolled the document. The sheet, a fixed element with its
    own scroll, would still need (A) or (B).
  - Setting it to `'manual'` fits with (A) or (B): it says LeStash owns the place, so no
    webview restores the document behind its back.
- **Events that interleave:**
  - The browser restores at the `popstate`, before LeStash's draw, which is asynchronous.
    The page is short then, so the place is clamped, and no retry follows.
- **For:**
  - No code of LeStash's own, where it applies.
  - The browser saves at the right moment, Back button included.
- **Against:**
  - Doesn't reach `<main>` or the sheet without a change of layout.
  - Restores before the content is drawn, so long pages come back short.
  - Differs between the Android webview and the desktop webviews, so each must be checked.
- **A model must check:** little of LeStash's own; the check is in each webview instead.

### Combining them

- (B) with (A)'s `pagehide` save: (B) for moves within the app, (A) so a reload keeps the
  places. (C) set to `'manual'` with either.

## Model

- The model lives in this repository, in `docs/models/page-history/`, as the
  [README](README.md#how-a-change-goes) says since 7 Dec 2026 (the owner: "the model can and
  should go in the stash"). It replaces the request in thompsonson/atomicguard#666 of 27 Nov 2026.
- The model checks B-1 to B-4 for the chosen alternative, with the events above in any
  order.
