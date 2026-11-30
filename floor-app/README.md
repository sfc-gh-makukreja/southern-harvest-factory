# Southern Harvest factory floor

The original CoWork software-factory floor UI (`index.html`, unchanged apart from wording) running as a serverless Snowflake App Runtime app. Instead of reading local files it builds the same snapshot from `SOUTHERN_HARVEST_OPS.FLOOR.EVENTS` (one row per hand-off, written by the bots) and the `STATE` view (latest row per ticket).

## Data

`EVENTS(EVENT_TS, TICKET, ACT, FROM_BOT, TO_BOT, STATUS, ENV, MESSAGE)`.

* `FROM_BOT` / `TO_BOT` are bot ids (`crew-triage`, `crew-coder`, `reviewer`, `crew-verifier`, `crew-pr-bot`, `dispatcher`, ...). `TO_BOT` decides the station.
* `STATUS`: `started`, `handoff`, `blocked` (shows under "Needs your answer"), `awaiting-merge` (the shipping dock) or `done` (Shipped).
* `ENV`: `dev`, `test` or `prod`.

## Endpoints

`/` the page, `/api/state` the snapshot, `/events` the live stream, `/favicon.svg`, `/avatar-worker.js`, `/api/mode` (always `remote`, so the page is read-only), `/healthz`.

## Run

Deployed: `snow app deploy --connection DEMO-KEY --role SOUTHERN_HARVEST_FLOOR` from this folder. The `DEMO-KEY` connection is required because the default and `DEMO-PAT` connections run as `ACCOUNTADMIN`, which lacks `CREATE STAGE` on `SOUTHERN_HARVEST_OPS.FLOOR`. Locally: `python server.py` uses your default Snowflake connection.
