# Hermes Agent — core development contract

Applies throughout this repository; nested `apps/desktop/AGENTS.md` adds Desktop rules.
**Never give up on the right solution.** Finish the authorized task with real evidence,
not a plausible implementation; report blockers and unverified scope honestly.

## Always preserve

- Preserve per-conversation prompt caching: no past-context mutation, toolset swaps,
  memory reloads or system-prompt rebuilds mid-conversation except compression.
  Prompt-affecting slash settings default to next-session invalidation; immediate
  invalidation requires the explicit opt-in `--now` path. Preserve strict role
  alternation; never inject synthetic user messages mid-loop.
- Keep the core narrow. Prefer existing code → CLI + skill → service-gated tool →
  plugin → catalog MCP → core tool last. No speculative frameworks, duplicated
  infrastructure, or plugin-specific core edits. New third-party-product/memory
  integrations belong in standalone plugin repos, not new in-tree directories.
  Surface tools are session-scoped, not gated by backend `HERMES_DESKTOP` env.
- Profiles are independent islands. State uses `get_hermes_home()`; displayed paths
  use `display_hermes_home()`. Profile management alone is HOME-anchored. Never
  modify another profile without explicit authorization. Multiplex credentials AND
  authorization reads fail closed on scoped misses, never borrow default env values.
  Behavioral settings belong in `config.yaml`; `.env` is for secrets only.
- Preserve approval/control access: commands that must reach a blocked agent's
  runner bypass BOTH adapter queue and gateway runner guards and dispatch inline,
  not through `_process_message_background()`. Do not weaken authorization or
  telemetry opt-in gates, expose secrets, or infer permission from this guide.
- Inventory dirty/untracked work before edits; preserve unrelated WIP. A backup is
  not permission to discard it. No blanket reset/clean/stash. Destructive reset is
  only for an explicitly authorized disposable worktree with its changes secured;
  never the live dirty checkout. Review base/integration diffs, not branch age alone.
  Updates preserve snapshot/restore, dirty-tree refusal, deployment-kind boundaries,
  per-kind fleet verification and receipts. Guide examples do not authorize an
  update, restart, push, release, production change or wider profile operation.
- Prove behavior at real integration boundaries with actual imports and isolated
  fixtures (resolution, config, security, remote backends, file/network I/O).
  Preserve features when securing them. Reproduce the premise and check design
  intent; test invariants, not frozen catalogs/counts or source-text shapes.
  Python tests MUST use `scripts/run_tests.sh`, never direct pytest. Isolate
  `HERMES_HOME`; profile tests also isolate `Path.home()`. No production-home writes.
  Review actual changes, rerun affected gates, and distinguish tested from activated.
  Dependencies require ceilings / immutable SHAs; read the pinning policy when relevant.

## Mandatory contextual router

Before matching work/review, read each applicable reference **in full**. Match
semantics and indirect effects, not only paths; accumulate matches and revisit
when scope changes. Extracted rules are binding. Skip unrelated chapters for typos;
continue truncated file-tool output to the end. Links are not automatically loaded.
Extract paths are repo-relative unless stated otherwise; old section names resolve
below. All numbered references live in `docs/agent-guides/`:

| Task / affected surface | Mandatory reference |
|---|---|
| Product purpose or architecture intent | `01-identity.md` |
| Features, bug premises, refactors, PR review/triage/closure, footprint or session capability | `02-contribution.md` |
| Environment / venv selection | `03-environment.md` |
| Repository layout / ownership lookup | `04-structure.md` |
| Any TypeScript changes/review | `05-typescript.md` |
| Tool import / registration dependency chain | `06-dependencies.md` |
| AIAgent / conversation loop | `07-agent-loop.md` |
| CLI, slash registry, dispatch, aliases, menus | `08-cli.md` |
| TUI, dashboard chat/PTY, Desktop backend/transport/slash commands | `09-surfaces.md`; Desktop also `apps/desktop/AGENTS.md` |
| Tool implementation, registration, schemas or persistent tool state | `10-tools.md` |
| Dependencies, lockfiles, CI action/install pins | `11-pinning.md` |
| Config, setup, secrets metadata, loaders, cwd | `12-configuration.md` |
| CLI skins/themes/display | `13-skins.md` |
| Plugins, providers, hooks, memory engines, Desktop Bots/canonical chat | `14-plugins.md` |
| Skills, skill PRs / authoring / salvage | `15-skills.md` |
| Toolset availability / platform bundles | `16-toolsets.md` |
| Subagents / delegation / background durability | `17-delegation.md` |
| Curator / skill lifecycle, archive or pinning | `18-curator.md` |
| Cron scheduling, delivery, scheduler hardening | `19-cron.md` |
| Kanban boards, tenants, dispatcher or workers | `20-kanban.md` |
| Update, backup/restore, fleet lifecycle, serve/gateway/Desktop shutdown | `21-updates.md` |
| Prompt/cache changes, prompt-affecting slash settings, background notifications | `22-cache-notifications.md` |
| Profiles, state paths, adapters, credentials, authorization or multiplex routing | `23-profiles.md` |
| Process identity/scans, CLI picker/spinner, tool schemas/globals, gateway guards/streaming, merges, dead-code activation, test isolation | `24-pitfalls.md` |
| Designing, changing, running or reviewing tests / quality evidence | `25-testing.md` |
