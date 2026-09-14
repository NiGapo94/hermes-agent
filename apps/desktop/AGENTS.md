# Desktop Engineering Guide

How to build Hermes Desktop well. This is a judgment guide, not an inventory —
it teaches the invariants and the reasoning behind them so a change fits the app
even as files move. Read it with the repository `AGENTS.md` (root rules still
apply), [`DESIGN.md`](./DESIGN.md) for the visual and interaction contract, and
`src/AGENTS.md` for the backend contract, slash-palette curation, and Bot Mode.

When a rule here and the code disagree, trust the code and fix whichever is
wrong — but never break an invariant to make a change easier.

## What this app is

Desktop is its own native chat surface. It is not the browser dashboard and it
does not embed the TUI. Three parties, each authoritative for one thing:

- **Electron** owns the machine: process lifecycle, native filesystem/git/
  windows, install/update, and a narrow, typed capability bridge.
- **The renderer** owns the experience: navigation, presentation, and ephemeral
  interaction state.
- **The agent backend** owns the work: sessions, tools, model calls, streaming.

Keep the seams clean. The renderer never reaches for Node or Electron directly;
native power arrives through a deliberate capability, not a general escape hatch.
Agent behavior lives behind the gateway, never reimplemented in React. When a
change blurs a seam, that is the smell — fix the seam, don't widen it.

## Mandatory contextual router

Read each matching reference **in full before work or review**; multiple matches
accumulate, including shared transport/backend effects outside this directory.
The extracted engineering rules remain binding. Follow the root router too;
links are not automatically loaded and truncated reads must continue to the end.

- State authority, stores/persistence, identity, caches, async reconciliation,
  profile/connection/mode switching, Nous free-tier status/notices or sign-in:
  [ENGINEERING-state.md](./ENGINEERING-state.md).
- Native/backend seams, auth/transport, discovery/resolvers, compatibility,
  local/remote/cloud routing, extensions or agent-callable capabilities:
  [ENGINEERING-boundaries.md](./ENGINEERING-boundaries.md), plus
  [src/AGENTS.md](./src/AGENTS.md) for backend/slash/Bot Mode contracts.
- Visual/interaction effects, focus/navigation, loading/recovery, keyboard,
  lifecycle/visibility or performance: [ENGINEERING-experience.md](./ENGINEERING-experience.md)
  and [DESIGN.md](./DESIGN.md).
- Tests, guided-onboarding rehearsal, verification or handoff of any Desktop
  change: [ENGINEERING-verification.md](./ENGINEERING-verification.md).

Read `src/AGENTS.md` for Desktop Bots/canonical chat and backend spawning/slash
curation; plugin-system work also follows repository `plugins/AGENTS.md`.
All localized copy/key changes require all locales, not only the active language.
Apply the DESIGN checklist to visual/interaction effects; unrelated backend-only
or documentation changes need no artificial visual or locale edits. Report real
verification evidence and unverified scope at handoff.
