# Important Policies — current guidance

This stable local entry point replaces the earlier extracted architecture snapshot.
Root `AGENTS.md` still applies. Before matching work or review, read each applicable
current guide below **in full**; multiple matches accumulate, including indirect
effects. Do not treat this forwarding page as a substitute for its targets.

- Prompt caching and exact message-flow contracts: [agent/AGENTS.md](../../agent/AGENTS.md).
- Cache-aware slash settings and deferred invalidation: [hermes_cli/AGENTS.md](../../hermes_cli/AGENTS.md).
- Background notifications, admission receipts and durable delivery: [gateway/AGENTS.md](../../gateway/AGENTS.md).

Do not carry forward the former local `notify=true` example as a universal
repository API contract: follow the current gateway guide and the callable schema
for the execution surface in use. Preserve durable admission/retry semantics.
