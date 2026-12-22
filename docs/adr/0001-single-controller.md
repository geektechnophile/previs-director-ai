# ADR-0001 — Single bounded controller orchestrating specialist tools

- **Status:** Accepted (2026-12-21)
- **Context:** Previs generation needs sequencing (extract → render → critique → regenerate →
  assemble) with hard cost/time bounds and human approval between phases.
- **Decision:** One `AgentController` loop owns sequencing, budgets (`max_steps`,
  `max_budget_usd`, `max_wall_clock_sec`), pause/cancel, and persistence. Domain work lives
  in ~15 specialist tools behind a tool executor; the planner (deterministic by default,
  LLM optional) only chooses the next tool call via a fixed `PlannerFn` contract.
- **Alternatives considered:** Peer-to-peer multi-agent mesh (harder to bound, debug, and
  replay); fully scripted pipeline (no adaptive regeneration).
- **Consequences:** (+) Deterministic, replayable, budget-safe runs; single-step mode for
  tests. (−) Controller is a sequencing hotspot — mitigate by keeping tools pure/testable.
  Supervised autonomy is the honest description of the result.
