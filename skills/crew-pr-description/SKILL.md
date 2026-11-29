---
name: crew-pr-description
description: How PR Bot writes the Southern Harvest PR title and body - Jira key title, --body-file only, the sections (What changed, Why, Verified with DEV/TEST results, Assumptions, Promotion to PROD, Rollback), and the rules for updating it after every push. Use in the pr phase and after any later push.
---

- **Title:** `SLS-19: <outcome in plain words>`. No auto-close keywords (`Closes`, `Fixes`): the Dispatcher moves the ticket.
- **Body:** write it to a file with the Write tool, apply with `gh pr edit <N> -R sfc-gh-makukreja/southern-harvest-platform --body-file <file>` (never inline `--body`).
- **Sections, in order:**
  1. **What changed:** one line per object, grouped by area and environment folder.
  2. **Why:** the act, the ticket link, and one sentence on what it unlocks for the customer.
  3. **Verified:** commit sha; DEV and TEST each with the checks run, expected vs actual (counts, first rows) and the role/database used; PR check status. Anything `not-run` is stated plainly with why.
  4. **Assumptions:** every `decisions` entry made by a bot, so a reviewer can push back.
  5. **Promotion:** the `prod/` files the deployer will apply on merge, and that nothing has been applied to PROD yet.
  6. **Rollback:** how to undo (re-apply the previous `prod/` file from the prior commit; list any data-loading step that isn't reversible).
  7. **For the reviewer:** the one or two things worth a human's attention.
- **Truthful:** every claim traces to `verification.json`. If the head moved since verification, hand back to the Verifier.
- **After every push** the description's sha, Verified section and Promotion list are updated in the same turn.
- **Never** `gh pr merge`. Mark ready with `gh pr ready`.
