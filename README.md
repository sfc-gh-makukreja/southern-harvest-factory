# Southern Harvest software factory (activation demo)

A crew of 12 SnowBots bots that takes a Jira ticket to a verified pull request, for a fictional customer: **Southern Harvest Group**, an ANZ agribusiness exporter on SAP S/4HANA and Microsoft, whose Cap1 deal was signed 90 days ago and is barely consuming. The factory is the Activation SE's way of running the 90-day plan: platform foundation, Azure migration, Marketplace weather data, and a Cortex agent.

Adapted from the CoWork software factory pack. Everything that needed `sf`, cloud workspaces, SSH, snapps, pnpm, Playwright, Snowhouse, Warden or Linear is gone.

## The flow

```
Jira SLS ticket ──> Triage (brief) ──> Coder (branch + draft PR) ──> Reviewer ──> Verifier (SQL checks in DEV, then TEST)
        ──> PR Bot (ready PR) ──> HUMAN approves + merges ──> deployer step applies prod/ ──> Field Engineer (PROD health, consumption)
```

Work repo: `sfc-gh-makukreja/southern-harvest-platform` (`platform/ migration/ weather/ agent/`, each with `dev/ test/ prod/`). Environments are the databases `SOUTHERN_HARVEST_DEV/_TEST/_PROD` in one account (connection `DEMO-OAuth`), one role each. No bot applies anything to PROD; only the Field Engineer reads it (SELECT only).

Tickets are Jira project `SLS`, label `southern-harvest`, epic SLS-16:

| Act | Story | Area | Skill |
|---|---|---|---|
| 1 Platform foundation | SLS-19 | `platform/` | blueprints plugin |
| 2 Migrate from Azure | SLS-20 | `migration/` | `snowflake-migration` |
| 3 Marketplace weather | SLS-18 | `weather/` | Marketplace listing GZSOZ1LLD8 |
| 4 Cortex agent | SLS-17 | `agent/` | `agent-studio` |

Act 4's question: *Which export orders are at risk of missing cold-chain windows, and what is the margin exposure?*

## The crew

Triage (brief), Coder, Reviewer, Verifier, PR Bot, Customer Service (PR feedback), Librarian (runbooks in `docs/`), Scout (consumption opportunities), Dispatcher (pulls SLS tickets, `@crew-triage go SLS-nn`), Filer (files SLS tickets), Floor Manager (nudges stuck tickets), Field Engineer (PROD checks). One owner per phase; hand-offs are @-mentions plus a `tmp-<KEY>/state.json` write (`skills/crew-state-file`). Rules shared by all bots: `bots/crew.md`.

## Setup

```
cp factory.toml.example factory.toml   # or let ./setup write it
./setup                                 # checks, writes factory.toml, installs bots + group + routines + plugin
./setup install --dry-run               # preview only
```

Needs `gh` signed in and a SnowBots answering at `SNOWBOTS_URL` (else `factory.toml [snowbots] base_url`, default `http://127.0.0.1:8787`). Before the first run, confirm the placeholder Snowflake role names and the local repo path in `factory.toml`. All routines except the Floor Manager's walk and Customer Service's feedback pass are created switched off: start work by hand with `@crew-triage go SLS-19`.

## What's in here

`bots/` role instructions (templates) · `crew.json` bot and group definitions · `skills/` the plugin's playbooks · `bin/crew-state`, `bin/floor-check`, `bin/crew-room`, `bin/crew-render` · `bin/lib/` config, rendering and the SnowBots HTTP client · `factory/` the local floor (kept from the original, see `tasks.md`) · `tasks.md` what was done, stubbed, and what failed.
