# Act 3 Playbook: Marketplace Weather Data

## Story
**Jira:** SLS-18 - Act 3: Marketplace weather data  
**Area:** `weather/`  
**Skill:** Snowflake Marketplace (listing GZSOZ1LLD8)  
**PR:** #9 (merged 2026-11-30)

## What Was Asked
Provide Southern Harvest with global weather and climate data from Snowflake Marketplace to enable weather-aware logistics and cold-chain risk analysis for export operations. Mount the data as pass-through views following the three-environment pattern (DEV/TEST/PROD) without copying or transforming data.

## What Was Built

### Repo Structure
```
weather/
├── dev/
│   ├── 01_marketplace_grant.sql         # Mount listing, grant to DEV_ROLE
│   └── 02_weather_views.sql             # WEATHER schema + 3 views
├── test/
│   ├── 01_marketplace_grant.sql         # Grant to TEST_ROLE
│   └── 02_weather_views.sql             # WEATHER schema + 3 views
└── prod/
    ├── 01_marketplace_grant.sql         # Verification (ACCOUNTADMIN grant done by human)
    └── 02_weather_views.sql             # WEATHER schema + 3 views
```

### Snowflake Objects Created

**Imported Database (1, shared):**
- `SOUTHERN_HARVEST_WEATHER` - Mounted from Marketplace listing GZSOZ1LLD8 ("Global Weather & Climate Data by The Weather Network For Business")
- Mounted once via DEV file; TEST/PROD files use `IF NOT EXISTS` for idempotency
- Contains `PWS_BI_SAMPLE` schema with provider tables

**Grants (3):**
- `IMPORTED PRIVILEGES ON DATABASE SOUTHERN_HARVEST_WEATHER` granted to:
  - `SOUTHERN_HARVEST_DEV_ROLE`
  - `SOUTHERN_HARVEST_TEST_ROLE`
  - `SOUTHERN_HARVEST_PROD_ROLE` (one-time ACCOUNTADMIN grant, done by human)

**Schemas (3):**
- `SOUTHERN_HARVEST_DEV.WEATHER`
- `SOUTHERN_HARVEST_TEST.WEATHER`
- `SOUTHERN_HARVEST_PROD.WEATHER`
- Each owned by SYSADMIN with USAGE granted to env role

**Views (9 total, 3 per environment):**
Each environment has pass-through views in its WEATHER schema:
- `POINT_HISTORY_DAY` - Historical weather observations
- `POINT_FORECAST_DAY` - Weather forecasts
- `POINT_CLIMATOLOGY_DAY` - Climate normals

Views are `SELECT *` pass-throughs from `SOUTHERN_HARVEST_WEATHER.PWS_BI_SAMPLE.*`. No data is copied or transformed.

### Marketplace Setup
1. **Prerequisite (one-time, ACCOUNTADMIN):** Accept listing terms:
   ```sql
   CALL SYSTEM$ACCEPT_LEGAL_TERMS('DATA_EXCHANGE_LISTING', 'GZSOZ1LLD8');
   ```

2. **Mount (DEV file, ACCOUNTADMIN):** Create imported database:
   ```sql
   CREATE DATABASE IF NOT EXISTS SOUTHERN_HARVEST_WEATHER FROM LISTING 'GZSOZ1LLD8';
   ```

3. **Grant (each env file, ACCOUNTADMIN for DEV/TEST, human for PROD):**
   ```sql
   GRANT IMPORTED PRIVILEGES ON DATABASE SOUTHERN_HARVEST_WEATHER TO ROLE SOUTHERN_HARVEST_<ENV>_ROLE;
   ```

4. **Views (each env file, SYSADMIN):** Create WEATHER schema and pass-through views

## Result
Marketplace weather data deployed to DEV, TEST, and PROD. Three-environment structure provides consistent access to shared weather data, ready for Act 4 (Cortex agent for cold-chain risk analysis).

**Verification:**
- **DEV:** 3,692 history rows, 6,662 forecast rows, 3,660 climatology rows
- **TEST:** 3,692 history rows, 6,662 forecast rows, 3,660 climatology rows
- **PROD:** 3,683 history rows, 6,662 forecast rows, 3,660 climatology rows (9 fewer history rows due to rolling date window)
- All views return data without error
- Idempotent (second run succeeded in each environment)

**Key numbers:**
- 1 imported database (shared)
- 3 environment-specific WEATHER schemas
- 9 views total (3 per environment)
- Zero data copied (pass-through views only)

## What to Reuse for Next Customer

### Marketplace Pattern
1. Accept listing terms as ACCOUNTADMIN (one-time prerequisite)
2. Mount listing as imported database in DEV file: `CREATE DATABASE IF NOT EXISTS <name> FROM LISTING '<id>'`
3. Grant imported privileges to each env role (ACCOUNTADMIN required)
4. Create env-specific schema with pass-through views to expose the shared data following platform naming
5. Keep TEST/PROD mount statements idempotent with `IF NOT EXISTS`

### SQL Structure
- **01 file:** Mount (DEV) or verify mount exists (TEST/PROD), grant imported privileges to env role
- **02 file:** Create WEATHER schema, create views, grant USAGE and SELECT to env role
- Use `CREATE OR REPLACE VIEW` for views (idempotent by default)
- Run grants as SYSADMIN (object owner) to avoid needing SECURITYADMIN in CI
- Document prerequisite ACCOUNTADMIN steps in file headers

### Imported Database Architecture
- **Imported databases cannot nest inside env databases** - they mount at account level
- **Mount once, share across envs** - Use `IF NOT EXISTS` in each env file for idempotency
- **Access via imported privileges** - Grant `IMPORTED PRIVILEGES ON DATABASE` to env roles
- **Views provide env-specific access** - Create WEATHER schema in each env database with pass-through views
- **No data copying** - Views read directly from the provider's shared database

### Verification Checklist
- Database: `SHOW DATABASES LIKE 'SOUTHERN_HARVEST_WEATHER'` - confirm imported database exists
- Grants: `SHOW GRANTS ON DATABASE SOUTHERN_HARVEST_WEATHER` - confirm env roles have imported privileges
- Schema: `SHOW SCHEMAS IN DATABASE SOUTHERN_HARVEST_<ENV>` - confirm WEATHER schema exists
- Views: `SHOW VIEWS IN SCHEMA SOUTHERN_HARVEST_<ENV>.WEATHER` - confirm 3 views exist
- Data: `SELECT COUNT(*) FROM <each view>` - confirm views return rows
- Idempotency: re-run all SQL, expect 'already exists' messages not errors

### Gotchas for Next Time
- **Marketplace mount requires ACCOUNTADMIN** - Crew role SYSADMIN cannot mount or grant imported privileges
- **PROD imported privileges grant is manual** - Document it in PROD 01 file header; crew never touches PROD directly
- **Listing terms must be accepted first** - Mount fails without prior `SYSTEM$ACCEPT_LEGAL_TERMS` call
- **Rolling date windows** - Row counts may vary slightly between environments if provider data has time-based windows
- **Views are owned by SYSADMIN** - CI runs as SYSADMIN, so grants run as object owner to avoid needing SECURITYADMIN
- **GitHub workflow needs updating** - Add weather/ area to `deploy-prod.yml` for PROD deployments

## Credit Monitoring
Marketplace listings may incur usage costs depending on query volume and listing pricing. For listing GZSOZ1LLD8:
- Monitor credit consumption via `ACCOUNT_USAGE.METERING_HISTORY` or Snowsight
- Check after 24-48 hours for usage data to become available
- Field Engineer noted credit check needed post-deployment
