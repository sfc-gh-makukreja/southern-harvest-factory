---
name: crew-environments
description: How the Southern Harvest repo and Snowflake environments fit together - the area/dev|test|prod layout of sfc-gh-makukreja/southern-harvest-platform, the three databases and roles, which bot may touch which, and how a change gets from a branch to PROD. Load before writing, reviewing or verifying any change in the repo.
---

## Layout (CONFIRM against the repo's own README; this pack has not read the repo)
`platform/`, `migration/`, `weather/`, `agent/`, each with `dev/`, `test/`, `prod/`. A change to an object lives as a definition in each environment's folder; the three should differ only by environment-specific names (database, role, warehouse size), not by logic.

## Snowflake
One account, connection `mkukreja` (the name inside the SPCS SnowBots container; see `factory.toml`). `SOUTHERN_HARVEST_DEV`, `_TEST`, `_PROD` with one role each (names in `factory.toml [snowflake]`; they are placeholders until confirmed). Always start a SQL session with `USE ROLE …; USE DATABASE …;` and state the environment in every report.

| Bot | DEV | TEST | PROD |
|---|---|---|---|
| Triage, Scout | read | read | none |
| Coder | compile/apply to unblock | none | none |
| Reviewer | none (reads the diff) | none | none |
| Verifier | apply + check | apply + check | none |
| Field Engineer | none | none | SELECT/SHOW/DESCRIBE only |
| everyone else | none | none | none |

## Path to PROD
1. Coder: branch `<prefix><KEY>-<slug>`, draft PR. 2. Reviewer: diff review. 3. Verifier: apply `dev/` to DEV, run checks; apply `test/` to TEST, run checks; PR checks green. 4. PR Bot: marks ready, tells the human. 5. **Human** approves and merges. 6. **Deployer step** (outside the crew; how it is triggered is not defined in this pack: TODO confirm, e.g. a GitHub Action on merge to main) applies `prod/`. 7. Field Engineer: SELECT-only checks of PROD and consumption.

## Safe defaults
Idempotent DDL, fully qualified names, no grants/users/roles/network policies/account settings in a crew PR (note them in `outOfScope` for the human), no credentials in files, remove only objects your ticket created.
