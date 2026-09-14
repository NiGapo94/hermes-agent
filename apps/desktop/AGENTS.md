# Desktop Engineering — scoped contract

Root `AGENTS.md` still applies. Desktop is native chat, not dashboard/TUI.
Electron owns machine/runtime facts through a narrow typed bridge; backend owns
sessions, tools and model work; renderer owns presentation. No direct Node/Electron
access from React or reimplemented agent behavior. Keep scopes explicit; no profile,
connection, session, project or window leaks. Never weaken invariants for convenience.
Check disagreeing code/rules and fix whichever is wrong.

## Mandatory contextual router

Before matching work or review, read the following local reference(s) **in full**;
multiple matches accumulate. They retain the original engineering obligations.
Follow relevant root-router references too. Links are not automatically loaded.

- State, stores, persistence, session identity, caching, async reconciliation or
  profile/connection/mode switching: [ENGINEERING-state.md](./ENGINEERING-state.md).
- Native/backend seams, auth, transport, discovery/resolvers, compatibility,
  local/remote/cloud routing, extensions or agent-callable capabilities:
  [ENGINEERING-boundaries.md](./ENGINEERING-boundaries.md).
- Visual/interaction changes, focus, navigation, loading/recovery UI, keyboard,
  lifecycle/visibility or performance: [ENGINEERING-experience.md](./ENGINEERING-experience.md)
  and [DESIGN.md](./DESIGN.md). Design review is mandatory when visual or interaction
  behavior is affected, not for unrelated backend-only or documentation edits.
- Tests, verification or handoff of a Desktop change:
  [ENGINEERING-verification.md](./ENGINEERING-verification.md). Update **all locales**
  when adding/changing localized user-visible text or translation keys; unrelated
  changes do not require artificial locale edits. Apply the DESIGN checklist to
  visual/interaction effects. Report applicable checks and real evidence at handoff.

Shared transport/backend changes count even outside this directory. For Desktop
Bots/canonical chat also read root `docs/agent-guides/14-plugins.md`; for backend
spawn and slash curation read `docs/agent-guides/09-surfaces.md` (repo-relative).
