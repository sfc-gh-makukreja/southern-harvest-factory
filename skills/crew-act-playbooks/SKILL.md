---
name: crew-act-playbooks
description: The four Southern Harvest acts - which Jira story, repo area and Snowflake skill each uses, what a good first PR contains and how it is checked (SLS-19 platform blueprints, SLS-20 Azure migration, SLS-18 SAP zero-copy, SLS-17 Cortex agent for cold-chain risk). Load in Triage's brief and Coder's first step.
---

Customer: Southern Harvest Group (fictional), ANZ agribusiness exporter, SAP S/4HANA, Microsoft-heavy, Cap1 signed 90 days ago and barely consuming. Epic SLS-16 "Southern Harvest: first 90 days". Use a named Snowflake skill only if it is in your skill list; if not, say so in `notes` and work from the Snowflake docs. Everything below about *what the objects should be* is a starting hypothesis: confirm against the repo and the real DEV objects before relying on it.

| Act | Story | Area | Skill | Aim |
|---|---|---|---|---|
| 1 Platform foundation | SLS-19 | `platform/` | blueprints plugin | databases/schemas/roles layout, warehouses with auto-suspend and resource monitors, a repeatable dev→test→prod pattern |
| 2 Migrate from Azure | SLS-20 | `migration/` | `snowflake-migration` | move data from Azure SQL / Synapse: schema conversion, load, row-count and checksum reconciliation per table |
| 3 SAP zero-copy | SLS-18 | `sap/` | `manage-zerocopy-sapbdc` | expose SAP S/4HANA data through SAP Business Data Cloud zero-copy sharing, with views shaping order, shipment and cost data |
| 4 Cortex agent | SLS-17 | `agent/` | `agent-studio` | an agent (semantic view + tools) answering "Which export orders are at risk of missing cold-chain windows, and what is the margin exposure?" |

Order: 1 before 2 and 3; 4 last (it needs the data from 2 and 3).

## Acceptance checks that work in every act (per environment)
- Every object named in the PR exists after apply, and a second apply succeeds (idempotent).
- Migration: for each migrated table, source row count = target row count, and a column-level aggregate (sum of a numeric key, min/max date) matches. Record both numbers.
- SAP: the shared objects return rows; a join between an SAP order table and a migrated Azure table returns a sensible count.
- Agent: the semantic view's metrics compile; the agent answers the cold-chain question with at-risk order ids, the window and a margin figure. Mark the check `not-run` if the agent can't be invoked from the verifier's tools.
