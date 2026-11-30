---
name: crew-act-playbooks
description: The four Southern Harvest acts - which Jira story, repo area and Snowflake skill each uses, what a good first PR contains and how it is checked (SLS-19 platform blueprints, SLS-20 Azure migration, SLS-18 Marketplace weather, SLS-17 Cortex agent for cold-chain risk). Load in Triage's brief and Coder's first step.
---

Customer: Southern Harvest Group (fictional), ANZ agribusiness exporter, SAP S/4HANA, Microsoft-heavy, Cap1 signed 90 days ago and barely consuming. Epic SLS-16 "Southern Harvest: first 90 days". Use a named Snowflake skill only if it is in your skill list; if not, say so in `notes` and work from the Snowflake docs. Everything below about *what the objects should be* is a starting hypothesis: confirm against the repo and the real DEV objects before relying on it.

| Act | Story | Area | Skill | Aim |
|---|---|---|---|---|
| 1 Platform foundation | SLS-19 | `platform/` | Blueprint Manager (see below) | databases/schemas/roles layout, warehouses with auto-suspend and resource monitors, a repeatable dev→test→prod pattern |
| 2 Migrate from Azure | SLS-20 | `migration/` | `snowflake-migration` | move data from Azure SQL / Synapse: schema conversion, load, row-count and checksum reconciliation per table |
| 3 Marketplace weather | SLS-18 | `weather/` | None (Snowflake Marketplace) | mount "Global Weather & Climate Data by The Weather Network For Business" from Marketplace, grant imported privileges to env roles, create views in env databases |
| 4 Cortex agent | SLS-17 | `agent/` | `agent-studio` | an agent (semantic view + tools) answering "Which export orders are at risk of missing cold-chain windows, and what is the margin exposure?" |

Order: 1 before 2 and 3; 4 last (it needs the data from 2 and 3).

## Acceptance checks that work in every act (per environment)
- Every object named in the PR exists after apply, and a second apply succeeds (idempotent).
- Migration: for each migrated table, source row count = target row count, and a column-level aggregate (sum of a numeric key, min/max date) matches. Record both numbers.
- Marketplace weather: the shared imported database exists; granted roles can query weather tables; views in env databases return rows.
- Agent: the semantic view's metrics compile; the agent answers the cold-chain question with at-risk order ids, the window and a margin figure. Mark the check `not-run` if the agent can't be invoked from the verifier's tools.

## Act 1: using Blueprint Manager (not a plugin)

Blueprint Manager is the public repo `Snowflake-Labs/blueprint-manager`, cloned at `/workspace/blueprint-manager` with its own Python virtual environment (look for `.venv` or `venv` with `ls -a`). Its `/blueprints:*` commands only work from a Cortex session started inside that folder, so you do not use them. You use its files instead:

1. Read the blueprint's steps in `blueprints/platform-foundation-setup/` (`meta.yaml` lists the steps; each step has `overview.md`, `code.sql.jinja`, `dynamic.md.jinja`), and read `.cortex/skills/blueprint-builder/SKILL.md` for how an answer file is built.
2. Write an answer file (YAML) for the customer: databases `SOUTHERN_HARVEST_DEV`, `_TEST`, `_PROD`, roles per environment, a warehouse with auto-suspend, a resource monitor. Keep it in the work repo under `platform/dev/`.
3. All SQL must come from the renderer, never hand-written. From the Blueprint Manager folder, with its venv: `python scripts/render_journey.py <answer-file> --blueprint platform-foundation-setup --lang sql --project southern-harvest --projects-dir <work repo>/platform/dev`.
4. Commit the answer file and rendered SQL to your branch, open a PR, and let the Verifier apply and check it in DEV first. Nothing touches PROD but the Field Engineer's read-only checks.
5. `SOUTHERN_HARVEST_CREW` can create databases, roles and warehouses, but not resource monitors, network policies, SSO or organization settings. If the blueprint asks for one of those, put the exact SQL in `notes`, set the ticket `blocked` on the floor, and leave it for a person rather than skipping it or using a bigger role.
