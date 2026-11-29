---
name: crew-state-file
description: The Southern Harvest crew's tmp-<ticket>/state.json in full - every field, who writes it, phase and owner ids, the thread tag, reworkCount and humanDecisions, moving a settled waitingOnUser entry to resolvedWaitingOnUser, and how to write a lessons entry. Load before your first state.json write on a ticket and whenever you add a decision, question, lesson or rework count.
---

You're a Southern Harvest crew bot. `bots/crew.md` (your shared rules) still applies; this holds the detail behind its "The state file" and "Decide, don't wait". `bin/crew-state init <KEY>` creates the file. Change `state.json` with the Edit tool only, never a heredoc, `jq` or a script.

## The fields
```json
{"phase": "code", "owner": "crew-coder", "thread": "t-7f3a",
 "branch": "<branch prefix>SLS-19-blueprint-foundation", "remoteSha": "…", "prUrl": "…", "worktree": "<root>/tmp-SLS-19/code",
 "decisions": [{"what": "one schema per area in DEV", "by": "crew-triage", "at": "2026-11-30", "why": "…"}],
 "waitingOnUser": [{"id": 1, "ask": "…", "default": "…"}],
 "resolvedWaitingOnUser": [{"id": 1, "ask": "…", "answer": "…", "by": "crew-triage", "at": "…"}],
 "outOfScope": ["grants for the BI role: needs the human"],
 "reworkCount": 0, "humanDecisions": 0, "docs": false,
 "lessons": [{"at": "…", "cause": "spec|design|verification|context|tooling", "what": "…", "rule": "…"}],
 "notes": ["…"]}
```
Phase → owner ids: `brief`/`crew-triage`, `code`/`crew-coder`, `review`/`reviewer`, `verify`/`crew-verifier`, `pr`/`crew-pr-bot`, `merge`/`null` (the human), `prod`/`field-engineer`, then `done`; `abandoned`/`null`.
- `phase`, `owner`: only the current phase's owner changes them, only forward (crew.md). The Verifier, Reviewer or Customer Service may send it back to `code`/`verify`.
- `reworkCount`: +1 each time the Verifier or PR Bot sends work back to the Coder. `humanDecisions`: +1 each time the user has to answer, unblock or correct the crew.
- `decisions`: every default a bot chose (`"by"` is your id) plus a one-line `why`. PR Bot lists them under **Assumptions**.
- `outOfScope`: side findings, one line each. `notes`: non-blocking caveats (so they stay out of the room).

## The thread tag
Triage writes `thread` (e.g. `t-7f3a`) and says it once ("Working SLS-19 here as t-7f3a"). Before any work check it appears in your own thread's history. Not there: touch nothing and reply only "SLS-… is being worked in another thread (t-7f3a); continue there, or tell me to take it over here." The user saying "take it over" means Triage writes a new tag.

## waitingOnUser holds only open questions
When you decide an entry with its default, or the user answers, move it to `resolvedWaitingOnUser` in the same write (with `answer`, `by`, `at`), next to its `decisions` line. Leave `waitingOnUser` as `[]` when nothing is open. Check this before you hand off.

## Lessons
When the user corrects a bot's output, sends work back or answers something the crew should have known, the phase owner adds one entry: `cause` (spec, design, verification, context or tooling), `what` went wrong, and `rule`: the rule that would have prevented it. Write it in the same turn, without asking, and don't discuss it in the room. The Librarian folds these into `docs/lessons.md`.
