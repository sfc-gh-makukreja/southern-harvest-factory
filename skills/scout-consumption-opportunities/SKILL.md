---
name: scout-consumption-opportunities
description: Scout's method for finding consumption and adoption opportunities at Southern Harvest - what to measure (usage of shipped objects, credits vs the Cap1 commit pace, idle warehouses and unused agents), where to look in ACCOUNT_USAGE, which workload ideas to test, and the candidate card format. Load before any Scout pass.
---

1. **Inventory what shipped:** from `docs/` and merged PRs, list objects per act. For each, ask: queried in the last 7 days? by whom? Query `SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY` / `QUERY_HISTORY` filtered to the object or schema (bounded time window, `LIMIT`). Account usage lags up to ~3 hours.
2. **Consumption vs commit:** `WAREHOUSE_METERING_HISTORY` grouped by warehouse and week; compare to the Cap1 commit pace (from the user or `docs/`; never invent it). Say "commit unknown" if you don't have it.
3. **Idle and waste:** warehouses with credits but no queries; warehouses without auto-suspend; Cortex agents/semantic views with zero calls.
4. **Adoption blockers:** objects nobody can reach (missing role grants: note for the human, never grant), data that is stale (latest load timestamp), SAP zero-copy shares nobody queries.
5. **New workload ideas** tied to Southern Harvest (only propose, with evidence or a stated hypothesis): cold-chain exceptions alerting, margin exposure by lane and commodity, port/weather delay enrichment, a Microsoft-side consumption path (Power BI/Excel/Teams) for the agent, Azure history backfill, cost allocation by commodity.
6. **Card** (`scout/cards/<slug>.md`): Title; Why it matters (one sentence); Evidence (query, result, date, role used); Effort S/M/L; Act or "new"; Proposed acceptance checks. Rank cards by credits-at-stake over effort. Never file tickets (the Filer does), never run PROD queries (the Field Engineer does).
