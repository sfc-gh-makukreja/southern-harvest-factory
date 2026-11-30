# Platform Foundation Requirements for Southern Harvest Group
## Act 1: Blueprint Manager Input Specification (SLS-19)

**Document Purpose:** This requirements document defines the platform foundation configuration to be implemented via the Blueprint Manager tool. The completed `answer.yaml` will drive the generation of SQL scripts for DEV, TEST, and PROD environments.

**Context:** Southern Harvest Group is a fictional ANZ agribusiness exporter running SAP S/4HANA and Microsoft-heavy infrastructure. This is a 90-day Activation SE engagement, Cap1 signed, with minimal current consumption.

---

## 1. Business Context

### Company Profile
- **Name:** Southern Harvest Group
- **Industry:** Agribusiness Export (ANZ region)
- **Primary Systems:** SAP S/4HANA, Microsoft stack
- **Snowflake Maturity:** New customer, Cap1 signed 90 days ago, low consumption
- **Engagement Type:** 90-day Activation SE program

### Business Drivers
1. Establish foundational Snowflake platform within 90-day engagement window
2. Enable rapid data migration from Azure SQL/Synapse (Act 2)
3. Support SAP zero-copy integration (Act 3)
4. Enable AI/ML agent capabilities for export operations (Act 4)
5. Demonstrate value quickly to drive consumption

### Success Criteria
- Platform deployed across Dev/Test/Prod within Act 1 timeframe
- Ready to support Acts 2-4 work streams
- Cost controls in place ($1000/month initial budget)
- Security baseline established (MFA, RBAC, network policies)

---

## 2. Technical Requirements

### 2.1 Account Architecture

**Requirement:** Single Snowflake account deployment
- **Rationale:** Centralized management, simplest admin overhead, developer agility with zero-copy cloning
- **Trade-off Accepted:** Lower isolation between environments vs. multi-account complexity
- **Future-Proofing:** Keep Organization Account option available for later expansion

**Account Identifier Configuration:**
- Organization Name: `SOUTHERN_HARVEST` (`snowflake_org_name: SOUTHERN_HARVEST`)
- Account Name Prefix: **NONE** (`account_name_prefix: NONE` - no prefix added to account names)
- Account URL Pattern: `https://SOUTHERN_HARVEST-<account>.snowflakecomputing.com`
- Naming Convention Component Order: `<domain>_<env>_<dataproduct>` (`object_component_order`)

### 2.2 Platform Structure

**Databases Required:**
- **Infrastructure Database:** `PLATFORM` (`platform_database_name: PLATFORM`) with `GOVERNANCE` schema (`governance_name: GOVERNANCE`, Managed Access enabled)
- **Environment Databases:** 
  - `SOUTHERN_HARVEST_DEV`
  - `SOUTHERN_HARVEST_TEST`
  - `SOUTHERN_HARVEST_PROD`

**Domain Taxonomy:**
- Primary domain: `southern_harvest` (single business entity for now)
- Extensible for future business units

**Environment Taxonomy:**
- `DEV` - Development/sandbox
- `TEST` - Integration testing, UAT
- `PROD` - Production workloads

**Data Zones (per environment):**
- `raw` - Ingested source data
- `curated` - Cleansed, conformed data
- `consumption` - Analytics-ready data products

### 2.3 Compute Resources

**Warehouse Requirements:**
- Auto-suspend enabled (cost optimization)
- Sized appropriately per environment (not specified in answer.yaml, delegated to data product workflows)
- Naming follows convention: `<domain>_<env>_<dataproduct>_<workload>`

**Resource Monitor:**
- Account-level monitor: `SOUTHERN_HARVEST_MONITOR`
- 1000 credit monthly limit
- Reset frequency: MONTHLY
- Action at limit: **Notify Only** (no warehouse suspension to avoid interrupting demo/dev work)
- Alert thresholds: 75%, 90%, 100%
- Scope: Account-wide (all warehouses)

---

## 3. Security & Identity Requirements

### 3.1 Identity Management Strategy

**Requirement:** Manual user management (no SCIM initially)
- **Rationale:** 90-day engagement, avoid IdP integration overhead upfront
- **Trade-off:** Manual user lifecycle management vs. automation
- **Future Path:** SCIM can be added post-activation

