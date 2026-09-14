# Hermes Agent - Development Guide

Instructions for AI coding assistants and developers working on the hermes-agent codebase.
This root file holds only what applies everywhere. Each area has its own `AGENTS.md` (aim for
~8k chars; `agent/subdirectory_hints.py` delivers up to 32k and truncates head/tail with a warning
past that); see the **routing table** at the end and read the area file before editing in that area.

**Never give up on the right solution.**

## Always preserve

- Finish the authorized task with real evidence; report blockers and unverified scope.
  Preserve unrelated dirty/untracked work. No blanket reset, clean or stash; a backup
  is not permission to discard work. Destructive reset requires an explicitly authorized
  disposable worktree and secured changes, never a live dirty checkout.
- Per-conversation prompt caching is sacred: no past-context mutation, toolset swaps,
  memory reloads or system-prompt rebuilds except compression. Prompt-affecting slash
  settings default to deferred invalidation, with explicit `--now` opt-in. Preserve
  strict role alternation; never inject synthetic user messages mid-loop. Read
  `agent/AGENTS.md` for exact message-flow contracts, including the `/steer` exception.
- Keep the core narrow: existing code → CLI + skill → service-gated tool → plugin →
  catalog MCP → core tool last. No speculative frameworks or plugin-specific core edits.
  Third-party products ship as standalone plugins. Surface capabilities are session-scoped,
  not gated by backend `HERMES_DESKTOP`; preserve telemetry opt-in and feature intent.
- Profiles are independent islands. Code uses `get_hermes_home()`, displayed paths use
  `display_hermes_home()`; profile management alone is HOME-anchored. Never modify another
  profile without explicit authorization. Multiplex credentials AND authorization reads
  fail closed on scoped misses, never borrow default-profile env. `config.yaml` owns
  behavior; `.env` is for secrets. Do not weaken authorization or expose secrets.
- Approval/control commands for blocked agents bypass BOTH adapter and runner guards
  and dispatch inline, never through `_process_message_background()`.
- Updates preserve plan → snapshot → apply → restart-per-kind → verify → report,
  full per-profile snapshot coverage, dirty-tree refusal, deployment-kind boundaries,
  per-kind fleet verification and receipts. Examples authorize no update, restart, push,
  release, production change or wider profile operation.
- Prove behavior at real integration boundaries with real imports and isolated fixtures.
  Reproduce the premise and verify intent; test invariants, not frozen values or source
  shapes. Python tests MUST use `scripts/run_tests.sh`, never bare pytest. Isolate
  `HERMES_HOME`; profile tests also isolate `Path.home()`. No production-home writes.
  Dependencies require upper bounds / immutable SHAs. Review real diffs, rerun affected
  gates and distinguish tested from activated.

## Mandatory contextual router

Read each matching reference **in full before work or review**. Match semantics and
indirect effects as well as paths; accumulate matches and revisit when scope changes.
These are binding instructions, not optional background. Links are not automatically
loaded; continue truncated file-tool output to the end. Do not bulk-load unrelated
chapters for typos. All paths below are repository-relative.

The numbered guides retain stable local entry points but are refreshed from current
upstream: common contracts below are extracted without dropping requirements; area
chapters redirect to the current nested `AGENTS.md`, not a stale duplicate.

| Task / affected concern | Mandatory reference |
|---|---|
| Product purpose / architectural intent | `docs/agent-guides/01-identity.md` |
| Features, bug premises, refactors, PR review/triage/closure, footprint or session capability | `docs/agent-guides/02-contribution.md` |
| Environment / venv selection | `docs/agent-guides/03-environment.md` |
| Code changes or review (any language), layout, imports, facade/sibling moves | `docs/agent-guides/04-structure.md`, `docs/agent-guides/05-typescript.md` (all-language rules AND TypeScript style) |
| Dependencies, lockfiles, CI action/install pins | `docs/agent-guides/11-pinning.md` |
| Commits, merges, PRs, salvage | `docs/agent-guides/24-pitfalls.md` |
| Any code change/review, test design/execution or quality evidence | `docs/agent-guides/25-testing.md` |
| Prompt/cache, compression, prompt-affecting slash settings | `agent/AGENTS.md`; slash dispatch also `hermes_cli/AGENTS.md` |
| Profiles, paths, credentials, authorization or multiplex routing | `hermes_cli/AGENTS.md`, `gateway/AGENTS.md` |
| Update, backup/restore, fleet lifecycle, process scans, serve/gateway/Desktop shutdown | `hermes_cli/AGENTS.md`, `gateway/AGENTS.md`; Desktop lifecycle also `apps/desktop/AGENTS.md` |
| Gateway guards, streaming, background notifications or durable delivery | `gateway/AGENTS.md`; cron delivery also `cron/AGENTS.md` |

## Routing Table — working in X → read X/AGENTS.md

| Area | Read | Covers |
|---|---|---|
| `run_agent.py`, `agent/` | `agent/AGENTS.md` | AIAgent + mixins, turn phases, caching integrity, message-flow invariants, compression, model/aux resolution |
| `cli.py`, `hermes_cli/`, `main.py` | `hermes_cli/AGENTS.md` | CLI mixins, `_SLASH_DISPATCH`, slash registry, config system + loaders, skins, `hermes update` pipeline, profiles / multiplex |
| `gateway/` | `gateway/AGENTS.md` | Adapters, two message guards, streaming contract, background notifications, gateway vs desktop lifecycle, token locks, scoped secrets |
| `tools/`, `toolsets.py`, `model_tools.py` | `tools/AGENTS.md` | Adding tools, registry, toolsets, delegation, cross-tool references, backends |
| `plugins/`, `hermes_cli/plugins*.py` | `plugins/AGENTS.md` | Plugin kinds, native compat contract, in-tree policy, Sep-2026 compat window |
| `tui_gateway/`, `ui-tui/` | `tui_gateway/AGENTS.md` | Process model, JSON-RPC transport, key surfaces, slash flow, dev commands |
| `web/`, `hermes_cli/web_routers/` | `web/AGENTS.md` | Dashboard embeds the real TUI; what React may and may not rebuild |
| `apps/desktop/` | `apps/desktop/AGENTS.md`, `apps/desktop/src/AGENTS.md` | Desktop judgment guide; `serve` backend, slash palette curation, Bot Mode canonical chat |
| `skills/`, `optional-skills/`, `agent/curator*.py` | `skills/AGENTS.md` | Frontmatter, HARDLINE authoring standards, curator |
| `cron/`, kanban (`hermes_cli/kanban*.py`, `tools/kanban_tools.py`, `plugins/kanban/`) | `cron/AGENTS.md` | Scheduler invariants, job fields, kanban board/dispatcher |
| `gateway/platforms/` new adapter | `gateway/platforms/ADDING_A_PLATFORM.md` | Step-by-step adapter guide |

Long-form background lives in `website/docs/developer-guide/` (agent-loop, prompt-assembly,
context-compression-and-caching, gateway-internals, tools-runtime, plugins/, cron-internals,
session-storage, ...). Workflow rules (PR/issue/review/salvage process) live in the
`hermes-agent-dev` skill, not here.
