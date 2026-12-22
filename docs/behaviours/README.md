# Behaviours

What LeStash must do, in plain English and with no mechanism, one file per capability.
Terms are defined in the [glossary](../glossary.md).
A behaviour is the baseline: a mechanism that drifts from it is re-aligned; the behaviour
is not changed to fit the mechanism.

| Capability | Behaviours | Mechanism |
|---|---|---|
| Papers | [`papers.md`](papers.md), B-1 to B-5 | [`papers-mechanism.md`](papers-mechanism.md) |
| Reading on the Kobo | [`kobo-reading.md`](kobo-reading.md), B-1 to B-5; builds on Papers | [`kobo-reading-mechanism.md`](kobo-reading-mechanism.md) |
| YouTube comments | [`youtube-comments.md`](youtube-comments.md), B-1 to B-5 | [`youtube-comments-mechanism.md`](youtube-comments-mechanism.md) |
| YouTube post shares | [`youtube-post-shares.md`](youtube-post-shares.md), B-1 to B-6 | [`youtube-post-shares-mechanism.md`](youtube-post-shares-mechanism.md) |
| Page history | [`page-history.md`](page-history.md), B-1 to B-4 | [`page-history-mechanism.md`](page-history-mechanism.md) |
| Media files | [`media-files.md`](media-files.md), B-1 to B-4 | [`media-files-mechanism.md`](media-files-mechanism.md) |

## How a change goes

1. **Problem:** who has it, what it is and why it matters, with no mechanism.
2. **Behaviours:** numbered entries with typed rules, in a capability file here.
3. **Mechanism:** how LeStash does it today, where that breaks a behaviour, and the
   alternatives for each fix. The owner chooses; the document records the choice.
4. **Model:** a change to a state, a lifecycle, a retry or work running at once is modelled
   before any code. The model, its checked diagrams and its conformance list live in this
   repository, in `docs/models/<capability>/` (the owner, 7 Dec 2026: "the model can and
   should go in the stash").
5. **Build:** each rule is a conformance item, with one test.

## One behaviour

```
### B-<n> — <short name>
- **Observed behaviour:** what the owner sees, or what LeStash enforces.
- **Done when:** the condition that makes it true, checkable by a test or by looking.
- **Settled in:** the decision that settled it, or `evolving`.
- **Mechanism lives in:** the section of the mechanism document.
- **Rules:** one observable outcome each, R-<n>.<m>, each with its type.
- **Accepted violation:** a broken rule that is allowed, in the owner's words.
- **Open:** a question not yet decided.
```

## Rule types

| Type | Says | Shown by |
|---|---|---|
| example | one case, positive or negative | a scenario, run as a test |
| invariant | always true, in every state | the model; a property test |
| safety | something bad never happens | the model; a property test |
| liveness | something good eventually happens | the model |
| experience | what the owner sees, and its wording | a screenshot review; a test of the text |

Scenarios go in a `.feature` file beside the capability file only where a rule needs one.
