---
name: play-publish
description: Take the Flutter project in the current directory from "app and assets ready" to "submitted for review" on Google Play, at any stage. Runs the app-publishing pipeline (one command that skips finished phases), asks the user only for large decisions (the store metadata once), fixes small problems itself, and repairs Console UI drift in the scripts when a phase fails. Use when the user asks to publish, set up, continue, release or submit the app on the Play Store.
---

# Play Publish (orchestrator)

You own the outcome. Scripts do the deterministic work and know what is left; you run them, get the one human
confirmation, fix small failures, and stop with a clear message when you cannot.

`CLI=app-publishing` (on PATH after `bin/setup`). Always `$CLI play <cmd> --project "<absolute app path>"`, one command
per call, no `cd`, no chaining. If `app-publishing` is not found, tell the user to run `bin/setup` in the
app-publishing repo (the path is the target of this skill's symlink: `readlink ~/.claude/skills/play-publish`).

## Token rules

- Do not explore the app's code or the Console. The CLI output, `runs/<package>/facts.json` and (on failure)
  `runs/<package>/last_failure.json` are your only inputs.
- Do not run `status` before `run`; `run` prints what it skips and what it does. Run `status` only to report.
- Read `playbooks/LEARNINGS.md` and the recipe source only after a failure, and only the matching phase.
- Look at a screenshot only when `last_failure.json` names one.

## The loop

1. `$CLI play run --project P`. It checks the environment, skips finished phases, runs the rest, retries one
   transient Console/Chrome error itself and stops only when it must. Exit code:
   - **0** done: go to "Finish".
   - **2** needs a human, the message says which phase:
     - `assets`: run `$CLI play assets --find --project P` (lists PNGs in the app that match each required size).
       Propose what it found and ask the user to confirm or say where the files are (AskUserQuestion; one question
       covering all missing slots). Save the answer with `$CLI play assets --project P --icon F --feature-graphic F
       --phone DIR --tablet DIR` (only the flags needed), which re-checks size and format. If an image does not exist
       or has the wrong size, say exactly which one and what size is needed, then stop. Run again when it passes.
     - `metadata`: do the metadata gate, then run again.
   - **1** error: "Handle it yourself", then "Repair protocol", then run again. Every phase is idempotent, so
     re-running is always safe.
2. If the Google session is gone: `$CLI play console login`, tell the user to sign in in the Chrome window, wait.
3. Environment problems (`doctor` lines marked FAIL): run `$CLI play doctor --fix` once; if it still fails, show the
   user the failing line and its hint, then stop.

`--until <phase>` stops early, `--dry-run` lists what would run.

## The one human gate: store metadata

Follow the `play-metadata` skill. Its accept dialog lists everything that then happens automatically (permanent
package name, Free forever, declarations ticked, policy answers, content rating, all countries, Production
release, send for review, permanent upload key). That one accept covers the rest of the run. Ask nothing else.

## Handle it yourself (mention in the summary)

Timeouts or a lost tab (re-run); a locator, wait, dialog or step order that drifted in a recipe (repair it); an
earlier phase not done yet (run it); Chrome closed (the CLI relaunches it); `facts` warnings (note them); an app
compile error that is **provably behavior-neutral** to fix (diagnose read-only, smallest edit, never commit,
report it).

## Ask the user (large decisions only)

Metadata (once); Google sign-in; an invalid or taken package name (show the error, suggest, do not choose);
anything that changes an attested answer (`defaults/`, `config.json`, category, target ages, data safety); an
app-level failure you cannot prove harmless; a permission-mode change; three failed repair rounds on one phase.
Always end with a clear message: what failed, the evidence (error text, screenshot path), what you tried, and the
one thing you need.

## Rules

Never commit, push or delete. Change the user's app code only for the neutral compile fixes above. Never change
`defaults/` or `config.json` answers without the user. Never run `keystore` after a release is uploaded. Run in
accept-edits mode: if a call is denied (content rating, production upload), ask the user to switch (Shift+Tab); do
not retry or route around it.

## Repair protocol

1. Read `runs/<package>/last_failure.json` (phase, error, screenshot) and look at that one screenshot.
2. Diagnose read-only. Never click Save, Submit, Import, Upload or Send while diagnosing.
3. Fix only UI mechanics in `app_publishing/play/console/<recipe>.py` (locators, waits, dialogs, step order) with
   the edit tool, then re-run the same command. Three rounds per phase, then hand over the screenshot and diagnosis.
4. After a fix: add a unit test for pure logic, run `python3 -m unittest discover -s tests -t .` in the repo, and
   note the quirk in the matching `playbooks/play-console-*.md`.

## Finish

Run `$CLI play status --project P` and report briefly: what ran (with timings), what was already done, what you
repaired, what is left. If sent: Console runs pre-review checks (~15 min), Google reviews, approval publishes
automatically.

## Self-improvement (after any repair or surprise)

Append one row to `playbooks/LEARNINGS.md` (date, phase, symptom, cause, fix and where). Put page detail in the
matching playbook. If a hiccup recurs, absorb it in code (`pipeline.TRANSIENT_MARKERS`, a wait, a doctor check)
plus a test, not just a note. Never loosen a guardrail or the "Ask the user" list to make a run easier.