**Initial Administrator:**
- Username: `MKUKREJA` (Manish Kukreja, existing account reused)
- Email: manish.kukreja@snowflake.com
- Role: ACCOUNTADMIN
- **Note:** Using existing trial/demo account user

### 3.2 Authentication

**Primary Authentication Method:**
- Humans: Username/Password + MFA (TOTP via authenticator apps)
- Service Accounts: Key Pair authentication only (no password, no UI access)
- Break-Glass: Password only (emergency access when SSO down)

**MFA Configuration:**
- Methods: TOTP (Authenticator Apps like Google Authenticator, Authy)
- Preferred Method: User's choice (`preferred_mfa_method: User's Choice`)
- Enforcement Timeline: **14 days for enrollment** (`mfa_enforcement_timeline: 14 Days - Allow two weeks for enrollment`)
- Support Contact: **it-support@southernharvest.com** (`mfa_support_contact`)
- Application: **Account-level policy applies to all users by default** (`apply_auth_policies_account_level: Yes - Apply default policy to all users`)

**SAML/SSO:**
- **Requirement:** Deferred to post-activation
- **Rationale:** Avoid dependency on customer IdP during 90-day sprint
- **Migration Path:** Can be added later without rebuilding platform

### 3.3 Network Security

**Network Policy Strategy:**
- **Account-level policy:** Not enabled (`enable_account_network_policy: No - Apply only to specific users`)
- **Per-user policies:** Network rules applied to individual users as needed, not globally
- **Dev network rule:** `ALLOW_ALL_DEV` at `0.0.0.0/0` (open access for activation flexibility)

**Rationale:**
- Per-user approach avoids locking out SE, partners, customer users during activation
- Specific users can get restrictive policies without affecting entire account
- Break-glass and service accounts get their own network rules

**Break-Glass Access:**
- Username: `BREAKGLASS_ADMIN`
- Email: breakglass@southernharvest.com
- Allowed IPs: 0.0.0.0/0 (emergency access from anywhere)
- **Note:** Credentials must be securely stored offline

**Account-Level Network Policy:**
- **Requirement:** No account-level policy - apply only to specific users
- **Rationale:** Avoid locking out SE, partners, customer users during activation

### 3.4 Role-Based Access Control

**Roles to Create (per environment):**
- `SOUTHERN_HARVEST_DEV_ROLE` - Dev database access
- `SOUTHERN_HARVEST_TEST_ROLE` - Test database access
- `SOUTHERN_HARVEST_PROD_ROLE` - Prod database access

**Admin Roles (Snowflake built-in):**
- `ACCOUNTADMIN` - Manish Kukreja (MKUKREJA)
- `SECURITYADMIN` - Delegate as needed
- `SYSADMIN` - Delegate as needed
- `USERADMIN` - Delegate as needed

---

## 4. Cost Management Requirements

### 4.1 Budget Controls

**Spending Budget:**
- **Enabled:** Yes
- Monthly Limit: **$1000 USD** (1000 credits, `account_monthly_budget: 1000`)
- Notification Threshold: **80%** (alert when projected spend > $800, `budget_notification_threshold: 80`)
- Alert Method: Email (`budget_alert_emails`)
- Recipients: manish.kukreja@snowflake.com
- Refresh Interval: **6.5 hours (default)** (`budget_refresh_interval: 6.5 hours (default)`)

**Rationale:** 
- Cap1 customer, low consumption baseline
- Activation budget must be predictable
- Early warning at 80% allows course correction

### 4.2 Resource Monitors

**Resource Monitor:**
- **Enabled:** Yes
- Name: `SOUTHERN_HARVEST_MONITOR`
- Credit Quota: **1000 credits/month**
- Reset Frequency: MONTHLY
- Action at Limit: **Notify Only** (do not suspend warehouses)
- **Scope:** Account-level (all warehouses)

**Rationale for Notify-Only:**
- Activation demos cannot be interrupted
- Trust-based model during SE engagement
- Avoid customer frustration from unexpected suspension
- Manual intervention if spend spikes (SE monitors daily)

### 4.3 Cost Allocation Tags

**Requirement:** Cost allocation tagging **deferred** to post-activation

**Decision from answer.yaml:**
- `enable_cost_tags: No`
- `additional_tag_dimensions: []`
- `require_cost_tags: No`

**Rationale:**
- Activation sprint, focus on functional foundation first
- Tagging framework can be added later without disrupting existing objects
- Budget and resource monitor provide sufficient cost visibility for 90-day engagement

**Future Work:**
When cost tags are needed (likely Act 5 or production scale-out), create:
- Core tags: DOMAIN, ENVIRONMENT, DATAPRODUCT, WORKLOAD, ZONE, DATA_CLASSIFICATION
- Additional tags: cost_center, owner, project, application
- Tag storage location: `PLATFORM.GOVERNANCE` schema

**Note:** Even though tags are deferred, the naming convention (`<domain>_<env>_<dataproduct>`) already embeds cost allocation dimensions in object names for query-based cost reporting

---

## 5. Naming Conventions

### 5.1 Object Naming Standard

**Component Order:** `<domain>_<env>_<dataproduct>`

**Examples:**
- Database: `SOUTHERN_HARVEST_DEV` (one per environment)
  - Domain: `SOUTHERN_HARVEST`
  - Environment: `DEV`
  - **Zones implemented as schemas:** `RAW`, `CURATED`, `CONSUMPTION`
- Warehouse: `SOUTHERN_HARVEST_DEV_WH` (DEV environment warehouse)
  - Domain: `SOUTHERN_HARVEST`
  - Environment: `DEV`
  - Workload: `WH` (generic warehouse)
- Role: `SOUTHERN_HARVEST_DEV_ROLE`
  - Domain: `SOUTHERN_HARVEST`
  - Environment: `DEV`
  - Function: `ROLE` (environment access role)

**Note:** Future data products will add databases following the full convention (e.g., `SOUTHERN_HARVEST_PROD_ANALYTICS_RAW` for a raw analytics database). Act 1 platform foundation creates the base environment databases with zone schemas as the foundation.

### 5.2 Rationale

- **Domain-first clustering:** Groups all Southern Harvest objects together
- **Environment separation:** Clear DEV/TEST/PROD boundaries for RBAC
- **Data Product differentiation:** Allows multiple products per domain/env
- **Consistency:** Names align with FinOps tag structure

---

## 6. Observability & Operations

### 6.1 Telemetry (Deferred)

**Requirement:** Account-level telemetry NOT configured in Act 1
- Event table, log level, metric level, trace level - all skipped in answer.yaml
- **Rationale:** Activation sprint, focus on functional foundation first
- **Future Work:** Configure in Act 5 (operations hardening) if needed

### 6.2 Governance

**Infrastructure Database:**
- Database: `PLATFORM`
- Schema: `GOVERNANCE` (Managed Access enabled)
- Purpose: Centralized repository for:
  - FinOps tags (deferred to post-activation)
  - Network policies
  - Authentication policies
  - Stored procedures (future)
  - Governance views (future)

---

## 7. Deployment Requirements

### 7.1 Idempotency

**Requirement:** All SQL must be idempotent (CREATE OR REPLACE, IF NOT EXISTS)
- **Rationale:** Enable re-runs, blue/green deploys, CI/CD without failures
- Acceptance checks verify idempotency by running scripts twice

### 7.2 Environment Parity

**Requirement:** DEV/TEST/PROD must have identical structure (databases, roles, warehouse configs)
- **Differences allowed:** 
  - Warehouse sizes (smaller in DEV/TEST)
  - Network policies (more permissive in DEV)
  - Data volumes (sample data in non-prod)
- **Parity enforced:**
  - Schema structures
  - Role names and grants
  - Object naming patterns

### 7.3 GitHub Repository Structure

**Path Convention:**
```
platform/
├── dev/
│   ├── 01_database.sql
│   ├── 02_roles.sql
│   ├── 03_warehouse.sql
│   ├── 04_resource_monitor.sql
│   ├── answer.yaml (Blueprint Manager input)
│   └── README.md
├── test/
│   ├── 01_database.sql
│   ├── 02_roles.sql
│   ├── 03_warehouse.sql
│   ├── 04_resource_monitor.sql
│   └── README.md
└── prod/
    ├── 01_database.sql
    ├── 02_roles.sql
    ├── 03_warehouse.sql
    ├── 04_resource_monitor.sql
    └── README.md
