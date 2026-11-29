# Setting up the Southern Harvest factory (for an AI agent)

This pack creates 12 SnowBots bots that take Jira SLS tickets for the fictional customer Southern Harvest Group to verified PRs in `sfc-gh-makukreja/southern-harvest-platform`. Setup is one command: `./setup`. Run it, fix what it reports, get the person's yes where it needs one. Don't edit the pack's files to make setup pass.

## Steps
1. **Check:** `./setup check`. It needs `gh` signed in (`gh auth login` is the person's job; it opens a browser) and a SnowBots answering at `SNOWBOTS_URL` or `factory.toml [snowbots] base_url` (default `http://127.0.0.1:8787`). It writes `factory.toml` with the Southern Harvest defaults; show the person the name, GitHub login and branch prefix and ask if they're right (`--reconfigure --name=… --github=… --branch-prefix=…` to change).
2. **Confirm two things in `factory.toml` with the person before installing:** the Snowflake role names under `[snowflake]` (placeholders: nothing here verified they exist) and `[paths] repo_local`.
3. **Ask before installing.** Tell the person: setup creates 12 bots, a "PR crew" group and routines in their SnowBots and installs the `southern-harvest-factory` plugin (this repo's `skills/`, from GitHub). The bots push branches and open PRs as them, comment on Jira SLS tickets, and run SQL in DEV and TEST. Wait for a clear yes.
4. **Install:** `./setup --yes`. Safe to run again. The last line is `Result: ready`, `needs-yes` (run again with `--yes`) or `not-ready`.
5. **Hand over what only a person can do** (printed under "What's left for you"): approve the routine card in SnowBots, and start the first ticket with `@crew-triage go SLS-19`.

## Don't
- Don't pass `--yes` before the person agreed to step 3. Don't enter passwords or tokens, or approve SnowBots cards for them.
- Don't push this repo or commit for the person unless asked. Don't run `./setup update` on a crew set up by hand (it rewrites every bot's instructions).
- The bots never apply to PROD and never merge; don't change that in the instructions.
- There is no `sf` CLI, cloud workspace, SSH, snapps or Snowhouse in this world; if a fix would need one, stop and say so.

More detail: `README.md`, `tasks.md` (what is stubbed or untested), `./setup --help`.
