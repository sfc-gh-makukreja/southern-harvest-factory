# Act 2 Playbook: Azure SQL Data Migration

## Story
**Jira:** SLS-20 - Act 2: Migrate data from Azure SQL to Snowflake  
**Area:** `migration/`  
**Tool:** snowflake-migration-mcp plugin with scai CLI  
**PRs:** #6 (schema), #13-22 (PROD data load workflow fixes)  
**Status:** Complete (2026-11-30)

## What Was Asked
Migrate 11 tables (185 rows) from Azure SQL Database (TastyBytesDB) to Snowflake across DEV/TEST/PROD environments. Convert schema and code (1 view, 1 function, 1 procedure) from Azure SQL to Snowflake SQL, generate and validate test cases, and automate deployment via GitHub Actions.

## What Was Built

### Repo Structure
```
migration/
├── scai/                                    # scai project root
│   ├── .scai/config/                        # scai configuration
│   │   └── plugin.yml                       # Migration settings
│   ├── source/                              # Converted SQL from SnowConvert
│   └── artifacts/                           # Test cases, data migration configs
├── dev/
│   ├── 01_schemas.sql                       # TastyBytes, dbo, etl_results schemas
│   ├── 02_tables.sql                        # 11 tables (Country, City, Customer, etc.)
│   ├── 03_code.sql                          # fn_FormatCustomerName, vw_TopSellingItems, sp_UpdateInventory
│   └── 04_validate_row_counts.sql           # Validation query (185 rows total)
├── test/                                    # Same structure as dev/
└── prod/                                    # Same structure as dev/

.github/workflows/
├── deploy-prod.yml                          # PROD schema deployment
├── migrate-azure-dev.yml                    # DEV data load (manual)
└── migrate-azure-prod.yml                   # PROD data load (manual)
```

### Azure SQL Source
**Server:** `aim-coco-sql-server-east-us.database.windows.net:1433`  
**Database:** `TastyBytesDB`  
**Tables (11):** Country, City, Customer, FoodTruck, Menu, MenuItem, EmployeeShift, Inventory, OrderHeader, OrderDetail, etl_logs  
**Code objects:** fn_FormatCustomerName (function), vw_TopSellingItems (view), sp_UpdateInventory (procedure)  
**Row count:** 185 rows total across all tables

### Snowflake Objects Created

**Databases (3 existing from Act 1):**
- SOUTHERN_HARVEST_DEV, SOUTHERN_HARVEST_TEST, SOUTHERN_HARVEST_PROD

**New Schemas per database (3):**
- TastyBytes (business data)
- dbo (default schema for converted objects)
- etl_results (for ETL logging table)

**Tables per environment (11):**
- TastyBytes.Country (8 rows)
- TastyBytes.City (12 rows)
- TastyBytes.Customer (15 rows)
- TastyBytes.FoodTruck (12 rows)
- TastyBytes.Menu (12 rows)
- TastyBytes.MenuItem (26 rows)
- TastyBytes.EmployeeShift (20 rows)
- TastyBytes.Inventory (16 rows)
- TastyBytes.OrderHeader (25 rows)
- TastyBytes.OrderDetail (39 rows)
- etl_results.etl_logs (0 rows - logging table)

**Code objects per environment (3):**
- dbo.fn_FormatCustomerName - UDF for customer name formatting
- dbo.vw_TopSellingItems - View converting TOP 1 PERCENT to QUALIFY
- dbo.sp_UpdateInventory - Procedure for inventory updates

### Migration Tool: scai CLI

**Installation:**
```bash
curl -fsSL https://snowconvert.snowflake.com/storage/linux/prod/cli/install.sh | bash
# Installs to ~/.local/bin/scai
```

**Key scai Commands Used:**
- `scai data migrate generate-config` - Generate data migration workflow YAML
- `scai data migrate start --direct` - Load data synchronously in-process (SQL Server direct mode)
- `scai test capture` - Generate test cases from Azure source data
- `scai test validate` - Run test cases against Snowflake