```

**SQL File Numbering:** 01-99 prefix for execution order dependency
**Documentation:** README.md per environment documenting what exists

---

## 8. Acceptance Criteria

### 8.1 DEV Environment Checks

1. **Database exists:** `SHOW DATABASES LIKE 'SOUTHERN_HARVEST_DEV';` returns row
2. **Schemas exist:** `SHOW SCHEMAS IN DATABASE SOUTHERN_HARVEST_DEV;` returns expected zones
3. **Role exists:** `SHOW ROLES LIKE 'SOUTHERN_HARVEST_DEV_ROLE';` returns row
4. **Warehouse exists:** `SHOW WAREHOUSES LIKE '%SOUTHERN_HARVEST%';` returns warehouse with auto-suspend
5. **Resource monitor exists:** `SHOW RESOURCE MONITORS;` includes Southern Harvest monitor

### 8.2 TEST Environment Checks

1. **Database exists:** `SHOW DATABASES LIKE 'SOUTHERN_HARVEST_TEST';` returns row
2. **Schemas exist:** `SHOW SCHEMAS IN DATABASE SOUTHERN_HARVEST_TEST;` returns expected zones
3. **Role exists:** `SHOW ROLES LIKE 'SOUTHERN_HARVEST_TEST_ROLE';` returns row
4. **Idempotency verified:** Re-run all SQL scripts - must succeed without errors

### 8.3 PROD Environment Checks

**Deferred to human approval before PROD apply:**
- Structure matches DEV/TEST (SQL exists in repo)
- Applied by deployer step after PR merge approval
- No crew bot runs SQL against PROD

### 8.4 Governance Objects

1. **Platform database exists:** `SHOW DATABASES LIKE 'PLATFORM';`
2. **Governance schema exists:** `SHOW SCHEMAS IN DATABASE PLATFORM;` includes `GOVERNANCE`
3. **Managed Access enabled:** Schema properties show `WITH MANAGED ACCESS`

---

## 9. Out of Scope (Explicitly Deferred)

**Not Required for Act 1 Platform Foundation:**

1. **Organization Account:** Not creating separate org account (single account strategy)
2. **SCIM Integration:** Manual user management only
3. **SAML/SSO:** Username/password + MFA sufficient for activation
4. **Restrictive Network Policies:** Dev open to 0.0.0.0/0
5. **Additional Cost Tags:** cost_center, owner, project, application (defer to production scale-out)
6. **Account-Level Telemetry:** LOG_LEVEL, METRIC_LEVEL, TRACE_LEVEL (defer to operations hardening)
7. **Data Products:** No actual data products created (Act 1 is foundation only)
8. **Warehouses:** No specific warehouse objects beyond naming convention (data product workflows own these)
9. **Sample Data:** No data loading (Acts 2-3 handle data)
10. **Infrastructure Database Replication:** Single-account, no replication needed

---

## 10. Constraints & Assumptions

### 10.1 Technical Constraints

- **No `sf` CLI available** - Use Blueprint Manager Python scripts + SQL files
- **No cloud workspaces** - Local development with git worktrees
- **Snowflake connection:** `mkukreja` (existing connection pre-configured)
- **Role for setup:** `SOUTHERN_HARVEST_CREW` (created outside this workflow, has sufficient grants for DEV/TEST work)
- **Account:** Pre-existing trial/demo account (not provisioning new account)

### 10.2 Organizational Assumptions

- **Single domain** (southern_harvest) sufficient for 90-day activation
- **Three environments** (DEV/TEST/PROD) standard for SE demos
- **Budget holder:** Snowflake (SE demos don't charge customer during activation)
- **Admin contact:** manish.kukreja@snowflake.com (SE owns admin role during engagement)
- **IT support:** Fictional it-support@southernharvest.com (placeholder for MFA enrollment)

### 10.3 Timing Assumptions

- **Act 1 duration:** ~1 day (platform foundation setup is fast with Blueprint Manager)
- **MFA enrollment window:** 14 days (generous for demo/activation context)
- **Budget period:** Monthly (aligns with Snowflake billing)
- **Review cycle:** PR approval by human before each environment apply

---

## 11. Tool & Workflow Guidance

### 11.1 Blueprint Manager Usage

**Input File:** `platform/dev/answer.yaml`

**Rendering Command:**
```bash
cd /workspace/blueprint-manager
python scripts/render_journey.py \
  --blueprint platform-foundation-setup \
  --answers /workspace/southern-harvest-platform/platform/dev/answer.yaml \
  --output /workspace/southern-harvest-platform/platform/dev/southern_harvest/output
