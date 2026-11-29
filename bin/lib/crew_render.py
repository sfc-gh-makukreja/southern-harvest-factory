"""Turns the pack's templates into one person's crew: fills {{PLACEHOLDERS}} from factory.toml.

The role files (bots/*.md), the shared rules (bots/crew.md), and each bot's preamble and routines in crew.json are
templates. A placeholder the renderer doesn't know is an error, so a typo never reaches a bot.

  {{ROOT}} {{ROOT_TILDE}}   the crew's folder (paths.root, else this pack's folder), absolute / with ~
  {{SNOWBOTS_CWD}}          where SnowBots starts each bot's shell (paths.snowbots_cwd)
  {{REPO}} {{REPO_LOCAL}}   the work repo on GitHub (repo.github) and its local checkout (paths.repo_local)
  {{ME}} {{GITHUB}}         your name and GitHub login (me.name, me.github)
  {{BRANCH_PREFIX}}         what the crew's branches start with (me.branch_prefix)
  {{TZ}} {{HOURS}} {{DAYS}} time zone, working hours and days in cron form (schedule.*)
  {{JIRA_CLOUD_ID}} {{JIRA_SITE}} {{JIRA_PROJECT}} {{JIRA_LABEL}} {{JIRA_EPIC}}   the [jira] section
  {{SF_CONN}}               the Snowflake connection name (snowflake.connection)
  {{CREW_ROLE}}             the scoped Snowflake role every bot works under (snowflake.crew_role)
  {{BLUEPRINTS_DIR}}        the Blueprint Manager checkout where the bots run (blueprints.dir)
  {{FLOOR_EVENTS}} {{FLOOR_URL}}   the factory floor's events table and its URL (floor.events_table, floor.url)
  {{DB_DEV}} {{DB_TEST}} {{DB_PROD}} and {{ROLE_DEV}} {{ROLE_TEST}} {{ROLE_PROD}}   one database and role per environment
"""
import os
import re

import factory_config as fc

PLACEHOLDER = re.compile(r"\{\{([A-Z_]+)\}\}")


def values():
    c = fc.load()
    home = os.path.expanduser("~")
    root = os.path.abspath(os.path.expanduser(c["paths"].get("root") or fc.ROOT))
    tilde = lambda p: "~" + p[len(home):] if p == home or p.startswith(home + "/") else p
    sf, j, fl = c["snowflake"], c["jira"], c["floor"]
    return {
        "ROOT": root,
        "ROOT_TILDE": tilde(root),
        "SNOWBOTS_CWD": os.path.expanduser(c["paths"].get("snowbots_cwd") or "~/SnowBots"),
        "REPO": c["repo"]["github"],
        "REPO_LOCAL": c["paths"].get("repo_local") or "",
        "ME": fc.get("me.name"),
        "GITHUB": fc.get("me.github"),
        "BRANCH_PREFIX": fc.get("me.branch_prefix"),
        "TZ": c["schedule"]["time_zone"],
        "HOURS": c["schedule"]["hours"],
        "DAYS": c["schedule"]["days"],
        "JIRA_CLOUD_ID": j["cloud_id"],
        "JIRA_SITE": j["site"],
        "JIRA_PROJECT": j["project"],
        "JIRA_LABEL": j["label"],
        "JIRA_EPIC": j["epic"],
        "SF_CONN": sf["connection"], "CREW_ROLE": sf["crew_role"],
        "BLUEPRINTS_DIR": c["blueprints"]["dir"], "FLOOR_EVENTS": fl["events_table"], "FLOOR_URL": fl["url"],
        "DB_DEV": sf["db_dev"], "DB_TEST": sf["db_test"], "DB_PROD": sf["db_prod"],
        "ROLE_DEV": sf["role_dev"], "ROLE_TEST": sf["role_test"], "ROLE_PROD": sf["role_prod"],
    }


def render(text, vals=None):
    vals = vals or values()

    def sub(m):
        if m.group(1) not in vals:
            raise KeyError(f"unknown placeholder {{{{{m.group(1)}}}}}")
        return str(vals[m.group(1)])

    return PLACEHOLDER.sub(sub, text)


BASE_SECTIONS = ("## Tool descriptions stop the crew", "## Shell and tools")
BASE_NOTE = ("You never own a phase, so you get only the sections that apply everywhere. "
             "The ticket-room rules (phases, owners, `state.json`) are in `bots/crew.md` if you ever need them.")


def crew_base(text):
    """crew.md's title, intro and BASE_SECTIONS, for bots that never own a phase (sharedRules: "base")."""
    parts = text.split("\n## ")
    head, secs = parts[0].strip(), ["## " + p.strip() for p in parts[1:]]
    keep = [x for x in secs if x.splitlines()[0] in BASE_SECTIONS]
    return "\n\n".join([head + "\n" + BASE_NOTE] + keep)


def description(bot, bots_dir, vals=None):
    """A bot's full instructions: preamble + its role file (or overrides/<role>.md) + the shared rules."""
    vals = vals or values()
    override = os.path.join(os.path.dirname(bots_dir), "overrides", f"{bot['role']}.md")
    role_path = override if os.path.exists(override) else os.path.join(bots_dir, f"{bot['role']}.md")
    text = render(bot["preamble"], vals) + render(open(role_path).read().strip(), vals) + bot["roleTrail"]
    if bot.get("sharedRules"):
        crew = open(os.path.join(bots_dir, "crew.md")).read().strip()
        if bot["sharedRules"] == "base":
            crew = crew_base(crew)
        text += render(crew, vals) + bot["crewTrail"]
    return text


def routine(r, vals=None):
    vals = vals or values()
    return {k: (render(v, vals) if isinstance(v, str) else v) for k, v in r.items()}