**Migration Settings (plugin.yml):**
- Dialect: SqlServer
- Code source: extract (pull DDL from Azure)
- Testing data source: source_database (real Azure data for tests)
- Data orchestrator: direct (in-process, no orchestrator needed for SQL Server)
- Extraction strategy: odbc (workflow strategy: regular)
- Migration type: full
- Sync strategy: full-replace (re-runs don't duplicate rows)
- Target table type: native

### Test Cases Generated
**Function:** fn_FormatCustomerName - 8 test cases from real Azure customer data  
**Tests:** 12 cases each for fn_FormatCustomerName and sp_UpdateInventory, captured against live Azure (sp_UpdateInventory changes Inventory there, by agreement)  
**Result:** 24/24 passed in DEV (`scai test validate` via the migration plugin)

### GitHub Actions Workflows

**Schema Deployment (deploy-prod.yml, PROD only):**
- Triggered on push to main, or manual with an area choice
- Runs `migration/prod/*.sql` in order: 01_schemas → 02_tables → 03_code
- Uses Snowflake CLI with connection secrets, as SYSADMIN
- DEV/TEST have no deploy workflow: DEV was deployed by the migration plugin (`scai code deploy`), TEST by running `migration/test/*.sql` as SOUTHERN_HARVEST_CREW

**Data Load (migrate-azure-{dev,prod}.yml):**
- Manual trigger only. PROD requires typing `PROD` in the `confirm` input; DEV has an optional `reconvert` input and no confirmation
- Installs scai CLI from official Snowflake installer
- Accepts scai terms non-interactively via SCAI_ACCEPT_TERMS=true
- Configures shared SNOWFLAKE_HOME so snow and scai use same config folder
- Generates load config with database bindings (tastybytesdb → SOUTHERN_HARVEST_*)
- Loads data with scai data migrate start --direct (full-replace sync)
- Validates row counts against Azure source (04_validate_row_counts.sql)
- Creates separate metadata database (SOUTHERN_HARVEST_SCAI_PROD) for PROD runs

**Key Workflow Environment Variables:**
- SNOWFLAKE_HOME: `/home/runner/.snowflake` (critical for scai/snow config sharing)
- SCAI_ACCEPT_TERMS: `true` (non-interactive CI mode)
- CUSTOM_SNOWCONVERT_DATABASE: Metadata database name per environment

## Migration Timeline

| Date | Environment | Action | Result |
|------|-------------|--------|--------|
| 2026-11-29 | DEV | Schema deployed via migration plugin (`scai code deploy`) | 11 tables, 3 code objects |
| 2026-11-29 | DEV | Data loaded via scai (local) | 185 rows, all validated |
| 2026-11-29 | DEV | Test cases generated and validated | 24/24 passed |
| 2026-11-29 | TEST | Schema deployed, data loaded | 185 rows, all validated |
| 2026-11-29 | TEST | PR #6 merged | Schema deployment complete |
| 2026-11-30 | PROD | Schema deployed via deploy-prod.yml | 11 tables, 3 code objects, 0 rows |
| 2026-11-30 | PROD | PRs #13-22 merged | Data load workflow fixed |
| 2026-11-30 | PROD | Data loaded via GitHub Actions | 185 rows, 11/11 tables PASS |
| 2026-11-30 | PROD | Field Engineer sign-off | Done |

## Result
Complete Azure SQL to Snowflake migration across all three environments. All 11 tables loaded with 185 rows total (matching Azure source counts). Schema and code objects deployed. Test cases validated. PROD data load automated via GitHub Actions workflow.

**Verification:**
- DEV: 11 tables, 185 rows, 24/24 tests passed
- TEST: 11 tables, 185 rows, validated against Azure
- PROD: 11 tables, 185 rows, 11/11 validation checks passed

**Key numbers:**
- 11 tables, 1 view, 1 function, 1 procedure
- 185 rows migrated
- 24 test cases generated from source data
- 16 GitHub Actions workflow runs (10 fixes to reach successful PROD load)

## What to Reuse for Next Customer

### Pre-Migration Setup
1. **Install snowflake-migration-mcp plugin dependencies** (persist across host restarts):
   - ICU libraries: build from source to `/data/home/.local/lib/icu`
   - libltdl: build from source to `/data/home/.local/lib/ltdl`
   - unixODBC: build from source to `/data/home/.local/unixodbc`
   - Microsoft ODBC Driver 18 for SQL Server
   - Add all library paths to `LD_LIBRARY_PATH` in MCP server config

2. **Configure MCP server environment** (`mcp.json`):
   ```json
   "env": {
     "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT": "0",
     "SNOWFLAKE_HOME": "/data/snowflake",
     "LD_LIBRARY_PATH": "/data/home/.local/unixodbc/lib:/data/home/.local/lib/icu:/data/home/.local/lib/ltdl",
     "ODBCSYSINI": "/data/home/.local/unixodbc/etc",
     "GIT_CONFIG_GLOBAL": "/home/owner/.gitconfig",
     "GH_CONFIG_DIR": "/home/owner/.config/gh"
   }
   ```

3. **Set up Snowflake connections and database bindings:**
   - Source connection to Azure SQL (in `~/.snowflake/config.toml`)
   - Target Snowflake connection (via snowflake-migration-mcp or snow CLI)
   - Database bindings file mapping source to target catalogs

4. **GitHub repository secrets:**
   - `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER`, `SNOWFLAKE_PRIVATE_KEY`, `SNOWFLAKE_WAREHOUSE`
   - `AZURE_SQL_SERVER_NAME`, `AZURE_SQL_SERVER_PORT`, `AZURE_SQL_LOGIN_USER_NAME`, `AZURE_SQL_LOGIN_PASSWORD`

5. **Azure SQL firewall rules:**
   - Add GitHub Actions runner IP ranges to Azure SQL firewall
   - Or use self-hosted runner

### scai Migration Pattern
1. **Configure scai project** (via plugin or manually):
   ```bash
   scai project init
   scai connection add --source
   scai connection add --snowflake
   scai code extract  # Pull DDL from source database
   ```

2. **Convert and register code:**
   - Use SnowConvert to convert Azure SQL → Snowflake SQL
   - Register converted objects in Code Unit Registry
   - Review conversion issues and create migration rules as needed

3. **Generate test cases from source data:**
   ```bash
   scai test capture --where "objectType = 'function' OR objectType = 'procedure'"
   ```

4. **Deploy and test in DEV:**
   ```bash
   # Deploy schema
   scai code deploy --where "objectType = 'table'"
   scai code deploy --where "objectType IN ('view', 'function', 'procedure')"
   
   # Load data
   scai data migrate generate-config --where "objectType = 'table'"
   scai data migrate start --direct --config <generated-yaml>
   
   # Validate tests
   scai test validate
   ```

5. **Promote to TEST, then PROD via GitHub Actions**

### GitHub Actions Workflow Pattern

**Critical workflow requirements for scai:**

1. **Install scai from official source:**
   ```yaml
   - name: Install scai
     run: |
       curl -fsSL https://snowconvert.snowflake.com/storage/linux/prod/cli/install.sh | bash
       echo "$HOME/.local/bin" >> $GITHUB_PATH
   ```

2. **Set SNOWFLAKE_HOME for config sharing:**
   ```yaml
   env:
     SNOWFLAKE_HOME: /home/runner/.snowflake
     SCAI_ACCEPT_TERMS: "true"
   ```

3. **Create Snowflake connection and set as default:**
   ```yaml
   - name: Configure Snowflake connection
     run: |
       mkdir -p $SNOWFLAKE_HOME
       snow connection add ci \
         --account "$SNOWFLAKE_ACCOUNT" \
         --user "$SNOWFLAKE_USER" \
         --private-key-path <(echo "$SNOWFLAKE_PRIVATE_KEY") \
         --warehouse "$SNOWFLAKE_WAREHOUSE" \
         --default
       
       # Ensure scai can find the default connection
       CFG="$SNOWFLAKE_HOME/config.toml"
       test -f "$CFG" || { echo "Config file not found"; exit 1; }
       printf '\ndefault_connection_name = "ci"\n' >> "$CFG"
   ```

4. **Create metadata database before first data load:**
   ```yaml
   - name: Prepare scai metadata database
     run: |
       snow sql -c ci -q "CREATE DATABASE IF NOT EXISTS SOUTHERN_HARVEST_SCAI_PROD"
       scai data migrate-schema -c ci
   ```

5. **Generate load config with database bindings:**
   ```yaml
   - name: Generate data migration config
     run: |
       # Create database bindings file
       cat > /tmp/prod-bindings.yaml <<EOF
       source:
         tastybytesdb: TastyBytesDB
       snow:
         tastybytesdb: SOUTHERN_HARVEST_PROD
       EOF
       
       # Generate config
       scai data migrate generate-config \
         --where "source.objectType = 'table'" \
         --database-bindings /tmp/prod-bindings.yaml \
         --sync-strategy full-replace --extraction-strategy regular \
         --output dm-prod.yaml --yes
       # Metadata database comes from job env CUSTOM_SNOWCONVERT_DATABASE=SOUTHERN_HARVEST_SCAI_PROD
   ```

6. **Load with full-replace sync (no row duplication on reruns):**
   ```yaml
   - name: Load data into SOUTHERN_HARVEST_PROD
     run: |
       scai data migrate start --direct --config dm-prod.yaml
   ```

7. **Validate row counts against source:**
   ```yaml
   - name: Validate row counts
     run: |
       snow sql -c ci -f migration/prod/04_validate_row_counts.sql
   ```

### SQL Conversion Patterns

**TOP N PERCENT → QUALIFY:**
```sql
-- Azure SQL
SELECT TOP 1 PERCENT * FROM sales ORDER BY amount DESC

-- Snowflake
SELECT * FROM sales 
QUALIFY ROW_NUMBER() OVER (ORDER BY amount DESC) <= CEIL(COUNT(*) OVER () * 0.01)
ORDER BY amount DESC
```

**CREATE OR REPLACE TABLE empties on re-run:**
- Use for DEV (fast iteration)
- Avoid in PROD (data loss risk)
- For PROD: separate schema deployment from data load

### Validation Checklist
- [ ] All source tables mapped to target schemas
- [ ] Foreign key relationships preserved (even if not enforced in Snowflake)
- [ ] Row counts match between source and target
- [ ] Code objects (views, functions, procedures) converted and tested
- [ ] Test cases generated from real source data, not synthetic
- [ ] Data load is idempotent (reruns don't duplicate rows)
- [ ] Metadata database created before first scai data load
- [ ] GitHub Actions secrets configured (Azure + Snowflake)
- [ ] Azure firewall allows GitHub Actions runners

### Gotchas for Next Time

**scai Configuration:**
- scai and snow CLI must share the same SNOWFLAKE_HOME directory
- Write `default_connection_name = "ci"` explicitly into config.toml (even after `--default` flag)
- `generate-config` has no `-c`; it uses the default connection. A `project.local.yml` workaround (PR #20) turned out unnecessary and was removed in PR #22
- Metadata database must exist before `scai data migrate start` runs
- Run `scai data migrate-schema` to deploy tracking tables before first load

**GitHub Actions:**
- Use official scai installer: `https://snowconvert.snowflake.com/storage/linux/prod/cli/install.sh`
- Set `SCAI_ACCEPT_TERMS=true` for non-interactive CI
- Set `SNOWFLAKE_HOME` as job-level environment variable
- Manual-trigger workflows need input validation (type "PROD" to confirm)
- Upload scai logs as artifact on failure for debugging

**Data Migration:**
- Full-replace sync strategy prevents row duplication on reruns
- Direct mode (no orchestrator) works for SQL Server sources
- Metadata database should be environment-specific (SOUTHERN_HARVEST_SCAI_PROD vs SOUTHERN_HARVEST_SCAI)
- Database bindings map source catalog tokens (${tastybytesdb}) to Snowflake databases
- Row-count validation should check exact count, not pattern-match "11" anywhere

**Azure SQL:**
- GitHub-hosted runners reached the Azure SQL server; keep the connection test so a firewall change fails fast
- The first login can time out while the Azure database wakes up; a re-run passes
- Connection test should run before data load to fail fast
- Use connection secrets from GitHub repository, not hardcoded

**PROD Deployment:**
- Schema deployment (CREATE TABLE) happens on PR merge via deploy-prod.yml
- Data load happens separately via manual workflow run after merge
- Both PROD workflows (`deploy-prod.yml`, `migrate-azure-prod.yml`) run as SYSADMIN to match PROD object ownership
- Field Engineer must verify PROD before marking ticket Done in Jira

## Conversion Rules Created
**Rule:** `top-n-percent-to-qualify` - Converts Azure SQL `TOP N PERCENT` to Snowflake `QUALIFY` with row-number window function and ceiling calculation. Reusable pattern for other migrations with TOP N PERCENT queries.