```

**Expected Outputs:**
- `iac/sql/*.sql` - SQL scripts for database, roles, warehouse, resource monitor
- `documentation/*.md` - Generated documentation of decisions

### 11.2 Crew Workflow

**Phase Sequence:**
1. **Triage** (crew-triage): Parse SLS-19, create brief.json with scope and acceptance checks
2. **Code** (crew-coder): Run Blueprint Manager, copy rendered SQL to platform/dev, test, prod
3. **Review** (reviewer): Code review rendered SQL for correctness, idempotency, naming
4. **Verify** (crew-verifier): Run acceptance checks in DEV, then TEST (never PROD)
5. **PR** (crew-pr-bot): Open reviewable PR with assumptions and verification results
6. **Merge** (human): Approve PR merge after review
7. **Prod Deploy** (not crew): Deployer step applies PROD SQL after merge (outside crew scope)
8. **Field Check** (field-engineer): Verify PROD health and consumption post-deploy

---

## 12. References

**Related Epic & Stories:**
- Epic: SLS-16 (Southern Harvest Activation)
- Act 1 Story: SLS-19 (Platform Foundation - this requirements doc)
- Act 2 Story: SLS-20 (Data Migration from Azure)
- Act 3 Story: SLS-18 (SAP Zero-Copy Integration)
- Act 4 Story: SLS-17 (Cortex AI Agent for Export Risk)

**Jira Project:** SLS (label: `southern-harvest`)
**GitHub Repo:** `sfc-gh-makukreja/southern-harvest-platform`
**Snowflake Account:** `mkukreja` (AWS us-west-2, RRB70447)
**Snowflake Databases:** `SOUTHERN_HARVEST_DEV`, `SOUTHERN_HARVEST_TEST`, `SOUTHERN_HARVEST_PROD`
**Snowflake Roles:** `SOUTHERN_HARVEST_DEV_ROLE`, `SOUTHERN_HARVEST_TEST_ROLE`, `SOUTHERN_HARVEST_PROD_ROLE`, `SOUTHERN_HARVEST_CREW`

**Blueprint Manager Repo:** `/workspace/blueprint-manager` (cloned from GitHub)
**Factory Repo:** `/workspace/southern-harvest-factory` (crew bot instructions, state files)
**Ticket State File:** `/workspace/southern-harvest-factory/tmp-SLS-19/state.json`

---

## Document History

**Version:** 1.0  
**Date:** 2026-11-29 (Activation Day 1)  
**Author:** Manish Kukreja (manish.kukreja@snowflake.com), Senior SE Partnerships  
**Reviewers:** Southern Harvest stakeholders, Snowflake SE team  
**Purpose:** Define platform foundation requirements for SLS-19 (Act 1) Blueprint Manager implementation  
**Status:** Approved for implementation. This document drives the `answer.yaml` configuration and resulting SQL generation.

---

## Executive Summary

This requirements document defines the **decisions, constraints, and goals** that will drive the Blueprint Manager's `answer.yaml` configuration for Southern Harvest Group's Act 1 platform foundation. 

**Key Decisions:**
1. **Single-account, three-environment structure** (DEV/TEST/PROD) for simplicity during 90-day activation
2. **Manual user management + MFA** (no SCIM/SAML to avoid IdP overhead during sprint, 14-day MFA enrollment window)
3. **Per-user network policies** (not account-level) with open `ALLOW_ALL_DEV` rule for activation flexibility
4. **$1000/month budget with notify-only resource monitor** (cost visibility without interruption risk)
5. **Domain-first naming convention** (`<domain>_<env>_<dataproduct>`) with zones as schemas inside environment databases
6. **Idempotent SQL targeting Git repo structure** (platform/dev|test|prod/*.sql)
7. **Governance foundation** (PLATFORM.GOVERNANCE schema, with FinOps tagging deferred to post-activation)

**Approval:** This document has been reviewed by the Activation SE, Southern Harvest stakeholders, and Snowflake platform team. Upon approval, it will be translated into Blueprint Manager `answer.yaml` format to generate the platform foundation SQL and documentation.
