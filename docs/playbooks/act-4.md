# Act 4 Playbook: Cortex Agent for CFO Questions

## Story
**Jira:** SLS-17 - Act 4: Cortex agent  
**Area:** `agent/`  
**Skill:** `agent-studio`  
**PR:** #31 (merged 2026-12-01, `b472d6d`)

## What Was Asked
Original question: "Which export orders are at risk of missing cold-chain windows, and what is the margin exposure?" That needs export, shipment and cold-chain data, which only the SAP work (Act 3) would bring. SLS-18 delivered Marketplace weather instead of SAP, so the platform held only TastyBytes food truck data plus weather.

## What Was Decided
The customer chose to build on the data that exists and not to create synthetic data. The brief re-scoped to CFO questions over TastyBytes sales, labour, inventory and weather. The cold-chain question is recorded as deferred, not met.

## What Was Built
Per environment, in `CONSUMPTION`: four analytics views, semantic view `TASTYBYTES_CFO_SV` with 10 verified queries, agent `TASTYBYTES_CFO_AGENT`, an eval dataset of 10 questions, and an eval that starts after every publish. Details in the work repo runbook `docs/runbooks/agent.md`.

Key design points:
- One agent per environment, published as numbered versions whose comment is `git:<sha>`, with an alias per environment (`DEV`, `TEST`, `PROD`). The alias says what is latest in each environment; the comment says which code it is.
- Weather joined as typical weather (climatology by city and day of year), because Marketplace history does not overlap the order dates.
- Relative periods ("last week") anchored to the latest order date.

## Result
- Verified in DEV and TEST at `973aead`, then deployed to PROD by GitHub Actions at `b472d6d`.
- PROD agent answered the top-trucks question through a verified query (The Acai Bowl 12.99, Le Crepe Mobile 9.99).
- PROD eval: 1.0 on answer correctness and logical consistency for all 10 questions (Coder's report; not re-read).
- Consumption not yet measured at the time of writing.

## What to Reuse for the Next Customer
1. **Check data against the question before the brief.** The acceptance question named data nobody had; checking inventory and the prior ticket's real output first saved a failed verification.
2. **Ask for privileges up front.** Env roles needed CREATE SEMANTIC VIEW, CREATE AGENT, CREATE DATASET, CREATE STAGE, CREATE FILE FORMAT, CREATE TASK, EXECUTE TASK, CORTEX_USER and read on source schemas. Put them in the `platform/` role scripts so no worksheet step is needed.
3. **Use the versioned publish pattern** (create if not exists, commit with git sha, move alias and default, reopen LIVE) instead of `CREATE OR REPLACE`.
4. **Run the agent-studio skill from the start**: audit the semantic view, add and validate verified queries, then eval. Confirm `verified_query_used` in the trace.
5. **Plan PROD access:** CI deploys as SYSADMIN, so give the PROD role its grants in `platform/` scripts or they vanish on redeploy.
6. **Say what the data cannot answer** in the agent instructions (no budget, ledger, cash, export or cold-chain data) and put two refusal questions in the eval.

## Open Items
- PROD role grants into `platform/` scripts (no ticket yet).
- SAP data for the original cold-chain question (no ticket yet).
- PROD consumption check after `ACCOUNT_USAGE` catches up.
