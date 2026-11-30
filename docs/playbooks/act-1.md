# Act 1 Playbook: Platform Foundation

## Story
**Jira:** SLS-19 - Act 1: Platform foundation (blueprints)  
**Area:** `platform/`  
**Skill:** Blueprint Manager (external tool at `/workspace/blueprint-manager`)  
**PR:** #1 (merged 2026-11-29)  
**Requirements:** See [act1-requirements.md](act1-requirements.md) for the requirements specification that produced the Blueprint Manager answer.yaml

## What Was Asked
Set up the foundational Snowflake platform for Southern Harvest Group: three-environment structure (DEV/TEST/PROD) with databases, roles, warehouses with auto-suspend, and cost control via resource monitors. Use Blueprint Manager to render configuration from an answer file.

## What Was Built

### Repo Structure
```
platform/
├── dev/
│   ├── answer.yaml                      # Blueprint Manager input
│   ├── 01_database.sql                  # SOUTHERN_HARVEST_DEV + schemas
│   ├── 02_roles.sql                     # SOUTHERN_HARVEST_DEV_ROLE + grants
│   ├── 03_warehouse.sql                 # SOUTHERN_HARVEST_DEV_WH
│   └── 04_resource_monitor.sql          # SOUTHERN_HARVEST_MONITOR (shared)
├── test/
│   ├── 01_database.sql                  # SOUTHERN_HARVEST_TEST + schemas
│   ├── 02_roles.sql                     # SOUTHERN_HARVEST_TEST_ROLE + grants
│   ├── 03_warehouse.sql                 # SOUTHERN_HARVEST_TEST_WH
│   └── 04_resource_monitor.sql          # Apply monitor to TEST warehouse
└── prod/
    ├── 01_database.sql                  # SOUTHERN_HARVEST_PROD + schemas
    ├── 02_roles.sql                     # SOUTHERN_HARVEST_PROD_ROLE + grants
    ├── 03_warehouse.sql                 # SOUTHERN_HARVEST_PROD_WH
    └── 04_resource_monitor.sql          # Apply monitor to PROD warehouse
```

### Snowflake Objects Created

**Databases (3):**
- SOUTHERN_HARVEST_DEV, SOUTHERN_HARVEST_TEST, SOUTHERN_HARVEST_PROD
- Each with RAW, CURATED, CONSUMPTION schemas

**Roles (3):**
- SOUTHERN_HARVEST_DEV_ROLE, SOUTHERN_HARVEST_TEST_ROLE, SOUTHERN_HARVEST_PROD_ROLE
- Each granted USAGE on its database and schemas, CREATE TABLE/VIEW privileges, granted to SYSADMIN

**Warehouses (3):**
- SOUTHERN_HARVEST_DEV_WH, SOUTHERN_HARVEST_TEST_WH, SOUTHERN_HARVEST_PROD_WH
- Size: XSMALL
- Auto-suspend: 300 seconds (5 minutes)
- Clusters: 1 for DEV/TEST, 1-2 for PROD

**Resource Monitor (1, shared):**
- SOUTHERN_HARVEST_MONITOR
- 1000 credit monthly quota
- Notify at 80%, 90%, 100%
- Applied to all three warehouses

### Blueprint Manager Usage
Created `platform/dev/answer.yaml` with Southern Harvest configuration, ran Blueprint Manager's `scripts/render_journey.py` to generate SQL output (documentation and IaC). Extracted generated SQL into the numbered files for each environment.

## Result
Platform foundation deployed to DEV and TEST (PROD pending human approval post-merge). Three-environment structure ready for Act 2 (Azure data migration), Act 3 (Marketplace weather data), and Act 4 (Cortex agent).

**Verification:**
- DEV: All objects existed (created earlier), passed idempotency check
- TEST: All objects created successfully, passed idempotency check
- PROD: SQL ready, not yet applied (awaiting post-merge deployment)

**Key numbers:**
- 3 databases, 3 roles, 3 warehouses, 1 shared resource monitor
- 15 SQL files across dev/test/prod
- 1000 credit monthly quota for cost control

## What to Reuse for Next Customer

### Configuration Pattern
1. Create answer.yaml with customer-specific values (name, environments, sizing)
2. Use Blueprint Manager or similar IaC tool to render SQL
3. Split rendered output into numbered files per environment: 01_database, 02_roles, 03_warehouse, 04_resource_monitor
4. Keep dev/test/prod parallel with minimal differences (mainly cluster count for prod scale-out)

### SQL Structure
- Use `IF NOT EXISTS` everywhere for idempotency
- Order: database → role → warehouse → resource monitor
- One object type per file for clarity
- Comments at top of each file: ticket, environment, purpose

### Cost Control
- Auto-suspend: 300 seconds (5 min) balances cost and UX
- Resource monitor: monthly quota with 80/90/100% alerts
- Apply monitor to all warehouses from day one
- Size warehouses conservatively (XSMALL start), scale up based on actual usage

### Verification Checklist
- Database: `SHOW DATABASES LIKE '<name>'` with correct role
- Schemas: `SHOW SCHEMAS IN DATABASE <name>` - confirm RAW, CURATED, CONSUMPTION exist
- Role: `SHOW ROLES LIKE '<name>'` - confirm exists and grants correct
- Warehouse: `SHOW WAREHOUSES LIKE '<name>'` - confirm auto-suspend setting
- Resource monitor: `SHOW RESOURCE MONITORS` - confirm quota and triggers
- Idempotency: re-run all SQL, expect 'already exists' messages not errors

### Gotchas for Next Time
- Resource monitor creation requires ACCOUNTADMIN (crew role not sufficient)
- Blueprint Manager path is `/workspace/blueprint-manager`, not in the work repo
- Keep PROD different only where needed (cluster count); otherwise identical to TEST
- Each environment's resource monitor SQL differs: DEV creates the monitor, TEST/PROD only apply it
