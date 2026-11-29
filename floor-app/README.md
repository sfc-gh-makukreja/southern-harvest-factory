# Southern Harvest factory floor

A Snowflake App Runtime (serverless Python) app that shows where the 12-persona SnowBots crew is on each ticket.
It reads `SOUTHERN_HARVEST_OPS.FLOOR.EVENTS` (one row per hand-off, written by the bots) and the `STATE` view (latest row per ticket).

## Design brief

* **Who and when:** the Activation SE lead (and a panel watching over their shoulder) mid-demo, glancing at it between talking.
* **The one question:** where is each act right now, and who has the ball?
* **Focal element:** four lanes, one per act, each a short assembly line of crew stations with a single glowing token on the current owner.
* **Direction:** dispatch board. Near-black slate, signal amber for the active station, cold green for done, condensed grotesque headings, tabular numerals. Not a dashboard of stat cards, no gradients.
* **Signature detail:** the token slides from station to station along the lane when a hand-off arrives, and each lane ends in a DEV, TEST, PROD strip that fills left to right.
* **Next step:** the ticket key links to the Jira issue so the presenter can open it; the feed shows the exact hand-off message.
* **Trust:** every value comes from the EVENTS table; times are shown in the viewer's time zone; the header states how many seconds ago the data was read. Fonts are system condensed faces (no web fonts are bundled), so the look varies slightly by browser.

## Data

`EVENTS(EVENT_TS, TICKET, ACT, FROM_BOT, TO_BOT, STATUS, ENV, MESSAGE)`. STATUS is one of `started`, `handoff`, `blocked`, `done`. ENV is `dev`, `test` or `prod`.

## Run

Deployed: `snow app deploy` from this folder (owner role `SOUTHERN_HARVEST_FLOOR`). Locally: `python server.py` uses your default Snowflake connection.
